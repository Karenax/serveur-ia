"""Functional EG2 check via the existing Fred client and the local Kiara gateway."""
import hashlib
import json
import math
import struct
import time
from pathlib import Path
import requests

DATA=Path(r"D:\Kiara\donnees-lanceur")
OUT=Path(__file__).with_name("eg2.json")


def check():
    with (DATA/"clients/Accès serveur Fred.exe").open("rb") as f:
        f.seek(-16,2)
        size,tag=struct.unpack("<I12s",f.read(16))
        if tag!=b"QWENPROFILE1" or not 1<=size<=65536:raise ValueError("Profil Fred indisponible")
        f.seek(-16-size,2)
        config=json.loads(f.read(size))
    digest=hashlib.sha256(config["token"].encode()).hexdigest()
    devices=json.loads((DATA/"acces-distants.json").read_text(encoding="utf-8-sig"))["clients"]
    record=next((c for c in devices if c.get("hash")==digest),{})
    if record.get("revoked",True) or record.get("suspended") or not any("fred" in str(record.get(k,"")).lower() for k in ("name","device_owner","label")):
        raise ValueError("Profil Fred inactif")
    body={"model":"google/embeddinggemma-2","input":"Contrôle synthétique du serveur de vectorisation.","input_type":"query"}
    http=requests.Session()
    http.trust_env=False
    start=time.monotonic()
    response=http.post("http://127.0.0.1:8766/v1/embeddings",headers={"Authorization":"Bearer "+config["token"],"X-Fred-Agent-Protocol":"4"},
                       json=body,timeout=45,allow_redirects=False)
    response.raise_for_status()
    payload=response.json()
    vector=payload["data"][0]["embedding"]
    norm=math.sqrt(sum(x*x for x in vector))
    if len(vector)!=768 or not .98<norm<1.02:raise ValueError("Vecteur invalide")
    status=http.get("http://127.0.0.1:8765/api/knowledge",timeout=8).json()["engine"]
    receipt={"status":response.status_code,"modele":payload["model"],"dimensions":len(vector),"norme":norm,
             "duree_s":round(time.monotonic()-start,3),"gpu":status["gpu_name"],"date_epoch":time.time()}
    OUT.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
    print(receipt)


if __name__=="__main__":check()
