"""Capture per-request expert counters published by the unmodified worker."""
import json
import re
import sys
import time
from pathlib import Path
import psutil

work=Path(r"D:\temp\atomic-campagne-1214")
out=Path(__file__).with_name("compteurs-moteur.jsonl")
offset=0
identity=None
while psutil.pid_exists(int(sys.argv[1])):
    try:
        log=work/"engine.log"
        stat=log.stat()
        if identity!=stat.st_ino or stat.st_size<offset:
            offset=0
            identity=stat.st_ino
        with log.open("rb") as f:
            f.seek(offset)
            data=f.read()
        complete=data[:data.rfind(b"\n")+1]
        offset+=len(complete)
        lines=[l for l in complete.decode("utf-8","replace").splitlines() if
               re.search(r"expert cache .*hit|CPU lane .*of the experts|per position \(kept|Engram|PCIe lane:.*(split|measured)|NUMA part|CUDA0 layers",l)]
        if lines:
            cfg=json.loads((work/"trial.json").read_text(encoding="utf-8"))
            with out.open("a",encoding="utf-8") as f:
                f.write(json.dumps(dict(time=time.time(),args=cfg["args"],env=cfg["env"],lines=lines))+"\n")
    except (OSError,ValueError):
        pass
    time.sleep(1)
