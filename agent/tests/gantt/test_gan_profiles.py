"""Recette de la carte GAN-D01 : profils documentaires .gan."""
from __future__ import annotations

import hashlib
from pathlib import Path

from backend.app.services.gantt.gan.profiles import SECTIONS, lire_profil

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _fichiers() -> list[Path]:
    return sorted(FIXTURES.rglob("*.gan"))


def test_les_fixtures_gan_sont_presentes() -> None:
    assert len(_fichiers()) >= 40


def test_chaque_fixture_est_classee() -> None:
    fichiers = _fichiers()
    assert fichiers
    for fichier in fichiers:
        profil = lire_profil(fichier)
        assert profil.nom in {"ganttproject-3", "ganttproject-2", "ganttproject-sans-version"}, fichier
        assert profil.racine == "project", fichier
        assert profil.version == "3.3.3330", fichier
        assert profil.encodage == "utf-8", fichier
        assert profil.bom is False, fichier
        assert profil.locale == "fr_FR", fichier
        assert profil.octets == fichier.stat().st_size, fichier
        assert "tasks" in profil.sections, fichier
        assert "resources" in profil.sections, fichier
        assert profil.diagnostics == (), fichier


def test_sections_suivies_et_ordonnees() -> None:
    profil = lire_profil(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    assert set(profil.sections) <= set(SECTIONS)
    assert profil.sections.index("tasks") < profil.sections.index("resources")


def test_empreinte_stable_et_fichier_intact() -> None:
    fichier = FIXTURES / "scheduling" / "m2-fs-base-entree.gan"
    avant = hashlib.sha256(fichier.read_bytes()).hexdigest()
    profil = lire_profil(fichier)
    apres = hashlib.sha256(fichier.read_bytes()).hexdigest()
    assert avant == apres
    assert profil.empreinte == avant


def test_racine_inconnue_produit_un_diagnostic(tmp_path: Path) -> None:
    fichier = tmp_path / "autre.gan"
    fichier.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<other/>\n')
    profil = lire_profil(fichier)
    assert profil.nom == "inconnu"
    assert profil.famille == "inconnu"
    assert profil.racine == "other"
    assert any("racine inattendue" in texte for texte in profil.diagnostics)


def test_version_absente_est_signalee(tmp_path: Path) -> None:
    fichier = tmp_path / "ancien.gan"
    fichier.write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n<project locale="fr_FR"><tasks/></project>\n')
    profil = lire_profil(fichier)
    assert profil.nom == "ganttproject-sans-version"
    assert "version absente de la racine" in profil.diagnostics


def test_encodage_declare_est_retenu(tmp_path: Path) -> None:
    fichier = tmp_path / "latin.gan"
    entete = '<?xml version="1.0" encoding="ISO-8859-1"?>\n<project version="3.3.3330" locale="fr_FR"><tasks><task name="Rédaction"/></tasks></project>\n'
    fichier.write_bytes(entete.encode("latin-1"))
    profil = lire_profil(fichier)
    assert profil.encodage == "iso-8859-1"
    assert profil.version == "3.3.3330"
    assert "tasks" in profil.sections


def test_bom_detecte(tmp_path: Path) -> None:
    fichier = tmp_path / "bom.gan"
    fichier.write_bytes(
        b"\xef\xbb\xbf"
        + b'<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR"><tasks/></project>'
    )
    profil = lire_profil(fichier)
    assert profil.bom is True
    assert profil.encodage == "utf-8-sig"
    assert profil.nom == "ganttproject-3"


def test_fichier_absent_est_signale(tmp_path: Path) -> None:
    profil = lire_profil(tmp_path / "absente.gan")
    assert profil.nom == "inconnu"
    assert profil.octets == 0
    assert profil.diagnostics and "lecture impossible" in profil.diagnostics[0]


def test_fichier_vide_est_signale(tmp_path: Path) -> None:
    fichier = tmp_path / "vide.gan"
    fichier.write_bytes(b"")
    profil = lire_profil(fichier)
    assert profil.nom == "inconnu"
    assert "fichier vide" in profil.diagnostics


def test_vers_dict_est_serialisable() -> None:
    import json

    profil = lire_profil(FIXTURES / "resources" / "r1-ressources-entree.gan")
    charge = json.loads(json.dumps(profil.vers_dict()))
    assert charge["profil"] == profil.nom
    assert charge["sections"] == list(profil.sections)
    assert charge["empreinte"] == profil.empreinte
