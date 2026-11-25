"""Routes locales du planning hors ligne (GAN-G13) : service et refus."""
import json
from pathlib import Path

import pytest

import gantt_local
import gantt_routes as routes

CREATION = [
    {"type": "tache_creer", "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}},
    {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "duree": 3}},
    {"type": "lien_creer", "valeurs": {"predecesseur": "1", "successeur": "2", "type": 2}},
]


def service(tmp_path) -> routes.PlanningsLocaux:
    return routes.PlanningsLocaux(tmp_path / "plannings")


def test_creer_puis_relire_une_session(tmp_path):
    plannings = service(tmp_path)
    ouvert = plannings.creer("atelier.json")
    assert ouvert["ouvert"] is True
    assert ouvert["version"] == 0
    assert (tmp_path / "plannings" / "atelier.json").exists()
    assert plannings.etat("atelier.json")["ordonnance"] is False


def test_refuse_un_nom_qui_sort_du_dossier(tmp_path):
    plannings = service(tmp_path)
    for nom in ("../secret.json", "dossier/plan.json", "plan.txt", "", None, "plan.json\r\n"):
        with pytest.raises(routes.RefusRoute) as refus:
            plannings.creer(nom)
        assert refus.value.code == "nom_invalide"


def test_applique_et_ordonnance_hors_ligne(tmp_path):
    plannings = service(tmp_path)
    plannings.creer("atelier.json")
    recapitulatif = plannings.appliquer("atelier.json", CREATION)
    assert recapitulatif["ordonnance"] is True
    assert recapitulatif["taches"] == 2
    assert recapitulatif["version_moteur"] == "kiara-gantt/1"
    assert not json.loads(
        (tmp_path / "plannings" / "atelier.json").read_text(encoding="utf-8")
    )["taches"]
    plannings.enregistrer("atelier.json")
    document = json.loads((tmp_path / "plannings" / "atelier.json").read_text(encoding="utf-8"))
    dates = {tache["cle"]: (tache["debut"], tache["fin_affichee"]) for tache in document["taches"]}
    assert dates["1"] == ("2027-02-15", "2027-02-16")
    assert dates["2"] == ("2027-02-17", "2027-02-19")


def test_simuler_ne_touche_ni_au_document_ni_au_fichier(tmp_path):
    plannings = service(tmp_path)
    plannings.creer("atelier.json")
    plannings.appliquer("atelier.json", CREATION)
    fichier = tmp_path / "plannings" / "atelier.json"
    avant = fichier.read_text(encoding="utf-8")
    apercu = plannings.simuler(
        "atelier.json",
        [{"type": "tache_modifier", "valeurs": {"cle": "2", "duree": 1}}],
    )
    assert [tache["debut"] for tache in apercu["taches"]] == ["2027-02-15", "2027-02-17"]
    assert fichier.read_text(encoding="utf-8") == avant


def test_enregistrer_garde_une_copie_et_detecte_le_dehors(tmp_path):
    plannings = service(tmp_path)
    plannings.creer("atelier.json")
    plannings.appliquer("atelier.json", CREATION)
    plannings.enregistrer("atelier.json")
    fichier = tmp_path / "plannings" / "atelier.json"
    assert fichier.exists()
    assert (tmp_path / "plannings" / "atelier.json.avant").exists()

    fichier.write_text('{"format": "autre"}', encoding="utf-8")
    with pytest.raises(gantt_local.RefusLocal) as refus:
        plannings.enregistrer("atelier.json")
    assert refus.value.code == "fichier_modifie"


def test_modifier_sans_ouvrir_est_refuse(tmp_path):
    plannings = service(tmp_path)
    plannings.creer("atelier.json")
    plannings.fermer("atelier.json")
    with pytest.raises(routes.RefusRoute) as refus:
        plannings.appliquer("atelier.json", CREATION)
    assert refus.value.code == "session_fermee"
    assert refus.value.statut == 409


def test_etat_d_un_fichier_jamais_ouvert_dit_s_il_est_lisible(tmp_path):
    plannings = service(tmp_path)
    with pytest.raises(routes.RefusRoute) as refus:
        plannings.etat("absent.json")
    assert refus.value.statut == 404
    chemin = tmp_path / "plannings"
    chemin.mkdir(parents=True, exist_ok=True)
    (chemin / "casse.json").write_text("{", encoding="utf-8")
    etat = plannings.etat("casse.json")
    assert etat["ouvert"] is False
    assert etat["lisible"] is False


def test_dispatcher_traduit_les_requetes(tmp_path):
    plannings = service(tmp_path)
    assert routes.dispatcher(plannings, "POST", "/client/gantt/local/creer", {"nom": "atelier.json"})["ouvert"]
    etat = routes.dispatcher(
        plannings, "GET", "/client/gantt/local/etat?nom=atelier.json", None
    )
    assert etat["ouvert"] is True
    applique = routes.dispatcher(
        plannings,
        "POST",
        "/client/gantt/local/appliquer",
        {"nom": "atelier.json", "operations": CREATION},
    )
    assert applique["ordonnance"] is True
    enregistre = routes.dispatcher(
        plannings, "POST", "/client/gantt/local/enregistrer", {"nom": "atelier.json"}
    )
    assert enregistre["version"] == 1


def test_dispatcher_refuse_ce_qu_il_ne_comprend_pas(tmp_path):
    plannings = service(tmp_path)
    with pytest.raises(routes.RefusRoute) as refus:
        routes.dispatcher(plannings, "POST", "/client/gantt/local/inconnu", {"nom": "a.json"})
    assert refus.value.statut == 404
    with pytest.raises(routes.RefusRoute) as refus:
        routes.dispatcher(plannings, "DELETE", "/client/gantt/local/fermer", {"nom": "a.json"})
    assert refus.value.statut == 405
    with pytest.raises(routes.RefusRoute) as refus:
        routes.dispatcher(plannings, "GET", "/client/gantt/local/etat", None)
    assert refus.value.code == "requete_invalide"
    with pytest.raises(routes.RefusRoute) as refus:
        routes.dispatcher(
            plannings,
            "POST",
            "/client/gantt/local/appliquer",
            {"nom": "atelier.json", "operations": [{"type": "tache_creer"}] * (routes.MAX_OPERATIONS + 1)},
        )
    assert refus.value.code == "trop_d_operations"


def test_lister_rend_les_plannings_du_dossier_sans_chemin(tmp_path):
    plannings = service(tmp_path)
    assert plannings.lister() == {"plannings": []}
    plannings.creer("atelier.json")
    plannings.appliquer("atelier.json", CREATION)
    plannings.enregistrer("atelier.json")
    dossier = tmp_path / "plannings"
    (dossier / "hors-nom.txt").write_text("x", encoding="utf-8")
    (dossier / "autre.json").write_text("{}", encoding="utf-8")
    liste = routes.dispatcher(plannings, "GET", "/client/gantt/local/liste", None)
    noms = [item["nom"] for item in liste["plannings"]]
    assert set(noms) == {"atelier.json", "autre.json"}
    assert all("/" not in nom and "\\" not in nom for nom in noms)


def test_recapitulatif_porte_la_liste_des_taches(tmp_path):
    plannings = service(tmp_path)
    plannings.creer("atelier.json")
    recapitulatif = plannings.appliquer("atelier.json", CREATION)
    assert [(tache["cle"], tache["nom"], tache["debut"], tache["fin"])
            for tache in recapitulatif["liste"]] == [
                ("1", "A", "2027-02-15", "2027-02-16"),
                ("2", "B", "2027-02-17", "2027-02-19")]
    assert recapitulatif["liste_tronquee"] is False


def test_le_dossier_suit_le_profil(tmp_path):
    reglages = tmp_path / "QwenClient" / "0123456789abcdef0123.dpapi"
    plannings = routes.service_pour(reglages)
    assert plannings.racine == tmp_path / "QwenClient" / "0123456789abcdef0123.plannings"
    assert Path(plannings.racine).parent.parent == tmp_path


def test_reponse_http_porte_le_code_et_le_refus(tmp_path):
    plannings = service(tmp_path)
    statut, charge = routes.reponse_http(
        plannings, "POST", "/client/gantt/local/creer", {"nom": "atelier.json"}
    )
    assert statut == 200
    assert charge["ouvert"] is True

    statut, charge = routes.reponse_http(
        plannings, "POST", "/client/gantt/local/creer", {"nom": "../secret.json"}
    )
    assert statut == 400
    assert charge["error"]["code"] == "nom_invalide"

    statut, charge = routes.reponse_http(
        plannings, "POST", "/client/gantt/local/appliquer",
        {"nom": "absent.json", "operations": CREATION},
    )
    assert statut == 409
    assert charge["error"]["code"] == "session_fermee"

    plannings.creer("atelier2.json")
    plannings.appliquer("atelier2.json", CREATION)
    plannings.enregistrer("atelier2.json")
    (tmp_path / "plannings" / "atelier2.json").write_text('{"format":"autre"}', encoding="utf-8")
    statut, charge = routes.reponse_http(
        plannings, "POST", "/client/gantt/local/enregistrer", {"nom": "atelier2.json"}
    )
    assert statut == 409
    assert charge["error"]["code"] == "fichier_modifie"

