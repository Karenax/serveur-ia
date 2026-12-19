"""Single-request Atomic measurements. Run via campagne.py with the Maya virtualenv."""
import ctypes as C
import hashlib
import json
import statistics
import threading
import time
from pathlib import Path

import psutil
import requests

OUT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8081"
MODEL = "deepseek-v4.1-flash-1214"
PROMPTS = [
    ("chat","Explique en quatre phrases comment une pompe à chaleur chauffe une maison en hiver. Mentionne les échanges de chaleur et la consommation électrique."),
    ("code","Write a Python function merge_intervals which merges closed intervals, leaves its input unchanged, and returns sorted tuples. Provide four assertions covering distinct edge cases."),
    ("raisonnement","Un atelier dispose de 3 machines. Chaque pièce nécessite 2 minutes sur A, puis 3 sur B, puis 1 sur C. Chaque machine traite une seule pièce à la fois. Quel temps minimum faut-il pour 10 pièces ? Justifie la borne et décris un ordonnancement."),
]
HOLDOUT = [
    ("chat","Explique en quatre phrases pourquoi de la buée apparaît sur une vitre et comment réduire sa formation."),
    ("code","Write a Python function for the longest common prefix of a list of strings. Include four edge-case assertions."),
    ("raisonnement","Deux horloges partent à midi. La première avance de 3 minutes par heure réelle, la deuxième retarde de 2 minutes par heure réelle. Après 9 heures réelles, indique les deux heures affichées et leur écart. Justifie.")
]


class Nvml:
    def __init__(self):
        self.lib = C.WinDLL("nvml.dll")
        self.handle = C.c_void_p()
        if self.lib.nvmlInit_v2() or self.lib.nvmlDeviceGetHandleByIndex_v2(0,C.byref(self.handle)):
            raise OSError("NVML")

    def value(self, name,*args):
        val=C.c_uint()
        return val.value if getattr(self.lib,name)(self.handle,*args,C.byref(val))==0 else None

    def snapshot(self):
        util=(C.c_uint*2)()
        ok=self.lib.nvmlDeviceGetUtilizationRates(self.handle,C.byref(util))==0
        return dict(rx_KiB_s=self.value("nvmlDeviceGetPcieThroughput",1),tx_KiB_s=self.value("nvmlDeviceGetPcieThroughput",0),
                    gpu_busy_pct=util[0] if ok else None,mem_busy_pct=util[1] if ok else None,
                    gpu_mW=self.value("nvmlDeviceGetPowerUsage"),sm_MHz=self.value("nvmlDeviceGetClockInfo",1))


def record(name, label, prompt, rep, limit, tune=None, monitor=True, suite="screen", effort="off"):
    payload=dict(model=MODEL,messages=[dict(role="user",content=prompt)],stream=True,temperature=0,seed=17,
                 reasoning_effort=effort,max_tokens=limit,stream_options={"include_usage":True})
    if tune: payload["strata_tune"]=tune
    t0=time.monotonic()
    stop=threading.Event()
    samples=[]
    engine=None
    for _ in range(20):
        psutil.process_iter.cache_clear()
        engine=next((p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower()=="maya-ds4.exe"),None)
        if engine is not None:break
        time.sleep(1)
    if engine is None:raise RuntimeError("Worker maya-ds4.exe introuvable après le chargement")
    def sample():
        nv=Nvml()
        psutil.cpu_percent(percpu=True)
        engine.cpu_percent()
        while not stop.wait(.5):
            m=engine.memory_info()
            samples.append(dict(t=round(time.monotonic()-t0,3),cores=psutil.cpu_percent(percpu=True),
                                cpu_pct=engine.cpu_percent(),working_set=m.rss,private=m.private,
                                available=psutil.virtual_memory().available,**nv.snapshot()))
    sampler=threading.Thread(target=sample,daemon=True)
    if monitor:sampler.start()
    first=None
    usage={}
    timings={}
    result=[]
    reasoning=[]
    finish=None
    disk_before=psutil.disk_io_counters(perdisk=True)
    try:
        with requests.post(BASE+"/v1/chat/completions",json=payload,timeout=(8,3600),stream=True) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines(chunk_size=1):
                if not line.startswith(b"data:") or line.endswith(b"[DONE]"):continue
                event=json.loads(line[5:])
                choice=(event.get("choices") or [{}])[0]
                delta=choice.get("delta",{})
                content=delta.get("content") or ""
                thought=delta.get("reasoning_content") or ""
                part=content or thought
                if part:
                    if first is None:first=time.monotonic()-t0
                    if content:result.append(content)
                    if thought:reasoning.append(thought)
                finish=choice.get("finish_reason") or finish
                usage=event.get("usage") or usage
                timings=event.get("timings") or timings
    finally:
        stop.set()
        if monitor:sampler.join()
    after=psutil.disk_io_counters(perdisk=True)
    disk={k:{field:getattr(v,field)-getattr(disk_before[k],field) for field in ("read_count","read_bytes","read_time")}
          for k,v in after.items() if k in disk_before}
    snapshot=requests.get(BASE+"/metrics",timeout=8).json()
    counters=(snapshot.get("tiers") or {}).get("now") or {}
    env=engine.environ()
    controls={k:v for k,v in env.items() if k.startswith(("DS4_","MAYA_DS4_")) or k=="MAYA_VRAM_LATE_MB"}
    cmd=engine.cmdline()
    options={flag:cmd[cmd.index(flag)+1] for flag in ("--reserve-mib","--cpu-threads","--vram-experts","--dspark","--max-context","--prefill-chunk") if flag in cmd}
    row=dict(worker_options=options,worker_threads_total=engine.num_threads(),worker_affinity=engine.cpu_affinity(),worker_controls=controls,
             profile=name,test=label,rep=rep,suite=suite,effort=effort,finished_at=time.time(),
             counters=counters,prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),tune=tune,
             ttft=first,elapsed=time.monotonic()-t0,timings=timings,usage=usage,finish=finish,answer="".join(result),
             reasoning_chars=sum(map(len,reasoning)),
             samples=samples,disk=disk)
    with (OUT/"mesures.jsonl").open("a",encoding="utf-8") as f:f.write(json.dumps(row,ensure_ascii=False)+"\n")
    print(name,label,rep,timings.get("prompt_per_second"),timings.get("predicted_per_second"),flush=True)
    if first is None or not timings:raise RuntimeError("Réponse ou timings absents")


def long_prompt(n, rep):
    # Include real public engine source and documentation, varying order for distinct prefixes.
    maya=Path(r"E:\Maya")
    sources=[(maya/p).read_text(encoding="utf-8") for p in ("src/ds4/ds4_main.cpp","README.md")]
    conversation=json.loads((maya/"serve/chat_golden.json").read_text(encoding="utf-8"))
    sources.append(json.dumps(conversation,ensure_ascii=False,indent=2))
    order=(128,512,1024,2048,4096,8192,16384,30000).index(n)%3
    prefix=f"{('Alpha','Bravo','Delta')[rep]} {n}. Summarize the document in English.\n"
    text=prefix+"\n".join(sources[order:]+sources[:order])
    def tokens(prompt):
        r=requests.post(BASE+"/tokenize",json={"messages":[{"role":"user","content":prompt}],"reasoning_effort":"off"},timeout=30)
        r.raise_for_status()
        return r.json()["count"]
    lo,hi=len(prefix),min(len(text),n*8)
    while hi-lo>1:
        mid=(hi+lo)//2
        if tokens(text[:mid])<=n:lo=mid
        else:hi=mid
    return text[:lo]


def run(name,suite):
    record(name,"warmup","What is 17 times 23? Reply with only the integer.",0,16)
    if suite.startswith("prefill"):
        for n in [int(v) for v in suite.partition("=")[2].split(",") if v] or [128,512,1024,2048,4096,8192,16384,30000]:
            for rep in range(3):
                prompt=long_prompt(n,rep)
                record(name,f"prefill-{n}-first",prompt,rep,80,suite="prefill")
                record(name,f"prefill-{n}-prefix",prompt+"\nGive one example.",rep,80,suite="prefill")
        return
    if suite=="seuils":
        for rep in range(3):
            for idx,threshold in enumerate((0.35,0.5,0.65)):
                for label,prompt in PROMPTS[rep:]+PROMPTS[:rep]:
                    record(name,label,prompt,rep,192,{"spec_cum":threshold},suite=f"cumul-{threshold}")
        return
    if suite=="instrumentation":
        for rep in range(3):
            for flag in ((False,True) if rep%2==0 else (True,False)):
                record(name,*PROMPTS[0],rep,192,monitor=flag,suite=f"instrumentation-{flag}")
        return
    cases=HOLDOUT if suite=="holdout" else PROMPTS
    for rep in range(1 if suite=="screen" else 3):
        for label,prompt in cases[rep:]+cases[:rep]:
            record(name,label,prompt,rep,768 if suite=="holdout" else 192,suite=suite,
                   effort="high" if suite=="holdout" and label=="raisonnement" else "off")
