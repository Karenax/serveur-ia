"""Retrait Hermes : OpenCode réel contre le serveur candidat local, compte jetable."""
import argparse
import base64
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
from assistant_commands import execute, model_history
from remote import AccessStore, serve_gateway

FORGOTTEN = "Je préfère les réponses courtes et jamais de listes."
PLACEHOLDER = "[Ancien souvenir oublié ou corrigé. Consulter les souvenirs actuels.]"


def key():
    return base64.b64encode(secrets.token_bytes(32)).decode()


def run(exe):
    with tempfile.TemporaryDirectory(dir="D:/temp", prefix="retrait-serveur-") as directory:
        root = Path(directory)
        store = AccessStore(root / "serveur")
        gateway = None
        gateway_thread = None
        remote = None
        server = None
        server_thread = None
        try:
            store.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
            access = store.issue("Compte de recette")
            other = store.issue("Second compte")
            identity = access["id"]
            project = None
            for owner, decision in [(identity, "ORME-714"), (other["id"], "FRENE-509")]:
                created = store.workspace.action(owner, {"action": "project_create",
                                            "title": "Affaire de recette"})["id"]
                doc = {"project": created, "title": "REC-17", "text": "Décision en attente"}
                document = store.workspace.action(owner, {"action": "document_create", **doc})["id"]
                for revision, text in [(1, "Décision en revue"), (2, "Décision approuvée : " + decision)]:
                    store.workspace.action(owner, {**doc, "action": "document_save", "id": document,
                                              "revision": revision, "text": text})
                if owner == identity:
                    project = created
            source = store.workspace.action(identity, {"action": "search", "project": project,
                                          "query": "décision approuvée"})["sources"][0]
            assert source["revision"] == 3, source

            # Mêmes règles actives que test_opencode_history : l'ancien souvenir est masqué.
            execute(store.workspace, identity, {"operation": "memory_add", "text": FORGOTTEN},
                    project=None, request_key=secrets.token_hex(16))
            memory = execute(store.workspace, identity, {"operation": "list"},
                             project=None, request_key=secrets.token_hex(16))["memories"][0]
            execute(store.workspace, identity, {"operation": "memory_forget", "id": memory["id"],
                    "revision": memory["revision"]}, project=None, request_key=secrets.token_hex(16))
            masked = model_history(store.workspace, identity, None, [
                {"role": "user", "content": FORGOTTEN}, {"role": "assistant", "content": "Bien reçu."}])
            assert masked[0]["content"] == PLACEHOLDER and FORGOTTEN not in json.dumps(masked, ensure_ascii=False)

            original_action = store.workspace.action
            searches = []

            def spy(owner, value, prepared=None):
                if isinstance(value, dict) and value.get("action") in ("search", "knowledge_search"):
                    searches.append((owner, value.get("project"), value.get("query")))
                return original_action(owner, value, prepared)

            store.workspace.action = spy
            gateway = serve_gateway(store, lambda: (8080, "Mistral-5-Nano-Uncensored-Basalt", ""), 0)
            gateway_thread = threading.Thread(target=gateway.serve_forever)
            gateway_thread.start()
            origin = f"http://127.0.0.1:{gateway.server_port}"

            profile = {"url": "wireguard://10.77.0.1:8766", "protocol": 3, "transport": "wireguard",
                       "token": access["token"], "client_name": "Compte de recette",
                       "wireguard": {"private_key": key(), "server_public_key": key(), "preshared_key": key(),
                                     "address": "10.77.0.2/32", "endpoint": "127.0.0.1:51820"}}
            profile_path = root / client.settings_path(profile).name
            remote = client.Remote(profile, opener=urllib.request.build_opener(
                urllib.request.ProxyHandler({}), client.NoRedirect()))
            remote.url = origin
            state = remote.check()
            assert state["connected"] and "fred-qwen" in state["models"], state.get("error")

            with (patch.object(client, "settings_path", return_value=profile_path),
                  patch.dict(os.environ, {"KIARA_OPENCODE_PROFILE": profile_path.stem,
                                          "KIARA_OPENCODE_EXE": str(exe), "KIARA_OPENCODE_MODE": "agent"})):
                local_key = secrets.token_urlsafe(32)
                server = client.serve_local(remote, local_key, 0, managed=True)
                server_thread = threading.Thread(target=server.serve_forever)
                server_thread.start()
                local = f"http://127.0.0.1:{server.server_port}"

                def post(path, body, request):
                    return urllib.request.urlopen(urllib.request.Request(local + path, json.dumps(body).encode(),
                              {"Authorization": "Bearer " + local_key, "X-Qwen-Request": request,
                               "Content-Type": "application/json"}), timeout=180)

                conversation = secrets.token_hex(16)
                turn = secrets.token_hex(16)
                question = "Recherche la décision approuvée avec l'outil kiara_rechercher, puis donne son code et la révision."
                values = {"turn_id": turn, "conversation_id": conversation, "project_id": project,
                          "model": "fred-qwen", "stream": True, "messages": [{"role": "user", "content": question}]}
                with post("/v1/chat/completions", values, turn) as response:
                    frames = [line[6:].strip() for line in response if line.startswith(b"data: ")]
                events = [json.loads(frame) for frame in frames if frame != b"[DONE]"]
                errors = [event["error"] for event in events if "error" in event]
                assert not errors, errors
                assert frames[-1] == b"[DONE]"
                sources = [s for event in events for s in event.get("workspace_sources", [])]
                assert any(s["source_id"] == source["source_id"] and s["revision"] == 3 for s in sources)
                answer = next(e["hermes_answer"]["text"] for e in events if e.get("hermes_answer", {}).get("final"))
                assert "ORME-714" in answer and "FRENE-509" not in answer
                assert any(owner == identity and value == project for owner, value, _ in searches), searches
                print("OpenCode réel, relais géré, outils projet, révision 3 et résultat exact vérifiés.")

                with post("/v1/agent/action", {"action": "reconcile", "request_id": turn,
                          "conversation_id": conversation}, turn) as restored:
                    result = json.load(restored)
                    assert result["text"] == answer and result["sources"]
                    assert any(s["revision"] == 3 for s in result["sources"])
                print("Reprise du tour et de ses sources par le serveur candidat vérifiée.")

                note_turn = secrets.token_hex(16)
                note_body = {**values, "turn_id": note_turn, "project_id": None, "messages": [
                    {"role": "user", "content": "Lis le fichier de notes du poste, puis utilise modifier_note pour "
                     "remplacer son contenu par le texte exact RECETTE_NOTE_92. Attends mon accord."}]}
                with post("/v1/chat/completions", note_body, note_turn) as writing:
                    assert writing.headers.get("X-Kiara-Conversation-Engine") == "opencode-local"
                    with post("/v1/cancel", {}, note_turn) as stopped:
                        assert json.load(stopped)["cancelled"]
                    assert b"request_cancelled" in writing.read()
                assert not list(root.glob("note-kiara-*.txt"))
                print("Annulation nominative et en-tête opencode-local vérifiés avant toute écriture.")

                try:
                    denied = urllib.request.urlopen(urllib.request.Request(
                        origin + "/v1/workspace/action", json.dumps({"action": "source_get",
                        "source_id": source["source_id"]}).encode(),
                        {"Authorization": "Bearer " + other["token"], "Content-Type": "application/json"}), timeout=30)
                except urllib.error.HTTPError as error:
                    assert error.code == 403, error.code
                    error.close()
                else:
                    denied.close()
                    raise AssertionError("Lecture intercompte autorisée par le serveur candidat")
                print("Refus et isolement des comptes vérifiés sur le serveur candidat.")
        finally:
            if server is not None:
                server.shutdown()
                if server_thread is not None:
                    server_thread.join()
                server.server_close()
            if remote is not None:
                remote.close()
            if gateway is not None:
                gateway.shutdown()
                if gateway_thread is not None:
                    gateway_thread.join()
                gateway.server_close()
            else:
                store.workspace.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    run(parser.parse_args().executable.resolve())
