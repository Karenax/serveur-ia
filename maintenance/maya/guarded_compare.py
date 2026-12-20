"""Superviseur independant du banc compare.py (Maya / Strata).

Le banc n'est jamais modifie : ce garde lance compare.py avec le meme Python,
dans un JobObject Windows prealablement arme, et surveille la machine.

Garde-fous (aucun reglage systeme touche) :

- RAM globale mesuree par psutil.virtual_memory().total - .available, toutes
  les 0,1 s des avant le lancement : arret du seul arbre du banc au-dela de
  175 Gio ; arret aussi si C libre passe sous 40 Gio ou perd >= 1 Gio par
  rapport au preflight.
- JobObject (ctypes) : CreateJobObjectW + SetInformationJobObject(9) avec
  JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE et JOB_OBJECT_LIMIT_JOB_MEMORY a 95 Gio
  (commit prive du job, pas global). AssignProcessToJobObject avant que le
  banc puisse demarrer : le processus lance est un petit bootstrap (meme
  Python) qui attend "GO" sur stdin ; l'autorisation n'est ecrite qu'apres
  affectation verifiee. Aucun acces aux handles de threads prives n'est
  necessaire (subprocess CREATE_SUSPENDED exigerait de reprendre le thread
  primaire, que Python ferme).
- Arret par TerminateJobObject sur ce seul job ; aucun autre processus n'est
  jamais tue. Handles fermes en finally (KILL_ON_JOB_CLOSE couvre un crash
  du garde).
- Refus de demarrer si port 8080 ouvert, RAM utilisee > 65 Gio ou C libre
  < 44 Gio, ou si le garde / JobObject ne peut pas etre arme.
- Apres chaque fin : attente de la sortie du modele et du Python enfant,
  puis RAM <= 65 Gio et C >= baseline - 0,5 Gio tenues 10 s consecutives,
  delai maximal 12 min ; au-dela, blocage signale. Rien n'est relance.
- TEMP/TMP forces sur le dossier de sortie (D:), HF_HOME pointe sur D:/temp
  seulement s'il n'est pas defini. Aucune variable systeme modifiee.

Sortie : un seul objet JSON sur stdout (max RAM globale, min C, resultat,
temps) + guard-<stamp>.json dans le dossier deduit de --out. Les stdout et
stderr du banc vont dans guard-<stamp>.banc.{out,err}.log, jamais sur stdout.

usage :
  python guarded_compare.py [--out DIR] [--compare PATH] -- --engine strata --draft off
  python guarded_compare.py --self-test
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    import psutil
except ImportError:  # pragma: no cover - dependance du poste de mesure
    raise SystemExit("psutil est requis pour guarded_compare.py")

if os.name != "nt":  # pragma: no cover - JobObject est specifique Windows
    raise SystemExit("guarded_compare.py est reserve a Windows (JobObject)")

GIB = 2 ** 30

# ------------------------------------------------------------------ constantes
SORTIE_DEFAUT = Path(r"D:\temp\maya-strata-20261220")
TEMP_DEFAUT = Path(r"D:\temp")
COMPARE_DEFAUT = Path(__file__).resolve().with_name("compare.py")

LIMITE_RAM_GLOBALE_GIB = 175.0      # plafond utilisateur strict (total - available)
LIMITE_JOB_GIB = 95.0               # commit prive du JobObject
RAM_DEMARRAGE_MAX_GIB = 65.0        # refus au preflight
C_DEMARRAGE_MIN_GIB = 44.0          # refus au preflight
C_RUN_MIN_GIB = 40.0                # arret pendant le banc
C_BAISSE_MAX_GIB = 1.0              # arret si C perd >= 1 Gio vs preflight
RAM_REPOS_MAX_GIB = 65.0            # condition de retour au repos
C_REPOS_MARGE_GIB = 0.5             # C >= baseline - 0,5 Gio
REPOS_DUREE_S = 10.0                # duree de la fenetre de repos
REPOS_DELAI_S = 720.0               # 12 min max apres la fin du banc
ECHANTILLON_S = 0.1
PORT_BANC = 8080

JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3

PROCESS_TERMINATE = 0x0001
PROCESS_SET_QUOTA = 0x0100
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
WAIT_TIMEOUT = 0x102
MAX_PIDS_JOB = 2048

# Bootstrap : le banc ne peut demarrer qu'apres autorisation explicite.
_BOOTSTRAP = """
import subprocess
import sys

ligne = sys.stdin.readline().strip()
if ligne != "GO":
    sys.stderr.write("bootstrap : autorisation absente, banc non lance\\n")
    sys.exit(7)
sys.exit(subprocess.call([sys.executable, *sys.argv[1:]], stdin=subprocess.DEVNULL))
"""


# ------------------------------------------------------------------ JobObject
class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _BASIC_LIMIT(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wt.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wt.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wt.DWORD),
        ("SchedulingClass", wt.DWORD),
    ]


class _EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC_LIMIT),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _PID_LIST_HEAD(ctypes.Structure):
    _fields_ = [("NumberOfAssignedProcesses", wt.DWORD),
                ("NumberOfProcessIdsInList", wt.DWORD)]


class _PID_LIST(ctypes.Structure):
    _fields_ = [("Head", _PID_LIST_HEAD),
                ("ProcessIdList", ctypes.c_size_t * MAX_PIDS_JOB)]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wt.LPCWSTR)
kernel32.CreateJobObjectW.restype = wt.HANDLE
kernel32.SetInformationJobObject.argtypes = (wt.HANDLE, ctypes.c_int,
                                             ctypes.c_void_p, wt.DWORD)
kernel32.SetInformationJobObject.restype = wt.BOOL
kernel32.QueryInformationJobObject.argtypes = (wt.HANDLE, ctypes.c_int,
                                               ctypes.c_void_p, wt.DWORD,
                                               ctypes.POINTER(wt.DWORD))
kernel32.QueryInformationJobObject.restype = wt.BOOL
kernel32.AssignProcessToJobObject.argtypes = (wt.HANDLE, wt.HANDLE)
kernel32.AssignProcessToJobObject.restype = wt.BOOL
kernel32.TerminateJobObject.argtypes = (wt.HANDLE, wt.UINT)
kernel32.TerminateJobObject.restype = wt.BOOL
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.CloseHandle.restype = wt.BOOL
kernel32.WaitForSingleObject.argtypes = (wt.HANDLE, wt.DWORD)
kernel32.WaitForSingleObject.restype = wt.DWORD


def _erreur(quoi: str) -> OSError:
    return OSError(ctypes.get_last_error(), f"{quoi} : {ctypes.FormatError()}")


def pid_actif(pid: int) -> bool:
    """Vrai si le processus existe encore (handle ouvert, jamais de kill ici)."""
    handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION,
                                  False, int(pid))
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
    finally:
        kernel32.CloseHandle(handle)


class JobGarde:
    """JobObject Windows qui borne et permet d'arreter le seul arbre du banc."""

    def __init__(self, limite_gib: float = LIMITE_JOB_GIB):
        self.handle = kernel32.CreateJobObjectW(None, None)
        if not self.handle:
            raise _erreur("CreateJobObjectW")
        try:
            info = _EXTENDED_LIMIT()
            info.BasicLimitInformation.LimitFlags = (
                JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_JOB_MEMORY)
            info.JobMemoryLimit = int(limite_gib * GIB)
            if not kernel32.SetInformationJobObject(
                    self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                    ctypes.byref(info), ctypes.sizeof(info)):
                raise _erreur("SetInformationJobObject")
            self.limites = self.lire_limites()
            if (self.limites["flags"] & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE) == 0:
                raise OSError("JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE non applique")
            if (self.limites["flags"] & JOB_OBJECT_LIMIT_JOB_MEMORY) == 0:
                raise OSError("JOB_OBJECT_LIMIT_JOB_MEMORY non applique")
            if self.limites["job_commit_gib"] < limite_gib - 0.01:
                raise OSError("limite de commit du job non appliquee")
        except BaseException:
            kernel32.CloseHandle(self.handle)
            self.handle = None
            raise

    def lire_limites(self) -> dict:
        info = _EXTENDED_LIMIT()
        if not kernel32.QueryInformationJobObject(
                self.handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                ctypes.byref(info), ctypes.sizeof(info), None):
            raise _erreur("QueryInformationJobObject(limites)")
        return {"flags": int(info.BasicLimitInformation.LimitFlags),
                "job_commit_gib": round(info.JobMemoryLimit / GIB, 3),
                "pic_job_gib": round(info.PeakJobMemoryUsed / GIB, 2)}

    def pids(self) -> list[int]:
        buf = _PID_LIST()
        if not kernel32.QueryInformationJobObject(
                self.handle, JOB_OBJECT_BASIC_PROCESS_ID_LIST,
                ctypes.byref(buf), ctypes.sizeof(buf), None):
            raise _erreur("QueryInformationJobObject(pids)")
        n = min(int(buf.Head.NumberOfProcessIdsInList), MAX_PIDS_JOB)
        return [int(buf.ProcessIdList[i]) for i in range(n)]

    def pids_actifs(self) -> list[int]:
        return [pid for pid in self.pids() if pid_actif(pid)]

    def affecter(self, pid: int) -> None:
        handle = kernel32.OpenProcess(
            PROCESS_SET_QUOTA | PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION,
            False, int(pid))
        if not handle:
            raise _erreur("OpenProcess")
        try:
            if not kernel32.AssignProcessToJobObject(self.handle, handle):
                raise _erreur("AssignProcessToJobObject")
        finally:
            kernel32.CloseHandle(handle)

    def verifier_appartenance(self, pid: int, delai: float = 3.0) -> bool:
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            if int(pid) in self.pids():
                return True
            time.sleep(0.05)
        return int(pid) in self.pids()

    def arreter(self, code: int = 1) -> bool:
        if not self.handle:
            return False
        return bool(kernel32.TerminateJobObject(self.handle, code))

    def fermer(self) -> list[int]:
        """Arrete ce qui resterait dans le job, puis ferme le handle.

        KILL_ON_JOB_CLOSE garantit l'arret de l'arbre meme si le garde meurt ;
        seuls les pids de ce job sont concernes.
        """
        restants = []
        if self.handle:
            try:
                restants = self.pids_actifs()
                if restants:
                    self.arreter(1)
                    fin = time.monotonic() + 5.0
                    while time.monotonic() < fin and self.pids_actifs():
                        time.sleep(0.1)
            except OSError:
                pass
            finally:
                kernel32.CloseHandle(self.handle)
                self.handle = None
        return restants


# ------------------------------------------------------------------- mesures
def mesurer_maintenant() -> tuple[float, float]:
    vm = psutil.virtual_memory()
    ram_gib = (vm.total - vm.available) / GIB
    c_gib = shutil.disk_usage("C:\\").free / GIB
    return ram_gib, c_gib


def port_ouvert(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        try:
            return s.connect_ex(("127.0.0.1", port)) == 0
        except OSError:
            return False


def mesurer_preflight() -> dict:
    ram, c = mesurer_maintenant()
    return {"ram_utilisee_gib": round(ram, 2), "c_libre_gib": round(c, 2),
            "port_8080_ouvert": port_ouvert(PORT_BANC), "epoch": round(time.time(), 3)}


def refus_preflight(p: dict) -> str | None:
    if p["port_8080_ouvert"]:
        return f"port {PORT_BANC} ouvert : arreter le service avant le banc"
    if p["ram_utilisee_gib"] > RAM_DEMARRAGE_MAX_GIB:
        return (f"RAM utilisee {p['ram_utilisee_gib']} Gio > "
                f"{RAM_DEMARRAGE_MAX_GIB:g} Gio")
    if p["c_libre_gib"] < C_DEMARRAGE_MIN_GIB:
        return f"C libre {p['c_libre_gib']} Gio < {C_DEMARRAGE_MIN_GIB:g} Gio"
    return None


def evaluer_seuils(ram_gib: float, c_gib: float, preflight: dict) -> str | None:
    """Motif d'arret, ou None. Fonction pure (testee par --self-test)."""
    if ram_gib > LIMITE_RAM_GLOBALE_GIB:
        return f"ram_globale {ram_gib:.1f} > {LIMITE_RAM_GLOBALE_GIB:g} Gio"
    if c_gib < C_RUN_MIN_GIB:
        return f"c_libre {c_gib:.1f} < {C_RUN_MIN_GIB:g} Gio"
    if preflight["c_libre_gib"] - c_gib >= C_BAISSE_MAX_GIB:
        return (f"c_baisse {preflight['c_libre_gib'] - c_gib:.1f} >= "
                f"{C_BAISSE_MAX_GIB:g} Gio")
    return None


class Moniteur(threading.Thread):
    """Echantillonne RAM globale et C libre toutes les 0,1 s et arrete le job."""

    def __init__(self, preflight: dict, garde: JobGarde,
                 periode: float = ECHANTILLON_S, lecteur=mesurer_maintenant):
        super().__init__(name="garde-memoire", daemon=True)
        self.preflight = preflight
        self.garde = garde
        self.periode = periode
        self._lecteur = lecteur
        self._arret = threading.Event()
        self._verrou = threading.Lock()
        self._courant = (preflight["ram_utilisee_gib"], preflight["c_libre_gib"])
        self.ram_max_gib = preflight["ram_utilisee_gib"]
        self.c_min_gib = preflight["c_libre_gib"]
        self.echantillons = 0
        self.actif = False
        self.abort: dict | None = None
        self.erreur: str | None = None
        self.t0 = time.monotonic()

    def activer(self) -> None:
        with self._verrou:
            self.actif = True

    def desactiver(self) -> None:
        with self._verrou:
            self.actif = False

    def courant(self) -> tuple[float, float, int]:
        with self._verrou:
            return self._courant[0], self._courant[1], self.echantillons

    def _passe(self) -> None:
        ram, c = self._lecteur()
        motif = None
        with self._verrou:
            self.echantillons += 1
            self._courant = (ram, c)
            self.ram_max_gib = max(self.ram_max_gib, ram)
            self.c_min_gib = min(self.c_min_gib, c)
            if self.actif and self.abort is None:
                motif = evaluer_seuils(ram, c, self.preflight)
                if motif:
                    self.abort = {"motif": motif, "ram_gib": round(ram, 2),
                                  "c_libre_gib": round(c, 2),
                                  "t_s": round(time.monotonic() - self.t0, 1)}
        if motif:
            self.garde.arreter(1)

    def run(self) -> None:
        while not self._arret.is_set():
            debut = time.monotonic()
            try:
                self._passe()
            except Exception as e:  # noqa: BLE001 - une garde muette ne protege rien
                with self._verrou:
                    if self.erreur is None:
                        self.erreur = f"{type(e).__name__}: {e}"
                    if self.abort is None:
                        self.abort = {"motif": f"mesure_garde: {self.erreur}",
                                      "ram_gib": None, "c_libre_gib": None,
                                      "t_s": round(time.monotonic() - self.t0, 1)}
                self.garde.arreter(1)
            reste = self.periode - (time.monotonic() - debut)
            if reste > 0:
                self._arret.wait(reste)

    def stopper(self) -> None:
        self._arret.set()
        self.join(timeout=3.0)


def attendre_repos(garde: JobGarde, mon: Moniteur, preflight: dict,
                   duree=REPOS_DUREE_S, delai=REPOS_DELAI_S) -> dict:
    """Attend arbre sorti + RAM <= 65 Gio + C >= baseline-0,5 pendant `duree`."""
    t0 = time.monotonic()
    depuis = None
    restants: list[int] = []
    while True:
        restants = garde.pids_actifs()
        ram, c, _ = mon.courant()
        now = time.monotonic()
        critere = (not restants and ram <= RAM_REPOS_MAX_GIB
                   and c >= preflight["c_libre_gib"] - C_REPOS_MARGE_GIB)
        if critere:
            if depuis is None:
                depuis = now
            if now - depuis >= duree:
                return {"revenu": True, "attente_s": round(now - t0, 1),
                        "restants_pids": [], "ram_gib": round(ram, 2),
                        "c_libre_gib": round(c, 2)}
        else:
            depuis = None
        if now - t0 >= delai:
            return {"revenu": False, "attente_s": round(now - t0, 1),
                    "restants_pids": restants, "ram_gib": round(ram, 2),
                    "c_libre_gib": round(c, 2),
                    "motif": "arbre ou seuils non revenus au repos"}
        time.sleep(ECHANTILLON_S)


# ----------------------------------------------------------------------- CLI
def analyser_cli(argv: list[str]) -> tuple[argparse.Namespace, list[str]]:
    if "--" in argv:
        i = argv.index("--")
        propres, transmis = argv[:i], argv[i + 1:]
    else:
        propres, transmis = argv, []
    p = argparse.ArgumentParser(
        prog="guarded_compare.py",
        description="Superviseur JobObject + RAM/disque autour du banc compare.py")
    p.add_argument("--out", type=Path,
                   help="dossier des mesures ; transmis a compare.py s'il ne l'a pas")
    p.add_argument("--compare", type=Path, default=COMPARE_DEFAUT,
                   help="chemin de compare.py (defaut : a cote du garde)")
    p.add_argument("--self-test", action="store_true",
                   help="teste JobObject, gating et arret avec un enfant factice")
    args = p.parse_args(propres)
    args.transmis = transmis
    return args, transmis


def _out_transmis(transmis: list[str]) -> Path | None:
    trouve = None
    for i, a in enumerate(transmis):
        if a == "--out":
            if i + 1 >= len(transmis):
                raise ValueError("--out transmis sans valeur")
            trouve = Path(transmis[i + 1])
        elif a.startswith("--out="):
            trouve = Path(a.split("=", 1)[1])
    return trouve


def resoudre_sortie(args: argparse.Namespace) -> tuple[Path, list[str]]:
    transmis = list(args.transmis)
    out_banc = _out_transmis(transmis)
    if args.out is not None and out_banc is not None:
        if Path(args.out) != out_banc:
            raise ValueError("--out fourni deux fois avec des valeurs differentes")
    sortie = Path(args.out) if args.out is not None else (out_banc or SORTIE_DEFAUT)
    if args.out is not None and out_banc is None:
        transmis += ["--out", str(args.out)]
    return sortie, transmis


def construire_env(sortie: Path, temp_dir: Path) -> dict:
    """Enfant garde sur D: pour ses ecrits temporaires ; rien de systeme touche."""
    env = dict(os.environ)
    env["TEMP"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    if not env.get("HF_HOME"):
        env["HF_HOME"] = str(temp_dir / "hf-home")
    return env


# -------------------------------------------------------------------- rapport
def base_rapport(stamp: str, sortie: Path, compare: Path) -> dict:
    return {
        "stamp": stamp,
        "resultat": "erreur_garde",
        "motif": None,
        "ram_max_gib": None,
        "c_min_gib": None,
        "preflight": None,
        "code_banc": None,
        "banc_s": None,
        "supervision_s": None,
        "repos": None,
        "arbre_restant_pids": [],
        "limites": {
            "ram_globale_gib": LIMITE_RAM_GLOBALE_GIB,
            "job_commit_gib": LIMITE_JOB_GIB,
            "ram_demarrage_gib": RAM_DEMARRAGE_MAX_GIB,
            "c_demarrage_gib": C_DEMARRAGE_MIN_GIB,
            "c_min_gib": C_RUN_MIN_GIB,
            "c_baisse_gib": C_BAISSE_MAX_GIB,
            "echantillon_s": ECHANTILLON_S,
        },
        "compare": str(compare),
        "fichier_garde": None,
        "journaux": None,
    }


def ecrire_rapport(sortie: Path, stamp: str, rapport: dict) -> Path | None:
    try:
        sortie.mkdir(parents=True, exist_ok=True)
        chemin = sortie / f"guard-{stamp}.json"
        chemin.write_text(json.dumps(rapport, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        return chemin
    except OSError:
        return None


def publier(rapport: dict) -> None:
    print(json.dumps(rapport, ensure_ascii=False), flush=True)


# ------------------------------------------------------------------ execution
def executer(args: argparse.Namespace) -> int:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    compare = Path(args.compare)
    try:
        sortie, transmis = resoudre_sortie(args)
    except ValueError as e:
        publier({"resultat": "erreur_garde", "motif": str(e)})
        return 5

    rapport = base_rapport(stamp, sortie, compare)
    code_retour = 5
    garde = None
    mon = None
    t_debut = time.monotonic()
    try:
        if not compare.is_file():
            raise FileNotFoundError(f"compare.py introuvable : {compare}")

        preflight = mesurer_preflight()
        rapport["preflight"] = preflight
        refus = refus_preflight(preflight)
        if refus:
            rapport.update(resultat="refus", motif=refus,
                           supervision_s=round(time.monotonic() - t_debut, 2))
            code_retour = 4
            return code_retour

        garde = JobGarde(LIMITE_JOB_GIB)
        mon = Moniteur(preflight, garde)
        mon.start()

        sortie.mkdir(parents=True, exist_ok=True)
        temp_dir = sortie if str(sortie).upper().startswith("D:") else (
            TEMP_DEFAUT / f"guard-{stamp}")
        temp_dir.mkdir(parents=True, exist_ok=True)
        env = construire_env(sortie, temp_dir)
        rapport["journaux"] = {
            "sortie": str(sortie / f"guard-{stamp}.banc.out.log"),
            "erreur": str(sortie / f"guard-{stamp}.banc.err.log"),
            "temp": str(temp_dir),
        }

        with open(sortie / f"guard-{stamp}.banc.out.log", "w",
                  encoding="utf-8") as f_out, \
                open(sortie / f"guard-{stamp}.banc.err.log", "w",
                     encoding="utf-8") as f_err:
            proc = subprocess.Popen(
                [sys.executable, "-c", _BOOTSTRAP, str(compare), *transmis],
                stdin=subprocess.PIPE, stdout=f_out, stderr=f_err,
                cwd=str(sortie), env=env, text=True,
                encoding="utf-8", errors="replace")
            try:
                # Affectation obligatoire avant toute autorisation de demarrer ;
                # en cas d'echec, la fermeture de stdin fait sortir le bootstrap.
                garde.affecter(proc.pid)
                if not garde.verifier_appartenance(proc.pid):
                    raise OSError("bootstrap non visible dans le JobObject")
                mon.activer()
                assert proc.stdin is not None
                if mon.abort is None:
                    try:
                        proc.stdin.write("GO\n")
                        proc.stdin.flush()
                    except OSError:
                        if mon.abort is None:
                            raise
                # Si un seuil a deja ete franchi, le banc n'est pas autorise :
                # la fermeture de stdin fait sortir le bootstrap sans le lancer.

                t_banc = time.monotonic()
                while proc.poll() is None:
                    time.sleep(ECHANTILLON_S)
                code_banc = proc.wait()
                if proc.stdin:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                rapport["banc_s"] = round(time.monotonic() - t_banc, 1)
                rapport["code_banc"] = code_banc

                mon.desactiver()
                rapport["repos"] = attendre_repos(garde, mon, preflight)
                if not rapport["repos"]["revenu"]:
                    rapport["resultat"] = "blocage_apres_fin"
                    rapport["motif"] = rapport["repos"].get("motif")
                    code_retour = 6
                elif mon.abort:
                    rapport["resultat"] = "arret_garde"
                    rapport["motif"] = mon.abort["motif"]
                    rapport["arret"] = mon.abort
                    code_retour = 3
                elif code_banc != 0:
                    rapport["resultat"] = "banc_echec"
                    rapport["motif"] = f"compare.py a retourne {code_banc}"
                    code_retour = 2
                else:
                    rapport["resultat"] = "ok"
                    code_retour = 0
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                if proc.poll() is None:
                    # Le job est deja arme : l'arret ne vise que cet arbre.
                    garde.arreter(1)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
    except FileNotFoundError as e:
        rapport.update(resultat="erreur_garde", motif=str(e))
    except OSError as e:
        rapport.update(resultat="erreur_garde", motif=f"{type(e).__name__}: {e}")
    except Exception as e:  # noqa: BLE001 - jamais masquer : on consigne tel quel
        rapport.update(resultat="erreur_garde", motif=f"{type(e).__name__}: {e}")
    finally:
        if mon is not None:
            try:
                mon.stopper()
            except Exception:  # noqa: BLE001
                pass
        if garde is not None:
            try:
                restants = garde.fermer()
                rapport["arbre_restant_pids"] = restants
                if restants and rapport["resultat"] not in ("refus",):
                    rapport["motif"] = (rapport["motif"] or "") + \
                        f" ; arbre restant arrete {restants}"
            except Exception as e:  # noqa: BLE001
                rapport["motif"] = (rapport["motif"] or "") + \
                    f" ; fermeture job : {type(e).__name__}: {e}"
        if mon is not None:
            rapport["ram_max_gib"] = round(mon.ram_max_gib, 2)
            rapport["c_min_gib"] = round(mon.c_min_gib, 2)
        rapport["supervision_s"] = round(time.monotonic() - t_debut, 1)
        rapport["fichier_garde"] = str(ecrire_rapport(sortie, stamp, rapport) or "")
        publier(rapport)
    return code_retour


# ------------------------------------------------------------------ self-test
def _controle(nom: str, ok: bool, detail: str = "") -> dict:
    return {"controle": nom, "ok": bool(ok), "detail": detail}


def self_test() -> int:
    controles: list[dict] = []
    tmp = Path(tempfile.mkdtemp(prefix="guard-selftest-",
                                dir=str(TEMP_DEFAUT)))
    voisin = None
    try:
        # 1. seuils (fonction pure) : RAM globale, C bas, baisse C
        p = {"c_libre_gib": 45.0}
        cas = [
            (176.0, 45.0, p, True, "ram_globale"),
            (10.0, 39.9, p, True, "c_libre"),
            (10.0, 43.9, p, True, "c_baisse"),
            (10.0, 44.5, p, False, None),
            (174.9, 44.1, p, False, None),
        ]
        ok = all((evaluer_seuils(r, c, pf) is not None) == attendu
                 and (motif is None or motif in (evaluer_seuils(r, c, pf) or ""))
                 for r, c, pf, attendu, motif in cas)
        controles.append(_controle("seuils", ok))

        # 2. job arme avec les deux limites
        garde = JobGarde(LIMITE_JOB_GIB)
        lim = garde.lire_limites()
        controles.append(_controle(
            "job_limites",
            lim["job_commit_gib"] >= LIMITE_JOB_GIB - 0.01
            and lim["flags"] & JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE != 0
            and lim["flags"] & JOB_OBJECT_LIMIT_JOB_MEMORY != 0,
            json.dumps(lim)))

        # 3. un processus hors job, pour prouver qu'il n'est pas tue
        voisin = subprocess.Popen([sys.executable, "-c",
                                   "import time; time.sleep(120)"],
                                  stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)

        # 4. gating : le banc factice ne demarre qu'apres GO
        proc = subprocess.Popen(
            [sys.executable, "-c", _BOOTSTRAP, sys.executable, "-c",
             "import time\nprint('banc factice', flush=True)\ntime.sleep(300)"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, text=True)
        garde.affecter(proc.pid)
        avant = garde.pids()
        seul = avant == [proc.pid]
        assert proc.stdin is not None
        proc.stdin.write("GO\n")
        proc.stdin.flush()
        fin = time.monotonic() + 15.0
        deux = []
        while time.monotonic() < fin:
            deux = garde.pids()
            if len(deux) >= 2:
                break
            time.sleep(0.05)
        controles.append(_controle(
            "gating_job", seul and len(deux) >= 2,
            f"avant={avant} apres={deux}"))

        # 5. chemin d'arret : TerminateJobObject vide l'arbre, voisin intact
        t0 = time.monotonic()
        garde.arreter(1)
        fini = False
        while time.monotonic() - t0 < 5.0:
            if not garde.pids_actifs():
                fini = True
                break
            time.sleep(0.05)
        reste = garde.pids_actifs()
        voisin_vivant = voisin.poll() is None
        controles.append(_controle("arret_job", fini, f"restants={reste}"))
        controles.append(_controle("voisin_intact", voisin_vivant))
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        if proc.stdin:
            try:
                proc.stdin.close()
            except OSError:
                pass

        # 6. retour au repos : lecture injectee (la machine peut deja depasser
        #    65 Gio utilises, ce qui rendrait le test non deterministe).
        preflight_factice = {"c_libre_gib": 49.4, "ram_utilisee_gib": 10.0,
                             "port_8080_ouvert": False, "epoch": 0.0}
        mon = Moniteur(preflight_factice, garde, lecteur=lambda: (10.0, 49.0))
        mon._passe()
        repos = attendre_repos(garde, mon, preflight_factice, duree=0.5, delai=5.0)
        controles.append(_controle("repos", repos["revenu"], json.dumps(repos)))
        mon_bloque = Moniteur(preflight_factice, garde,
                              lecteur=lambda: (10.0, 44.0))
        mon_bloque._passe()
        repos_ko = attendre_repos(garde, mon_bloque, preflight_factice,
                                  duree=0.3, delai=0.6)
        controles.append(_controle("repos_non_revenu", not repos_ko["revenu"],
                                   json.dumps(repos_ko)))

        # 7. seuil arme : RAM injectee au-dela de 175 Gio -> job vide
        petit = subprocess.Popen(
            [sys.executable, "-c", _BOOTSTRAP, sys.executable, "-c",
             "import time; time.sleep(300)"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, text=True)
        garde.affecter(petit.pid)
        assert petit.stdin is not None
        petit.stdin.write("GO\n")
        petit.stdin.flush()
        fin = time.monotonic() + 10.0
        while time.monotonic() < fin and len(garde.pids()) < 2:
            time.sleep(0.05)
        mon2 = Moniteur(mesurer_preflight(), garde,
                        lecteur=lambda: (176.0, 50.0))
        mon2.activer()
        mon2.start()
        t0 = time.monotonic()
        vide = False
        while time.monotonic() - t0 < 5.0:
            if not garde.pids_actifs():
                vide = True
                break
            time.sleep(0.05)
        mon2.stopper()
        controles.append(_controle(
            "seuil_ram_arrete", vide and bool(mon2.abort),
            json.dumps(mon2.abort)))
        try:
            petit.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        if petit.stdin:
            try:
                petit.stdin.close()
            except OSError:
                pass

        garde.fermer()
    except Exception as e:  # noqa: BLE001 - consigner, ne pas masquer
        controles.append(_controle("exception", False, f"{type(e).__name__}: {e}"))
    finally:
        if voisin is not None and voisin.poll() is None:
            voisin.terminate()
            try:
                voisin.wait(timeout=5)
            except subprocess.TimeoutExpired:
                voisin.kill()
                voisin.wait(timeout=5)
        shutil.rmtree(tmp, ignore_errors=True)

    ok = all(c["ok"] for c in controles)
    publier({"self_test": "ok" if ok else "echec", "controles": controles})
    return 0 if ok else 1


def principal(argv: list[str] | None = None) -> int:
    args, _ = analyser_cli(list(sys.argv[1:] if argv is None else argv))
    if args.self_test:
        return self_test()
    try:
        return executer(args)
    except KeyboardInterrupt:
        publier({"resultat": "erreur_garde", "motif": "interruption utilisateur"})
        return 5


if __name__ == "__main__":
    raise SystemExit(principal())
