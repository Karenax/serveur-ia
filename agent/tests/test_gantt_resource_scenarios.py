"""Ajustements de charge proposés par Kiara : deux options calculées (GAN-H07)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide, Instantane
from backend.app.services.gantt.resource_scenarios import decider, proposer

CONTRAT = {
    "format": "kiara.contrat-calcul/1", "version_moteur": "1.0.0", "revision": 5,
    "projet": {"cle": "p1", "nom": "Refonte"},
    "calendrier": {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                               "vendredi": True, "samedi": False, "dimanche": False},
                   "feries": []},
    "taches": [
        {"cle": "1", "nom": "Conception", "debut": "2027-02-15", "duree": 5},
        {"cle": "2", "nom": "Revue", "debut": "2027-02-17", "duree": 3},
    ],
    "liens": [],
    "ressources": [{"cle": "r1", "nom": "Ada", "role": "Architecte"},
                   {"cle": "r2", "nom": "Linus", "role": "Développeur"}],
    "affectations": [{"tache": "1", "ressource": "r1"}, {"tache": "2", "ressource": "r1"}],
    "absences": [],
}


def instantane(**partiel) -> Instantane:
    document = {**CONTRAT, **partiel}
    return Instantane.depuis_dict(document)


def test_une_surcharge_produit_deux_options():
    options = proposer(instantane(), projet="p1")
    assert options.refus is None
    assert options.ressource == "r1"
    assert options.surcharge_jours >= 2
    assert len(options.options) == 2
    assert [option.cle for option in options.options] == ["decaler", "reaffecter"]


def test_les_options_sont_calculees_par_le_moteur_et_le_disent():
    options = proposer(instantane(), projet="p1")
    decalage = options.options[0]
    assert decalage.origine == "kiara"
    assert decalage.operations[0]["type"] == "tache_modifier"
    assert decalage.impact.echeances
    assert any("profil inchangée" in message for message in options.avertissements)


def test_un_planning_sans_surcharge_ne_propose_rien():
    contrat = {"taches": [{"cle": "1", "nom": "Seule", "debut": "2027-02-15", "duree": 2}],
               "ressources": [{"cle": "r1", "nom": "Ada"}],
               "affectations": [{"tache": "1", "ressource": "r1"}]}
    options = proposer(instantane(**contrat), projet="p1")
    assert options.refus == "aucune surcharge constatée sur ce planning"
    assert options.options == ()


def test_une_ressource_absente_n_est_pas_proposee_pour_une_reaffectation():
    contrat = {"absences": [{"ressource": "r2", "debut": "2027-02-15", "fin": "2027-02-28"}]}
    options = proposer(instantane(**contrat), projet="p1")
    reaffectation = options.options[1]
    assert reaffectation.disponible is False
    assert any("aucune ressource disponible" in risque for risque in reaffectation.risques)


def test_une_surcharge_sur_une_ressource_inconnue_ne_propose_rien():
    options = proposer(instantane(), projet="p1", ressource="r9")
    assert options.refus is not None


def test_un_autre_projet_est_refuse():
    options = proposer(instantane(), projet="p2")
    assert options.refus == "ce planning appartient à un autre projet"


def test_la_decision_humaine_est_tracee_et_rejouable():
    options = proposer(instantane(), projet="p1")
    decision = decider(options.options[0], operateur="ada", accepte=True, motif="décalage court")
    assert decision["accepte"] is True
    assert decision["operateur"] == "ada"
    assert decision["operations"][0]["type"] == "tache_modifier"
    refus = decider(options.options[1], operateur="ada", accepte=False)
    assert refus["accepte"] is False
    assert refus["operations"] == []
    assert refus["motif"] == "refusée"


def test_une_decision_sans_operateur_ou_sur_option_indisponible_est_refusee():
    with pytest.raises(ContratInvalide):
        decider(proposer(instantane(), projet="p1").options[0], operateur="", accepte=True)
    contrat = {"absences": [{"ressource": "r2", "debut": "2027-02-15", "fin": "2027-02-28"}]}
    indisponible = proposer(instantane(**contrat), projet="p1").options[1]
    with pytest.raises(ContratInvalide):
        decider(indisponible, operateur="ada", accepte=True)


def test_les_options_se_serialisent_avec_leur_impact():
    donnees = proposer(instantane(), projet="p1").vers_dict()
    assert donnees["outil"] == "planning_charge"
    assert donnees["options"][0]["impact"]["echeances"]
    assert "origine" in donnees["options"][0]
