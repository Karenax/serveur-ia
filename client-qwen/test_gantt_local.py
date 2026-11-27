"""Session locale hors ligne : document, opérations, calcul, reprise (GAN-G13)."""
import json

import pytest

import gantt_local as local


def test_un_gan_natif_peut_etre_edite_et_reouvert(tmp_path):
    fichier = tmp_path / "atelier.gan"
    session = local.SessionLocale.creer(tmp_path, fichier.name)
    session.appliquer([{"type": "tache_creer", "valeurs": {
        "cle": "etude", "nom": "Étude", "debut": "2027-02-15", "duree": 2,
    }}])
    session.enregistrer()
    assert fichier.read_bytes().startswith(b"<?xml")
    relue = local.SessionLocale.ouvrir(fichier)
    assert relue.document["taches"][0]["nom"] == "Étude"
    assert relue.recapitulatif()["liste"][0]["fin"] == "2027-02-16"
    relue.appliquer([{"type": "tache_modifier", "valeurs": {"cle": "etude", "duree": 4}}])
    copie = tmp_path / "copie.gan"
    relue.enregistrer_sous(copie)
    rouverte = local.SessionLocale.ouvrir(copie).recapitulatif()["liste"][0]
    assert (rouverte["duree"], rouverte["fin"]) == (4, "2027-02-18")
    assert local.SessionLocale.ouvrir(fichier).document["taches"][0]["duree"] == 2
import gantt_moteur as moteur


def session(tmp_path, nom="planning.json"):
    return local.SessionLocale.creer(tmp_path, nom)


def test_un_document_neuf_est_ecrit_et_relu(tmp_path):
    ouverte = session(tmp_path)
    assert ouverte.chemin.exists()
    assert ouverte.version() == 0
    assert ouverte.document["format"] == local.FORMAT_DOCUMENT
    relue = local.SessionLocale.ouvrir(ouverte.chemin)
    assert relue.document == ouverte.document


def test_les_operations_creent_puis_modifient_une_tache(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "Cadrage", "debut": "2027-02-15",
                                    "duree": 5}}])
    assert ouverte.version() == 1
    ouverte.appliquer([{"type": "tache_modifier",
                        "valeurs": {"cle": "1", "nom": "Cadrage du besoin", "duree": 3}}])
    assert ouverte.version() == 2
    tache = ouverte.document["taches"][0]
    assert tache["nom"] == "Cadrage du besoin"
    assert tache["fin_affichee"] == "2027-02-17"


def test_les_dates_suivent_les_jours_ouvres_du_calendrier(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "Semaine", "debut": "2027-02-19",
                                    "duree": 2}}])
    assert local.jours_ouvres(ouverte.document, "2027-02-19", 2) == ("2027-02-19", "2027-02-22")


def test_un_ferie_decale_la_fin(tmp_path):
    ouverte = session(tmp_path)
    ouverte.document["calendrier"]["feries"] = ["2027-02-22"]
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "Férié", "debut": "2027-02-19",
                                    "duree": 2}}])
    assert ouverte.document["taches"][0]["fin_affichee"] == "2027-02-23"


def test_un_lien_est_pose_et_une_boucle_refusee(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([
        {"type": "tache_creer", "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15",
                                            "duree": 2}},
        {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "debut": "2027-02-17",
                                            "duree": 2}},
    ])
    ouverte.appliquer([{"type": "lien_creer",
                        "valeurs": {"predecesseur": "1", "successeur": "2", "decalage": 1}}])
    assert ouverte.document["liens"][0]["decalage"] == 1
    with pytest.raises(local.RefusLocal) as refus:
        ouverte.appliquer([{"type": "lien_creer",
                            "valeurs": {"predecesseur": "2", "successeur": "2"}}])
    assert refus.value.code == "lien_boucle"


def test_une_cle_doublon_ou_inconnue_est_refusee(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 1}}])
    with pytest.raises(local.RefusLocal) as refus:
        ouverte.appliquer([{"type": "tache_creer", "valeurs": {"cle": "1", "nom": "B"}}])
    assert refus.value.code == "cle_doublon"
    with pytest.raises(local.RefusLocal) as refus:
        ouverte.appliquer([{"type": "tache_modifier", "valeurs": {"cle": "9", "nom": "X"}}])
    assert refus.value.code == "tache_inconnue"


def test_une_operation_inconnue_est_refusee_sans_rien_changer(tmp_path):
    ouverte = session(tmp_path)
    avant = ouverte.document
    with pytest.raises(local.RefusLocal) as refus:
        ouverte.appliquer([{"type": "tache_creer",
                            "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15",
                                        "duree": 1}},
                           {"type": "ordonnancer", "valeurs": {}}])
    assert refus.value.code == "operation_inconnue"
    assert ouverte.document == avant
    assert ouverte.version() == 0


def test_un_enregistrement_laisse_une_copie_de_secours(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    ouverte.enregistrer()
    premier = ouverte.chemin.read_text(encoding="utf-8")
    ouverte.appliquer([{"type": "tache_modifier", "valeurs": {"cle": "1", "nom": "B"}}])
    ouverte.enregistrer()
    secours = ouverte.chemin.with_name(ouverte.chemin.name + ".avant")
    assert secours.exists()
    assert json.loads(secours.read_text(encoding="utf-8"))["taches"][0]["nom"] == "A"
    assert json.loads(premier)["taches"][0]["nom"] == "A"


def test_une_modification_externe_bloque_l_enregistrement(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    ouverte.enregistrer()
    contenu = json.loads(ouverte.chemin.read_text(encoding="utf-8"))
    contenu["taches"][0]["nom"] = "modifié dehors"
    ouverte.chemin.write_text(json.dumps(contenu), encoding="utf-8")
    assert ouverte.modifie_dehors() is True
    ouverte.appliquer([{"type": "tache_modifier", "valeurs": {"cle": "1", "nom": "B"}}])
    with pytest.raises(local.RefusLocal) as refus:
        ouverte.enregistrer()
    assert refus.value.code == "fichier_modifie"
    ouverte.enregistrer(ecraser=True)
    assert json.loads(ouverte.chemin.read_text(encoding="utf-8"))["taches"][0]["nom"] == "B"


def test_enregistrer_sous_change_de_fichier_sans_perdre_le_contenu(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    cible = tmp_path / "copie.json"
    etat = ouverte.enregistrer_sous(cible)
    assert etat["fichier"] == str(cible)
    assert json.loads(cible.read_text(encoding="utf-8"))["taches"][0]["nom"] == "A"


def test_la_reprise_retrouve_le_document_ou_sa_copie(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    ouverte.enregistrer()
    ouverte.appliquer([{"type": "tache_modifier", "valeurs": {"cle": "1", "nom": "B"}}])
    ouverte.enregistrer()
    etat = local.reprendre(ouverte.chemin)
    assert etat["document"]["taches"][0]["nom"] == "B"
    ouverte.chemin.write_text("{cassé", encoding="utf-8")
    etat = local.reprendre(ouverte.chemin)
    assert etat["document"] is None
    assert etat["secours"]["taches"][0]["nom"] == "A"
    assert "secours" in etat["message"]


def test_un_document_illisible_ou_d_un_autre_format_est_refuse(tmp_path):
    fichier = tmp_path / "x.json"
    fichier.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(local.RefusLocal) as refus:
        local.SessionLocale.ouvrir(fichier)
    assert refus.value.code == "document_illisible"
    fichier.write_text(json.dumps({"format": "autre"}), encoding="utf-8")
    with pytest.raises(local.RefusLocal) as refus:
        local.SessionLocale.ouvrir(fichier)
    assert refus.value.code == "format_inconnu"
    with pytest.raises(local.RefusLocal):
        local.SessionLocale.ouvrir(tmp_path / "absent.json")


def test_le_document_est_ordonnance_par_le_moteur_embarque(tmp_path):
    assert moteur.disponible() is True
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    recapitulatif = ouverte.recapitulatif()
    assert recapitulatif["ordonnance"] is True
    assert recapitulatif["version_moteur"] == moteur.version()
    assert ouverte.document["taches"][0]["fin_affichee"] == "2027-02-16"


def test_un_lien_place_le_successeur_sans_date(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([
        {"type": "tache_creer", "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15",
                                           "duree": 2}},
        {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "duree": 3}},
    ])
    assert ouverte.document["taches"][1]["debut"] is None
    ouverte.appliquer([{"type": "lien_creer",
                        "valeurs": {"predecesseur": "1", "successeur": "2", "type": 2}}])
    successeur = ouverte.document["taches"][1]
    assert successeur["debut"] == "2027-02-17"
    assert successeur["fin_affichee"] == "2027-02-19"


def test_un_ferie_ecarte_par_le_moteur_est_dit(tmp_path):
    ouverte = session(tmp_path)
    ouverte.document["calendrier"]["feries"] = ["2027-02-17"]
    ouverte.appliquer([
        {"type": "tache_creer", "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15",
                                           "duree": 2}},
        {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "duree": 2}},
        {"type": "lien_creer", "valeurs": {"predecesseur": "1", "successeur": "2", "type": 2}},
    ])
    assert ouverte.document["taches"][1]["debut"] == "2027-02-18"


def test_le_repli_est_dit_quand_le_moteur_manque(tmp_path, monkeypatch):
    def indisponible(document):
        raise moteur.MoteurIndisponible("moteur absent pour ce test")

    monkeypatch.setattr(local.moteur, "ordonnancer", indisponible)
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    recapitulatif = ouverte.recapitulatif()
    assert recapitulatif["ordonnance"] is False
    assert recapitulatif["version_moteur"] == local.VERSION_MOTEUR
    assert ouverte.document["diagnostics"][0]["code"] == "MOTEUR_ABSENT"
    assert ouverte.document["taches"][0]["fin_affichee"] == "2027-02-16"


def test_simuler_propose_des_dates_sans_rien_ecrire(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([{"type": "tache_creer",
                        "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2}}])
    avant = json.loads(json.dumps(ouverte.document))
    apercu = ouverte.simuler([
        {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "duree": 3}},
        {"type": "lien_creer", "valeurs": {"predecesseur": "1", "successeur": "2", "type": 2}},
    ])
    assert apercu["ordonnance"] is True
    assert [tache["debut"] for tache in apercu["taches"]] == ["2027-02-15", "2027-02-17"]
    assert ouverte.document == avant
    assert ouverte.version() == 1


def test_le_moteur_embarque_donne_les_memes_dates_que_le_serveur(tmp_path):
    domain, _, simulation = moteur._modules()
    ouverte = session(tmp_path)
    ouverte.document["calendrier"]["feries"] = ["2027-02-24"]
    ouverte.appliquer([
        {"type": "tache_creer", "valeurs": {"cle": "1", "nom": "A", "debut": "2027-02-15",
                                           "duree": 2}},
        {"type": "tache_creer", "valeurs": {"cle": "2", "nom": "B", "duree": 3}},
        {"type": "tache_creer", "valeurs": {"cle": "3", "nom": "C", "duree": 2}},
        {"type": "lien_creer", "valeurs": {"predecesseur": "1", "successeur": "2", "type": 2,
                                           "decalage": 1}},
        {"type": "lien_creer", "valeurs": {"predecesseur": "2", "successeur": "3", "type": 1}},
    ])
    embarque = moteur.ordonnancer(ouverte.document)
    serveur = simulation.simuler(moteur.instantane(ouverte.document), [])
    dates_serveur = {tache["cle"]: tache for tache in serveur.projection["taches"]}
    for cle, attendu in embarque["taches"].items():
        assert dates_serveur[cle]["debut"] == attendu["debut"]
        assert dates_serveur[cle]["fin_affichee"] == attendu["fin_affichee"]
    assert [diagnostic["code"] for diagnostic in embarque["diagnostics"]] == [
        diagnostic["code"] for diagnostic in serveur.diagnostics
    ]


def test_un_document_d_un_autre_format_est_refuse_par_le_moteur():
    with pytest.raises(moteur.RefusMoteur) as refus:
        moteur.ordonnancer({"format": "autre", "taches": []})
    assert refus.value.code == "format_inconnu"
