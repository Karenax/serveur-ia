"""Refine completed screening results, then qualify the finalist on unseen prompts and long contexts."""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path
import psutil
import requests

from analyse import aggregate, rows
from bench import PROMPTS
from campagne import ATOMIC, OUT, QWEN, KIARA, WORK, describe, get, pass_one, trial_window


def ranking(suite, profiles):
    candidates={}
    for row in aggregate():
        if row["suite"]==suite and row["profil"] in profiles and row["test"] in ("chat","code","raisonnement"):
            candidates.setdefault(row["profil"],[]).append(row["generation_med"])
    return sorted((p for p,v in candidates.items() if len(v)==3),key=lambda p:statistics.harmonic_mean(candidates[p]),reverse=True)


def log(message):
    print(time.strftime("%H:%M:%S"),message,flush=True)


def llama_trial():
    binary=WORK/"llama"/"comparatif.exe"
    pack=Path(describe("cpu8")["args"][1])
    root=pack.parent
    shards=[root/line.split(" ",2)[2] for line in (pack/"tensors.txt").read_text().splitlines() if line.startswith("file ") and line.endswith(".gguf")]
    if len(shards)!=7 or not all(p.is_file() for p in shards):raise RuntimeError("Shards llama")
    tokens=OUT/"tokens-code.json"
    if not tokens.exists():raise RuntimeError("Tokenisation exacte indisponible")
    ids=WORK/"tokens.txt"
    ids.write_text(" ".join(map(str,json.loads(tokens.read_text())["tokens"])),encoding="ascii")
    env={**os.environ,"PATH":r"D:\Serveur IA\toolchain\cuda-12.4\bin;"+os.environ["PATH"],"CUDA_VISIBLE_DEVICES":"0"}
    with (WORK/"llama-diag.log").open("w",encoding="utf-8") as diag:
        try:
            r=subprocess.run([binary,ids,*shards],cwd=binary.parent,env=env,stdout=subprocess.PIPE,stderr=diag,
                             text=True,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
            result={"build":"b13382","returncode":r.returncode,"stdout":r.stdout[-3000:]}
            if r.returncode==0:
                from tokenizers import Tokenizer
                timing=json.loads(r.stdout.splitlines()[-1])
                from tokenizers import models,decoders
                vocab=pack/"tokenizer"
                tok=Tokenizer(models.BPE.from_file(str(vocab/"vocab.json"),str(vocab/"merges.txt")))
                tok.decoder=decoders.ByteLevel()
                result.update(timing)
                result["answer"]=tok.decode(timing["token_ids"])
                result["decode_tok_s"]=timing["decode_n"]/timing["decode_s"]
                result["prefill_tok_s"]=timing["prompt_n"]/timing["prefill_s"]
        except subprocess.TimeoutExpired:
            result={"build":"b13382","timeout_s":1200}
    result["diagnostic"]=(WORK/"llama-diag.log").read_text(encoding="utf-8",errors="replace").splitlines()[-12:]
    (OUT/"llama.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    log("Comparatif llama.cpp enregistré dans llama.json")


def check_qwen():
    q=get(QWEN+"/health")
    prompt=json.loads((OUT/"qwen-seul.json").read_text(encoding="utf-8-sig"))["request"]
    r=requests.post(QWEN+"/v1/chat/completions",json=prompt,timeout=90)
    r.raise_for_status()
    response=r.json()
    if not response["choices"][0]["message"]["content"]:raise RuntimeError("Réponse Qwen vide")
    eg=get(KIARA+"/api/knowledge")["engine"]
    data=dict(model=q.get("model"),loaded=q.get("loaded"),response=response,
              embedding={k:eg.get(k) for k in ("status","model","device","gpu_name","error")})
    (OUT/"services-restaures.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")


def qualify():
    original={r["profile"] for r in rows() if r["test"]=="raisonnement" and r.get("suite","screen")=="screen"}
    required={"cpu"+str(n) for n in (2,4,6,8,10,12,14,16,20,24,28,32)}|{"eg"+str(n) for n in (1,2,4,8,16,32)}|{"no-stream","cache0","vram0.5","adaptive8","full8","none"}
    if required-original:raise RuntimeError("Criblage incomplet "+str(required-original))
    with (OUT/"bande-passante.csv").open("w") as f:subprocess.run([WORK/"triade.exe"],stdout=f,timeout=120,check=True)
    with trial_window():
        for name in ("cpu2","smt20","smt24","smt28","smt32","spread","cpu-lane"):
            minimum=2 if name=="cpu2" else 1
            if sum(r["profil"]==name and r["suite"]=="screen" and r["test"]=="chat" and r["n"]>=minimum for r in aggregate())==0:
                pass_one(name,["screen"])
        screened={r["profile"] for r in rows()}
        top=ranking("screen",screened)[:2]
        # Compare readers on an identical 2048-token body in three distinct context slots.
        for name in ("eg1","eg8","eg32","cpu8"):
            if not any(r["profil"]==name and r["test"]=="prefill-2048-prefix" and r["n"]>=3 for r in aggregate()):
                pass_one(name,["prefill=2048"])
        measured={r["profil"]:r["prefill_med"] for r in aggregate() if
                  r["profil"] in ("eg1","eg8","eg32","cpu8") and r["suite"]=="prefill" and r["test"]=="prefill-2048-first" and r["n"]>=3}
        fastest=max(measured,key=measured.get)
        threads=ranking("screen",{p for p in screened if p.startswith(("cpu","smt")) and p[3:].isdigit()})[0]
        options={"cpu8","adaptive8","full8","none","vram0.5","cache0","cpu-lane","no-stream","spread"}
        layout=ranking("screen",options)[0]
        combined=threads if layout=="cpu8" else layout+"+"+threads
        if fastest!="cpu8":combined+="+"+fastest
        confirm=list(dict.fromkeys(["cpu8",*top,combined]))
        for name in confirm:
            if sum(r["profil"]==name and r["suite"]=="confirmation" and r["n"]>=3 for r in aggregate())<3:
                pass_one(name,["confirmation"])
        finalist=ranking("confirmation",confirm)[0]
        log("Candidat débit "+finalist)
        def complete(profile,suite,expected):
            return sum(r["n"] for r in aggregate() if r["profil"]==profile and r["suite"] in suite)>=expected
        checks=[("holdout",["holdout"],9),("instrumentation",["instrumentation-False","instrumentation-True"],6),("seuils",["cumul-0.35","cumul-0.5","cumul-0.65"],27),("prefill",["prefill"],48)]
        pending=[name for name,keys,count in checks if not complete(finalist,keys,count)]
        if pending:pass_one(finalist,pending)
        if finalist!="none" and not complete("none",["holdout"],9):pass_one("none",["holdout"])
        # The alternative uses the identical 7 shards and the same code prompt.
        if not (OUT/"llama.json").exists():llama_trial()
    check_qwen()
    aggregate()
    (OUT/"qualification.json").write_text(json.dumps({"finalist":finalist,"confirmed":confirm}),encoding="utf-8")


if __name__=="__main__":
    if len(sys.argv)>1:
        monitored=psutil.Process(int(sys.argv[1]))
        log("Attente du criblage")
        monitored.wait()
    qualify()
