"""Ordonnanceur XProji : échéance 03h15 Paris, heure d'été et boucle bornée."""
import threading
import time
from datetime import datetime, timedelta, timezone

from backend.app.services import xproji_schedule as schedule


def paris(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=schedule.PARIS)


def test_before_slot_returns_previous_day():
    due = schedule.latest_due(paris(2026, 6, 10, 3, 14))
    assert due == paris(2026, 6, 9, 3, 15)
    assert (due.hour, due.minute) == (3, 15)


def test_at_and_after_slot_return_same_day():
    assert schedule.latest_due(paris(2026, 6, 10, 3, 15)) == paris(2026, 6, 10, 3, 15)
    assert schedule.latest_due(paris(2026, 6, 10, 23, 59)) == paris(2026, 6, 10, 3, 15)


def test_naive_now_is_read_as_paris():
    assert schedule.latest_due(datetime(2026, 6, 10, 4, 0)) == paris(2026, 6, 10, 3, 15)


def test_utc_now_is_converted_to_paris():
    due = schedule.latest_due(datetime(2026, 6, 10, 1, 30, tzinfo=timezone.utc))
    assert due == paris(2026, 6, 10, 3, 15)
    assert due.utcoffset() == timedelta(hours=2)


def test_spring_forward_keeps_0315():
    due = schedule.latest_due(paris(2026, 3, 29, 12, 0))
    assert due == paris(2026, 3, 29, 3, 15)
    assert due.utcoffset() == timedelta(hours=2)
    assert due.astimezone(timezone.utc) == datetime(2026, 3, 29, 1, 15, tzinfo=timezone.utc)
    assert schedule.latest_due(paris(2026, 3, 29, 2, 30)).date().isoformat() == "2026-03-28"


def test_fall_back_keeps_0315():
    due = schedule.latest_due(paris(2026, 10, 25, 12, 0))
    assert due == paris(2026, 10, 25, 3, 15)
    assert due.utcoffset() == timedelta(hours=1)
    assert due.astimezone(timezone.utc) == datetime(2026, 10, 25, 2, 15, tzinfo=timezone.utc)
    assert schedule.latest_due(paris(2026, 10, 24, 12, 0)).utcoffset() == timedelta(hours=2)


def test_fallback_uses_utc_transition_instant(monkeypatch):
    monkeypatch.setattr(schedule, 'PARIS', schedule._ParisTime())
    just_before = datetime(2026, 10, 25, 2, 14, tzinfo=timezone.utc)
    just_after = just_before + timedelta(minutes=1)
    assert schedule.latest_due(just_before).day == 24
    assert schedule.latest_due(just_after).astimezone(timezone.utc) == just_after
    just_before = datetime(2026, 3, 29, 1, 14, tzinfo=timezone.utc)
    just_after = just_before + timedelta(minutes=1)
    assert schedule.latest_due(just_before).day == 28
    assert schedule.latest_due(just_after).astimezone(timezone.utc) == just_after


def test_worker_runs_immediately_and_stops_on_wakeup():
    seen = []
    called = threading.Event()

    def run_due(due):
        seen.append(due)
        called.set()

    worker = schedule.start_worker(run_due)
    try:
        assert called.wait(2), "le worker doit traiter dès le démarrage"
        assert seen[0].tzinfo is not None
        assert (seen[0].hour, seen[0].minute) == (3, 15)
        assert seen[0] == schedule.latest_due(datetime.now(tz=schedule.PARIS))
    finally:
        started = time.monotonic()
        schedule.stop_worker(worker)
        assert time.monotonic() - started < 2
    assert not worker[1].is_alive()


def test_callback_exception_does_not_stop_loop(monkeypatch):
    monkeypatch.setattr(schedule, "TICK_SECONDS", 0.01)
    calls = []
    recovered = threading.Event()

    def run_due(due):
        calls.append(due)
        if len(calls) < 3:
            raise RuntimeError("panne transitoire")
        recovered.set()

    worker = schedule.start_worker(run_due)
    try:
        assert recovered.wait(2), "la boucle doit continuer après une exception"
        assert len(calls) >= 3
    finally:
        schedule.stop_worker(worker)
    assert not worker[1].is_alive()
