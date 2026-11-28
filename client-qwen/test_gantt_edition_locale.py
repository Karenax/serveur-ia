"""Édition locale réelle : aperçus, application, annulation et protection du fichier."""
from copy import deepcopy
import json

import pytest

import gantt_edition_locale as atelier
import gantt_local as local


CREER = {
    "type": "tache_creer",
    "valeurs": {"cle": "A", "nom": "Cadrage", "debut": "2027-02-15", "duree": 2},
}
MODIFIER = {
    "type": "tache_modifier",
    "valeurs": {"cle": "A", "nom": "Cadrage final", "duree": 4},
}


def session(tmp_path):
    return local.SessionLocale.creer(tmp_path, "atelier.json")


def demande(session_locale, operations, request_id):
    apercu = atelier.simuler(session_locale, {
        "expected_revision": session_locale.version(),
        "operations": deepcopy(operations),
    })
    return apercu, {
        "expected_revision": apercu["revision"],
        "expected_preview_sha256": apercu["preview_sha256"],
        "engine_version": apercu["engine_version"],
        "operations": deepcopy(operations),
        "request_id": request_id,
    }


def tache(session_locale, cle="A"):
    return next(valeur for valeur in session_locale.document["taches"] if valeur["cle"] == cle)


def test_simuler_ne_modifie_ni_le_document_ni_le_fichier(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([CREER])
    document_avant = deepcopy(ouverte.document)
    fichier_avant = ouverte.chemin.read_bytes()
    operations = [{"type": "tache_modifier", "valeurs": {"cle": "A", "duree": 5}}]
    operations_avant = deepcopy(operations)

    apercu = atelier.simuler(ouverte, {
        "expected_revision": ouverte.version(),
        "operations": operations,
    })

    assert ouverte.document == document_avant
    assert ouverte.chemin.read_bytes() == fichier_avant
    assert ouverte.version() == 1
    assert operations == operations_avant
    assert atelier.historique(ouverte).avant is None
    assert not atelier.historique(ouverte).requetes
    assert apercu["revision"] == 1
    assert apercu["preview_sha256"] == apercu["preview_token"]
    assert next(v for v in apercu["taches"] if v["cle"] == "A")["duree"] == 5


def test_appliquer_cree_puis_modifie_et_enregistre_le_resultat(tmp_path):
    ouverte = session(tmp_path)
    fichier_initial = ouverte.chemin.read_bytes()

    apercu, corps = demande(ouverte, [CREER], "creation-1")
    creation = atelier.appliquer(ouverte, corps)

    assert creation["revision"] == 1
    assert creation["request_id"] == "creation-1"
    assert creation["changes"]["ajoutees"] == ["A"]
    assert tache(ouverte)["nom"] == "Cadrage"
    assert tache(ouverte)["fin_affichee"] == "2027-02-16"
    assert ouverte.chemin.read_bytes() == fichier_initial

    apercu, corps = demande(ouverte, [MODIFIER], "modification-1")
    modification = atelier.appliquer(ouverte, corps)

    assert apercu["engine_version"] == modification["engine_version"]
    assert modification["revision"] == 2
    assert tache(ouverte)["nom"] == "Cadrage final"
    assert tache(ouverte)["duree"] == 4
    assert tache(ouverte)["fin_affichee"] == "2027-02-18"
    assert ouverte.chemin.read_bytes() == fichier_initial

    ouverte.enregistrer()
    relue = local.SessionLocale.ouvrir(ouverte.chemin)
    assert relue.version() == 2
    assert tache(relue)["nom"] == "Cadrage final"
    assert tache(relue)["duree"] == 4


@pytest.mark.parametrize(("champ", "valeur", "code"), [
    ("expected_preview_sha256", "0" * 64, "apercu_perime"),
    ("engine_version", "moteur-ancien", "apercu_perime"),
    ("expected_revision", -1, "planning_modifie"),
])
def test_refuse_un_apercu_perime_sans_mutation(tmp_path, champ, valeur, code):
    ouverte = session(tmp_path)
    ouverte.appliquer([CREER])
    _, corps = demande(ouverte, [MODIFIER], "apercu-perime")
    corps[champ] = valeur
    document_avant = deepcopy(ouverte.document)
    fichier_avant = ouverte.chemin.read_bytes()

    with pytest.raises(atelier.RefusAtelier) as refus:
        atelier.appliquer(ouverte, corps)

    assert refus.value.code == code
    assert refus.value.statut == 409
    assert ouverte.document == document_avant
    assert ouverte.chemin.read_bytes() == fichier_avant
    assert ouverte.version() == 1


def test_rejouer_une_requete_est_idempotent_et_un_reemploi_modifie_est_refuse(tmp_path):
    ouverte = session(tmp_path)
    _, corps = demande(ouverte, [CREER], "creation-idempotente")
    premier = atelier.appliquer(ouverte, corps)
    document_apres = deepcopy(ouverte.document)
    fichier_apres = ouverte.chemin.read_bytes()

    rejoue = atelier.appliquer(ouverte, deepcopy(corps))

    assert rejoue == premier
    assert ouverte.document == document_apres
    assert ouverte.chemin.read_bytes() == fichier_apres
    assert ouverte.version() == 1

    corps_modifie = deepcopy(corps)
    corps_modifie["operations"][0]["valeurs"]["duree"] = 9
    with pytest.raises(atelier.RefusAtelier) as refus:
        atelier.appliquer(ouverte, corps_modifie)

    assert refus.value.code == "demande_modifiee"
    assert refus.value.statut == 409
    assert ouverte.document == document_apres
    assert ouverte.chemin.read_bytes() == fichier_apres


def test_annuler_retablit_les_valeurs_et_rend_le_diff(tmp_path):
    ouverte = session(tmp_path)
    _, corps = demande(ouverte, [CREER], "creation-a-annuler")
    atelier.appliquer(ouverte, corps)
    avant_modification = deepcopy(ouverte.document)
    _, corps = demande(ouverte, [MODIFIER], "modification-a-annuler")
    atelier.appliquer(ouverte, corps)

    annulation = atelier.annulation(ouverte)
    assert annulation["revision"] == 2
    assert isinstance(annulation["id"], str) and annulation["id"]
    assert annulation["operations"] == [{
        "type": atelier.ANNULER,
        "valeurs": {"id": annulation["id"]},
    }]

    apercu, corps = demande(ouverte, annulation["operations"], "annulation-1")
    resultat = atelier.appliquer(ouverte, corps)

    assert apercu["preview_token"] == corps["expected_preview_sha256"]
    assert next(v for v in apercu["taches"] if v["cle"] == "A")["nom"] == "Cadrage"
    assert resultat["revision"] == 3
    assert resultat["request_id"] == "annulation-1"
    assert tache(ouverte)["nom"] == avant_modification["taches"][0]["nom"]
    assert tache(ouverte)["duree"] == avant_modification["taches"][0]["duree"]
    assert tache(ouverte)["fin_affichee"] == avant_modification["taches"][0]["fin_affichee"]
    titre = next(v for v in resultat["changes"]["changements"]
                 if v["tache"] == "A" and v["champ"] == "Titre")
    assert (titre["avant"], titre["apres"]) == ("Cadrage final", "Cadrage")
    assert resultat["changes"]["ajoutees"] == []
    assert resultat["changes"]["retirees"] == []
    assert atelier.etat(ouverte)["annulation_disponible"] is False
    with pytest.raises(atelier.RefusAtelier) as refus:
        atelier.annulation(ouverte)
    assert refus.value.code == "aucune_annulation"
    assert refus.value.statut == 409


def test_un_fichier_modifie_dehors_est_protege(tmp_path):
    ouverte = session(tmp_path)
    ouverte.appliquer([CREER])
    ouverte.enregistrer()
    _, corps = demande(ouverte, [MODIFIER], "conflit-externe")
    document_avant = deepcopy(ouverte.document)

    externe = json.loads(ouverte.chemin.read_text(encoding="utf-8"))
    externe["taches"][0]["nom"] = "Écrit dehors"
    ouverte.chemin.write_text(json.dumps(externe, ensure_ascii=False), encoding="utf-8")
    fichier_externe = ouverte.chemin.read_bytes()

    with pytest.raises(atelier.RefusAtelier) as refus:
        atelier.simuler(ouverte, {
            "expected_revision": ouverte.version(),
            "operations": [MODIFIER],
        })
    assert refus.value.code == "fichier_modifie"
    assert refus.value.statut == 409

    with pytest.raises(atelier.RefusAtelier) as refus:
        atelier.appliquer(ouverte, corps)
    assert refus.value.code == "fichier_modifie"
    assert refus.value.statut == 409

    with pytest.raises(local.RefusLocal) as refus:
        ouverte.enregistrer()
    assert refus.value.code == "fichier_modifie"
    assert ouverte.document == document_avant
    assert ouverte.chemin.read_bytes() == fichier_externe
