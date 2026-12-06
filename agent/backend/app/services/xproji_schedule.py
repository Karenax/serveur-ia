"""Petit ordonnanceur Paris pour la synchronisation nocturne XProji.

Le worker ne persiste rien : il transmet l'échéance Paris la plus récente au
callback, qui gère lui-même bail, persistance, reprises et désactivation.
"""
import calendar
import logging
import threading
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCHEDULE_HOUR = 5
SCHEDULE_MINUTE = 15
SCHEDULE_LABEL = f'{SCHEDULE_HOUR:02d} h {SCHEDULE_MINUTE:02d} · heure de Paris'
TICK_SECONDS = 30
_LOG = logging.getLogger(__name__)


class _ParisTime(tzinfo):
    """Europe/Paris sans dépendance à tzdata (règles UE depuis 1996)."""

    def utcoffset(self, dt):
        return timedelta(hours=2 if _is_dst(dt) else 1)

    def dst(self, dt):
        return timedelta(hours=1 if _is_dst(dt) else 0)

    def tzname(self, dt):
        return "CEST" if _is_dst(dt) else "CET"

    def fromutc(self, value):
        utc = value.replace(tzinfo=None)
        start = datetime.combine(_last_sunday(utc.year, 3), time(1))
        end = datetime.combine(_last_sunday(utc.year, 10), time(1))
        local = utc + timedelta(hours=2 if start <= utc < end else 1)
        return local.replace(tzinfo=self, fold=int(end <= utc < end + timedelta(hours=1)))


def _last_sunday(year, month):
    day = calendar.monthrange(year, month)[1]
    value = date(year, month, day)
    while value.weekday() != 6:
        value -= timedelta(days=1)
    return value


def _is_dst(dt):
    if dt is None:
        return False
    local = dt.replace(tzinfo=None)
    start = datetime.combine(_last_sunday(local.year, 3), time(2, 0))
    end = datetime.combine(_last_sunday(local.year, 10), time(3, 0))
    if end - timedelta(hours=1) <= local < end and dt.fold:
        return False
    return start <= local < end


try:
    PARIS = ZoneInfo("Europe/Paris")
except ZoneInfoNotFoundError:  # tzdata absent sous Windows
    PARIS = _ParisTime()


def latest_due(now):
    """Dernière échéance atteinte, exprimée en heure de Paris."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=PARIS)
    else:
        now = now.astimezone(PARIS)
    due = datetime.combine(now.date(), time(SCHEDULE_HOUR, SCHEDULE_MINUTE), tzinfo=PARIS)
    if due > now:
        due = datetime.combine(now.date() - timedelta(days=1),
                               time(SCHEDULE_HOUR, SCHEDULE_MINUTE), tzinfo=PARIS)
    return due


def _loop(run_due, stop):
    while not stop.is_set():
        try:
            run_due(latest_due(datetime.now(tz=timezone.utc)))
        except Exception as exc:
            _LOG.warning("Ordonnanceur XProji : traitement en échec (%s)", type(exc).__name__)
        stop.wait(TICK_SECONDS)


def start_worker(run_due):
    """Démarre la boucle (exécution immédiate puis toutes les ~30 s)."""
    stop = threading.Event()
    thread = threading.Thread(target=_loop, args=(run_due, stop),
                              name="xproji-schedule", daemon=True)
    thread.start()
    return stop, thread


def stop_worker(worker):
    """Réveille la boucle et attend son arrêt."""
    stop, thread = worker
    stop.set()
    if thread is not threading.current_thread():
        thread.join(timeout=TICK_SECONDS + 5)


__all__ = ["PARIS", "latest_due", "start_worker", "stop_worker"]
