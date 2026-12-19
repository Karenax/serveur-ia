"""Run the final placement and co-residency checks after the qualification process."""
import json
import sys
import subprocess
import psutil
from analyse import aggregate
from campagne import OUT,WORK,pass_one,trial_window
from cohabitation import test
from profils import save,selection
from qualification import ranking


def finish():
    if len(sys.argv)>1:psutil.Process(int(sys.argv[1])).wait()
    if not (OUT/"qualification.json").exists():raise RuntimeError("Qualification interrompue, reprise nécessaire")
    with (OUT/"bande-passante-repartie.csv").open("w") as f:
        subprocess.run([WORK/"triade.exe","spread"],stdout=f,timeout=120,check=True)
    confirmed=json.loads((OUT/"qualification.json").read_text())["confirmed"]
    cpu=next((x for x in ranking("confirmation",confirmed) if x.startswith("cpu") and x[3:].isdigit()),"cpu8")
    n=cpu[3:]
    with trial_window():
        perf,everyday,_=selection()
        if everyday not in (perf,"none"):
            pass_one(everyday,["holdout"])
        pass_one(perf,["stabilite"])
        if perf.startswith("vram") and "+" in perf:
            pass_one("none+"+perf,["holdout"])
        pass_one(perf+"+tail64",["prefill=2048"])
        pass_one("cpu-lane",["repartition"])
        pass_one("mapped64",["memoire"])
        pass_one("cache1024",["prefill=2048"])
        for policy in ("moitie","tout"):
            pass_one("split-"+policy+"-"+n,["repartition"])
    test()
    subprocess.run([sys.executable,'-B',str(OUT/'verifier-eg2.py')],check=True)
    save()
    aggregate()


if __name__=="__main__":finish()
