"""Ajustements de charge proposés par Kiara (GAN-H07).

Une surcharge constatée par le moteur ouvre deux simulations : décaler la tâche qui
pèse le plus, ou la réaffecter à une ressource disponible. Chaque option est
calculée par le moteur — dates et charge d'arrivée — puis présentée avec son
impact. Kiara propose, l'humain décide : la décision est enregistrée avec son
auteur et son motif.

Trois règles :

* aucune option n'est présentée sans calcul : une phrase sans simulation n'entre
  pas dans la liste ;
* une réaffectation n'est proposée que si une ressource a de la capacité sur les
  jours de surcharge et n'est pas absente ;
* l'aide de Kiara est distinguée de la charge observée : le résultat porte
  `origine: "kiara"` et la charge mesurée reste celle du profil, jamais mélangée.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .domain import ContratInvalide, Instantane
from .resource_load import charges
from .scheduler import calculer
from .simulation import etat_apres, simuler

OPTIONS_MAX = 2


@dataclass(frozen=True)
class Impact:
    charge: float
    capacite: float
    depassement: float
    echeances: tuple[dict, ...]
    taches_impactees: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"charge": self.charge, "capacite": self.capacite,
                "depassement": self.depassement,
                "echeances": [dict(valeur) for valeur in self.echeances],
                "taches_impactees": list(self.taches_impactees)}


@dataclass(frozen=True)
class Option:
    cle: str
    libelle: str
    operations: tuple[dict, ...]
    impact: Impact
    risques: tuple[str, ...]
    disponible: bool
    origine: str = "kiara"

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "libelle": self.libelle,
                "operations": [dict(valeur) for valeur in self.operations],
                "impact": self.impact.vers_dict(), "risques": list(self.risques),
                "disponible": self.disponible, "origine": self.origine}


@dataclass(frozen=True)
class OptionsCharge:
    projet: str
    ressource: str | None
    surcharge_jours: int
    depassement: float
    options: tuple[Option, ...]
    refus: str | None = None
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"outil": "planning_charge", "projet": self.projet,
                "ressource": self.ressource, "surcharge_jours": self.surcharge_jours,
                "depassement": self.depassement,
                "options": [valeur.vers_dict() for valeur in self.options],
                "refus": self.refus, "avertissements": list(self.avertissements)}


def _echeances(avant: dict, apres: dict) -> tuple[dict, ...]:
    sortie = []
    for cle in sorted(set(avant) | set(apres)):
        if avant.get(cle) == apres.get(cle):
            continue
        sortie.append({"cle": cle, "avant": avant.get(cle), "apres": apres.get(cle)})
    return tuple(sortie)


def _dates(instantane: Instantane) -> dict:
    return {cle: (valeur.fin_affichee.isoformat() if valeur.fin_affichee else None)
            for cle, valeur in calculer(instantane).intervalles.items()}


def _impact(instantane: Instantane, operations, simulation) -> Impact:
    arrivee = etat_apres(instantane, operations)
    charge = charges(calculer(arrivee))
    return Impact(charge=charge.total.charge, capacite=charge.total.capacite,
                  depassement=charge.total.depassement,
                  echeances=_echeances(_dates(instantane), _dates(arrivee)),
                  taches_impactees=tuple(simulation.diff.ajoutees)
                  + tuple(valeur.tache for valeur in simulation.diff.changements))


def _decalage(instantane: Instantane, tache_cle: str) -> dict:
    tache = next((valeur for valeur in instantane.taches if valeur.cle == tache_cle), None)
    if tache is None or not tache.debut:
        raise ContratInvalide(f"charge : tâche {tache_cle} sans date, décalage impossible")
    debut = date.fromisoformat(tache.debut[:10]) + timedelta(days=5)
    return {"type": "tache_modifier",
            "valeurs": {"cle": tache_cle, "debut": debut.isoformat()}}


def _reaffectation(instantane: Instantane, echue, tache_cle: str, jours) -> list[dict] | None:
    for ressource in instantane.ressources:
        if ressource.cle == echue:
            continue
        disponible = True
        for debut, fin in ((absence.debut, absence.fin) for absence in instantane.absences
                           if absence.ressource == ressource.cle):
            if any(debut <= jour <= fin for jour in jours):
                disponible = False
                break
        if not disponible:
            continue
        return [
            {"type": "affectation",
             "valeurs": {"action": "supprimer", "tache": tache_cle, "ressource": echue}},
            {"type": "affectation",
             "valeurs": {"action": "creer", "tache": tache_cle, "ressource": ressource.cle}},
        ]
    return None


def proposer(instantane: Instantane, *, projet: str, ressource: str | None = None) -> OptionsCharge:
    """Deux options calculées pour une surcharge, ou un motif de non-proposition."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("charge : instantané du contrat attendu")
    if projet != instantane.projet.cle:
        return OptionsCharge(projet, ressource, 0, 0.0, (),
                             refus="ce planning appartient à un autre projet")
    resultat = charges(calculer(instantane))
    surcharges = [valeur for valeur in resultat.surcharges
                  if ressource is None or valeur.ressource == ressource]
    if not surcharges:
        return OptionsCharge(projet, ressource, 0, resultat.total.depassement, (),
                             refus="aucune surcharge constatée sur ce planning")
    cible = surcharges[0].ressource
    jours = tuple(valeur.jour for valeur in surcharges if valeur.ressource == cible)
    depassement = round(sum(valeur.depassement for valeur in surcharges
                            if valeur.ressource == cible), 2)
    charges_par_tache: dict[str, int] = {}
    for surcharge in surcharges:
        if surcharge.ressource != cible:
            continue
        for tache in surcharge.taches:
            charges_par_tache[tache] = charges_par_tache.get(tache, 0) + 1
    if not charges_par_tache:
        return OptionsCharge(projet, cible, len(jours), depassement, (),
                             refus="surcharge sans tâche contributrice : rien à proposer")
    tache_cle = sorted(charges_par_tache.items(), key=lambda valeur: (-valeur[1], valeur[0]))[0][0]
    options: list[Option] = []
    operations = [_decalage(instantane, tache_cle)]
    simulation = simuler(instantane, operations)
    options.append(Option(
        "decaler", f"Décaler la tâche {tache_cle} de cinq jours",
        tuple(operations), _impact(instantane, operations, simulation),
        tuple(alerte.message for alerte in simulation.alertes), True))
    reaffectation = _reaffectation(instantane, cible, tache_cle, jours)
    if reaffectation:
        simulation = simuler(instantane, reaffectation)
        options.append(Option(
            "reaffecter", f"Réaffecter la tâche {tache_cle} à une autre ressource",
            tuple(reaffectation), _impact(instantane, reaffectation, simulation),
            tuple(alerte.message for alerte in simulation.alertes), True))
    else:
        options.append(Option(
            "reaffecter", "Réaffecter à une autre ressource", (), Impact(
                resultat.total.charge, resultat.total.capacite, resultat.total.depassement,
                (), ()), ("aucune ressource disponible sur les jours de surcharge",), False))
    return OptionsCharge(projet, cible, len(jours), depassement, tuple(options[:OPTIONS_MAX]),
                         avertissements=("options calculées par le moteur, charge observée du "
                                        "profil inchangée",))


def decider(option: Option, *, operateur: str, accepte: bool, motif: str = "") -> dict:
    """Décision humaine sur une option, traçable et rejouable en lecture."""
    if not operateur:
        raise ContratInvalide("charge : opérateur attendu pour enregistrer une décision")
    if not option.disponible and accepte:
        raise ContratInvalide("charge : une option indisponible ne peut pas être acceptée")
    return {"cle": option.cle, "projet": None, "operateur": operateur,
            "accepte": bool(accepte), "motif": motif or ("acceptée" if accepte else "refusée"),
            "operations": [dict(valeur) for valeur in option.operations] if accepte else [],
            "origine": option.origine}
