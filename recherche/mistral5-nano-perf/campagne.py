"""Campagne NemoChonk 1.2.26 (maya-nemochonk --serve, stdio) sur NemoChonk Nano 95B A7B.

Trois modeles : Maya-L, Maya-M et Maya-U (Unsloth Q8_K_XL, MTP en GGUF separe), chacun avec
le MTP desactive puis actif. Chaque profil est mesure selon --expert-phases : un premier
demarrage sur un profil expert neuf
(.nc_eprof absent, experts froids), puis un second demarrage sur ce meme profil expert
desormais chaud. A chaque demarrage, les prompts sont lus froids (KV vide, reused=0)
puis repetes immediatement (KV chaud, reused>0 attendu).

Les poids ne sont jamais instrumentes : les temps viennent des lignes PP / STAT / DP /
DONE du protocole, le materiel de NVML (PCIe, occupation, VRAM, horloge) echantillonne
toutes les 100 ms et integre seulement pendant le decodage (fin DONE - decode_ms), et
de psutil pour le processus du moteur.

usage (venv Maya : tokenizers, psutil, requests) :
  python campagne.py --profiles L,M --mtp off,mtp --prompt-count 5 --length 128
  python campagne.py --profiles U --mtp mtp --expert-phases froid,chaud
  python campagne.py --exe E:\\Maya\\build\\maya-nemochonk.exe --expert-phases froid --trace-dll <DLL CUPTI absolue>

Les mesures sont ecrites phase par phase (mesures-<stamp>.jsonl, resume-<stamp>.csv) et
chaque phase a son fichier de configuration (config-<profil>-<mtp>-<etat_expert>-<stamp>.json).

Aucun fichier hors de D:\\temp\\maya-nano-mesures n'est ecrit (hors arret/relance du
lanceur Qwen, restaure en finally).
"""
from __future__ import annotations

import argparse
import csv
import ctypes as C
import hashlib
import json
import os
import queue
import re
import statistics
import struct
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import psutil
import requests

MAYA = Path(r"E:\Maya")
MODELES = Path(r"H:\Maya-data\models")
TOKENISEUR = MODELES / "NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF" / "maya-nemochonk" / "tokenizer"
TRAVAIL = Path(r"D:\temp\maya-nano-mesures")
OUTILS_CUPTI = Path(r"D:\temp\maya-nemochonk-instrumentation")
KIARA = "http://127.0.0.1:8765"
QWEN = "http://127.0.0.1:8080"
EG2 = "http://127.0.0.1:8766"
PROFIL_FRED = Path(r"D:\Kiara\donnees-lanceur\clients\Accès serveur Fred.exe")

MODELES_PROFILS = {
    "L": MODELES / "NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF" / "Maya-L" /
         "NemoChonk-Nano-95B-A7B-Preview-Maya-L-MXFP4-00001-of-00002.gguf",
    "M": MODELES / "NemoChonk-Nano-95B-A7B-Preview-Maya-GGUF" / "Maya-M" /
         "NemoChonk-Nano-95B-A7B-Preview-Maya-M-IQ3_S-00001-of-00002.gguf",
    "U": MODELES / "Unsloth-NemoChonk-Nano-95B-A7B-Preview-GGUF" / "UD-Q8_K_XL" /
         "NemoChonk-Nano-95B-A7B-Preview-UD-Q8_K_XL-00001-of-00002.gguf",
}

# Drafter MTP separe (uniquement pour le profil U : le pack Unsloth n'a pas de bloc MTP integre).
MTP_SEPARE_U = MODELES / "Unsloth-NemoChonk-Nano-95B-A7B-Preview-GGUF" / \
    "mtp-NemoChonk-Nano-95B-A7B-Preview-Q8_0.gguf"
MTP_PROFILS = {"U": MTP_SEPARE_U}

PROMPTS = [
    ("fr-chaleur", "Explique en cinq phrases comment une pompe a chaleur chauffe une maison en hiver. "
                   "Distingue les echanges de chaleur, le compresseur et la consommation electrique, "
                   "puis indique ce qui change quand la temperature exterieure descend sous zero."),
    ("fr-atelier", "Un atelier dispose de trois machines. Chaque piece demande deux minutes sur A, "
                   "puis trois minutes sur B, puis une minute sur C, et chaque machine ne traite qu'une "
                   "piece a la fois. Donne le temps minimal pour dix pieces, justifie la borne et decris "
                   "un ordonnancement qui l'atteint."),
    ("fr-memo", "Redige un court memo interne qui annonce le report d'une livraison de deux semaines. "
                "Rappelle la cause, la nouvelle date, ce que les equipes doivent faire d'ici la, "
                "et termine par le contact a joindre en cas de blocage."),
    ("en-merge", "Write a Python function merge_intervals that merges closed intervals, leaves its "
                 "input unchanged, and returns sorted tuples. Provide four assertions covering distinct "
                 "edge cases, including nested and touching intervals."),
    ("en-prefix", "Compare two designs for a prefix cache in an inference server: one keyed by exact "
                  "token ids, the other by a rolling hash of the last block. Discuss memory, collisions, "
                  "invalidation and the effect on time to first token."),
]

FILLER = (
    " Precise ensuite les hypotheses retenues, l'unite de chaque grandeur citee et le raisonnement "
    "qui relie les etapes, puis resume la conclusion en une phrase. Ajoute un exemple chiffre "
    "coherent avec les valeurs donnees et verifie que les unites restent homogenes."
)


# --------------------------------------------------------------------------- outils
def get(url: str):
    reponse = requests.get(url, timeout=8)
    reponse.raise_for_status()
    return reponse.json()


def wait_until(check, seconds, description):
    fin = time.monotonic() + seconds
    while time.monotonic() < fin:
        try:
            if check():
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    raise RuntimeError(description)


def switch(action: str, settings: dict):
    """Arret / demarrage du service Qwen par l'API du lanceur Kiara."""
    page = requests.get(KIARA, timeout=8).text
    token = re.search(r'name="launcher-token" content="([A-Za-z0-9_-]+)"', page)[1]
    reponse = requests.post(KIARA + "/api/" + action, json=settings if action == "start" else {},
                            headers={"X-Launcher-Token": token, "Origin": KIARA}, timeout=120)
    reponse.raise_for_status()


def port_ouvert(port: int) -> bool:
    return any(c.status == "LISTEN" and c.laddr.port == port for c in psutil.net_connections("inet"))


def jeton_fred() -> str:
    with PROFIL_FRED.open("rb") as f:
        f.seek(-16, 2)
        taille, tag = struct.unpack("<I12s", f.read(16))
        if tag != b"QWENPROFILE1" or not 1 <= taille <= 65536:
            raise ValueError("Profil Fred indisponible")
        f.seek(-16 - taille, 2)
        return json.loads(f.read(taille))["token"]


def eg2() -> dict:
    """Etat du service de vectorisation (EG2) : 768 dimensions et carte attendue."""
    try:
        token = jeton_fred()
        http = requests.Session()
        http.trust_env = False
        debut = time.monotonic()
        r = http.post(EG2 + "/v1/embeddings", timeout=45, allow_redirects=False,
                      headers={"Authorization": "Bearer " + token, "X-Fred-Agent-Protocol": "4"},
                      json={"model": "google/embeddinggemma-2", "input": "Controle synthetique.",
                            "input_type": "query"})
        r.raise_for_status()
        charge = r.json()
        vecteur = charge["data"][0]["embedding"]
        gpu = get(KIARA + "/api/knowledge")["engine"]["gpu_name"]
        return {"ok": r.status_code == 200 and len(vecteur) == 768 and gpu == "Quadro P2200",
                "gpu": gpu, "dimensions": len(vecteur), "duree_s": round(time.monotonic() - debut, 3)}
    except Exception as e:  # noqa: BLE001 - l'etat est consigne, jamais invente
        return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}


def exiger_eg2(etape: str) -> dict:
    etat = eg2()
    if not etat.get("ok"):
        raise RuntimeError(f"EG2 non pret ({etape}) : {etat}")
    return etat


# --------------------------------------------------------------------- tokenisation
class Tokeniseur:
    """Tokeniseur du modele Maya : tokenizers.Tokenizer.from_file, sinon l'implementation du serveur.

    Le tokenizer.json du pack Maya est un descriptif GGUF (modele gpt2, pre-tokenizer tekken),
    pas un fichier Hugging Face : `tokenizers` le refuse et le repli sur tools/strata_tokenizer.py
    (celui du serveur) donne les memes ids, sans BOS ajoute.
    """

    def __init__(self, dossier: Path):
        self.source = ""
        self._hf = None
        self._maya = None
        try:
            from tokenizers import Tokenizer as HFTokenizer
            self._hf = HFTokenizer.from_file(str(dossier / "tokenizer.json"))
            self.source = "tokenizers.Tokenizer.from_file"
        except Exception:  # noqa: BLE001 - pack Maya, pas un tokenizer.json Hugging Face
            sys.path.insert(0, str(MAYA / "tools"))
            import strata_tokenizer
            self._maya = strata_tokenizer.Tokenizer.from_dir(dossier)
            self.source = "strata_tokenizer.Tokenizer.from_dir"

    def ids(self, texte: str) -> list[int]:
        if self._hf is not None:
            return list(self._hf.encode(texte, add_special_tokens=False).ids)
        return list(self._maya.encode(texte))


def construire_prompts(longueur: int, nombre: int) -> list[dict]:
    """`nombre` prompts distincts de `longueur` ids exactement, sans BOS, premiere id distincte."""
    tokeniseur = Tokeniseur(TOKENISEUR)
    prompts: list[dict] = []
    for rang, (nom, texte) in enumerate(PROMPTS[:nombre]):
        essais = 0
        while len(tokeniseur.ids(texte)) < longueur:  # etoffer jusqu'a depasser la longueur demandee
            texte += FILLER
            essais += 1
            if essais > 8:
                raise RuntimeError("prompt impossible a etoffer")
        ids = tokeniseur.ids(texte)[:longueur]
        while len(ids) < longueur:
            ids += tokeniseur.ids(FILLER)[: longueur - len(ids)]
        garde = 0
        while any(p["ids"][0] == ids[0] for p in prompts) and garde < 12:
            texte = ("Sujet " + "ABCDEFGHIJKL"[len(prompts) + garde] + ". ") + texte
            ids = tokeniseur.ids(texte)[:longueur]
            garde += 1
        if any(p["ids"][0] == ids[0] for p in prompts):
            raise RuntimeError("premiere id non distincte entre deux prompts")
        prompts.append({"nom": nom, "ids": ids,
                        "hash": hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest(),
                        "texte": texte[:400], "tokeniseur": tokeniseur.source})
    if len({tuple(p["ids"]) for p in prompts}) != len(prompts):
        raise RuntimeError("prompts non distincts")
    return prompts


# --------------------------------------------------------------------------- NVML
class Nvml:
    """NVML par ctypes (meme approche que bench.py) : PCIe, occupation, VRAM, horloge."""

    def __init__(self):
        self.lib = C.WinDLL("nvml.dll")
        self.handle = C.c_void_p()
        if self.lib.nvmlInit_v2() or self.lib.nvmlDeviceGetHandleByIndex_v2(0, C.byref(self.handle)):
            raise OSError("NVML indisponible")

    class _Memoire(C.Structure):
        _fields_ = [("total", C.c_uint64), ("free", C.c_uint64), ("used", C.c_uint64)]

    def _uint(self, nom, *args):
        valeur = C.c_uint()
        return valeur.value if getattr(self.lib, nom)(self.handle, *args, C.byref(valeur)) == 0 else None

    def _memoire(self):
        m = self._Memoire()
        if self.lib.nvmlDeviceGetMemoryInfo(self.handle, C.byref(m)) == 0:
            return m.used // 2**20
        return None

    def instantane(self) -> dict:
        util = (C.c_uint * 2)()
        ok = self.lib.nvmlDeviceGetUtilizationRates(self.handle, C.byref(util)) == 0
        return {"t": time.monotonic(),
                "pcie_rx_kib_s": self._uint("nvmlDeviceGetPcieThroughput", 1),
                "pcie_tx_kib_s": self._uint("nvmlDeviceGetPcieThroughput", 0),
                "gpu_pct": util[0] if ok else None,
                "mem_pct": util[1] if ok else None,
                "vram_mib": self._memoire(),
                "sm_mhz": self._uint("nvmlDeviceGetClockInfo", 1)}


class Echantillonneur:
    """Echantillonne NVML toutes les 100 ms pendant une requete."""

    def __init__(self, nvml: Nvml | None, periode: float = 0.1):
        self.nvml = nvml
        self.periode = periode
        self.echantillons: list[dict] = []
        self._fin = threading.Event()
        self._fil = None

    def __enter__(self):
        if self.nvml is None:
            return self

        def boucle():
            while not self._fin.wait(self.periode):
                try:
                    self.echantillons.append(self.nvml.instantane())
                except Exception:  # noqa: BLE001 - une lecture NVML ratee ne casse pas la mesure
                    pass

        self._fil = threading.Thread(target=boucle, daemon=True)
        self._fil.start()
        return self

    def __exit__(self, *_):
        self._fin.set()
        if self._fil is not None:
            self._fil.join(timeout=5)
        return False


def integrer(echantillons: list[dict], debut: float, fin: float) -> dict:
    """Moyennes / maxima sur la fenetre de decodage, et part de la fenetre couverte."""
    if fin <= debut:
        return {}
    fenetre = [e for e in echantillons if debut <= e["t"] <= fin]
    resultat = {"echantillons": len(echantillons), "fenetre_echantillons": len(fenetre),
                "couverture": min(1.0, round(len(fenetre) * 0.1 / (fin - debut), 3)) if fenetre else 0.0,
                "approx": True}
    if not fenetre:
        return resultat

    def moyenne(cle):
        valeurs = [e[cle] for e in fenetre if e.get(cle) is not None]
        return round(statistics.fmean(valeurs), 2) if valeurs else None

    def maximum(cle):
        valeurs = [e[cle] for e in fenetre if e.get(cle) is not None]
        return max(valeurs) if valeurs else None

    resultat.update({f"{cle}_moy": moyenne(cle) for cle in
                     ("pcie_rx_kib_s", "pcie_tx_kib_s", "gpu_pct", "mem_pct", "sm_mhz")})
    resultat["vram_pic_mib"] = maximum("vram_mib")
    resultat["vram_debut_mib"] = next((e["vram_mib"] for e in fenetre
                                       if e.get("vram_mib") is not None), None)
    return resultat


# -------------------------------------------------------------------------- moteur
class Moteur:
    """Un processus maya-nemochonk --serve en stdio, avec lecture de stdout par file d'attente."""

    def __init__(self, commande: list[str], env: dict, journal: Path):
        self.journal = journal
        self._journal_fh = journal.open("w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            commande, cwd=MAYA, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._journal_fh,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.file: queue.Queue[str] = queue.Queue()
        self.erreurs: list[str] = []
        threading.Thread(target=self._lire, daemon=True).start()

    def _lire(self):
        assert self.proc.stdout is not None
        for ligne in self.proc.stdout:
            self.file.put(ligne.rstrip("\r\n"))
        self.file.put("")  # fin de flux

    def envoyer(self, ligne: str):
        assert self.proc.stdin is not None
        self.proc.stdin.write(ligne + "\n")
        self.proc.stdin.flush()

    def lire_jusqua(self, fin, delai: float) -> list[tuple[float, str]]:
        lignes: list[tuple[float, str]] = []
        limite = time.monotonic() + delai
        while True:
            reste = limite - time.monotonic()
            if reste <= 0:
                raise TimeoutError(f"delai de {delai:.0f} s depasse (journal {self.journal})")
            try:
                ligne = self.file.get(timeout=min(reste, 60.0))
            except queue.Empty:
                if time.monotonic() >= limite:
                    raise TimeoutError(f"delai de {delai:.0f} s depasse (journal {self.journal})")
                continue
            if ligne == "":
                raise RuntimeError("le moteur a ferme sa sortie (voir " + str(self.journal) + ")")
            t = time.monotonic()
            lignes.append((t, ligne))
            if fin(ligne):
                return lignes

    def quitter(self, delai: float = 90.0) -> int:
        if self.proc.poll() is None:
            try:
                self.envoyer("QUIT")
            except (BrokenPipeError, ValueError):
                pass
        try:
            code = self.proc.wait(timeout=delai)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                code = self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                code = self.proc.wait(timeout=20)
        finally:
            try:
                self._journal_fh.close()
            except OSError:
                pass
        return code


def demarrer(moteur_args: list[str], env: dict, journal: Path, delai: float) -> tuple[Moteur, dict]:
    moteur = Moteur([str(Path(moteur_args[0])), *moteur_args[1:]], env, journal)
    try:
        lignes = moteur.lire_jusqua(lambda l: l.startswith("READY"), delai)
    except Exception:
        moteur.quitter(10)
        raise
    info: dict = {}
    readme = None
    for _, ligne in lignes:
        if ligne.startswith("INFO "):
            for jeton in ligne.split()[1:]:
                if "=" in jeton:
                    cle, valeur = jeton.split("=", 1)
                    info[cle] = int(valeur) if valeur.lstrip("-").isdigit() else valeur
        elif ligne.startswith("READY"):
            readme = ligne.split()
    if readme is None:
        raise RuntimeError("READY absent")
    info["_ready"] = " ".join(readme)
    return moteur, info


def placement(journal: Path) -> list[str]:
    """Lignes de placement du backend (description CUDA : couches par carte, experts)."""
    if not journal.exists():
        return []
    motifs = ("backend cuda", "backend hip", "layers on", "experts on", "experts in",
              "VRAM before", "resident", "offload", "GiB")
    with journal.open("r", encoding="utf-8", errors="replace") as f:
        return [l.strip() for l in f if any(m.lower() in l.lower() for m in motifs)][-12:]


def flux_stats(journal: Path) -> list[str]:
    """Lignes `flow stats` du moteur (compteurs VRAM / RAM des experts)."""
    if not journal.exists():
        return []
    with journal.open("r", encoding="utf-8", errors="replace") as f:
        return [l.strip() for l in f if "flow stats" in l.lower()][-4:]


def marqueur(chemin: Path, sens: str, **champs) -> None:
    """Marqueur horodate (ns) d'une requete, pour recaler la trace CUPTI."""
    with chemin.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date_epoch_ns_" + sens: time.time_ns(), **champs},
                           ensure_ascii=False) + "\n")


# ------------------------------------------------------------------------ requetes
def requete(moteur: Moteur, ids: list[int], longueur: int, nvml, processus,
            etat_kv: str) -> dict:
    """Une requete GEN, agregee par requete : DONE, STAT, DP et materiel de la fenetre decode."""
    prompt = ",".join(map(str, ids))
    ligne = (f"GEN {longueur} temperature=0 top_p=1 min_p=0 seed=42 "
             f"logit_bias=262143:-100 {prompt}")
    echantillonneur = Echantillonneur(nvml)
    cpu0 = processus.cpu_times()
    rss0 = processus.memory_info().rss
    t0 = time.monotonic()
    with echantillonneur:
        moteur.envoyer(ligne)
        lignes = moteur.lire_jusqua(lambda l: l.startswith("DONE"), 3600)
    t_done = time.monotonic()

    sortie: list[int] = []
    stat_n = 0
    stat: dict = {"draft_ms": 0.0, "verify_ms": 0.0, "draft_rounds": 0, "tok_s": None}
    dp: dict = {}
    erreur = None
    done: list[str] = []
    reuse_pp = None
    for _, texte in lignes:
        champs = texte.split()
        if not champs:
            continue
        if champs[0] == "PP" and len(champs) >= 6:
            try:
                reuse_pp = int(champs[5])
            except ValueError:
                pass
        elif champs[0] == "T" and len(champs) >= 2:
            sortie.append(int(champs[1]))
        elif champs[0] == "STAT":
            stat_n += 1
            for jeton in champs[1:]:
                if "=" not in jeton:
                    continue
                cle, valeur = jeton.split("=", 1)
                try:
                    valeur = float(valeur)
                except ValueError:
                    continue
                if cle in ("draft_ms", "verify_ms", "draft_rounds"):
                    stat[cle] += valeur  # ces trois-la s'additionnent sur la requete
                else:
                    stat[cle] = valeur
        elif champs[0] == "DP":
            for jeton in champs[1:]:
                if "=" in jeton:
                    cle, valeur = jeton.split("=", 1)
                    dp[cle] = valeur
        elif champs[0] == "ERR":
            erreur = " ".join(champs[1:])
        elif champs[0] == "DONE":
            done = champs[1:]

    cpu1 = processus.cpu_times()
    rss1 = processus.memory_info().rss
    materiel = integrer(echantillonneur.echantillons, t_done - (float(done[3]) / 1000.0)
                        if len(done) > 3 and re.match(r"^[\d.]+$", done[3]) else t0, t_done)
    materiel.update({"vram_requete_debut_mib": next(
        (e["vram_mib"] for e in echantillonneur.echantillons if e.get("vram_mib") is not None), None),
        "cpu_user_ms": round((cpu1.user - cpu0.user) * 1000, 1),
        "cpu_system_ms": round((cpu1.system - cpu0.system) * 1000, 1),
        "rss_debut_mib": round(rss0 / 2**20, 1), "rss_fin_mib": round(rss1 / 2**20, 1),
        "duree_totale_ms": round((t_done - t0) * 1000, 1)})
    champs_done = {"n_gen": None, "n_prompt": None, "prompt_ms": None, "decode_ms": None,
                   "finish": None, "kept": None, "offered": None, "reused": None,
                   "hits": None, "looks": None}
    if len(done) >= 10:
        (champs_done.update(
            n_gen=int(done[0]), n_prompt=int(done[1]), prompt_ms=float(done[2]),
            decode_ms=float(done[3]), finish=done[4], kept=int(done[5]), offered=int(done[6]),
            reused=int(done[7]), hits=int(done[8]), looks=int(done[9])))
    return {"etat_kv": etat_kv, "n_sortie": len(sortie), "hash_prompt":
            hashlib.sha256(prompt.encode()).hexdigest(),
            "hash_sortie": hashlib.sha256(",".join(map(str, sortie)).encode()).hexdigest(),
            "erreur": erreur, "pp_reuse": reuse_pp, "stat_n": stat_n, "stat": stat,
            "dp": dp, "materiel": materiel, **champs_done}


def valider(row: dict, longueur: int) -> None:
    problemes = []
    if row["erreur"]:
        problemes.append("ERR " + row["erreur"])
    if row["n_gen"] != longueur:
        problemes.append(f"n_gen {row['n_gen']} != {longueur}")
    if row["n_sortie"] != longueur:
        problemes.append(f"{row['n_sortie']} T != {longueur}")
    if row["finish"] != "length":
        problemes.append("finish " + str(row["finish"]))
    if row["etat_kv"] == "froid" and row["reused"] != 0:
        problemes.append(f"reused froid {row['reused']}")
    if row["etat_kv"] == "chaud" and not row["reused"]:
        problemes.append("reused chaud nul")
    if problemes:
        raise RuntimeError("requete invalide : " + " ; ".join(problemes))


# --------------------------------------------------------------------------- phases
def phase(profil: str, mtp: str, modele: Path, eprof: Path, prompts: list[dict], args,
          stamp: str, trace_dir: Path | None, etat_expert: str,
          mtp_modele: Path | None = None) -> list[dict]:
    """Un demarrage : 5 prompts froids et leur repetition immediate, puis QUIT et controle."""
    kv = "f16"
    commande = [str(args.exe), "--serve", "--model", str(modele),
                "--max-context", str(args.context), "--kv", kv,
                "--gpus", "0", "--backend", "cuda", "--reserve-gb", str(args.reserve_gb),
                "--cpu-threads", str(args.threads), "--prefill-chunk", str(args.prefill),
                "--prompt-cache", str(args.prompt_cache), "--eos", "262143",
                "--drafting", "mtp" if mtp == "mtp" else "off"]
    if mtp == "mtp" and mtp_modele is not None:
        commande += ["--mtp", str(mtp_modele)]  # drafter MTP separe (profil U)
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "0", "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
           "MAYA_NC_PROFILE": str(eprof), "MAYA_Q4_SNAPSHOT_EVERY": "128",
           "MAYA_NC_FLOW_STATS": "1", "TEMP": str(TRAVAIL), "TMP": str(TRAVAIL)}
    if trace_dir is not None:
        # Aucune copie : le chemin absolu fourni pour CUDA_INJECTION64_PATH est injecte tel quel.
        chemins = [str(Path(args.trace_dll).parent), str(OUTILS_CUPTI / "lib")]
        env["PATH"] = os.pathsep.join(chemins + [env.get("PATH", "")])
        env["CUDA_INJECTION64_PATH"] = str(Path(args.trace_dll))
        env["MAYA_CUPTI_TRACE_FILE"] = str(trace_dir / "trace.tsv")
    journal = TRAVAIL / f"stderr-{profil}-{mtp}-{etat_expert}-{stamp}.log"
    marqueurs = (trace_dir / "markers.jsonl") if trace_dir is not None else None
    nvml = None
    try:
        nvml = Nvml()
    except OSError:
        nvml = None
    moteur = None
    lignes: list[dict] = []
    eventually = None
    config = None
    try:
        moteur, info = demarrer(commande, env, journal, args.start_timeout)
        processus = psutil.Process(moteur.proc.pid)
        vram_demarrage = nvml._memoire() if nvml else None
        config = {"profil": profil, "mtp": mtp, "modele": str(modele), "eprof": str(eprof),
                  "mtp_modele": str(mtp_modele) if mtp_modele else None,
                  "commande": commande, "kv": kv, "context": args.context,
                  "threads": args.threads, "prefill": args.prefill,
                  "prompt_cache": args.prompt_cache, "reserve_gb": args.reserve_gb,
                  "snapshot_every": 128, "info": info,
                  "placement": placement(journal), "vram_demarrage_mib": vram_demarrage,
                  "trace_dir": str(trace_dir) if trace_dir else None}
        for prompt in prompts:
            for etat_kv in ("froid", "chaud"):
                if marqueurs is not None:
                    marqueur(marqueurs, "start", profil=profil, mtp=mtp,
                             etat_expert=etat_expert, prompt=prompt["nom"], etat_kv=etat_kv)
                t = time.monotonic()
                row = requete(moteur, prompt["ids"], args.length, nvml, processus, etat_kv)
                if marqueurs is not None:
                    marqueur(marqueurs, "done", profil=profil, mtp=mtp,
                             etat_expert=etat_expert, prompt=prompt["nom"], etat_kv=etat_kv)
                valider(row, args.length)
                if row["hash_prompt"] != prompt["hash"]:
                    raise RuntimeError("hash des ids du prompt different de celui envoye")
                row.update({"profil": profil, "mtp": mtp, "prompt": prompt["nom"],
                            "prompt_num": prompts.index(prompt), "hash_attendu": prompt["hash"],
                            "n_prompt_ids": len(prompt["ids"]), "date_epoch": time.time(),
                            "duree_wall_s": round(time.monotonic() - t, 2),
                            "profil_expert": etat_expert,
                            "configuration": config})
                lignes.append(row)
                print(f"  {profil} mtp={mtp} {prompt['nom']} {etat_kv} "
                      f"gen={row['n_gen']} reused={row['reused']} "
                      f"prompt={row['prompt_ms']} ms decode={row['decode_ms']} ms", flush=True)
    finally:
        if trace_dir is not None:
            time.sleep(1.0)  # laisse la trace CUPTI se vider avant QUIT
        if moteur is not None:
            code = moteur.quitter()
            if code != 0:
                eventually = RuntimeError(f"QUIT non gracieux (code {code}, journal {journal})")
        # placement final et compteurs de flux, lus apres l'arret du moteur
        placement_final = placement(journal)
        flux = flux_stats(journal)
        if config is not None:
            config["placement_final"] = placement_final
            config["flow_stats"] = flux
            chemin_config = args.out / f"config-{profil}-{mtp}-{etat_expert}-{stamp}.json"
            chemin_config.write_text(json.dumps(config, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
            config["fichier_config"] = str(chemin_config)
        if flux:
            print("  " + " | ".join(flux), flush=True)
        # journal stderr borne : tete et queue seulement
        if journal.exists():
            contenu = journal.read_text(encoding="utf-8", errors="replace").splitlines()
            if len(contenu) > 320:
                journal.write_text("\n".join(contenu[:40] + ["... (%d lignes coupees) ..." %
                                                             (len(contenu) - 320)] + contenu[-280:]),
                                   encoding="utf-8")
    if eventually is not None:
        raise eventually
    return lignes


def verifier_eprof(eprof: Path) -> dict:
    if not eprof.exists():
        raise RuntimeError(f"profil expert absent : {eprof}")
    with eprof.open("rb") as f:
        entete = f.read(20)
    if len(entete) < 20 or entete[:8] != b"NCEPROF1":
        raise RuntimeError(f"profil expert illisible : {eprof}")
    _, couches, experts, mtp = struct.unpack("<8sIII", entete)
    taille = eprof.stat().st_size
    attendu = 20 + (couches + (1 if mtp else 0)) * experts * 8
    if taille != attendu:
        raise RuntimeError(f"profil expert de taille inattendue : {taille} != {attendu}")
    return {"couches": couches, "experts": experts, "mtp": bool(mtp), "octets": taille}


# -------------------------------------------------------------------------- resume
def ecrire_resume(lignes: list[dict], chemin: Path) -> None:
    groupes: dict[tuple, list[dict]] = {}
    for l in lignes:
        groupes.setdefault((l["profil"], l["mtp"], l["profil_expert"], l["etat_kv"]), []).append(l)
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["profil", "mtp", "etat_expert", "etat_kv", "requetes",
                         "prompt_ms_med", "decode_ms_med", "tok_s_med",
                         "reused_med", "kept", "offered", "hits", "looks",
                         "vram_pic_mib_med", "pcie_rx_kib_s_moy", "gpu_pct_moy"])

        def med(valeurs):
            valeurs = [v for v in valeurs if v is not None]
            return round(statistics.median(valeurs), 2) if valeurs else ""

        for (profil, mtp, expert, kv), lot in sorted(groupes.items()):
            writer.writerow([
                profil, mtp, expert, kv, len(lot),
                med([l["prompt_ms"] for l in lot]), med([l["decode_ms"] for l in lot]),
                med([1000.0 * l["n_gen"] / l["decode_ms"] for l in lot if l["decode_ms"]]),
                med([l["reused"] for l in lot]), sum(l["kept"] or 0 for l in lot),
                sum(l["offered"] or 0 for l in lot), sum(l["hits"] or 0 for l in lot),
                sum(l["looks"] or 0 for l in lot),
                med([l["materiel"].get("vram_pic_mib") for l in lot]),
                med([l["materiel"].get("pcie_rx_kib_s_moy") for l in lot]),
                med([l["materiel"].get("gpu_pct_moy") for l in lot])])


def sauver_phase(lot: list[dict], toutes: list[dict], mesures: Path, resume: Path) -> None:
    """Ecrit la phase terminee tout de suite : ajout JSONL puis resume CSV complet."""
    with mesures.open("a", encoding="utf-8") as f:
        for l in lot:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    toutes.extend(lot)
    ecrire_resume(toutes, resume)


# --------------------------------------------------------------------------- main
@contextmanager
def fenetre_qwen():
    """Arrete Qwen (GPU libre) et le restaure toujours, meme si l'arret est partiel."""
    settings = get(KIARA + "/api/settings")
    if settings.get("port") != 8080 or not str(settings.get("model_name", "")).startswith("Qwen4"):
        raise RuntimeError("Profil Qwen inattendu")
    if not get(KIARA + "/api/state").get("running"):
        switch("start", settings)
        wait_until(lambda: get(QWEN + "/health").get("loaded"), 900, "Qwen non demarre")
    if not get(QWEN + "/health").get("loaded"):
        raise RuntimeError("Qwen en cours mais non pret")

    try:
        nvml = Nvml()
    except OSError:
        nvml = None
    vram_avant = nvml._memoire() if nvml else None
    try:
        switch("stop", settings)
        wait_until(lambda: not port_ouvert(8080), 120, "Qwen toujours actif")
        vram_apres = nvml._memoire() if nvml else None
        if vram_avant is not None and vram_apres is not None:
            print(f"GPU memoire liberee : {vram_avant - vram_apres} MiB "
                  f"({vram_avant} -> {vram_apres} MiB utilises)", flush=True)
        else:
            print("GPU memoire liberee : NVML indisponible", flush=True)
        yield settings
    finally:
        # relance inconditionnelle : un arret partiel ne doit pas laisser Qwen eteint
        if not get(KIARA + "/api/state").get("running"):
            switch("start", settings)
        wait_until(lambda: get(QWEN + "/health").get("loaded"), 900, "Qwen non recharge")
        etat_eg2 = eg2()
        print("Qwen restaure :", get(KIARA + "/api/knowledge")["engine"]["gpu_name"],
              "| EG2", "ok" if etat_eg2.get("ok") else "KO : " + str(etat_eg2), flush=True)


def trace_pour(phase_nom: str, stamp: str, args) -> Path | None:
    """Dossier de trace de la phase ; la DLL CUPTI n'est jamais copiee."""
    if not args.trace_dll:
        return None
    source = Path(args.trace_dll)
    if not source.is_file():
        raise RuntimeError(f"--trace-dll introuvable : {source}")
    dossier = TRAVAIL / f"trace-{stamp}" / phase_nom
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "epoch.json").write_text(json.dumps(
        {"phase": phase_nom, "epoch": time.time(), "source": str(source.resolve())}),
        encoding="utf-8")
    return dossier


def main() -> int:
    ap = argparse.ArgumentParser(description="Campagne NemoChonk Nano (stdio, 4 profils)")
    ap.add_argument("--exe", type=Path, default=MAYA / "build" / "maya-nemochonk.exe")
    ap.add_argument("--profiles", default="L,M", help="L, M, U (ou une seule lettre)")
    ap.add_argument("--mtp", default="off,mtp", help="off, mtp (ou off,mtp)")
    ap.add_argument("--mtp-drafter", type=Path, default=None,
                    help="GGUF MTP separe (profil U en mode mtp) ; defaut : pack Unsloth Q8_0")
    ap.add_argument("--expert-phases", default="froid,chaud",
                    help="froid, chaud ; traces CUPTI : froid uniquement")
    ap.add_argument("--prompt-count", type=int, default=5)
    ap.add_argument("--length", type=int, default=128, help="ids de prompt et tokens generes")
    ap.add_argument("--context", type=int, default=32768)
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--prefill", type=int, default=4096)
    ap.add_argument("--prompt-cache", type=int, default=8)
    ap.add_argument("--reserve-gb", type=float, default=0.7)
    ap.add_argument("--start-timeout", type=float, default=1800.0)
    ap.add_argument("--trace-dll", default=None,
                    help="DLL CUPTI (chemin absolu = CUDA_INJECTION64_PATH, jamais copiee)")
    ap.add_argument("--out", type=Path, default=TRAVAIL)
    args = ap.parse_args()
    if args.length < 2 or not 1 <= args.prompt_count <= len(PROMPTS):
        raise SystemExit("--length >= 2 et --prompt-count entre 1 et 5")
    args.out.mkdir(parents=True, exist_ok=True)

    profils = [p.strip().upper() for p in args.profiles.split(",") if p.strip()]
    mtps = [m.strip() for m in args.mtp.split(",") if m.strip()]
    phases_expert = [p.strip().lower() for p in args.expert_phases.split(",") if p.strip()]
    tours = {"froid": (1, "demarrage1-expert-froid", "froid"),
             "chaud": (2, "demarrage2-expert-chaud", "chaud")}
    for profil in profils:
        if profil not in MODELES_PROFILS or not MODELES_PROFILS[profil].exists():
            raise SystemExit(f"modele {profil} introuvable : {MODELES_PROFILS.get(profil)}")
    for mtp in mtps:
        if mtp not in ("off", "mtp"):
            raise SystemExit("--mtp attend off ou mtp")
    for p in phases_expert:
        if p not in tours:
            raise SystemExit("--expert-phases attend froid et/ou chaud")
    if not phases_expert:
        raise SystemExit("--expert-phases vide")
    if args.trace_dll and phases_expert != ["froid"]:
        raise SystemExit("--trace-dll : traces CUPTI autorisees uniquement sur la phase froid "
                         "(--expert-phases froid)")
    if "U" in profils and "mtp" in mtps:
        drafter = args.mtp_drafter or MTP_PROFILS["U"]
        if not drafter.exists():
            raise SystemExit(f"drafter MTP du profil U introuvable : {drafter}")
        args.mtp_drafter = drafter

    stamp = time.strftime("%Y%m%d-%H%M%S")
    prompts = construire_prompts(args.length, args.prompt_count)
    print(f"Tokeniseur : {prompts[0]['tokeniseur']} ; {len(prompts)} prompts de "
          f"{args.length} ids, premieres ids {[p['ids'][0] for p in prompts]}", flush=True)

    lignes: list[dict] = []
    profils_expert: dict = {}
    mesures = args.out / f"mesures-{stamp}.jsonl"
    resume = args.out / f"resume-{stamp}.csv"
    mesures.write_text("", encoding="utf-8")  # nouveau fichier, rempli phase par phase
    with fenetre_qwen():
        exiger_eg2("avant campagne")
        for profil in profils:
            for mtp in mtps:
                eprof = args.out / f"nano-{profil}-{mtp}-{stamp}.nc_eprof"
                if "froid" in phases_expert:
                    eprof.unlink(missing_ok=True)  # profil expert neuf pour le premier demarrage
                drafter = args.mtp_drafter if profil == "U" else None
                for tour, nom_phase, etat_expert in (tours[p] for p in phases_expert):
                    trace_dir = trace_pour(f"{profil}-{mtp}-{tour}", stamp, args)
                    print(f"{profil} mtp={mtp} {nom_phase} ...", flush=True)
                    lot = phase(profil, mtp, MODELES_PROFILS[profil], eprof, prompts,
                                args, stamp, trace_dir, etat_expert, drafter)
                    etat = verifier_eprof(eprof)
                    profil_key = f"{profil}-{mtp}"
                    profils_expert.setdefault(profil_key, {})[nom_phase] = etat
                    for l in lot:
                        l["eprof"] = etat
                        l["configuration"]["eprof_etat"] = etat
                    if lot:
                        chemin = lot[0]["configuration"].get("fichier_config")
                        if chemin:
                            Path(chemin).write_text(json.dumps(
                                lot[0]["configuration"], ensure_ascii=False, indent=2),
                                encoding="utf-8")
                    sauver_phase(lot, lignes, mesures, resume)
                    print(f"  profil expert {etat}", flush=True)
                    exiger_eg2(nom_phase)

    (args.out / f"campagne-{stamp}.json").write_text(json.dumps(
        {"date": stamp, "args": {k: str(v) for k, v in vars(args).items()},
         "prompts": [{k: p[k] for k in ("nom", "hash", "texte", "tokeniseur")} for p in prompts],
         "profils_expert": profils_expert,
         "tokeniseur": prompts[0]["tokeniseur"], "approx_pcie": True},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Ecrit mesures-{stamp}.jsonl, resume-{stamp}.csv, campagne-{stamp}.json dans {args.out}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
