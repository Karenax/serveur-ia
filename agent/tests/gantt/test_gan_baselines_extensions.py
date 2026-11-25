"""Recette de la carte GAN-D08 : baselines et extensions préservables."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.extensions import (
    SCHEMA,
    lire_extensions,
)
from backend.app.services.gantt.gan.read_baselines import (
    CODES as CODES_BASELINES,
    BaselineInvalide,
    lire_baselines,
)
from backend.app.services.gantt.gan.read_tasks import lire_taches

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _ecrire(tmp_path: Path, nom: str, interieur: str) -> Path:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR">'
        + interieur
        + "</project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


TACHES = (
    '<tasks><task id="0" name="A" start="2026-12-01" duration="2" complete="0" expand="true"/></tasks>'
)


def test_corpus_sans_baseline() -> None:
    baselines = lire_baselines(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    assert baselines.baselines == ()
    assert baselines.ecarts == (CODES_BASELINES["AUCUNE_BASELINE"],)


def test_tout_le_corpus_se_lit_sans_baseline() -> None:
    fichiers = sorted(FIXTURES.rglob("*.gan"))
    assert len(fichiers) >= 40
    for fichier in fichiers:
        assert lire_baselines(fichier).baselines == ()


def test_baseline_garde_ses_dates_apres_edition(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "baseline.gan",
        '<baselines><baseline id="1" name="Version initiale" date="2026-11-01">'
        '<task id="0" start="2026-11-23" duration="3" complete="0"/>'
        "</baseline></baselines>" + TACHES,
    )
    baselines = lire_baselines(fichier, taches_connues={"0"})
    assert len(baselines.baselines) == 1
    baseline = baselines.baselines[0]
    assert baseline.nom == "Version initiale"
    assert baseline.date == date(2026, 11, 1)
    assert baseline.par_id()["0"].debut == date(2026, 11, 23)
    assert lire_taches(fichier).taches[0].debut == date(2026, 12, 1)
    assert baseline.taches_connues == ("0",)


def test_baseline_reference_inconnue(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "inconnue.gan",
        '<baselines><baseline id="1" name="Ancienne">'
        '<task id="9" start="2026-11-23" duration="1"/>'
        "</baseline></baselines>" + TACHES,
    )
    baselines = lire_baselines(fichier, taches_connues={"0"})
    assert baselines.baselines[0].taches_inconnues == ("9",)
    assert any(CODES_BASELINES["TACHE_INCONNUE"] in ecart for ecart in baselines.ecarts)


def test_baseline_sans_date_signalee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "sans-date.gan",
        '<baselines><baseline id="1"><task id="0"/></baseline></baselines>' + TACHES,
    )
    baselines = lire_baselines(fichier, taches_connues={"0"})
    assert any(CODES_BASELINES["TACHE_SANS_DATE"] in ecart for ecart in baselines.ecarts)


def test_date_de_baseline_invalide_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "date.gan",
        '<baselines><baseline id="1" date="01/11/2026"><task id="0" start="2026-11-23"/></baseline></baselines>'
        + TACHES,
    )
    with pytest.raises(BaselineInvalide) as capture:
        lire_baselines(fichier, taches_connues={"0"})
    assert capture.value.chemin == "baselines/baseline[0]/date"


def test_corpus_sans_extension() -> None:
    fichiers = sorted(FIXTURES.rglob("*.gan"))
    for fichier in fichiers:
        extensions = lire_extensions(fichier)
        assert extensions.extensions == (), fichier
        assert extensions.ecarts == (), fichier


def test_extension_inconnue_preservee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "extension.gan",
        '<extension-metier version="2"><reglage cle="x">valeur brute</reglage></extension-metier>'
        + TACHES,
    )
    extensions = lire_extensions(fichier)
    assert len(extensions.extensions) == 1
    extension = extensions.extensions[0]
    assert extension.balise == "extension-metier"
    assert extension.attributs["version"] == "2"
    assert extension.opaque is True
    assert [ecart.code for ecart in extensions.ecarts] == ["PORTEE_INCONNUE"]


def test_reference_d_extension_invalide(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "reference.gan",
        '<tasks><lien task-id="9"/><task id="0" name="A" start="2026-12-01" duration="2" complete="0" expand="true"/></tasks>',
    )
    extensions = lire_extensions(fichier, taches={"0"})
    codes = [ecart.code for ecart in extensions.ecarts]
    assert "REFERENCE_INVALIDE" in codes
    assert extensions.ecarts[0].reference == "9"
    assert "9" in extensions.ecarts[0].message


def test_extension_a_la_racine_portee_inconnue(tmp_path: Path) -> None:
    fichier = _ecrire(tmp_path, "racine.gan", "<bavardage/>" + TACHES)
    extensions = lire_extensions(fichier)
    assert [extension.balise for extension in extensions.extensions] == ["bavardage"]
    assert [ecart.code for ecart in extensions.ecarts] == ["PORTEE_INCONNUE"]


def test_contenu_opaque_jamais_interprete(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "opaque.gan",
        '<extension-metier><task id="7" name="Fantome" start="2026-12-01" duration="9"/></extension-metier>'
        + TACHES,
    )
    taches = lire_taches(fichier)
    assert [tache.id for tache in taches.taches] == ["0"]
    extensions = lire_extensions(fichier)
    assert extensions.extensions[0].balise == "extension-metier"
    assert extensions.extensions[0].opaque is True
    assert "Fantome" not in taches.vers_dict()["taches"][0]["nom"]


def test_schema_couvre_les_sections_observees() -> None:
    assert "tasks" in SCHEMA["racine"]
    assert "previous" in SCHEMA["racine"]
    assert "task" in SCHEMA["task"]
    assert "rate" in SCHEMA["resource"]


def test_vers_dict_est_serialisable(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "divers.gan",
        '<baselines><baseline id="1" name="V1" date="2026-11-01">'
        '<task id="0" start="2026-11-23" duration="3"/></baseline></baselines>'
        '<extension-metier a="1"><reglage/></extension-metier>' + TACHES,
    )
    baselines = lire_baselines(fichier, taches_connues={"0"})
    extensions = lire_extensions(fichier)
    charge = json.loads(json.dumps(baselines.vers_dict()))
    assert charge["baselines"][0]["taches"][0]["debut"] == "2026-11-23"
    charge_ext = json.loads(json.dumps(extensions.vers_dict()))
    assert charge_ext["extensions"][0]["balise"] == "extension-metier"
    assert baselines.empreinte == extensions.empreinte


def test_attribut_hors_schema_nomme_et_non_perdu(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "baseline-extra.gan",
        '<baselines><baseline id="1" name="V1" couleur="bleu">'
        '<task id="0" start="2026-11-23" duration="3" epingle="true"/>'
        "</baseline></baselines>" + TACHES,
    )
    baselines = lire_baselines(fichier, taches_connues={"0"})
    baseline = baselines.baselines[0]
    assert baseline.attributs_hors_schema == ("couleur",)
    assert baseline.taches[0].attributs_hors_schema == ("epingle",)
    assert any(CODES_BASELINES["ATTRIBUT_HORS_SCHEMA"] in ecart for ecart in baselines.ecarts)
