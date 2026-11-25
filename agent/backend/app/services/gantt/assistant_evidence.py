"""Preuves rattachées à une suggestion (GAN-H06).

Une proposition de l'assistant cite ses sources : un mail, un compte rendu, un
document, une note — seulement ceux que l'opérateur peut déjà lire. Une date
explicite et une date déduite ne se présentent pas de la même façon : une date
déduite reste à confirmer, et une preuve contradictoire est visible plutôt que
gommée.

Quatre règles :

* une source non autorisée n'est pas citée, même si son identifiant est fourni ;
* une citation est toujours délimitée comme donnée, jamais comme consigne ;
* une date déduite porte `confirmation: "a_confirmer"` ; une date explicite peut
  être confirmée ;
* deux preuves qui donnent deux dates différentes pour la même tâche produisent un
  constat de contradiction, avec les deux sources.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .domain import ContratInvalide

GENRES = ("mail", "compte_rendu", "document", "note")
CITATION_MAX = 600


@dataclass(frozen=True)
class Source:
    cle: str
    genre: str
    titre: str
    date: str | None
    extrait: str
    lien: str | None = None
    autorisee: bool = True
    version: str | None = None

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "genre": self.genre, "titre": self.titre, "date": self.date,
                "extrait": self.extrait, "lien": self.lien, "version": self.version}


@dataclass(frozen=True)
class Preuve:
    source: Source
    citation: str
    date_citee: str | None
    nature: str
    confirmation: str
    provenance: str

    def vers_dict(self) -> dict:
        return {"source": self.source.vers_dict(), "citation": self.citation,
                "date_citee": self.date_citee, "nature": self.nature,
                "confirmation": self.confirmation, "provenance": self.provenance}


@dataclass(frozen=True)
class Dossier:
    tache: str
    preuves: tuple[Preuve, ...]
    contradictions: tuple[str, ...] = ()
    ignorees: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"tache": self.tache, "preuves": [valeur.vers_dict() for valeur in self.preuves],
                "contradictions": list(self.contradictions),
                "ignorees": list(self.ignorees)}


def _source(donnees) -> Source:
    if isinstance(donnees, Source):
        return donnees
    if not isinstance(donnees, dict):
        raise ContratInvalide("preuve : source attendue sous forme d'objet")
    genre = str(donnees.get("genre") or "").strip()
    if genre not in GENRES:
        raise ContratInvalide(f"preuve : genre {genre!r} inconnu, attendu {', '.join(GENRES)}")
    return Source(cle=str(donnees.get("cle") or ""), genre=genre,
                  titre=str(donnees.get("titre") or ""), date=donnees.get("date"),
                  extrait=str(donnees.get("extrait") or "")[:CITATION_MAX],
                  lien=donnees.get("lien"), autorisee=bool(donnees.get("autorisee", True)),
                  version=donnees.get("version"))


def rattacher(*, tache: str, sources, date_proposee: str | None = None) -> Dossier:
    """Preuves autorisées d'une tâche, avec la nature de chaque date."""
    if not tache:
        raise ContratInvalide("preuve : tâche visée attendue")
    preuves: list[Preuve] = []
    ignorees: list[str] = []
    for donnees in sources or ():
        source = _source(donnees)
        if not source.autorisee:
            ignorees.append(source.cle)
            continue
        if not source.extrait.strip():
            ignorees.append(source.cle)
            continue
        explicite = source.date is not None and source.date in source.extrait
        nature = "explicite" if explicite else "inferree"
        date_citee = source.date if explicite else (date_proposee or source.date)
        confirmation = "confirmee" if explicite else "a_confirmer"
        preuves.append(Preuve(source=source, citation=source.extrait, date_citee=date_citee,
                              nature=nature, confirmation=confirmation,
                              provenance=f"{source.genre}:{source.cle}"))
    dates = {preuve.date_citee for preuve in preuves
             if preuve.nature == "explicite" and preuve.date_citee}
    contradictions = tuple(
        f"{preuve.source.cle} cite {preuve.date_citee} alors qu'une autre preuve cite "
        f"{sorted(dates)[0]}" for preuve in preuves
        if len(dates) > 1 and preuve.nature == "explicite" and preuve.date_citee != sorted(dates)[0])
    return Dossier(tache=tache, preuves=tuple(preuves), contradictions=contradictions,
                   ignorees=tuple(ignorees))


def resume(dossier: Dossier) -> dict:
    """Ce qu'un écran affiche sans noyer la décision."""
    confirmees = [valeur for valeur in dossier.preuves if valeur.confirmation == "confirmee"]
    a_confirmer = [valeur for valeur in dossier.preuves if valeur.confirmation == "a_confirmer"]
    return {"tache": dossier.tache, "preuves": len(dossier.preuves),
            "confirmees": len(confirmees), "a_confirmer": len(a_confirmer),
            "contradictions": len(dossier.contradictions),
            "ignorees": list(dossier.ignorees),
            "date_la_plus_citee": _plus_citee(confirmees)}


def _plus_citee(preuves) -> str | None:
    comptes: dict[str, int] = {}
    for preuve in preuves:
        if preuve.date_citee:
            comptes[preuve.date_citee] = comptes.get(preuve.date_citee, 0) + 1
    if not comptes:
        return None
    return sorted(comptes.items(), key=lambda valeur: (-valeur[1], valeur[0]))[0][0]


def delimitée(citation: str) -> str:
    """Une citation reste une donnée : elle est encadrée et sans balise active."""
    propre = "".join(car for car in str(citation) if car >= " " or car == "\n")
    propre = propre.replace("<", "‹").replace(">", "›")
    return f"« {propre.strip()} »"
