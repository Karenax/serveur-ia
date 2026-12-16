"""Tests des créneaux d'autonomie (fuseau, semaine, changements d'heure)."""
from datetime import datetime, timezone

from backend.app.services import project_autonomy_calendar as calendar

PARIS = calendar.resolve_zone("Europe/Paris")
MONDAY = (2026, 1, 5)
TUESDAY = (2026, 1, 6)


def paris(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=PARIS).timestamp()


def local(instant):
    return datetime.fromtimestamp(instant, tz=PARIS)


def test_defaults():
    assert calendar.DEFAULTS == {
        "timezone": "Europe/Paris",
        "daily": "07:00",
        "weekly": "06:00",
        "weekday": 0,
    }


def test_next_slots_returns_same_day_slots():
    daily, weekly = calendar.next_slots(calendar.DEFAULTS, paris(*MONDAY, 5, 0))
    assert local(daily) == datetime(2026, 1, 5, 7, 0, tzinfo=PARIS)
    assert local(weekly) == datetime(2026, 1, 5, 6, 0, tzinfo=PARIS)


def test_next_slots_is_strictly_after_now():
    daily, weekly = calendar.next_slots(calendar.DEFAULTS, paris(*MONDAY, 7, 0))
    assert local(daily) == datetime(2026, 1, 6, 7, 0, tzinfo=PARIS)
    weekly_after = calendar.next_slots(calendar.DEFAULTS, paris(*MONDAY, 6, 0))[1]
    assert local(weekly_after) == datetime(2026, 1, 12, 6, 0, tzinfo=PARIS)


def test_next_weekly_follows_configured_weekday():
    settings = {**calendar.DEFAULTS, "weekday": 6}
    _, weekly = calendar.next_slots(settings, paris(*MONDAY, 12, 0))
    assert local(weekly) == datetime(2026, 1, 11, 6, 0, tzinfo=PARIS)
    assert local(weekly).weekday() == 6


def test_due_slots_reports_latest_reached_slots():
    settings = {**calendar.DEFAULTS, "weekday": 6}
    daily, weekly = calendar.due_slots(
        settings, paris(*MONDAY, 5, 0), paris(2026, 1, 11, 12, 0))
    assert local(daily) == datetime(2026, 1, 11, 7, 0, tzinfo=PARIS)
    assert local(weekly) == datetime(2026, 1, 11, 6, 0, tzinfo=PARIS)


def test_due_slots_does_not_catch_up_each_missed_day():
    daily, _ = calendar.due_slots(calendar.DEFAULTS, paris(2026, 1, 1), paris(2026, 1, 11, 12, 0))
    assert local(daily) == datetime(2026, 1, 11, 7, 0, tzinfo=PARIS)


def test_due_slots_ignores_window_without_slot():
    daily, weekly = calendar.due_slots(calendar.DEFAULTS, paris(*MONDAY, 7, 0), paris(*MONDAY, 8, 0))
    assert daily is None
    assert weekly is None


def test_due_slots_empty_window_is_none():
    daily, weekly = calendar.due_slots(calendar.DEFAULTS, paris(*MONDAY, 9, 0), paris(*MONDAY, 8, 0))
    assert (daily, weekly) == (None, None)


def test_disabled_and_invalid_settings_are_ignored():
    settings = {"timezone": "Europe/Paris", "daily": None, "weekly": "25:00", "weekday": 99}
    daily, weekly = calendar.next_slots(settings, paris(*TUESDAY, 0, 0))
    assert daily is None
    assert weekly is None


def test_daily_slot_survives_spring_forward():
    daily, _ = calendar.next_slots(calendar.DEFAULTS, paris(2026, 3, 29, 0, 0))
    assert local(daily) == datetime(2026, 3, 29, 7, 0, tzinfo=PARIS)
    assert local(daily).utcoffset().total_seconds() == 2 * 3600


def test_daily_slot_survives_fall_back():
    daily, _ = calendar.next_slots(calendar.DEFAULTS, paris(2026, 10, 25, 0, 0))
    assert local(daily) == datetime(2026, 10, 25, 7, 0, tzinfo=PARIS)
    assert local(daily).utcoffset().total_seconds() == 3600


def test_due_slots_across_spring_forward():
    settings = {**calendar.DEFAULTS, "weekly": None}
    daily, _ = calendar.due_slots(settings, paris(2026, 3, 28, 8, 0), paris(2026, 3, 29, 8, 0))
    assert daily == datetime(2026, 3, 29, 5, 0, tzinfo=timezone.utc).timestamp()


def test_nonexistent_local_time_moves_after_the_jump():
    settings = {**calendar.DEFAULTS, "daily": "02:30", "weekly": None}
    daily, weekly = calendar.next_slots(settings, paris(2026, 3, 29, 0, 0))
    assert weekly is None
    assert local(daily).date().isoformat() == "2026-03-29"
    assert local(daily) > datetime(2026, 3, 29, 3, 0, tzinfo=PARIS)


def test_custom_timezone_is_used():
    settings = {"timezone": "UTC", "daily": "09:00", "weekly": None, "weekday": 0}
    daily, _ = calendar.next_slots(settings, paris(2026, 1, 5, 0, 0))
    assert daily == datetime(2026, 1, 5, 9, 0, tzinfo=timezone.utc).timestamp()


def test_ambiguous_time_is_scheduled_only_once():
    settings = {**calendar.DEFAULTS, "daily": "02:30", "weekly": None}
    first = datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc).timestamp()
    between = datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc).timestamp()
    after_second = datetime(2026, 10, 25, 2, 0, tzinfo=timezone.utc).timestamp()
    assert calendar.next_slots(settings, first - 60) == (first, None)
    assert calendar.due_slots(settings, between, after_second) == (None, None)
