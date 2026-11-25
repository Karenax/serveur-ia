"""Scénarios de simulation de l'assistant (GAN-H03)."""
import pytest

from backend.app.services.gantt.assistant_simulation import (
    empreinte,
    preparer,
    simuler_variantes,
)
from backend.app.services.gantt.domain import ContratInvalide, Instantane

CONTRAT = {
    "format": "kiara.contrat-calcul/1", "version_moteur": "1.0.0", "revision": 23,
    "projet": {"cle": "p1", "nom": "Refonte"},
    "calendrier": {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                               "vendredi": True, "samedi": False, "dimanche": False},
                   "feries": []},
    "taches": [
        {"cle": "1", "nom": "Étude", "debut": "2027-02-15", "duree": 5},
        {"cle": "2", "nom": "Revue", "debut": "2027-02-22", "duree": 2},
        {"cle": "3", "nom": "Revue", "debut": "2027-03-01", "duree": 3},
        {"cle": "4", "nom": "Livraison", "debut": "2027-03-08", "duree": 1},
    ],
    # Type 2 : fin-début, la cascade attendue d'un planning.
    "liens": [{"predecesseur": "1", "successeur": "2", "type": 2, "decalage": 0,
               "fermete": "forte"},
              {"predecesseur": "2", "successeur": "4", "type": 2, "decalage": 0,
               "fermete": "forte"}],
    "ressources": [], "affectations": [], "absences": [],
}

DECALAGE = {"type": "tache_modifier", "valeurs": {"cle": "1", "debut": "2027-02-22"}}


def instantane() -> Instantane:
    return Instantane.depuis_dict(CONTRAT)


def test_preparer_resout_la_cible_par_cle():
    scenario = preparer(instantane(), projet="p1", cle="1")
    assert scenario.refus is None
    assert any("cible résolue : 1" in message for message in scenario.avertissements)


def test_preparer_demande_une_precision_sur_une_homonymie():
    scenario = preparer(instantane(), projet="p1", terme="Revue")
    assert scenario.refus.code == "objet_ambigu"
    assert scenario.variantes == ()


def test_preparer_refuse_un_autre_projet():
    scenario = preparer(instantane(), projet="p2", terme="Revue")
    assert scenario.refus.code == "hors_projet"


def test_une_simulation_ne_change_pas_la_revision_ni_l_instantane():
    base = instantane()
    avant = empreinte(base)
    scenario = simuler_variantes(base, projet="p1", operations=[DECALAGE],
                                 variantes=["décalage de cinq jours"])
    assert scenario.revision == 23
    assert empreinte(base) == avant
    assert scenario.variantes[0].revisee is True


def test_les_echeances_montrent_l_avant_et_l_apres_avec_l_ecart():
    scenario = simuler_variantes(instantane(), projet="p1", operations=[DECALAGE])
    echeances = {valeur.cle: valeur for valeur in scenario.variantes[0].echeances}
    assert echeances["1"].avant == "2027-02-19"
    assert echeances["1"].apres == "2027-02-26"
    assert echeances["1"].ecart_jours == 7
    assert echeances["1"].vers_dict()["ecart_jours"] == 7


def test_la_cascade_atteint_la_livraison_par_le_moteur():
    scenario = simuler_variantes(instantane(), projet="p1", operations=[DECALAGE])
    echeances = {valeur.cle: valeur for valeur in scenario.variantes[0].echeances}
    assert echeances["2"].apres is not None
    assert echeances["2"].avant == "2027-02-23"
    assert echeances["2"].apres is not None
    assert echeances["2"].apres > echeances["2"].avant


def test_deux_variantes_se_comparent_sans_toucher_la_revision():
    autre = {"type": "tache_modifier", "valeurs": {"cle": "1", "debut": "2027-03-01"}}
    scenario = simuler_variantes(instantane(), projet="p1", operations=[DECALAGE, autre],
                                 variantes=["décalage court", "décalage long"])
    assert len(scenario.variantes) == 2
    court = {valeur.cle: valeur for valeur in scenario.variantes[0].echeances}
    long = {valeur.cle: valeur for valeur in scenario.variantes[1].echeances}
    assert long["1"].apres > court["1"].apres
    assert scenario.variantes[0].condensat != scenario.variantes[1].condensat


def test_la_variante_dit_si_rien_ne_bouge():
    sans_effet = {"type": "tache_modifier", "valeurs": {"cle": "1", "avancement": 40}}
    scenario = simuler_variantes(instantane(), projet="p1", operations=[sans_effet])
    assert scenario.variantes[0].revisee is False


def test_la_charge_d_arrivee_est_relue():
    contrat = dict(CONTRAT)
    contrat["ressources"] = [{"cle": "r1", "nom": "Ada", "role": "Architecte"}]
    contrat["affectations"] = [{"tache": "1", "ressource": "r1"}]
    scenario = simuler_variantes(Instantane.depuis_dict(contrat), projet="p1",
                                 operations=[DECALAGE])
    charge = scenario.variantes[0].charge
    assert charge["charge"] == pytest.approx(5.0)
    assert charge["capacite"] > 0


def test_un_projet_etranger_ou_une_liste_vide_sont_refuses():
    assert simuler_variantes(instantane(), projet="p2", operations=[DECALAGE]).refus.code == (
        "hors_projet")
    with pytest.raises(ContratInvalide):
        simuler_variantes(instantane(), projet="p1", operations=[])


def test_les_limites_de_variantes_et_d_operations_sont_refusees():
    with pytest.raises(ContratInvalide):
        simuler_variantes(instantane(), projet="p1", operations=[DECALAGE],
                          variantes=["a", "b", "c", "d"])
    with pytest.raises(ContratInvalide):
        simuler_variantes(instantane(), projet="p1",
                          operations=[DECALAGE] * 201)


def test_le_scenario_se_serialise_avec_ses_avertissements():
    donnees = simuler_variantes(instantane(), projet="p1", operations=[DECALAGE]).vers_dict()
    assert donnees["outil"] == "planning_simuler"
    assert donnees["revision"] == 23
    assert donnees["refus"] is None
    assert any("rien n'est écrit" in message for message in donnees["avertissements"])
