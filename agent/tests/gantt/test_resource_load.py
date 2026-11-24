"""Charges des ressources : jours, semaines, rôles, surcharges (GAN-C09)."""
import json
from datetime import date

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.domain import (Absence, Affectation, Calendrier, ContratInvalide,
                                               Instantane, Lien, Projet, Ressource, Tache)
from backend.app.services.gantt.resource_load import charges, jours_ouvres
from backend.app.services.gantt.scheduler import calculer


def instantane(taches, ressources=(), affectations=(), absences=(), liens=(), calendrier=None):
    return Instantane(projet=Projet('p', 'Projet'), taches=tuple(taches), liens=tuple(liens),
                      ressources=tuple(ressources), affectations=tuple(affectations),
                      absences=tuple(absences), calendrier=calendrier or Calendrier())


def charge(taches, ressources=(), affectations=(), absences=(), liens=(), calendrier=None):
    return charges(calculer(instantane(taches, ressources, affectations, absences, liens,
                                       calendrier)))


def tache(cle, debut=None, duree=1, type='tache', parent=None):
    return Tache(cle, 'Tâche ' + cle, type=type, duree=duree, parent=parent, debut=debut)


def ressource(cle, role='Concepteur'):
    return Ressource(cle, 'Ressource ' + cle, role=role)


def test_deux_taches_simultanees_produisent_une_surcharge():
    resultat = charge([tache('1', '2026-11-24', 2), tache('2', '2026-11-24', 2)],
                      [ressource('r1')], [Affectation('1', 'r1'), Affectation('2', 'r1')])
    assert (resultat.total.charge, resultat.total.capacite) == (4.0, 2.0)
    assert resultat.total.depassement == 2.0
    assert [valeur.depassement for valeur in resultat.surcharges] == [1.0, 1.0]
    premier = resultat.par_ressource['r1'].jours[0]
    assert (premier.jour, premier.charge, premier.capacite) == ('2026-11-24', 2.0, 1.0)
    assert premier.utilisation == 2.0
    assert premier.taches == ('1', '2')


def test_temps_partiel_ne_depasse_pas():
    resultat = charge([tache('1', '2026-11-24', 2)], [ressource('r1')],
                      [Affectation('1', 'r1', charge=50.0)])
    assert resultat.total.charge == 1.0
    assert resultat.total.depassement == 0.0
    assert [valeur.utilisation for valeur in resultat.par_ressource['r1'].jours] == [0.5, 0.5]
    assert resultat.surcharges == ()


def test_absence_reduit_la_capacite_sans_deplacer_la_tache():
    resultat = charge([tache('1', '2026-11-24', 3)], [ressource('r1')],
                      [Affectation('1', 'r1')], [Absence('r1', '2026-11-25', '2026-11-25')])
    jours = {valeur.jour: valeur for valeur in resultat.par_ressource['r1'].jours}
    assert jours['2026-11-25'].capacite == 0.0
    assert jours['2026-11-25'].utilisation is None
    assert jours['2026-11-25'].depassement == 1.0
    assert jours['2026-11-24'].capacite == 1.0
    assert resultat.total.charge == 3.0
    assert [valeur.jour for valeur in resultat.surcharges] == ['2026-11-25']


def test_semaines_agregent_jours_et_charges():
    resultat = charge([tache('1', '2026-11-24', 7)], [ressource('r1'), ressource('r2')],
                      [Affectation('1', 'r1'), Affectation('1', 'r2', charge=50.0)])
    assert len(resultat.jours) == 7
    semaines = {valeur.cle: valeur for valeur in resultat.par_ressource['r1'].semaines}
    assert list(semaines) == ['2026-S48', '2026-S49']
    assert (semaines['2026-S48'].jours, semaines['2026-S48'].charge) == (4, 4.0)
    assert (semaines['2026-S49'].jours, semaines['2026-S49'].charge) == (3, 3.0)
    assert semaines['2026-S48'].debut == '2026-11-23'
    assert semaines['2026-S48'].fin == '2026-11-29'
    assert resultat.par_ressource['r2'].total.charge == 3.5
    assert resultat.par_ressource['r2'].total.capacite == 7.0


def test_role_de_l_affectation_prime_sur_le_role_actuel():
    resultat = charge([tache('1', '2026-11-24', 2)], [ressource('r1')],
                      [Affectation('1', 'r1', role='Chef')])
    assert list(resultat.par_role) == ['Chef']
    assert resultat.par_role['Chef'].charge == 2.0
    assert resultat.par_role['Chef'].depassement == 0.0


def test_groupes_jalons_et_ressources_inconnues_sont_signales():
    resultat = charge([tache('g', type='groupe', duree=0), tache('1', '2026-11-24', 2, parent='g'),
                       tache('j', type='jalon', duree=0)], [ressource('r1')],
                      [Affectation('g', 'r1'), Affectation('j', 'r1'), Affectation('1', 'r1'),
                       Affectation('1', 'rx')],
                      [Absence('rz', '2026-11-24', '2026-11-25')])
    assert resultat.total.charge == 2.0
    assert len(resultat.avertissements) == 4
    assert 'Absence rz : ressource inconnue, ignorée' in resultat.avertissements
    assert 'Affectation g/r1 : groupe sans travail, charge ignorée' in resultat.avertissements
    assert 'Affectation j/r1 : jalon sans travail, charge ignorée' in resultat.avertissements
    assert 'Affectation 1/rx : ressource inconnue' in resultat.avertissements


def test_ressource_sans_affectation_reste_dans_le_releve():
    resultat = charge([tache('1', '2026-11-24', 2)], [ressource('r1'), ressource('r2', role=None)])
    r2 = resultat.par_ressource['r2']
    assert r2.total.charge == 0.0 and r2.total.capacite == 2.0
    assert [valeur.charge for valeur in r2.jours] == [0.0, 0.0]
    assert resultat.par_role == {}


def test_affectation_sur_tache_sans_date_est_ignoree():
    resultat = charge([tache('1', '2026-11-24', 1), tache('2')], [ressource('r1')],
                      [Affectation('1', 'r1'), Affectation('2', 'r1')])
    assert resultat.total.charge == 1.0
    assert resultat.avertissements == (
        'Affectation 2/r1 : tâche sans date, charge ignorée',)


def test_charge_nulle_n_ajoute_rien():
    resultat = charge([tache('1', '2026-11-24', 2)], [ressource('r1')],
                      [Affectation('1', 'r1', charge=0.0)])
    assert resultat.total.charge == 0.0
    assert resultat.surcharges == ()


def test_plan_sans_date_renvoie_un_releve_vide():
    resultat = charge([tache('1')], [ressource('r1')])
    assert resultat.debut is None and resultat.fin is None
    assert resultat.jours == ()
    assert resultat.total.charge == 0.0
    assert resultat.surcharges == ()
    assert resultat.divergences == ('Aucune tâche datée : aucune charge calculable',)


def test_entree_invalide_est_refusee():
    for valeur in (None, 'plan', {}):
        with pytest.raises(ContratInvalide) as erreur:
            charges(valeur)
        assert 'objet Plan attendu' in str(erreur.value)


def test_absence_inversee_est_refusee():
    with pytest.raises(ContratInvalide) as erreur:
        charge([tache('1', '2026-11-24', 2)], [ressource('r1')], [Affectation('1', 'r1')],
               [Absence('r1', '2026-11-26', '2026-11-24')])
    assert 'fin antérieure au début' in str(erreur.value)


def test_jours_ouvres_respecte_feries_et_week_end():
    calendrier = CalendrierTravail.depuis_contrat(Calendrier(feries=('2026-11-25',)))
    jours = jours_ouvres(calendrier, date(2026, 11, 24), date(2026, 11, 28))
    assert [jour.isoformat() for jour in jours] == ['2026-11-24', '2026-11-26', '2026-11-27']


def test_vers_dict_est_serialisable():
    resultat = charge([tache('1', '2026-11-24', 2), tache('2', '2026-11-24', 1)],
                      [ressource('r1'), ressource('r2', role='Développeur')],
                      [Affectation('1', 'r1'), Affectation('2', 'r1'), Affectation('2', 'r2')])
    donnees = json.loads(json.dumps(resultat.vers_dict()))
    assert set(donnees) == {'debut', 'fin', 'jours', 'total', 'par_role', 'par_ressource',
                            'surcharges', 'avertissements', 'divergences'}
    assert len(donnees['par_ressource']) == 2
    assert set(donnees['par_ressource'][0]) == {'cle', 'nom', 'role', 'jours', 'semaines',
                                                'total'}
    assert set(donnees['surcharges'][0]) == {'ressource', 'jour', 'charge', 'capacite',
                                             'depassement', 'taches'}
    assert donnees['total']['depassement'] == 1.0
    assert isinstance(donnees['par_ressource'][0]['jours'][0], dict)
