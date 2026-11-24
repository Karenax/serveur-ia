"""Coûts : taux, affectations, coût saisi et agrégation (GAN-C10).

La référence n'écrit aucun coût calculé : A06 établit que le fichier ne conserve
que le coût saisi, le coût calculé n'existant qu'à l'écran. Les règles ci-dessous
sont donc une **spécification Kiara** :

* le coût d'une affectation vaut `quotité × jours ouvrés de la tâche × heures par
  jour × taux horaire de la ressource` ;
* les heures par jour sont une constante explicite, huit par défaut, parce que la
  référence ne publie ni unité ni précision (écart A06-4) ;
* le taux retenu est le taux `standard` de la ressource ; à défaut, l'unique taux
  connu ; plusieurs taux sans `standard` rendent le calcul indéterminé, signalé
  et compté pour zéro plutôt que deviné ;
* un coût saisi remplace le coût calculé de sa tâche ; sur un groupe il remplace
  la somme de ses enfants, qui n'est donc jamais comptée deux fois ; le coût
  saisi se lit dans le champ `cout_manuel` du contrat, qu'un dictionnaire
  explicite peut compléter ou corriger ;
* un groupe sans coût saisi vaut la somme des coûts retenus de ses enfants ;
* les montants sont arrondis à deux décimales, au plus proche, en `Decimal`.

Les tâches sans travail (groupe, jalon), non datées ou inconnues n'ajoutent aucun
coût : les charges et les avertissements correspondants appartiennent à GAN-C09.
La présentation conditionnée aux droits se fait dans `vers_dict` : sans la
faculté des coûts, les montants disparaissent au lieu d'être mis à zéro.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from types import MappingProxyType

from .calendar import CalendrierTravail
from .domain import PRECISION_CHARGE, ContratInvalide
from .resource_load import jours_ouvres
from .scheduler import Plan

HEURES_PAR_JOUR = 8.0
CENTIME = Decimal("0.01")


def _montant(valeur) -> Decimal:
    return Decimal(str(valeur)).quantize(CENTIME, rounding=ROUND_HALF_UP)


def _taux(ressource) -> float | None:
    for nom, valeur in ressource.taux:
        if nom.strip().lower() == "standard":
            return float(valeur)
    if len(ressource.taux) == 1:
        return float(ressource.taux[0][1])
    return None


@dataclass(frozen=True)
class CoutTache:
    cle: str
    type: str
    jours: float
    calcule: Decimal
    manuel: Decimal | None
    retenu: Decimal
    enfants: tuple[str, ...]

    def vers_dict(self, avec_couts: bool = True) -> dict:
        donnees = {"cle": self.cle, "type": self.type, "jours": self.jours,
                   "enfants": list(self.enfants)}
        if avec_couts:
            donnees.update({"calcule": str(self.calcule),
                            "manuel": None if self.manuel is None else str(self.manuel),
                            "retenu": str(self.retenu)})
        return donnees


@dataclass(frozen=True)
class Couts:
    devise: str
    heures_par_jour: float
    par_tache: MappingProxyType
    total: Decimal
    total_calcule: Decimal
    total_manuel: Decimal
    avertissements: tuple[str, ...]
    divergences: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "par_tache", MappingProxyType(dict(self.par_tache)))

    def vers_dict(self, avec_couts: bool = True) -> dict:
        donnees = {"devise": self.devise if avec_couts else None,
                   "heures_par_jour": self.heures_par_jour,
                   "par_tache": [valeur.vers_dict(avec_couts) for valeur in self.par_tache.values()],
                   "avertissements": list(self.avertissements),
                   "divergences": list(self.divergences)}
        if avec_couts:
            donnees.update({"total": str(self.total),
                            "total_calcule": str(self.total_calcule),
                            "total_manuel": str(self.total_manuel)})
        else:
            donnees.pop("devise")
        return donnees


DIVERGENCES = (
    "Coût calculé : quotité × jours ouvrés × heures par jour × taux horaire (spécification Kiara).",
    "Les montants sont arrondis à deux décimales, au plus proche ; aucune devise implicite.",
    "Le coût saisi remplace le calculé ; un groupe non saisi vaut la somme de ses enfants.",
)


def couts(plan: Plan, *, couts_manuels=None, heures_par_jour: float = HEURES_PAR_JOUR) -> Couts:
    """Coût calculé, coût saisi et total d'un plan ordonnancé."""
    if not isinstance(plan, Plan):
        raise ContratInvalide("coûts : objet Plan attendu")
    if (not isinstance(heures_par_jour, (int, float)) or isinstance(heures_par_jour, bool)
            or heures_par_jour <= 0):
        raise ContratInvalide("coûts : heures par jour strictement positives attendues")
    instantane = plan.instantane
    taches = {tache.cle: tache for tache in instantane.taches}
    ressources = {ressource.cle: ressource for ressource in instantane.ressources}
    groupes = set(plan.groupes)
    dates = {cle: valeur for cle, valeur in plan.intervalles.items() if cle not in groupes}
    calendrier = CalendrierTravail.depuis_contrat(instantane.calendrier)

    saisis = {}
    for cle, tache in taches.items():
        if tache.cout_manuel is None or tache.cout_manuel == "":
            continue
        try:
            valeur = Decimal(str(tache.cout_manuel))
        except ArithmeticError:
            raise ContratInvalide(f"coût saisi {cle} : montant illisible") from None
        if valeur < 0:
            raise ContratInvalide(f"coût saisi {cle} : montant positif attendu")
        saisis[cle] = _montant(valeur)
    for cle, valeur in dict(couts_manuels or {}).items():
        if cle not in taches:
            raise ContratInvalide(f"coût saisi {cle} : tâche inconnue")
        if not isinstance(valeur, (int, float)) or isinstance(valeur, bool) or valeur < 0:
            raise ContratInvalide(f"coût saisi {cle} : montant positif attendu")
        saisis[cle] = _montant(valeur)

    avertissements = []
    jours_tache = {}
    for cle, valeur in dates.items():
        tache = taches.get(cle)
        if tache is None or tache.type != "tache" or valeur.duree == 0:
            continue
        jours_tache[cle] = len(jours_ouvres(calendrier, valeur.debut, valeur.fin_exclusive))

    jours_affectation = {}
    calcule = {cle: Decimal("0.00") for cle in taches}
    for affectation in instantane.affectations:
        tache = taches.get(affectation.tache)
        if tache is None or tache.type != "tache" or affectation.tache not in jours_tache:
            continue
        ressource = ressources.get(affectation.ressource)
        if ressource is None:
            continue
        quotite = float(affectation.charge) / 100.0
        if quotite == 0:
            jours_affectation[(affectation.tache, affectation.ressource)] = 0.0
            continue
        taux = _taux(ressource)
        if taux is None:
            if ressource.taux:
                avertissements.append(
                    f"Ressource {ressource.cle} : plusieurs taux sans « standard », coût indéterminé")
            else:
                avertissements.append(
                    f"Ressource {ressource.cle} : aucun taux, coût calculé nul pour {tache.cle}")
            jours_affectation[(affectation.tache, affectation.ressource)] = 0.0
            continue
        if taux < 0:
            raise ContratInvalide(f"ressource {ressource.cle} : taux négatif")
        jours = round(jours_tache[affectation.tache] * quotite, PRECISION_CHARGE)
        jours_affectation[(affectation.tache, affectation.ressource)] = jours
        montant = _montant(jours * float(heures_par_jour) * taux)
        calcule[tache.cle] += montant

    ordre = [cle for cle in plan.ordre if cle in taches]
    for cle in taches:
        if cle not in ordre:
            ordre.append(cle)
    enfants = {cle: [] for cle in taches}
    for cle, tache in taches.items():
        if tache.parent in taches and tache.parent != cle:
            enfants[tache.parent].append(cle)

    retenus = {}
    resultat = {}
    for cle in ordre:
        tache = taches[cle]
        propres = tuple(sorted(enfants[cle]))
        if tache.type == "groupe":
            calcule[cle] = sum((retenus[enfant] for enfant in propres), Decimal("0.00"))
        retenu = saisis.get(cle, calcule[cle])
        retenus[cle] = retenu
        jours = sum(valeur for (tache_cle, _), valeur in jours_affectation.items()
                    if tache_cle == cle)
        resultat[cle] = CoutTache(cle, tache.type, round(jours, PRECISION_CHARGE),
                                  calcule[cle], saisis.get(cle), retenu, propres)

    racines = [cle for cle, tache in taches.items()
               if tache.parent not in taches or tache.parent == cle]
    total = sum((retenus[cle] for cle in racines), Decimal("0.00"))
    total_calcule = sum((valeur.calcule for cle, valeur in resultat.items()
                         if taches[cle].type != "groupe"), Decimal("0.00"))
    total_manuel = sum(saisis.values(), Decimal("0.00"))
    return Couts(instantane.projet.devise, float(heures_par_jour),
                 {cle: resultat[cle] for cle in sorted(resultat)},
                 total, total_calcule, total_manuel,
                 tuple(sorted(set(avertissements))), DIVERGENCES)
