"""Historique, annulation et récupération d'un planning (GAN-F10).

L'annulation d'une écriture publiée n'est pas un retour arrière magique : on
construit une **contre-opération** à partir des opérations enregistrées, puis on
vérifie qu'elle reste applicable sur l'état courant. Une tâche modifiée ou
supprimée depuis, une affectation créée entre-temps, une révision différente :
la contre-opération est refusée avec un motif nommé, jamais appliquée de force.

Le brouillon se conserve à part : il porte son opérateur, sa révision et son
horodatage. Un brouillon d'une autre révision est dit périmé plutôt que rejoué
sur un état qui n'est plus celui qu'il a vu.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .domain import ContratInvalide


def inverse_publication(avant, apres, operations, projection):
    """Inverse une édition réversible, à condition que sa révision soit encore active.

    Les jalons projet ne reçoivent plus d'écriture du diagramme : l'annulation ne
    produit donc aucune opération à leur sujet.
    """
    types = {op["type"] if isinstance(op, dict) else op.type for op in operations}
    if types - {"tache_modifier", "tache_deplacer", "tache_ordonner", "calendrier", "lien"}:
        return []
    cles = {t.cle: t for t in apres.taches}
    dates = {t["cle"]: t["debut"] for t in projection["taches"]}
    inverse = []
    if avant.calendrier != apres.calendrier:
        inverse.append({"type": "calendrier", "valeurs": {
            "semaine": list(avant.calendrier.semaine), "feries": list(avant.calendrier.feries),
        }})
    liens_avant = {(lien.predecesseur, lien.successeur): lien for lien in avant.liens}
    liens_apres = {(lien.predecesseur, lien.successeur): lien for lien in apres.liens}
    for cle, lien in liens_apres.items():
        if liens_avant.get(cle) != lien:
            inverse.append({"type": "lien", "valeurs": {
                "action": "supprimer", "predecesseur": cle[0], "successeur": cle[1],
            }})
    for tache in avant.taches:
        if tache.type == "jalon":
            continue
        initial = tache.vers_dict()
        final = cles[tache.cle].vers_dict()
        final["debut"] = dates.get(tache.cle)
        valeurs = {champ: initial.get(champ) for champ in initial.keys() | final.keys()
                   if initial.get(champ) != final.get(champ)}
        if valeurs:
            if "cout_manuel" in valeurs:
                return []
            inverse.append({"type": "tache_modifier", "valeurs": {"cle": tache.cle, **valeurs}})
    for cle, lien in liens_avant.items():
        if liens_apres.get(cle) != lien:
            inverse.append({"type": "lien", "valeurs": {"action": "creer", **lien.vers_dict()}})
    return inverse

ACTIONS_ANNULABLES = ("tache", "tache_deplacer", "affectation", "ressource", "lien", "calendrier")


@dataclass(frozen=True)
class Evenement:
    """Écriture publiée, telle qu'elle est relue dans l'historique."""

    identifiant: str
    acteur: str
    horodatage: str
    revision: int
    operations: tuple[dict, ...]
    causalite: str | None = None
    annule: str | None = None

    def vers_dict(self) -> dict:
        return {"identifiant": self.identifiant, "acteur": self.acteur,
                "horodatage": self.horodatage, "revision": self.revision,
                "operations": [dict(valeur) for valeur in self.operations],
                "causalite": self.causalite, "annule": self.annule}


@dataclass(frozen=True)
class ContreOperation:
    """Opérations inverses et refus éventuels."""

    operations: tuple[dict, ...]
    refus: tuple[str, ...] = ()

    @property
    def applicable(self) -> bool:
        return not self.refus

    def vers_dict(self) -> dict:
        return {"operations": [dict(valeur) for valeur in self.operations],
                "refus": list(self.refus), "applicable": self.applicable}


@dataclass(frozen=True)
class Brouillon:
    """Opérations en cours, rattachées à un opérateur et à une révision."""

    cle: str
    operateur: str
    revision: int
    horodatage: str
    operations: tuple[dict, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "operateur": self.operateur, "revision": self.revision,
                "horodatage": self.horodatage,
                "operations": [dict(valeur) for valeur in self.operations]}


def horodatage(maintenant: datetime | None = None) -> str:
    return (maintenant or datetime.now(timezone.utc)).isoformat(timespec="seconds")


def lire_evenements(donnees) -> tuple[Evenement, ...]:
    """Événements relus, triés du plus récent au plus ancien."""
    if not isinstance(donnees, (list, tuple)):
        raise ContratInvalide("historique : liste d'événements attendue")
    sortie = []
    for item in donnees:
        if not isinstance(item, dict):
            raise ContratInvalide("historique : événement attendu sous forme de dictionnaire")
        identifiant = item.get("identifiant") or item.get("id")
        if not identifiant:
            raise ContratInvalide("historique : événement sans identifiant")
        operations = item.get("operations") or ()
        if not isinstance(operations, (list, tuple)):
            raise ContratInvalide(f"historique {identifiant} : liste d'opérations attendue")
        sortie.append(Evenement(
            identifiant=str(identifiant),
            acteur=str(item.get("acteur") or "inconnu"),
            horodatage=str(item.get("horodatage") or ""),
            revision=int(item.get("revision") or 0),
            operations=tuple(dict(valeur) for valeur in operations),
            causalite=item.get("causalite"),
            annule=item.get("annule"),
        ))
    return tuple(sorted(sortie, key=lambda valeur: valeur.horodatage, reverse=True))


def _tache(instantane: dict, cle: str) -> dict | None:
    return next((valeur for valeur in instantane.get("taches", ()) or ()
                 if str(valeur.get("cle")) == cle), None)


def _affectation(instantane: dict, tache: str, ressource: str) -> dict | None:
    return next((valeur for valeur in instantane.get("affectations", ()) or ()
                 if str(valeur.get("tache")) == tache and str(valeur.get("ressource")) == ressource), None)


def inverser(evenement: Evenement, instantane: dict) -> ContreOperation:
    """Contre-opération d'un événement, vérifiée sur l'état courant."""
    if evenement.annule:
        raise ContratInvalide(f"historique {evenement.identifiant} : déjà annulé")
    operations: list[dict] = []
    refus: list[str] = []
    for operation in evenement.operations:
        type_ = operation.get("type")
        valeurs = dict(operation.get("valeurs") or {})
        action = valeurs.get("action")
        if type_ not in ACTIONS_ANNULABLES:
            refus.append(f"{type_ or 'opération'} : action non annulable")
            continue
        if type_ == "tache":
            cle = valeurs.get("task_id") or valeurs.get("cle")
            courante = _tache(instantane, str(cle))
            if action == "creer":
                if courante is None:
                    refus.append(f"tâche {cle} : déjà absente, rien à annuler")
                else:
                    operations.append({"type": "tache",
                                       "valeurs": {"action": "supprimer", "task_id": cle}})
            elif action == "supprimer":
                refus.append(f"tâche {cle} : suppression non reversible par l'historique")
            else:
                if courante is None:
                    refus.append(f"tâche {cle} : modifiée ou retirée depuis l'écriture")
                elif valeurs.get("avant") is None:
                    refus.append(f"tâche {cle} : état antérieur absent de l'historique")
                else:
                    operations.append({"type": "tache",
                                       "valeurs": {"action": "modifier", "task_id": cle,
                                                   **dict(valeurs["avant"])}})
            continue
        if type_ == "tache_deplacer":
            if valeurs.get("avant") is None:
                refus.append("déplacement : position antérieure absente")
            else:
                operations.append({"type": "tache_deplacer",
                                   "valeurs": {"task_id": valeurs.get("task_id"),
                                               **dict(valeurs["avant"])}})
            continue
        if type_ == "affectation":
            tache, ressource = str(valeurs.get("task_id")), str(valeurs.get("resource_id"))
            courante = _affectation(instantane, tache, ressource)
            if action == "creer":
                if courante is None:
                    refus.append(f"affectation {tache}/{ressource} : déjà retirée")
                else:
                    operations.append({"type": "affectation",
                                       "valeurs": {"action": "supprimer", "task_id": tache,
                                                   "resource_id": ressource}})
            elif action == "supprimer":
                if courante is not None:
                    refus.append(f"affectation {tache}/{ressource} : recréée depuis, conflit")
                elif valeurs.get("avant") is None:
                    refus.append(f"affectation {tache}/{ressource} : valeurs antérieures absentes")
                else:
                    operations.append({"type": "affectation",
                                       "valeurs": {"action": "creer", "task_id": tache,
                                                   "resource_id": ressource,
                                                   **dict(valeurs["avant"])}})
            else:
                if courante is None:
                    refus.append(f"affectation {tache}/{ressource} : retirée depuis")
                elif valeurs.get("avant") is None:
                    refus.append(f"affectation {tache}/{ressource} : valeurs antérieures absentes")
                else:
                    operations.append({"type": "affectation",
                                       "valeurs": {"action": "modifier", "task_id": tache,
                                                   "resource_id": ressource,
                                                   **dict(valeurs["avant"])}})
            continue
        if type_ == "lien":
            couples = {"predecesseur": valeurs.get("predecessor_id"),
                       "successeur": valeurs.get("successor_id")}
            if action == "creer":
                operations.append({"type": "lien",
                                   "valeurs": {"action": "supprimer", **couples}})
            else:
                operations.append({"type": "lien", "valeurs": {"action": "creer", **couples}})
            continue
        if type_ == "ressource":
            if action == "creer":
                operations.append({"type": "ressource",
                                   "valeurs": {"action": "supprimer",
                                               "cle": valeurs.get("resource_id")}})
            elif valeurs.get("avant") is None:
                refus.append(f"ressource {valeurs.get('resource_id')} : valeurs antérieures absentes")
            else:
                operations.append({"type": "ressource",
                                   "valeurs": {"action": "modifier",
                                               "cle": valeurs.get("resource_id"),
                                               **dict(valeurs["avant"])}})
            continue
        # calendrier : les valeurs antérieures suffisent à revenir en arrière
        if valeurs.get("avant") is None:
            refus.append("calendrier : valeurs antérieures absentes")
        else:
            operations.append({"type": "calendrier", "valeurs": dict(valeurs["avant"])})
    return ContreOperation(tuple(operations), tuple(refus))


def journal(evenements) -> tuple[dict, ...]:
    """Historique lisible : acteur, heure, effet et causalité."""
    sortie = []
    for evenement in lire_evenements([valeur.vers_dict() if isinstance(valeur, Evenement) else valeur
                                      for valeur in evenements]):
        sortie.append({
            "identifiant": evenement.identifiant,
            "acteur": evenement.acteur,
            "horodatage": evenement.horodatage,
            "revision": evenement.revision,
            "resume": ", ".join(f"{operation.get('type')}" for operation in evenement.operations),
            "causalite": evenement.causalite,
            "annule": evenement.annule,
        })
    return tuple(sortie)


def conserver_brouillon(operateur: str, revision: int, operations,
                        maintenant: datetime | None = None) -> Brouillon:
    if not operateur.strip():
        raise ContratInvalide("brouillon : opérateur obligatoire")
    return Brouillon(cle=f"brouillon-{operateur}-{revision}", operateur=operateur,
                     revision=int(revision), horodatage=horodatage(maintenant),
                     operations=tuple(dict(valeur) for valeur in operations))


def restaurer_brouillon(brouillon: Brouillon, revision_courante: int) -> Brouillon:
    """Brouillon prêt à reprendre, ou refus nommé s'il a vu une autre révision."""
    if brouillon.revision != revision_courante:
        raise ContratInvalide(
            f"brouillon {brouillon.cle} : périmé, écrit sur la révision "
            f"{brouillon.revision}, état courant en révision {revision_courante}")
    return brouillon
