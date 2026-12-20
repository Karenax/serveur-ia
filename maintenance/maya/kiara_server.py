"""Adaptateur local Kiara -> serveur Maya (E:/Maya/serve/server.py).

Lance le serveur Maya avec son tableau de bord natif (/#monitor) mais sans son
administration, enrichit /health pour le contrôle de service de Kiara et sert
/v1/messages/count_tokens (absent de Maya) en comptant le contexte des voix et
du portail.

Appel attendu (cwd E:/Maya) :
    E:/Maya/.venv/Scripts/python.exe -E -s -B -u kiara_server.py serve.server --engine maya --config ...
"""
from __future__ import annotations

import json
import sys

MAYA_ROOT = "E:/Maya"

# GET : santé, modèles, propriétés, métriques, état, page native et moniteur.
GET_ALLOWED = frozenset({
    "", "/web", "/mcp", "/api/savings",
    "/health", "/api/health", "/v1/models", "/models", "/props", "/slots",
    "/metrics", "/v1/status",
})

# GET : fichiers de la page native Maya (styles, scripts, icônes, police).
GET_ASSET_PREFIXES = ("/web/", "/fonts/")

# POST : inférence, jetons et gabarits uniquement.
POST_ALLOWED = frozenset({
    "/v1/chat/completions", "/chat/completions", "/v1/completions",
    "/v1/responses", "/v1/messages", "/v1/messages/count_tokens",
    "/tokenize", "/detokenize", "/apply-template", "/v1/tokenize",
})


def _clean_argv() -> None:
    """Retire le pseudo-module « serve.server » de la ligne de commande."""
    if len(sys.argv) > 1 and sys.argv[1] == "serve.server":
        del sys.argv[1]


def _path(handler) -> str:
    """Chemin normalisé comme le fait le serveur Maya (sans requête ni « / » final)."""
    return handler.path.split("?")[0].rstrip("/")


def _block_text(block, key: str) -> str:
    """Le texte d'un bloc de contenu Anthropic ; un bloc mal formé est une erreur de saisie."""
    value = block.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"a {block.get('type')!r} block's {key} must be a string")
    return value


def _content_parts(content) -> tuple[str, str]:
    """(texte, raisonnement) d'un contenu Anthropic : une chaîne, ou des blocs text et thinking."""
    if content is None:
        return "", ""
    if isinstance(content, str):
        return content, ""
    if not isinstance(content, list):
        raise ValueError("a message's content must be a string or a list of blocks")
    text, thinking = [], []
    for block in content:
        if not isinstance(block, dict):
            raise ValueError("each content block must be an object")
        kind = block.get("type")
        if kind == "text":
            text.append(_block_text(block, "text"))
        elif kind == "thinking":
            thinking.append(_block_text(block, "thinking"))
        # tout autre bloc (appel, résultat, image, document) n'est pas compté ici
    return "".join(text), "".join(thinking)


def _system_text(system) -> str:
    """Le préfixe système d'une requête Anthropic : une chaîne, ou une liste de blocs text."""
    if system is None:
        return ""
    if isinstance(system, str):
        return system
    if not isinstance(system, list):
        raise ValueError("`system` must be a string or a list of text blocks")
    parts = []
    for block in system:
        if not isinstance(block, dict) or block.get("type", "text") != "text":
            raise ValueError("each `system` block must be a text block")
        parts.append(_block_text(block, "text"))
    return "\n\n".join(parts)


def _count_chat(req) -> dict:
    """La requête Anthropic de lanceur/voice_context.py et gateway_chat_adapters.local_context
    traduite en chat OpenAI pour Service.count_tokens (aucune mutation de l'entrée)."""
    if not isinstance(req, dict):
        raise ValueError("the request body must be a JSON object")
    messages = req.get("messages")
    if messages is None:
        messages = []
    if not isinstance(messages, list):
        raise ValueError("`messages` must be a list of messages")
    chat_messages = []
    system = _system_text(req.get("system"))
    if system.strip():
        chat_messages.append({"role": "system", "content": system})   # système séparé, en tête
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise ValueError(f"`messages[{index}]` must be an object")
        role = message.get("role")
        if not isinstance(role, str) or not role.strip():
            raise ValueError(f"`messages[{index}]` needs a role")
        text, thinking = _content_parts(message.get("content"))
        item = {"role": role, "content": text}
        if thinking:
            item["reasoning_content"] = thinking
        chat_messages.append(item)
    chat = {"messages": chat_messages}
    effort = req.get("output_config", {}).get("effort") if isinstance(req.get("output_config"), dict) else None
    thinking = req.get("thinking")
    if isinstance(thinking, dict) and thinking.get("type") == "disabled":
        chat["reasoning_effort"] = "none"
        chat["chat_template_kwargs"] = {"enable_thinking": False}
    elif isinstance(effort, str) and effort.strip():
        chat["reasoning_effort"] = effort.strip()                      # niveau demandé conservé
    return chat


def _error(message: str) -> dict:
    return {"error": {"type": "invalid_request_error", "message": message}}


def _wrap_make_handler(make_handler, bad_body):
    """Décore make_handler(svc) : liste blanche de routes et /api/health enrichi."""

    def make_kiara_handler(svc):
        Base = make_handler(svc)

        class KiaraHandler(Base):                     # sous-classe du handler rendu par Maya
            _health_reply = False

            def _json(self, code, obj):               # enrichit la réponse de santé uniquement
                if self._health_reply and code == 200 and isinstance(obj, dict):
                    alive = getattr(svc.engine, "alive", None)
                    loaded = (bool(alive()) if callable(alive) else True) and \
                        not bool(getattr(svc, "unloaded", False))
                    obj = {**obj, "service": "maya", "family": "nemochonk", "loaded": loaded}
                super()._json(code, obj)

            def do_GET(self):                         # page native et moniteur ; pas de routes admin
                path = _path(self)
                if path not in GET_ALLOWED and not path.startswith(GET_ASSET_PREFIXES):
                    return self._json(404, {"error": {"message": "not found"}})
                if path == "/api/health":             # même contrôle et réponse Maya que /health
                    saved = self.path
                    self.path = "/health"
                    self._health_reply = True
                    try:
                        return super().do_GET()
                    finally:
                        self.path = saved
                        self._health_reply = False
                if path == "/health":
                    self._health_reply = True
                    try:
                        return super().do_GET()       # contrôles et réponse Maya, puis _json enrichi
                    finally:
                        self._health_reply = False
                return super().do_GET()

            def _count_tokens(self):                  # /v1/messages/count_tokens : même corps, mêmes protections
                if not self._authorized() or self._foreign_page():
                    return
                try:
                    body = self._body()
                except bad_body as e:                  # taille ou forme du corps : le statut de Maya
                    return self._fail(e.status, "invalid_request_error", str(e))
                try:
                    req = json.loads(body or b"{}")
                except ValueError:
                    return self._json(400, _error("the request body is not valid JSON"))
                try:
                    chat = _count_chat(req)
                    tokens = svc.count_tokens(chat)["tokens"] if chat["messages"] else 0
                    if type(tokens) is not int or tokens < 0:
                        raise ValueError("the prompt could not be counted")
                except ValueError as e:
                    return self._json(400, _error(str(e)))
                except (KeyError, TypeError, AttributeError, IndexError):
                    return self._json(400, _error("the request is malformed"))
                except Exception:                     # gabarit ou moteur indisponible : 500 sans détail interne
                    return self._json(500, _error("the prompt could not be counted"))
                return self._json(200, {"input_tokens": tokens})

            def do_POST(self):                        # seules les routes d'inférence passent
                if _path(self) not in POST_ALLOWED:
                    return self._json(404, {"error": {"message": "not found"}})
                if _path(self) == "/v1/messages/count_tokens":
                    return self._count_tokens()
                return super().do_POST()

            def do_DELETE(self):                      # suppression toujours refusée
                return self._json(404, {"error": {"message": "not found"}})

        return KiaraHandler

    return make_kiara_handler


def main() -> int:
    _clean_argv()
    if MAYA_ROOT not in sys.path:
        sys.path.insert(0, MAYA_ROOT)
    import serve.server as maya                      # noqa: E402 - après sys.path

    maya.make_handler = _wrap_make_handler(maya.make_handler, maya.BadBody)
    return maya.main()


if __name__ == "__main__":
    sys.exit(main())
