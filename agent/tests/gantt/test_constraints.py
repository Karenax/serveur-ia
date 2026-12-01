"""Contraintes, priorités et engagements : règle gagnante et contradictions (GAN-C05)."""
from datetime import date

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.constraints import CODES, Contradiction, Decision, contrainte_dure, decider, decider_bornes
from backend.app.services.gantt.dependencies import borne
from backend.app.services.gantt.domain import Contrainte, ContratInvalide, Lien, Tache
from backend.app.services.gantt.intervals import intervalle

CALENDRIER = CalendrierTravail()


def refuse(callable_, motif):
    with pytest.raises(ContratInvalide) as error:
        callable_()
    assert motif in str(error.value)
    return error.value


def tache(cle='1', *, code=None, quand=None, priorite='normale'):
    contrainte = Contrainte(quand, code) if code is not None else None
    return Tache(cle, 'Tâche ' + cle, contrainte=contrainte, priorite=priorite)


def test_date_imposee_plus_tardive_deplace():
    decision = decider(tache(code=1, quand='2026-12-15'), '2026-11-20')
    assert (decision.debut, decision.regle) == (date(2026, 12, 15), 'contrainte-dure')
    assert decision.contradictions == ()
    assert decision.plancher == date(2026, 11, 20) and decision.imposee == date(2026, 12, 15)


def test_date_imposee_l_emporte_sur_un_lien_fort():
    decision = decider(tache(code=1, quand='2026-12-15'), '2026-11-27')
    assert decision.debut == date(2026, 12, 15)
    assert decision.contradictions == ()


def test_date_imposee_anterieure_a_la_borne_est_expliquee():
    decision = decider(tache(code=1, quand='2026-11-02'), '2026-11-27')
    assert decision.debut == date(2026, 11, 2)
    contradiction, = decision.contradictions
    assert contradiction.code == 'IMPOSE_AVANT_BORNE'
    assert (contradiction.tache, contradiction.date) == ('1', '2026-11-02')
    assert '2026-11-27' in contradiction.message
    assert contradiction.regle == 'liens'


@pytest.mark.parametrize('code', [0, 2, 3])
def test_codes_sans_effet_mesure_conserves_et_signales(code):
    decision = decider(tache(code=code, quand='2026-12-15'), '2026-11-20')
    assert decision.debut == date(2026, 11, 20) and decision.regle == 'liens'
    assert decision.imposee is None
    contradiction, = decision.contradictions
    assert contradiction.code == 'CONTRAINTE_SANS_EFFET'
    assert f'code {code}' in contradiction.regle
    assert contrainte_dure(tache(code=code, quand='2026-12-15')) is None
    assert contrainte_dure(tache(code=1, quand='2026-12-15')) == date(2026, 12, 15)


def test_sans_contrainte_ni_borne():
    assert decider(tache()).debut is None
    assert decider(tache()).regle == 'sans-date'
    decision = decider(tache(), '2026-11-27')
    assert (decision.debut, decision.regle) == (date(2026, 11, 27), 'liens')


def test_date_figee_prioritaire_et_conflit_avec_le_lien():
    decision = decider(tache(), '2026-11-27', figee='2026-11-24')
    assert (decision.debut, decision.regle) == (date(2026, 11, 24), 'date-figee')
    contradiction, = decision.contradictions
    assert (contradiction.code, contradiction.date, contradiction.tache) == ('FIXE_AVANT_BORNE', '2026-11-24', '1')
    assert '2026-11-27' in contradiction.message


def test_date_figee_ecarte_la_contrainte_imposee():
    decision = decider(tache(code=1, quand='2026-12-15'), '2026-12-20', figee='2026-12-22')
    assert decision.debut == date(2026, 12, 22)
    assert [item.code for item in decision.contradictions] == ['CONTRAINTE_ECARTEE']
    assert decision.contradictions[0].regle == 'date imposée'


def test_engagement_kiara_reste_distinct_du_calcul():
    decision = decider(tache(code=1, quand='2026-12-15'), engagement='2026-12-18')
    assert decision.debut == date(2026, 12, 15)
    contradiction, = decision.contradictions
    assert contradiction.code == 'ENGAGEMENT_DIFFERE'
    assert contradiction.regle == 'engagement Kiara'
    assert contradiction.date == '2026-12-18'
    assert decider(tache(code=1, quand='2026-12-15'), engagement='2026-12-15').contradictions == ()
    assert decider(tache(), engagement='2026-12-18').contradictions == ()


def test_priorite_ne_deplace_aucune_date():
    resultats = {decider(tache(code=1, quand='2026-12-15', priorite=priorite), '2026-11-20').debut
                 for priorite in ('urgente', 'haute', 'normale', 'basse')}
    assert resultats == {date(2026, 12, 15)}
    assert decider(tache(priorite='haute')).vers_dict()['priorite'] == 'haute'
    refuse(lambda: decider(tache(priorite='critique')), 'priorité inconnue')


def test_decision_depuis_les_bornes_de_c04():
    pred = intervalle('2026-11-24', 3, CALENDRIER)
    bornes = [borne(Lien('1', '2', type=2), pred, 2, CALENDRIER),
              borne(Lien('3', '2', type=1), intervalle('2026-11-24', 2, CALENDRIER), 2, CALENDRIER)]
    decision = decider_bornes(tache('2', code=1, quand='2026-11-30'), bornes)
    assert decision.plancher == date(2026, 11, 27)
    assert decision.debut == date(2026, 11, 30)
    assert decision.contradictions == ()


def test_valeurs_invalides():
    refuse(lambda: contrainte_dure({'cle': '1'}), 'objet Tache attendu')
    refuse(lambda: decider(tache(code=4, quand='2026-12-15')), 'code de contrainte inconnu')
    refuse(lambda: decider(tache(code=1, quand='2026-13-01')), 'date ISO attendue')
    refuse(lambda: decider(tache(code=1, quand=date(2026, 12, 15))), 'date ISO attendue')
    refuse(lambda: decider(tache(), 'pas une date'), 'date ISO attendue')
    refuse(lambda: decider(tache(), figee='2026-02-30'), 'date ISO attendue')
    refuse(lambda: decider(tache(), engagement=12), 'date civile attendue')
    assert set(CODES) == {0, 1, 2, 3}
    contradiction = Contradiction('X', '1', '2026-11-24', 'liens', 'Message')
    assert contradiction.vers_dict()['date'] == '2026-11-24'
    assert isinstance(decider(tache()), Decision)
