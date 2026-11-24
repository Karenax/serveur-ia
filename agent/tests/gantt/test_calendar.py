"""Jours ouvrés : semaine type, exceptions, récurrences et bornes (GAN-C01)."""
from datetime import date, datetime
import os
import pathlib

import pytest

from backend.app.services.gantt.calendar import (
    MAX_AJOUTS, MAX_DECALAGE, MAX_FERIES, MAX_RECHERCHE, CalendrierTravail, compter, decaler, liste,
    precedent, prochain,
)
from backend.app.services.gantt.domain import ContratInvalide, Calendrier

MODULE = pathlib.Path(__file__).resolve().parents[2] / 'backend/app/services/gantt/calendar.py'


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def test_semaine_type_et_jours_voisins():
    calendrier = CalendrierTravail()
    assert prochain(calendrier, '2026-11-27') == date(2026, 11, 30)
    assert precedent(calendrier, '2026-11-30') == date(2026, 11, 27)
    assert prochain(calendrier, date(2026, 11, 27)) == date(2026, 11, 30)
    assert calendrier.travaille('2026-11-28') is False
    assert calendrier.travaille('2026-11-27') is True


def test_decalage_signe_et_nul():
    calendrier = CalendrierTravail()
    assert decaler(calendrier, '2026-11-27', 2) == date(2026, 12, 1)
    assert decaler(calendrier, '2026-11-30', -1) == date(2026, 11, 27)
    assert decaler(calendrier, '2026-11-28', 0) == date(2026, 11, 28)
    assert decaler(calendrier, '2026-11-27', 0) == date(2026, 11, 27)
    assert decaler(calendrier, '2026-11-27', 5) == date(2026, 12, 4)
    assert decaler(calendrier, '2026-12-04', -5) == date(2026, 11, 27)


def test_samedi_ajoute_puis_retour_au_lundi():
    calendrier = CalendrierTravail(ajoutes=['2026-11-28'])
    assert calendrier.travaille('2026-11-28') is True
    assert prochain(calendrier, '2026-11-27') == date(2026, 11, 28)
    assert decaler(calendrier, '2026-11-27', 1) == date(2026, 11, 28)
    assert prochain(calendrier, '2026-11-28') == date(2026, 11, 30)
    assert decaler(calendrier, '2026-11-28', -1) == date(2026, 11, 27)


def test_ferie_du_projet_saute_et_ne_compte_pas():
    calendrier = CalendrierTravail(feries=['2026-11-25'])
    assert calendrier.travaille('2026-11-25') is False
    assert decaler(calendrier, '2026-11-24', 1) == date(2026, 11, 26)
    assert compter(calendrier, '2026-11-23', '2026-11-28') == 4


def test_recurrence_annuelle_et_fin_d_annee():
    calendrier = CalendrierTravail(recurrents=((12, 25), (1, 1)))
    assert decaler(calendrier, '2026-12-24', 1) == date(2026, 12, 28)
    assert decaler(calendrier, '2027-12-24', 1) == date(2027, 12, 27)
    assert decaler(calendrier, '2026-12-31', 1) == date(2027, 1, 4)
    assert compter(calendrier, '2026-12-24', '2027-01-05') == 6


def test_annee_bissextile():
    calendrier = CalendrierTravail()
    assert decaler(calendrier, '2028-02-28', 1) == date(2028, 2, 29)
    assert prochain(calendrier, '2028-02-29') == date(2028, 3, 1)
    assert compter(calendrier, '2028-02-28', '2028-03-01') == 2
    assert compter(calendrier, '2027-03-01', '2027-03-02') == 1


def test_jour_neutre_non_travaille_et_exclu_du_compte():
    calendrier = CalendrierTravail(neutres=['2026-11-26'])
    assert calendrier.travaille('2026-11-26') is False
    assert compter(calendrier, '2026-11-23', '2026-11-28') == 4
    assert prochain(calendrier, '2026-11-25') == date(2026, 11, 27)


def test_calendrier_bloque_refuse_a_la_construction():
    message = refuse(lambda: CalendrierTravail(semaine=(False,) * 7), 'aucun jour ouvré')
    assert 'calendrier/semaine' in str(message)


def test_calendrier_bloque_avec_un_jour_ajoute_reste_calculable():
    calendrier = CalendrierTravail(semaine=(False,) * 7, ajoutes=['2026-11-28'])
    assert calendrier.travaille('2026-11-28') is True
    refuse(lambda: prochain(calendrier, '2026-11-28'), 'fenêtre de recherche')
    assert MAX_RECHERCHE == 366 * 40


def test_comptage_inclusif_exclusif_et_inverse():
    calendrier = CalendrierTravail()
    assert compter(calendrier, '2026-11-02', '2026-11-09') == 5
    assert compter(calendrier, '2026-11-09', '2026-11-02') == -5
    assert compter(calendrier, '2026-11-27', '2026-11-30') == 1
    assert compter(calendrier, '2026-11-27', '2026-11-28') == 1
    assert compter(calendrier, '2026-11-28', '2026-11-28') == 0


def test_liste_des_jours_travailles():
    calendrier = CalendrierTravail(feries=['2026-11-25'])
    assert liste(calendrier, '2026-11-23', '2026-11-28') == [
        date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 27)]
    refuse(lambda: liste(calendrier, '2026-11-28', '2026-11-23'), 'fin exclusive avant le début')


def test_limites_declarees():
    refuse(lambda: CalendrierTravail(feries=['2026-11-%02d' % jour for jour in range(1, 29)] * 8), '200 dates au plus')
    refuse(lambda: CalendrierTravail(ajoutes=['2026-11-%02d' % jour for jour in range(1, 29)] * 19), 'dates au plus')
    refuse(lambda: CalendrierTravail(recurrents=[(mois, 1) for mois in range(1, 13)] * 5), '50 événements au plus')
    refuse(lambda: decaler(CalendrierTravail(), '2026-11-27', MAX_DECALAGE + 1), 'décalage au-delà')
    assert MAX_FERIES == 200 and MAX_AJOUTS == 500


def test_dates_et_valeurs_invalides():
    refuse(lambda: CalendrierTravail(feries=['2026-13-01']), 'date ISO attendue')
    refuse(lambda: CalendrierTravail(feries=[datetime(2026, 11, 25, 12)]), 'date civile attendue')
    refuse(lambda: CalendrierTravail(semaine=(True,) * 6), 'sept jours attendus')
    refuse(lambda: CalendrierTravail(feries=['2026-11-25', '2026-11-25']), 'date répétée')
    refuse(lambda: CalendrierTravail(feries=['2026-11-25'], ajoutes=['2026-11-25']), 'jour déjà férié ou neutre')
    refuse(lambda: CalendrierTravail(recurrents=((13, 1),)), 'mois hors de 1 à 12')
    refuse(lambda: CalendrierTravail(recurrents=((2, 30),)), 'jour inexistant')
    refuse(lambda: decaler(CalendrierTravail(), '2026-11-27', True), 'entier de jours ouvrés attendu')
    refuse(lambda: decaler(CalendrierTravail(), '2026-11-27', 1.5), 'entier de jours ouvrés attendu')
    refuse(lambda: prochain(CalendrierTravail(), 'pas une date'), 'date ISO attendue')


def test_conversion_avec_le_contrat_de_calcul():
    contrat = Calendrier(semaine=(True, True, True, True, False, False, False), feries=('2026-11-25',))
    calendrier = CalendrierTravail.depuis_contrat(contrat, ajoutes=['2026-11-28'])
    assert calendrier.semaine == contrat.semaine
    assert calendrier.feries == ('2026-11-25',)
    assert calendrier.ajoutes == ('2026-11-28',)
    refuse(calendrier.vers_contrat, 'le contrat ne les représente pas encore')
    assert CalendrierTravail.depuis_contrat(contrat).vers_contrat() == contrat
    refuse(lambda: CalendrierTravail.depuis_contrat({'semaine': [True] * 7}), 'objet Calendrier attendu')


def test_dictionnaire_de_calendrier():
    calendrier = CalendrierTravail(feries=['2026-11-25'], recurrents=[(5, 1)], neutres=['2026-11-26'])
    document = calendrier.vers_dict()
    assert document['semaine']['lundi'] is True and document['semaine']['samedi'] is False
    assert document['feries'] == ['2026-11-25']
    assert document['recurrents'] == [{'mois': 5, 'jour': 1}]
    assert document['neutres'] == ['2026-11-26']


def test_resultat_independant_de_la_machine(monkeypatch):
    cases = [('2026-11-27', 2), ('2028-02-28', 1), ('2026-12-31', 1)]
    horloge = ('.now(', '.today(', 'utcnow', 'tzinfo', 'timezone', 'time.time', 'localtime(', 'gmtime(', 'import time')
    source = MODULE.read_text(encoding='utf-8')
    assert not any(appel in source for appel in horloge)
    resultats = []
    for fuseau in ('UTC', 'Pacific/Kiritimati', 'America/Adak'):
        monkeypatch.setenv('TZ', fuseau)
        calendrier = CalendrierTravail(recurrents=((12, 25), (1, 1)))
        resultats.append([decaler(calendrier, jour, nombre) for jour, nombre in cases])
    assert resultats[0] == resultats[1] == resultats[2]
