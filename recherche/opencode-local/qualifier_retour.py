"""Bascule réversible du relais Bureau, profil et stockage jetables, inférence simulée."""
import argparse
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "client-qwen"), str(ROOT / "shared"), str(ROOT / "lanceur")]
import client
import history_pages
from hermes_conversations import HermesConversations
from remote import AccessStore
from test_hermes_conversations import Accounts, Service
from wireguard_access import WireGuardAccess


class Reply(io.BytesIO):
    status = 200

    @classmethod
    def json(cls, value):
        return cls(json.dumps(value).encode())


def check(executable, root):
    fixture = AccessStore(root / "serveur")
    fixture.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
    access = fixture.issue("Recette bascule")
    owner = access["id"]
    wg = WireGuardAccess(fixture, fixture.home)
    wg.configure({"public_host": "127.0.0.1", "listen_port": 51820})
    profile = {**wg.new_peer(access), "model": "fred-qwen", "local_routes": []}
    store = fixture.workspace
    upstream = Service()
    hermes = HermesConversations(fixture, Accounts(), upstream)
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    remote.connected = True
    project = store.action(owner, {"action": "project_create", "title": "Bascule fictive"})["id"]
    store.action(owner, {"action": "document_create", "project": project,
                         "title": "PV recette", "text": "Code recette PIN-317."})
    reference = store.action(owner, {"action": "search", "project": project,
                                    "query": "Code recette PIN-317"})["sources"][0]["source_id"]
    native_calls = []

    def transport(path, data=None, request_id=None, **options):
        body = json.loads(data) if data else None
        if path == history_pages.ROUTE:
            return Reply.json(history_pages.dispatch(store, owner, body))
        if path == "/v1/workspace/action":
            return Reply.json(store.action(owner, body))
        if path == "/v1/models":
            return Reply.json({"data": [{"id": "fred-qwen", "available": True}]})
        if path == "/v1/chat/completions" and "turn_id" in body:
            return Reply(b"".join(hermes.stream(owner, body, request_id, body["conversation_id"],
                                                body.get("project_id"))))
        if path == "/v1/chat/completions":
            evidence = json.dumps(body["messages"], ensure_ascii=False)
            assert reference in evidence and "PIN-317" in evidence, "La source manque dans le contexte."
            native_calls.append(request_id)
            events = [{"choices": [{"index": 0, "delta": {"role": "assistant", "content": "PIN-317, source " + reference}}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
            return Reply(b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in events)
                         + b"data: [DONE]\n\n")
        raise AssertionError("Transport de recette inconnu : " + path)

    @contextmanager
    def relay(native):
        identity = client.settings_path(profile).stem
        with patch.dict(os.environ, {"KIARA_OPENCODE_PROFILE": identity if native else "",
                                     "KIARA_OPENCODE_EXE": str(executable), "KIARA_OPENCODE_MODE": "assistant"}):
            token = secrets.token_urlsafe(32)
            server = client.serve_local(remote, token, 0, managed=True)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()

            def request(path, body=None, turn=None):
                headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
                if turn:
                    headers["X-Qwen-Request"] = turn
                req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}" + path,
                                             None if body is None else json.dumps(body).encode(), headers)
                with urllib.request.urlopen(req, timeout=100) as response:
                    if path == "/v1/chat/completions":
                        assert (response.headers.get("X-Kiara-Conversation-Engine") == "opencode-local") == native
                        frames = [line[6:].strip() for line in response if line.startswith(b"data: ")]
                        events = [json.loads(frame) for frame in frames if frame != b"[DONE]"]
                        assert not [event["error"] for event in events if "error" in event], events
                        assert frames[-1] == b"[DONE]"
                        return events
                    return json.load(response)
            try:
                yield request
            finally:
                server.shutdown()
                worker.join()
                server.server_close()

    def turn_body(thread, text):
        return {"model": "fred-qwen", "stream": True, "conversation_id": thread, "turn_id": secrets.token_hex(16),
                "project_id": project, "reasoning_effort": "none", "messages": [{"role": "user", "content": text}]}

    old = turn_body("ancien", "Rappelle le code du procès-verbal.")
    new = turn_body("nouveau", "Code recette PIN-317")
    history = {"currentId": "ancien", "conversations": [
        {"id": thread, "title": thread.capitalize(), "project_id": project, "messages": []}
        for thread in ("ancien", "nouveau")]}
    store.history_write(owner, {"history": history, "revision": 0, "reset_id": history_pages.HISTORY_RESET_ID})
    try:
        with patch.object(remote, "open", transport):
            with relay(False) as request:
                upstream.output = "Réponse historique du procès-verbal."
                request("/v1/chat/completions", old, old["turn_id"])
                first = request("/client/history/sync", {})
                assert first["history"]["conversations"][0]["messages"][-1]["content"] == upstream.output
            with relay(True) as request:
                reopened = request("/client/history/sync", {})
                assert reopened["history"] == first["history"]
                events = request("/v1/chat/completions", new, new["turn_id"])
                assert any(source["source_id"] == reference for event in events for source in event.get("workspace_sources", []))
                final = next(event["hermes_answer"]["text"] for event in events if event.get("hermes_answer", {}).get("final"))
                assert reference in final
                visible = reopened["history"]
                visible["currentId"] = "nouveau"
                visible["conversations"][1]["messages"] = [
                    {**new["messages"][0], "turn_id": new["turn_id"]},
                    {"role": "assistant", "content": final, "turn_id": new["turn_id"]}]
                request("/client/history", {"history": visible, "revision": reopened["revision"]})
                assert request("/client/history/flush", {})["server_synced"]
            with relay(False) as request:
                assert request("/client/history/sync", {})["history"] == visible
                source = request("/v1/workspace/action", {"action": "source_get", "source_id": reference})
                assert source["revision"] == 1
                follow = turn_body("nouveau", "Confirme la reprise après retour.")
                follow["messages"] = [{k: row[k] for k in ("role", "content")}
                                      for row in visible["conversations"][1]["messages"]] + follow["messages"]
                upstream.output = "Reprise confirmée dans le même fil."
                request("/v1/chat/completions", follow, follow["turn_id"])
                after = request("/client/history/sync", {})["history"]
                assert after["conversations"][0] == first["history"]["conversations"][0]
                rows = after["conversations"][1]["messages"]
                assert len(rows) == 4 and rows[-1]["content"] == upstream.output
            with relay(True) as request:
                assert request("/client/history/sync", {})["history"] == after
                receipt = request("/v1/agent/action", {"action": "reconcile", "conversation_id": "nouveau",
                                  "request_id": new["turn_id"]}, new["turn_id"])
                assert receipt["text"] == final and any(s["source_id"] == reference for s in receipt["sources"])
                calls_before = len(native_calls)
                try:
                    request("/v1/chat/completions", new, new["turn_id"])
                except urllib.error.HTTPError as error:
                    with error:
                        assert error.code == 409
                else:
                    raise AssertionError("Le rejeu a été accepté.")
                assert len(native_calls) == calls_before and request("/client/history/sync", {})["history"] == after
        print("Deux fils et trois tours conservés après retour à Hermes et réactivation d'OpenCode. "
              "Référence résolue et reprise sans doublon.")
    finally:
        remote.close()
        hermes.close()
        store.shutdown()
        fixture.voice.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="D:/temp", prefix="bascule-bureau-") as directory:
        root = Path(directory)
        with patch.dict(os.environ, {"LOCALAPPDATA": str(root), "APPDATA": str(root)}):
            check(args.executable.resolve(), root)
