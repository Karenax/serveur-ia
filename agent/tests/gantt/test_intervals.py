"""Intervalles : durée ouvrée, fins exclusive et affichée, jalons et sérialisation (GAN-C02)."""
from datetime import date, datetime
import pathlib

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.domain import ContratInvalide, Tache
from backend.app.services.gantt.intervals import (
    MAX_DUREE, Intervalle, diagnostics, duree, fin_affichee, fin_exclue, intervalle, normaliser, planifier, sans_date,
)

MODULE = pathlib.Path(__file__).resolve().parents[2] / 'backend/app/services/gantt/intervals.py'
CALENDRIER = CalendrierTravail()


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def test_tache_d_un_jour_finit_le_jour_affiche():
    valeur = intervalle('2026-11-27', 1, CALENDRIER)
    assert (valeur.debut, valeur.fin_affichee) == (date(2026, 11, 27), date(2026, 11, 27))
    assert valeur.fin_exclusive == date(2026, 11, 30)
    assert (valeur.duree, valeur.jalon, valeur.normalise) == (1, False, False)


def test_deux_jours_traversent_le_week_end():
    valeur = intervalle('2026-11-27', 2, CALENDRIER)
    assert (valeur.fin_affichee, valeur.fin_exclusive) == (date(2026, 11, 30), date(2026, 12, 1))


def test_cinq_jours_depuis_un_lundi():
    valeur = intervalle('2026-11-30', 5, CALENDRIER)
    assert (valeur.fin_affichee, valeur.fin_exclusive) == (date(2026, 12, 4), date(2026, 12, 7))


def test_zero_jour_garde_la_date():
    valeur = intervalle('2026-11-28', 0, CALENDRIER)
    assert (valeur.debut, valeur.fin_exclusive, valeur.fin_affichee) == (date(2026, 11, 28),) * 3
    assert (valeur.duree, valeur.jalon) == (0, False)


def test_jalon_de_duree_nulle_garde_sa_date_non_ouvree():
    valeur = intervalle('2026-11-28', 0, CALENDRIER, jalon=True)
    assert (valeur.debut, valeur.fin_affichee, valeur.duree, valeur.jalon) == (date(2026, 11, 28), date(2026, 11, 28), 0, True)
    assert valeur.normalise is False


def test_jalon_de_duree_non_nulle_traite_comme_zero_et_signale():
    tache = Tache('1', 'Jalon historique', type='jalon', duree=2, debut='2026-11-28')
    valeur = normaliser(tache, CALENDRIER)
    assert (valeur.duree, valeur.jalon, valeur.debut) == (0, True, date(2026, 11, 28))
    assert diagnostics(tache) == ['jalon de durée 2 : traité comme durée zéro']
    assert diagnostics(Tache('2', 'Jalon', type='jalon', duree=0, debut='2026-11-28')) == []


def test_tache_sans_date_reste_visible_sans_intervalle():
    tache = Tache('1', 'À planifier')
    assert sans_date(tache) is True
    assert normaliser(tache, CALENDRIER) is None
    assert diagnostics(tache) == []
    with pytest.raises(ContratInvalide):
        sans_date({'cle': '1'})
    assert planifier([Tache('1', 'Sans date'), Tache('2', 'Datée', debut='2026-11-27', duree=1)], CALENDRIER).keys() == {'2'}


def test_debut_non_ouvre_decale_et_signale():
    valeur = intervalle('2026-11-28', 1, CALENDRIER)
    assert (valeur.debut_saisi, valeur.debut, valeur.fin_affichee) == (date(2026, 11, 28), date(2026, 11, 30), date(2026, 11, 30))
    assert valeur.normalise is True
    assert intervalle('2026-11-29', 2, CALENDRIER).debut == date(2026, 11, 30)


def test_ferie_dans_la_duree():
    calendrier = CalendrierTravail(feries=['2026-11-25'])
    valeur = intervalle('2026-11-24', 2, calendrier)
    assert (valeur.fin_affichee, valeur.fin_exclusive) == (date(2026, 11, 26), date(2026, 11, 27))
    assert duree('2026-11-24', '2026-11-27', calendrier) == 2


def test_samedi_ajoute_compte_comme_jour_ouvre():
    calendrier = CalendrierTravail(ajoutes=['2026-11-28'])
    valeur = intervalle('2026-11-27', 2, calendrier)
    assert (valeur.fin_affichee, valeur.fin_exclusive) == (date(2026, 11, 28), date(2026, 11, 30))


def test_duree_deduite_de_deux_dates():
    assert duree('2026-11-27', '2026-11-30', CALENDRIER) == 1
    assert duree('2026-11-02', '2026-11-09', CALENDRIER) == 5
    assert duree('2026-11-27', '2026-11-27', CALENDRIER) == 0
    refuse(lambda: duree('2026-11-30', '2026-11-27', CALENDRIER), 'fin exclusive avant le début')


def test_aides_de_fin_coherentes_avec_l_intervalle():
    for jalon in (False, True):
        valeur = intervalle('2026-11-24', 3, CALENDRIER, jalon=jalon)
        assert fin_affichee('2026-11-24', 3, CALENDRIER, jalon=jalon) == valeur.fin_affichee
        assert fin_exclue('2026-11-24', 3, CALENDRIER, jalon=jalon) == valeur.fin_exclusive


def test_duree_et_dates_invalides():
    refuse(lambda: intervalle('2026-11-27', -1, CALENDRIER), 'borne de 0 à')
    refuse(lambda: intervalle('2026-11-27', MAX_DUREE + 1, CALENDRIER), 'borne de 0 à')
    refuse(lambda: intervalle('2026-11-27', True, CALENDRIER), 'entier de jours ouvrés attendu')
    refuse(lambda: intervalle('2026-11-27', 1.5, CALENDRIER), 'entier de jours ouvrés attendu')
    refuse(lambda: intervalle('2026-13-01', 1, CALENDRIER), 'date ISO attendue')
    refuse(lambda: intervalle(datetime(2026, 11, 27, 9), 1, CALENDRIER), 'date civile attendue')
    refuse(lambda: intervalle('2026-11-27', 1, {'semaine': [True] * 7}), 'calendrier de travail attendu')
    refuse(lambda: normaliser(Tache('1', 'T', type='inconnu', debut='2026-11-27'), CALENDRIER), 'type de tâche inconnu')
    refuse(lambda: planifier([Tache('1', 'T', debut='2026-11-27')], None), 'calendrier de travail attendu')


def test_serialisation_aller_retour():
    valeur = intervalle('2026-11-24', 3, CalendrierTravail(feries=['2026-11-25']))
    document = valeur.vers_dict()
    assert document['debut'] == '2026-11-24' and document['fin_exclusive'] == '2026-11-30'
    assert document['fin_affichee'] == '2026-11-27'
    assert Intervalle.depuis_dict(document) == valeur
    refuse(lambda: Intervalle.depuis_dict({**document, 'fin_affichee': '2026-11-24T00:00:00'}), 'date ISO attendue')
    refuse(lambda: Intervalle.depuis_dict({**document, 'duree': True}), 'entier de jours ouvrés attendu')
    refuse(lambda: Intervalle.depuis_dict({**document, 'jalon': 0}), 'booléen attendu')
    refuse(lambda: Intervalle.depuis_dict({**document, 'extra': 1}), 'champs inattendus')
    refuse(lambda: Intervalle.depuis_dict({**document, 'fin_exclusive': '2026-11-01'}), 'fin avant le début')
    refuse(lambda: Intervalle.depuis_dict({**document, 'duree': MAX_DUREE + 1}), 'entier de jours ouvrés attendu')


def test_stabilite_aux_changements_d_heure(monkeypatch):
    source = MODULE.read_text(encoding='utf-8')
    for appel in ('.now(', '.today(', 'utcnow', 'tzinfo', 'timezone', 'time.time', 'localtime(', 'gmtime(', 'import time'):
        assert appel not in source
    cas = [('2026-03-27', 2), ('2026-10-23', 2), ('2028-02-28', 1)]
    resultats = []
    for fuseau in ('UTC', 'Europe/Paris', 'Pacific/Kiritimati', 'America/Adak'):
        monkeypatch.setenv('TZ', fuseau)
        resultats.append([intervalle(debut, nombre, CALENDRIER).vers_dict() for debut, nombre in cas])
    assert resultats[0] == resultats[1] == resultats[2] == resultats[3]
    assert resultats[0][0]['fin_affichee'] == '2026-03-30'
    assert resultats[0][1]['fin_affichee'] == '2026-10-26'
