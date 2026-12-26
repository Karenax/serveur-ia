"""Teste le consentement MCP et une perte d'accusé après la transaction Workspace."""
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected
import io
import json
from pathlib import Path
import secrets
import tempfile
import time

from qualifier_bureau import Corpus
from opencode_turn import Turn


def verify():
    with tempfile.TemporaryDirectory(dir="D:/temp") as root:
        corpus = Corpus(Path(root))
        requests = []
        class Remote:
            def open(self, path, body):
                assert path == "/v1/workspace/action"
                command = json.loads(body)
                result = corpus.store.action(corpus.owner, command)
                if command["action"] == "assistant":
                    requests.append(command["request_key"])
                    if len(requests) == 1:
                        raise RemoteDisconnected("Accusé perdu après enregistrement")
                return io.BytesIO(json.dumps(result).encode())
        try:
            turn = Turn(Remote(), {"project_id": corpus.project}, secrets.token_hex(16), note=True)
            call = {"method": "tools/call", "params": {"name": "proposer_decision",
                    "arguments": {"texte": "Décision fictive après vérification."}}}
            with ThreadPoolExecutor() as pool:
                for choice in ("deny", "once"):
                    pending = pool.submit(turn.mcp, call)
                    for _ in range(100):
                        if turn.approval:
                            break
                        time.sleep(.01)
                    assert not requests
                    assert turn.decide(turn.approval["request_id"], choice)
                    receipt = json.loads(pending.result(timeout=10)["content"][0]["text"])
                    assert receipt["enregistre"] == (choice == "once")
            assert len(requests) == 2 and requests[0] == requests[1]
            rows = corpus.store.action(corpus.owner, {"action": "assistant", "operation": "memory_list",
                                                       "project": corpus.project})["memories"]
            assert [row["id"] for row in rows] == [receipt["id"]]
            print("Décision refusée puis approuvée, accusé perdu, un seul enregistrement dans le projet.")
        finally:
            corpus.store.shutdown()


if __name__ == "__main__":
    verify()
