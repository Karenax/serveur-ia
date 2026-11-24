"""Les quatre types de lien, convertis en bornes de début (GAN-C04).

Une mesure A05 donne la règle de chaque type, décalage en jours ouvrés :

| Type | Nom | Référence | Effet |
| --- | --- | --- | --- |
| 1 | début-début | début du prédécesseur | début du successeur |
| 2 | fin-début | fin exclusive du prédécesseur | début du successeur |
| 3 | fin-fin | fin exclusive du prédécesseur | fin exclusive du successeur |
| 4 | début-fin | début du prédécesseur | fin exclusive du successeur |

Le décalage est signé et s'applique dans le calendrier du projet : trois jours
ouvrés depuis un vendredi donnent le mardi suivant, deux jours en arrière
donnent le mercredi précédent. Aucune mesure n'a établi de calendrier propre à
une ressource : ce module n'applique que le calendrier reçu.

Une contrainte `forte` engage le calcul ; une contrainte `souple` ne fait que
proposer une date. La référence applique parfois une contrainte souple et
parfois l'ignore : la ignorer est le seul comportement stable, et la proposition
reste visible pour l'écran et l'assistant.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calendar import CalendrierTravail, compter, decaler, jour_civil, prochain
from .domain import ContratInvalide, Lien
from .intervals import MAX_DUREE, Intervalle

TYPES = {1: "début-début", 2: "fin-début", 3: "fin-fin", 4: "début-fin"}
MAX_DECALAGE = 3_650


def _entier(valeur, chemin: str, minimum: int, maximum: int) -> int:
    if type(valeur) is not int or not minimum <= valeur <= maximum:
        raise ContratInvalide(f"{chemin} : entier de {minimum} à {maximum} attendu")
    return valeur


@dataclass(frozen=True)
class Borne:
    lien: Lien
    date: date
    contraignante: bool
    detail: str

    @property
    def type(self) -> str:
        return TYPES[self.lien.type]

    def vers_dict(self) -> dict:
        return {"predecesseur": self.lien.predecesseur, "successeur": self.lien.successeur,
                "type": self.lien.type, "type_nom": self.type, "decalage": self.lien.decalage,
                "fermete": self.lien.fermete, "date": self.date.isoformat(),
                "contraignante": self.contraignante, "detail": self.detail}


def borne(lien: Lien, predecesseur: Intervalle, duree_successeur: int,
          calendrier: CalendrierTravail) -> Borne:
    """Borne de début du successeur, dans le calendrier du projet."""
    if not isinstance(lien, Lien):
        raise ContratInvalide("lien : objet Lien attendu")
    if not isinstance(predecesseur, Intervalle):
        raise ContratInvalide("lien : intervalle du prédécesseur attendu")
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("lien : calendrier de travail attendu")
    if lien.type not in TYPES:
        raise ContratInvalide(f"lien/{lien.identifiant()}/type : type de lien inconnu")
    if lien.fermete not in {"forte", "souple"}:
        raise ContratInvalide(f"lien/{lien.identifiant()}/fermete : fermeté inconnue")
    _entier(duree_successeur, "lien/duree_successeur", 0, MAX_DUREE)
    decalage = _entier(lien.decalage, f"lien/{lien.identifiant()}/decalage", -MAX_DECALAGE, MAX_DECALAGE)
    reference = predecesseur.debut if lien.type in {1, 4} else predecesseur.fin_exclusive
    if not calendrier.travaille(reference):
        reference = prochain(calendrier, reference)
    if lien.type in {1, 2}:
        debut = decaler(calendrier, reference, decalage)
    else:
        fin = decaler(calendrier, reference, decalage)
        debut = fin if duree_successeur == 0 else decaler(calendrier, fin, -duree_successeur)
    return Borne(lien, debut, lien.fermete == "forte",
                 f"{TYPES[lien.type]} {decalage:+d} j ouvrés depuis {reference.isoformat()} "
                 f"→ début {debut.isoformat()}")


def bornes(liens, predecesseurs: dict, durees: dict, calendrier: CalendrierTravail) -> list[Borne]:
    """Toutes les bornes d'un successeur, ordre stable par prédécesseur et type."""
    if not isinstance(predecesseurs, dict) or not isinstance(durees, dict):
        raise ContratInvalide("liens : index des prédécesseurs et des durées attendu")
    resultat = []
    for lien in liens:
        if not isinstance(lien, Lien):
            raise ContratInvalide("lien : objet Lien attendu")
        if lien.predecesseur not in predecesseurs:
            raise ContratInvalide(f"liens/{lien.predecesseur} : prédécesseur inconnu")
        if lien.successeur not in durees:
            raise ContratInvalide(f"liens/{lien.successeur} : durée du successeur inconnue")
        resultat.append(borne(lien, predecesseurs[lien.predecesseur], durees[lien.successeur], calendrier))
    return sorted(resultat, key=lambda valeur: (valeur.lien.predecesseur, valeur.lien.type, valeur.lien.successeur))


def contrainte(valeurs) -> date | None:
    """Début imposé par les liens forts : le plus tardif gagne ; None sans lien fort."""
    for valeur in valeurs:
        if not isinstance(valeur, Borne):
            raise ContratInvalide("liens : borne attendue")
    fortes = [valeur.date for valeur in valeurs if valeur.contraignante]
    return max(fortes) if fortes else None


def proposee(valeurs) -> date | None:
    """Date suggérée par les liens souples, même quand aucun ne s'applique."""
    souples = [valeur.date for valeur in valeurs if not valeur.contraignante]
    return max(souples) if souples else None


def ecart(valeur: Borne, debut, calendrier: CalendrierTravail) -> int:
    """Jours ouvrés gagnés (positif) ou perdus (négatif) par rapport au début réel."""
    if not isinstance(valeur, Borne):
        raise ContratInvalide("lien : borne attendue")
    if not isinstance(calendrier, CalendrierTravail):
        raise ContratInvalide("lien : calendrier de travail attendu")
    return compter(calendrier, jour_civil(debut, "lien/debut"), valeur.date)
