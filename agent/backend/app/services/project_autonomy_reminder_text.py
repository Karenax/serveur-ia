"""Lecture pure d'un rappel écrit en français, sans consulter aucune donnée.

``parse_reminder`` relève une seule échéance dans un texte libre : date ISO,
date numérique française, mois écrit, ``demain``, jour de la semaine, ou délai
``dans N jours`` / ``dans N semaines``. Une heure explicite (``9h``, ``9h30``,
``9:30``) s'applique à l'échéance, sinon l'heure de rappel par défaut est 9 h.
Le texte est refusé dès qu'il reste ambigu (deux échéances ou deux heures
différentes, jour de la semaine non précisé qui tombe aujourd'hui) ou invalide,
et toute échéance révolue est ignorée. Les réunions ne sont jamais résolues ici :
le module n'accède ni aux projets ni à l'agenda.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, time, timedelta

DEFAULT_HOUR = 9
MAX_DELAY_DAYS = 3660

_WEEKDAYS = {
    "lundi": 0,
    "mardi": 1,
    "mercredi": 2,
    "jeudi": 3,
    "vendredi": 4,
    "samedi": 5,
    "dimanche": 6,
}

_MONTHS = {
    "janvier": 1,
    "fevrier": 2,
    "mars": 3,
    "avril": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7,
    "aout": 8,
    "septembre": 9,
    "octobre": 10,
    "novembre": 11,
    "decembre": 12,
}

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_MONTH_DATE = re.compile(
    r"\b(\d{1,2})(?:er|e)?\s+(" + "|".join(_MONTHS) + r")\s+(\d{4})\b")
_TOMORROW = re.compile(r"\bdemain\b")
_TODAY = re.compile(r"\baujourd['’]hui\b")
_WEEKDAY = re.compile(
    r"\b(" + "|".join(_WEEKDAYS) + r")\b(?:\s+(prochain)\b)?")
_COUNTS = dict(zip(("un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix",
                    "onze", "douze", "treize", "quatorze", "quinze", "seize"), range(1, 17), strict=True))
_COUNTS["une"] = 1
_DELAY = re.compile(r"\bdans\s+(\d{1,4}|" + "|".join(_COUNTS) + r")\s+(jours?|semaines?)\b")
_TIME_HM = re.compile(r"(?<![\d/.:-])(\d{1,2})\s*[h:]\s*(\d{2})(?![\d])")
_TIME_H = re.compile(r"(?<![\d/.:-])(\d{1,2})\s*h(?![\d])")


def _fold(value: str) -> str:
    """Minuscules sans accents ni espaces superflus, pour une lecture robuste."""
    decomposed = unicodedata.normalize("NFKD", value)
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(plain.casefold().split())


def _explicit_day(year, month, day) -> date | None:
    try:
        return date(int(year), int(month), int(day))
    except ValueError:
        return None


def _explicit_times(folded: str) -> set[tuple[int, int]]:
    found = {(int(hour), int(minute)) for hour, minute in _TIME_HM.findall(folded)}
    found.update((int(hour), 0) for hour in _TIME_H.findall(folded))
    return found


def _explicit_days(folded: str) -> set[date] | None:
    """Jours cités dans le texte, ou ``None`` si l'un d'eux est illisible."""
    found: set[date] = set()
    for year, month, day in _ISO_DATE.findall(folded):
        resolved = _explicit_day(year, month, day)
        if resolved is None:
            return None
        found.add(resolved)
    for day, month, year in _NUMERIC_DATE.findall(folded):
        resolved = _explicit_day(year, month, day)
        if resolved is None:
            return None
        found.add(resolved)
    for day, month, year in _MONTH_DATE.findall(folded):
        resolved = _explicit_day(year, _MONTHS[month], day)
        if resolved is None:
            return None
        found.add(resolved)
    return found


def _weekday_day(name: str, prochain: str, today: date) -> date | None:
    """Prochaine occurrence du jour ; ``None`` si le jour même reste ambigu."""
    delta = (_WEEKDAYS[name] - today.weekday()) % 7
    if prochain:
        delta = delta or 7
    elif delta == 0:
        return None
    return today + timedelta(days=delta)


def parse_reminder(text: str, now: datetime) -> datetime | None:
    """Échéance unique exprimée dans ``text``, dans le fuseau de ``now``.

    Rend ``None`` pour un texte vide, une date révolue, une date impossible ou
    une formulation ambiguë. ``now`` doit être un horodatage conscient du fuseau.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    if now.tzinfo is None or now.utcoffset() is None:
        return None

    folded = _fold(text)
    today = now.date()

    times = _explicit_times(folded)
    if len(times) > 1:
        return None
    if times:
        hour, minute = next(iter(times))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
    else:
        hour, minute = DEFAULT_HOUR, 0

    days = _explicit_days(folded)
    if days is None:
        return None
    if _TOMORROW.search(folded):
        days.add(today + timedelta(days=1))
    if _TODAY.search(folded):
        days.add(today)
    for name, prochain in _WEEKDAY.findall(folded):
        resolved = _weekday_day(name, prochain, today)
        if resolved is None:
            return None
        days.add(resolved)
    for count, unit in _DELAY.findall(folded):
        amount = int(count) if count.isdecimal() else _COUNTS[count]
        if amount <= 0:
            return None
        step = 7 * amount if unit.startswith("semaine") else amount
        if step > MAX_DELAY_DAYS:
            return None
        days.add(today + timedelta(days=step))

    if len(days) != 1:
        return None
    moment = datetime.combine(next(iter(days)), time(hour, minute), tzinfo=now.tzinfo)
    return moment if moment > now else None


def add_workdays(start: date, count: int) -> date:
    """Décale ``start`` de ``count`` jours ouvrés (lundi-vendredi).

    ``count`` nul rend la date inchangée, même un week-end. Un compte négatif
    est refusé : le décalage se fait uniquement vers l'avant.
    """
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError("Le nombre de jours ouvrés doit être un entier.")
    if count < 0:
        raise ValueError("Le nombre de jours ouvrés ne peut pas être négatif.")
    day = start
    remaining = count
    while remaining:
        day += timedelta(days=1)
        if day.weekday() < 5:
            remaining -= 1
    return day


__all__ = ["DEFAULT_HOUR", "parse_reminder", "add_workdays"]
