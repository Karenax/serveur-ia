"""Contrat de calcul du planning Kiara (GAN-B02).

Ce module ne calcule rien : il fixe la forme des entrées et des sorties du futur
moteur, et il sait passer d'un état Kiara à la projection comparable de
GAN-A08. Le calcul arrive en GAN-C01 et suivantes ; d'ici là, le contrat est la
seule chose qui empêche deux implémentations de diverger.

Trois objets, trois rôles :

* Instantane : l'état planifié d'un projet tel qu'il entre dans le moteur
  (projet, calendrier, tâches, liens, ressources, affectations, absences) ;
* Resultat : ce que le moteur rend (dates calculées, alertes, empreinte) ;
* la projection kiara.projection.gantt/1 : le format de comparaison établi en
  GAN-A08, que cet instantané sait produire.

Règles de représentation, mesurées sur la référence (A05, A06, A07) :

* une date est civile, ISO, sans heure ni fuseau ;
* une durée est un entier de jours ouvrés ;
* la fin interne est exclusive, la fin affichée est inclusive ;
* une charge est un décimal, comparé à 10 puissance -6 ;
* l'ordre est stable : mêmes clés de tri que la projection.

Aucune dépendance : ni SQLAlchemy, ni Pydantic, ni FastAPI. Les adaptateurs de
GAN-B05 traduiront les lignes en instantané ; le domaine reste testable seul.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, timedelta
import hashlib
import json
from typing import Iterable

CONTRAT = "kiara.contrat-calcul/1"
RESULTAT = "kiara.resultat-calcul/1"
PROJECTION = "kiara.projection.gantt/1"

TYPES_TACHE = ("tache", "groupe", "jalon")
TYPES_LIEN = {1: "debut-debut", 2: "fin-debut", 3: "fin-fin", 4: "debut-fin"}
FERMETES = ("forte", "souple")
CODES_CONTRAINTE = {0: "des-que-possible", 1: "debut-au-plus-tot", 2: "fin-au-plus-tard",
                    3: "debut-impose"}
GRAVITES = ("bloquant", "avertissement")
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

#: Bornes de taille opposables au moteur. Elles ne viennent pas de la référence,
#: qui n'en publie aucune : elles viennent du coût de la projection et de la
#: lisibilité d'un écran unique. Au-delà, GAN-B05 devra paginer ou segmenter.
LIMITES = {
    "taches": 2000,
    "liens": 8000,
    "ressources": 500,
    "affectations": 10000,
    "absences": 2000,
    "caracteres_json": 4_000_000,
}

PRECISION_CHARGE = 6

ALERTES = {
    "FORMAT_INCONNU": "Le document n'est pas au format annoncé.",
    "CLE_VIDE": "Un objet n'a pas de clé : il ne peut pas être référencé.",
    "DOUBLON_CLE": "Deux objets portent la même clé.",
    "DATE_INVALIDE": "Une date n'est pas une date civile ISO.",
    "DUREE_NEGATIVE": "Une durée de jours ouvrés ne peut pas être négative.",
    "JALON_AVEC_DUREE": "Un jalon n'a pas de durée.",
    "GROUPE_AVEC_DUREE": "Un groupe n'a pas de durée propre.",
    "TYPE_TACHE_INCONNU": "Le type de tâche n'appartient pas au contrat.",
    "PARENT_INCONNU": "Une tâche référence un parent absent.",
    "CYCLE_HIERARCHIE": "La hiérarchie des tâches se referme sur elle-même.",
    "LIEN_VERS_TACHE_INCONNUE": "Un lien référence une tâche absente de l'instantané.",
    "LIEN_SUR_SOI": "Un lien relie une tâche à elle-même.",
    "TYPE_LIEN_INCONNU": "Le type de lien n'existe pas (1 à 4).",
    "FERMETE_INCONNUE": "La fermeté d'un lien n'est ni forte ni souple.",
    "CONTRAINTE_INCONNUE": "Le code de contrainte n'est pas documenté.",
    "AFFECTATION_ORPHELINE": "Une affectation vise une tâche ou une ressource absente.",
    "CHARGE_INVALIDE": "Une charge est négative ou non numérique.",
    "ABSENCE_INVERSEE": "Une absence se termine avant de commencer.",
    "RESSOURCE_SANS_ROLE": "Une ressource affectée n'a pas de rôle.",
    "CALENDRIER_SANS_JOUR": "Le calendrier ne contient aucun jour travaillé.",
    "CALENDRIER_INCOMPLET": "La semaine type n'a pas sept jours.",
    "LIMITE_DEPASSEE": "Le volume dépasse une borne du contrat.",
}


class ContratInvalide(ValueError):
    """Document qui ne respecte pas le contrat au point d'être illisible."""


@dataclass(frozen=True)
class Alerte:
    code: str
    gravite: str
    chemin: str
    message: str

    def __post_init__(self):
        if self.gravite not in GRAVITES:
            raise ContratInvalide(f"gravité inconnue : {self.gravite!r}")

    def vers_dict(self) -> dict:
        return {"code": self.code, "gravite": self.gravite,
                "chemin": self.chemin, "message": self.message}


@dataclass(frozen=True)
class Projet:
    cle: str
    nom: str
    devise: str = "EUR"
    debut_reference: str | None = None  # début de projet, entrée et non résultat

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "devise": self.devise,
                "debut_reference": self.debut_reference}


@dataclass(frozen=True)
class Calendrier:
    """Semaine type et jours fériés.

    semaine[0] est le lundi. True signifie jour travaillé, comme la projection.
    Les jours ajoutés (jours ouvrés exceptionnels) ne sont pas au contrat tant
    qu'ils ne sont pas mesurés sur la référence.
    """

    semaine: tuple[bool, ...] = (True, True, True, True, True, False, False)
    feries: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "semaine", tuple(bool(jour) for jour in self.semaine))
        object.__setattr__(self, "feries", tuple(sorted(set(self.feries))))

    def travaille(self, jour: date) -> bool:
        if jour.weekday() >= len(self.semaine):
            return False
        return self.semaine[jour.weekday()] and jour.isoformat() not in self.feries

    def fin_affichee(self, debut: str | None, duree: int) -> str | None:
        """Dernier jour travaillé, inclusif, ou None si le calcul n'est pas sûr."""
        if debut is None or duree < 0:
            return None
        if duree == 0:
            return debut
        jour = date.fromisoformat(debut)
        restants = duree
        for _ in range(duree * 7 + 366):
            if self.travaille(jour):
                restants -= 1
                if restants == 0:
                    return jour.isoformat()
            jour += timedelta(days=1)
        return None

    def fin_exclusive(self, debut: str | None, duree: int) -> str | None:
        """Premier jour non travaillé après la durée, forme interne du moteur."""
        affichee = self.fin_affichee(debut, duree)
        if affichee is None:
            return None
        jour = date.fromisoformat(affichee) + timedelta(days=1)
        for _ in range(400):
            if self.travaille(jour):
                break
            jour += timedelta(days=1)
        return jour.isoformat()

    def vers_dict(self) -> dict:
        return {"semaine": {jour: self.semaine[rang] for rang, jour in enumerate(JOURS)},
                "feries": list(self.feries),
                "jours_speciaux_non_qualifies": False}

    @classmethod
    def depuis_dict(cls, document: dict) -> "Calendrier":
        semaine = document.get("semaine") or {}
        if isinstance(semaine, (list, tuple)):
            valeurs = tuple(bool(jour) for jour in semaine)
        else:
            valeurs = tuple(bool(semaine.get(jour, True)) for jour in JOURS)
        return cls(semaine=valeurs, feries=tuple(document.get("feries") or ()))


@dataclass(frozen=True)
class Contrainte:
    """Date imposée, avec le code de la référence : seul le code 1 déplace (A05)."""

    date: str
    code: int

    def vers_dict(self) -> dict:
        return {"date": self.date, "code": self.code}


@dataclass(frozen=True)
class Tache:
    cle: str
    nom: str
    type: str = "tache"
    duree: int = 1
    parent: str | None = None
    contrainte: Contrainte | None = None
    avancement: int = 0
    priorite: str = "normale"
    responsable: str | None = None
    debut: str | None = None
    debut_observe: str | None = None
    fin_observee: str | None = None
    cout_manuel: str | None = None
    ordre: int | None = None

    def vers_dict(self) -> dict:
        return {
            "cle": self.cle, "nom": self.nom, "type": self.type, "duree": self.duree,
            "parent": self.parent,
            "contrainte": self.contrainte.vers_dict() if self.contrainte else None,
            "avancement": self.avancement, "priorite": self.priorite,
            "responsable": self.responsable, "debut": self.debut,
            "debut_observe": self.debut_observe, "fin_observee": self.fin_observee,
            "cout_manuel": self.cout_manuel,
            **({"ordre": self.ordre} if self.ordre is not None else {}),
        }


@dataclass(frozen=True)
class Lien:
    predecesseur: str
    successeur: str
    type: int = 2
    decalage: int = 0
    fermete: str = "forte"

    def identifiant(self) -> str:
        return f"{self.predecesseur}->{self.successeur}"

    def vers_dict(self) -> dict:
        return {"predecesseur": self.predecesseur, "successeur": self.successeur,
                "type": self.type, "decalage": self.decalage,
                "fermete": self.fermete}


@dataclass(frozen=True)
class Ressource:
    cle: str
    nom: str
    role: str | None = None
    courriel: str | None = None
    telephone: str | None = None
    taux: tuple[tuple[str, float], ...] = ()
    active: bool = True

    def __post_init__(self):
        object.__setattr__(self, "taux", tuple(sorted(
            (nom, round(float(valeur), PRECISION_CHARGE)) for nom, valeur in self.taux)))

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "role": self.role,
                "courriel": self.courriel, "telephone": self.telephone,
                "taux": {nom: valeur for nom, valeur in self.taux},
                **({"active": False} if not self.active else {})}


@dataclass(frozen=True)
class Affectation:
    tache: str
    ressource: str
    role: str | None = None
    charge: float = 100.0
    responsable: bool = False

    def __post_init__(self):
        object.__setattr__(self, "charge", round(float(self.charge), PRECISION_CHARGE))

    def vers_dict(self) -> dict:
        return {"tache": self.tache, "ressource": self.ressource, "role": self.role,
                "charge": self.charge, "responsable": self.responsable}


@dataclass(frozen=True)
class Absence:
    ressource: str
    debut: str
    fin: str

    def vers_dict(self) -> dict:
        return {"ressource": self.ressource, "debut": self.debut, "fin": self.fin}


@dataclass(frozen=True)
class Instantane:
    projet: Projet
    calendrier: Calendrier = field(default_factory=Calendrier)
    taches: tuple[Tache, ...] = ()
    liens: tuple[Lien, ...] = ()
    ressources: tuple[Ressource, ...] = ()
    affectations: tuple[Affectation, ...] = ()
    absences: tuple[Absence, ...] = ()
    revision: int = 0
    version_moteur: str = ""

    # -- construction ----------------------------------------------------

    @classmethod
    def depuis_dict(cls, document: dict) -> "Instantane":
        if document.get("format") != CONTRAT:
            raise ContratInvalide(
                f"format attendu {CONTRAT}, lu {document.get('format')!r}")
        projet = Projet(**document["projet"])
        taches = []
        for brut in document.get("taches") or ():
            donnees = dict(brut)
            contrainte = donnees.get("contrainte")
            donnees["contrainte"] = Contrainte(**contrainte) if contrainte else None
            taches.append(Tache(**donnees))
        return cls(
            projet=projet,
            calendrier=Calendrier.depuis_dict(document.get("calendrier") or {}),
            taches=tuple(taches),
            liens=tuple(Lien(**lien) for lien in document.get("liens") or ()),
            ressources=tuple(_ressource_depuis_dict(brut)
                             for brut in document.get("ressources") or ()),
            affectations=tuple(Affectation(**brut) for brut in document.get("affectations") or ()),
            absences=tuple(Absence(**brut) for brut in document.get("absences") or ()),
            revision=int(document.get("revision") or 0),
            version_moteur=str(document.get("version_moteur") or ""),
        )

    @classmethod
    def depuis_json(cls, texte: str) -> "Instantane":
        try:
            document = json.loads(texte)
        except json.JSONDecodeError as erreur:
            raise ContratInvalide(f"JSON illisible : {erreur}") from erreur
        return cls.depuis_dict(document)

    def vers_dict(self, avec_provenance: bool = False) -> dict:
        document = {
            "format": CONTRAT,
            "version_moteur": self.version_moteur,
            "revision": self.revision,
            "projet": self.projet.vers_dict(),
            "calendrier": self.calendrier.vers_dict(),
            "taches": [tache.vers_dict() for tache in _trie(
                self.taches, key=lambda t: _ordre_cle(t.cle))],
            "liens": [lien.vers_dict() for lien in _trie(
                self.liens, key=lambda lien: (lien.predecesseur, lien.successeur, lien.type,
                                           lien.decalage, lien.fermete))],
            "ressources": [ressource.vers_dict() for ressource in _trie(
                self.ressources, key=lambda r: _ordre_cle(r.cle))],
            "affectations": [affectation.vers_dict() for affectation in _trie(
                self.affectations, key=lambda a: (_ordre_cle(a.tache), _ordre_cle(a.ressource),
                                                  a.charge, a.responsable))],
            "absences": [absence.vers_dict() for absence in _trie(
                self.absences, key=lambda a: (_ordre_cle(a.ressource), a.debut, a.fin))],
        }
        if avec_provenance:
            document["empreinte"] = self.empreinte()
        return document

    def vers_json(self) -> str:
        return json.dumps(self.vers_dict(), ensure_ascii=False, indent=2) + "\n"

    def empreinte(self) -> str:
        return hashlib.sha256(self.vers_json().encode("utf-8")).hexdigest()

    def remplacer_tache(self, cle: str, **champs) -> "Instantane":
        """Copie avec une tâche modifiée : le contrat reste immuable."""
        taches = tuple(replace(tache, **champs) if tache.cle == cle else tache
                       for tache in self.taches)
        if all(tache.cle != cle for tache in self.taches):
            raise KeyError(cle)
        return replace(self, taches=taches)

    # -- contrôles -------------------------------------------------------

    def valider(self) -> tuple[Alerte, ...]:
        """Alertes du contrat, triées. Aucune exception : le moteur décide."""
        alertes: list[Alerte] = []
        alertes.extend(_valider_calendrier(self.calendrier))
        alertes.extend(_valider_volumes(self))
        cles = [tache.cle for tache in self.taches]
        connues = set(cles)
        vues: set[str] = set()
        for tache in self.taches:
            if not tache.cle:
                alertes.append(_alerte("CLE_VIDE", "taches", "Une tâche sans clé."))
                continue
            if tache.cle in vues:
                alertes.append(_alerte("DOUBLON_CLE", f"taches/{tache.cle}",
                                       "Clé de tâche en double."))
            vues.add(tache.cle)
            alertes.extend(_valider_tache(tache, connues))
        alertes.extend(_valider_hierarchie(self.taches, connues))
        alertes.extend(_valider_liens(self.liens, connues))
        alertes.extend(_valider_ressources(self))
        return tuple(sorted(alertes, key=lambda a: (a.chemin, a.code)))

    # -- projection comparable (GAN-A08) ---------------------------------

    def vers_projection(self, origine: str = "kiara") -> dict:
        """État courant au format de comparaison établi en GAN-A08."""
        taches = []
        for tache in _trie(self.taches, key=lambda t: _ordre_cle(t.cle)):
            taches.append({
                "cle": tache.cle,
                "nom": tache.nom,
                "debut": tache.debut,
                "duree": tache.duree,
                "avancement": tache.avancement,
                "jalon": tache.type == "jalon",
                "fin_affichee": self.calendrier.fin_affichee(tache.debut, tache.duree),
                "contrainte": (tache.contrainte.vers_dict() if tache.contrainte else None),
                "cout_manuel": tache.cout_manuel,
            })
        return {
            "format": PROJECTION,
            "origine": origine,
            "calendrier": self.calendrier.vers_dict(),
            "taches": taches,
            "liens": [lien.vers_dict() for lien in _trie(
                self.liens, key=lambda lien: (lien.predecesseur, lien.successeur, lien.type,
                                           lien.decalage, lien.fermete))],
            "ressources": [ressource.vers_dict() for ressource in _trie(
                self.ressources, key=lambda r: _ordre_cle(r.cle))],
            "affectations": [affectation.vers_dict() for affectation in _trie(
                self.affectations, key=lambda a: (_ordre_cle(a.tache), _ordre_cle(a.ressource),
                                                  a.charge, a.responsable))],
            "absences": [absence.vers_dict() for absence in _trie(
                self.absences, key=lambda a: (_ordre_cle(a.ressource), a.debut, a.fin))],
            "avertissements": [],
            "source": {"fichier": None, "octets": None, "sha256": None},
        }

    @classmethod
    def depuis_projection(cls, document: dict, projet: Projet | None = None,
                          revision: int = 0, version_moteur: str = "") -> "Instantane":
        """Relit un état projeté, pour importer une mesure de référence.

        Les liens gardent leur fermeté traduite ; les dates et durées sont
        reprises telles quelles. Aucun calcul n'est refait ici.
        """
        if document.get("format") != PROJECTION:
            raise ContratInvalide(
                f"projection attendue {PROJECTION}, lue {document.get('format')!r}")
        taches = []
        for brut in document.get("taches") or ():
            type_tache = "jalon" if brut.get("jalon") else "tache"
            contrainte = brut.get("contrainte")
            taches.append(Tache(
                cle=str(brut.get("cle")),
                nom=brut.get("nom") or "",
                type=type_tache,
                duree=int(brut.get("duree") or 0),
                contrainte=Contrainte(**contrainte) if contrainte else None,
                avancement=int(brut.get("avancement") or 0),
                debut=brut.get("debut"),
                cout_manuel=brut.get("cout_manuel"),
            ))
        ressources = tuple(Ressource(
            cle=str(brut.get("cle")), nom=brut.get("nom") or "",
            role=brut.get("role"), courriel=brut.get("courriel"),
            telephone=brut.get("telephone"),
            taux=tuple((brut.get("taux") or {}).items()), active=brut.get("active", True),
        ) for brut in document.get("ressources") or ())
        return cls(
            projet=projet or Projet(cle="projection", nom="Import de projection"),
            calendrier=Calendrier.depuis_dict(document.get("calendrier") or {}),
            taches=tuple(taches),
            liens=tuple(Lien(predecesseur=str(lien.get("predecesseur")),
                             successeur=str(lien.get("successeur")),
                             type=int(lien.get("type") or 2),
                             decalage=int(lien.get("decalage") or 0),
                             fermete=lien.get("fermete") or "forte")
                        for lien in document.get("liens") or ()),
            ressources=ressources,
            affectations=tuple(Affectation(tache=str(brut.get("tache")),
                                           ressource=str(brut.get("ressource")),
                                           role=brut.get("role"),
                                           charge=float(brut.get("charge") or 0),
                                           responsable=bool(brut.get("responsable")))
                               for brut in document.get("affectations") or ()),
            absences=tuple(Absence(ressource=str(brut.get("ressource")),
                                   debut=brut.get("debut"), fin=brut.get("fin"))
                           for brut in document.get("absences") or ()),
            revision=revision,
            version_moteur=version_moteur,
        )


@dataclass(frozen=True)
class DateTache:
    """Date calculée d'une tâche, avec sa cause."""

    cle: str
    debut: str | None
    fin_exclusive: str | None
    fin_affichee: str | None
    duree: int
    jalon: bool
    raison: str
    debut_observe: str | None = None
    fin_observee: str | None = None

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "debut": self.debut,
                "fin_exclusive": self.fin_exclusive,
                "fin_affichee": self.fin_affichee, "duree": self.duree,
                "jalon": self.jalon, "raison": self.raison,
                "debut_observe": self.debut_observe,
                "fin_observee": self.fin_observee}


@dataclass(frozen=True)
class Resultat:
    """Sortie du moteur : dates, alertes, variante et provenance."""

    instantane_empreinte: str
    revision: int
    version_moteur: str
    variante: str = "planifie"
    taches: tuple[DateTache, ...] = ()
    alertes: tuple[Alerte, ...] = ()

    def __post_init__(self):
        if self.variante not in ("planifie", "realise"):
            raise ContratInvalide(f"variante inconnue : {self.variante!r}")

    def vers_dict(self) -> dict:
        return {
            "format": RESULTAT,
            "version_moteur": self.version_moteur,
            "revision": self.revision,
            "variante": self.variante,
            "instantane_empreinte": self.instantane_empreinte,
            "taches": [tache.vers_dict() for tache in _trie(
                self.taches, key=lambda t: _ordre_cle(t.cle))],
            "alertes": [alerte.vers_dict() for alerte in self.alertes],
        }

    def vers_json(self) -> str:
        return json.dumps(self.vers_dict(), ensure_ascii=False, indent=2) + "\n"


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def _valider_calendrier(calendrier: Calendrier) -> Iterable[Alerte]:
    if len(calendrier.semaine) != 7:
        yield _alerte("CALENDRIER_INCOMPLET", "calendrier/semaine",
                      "La semaine type doit avoir sept jours.")
    if not any(calendrier.semaine):
        yield _alerte("CALENDRIER_SANS_JOUR", "calendrier/semaine",
                      "Aucun jour travaillé : les dates sont indécidables.")
    for ferie in calendrier.feries:
        if not _date_valide(ferie):
            yield _alerte("DATE_INVALIDE", f"calendrier/feries/{ferie}",
                          "Jour férié hors format ISO.")


def _valider_volumes(instantane: Instantane) -> Iterable[Alerte]:
    volumes = {"taches": len(instantane.taches), "liens": len(instantane.liens),
               "ressources": len(instantane.ressources),
               "affectations": len(instantane.affectations),
               "absences": len(instantane.absences)}
    for nom, valeur in volumes.items():
        if valeur > LIMITES[nom]:
            yield _alerte("LIMITE_DEPASSEE", nom,
                          f"{valeur} objets pour une borne de {LIMITES[nom]}.")
    taille = len(instantane.vers_json())
    if taille > LIMITES["caracteres_json"]:
        yield _alerte("LIMITE_DEPASSEE", "instantane",
                      f"{taille} caractères pour une borne de {LIMITES['caracteres_json']}.")


def _valider_tache(tache: Tache, connues: set[str]) -> Iterable[Alerte]:
    chemin = f"taches/{tache.cle or '?'}"
    if tache.type not in TYPES_TACHE:
        yield _alerte("TYPE_TACHE_INCONNU", chemin, f"Type {tache.type!r}.")
    if tache.ordre is not None and (type(tache.ordre) is not int or tache.ordre < 0):
        yield _alerte("ORDRE_INVALIDE", chemin, "La position doit être un entier positif ou nul.")
    if tache.duree < 0:
        yield _alerte("DUREE_NEGATIVE", chemin, "Durée négative.")
    if tache.type == "jalon" and tache.duree != 0:
        yield _alerte("JALON_AVEC_DUREE", chemin, "Un jalon vaut zéro jour.",
                      gravite="avertissement")
    if tache.type == "groupe" and tache.duree != 0:
        yield _alerte("GROUPE_AVEC_DUREE", chemin, "Un groupe n'a pas de durée.",
                      gravite="avertissement")
    if not 0 <= tache.avancement <= 100:
        yield _alerte("CHARGE_INVALIDE", chemin, "Avancement hors de 0 à 100.")
    for nom, valeur in (("debut", tache.debut), ("debut_observe", tache.debut_observe),
                        ("fin_observee", tache.fin_observee)):
        if valeur is not None and not _date_valide(valeur):
            yield _alerte("DATE_INVALIDE", f"{chemin}/{nom}", "Date hors format ISO.")
    if tache.contrainte:
        if not _date_valide(tache.contrainte.date):
            yield _alerte("DATE_INVALIDE", f"{chemin}/contrainte",
                          "Contrainte hors format ISO.")
        if tache.contrainte.code not in CODES_CONTRAINTE:
            yield _alerte("CONTRAINTE_INCONNUE", f"{chemin}/contrainte",
                          f"Code {tache.contrainte.code} non documenté.",
                          gravite="avertissement")
    if tache.parent is not None and tache.parent not in connues:
        yield _alerte("PARENT_INCONNU", f"{chemin}/parent", "Parent absent.")


def _valider_hierarchie(taches: Iterable[Tache], connues: set[str]) -> Iterable[Alerte]:
    parents = {tache.cle: tache.parent for tache in taches}
    for cle in sorted(parents):
        vus = set()
        courant = parents.get(cle)
        while courant is not None and courant in parents and courant not in vus:
            if courant == cle:
                yield _alerte("CYCLE_HIERARCHIE", f"taches/{cle}/parent",
                              "La chaîne des parents revient sur la tâche.")
                break
            vus.add(courant)
            courant = parents.get(courant)


def _valider_liens(liens: Iterable[Lien], connues: set[str]) -> Iterable[Alerte]:
    for lien in liens:
        chemin = f"liens/{lien.identifiant()}"
        for cote, cle in (("predecesseur", lien.predecesseur),
                          ("successeur", lien.successeur)):
            if cle not in connues:
                yield _alerte("LIEN_VERS_TACHE_INCONNUE", f"{chemin}/{cote}",
                              "Tâche absente de l'instantané.")
        if lien.predecesseur == lien.successeur:
            yield _alerte("LIEN_SUR_SOI", chemin, "Un lien relie la tâche à elle-même.")
        if lien.type not in TYPES_LIEN:
            yield _alerte("TYPE_LIEN_INCONNU", f"{chemin}/type", f"Type {lien.type}.")
        if lien.fermete not in FERMETES:
            yield _alerte("FERMETE_INCONNUE", f"{chemin}/fermete", lien.fermete)


def _valider_ressources(instantane: Instantane) -> Iterable[Alerte]:
    ressources = {ressource.cle: ressource for ressource in instantane.ressources}
    taches = {tache.cle for tache in instantane.taches}
    vues: set[str] = set()
    for ressource in instantane.ressources:
        if not ressource.cle:
            yield _alerte("CLE_VIDE", "ressources", "Une ressource sans clé.")
        elif ressource.cle in vues:
            yield _alerte("DOUBLON_CLE", f"ressources/{ressource.cle}",
                          "Clé de ressource en double.")
        vues.add(ressource.cle)
    for affectation in instantane.affectations:
        chemin = f"affectations/{affectation.tache}->{affectation.ressource}"
        if affectation.tache not in taches or affectation.ressource not in ressources:
            yield _alerte("AFFECTATION_ORPHELINE", chemin, "Tâche ou ressource absente.")
        if affectation.charge < 0:
            yield _alerte("CHARGE_INVALIDE", chemin, "Charge négative.")
        ressource = ressources.get(affectation.ressource)
        if ressource is not None and not ressource.role:
            yield _alerte("RESSOURCE_SANS_ROLE", chemin,
                          "Le rôle manque : la charge ne sera pas imputable.",
                          gravite="avertissement")
    for absence in instantane.absences:
        chemin = f"absences/{absence.ressource}"
        if absence.ressource not in ressources:
            yield _alerte("AFFECTATION_ORPHELINE", chemin, "Ressource absente.")
        if not (_date_valide(absence.debut) and _date_valide(absence.fin)):
            yield _alerte("DATE_INVALIDE", chemin, "Date d'absence hors format ISO.")
        elif absence.fin < absence.debut:
            yield _alerte("ABSENCE_INVERSEE", chemin, "Fin avant début.")


def _alerte(code: str, chemin: str, message: str,
            gravite: str = "bloquant") -> Alerte:
    return Alerte(code=code, gravite=gravite, chemin=chemin,
                  message=f"{ALERTES.get(code, 'Alerte.')} {message}".strip())


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------

def _date_valide(valeur) -> bool:
    if not isinstance(valeur, str) or len(valeur) != 10:
        return False
    try:
        date.fromisoformat(valeur)
    except ValueError:
        return False
    return True


def _ressource_depuis_dict(document: dict) -> Ressource:
    taux = document.get("taux") or {}
    if isinstance(taux, dict):
        taux = tuple(taux.items())
    return Ressource(cle=str(document.get("cle")), nom=document.get("nom") or "",
                     role=document.get("role"), courriel=document.get("courriel"),
                     telephone=document.get("telephone"), taux=tuple(taux),
                     active=document.get("active", True))


def _ordre_cle(cle: str) -> tuple:
    prefixe, _, reste = str(cle).partition(":")
    try:
        return (prefixe, 0, int(reste), "")
    except ValueError:
        return (prefixe, 1, 0, reste)


def _trie(objets: Iterable, key) -> list:
    return sorted(objets, key=key)
