"""Impact d'un lot Gantt pour l'autonomie de projet (lot 4).

`preview` relit l'état planifié du projet par `gantt.legacy.instantane_projet`,
applique les opérations en mémoire avec `gantt.simulation.simuler` et rend
l'instantané d'entrée, la simulation et un impact JSON destiné à l'autonomie.

L'impact est exposable tel quel : il ne contient ni coût (`taux`, `cout_manuel`)
ni coordonnées de ressource (`courriel`, `telephone`). Il décrit le diff des
tâches — dates avant/après et écarts —, le diff des marges, et les liens et
affectations ajoutés, retirés ou modifiés. Aucun jalon projet n'est lu : la
section `jalons` reste vide pour les appelants qui lisent encore ce champ.

Le détail est complet jusqu'à `GARDE` lignes par section ; au-delà, `tronque`
le signale et les comptes totaux restent exacts. Rien n'est écrit en base :
la relance des mêmes opérations rend le même condensat, et la validation
métier des opérations appartient à l'appelant.
"""
from __future__ import annotations

from datetime import date

from .gantt import critical_path, legacy, simulation
from .gantt.domain import Instantane
from .gantt.scheduler import calculer
from .gantt.simulation import Simulation

#: Nombre de lignes détaillées conservées par section de l'impact.
GARDE = 500


def preview(db, project_id: str, operations) -> tuple[Instantane, Simulation, dict]:
    """Simule un lot et rend l'état d'entrée, la simulation et l'impact exposable."""
    instantane = legacy.instantane_projet(db, project_id)
    resultat = simulation.simuler(instantane, operations)
    return instantane, resultat, _impact(project_id, instantane, resultat)


def _rang(cle: str) -> tuple:
    """Tri stable aligné sur la projection : préfixe puis rang numérique."""
    prefixe, _, reste = str(cle).partition(":")
    try:
        return (prefixe, 0, int(reste), "")
    except ValueError:
        return (prefixe, 1, 0, reste)


def _dates(plan) -> dict:
    """Dates calculées par tâche, réduites à ce qui est exposable."""
    sortie = {}
    for cle, valeur in plan.intervalles.items():
        sortie[cle] = {"debut": valeur.debut.isoformat() if valeur.debut else None,
                       "fin": valeur.fin_affichee.isoformat() if valeur.fin_affichee else None,
                       "jalon": valeur.jalon}
    return sortie


def _ecart(avant: dict | None, apres: dict | None) -> int | None:
    """Écart civil entre deux fins ; None si l'une des dates manque."""
    if not avant or not apres:
        return None
    gauche = avant.get("fin") or avant.get("debut")
    droite = apres.get("fin") or apres.get("debut")
    if not gauche or not droite:
        return None
    try:
        return (date.fromisoformat(droite) - date.fromisoformat(gauche)).days
    except ValueError:
        return None


def _lisible(valeur: dict | None) -> dict | None:
    if valeur is None:
        return None
    return {"debut": valeur["debut"], "fin": valeur["fin"]}


def _diff_dates(avant: dict, apres: dict, noms: dict) -> list[dict]:
    lignes = []
    for cle in sorted(set(avant) | set(apres), key=_rang):
        gauche, droite = avant.get(cle), apres.get(cle)
        if gauche == droite:
            continue
        lignes.append({"cle": cle, "nom": noms.get(cle, cle),
                       "type": "jalon" if (gauche or droite or {}).get("jalon") else "tache",
                       "avant": _lisible(gauche), "apres": _lisible(droite),
                       "ecart_jours": _ecart(gauche, droite)})
    return lignes


def _marge_lisible(marge) -> dict | None:
    if marge is None:
        return None
    return {"debut_tardif": marge.debut_tardif, "fin_tardive": marge.fin_tardive,
            "marge_totale": marge.marge_totale, "marge_libre": marge.marge_libre,
            "critique": marge.critique}


def _diff_marges(avant: dict, apres: dict, noms: dict) -> list[dict]:
    lignes = []
    for cle in sorted(set(avant) | set(apres), key=_rang):
        gauche, droite = _marge_lisible(avant.get(cle)), _marge_lisible(apres.get(cle))
        if gauche == droite:
            continue
        ecart = (droite["marge_totale"] - gauche["marge_totale"]
                 if gauche and droite else None)
        lignes.append({"cle": cle, "nom": noms.get(cle, cle), "avant": gauche,
                       "apres": droite, "ecart_marge_totale": ecart})
    return lignes


def _cles_liens(instantane: Instantane) -> dict:
    return {(lien.predecesseur, lien.successeur, lien.type, lien.decalage, lien.fermete): lien
            for lien in instantane.liens}


def _diff_liens(avant: Instantane, apres: Instantane) -> dict:
    gauche, droite = _cles_liens(avant), _cles_liens(apres)
    ajoutes = [droite[cle].vers_dict() for cle in sorted(set(droite) - set(gauche))]
    retires = [gauche[cle].vers_dict() for cle in sorted(set(gauche) - set(droite))]
    return _section_diff(ajoutes, retires)


def _affectation_lisible(affectation, noms: dict) -> dict:
    return {"tache": affectation.tache, "ressource": affectation.ressource,
            "ressource_nom": noms.get(affectation.ressource, affectation.ressource),
            "role": affectation.role, "charge": affectation.charge,
            "responsable": affectation.responsable}


def _cles_affectations(instantane: Instantane) -> dict:
    return {(affectation.tache, affectation.ressource): affectation
            for affectation in instantane.affectations}


def _diff_affectations(avant: Instantane, apres: Instantane, noms: dict) -> dict:
    gauche, droite = _cles_affectations(avant), _cles_affectations(apres)
    ajoutees = [_affectation_lisible(droite[cle], noms)
                for cle in sorted(set(droite) - set(gauche))]
    retirees = [_affectation_lisible(gauche[cle], noms)
                for cle in sorted(set(gauche) - set(droite))]
    modifiees = []
    for cle in sorted(set(gauche) & set(droite)):
        avant_dict = _affectation_lisible(gauche[cle], noms)
        apres_dict = _affectation_lisible(droite[cle], noms)
        if avant_dict != apres_dict:
            modifiees.append({"tache": cle[0], "ressource": cle[1],
                              "ressource_nom": apres_dict["ressource_nom"],
                              "avant": avant_dict, "apres": apres_dict})
    return _section_diff(ajoutees, retirees, modifiees)


def _section(lignes: list[dict]) -> dict:
    return {"lignes": lignes[:GARDE], "total": len(lignes), "tronque": len(lignes) > GARDE}


def _section_diff(ajoutees: list[dict], retirees: list[dict],
                  modifiees: list[dict] | None = None) -> dict:
    section = {"ajoutees": ajoutees[:GARDE], "retirees": retirees[:GARDE],
               "total_ajoutees": len(ajoutees), "total_retirees": len(retirees),
               "tronque": len(ajoutees) > GARDE or len(retirees) > GARDE}
    if modifiees is not None:
        section["modifiees"] = modifiees[:GARDE]
        section["total_modifiees"] = len(modifiees)
        section["tronque"] = section["tronque"] or len(modifiees) > GARDE
    return section


def _task_fields(instantane):
    fields = ("nom", "type", "duree", "parent", "debut", "priorite", "responsable", "avancement", "contrainte", "ordre")
    return {task.cle: {key: value for key, value in task.vers_dict().items() if key in fields}
            for task in instantane.taches}


def _impact(project_id: str, instantane: Instantane, resultat: Simulation) -> dict:
    avant_plan = calculer(instantane)
    apres_instantane = resultat.plan.instantane
    noms = {tache.cle: tache.nom for tache in instantane.taches}
    noms.update({tache.cle: tache.nom for tache in apres_instantane.taches})
    noms_ressources = {ressource.cle: ressource.nom for ressource in instantane.ressources}
    noms_ressources.update({ressource.cle: ressource.nom
                            for ressource in apres_instantane.ressources})
    taches = _section(_diff_dates(_dates(avant_plan), _dates(resultat.plan), noms))
    marges = _section(_diff_marges(critical_path.analyser(avant_plan).marges,
                                   critical_path.analyser(resultat.plan).marges, noms))
    liens = _diff_liens(instantane, apres_instantane)
    affectations = _diff_affectations(instantane, apres_instantane, noms_ressources)
    jalons = _section([])
    before, after = _task_fields(instantane), _task_fields(apres_instantane)
    structure = _section([{"cle": key, "avant": before.get(key), "apres": after.get(key)}
                          for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)])
    tronque = any(section["tronque"] for section in
                  (taches, marges, liens, affectations, jalons, structure))
    return {"projet": project_id, "revision": instantane.revision,
            "engine_version": resultat.version_moteur,
            "preview_sha256": resultat.condensat, "limite_detail": GARDE,
            "tronque": tronque, "taches": taches, "marges": marges, "liens": liens,
            "affectations": affectations, "jalons": jalons, "structure": structure,
            "diagnostics": [dict(valeur) for valeur in resultat.diagnostics],
            "alertes": [alerte.vers_dict() for alerte in resultat.alertes]}
