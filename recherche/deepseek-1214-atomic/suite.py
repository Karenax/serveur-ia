"""Continue in the same local experiment after screening, with report refresh and service checks."""
import subprocess
import sys
import threading
import time
import psutil
from pathlib import Path
OUT=Path(__file__).resolve().parent

def report(done):
    from rapport import render
    last=None
    while not done.is_set():
        try:
            stamp=(OUT/"mesures.jsonl").stat().st_mtime
            if stamp!=last:
                render()
                subprocess.run(["pwsh","-NoProfile","-File",str(OUT/"graphique.ps1")],timeout=45,check=True)
                last=stamp
        except (OSError,ValueError,subprocess.SubprocessError) as err:
            print("Actualisation différée",type(err).__name__,flush=True)
        done.wait(60)


if __name__=="__main__":
    process=psutil.Process(int(sys.argv.pop(1)))
    done=threading.Event()
    updates=threading.Thread(target=report,args=(done,),daemon=True)
    updates.start()
    probes=[]
    try:
        # Windows contention is sampled during both phases.
        probes.append(subprocess.Popen([sys.executable,"-B",str(OUT/"windows.py"),str(psutil.Process().pid)],creationflags=subprocess.CREATE_NO_WINDOW))
        process.wait()
        for filename in ("telemetrie.py","compteurs.py"):
            probes.append(subprocess.Popen([sys.executable,"-B",str(OUT/filename),str(psutil.Process().pid)],creationflags=subprocess.CREATE_NO_WINDOW))
        for entry in ("qualification.py","finaliser.py","qualite.py"):
            subprocess.run([sys.executable,"-B",str(OUT/entry)],check=True)
    finally:
        done.set()
        updates.join(50)
        from rapport import render
        render()
        subprocess.run(["pwsh","-NoProfile","-File",str(OUT/"graphique.ps1")],timeout=45)
