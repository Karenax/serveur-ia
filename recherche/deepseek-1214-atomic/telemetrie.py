"""Read the worker's existing STAT counters via the loopback HTTP monitor."""
import json
import sys
import time
from pathlib import Path
import psutil
import requests

work=Path(r"D:\temp\atomic-campagne-1214")
out=Path(__file__).with_name("telemetrie.jsonl")
parent=psutil.Process(int(sys.argv[1]))
http=requests.Session()
http.trust_env=False
previous=None
while parent.is_running():
    try:
        data=http.get("http://127.0.0.1:8081/metrics",timeout=1).json()
        counters=(data.get("tiers") or {}).get("now") or {}
        if counters and counters!=previous:
            previous=counters
            cfg=json.loads((work/"trial.json").read_text(encoding="utf-8"))
            row=dict(ts=time.time(),args=cfg["args"],env=cfg["env"],counters=counters,
                     hw={k:v for k,v in data.get("hardware",{}).items() if isinstance(v,(float,int))},
                     ctx_switches=psutil.cpu_stats().ctx_switches)
            with out.open("a",encoding="utf-8") as f:f.write(json.dumps(row)+"\n")
    except (OSError,ValueError,TypeError):
        pass
    time.sleep(2)
