"""Import complet d'un .gan : aperçu, opérations et application (carte GAN-D11).

Le service transforme un fichier `.gan` téléversé en aperçu sélectionnable, puis
en opérations du moteur (`tache_creer`, `tache_modifier`, `ressource`,
`affectation`, `lien`) que la transaction
commune de C13 applique. Il n'écrit jamais la base lui-même : l'aperçu ne mute
rien, et l'application passe par `apply.appliquer`.

Bornes : la taille du fichier est contrôlée avant lecture, le nombre
d'opérations aussi. Les décisions de rapprochement restent explicites — un
remplacement d'ensemble est proposé avec `decision_requise`, jamais décidé ici.
"""
from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping
from uuid import NAMESPACE_URL, uuid5

from ..domain import Instantane
from .mapping import Proposition, proposer
from .profiles import LIMITE_OCTETS
from .reader import DocumentImporte, lire_document_importe

#: Nombre maximal d'opérations produites par un import.
MAX_OPERATIONS = 200

#: Mode par défaut, le plus prudent.
MODE_DEFAUT = "fusion"


class ImportRefuse(ValueError):
    """Import refusé avant toute écriture."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Apercu:
    """Aperçu d'import : empreinte, rapprochement, opérations, constats, rapport."""

    empreinte: str
    taille: int
    mode: str
    proposition: Proposition
    operations: tuple[dict, ...]
    constats: tuple[dict, ...]
    cardinalites: Mapping[str, int]
    decision_requise: bool
    rapport: tuple[str, ...]

    def vers_dict(self) -> dict[str, Any]:
        return {
            "empreinte": self.empreinte,
            "taille": self.taille,
            "mode": self.mode,
            "proposition": self.proposition.vers_dict(),
            "operations": [dict(operation) for operation in self.operations],
            "constats": [dict(constat) for constat in self.constats],
            "cardinalites": dict(self.cardinalites),
            "decision_requise": self.decision_requise,
            "rapport": list(self.rapport),
        }


def lire_contenu(contenu: bytes) -> DocumentImporte:
    """Lire un `.gan` reçu en mémoire, par un fichier temporaire borné puis effacé."""
    if not contenu:
        raise ImportRefuse("fichier_vide", "aucun octet reçu")
    if len(contenu) > LIMITE_OCTETS:
        raise ImportRefuse(
            "fichier_trop_gros",
            f"{LIMITE_OCTETS} octets au plus, {len(contenu)} reçus",
        )
    with tempfile.TemporaryDirectory() as dossier:
        fichier = Path(dossier) / "import.gan"
        fichier.write_bytes(contenu)
        return lire_document_importe(fichier)


def construire_operations(
    document: DocumentImporte,
    proposition: Proposition,
    *,
    existant: Instantane | None = None,
    parent: str | None = None,
    limite_operations: int | None = None,
) -> tuple[tuple[dict, ...], tuple[str, ...]]:
    """Traduire un rapprochement en opérations du moteur.

    L'ordre suit les dépendances du contrat : tâches (parents d'abord), puis
    ressources avec leurs absences, puis affectations, puis liens. Le mode
    `dates_seules` ne produit que des modifications de dates : ni création, ni
    structure, ni personne.
    """
    rapport: list[str] = []
    operations: list[dict] = []
    limite_operations = MAX_OPERATIONS if limite_operations is None else limite_operations
    if document.baselines is not None and document.baselines.baselines:
        rapport.append(
            f"{len(document.baselines.baselines)} baseline(s) lue(s) dans le fichier, "
            "non importée(s): le moteur ne reçoit pas encore les instants datés"
        )
    taches = document.taches.taches if document.taches is not None else ()
    if not proposition.dates_seules:
        annexes = sum(bool(tache.notes or tache.couleur or tache.champs) for tache in taches)
        if annexes:
            rapport.append(f"{annexes} tâche(s) ont des notes, couleurs ou propriétés conservées dans le fichier source.")
        if any(tache.jalon and tache.troisieme_date for tache in taches):
            rapport.append("Les dates de contrainte de jalons restent dans le fichier source.")
    par_id = {tache.id: tache for tache in taches}
    enfants = {tache.parent for tache in taches if tache.parent}
    # Les jalons lus dans le fichier restent dans le format, mais un projet ne
    # les reçoit plus par l'import : ils se gèrent depuis les échéances du
    # projet. Les ignorer ici garde toutes les tâches du fichier.
    jalons_ignores = {tache.id for tache in taches if tache.jalon}
    if jalons_ignores:
        rapport.append(f"{len(jalons_ignores)} jalon(s) non importé(s): les jalons du projet "
                       "se gèrent depuis les échéances du projet")

    taches_existantes = {t.cle: t for t in existant.taches} if existant else {}
    premier_ordre = max((t.ordre for t in taches_existantes.values() if t.ordre is not None),
                        default=len(taches_existantes) - 1) + 1
    ordres = {tache.id: premier_ordre + rang for rang, tache in enumerate(taches)}
    liens_existants = {
        (lien.predecesseur, lien.successeur): lien for lien in existant.liens
    } if existant else {}
    affectations_existantes = {
        (a.tache, a.ressource): a for a in existant.affectations
    } if existant else {}

    def cle(tache: Any) -> str:
        if tache.uid:
            return tache.uid
        if existant is not None:
            return str(uuid5(NAMESPACE_URL, f"kiara:{existant.projet.cle}:gan-tache:{tache.id}"))
        return f"gan-{tache.id}"

    def cle_ressource(ressource: Any) -> str:
        if existant is not None:
            return str(uuid5(NAMESPACE_URL, f"kiara:{existant.projet.cle}:gan-ressource:{ressource.id}"))
        return f"gan-res-{ressource.id}"

    def ajouter(operation: dict) -> None:
        if len(operations) >= limite_operations:
            raise ImportRefuse(
                "trop_d_operations",
                f"{limite_operations} opérations au plus; le fichier en demande davantage",
            )
        operations.append(operation)

    # -- tâches, parents d'abord ------------------------------------------------
    cle_par_tache: dict[str, str] = {}
    decisions = [item for item in proposition.correspondances if item.genre == "tache"]
    ordonnees = sorted(zip(taches, decisions), key=lambda paire: (paire[0].niveau, paire[0].id))
    for tache, item in ordonnees:
        if tache.jalon:
            continue
        groupes = tache.id in enfants
        if item.action == "cree":
            if not groupes and (tache.debut is None or tache.duree is None):
                rapport.append(f"tâche {tache.id} non créée: date ou durée absente")
                continue
            valeurs: dict[str, Any] = {
                "cle": cle(tache),
                "nom": tache.nom,
                "type": "groupe" if groupes else "tache",
                "duree": 0 if groupes else tache.duree,
            }
            valeurs["ordre"] = ordres[tache.id]
            if tache.debut is not None:
                valeurs["debut"] = tache.debut.isoformat()
            if tache.avancement:
                valeurs["avancement"] = tache.avancement
            if tache.troisieme_date is not None and tache.contrainte in {0, 1, 2, 3}:
                valeurs["contrainte"] = {"code": tache.contrainte, "date": tache.troisieme_date.isoformat()}
            if tache.parent is not None and tache.parent in jalons_ignores:
                rapport.append(f"tâche {tache.id} replacée à la racine: son groupe parent "
                               "est un jalon non importé")
            elif tache.parent is not None and tache.parent in par_id:
                valeurs["parent"] = cle_par_tache.get(tache.parent) or cle(par_id[tache.parent])
            elif proposition.mode == "sous_planning" and parent:
                valeurs["parent"] = parent
            cle_par_tache[tache.id] = valeurs["cle"]
            ajouter({"type": "tache_creer", "valeurs": valeurs})
        elif item.action == "apparie" and item.cle is not None:
            cle_par_tache[tache.id] = item.cle
            valeurs = {"cle": item.cle}
            courante = taches_existantes.get(item.cle)
            if not groupes and (courante is None or courante.type != "groupe"):
                if tache.debut is not None:
                    valeurs["debut"] = tache.debut.isoformat()
                if tache.duree is not None:
                    valeurs["duree"] = tache.duree
            if not proposition.dates_seules:
                valeurs.update(nom=tache.nom, avancement=tache.avancement or 0)
                if tache.troisieme_date is not None and tache.contrainte in {0, 1, 2, 3}:
                    valeurs["contrainte"] = {"code": tache.contrainte, "date": tache.troisieme_date.isoformat()}
                if tache.parent is None or tache.parent in cle_par_tache:
                    valeurs["parent"] = cle_par_tache.get(tache.parent)
            if courante is not None:
                valeurs = {
                    champ: valeur for champ, valeur in valeurs.items()
                    if champ == "cle" or courante.vers_dict().get(champ) != valeur
                }
            if len(valeurs) > 1:
                ajouter({"type": "tache_modifier", "valeurs": valeurs})

    ressources = document.ressources
    if proposition.dates_seules:
        return tuple(operations), tuple(rapport)

    # -- calendrier du fichier --------------------------------------------------
    if document.calendrier is not None:
        semaine = [bool(jour) for jour in document.calendrier.semaine.jours]
        feries = [jour.isoformat() for jour in document.calendrier.feries]
        if semaine != [True] * 5 + [False] * 2 or feries:
            operations.insert(0, {"type": "calendrier",
                                  "valeurs": {"semaine": semaine, "feries": feries}})

    # -- ressources, avec leurs absences ----------------------------------------
    cle_par_ressource: dict[str, str] = {}
    decisions_ressources = [item for item in proposition.correspondances
                            if item.genre == "ressource"]
    for ressource, item in zip(ressources.ressources if ressources is not None else (),
                               decisions_ressources):
        if item.action == "apparie" and item.cle is not None:
            cle_par_ressource[ressource.id] = item.cle
        elif item.action == "cree":
            cle_par_ressource[ressource.id] = cle_ressource(ressource)
        else:
            continue
        valeurs = {"nom": ressource.nom}
        role = ressources.role(ressource.role_id) if ressources is not None else None
        if role is not None:
            valeurs["role"] = role.nom
        if ressource.contacts:
            if "@" in ressource.contacts:
                valeurs["courriel"] = ressource.contacts
            else:
                rapport.append(f"ressource {ressource.nom}: contacts non repris, "
                               "ce n'est pas une adresse")
        if ressource.telephone:
            valeurs["telephone"] = ressource.telephone
        if ressource.taux_detail:
            valeurs["taux"] = dict(ressource.taux_detail)
        elif ressource.taux is not None:
            valeurs["taux"] = {"standard": ressource.taux}
        absences = [{"debut": absence.debut.isoformat(), "fin": absence.fin.isoformat()}
                    for absence in (ressources.absences_de(ressource.id)
                                    if ressources is not None else ())]
        if absences:
            valeurs["absences"] = absences
        if item.action == "cree":
            ajouter({"type": "ressource", "valeurs": {"action": "creer",
                                                      "cle": cle_par_ressource[ressource.id],
                                                      **valeurs}})
        else:
            ajouter({"type": "ressource", "valeurs": {"action": "modifier",
                                                      "cle": cle_par_ressource[ressource.id],
                                                      **valeurs}})

    # -- affectations ------------------------------------------------------------
    for affectation in ressources.affectations if ressources is not None else ():
        tache_cle = cle_par_tache.get(affectation.tache_id)
        ressource_cle = cle_par_ressource.get(affectation.ressource_id)
        if tache_cle is None or ressource_cle is None:
            rapport.append(f"affectation {affectation.tache_id}/{affectation.ressource_id} "
                           "ignorée: tâche ou ressource hors import")
            continue
        valeurs = {"tache": tache_cle, "ressource": ressource_cle,
                   "charge": affectation.charge,
                   "responsable": affectation.responsable}
        role = ressources.role(affectation.role_id) if ressources is not None else None
        if role is not None:
            valeurs["role"] = role.nom
        action = "modifier" if (tache_cle, ressource_cle) in affectations_existantes else "creer"
        ajouter({"type": "affectation", "valeurs": {"action": action, **valeurs}})

    # -- liens -------------------------------------------------------------------
    liens = document.liens.resolus if document.liens is not None else ()
    for lien in liens:
        source = cle_par_tache.get(lien.source)
        cible = cle_par_tache.get(lien.cible)
        if source is None or cible is None:
            rapport.append(f"lien {lien.source}->{lien.cible} ignoré: "
                           "tâche hors import")
            continue
        actuel = liens_existants.get((source, cible))
        fut = {"predecesseur": source, "successeur": cible,
               "type": lien.type, "decalage": lien.difference,
               "fermete": "souple" if lien.souple else "forte"}
        if actuel and actuel.vers_dict() == fut:
            continue
        if actuel:
            ajouter({"type": "lien", "valeurs": {"action": "supprimer",
                    "predecesseur": source, "successeur": cible}})
        ajouter({"type": "lien", "valeurs": {"action": "creer", **fut}})
    return tuple(operations), tuple(rapport)

def apercu_import(
    contenu: bytes,
    *,
    mode: str = MODE_DEFAUT,
    connues: Iterable[Any] = (),
    origine: Mapping[str, str] | None = None,
    projet: str = "",
    document: DocumentImporte | None = None,
    existant: Instantane | None = None,
    parent: str | None = None,
) -> Apercu:
    """Préparer un import : bornes, rapprochement, opérations, constats."""
    lu = document if document is not None else lire_contenu(contenu)
    proposition = proposer(lu, mode=mode, connues=connues, origine=origine, projet=projet)
    operations, rapport = construire_operations(lu, proposition, existant=existant, parent=parent)
    return Apercu(
        empreinte=hashlib.sha256(contenu).hexdigest() if contenu else lu.empreinte,
        taille=len(contenu),
        mode=mode,
        proposition=proposition,
        operations=operations,
        constats=tuple(constat.vers_dict() for constat in lu.constats),
        cardinalites=dict(lu.cardinalites),
        decision_requise=proposition.decision_requise,
        rapport=rapport,
    )
