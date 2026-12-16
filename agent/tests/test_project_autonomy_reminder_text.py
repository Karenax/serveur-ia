"""Lecture des rappels français : échéances explicites, délais et refus."""
from datetime import date, datetime, timezone

import pytest

from backend.app.services import project_autonomy_reminder_text as reminder
from backend.app.services.xproji_schedule import PARIS


def paris(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=PARIS)


# Mardi 15 décembre 2026, 10 h à Paris.
NOW = paris(2026, 12, 15, 10, 0)


def test_iso_and_numeric_dates_are_read_with_the_given_hour():
    assert reminder.parse_reminder("Relancer le client 2026-12-18 à 9h", NOW) == paris(2026, 12, 18, 9)
    assert reminder.parse_reminder("Relancer 18/12/2026", NOW) == paris(2026, 12, 18, 9)
    assert reminder.parse_reminder("Relancer 18-12-2026 14h30", NOW) == paris(2026, 12, 18, 14, 30)


def test_time_forms_and_default_hour():
    assert reminder.parse_reminder("Rappelle-moi demain", NOW) == paris(2026, 12, 16, 9)
    assert reminder.parse_reminder("Rappelle-moi demain 9h30", NOW) == paris(2026, 12, 16, 9, 30)
    assert reminder.parse_reminder("Rappelle-moi demain à 18:05", NOW) == paris(2026, 12, 16, 18, 5)
    assert reminder.parse_reminder("Rappelle-moi demain 8 h", NOW) == paris(2026, 12, 16, 8)


def test_weekdays_use_the_next_occurrence():
    assert reminder.parse_reminder("Point jeudi", NOW) == paris(2026, 12, 17, 9)
    assert reminder.parse_reminder("Point jeudi 14h", NOW) == paris(2026, 12, 17, 14)
    assert reminder.parse_reminder("Point jeudi prochain", NOW) == paris(2026, 12, 17, 9)
    assert reminder.parse_reminder("Point lundi", NOW) == paris(2026, 12, 21, 9)


def test_same_weekday_needs_prochain_to_be_unambiguous():
    thursday = paris(2026, 12, 17, 8, 0)
    assert reminder.parse_reminder("Point jeudi", thursday) is None
    assert reminder.parse_reminder("Point jeudi prochain", thursday) == paris(2026, 12, 24, 9)


def test_delays_in_days_and_weeks():
    assert reminder.parse_reminder("Relancer dans 3 jours", NOW) == paris(2026, 12, 18, 9)
    assert reminder.parse_reminder("Relancer dans 2 semaines", NOW) == paris(2026, 12, 29, 9)
    assert reminder.parse_reminder("Relancer dans 0 jours", NOW) is None


def test_month_names_require_a_year():
    assert reminder.parse_reminder("Livrer le 12 janvier 2027", NOW) == paris(2027, 1, 12, 9)
    assert reminder.parse_reminder("Livrer le 1er février 2027 8h", NOW) == paris(2027, 2, 1, 8)
    assert reminder.parse_reminder("Livrer le 12 janvier", NOW) is None


def test_past_impossible_and_out_of_range_values_are_refused():
    assert reminder.parse_reminder("Relancer 14/12/2026", NOW) is None
    assert reminder.parse_reminder("Relancer 15/12/2026 9h", NOW) is None
    assert reminder.parse_reminder("Relancer 15/12/2026 18h", NOW) == paris(2026, 12, 15, 18)
    assert reminder.parse_reminder("Relancer 31/02/2027", NOW) is None
    assert reminder.parse_reminder("Relancer 2026-13-01", NOW) is None
    assert reminder.parse_reminder("Relancer 18/12/2026 à 25h", NOW) is None


def test_ambiguous_text_is_refused():
    assert reminder.parse_reminder("Relancer lundi ou mardi", NOW) is None
    assert reminder.parse_reminder("Relancer jeudi 9h ou 14h", NOW) is None
    assert reminder.parse_reminder("Relancer demain puis 18/12/2026", NOW) is None


def test_text_without_date_naive_now_or_empty_text_is_refused():
    assert reminder.parse_reminder("Relancer le client", NOW) is None
    assert reminder.parse_reminder("", NOW) is None
    assert reminder.parse_reminder("   ", NOW) is None
    assert reminder.parse_reminder(None, NOW) is None
    assert reminder.parse_reminder("demain", datetime(2026, 12, 15, 10)) is None


def test_result_keeps_the_timezone_of_now():
    utc_now = datetime(2026, 12, 15, 10, tzinfo=timezone.utc)
    assert reminder.parse_reminder("demain", utc_now) == datetime(2026, 12, 16, 9, tzinfo=timezone.utc)


def test_add_workdays_skips_weekends():
    # Vendredi 18 -> lundi 21.
    assert reminder.add_workdays(date(2026, 12, 18), 1) == date(2026, 12, 21)
    # Lundi 14 + 5 jours ouvrés -> lundi 21.
    assert reminder.add_workdays(date(2026, 12, 14), 5) == date(2026, 12, 21)
    # Samedi 19 -> lundi 21.
    assert reminder.add_workdays(date(2026, 12, 19), 1) == date(2026, 12, 21)
    # Mardi 15 + 3 -> vendredi 18.
    assert reminder.add_workdays(date(2026, 12, 15), 3) == date(2026, 12, 18)


def test_add_workdays_moves_nothing_for_zero_and_refuses_a_negative_count():
    assert reminder.add_workdays(date(2026, 12, 19), 0) == date(2026, 12, 19)
    with pytest.raises(ValueError):
        reminder.add_workdays(date(2026, 12, 15), -1)
    with pytest.raises(TypeError):
        reminder.add_workdays(date(2026, 12, 15), True)
