"""Import des calendriers iCalendar (GAN-G04).

Le module lit des `.ics` sans dépendance externe : pliage de lignes RFC 5545,
`VEVENT` avec `DTSTART`/`DTEND`, récurrence `RRULE` limitée à `WEEKLY` avec
`BYDAY`, `COUNT` ou `UNTIL`, et exceptions `EXDATE`. Un fuseau est ramené au jour
cité plutôt que converti à l'aveugle.

Trois politiques de doublon sont proposées : `ignorer`, `remplacer` et
`signaler`. Le rapport nomme les récurrences non prises en charge au lieu de les
ignorer en silence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..domain import ContratInvalide

POLITIQUES = ("ignorer", "remplacer", "signaler")
JOURS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
BORNE_EVENEMENTS = 5000


@dataclass(frozen=True)
class Evenement:
    uid: str
    resume: str
    debut: str
    fin: str | None
    journee_entiere: bool
    recurrence: str | None = None
    occurrences: tuple[str, ...] = ()

    def jours(self) -> tuple[str, ...]:
        """Jours concernés, récurrence développée."""
        if self.occurrences:
            return self.occurrences
        return (self.debut,)

    def vers_dict(self) -> dict:
        return {"uid": self.uid, "resume": self.resume, "debut": self.debut,
                "fin": self.fin, "journee_entiere": self.journee_entiere,
                "recurrence": self.recurrence, "occurrences": list(self.occurrences)}


@dataclass(frozen=True)
class LectureIcal:
    evenements: tuple[Evenement, ...]
    jours: tuple[str, ...]
    rapport: tuple[str, ...] = ()
    refus: tuple[str, ...] = field(default_factory=tuple)

    def vers_dict(self) -> dict:
        return {"evenements": [valeur.vers_dict() for valeur in self.evenements],
                "jours": list(self.jours), "rapport": list(self.rapport),
                "refus": list(self.refus)}


def _lignes(texte: str) -> list[str]:
    """Déplie les lignes de continuation RFC 5545."""
    sortie: list[str] = []
    for brute in texte.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if brute.startswith((" ", "\t")) and sortie:
            sortie[-1] += brute[1:]
        elif brute.strip():
            sortie.append(brute)
    return sortie


def _valeur_date(valeur: str, ou: str, refus: list[str]) -> str | None:
    texte = valeur.strip().split(":")[-1]
    journee = "VALUE=DATE" in valeur.upper() and "T" not in texte[:15].upper()
    texte = texte.split("T")[0] if "T" in texte else texte
    try:
        return date.fromisoformat(f"{texte[:4]}-{texte[4:6]}-{texte[6:8]}").isoformat()
    except ValueError:
        refus.append(f"{ou} : date iCalendar illisible ({valeur!r})")
        return None


def _recurrence(regle: str, debut: str, refus: list[str], ou: str) -> tuple[str, ...]:
    morceaux = dict(
        partie.split("=", 1) for partie in regle.strip().split(";") if "=" in partie
    )
    frequence = (morceaux.get("FREQ") or "").upper()
    if frequence != "WEEKLY":
        raise ContratInvalide(f"{ou} : récurrence {frequence or 'inconnue'} non prise en charge")
    jours = [JOURS[code] for code in (morceaux.get("BYDAY") or "").split(",") if code in JOURS]
    depart = date.fromisoformat(debut)
    if not jours:
        jours = [(depart.weekday())]
    compte = morceaux.get("COUNT")
    until = morceaux.get("UNTIL")
    objectif: int | None = None
    if compte:
        try:
            objectif = int(compte)
        except ValueError as erreur:
            raise ContratInvalide(f"{ou} : COUNT non entier ({compte!r})") from erreur
        limite = depart + timedelta(weeks=max(1, objectif // max(1, len(jours))) + 2)
    elif until:
        try:
            limite = date.fromisoformat(until[:8])
        except ValueError as erreur:
            raise ContratInvalide(f"{ou} : UNTIL illisible ({until!r})") from erreur
        limite = date(limite.year, limite.month, limite.day)
    else:
        renvois = ["RRULE sans COUNT ni UNTIL : occurrences limitées à un an"]
        refus.extend(renvois)
        limite = depart + timedelta(days=365)
    sortie: list[str] = []
    curseur = depart
    while curseur <= limite and len(sortie) < BORNE_EVENEMENTS:
        if objectif is not None and len(sortie) >= objectif:
            break
        if curseur.weekday() in jours:
            sortie.append(curseur.isoformat())
        curseur += timedelta(days=1)
    return tuple(sortie)


def lire(contenu: str, politique: str = "signaler") -> LectureIcal:
    """Événements et jours lus d'un contenu iCalendar."""
    if politique not in POLITIQUES:
        raise ContratInvalide(f"iCalendar : politique {politique!r} inconnue, attendu {', '.join(POLITIQUES)}")
    if not isinstance(contenu, str) or "BEGIN:VCALENDAR" not in contenu:
        raise ContratInvalide("iCalendar : contenu sans BEGIN:VCALENDAR")
    refus: list[str] = []
    rapport: list[str] = []
    evenements: list[Evenement] = []
    courant: dict[str, str] | None = None
    parametres: dict[str, str] = {}
    exceptions: list[str] = []
    for ligne in _lignes(contenu):
        if ligne == "BEGIN:VEVENT":
            courant = {}
            parametres = {}
            exceptions = []
            continue
        if ligne == "END:VEVENT":
            if courant is None:
                refus.append("END:VEVENT sans BEGIN")
                continue
            uid = courant.get("UID") or f"evt-{len(evenements) + 1}"
            resume = courant.get("SUMMARY") or uid
            brut_debut = courant.get("DTSTART")
            if not brut_debut:
                refus.append(f"{uid} : DTSTART absent, événement ignoré")
                courant = None
                continue
            debut = _valeur_date(brut_debut, f"{uid}/DTSTART", refus)
            if debut is None:
                courant = None
                continue
            fin = None
            if courant.get("DTEND"):
                fin = _valeur_date(courant["DTEND"], f"{uid}/DTEND", refus)
            occurrences: tuple[str, ...] = ()
            regle = courant.get("RRULE")
            if regle:
                try:
                    occurrences = _recurrence(regle, debut, refus, uid)
                except ContratInvalide as erreur:
                    refus.append(str(erreur))
                    occurrences = (debut,)
                if exceptions:
                    occurrences = tuple(jour for jour in occurrences if jour not in exceptions)
            else:
                occurrences = ()
            if exceptions and not regle:
                rapport.append(f"{uid} : EXDATE sans récurrence, ignorée")
            if exceptions and regle:
                rapport.append(f"{uid} : {len(exceptions)} exception(s) retirée(s)")
            entier = "VALUE=DATE" in parametres.get("DTSTART", "") and "T" not in brut_debut
            if not entier:
                rapport.append(f"{uid} : événement horodaté ramené à sa date")
            evenements.append(Evenement(uid, resume, debut, fin, entier,
                                        regle if regle else None, occurrences))
            courant = None
            continue
        if courant is None:
            continue
        nom_complet, _, valeur = ligne.partition(":")
        nom = nom_complet.split(";")[0].upper()
        if nom.startswith("EXDATE"):
            jours_exception = [_valeur_date(morceau, "EXDATE", refus)
                               for morceau in valeur.split(",")]
            exceptions.extend(jour for jour in jours_exception if jour)
            continue
        courant[nom] = valeur
        parametres[nom] = nom_complet.upper()

    vus: dict[str, Evenement] = {}
    doublons: list[str] = []
    for evenement in evenements:
        if evenement.uid in vus:
            doublons.append(evenement.uid)
            if politique == "ignorer":
                continue
            if politique == "signaler":
                refus.append(f"{evenement.uid} : doublon dans le fichier")
                continue
        vus[evenement.uid] = evenement
    if doublons:
        rapport.append(f"{len(doublons)} doublon(s) traité(s) : {politique}")
    jours = sorted({jour for evenement in vus.values() for jour in evenement.jours()})
    return LectureIcal(tuple(vus.values()), tuple(jours), tuple(rapport), tuple(refus))


def comparer(lecture: LectureIcal, jours_existants) -> tuple[str, ...]:
    """Jours déjà fériés : l'import les signale au lieu de les dupliquer."""
    existants = set(jours_existants)
    return tuple(jour for jour in lecture.jours if jour in existants)
