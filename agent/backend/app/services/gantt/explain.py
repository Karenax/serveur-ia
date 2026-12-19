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


def _index_liens(plan: Plan) -> dict[str, list]:
    """Liens rangés par successeur : un parcours, pas un balayage par tâche."""
    index: dict[str, list] = {}
    for lien in plan.instantane.liens:
        index.setdefault(lien.successeur, []).append(lien)
    return index


def _liens(plan: Plan, tache: str, index: dict[str, list] | None = None):
    if index is not None:
        return index.get(tache, ())
    return [lien for lien in plan.instantane.liens if lien.successeur == tache]


def _bornes(plan: Plan, tache: str, intervalle, *, index=None, calendrier=None) -> list:
    calendrier = calendrier or CalendrierTravail.depuis_contrat(plan.instantane.calendrier)
    sortie = []
    for lien in _liens(plan, tache, index):
        predecesseur = plan.intervalles.get(lien.predecesseur)
        if predecesseur is None:
            continue
        sortie.append(borne(lien, predecesseur, intervalle.duree, calendrier))
    return sortie


def _causes_du_debut(plan: Plan, tache, intervalle, *, index=None, calendrier=None) -> list[Explication]:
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
    for valeur in _bornes(plan, cle, intervalle, index=index, calendrier=calendrier):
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


def reperes_jalons(plan: Plan) -> dict:
    """Causes de début des jalons seulement, rangées par clé de jalon.

    Le parcours est linéaire : les liens sont indexés une fois par successeur et
    le calendrier n'est construit qu'une fois, quel que soit le nombre de jalons.
    Un jalon sans date n'a pas de cause de début et reste absent du résultat.
    """
    if not isinstance(plan, Plan):
        raise ContratInvalide("explications : objet Plan attendu")
    index = _index_liens(plan)
    calendrier = CalendrierTravail.depuis_contrat(plan.instantane.calendrier)
    sortie: dict[str, list[dict]] = {}
    par_cle = {tache.cle: tache for tache in plan.instantane.taches}
    a_visiter = [cle for cle, tache in par_cle.items() if tache.type == "jalon"]
    visites = set()
    liens = {}
    while a_visiter:
        cle = a_visiter.pop()
        if cle in visites:
            continue
        visites.add(cle)
        tache = par_cle[cle]
        intervalle = plan.intervalles.get(tache.cle)
        if intervalle is None:
            continue
        causes = _causes_du_debut(plan, tache, intervalle,
                                  index=index, calendrier=calendrier)
        parents = sorted({cause.reference.rsplit("->", 1)[0] for cause in causes
                          if cause.cause == "PREDECESSEUR" and cause.reference})
        if parents:
            liens[cle] = parents
            a_visiter.extend(parents)
        if tache.type != "jalon":
            continue
        sortie[tache.cle] = [
            {"cause": cause.cause, "reference": cause.reference, "message": cause.message}
            for cause in sorted(causes, key=lambda valeur: (valeur.cause, valeur.reference or ""))
        ]
    return {"causes_jalons": sortie, "predecesseurs_determinants": liens}


def causes_jalons(plan: Plan) -> dict[str, list[dict]]:
    return reperes_jalons(plan)["causes_jalons"]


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
