"""Opt-in native Conversations engine supervised by the managed Kiara relay."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import app_integrations
from desktop_browser import DesktopBrowser
from kiara_shared.request_ids import validate_request_id
from opencode_turn import MODEL, Turn, sources_accessible
from opencode_note import SharedNote
from opencode_receipts import Receipts
from opencode_process import owned_process

EXE_SHA256 = "0cdf1fac4df2697fee155a193063796b4c5fa95ab52afa68599c948c88f3482e"


def for_profile(remote, profile_path, protect):
    if sys.platform != "win32":
        return None
    selected = os.environ.get("KIARA_OPENCODE_PROFILE")
    exe = Path(sys.executable).with_name("opencode.exe")
    mode = "assistant"
    if selected is not None:
        if selected != profile_path.stem:
            return None
        exe = Path(os.environ.get("KIARA_OPENCODE_EXE", exe))
        mode = os.environ.get("KIARA_OPENCODE_MODE", mode)
    elif os.environ.get("KIARA_DESKTOP_RECIPE") == "1" or not getattr(sys, "frozen", False) or not exe.is_file():
        return None
    engine = DesktopEngine(remote, exe, profile_path, mode)
    engine.receipts = Receipts(profile_path.with_suffix(".opencode.sqlite3"), protect)
    home = os.environ.get("USERPROFILE") or os.environ.get("HOME") or str(profile_path.parent)
    engine.browser = DesktopBrowser(
        Path(sys.executable).parent,
        profile_path.parent / (profile_path.stem + ".navigateur"),
        Path(home) / "Downloads" / "Kiara" / profile_path.stem,
        remote=remote)
    engine.browser.tunnel = getattr(remote, "browser_tunnel", None)
    # L'installeur léger peut omettre le navigateur : il est alors téléchargé à
    # la première ouverture, à condition d'un relais et d'un Bureau compilé.
    if not engine.browser.installed() and not (
            getattr(sys, "frozen", False) and callable(getattr(remote, "open", None))):
        engine.browser = None
    return engine


def eligible(body):
    if (body.get("model") != MODEL or body.get("stream") is not True or not body.get("turn_id")
            or not body.get("conversation_id") or set(body) - {"model", "stream", "messages", "turn_id",
            "conversation_id", "history_revision", "project_id", "document_id", "reasoning_effort",
            "chat_template_kwargs", "assistant_id"}):
        return False
    rows = body.get("messages")
    plain = (isinstance(rows, list) and bool(rows) and all(isinstance(m, dict)
            and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
            and "[[kiara-personal:" not in m["content"] for m in rows) and rows[-1]["role"] == "user")
    # Keep free-form image requests on the existing server router in this candidate.
    return plain and not re.search(r"\b(image|illustration|photo|photographie|dessin|picture|photograph)\b",
                                   rows[-1]["content"], re.I)


def environment(root, password):
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ComSpec", "PATHEXT") if k in os.environ}
    for key, name in {"HOME": "home", "USERPROFILE": "home", "OPENCODE_TEST_HOME": "home",
                      "APPDATA": "roaming", "LOCALAPPDATA": "local", "XDG_DATA_HOME": "data",
                      "XDG_CONFIG_HOME": "config", "XDG_CACHE_HOME": "cache", "XDG_STATE_HOME": "state",
                      "TEMP": "tmp", "TMP": "tmp"}.items():
        path = root / name
        path.mkdir(exist_ok=True)
        env[key] = str(path)
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    env["OPENCODE_PASSWORD"] = password
    return env


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


@contextmanager
def turn_directory(parent):
    root = Path(tempfile.mkdtemp(prefix="kiara-conversation-", dir=parent))
    try:
        yield root
    finally:
        # Windows can briefly retain a mapped Bun module after the job exits.
        deadline = time.monotonic() + 10
        while True:
            try:
                shutil.rmtree(root)
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.2)


def run_native(exe, root, turn, emit):
    password = secrets.token_urlsafe(32)
    env = environment(root, password)
    with turn.bridge() as (base, key, search_key):
        with turn.remote.open("/v1/models") as response:
            catalog = json.load(response)
        local = next((r for r in catalog.get("data", []) if r.get("id") == MODEL), {})
        turn.vision = local.get("capabilities", {}).get("vision") is True
        rules = [{"action": "*", "resource": "*", "effect": "deny"}]
        config = {"permissions": rules, "model": app_integrations.PROVIDER + "/" + MODEL}
        if turn.tool_names():
            rules.extend({"action": name, "resource": "*", "effect": "allow"} for name in turn.tool_names())
            config["mcp"] = {"servers": {"kiara": {"type": "remote", "url": base + "/mcp",
                             "headers": {"Authorization": "Bearer " + search_key}, "codemode": False}}}
        folder = root / "config" / "opencode"
        folder.mkdir()
        if turn.values.get("project_id"):
            turn.initial_sources = turn.search(turn.values["messages"][-1]["content"][:2000])
        rendered = json.loads(app_integrations.opencode_text(json.dumps(config), base + "/v1", key, MODEL, catalog))
        if turn.vision and (turn.window or turn.browser_available()):
            rendered["providers"][app_integrations.PROVIDER]["models"][MODEL]["capabilities"]["input"] = ["text", "image"]
        (folder / "opencode.json").write_text(json.dumps(rendered), encoding="utf-8")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        work = root / "session"
        work.mkdir()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        auth = "Basic " + base64.b64encode(("opencode:" + password).encode()).decode()

        def api(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/" + path,
                      None if body is None else json.dumps(body).encode(),
                      {"Content-Type": "application/json", "Authorization": auth})
            with opener.open(req, timeout=10) as response:
                return json.loads(response.read() or b"null")

        with owned_process(subprocess.Popen([exe, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
                              cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)) as child:
            try:
                started = time.monotonic()
                while not turn.stop.is_set():
                    try:
                        api("config")
                        break
                    except urllib.error.URLError:
                        if child.poll() is not None or time.monotonic() - started > 40:
                            raise ValueError("Le moteur de conversation n’a pas démarré. Relancez le Bureau.")
                        turn.stop.wait(.2)
                if turn.stop.is_set():
                    return
                session = api("session", {"permissions": rules, "model": {"id": MODEL,
                              "providerID": app_integrations.PROVIDER}, "metadata": {
                              "kiaraConversation": turn.values["conversation_id"], "kiaraTurn": turn.request}})["data"]
                path = "session/" + session["id"]
                turn.trace["session"] = session["id"]
                api(path + "/prompt", {"id": "msg_" + turn.request, "text": turn.values["messages"][-1]["content"]})
                previous = ""
                approval_sent = None
                last_operation = None
                while not turn.stop.is_set():
                    state = api(path)["data"].get("outcome")
                    messages = api(path + "/message")["data"]
                    answers = [m for m in messages if m["type"] == "assistant"]
                    text = "".join(p.get("text", "") for m in answers for p in m.get("content", [])
                                   if p.get("type") == "text")
                    with turn.lock:
                        sources = list(turn.sources.values())
                        queries = tuple(turn.queries)
                        approval = turn.approval
                        operation = turn.trace.get("operation")
                    if not approval and operation != last_operation:
                        names = {"rechercher": "Recherche dans le projet", "lire_note": "Lecture de la note",
                                 "modifier_note": "Modification de la note"}
                        if operation in names:
                            emit({"hermes_status": {"phase": "tool", "message": names[operation]}})
                        last_operation = operation
                    if turn.trace.get("blocked"):
                        raise ValueError("Le moteur répète la même action. Précisez votre demande avant de réessayer.")
                    if approval and approval["request_id"] != approval_sent:
                        emit({"hermes_approval": approval})
                        approval_sent = approval["request_id"]
                    if state in ("interrupted", "failed") or any(m.get("error") for m in answers):
                        raise ValueError("La conversation a été interrompue. Réessayez depuis le fil.")
                    if state == "succeeded":
                        if not text.strip() or not answers or answers[-1].get("finish") == "length":
                            raise ValueError("La réponse est incomplète. Vous pouvez la poursuivre dans le fil.")
                        if not sources_accessible(turn.remote, turn.values.get("project_id"),
                                                  turn.values.get("document_id"), queries, sources):
                            raise ValueError("Les passages consultés ne sont plus accessibles. Relancez la recherche.")
                        if turn.stop.is_set():
                            return
                        if sources:
                            emit({"workspace_sources": sources})
                        emit({"hermes_answer": {"text": text, "final": True}})
                        return
                    # Once protected context is involved, release its answer only
                    # after a fresh server authorization, including after tool waits.
                    if text != previous and not (queries or turn.values.get("project_id")):
                        emit({"hermes_answer": {"text": text, "final": False}})
                        previous = text
                    turn.stop.wait(.2)
                api(path + "/interrupt", {})
            except BaseException:
                turn.failed = not turn.stop.is_set()
                turn.cancel()
                raise


class DesktopEngine:
    def __init__(self, remote, exe, profile_path, mode):
        self.remote, self.exe, self.directory = remote, exe, profile_path.parent
        self.profile = profile_path.stem
        self.mode = mode
        self.lock = threading.Lock()
        self.note_lock = threading.Lock()
        self.active = {}
        self.closed = False
        self.receipts = None
        self.browser = None

    def reconcile(self, request, conversation):
        if not isinstance(request, str) or not isinstance(conversation, str):
            return None
        value = self.receipts.lookup(request, conversation) if self.receipts else None
        if not value:
            return None
        # A local recovery record is never an authorization to disclose an answer.
        with self.remote.open("/v1/models") as response:
            response.read()
        with self.lock:
            active = self.active.get(request)
        if active and active.values["conversation_id"] == conversation:
            with active.lock:
                if active.approval:
                    value.update(status="waiting_for_approval", approval=dict(active.approval))
        project = value.pop("project_id", None)
        document = value.pop("document_id", None)
        queries = value.pop("queries", [])
        if project or queries:
            if not sources_accessible(self.remote, project, document, queries, value.get("sources", [])):
                return {"conversation_id": conversation, "request_id": request, "status": "unavailable"}
        return value

    def decision(self, request, body):
        with self.lock:
            turn = self.active.get(request)
        if not turn or body.get("conversation_id") != turn.values["conversation_id"]:
            return None
        return turn.decide(body.get("request_id"), body.get("decision"))

    def cancel(self, request):
        with self.lock:
            turn = self.active.get(request)
        if turn:
            turn.cancel()
        return turn is not None

    def close(self):
        with self.lock:
            self.closed = True
            turns = list(self.active.values())
        for turn in turns:
            try:
                turn.cancel()
            except OSError:
                pass
        if self.browser:
            try:
                self.browser.close()
            except (OSError, ValueError):
                pass

    def serve(self, handler, body):
        request = handler.headers.get("X-Qwen-Request", "")
        try:
            validate_request_id(request)
            if request != body["turn_id"] or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", body["conversation_id"]):
                raise ValueError("Identifiant de conversation invalide.")
            if not self.exe.is_absolute() or not self.exe.is_file():
                raise ValueError("Le moteur local du Bureau est introuvable. Vérifiez son installation.")
            with self.exe.open("rb") as binary:
                if hashlib.file_digest(binary, "sha256").hexdigest() != EXE_SHA256:
                    raise ValueError("La version du moteur local ne correspond pas à celle du Bureau.")
        except (OSError, ValueError, TypeError) as error:
            return handler.reply(400, {"error": {"message": str(error)}})
        note = None
        window = None
        if self.mode in ("agent", "computer-use"):
            scope = hashlib.sha256(str(body.get("project_id") or "personnel").encode()).hexdigest()[:20]
            note = SharedNote(self.directory / f"note-kiara-{self.profile}-{scope}.txt", self.note_lock)
        if self.mode == "computer-use":
            from opencode_window import RehearsalWindow
            try:
                window = RehearsalWindow(int(os.environ["KIARA_TEST_WINDOW_PID"]), int(os.environ["KIARA_TEST_WINDOW_HANDLE"]))
            except (KeyError, ValueError):
                return handler.reply(409, {"error": {"message": "Ouvrez la fenêtre de recette avant de lancer ce mode."}})
        turn = Turn(self.remote, body, request, note, window, self.browser)
        with self.lock:
            if request in self.remote.cancelled_requests:
                turn.cancel()
                return handler.reply(409, {"error": {"code": "request_cancelled", "message": "Réponse arrêtée."}})
            if self.closed or request in self.active:
                turn.cancel()
                return handler.reply(409, {"error": {"message": "Cette demande est déjà en cours ou le Bureau se ferme."}})
            try:
                fresh = self.receipts.begin(body) if self.receipts else True
            except ValueError as error:
                turn.cancel()
                return handler.reply(409, {"error": {"message": str(error)}})
            if not fresh:
                turn.cancel()
                return handler.reply(409, {"error": {"message": "Cette demande a déjà été reçue. Rouvrez le fil pour retrouver son résultat."}})
            self.active[request] = turn

        def emit(event):
            final = event.get("hermes_answer", {})
            if final.get("final") and self.receipts:
                self.receipts.finish(request, "completed", {"text": final["text"], "sources": list(turn.sources.values()),
                    "project_id": body.get("project_id"), "document_id": body.get("document_id"),
                    "queries": list(turn.queries)})
            handler.wfile.write(b"data: " + json.dumps(event, ensure_ascii=False).encode() + b"\n\n")
            handler.wfile.flush()

        try:
            handler.send_response(200)
            handler.send_header("X-Kiara-Conversation-Engine", "opencode-local")
            handler.send_header("Content-Type", "text/event-stream")
            handler.send_header("Cache-Control", "no-store")
            handler.send_header("Connection", "close")
            handler.end_headers()
            emit({"hermes_status": {"phase": "working", "message": "Préparation de la réponse"}})
            with turn_directory(self.directory) as root:
                run_native(self.exe, root, turn, emit)
            if turn.stop.is_set():
                emit({"error": {"code": "request_cancelled", "message": "Réponse arrêtée."}})
            else:
                handler.wfile.write(b"data: [DONE]\n\n")
                handler.wfile.flush()
        except (OSError, ValueError, KeyError, TypeError) as error:
            message = str(error) if type(error) is ValueError else "Le moteur local a perdu la connexion. Réessayez depuis le fil."
            try:
                if turn.stop.is_set() and not turn.failed:
                    emit({"error": {"code": "request_cancelled", "message": "Réponse arrêtée."}})
                else:
                    emit({"error": {"code": "stream_interrupted", "message": message}})
            except OSError:
                pass
        finally:
            try:
                if self.receipts:
                    cancelled = turn.stop.is_set() and not turn.failed
                    self.receipts.finish(request, "cancelled" if cancelled else "interrupted")
                turn.cancel()
            finally:
                with self.lock:
                    self.active.pop(request, None)
