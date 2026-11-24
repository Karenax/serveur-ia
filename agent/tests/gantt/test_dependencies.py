"""Quatre types de lien : bornes, décalages, fermeté, plusieurs prédécesseurs (GAN-C04)."""
from datetime import date

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.dependencies import (
    MAX_DECALAGE, TYPES, Borne, borne, bornes, contrainte, ecart, proposee,
)
from backend.app.services.gantt.domain import ContratInvalide, Lien
from backend.app.services.gantt.intervals import intervalle

CALENDRIER = CalendrierTravail()
PRED = intervalle('2026-11-24', 3, CALENDRIER)


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def test_fin_debut_mesure():
    valeur = borne(Lien('1', '2', type=2), PRED, 2, CALENDRIER)
    assert valeur.date == date(2026, 11, 27)
    assert valeur.contraignante is True and valeur.type == 'fin-début'
    assert valeur.detail.startswith('fin-début +0 j ouvrés depuis 2026-11-27')


def test_debut_debut_mesure():
    assert borne(Lien('1', '2', type=1), PRED, 2, CALENDRIER).date == date(2026, 11, 24)


def test_fin_fin_mesure():
    valeur = borne(Lien('1', '2', type=3), PRED, 2, CALENDRIER)
    assert valeur.date == date(2026, 11, 25)
    assert valeur.detail == 'fin-fin +0 j ouvrés depuis 2026-11-27 → début 2026-11-25'


def test_debut_fin_inverse_et_deja_satisfait():
    pred = intervalle('2026-11-20', 2, CALENDRIER)
    assert borne(Lien('1', '2', type=4), pred, 2, CALENDRIER).date == date(2026, 11, 18)
    satisfait = borne(Lien('1', '2', type=4), PRED, 2, CALENDRIER)
    assert satisfait.date == date(2026, 11, 20)


def test_decalages_positif_negatif_et_nul():
    assert borne(Lien('1', '2', type=2, decalage=3), PRED, 2, CALENDRIER).date == date(2026, 12, 2)
    assert borne(Lien('1', '2', type=2, decalage=-2), PRED, 2, CALENDRIER).date == date(2026, 11, 25)
    assert borne(Lien('1', '2', type=2, decalage=0), PRED, 2, CALENDRIER).date == date(2026, 11, 27)
    assert borne(Lien('1', '2', type=1, decalage=-1), PRED, 2, CALENDRIER).date == date(2026, 11, 23)


def test_week_end_et_samedi_travaille():
    assert borne(Lien('1', '2', type=2), PRED, 2, CALENDRIER).date == date(2026, 11, 27)
    samedi = CalendrierTravail(ajoutes=['2026-11-28'])
    pres = intervalle('2026-11-27', 2, samedi)
    assert pres.fin_exclusive == date(2026, 11, 30)
    assert borne(Lien('1', '2', type=2), pres, 2, samedi).date == date(2026, 11, 30)


def test_jalons_des_deux_cotes():
    jalon_pred = intervalle('2026-11-24', 0, CALENDRIER, jalon=True)
    assert borne(Lien('1', '2', type=2), jalon_pred, 2, CALENDRIER).date == date(2026, 11, 24)
    assert borne(Lien('1', '2', type=2), PRED, 0, CALENDRIER).date == date(2026, 11, 27)
    jalon_samedi = intervalle('2026-11-28', 0, CALENDRIER, jalon=True)
    valeur = borne(Lien('1', '2', type=1), jalon_samedi, 1, CALENDRIER)
    assert valeur.date == date(2026, 11, 30)
    assert 'depuis 2026-11-30' in valeur.detail


def test_plusieurs_predecesseurs_et_fermete():
    fort_fs = borne(Lien('1', '3', type=2), PRED, 2, CALENDRIER)
    fort_ss = borne(Lien('2', '3', type=1), intervalle('2026-11-24', 2, CALENDRIER), 2, CALENDRIER)
    souple = borne(Lien('4', '3', type=2, decalage=5, fermete='souple'), PRED, 2, CALENDRIER)
    assert contrainte([fort_fs, fort_ss]) == date(2026, 11, 27)
    assert contrainte([fort_fs, fort_ss, souple]) == date(2026, 11, 27)
    assert proposee([fort_fs, souple]) == date(2026, 12, 4)
    assert souple.contraignante is False
    assert contrainte([souple]) is None
    assert proposee([fort_fs]) is None
    assert contrainte([]) is None


def test_ecart_et_versions_serialisees():
    valeur = borne(Lien('1', '2', type=2), PRED, 2, CALENDRIER)
    assert ecart(valeur, '2026-11-24', CALENDRIER) == 3
    assert ecart(valeur, '2026-11-27', CALENDRIER) == 0
    assert ecart(valeur, '2026-12-02', CALENDRIER) == -3
    assert valeur.vers_dict()['date'] == '2026-11-27'
    assert valeur.vers_dict()['type_nom'] == 'fin-début'
    refuse(lambda: ecart(valeur, '2026-11-24', None), 'calendrier de travail attendu')


def test_lots_ordonnes_et_references_inconnues():
    liens = [Lien('2', '3', type=1), Lien('1', '3', type=2)]
    preds = {'1': PRED, '2': intervalle('2026-11-24', 2, CALENDRIER)}
    valeurs = bornes(liens, preds, {'3': 2}, CALENDRIER)
    assert [valeur.lien.predecesseur for valeur in valeurs] == ['1', '2']
    refuse(lambda: bornes([Lien('9', '3')], preds, {'3': 2}, CALENDRIER), 'prédécesseur inconnu')
    refuse(lambda: bornes([Lien('1', '8')], preds, {'3': 2}, CALENDRIER), 'durée du successeur inconnue')
    refuse(lambda: bornes([Lien('1', '3')], [], {'3': 2}, CALENDRIER), 'index des prédécesseurs')


def test_valeurs_invalides():
    refuse(lambda: borne(Lien('1', '2', type=5), PRED, 2, CALENDRIER), 'type de lien inconnu')
    refuse(lambda: borne(Lien('1', '2', type=2, fermete='moyenne'), PRED, 2, CALENDRIER), 'fermeté inconnue')
    refuse(lambda: borne(Lien('1', '2', type=2, decalage=MAX_DECALAGE + 1), PRED, 2, CALENDRIER), 'entier de')
    refuse(lambda: borne(Lien('1', '2', type=2, decalage=-MAX_DECALAGE - 1), PRED, 2, CALENDRIER), 'entier de')
    refuse(lambda: borne(Lien('1', '2', type=2, decalage=True), PRED, 2, CALENDRIER), 'entier de')
    refuse(lambda: borne(Lien('1', '2', type=2), PRED, -1, CALENDRIER), 'entier de')
    refuse(lambda: borne(Lien('1', '2', type=2), PRED, 10_001, CALENDRIER), 'entier de')
    refuse(lambda: borne({'type': 2}, PRED, 2, CALENDRIER), 'objet Lien attendu')
    refuse(lambda: borne(Lien('1', '2', type=2), {'debut': '2026-11-24'}, 2, CALENDRIER), 'intervalle du prédécesseur attendu')
    refuse(lambda: borne(Lien('1', '2', type=2), PRED, 2, None), 'calendrier de travail attendu')
    refuse(lambda: contrainte([{'date': '2026-11-24'}]), 'borne attendue')
    assert set(TYPES) == {1, 2, 3, 4}
    assert MAX_DECALAGE == 3_650
