"""Simulation sans mutation : opérations, diff, diagnostics et reçu (GAN-C12).

La simulation charge un `Instantane` du contrat, applique une liste d'opérations
en mémoire, recalcule le plan et rend le diff, les diagnostics et un condensat.
Rien n'est écrit : l'état d'entrée reste intact, aucune fonction ne touche à la
base ni à l'horloge.

Codes d'opération, alignés sur les commandes de GAN-B06 :

* `tache_creer`, `tache_modifier`, `tache_deplacer` ;
* `ressource` et `affectation`, avec une action `creer`, `modifier` ou
  `supprimer` ;
* `lien`, avec une action `creer` ou `supprimer` ;
* `calendrier`, qui remplace la semaine type et les fériés.

L'annulation reste une commande d'application : une simulation ne peut pas
annuler ce qui n'a pas été écrit.

Bornes opposables : deux cents opérations au plus, un résultat sérialisé sous la
limite du contrat, cinq cents changements détaillés. Au-delà, la simulation
refuse au lieu de rendre un diff partiel. Le condensat du résultat sert de
`preview_sha256` : il couvre la révision, la version du moteur, la projection
recalculée, les changements et les diagnostics.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from types import MappingProxyType

from .calendar import CalendrierTravail
from .domain import (LIMITES, Absence, Alerte, Calendrier, Contrainte, ContratInvalide,
                     Instantane, Lien, Affectation, Ressource, Tache)
from .explain import Explication, comparer
from .scheduler import Plan, calculer

MOTEUR = "kiara-gantt/1"
MAX_OPERATIONS = 200
MAX_CHANGEMENTS = 500


CHAMPS_TACHE = ("nom", "type", "duree", "parent", "debut", "priorite", "responsable",
                "avancement", "cout_manuel", "ordre")
ACTIONS = ("creer", "modifier", "supprimer")


@dataclass(frozen=True)
class Operation:
    type: str
    valeurs: MappingProxyType

    def __post_init__(self):
        object.__setattr__(self, "valeurs", MappingProxyType(dict(self.valeurs)))

    @classmethod
    def depuis_dict(cls, document: dict) -> "Operation":
        if not isinstance(document, dict):
            raise ContratInvalide("opération : objet attendu")
        if set(document) - {"type", "valeurs"}:
            raise ContratInvalide("opération : champs inattendus")
        type_ = document.get("type")
        valeurs = document.get("valeurs") or {}
        if not isinstance(type_, str) or not type_:
            raise ContratInvalide("opération/type : texte attendu")
        if not isinstance(valeurs, dict):
            raise ContratInvalide("opération/valeurs : objet attendu")
        return cls(type_, valeurs)


@dataclass(frozen=True)
class Diff:
    changements: tuple[Explication, ...]
    ajoutees: tuple[str, ...]
    retirees: tuple[str, ...]
    tronque: bool

    def vers_dict(self) -> dict:
        return {"changements": [valeur.vers_dict() for valeur in self.changements],
                "ajoutees": list(self.ajoutees), "retirees": list(self.retirees),
                "tronque": self.tronque}


@dataclass(frozen=True)
class Simulation:
    revision: int
    version_moteur: str
    projection: MappingProxyType
    diff: Diff
    diagnostics: tuple[dict, ...]
    alertes: tuple[Alerte, ...]
    condensat: str
    plan: Plan

    def __post_init__(self):
        object.__setattr__(self, "projection", MappingProxyType(dict(self.projection)))

    def vers_dict(self) -> dict:
        return {"revision": self.revision, "engine_version": self.version_moteur,
                "preview_sha256": self.condensat,
                "projection": dict(self.projection),
                "diff": self.diff.vers_dict(),
                "diagnostics": [dict(valeur) for valeur in self.diagnostics],
                "alertes": [valeur.vers_dict() for valeur in self.alertes]}


class _Etat:
    """Copie de travail : rien de l'instantané d'entrée n'est modifié."""

    def __init__(self, instantane: Instantane):
        self.projet = instantane.projet
        self.revision = instantane.revision
        self.version_moteur = instantane.version_moteur
        self.calendrier = instantane.calendrier
        self.taches = {tache.cle: tache for tache in instantane.taches}
        self.liens = list(instantane.liens)
        self.ressources = {valeur.cle: valeur for valeur in instantane.ressources}
        self.affectations = list(instantane.affectations)
        self.absences = list(instantane.absences)

    def instantane(self) -> Instantane:
        return Instantane(projet=self.projet, calendrier=self.calendrier,
                          taches=tuple(self.taches.values()), liens=tuple(self.liens),
                          ressources=tuple(self.ressources.values()),
                          affectations=tuple(self.affectations), absences=tuple(self.absences),
                          revision=self.revision,
                          version_moteur=self.version_moteur or MOTEUR)


def _tache(valeurs) -> Tache:
    if not isinstance(valeurs, dict):
        raise ContratInvalide("tâche : objet attendu")
    champs = set(valeurs)
    if "contrainte" in champs:
        contrainte = valeurs["contrainte"]
        if contrainte is not None and not isinstance(contrainte, dict):
            raise ContratInvalide("tâche/contrainte : objet attendu")
    if "cle" not in champs:
        raise ContratInvalide("tâche/cle : obligatoire")
    inconnus = champs - {"cle", "contrainte", *CHAMPS_TACHE}
    if inconnus:
        raise ContratInvalide(f"tâche : champs inconnus {sorted(inconnus)}")
    contrainte = valeurs.get("contrainte")
    return Tache(
        valeurs["cle"], valeurs.get("nom", valeurs["cle"]), type=valeurs.get("type", "tache"),
        duree=valeurs.get("duree", 1), parent=valeurs.get("parent"),
        contrainte=(Contrainte(contrainte.get("date", ""), contrainte.get("code", 0))
                    if contrainte else None),
        avancement=valeurs.get("avancement", 0), priorite=valeurs.get("priorite", "normale"),
        responsable=valeurs.get("responsable"), debut=valeurs.get("debut"),
        cout_manuel=valeurs.get("cout_manuel"), ordre=valeurs.get("ordre"))


def _reference(etat: _Etat, cle: str, genre: str) -> None:
    if not isinstance(cle, str) or not cle:
        raise ContratInvalide(f"{genre} : clé attendue")
    if genre == "tâche" and cle not in etat.taches:
        raise ContratInvalide(f"tâche {cle} inconnue")
    if genre == "ressource" and cle not in etat.ressources:
        raise ContratInvalide(f"ressource {cle} inconnue")


def _appliquer(etat: _Etat, operation: Operation) -> None:
    type_ = operation.type
    valeurs = dict(operation.valeurs)
    if type_ == "tache_creer":
        tache = _tache(valeurs)
        if tache.cle in etat.taches:
            raise ContratInvalide(f"tâche {tache.cle} : doublon")
        etat.taches[tache.cle] = tache
        return
    if type_ == "tache_modifier":
        cle = valeurs.get("cle")
        _reference(etat, cle, "tâche")
        inconnus = set(valeurs) - {"cle", "contrainte", *CHAMPS_TACHE}
        if inconnus:
            raise ContratInvalide(f"tâche {cle} : champs inconnus {sorted(inconnus)}")
        changes = {nom: valeur for nom, valeur in valeurs.items() if nom != "cle"}
        contrainte = changes.pop("contrainte", ...)
        courante = etat.taches[cle]
        if contrainte is not ...:
            if contrainte is None:
                courante = replace(courante, contrainte=None)
            elif not isinstance(contrainte, dict):
                raise ContratInvalide(f"tâche {cle}/contrainte : objet attendu")
            else:
                courante = replace(courante, contrainte=Contrainte(
                    contrainte.get("date", ""), contrainte.get("code", 0)))
        etat.taches[cle] = replace(courante, **changes) if changes else courante
        return
    if type_ == "tache_archiver":
        cles = valeurs.get("cles")
        if not isinstance(cles, list) or not cles or any(not isinstance(cle, str) for cle in cles):
            raise ContratInvalide("Sélectionnez les tâches à archiver.")
        archives = set(cles)
        for cle in archives:
            _reference(etat, cle, "tâche")
            if etat.taches[cle].type == "jalon":
                raise ContratInvalide("Archivez les jalons depuis les échéances du projet.")
        if any(t.parent in archives and t.cle not in archives for t in etat.taches.values()):
            raise ContratInvalide("Archivez le groupe avec ses tâches ou déplacez-les avant.")
        for cle in archives:
            del etat.taches[cle]
        etat.liens = [lien for lien in etat.liens if not {lien.predecesseur, lien.successeur} & archives]
        etat.affectations = [a for a in etat.affectations if a.tache not in archives]
        return
    if type_ == "tache_ordonner":
        ordre = valeurs.get("ordre")
        if not isinstance(ordre, list) or not ordre or any(not isinstance(cle, str) for cle in ordre):
            raise ContratInvalide("La liste des tâches à réordonner est invalide.")
        if len(ordre) != len(set(ordre)) or set(ordre) != {
            cle for cle, tache in etat.taches.items() if tache.type != "jalon"
        }:
            raise ContratInvalide("Le planning a changé. Rechargez la liste avant de la réordonner.")
        for rang, cle in enumerate(ordre):
            etat.taches[cle] = replace(etat.taches[cle], ordre=rang)
        return
    if type_ == "tache_deplacer":
        cle = valeurs.get("cle")
        _reference(etat, cle, "tâche")
        inconnus = set(valeurs) - {"cle", "parent"}
        if inconnus:
            raise ContratInvalide(f"tâche {cle} : champs inconnus {sorted(inconnus)}")
        parent = valeurs.get("parent")
        if parent is not None:
            _reference(etat, parent, "tâche")
        etat.taches[cle] = replace(etat.taches[cle], parent=parent)
        return
    if type_ == "ressource":
        action = valeurs.pop("action", None)
        if action not in ACTIONS:
            raise ContratInvalide("ressource/action : creer, modifier ou supprimer attendu")
        cle = valeurs.pop("cle", None)
        if action == "creer":
            if not cle or cle in etat.ressources:
                raise ContratInvalide(f"ressource {cle} : clé libre attendue")
            absences = valeurs.pop("absences", None)
            etat.ressources[cle] = _ressource(cle, valeurs)
            if absences:
                etat.absences.extend(
                    Absence(ressource=cle, debut=str(valeur.get("debut")), fin=str(valeur.get("fin")))
                    for valeur in absences
                )
        elif action == "modifier":
            _reference(etat, cle, "ressource")
            courante = etat.ressources[cle]
            absences = valeurs.pop("absences", None)
            fusion = {**courante.vers_dict(), **valeurs}
            fusion.pop("cle", None)
            etat.ressources[cle] = _ressource(cle, fusion)
            if absences is not None:
                etat.absences = [valeur for valeur in etat.absences if valeur.ressource != cle]
                etat.absences.extend(
                    Absence(ressource=cle, debut=str(valeur.get("debut")), fin=str(valeur.get("fin")))
                    for valeur in absences
                )
        else:
            _reference(etat, cle, "ressource")
            del etat.ressources[cle]
            etat.affectations = [valeur for valeur in etat.affectations
                                 if valeur.ressource != cle]
            etat.absences = [valeur for valeur in etat.absences if valeur.ressource != cle]
        return
    if type_ == "affectation":
        action = valeurs.pop("action", None)
        if action not in ("creer", "modifier", "supprimer"):
            raise ContratInvalide("affectation/action : creer, modifier ou supprimer attendu")
        tache = valeurs.get("tache")
        ressource = valeurs.get("ressource")
        _reference(etat, tache, "tâche")
        _reference(etat, ressource, "ressource")
        existante = next((valeur for valeur in etat.affectations
                          if valeur.tache == tache and valeur.ressource == ressource), None)
        if action == "modifier":
            if existante is None:
                raise ContratInvalide(f"affectation {tache}/{ressource} : inexistante")
            inconnus = set(valeurs) - {"tache", "ressource", "role", "charge", "responsable"}
            if inconnus:
                raise ContratInvalide(f"affectation : champs inconnus {sorted(inconnus)}")
            etat.affectations = [
                Affectation(tache, ressource,
                            role=valeurs.get("role", existante.role),
                            charge=valeurs.get("charge", existante.charge),
                            responsable=valeurs.get("responsable", existante.responsable))
                if valeur.tache == tache and valeur.ressource == ressource else valeur
                for valeur in etat.affectations
            ]
            return
        if action == "supprimer":
            if existante is None:
                raise ContratInvalide(f"affectation {tache}/{ressource} : inexistante")
            etat.affectations = [valeur for valeur in etat.affectations
                                 if not (valeur.tache == tache and valeur.ressource == ressource)]
            return
        if existante is not None:
            raise ContratInvalide(f"affectation {tache}/{ressource} : doublon")
        inconnus = set(valeurs) - {"tache", "ressource", "role", "charge", "responsable"}
        if inconnus:
            raise ContratInvalide(f"affectation : champs inconnus {sorted(inconnus)}")
        etat.affectations.append(Affectation(tache, ressource, role=valeurs.get("role"),
                                             charge=valeurs.get("charge", 100.0),
                                             responsable=valeurs.get("responsable", False)))
        return
    if type_ == "lien":
        action = valeurs.pop("action", None)
        if action not in ("creer", "supprimer"):
            raise ContratInvalide("lien/action : creer ou supprimer attendu")
        for champ in ("predecesseur", "successeur"):
            _reference(etat, valeurs.get(champ), "tâche")
        if valeurs["predecesseur"] == valeurs["successeur"]:
            raise ContratInvalide("lien : une tâche ne se lie pas à elle-même")
        existant = next((valeur for valeur in etat.liens
                         if valeur.predecesseur == valeurs["predecesseur"]
                         and valeur.successeur == valeurs["successeur"]), None)
        if action == "supprimer":
            if existant is None:
                raise ContratInvalide(
                    f"lien {valeurs['predecesseur']}->{valeurs['successeur']} : inexistant")
            etat.liens = [valeur for valeur in etat.liens if valeur is not existant]
            return
        if existant is not None:
            raise ContratInvalide(
                f"lien {valeurs['predecesseur']}->{valeurs['successeur']} : doublon")
        inconnus = set(valeurs) - {"predecesseur", "successeur", "type", "decalage", "fermete"}
        if inconnus:
            raise ContratInvalide(f"lien : champs inconnus {sorted(inconnus)}")
        etat.liens.append(Lien(valeurs["predecesseur"], valeurs["successeur"],
                               type=valeurs.get("type", 2), decalage=valeurs.get("decalage", 0),
                               fermete=valeurs.get("fermete", "forte")))
        return
    if type_ == "calendrier":
        inconnus = set(valeurs) - {"semaine", "feries"}
        if inconnus:
            raise ContratInvalide(f"calendrier : champs inconnus {sorted(inconnus)}")
        calendrier = Calendrier(tuple(valeurs.get("semaine") or (True,) * 5 + (False, False)),
                                tuple(valeurs.get("feries") or ()))
        CalendrierTravail.depuis_contrat(calendrier)
        etat.calendrier = calendrier
        return
    if type_ == "annulation":
        raise ContratInvalide("annulation : commande d'application, hors simulation")
    raise ContratInvalide(f"opération {type_!r} : type inconnu")


def _ressource(cle: str, valeurs) -> Ressource:
    inconnus = set(valeurs) - {"nom", "role", "courriel", "telephone", "taux", "active"}
    if type(valeurs.get("active", True)) is not bool:
        raise ContratInvalide("L’état de la ressource doit être actif ou archivé.")
    if inconnus:
        raise ContratInvalide(f"ressource {cle} : champs inconnus {sorted(inconnus)}")
    taux = valeurs.get("taux") or {}
    if isinstance(taux, dict):
        taux = tuple(taux.items())
    return Ressource(cle, str(valeurs.get("nom") or cle), role=valeurs.get("role"),
                     courriel=valeurs.get("courriel"), telephone=valeurs.get("telephone"),
                     taux=tuple(taux), active=valeurs.get("active", True))


def etat_apres(instantane: Instantane, operations) -> Instantane:
    """Instantané résultant d'opérations, sans révision publiée ni écriture.

    Sert aux scénarios qui ont besoin de relire les dates ou la charge d'arrivée :
    l'instantané reçu n'est pas modifié, la révision reste celle d'entrée.
    """
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("simulation : instantané du contrat attendu")
    operations = list(operations or ())
    if len(operations) > MAX_OPERATIONS:
        raise ContratInvalide(
            f"simulation : {MAX_OPERATIONS} opérations au plus, {len(operations)} reçues")
    etat = _Etat(instantane)
    for index, operation in enumerate(operations):
        if isinstance(operation, dict):
            operation = Operation.depuis_dict(operation)
        try:
            _appliquer(etat, operation)
        except ContratInvalide as erreur:
            raise ContratInvalide(f"opération {index + 1} : {erreur}") from None
    return etat.instantane()


def simuler(instantane: Instantane, operations) -> Simulation:
    """Applique les opérations en mémoire et rend le diff, sans rien écrire."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("simulation : instantané du contrat attendu")
    operations = list(operations or ())
    if len(operations) > MAX_OPERATIONS:
        raise ContratInvalide(
            f"simulation : {MAX_OPERATIONS} opérations au plus, {len(operations)} reçues")
    etat = _Etat(instantane)
    avant = calculer(instantane)
    for index, operation in enumerate(operations):
        if isinstance(operation, dict):
            operation = Operation.depuis_dict(operation)
        if not isinstance(operation, Operation):
            raise ContratInvalide(f"opération {index} : objet Operation attendu")
        try:
            _appliquer(etat, operation)
        except ContratInvalide as erreur:
            raise ContratInvalide(f"opération {index} ({operation.type}) : {erreur}") from None
    apres = calculer(etat.instantane())

    changements = list(comparer(avant, apres))
    champs = {"nom": "Titre", "avancement": "Avancement", "priorite": "Priorité",
              "parent": "Groupe parent", "ordre": "Position", "type": "Type"}
    anciennes = {tache.cle: tache for tache in avant.instantane.taches}
    noms = {tache.cle: tache.nom for tache in apres.instantane.taches}
    for tache in apres.instantane.taches:
        ancienne = anciennes.get(tache.cle)
        if ancienne is None:
            continue
        for champ, libelle in champs.items():
            initiale, finale = getattr(ancienne, champ), getattr(tache, champ)
            if initiale == finale:
                continue
            if champ == "parent":
                initiale, finale = noms.get(initiale), noms.get(finale)
            changements.append(Explication(tache.cle, libelle, "SAISIE", None,
                                           str(initiale) if initiale is not None else None,
                                           str(finale) if finale is not None else None,
                                           "Modification du planning"))
    tronque = len(changements) > MAX_CHANGEMENTS
    if tronque:
        changements = changements[:MAX_CHANGEMENTS]
    ajoutees = tuple(sorted(set(etat.taches) - {tache.cle for tache in instantane.taches}))
    retirees = tuple(sorted({tache.cle for tache in instantane.taches} - set(etat.taches)))
    diff = Diff(tuple(changements), ajoutees, retirees, tronque)
    diagnostics = tuple(valeur.vers_dict() for valeur in apres.diagnostics)
    alertes = tuple(Alerte(valeur.code, "avertissement", valeur.tache, valeur.message)
                    for valeur in apres.diagnostics)
    projection = apres.vers_projection("kiara")
    moteur = etat.instantane().version_moteur or MOTEUR
    charge = {"revision": instantane.revision, "moteur": moteur,
              "projection": projection, "etat": apres.instantane.empreinte(),
              "diff": diff.vers_dict(), "diagnostics": diagnostics}
    corps = json.dumps(charge, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    condensat = hashlib.sha256(corps.encode("utf-8")).hexdigest()
    simulation = Simulation(instantane.revision, moteur, projection, diff, diagnostics,
                            alertes, condensat, apres)
    taille = len(json.dumps(simulation.vers_dict(), sort_keys=True, separators=(",", ":"),
                            ensure_ascii=True))
    if taille > LIMITES["caracteres_json"]:
        raise ContratInvalide(
            f"simulation : résultat de {taille} caractères au-delà de la limite du contrat")
    return simulation
