"""Aperçus et annulation de l'éditeur Gantt sur un document local ouvert."""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json
from uuid import uuid4

import gantt_moteur

ANNULER = "annuler_local"


class RefusAtelier(Exception):
    def __init__(self, code, message, statut=400):
        super().__init__(message)
        self.code, self.message, self.statut = code, message, statut


@dataclass
class Historique:
    avant: dict | None = None
    identifiant: str | None = None
    revision: int = -1
    requetes: OrderedDict = field(default_factory=OrderedDict)


def historique(session):
    resultat = getattr(session, "_historique_edition", None)
    if resultat is None:
        resultat = session._historique_edition = Historique()
    return resultat


def _calculer(document):
    _, scheduler, _ = gantt_moteur._modules()
    return scheduler.calculer(gantt_moteur.instantane(document))


def _critique(plan):
    from app.services.gantt import critical_path
    return critical_path.analyser(plan).vers_dict()


def _reperes_jalons(plan):
    from app.services.gantt import explain
    return explain.reperes_jalons(plan)


def etat(session):
    plan = _calculer(session.document)
    hist = historique(session)
    return {
        "revision": session.version(), "engine_version": gantt_moteur.version(),
        "instantane": plan.instantane.vers_dict(), "projection": plan.vers_projection("kiara"),
        "diagnostics": [d.vers_dict() for d in plan.diagnostics],
        "chemin_critique": _critique(plan),
        **_reperes_jalons(plan),
        "annulation_disponible": hist.avant is not None and hist.revision == session.version(),
    }


def annulation(session):
    hist = historique(session)
    if hist.avant is None or hist.revision != session.version():
        raise RefusAtelier("aucune_annulation", "Aucune modification locale à annuler.", 409)
    return {
        "id": hist.identifiant, "revision": hist.revision,
        "operations": [{"type": ANNULER, "valeurs": {"id": hist.identifiant}}],
    }


def _empreinte(objet):
    return sha256(json.dumps(objet, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def _preparer(session, corps):
    domain, _, simulation = gantt_moteur._modules()
    revision = corps.get("expected_revision")
    if type(revision) is not int or revision != session.version():
        raise RefusAtelier("planning_modifie", "Le planning a changé. Actualisez l’aperçu.", 409)
    if session.modifie_dehors():
        raise RefusAtelier("fichier_modifie", "Le fichier a changé. Enregistrez une copie ou ouvrez la version sur disque.", 409)
    operations = corps["operations"]
    annule = any(operation.get("type") == ANNULER for operation in operations)
    try:
        if annule:
            annulation_disponible = annulation(session)
            if operations != annulation_disponible["operations"]:
                raise RefusAtelier("annulation_perimee", "Choisissez à nouveau la modification à annuler.", 409)
            plan = _calculer(historique(session).avant)
            avant = _calculer(session.document)
            modifications = [changement.vers_dict() for changement in simulation.comparer(avant, plan)]
            initiales = {t.cle: t for t in avant.instantane.taches}
            finales = {t.cle: t for t in plan.instantane.taches}
            for cle in sorted(initiales.keys() & finales.keys()):
                if initiales[cle].nom != finales[cle].nom:
                    modifications.append({
                        "tache": cle, "champ": "Titre", "cause": "SAISIE", "reference": None,
                        "avant": initiales[cle].nom, "apres": finales[cle].nom,
                        "message": "Rétablissement du titre précédent.",
                    })
            diff = {"changements": modifications[:simulation.MAX_CHANGEMENTS],
                    "ajoutees": sorted(finales.keys() - initiales.keys()),
                    "retirees": sorted(initiales.keys() - finales.keys()),
                    "tronque": len(modifications) > simulation.MAX_CHANGEMENTS}
            reponse = {"revision": revision, "engine_version": gantt_moteur.version(),
                       "projection": plan.vers_projection("kiara"), "diff": diff,
                       "preview_sha256": _empreinte([revision, operations, plan.instantane.empreinte()]),
                       "diagnostics": [d.vers_dict() for d in plan.diagnostics], "alertes": []}
        else:
            calcul = simulation.simuler(gantt_moteur.instantane(session.document), operations)
            plan, reponse = calcul.plan, calcul.vers_dict()
    except domain.ContratInvalide as erreur:
        raise RefusAtelier("modification_invalide", str(erreur), 422) from erreur
    reponse.update(preview_token=reponse["preview_sha256"],
                   taches=[t.vers_dict() for t in plan.instantane.taches],
                   taches_impactees=list(dict.fromkeys(c["tache"] for c in reponse["diff"]["changements"])),
                   chemin_critique=_critique(plan), **_reperes_jalons(plan))
    return plan, reponse, annule


def simuler(session, corps):
    return _preparer(session, corps)[1]


def appliquer(session, corps):
    cle = corps.get("request_id")
    if not isinstance(cle, str) or not 1 <= len(cle) <= 96:
        raise RefusAtelier("demande_invalide", "Relancez l’aperçu avant d’appliquer.")
    hist = historique(session)
    controle = _empreinte({nom: corps.get(nom) for nom in
                           ("expected_revision", "expected_preview_sha256", "engine_version", "operations")})
    if cle in hist.requetes:
        precedent, resultat = hist.requetes[cle]
        if controle != precedent:
            raise RefusAtelier("demande_modifiee", "Relancez l’aperçu pour cette modification.", 409)
        return resultat
    plan, apercu, annule = _preparer(session, corps)
    if (corps.get("expected_preview_sha256") != apercu["preview_sha256"]
            or corps.get("engine_version") != apercu["engine_version"]):
        raise RefusAtelier("apercu_perime", "Actualisez l’aperçu avant d’appliquer.", 409)
    if any(alerte["gravite"] == "bloquant" for alerte in apercu["alertes"]):
        raise RefusAtelier("modification_bloquee", "Corrigez les problèmes signalés dans l’aperçu.", 422)
    revision = session.version() + 1
    document = {**session.document, **plan.instantane.vers_dict(), "revision": revision,
                "ordonnance": True, "diagnostics": apercu["diagnostics"]}
    dates = {t["cle"]: t["fin_affichee"] for t in apercu["projection"]["taches"]}
    for tache in document["taches"]:
        tache["fin_affichee"] = dates.get(tache["cle"])
    hist.avant = None if annule else deepcopy(session.document)
    hist.identifiant = None if annule else uuid4().hex
    hist.revision = revision
    session.document = document
    resultat = {"revision": revision, "engine_version": apercu["engine_version"],
                "changes": apercu["diff"], "request_id": cle}
    hist.requetes[cle] = (controle, resultat)
    if len(hist.requetes) > 16:
        hist.requetes.popitem(last=False)
    return resultat
