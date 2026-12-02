"""Ordonnancement : appliquer contraintes et liens, propager, agréger (GAN-C07).

Le calcul suit un ordre unique : les enfants d'un groupe avant le groupe, un
prédécesseur avant son successeur, les clés en départage. Une tâche sans date et
sans borne reste sans date ; un lien dont le prédécesseur n'est pas daté ne
place rien et produit un diagnostic, il n'invente pas de date.

Politique d'arrêt : un cycle de liens, une boucle de groupes, une durée ou une
date illisible lèvent `ContratInvalide` avec le chemin fautif, et aucun plan
partiel n'est rendu. Les incohérences de données (prédécesseur sans date,
contradiction de contrainte, proposition souple) deviennent des diagnostics
nommés et laissent un plan calculable.

Un second calcul sur le plan produit rend exactement la même projection : les
groupes sortent avec leur durée d'enveloppe, les jalons avec une durée nulle,
les tâches avec leur début calculé.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, replace
from types import MappingProxyType

from . import summaries
from .calendar import CalendrierTravail
from .constraints import decider
from .dependencies import borne, contrainte
from .domain import ContratInvalide, Instantane
from .graph import Graphe, cycles, index, rang
from .intervals import Intervalle, diagnostics as diagnostics_intervalle, intervalle
from .summaries import Enveloppe


@dataclass(frozen=True)
class Diagnostic:
    code: str
    tache: str
    message: str

    def vers_dict(self) -> dict:
        return {"code": self.code, "tache": self.tache, "message": self.message}


@dataclass(frozen=True)
class Plan:
    instantane: Instantane
    intervalles: MappingProxyType
    groupes: MappingProxyType
    diagnostics: tuple[Diagnostic, ...]
    ordre: tuple[str, ...]

    def vers_projection(self, origine: str = "kiara") -> dict:
        projection = self.instantane.vers_projection(origine)
        for tache in projection["taches"]:
            plage = self.intervalles.get(tache["cle"])
            if plage is not None:
                tache["fin_affichee"] = plage.fin_affichee.isoformat()
        return projection


def _ordre_calcul(graphe: Graphe) -> list[str]:
    """Enfants avant parents, prédécesseurs avant successeurs, clés en départage."""
    sortie = {cle: set(graphe.successeurs.get(cle, ())) for cle in graphe.noeuds}
    for cle, noeud in graphe.noeuds.items():
        if noeud.parent in graphe.noeuds and noeud.parent != cle:
            sortie[cle].add(noeud.parent)
    indegre = {cle: 0 for cle in graphe.noeuds}
    for valeurs in sortie.values():
        for suivant in valeurs:
            indegre[suivant] += 1
    prets = [(_cle_rang(cle), cle) for cle, compte in indegre.items() if compte == 0]
    heapq.heapify(prets)
    resultat = []
    while prets:
        _, cle = heapq.heappop(prets)
        resultat.append(cle)
        for suivant in sortie[cle]:
            indegre[suivant] -= 1
            if indegre[suivant] == 0:
                heapq.heappush(prets, (_cle_rang(suivant), suivant))
        if len(resultat) > len(graphe.noeuds):
            raise ContratInvalide("graphe : ordre incohérent")
    if len(resultat) != len(graphe.noeuds):
        boucles = cycles(graphe)
        chemin = boucles[0] if boucles else tuple(sorted(graphe.noeuds, key=rang))
        raise ContratInvalide("graphe/" + "/".join(chemin) + " : cycle dans le calcul des dates")
    return resultat


def _cle_rang(cle: str) -> tuple:
    return (rang(cle), cle)


def calculer(instantane: Instantane) -> Plan:
    """Calcule les dates de toutes les tâches datables et les enveloppes de groupes."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("planning : objet Instantane attendu")
    calendrier = CalendrierTravail.depuis_contrat(instantane.calendrier)
    graphe = index(instantane.taches, instantane.liens)
    taches = {tache.cle: tache for tache in instantane.taches}
    groupes = {cle for cle, tache in taches.items() if tache.type == "groupe"}
    groupes.update(cle for cle in graphe.noeuds if graphe.noeuds[cle].enfants)
    sortie = {cle: [] for cle in graphe.noeuds}
    for lien in graphe.liens:
        if lien.successeur in sortie:
            sortie[lien.successeur].append(lien)
    diagnostics = [Diagnostic(anomalie.code, anomalie.chemin[-1] if anomalie.chemin else "",
                              anomalie.message) for anomalie in graphe.anomalies]
    intervalles: dict[str, Intervalle] = {}
    for cle in _ordre_calcul(graphe):
        tache = taches[cle]
        if cle in groupes:
            enfants = graphe.noeuds[cle].enfants
            valeur = summaries.combiner([intervalles.get(enfant) for enfant in enfants], calendrier)
            if valeur is None:
                diagnostics.append(Diagnostic("GROUPE_SANS_DATE", cle,
                                              "Groupe sans enfant daté : aucune date calculée"))
                continue
            intervalles[cle] = valeur
            continue
        duree = 0 if tache.type == "jalon" else tache.duree
        valeurs = []
        for lien in sortie[cle]:
            predecesseur = intervalles.get(lien.predecesseur)
            if predecesseur is None:
                diagnostics.append(Diagnostic(
                    "PREDECESSEUR_SANS_DATE", cle,
                    f"Lien depuis {lien.predecesseur} sans date : borne ignorée"))
                continue
            valeurs.append(borne(lien, predecesseur, duree, calendrier))
        decision = decider(tache, contrainte(valeurs))
        for contradiction in decision.contradictions:
            diagnostics.append(Diagnostic(contradiction.code, cle,
                                          f"{contradiction.message} (règle : {contradiction.regle})"))
        if decision.debut is None and tache.debut is None:
            diagnostics.append(Diagnostic("SANS_DATE", cle,
                                          "Aucune date saisie ni borne : tâche non planifiée"))
            continue
        debut = decision.debut if decision.debut is not None else tache.debut
        valeur = intervalle(debut, duree, calendrier, jalon=tache.type == "jalon")
        intervalles[cle] = valeur
        if valeur.normalise:
            diagnostics.append(Diagnostic("DATE_DECALEE", cle,
                                          f"Début non ouvré décalé de {valeur.debut_saisi.isoformat()} "
                                          f"à {valeur.debut.isoformat()}"))
        for message in diagnostics_intervalle(tache):
            diagnostics.append(Diagnostic("JALON_DUREE", cle, message))
        for borne_souple in [item for item in valeurs if not item.contraignante]:
            if borne_souple.date != valeur.debut:
                diagnostics.append(Diagnostic(
                    "PROPOSITION_SOUPLE", cle,
                    f"Lien souple depuis {borne_souple.lien.predecesseur} propose "
                    f"{borne_souple.date.isoformat()}, retenu {valeur.debut.isoformat()}"))
    avancements = {cle: tache.avancement for cle, tache in taches.items()}
    enveloppes = summaries.enveloppes(graphe, intervalles, calendrier, groupes=sorted(groupes),
                                      avancements=avancements)
    resultat = []
    for tache in instantane.taches:
        valeur = intervalles.get(tache.cle)
        if valeur is None:
            resultat.append(tache)
        elif tache.cle in groupes:
            resultat.append(replace(tache, debut=valeur.debut.isoformat(), duree=valeur.duree))
        elif tache.type == "jalon":
            resultat.append(replace(tache, debut=valeur.debut.isoformat(), duree=0))
        else:
            resultat.append(replace(tache, debut=valeur.debut.isoformat()))
    plan = Instantane(projet=instantane.projet, calendrier=instantane.calendrier,
                      taches=tuple(resultat), liens=instantane.liens,
                      ressources=instantane.ressources, affectations=instantane.affectations,
                      absences=instantane.absences, revision=instantane.revision,
                      version_moteur=instantane.version_moteur)
    diagnostics.sort(key=lambda item: (item.code, _cle_rang(item.tache)))
    return Plan(plan, MappingProxyType(dict(intervalles)), MappingProxyType(dict(enveloppes)),
                tuple(diagnostics), tuple(_ordre_calcul(graphe)))
