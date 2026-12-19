#!/usr/bin/env python3
"""Analyse d'une trace CUPTI NemoChonk (Maya nano) : fenetres de decodage et CSV agreges.

Entrees (aucune trace n'est copiee ni modifiee)
-----------------------------------------------
1. `TRACE` : dossier `trace-<stamp>` produit par `campagne.py --trace-dll`, contenant un
   sous-dossier par phase (`<profil>-<mtp>-<tour>`, tour 1 = expert froid, 2 = chaud) avec :
   - `markers.jsonl` : `date_epoch_ns_start` / `date_epoch_ns_done` par requete ;
   - `trace.tsv` : en-tete `kind start_ns end_ns name bytes copy_kind`, lignes `kernel` et
     `memcpy`, notes `# ...` dont `# dropped_records=...` (format `trace_cupti.cpp`) ;
   - `epoch.json` : rappel de l'horodatage et de la DLL injectee.
2. `--mesures` : `mesures-<stamp>.jsonl` de la campagne (une ligne par requete : `decode_ms`,
   `prompt_ms`, `n_gen`, `profil`, `mtp`, `profil_expert`, `prompt`, `etat_kv`, `configuration`).

Fenetre de decodage
-------------------
`fin = marqueur done`, `debut = fin - decode_ms`. La consigne DONE et le marqueur sont separes
de quelques centaines de microsecondes : la derive est reportee (`ecart_fin_ms`).
Un record CUPTI est rattache a une fenetre des qu'il la chevauche (`overlap`), meme s'il commence
avant ou finit apres : les durees brutes sont conservees, la part dans la fenetre est bornee
(`*_fenetre_ns`, `octets_prorata`).

Sorties (dossier parent du dossier de trace, jamais dedans)
-----------------------------------------------------------
`analyse-<stamp>-kernels.csv`, `-classes.csv`, `-memcpy.csv`, `-fenetres.csv` et
`analyse-<stamp>-lecture.txt` (methode, avertissements, regles de classement).

Limites a garder en tete
------------------------
- Les chargements **mapped** (poids `[embd: mapped]`, `path=map`) passent par des kernels et des
  defauts de page, pas par des `memcpy` CUPTI : le volume `memcpy` n'est pas le trafic PCIe total.
- La somme des durees de kernels n'est pas le temps mural : plusieurs streams se chevauchent.
  La colonne `recouvrement` (somme bornee / union) le quantifie ; > 1 signifie du parallelisme.
- Les durees CUPTI sont celles du materiel, pas celles vues par le serveur (file d'attente incluse).

Usage
-----
  python analyse_trace.py D:\\temp\\maya-nano-mesures\\trace-20261218-151013 ^
      --mesures D:\\temp\\maya-nano-mesures\\mesures-20261218-151013.jsonl
  python analyse_trace.py <TRACE> --mesures <JSONL> --out <dossier> --regles <regles.json>

Codes : 0 ok, 2 argument/IO, 3 incoherence (horloge, fenetres inexploitables).
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import re
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

# ------------------------------------------------------------------ constantes de format
# CUpti_ActivityMemcpyKind de la CUPTI 12.4 utilisee pour construire trace_cupti.cpp
# (D:\temp\maya-nemochonk-instrumentation\include\cupti_activity.h, enum non contigu a 12.4).
COPY_KINDS = {
    0: ("inconnu", "sens indetermine"),
    1: ("HtoD", "hote -> device"),
    2: ("DtoH", "device -> hote"),
    3: ("HtoA", "hote -> tableau device"),
    4: ("AtoH", "tableau device -> hote"),
    5: ("AtoA", "tableau -> tableau device"),
    6: ("AtoD", "tableau device -> device"),
    7: ("DtoA", "device -> tableau device"),
    8: ("DtoD", "device -> device"),
    9: ("HtoH", "hote -> hote"),
    10: ("PtoP", "pair a pair"),
}

TOURS = {"1": "froid", "2": "chaud"}
ECART_TOLERANCE_S = 5.0          # derive toleree entre marqueur DONE et date_epoch du JSONL
FUSEAU_NS = 3600 * 10**9         # pas de recherche d'un decalage de fuseau

# ------------------------------------------------------------------------ classement
# Regles volontairement conservatrices, appliquees dans cet ordre sur le nom exact du kernel
# (minuscules). Tout ce qui n'est pas reconnu reste `non-classe` : les noms et les comptes
# sont toujours ecrits tels quels, le classement ne remplace jamais la mesure.
RE_EXPERT = re.compile(r"(moe|expert|routed|router|topk|top_k|ffn_exp)")
RE_DOWN = re.compile(r"(down|w2|fc2)")
RE_GATE = re.compile(r"(gate|w1|fc1)")
RE_UP = re.compile(r"(up|w3|fc3)")
RE_ATTENTION = re.compile(r"(attention|attn|sdpa|flash|softmax_attn)")
RE_DENSE = re.compile(r"(gemm|matmul|dense|wqkv|qkv|o_proj|linear|proj)")
RE_NORM = re.compile(r"(rms_?norm|layer_?norm|norm)")
RE_QUANT = re.compile(r"(dequant|quant|mxfp|q4_|q8_|iq3|iq4|e4m3|e5m2|nvfp4)")
RE_REDUCTION = re.compile(r"(reduce|reduction|argmax|softmax|topk|sum)")
RE_COPIE = re.compile(r"(copy|cast|convert|cvt|transpose|permute|contiguous|cat_|pad|slice|"
                      r"gather|scatter|fill|memset)")
RE_ELEMENT = re.compile(r"(elementwise|silu|gelu|swiglu|sigmoid|scale|mul|add|act)")


REGLES_ACTIVES: list[tuple[re.Pattern, str]] | None = None


def classer_kernel(nom: str) -> str:
    """Classe heuristique d'un kernel a partir de son nom exact (jamais modifie)."""
    if REGLES_ACTIVES:
        for motif, classe in REGLES_ACTIVES:
            if motif.search(nom):
                return classe
    n = nom.lower()
    if RE_EXPERT.search(n):
        if RE_DOWN.search(n):
            return "routed-down"
        if RE_GATE.search(n):
            return "routed-gate"
        if RE_UP.search(n):
            return "routed-up"
        return "routed-autre"
    if RE_ATTENTION.search(n):
        return "attention"
    if RE_DENSE.search(n):
        return "dense"
    if RE_NORM.search(n):
        return "norme"
    if RE_QUANT.search(n):
        return "dequantification"
    if RE_REDUCTION.search(n):
        return "reduction"
    if RE_COPIE.search(n):
        return "copie-format"
    if RE_ELEMENT.search(n):
        return "elementwise"
    return "non-classe"


REGLES_DEFAUT = [
    (RE_EXPERT, "routed-* (expert MoE)"),
    (RE_ATTENTION, "attention"),
    (RE_DENSE, "dense"),
    (RE_NORM, "norme"),
    (RE_QUANT, "dequantification"),
    (RE_REDUCTION, "reduction"),
    (RE_COPIE, "copie-format"),
    (RE_ELEMENT, "elementwise"),
]

# ------------------------------------------------------------------------- structures
@dataclass
class Fenetre:
    profil: str
    mtp: str
    etat_expert: str
    prompt: str
    etat_kv: str
    debut_ns: int
    fin_ns: int
    start_marker_ns: int
    done_marker_ns: int
    decode_ms: float = 0.0
    prompt_ms: float = 0.0
    n_gen: int = 0
    n_prompt_ids: int = 0
    date_epoch: float | None = None
    chemin_kv: str | None = None
    ligne: dict | None = None
    valide: bool = True
    avertissements: list[str] = field(default_factory=list)
    # remplissage pendant le parcours
    intervalles: list[tuple[int, int]] = field(default_factory=list)
    kernels: int = 0
    kernels_somme_ns: int = 0
    kernels_fenetre_ns: int = 0
    memcpy: int = 0
    memcpy_octets: int = 0
    memcpy_octets_fenetre: float = 0.0
    memcpy_somme_ns: int = 0

    @property
    def groupe(self) -> tuple:
        return (self.profil, self.mtp, self.etat_expert, self.prompt, self.etat_kv)

    @property
    def duree_ms(self) -> float:
        return (self.fin_ns - self.debut_ns) / 1e6


@dataclass
class EtatPhase:
    nom: str
    dossier: Path
    profil: str
    mtp: str
    etat_expert: str
    fenetres: list[Fenetre] = field(default_factory=list)
    kernels: dict = field(default_factory=dict)      # (groupe, classe, nom) -> [n, somme, somme_fenetre, durees]
    memcpys: dict = field(default_factory=dict)      # (groupe, copy_kind, sens) -> [n, octets, octets_prorata, somme, durees]
    records: int = 0
    records_rejetes: int = 0
    hors_fenetre: int = 0
    dropped: int = 0
    debut_trace_ns: int | None = None
    fin_trace_ns: int | None = None
    avertissements: list[str] = field(default_factory=list)


# ------------------------------------------------------------------------------ lecture
def lire_markers(chemin: Path, etat: EtatPhase) -> None:
    """Apparie chaque start/done dans l'ordre d'ecriture et construit les fenetres."""
    if not chemin.is_file():
        etat.avertissements.append(f"markers.jsonl absent : {chemin}")
        return
    en_attente: dict | None = None
    with chemin.open("r", encoding="utf-8", errors="replace") as f:
        for numero, ligne in enumerate(f, 1):
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                m = json.loads(ligne)
            except json.JSONDecodeError:
                etat.avertissements.append(f"markers.jsonl ligne {numero} illisible")
                continue
            if "date_epoch_ns_start" in m:
                if en_attente is not None:
                    etat.avertissements.append(
                        f"markers.jsonl : start sans done pour {en_attente.get('prompt')}")
                en_attente = m
            elif "date_epoch_ns_done" in m:
                if en_attente is None:
                    etat.avertissements.append(
                        f"markers.jsonl ligne {numero} : done sans start")
                    continue
                debut = int(en_attente["date_epoch_ns_start"])
                fin = int(m["date_epoch_ns_done"])
                for cle in ("prompt", "etat_kv"):
                    if m.get(cle) != en_attente.get(cle):
                        etat.avertissements.append(
                            f"markers.jsonl : {cle} different entre start et done ligne {numero}")
                if fin <= debut:
                    etat.avertissements.append(f"marqueur done avant start ({m.get('prompt')})")
                etat.fenetres.append(Fenetre(
                    profil=str(m.get("profil", etat.profil)),
                    mtp=str(m.get("mtp", etat.mtp)),
                    etat_expert=str(m.get("etat_expert", etat.etat_expert)),
                    prompt=str(m.get("prompt", "")),
                    etat_kv=str(m.get("etat_kv", "")),
                    debut_ns=debut, fin_ns=fin,
                    start_marker_ns=debut, done_marker_ns=fin))
                en_attente = None
    if en_attente is not None:
        etat.avertissements.append("markers.jsonl : dernier start sans done (requete interrompue)")


def apparier_mesures(etat: EtatPhase, mesures: list[dict]) -> None:
    """Associe chaque fenetre a sa ligne JSONL (memes profil/mtp/expert/prompt/KV)."""
    candidates = [l for l in mesures
                  if str(l.get("profil")) == etat.profil
                  and str(l.get("mtp")) == etat.mtp
                  and str(l.get("profil_expert")) == etat.etat_expert]
    if not candidates:
        etat.avertissements.append(
            f"aucune ligne de mesures pour {etat.profil}/{etat.mtp}/{etat.etat_expert}")
        return
    index: dict[tuple, list[dict]] = defaultdict(list)
    for ligne in candidates:
        index[(str(ligne.get("prompt")), str(ligne.get("etat_kv")))].append(ligne)
    consomme: list[dict] = []
    for fenetre in etat.fenetres:
        lot = index.get((fenetre.prompt, fenetre.etat_kv))
        if not lot:
            fenetre.avertissements.append("ligne JSONL introuvable")
            continue
        ligne = lot.pop(0)
        consomme.append(ligne)
        fenetre.ligne = ligne
        fenetre.decode_ms = float(ligne.get("decode_ms") or 0.0)
        fenetre.prompt_ms = float(ligne.get("prompt_ms") or 0.0)
        fenetre.n_gen = int(ligne.get("n_gen") or 0)
        fenetre.n_prompt_ids = int(ligne.get("n_prompt_ids") or 0)
        fenetre.date_epoch = ligne.get("date_epoch")
        config = ligne.get("configuration") or {}
        info = config.get("info") or {}
        fenetre.chemin_kv = info.get("path")
        if fenetre.decode_ms <= 0:
            fenetre.valide = False
            etat.avertissements.append(
                f"fenetre {fenetre.prompt}/{fenetre.etat_kv} sans decode_ms : ignoree")
            continue
        # Consigne DONE - decode_ms : la duree decode est mesuree cote moteur, le marqueur
        # done est ecrit juste apres la lecture de DONE.
        fenetre.debut_ns = fenetre.done_marker_ns - int(round(fenetre.decode_ms * 1e6))
        if fenetre.debut_ns <= fenetre.start_marker_ns:
            fenetre.avertissements.append("fenetre decode anterieure au marqueur start")
        if fenetre.date_epoch:
            derive = fenetre.done_marker_ns / 1e9 - float(fenetre.date_epoch)
            if abs(derive) > ECART_TOLERANCE_S:
                fenetre.avertissements.append(
                    f"horloge : marqueur done a {derive:+.1f} s de date_epoch JSONL")
    restants = sum(len(v) for v in index.values())
    if restants:
        etat.avertissements.append(
            f"{restants} ligne(s) de mesures non appariées (fenetre absente de la trace)")
    if len(consomme) != len(etat.fenetres):
        etat.avertissements.append(
            f"{len(etat.fenetres) - len(consomme)} fenetre(s) sans mesure")


def parcourir_trace(etat: EtatPhase, premier_passa: bool, decalage_ns: int):
    """Lit trace.tsv ; premier passage = bornes/dropped, second = rattachement aux fenetres."""
    chemin = etat.dossier / "trace.tsv"
    if not chemin.is_file():
        etat.avertissements.append(f"trace.tsv absent : {chemin}")
        return
    fenetres = sorted(etat.fenetres, key=lambda f: f.debut_ns)
    debuts = [f.debut_ns for f in fenetres]
    bornes = [(f.debut_ns, f.fin_ns) for f in fenetres]
    plage_debut = min((b[0] for b in bornes), default=None)
    plage_fin = max((b[1] for b in bornes), default=None)

    def fenetres_chevauchees(debut: int, fin: int):
        if not fenetres:
            return []
        if plage_debut is None or fin <= plage_debut or debut >= plage_fin:
            return []
        j = bisect.bisect_left(debuts, debut)
        trouvees = []
        k = j - 1
        while k >= 0 and fenetres[k].fin_ns > debut and (j - k) <= 64:
            if fenetres[k].debut_ns <= fin:
                trouvees.append(fenetres[k])
            k -= 1
        for k in range(j, min(len(fenetres), j + 2)):
            if fenetres[k].debut_ns <= fin and fenetres[k].fin_ns >= debut:
                trouvees.append(fenetres[k])
        return trouvees

    with chemin.open("r", encoding="utf-8", errors="replace", newline="") as f:
        lecteur = csv.reader(f, delimiter="\t")
        for champs in lecteur:
            if not champs:
                continue
            if champs[0].startswith("#"):
                texte = "\t".join(champs)
                m = re.search(r"dropped_records=(\d+)", texte)
                if m and premier_passa:
                    etat.dropped = max(etat.dropped, int(m.group(1)))
                continue
            if champs[0] in ("kind",):
                continue
            if len(champs) < 6:
                if premier_passa:
                    etat.records_rejetes += 1
                continue
            try:
                debut = int(champs[1]) + decalage_ns
                fin = int(champs[2]) + decalage_ns
            except ValueError:
                if premier_passa:
                    etat.records_rejetes += 1
                continue
            if fin < debut:
                if premier_passa:
                    etat.records_rejetes += 1
                continue
            if premier_passa:
                etat.records += 1
                etat.debut_trace_ns = debut if etat.debut_trace_ns is None else min(
                    etat.debut_trace_ns, debut)
                etat.fin_trace_ns = fin if etat.fin_trace_ns is None else max(
                    etat.fin_trace_ns, fin)
                continue

            cibles_trouvees = fenetres_chevauchees(debut, fin)
            if not cibles_trouvees:
                etat.hors_fenetre += 1
                continue
            duree = fin - debut
            for fenetre in cibles_trouvees:
                chevauchement = min(fin, fenetre.fin_ns) - max(debut, fenetre.debut_ns)
                chevauchement = max(0, chevauchement)
                if champs[0] == "kernel":
                    nom = champs[3] or "(sans nom)"
                    classe = classer_kernel(nom)
                    cle = (fenetre.groupe, classe, nom)
                    lot = etat.kernels.get(cle)
                    if lot is None:
                        lot = etat.kernels[cle] = [0, 0, 0, []]
                    lot[0] += 1
                    lot[1] += duree
                    lot[2] += chevauchement
                    lot[3].append(duree)
                    fenetre.kernels += 1
                    fenetre.kernels_somme_ns += duree
                    fenetre.kernels_fenetre_ns += chevauchement
                    fenetre.intervalles.append((max(debut, fenetre.debut_ns),
                                                min(fin, fenetre.fin_ns)))
                elif champs[0] == "memcpy":
                    try:
                        octets = int(champs[4])
                        kind = int(champs[5])
                    except ValueError:
                        continue
                    sens, libelle = COPY_KINDS.get(kind, (f"kind-{kind}", "sens inconnu"))
                    prorata = (octets * chevauchement / duree) if duree else float(octets)
                    cle = (fenetre.groupe, sens, libelle)
                    lot = etat.memcpys.get(cle)
                    if lot is None:
                        lot = etat.memcpys[cle] = [0, 0, 0.0, 0, []]
                    lot[0] += 1
                    lot[1] += octets
                    lot[2] += prorata
                    lot[3] += duree
                    lot[4].append(duree)
                    fenetre.memcpy += 1
                    fenetre.memcpy_octets += octets
                    fenetre.memcpy_octets_fenetre += prorata
                    fenetre.memcpy_somme_ns += duree


def lire_phase(dossier: Path, mesures: list[dict], decalage_ns: int) -> EtatPhase:
    morceaux = dossier.name.split("-")
    profil = morceaux[0] if morceaux else "?"
    mtp = morceaux[1] if len(morceaux) > 1 else "?"
    tour = morceaux[2] if len(morceaux) > 2 else ""
    etat = EtatPhase(nom=dossier.name, dossier=dossier, profil=profil, mtp=mtp,
                     etat_expert=TOURS.get(tour, tour or "?"))
    lire_markers(dossier / "markers.jsonl", etat)
    if not etat.fenetres:
        etat.avertissements.append("aucune fenetre de decodage exploitable")
        return etat
    # etat_expert fait foi d'apres les marqueurs (nom de dossier = repli)
    etat.etat_expert = etat.fenetres[0].etat_expert
    apparier_mesures(etat, mesures)
    etat.fenetres = [f for f in etat.fenetres if f.valide]
    if not etat.fenetres:
        etat.avertissements.append("aucune fenetre valide apres appariement des mesures")
        return etat
    parcourir_trace(etat, True, decalage_ns)
    parcourir_trace(etat, False, decalage_ns)
    return etat


# --------------------------------------------------------------------------- horloge
def verifier_horloge(etats: list[EtatPhase]) -> list[str]:
    """Controle que les dates des traces et des marqueurs sont bien dans la meme echelle."""
    avertissements: list[str] = []
    debut_marker = min((f.start_marker_ns for e in etats for f in e.fenetres), default=None)
    fin_marker = max((f.done_marker_ns for e in etats for f in e.fenetres), default=None)
    spans = [(e.debut_trace_ns, e.fin_trace_ns) for e in etats
             if e.debut_trace_ns is not None and e.fin_trace_ns is not None]
    if debut_marker is None or not spans:
        return ["horloge : marqueurs ou trace absents, verification impossible"]
    debut_trace = min(s[0] for s in spans)
    fin_trace = max(s[1] for s in spans)
    if debut_trace < 10**15:
        avertissements.append(
            "horloge : les dates de trace ressemblent a des ticks CUPTI bruts (pas des ns Unix) ; "
            "l'ancrage GetSystemTimePreciseAsFileTime a probablement echoue")
    if fin_trace < debut_marker or debut_trace > fin_marker:
        ecart_h = (debut_trace - debut_marker) / 3.6e12
        avertissements.append(
            f"horloge : trace et marqueurs ne se recouvrent pas (ecart {ecart_h:+.2f} h) ; "
            "verifier l'ancrage CUPTI, le fuseau et --decalage-heures")
        for heures in range(-12, 13):
            if heures == 0:
                continue
            decalage = heures * FUSEAU_NS
            if fin_trace + decalage >= debut_marker and debut_trace + decalage <= fin_marker:
                avertissements.append(
                    f"horloge : un decalage de {heures:+d} h rendrait les deux plages coherentes "
                    f"(relancer avec --decalage-heures {heures:+d} apres verification)")
                break
    else:
        couverture = (min(fin_trace, fin_marker) - max(debut_trace, debut_marker))
        etendue = max(fin_marker - debut_marker, 1)
        avertissements.append(
            f"horloge : plages coherentes, recouvrement {100.0 * couverture / etendue:.1f} % "
            "(dates Unix ns des deux cotes)")
    for etat in etats:
        if etat.dropped:
            avertissements.append(
                f"{etat.nom} : {etat.dropped} record(s) CUPTI perdus (buffers saturees) ; "
                "les totaux de cette phase sont des minima")
    return avertissements


# ------------------------------------------------------------------------- agregations
def union_ns(intervalles: list[tuple[int, int]]) -> int:
    if not intervalles:
        return 0
    intervalles = sorted(intervalles)
    total = 0
    debut, fin = intervalles[0]
    for d, f in intervalles[1:]:
        if d > fin:
            total += fin - debut
            debut, fin = d, f
        elif f > fin:
            fin = f
    return total + fin - debut


def ecrire_kernels(chemin: Path, etats: list[EtatPhase]) -> None:
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["phase", "profil", "mtp", "etat_expert", "prompt", "etat_kv", "n_gen",
                    "kernel", "classe", "occurrences", "duree_somme_ns", "duree_mediane_ns",
                    "duree_somme_fenetre_ns", "part_kernel_pct", "ns_par_token"])
        for etat in etats:
            totaux = defaultdict(int)
            for (groupe, _classe, _nom), (n, somme, _fen, _d) in etat.kernels.items():
                totaux[groupe] += somme
            lignes = []
            for (groupe, classe, nom), (n, somme, fen, durees) in etat.kernels.items():
                profil, mtp, expert, prompt, kv = groupe
                ligne = next((x for x in etat.fenetres if x.groupe == groupe), None)
                n_gen = ligne.n_gen if ligne else 0
                total = totaux[groupe] or 1
                lignes.append([etat.nom, profil, mtp, expert, prompt, kv, n_gen, nom, classe,
                               n, somme, round(statistics.median(durees), 1), fen,
                               round(100.0 * somme / total, 2),
                               round(somme / n_gen, 2) if n_gen else ""])
            lignes.sort(key=lambda l: (l[3], l[4], l[5], l[8], -l[10], l[7]))
            w.writerows(lignes)


def ecrire_classes(chemin: Path, etats: list[EtatPhase]) -> None:
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["phase", "profil", "mtp", "etat_expert", "prompt", "etat_kv", "n_gen",
                    "classe", "kernels_distincts", "occurrences", "duree_somme_ns",
                    "duree_somme_fenetre_ns", "part_kernel_pct", "ns_par_token"])
        for etat in etats:
            par_groupe = defaultdict(lambda: defaultdict(lambda: [0, 0, 0, set()]))
            for (groupe, classe, nom), (n, somme, fen, _d) in etat.kernels.items():
                lot = par_groupe[groupe][classe]
                lot[0] += n
                lot[1] += somme
                lot[2] += fen
                lot[3].add(nom)
            lignes = []
            for groupe, classes in par_groupe.items():
                profil, mtp, expert, prompt, kv = groupe
                fenetre = next((x for x in etat.fenetres if x.groupe == groupe), None)
                n_gen = fenetre.n_gen if fenetre else 0
                total = sum(v[1] for v in classes.values()) or 1
                for classe, (n, somme, fen, noms) in classes.items():
                    lignes.append([etat.nom, profil, mtp, expert, prompt, kv, n_gen, classe,
                                   len(noms), n, somme, fen, round(100.0 * somme / total, 2),
                                   round(somme / n_gen, 2) if n_gen else ""])
            lignes.sort(key=lambda l: (l[3], l[4], l[5], -l[11], l[7]))
            w.writerows(lignes)


def ecrire_memcpy(chemin: Path, etats: list[EtatPhase]) -> None:
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["phase", "profil", "mtp", "etat_expert", "prompt", "etat_kv", "n_gen",
                    "copy_kind", "sens", "libelle", "occurrences", "octets",
                    "octets_prorata_fenetre", "duree_somme_ns", "duree_mediane_ns",
                    "go_s_sur_duree", "octets_par_token", "ns_par_token"])
        for etat in etats:
            lignes = []
            for (groupe, sens, libelle), (n, octets, prorata, somme, durees) in \
                    etat.memcpys.items():
                profil, mtp, expert, prompt, kv = groupe
                fenetre = next((x for x in etat.fenetres if x.groupe == groupe), None)
                n_gen = fenetre.n_gen if fenetre else 0
                kind = next((k for k, (s, _l) in COPY_KINDS.items() if s == sens),
                            sens.split("-")[-1])
                lignes.append([etat.nom, profil, mtp, expert, prompt, kv, n_gen, kind, sens,
                               libelle, n, octets, round(prorata, 1), somme,
                               round(statistics.median(durees), 1),
                               round(octets / somme, 3) if somme else "",
                               round(octets / n_gen, 1) if n_gen else "",
                               round(somme / n_gen, 2) if n_gen else ""])
            lignes.sort(key=lambda l: (l[3], l[4], l[5], l[8], -l[11]))
            w.writerows(lignes)


def ecrire_fenetres(chemin: Path, etats: list[EtatPhase]) -> None:
    with chemin.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["phase", "profil", "mtp", "etat_expert", "prompt", "etat_kv",
                    "debut_fenetre_unix_ns", "fin_fenetre_unix_ns", "fenetre_ms", "decode_ms",
                    "prompt_ms", "n_gen", "n_prompt_ids", "records_kernel",
                    "kernel_somme_ns", "kernel_borne_ns", "occupation_kernel_pct",
                    "recouvrement_kernel", "records_memcpy", "memcpy_octets",
                    "memcpy_somme_ns", "memcpy_go_s", "dropped_records_phase",
                    "ecart_debut_ms", "ecart_fin_ms", "chemin_kv", "avertissements"])
        for etat in etats:
            for fenetre in sorted(etat.fenetres, key=lambda x: x.debut_ns):
                occupation = union_ns(fenetre.intervalles)
                duree = max(fenetre.fin_ns - fenetre.debut_ns, 1)
                avert = list(fenetre.avertissements)
                if occupation > duree:
                    avert.append("chevauchement de fenetres")
                if etat.dropped:
                    avert.append(f"{etat.dropped} records CUPTI perdus")
                if fenetre.chemin_kv == "map":
                    avert.append("poids mapped : le trafic PCIe des chargements mapped n'apparait "
                                 "pas en memcpy")
                w.writerow([
                    etat.nom, fenetre.profil, fenetre.mtp, fenetre.etat_expert, fenetre.prompt,
                    fenetre.etat_kv, fenetre.debut_ns, fenetre.fin_ns,
                    round(duree / 1e6, 3), fenetre.decode_ms, fenetre.prompt_ms,
                    fenetre.n_gen, fenetre.n_prompt_ids, fenetre.kernels,
                    fenetre.kernels_somme_ns, fenetre.kernels_fenetre_ns,
                    round(100.0 * occupation / duree, 2),
                    round(fenetre.kernels_fenetre_ns / occupation, 3) if occupation else "",
                    fenetre.memcpy, fenetre.memcpy_octets, fenetre.memcpy_somme_ns,
                    round(fenetre.memcpy_octets / duree, 3) if duree else "",
                    etat.dropped,
                    round((fenetre.debut_ns - (fenetre.start_marker_ns
                                               + int(fenetre.prompt_ms * 1e6))) / 1e6, 2),
                    round((fenetre.done_marker_ns - (fenetre.date_epoch or 0) * 1e9) / 1e6, 2)
                    if fenetre.date_epoch else "",
                    fenetre.chemin_kv or "", " | ".join(avert)])
                fenetre.avertissements = avert


def ecrire_lecture(chemin: Path, etats: list[EtatPhase], avertissements: list[str],
                   dossier_trace: Path, mesures: Path, sorties: list[Path],
                   decalage_heures: float) -> None:
    lignes = [
        "Analyse de trace CUPTI - NemoChonk / maya-nemochonk",
        "=" * 72,
        f"Trace        : {dossier_trace}",
        f"Mesures      : {mesures}",
        f"Decalage     : {decalage_heures:+g} h applique aux dates de trace",
        "",
        "Methode",
        "-------",
        "Fenetre decode = marqueur done - decode_ms (DONE du protocole). Un record CUPTI est",
        "rattache des qu'il chevauche la fenetre ; duree brute conservee, part bornee calculee.",
        "Les durees de kernels viennent de CUPTI (materiel), pas de la file d'attente serveur.",
        "",
        "Avertissements methodologiques",
        "------------------------------",
        "- Les chargements mapped (poids en memoire hote mappee, `path=map`) passent par des",
        "  kernels et des defauts de page : ils ne produisent pas de lignes memcpy. Le volume",
        "  memcpy des CSV ne mesure donc PAS le trafic PCIe total des poids mapped.",
        "- La somme des durees de kernels n'est pas le temps mural : plusieurs streams se",
        "  chevauchent. `recouvrement_kernel` = somme bornee / union ; > 1 = parallelisme reel.",
        "- `go_s_sur_duree` d'un memcpy est calcule sur la duree CUPTI du transfert, pas sur la",
        "  fenetre complete ; `octets_prorata_fenetre` borne le volume a la fenetre.",
        "- Une phase avec `dropped_records > 0` sous-estime les totaux : ce sont des minima.",
        "",
        "Phases",
        "------",
    ]
    for etat in etats:
        lignes.append(f"- {etat.nom} : {len(etat.fenetres)} fenetre(s), "
                      f"{etat.records} records lus, {etat.hors_fenetre} hors fenetre, "
                      f"{etat.records_rejetes} rejetes, {etat.dropped} perdus")
    lignes += ["", "Regles de classement par defaut (nom exact du kernel, minuscules)", "-" * 72]
    for motif, classe in REGLES_DEFAUT:
        lignes.append(f"- {classe:24s} {motif.pattern}")
    lignes.append("- les experts sont sous-divises en routed-down / routed-gate / routed-up "
                  "selon down|w2|fc2, gate|w1|fc1, up|w3|fc3")
    lignes.append("- tout nom non reconnu : non-classe (le nom exact reste dans le CSV)")
    lignes += ["", "Avertissements", "--------------"]
    lignes += [f"- {a}" for a in avertissements] or ["- aucun"]
    for etat in etats:
        lignes += [f"- {etat.nom} : {a}" for a in etat.avertissements]
    lignes += ["", "Fichiers ecrits", "---------------"]
    lignes += [f"- {p}" for p in sorties]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------- main
def charger_mesures(chemin: Path) -> list[dict]:
    lignes = []
    with chemin.open("r", encoding="utf-8", errors="replace") as f:
        for numero, ligne in enumerate(f, 1):
            ligne = ligne.strip()
            if not ligne:
                continue
            try:
                lignes.append(json.loads(ligne))
            except json.JSONDecodeError:
                print(f"mesures ligne {numero} illisible, ignoree", file=sys.stderr)
    return lignes


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Agrege une trace CUPTI NemoChonk par fenetre de decodage (CSV).")
    ap.add_argument("trace", type=Path, help="dossier trace-<stamp> de campagne.py")
    ap.add_argument("--mesures", type=Path, required=True, help="mesures-<stamp>.jsonl")
    ap.add_argument("--out", type=Path, default=None,
                    help="dossier de sortie (defaut : parent du dossier de trace)")
    ap.add_argument("--decalage-heures", type=float, default=0.0,
                    help="decalage applique aux dates de trace (diagnostic de fuseau)")
    ap.add_argument("--regles", type=Path, default=None,
                    help="JSON [{\"motif\": \"regex\", \"classe\": \"...\"}] prioritaires")
    args = ap.parse_args()

    if not args.trace.is_dir():
        print(f"dossier de trace introuvable : {args.trace}", file=sys.stderr)
        return 2
    if not args.mesures.is_file():
        print(f"mesures introuvables : {args.mesures}", file=sys.stderr)
        return 2
    sortie = (args.out or args.trace.parent).resolve()
    if sortie == args.trace.resolve() or args.trace.resolve() in sortie.parents:
        print("refus : les sorties ne doivent pas etre ecrites dans le dossier de trace",
              file=sys.stderr)
        return 2
    sortie.mkdir(parents=True, exist_ok=True)

    if args.regles:
        try:
            REGLES_ACTIVES = [(re.compile(str(r["motif"]), re.IGNORECASE), str(r["classe"]))
                              for r in json.loads(args.regles.read_text(encoding="utf-8"))]
            globals()["REGLES_ACTIVES"] = REGLES_ACTIVES
        except (OSError, ValueError, KeyError, re.error) as e:
            print(f"regles illisibles : {e}", file=sys.stderr)
            return 2

    dossiers = sorted(p for p in args.trace.iterdir() if p.is_dir())
    if not dossiers:
        print(f"aucune phase dans {args.trace}", file=sys.stderr)
        return 2
    mesures = charger_mesures(args.mesures)
    decalage_ns = int(round(args.decalage_heures * FUSEAU_NS))
    etats = [lire_phase(d, mesures, decalage_ns) for d in dossiers]
    orphelines = [e for e in etats if not e.fenetres]
    etats = [e for e in etats if e.fenetres]
    if not etats:
        for e in orphelines:
            for a in e.avertissements:
                print(f"{e.nom} : {a}", file=sys.stderr)
        print("aucune fenetre de decodage exploitable dans la trace", file=sys.stderr)
        return 3

    avertissements = verifier_horloge(etats)
    for e in orphelines:
        avertissements.append(f"{e.nom} : phase ignoree (" +
                              "; ".join(e.avertissements or ["trace vide"]) + ")")
    incoherence = any("ne se recouvrent pas" in a or "ticks CUPTI" in a for a in avertissements)
    stamp = args.trace.name[len("trace-"):] if args.trace.name.startswith("trace-") else \
        args.trace.name
    chemins = {
        "kernels": sortie / f"analyse-{stamp}-kernels.csv",
        "classes": sortie / f"analyse-{stamp}-classes.csv",
        "memcpy": sortie / f"analyse-{stamp}-memcpy.csv",
        "fenetres": sortie / f"analyse-{stamp}-fenetres.csv",
        "lecture": sortie / f"analyse-{stamp}-lecture.txt",
    }
    if incoherence:
        # Aucun CSV : les fenetres et les records ne sont pas comparables, les totaux seraient faux.
        # Seule la note de lecture est ecrite pour garder la trace du diagnostic.
        ecrire_lecture(chemins["lecture"], etats, avertissements, args.trace.resolve(),
                       args.mesures.resolve(), [chemins["lecture"]], args.decalage_heures)
        for a in avertissements:
            print("  ! " + a)
        print(f"aucun CSV ecrit (horloge incoherente) ; diagnostic dans {chemins['lecture']}",
              file=sys.stderr)
        return 3
    ecrire_kernels(chemins["kernels"], etats)
    ecrire_classes(chemins["classes"], etats)
    ecrire_memcpy(chemins["memcpy"], etats)
    ecrire_fenetres(chemins["fenetres"], etats)
    ecrire_lecture(chemins["lecture"], etats, avertissements, args.trace.resolve(),
                   args.mesures.resolve(), list(chemins.values()), args.decalage_heures)
    total_fenetres = sum(len(e.fenetres) for e in etats)
    total_records = sum(e.records for e in etats)
    print(f"{len(etats)} phase(s), {total_fenetres} fenetre(s), {total_records} records CUPTI")
    for etat in etats:
        occ = [union_ns(f.intervalles) / max(f.fin_ns - f.debut_ns, 1) for f in etat.fenetres]
        print(f"  {etat.nom}: {len(etat.fenetres)} fenetres, occupation kernel mediane "
              f"{100 * statistics.median(occ):.1f} %, {etat.dropped} records perdus")
    for a in avertissements:
        print("  ! " + a)
    print(f"CSV ecrits dans {sortie}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
