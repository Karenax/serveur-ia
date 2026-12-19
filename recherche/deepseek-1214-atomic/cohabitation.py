"""Co-residency experiment with disposable loopback profiles and unchanged installed settings."""
import concurrent.futures
import ctypes as C
import threading
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
import psutil
import requests

from campagne import MAYA,OUT,WORK,describe,trial_window
from qualification import check_qwen

HOME_DIR=Path(r"D:\Kiara\donnees-lanceur")
QPORT=18083
DPORT=18081


def gpu():
    r=subprocess.check_output(["nvidia-smi","-i","0","--query-gpu=memory.free,memory.used,utilization.gpu,power.draw",
                              "--format=csv,noheader,nounits"],text=True)
    free,used,busy,power=map(float,r.split(","))
    return dict(free_mib=free,used_mib=used,busy_pct=busy,power_w=power,ram_available=psutil.virtual_memory().available)


def args_set(args,flag,value):
    if flag in args:args[args.index(flag)+1]=str(value)
    else:args.extend([flag,str(value)])


@contextmanager
def serve(command, cwd, port, model, log_name):
    if any(c.status=="LISTEN" and c.laddr.port==port for c in psutil.net_connections("inet")):raise RuntimeError("Port occupé")
    log_path=WORK/log_name
    env={**os.environ,"TMP":str(WORK),"TEMP":str(WORK),"CUDA_VISIBLE_DEVICES":"0","PYTHONDONTWRITEBYTECODE":"1"}
    with log_path.open("w") as log:
        proc=subprocess.Popen(command,cwd=cwd,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            deadline=time.monotonic()+550
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError(f"{model} a quitté ({proc.returncode})")
                if psutil.virtual_memory().available<12*1024**3:raise RuntimeError("Marge RAM inférieure à 12 Gio")
                try:
                    h=requests.get(f"http://127.0.0.1:{port}/health",timeout=2).json()
                    if h.get("model")==model and h.get("status")=="ok" and h.get("loaded",True):break
                except requests.RequestException:pass
                time.sleep(3)
            else:raise RuntimeError(f"{model} indisponible après 550 s")
            yield
        finally:
            if proc.poll() is None:
                children=psutil.Process(proc.pid).children(recursive=True)
                proc.terminate()
                _,live=psutil.wait_procs(children,timeout=8)
                for child in live:child.terminate()
                psutil.wait_procs(live,timeout=10)


def infer(port,model):
    b=json.loads((OUT/"qwen-seul.json").read_text(encoding="utf-8-sig"))["request"]
    b["model"]=model
    start=time.monotonic()
    r=requests.post(f"http://127.0.0.1:{port}/v1/chat/completions",json=b,timeout=180)
    r.raise_for_status()
    response=r.json()
    if not response["choices"][0]["message"]["content"]:raise RuntimeError("Réponse vide")
    return dict(elapsed=time.monotonic()-start,timings=response["timings"],usage=response["usage"])


def traced(fn):
    from bench import Nvml
    nv=Nvml()
    t0=time.monotonic()
    stop=threading.Event()
    samples=[]
    def sampler():
        psutil.cpu_percent()
        while True:
            mem=(C.c_ulonglong*3)()
            ok=nv.lib.nvmlDeviceGetMemoryInfo(nv.handle,C.byref(mem))==0
            samples.append(dict(t=round(time.monotonic()-t0,3),cpu_pct=psutil.cpu_percent(),
                                available_ram=psutil.virtual_memory().available,
                                used_vram=mem[2] if ok else None,**nv.snapshot()))
            if stop.wait(.4):break
    worker=threading.Thread(target=sampler,daemon=True)
    worker.start()
    try:
        replies=fn()
    finally:
        stop.set()
        worker.join()
    return dict(replies=replies,samples=samples)


def test(compact=False):
    data={"initial":gpu()}
    if compact:
        previous=json.loads((OUT/"cohabitation.json").read_text(encoding="utf-8"))
        data["essai_contexte_initial"]=previous.get("essai_contexte_initial",previous)
        if previous.get("qwen_options_isolees",{}).get("spec")==0:
            data["essai_sans_MTP"]={"options":previous["qwen_options_isolees"],"limite":previous.get("limite"),"diagnostic":"Le pack IQ natif demande --spec >= 2."}
    with trial_window():
        a=json.loads((HOME_DIR/"base-strata.json").read_text(encoding="utf-8-sig"))
        a.update(port=QPORT,host="127.0.0.1",api_key="",log=str(WORK/"dual-qwen-worker.log"))
        args_set(a["args"],"--vram-reserve-mib",8192)
        if compact:
            for flag,value in (("--max-context",32768),("--kv-resident",1024)):
                args_set(a["args"],flag,value)
            for flag in ("--vision",):
                if flag in a["args"]:
                    index=a["args"].index(flag)
                    del a["args"][index:index+(2 if flag=="--mtp" else 1)]
            a["vision"]=False
            data["qwen_options_isolees"]={"contexte":32768,"kv_resident":1024,"spec":2,"mtp":True,"vision":False,"reserve_Mio":8192}
        original=Path(a["args"][a["args"].index("--expert-profile")+1])
        copied=WORK/"dual-qwen-experts.bin"
        shutil.copyfile(original,copied)
        args_set(a["args"],"--expert-profile",copied)
        args_set(a["args"],"--prompt-cache",0)
        qcfg=WORK/"dual-qwen.json"
        qcfg.write_text(json.dumps(a),encoding="utf-8")
        root=Path(json.loads((HOME_DIR/"strata-http-runtime.json").read_text(encoding="utf-8-sig"))["root"])
        d=describe("none")
        d.update(port=DPORT,log=str(WORK/"dual-atomic-worker.log"))
        args_set(d["args"],"--vram-experts","0")
        args_set(d["args"],"--reserve-mib",512)
        d["env"]["DS4_LANE_CAL"]="none"
        dcfg=WORK/"dual-atomic.json"
        dcfg.write_text(json.dumps(d),encoding="utf-8")
        try:
            cmd=[root/"python/python.exe","-E","-s","-B","-u","-m","serve.server","--engine","strata",
                 "--config",qcfg,"--host","127.0.0.1","--port",str(QPORT)]
            with serve(cmd,root/"source",QPORT,a["model_name"],"dual-qwen.log"):
                data["qwen_reserve"]=gpu()
                data["qwen_reserve_alone"]=traced(lambda:[infer(QPORT,a["model_name"]) for _ in range(3)])
                if not compact and data["qwen_reserve"]["free_mib"]<7200:raise RuntimeError("Moins de 7200 Mio disponibles pour les poids permanents et les allocations Atomic")
                cmd=[sys.executable,"maya.py","--config",dcfg,"--port",str(DPORT),"--yes","--plain"]
                with serve(cmd,MAYA,DPORT,d["model_name"],"dual-maya.log"):
                    data["both_loaded"]=gpu()
                    for port,model in ((QPORT,a["model_name"]),(DPORT,d["model_name"])):
                        data[model+"_active"]=traced(lambda:[infer(port,model) for _ in range(3)])
                    if gpu()["ram_available"]>16*1024**3:
                        def paired():
                            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                                jobs={m:pool.submit(infer,p,m) for p,m in ((QPORT,a["model_name"]),(DPORT,d["model_name"]))}
                                return {m:f.result() for m,f in jobs.items()}
                        data["simultaneous"]=traced(lambda:[paired() for _ in range(3)])
        except (RuntimeError,requests.RequestException) as exc:
            data["limite"]=str(exc)
            for log in ("dual-qwen.log","dual-maya.log","dual-atomic-worker.log"):
                path=WORK/log
                if path.exists():
                    lines=path.read_text(encoding="utf-8",errors="replace").splitlines()
                    data[log]=[x[:400] for x in lines if any(word in x.lower() for word in ("not enough","out of memory","alloc failed","needs","error","cannot"))][-5:]
        finally:
            (OUT/"cohabitation.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    check_qwen()


if __name__=="__main__":test("--compact" in sys.argv)
