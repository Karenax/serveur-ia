"""Créneaux quotidiens et hebdomadaires des passages d'autonomie d'un projet.

Les créneaux sont décrits par un petit dictionnaire : fuseau IANA (``timezone``),
heure quotidienne et hebdomadaire ``HH:MM`` ou ``None`` (désactivé), et jour de la
semaine (``weekday`` 0 = lundi, 6 = dimanche). Les fonctions ne rendent que des
horodatages UTC, sans rattrapage multiple : un créneau oublié n'est signalé qu'une
fois, et seulement s'il reste dans la fenêtre demandée.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

from .xproji_schedule import PARIS

DEFAULTS = {
    "timezone": "Europe/Paris",
    "daily": "07:00",
    "weekly": "06:00",
    "weekday": 0,
}

_MAX_DAYS_AHEAD = 8


def resolve_zone(name) -> tzinfo:
    if name == "Europe/Paris":
        return PARIS
    if name in {"UTC", "Etc/UTC", "GMT"}:
        return timezone.utc
    return ZoneInfo(name)


def _settings(settings) -> dict:
    merged = dict(DEFAULTS)
    if isinstance(settings, dict):
        merged.update({key: value for key, value in settings.items() if key in merged})
    return merged


def _parse_hour(value) -> time | None:
    """Heure ``HH:MM`` du réglage, ou ``None`` si le créneau est désactivé ou illisible."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def _parse_weekday(value) -> int:
    try:
        weekday = int(value)
    except (TypeError, ValueError):
        return int(DEFAULTS["weekday"])
    return weekday if 0 <= weekday <= 6 else int(DEFAULTS["weekday"])


def _instants(day: date, hour: time, zone: tzinfo) -> list[datetime]:
    """Instants UTC d'une heure locale, y compris aux changements d'heure."""
    naive = datetime.combine(day, hour)
    valid = []
    for fold in (0, 1):
        candidate = naive.replace(tzinfo=zone, fold=fold)
        if candidate.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == naive:
            valid.append(candidate.astimezone(timezone.utc))
    if valid:
        return [min(valid)]
    # Une heure supprimée est décalée de la durée du saut.
    before = (naive - timedelta(hours=3)).replace(tzinfo=zone)
    return [(naive - before.utcoffset()).replace(tzinfo=timezone.utc)]


def _occurrences(hour: time, zone: tzinfo, start: date, days: int,
                 weekday: int | None = None) -> list[datetime]:
    found = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        if weekday is not None and day.weekday() != weekday:
            continue
        found.extend(_instants(day, hour, zone))
    return sorted(found)


def _next_occurrence(hour: time | None, zone: tzinfo, now: datetime,
                     weekday: int | None = None) -> float | None:
    if hour is None:
        return None
    start = now.astimezone(zone).date()
    for instant in _occurrences(hour, zone, start, _MAX_DAYS_AHEAD, weekday):
        if instant > now:
            return instant.timestamp()
    return None


def _last_occurrence(hour: time | None, zone: tzinfo, after: datetime, now: datetime,
                     weekday: int | None = None) -> float | None:
    if hour is None:
        return None
    start = now.astimezone(zone).date() - timedelta(days=_MAX_DAYS_AHEAD)
    candidates = [instant for instant in
                  _occurrences(hour, zone, start, _MAX_DAYS_AHEAD * 2, weekday)
                  if after < instant <= now]
    return max(candidates).timestamp() if candidates else None


def next_slots(settings: dict, now: float) -> tuple[float | None, float | None]:
    """Prochains créneaux quotidien et hebdomadaire, strictement après ``now``."""
    config = _settings(settings)
    zone = resolve_zone(config["timezone"])
    current = datetime.fromtimestamp(float(now), tz=timezone.utc)
    daily = _next_occurrence(_parse_hour(config["daily"]), zone, current)
    weekly = _next_occurrence(_parse_hour(config["weekly"]), zone, current,
                              _parse_weekday(config["weekday"]))
    return daily, weekly


def due_slots(settings: dict, after: float, now: float) -> tuple[float | None, float | None]:
    """Derniers créneaux atteints dans ``]after, now]``, sans rattrapage multiple."""
    config = _settings(settings)
    zone = resolve_zone(config["timezone"])
    current = datetime.fromtimestamp(float(now), tz=timezone.utc)
    reference = datetime.fromtimestamp(float(after), tz=timezone.utc)
    if reference >= current:
        return None, None
    daily = _last_occurrence(_parse_hour(config["daily"]), zone, reference, current)
    weekly = _last_occurrence(_parse_hour(config["weekly"]), zone, reference, current,
                              _parse_weekday(config["weekday"]))
    return daily, weekly


__all__ = ["DEFAULTS", "resolve_zone", "next_slots", "due_slots"]
