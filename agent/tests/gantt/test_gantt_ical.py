"""Tests de l'import iCalendar (GAN-G04)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange import ical


def calendrier(*evenements):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + "".join(evenements) +
            "END:VCALENDAR\r\n")


def evenement(uid, debut, fin=None, rrule=None, exdate=None, resume="Férié"):
    morceaux = ["BEGIN:VEVENT", f"UID:{uid}", f"SUMMARY:{resume}", f"DTSTART;VALUE=DATE:{debut}"]
    if fin:
        morceaux.append(f"DTEND;VALUE=DATE:{fin}")
    if rrule:
        morceaux.append(f"RRULE:{rrule}")
    if exdate:
        morceaux.append(f"EXDATE;VALUE=DATE:{exdate}")
    morceaux.append("END:VEVENT")
    return "\r\n".join(morceaux) + "\r\n"


def test_un_evenement_simple_est_lu():
    lecture = ical.lire(calendrier(evenement("e1", "20270215")))
    assert lecture.evenements[0].debut == "2027-02-15"
    assert lecture.jours == ("2027-02-15",)


def test_une_ligne_pliee_est_depliee():
    contenu = calendrier(
        "BEGIN:VEVENT\r\nUID:e1\r\nSUMMARY:Jour fé\r\n rié\r\n"
        "DTSTART;VALUE=DATE:20270215\r\nEND:VEVENT\r\n")
    lecture = ical.lire(contenu)
    assert lecture.evenements[0].debut == "2027-02-15"
    assert lecture.evenements[0].resume == "Jour férié"


def test_une_recurrence_hebdomadaire_est_developpee():
    lecture = ical.lire(calendrier(evenement("e1", "20270215", rrule="FREQ=WEEKLY;BYDAY=MO;COUNT=3")))
    assert lecture.evenements[0].occurrences == ("2027-02-15", "2027-02-22", "2027-03-01")
    assert len(lecture.jours) == 3


def test_une_recurrence_bornee_par_until():
    lecture = ical.lire(calendrier(evenement("e1", "20270215", rrule="FREQ=WEEKLY;BYDAY=MO;UNTIL=20270301")))
    assert lecture.evenements[0].occurrences == ("2027-02-15", "2027-02-22", "2027-03-01")


def test_une_exception_est_retiree():
    lecture = ical.lire(calendrier(
        evenement("e1", "20270215", rrule="FREQ=WEEKLY;BYDAY=MO;COUNT=3", exdate="20270222")))
    assert "2027-02-22" not in lecture.evenements[0].occurrences
    assert any("exception" in message for message in lecture.rapport)


def test_un_evenement_horodate_est_ramene_a_sa_date():
    contenu = calendrier(
        "BEGIN:VEVENT\r\nUID:e1\r\nSUMMARY:Réunion\r\nDTSTART:20270215T090000Z\r\n"
        "END:VEVENT\r\n")
    lecture = ical.lire(contenu)
    assert lecture.evenements[0].debut == "2027-02-15"
    assert lecture.evenements[0].journee_entiere is False
    assert any("horodaté" in message for message in lecture.rapport)


def test_un_doublon_est_signale_par_defaut():
    contenu = calendrier(evenement("e1", "20270215"), evenement("e1", "20270216"))
    lecture = ical.lire(contenu)
    assert len(lecture.evenements) == 1
    assert any("doublon" in message for message in lecture.refus)


def test_un_doublon_peut_etre_remplace():
    contenu = calendrier(evenement("e1", "20270215"), evenement("e1", "20270216"))
    lecture = ical.lire(contenu, politique="remplacer")
    assert lecture.evenements[0].debut == "2027-02-16"


def test_une_politique_inconnue_est_refusee():
    with pytest.raises(ContratInvalide):
        ical.lire(calendrier(), politique="fusionner")


def test_un_contenu_sans_entete_est_refuse():
    with pytest.raises(ContratInvalide):
        ical.lire("BEGIN:VEVENT\r\nEND:VEVENT\r\n")


def test_un_evenement_sans_debut_est_refuse_localement():
    contenu = calendrier("BEGIN:VEVENT\r\nUID:e1\r\nSUMMARY:Sans date\r\nEND:VEVENT\r\n")
    lecture = ical.lire(contenu)
    assert lecture.evenements == ()
    assert "DTSTART absent" in lecture.refus[0]


def test_une_recurrence_non_prise_en_charge_est_nommee():
    lecture = ical.lire(calendrier(
        evenement("e1", "20270215", rrule="FREQ=MONTHLY;BYMONTHDAY=15")))
    assert any("MONTHLY" in message for message in lecture.refus)
    assert lecture.evenements[0].debut == "2027-02-15"


def test_les_jours_deja_feries_sont_signales():
    lecture = ical.lire(calendrier(evenement("e1", "20270215")))
    assert ical.comparer(lecture, ["2027-02-15", "2027-05-01"]) == ("2027-02-15",)
    assert ical.comparer(lecture, []) == ()
