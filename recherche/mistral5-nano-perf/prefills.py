"""Benchmark du prefill long (NemoChonk Nano) sur des prompts de 2048 et 8192 ids.

Le module reutilise campagne.py sans le modifier : Tokeniseur, phase (un demarrage,
prompts froids puis chauds, QUIT et controle), fenetre_qwen (arret/restauration de
Qwen en finally), exiger_eg2, MODELES_PROFILS, le drafter MTP Unsloth, ecrire_resume
et sauver_phase. Une seule fenetre Qwen englobe toutes les configurations ; chaque
configuration appelle phase une fois avec la liste complete des prompts, longueurs
melangees.

Les prompts sont construits a partir de la documentation publique locale de Maya
(MODELS.md, PROTOCOL.md, README) et de demandes synthetiques distinctes. Aucune
donnee Kiara n'est utilisee. Les ids sont tronques a la longueur exacte, le premier
id est distinct d'un prompt a l'autre et le hash porte sur les ids envoyes.

La generation est fixe a 32 tokens pour tous les prompts. La validation exige
n_prompt exact, n_gen = 32, reused = 0 a froid et reused > 0 a chaud. Le debit de
prefill publie est (n_prompt - reused) * 1000 / prompt_ms : a chaud il ne porte que
sur les tokens nouveaux, et la colonne reused reste visible.

usage (venv Maya) :
  python prefills.py --profiles L,M,U --mtp off,mtp --lengths 2048,8192
  python prefills.py --profiles M-gpu --mtp mtp --count-2048 3 --count-8192 1
  python prefills.py --valider-prompts

Sorties dans --out (defaut D:\\temp\\maya-nano-mesures) : mesures-prefill-<stamp>.jsonl
(ecrit phase par phase), resume-prefill-<stamp>.csv, resume-<stamp>.csv (format
campagne.py), prefills-<stamp>.json et un config-*.json par phase. Le parametre env
exact de chaque configuration est consigne dans le config et le JSON de run.

Pour M-gpu : MAYA_NC_CPU_MOE=0 et MAYA_NC_EXP_PROMOTE=1. Les autres profils ne
forcent pas ces variables. Chaque configuration utilise un profil expert neuf
(MAYA_NC_PROFILE), comme le fait campagne.phase.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import statistics
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

RACINE = Path(__file__).resolve().parent
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

import campagne as base  # noqa: E402  (campagne.py est dans le meme dossier)

TRAVAIL = base.TRAVAIL

# Documentation publique locale de Maya. PROTOCOL.md vit dans docs/qwen4moe sur ce poste.
CORPUS = (
    Path(r"E:\Maya\docs\MODELS.md"),
    Path(r"E:\Maya\docs\PROTOCOL.md"),
    Path(r"E:\Maya\docs\qwen4moe\PROTOCOL.md"),
    Path(r"E:\Maya\docs\README.md"),
)

# Demandes synthetiques distinctes, sans aucune donnee Kiara.
DEMANDES = (
    "Demande synthetique 1 : explique pas a pas comment mesurer le debit de prefill "
    "d'un serveur d'inference local, en distinguant la lecture du prompt de la generation.",
    "Demande synthetique 2 : compare deux strategies de cache de prompt, l'une par "
    "identifiants exacts, l'autre par blocs haches, puis discute les collisions et "
    "l'invalidation.",
    "Demande synthetique 3 : redige une checklist de validation d'un banc d'essai "
    "materiel couvrant la VRAM, le PCIe, l'horloge et la couverture des echantillons.",
    "Demande synthetique 4 : propose un plan de test pour verifier qu'un moteur respecte "
    "un contexte de 32768 jetons sans depasser la memoire disponible.",
    "Demande synthetique 5 : resume les differences entre un prefill froid et un prefill "
    "chaud, puis indique les metriques a publier dans chaque cas.",
    "Demande synthetique 6 : ecris une note technique sur l'effet de la longueur du "
    "prompt sur le temps jusqu'au premier jeton et sur le debit de decodage.",
    "Demande synthetique 7 : decris une methode reproductible pour comparer plusieurs "
    "profils de quantification sur un meme corpus textuel.",
)

# Prefixes courts dont le premier token differe, pour garantir des premiers ids distincts.
PREFIXES = ("Alpha. ", "Bravo. ", "Charlie. ", "Delta. ", "Echo. ",
            "Foxtrot. ", "Golf. ", "Hotel. ", "India. ", "Juliet. ",
            "Kilo. ", "Lima. ")

MARGE_PREFILL_S = 0.15


# ------------------------------------------------------------------- tokenisation
def charger_corpus() -> tuple[str, list[dict]]:
    """Concatene les documents publics disponibles et retourne aussi leurs empreintes."""
    blocs: list[str] = []
    sources: list[dict] = []
    for chemin in CORPUS:
        if not chemin.is_file():
            continue
        try:
            texte = chemin.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not texte.strip():
            continue
        blocs.append(texte)
        sources.append({"chemin": str(chemin), "octets": chemin.stat().st_size,
                        "caracteres": len(texte)})
    if not blocs:
        raise RuntimeError("aucun document de corpus disponible : " +
                           ", ".join(str(p) for p in CORPUS))
    return "\n\n".join(blocs), sources


def choisir_prefixe(tokeniseur, texte: str, longueur: int,
                    utilises: set[int]) -> tuple[str, list[int]]:
    """Prefixe dont le premier token n'est pas encore utilise, puis troncature exacte."""
    candidats = list(PREFIXES)
    for i in range(len(candidats), len(candidats) + 24):
        candidats.append(f"Repere{i:02d}. ")
    for prefixe in candidats:
        debut = tokeniseur.ids(prefixe)
        if not debut or debut[0] in utilises:
            continue
        ids = tokeniseur.ids(prefixe + texte)
        if len(ids) < longueur:
            continue
        ids = ids[:longueur]  # troncature token, jamais caracteres
        if ids[0] in utilises:
            continue
        utilises.add(ids[0])
        return prefixe, ids
    raise RuntimeError("premier id distinct introuvable pour un nouveau prompt")


def construire_prompts(longueurs: list[tuple[int, int]],
                       tokeniseur) -> tuple[list[dict], list[dict]]:
    """Prompts distincts de longueur exacte, corpus local + demande synthetique."""
    corpus, sources = charger_corpus()
    prompts: list[dict] = []
    premiers: set[int] = set()
    for longueur, nombre in longueurs:
        for rang in range(nombre):
            index = len(prompts)
            demande = DEMANDES[index % len(DEMANDES)]
            decalage = (index * 7919) % max(1, len(corpus))
            corps = corpus[decalage:] + corpus[:decalage]
            texte = f"{demande}\n\n{corps}"
            garde = 0
            while len(tokeniseur.ids(texte)) < longueur + 8:
                texte += "\n\n" + corps
                garde += 1
                if garde > 8:
                    raise RuntimeError("corpus trop court pour la longueur demandee")
            prefixe, ids = choisir_prefixe(tokeniseur, texte, longueur, premiers)
            if len(ids) != longueur:
                raise RuntimeError(f"prompt {longueur}-{rang + 1} : {len(ids)} ids")
            prompts.append({
                "nom": f"prefill-{longueur}-{rang + 1}",
                "longueur": longueur,
                "ids": ids,
                "hash": hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest(),
                "texte": (prefixe + texte)[:400],
                "demande": demande,
                "prefixe": prefixe,
                "tokeniseur": tokeniseur.source,
            })
    if len({p["ids"][0] for p in prompts}) != len(prompts):
        raise RuntimeError("premiers ids non distincts")
    if len({p["hash"] for p in prompts}) != len(prompts):
        raise RuntimeError("prompts non distincts")
    return prompts, sources


# ---------------------------------------------------------------------- NVML
class EchantillonneurMur:
    """Echantillonne NVML en temps mural (time.time) toutes les 100 ms.

    campagne.phase echantillonne deja la fenetre de decodage. Ici on garde une trace
    de la phase entiere pour recaler chaque requete sur sa fenetre de prefill.
    """

    def __init__(self, nvml, periode: float = 0.1):
        self.nvml = nvml
        self.periode = periode
        self.echantillons: list[dict] = []
        self._fin = threading.Event()
        self._fil: threading.Thread | None = None

    def __enter__(self):
        if self.nvml is None:
            return self

        def boucle():
            while not self._fin.wait(self.periode):
                try:
                    e = self.nvml.instantane()
                    e["t"] = time.time()
                    self.echantillons.append(e)
                except Exception:  # noqa: BLE001 - une lecture ratee ne casse pas la mesure
                    pass

        self._fil = threading.Thread(target=boucle, daemon=True)
        self._fil.start()
        return self

    def __exit__(self, *_):
        self._fin.set()
        if self._fil is not None:
            self._fil.join(timeout=5)
        return False


def integrer_prefill(echantillons: list[dict], row: dict) -> dict:
    """Materiel NVML sur la fenetre de prefill estimee de la requete."""
    if not echantillons:
        return {}
    try:
        fin_requete = float(row["date_epoch"])
        duree = float(row["duree_wall_s"])
        prompt_ms = float(row["prompt_ms"] or 0.0)
    except (KeyError, TypeError, ValueError):
        return {}
    debut = fin_requete - duree
    fin = min(fin_requete, debut + prompt_ms / 1000.0 + MARGE_PREFILL_S)
    if fin <= debut:
        return {}
    materiel = base.integrer(echantillons, debut, fin)
    materiel.update({"fenetre": "prefill", "debut_epoch": round(debut, 6),
                     "fin_epoch": round(fin, 6), "marge_s": MARGE_PREFILL_S})
    return materiel


# ----------------------------------------------------------------- validation
def valider_row(row: dict, prompt: dict, gen_length: int) -> None:
    problemes: list[str] = []
    if row.get("erreur"):
        problemes.append("ERR " + str(row["erreur"]))
    if row.get("n_gen") != gen_length:
        problemes.append(f"n_gen {row.get('n_gen')} != {gen_length}")
    if row.get("n_sortie") != gen_length:
        problemes.append(f"{row.get('n_sortie')} T != {gen_length}")
    if row.get("finish") != "length":
        problemes.append("finish " + str(row.get("finish")))
    if row.get("n_prompt") != len(prompt["ids"]):
        problemes.append(f"n_prompt {row.get('n_prompt')} != {len(prompt['ids'])} ids")
    if row.get("n_prompt") != prompt["longueur"]:
        problemes.append(f"n_prompt {row.get('n_prompt')} != {prompt['longueur']}")
    if row.get("hash_prompt") != prompt["hash"]:
        problemes.append("hash des ids different")
    reused = row.get("reused")
    if row.get("etat_kv") == "froid" and reused != 0:
        problemes.append(f"reused froid {reused}")
    if row.get("etat_kv") == "chaud" and not reused:
        problemes.append("reused chaud nul")
    if reused is not None and not 0 <= reused <= (row.get("n_prompt") or 0):
        problemes.append(f"reused hors bornes {reused}")
    if problemes:
        raise RuntimeError("requete invalide : " + " ; ".join(problemes))


def enrichir(row: dict, prompt: dict, gen_length: int, env: dict) -> dict:
    """Ajoute les debits et temps derives, sans masquer le reused des prompts chauds."""
    n_prompt = int(row["n_prompt"])
    reused = int(row["reused"] or 0)
    nouveaux = n_prompt - reused
    prompt_ms = float(row["prompt_ms"] or 0.0)
    decode_ms = float(row["decode_ms"] or 0.0)
    row["longueur"] = prompt["longueur"]
    row["nouveaux_tokens"] = nouveaux
    row["prefill_t_s"] = (round(nouveaux * 1000.0 / prompt_ms, 2)
                          if nouveaux > 0 and prompt_ms > 0 else None)
    row["ttft_ms_approx"] = (round(prompt_ms + decode_ms / gen_length, 2)
                             if decode_ms > 0 and gen_length > 0 else None)
    row["decode_t_s"] = (round(gen_length * 1000.0 / decode_ms, 2)
                         if decode_ms > 0 else None)
    row["temps_total_ms"] = (row.get("materiel") or {}).get("duree_totale_ms")
    row["env_surcharges"] = dict(env)
    return row


# --------------------------------------------------------------------- resume
def _med(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return round(statistics.median(valeurs), 2) if valeurs else ""


def _bornes(valeurs) -> tuple:
    valeurs = [v for v in valeurs if v is not None]
    if not valeurs:
        return "", ""
    return round(min(valeurs), 2), round(max(valeurs), 2)


def _materiel(row: dict, cle: str):
    """Materiel de la fenetre de prefill si elle est couverte, sinon fenetre de decodage."""
    prefill = row.get("materiel_prefill") or {}
    if (prefill.get("fenetre_echantillons") or 0) >= 2 and prefill.get(cle) is not None:
        return prefill.get(cle)
    return (row.get("materiel") or {}).get(cle)


def ecrire_resume_prefill(lignes: list[dict], chemin: Path) -> None:
    """CSV longueur / profil / mode / kv, medianes des debits et du materiel."""
    groupes: dict[tuple, list[dict]] = {}
    for ligne in lignes:
        groupes.setdefault((ligne["longueur"], ligne["profil"], ligne["mtp"],
                            ligne["etat_kv"]), []).append(ligne)
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([
            "longueur", "profil", "mode", "kv", "requetes",
            "n_prompt_med", "reused_med", "nouveaux_tokens_med",
            "prefill_t_s_med", "prefill_t_s_min", "prefill_t_s_max",
            "ttft_ms_approx_med", "decode_t_s_med", "temps_total_ms_med",
            "vram_pic_mib_med", "pcie_rx_kib_s_moy", "pcie_tx_kib_s_moy",
            "gpu_pct_moy", "fenetre_gpu"])
        for (longueur, profil, mtp, kv), lot in sorted(groupes.items()):
            mini, maxi = _bornes([l["prefill_t_s"] for l in lot])
            couverts = sum(1 for l in lot
                           if (l.get("materiel_prefill") or {}).get("fenetre_echantillons", 0) >= 2)
            fenetre = ("prefill" if couverts == len(lot)
                       else "mixte" if couverts else "decode")
            writer.writerow([
                longueur, profil, mtp, kv, len(lot),
                _med([l["n_prompt"] for l in lot]),
                _med([l["reused"] for l in lot]),
                _med([l["nouveaux_tokens"] for l in lot]),
                _med([l["prefill_t_s"] for l in lot]), mini, maxi,
                _med([l["ttft_ms_approx"] for l in lot]),
                _med([l["decode_t_s"] for l in lot]),
                _med([l["temps_total_ms"] for l in lot]),
                _med([_materiel(l, "vram_pic_mib") for l in lot]),
                _med([_materiel(l, "pcie_rx_kib_s_moy") for l in lot]),
                _med([_materiel(l, "pcie_tx_kib_s_moy") for l in lot]),
                _med([_materiel(l, "gpu_pct_moy") for l in lot]),
                fenetre])


# ----------------------------------------------------------------------- env
@contextmanager
def env_surcharges(valeurs: dict):
    """Force les variables demandees puis restaure exactement l'environnement precedent."""
    anciens = {cle: os.environ.get(cle) for cle in valeurs}
    try:
        os.environ.update(valeurs)
        yield
    finally:
        for cle, valeur in anciens.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur


def env_force(eprof: Path, surcharges: dict) -> dict:
    """Variables reellement forcees par campagne.phase pour cette phase."""
    return {
        "CUDA_VISIBLE_DEVICES": "0",
        "CUDA_DEVICE_ORDER": "PCI_BUS_ID",
        "MAYA_NC_PROFILE": str(eprof),
        "MAYA_Q4_SNAPSHOT_EVERY": "128",
        "MAYA_NC_FLOW_STATS": "1",
        "TEMP": str(TRAVAIL),
        "TMP": str(TRAVAIL),
        **surcharges,
    }


# ------------------------------------------------------------------------ main
def parser() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Benchmark prefill long NemoChonk Nano (reutilise campagne.py)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    ap.add_argument("--profiles", default="L,M,U",
                    help="L, M, U, M-gpu (M-gpu = profil M avec experts sur GPU)")
    ap.add_argument("--mtp", default="off,mtp", help="off, mtp")
    ap.add_argument("--lengths", default="2048,8192", help="longueurs de prompt en ids")
    ap.add_argument("--count-2048", type=int, default=5)
    ap.add_argument("--count-8192", type=int, default=2)
    ap.add_argument("--gen-length", type=int, default=32)
    ap.add_argument("--reserve-gb", type=float, default=2.0)
    ap.add_argument("--context", type=int, default=32768)
    ap.add_argument("--exe", type=Path, default=base.MAYA / "build" / "maya-nemochonk.exe")
    ap.add_argument("--threads", type=int, default=16)
    ap.add_argument("--prefill-chunk", type=int, default=4096)
    ap.add_argument("--prompt-cache", type=int, default=8)
    ap.add_argument("--start-timeout", type=float, default=1800.0)
    ap.add_argument("--out", type=Path, default=TRAVAIL)
    ap.add_argument("--valider-prompts", action="store_true",
                    help="construit et controle les prompts puis quitte (aucun moteur)")
    return ap.parse_args()


def parse_profils(texte: str) -> list[str]:
    profils: list[str] = []
    for brut in texte.split(","):
        profil = brut.strip().upper().replace("_", "-")
        if profil == "MGPU":
            profil = "M-GPU"
        if profil not in ("L", "M", "U", "M-GPU"):
            raise SystemExit("--profiles attend L, M, U ou M-gpu")
        if profil not in profils:
            profils.append(profil)
    if not profils:
        raise SystemExit("--profiles vide")
    return profils


def parse_mtps(texte: str) -> list[str]:
    mtps: list[str] = []
    for brut in texte.split(","):
        mtp = brut.strip().lower()
        if mtp not in ("off", "mtp"):
            raise SystemExit("--mtp attend off ou mtp")
        if mtp not in mtps:
            mtps.append(mtp)
    if not mtps:
        raise SystemExit("--mtp vide")
    return mtps


def parse_longueurs(texte: str) -> list[int]:
    longueurs: list[int] = []
    for brut in texte.split(","):
        try:
            longueur = int(brut.strip())
        except ValueError:
            raise SystemExit("--lengths attend 2048 et/ou 8192") from None
        if longueur not in (2048, 8192):
            raise SystemExit("--lengths attend 2048 et/ou 8192")
        if longueur not in longueurs:
            longueurs.append(longueur)
    if not longueurs:
        raise SystemExit("--lengths vide")
    return longueurs


def main() -> int:
    args = parser()
    profils = parse_profils(args.profiles)
    mtps = parse_mtps(args.mtp)
    longueurs = parse_longueurs(args.lengths)
    if args.gen_length < 1:
        raise SystemExit("--gen-length doit etre positif")
    if args.reserve_gb < 0:
        raise SystemExit("--reserve-gb doit etre positif ou nul")
    if 2048 in longueurs and not 1 <= args.count_2048 <= 5:
        raise SystemExit("--count-2048 attend 1 a 5")
    if 8192 in longueurs and not 1 <= args.count_8192 <= 2:
        raise SystemExit("--count-8192 attend 1 a 2")
    comptes = {2048: args.count_2048, 8192: args.count_8192}
    plan = [(longueur, comptes[longueur]) for longueur in longueurs]
    if args.context < max(longueurs) + args.gen_length:
        raise SystemExit("--context trop petit pour la longueur et la generation")

    tokeniseur = base.Tokeniseur(base.TOKENISEUR)
    prompts, sources = construire_prompts(plan, tokeniseur)
    if args.valider_prompts:
        print(json.dumps({
            "tokeniseur": tokeniseur.source,
            "corpus": sources,
            "prompts": [{"nom": p["nom"], "longueur": p["longueur"],
                         "n_ids": len(p["ids"]), "premier_id": p["ids"][0],
                         "hash": p["hash"], "prefixe": p["prefixe"],
                         "demande": p["demande"]} for p in prompts],
            "premiers_ids_distincts": len({p["ids"][0] for p in prompts}) == len(prompts),
        }, ensure_ascii=False, indent=2), flush=True)
        return 0

    for profil in profils:
        modele_profil = "M" if profil == "M-GPU" else profil
        modele = base.MODELES_PROFILS.get(modele_profil)
        if modele is None or not modele.exists():
            raise SystemExit(f"modele {modele_profil} introuvable : {modele}")
    if "U" in profils and "mtp" in mtps:
        drafter = base.MTP_PROFILS["U"]
        if not drafter.exists():
            raise SystemExit(f"drafter MTP du profil U introuvable : {drafter}")

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    mesures = args.out / f"mesures-prefill-{stamp}.jsonl"
    resume_classique = args.out / f"resume-{stamp}.csv"
    resume_prefill = args.out / f"resume-prefill-{stamp}.csv"
    meta = args.out / f"prefills-{stamp}.json"
    mesures.write_text("", encoding="utf-8")

    phase_args = argparse.Namespace(
        exe=args.exe, context=args.context, reserve_gb=args.reserve_gb,
        threads=args.threads, prefill=args.prefill_chunk,
        prompt_cache=args.prompt_cache, start_timeout=args.start_timeout,
        out=args.out, length=args.gen_length, trace_dll=None)

    (meta).write_text(json.dumps({
        "date": stamp,
        "gen_length": args.gen_length,
        "context": args.context,
        "reserve_gb": args.reserve_gb,
        "profiles": profils,
        "mtp": mtps,
        "lengths": longueurs,
        "counts": {str(k): v for k, v in comptes.items()},
        "tokeniseur": tokeniseur.source,
        "corpus": sources,
        "prompts": [{"nom": p["nom"], "longueur": p["longueur"],
                     "hash": p["hash"], "premier_id": p["ids"][0],
                     "demande": p["demande"], "prefixe": p["prefixe"],
                     "texte": p["texte"]} for p in prompts],
        "env": {"M-gpu": {"MAYA_NC_CPU_MOE": "0", "MAYA_NC_EXP_PROMOTE": "1"},
                "autres": "non forcees",
                "profil_expert": "neuf par configuration (MAYA_NC_PROFILE)"},
        "commande_phase": "campagne.phase (10 arguments, trace_dll=None)",
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    noms = {p["nom"]: p for p in prompts}
    toutes: list[dict] = []
    try:
        nvml = None
        try:
            nvml = base.Nvml()
        except OSError:
            nvml = None

        print(f"Tokeniseur : {tokeniseur.source} ; {len(prompts)} prompts "
              f"({', '.join(str(p['longueur']) for p in prompts)} ids), "
              f"premieres ids {[p['ids'][0] for p in prompts]}", flush=True)

        with base.fenetre_qwen():
            base.exiger_eg2("avant prefill")
            for profil in profils:
                modele_profil = "M" if profil == "M-GPU" else profil
                modele = base.MODELES_PROFILS[modele_profil]
                surcharges = ({"MAYA_NC_CPU_MOE": "0", "MAYA_NC_EXP_PROMOTE": "1"}
                              if profil == "M-GPU" else {})
                for mtp in mtps:
                    eprof = args.out / f"prefill-{profil}-{mtp}-{stamp}.nc_eprof"
                    eprof.unlink(missing_ok=True)  # profil expert neuf
                    drafter = (base.MTP_PROFILS.get(modele_profil)
                               if mtp == "mtp" else None)
                    print(f"{profil} mode={mtp} : phase unique, "
                          f"{len(prompts)} prompts ...", flush=True)
                    with env_surcharges(surcharges):
                        with EchantillonneurMur(nvml) as echantillonneur:
                            lot = base.phase(profil, mtp, modele, eprof, prompts,
                                             phase_args, stamp, None, "froid", drafter)
                            echantillons = list(echantillonneur.echantillons)
                    etat_eprof = base.verifier_eprof(eprof)
                    for row in lot:
                        prompt = noms[row["prompt"]]
                        valider_row(row, prompt, args.gen_length)
                        enrichir(row, prompt, args.gen_length, surcharges)
                        row["materiel_prefill"] = integrer_prefill(echantillons, row)
                        row["eprof"] = etat_eprof
                    if lot:
                        config = lot[0]["configuration"]
                        config["env_surcharges"] = dict(surcharges)
                        config["env_moteur_force"] = env_force(eprof, surcharges)
                        config["eprof_etat"] = etat_eprof
                        chemin_config = config.get("fichier_config")
                        if chemin_config:
                            Path(chemin_config).write_text(json.dumps(
                                config, ensure_ascii=False, indent=2), encoding="utf-8")
                    base.sauver_phase(lot, toutes, mesures, resume_classique)
                    print(f"  {len(lot)} requetes validees, profil expert {etat_eprof}",
                          flush=True)
                    base.exiger_eg2(f"{profil}-{mtp}")
            base.exiger_eg2("apres prefill")
    finally:
        if toutes:
            ecrire_resume_prefill(toutes, resume_prefill)

    print(f"Ecrit {mesures.name}, {resume_prefill.name}, {resume_classique.name} "
          f"et {meta.name} dans {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
