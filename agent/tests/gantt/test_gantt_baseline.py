"""Tests de la projection des baselines (GAN-F07)."""
from datetime import date

import pytest

from backend.app.services.gantt import baseline_projection
from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.gan.read_baselines import Baseline, TacheBaseline


def baseline(taches, nom="Version initiale", cle="b1"):
    return Baseline(id=cle, nom=nom, date=date(2027, 1, 4), taches=tuple(taches),
                    taches_connues=tuple(valeur.id for valeur in taches),
                    taches_inconnues=())


def projection(**taches):
    return [{"cle": cle, "nom": f"Tâche {cle}", "debut": valeurs[0],
             "fin_affichee": valeurs[1], "duree": valeurs[2]}
            for cle, valeurs in taches.items()]


def test_une_tache_inchangee_reste_inchangee():
    resultat = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)]),
        projection(**{"1": ("2027-01-04", "2027-01-08", 5)}))
    assert resultat.inchangees == 1
    assert resultat.deplacees == 0
    assert resultat.lignes[0].ecart_debut == 0


def test_un_deplacement_produit_un_ecart_en_jours():
    resultat = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)]),
        projection(**{"1": ("2027-01-11", "2027-01-15", 5)}))
    ligne = resultat.lignes[0]
    assert ligne.statut == "deplacee"
    assert ligne.ecart_debut == 7
    assert ligne.ecart_fin == 7
    assert resultat.deplacees == 1


def test_une_tache_ajoutee_et_une_tache_retiree_sont_nommees():
    resultat = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0),
                  TacheBaseline("2", date(2027, 1, 4), 3, 0)]),
        projection(**{"1": ("2027-01-04", "2027-01-08", 5),
                      "3": ("2027-01-11", "2027-01-12", 2)}))
    statuts = {ligne.cle: ligne.statut for ligne in resultat.lignes}
    assert statuts == {"1": "inchangee", "2": "retiree", "3": "ajoutee"}
    assert resultat.ajoutees == 1
    assert resultat.retirees == 1


def test_une_baseline_incomplete_ne_produit_pas_de_faux_ecart():
    resultat = baseline_projection.comparer(
        baseline([TacheBaseline("1", None, None, 40)]),
        projection(**{"1": ("2027-01-11", "2027-01-15", 5)}))
    ligne = resultat.lignes[0]
    assert ligne.statut == "incomplete"
    assert ligne.ecart_debut is None
    assert any("incomplète" in message for message in resultat.avertissements)


def test_deux_baselines_se_comparent_independamment():
    premiere = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)]),
        projection(**{"1": ("2027-01-04", "2027-01-08", 5)}))
    seconde = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)], nom="Version 2", cle="b2"),
        projection(**{"1": ("2027-01-06", "2027-01-12", 5)}))
    assert premiere.cle == "b1"
    assert seconde.cle == "b2"
    assert premiere.inchangees == 1 and seconde.deplacees == 1


def test_une_baseline_lue_en_dict_est_acceptee():
    donnees = {"id": "b3", "nom": "Lue", "date": "2027-02-01",
               "taches": [{"id": "1", "debut": "2027-02-01", "duree": 2}]}
    resultat = baseline_projection.comparer(
        donnees, projection(**{"1": ("2027-02-03", "2027-02-04", 2)}))
    assert resultat.nom == "Lue"
    assert resultat.lignes[0].ecart_debut == 2


def test_une_date_invalide_est_refusee():
    with pytest.raises(ContratInvalide):
        baseline_projection.comparer(
            {"id": "b4", "taches": [{"id": "1", "debut": "hier", "duree": 2}]},
            projection(**{"1": ("2027-02-03", "2027-02-04", 2)}))


def test_sans_identifiant_la_baseline_est_refusee():
    with pytest.raises(ContratInvalide):
        baseline_projection.comparer({"nom": "Sans clé"}, [])


def test_l_usage_compte_les_consultations_sans_toucher_aux_donnees():
    depart = baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)])
    copie = baseline_projection.immuable(depart)
    premier = baseline_projection.usage(depart, None, "2027-02-01")
    second = baseline_projection.usage(depart, premier, "2027-02-03")
    assert premier.consultations == 1
    assert second.consultations == 2
    assert second.derniere == "2027-02-03"
    assert depart.vers_dict()["taches"][0]["debut"] == "2027-01-04"
    assert copie["taches"][0]["debut"] == "2027-01-04"


def test_la_projection_est_serialisable():
    resultat = baseline_projection.comparer(
        baseline([TacheBaseline("1", date(2027, 1, 4), 5, 0)]),
        projection(**{"1": ("2027-01-11", "2027-01-15", 5)}))
    donnees = resultat.vers_dict()
    assert donnees["lignes"][0]["ecart_debut"] == 7
    assert donnees["deplacees"] == 1
