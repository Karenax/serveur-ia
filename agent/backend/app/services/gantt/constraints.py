"""Contraintes de date, priorités et engagements (GAN-C05).

La mesure A05 est nette : seul le code 1 déplace un début, dans les deux sens, et
il l'emporte même sur un lien fort (cas m25). Les codes 0, 2 et 3 n'ont eu aucun
effet observable ; ils sont donc conservés et signalés, jamais appliqués.

Trois natures de date restent distinctes :

* la **borne des liens**, un plancher calculé par C04 ;
* la **contrainte dure**, une date imposée par le fichier (code 1) ;
* la **date figée** et l'**engagement Kiara**, qui viennent du métier et ne se
  déduisent pas d'un calcul.

Une contradiction n'empêche pas de proposer une date : elle dit quelle règle a
gagné, avec la tâche, la date et la règle en cause. La priorité, elle, ne déplace
jamais une date : aucune mesure ne lui donne cet effet, elle reste un critère
d'affichage et d'arbitrage.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calendar import jour_civil
from .domain import ContratInvalide, Tache
from .dependencies import contrainte as contrainte_bornes

CODES = {0: "début au plus tôt (souple)", 1: "date imposée (dure)", 2: "fin au plus tard", 3: "début au plus tard"}
REGLES = {"contrainte-dure": "Date imposée par le fichier",
          "liens": "Borne la plus tardive des liens forts",
          "date-figee": "Date figée par le métier",
          "sans-date": "Aucune date calculable"}
PRIORITES = {"urgente", "haute", "normale", "basse"}


@dataclass(frozen=True)
class Contradiction:
    code: str
    tache: str
    date: str | None
    regle: str
    message: str

    def vers_dict(self) -> dict:
        return {"code": self.code, "tache": self.tache, "date": self.date,
                "regle": self.regle, "message": self.message}


@dataclass(frozen=True)
class Decision:
    tache: str
    debut: date | None
    regle: str
    plancher: date | None
    imposee: date | None
    figee: date | None
    priorite: str
    contradictions: tuple[Contradiction, ...] = ()

    def vers_dict(self) -> dict:
        return {"tache": self.tache, "debut": self.debut.isoformat() if self.debut else None,
                "regle": self.regle, "plancher": self.plancher.isoformat() if self.plancher else None,
                "imposee": self.imposee.isoformat() if self.imposee else None,
                "figee": self.figee.isoformat() if self.figee else None,
                "priorite": self.priorite,
                "contradictions": [item.vers_dict() for item in self.contradictions]}


def _tache(tache: Tache) -> Tache:
    if not isinstance(tache, Tache):
        raise ContratInvalide("tache : objet Tache attendu")
    if tache.priorite not in PRIORITES:
        raise ContratInvalide(f"taches/{tache.cle}/priorite : priorité inconnue")
    return tache


def _date(value, chemin: str) -> date | None:
    if value is None:
        return None
    try:
        return jour_civil(value, chemin)
    except ContratInvalide:
        raise
    except (TypeError, ValueError) as exc:
        raise ContratInvalide(f"{chemin} : date ISO attendue") from exc


def contrainte_dure(tache: Tache) -> date | None:
    """Date imposée par le fichier : code 1 seulement, selon la mesure A05."""
    _tache(tache)
    contrainte = tache.contrainte
    if contrainte is None:
        return None
    if contrainte.code not in CODES:
        raise ContratInvalide(f"taches/{tache.cle}/contrainte : code de contrainte inconnu")
    if contrainte.code != 1:
        return None
    if not isinstance(contrainte.date, str):
        raise ContratInvalide(f"taches/{tache.cle}/contrainte : date ISO attendue")
    return _date(contrainte.date, f"taches/{tache.cle}/contrainte")


def decider(tache: Tache, plancher=None, *, engagement=None, figee=None) -> Decision:
    """Choisit la date retenue et nomme la règle gagnante, sans masquer les conflits."""
    _tache(tache)
    borne = _date(plancher, f"taches/{tache.cle}/plancher")
    imposee = contrainte_dure(tache)
    fixe = _date(figee, f"taches/{tache.cle}/figee")
    engage = _date(engagement, f"taches/{tache.cle}/engagement")
    contradictions = []
    if tache.contrainte is not None and tache.contrainte.code != 1:
        contradictions.append(Contradiction(
            "CONTRAINTE_SANS_EFFET", tache.cle, tache.contrainte.date or None,
            f"code {tache.contrainte.code} ({CODES[tache.contrainte.code]})",
            "Contrainte conservée mais sans effet mesuré sur la date de début"))
    if fixe is not None:
        if borne is not None and borne > fixe:
            contradictions.append(Contradiction(
                "FIXE_AVANT_BORNE", tache.cle, fixe.isoformat(), "liens",
                f"Date figée {fixe.isoformat()} antérieure à la borne {borne.isoformat()}"))
        if imposee is not None and imposee != fixe:
            contradictions.append(Contradiction(
                "CONTRAINTE_ECARTEE", tache.cle, imposee.isoformat(), "date imposée",
                f"Date imposée {imposee.isoformat()} écartée par la date figée {fixe.isoformat()}"))
        return Decision(tache.cle, fixe, "date-figee", borne, imposee, fixe, tache.priorite, tuple(contradictions))
    if imposee is not None:
        if borne is not None and imposee < borne:
            contradictions.append(Contradiction(
                "IMPOSE_AVANT_BORNE", tache.cle, imposee.isoformat(), "liens",
                f"Date imposée {imposee.isoformat()} antérieure à la borne des liens {borne.isoformat()}"))
        regle = "contrainte-dure"
        debut = imposee
    elif borne is not None:
        regle, debut = "liens", borne
    else:
        regle, debut = "sans-date", None
    if engage is not None and debut is not None and engage != debut:
        contradictions.append(Contradiction(
            "ENGAGEMENT_DIFFERE", tache.cle, engage.isoformat(), "engagement Kiara",
            f"Engagement {engage.isoformat()} différent de la date calculée {debut.isoformat()}"))
    return Decision(tache.cle, debut, regle, borne, imposee, None, tache.priorite, tuple(contradictions))


def decider_bornes(tache: Tache, valeurs, *, engagement=None, figee=None) -> Decision:
    """Même décision, à partir des bornes de C04."""
    return decider(tache, contrainte_bornes(valeurs), engagement=engagement, figee=figee)
