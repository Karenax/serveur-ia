"""Recette en boucle fermée, uniquement sur la fenêtre fictive du script PowerShell."""
import argparse
import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch

from qualifier_bureau import client
from opencode_desktop import DesktopEngine
from opencode_window import RehearsalWindow
import io
import json


def verify(exe, pid, hwnd, code):
    profile = client.read_relay_profile()
    if profile.get("client_name", "").casefold() != "fred":
        raise ValueError("Profil Fred requis")
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    window = RehearsalWindow(pid, hwnd)
    if window.read() != "État initial":
        raise ValueError("Relancer la fenêtre fictive avant la recette")
    try:
        with tempfile.TemporaryDirectory(dir="D:/temp") as directory, patch.dict(os.environ, {
                "KIARA_TEST_WINDOW_PID": str(pid), "KIARA_TEST_WINDOW_HANDLE": str(hwnd)}):
            engine = DesktopEngine(remote, exe, Path(directory) / "recette.dpapi", "computer-use")
            turn = secrets.token_hex(16)
            conversation = secrets.token_hex(16)
            approvals, outcomes = [], []

            class Consumer(io.BytesIO):
                def write(self, raw):
                    if raw.startswith(b"data: ") and b"[DONE]" not in raw:
                        event = json.loads(raw[6:])
                        if event.get("error"):
                            raise AssertionError(event["error"])
                        if "hermes_approval" in event:
                            ticket = event["hermes_approval"]
                            description = ticket["description"]
                            # The fixture alone approves its expected two operations.
                            if "Champ vérifié" in description or "capture de la fenêtre de recette" in description:
                                decision = {"decision": "once", "conversation_id": conversation,
                                            "request_id": ticket["request_id"]}
                                assert engine.decision(turn, decision)
                                approvals.append(description)
                        if event.get("hermes_answer", {}).get("final"):
                            outcomes.append(event["hermes_answer"]["text"])
                    return len(raw)

            class Handler:
                headers = {"X-Qwen-Request": turn}
                wfile = Consumer()
                def send_response(self, code):
                    assert code == 200
                def send_header(self, *args):
                    pass
                def end_headers(self):
                    pass
                def reply(self, code, body):
                    raise AssertionError((code, body))

            question = ("Lis le champ de la fenêtre de recette, puis modifie-le par l’outil modifier_champ avec "
                        "le texte exact « Champ vérifié ». Une fois la modification autorisée et faite, utilise "
                        "capturer_fenetre et lis les cinq chiffres de la ligne Code visuel. Réponds uniquement par ces chiffres.")
            engine.serve(Handler(), {"model": "fred-qwen", "stream": True, "conversation_id": conversation,
                         "turn_id": turn, "reasoning_effort": "none", "messages": [{"role": "user", "content": question}]})
            assert window.read() == "Champ vérifié"
            assert len(approvals) == 2 and outcomes and code in outcomes[0], (len(approvals), bool(outcomes))
            print("Lecture, modification approuvée, capture approuvée et lecture du code visuel inconnu vérifiées.")
    finally:
        remote.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("pid", type=int)
    parser.add_argument("hwnd", type=int)
    parser.add_argument("code", help="Code visuel affiché par la fenêtre, absent des entrées du modèle")
    args = parser.parse_args()
    verify(args.executable.resolve(), args.pid, args.hwnd, args.code)
