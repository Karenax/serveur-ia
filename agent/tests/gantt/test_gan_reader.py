"""Recette de la carte GAN-D09 : assemblage et rapport du document importé."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from backend.app.services.gantt.gan.reader import (
    RANG,
    SEVERITES,
    lire_document_importe,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _ecrire(tmp_path: Path, nom: str, contenu: str) -> Path:
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def _entete(interieur: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR">' + interieur + "</project>"
    )


def test_document_du_corpus() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    assert document.version_profil == "3.3.3330"
    assert document.profil.nom == "ganttproject-3"
    assert document.cardinalites["taches"] == 2
    assert document.cardinalites["liens"] == 1
    assert document.cardinalites["baselines"] == 0
    assert document.periode == (date(2026, 11, 20), date(2026, 11, 26))
    assert dict(document.dates_sauvegardees) == {"0": "2026-11-24", "1": "2026-11-20"}
    assert document.recalcul_effectue is False


def test_rapport_stable() -> None:
    chemin = FIXTURES / "scheduling" / "m2-fs-base-entree.gan"
    premier = lire_document_importe(chemin)
    second = lire_document_importe(chemin)
    assert premier.constats == second.constats
    assert [constat.vers_dict() for constat in premier.constats] == [
        constat.vers_dict() for constat in second.constats
    ]


def test_tout_le_corpus_produit_un_rapport() -> None:
    fichiers = sorted(FIXTURES.rglob("*.gan"))
    assert len(fichiers) >= 40
    for fichier in fichiers:
        document = lire_document_importe(fichier)
        assert document.version_profil == "3.3.3330", fichier
        assert document.par_severite("erreur") == (), fichier
        assert document.constats, fichier


def test_constats_tries_par_severite() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m11-jour-ferie-entree.gan")
    rangs = [RANG[constat.severite] for constat in document.constats]
    assert rangs == sorted(rangs)
    assert "FERIE_IGNORE" in [constat.regle for constat in document.constats]


def test_plusieurs_erreurs_localisees_dans_le_meme_apercu(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "multiples.gan",
        _entete(
            '<tasks><task id="0" name="A" start="2026-12-01" duration="2" complete="0" expand="true">'
            '<depend id="9" type="1" difference="0" hardness="Strong"/>'
            '</task><task id="1" name="B" start="2026-12-03" duration="1" complete="0" expand="true"/></tasks>'
            '<resources><resource id="0" name="Camille Roy"/></resources>'
            '<allocations><allocation task-id="0" resource-id="0" load="150.0"/></allocations>'
        ),
    )
    document = lire_document_importe(fichier)
    regles = [constat.regle for constat in document.constats]
    assert "LIEN_VERS_ABSENT" in regles
    assert "CHARGE_HORS_BORNES" in regles
    emplacements = {constat.emplacement for constat in document.constats}
    assert len(emplacements) >= 2
    assert document.cardinalites["liens"] == 1
    assert document.cardinalites["affectations"] == 1


def test_fichier_illisible_donne_une_erreur_localisee(tmp_path: Path) -> None:
    fichier = _ecrire(tmp_path, "tronque.gan", _entete("<tasks><task id=\"0\"")[:-15])
    document = lire_document_importe(fichier)
    assert document.par_severite("erreur")
    erreur = document.par_severite("erreur")[0]
    assert erreur.regle == "FICHIER_ILLISIBLE"
    assert document.taches is None
    assert document.constats[0].severite == "erreur"


def test_section_illisible_n_empeche_pas_le_reste(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "duree.gan",
        _entete(
            '<tasks><task id="0" name="A" start="2026-12-01" duration="trois" complete="0" expand="true"/></tasks>'
        ),
    )
    document = lire_document_importe(fichier)
    erreurs = document.par_severite("erreur")
    assert erreurs
    assert all(erreur.regle == "SECTION_ILLISIBLE" for erreur in erreurs)
    assert any("duration" in erreur.message for erreur in erreurs)
    assert document.projet is not None
    assert document.taches is None
    assert document.cardinalites["taches"] == 0


def test_extension_preservee_dans_le_rapport(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "extension.gan",
        _entete('<extension-metier a="1"><reglage/></extension-metier><tasks/>'),
    )
    document = lire_document_importe(fichier)
    regles = [constat.regle for constat in document.constats]
    assert "EXTENSION_PRESERVEE" in regles
    assert "EXTENSION_HORS_SECTION" in regles
    assert document.cardinalites["extensions"] == 1


def test_severites_et_vers_dict() -> None:
    document = lire_document_importe(FIXTURES / "resources" / "r1-ressources-entree.gan")
    assert SEVERITES == ("erreur", "avertissement", "information")
    charge = json.loads(json.dumps(document.vers_dict()))
    assert charge["profil"]["profil"] == "ganttproject-3"
    assert charge["cardinalites"]["ressources"] == 2
    assert charge["recalcul_effectue"] is False
    assert charge["periode"][0] == "2026-11-24"
    assert isinstance(charge["constats"], list)
