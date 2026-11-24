"""Intervalles d'une tâche : dates saisies, durée ouvrée, fins (GAN-C02).

Une tâche se décrit par un début et une durée en jours ouvrés. Le moteur calcule
sur un intervalle `[début, fin exclusive)` et affiche le dernier jour travaillé,
inclusif. Une tâche d'un jour qui commence le vendredi 27 novembre finit donc,
au calcul, le lundi 30 novembre, et s'affiche le vendredi 27.

Deux règles viennent des mesures A05 et sont volontairement conservatrices :

* un jalon de durée nulle garde sa date, même si elle n'est pas travaillée ;
* un jalon de durée non nulle n'a jamais été mesuré : il est traité comme un
  jalon de durée zéro et l'écart est signalé, jamais deviné.

Une tâche sans date reste sans date : elle reste visible, mais aucun intervalle
n'est inventé.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calendar import CalendrierTravail, compter, decaler, jour_civil, prochain
from .domain import ContratInvalide, Tache

MAX_DUREE = 10_000
CHAMPS = frozenset({"debut_saisi", "debut", "fin_exclusive", "fin_affichee", "duree", "jalon", "normalise"})


@dataclass(frozen=True)
class Intervalle:
    debut_saisi: date
    debut: date
    fin_exclusive: date
    fin_affichee: date
    duree: int
    jalon: bool
    normalise: bool

    def vers_dict(self) -> dict:
        """Sérialisation explicite : dates civiles ISO, jamais d'instant."""
        return {"debut_saisi": self.debut_saisi.isoformat(), "debut": self.debut.isoformat(),
                "fin_exclusive": self.fin_exclusive.isoformat(),
                "fin_affichee": self.fin_affichee.isoformat(), "duree": self.duree,
                "jalon": self.jalon, "normalise": self.normalise}

    @classmethod
    def depuis_dict(cls, document: dict) -> "Intervalle":
        if not isinstance(document, dict) or set(document) != CHAMPS:
            raise ContratInvalide("intervalle : champs inattendus")
        duree = document["duree"]
        if type(duree) is not int or not 0 <= duree <= MAX_DUREE:
            raise ContratInvalide("intervalle/duree : entier de jours ouvrés attendu")
        for champ in ("jalon", "normalise"):
            if type(document[champ]) is not bool:
                raise ContratInvalide(f"intervalle/{champ} : booléen attendu")
        valeurs = {champ: jour_civil(document[champ], f"intervalle/{champ}")
                   for champ in ("debut_saisi", "debut", "fin_exclusive", "fin_affichee")}
        if valeurs["fin_exclusive"] < valeurs["debut"] or valeurs["fin_affichee"] < valeurs["debut"]:
            raise ContratInvalide("intervalle : fin avant le début")
        return cls(**valeurs, duree=duree, jalon=document["jalon"], normalise=document["normalise"])


def _duree(duree) -> int:
    if type(duree) is not int:
        raise ContratInvalide("intervalle/duree : entier de jours ouvrés attendu")
    if not 0 <= duree <= MAX_DUREE:
        raise ContratInvalide(f"intervalle/duree : borne de 0 à {MAX_DUREE} jours ouvrés")
    return duree


def intervalle(debut, duree, calendrier: CalendrierTravail, *, jalon: bool = False) -> Intervalle:
    """Construit l'intervalle d'une tâche datée ; un début non ouvré est décalé."""
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("intervalle : calendrier de travail attendu")
    saisi = jour_civil(debut, "intervalle/debut")
    duree = _duree(duree)
    if jalon:
        # Un jalon garde sa date : ni décalage, ni durée, même non ouvré.
        return Intervalle(saisi, saisi, saisi, saisi, 0, True, False)
    if duree == 0:
        return Intervalle(saisi, saisi, saisi, saisi, 0, False, False)
    effectif = saisi if calendrier.travaille(saisi) else prochain(calendrier, saisi)
    dernier = decaler(calendrier, effectif, duree - 1)
    return Intervalle(saisi, effectif, prochain(calendrier, dernier), dernier, duree, False, effectif != saisi)


def fin_affichee(debut, duree, calendrier: CalendrierTravail, *, jalon: bool = False) -> date:
    """Dernier jour travaillé, inclusif ; la date saisie pour un jalon ou zéro jour."""
    return intervalle(debut, duree, calendrier, jalon=jalon).fin_affichee


def fin_exclue(debut, duree, calendrier: CalendrierTravail, *, jalon: bool = False) -> date:
    """Premier jour non travaillé après la durée, forme interne du moteur."""
    return intervalle(debut, duree, calendrier, jalon=jalon).fin_exclusive


def duree(debut, fin_exclusive, calendrier: CalendrierTravail) -> int:
    """Durée ouvrée déduite de deux dates ; refuse une fin antérieure au début."""
    premier = jour_civil(debut, "intervalle/debut")
    dernier = jour_civil(fin_exclusive, "intervalle/fin_exclusive")
    if dernier < premier:
        raise ContratInvalide("intervalle : fin exclusive avant le début")
    return compter(calendrier, premier, dernier)


def normaliser(tache: Tache, calendrier: CalendrierTravail) -> Intervalle | None:
    """Intervalle d'une tâche du contrat, ou None si elle n'a pas de date."""
    if not isinstance(tache, Tache):
        raise ContratInvalide("intervalle : objet Tache attendu")
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("intervalle : calendrier de travail attendu")
    if tache.debut is None:
        return None
    if tache.type not in {"tache", "groupe", "jalon"}:
        raise ContratInvalide(f"taches/{tache.cle}/type : type de tâche inconnu")
    return intervalle(tache.debut, tache.duree, calendrier, jalon=tache.type == "jalon")


def sans_date(tache: Tache) -> bool:
    if not isinstance(tache, Tache):
        raise ContratInvalide("intervalle : objet Tache attendu")
    return tache.debut is None


def diagnostics(tache: Tache) -> list[str]:
    """Écarts de normalisation, lisibles tels quels dans un écran ou un journal."""
    if not isinstance(tache, Tache):
        raise ContratInvalide("intervalle : objet Tache attendu")
    if tache.debut is None:
        return []
    ecarts = []
    if tache.type == "jalon" and tache.duree:
        ecarts.append(f"jalon de durée {tache.duree} : traité comme durée zéro")
    return ecarts


def planifier(taches, calendrier: CalendrierTravail) -> dict:
    """Intervalles par clé, dans l'ordre reçu ; les tâches sans date restent absentes."""
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("intervalle : calendrier de travail attendu")
    resultat = {}
    for tache in taches:
        valeur = normaliser(tache, calendrier)
        if valeur is not None:
            resultat[tache.cle] = valeur
    return resultat
