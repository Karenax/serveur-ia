"""Run sequential local trials and restore the original Qwen launcher on exit."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import psutil
import requests

OUT = Path(__file__).resolve().parent
BASE = Path(r"D:\temp\atomic-1214-iq2xxs")
MAYA = Path(r"E:\Maya")
KIARA = "http://127.0.0.1:8765"
ATOMIC = "http://127.0.0.1:8081"
QWEN = "http://127.0.0.1:8080"
WORK = Path(r"D:\temp\atomic-campagne-1214")
WORK.mkdir(exist_ok=True)


def get(url):
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    return response.json()


def wait_until(check, seconds, description):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise RuntimeError(description)


def switch(action, settings):
    token = re.search(r'name="launcher-token" content="([A-Za-z0-9_-]+)"', requests.get(KIARA, timeout=5).text)[1]
    result = requests.post(KIARA + "/api/" + action, json=settings if action == "start" else {},
                           headers={"X-Launcher-Token": token, "Origin": KIARA}, timeout=90)
    result.raise_for_status()


def describe(name):
    if "+" in name:
        base,tweak=name.rsplit("+",1)
        cfg=describe(base)
        if tweak.startswith("eg"):
            cfg["env"]["DS4_ENGRAM_THREADS"]=str(int(tweak[2:]))
        elif tweak.startswith(("cpu","smt")):
            cfg["args"][cfg["args"].index("--cpu-threads")+1]=str(int(tweak[3:]))
            if tweak.startswith("smt"):cfg["env"]["MAYA_DS4_CPU_LANE"]="smt"
        elif tweak == "tail64":
            cfg["env"]["MAYA_DS4_RESTORE_TAIL"]="64"
        elif tweak.startswith("vram"):
            cfg["args"].extend(["--vram-experts",str(float(tweak[4:]))])
        else:raise ValueError(tweak)
        return cfg
    mode = name if name in ("adaptive8", "full8", "none") else "compact8"
    cfg = json.loads((BASE / f"maya-atomic-1214-{mode}.json").read_text(encoding="utf-8-sig"))
    args = cfg["args"]
    if name.startswith("split-"):
        _,policy,threads=name.split("-")
        args[args.index("--cpu-threads")+1]=threads
        cfg["env"]["DS4_STREAM_FORCE"]={"moitie":"001122334","tout":"012345678"}[policy]
    elif name.startswith("smt"):
        cfg["env"]["MAYA_DS4_CPU_LANE"] = "smt"
        args[args.index("--cpu-threads")+1] = name[3:]
    elif name.startswith("cpu") and name[3:].isdigit():
        args[args.index("--cpu-threads")+1] = name[3:]
    elif name.startswith("eg"):
        cfg["env"]["DS4_ENGRAM_THREADS"] = name[2:]
    elif name == "no-stream":
        cfg["env"]["DS4_STREAM"] = "0"
    elif name == "cpu-lane":
        cfg["env"]["DS4_STREAM"] = "2"
    elif name == "spread":
        cfg["env"]["MAYA_DS4_CPU_LANE_CPUS"] = "0,8,16,24,2,10,18,26,4,12,20,28,6,14,22,30"
    elif name=="mapped64":
        args.extend(["--mmap-experts","on","--ssd-cache","64"])
    elif name.startswith("cache"):
        cfg["env"]["DS4_ENGRAM_CACHE_MB"] = name[5:]
    elif name.startswith("vram"):
        args.extend(["--vram-experts", name[4:]])
    cfg["log"] = str(WORK / "engine.log")
    return cfg


def pass_one(name, suites):
    from bench import run
    cfg = describe(name)
    if "screen" not in suites:
        cfg["env"]["DS4_LANE_CAL"] = "none"
    config_path = WORK / "trial.json"
    config_path.write_text(json.dumps(cfg), encoding="utf-8")
    (OUT / "configurations").mkdir(exist_ok=True)
    (OUT / "configurations" / (name+".json")).write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print("Chargement", name, flush=True)
    with (WORK / "maya.log").open("w",encoding="utf-8") as log:
        proc = subprocess.Popen([sys.executable,"maya.py","--config",str(config_path),"--port","8081","--yes","--plain"],
                                cwd=MAYA, env={**os.environ,**{k:v for k,v in cfg["env"].items() if k=="MAYA_DS4_RESTORE_TAIL"},"CUDA_VISIBLE_DEVICES":"0","TEMP":str(WORK),"TMP":str(WORK)},
                                stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            def ready():
                if proc.poll() is not None:
                    raise RuntimeError("Maya a quitté. Consulter " + str(WORK / "maya.log"))
                h = get(ATOMIC+"/health")
                return h.get("model")==cfg["model_name"] and h.get("status")=="ok" and h.get("loaded",True)
            wait_until(ready,1000,"Chargement Maya expiré")
            for suite in suites:
                run(name,suite)
        finally:
            if proc.poll() is None:
                tree = psutil.Process(proc.pid).children(recursive=True)
                proc.terminate()
                _,live = psutil.wait_procs(tree,timeout=8)
                for child in live:
                    child.terminate()
                psutil.wait_procs(live,timeout=10)
            eng = WORK / "engine.log"
            if eng.exists():
                with (OUT/"placement.jsonl").open("a",encoding="utf-8") as records:
                    lines=[l.strip() for l in eng.read_text(encoding="utf-8",errors="replace").splitlines()
                           if any(w in l.lower() for w in ("cuda0 layers","experts on the cpu","engram row","engram:","pcie lane:", "locked", "threads on", "alloc failed"))]
                    records.write(json.dumps({"profile":name,"lines":lines[-100:]})+"\n")
                eng.unlink()


@contextmanager
def trial_window():
    settings=get(KIARA+"/api/settings")
    if settings.get("port")!=8080 or not settings.get("model_name","").startswith("Qwen4"):
        raise RuntimeError("Profil Qwen inattendu")
    if not get(QWEN+"/health").get("loaded"):
        raise RuntimeError("Qwen initialement absent")
    if any(c.status=="LISTEN" and c.laddr.port==8081 for c in psutil.net_connections("inet")):
        raise RuntimeError("Port d'essai occupé")
    if psutil.disk_usage("D:/").free < 2*1024**3 or psutil.virtual_memory().available < 100*1024**3:
        raise RuntimeError("Marge mémoire ou disque insuffisante")
    shutil.copyfile(BASE/"maya-atomic-1214-compact8.json",OUT/"profil-initial.json")
    try:
        switch("stop",settings)
        wait_until(lambda: not any(c.status=="LISTEN" and c.laddr.port==8080 for c in psutil.net_connections("inet")),100,"Qwen actif")
        yield
    finally:
        if not get(KIARA+"/api/state").get("running"):
            switch("start",settings)
        wait_until(lambda:get(QWEN+"/health").get("loaded"),600,"Qwen non rechargé")
        print("Qwen restauré.", get(KIARA+"/api/knowledge")["engine"]["gpu_name"],flush=True)


if __name__ == "__main__":
    with trial_window():
        for name in sys.argv[1].split(","):
            pass_one(name,[sys.argv[2] if len(sys.argv)>2 else "short"])
