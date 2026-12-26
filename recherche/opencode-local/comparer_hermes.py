"""Chronomètre le prompt du paquet Windows via un Hermes isolé, sur le moteur déjà chargé."""
import json
from pathlib import Path
import secrets
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "lanceur"), str(ROOT / "shared")]
from core import health
from hermes_fred import HermesFred
from remote import AccessStore


def verify():
    state = health("127.0.0.1", 8080, timeout=5)
    if not state.get("loaded"):
        raise ValueError("Moteur de recette indisponible")
    with tempfile.TemporaryDirectory(dir="D:/temp") as directory:
        store = AccessStore(directory)
        store.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
        owner = store.issue("Comparaison fictive")["id"]
        hermes = HermesFred(store, lambda: (8080, state["model"], ""), port=0, private_port=0)
        store.hermes = store.workspace.hermes = hermes
        try:
            hermes.start()
            request, conversation = secrets.token_hex(16), secrets.token_hex(16)
            body = {"messages": [{"role": "user", "content": "Réponds uniquement par KIARA_OK."}],
                    "reasoning_effort": "none"}
            began, first = time.monotonic(), None
            for block in hermes.stream(owner, body, request, conversation, None):
                for line in block.splitlines():
                    if line.startswith(b"data: ") and line != b"data: [DONE]":
                        delta = json.loads(line[6:]).get("choices", [{}])[0].get("delta", {})
                        if first is None and delta.get("content"):
                            first = time.monotonic() - began
            reply = hermes.action(owner, {"action": "reconcile", "request_id": request,
                                         "conversation_id": conversation})
            assert reply["status"] == "completed" and "KIARA_OK" in reply["text"]
            print(f"Hermes isolé, premier texte {first:.2f} s, total {time.monotonic()-began:.2f} s.")
        finally:
            hermes.close()
            store.workspace.shutdown()
            store.voice.close()


if __name__ == "__main__":
    verify()
