"""Connexion serveur OpenRouter du Bureau, sans runtime d'assistant."""
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time

from core import read_json
from kiara_shared.attachments import capabilities, normalize_reasoning
from workspace_types import Denied


MODEL_ID = "fred-model-a29deada6607251a7010abc2"
MODEL_PATTERN = re.compile(r"fred-model-[a-f0-9]{24}")
NATIVE_MODEL = "nvidia/nemotron-3.5-lightning:free"
HOST = "openrouter.ai"
PATH = "/api/v1/chat/completions"
MAX_BYTES = 16 * 1024 * 1024
KEY_NAME = "OPENROUTER_API_KEY"
MISSING = object()


class ModelUnavailable(ValueError):
    pass


def normalize_policy(value):
    """Validate the sharing policy of Bureau models."""
    if not isinstance(value, dict) or set(value) - {"version", "share_all", "shared_accounts", "exposed_models"}:
        raise ValueError("Politique de modèles partagés invalide.")
    if type(value.get("version", 1)) is not int or value.get("version", 1) != 1:
        raise ValueError("Version de politique de modèles invalide.")
    if type(value.get("share_all", False)) is not bool:
        raise ValueError("Partage global invalide.")
    owners = value.get("shared_accounts", [])
    if not isinstance(owners, list) or len(owners) > 100 or any(
            not isinstance(owner, str) or not re.fullmatch(r"[a-f0-9]{16}", owner) for owner in owners):
        raise ValueError("Liste de comptes partagés invalide.")
    exposed = value.get("exposed_models")
    if exposed is not None and (not isinstance(exposed, list) or len(exposed) > 512 or any(
            not isinstance(model, str) or not MODEL_PATTERN.fullmatch(model) for model in exposed)):
        raise ValueError("Liste de modèles exposés invalide.")
    return {"version": 1, "share_all": value.get("share_all", False),
            "shared_accounts": list(dict.fromkeys(owners)),
            "exposed_models": list(dict.fromkeys(exposed)) if exposed is not None else None}


def request_reasoning(data, model_capabilities):
    """Validate explicit reasoning controls for a provider request."""
    levels = model_capabilities.get("reasoning_efforts")
    levels = levels if isinstance(levels, list) else []
    template = data.get("chat_template_kwargs", {})
    template = template if isinstance(template, dict) else {}
    top = data.get("reasoning_effort", MISSING)
    nested = template.get("reasoning_effort", MISSING)
    effort = normalize_reasoning(top) if top is not MISSING else normalize_reasoning(nested) if nested is not MISSING else None
    if top is not MISSING and nested is not MISSING and effort != normalize_reasoning(nested):
        raise ValueError("Niveaux de réflexion contradictoires.")
    enabled = template.get("enable_thinking", MISSING)
    if enabled is not MISSING and type(enabled) is not bool:
        raise ValueError("Activation de réflexion invalide.")
    if enabled is False:
        if effort is not None and effort != "none":
            raise ValueError("Réflexion désactivée avec un niveau actif.")
        effort = "none"
    elif enabled is True and effort == "none":
        raise ValueError("Réflexion activée avec le niveau none.")
    if effort is not None:
        if effort not in levels:
            raise ValueError("Ce niveau de réflexion n’est pas pris en charge par le modèle sélectionné.")
        return {"effort": effort, "enabled": effort != "none"}
    if enabled is True:
        if not levels or model_capabilities.get("thinking") is not True:
            raise ValueError("Ce modèle ne propose pas de réglage de réflexion.")
        return {"effort": None, "enabled": True}
    return {"effort": None, "enabled": None}


def _credential():
    """Read only the API key already present in the server environment.

    No personal Hermes profile, ``.env`` file or other local credential store
    is consulted: without ``OPENROUTER_API_KEY`` in the environment, no model
    is available.
    """
    value = os.environ.get(KEY_NAME)
    if not value or not re.fullmatch(r"[a-zA-Z0-9._~+/=:-]{1,2048}", value):
        return None
    return value


def _capabilities():
    return {**capabilities({}), "vision": False, "reasoning_efforts": ["none", "on"],
            "reasoning_mode": "toggle", "context_length": 1_000_000}


def _completion(result):
    if not isinstance(result, dict) or not isinstance(result.get("choices"), list) or not result["choices"]:
        raise ValueError("Réponse OpenRouter incomplète.")
    if result.get("model") not in {NATIVE_MODEL, NATIVE_MODEL.removesuffix(":free")}:
        raise ModelUnavailable("Le fournisseur OpenRouter a répondu avec un autre modèle.")
    choices = []
    for choice in result["choices"]:
        message = choice["message"]
        if message["role"] != "assistant" or choice.get("finish_reason") not in {
                "stop", "length", "tool_calls", "function_call", "content_filter"}:
            raise ValueError("Réponse OpenRouter incomplète.")
        public = {"role": "assistant", "content": message.get("content")}
        if message.get("tool_calls"):
            public["tool_calls"] = message["tool_calls"]
        reasoning = message.get("reasoning_content") or message.get("reasoning")
        if reasoning:
            public["reasoning_content"] = reasoning
        choices.append({"index": choice.get("index", 0), "message": public,
                        "finish_reason": choice["finish_reason"]})
    response = {"object": "chat.completion", "id": "chatcmpl-" + secrets.token_hex(16),
                "created": int(time.time()), "model": MODEL_ID, "choices": choices}
    if isinstance(result.get("usage"), dict):
        response["usage"] = {name: result["usage"].get(name, 0)
                             for name in ("prompt_tokens", "completion_tokens", "total_tokens")}
    return response


class OpenRouterModels:
    def __init__(self, store):
        self.store = store

    def _allowed(self, owner):
        if not self.store.valid_owner(owner):
            return False
        try:
            policy = normalize_policy(read_json(Path(self.store.home) / "openrouter-models.json", {}))
        except ValueError:
            return False
        return ((policy["share_all"] or owner in policy["shared_accounts"]) and
                (policy["exposed_models"] is None or MODEL_ID in policy["exposed_models"]))

    def catalog(self, owner):
        if not self._allowed(owner):
            return []
        return [{"id": MODEL_ID, "object": "model", "owned_by": "fred", "provider": "OpenRouter",
                 "name": NATIVE_MODEL, "label": "Nemotron 3.5 Lightning (free)",
                 "available": bool(_credential()), "capabilities": _capabilities()}]

    def select(self, owner, requested):
        if not isinstance(requested, str) or not requested.startswith("fred-model-"):
            return None
        if requested != MODEL_ID:
            raise ValueError("Modèle de fournisseur inconnu.")
        rows = self.catalog(owner)
        if not rows:
            raise Denied("Le modèle OpenRouter n’est pas autorisé pour cet accès.")
        if not rows[0]["available"]:
            raise ModelUnavailable("La connexion OpenRouter du serveur n’est pas configurée.")
        return {**rows[0], "local": False, "native_model": NATIVE_MODEL}

    def valid(self, owner, selection):
        return (selection.get("id") == MODEL_ID and self._allowed(owner) and
                bool(_credential()))

    def complete(self, owner, selection, data, valid, heartbeat=lambda: None):
        def check():
            if cancelled.is_set() or not valid() or not self.valid(owner, selection):
                raise Denied("Demande annulée ou accès OpenRouter désactivé.")

        cancelled = threading.Event()
        check()
        request = {name: data[name] for name in (
            "messages", "tools", "tool_choice", "parallel_tool_calls", "response_format", "temperature",
            "top_p", "top_k", "min_p", "seed", "presence_penalty", "frequency_penalty", "repetition_penalty"
        ) if name in data}
        request.update(model=NATIVE_MODEL, stream=False)
        limit = data.get("max_completion_tokens", data.get("max_tokens"))
        if isinstance(limit, int) and limit > 0:
            request["max_tokens"] = limit
        reasoning = request_reasoning(data, selection["capabilities"])
        if reasoning and reasoning.get("enabled") is not None:
            request["reasoning"] = {"enabled": reasoning["enabled"]}
        body = json.dumps(request).encode()
        connection = http.client.HTTPSConnection(HOST, timeout=10)
        done = threading.Event()
        result = {}

        def fetch():
            try:
                check()
                connection.connect()
                sock = connection.sock
                result["socket"] = sock
                sock.settimeout(180)
                check()
                credential = _credential()
                if not credential:
                    raise ModelUnavailable("La connexion OpenRouter du serveur n’est pas configurée.")
                connection.request("POST", PATH, body, {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + credential,
                })
                with connection.getresponse() as response:
                    if response.status != 200:
                        raise ModelUnavailable(f"Le fournisseur OpenRouter a répondu HTTP {response.status}.")
                    raw = response.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise ValueError("Réponse OpenRouter trop volumineuse.")
                result["response"] = _completion(json.loads(raw))
            except (Denied, ModelUnavailable) as exc:
                result["error"] = exc
            except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException):
                result["error"] = ModelUnavailable("Le fournisseur OpenRouter est indisponible.")
            finally:
                connection.close()
                done.set()

        worker = threading.Thread(target=fetch, name="kiara-openrouter", daemon=True)
        worker.start()
        next_heartbeat = time.monotonic() + 5
        deadline = time.monotonic() + 180
        try:
            while not done.wait(.25):
                check()
                now = time.monotonic()
                if now >= deadline:
                    raise ModelUnavailable("Le fournisseur OpenRouter ne répond pas.")
                if now >= next_heartbeat:
                    heartbeat()
                    next_heartbeat = now + 5
            check()
            if "error" in result:
                raise result["error"]
            return result["response"]
        finally:
            cancelled.set()
            if not done.is_set() and result.get("socket") is not None:
                try:
                    result["socket"].shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            worker.join(timeout=1)
