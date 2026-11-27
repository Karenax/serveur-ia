"""Moteur de calcul embarqué pour le planning local (GAN-G13).

Le relais Kiara embarque le moteur du serveur plutôt que d'en tenir une copie :
une seule source de calcul, donc les mêmes dates et les mêmes motifs hors ligne
que sur le serveur. Ce module fait le pont — il trouve les modules, traduit le
document local vers le contrat B02 et rend les dates calculées.

Il ne réimplémente rien : `domain.py` et `scheduler.py` restent la référence.
Le document local porte `ordonnance: false` tant que ce calcul n'a pas tourné ;
un écran ne doit donc pas présenter ses dates comme un ordonnancement.

Les modules sont d'abord importés tels quels : c'est la forme que prend
l'exécutable, où PyInstaller les embarque dans son archive. À défaut, ils sont
cherchés, dans cet ordre :

1. `KIARA_MOTEUR_GANTT`, un dossier qui contient `app/services/gantt/` ;
2. le dossier livré avec l'exécutable par PyInstaller (`_MEIPASS/moteur-gantt`) ;
3. l'arbre de développement, deux niveaux au-dessus de ce fichier.

Sans modules, `MoteurIndisponible` le dit. L'appelant garde alors son calcul de
durée et l'annonce, plutôt que de faire croire à un ordonnancement.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

#: Champs d'une tâche acceptés par le contrat B02.
CHAMPS_TACHE = frozenset({
    "cle", "nom", "type", "duree", "parent", "contrainte", "avancement", "priorite",
    "responsable", "debut", "debut_observe", "fin_observee", "cout_manuel", "ordre",
})
#: Champs d'un lien acceptés par le contrat B02.
CHAMPS_LIEN = frozenset({"predecesseur", "successeur", "type", "decalage", "fermete"})

VARIANTE = "local"


class MoteurIndisponible(RuntimeError):
    """Le moteur embarqué n'est pas là : le calcul complet n'est pas possible."""


class RefusMoteur(Exception):
    """Refus nommé du moteur, avec un code lisible par l'écran."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def racines() -> list[Path]:
    """Dossiers candidats, du plus explicite au plus implicite."""
    candidats: list[Path] = []
    declare = os.environ.get("KIARA_MOTEUR_GANTT")
    if declare:
        candidats.append(Path(declare))
    livre = getattr(sys, "_MEIPASS", None)
    if livre:
        candidats.append(Path(livre) / "moteur-gantt")
    candidats.append(Path(__file__).resolve().parents[1] / "agent" / "backend")
    return candidats


def _modules():
    """Importe `domain`, `scheduler` et `simulation`, ou dit ce qui manque.

    L'import direct sert l'exécutable : PyInstaller embarque les modules dans son
    archive, sans fichier source à retrouver. La recherche de dossier sert l'arbre
    de développement et une livraison qui poserait les sources à côté.
    """
    try:
        from app.services.gantt import domain, scheduler, simulation
    except ImportError:
        pass
    else:
        return domain, scheduler, simulation
    for racine in racines():
        if not (racine / "app" / "services" / "gantt" / "domain.py").is_file():
            continue
        if str(racine) not in sys.path:
            sys.path.insert(0, str(racine))
        try:
            from app.services.gantt import domain, scheduler, simulation
        except Exception as erreur:  # pragma: no cover - dépend de l'installation
            raise MoteurIndisponible(f"moteur illisible dans {racine} : {erreur}") from erreur
        return domain, scheduler, simulation
    raise MoteurIndisponible(
        "moteur absent : aucun dossier app/services/gantt trouvé "
        f"(essayé {', '.join(str(racine) for racine in racines())})"
    )


def disponible() -> bool:
    """Vrai quand le moteur embarqué peut calculer."""
    try:
        _modules()
    except MoteurIndisponible:
        return False
    return True


def version() -> str:
    """Version du moteur embarqué, pour la marquer dans le document."""
    try:
        _, _, simulation = _modules()
    except MoteurIndisponible:
        return "local-0"
    return str(simulation.MOTEUR)


def _charge(document: dict, domain) -> dict:
    """Document local ramené au contrat B02, sans champ inconnu."""
    format_ = document.get("format")
    if format_ != domain.CONTRAT:
        raise RefusMoteur("format_inconnu", f"format {format_!r} au lieu de {domain.CONTRAT!r}")
    taches = []
    for brut in document.get("taches") or ():
        if not isinstance(brut, dict):
            raise RefusMoteur("tache_invalide", "une tâche doit être un objet")
        tache = {cle: valeur for cle, valeur in brut.items() if cle in CHAMPS_TACHE}
        if not tache.get("cle"):
            raise RefusMoteur("cle_absente", "une tâche doit porter une clé")
        tache.setdefault("nom", str(tache["cle"]))
        taches.append(tache)
    liens = []
    for brut in document.get("liens") or ():
        if not isinstance(brut, dict):
            raise RefusMoteur("lien_invalide", "un lien doit être un objet")
        liens.append({cle: valeur for cle, valeur in brut.items() if cle in CHAMPS_LIEN})
    return {
        "format": format_,
        "projet": document.get("projet") or {"cle": "local", "nom": "Planning local"},
        "calendrier": document.get("calendrier") or {},
        "taches": taches,
        "liens": liens,
        "ressources": document.get("ressources") or [],
        "affectations": document.get("affectations") or [],
        "absences": document.get("absences") or [],
        "revision": int(document.get("revision") or 0),
        "version_moteur": str(document.get("version_moteur") or ""),
    }


def instantane(document: dict):
    """Instantané du contrat, relu et validé par le moteur."""
    domain, _, _ = _modules()
    try:
        return domain.Instantane.depuis_dict(_charge(document, domain))
    except domain.ContratInvalide as erreur:
        raise RefusMoteur("contrat_invalide", str(erreur)) from erreur


def lire_gan(chemin: Path) -> dict:
    """Convertit un planning natif vers le contrat du moteur et conserve son rapport."""
    domain, scheduler, simulation = _modules()
    from app.services.gantt.gan import import_service, mapping, reader, xml_input

    try:
        source = reader.lire_document_importe(chemin)
        proposition = mapping.proposer(source, mode="nouveau")
        if proposition.doublons or source.par_severite("erreur"):
            raise domain.ContratInvalide("Le fichier contient des objets en double ou invalides.")
        operations, rapport = import_service.construire_operations(
            source, proposition, limite_operations=domain.LIMITES["taches"] * 12,
        )
        nom = source.projet.nom if source.projet else ""
        projet = domain.Projet("local", nom or chemin.stem)
        resultat = domain.Instantane(projet=projet, version_moteur=simulation.MOTEUR)
        for debut in range(0, len(operations), simulation.MAX_OPERATIONS):
            resultat = simulation.etat_apres(resultat, operations[debut:debut + simulation.MAX_OPERATIONS])
        plan = scheduler.calculer(resultat)
    except (domain.ContratInvalide, xml_input.DocumentRefuse, import_service.ImportRefuse) as refus:
        raise RefusMoteur("gan_illisible", str(refus)) from refus
    sortie = plan.instantane.vers_dict()
    for tache in sortie["taches"]:
        intervalle = plan.intervalles.get(tache["cle"])
        tache["fin_affichee"] = intervalle.fin_affichee.isoformat() if intervalle else None
    sortie["ordonnance"] = True
    sortie["diagnostics"] = [diagnostic.vers_dict() for diagnostic in plan.diagnostics]
    sortie["rapport_gan"] = list(rapport) + [
        constat.message for constat in source.par_severite("avertissement")
    ]
    if source.extensions and source.cardinalites.get("extensions"):
        sortie["rapport_gan"].append("Certains réglages ou champs du fichier nécessitent de garder l’original.")
    return sortie


def ecrire_gan(document: dict) -> tuple[bytes, tuple[str, ...]]:
    """Produit les octets natifs avant toute écriture disque."""
    domain, scheduler, _ = _modules()
    from app.services.gantt.gan import export_service

    try:
        resultat = export_service.exporter(scheduler.calculer(instantane(document)).instantane)
    except domain.ContratInvalide as refus:
        raise RefusMoteur("gan_non_enregistrable", str(refus)) from refus
    return resultat.contenu, resultat.rapport


def ordonnancer(document: dict) -> dict:
    """Dates calculées par le moteur, avec leurs diagnostics.

    Rien n'est écrit : l'appelant décide de reprendre ces dates dans son document.
    """
    _, scheduler, simulation = _modules()
    plan = scheduler.calculer(instantane(document))
    projection = plan.instantane.vers_projection(VARIANTE)
    return {
        "version_moteur": str(simulation.MOTEUR),
        "taches": {
            tache["cle"]: {
                "debut": tache["debut"],
                "duree": tache["duree"],
                "fin_affichee": tache["fin_affichee"],
                "jalon": tache["jalon"],
            }
            for tache in projection["taches"]
        },
        "diagnostics": [diagnostic.vers_dict() for diagnostic in plan.diagnostics],
        "ordre": list(plan.ordre),
    }
