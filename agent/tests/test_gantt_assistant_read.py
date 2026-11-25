"""Lecture du planning par l'assistant : portée, pages, coûts, ambiguïté (GAN-H02)."""
import json

import pytest

from backend.app.services.gantt.assistant_read import OCTETS_MAX, chercher, lire, source
from backend.app.services.gantt.domain import ContratInvalide, Instantane

CONTRAT = {
    "format": "kiara.contrat-calcul/1", "version_moteur": "1.0.0", "revision": 17,
    "projet": {"cle": "p1", "nom": "Refonte"},
    "calendrier": {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                               "vendredi": True, "samedi": False, "dimanche": False},
                   "feries": ["2027-05-01"]},
    "taches": [
        {"cle": "1", "nom": "Cadrage", "debut": "2027-02-15", "duree": 5, "avancement": 100,
         "cout_manuel": "1200.00"},
        {"cle": "2", "nom": "Revue", "debut": "2027-02-22", "duree": 2, "type": "jalon"},
        {"cle": "3", "nom": "Revue", "debut": "2027-03-01", "duree": 3},
    ],
    "liens": [], "ressources": [{"cle": "r1", "nom": "Ada", "role": "Architecte"}],
    "affectations": [{"tache": "1", "ressource": "r1"}], "absences": [],
}


def instantane(revision=17):
    document = dict(CONTRAT)
    document["revision"] = revision
    return Instantane.depuis_dict(document)


def test_une_lecture_nomme_sa_revision_et_ses_lignes():
    reponse = lire(instantane(), projet="p1", sections=("taches",))
    donnees = reponse.vers_dict()
    assert donnees["revision"] == 17
    assert donnees["portee"] == "projet"
    assert donnees["refus"] is None
    assert [ligne["cle"] for ligne in donnees["donnees"]["taches"]] == ["1", "2", "3"]
    assert donnees["donnees"]["taches"][0]["fin"] == "2027-02-19"


def test_un_autre_projet_est_refuse_sans_citer_de_tache():
    reponse = lire(instantane(), projet="p2")
    assert reponse.refus.code == "hors_projet"
    assert reponse.donnees == {}
    assert "Cadrage" not in json.dumps(reponse.vers_dict(), ensure_ascii=False)


def test_les_couts_sont_absents_sans_faculte_et_presents_avec():
    sans = lire(instantane(), projet="p1", avec_couts=True).vers_dict()
    assert sans["refus"]["code"] == "permission"
    avec = lire(instantane(), projet="p1", avec_couts=True, couts_autorises=True)
    assert avec.donnees["taches"][0]["cout_manuel"] == "1200.00"
    assert "cout_manuel" not in lire(instantane(), projet="p1").donnees["taches"][0]


def test_les_jalons_se_lisent_seuls():
    reponse = lire(instantane(), projet="p1", sections=("jalons",))
    assert [ligne["cle"] for ligne in reponse.donnees["jalons"]] == ["2"]


def test_un_filtre_par_texte_ou_par_date_borne_les_lignes():
    texte = lire(instantane(), projet="p1", filtre={"texte": "cadr"})
    assert [ligne["nom"] for ligne in texte.donnees["taches"]] == ["Cadrage"]
    borne = lire(instantane(), projet="p1", filtre={"fin": "2027-02-28"})
    assert {ligne["cle"] for ligne in borne.donnees["taches"]} == {"1", "2"}


def test_la_pagination_donne_la_page_suivante():
    contrat = dict(CONTRAT)
    contrat["taches"] = [{"cle": str(rang), "nom": f"T{rang}", "debut": "2027-02-15",
                          "duree": 1} for rang in range(1, 61)]
    instantane_long = Instantane.depuis_dict(contrat)
    premiere = lire(instantane_long, projet="p1")
    assert len(premiere.donnees["taches"]) == 50
    assert premiere.suivant == 2
    seconde = lire(instantane_long, projet="p1", page=2)
    assert len(seconde.donnees["taches"]) == 10
    assert seconde.suivant is None


def test_une_reponse_trop_lourde_est_coupee_et_le_dit():
    contrat = dict(CONTRAT)
    contrat["taches"] = [{"cle": str(rang), "nom": "N" * 120 + str(rang),
                          "debut": "2027-02-15", "duree": 1} for rang in range(1, 60)]
    reponse = lire(Instantane.depuis_dict(contrat), projet="p1")
    assert reponse.tronque is True
    assert len(json.dumps(reponse.donnees, ensure_ascii=False).encode("utf-8")) <= OCTETS_MAX


def test_la_charge_est_lue_avec_ses_totaux():
    reponse = lire(instantane(), projet="p1", sections=("charge",))
    assert reponse.donnees["charge"][0]["ressource"] == "r1"
    assert reponse.donnees["charge"][0]["charge"] == 5.0


def test_une_section_inconnue_ou_une_page_nulle_sont_refusees():
    with pytest.raises(ContratInvalide):
        lire(instantane(), projet="p1", sections=("budget",))
    with pytest.raises(ContratInvalide):
        lire(instantane(), projet="p1", page=0)


def test_une_recherche_par_cle_trouve_une_tache():
    reponse = chercher(instantane(), projet="p1", cle="1")
    assert reponse.donnees["candidats"][0]["nom"] == "Cadrage"
    assert reponse.refus is None


def test_une_homonymie_est_signalee_avec_ses_candidats():
    reponse = chercher(instantane(), projet="p1", terme="revue")
    assert reponse.refus.code == "objet_ambigu"
    assert len(reponse.donnees["candidats"]) == 2


def test_une_recherche_hors_projet_ou_introuvable_est_refusee():
    assert chercher(instantane(), projet="p2", terme="revue").refus.code == "hors_projet"
    assert chercher(instantane(), projet="p1", terme="inexistante").refus.code == "introuvable"


def test_un_terme_vide_ou_trop_long_est_refuse():
    with pytest.raises(ContratInvalide):
        chercher(instantane(), projet="p1", terme="")
    with pytest.raises(ContratInvalide):
        chercher(instantane(), projet="p1", terme="x" * 200)


def test_la_source_rend_la_revision_citable():
    reponse = lire(instantane(), projet="p1")
    origine = source(reponse, ("1",))
    assert origine == {"outil": "planning_lire", "projet": "p1", "revision": 17, "taches": ["1"]}
