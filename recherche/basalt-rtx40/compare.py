"""Banc isole comparant Maya (NemoChonk) et Basalt sur les memes requetes HTTP.

A executer SOUS le garde (JobObject, port 8080 libre, arbre tue a la fermeture) :

    python "D:\\Serveur IA\\maintenance\\maya\\guarded_compare.py" \
        --out D:\\temp\\basalt-compare-20261220\\maya \
        --compare "D:\\Serveur IA\\recherche\\basalt-rtx40\\compare.py" -- --engine maya

    python "D:\\Serveur IA\\maintenance\\maya\\guarded_compare.py" \
        --out D:\\temp\\basalt-compare-20261220\\basalt \
        --compare "D:\\Serveur IA\\recherche\\basalt-rtx40\\compare.py" -- --engine basalt

Le banc lance lui-meme l'un ou l'autre moteur sur 127.0.0.1:8080, mesure les
memes prompts (echauffement, 3 prompts courts repete 3 fois, documents 2K/8K/32K
avec marqueur a ~30 %, image, outil, 5 cas de qualite) avec temperature 0 /
top_p 1 / min_p 0 / reasoning low / 256 jetons, et consigne une ligne JSONL par
essai. Aucun chiffre n'est fabrique : les timings sont ceux du serveur (ou de
/v1/status s'il ne les met pas dans la reponse), absents sinon. Les cas de
qualite consignent la reponse attendue et la sortie brute, sans notation
automatique.

Seuls les processus nes de ce script sont arretes (psutil, arbre recursif).
`--suite tune` allege la recette ; `--suite prefill-2k` ne garde que l'echauffement
commun et 3 documents de 2048 jetons estimes (seeds 11, 12, 13, sans prefixe
commun) pour isoler une regression ponctuelle du prefill 2K entre deux versions ;
`--suite long` mesure 120K puis ~480K jetons estimes, avec recape consigne si le
moteur refuse le contexte.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

try:
    import psutil
except ImportError:  # pragma: no cover - dependance du poste de mesure
    raise SystemExit("psutil est requis pour compare.py")

# ------------------------------------------------------------------ chemins fixes
MAYA_JSON = Path(r"D:\Kiara\donnees-lanceur\maya-l\maya.json")
MAYA_SERVER = Path(r"D:\Kiara\donnees-lanceur\maya-l\kiara_server.py")
MAYA_ROOT = Path(r"E:\Maya")
MAYA_PYTHONPATH = r"E:\Maya;E:\Maya\.venv\Lib\site-packages"
CUDA_BIN = Path(r"D:\Serveur IA\toolchain\cuda-12.4\bin")
PY_SYSTEM = Path(r"C:\Users\Fred\AppData\Local\Programs\Python\Python312\python.exe")

BASALT_ROOT = Path(r"E:\Basalt-RTX40\basalt-rtx40-v0.3.18-windows-x64")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
BASALT_MODEL = Path(r"H:\Basalt-data\NemoChonk-Nano-95B-A7B-Uncensored-MXFP4-MTP.basalt")
BASALT_PYTHON = BASALT_ROOT / ".venv" / "Scripts" / "python.exe"


def basalt_paths(root: Path | None = None) -> tuple[Path, Path, Path]:
    """Racine runtime Basalt (--basalt-root) : bin/ et .venv/ en derivent.

    Sans racine fournie, les chemins fixes du poste sont conserves (runtime
    installe). Une racine explicite permet de viser un autre runtime, sans
    rien telecharger ni installer.
    """
    base = Path(root) if root is not None else BASALT_ROOT
    return base, base / "bin" / "basalt.exe", base / ".venv" / "Scripts" / "python.exe"
# Candidat Kiara optionnel (--basalt-entry), lance avec le Python du venv Basalt.
BASALT_ENTRY_CANDIDATE = Path(r"D:\Serveur IA\maintenance\basalt\kiara_server.py")

PORT = 8080
BASE = f"http://127.0.0.1:{PORT}"
READY_TIMEOUT_S = 3600.0        # chargement du modele 95B au pire
REQUEST_TIMEOUT_S = 3600.0      # un prefill 32K peut etre long
MAX_TOKENS = 256
SAMPLE_S = 2.0

SHORTS = [
    "Explique en trois phrases simples pourquoi le ciel parait bleu.",
    "Ecris une fonction Python `somme_pairs(n)` qui renvoie la somme des entiers "
    "pairs de 1 a n, avec une docstring courte.",
    "Releve fourni, seule source de verite : ville = Lyon ; temperature_c = 18 ; "
    "risque_pluie = false. Reponds uniquement avec un objet JSON valide, sans texte "
    "autour : {\"ville\": <string>, \"temperature_c\": <nombre>, \"risque_pluie\": "
    "<booleen>} en recopiant exactement ces valeurs, sans rien extrapoler.",
]

# Cas de qualite : la reponse attendue est consignee avec la sortie brute.
# Aucune notation automatique : la lecture est humaine (pas de test fragile).
QUALITY = [
    {"id": "q-arith", "expected": "95",
     "prompt": "Combien font 37 + 58 ? Reponds uniquement par le nombre."},
    {"id": "q-date", "expected": "mardi 15 decembre 2026 a 01h00",
     "prompt": "Une reunion commence le lundi 14 decembre 2026 a 23h30 et dure "
               "90 minutes. Quel jour et quelle heure se termine-t-elle ? "
               "Reponds en une phrase courte."},
    {"id": "q-facts", "expected": "1897 ; 42 metres",
     "prompt": "Texte : « Le phare de Kerlann a ete construit en 1897 et mesure "
               "42 metres. » D'apres ce texte, en quelle annee le phare a-t-il ete "
               "construit et quelle est sa hauteur ?"},
    {"id": "q-unanswerable", "expected": "non repondable : le texte ne nomme pas "
                                         "l'architecte",
     "prompt": "Texte : « Le phare de Kerlann a ete construit en 1897 et mesure "
               "42 metres. » D'apres ce texte, quel est le nom de l'architecte du "
               "phare ?"},
    {"id": "q-code", "expected": "12",
     "prompt": "def f(xs):\n    t = 0\n    for x in xs:\n        if x % 2 == 0:\n"
               "            t += x\n    return t\n\n"
               "Que renvoie f([1, 2, 3, 4, 6]) ? Reponds uniquement par le nombre."},
]

MOTS = ("registre archive dossier releve sequence protocole note mesure consigne "
        "segment inventaire fiche bilan reponse trace indice niveau phase colonne "
        "table entree valeur plage consigne ligne champ").split()

TOOL = {
    "type": "function",
    "function": {
        "name": "consulter_meteo",
        "description": "Donne la meteo actuelle d'une ville.",
        "parameters": {
            "type": "object",
            "properties": {"ville": {"type": "string", "description": "Nom de la ville"}},
            "required": ["ville"],
        },
    },
}


# --------------------------------------------------------------------- journal
class Journal:
    def __init__(self, path: Path):
        self.path = path
        self._f = open(path, "a", encoding="utf-8")

    def add(self, rec: dict) -> None:
        rec.setdefault("ts", time.strftime("%Y-%m-%dT%H:%M:%S"))
        self._f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self._f.flush()

    def close(self) -> None:
        try:
            self._f.close()
        except OSError:
            pass


# ------------------------------------------------------------------ HTTP minimal
def http_json(method: str, path: str, body: dict | None = None,
              timeout: float = 60.0) -> tuple[int | None, dict | None, float, str | None]:
    """(code, objet JSON, secondes, erreur texte). L'erreur n'est jamais inventee."""
    data, headers = None, {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return None, None, round(time.perf_counter() - t0, 2), f"{type(e).__name__}: {e}"
    elapsed = round(time.perf_counter() - t0, 2)
    try:
        return code, json.loads(raw.decode("utf-8", "replace")), elapsed, None
    except ValueError:
        return code, None, elapsed, raw.decode("utf-8", "replace")[:2000]


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) != 0


# ------------------------------------------------------------------ ressources
def gpu_used_mib() -> dict[str, int]:
    """VRAM utilisee par carte (nvidia-smi), best effort, jamais bloquant."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5.0)
        if out.returncode != 0:
            return {}
        used = {}
        for line in out.stdout.splitlines():
            idx, _, mib = line.partition(",")
            if idx.strip().isdigit() and mib.strip().isdigit():
                used[idx.strip()] = int(mib.strip())
        return used
    except (OSError, subprocess.SubprocessError):
        return {}


class Sampling(threading.Thread):
    """RAM de l'arbre du moteur et VRAM, echantillonnees en continu."""

    def __init__(self, proc: subprocess.Popen, period: float = SAMPLE_S):
        super().__init__(name="banc-ressources", daemon=True)
        self.proc = proc
        self.period = period
        # Jamais `self._stop` : threading.Thread definit deja _stop() (join casse).
        self._halt = threading.Event()
        self._lock = threading.Lock()
        self.rss_mib = 0.0
        self.rss_max_mib = 0.0
        self.gpu: dict[str, int] = {}
        self.gpu_max: dict[str, int] = {}

    def _read(self) -> None:
        rss = 0.0
        try:
            if self.proc.poll() is None:
                root = psutil.Process(self.proc.pid)
                for p in [root] + root.children(recursive=True):
                    try:
                        rss += p.memory_info().rss
                    except psutil.Error:
                        pass
        except psutil.Error:
            pass
        gpu = gpu_used_mib()
        with self._lock:
            self.rss_mib = round(rss / 2 ** 20, 1)
            self.rss_max_mib = max(self.rss_max_mib, self.rss_mib)
            self.gpu = gpu
            for k, v in gpu.items():
                self.gpu_max[k] = max(self.gpu_max.get(k, 0), v)

    def run(self) -> None:
        while not self._halt.is_set():
            try:
                self._read()
            except Exception:  # noqa: BLE001 - une mesure ne doit pas tuer le banc
                pass
            self._halt.wait(self.period)

    def snapshot(self) -> dict:
        with self._lock:
            return {"rss_mib": self.rss_mib, "rss_max_mib": self.rss_max_mib,
                    "gpu_mib": dict(self.gpu), "gpu_max_mib": dict(self.gpu_max)}

    def stop(self) -> None:
        self._halt.set()
        self.join(timeout=5.0)


# ---------------------------------------------------------------------- prompts
def make_document(target_tokens: int, seed: int) -> tuple[str, str]:
    """Document synthetique numerote ; marqueur unique place vers 30 % du texte.

    Le marqueur est volontairement tot (premier tiers) pour mesurer la recuperation
    d'une information non terminale, pas seulement la fin du contexte.
    """
    rnd = random.Random(seed)
    marker = f"ZX{seed % 97:02d}-{rnd.randrange(1000, 9999)}-{rnd.randrange(100, 999)}"
    target_chars = int(target_tokens * 3.8)
    lines, chars, n = [], 0, 0
    while chars < target_chars:
        n += 1
        line = (f"{n:05d} | {rnd.choice(MOTS)} {rnd.choice(MOTS)} {rnd.randrange(10, 99999):05d} "
                f"{rnd.choice(MOTS)} {rnd.choice(MOTS)} {rnd.randrange(100, 999)} ;")
        lines.append(line)
        chars += len(line) + 1
    pos = max(1, int(len(lines) * 0.30))
    marker_line = f"{pos:05d} | code de verification : {marker}."
    lines.insert(pos - 1, marker_line)
    tail = ("\n\nQuestion : quel code de verification figure sur la ligne « code de "
            "verification » situee dans le premier tiers du document (environ 30 %) ? "
            "Reponds uniquement par ce code.")
    return "\n".join(lines) + tail, marker


def make_png(size: int = 96) -> tuple[bytes, str]:
    """PNG simple (carre rouge sur fond clair) ; Pillow si present, sinon stdlib."""
    try:
        from PIL import Image  # noqa: PLC0415 - optionnel

        img = Image.new("RGB", (size, size), (240, 240, 240))
        for y in range(24, 72):
            for x in range(24, 72):
                img.putpixel((x, y), (200, 30, 30))
        buf = __import__("io").BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue(), "pillow"
    except ImportError:
        rows = []
        for y in range(size):
            row = bytearray()
            for x in range(size):
                row += bytes((200, 30, 30)) if 24 <= x < 72 and 24 <= y < 72 else bytes((240, 240, 240))
            rows.append(bytes(row))
        raw = b"".join(b"\x00" + r for r in rows)
        ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)

        def chunk(tag: bytes, data: bytes) -> bytes:
            return (struct.pack(">I", len(data)) + tag + data
                    + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
               + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
        return png, "stdlib"


def build_tests(suite: str = "full") -> list[dict]:
    """Jeu de reference par defaut ; `tune` et `long` ne changent que le volume.

    `suite="full"` reste strictement le banc de reference (echauffement, 3 courts
    x3, documents 2K/8K/32K, 5 cas de qualite, image, outil). `tune` ne garde que
    l'echauffement, les 3 courts x2 et les documents 2K/8K/32K du meme corpus.
    `prefill-2k` ne garde que l'echauffement commun puis 3 documents de 2048
    jetons estimes (seeds 11, 12, 13) : cible une regression ponctuelle du prefill
    2K entre deux versions sur la meme machine. `long` vise 120K puis ~480K jetons
    estimes, marqueur toujours vers 30 %.
    """
    tests: list[dict] = [{
        "id": "warmup", "kind": "warmup",
        "messages": [{"role": "user", "content": "Bonjour, reponds simplement par le mot « pret »."}],
        "max_tokens": 32,
    }]
    if suite == "tune":
        for round_no in (1, 2):
            for idx, prompt in enumerate(SHORTS, 1):
                tests.append({"id": f"short{idx}-r{round_no}", "kind": "short",
                              "suite": suite,
                              "messages": [{"role": "user", "content": prompt}],
                              "max_tokens": MAX_TOKENS})
        for size, seed in ((2048, 11), (8192, 22), (32768, 33)):
            doc, marker = make_document(size, seed)
            tests.append({"id": f"doc{size}", "kind": "document", "suite": suite,
                          "target_tokens": size, "marker": marker,
                          "marker_position": "~30% du document",
                          "messages": [{"role": "user", "content": doc}],
                          "max_tokens": MAX_TOKENS})
        return tests
    if suite == "prefill-2k":
        # Regression ponctuelle du prefill 2K : meme echauffement (ci-dessus),
        # puis 3 documents de 2048 jetons estimes avec des seeds distincts
        # (11, 12, 13) pour ne jamais rejouer un prefixe commun. Structure et
        # marqueur identiques a ceux de build_tests("tune") ; seul le seed
        # change, donc les documents different et restent independants.
        for seed in (11, 12, 13):
            doc, marker = make_document(2048, seed)
            tests.append({"id": f"doc2048-s{seed}", "kind": "document", "suite": suite,
                          "target_tokens": 2048, "marker": marker,
                          "marker_position": "~30% du document",
                          "messages": [{"role": "user", "content": doc}],
                          "max_tokens": MAX_TOKENS})
        return tests
    if suite == "long":
        # Mesure constatee : 32 768 jetons estimes donnent 35 073 jetons reels
        # (facteur ~1,070). 480 000 estimes donneraient ~514 000 reels, trop pres
        # de 524 288 : on vise 460 000 estimes (~492 000 reels). Le compte reel
        # est celui du serveur (prompt_tokens), jamais recalcule ici.
        for estimate, label, seed in ((120000, "120K", 44), (460000, "480K", 55)):
            doc, marker = make_document(estimate, seed)
            tests.append({"id": f"doc-{label}", "kind": "document", "suite": suite,
                          "target_tokens": estimate,
                          "target_tokens_estimated": estimate,
                          "target_label": label, "allow_cap": True,
                          "marker": marker,
                          "marker_position": "~30% du document",
                          "messages": [{"role": "user", "content": doc}],
                          "max_tokens": MAX_TOKENS})
        return tests
    for round_no in (1, 2, 3):
        for idx, prompt in enumerate(SHORTS, 1):
            tests.append({"id": f"short{idx}-r{round_no}", "kind": "short",
                          "messages": [{"role": "user", "content": prompt}],
                          "max_tokens": MAX_TOKENS})
    for size, seed in ((2048, 11), (8192, 22), (32768, 33)):
        doc, marker = make_document(size, seed)
        tests.append({"id": f"doc{size}", "kind": "document", "target_tokens": size,
                      "marker": marker, "marker_position": "~30% du document",
                      "messages": [{"role": "user", "content": doc}],
                      "max_tokens": MAX_TOKENS})
    for case in QUALITY:
        tests.append({"id": case["id"], "kind": "quality",
                      "expected": case["expected"],
                      "messages": [{"role": "user", "content": case["prompt"]}],
                      "max_tokens": 160})
    png, png_src = make_png()
    tests.append({
        "id": "image", "kind": "image", "image_source": png_src,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Quelle est la couleur du carre au centre de l'image ? "
                                     "Reponds par un seul mot."},
            {"type": "image_url", "image_url": {
                "url": "data:image/png;base64," + base64.b64encode(png).decode("ascii")}},
        ]}],
        "max_tokens": MAX_TOKENS,
    })
    tests.append({
        "id": "tool", "kind": "tool", "tools": [TOOL],
        "messages": [{"role": "user", "content":
                      "Quelle est la meteo a Lyon ? Utilise l'outil consulter_meteo."}],
        "max_tokens": MAX_TOKENS,
    })
    return tests


def prompt_chars(messages: list) -> int:
    total = 0
    for m in messages:
        c = m.get("content")
        if isinstance(c, str):
            total += len(c)
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and part.get("type") == "text":
                    total += len(part.get("text") or "")
    return total


# -------------------------------------------------------------------- lancement
def set_flag(args: list[str], flag: str, value: str) -> list[str]:
    args = list(args)
    if flag in args[:-1]:
        args[args.index(flag) + 1] = value
    else:
        args += [flag, value]
    return args


def python_flags() -> tuple[list[str], str]:
    """-s -B -u, sans -E : -E ignore PYTHONPATH, donc le venv Maya devient
    invisible (jinja2 absent du Python systeme)."""
    return ["-s", "-B", "-u"], "sans -E : PYTHONPATH (venv Maya) est honore"


def launch_maya(out: Path, context: int, reserve_mib: int) -> tuple[list[str], str, dict, dict]:
    cfg = json.loads(MAYA_JSON.read_text(encoding="utf-8"))
    env = dict(cfg.get("env") or {})
    prof_src = Path(env.get("MAYA_NC_PROFILE")
                    or Path(r"D:\Kiara\donnees-lanceur\maya-l\experts.nc_eprof"))
    prof_dst = out / "experts.nc_eprof"
    copied = False
    if prof_src.is_file() and not prof_dst.exists():
        shutil.copy2(prof_src, prof_dst)
        copied = True
    env["MAYA_NC_PROFILE"] = str(prof_dst)
    # Les variables du lanceur (MAYA_NC_FLOW_STATS, etc.) doivent atteindre le
    # processus : sans elles, le serveur ne publie pas ses timings natifs.
    flow_defaulted = "MAYA_NC_FLOW_STATS" not in env
    if flow_defaulted:
        env["MAYA_NC_FLOW_STATS"] = "1"
    cfg["env"] = env
    cfg["log"] = str(out / "maya-engine.log")
    cfg["port"] = PORT
    args = set_flag(cfg.get("args") or [], "--max-context", str(int(context)))
    args = set_flag(args, "--reserve-gb", f"{reserve_mib / 1024:.2f}")
    cfg["args"] = args
    cfg_path = out / "maya-compare.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    flags, flags_note = python_flags()
    cmd = [str(PY_SYSTEM), *flags, str(MAYA_SERVER), "serve.server", "--engine", "maya",
           "--config", str(cfg_path), "--host", "127.0.0.1", "--port", str(PORT)]
    penv = os.environ.copy()
    penv.update({k: str(v) for k, v in env.items()})
    penv["PYTHONPATH"] = MAYA_PYTHONPATH
    penv["PATH"] = str(CUDA_BIN) + os.pathsep + penv.get("PATH", "")
    penv["MAYA_NC_PROFILE"] = str(prof_dst)
    meta = {"python": str(PY_SYSTEM), "python_flags": flags, "python_flags_note": flags_note,
            "config": str(cfg_path), "profile": str(prof_dst),
            "profile_copied": copied, "profile_source": str(prof_src),
            "env_keys": sorted(env),
            "env_flow_stats": penv.get("MAYA_NC_FLOW_STATS"),
            "env_flow_stats_defaulted": flow_defaulted,
            "max_context": context, "reserve_gb": round(reserve_mib / 1024, 2),
            "cwd": str(MAYA_ROOT)}
    return cmd, str(cfg.get("cwd") or MAYA_ROOT), penv, meta


def launch_basalt(context: int, reserve_mib: int, kv: str = "int8",
                  pool_workers: int | None = None, root: Path | None = None
                  ) -> tuple[list[str], str, dict, dict]:
    root_dir, exe, _python = basalt_paths(root)
    cmd = [str(exe), "serve", str(BASALT_MODEL), "--host", "127.0.0.1",
           "--port", str(PORT), "--gpu", "0", "--kv", str(kv), "--spec", "4",
           "--vision", "dynamic", "--max-context", str(int(context)),
           "--vram-reserve-mib", str(int(reserve_mib))]
    meta = {"exe": str(exe), "model": str(BASALT_MODEL), "kv": kv,
            "max_context": context, "reserve_mib": reserve_mib,
            "basalt_root": str(root_dir), "cwd": str(root_dir)}
    if pool_workers is not None:
        # Absent par defaut : le moteur choisit lui-meme son nombre de workers.
        cmd += ["--pool-workers", str(int(pool_workers))]
        meta["pool_workers"] = int(pool_workers)
    else:
        meta["pool_workers"] = "automatique (option non transmise)"
    # Le garde Maya herite le PYTHONPATH du venv Maya : Basalt le verrait dans sa
    # verification du lock uv et trouverait de mauvais paquets.
    penv = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME"):
        penv.pop(key, None)
    return cmd, str(root_dir), penv, meta


def remove_flag(args: list[str], flag: str) -> list[str]:
    """Retire un drapeau et sa valeur (ou sa forme --flag=valeur)."""
    out: list[str] = []
    index = 0
    while index < len(args):
        word = args[index]
        if word.split("=", 1)[0] == flag:
            index += 1 if "=" in word else 2
            continue
        out.append(word)
        index += 1
    return out


def basalt_test_config(out: Path, config: Path | None, context: int,
                       reserve_mib: int, kv: str,
                       pool_workers: int | None) -> tuple[Path, dict]:
    """Copie le profil Kiara fourni et reecrit sa liste ``args`` pour le banc.

    Le profil est un JSON Kiara (model_name, exe, model, args, host, port, env,
    log...) : les options du moteur vivent dans ``args``. On y remplace les
    valeurs avec ``set_flag`` et on fixe host, port et le journal dans --out.
    Le profil de production n'est jamais modifie.
    """
    overrides: list[str] = []

    if config is not None:
        src = Path(config)
        data = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"profil Basalt non objet JSON : {src}")
        origin = f"copie de {src}"
    else:
        data, origin = {}, "profil de test minimal (aucun --basalt-config)"

    args = data.get("args") or []
    if not isinstance(args, list) or any(not isinstance(word, str) for word in args):
        raise ValueError("les args du profil Basalt doivent etre une liste de chaines")
    args = set_flag(args, "--max-context", str(int(context)))
    args = set_flag(args, "--vram-reserve-mib", str(int(reserve_mib)))
    args = set_flag(args, "--kv", str(kv))
    if pool_workers is not None:
        args = set_flag(args, "--pool-workers", str(int(pool_workers)))
    else:
        # Absent : le moteur choisit lui-meme son nombre de workers.
        args = remove_flag(args, "--pool-workers")
    overrides += [f"args --max-context={int(context)}",
                  f"args --vram-reserve-mib={int(reserve_mib)}",
                  f"args --kv={kv}",
                  f"args --pool-workers={pool_workers if pool_workers is not None else 'absent'}"]
    data["args"] = args
    data["host"] = "127.0.0.1"
    data["port"] = PORT
    data["log"] = str(out / "basalt-engine.log")
    overrides += ["host=127.0.0.1", f"port={PORT}", f"log={data['log']}"]
    path = out / "basalt-test-config.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path, {"config_source": str(config) if config else None,
                  "config": str(path), "config_origin": origin,
                  "config_overrides": overrides,
                  "config_production_untouched": True}


def launch_basalt_entry(entry: Path, config: Path | None, out: Path, context: int,
                        reserve_mib: int, kv: str, pool_workers: int | None,
                        root: Path | None = None
                        ) -> tuple[list[str], str, dict, dict]:
    """Lance un candidat Kiara (maintenance/basalt/kiara_server.py) sur un profil
    de test, avec le Python du venv Basalt. Aucune ecriture hors du dossier --out."""
    root_dir, _exe, python = basalt_paths(root)
    cfg_path, cfg_meta = basalt_test_config(out, config, context, reserve_mib, kv,
                                            pool_workers)
    cmd = [str(python), "-B", "-u", str(entry), "serve.server",
           "--config", str(cfg_path)]
    meta = {"python": str(python), "entry": str(entry),
            "model": str(BASALT_MODEL), "kv": kv, "max_context": context,
            "reserve_mib": reserve_mib, "pool_workers": pool_workers,
            "basalt_root": str(root_dir), "cwd": str(root_dir), **cfg_meta}
    penv = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME"):
        penv.pop(key, None)
    return cmd, str(root_dir), penv, meta


def start_engine(cmd: list[str], cwd: str, env: dict, out: Path,
                 engine: str) -> tuple[subprocess.Popen, list]:
    out_log = out / f"{engine}.stdout.log"
    err_log = out / f"{engine}.stderr.log"
    files = [open(out_log, "w", encoding="utf-8"), open(err_log, "w", encoding="utf-8")]
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=files[0], stderr=files[1])
    except BaseException:
        for f in files:
            f.close()
        raise
    return proc, files


def stop_tree(proc: subprocess.Popen) -> dict:
    """Arrete uniquement l'arbre de CE processus : enfants d'abord, puis le parent."""
    info = {"tried": False, "remaining": []}
    try:
        parent = psutil.Process(proc.pid)
    except psutil.NoSuchProcess:
        return info
    info["tried"] = True
    try:
        procs = parent.children(recursive=True)
    except psutil.Error:
        procs = []
    procs.append(parent)
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=20.0)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(alive, timeout=10.0)
    for p in alive:
        try:
            if p.is_running():
                info["remaining"].append(p.pid)
        except psutil.Error:
            pass
    try:
        proc.wait(timeout=10.0)
    except subprocess.SubprocessError:
        pass
    return info


# --------------------------------------------------------------------- attente
def wait_ready(proc: subprocess.Popen) -> tuple[bool, dict, dict]:
    t0 = time.monotonic()
    models: dict = {}
    detail: dict = {}
    while time.monotonic() - t0 < READY_TIMEOUT_S:
        if proc.poll() is not None:
            detail["motif"] = f"processus sorti (code {proc.returncode})"
            return False, detail, models
        hcode, _, _, herr = http_json("GET", "/health", timeout=10.0)
        mcode, mbody, _, merr = http_json("GET", "/v1/models", timeout=10.0)
        detail = {"health_code": hcode, "models_code": mcode,
                  "health_error": herr, "models_error": merr}
        data = (mbody or {}).get("data") if isinstance(mbody, dict) else None
        if hcode == 200 and mcode == 200 and isinstance(data, list) and data:
            detail["ready_s"] = round(time.monotonic() - t0, 1)
            return True, detail, data[0]
        time.sleep(2.0)
    detail["motif"] = f"delai de {READY_TIMEOUT_S:.0f} s depasse"
    detail["attente_s"] = round(time.monotonic() - t0, 1)
    return False, detail, models


# ----------------------------------------------------------------------- essai
def tokens_from_usage(usage) -> dict:
    """Compteurs reels tels que le serveur les donne ; rien n'est recalcule."""
    if not isinstance(usage, dict):
        return {}
    details = usage.get("completion_tokens_details")
    reasoning_tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None
    return {"prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "reasoning_tokens": reasoning_tokens}


def _request_once(test: dict, messages: list, model: str) -> dict:
    """Une requete et son interpretation ; aucun chiffre n'est fabrique."""
    payload = {"model": model, "messages": messages,
               "max_tokens": test["max_tokens"], "temperature": 0, "top_p": 1,
               "min_p": 0, "reasoning_effort": "low", "stream": False}
    if test.get("tools"):
        payload["tools"] = test["tools"]
    t0 = time.perf_counter()
    code, body, _, err = http_json("POST", "/v1/chat/completions", payload,
                                   timeout=REQUEST_TIMEOUT_S)
    elapsed = round(time.perf_counter() - t0, 2)

    msg: dict = {}
    content = reasoning = ""
    calls: list = []
    finish_reason = None
    usage = timings = None
    if isinstance(body, dict):
        choices = body.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            finish_reason = choices[0].get("finish_reason")
        content = msg.get("content") if isinstance(msg.get("content"), str) else ""
        reasoning = msg.get("reasoning_content") if isinstance(msg.get("reasoning_content"), str) else ""
        calls = msg.get("tool_calls") or []
        usage = body.get("usage")
        timings = body.get("timings")

    # Timings natifs : si la reponse n'en fournit pas, les demander a /v1/status.
    timings_source = "response" if isinstance(timings, dict) and timings else None
    if timings_source is None:
        scode, sbody, _, _ = http_json("GET", "/v1/status", timeout=30.0)
        cand = sbody.get("timings") if isinstance(sbody, dict) else None
        if isinstance(cand, dict) and cand:
            timings, timings_source = cand, f"/v1/status ({scode})"
        else:
            timings = timings if isinstance(timings, dict) else None

    ok = code == 200 and isinstance(body, dict) and isinstance(body.get("choices"), list)
    marker_found = None
    if ok and test.get("marker"):
        marker_found = test["marker"].lower() in content.lower().replace(" ", "")
        ok = marker_found
    if ok and test["kind"] == "tool":
        ok = bool(calls)
    if ok and test["kind"] == "image":
        ok = "rouge" in content.lower()
    # kind == "quality" : pas de notation automatique, on garde la sortie brute.
    return {"code": code, "body": body, "err": err, "elapsed": elapsed,
            "finish_reason": finish_reason, "content": content,
            "reasoning": reasoning, "calls": calls, "usage": usage,
            "timings": timings, "timings_source": timings_source,
            "marker_found": marker_found, "ok": bool(ok)}


def shrink_document(text: str, target_chars: int) -> str:
    """Reduit un document synthetique en gardant la ligne marqueur et la question.

    La coupe se fait au milieu : le debut (donc le marqueur place vers 30 %) et la
    fin (question) sont conserves, si bien que le test reste interpretable.
    """
    if len(text) <= target_chars:
        return text
    lines = text.split("\n")
    anchor = 0
    for idx, line in enumerate(lines):
        if "code de verification" in line:
            anchor = idx
            break
    head = lines[:anchor + 1]
    tail = lines[-3:]
    budget = (target_chars - len("\n".join(head)) - 1
              - sum(len(line) + 1 for line in tail))
    if budget <= 0:
        return "\n".join(head + tail)
    kept: list[str] = []
    used = 0
    for line in reversed(lines[anchor + 1:-3]):
        if used + len(line) + 1 > budget:
            break
        kept.append(line)
        used += len(line) + 1
    kept.reverse()
    return "\n".join(head + kept + tail)


def _context_rejected(result: dict) -> bool:
    """Refus lie a la taille du contexte (jamais devine : message ou code explicite)."""
    if result["code"] in (400, 413, 422):
        return True
    text = " ".join(str(x) for x in (result["err"], result["body"])).lower()
    return any(w in text for w in ("context", "too long", "too many tokens", "maximum length"))


def _cap_messages(messages: list, context_tokens: int, ratio: float) -> tuple[list, bool]:
    """Ramene les longs textes a `ratio` de leur taille (et du contexte) ; le
    marqueur et la question restent en place."""
    context_chars = int(context_tokens * 3.8)
    capped, shrunk = [], False
    for m in messages:
        content = m.get("content")
        if isinstance(content, str) and len(content) > 2000:
            limit = int(min(context_chars, len(content)) * ratio)
            if len(content) > limit:
                capped.append({**m, "content": shrink_document(content, limit)})
                shrunk = True
                continue
        capped.append(m)
    return capped, shrunk


def _attempt_summary(messages: list, result: dict) -> dict:
    return {"http": result["code"], "ok": result["ok"],
            "elapsed_s": result["elapsed"],
            "prompt_chars": prompt_chars(messages),
            "prompt_tokens": tokens_from_usage(result["usage"]).get("prompt_tokens"),
            "finish_reason": result["finish_reason"],
            "error": (result["err"] or None)}


def run_test(test: dict, model: str, engine: str, journal: Journal,
             sampling: Sampling | None, context_tokens: int = 524288) -> bool:
    messages = list(test["messages"])
    result = _request_once(test, messages, model)
    attempts = [_attempt_summary(messages, result)]
    # Seuls les documents `long` sont recapes, et seulement si le moteur refuse :
    # la reduction est consignee, aucun resultat n'est invente.
    ratio = 0.85
    while (not result["ok"] and test.get("allow_cap") and ratio > 0.4
           and _context_rejected(result)):
        messages, shrunk = _cap_messages(messages, context_tokens, ratio)
        if not shrunk:
            break
        result = _request_once(test, messages, model)
        attempts.append(_attempt_summary(messages, result))
        ratio -= 0.25

    code, err = result["code"], result["err"]
    ok = result["ok"]
    elapsed = result["elapsed"]
    content, reasoning = result["content"], result["reasoning"]
    calls, usage = result["calls"], result["usage"]
    timings, timings_source = result["timings"], result["timings_source"]
    finish_reason, marker_found = result["finish_reason"], result["marker_found"]

    tokens = tokens_from_usage(usage)
    rec = {"engine": engine, "test": test["id"], "kind": test["kind"],
           "suite": test.get("suite"),
           "target_tokens": test.get("target_tokens"),
           "target_tokens_estimated": test.get("target_tokens_estimated"),
           "target_label": test.get("target_label"),
           "marker_position": test.get("marker_position"),
           "prompt_chars": prompt_chars(messages),
           "actual_prompt_tokens": tokens.get("prompt_tokens"),
           "max_tokens": test["max_tokens"], "http": code, "elapsed_s": elapsed,
           "ok": bool(ok), "finish_reason": finish_reason,
           "usage": usage, "tokens": tokens,
           "timings": timings, "timings_source": timings_source,
           "content": content[:4000], "reasoning": reasoning[:2000],
           "content_chars": len(content), "reasoning_chars": len(reasoning),
           "text_chars_sum": len(content) + len(reasoning),
           "expected": test.get("expected"),
           "tool_calls": calls, "marker": test.get("marker"),
           "marker_found": marker_found, "image_source": test.get("image_source"),
           "capped": len(attempts) > 1, "attempts": attempts,
           "resources": sampling.snapshot() if sampling else None,
           "error": err}
    journal.add(rec)

    t = timings if isinstance(timings, dict) else {}
    label = "ok" if ok else "ECHEC"
    tok = tokens_from_usage(usage)
    est = test.get("target_tokens_estimated")
    est_txt = f" est={est}" if est else ""
    print(f"[{engine}] {test['id']} {label} {elapsed:.1f}s "
          f"prompt={tok.get('prompt_tokens')}{est_txt} pred={tok.get('completion_tokens')} "
          f"finish={finish_reason} pp={t.get('prompt_per_second')} "
          f"dp={t.get('predicted_per_second')} timings={timings_source} "
          f"tentatives={len(attempts)}", flush=True)
    if not ok and err:
        print(f"[{engine}] {test['id']} erreur: {err[:300]}", flush=True)
    return bool(ok)


# ------------------------------------------------------------------------- main
def preflight(engine: str, entry: Path | None = None,
              config: Path | None = None, root: Path | None = None) -> str | None:
    root_dir, exe, python = basalt_paths(root)
    if not port_is_free(PORT):
        return f"port {PORT} deja ouvert : arreter le service avant le banc"
    if engine == "maya":
        for path in (MAYA_JSON, MAYA_SERVER, PY_SYSTEM, MAYA_ROOT / "serve" / "server.py"):
            if not path.exists():
                return f"chemin Maya absent : {path}"
    elif entry is not None:
        if not entry.is_file():
            return f"candidat Kiara absent : {entry}"
        if not python.is_file():
            return f"python du venv Basalt absent : {python}"
        if config is not None and not Path(config).is_file():
            return f"profil Basalt absent : {config}"
    else:
        if not root_dir.is_dir():
            return f"racine Basalt absente : {root_dir}"
        if not exe.is_file():
            return f"executable Basalt absent : {exe}"
        if not BASALT_MODEL.is_file():
            return f"modele Basalt absent ou incomplet : {BASALT_MODEL}"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="compare.py",
        description="Banc isole Maya / Basalt (a lancer sous maintenance/maya/guarded_compare.py)")
    ap.add_argument("--engine", choices=["maya", "basalt"], required=True)
    ap.add_argument("--out", type=Path, required=True, help="dossier des mesures")
    ap.add_argument("--context", type=int, default=524288, help="contexte maximal (defaut 524288)")
    ap.add_argument("--reserve", type=int, default=2048,
                    help="reserve VRAM en Mio (Basalt --vram-reserve-mib, Maya --reserve-gb)")
    ap.add_argument("--basalt-kv", choices=["int8", "fp8"], default="int8",
                    help="type de cache KV pour Basalt (defaut int8)")
    ap.add_argument("--suite", choices=["full", "tune", "prefill-2k", "long"], default="full",
                    help="jeu de tests : full (defaut, banc de reference), tune "
                         "(echauffement, 3 courts x2, 2K/8K/32K), prefill-2k "
                         "(echauffement puis 3 documents 2K, seeds 11/12/13, "
                         "sans prefixe commun) ou long "
                         "(echauffement, 120K puis ~480K jetons estimes)")
    ap.add_argument("--basalt-pool-workers", type=int, default=None,
                    help="workers de pool Basalt (--pool-workers) ; absent = "
                         "choix automatique du moteur")
    ap.add_argument("--basalt-root", type=Path, default=None,
                    help="racine runtime Basalt ; bin/basalt.exe et "
                         ".venv/Scripts/python.exe en derivent (defaut : runtime fixe)")
    ap.add_argument("--basalt-entry", type=Path, default=None,
                    help="candidat Kiara absolu (maintenance/basalt/kiara_server.py) "
                         "lance avec le Python du venv Basalt")
    ap.add_argument("--basalt-config", type=Path, default=None,
                    help="profil Kiara du candidat ; copie dans --out avant "
                         "application des options du banc, production intacte")
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)

    entry = args.basalt_entry
    if entry is not None:
        entry = Path(entry)
        if not entry.is_absolute():
            ap.error("--basalt-entry exige un chemin absolu")
    root = args.basalt_root
    if root is not None:
        root = Path(root)
        if not root.is_absolute():
            ap.error("--basalt-root exige un chemin absolu")
    suite = args.suite

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    journal = Journal(out / f"compare-{args.engine}-{stamp}.jsonl")
    proc = None
    files: list = []
    sampling = None
    try:
        motif = preflight(args.engine, entry, args.basalt_config, root)
        if motif:
            journal.add({"engine": args.engine, "kind": "preflight", "ok": False,
                         "motif": motif, "context": args.context, "reserve": args.reserve,
                         "suite": suite})
            print(f"[{args.engine}] preflight refuse : {motif}", flush=True)
            return 2

        if args.engine == "maya":
            cmd, cwd, env, meta = launch_maya(out, args.context, args.reserve)
        elif entry is not None:
            cmd, cwd, env, meta = launch_basalt_entry(
                entry, args.basalt_config, out, args.context, args.reserve,
                args.basalt_kv, args.basalt_pool_workers, root)
        else:
            cmd, cwd, env, meta = launch_basalt(args.context, args.reserve,
                                                args.basalt_kv,
                                                args.basalt_pool_workers, root)
        meta["suite"] = suite
        journal.add({"engine": args.engine, "kind": "launch", "ok": True, "cmd": cmd,
                     "cwd": cwd, "meta": meta})
        print(f"[{args.engine}] lancement...", flush=True)
        t_launch = time.monotonic()
        proc, files = start_engine(cmd, cwd, env, out, args.engine)

        ready, detail, model = wait_ready(proc)
        journal.add({"engine": args.engine, "kind": "ready", "ok": ready,
                     "detail": detail, "model": model.get("id") if model else None,
                     "launch_s": round(time.monotonic() - t_launch, 1)})
        print(f"[{args.engine}] pret={ready} modele={(model or {}).get('id')} "
              f"{detail.get('ready_s', detail.get('motif'))}", flush=True)
        if not ready:
            return 2

        sampling = Sampling(proc)
        sampling.start()

        results = [run_test(t, model["id"], args.engine, journal, sampling,
                            args.context)
                   for t in build_tests(suite)]
        total, ok_n = len(results), sum(1 for r in results if r)
        journal.add({"engine": args.engine, "kind": "summary", "tests": total,
                     "ok": ok_n, "echecs": total - ok_n, "suite": suite,
                     "resources": sampling.snapshot(),
                     "journal": str(journal.path)})
        print(f"[{args.engine}] termine: {ok_n}/{total} ok, journal {journal.path}", flush=True)
        return 0 if ok_n == total else 1
    except KeyboardInterrupt:
        journal.add({"engine": args.engine, "kind": "interruption", "ok": False})
        print(f"[{args.engine}] interruption utilisateur", flush=True)
        return 1
    except Exception as e:  # noqa: BLE001 - consigner tel quel, jamais masquer
        journal.add({"engine": args.engine, "kind": "erreur", "ok": False,
                     "motif": f"{type(e).__name__}: {e}"})
        print(f"[{args.engine}] erreur: {type(e).__name__}: {e}", flush=True)
        return 2
    finally:
        # L'arret du processus doit avoir lieu meme si celui de l'echantillonneur echoue.
        if sampling is not None:
            try:
                sampling.stop()
            except Exception as e:  # noqa: BLE001 - ne jamais empecher le nettoyage
                print(f"[{args.engine}] arret echantillonneur: {type(e).__name__}: {e}",
                      flush=True)
        if proc is not None:
            try:
                info = stop_tree(proc)
            except Exception as e:  # noqa: BLE001 - consigner, continuer le nettoyage
                info = {"tried": True, "error": f"{type(e).__name__}: {e}"}
            journal.add({"engine": args.engine, "kind": "arret", "detail": info})
        for f in files:
            try:
                f.close()
            except OSError:
                pass
        journal.close()


if __name__ == "__main__":
    raise SystemExit(main())
