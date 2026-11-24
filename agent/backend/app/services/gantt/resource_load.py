"""Charges des ressources : jours, semaines, rôles et surcharges (GAN-C09).

La référence n'écrit aucune charge dans ses fichiers : la mesure A06 établit le
format des affectations, des taux et des absences, jamais les valeurs calculées.
Les règles ci-dessous sont donc une **spécification Kiara**, écrites pour être
opposables aux écrans et aux exports :

* une affectation de charge `p` sur une tâche vaut `p / 100` jour-ressource par
  jour ouvré de cette tâche ;
* la capacité d'une personne est d'un jour-ressource par jour ouvré, réduite à
  zéro pendant une absence ; une absence ne déplace aucune date, conformément à
  A06, elle retire de la disponibilité ;
* le dépassement d'un jour est `max(0, charge - capacité)` ;
* l'utilisation est `charge / capacité`, non définie sans capacité ;
* un groupe et un jalon ne portent pas de travail : une affectation qui les vise
  est signalée et n'ajoute aucune charge ;
* le regroupement par rôle suit le rôle porté par l'affectation, à défaut le
  rôle actuel de la ressource, et la capacité d'un rôle est la somme des
  capacités des ressources actives dans ce rôle ce jour-là.

Les jours non ouvrés ne portent ni charge ni capacité : la durée d'une tâche est
un nombre de jours ouvrés. Aucune fonction n'écrit, ne journalise ni ne dépend de
l'heure de la machine.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType

from .calendar import CalendrierTravail
from .domain import PRECISION_CHARGE, ContratInvalide
from .scheduler import Plan

JOUR_RESSOURCE = 1.0
#: Garde-fou de parcours : une période de projet au-delà reste refusée plutôt
#: que de faire tourner un calcul dont personne ne veut du résultat.
MAX_JOURS = 20_000


def _arrondi(valeur: float) -> float:
    return round(float(valeur), PRECISION_CHARGE)


def _date(texte, chemin: str) -> date:
    try:
        return date.fromisoformat(texte)
    except (TypeError, ValueError):
        raise ContratInvalide(f"{chemin} : date civile ISO attendue") from None


def jours_ouvres(calendrier: CalendrierTravail, debut: date, fin_exclusive: date) -> tuple[date, ...]:
    """Jours travaillés de `debut` inclus à `fin_exclusive` exclue."""
    if fin_exclusive < debut:
        raise ContratInvalide("charges : intervalle de dates inversé")
    jour = debut
    sortie = []
    while jour < fin_exclusive:
        if calendrier.travaille(jour):
            sortie.append(jour)
        jour += timedelta(days=1)
        if len(sortie) > MAX_JOURS:
            raise ContratInvalide("charges : période de calcul trop longue")
    return tuple(sortie)


@dataclass(frozen=True)
class Totaux:
    charge: float
    capacite: float
    depassement: float

    def vers_dict(self) -> dict:
        return {"charge": self.charge, "capacite": self.capacite,
                "depassement": self.depassement}


@dataclass(frozen=True)
class ChargeJour:
    jour: str
    charge: float
    capacite: float
    utilisation: float | None
    depassement: float
    taches: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"jour": self.jour, "charge": self.charge, "capacite": self.capacite,
                "utilisation": self.utilisation, "depassement": self.depassement,
                "taches": list(self.taches)}


@dataclass(frozen=True)
class Periode:
    cle: str
    debut: str
    fin: str
    jours: int
    charge: float
    capacite: float
    depassement: float

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "debut": self.debut, "fin": self.fin,
                "jours": self.jours, "charge": self.charge,
                "capacite": self.capacite, "depassement": self.depassement}


@dataclass(frozen=True)
class Surcharge:
    ressource: str
    jour: str
    charge: float
    capacite: float
    depassement: float
    taches: tuple[str, ...]

    def vers_dict(self) -> dict:
        return {"ressource": self.ressource, "jour": self.jour, "charge": self.charge,
                "capacite": self.capacite, "depassement": self.depassement,
                "taches": list(self.taches)}


@dataclass(frozen=True)
class ChargeRessource:
    cle: str
    nom: str
    role: str | None
    jours: tuple[ChargeJour, ...]
    semaines: tuple[Periode, ...]
    total: Totaux

    def vers_dict(self) -> dict:
        return {"cle": self.cle, "nom": self.nom, "role": self.role,
                "jours": [valeur.vers_dict() for valeur in self.jours],
                "semaines": [valeur.vers_dict() for valeur in self.semaines],
                "total": self.total.vers_dict()}


@dataclass(frozen=True)
class Charges:
    debut: str | None
    fin: str | None
    jours: tuple[str, ...]
    par_ressource: MappingProxyType
    par_role: MappingProxyType
    total: Totaux
    surcharges: tuple[Surcharge, ...]
    avertissements: tuple[str, ...]
    divergences: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "par_ressource",
                           MappingProxyType(dict(self.par_ressource)))
        object.__setattr__(self, "par_role", MappingProxyType(dict(self.par_role)))

    def vers_dict(self) -> dict:
        return {"debut": self.debut, "fin": self.fin, "jours": list(self.jours),
                "total": self.total.vers_dict(),
                "par_role": {role: valeur.vers_dict() for role, valeur in self.par_role.items()},
                "par_ressource": [valeur.vers_dict() for valeur in self.par_ressource.values()],
                "surcharges": [valeur.vers_dict() for valeur in self.surcharges],
                "avertissements": list(self.avertissements),
                "divergences": list(self.divergences)}


DIVERGENCES = (
    "Une charge est un jour-ressource par jour ouvré : la référence n'écrit aucune valeur.",
    "Une absence réduit la capacité à zéro sans déplacer les dates, comme mesuré en A06.",
    "Le dépassement compare la charge à la capacité, jour par jour, sans lisser la semaine.",
)


def _semaine(jour: date) -> str:
    annee, numero, _ = jour.isocalendar()
    return f"{annee}-S{numero:02d}"


def _bornes_semaine(jour: date) -> tuple[date, date]:
    lundi = jour - timedelta(days=jour.weekday())
    return lundi, lundi + timedelta(days=6)


def _capacite(calendrier: CalendrierTravail, absences, ressource: str, jour: date) -> float:
    if not calendrier.travaille(jour):
        return 0.0
    for debut, fin in absences.get(ressource, ()):
        if debut <= jour <= fin:
            return 0.0
    return JOUR_RESSOURCE


def charges(plan: Plan) -> Charges:
    """Charge, capacité, utilisation et dépassements d'un plan ordonnancé."""
    if not isinstance(plan, Plan):
        raise ContratInvalide("charges : objet Plan attendu")
    instantane = plan.instantane
    calendrier = CalendrierTravail.depuis_contrat(instantane.calendrier)
    taches = {tache.cle: tache for tache in instantane.taches}
    ressources = {ressource.cle: ressource for ressource in instantane.ressources}
    groupes = set(plan.groupes)
    dates = {cle: valeur for cle, valeur in plan.intervalles.items() if cle not in groupes}

    avertissements = []
    absences = defaultdict(list)
    for absence in instantane.absences:
        debut = _date(absence.debut, f"absence/{absence.ressource}/debut")
        fin = _date(absence.fin, f"absence/{absence.ressource}/fin")
        if fin < debut:
            raise ContratInvalide(f"absence {absence.ressource} : fin antérieure au début")
        if absence.ressource not in ressources:
            avertissements.append(f"Absence {absence.ressource} : ressource inconnue, ignorée")
            continue
        absences[absence.ressource].append((debut, fin))

    jours_tache = {}
    for cle, valeur in dates.items():
        tache = taches.get(cle)
        if tache is None or tache.type != "tache" or valeur.duree == 0:
            continue
        jours_tache[cle] = jours_ouvres(calendrier, valeur.debut, valeur.fin_exclusive)
    if not jours_tache:
        return Charges(None, None, (), MappingProxyType({}), MappingProxyType({}),
                       Totaux(0.0, 0.0, 0.0), (), tuple(avertissements),
                       ("Aucune tâche datée : aucune charge calculable",))

    charge_jour = defaultdict(float)
    roles_jour = defaultdict(lambda: defaultdict(float))
    taches_jour = defaultdict(list)
    for affectation in instantane.affectations:
        if not isinstance(affectation.charge, (int, float)) or affectation.charge < 0:
            raise ContratInvalide(
                f"affectation {affectation.tache}/{affectation.ressource} : charge négative")
        if affectation.ressource not in ressources:
            avertissements.append(
                f"Affectation {affectation.tache}/{affectation.ressource} : ressource inconnue")
            continue
        tache = taches.get(affectation.tache)
        if tache is None:
            avertissements.append(
                f"Affectation {affectation.tache}/{affectation.ressource} : tâche inconnue")
            continue
        if tache.type != "tache":
            avertissements.append(
                f"Affectation {affectation.tache}/{affectation.ressource} : "
                f"{tache.type} sans travail, charge ignorée")
            continue
        if affectation.tache not in jours_tache:
            avertissements.append(
                f"Affectation {affectation.tache}/{affectation.ressource} : "
                "tâche sans date, charge ignorée")
            continue
        role = affectation.role or ressources[affectation.ressource].role or ""
        quotite = float(affectation.charge) / 100.0
        if quotite == 0:
            continue
        for jour in jours_tache[affectation.tache]:
            charge_jour[(affectation.ressource, jour)] += quotite
            roles_jour[(affectation.ressource, jour)][role] += quotite
            taches_jour[(affectation.ressource, jour)].append(affectation.tache)

    debut = min(valeur.debut for valeur in dates.values())
    fin = max(valeur.fin_exclusive for valeur in dates.values())
    jours = jours_ouvres(calendrier, debut, fin)
    jours_semaine = defaultdict(list)
    for jour in jours:
        jours_semaine[_semaine(jour)].append(jour)

    surcharges = []
    par_ressource = {}
    for cle in sorted(ressources):
        ressource = ressources[cle]
        detail_jour = []
        totaux = [0.0, 0.0, 0.0]
        semaine_courante = defaultdict(lambda: [0.0, 0.0, 0.0, 0])
        for jour in jours:
            capacite = _capacite(calendrier, absences, cle, jour)
            quotite = _arrondi(charge_jour.get((cle, jour), 0.0))
            depassement = _arrondi(max(0.0, quotite - capacite))
            utilisation = _arrondi(quotite / capacite) if capacite > 0 else None
            detail_jour.append(ChargeJour(jour.isoformat(), quotite, capacite,
                                          utilisation, depassement,
                                          tuple(taches_jour.get((cle, jour), ()))))
            totaux[0] += quotite
            totaux[1] += capacite
            totaux[2] += depassement
            if depassement > 0:
                surcharges.append(Surcharge(cle, jour.isoformat(), quotite, capacite,
                                            depassement, tuple(taches_jour.get((cle, jour), ()))))
            valeurs = semaine_courante[_semaine(jour)]
            valeurs[0] += quotite
            valeurs[1] += capacite
            valeurs[2] += depassement
            valeurs[3] += 1
        semaines = []
        for code in sorted(semaine_courante):
            valeurs = semaine_courante[code]
            lundi, dimanche = _bornes_semaine(jours_semaine[code][0])
            semaines.append(Periode(code, lundi.isoformat(), dimanche.isoformat(),
                                    valeurs[3], _arrondi(valeurs[0]),
                                    _arrondi(valeurs[1]), _arrondi(valeurs[2])))
        par_ressource[cle] = ChargeRessource(cle, ressource.nom, ressource.role,
                                             tuple(detail_jour), tuple(semaines),
                                             Totaux(_arrondi(totaux[0]), _arrondi(totaux[1]),
                                                    _arrondi(totaux[2])))
    surcharges.sort(key=lambda valeur: (valeur.ressource, valeur.jour))

    charge_role = defaultdict(float)
    capacite_role = defaultdict(float)
    for (cle, jour), valeurs in roles_jour.items():
        capacite = _capacite(calendrier, absences, cle, jour)
        for role, quotite in valeurs.items():
            charge_role[(role, jour)] += quotite
            if capacite > 0:
                capacite_role[(role, jour)] += capacite
    par_role = {}
    for role, jour in sorted(charge_role):
        par_role.setdefault(role, [0.0, 0.0, 0.0])
        par_role[role][0] += charge_role[(role, jour)]
        par_role[role][1] += capacite_role[(role, jour)]
        par_role[role][2] += max(0.0, charge_role[(role, jour)] - capacite_role[(role, jour)])
    par_role = {role: Totaux(_arrondi(valeurs[0]), _arrondi(valeurs[1]), _arrondi(valeurs[2]))
                for role, valeurs in sorted(par_role.items())}

    total = Totaux(_arrondi(sum(valeur.total.charge for valeur in par_ressource.values())),
                   _arrondi(sum(valeur.total.capacite for valeur in par_ressource.values())),
                   _arrondi(sum(valeur.total.depassement for valeur in par_ressource.values())))
    return Charges(debut.isoformat(), fin.isoformat(), tuple(jour.isoformat() for jour in jours),
                   par_ressource, par_role, total, tuple(surcharges),
                   tuple(avertissements), DIVERGENCES)
