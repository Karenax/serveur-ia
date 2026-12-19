"""Summarize individual requests, excluding warm-up and the documented concurrent probe."""
import csv
import json
import statistics as stat
from collections import defaultdict
from pathlib import Path

OUT=Path(__file__).resolve().parent


def rows():
    for line in (OUT/"mesures.jsonl").read_text(encoding="utf-8").splitlines():
        yield json.loads(line)


def aggregate():
    groups=defaultdict(list)
    for r in rows():
        if r["test"]=="warmup":continue
        if r["profile"]=="cpu-lane" and r["worker_controls"].get("DS4_STREAM")!="2":continue
        if r["profile"]=="cpu2" and r["test"]=="code" and r["elapsed"]>80:continue
        groups[r["profile"],r["test"],r.get("suite","screen")].append(r)
    result=[]
    for (profile,test,suite),values in groups.items():
        rates=[r["timings"]["predicted_per_second"] for r in values]
        rx=[]
        tx=[]
        power=[]
        for r in values:
            samples=[s for s in r["samples"] if s["t"]>r["ttft"]+.25]
            if samples:
                for key,acc,unit in (("rx_KiB_s",rx,1024/1e9),("tx_KiB_s",tx,1024/1e9),("gpu_mW",power,.001)):
                    vals=[s[key] for s in samples if s.get(key) is not None]
                    if vals:acc.append(stat.mean(vals)*unit)
        def med(seq):return round(stat.median(seq),3) if seq else None
        pre=[r["timings"]["prompt_per_second"] for r in values if r["timings"].get("prompt_per_second")]
        result.append(dict(profil=profile,test=test,suite=suite,n=len(values),generation_med=med(rates),
                       generation_min=min(rates),generation_max=max(rates),ecart_type=round(stat.pstdev(rates),3),
                       prefill_med=med(pre),TTFT_s=med([r["ttft"] for r in values]),RX_Go_s=med(rx),TX_Go_s=med(tx),
                       puissance_GPU_W=med(power),cache_tokens=med([r["timings"].get("cache_n",0) for r in values]),
                       limite_atteinte=sum(r["finish"]=="length" for r in values)))
    if result:
        with (OUT/"comparatif.csv").open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=result[0].keys());w.writeheader();w.writerows(result)
    return result


if __name__=="__main__":
    aggregate()
