"""Outils du chat écrit sur le portail privé, exécutés dans le périmètre Kiara."""
import datetime
import json
import secrets
import threading
import time
from contextlib import nullcontext

from assistant_commands import INSTRUCTIONS, OPERATIONS, WRITES, check_intent, item, oral_result, reminder_schedule
from hermes_tools import FredTools, TOOLS
from memory_service import memories
from written_turns import ensure_scope
from workspace_types import Conflict, Denied


TOOLS_BY_NAME = {tool["name"]: tool for tool in TOOLS}
ACTIONS = {
    "memory_add": "Enregistrer un souvenir", "memory_update": "Modifier le souvenir",
    "memory_forget": "Oublier le souvenir", "note_create": "Créer une note",
    "reminder_create": "Programmer le rappel", "reminder_update": "Modifier le rappel",
    "reminder_cancel": "Annuler le rappel", "brief_refresh": "Actualiser le bilan",
    "fred_planning_propose": "Enregistrer une proposition de planning",
}
LABELS = {"text": "Texte", "at": "Échéance", "timezone": "Fuseau horaire", "repeat": "Récurrence",
          "title": "Titre", "id": "Élément", "revision": "Révision", "category": "Catégorie",
          "scope": "Portée", "intention": "Intention", "operations": "Modifications", "enabled": "Activé"}


class PortalApprovals:
    """An approval belongs to one live, authenticated turn. A restart expires it."""
    def __init__(self):
        self.condition = threading.Condition()
        self.pending = {}

    def reconcile(self, owner, conversation, turn):
        with self.condition:
            entry = self.pending.get((owner, conversation, turn))
            if entry and entry["decision"] is None and time.monotonic() < entry["deadline"]:
                status = {"conversation_id": conversation, "request_id": turn, "status": "waiting_for_approval",
                          "approval": dict(entry["approval"])}
            else:
                return None
        if entry["valid"]():
            return status

    def decide(self, owner, value, turn):
        if value.get("decision") not in ("once", "deny") or not isinstance(turn, str):
            raise ValueError("Décision invalide.")
        with self.condition:
            conversation = value.get("conversation_id")
            if not isinstance(conversation, str):
                raise ValueError("Conversation invalide.")
            entry = self.pending.get((owner, conversation, turn))
            if (not entry or entry["decision"] is not None or time.monotonic() >= entry["deadline"]
                    or value.get("request_id") != entry["approval"]["request_id"]):
                raise Conflict("Cette demande d’accord a expiré ou a déjà reçu une réponse.")
            entry["decision"] = value["decision"]
            self.condition.notify_all()
        return {"ok": True}

    def ask(self, key, description, emit, valid, heartbeat):
        approval = {"request_id": secrets.token_hex(24), "description": description,
                    "expires_epoch": time.time() + 120}
        entry = {"approval": approval, "decision": None, "deadline": time.monotonic() + 120, "valid": valid}
        with self.condition:
            if key in self.pending:
                raise Conflict("Une demande d’accord est déjà en cours.")
            self.pending[key] = entry
        try:
            emit({"hermes_approval": approval})
            while valid():
                with self.condition:
                    remaining = entry["deadline"] - time.monotonic()
                    if remaining <= 0:
                        return False
                    if entry["decision"] is not None:
                        return entry["decision"] == "once"
                    self.condition.wait(min(1, remaining))
                heartbeat()
            raise Denied("Conversation arrêtée ou accès désactivé.")
        finally:
            with self.condition:
                self.pending.pop(key, None)


def prepare(body, *, local=True):
    day = datetime.datetime.now().astimezone().isoformat(timespec="minutes")
    instruction = (INSTRUCTIONS + " Date et heure actuelles : " + day +
                   ". Utilise les outils Kiara pour agir. Le portail présente lui-même la demande "
                   "d’accord avant chaque écriture. Pour reminder_create, fournis text (libellé), at "
                   "(date et heure ISO) et timezone (fuseau IANA). Si la date ou la cible est ambiguë, demande une précision.")
    messages = list(body["messages"])
    if messages and messages[0]["role"] == "system" and isinstance(messages[0]["content"], str):
        messages[0] = {**messages[0], "content": messages[0]["content"] + "\n" + instruction}
    else:
        messages.insert(0, {"role": "system", "content": instruction})
    return {**body, "messages": messages,
            "parallel_tool_calls": False, "tools": [{"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["inputSchema"]}}
                for t in TOOLS if local or t["name"] == "fred_assistant"]}


def proposed_action(store, owner, context, name, args):
    operation = args.get("operation") if name == "fred_assistant" else name
    if name == "fred_assistant":
        if not isinstance(operation, str) or operation not in OPERATIONS:
            raise ValueError("Commande Kiara inconnue.")
        check_intent(operation, context["user_request"])
    if operation not in WRITES and operation != "fred_planning_propose":
        return None
    if operation in ("reminder_create", "reminder_update"):
        if "title" in args:
            title = args.pop("title")
            if "text" in args and args["text"] != title:
                raise ValueError("Précisez le texte du rappel.")
            args["text"] = title
        args.setdefault("timezone", "Europe/Paris")
        # Validate before asking, then validate again inside the domain transaction.
        reminder_schedule(args, time.time())
    lines = [ACTIONS[operation] + " ?"]
    project = context.get("project_id")
    if operation in ("reminder_update", "reminder_cancel", "memory_update", "memory_forget"):
        with store.workspace.db() as db:
            if operation.startswith("reminder"):
                old = item(db, owner, args.get("id"), "reminder", project)
                previous_text = old["payload"]["text"]
            else:
                old = next((m for m in memories(db, owner, project) if m["id"] == args.get("id")), None)
                if not old:
                    raise Denied("Souvenir absent de cet espace.")
                previous_text = old["text"]
            if args.get("revision") != old["revision"]:
                raise Conflict("Cet élément a changé. Rechargez avant de réessayer.")
            lines.append("Actuellement : " + previous_text)
    for field, value in args.items():
        if field in ("operation", "kind"):
            continue
        lines.append(LABELS.get(field, field) + " : " + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)))
    return "\n".join(lines)


def read_generation(response, emit, valid, progress):
    """Assemble one tool call only after the backend explicitly finishes it."""
    call = {"name": "", "arguments": ""}
    finish = None
    while valid():
        line = response.readline(2 * 1024 * 1024)
        if not line:
            break
        if not line.startswith(b"data:"):
            continue
        raw = line[5:].strip()
        if raw == b"[DONE]":
            if finish == "tool_calls" and call["name"] in TOOLS_BY_NAME:
                return call
            if finish in ("stop", "length") and not call["name"] and not call["arguments"]:
                return None
            break
        frame = json.loads(raw)
        if not isinstance(frame, dict) or frame.get("error"):
            raise ValueError("La génération a été interrompue.")
        progress(frame)
        for choice in frame.get("choices", []):
            if choice.get("index", 0) != 0:
                raise ValueError("Réponse multiple inattendue.")
            delta = choice.get("delta") or {}
            for fragment in delta.get("tool_calls", []):
                if fragment.get("index", 0) != 0:
                    raise ValueError("Une seule action est permise à la fois.")
                function = fragment.get("function") or {}
                for field in call:
                    call[field] += function.get(field) or ""
                if len(call["name"]) > 80 or len(call["arguments"]) > 24576:
                    raise ValueError("Commande Kiara trop volumineuse.")
            if delta.get("content") or delta.get("reasoning_content"):
                emit({"choices": [{"index": 0, "delta": {k: delta[k] for k in ("content", "reasoning_content") if k in delta}}]})
            if choice.get("finish_reason"):
                finish = choice["finish_reason"]
    raise ValueError("Action interrompue avant sa confirmation par le moteur.")


def run(store, owner, context, body, first, followup, emit, valid, heartbeat, progress):
    tools = FredTools(store.workspace, lambda who, ctx: who == owner and valid())
    key = owner, context["conversation_id"], context["request_id"]
    current = nullcontext(first)
    for _ in range(6):
        with current as response:
            call = read_generation(response, emit, valid, progress)
        if call is None:
            return
        name = call["name"]
        if not any(t["function"]["name"] == name for t in body["tools"]):
            raise Denied("Outil indisponible pour ce modèle.")
        args = json.loads(call["arguments"])
        schema = TOOLS_BY_NAME[name]["inputSchema"]
        if (not isinstance(args, dict) or set(args) - schema["properties"].keys()
                or not set(schema["required"]).issubset(args)):
            raise ValueError("Paramètres de commande invalides.")
        def in_scope():
            if not valid():
                return False
            if context.get("project_id") or context.get("document_id"):
                ensure_scope(store.workspace, owner, context)
            return True
        if not in_scope():
            raise Denied("Accès désactivé.")
        description = proposed_action(store, owner, context, name, args)
        if description and not store.portal_approvals.ask(key, description, emit, in_scope, heartbeat):
            emit({"choices": [{"delta": {"content": "Action non autorisée. Aucune modification enregistrée."}}]})
            return
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": args}}
        if not valid():
            raise Denied("Accès désactivé.")
        if description:
            # Serialize the last authorization check and the write with account revocation.
            with store.lock:
                if not valid():
                    raise Denied("Accès désactivé.")
                result = tools.dispatch(owner, context, message).get("result", {})
        else:
            result = tools.dispatch(owner, context, message).get("result", {})
        if result.get("isError") is not False:
            raise ValueError("Kiara n’a pas pu effectuer cette action. Vérifiez les paramètres et le périmètre.")
        data = result["structuredContent"]["data"]
        if description:
            emit({"choices": [{"delta": {"content": data.get("message") or "Proposition enregistrée."}}]})
            return
        if not valid():
            raise Denied("Accès désactivé.")
        if followup is None:
            # Keep the result of a private lookup on the Kiara server.
            emit({"choices": [{"delta": {"content": oral_result(data, args["operation"])}}]})
            return
        if context.get("sources"):
            emit({"workspace_sources": context["sources"]})
        ticket = secrets.token_hex(12)
        body["messages"].extend([
            {"role": "assistant", "content": None, "tool_calls": [{"id": ticket, "type": "function", "function": call}]},
            {"role": "tool", "tool_call_id": ticket, "content": json.dumps(result["structuredContent"], ensure_ascii=False)},
        ])
        current = followup(body)
    raise ValueError("La demande dépasse le nombre d’actions autorisées pour cette réponse.")
