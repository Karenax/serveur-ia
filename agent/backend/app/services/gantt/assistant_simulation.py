"""Scénarios de simulation pour l'assistant (GAN-H03).

Une intention se traduit en opérations typées, puis se calcule sur une copie :
l'instantané reçu n'est jamais modifié, sa révision ne bouge pas, et plusieurs
variantes se comparent sans écrire.

Trois règles :

* un objet non résolu produit un refus `objet_ambigu` avec les candidats, pour que
  l'assistant pose une question au lieu de deviner ;
* chaque variante rend les échéances avant/après, la charge et les causes issues du
  moteur, jamais une phrase inventée ;
* une variante qui change le condensat du moteur n'est pas « la même chose » : le
  scénario le dit et permet la comparaison.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from . import assistant_read
from .domain import ContratInvalide, Instantane
from .resource_load import charges
from .scheduler import calculer
from .simulation import MAX_OPERATIONS, simuler

VARIANTES_MAX = 3


@dataclass(frozen=True)
class Echeance:
    cle: str
    nom: str
    avant: str | None
    apres: str | None
    ecart_jours: int | None

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "avant": self.avant, "apres": self.apres,
                "ecart_jours": self.ecart_jours}


@dataclass(frozen=True)
class Variante:
    libelle: str
    condensat: str
    echeances: tuple[Echeance, ...]
    charge: dict
    risques: tuple[str, ...]
    diagnostics: tuple[str, ...]
    revisee: bool

    def vers_dict(self) -> dict:
        return {"libelle": self.libelle, "condensat": self.condensat,
                "echeances": [valeur.vers_dict() for valeur in self.echeances],
                "charge": dict(self.charge), "risques": list(self.risques),
                "diagnostics": list(self.diagnostics), "revisee": self.revisee}


@dataclass(frozen=True)
class Scenario:
    projet: str
    revision: int
    variantes: tuple[Variante, ...]
    refus: assistant_read.Refus | None
    avertissements: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"outil": "planning_simuler", "projet": self.projet,
                "revision": self.revision,
                "variantes": [valeur.vers_dict() for valeur in self.variantes],
                "avertissements": list(self.avertissements),
                "refus": self.refus.vers_dict() if self.refus else None}


def empreinte(instantane: Instantane) -> str:
    """Empreinte de l'instantané : la preuve que la simulation n'a rien changé."""
    charge = json.dumps(instantane.vers_dict(), sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(charge.encode("utf-8")).hexdigest()


def _dates(plan) -> dict:
    return {cle: valeur.fin_affichee.isoformat() if valeur.fin_affichee else None
            for cle, valeur in plan.intervalles.items()}


def _ecart(avant: str | None, apres: str | None) -> int | None:
    from datetime import date

    if not avant or not apres:
        return None
    try:
        return (date.fromisoformat(apres) - date.fromisoformat(avant)).days
    except ValueError:
        return None


def _charge_resume(instantane: Instantane) -> dict:
    resultat = charges(calculer(instantane))
    return {"charge": resultat.total.charge, "capacite": resultat.total.capacite,
            "depassement": resultat.total.depassement,
            "surcharges": len(resultat.surcharges)}


def _variante(libelle: str, avant: dict, plan_apres, instantane_apres: Instantane,
              simulation) -> Variante:
    apres = _dates(plan_apres)
    echeances = []
    for tache in instantane_apres.taches:
        avant_date = avant.get(tache.cle)
        apres_date = apres.get(tache.cle)
        if avant_date == apres_date and tache.cle not in simulation.diff.ajoutees:
            continue
        echeances.append(Echeance(tache.cle, tache.nom, avant_date, apres_date,
                                  _ecart(avant_date, apres_date)))
    risques = [alerte.message for alerte in simulation.alertes]
    diagnostics = [valeur.get("message", "") for valeur in simulation.diagnostics]
    return Variante(libelle, simulation.condensat, tuple(echeances),
                    _charge_resume(instantane_apres), tuple(risques), tuple(diagnostics),
                    revisee=bool(simulation.diff.changements or simulation.diff.ajoutees
                                 or simulation.diff.retirees))


def preparer(instantane: Instantane, *, projet: str, terme: str = "",
             cle: str | None = None) -> Scenario:
    """Résout d'abord l'objet visé : un refus vaut mieux qu'une supposition."""
    if projet != instantane.projet.cle:
        return Scenario(projet, instantane.revision, (),
                        assistant_read.Refus("hors_projet",
                                             "ce planning appartient à un autre projet"))
    if not terme and not cle:
        return Scenario(projet, instantane.revision, (), None,
                        ("aucun terme fourni : l'assistant doit préciser la tâche visée",))
    recherche = assistant_read.chercher(instantane, projet=projet, terme=terme, cle=cle)
    if recherche.refus and recherche.refus.code == "objet_ambigu":
        return Scenario(projet, instantane.revision, (), recherche.refus,
                        ("deux tâches portent ce nom : demandez laquelle avant de simuler",))
    if recherche.refus:
        return Scenario(projet, instantane.revision, (), recherche.refus)
    cible = recherche.donnees["candidats"][0]["cle"]
    return Scenario(projet, instantane.revision, (), None, (f"cible résolue : {cible}",))


def simuler_variantes(instantane: Instantane, *, projet: str, operations,
                      variantes=(), libelle: str = "scénario") -> Scenario:
    """Calcule une ou plusieurs variantes sur une copie, sans changer la révision."""
    if not isinstance(instantane, Instantane):
        raise ContratInvalide("assistant : instantané du contrat attendu")
    if projet != instantane.projet.cle:
        return Scenario(projet, instantane.revision, (),
                        assistant_read.Refus("hors_projet",
                                             "ce planning appartient à un autre projet"))
    operations = [dict(operation) for operation in operations or ()]
    if not operations:
        raise ContratInvalide("assistant : aucune opération à simuler")
    if len(operations) > MAX_OPERATIONS:
        raise ContratInvalide(f"assistant : {MAX_OPERATIONS} opérations au maximum")
    variantes = list(variantes or ()) or [libelle]
    if len(variantes) > VARIANTES_MAX:
        raise ContratInvalide(f"assistant : {VARIANTES_MAX} variantes au maximum")
    avant_empreinte = empreinte(instantane)
    avant = _dates(calculer(instantane))
    resultats = []
    for rang, nom_variante in enumerate(variantes):
        operations_variante = operations if len(variantes) == 1 else [operations[rang]][:1]
        if not operations_variante:
            break
        simulation = simuler(instantane, operations_variante)
        apres_instantane = _instantane_apres(instantane, operations_variante)
        resultats.append(_variante(str(nom_variante), avant, calculer(apres_instantane),
                                   apres_instantane, simulation))
    if empreinte(instantane) != avant_empreinte:  # pragma: no cover - garde-fou
        raise ContratInvalide("assistant : la simulation a modifié l'instantané reçu")
    avertissements = ("la révision reste celle du planning : rien n'est écrit",
                      "les dates citées viennent du moteur, pas du texte de l'utilisateur")
    return Scenario(projet, instantane.revision, tuple(resultats), None, avertissements)


def _instantane_apres(instantane: Instantane, operations) -> Instantane:
    """Instantané d'arrivée, pour relire dates et charge sans rien publier."""
    from .simulation import etat_apres

    return etat_apres(instantane, operations)
