"""Entrée HTTP normale du relais géré, données fictives et inférence HTTPS de Fred."""
import argparse
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "client-qwen"), str(ROOT / "shared")]
import client
from corpus import Corpus


def run(exe):
    profile = client.read_relay_profile()
    if profile.get("client_name", "").casefold() != "fred":
        raise ValueError("Le profil actif doit être celui de Fred")
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    original = remote.open
    with tempfile.TemporaryDirectory(dir="D:/temp", prefix="bureau-opencode-") as directory:
        root = Path(directory)
        corpus = Corpus(root / "workspace")
        key = secrets.token_urlsafe(32)
        profile_path = root / client.settings_path(profile).name
        searches = []
        model_tools = []
        def transport(path, data=None, request_id=None, **options):
            if path == "/v1/workspace/action":
                command = json.loads(data)
                if command["action"] == "knowledge_search" and not command.get("project"):
                    return io.BytesIO(b'{"sources":[]}')
                assert command["project"] == corpus.project and command["action"] == "search"
                searches.append(command["query"])
                return io.BytesIO(json.dumps({"sources": corpus.search(command["query"])}).encode())
            if path not in ("/v1/models", "/v1/chat/completions", "/v1/cancel"):
                raise AssertionError("Route inattendue")
            if path == "/v1/chat/completions":
                payload = json.loads(data)
                assert "turn_id" not in payload and payload["model"] == "fred-qwen"
                model_tools.extend(call["function"]["name"] for message in payload["messages"]
                                   for call in message.get("tool_calls", []))
            return original(path, data, request_id, **options)

        with (patch.object(remote, "open", transport),
              patch.object(client, "settings_path", return_value=profile_path),
              patch.dict(os.environ, {"KIARA_OPENCODE_PROFILE": profile_path.stem, "KIARA_OPENCODE_EXE": str(exe),
                                      "KIARA_OPENCODE_MODE": "agent"})):
            server = client.serve_local(remote, key, 0, managed=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                turn = secrets.token_hex(16)
                question = "Recherche la décision approuvée avec l'outil kiara_rechercher, puis donne son code et la révision."
                values = {"turn_id": turn, "conversation_id": corpus.conversation, "project_id": corpus.project,
                          "model": "fred-qwen", "stream": True, "messages": [{"role": "user", "content": question}]}
                req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/v1/chat/completions",
                    json.dumps(values).encode(), {"Authorization": "Bearer " + key, "X-Qwen-Request": turn,
                                                "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as response:
                    frames = [line[6:].strip() for line in response if line.startswith(b"data: ")]
                events = [json.loads(frame) for frame in frames if frame != b"[DONE]"]
                errors = [event["error"] for event in events if "error" in event]
                assert not errors, errors
                assert frames[-1] == b"[DONE]" and "kiara_rechercher" in model_tools and len(searches) >= 2
                sources = [s for event in events for s in event.get("workspace_sources", [])]
                assert any(s["source_id"] == corpus.source["source_id"] and s["revision"] == 3 for s in sources)
                answer = next(e["hermes_answer"]["text"] for e in events if e.get("hermes_answer", {}).get("final"))
                assert "ORME-714" in answer and "FRENE-509" not in answer
                corpus.verify_history(question, answer)
                print("Relais géré, flux complet, recherche MCP, révision 3, reprise et isolement vérifiés.")
                origin = f"http://127.0.0.1:{server.server_port}"

                def post(path, body, request):
                    return urllib.request.urlopen(urllib.request.Request(origin + path, json.dumps(body).encode(),
                              {"Authorization": "Bearer " + key, "X-Qwen-Request": request,
                               "Content-Type": "application/json"}), timeout=180)

                with post("/v1/agent/action", {"action": "reconcile", "request_id": turn,
                          "conversation_id": corpus.conversation}, turn) as restored:
                    result = json.load(restored)
                    assert result["text"] == answer and result["sources"]

                note_turn = secrets.token_hex(16)
                note_body = {**values, "turn_id": note_turn, "project_id": None, "messages": [
                    {"role": "user", "content": "Lis le fichier de notes du poste, puis utilise modifier_note pour "
                     "remplacer son contenu par le texte exact RECETTE_NOTE_92. Attends mon accord."}]}
                approved = False
                with post("/v1/chat/completions", note_body, note_turn) as writing:
                    for line in writing:
                        if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                            continue
                        event = json.loads(line[6:])
                        assert not event.get("error"), event
                        if "hermes_approval" in event:
                            ticket = event["hermes_approval"]
                            assert "RECETTE_NOTE_92" in ticket["description"] and not list(root.glob("note-kiara-*.txt"))
                            with post("/v1/agent/action", {"action": "approval", "conversation_id": corpus.conversation,
                                      "request_id": ticket["request_id"], "decision": "once"}, note_turn) as decision:
                                assert json.load(decision)["accepted"]
                            approved = True
                assert approved and [p.read_text("utf-8").strip() for p in root.glob("note-kiara-*.txt")] == ["RECETTE_NOTE_92"]
                print("Récupération du tour et écriture autorisée de la note par le moteur réel vérifiées.")
                stop_turn = secrets.token_hex(16)
                with post("/v1/chat/completions", {**note_body, "turn_id": stop_turn}, stop_turn) as writing:
                    assert writing.headers.get("X-Kiara-Conversation-Engine") == "opencode-local"
                    with post("/v1/cancel", {}, stop_turn) as stopped:
                        assert json.load(stopped)["cancelled"]
                    assert b"request_cancelled" in writing.read()
                assert [p.read_text("utf-8").strip() for p in root.glob("note-kiara-*.txt")] == ["RECETTE_NOTE_92"]
                print("Arrêt nominatif vérifié avant toute écriture du tour suivant.")
            finally:
                server.shutdown()
                thread.join()
                server.server_close()
                corpus.store.shutdown()
                remote.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run(parser.parse_args().executable.resolve())
