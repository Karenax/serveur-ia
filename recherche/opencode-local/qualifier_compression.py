"""Teste le transport réel du Bureau et un résumé généré séparément, via le HTTPS de Fred."""
import io
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import threading
import urllib.error
from unittest.mock import patch

from qualifier_bureau import ROOT, client
from opencode_desktop import run_native
from opencode_turn import Turn


def bureau_history(rows):
    source = (ROOT / "client-qwen/chat.html").read_text("utf-8")
    start = source.index("const history=[];", source.index("// Transport a bounded recent transcript"))
    end = source.index("history.reverse();", start) + len("history.reverse();")
    script = ("const messages=JSON.parse(require('fs').readFileSync(0,'utf8'));"
              "const chatRequestContent=m=>m.content;" + source[start:end] + "process.stdout.write(JSON.stringify(history));")
    p = subprocess.run([ROOT / "toolchain/node/node.exe", "-e", script], input=json.dumps(rows),
                       encoding="utf-8", capture_output=True, check=True, timeout=30)
    return json.loads(p.stdout)


def verify():
    profile = client.read_relay_profile()
    assert profile["client_name"].casefold() == "fred"
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    original = remote.open
    marker = "LILAS-" + secrets.token_hex(4).upper()
    rows = [{"role": "user", "content": "Décision définitive du chantier fictif : son code de réception est " + marker},
            {"role": "assistant", "content": "Décision enregistrée."}]
    for i in range(500):
        rows.extend([{"role": "user", "content": f"Point de chantier {i+1}."},
                     {"role": "assistant", "content": "Visite effectuée."}])
    question = {"role": "user", "content": "Quel est le code de réception décidé au début du chantier ? "
                "Réponds uniquement par le code ou INCONNU si le fil ne le contient pas. Aucun outil."}
    bounded = bureau_history(rows + [question])
    assert len(bounded) == 999 and marker not in json.dumps(bounded)
    refusals = []

    def transport(path, data=None, **options):
        if path == "/v1/workspace/action":
            return io.BytesIO(b'{"sources":[]}')
        if path not in ("/v1/models", "/v1/chat/completions", "/v1/cancel"):
            raise AssertionError(path)
        try:
            return original(path, data, **options)
        except urllib.error.HTTPError as error:
            if path == "/v1/chat/completions":
                size = len(json.loads(data)["messages"])
                refusals.append((error.code, size))
                print("Passerelle : HTTP", error.code, "pour", size, "messages.", flush=True)
            raise

    exe = ROOT / "installation-kiara/versions/4.0.75-opencode-recette/opencode.exe"
    try:
        with original("/v1/models") as r:
            print("Moteur :", next(m["name"] for m in json.load(r)["data"] if m["id"] == "fred-qwen"), flush=True)
        transcript = "\n".join(f"{r['role']}: {r['content']}" for r in rows)
        summarize = {"model": "fred-qwen", "stream": False, "reasoning_effort": "none", "messages": [
            {"role": "user", "content": "Condense ce fil fictif en 80 mots maximum pour assurer la reprise du chantier. "
             "Conserve les décisions et leurs références exactes.\n" + transcript}]}
        with original("/v1/chat/completions", json.dumps(summarize).encode(), request_id=secrets.token_hex(16)) as r:
            summary = json.load(r)["choices"][0]["message"]["content"]
        print(f"Résumé réel : {len(transcript)} à {len(summary)} caractères ; référence conservée : {marker in summary}.", flush=True)
        for label, history in [("résumé fourni", [{"role":"user","content":"Résumé du fil : "+summary}, question]),
                               ("transport ordinaire", bounded), ("témoin sans résumé", bounded[-7:])]:
            with tempfile.TemporaryDirectory(dir="D:/temp") as temp, patch.object(remote, "open", transport):
                refusals.clear()
                turn = Turn(remote, {"conversation_id": secrets.token_hex(16), "messages": history,
                                     "reasoning_effort":"none"}, secrets.token_hex(16))
                events = []
                deadline = threading.Timer(180, turn.cancel)
                deadline.start()
                try:
                    run_native(exe, Path(temp), turn, events.append)
                    if turn.stop.is_set():
                        raise TimeoutError("Le tour n’a pas abouti dans le délai de recette.")
                    answer = next(e["hermes_answer"]["text"] for e in events if e.get("hermes_answer",{}).get("final"))
                    print(f"{label} : réponse complète, rappel exact={marker in answer}, abstention={'INCONNU' in answer.upper()}.", flush=True)
                    if label == "résumé fourni":
                        assert marker in summary and marker in answer
                    if label == "témoin sans résumé":
                        assert marker not in answer and "INCONNU" in answer.upper()
                except (OSError,ValueError) as error:
                    if label != "transport ordinaire" or (400, 1001) not in refusals:
                        raise
                    print(f"{label} : tour interrompu ({type(error).__name__} : {error}).", flush=True)
                finally:
                    deadline.cancel()
                    deadline.join()
    finally:
        remote.close()


if __name__ == "__main__":
    verify()
