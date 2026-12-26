"""Recette en console de l'API native. Ne modifie ni Workspace ni le Bureau."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "client-qwen"), str(ROOT / "shared")]
import app_integrations
import client
from corpus import Corpus

EXE_SHA256 = "0cdf1fac4df2697fee155a193063796b4c5fa95ab52afa68599c948c88f3482e"
MODEL = "fred-qwen"
TOOL = "recette_consulter_affaire"
RULES = [{"action": "*", "resource": "*", "effect": "deny"},
         {"action": TOOL, "resource": "*", "effect": "allow"}]


@contextmanager
def relay(remote, password, calls, corpus, search_key):
    class Inference(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            search = self.path == "/recette/recherche"
            if not search and self.path != "/v1/chat/completions":
                return self.send_error(404)
            if not secrets.compare_digest(self.headers.get("Authorization", ""), "Bearer " + (search_key if search else password)):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
            except ValueError:
                return self.send_error(400)
            if not 0 < length <= 10 * 1024 * 1024:
                return self.send_error(413)
            try:
                body = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeError):
                return self.send_error(400)
            if not isinstance(body, dict):
                return self.send_error(400)
            if search:
                if set(body) != {"query"} or not isinstance(body["query"], str) or not 1 <= len(body["query"]) <= 2000:
                    return self.send_error(400)
                data = json.dumps(corpus.search(body["query"]), ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if body.get("model") != MODEL or body.get("stream") is not True:
                return self.send_error(400)
            # Only the read-only fixture may be advertised to the model.
            if "tools" in body:
                body["tools"] = [t for t in body["tools"] if t.get("function", {}).get("name") == TOOL]
            started = time.monotonic()
            row = {"request": uuid.uuid4().hex, "tool_offered": bool(body.get("tools")), "tool_result": any(
                m.get("role") == "tool" and "ORME-714" in str(m.get("content")) for m in body["messages"])}
            calls.append(row)
            try:
                with remote.open(self.path, json.dumps(body).encode(), request_id=row["request"], timeout=120) as response:
                    self.send_response(200)
                    self.send_header("Content-Type", response.headers.get_content_type())
                    self.end_headers()
                    for line in response:
                        if line.startswith(b"data:") and line.strip() != b"data: [DONE]":
                            frame = json.loads(line[5:])
                            for choice in frame.get("choices", []):
                                delta = choice.get("delta", {})
                                if delta.get("content") or delta.get("tool_calls"):
                                    row.setdefault("first_delta_seconds", round(time.monotonic() - started, 2))
                        self.wfile.write(line)
                        self.wfile.flush()
            except urllib.error.HTTPError as error:
                row["http_error"] = error.code
                print("Passerelle:", error.code, flush=True)
                self.send_error(error.code)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                row["disconnected"] = True
            finally:
                row["seconds"] = round(time.monotonic() - started, 2)

    with ThreadingHTTPServer(("127.0.0.1", 0), Inference) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()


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


def check_cancel(request, path, calls, remote, observe_slots):
    def active_slots():
        with urllib.request.urlopen("http://127.0.0.1:8080/slots", timeout=3) as response:
            return {row["id"] for row in json.load(response) if row.get("is_processing")}

    before = len(calls)
    if observe_slots and active_slots():
        raise RuntimeError("Mesure d'annulation ambiguë : moteur déjà occupé")
    request(path + "/prompt", {"text": "Écris les nombres de 1 à 2000 en toutes lettres, chacun sur sa ligne."})
    deadline = time.monotonic() + 60
    while len(calls) == before or not (active_slots() if observe_slots else "first_delta_seconds" in calls[-1]):
        if time.monotonic() >= deadline:
            request(path + "/interrupt", {})
            if len(calls) > before:
                with remote.open("/v1/cancel", b"{}", request_id=calls[-1]["request"]) as response:
                    response.read()
            raise RuntimeError("Aucun début de génération à interrompre")
        time.sleep(.2)
    own = calls[-1]
    slots = active_slots() if observe_slots else set()
    request(path + "/interrupt", {})
    with remote.open("/v1/cancel", b"{}", request_id=own["request"]) as response:
        response.read()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        idle = not observe_slots or (len(slots) == 1 and slots.isdisjoint(active_slots()))
        if idle and request(path)["data"].get("outcome") == "interrupted" and "seconds" in own:
            print("Tour interrompu" + (" et emplacement Basalt libéré." if observe_slots else "."))
            return
        time.sleep(.15)
    raise RuntimeError("Fin du flux, état interrompu ou libération du moteur non confirmé")


def qualify(exe, root, api, key, catalog, calls, corpus, search_key, remote, observe_slots):
    password = secrets.token_urlsafe(32)
    env = environment(root, password)
    config = {"permissions": RULES, "model": f"{app_integrations.PROVIDER}/{MODEL}",
              "mcp": {"servers": {"recette": {"type": "local", "codemode": False, "environment": {
                  "RECETTE_KEY": search_key, "RECETTE_URL": api.removesuffix("/v1") + "/recette/recherche"}, "command": [
                  sys.executable, "-IB", "-X", "utf8", str(Path(__file__).with_name("fixture_mcp.py"))]}}}}
    folder = root / "config" / "opencode"
    folder.mkdir()
    (folder / "opencode.json").write_text(app_integrations.opencode_text(
        json.dumps(config), api, key, MODEL, catalog), encoding="utf-8")
    auth = "Basic " + base64.b64encode(("opencode:" + password).encode()).decode()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), client.NoRedirect())

    def request(path, body=None, authenticated=True, timeout=10):
        headers = {"Content-Type": "application/json"}
        if authenticated:
            headers["Authorization"] = auth
        req = urllib.request.Request(f"http://127.0.0.1:{port}" + path,
                                     None if body is None else json.dumps(body).encode(), headers)
        with opener.open(req, timeout=timeout) as response:
            return json.loads(response.read() or b"null")

    work = root / "affaire-fictive"
    work.mkdir()
    process = subprocess.Popen([exe, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
                               cwd=work, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 40
        while True:
            try:
                request("/api/config")
                break
            except urllib.error.URLError:
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError("Démarrage du serveur OpenCode impossible")
                time.sleep(.25)
        try:
            request("/api/config", authenticated=False)
        except urllib.error.HTTPError as error:
            if error.code != 401:
                raise
        else:
            raise RuntimeError("API locale accessible sans authentification")
        model = {"providerID": app_integrations.PROVIDER, "id": MODEL}
        session = request("/api/session", {"model": model, "permissions": RULES, "title": "Recette Kiara",
                          "metadata": {"kiaraConversation": corpus.conversation}})["data"]
        path = "/api/session/" + session["id"]
        turn = {"id": "msg_" + uuid.uuid4().hex, "text": "Recherche le mot décision avec l'outil recette_consulter_affaire. "
                "Réponds avec la décision, la référence et la révision de la source."}
        request(path + "/prompt", turn)
        request("/api/experimental/session/" + session["id"] + "/wait", {}, timeout=180)
        messages = request(path + "/message")["data"]
        answers = [m for m in messages if m["type"] == "assistant"]
        visible = " ".join(part.get("text", "") for answer in answers for part in answer.get("content", [])
                           if part.get("type") == "text")
        request(path + "/prompt", turn)
        replay = request(path + "/message")["data"]
        if sum(m["id"] == turn["id"] for m in replay) != 1:
            raise RuntimeError("Rejeu du message non idempotent")
        if not any(row["tool_result"] for row in calls) or not all(v in visible for v in ("ORME-714", "REC-17", "3")):
            raise RuntimeError("Réponse ou source fictive non confirmée")
        corpus.verify_history(turn["text"], visible)
        print("API authentifiée, recherche Workspace, révision, historique et refus entre comptes vérifiés.")
        check_cancel(request, path, calls, remote, observe_slots)
    finally:
        if process.poll() is None:
            subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           capture_output=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--temp", type=Path, default=Path("D:/temp"))
    parser.add_argument("--observer-basalt-local", action="store_true", help="Mesurer /slots sur le poste serveur")
    args = parser.parse_args()
    with args.executable.open("rb") as binary:
        if hashlib.file_digest(binary, "sha256").hexdigest() != EXE_SHA256:
            raise SystemExit("Binaire différent du candidat Windows x64 2.6.7")
    profile = client.read_relay_profile()
    if str(profile.get("client_name", "")).casefold() != "fred":
        raise SystemExit("Le profil actif du relais doit être celui de Fred")
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    calls = []
    try:
        with remote.open("/v1/models") as response:
            catalog = json.load(response)
        local = next(item for item in catalog["data"] if item["id"] == MODEL and item.get("available"))
        print("Modèle via HTTPS:", local["name"], flush=True)
        key = secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory(prefix="kiara-oc-", dir=args.temp) as temporary:
            corpus = Corpus(Path(temporary) / "workspace")
            search_key = secrets.token_urlsafe(32)
            try:
                with relay(remote, key, calls, corpus, search_key) as api:
                    qualify(args.executable.resolve(), Path(temporary), api, key, catalog, calls, corpus, search_key,
                            remote, args.observer_basalt_local)
            finally:
                corpus.store.shutdown()
    finally:
        remote.close()
        print("Appels d'inférence:", json.dumps(calls))
