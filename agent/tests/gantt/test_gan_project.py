"""Recette de la carte GAN-D03 : métadonnées et réglages du projet."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.read_project import (
    ATTRIBUTS,
    PARTAGEABLE,
    PORTEES,
    PREFERENCE_LOCALE,
    lire_projet,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "scheduling"


def _ecrire(tmp_path: Path, nom: str, contenu: str) -> Path:
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def test_metadonnees_du_corpus() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    assert projet.nom == "Untitled Gantt Project"
    assert projet.organisation == ""
    assert projet.lien == "http://"
    assert projet.locale == "fr_FR"
    assert projet.version == "3.3.3330"
    assert projet.profil_nom == "ganttproject-3"


def test_description_vide_et_pleine(tmp_path: Path) -> None:
    vide = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    assert vide.description == ""

    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR">'
        "<description>Palette 2027 : réunion, congés, jalons</description><tasks/></project>"
    )
    plein = lire_projet(_ecrire(tmp_path, "description.gan", contenu))
    assert plein.description == "Palette 2027 : réunion, congés, jalons"
    assert "é" in plein.description


def test_date_d_affichage_differente_de_la_date_du_projet() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    assert projet.date_affichage == "2026-11-24"
    document = FIXTURES / "m2-fs-base-entree.gan"
    texte = document.read_text(encoding="utf-8")
    assert 'start="2026-11-20"' in texte
    assert projet.date_affichage != "2026-11-20"


def test_accent_et_url_conserves(tmp_path: Path) -> None:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project name="Rédaction été" company="Atelier Léa" '
        'webLink="https://exemple.test/plan?année=2027" version="3.3.3330" locale="fr_FR">'
        "<description>Suivi des congés</description>"
        "<view id=\"gantt-chart\"><field id=\"tpd3\" name=\"Nom\" width=\"200\" order=\"0\"/></view>"
        "<tasks/></project>"
    )
    projet = lire_projet(_ecrire(tmp_path, "accents.gan", contenu))
    assert projet.nom == "Rédaction été"
    assert projet.organisation == "Atelier Léa"
    assert projet.lien == "https://exemple.test/plan?année=2027"


def test_vues_et_colonnes_du_corpus() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    assert projet.vues
    identifiants = [vue.id for vue in projet.vues]
    assert "gantt-chart" in identifiants
    gantt = next(vue for vue in projet.vues if vue.id == "gantt-chart")
    assert gantt.zoom == "default:2"
    assert gantt.champs
    premiere = gantt.champs[0]
    assert premiere.id == "tpd15"
    assert premiere.nom == "Notes"
    assert premiere.largeur == 20
    assert premiere.ordre == -1
    assert gantt.options["filter.completedTasks"] == "false"


def test_valeur_brute_conservee_pour_reexportation() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    assert projet.brut["name"] == "Untitled Gantt Project"
    assert projet.brut["gantt-divider-location"] == "351"
    assert projet.champ("separateur_gantt") == "351"
    gantt = projet.vues[0]
    assert dict(gantt.attributs)["id"] == gantt.id


def test_chaque_champ_a_une_portee() -> None:
    for champ in ATTRIBUTS:
        assert PORTEES[champ] in {PARTAGEABLE, PREFERENCE_LOCALE}
    assert PORTEES["nom"] == PARTAGEABLE
    assert PORTEES["description"] == PARTAGEABLE
    assert PORTEES["locale"] == PARTAGEABLE
    assert PORTEES["date_affichage"] == PREFERENCE_LOCALE
    assert PORTEES["vues"] == PREFERENCE_LOCALE


def test_partageables_et_preferences_sont_disjoints() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    partageables = projet.partageables()
    preferences = projet.preferences()
    assert set(partageables) & set(preferences) == set()
    assert partageables["nom"] == "Untitled Gantt Project"
    assert partageables["locale"] == "fr_FR"
    assert preferences["date_affichage"] == "2026-11-24"
    assert preferences["separateur_gantt"] == "351"
    assert "vues" not in preferences


def test_portee_inconnue_leve() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    with pytest.raises(KeyError):
        projet.portee("notes")
    with pytest.raises(KeyError):
        projet.champ("notes")


def test_champ_absent_rend_none(tmp_path: Path) -> None:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR"><tasks/></project>'
    )
    projet = lire_projet(_ecrire(tmp_path, "minimal.gan", contenu))
    assert projet.champ("nom") is None
    assert projet.nom == ""
    assert projet.vues == ()
    assert projet.partageables()["locale"] == "fr_FR"


def test_vers_dict_est_serialisable() -> None:
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan")
    charge = json.loads(json.dumps(projet.vers_dict()))
    assert charge["profil"] == "ganttproject-3"
    assert charge["portees"]["date_affichage"] == PREFERENCE_LOCALE
    assert charge["vues"][0]["champs"][0]["nom"] == "Notes"
    assert charge["partageables"]["locale"] == "fr_FR"


def test_document_deja_lu_est_reutilise() -> None:
    from backend.app.services.gantt.gan.xml_input import lire_document

    document = lire_document(FIXTURES / "m2-fs-base-entree.gan")
    projet = lire_projet(FIXTURES / "m2-fs-base-entree.gan", document=document)
    assert projet.empreinte == document.empreinte
