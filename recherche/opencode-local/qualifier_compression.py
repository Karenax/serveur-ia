"""Vérifie le rappel automatique du fil sur le paquet Windows avec le HTTPS de Fred."""
import json
import secrets
import subprocess

from qualifier_paquet import ROOT, verify


def exercise(html):
    marker = "LILAS-" + secrets.token_hex(4).upper()
    rows = [{"role": "user", "content": "Décision définitive du chantier : le code de réception est " + marker},
            {"role": "assistant", "content": "Décision enregistrée."}]
    for index in range(500):
        rows.extend([{"role": "user", "content": f"Point de chantier {index+1}."},
                     {"role": "assistant", "content": "Visite effectuée."}])
    rows.append({"role":"user", "content":"Quel est le code de réception décidé au début du chantier ? Réponds uniquement par le code ou INCONNU. Aucun outil."})
    start = html.index("function conversationHistoryForRequest(")
    end = html.index("async function sendMessage(", start)
    assert '"local_opencode": true' in html and "conversationHistoryForRequest(messages,localRecall)" in html
    script = html[start:end] + """
const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
const chatRequestContent=m=>m.content;
const canonical=JSON.stringify(rows);
const selected=conversationHistoryForRequest(rows,true);
const legacy=conversationHistoryForRequest(rows,false);
const other=conversationHistoryForRequest(rows.slice(2),true);
if(JSON.stringify(rows)!==canonical)throw new Error('Historique du Bureau modifié');
process.stdout.write(JSON.stringify([selected,legacy,other]));
"""
    result = subprocess.run([ROOT/"toolchain/node/node.exe","-e",script],input=json.dumps(rows),
                            capture_output=True,encoding="utf-8",check=True,timeout=30)
    transport, previous, other = json.loads(result.stdout)
    assert len(rows)==1003 and len(previous)==999 and marker not in json.dumps(previous)
    assert len(transport)<=97 and marker in transport[0]["content"] and marker not in json.dumps(transport[1:])
    assert marker not in json.dumps(other) and transport[-1] == rows[-1]
    print(f"{len(rows)} messages dans le fil, {len(transport)} transmis. Référence retrouvée dans les extraits.", flush=True)
    return transport, marker


if __name__ == "__main__":
    package = ROOT/"installation-kiara/versions/4.0.75-opencode-recette"
    verify(package/"kiara-relay.exe", package/"opencode.exe", history_case=exercise)
