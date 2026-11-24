"""Explications de calcul : causes d'une date et conséquences d'un écart (GAN-C11).

Chaque date du plan a une cause vérifiable, et cette cause a un code stable que
l'interface et l'IA peuvent citer sans relire le moteur :

* `CONTRAINTE` : le début vient du code 1 du contrat, seul code qui impose ;
* `PREDECESSEUR` : un lien fort place le début à sa borne exacte ;
* `CALENDRIER` : la date a été ramenée au prochain jour ouvré ;
* `SAISIE` : le début est celui porté par le plan ;
* `GROUPE` : le groupe hérite de l'enveloppe de ses enfants ;
* `SANS_DATE` : aucun lien, aucune saisie, aucune contrainte ne place la tâche ;
* `DUREE` : la fin découle de la durée ouvrée ;
* `CRITIQUE` et `MARGE` : la tâche est critique ou dispose d'une marge ;
* `STABLE` : la comparaison n'a vu aucun changement sur un champ.

`comparer` rend les mêmes codes pour un écart entre deux plans : la tâche qui a
bougé porte la cause de sa nouvelle date, avec la référence du prédécesseur, de
la contrainte ou du calendrier. Les explications sont triées, sans doublon, et
`vers_alerte` les rend au format `Alerte` du contrat.
"""
from __future__ import annotations

from dataclasses import dataclass

from .calendar import CalendrierTravail
from .critical_path import Analyse
from .dependencies import borne
from .domain import TYPES_LIEN, Alerte, ContratInvalide
from .scheduler import Plan

ORDRES_CHAMPS = ("debut", "fin", "criticite")


@dataclass(frozen=True)
class Explication:
    tache: str
    champ: str
    cause: str
    reference: str | None
    avant: str | None
    apres: str | None
    message: str

    def vers_dict(self) -> dict:
        return {"tache": self.tache, "champ": self.champ, "cause": self.cause,
                "reference": self.reference, "avant": self.avant, "apres": self.apres,
                "message": self.message}

    def vers_alerte(self) -> Alerte:
        return Alerte(self.cause, "avertissement", f"{self.tache}/{self.champ}", self.message)


def _jours(valeur: int) -> str:
    return f"{valeur} jour ouvré" if valeur == 1 else f"{valeur} jours ouvrés"


def _cle(explication: Explication) -> tuple:
    return (explication.tache, ORDRES_CHAMPS.index(explication.champ),
            explication.cause, explication.reference or "")


def _liens(plan: Plan, tache: str):
    return [lien for lien in plan.instantane.liens if lien.successeur == tache]


def _bornes(plan: Plan, tache: str, intervalle) -> list:
    calendrier = CalendrierTravail.depuis_contrat(plan.instantane.calendrier)
    sortie = []
    for lien in _liens(plan, tache):
        predecesseur = plan.intervalles.get(lien.predecesseur)
        if predecesseur is None:
            continue
        sortie.append(borne(lien, predecesseur, intervalle.duree, calendrier))
    return sortie


def _causes_du_debut(plan: Plan, tache, intervalle) -> list[Explication]:
    cle = tache.cle
    if tache.type == "groupe":
        return [Explication(cle, "debut", "GROUPE", None,
                            None, intervalle.debut.isoformat(),
                            "Début hérité de l'enveloppe des enfants")]
    sortie = []
    if tache.contrainte is not None and tache.contrainte.code == 1:
        if tache.contrainte.date == intervalle.debut.isoformat():
            sortie.append(Explication(cle, "debut", "CONTRAINTE", tache.contrainte.date,
                                      None, intervalle.debut.isoformat(),
                                      "Début imposé par la contrainte code 1"))
    for valeur in _bornes(plan, cle, intervalle):
        if not valeur.contraignante or valeur.date != intervalle.debut:
            continue
        code = "PREDECESSEUR"
        libelle = TYPES_LIEN.get(valeur.lien.type, str(valeur.lien.type))
        sortie.append(Explication(
            cle, "debut", code, f"{valeur.lien.predecesseur}->{cle}",
            None, intervalle.debut.isoformat(),
            f"Début placé par le lien {libelle} depuis {valeur.lien.predecesseur} "
            f"({valeur.lien.decalage:+d} j ouvrés)"))
    if intervalle.normalise:
        sortie.append(Explication(cle, "debut", "CALENDRIER", None, None,
                                  intervalle.debut.isoformat(),
                                  "Début ramené au prochain jour ouvré du calendrier"))
    if sortie:
        return sortie
    if intervalle.debut_saisi == intervalle.debut:
        return [Explication(cle, "debut", "SAISIE", None, None,
                            intervalle.debut.isoformat(), "Début saisi dans le plan")]
    if intervalle.debut_saisi is not None:
        return [Explication(cle, "debut", "CALENDRIER", intervalle.debut_saisi.isoformat(),
                            None, intervalle.debut.isoformat(),
                            "Début saisi déplacé par le calendrier")]
    return [Explication(cle, "debut", "SANS_DATE", None, None, intervalle.debut.isoformat(),
                        "Début produit par le calcul, sans cause identifiable")]


def _causes_du_plan(plan: Plan, tache, analyse: Analyse | None) -> list[Explication]:
    cle = tache.cle
    intervalle = plan.intervalles.get(cle)
    if intervalle is None:
        return [Explication(cle, "debut", "SANS_DATE", None, None, None,
                            "Tâche sans date : aucun lien fort, aucune saisie, aucune contrainte")]
    sortie = _causes_du_debut(plan, tache, intervalle)
    sortie.append(Explication(cle, "fin", "DUREE", str(intervalle.duree),
                              None, intervalle.fin_exclusive.isoformat(),
                              f"Fin exclusive calculée sur {_jours(intervalle.duree)}"))
    if analyse is not None:
        marge = analyse.marges.get(cle)
        if marge is not None:
            if marge.critique:
                sortie.append(Explication(cle, "criticite", "CRITIQUE", None, None, None,
                                          "Tâche critique : aucune marge totale"))
            else:
                sortie.append(Explication(cle, "criticite", "MARGE", None, None,
                                          str(marge.marge_totale),
                                          f"Marge totale de {_jours(marge.marge_totale)}"))
    return sortie


def expliquer(plan: Plan, tache: str, *, analyse: Analyse | None = None) -> tuple[Explication, ...]:
    """Causes datées d'une tâche : début, fin et criticité."""
    if not isinstance(plan, Plan):
        raise ContratInvalide("explications : objet Plan attendu")
    if not isinstance(tache, str) or not tache:
        raise ContratInvalide("explications : clé de tâche attendue")
    if analyse is not None and not isinstance(analyse, Analyse):
        raise ContratInvalide("explications : objet Analyse attendu")
    taches = {valeur.cle: valeur for valeur in plan.instantane.taches}
    if tache not in taches:
        raise ContratInvalide(f"explications : tâche {tache} inconnue")
    return tuple(sorted(_causes_du_plan(plan, taches[tache], analyse), key=_cle))


def comparer(avant: Plan, apres: Plan, *, complet: bool = False) -> tuple[Explication, ...]:
    """Écarts de dates entre deux plans, avec la cause de la nouvelle date."""
    for valeur, motif in ((avant, "explications : plan de départ attendu"),
                          (apres, "explications : plan d'arrivée attendu")):
        if not isinstance(valeur, Plan):
            raise ContratInvalide(motif)
    taches = {valeur.cle: valeur for valeur in apres.instantane.taches}
    cles = sorted(set(avant.intervalles) | set(apres.intervalles))
    sortie = []
    for cle in cles:
        avant_intervalle = avant.intervalles.get(cle)
        apres_intervalle = apres.intervalles.get(cle)
        tache = taches.get(cle)
        if apres_intervalle is None:
            sortie.append(Explication(cle, "debut", "SANS_DATE", None,
                                      avant_intervalle.debut.isoformat(), None,
                                      "Tâche sortie du planning : elle n'a plus de date"))
            continue
        causes = _causes_du_debut(apres, tache, apres_intervalle) if tache else []
        principale = causes[0] if causes else None
        code = principale.cause if principale else "SANS_DATE"
        reference = principale.reference if principale else None
        if avant_intervalle is None:
            sortie.append(Explication(cle, "debut", code, reference, None,
                                      apres_intervalle.debut.isoformat(),
                                      "Tâche nouvellement datée par le calcul"))
            continue
        if avant_intervalle.debut != apres_intervalle.debut:
            sortie.append(Explication(cle, "debut", code, reference,
                                      avant_intervalle.debut.isoformat(),
                                      apres_intervalle.debut.isoformat(),
                                      "Début déplacé par sa cause de calcul"))
        if avant_intervalle.fin_exclusive != apres_intervalle.fin_exclusive:
            if avant_intervalle.debut == apres_intervalle.debut:
                sortie.append(Explication(cle, "fin", "DUREE", str(apres_intervalle.duree),
                                          avant_intervalle.fin_exclusive.isoformat(),
                                          apres_intervalle.fin_exclusive.isoformat(),
                                          "Fin déplacée par la durée ouvrée"))
            else:
                sortie.append(Explication(cle, "fin", code, reference,
                                          avant_intervalle.fin_exclusive.isoformat(),
                                          apres_intervalle.fin_exclusive.isoformat(),
                                          "Fin déplacée avec la date de début"))
        if complet and (avant_intervalle.debut == apres_intervalle.debut
                        and avant_intervalle.fin_exclusive == apres_intervalle.fin_exclusive):
            sortie.append(Explication(cle, "debut", "STABLE", None,
                                      avant_intervalle.debut.isoformat(),
                                      apres_intervalle.debut.isoformat(),
                                      "Aucun changement de date"))
    return tuple(sorted(set(sortie), key=_cle))
