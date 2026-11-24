"""Chemin critique et marges (GAN-C08).

Aucune mesure A05 ne fixe le calcul des marges : la règle ci-dessous est une
spécification Kiara, écrite pour être opposable. Elle prolonge les règles de
liens mesurées :

* la fin de projet est la plus tardive des fins exclusives calculées ;
* une tâche terminale peut glisser jusqu'à cette fin ;
* un lien `fort` transmet une borne tardive selon son type, un lien `souple`
  ne transmet rien ;
* la marge totale est le nombre de jours ouvrés entre la fin précoce et la fin
  tardive ;
* la marge libre ne regarde que les successeurs fin-début forts.

Les groupes ne sont pas des tâches de travail : ils sont exclus de l'analyse, et
un lien dont une extrémité est un groupe ou une tâche non datée est signalé
plutôt que deviné. Les chemins ex æquo sont conservés : toutes les tâches de
marge nulle sont critiques.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calendar import CalendrierTravail, compter, decaler
from .domain import ContratInvalide, Lien
from .scheduler import Plan

TYPES_LIENS = {1: "début-début", 2: "fin-début", 3: "fin-fin", 4: "début-fin"}


@dataclass(frozen=True)
class _Tardif:
    debut_tardif: date
    fin_tardive: date


@dataclass(frozen=True)
class Marge:
    cle: str
    debut: str
    fin_exclusive: str
    debut_tardif: str
    fin_tardive: str
    marge_totale: int
    marge_libre: int
    critique: bool

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "debut": self.debut, "fin_exclusive": self.fin_exclusive,
                "debut_tardif": self.debut_tardif, "fin_tardive": self.fin_tardive,
                "marge_totale": self.marge_totale, "marge_libre": self.marge_libre,
                "critique": self.critique}


@dataclass(frozen=True)
class Analyse:
    fin_projet: str | None
    debut_projet: str | None
    marges: dict
    critiques: tuple[str, ...]
    exclusions: tuple[str, ...]
    avertissements: tuple[str, ...]
    divergences: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"fin_projet": self.fin_projet, "debut_projet": self.debut_projet,
                "marges": [valeur.vers_dict() for valeur in self.marges.values()],
                "critiques": list(self.critiques), "exclusions": list(self.exclusions),
                "avertissements": list(self.avertissements),
                "divergences": list(self.divergences)}


def _lien_fort(lien: Lien) -> bool:
    return lien.fermete == "forte" and lien.type in TYPES_LIENS


def analyser(plan: Plan) -> Analyse:
    """Marges, chaîne critique et exclusions d'un plan ordonnancé."""
    if not isinstance(plan, Plan):
        raise ContratInvalide("analyse : objet Plan attendu")
    calendrier = CalendrierTravail.depuis_contrat(plan.instantane.calendrier)
    taches = {tache.cle: tache for tache in plan.instantane.taches}
    groupes = set(plan.groupes)
    dates = {cle: valeur for cle, valeur in plan.intervalles.items() if cle not in groupes}
    exclusions, avertissements = [], []
    for cle, tache in taches.items():
        if tache.type == "groupe":
            exclusions.append(cle)
        elif cle not in dates:
            exclusions.append(cle)
            avertissements.append(f"{cle} : tâche sans date, exclue de l'analyse")
    if not dates:
        return Analyse(None, None, {}, (), tuple(sorted(exclusions)), tuple(avertissements),
                       ("Aucune tâche datée : aucune marge calculable",))
    fin_projet = max(valeur.fin_exclusive for valeur in dates.values())
    debut_projet = min(valeur.debut for valeur in dates.values())
    sortants = {cle: [] for cle in dates}
    for lien in plan.instantane.liens:
        if lien.successeur not in dates or lien.predecesseur not in dates:
            if _lien_fort(lien):
                avertissements.append(
                    f"Lien {lien.predecesseur} → {lien.successeur} ignoré : extrémité sans date ou groupe")
            continue
        if not _lien_fort(lien):
            avertissements.append(f"Lien {lien.predecesseur} → {lien.successeur} souple : sans effet sur les marges")
            continue
        sortants[lien.predecesseur].append(lien)
    ordre = [cle for cle in plan.ordre if cle in dates]
    tardifs = {}
    for cle in reversed(ordre):
        tache = taches[cle]
        duree = dates[cle].duree
        candidats = []
        for lien in sortants[cle]:
            successeur = tardifs[lien.successeur]
            if lien.type in {1, 2}:
                base = successeur.debut_tardif
            else:
                base = successeur.fin_tardive
            if lien.type == 2:
                candidats.append(decaler(calendrier, base, -lien.decalage - duree))
            elif lien.type == 3:
                candidats.append(decaler(calendrier, base, -lien.decalage - duree))
            else:
                candidats.append(decaler(calendrier, base, -lien.decalage))
        debut_tardif = min(candidats) if candidats else decaler(calendrier, fin_projet, -duree)
        fin_tardive = decaler(calendrier, debut_tardif, duree) if duree else debut_tardif
        tardifs[cle] = _Tardif(debut_tardif, fin_tardive)
    marges = {}
    for cle in sorted(dates, key=lambda valeur: plan.ordre.index(valeur) if valeur in plan.ordre else 0):
        valeur = dates[cle]
        tardif = tardifs[cle]
        totale = compter(calendrier, valeur.fin_exclusive, tardif.fin_tardive)
        libres = []
        for lien in sortants[cle]:
            if lien.type == 2:
                libres.append(compter(calendrier, valeur.fin_exclusive,
                                      dates[lien.successeur].debut) - lien.decalage)
        libre = min(libres) if libres else totale
        marges[cle] = Marge(cle, valeur.debut.isoformat(), valeur.fin_exclusive.isoformat(),
                            tardif.debut_tardif.isoformat(), tardif.fin_tardive.isoformat(),
                            totale, max(0, libre), totale == 0)
    critiques = tuple(cle for cle, marge in marges.items() if marge.critique)
    divergences = (
        "Marge libre limitée aux successeurs fin-début forts : les autres types n'ont pas de marge libre mesurée.",
        "Les liens souples et les liens de groupe ne transmettent aucune borne tardive.",
        "La criticité est une notion Kiara : la référence n'a jamais publié de marge.",
    )
    return Analyse(fin_projet.isoformat(), debut_projet.isoformat(), marges, critiques,
                   tuple(sorted(exclusions)), tuple(avertissements), divergences)
