"""Jours ouvrés du planning (GAN-C01).

Un calendrier de travail se décrit par une semaine type, des exceptions datées
(fériés, jours neutres, jours ajoutés) et des événements récurrents annuels. Ce
module ne lit ni l'horloge ni le fuseau de la machine : toutes les fonctions
prennent et rendent des dates civiles, ce qui rend un résultat identique d'un
poste à l'autre.

Le contrat de calcul (`kiara.contrat-calcul/1`) ne transporte que la semaine
type et les fériés. Les jours ajoutés, récurrents et neutres restent donc
internes : `vers_contrat` les refuse explicitement au lieu de les perdre.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .domain import JOURS, Calendrier, ContratInvalide

JOUR = timedelta(days=1)
MAX_FERIES = 200
MAX_AJOUTS = 500
MAX_RECURRENTS = 50
#: Fenêtre de recherche d'un jour ouvré : quarante ans couvrent tout projet réel.
MAX_RECHERCHE = 366 * 40
#: Borne d'un comptage d'intervalle : cent mille jours, soit deux siècles et demi.
MAX_COMPTE = 100_000
#: Borne d'un décalage demandé.
MAX_DECALAGE = 100_000


def jour_civil(value, chemin: str) -> date:
    """Accepte une date civile ou son écriture ISO ; refuse tout le reste."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ContratInvalide(f"{chemin} : date ISO attendue, reçu {value!r}") from exc
    raise ContratInvalide(f"{chemin} : date civile attendue, reçu {type(value).__name__}")


def _dates(values, chemin: str, maximum: int) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise ContratInvalide(f"{chemin} : liste de dates attendue")
    if len(values) > maximum:
        raise ContratInvalide(f"{chemin} : {maximum} dates au plus")
    resultat = []
    for value in values:
        resultat.append(jour_civil(value, chemin).isoformat())
    if len(set(resultat)) != len(resultat):
        raise ContratInvalide(f"{chemin} : date répétée")
    return tuple(sorted(resultat))


@dataclass(frozen=True)
class CalendrierTravail:
    """Semaine type et exceptions datées, immuables et validées à la construction."""

    semaine: tuple[bool, ...] = (True, True, True, True, True, False, False)
    feries: tuple[str, ...] = ()
    ajoutes: tuple[str, ...] = ()
    recurrents: tuple[tuple[int, int], ...] = ()
    neutres: tuple[str, ...] = ()

    def __post_init__(self):
        semaine = tuple(bool(jour) for jour in self.semaine)
        if len(semaine) != 7:
            raise ContratInvalide("calendrier/semaine : sept jours attendus, lundi d'abord")
        object.__setattr__(self, "semaine", semaine)
        feries = _dates(self.feries, "calendrier/feries", MAX_FERIES)
        ajoutes = _dates(self.ajoutes, "calendrier/ajoutes", MAX_AJOUTS)
        neutres = _dates(self.neutres, "calendrier/neutres", MAX_AJOUTS)
        conflicts = (set(ajoutes) & set(feries)) | (set(ajoutes) & set(neutres))
        if conflicts:
            raise ContratInvalide("calendrier/ajoutes : jour déjà férié ou neutre")
        recurrents = []
        for value in self.recurrents:
            if (not isinstance(value, (tuple, list)) or len(value) != 2
                    or any(type(part) is not int for part in value)):
                raise ContratInvalide("calendrier/recurrents : couple (mois, jour) attendu")
            mois, jour = value
            if not 1 <= mois <= 12:
                raise ContratInvalide("calendrier/recurrents : mois hors de 1 à 12")
            try:
                date(2024, mois, jour)  # année bissextile : le 29 février est admis
            except ValueError as exc:
                raise ContratInvalide("calendrier/recurrents : jour inexistant") from exc
            recurrents.append((mois, jour))
        if len(recurrents) > MAX_RECURRENTS:
            raise ContratInvalide(f"calendrier/recurrents : {MAX_RECURRENTS} événements au plus")
        if len(set(recurrents)) != len(recurrents):
            raise ContratInvalide("calendrier/recurrents : événement répété")
        object.__setattr__(self, "feries", feries)
        object.__setattr__(self, "ajoutes", ajoutes)
        object.__setattr__(self, "neutres", neutres)
        object.__setattr__(self, "recurrents", tuple(sorted(recurrents)))
        if not any(semaine) and not ajoutes:
            raise ContratInvalide("calendrier/semaine : aucun jour ouvré, le planning serait incalculable")

    def travaille(self, jour) -> bool:
        jour = jour_civil(jour, "calendrier/jour")
        texte = jour.isoformat()
        if texte in self.ajoutes:
            return True
        if texte in self.feries or texte in self.neutres:
            return False
        if (jour.month, jour.day) in self.recurrents:
            return False
        return self.semaine[jour.weekday()]

    def vers_dict(self) -> dict:
        return {"semaine": dict(zip(JOURS, self.semaine)), "feries": list(self.feries),
                "ajoutes": list(self.ajoutes),
                "recurrents": [{"mois": mois, "jour": jour} for mois, jour in self.recurrents],
                "neutres": list(self.neutres)}

    def vers_contrat(self) -> Calendrier:
        """Le contrat mesuré ne porte que la semaine type et les fériés."""
        if self.ajoutes or self.recurrents or self.neutres:
            raise ContratInvalide("calendrier/jours_speciaux : le contrat ne les représente pas encore")
        return Calendrier(semaine=self.semaine, feries=self.feries)

    @classmethod
    def depuis_contrat(cls, calendrier: Calendrier, *, ajoutes=(), recurrents=(), neutres=()) -> "CalendrierTravail":
        if not isinstance(calendrier, Calendrier):
            raise ContratInvalide("calendrier : objet Calendrier attendu")
        return cls(semaine=tuple(calendrier.semaine), feries=tuple(calendrier.feries),
                   ajoutes=tuple(ajoutes), recurrents=tuple(recurrents), neutres=tuple(neutres))


def _borne(jour: date, pas: int, travaille, limite: int) -> date:
    for _ in range(limite):
        jour += timedelta(days=pas)
        if travaille(jour):
            return jour
    raise ContratInvalide("calendrier/semaine : aucun jour ouvré dans la fenêtre de recherche")


def prochain(calendrier: CalendrierTravail, jour) -> date:
    """Premier jour travaillé strictement après `jour`."""
    return _borne(jour_civil(jour, "calendrier/jour"), 1, calendrier.travaille, MAX_RECHERCHE)


def precedent(calendrier: CalendrierTravail, jour) -> date:
    """Dernier jour travaillé strictement avant `jour`."""
    return _borne(jour_civil(jour, "calendrier/jour"), -1, calendrier.travaille, MAX_RECHERCHE)


def decaler(calendrier: CalendrierTravail, jour, jours: int) -> date:
    """Déplace de `jours` jours ouvrés, signe conservé.

    Un décalage nul rend la date inchangée, même si elle n'est pas travaillée :
    aucun recalage silencieux. Un décalage négatif part dans le passé.
    """
    if type(jours) is not int:
        raise ContratInvalide("calendrier/jours : entier de jours ouvrés attendu")
    if abs(jours) > MAX_DECALAGE:
        raise ContratInvalide(f"calendrier/jours : décalage au-delà de {MAX_DECALAGE} jours ouvrés")
    courant = jour_civil(jour, "calendrier/jour")
    if jours == 0:
        return courant
    pas = 1 if jours > 0 else -1
    restant = abs(jours)
    limite = restant * 7 + MAX_RECHERCHE
    for _ in range(limite):
        courant += timedelta(days=pas)
        if calendrier.travaille(courant):
            restant -= 1
            if restant == 0:
                return courant
    raise ContratInvalide("calendrier/semaine : aucun jour ouvré dans la fenêtre de recherche")


def compter(calendrier: CalendrierTravail, debut, fin_exclue) -> int:
    """Nombre de jours travaillés dans [debut, fin_exclue) ; négatif si l'ordre s'inverse."""
    premier = jour_civil(debut, "calendrier/debut")
    dernier = jour_civil(fin_exclue, "calendrier/fin_exclue")
    if dernier < premier:
        return -compter(calendrier, dernier, premier)
    total = 0
    courant = premier
    while courant < dernier:
        if total >= MAX_COMPTE:
            raise ContratInvalide(f"calendrier/intervalle : comptage au-delà de {MAX_COMPTE} jours")
        if calendrier.travaille(courant):
            total += 1
        courant += JOUR
    return total


def liste(calendrier: CalendrierTravail, debut, fin_exclue) -> list[date]:
    """Jours travaillés de [debut, fin_exclue), dans l'ordre, bornés comme `compter`."""
    premier = jour_civil(debut, "calendrier/debut")
    dernier = jour_civil(fin_exclue, "calendrier/fin_exclue")
    if dernier < premier:
        raise ContratInvalide("calendrier/intervalle : fin exclusive avant le début")
    jours, courant = [], premier
    while courant < dernier:
        if len(jours) >= MAX_COMPTE:
            raise ContratInvalide(f"calendrier/intervalle : intervalle au-delà de {MAX_COMPTE} jours")
        if calendrier.travaille(courant):
            jours.append(courant)
        courant += JOUR
    return jours
