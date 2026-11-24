"""Recette de la carte GAN-D02 : lecture XML bornée."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.profiles import lire_profil
from backend.app.services.gantt.gan.xml_input import (
    DocumentRefuse,
    LIMITES,
    lire_document,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "scheduling"


def _ecrire(tmp_path: Path, nom: str, contenu: bytes) -> Path:
    fichier = tmp_path / nom
    fichier.write_bytes(contenu)
    return fichier


def _refus(chemin: Path, **limites: int) -> str:
    with pytest.raises(DocumentRefuse) as capture:
        lire_document(chemin, limites=limites or None)
    return capture.value.refus.code


def test_un_fichier_du_corpus_se_lit() -> None:
    document = lire_document(FIXTURES / "m2-fs-base-entree.gan")
    assert document.nom_racine == "project"
    assert document.profil.version == "3.3.3330"
    assert document.elements > 10
    assert document.profondeur >= 3
    assert document.octets == (FIXTURES / "m2-fs-base-entree.gan").stat().st_size


def test_le_texte_et_les_espaces_sont_preserves() -> None:
    document = lire_document(FIXTURES / "m2-fs-base-entree.gan")
    taches = document.racine.find("tasks")
    assert taches is not None
    assert taches.text and taches.text.strip() == ""
    premiere = taches.find("task")
    assert premiere is not None
    assert premiere.get("name") == "t0"
    assert premiere.get("start") == "2026-11-24"


def test_le_fichier_n_est_pas_modifie() -> None:
    chemin = FIXTURES / "m2-fs-base-entree.gan"
    avant = hashlib.sha256(chemin.read_bytes()).hexdigest()
    document = lire_document(chemin)
    assert document.empreinte == avant
    assert hashlib.sha256(chemin.read_bytes()).hexdigest() == avant


def test_utf8_avec_bom(tmp_path: Path) -> None:
    contenu = (
        b"\xef\xbb\xbf"
        b'<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR">'
        b"<tasks><task id=\"0\" name=\"R\xc3\xa9union\" start=\"2026-11-24\" duration=\"1\"/></tasks></project>"
    )
    document = lire_document(_ecrire(tmp_path, "bom.gan", contenu))
    assert document.profil.bom is True
    tache = document.racine.find("tasks").find("task")  # type: ignore[union-attr]
    assert tache is not None and tache.get("name") == "Réunion"


def test_ancien_encodage_declare(tmp_path: Path) -> None:
    entete = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>'
        '<project version="3.3.3330" locale="fr_FR"><tasks><task name="Rédaction"/></tasks></project>'
    )
    document = lire_document(_ecrire(tmp_path, "latin.gan", entete.encode("latin-1")))
    assert document.profil.encodage == "iso-8859-1"
    tache = document.racine.find("tasks").find("task")  # type: ignore[union-attr]
    assert tache is not None and tache.get("name") == "Rédaction"


def test_uri_reste_une_donnee(tmp_path: Path) -> None:
    contenu = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<project version="3.3.3330" locale="fr_FR" webLink="https://exemple.test/plan">'
        b"<description>voir file:///c:/secret.txt</description><tasks/></project>"
    )
    document = lire_document(_ecrire(tmp_path, "uri.gan", contenu))
    assert document.racine.get("webLink") == "https://exemple.test/plan"
    assert document.texte("description") == "voir file:///c:/secret.txt"


def test_fichier_vide_refuse(tmp_path: Path) -> None:
    assert _refus(_ecrire(tmp_path, "vide.gan", b"")) == "vide"


def test_fichier_tronque_refuse_avec_position(tmp_path: Path) -> None:
    contenu = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<project version="3.3.3330" locale="fr_FR"><tasks>'
    )
    with pytest.raises(DocumentRefuse) as capture:
        lire_document(_ecrire(tmp_path, "tronque.gan", contenu))
    refus = capture.value.refus
    assert refus.code == "syntaxe"
    assert refus.ligne is not None and refus.colonne is not None
    assert "ligne" in str(refus)


def test_doctype_refuse(tmp_path: Path) -> None:
    contenu = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<!DOCTYPE project [<!ENTITY xxe SYSTEM "file:///c:/secret.txt">]>'
        b'<project version="3.3.3330" locale="fr_FR"><tasks/></project>'
    )
    assert _refus(_ecrire(tmp_path, "dtd.gan", contenu)) == "doctype"


def test_entite_refusee(tmp_path: Path) -> None:
    contenu = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b"<project version=\"3.3.3330\" locale=\"fr_FR\"><tasks><task name=\"&xxe;\"/></tasks></project>"
    )
    assert _refus(_ecrire(tmp_path, "entite.gan", contenu)) == "entite"


def test_limite_d_octets(tmp_path: Path) -> None:
    contenu = b'<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR"><tasks/></project>'
    assert _refus(_ecrire(tmp_path, "gros.gan", contenu), octets=16) == "octets"


def test_limite_de_profondeur(tmp_path: Path) -> None:
    entree = "".join("<a>" for _ in range(8))
    sortie = "".join("</a>" for _ in range(8))
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR">'
        + entree
        + sortie
        + "</project>"
    ).encode("utf-8")
    assert _refus(_ecrire(tmp_path, "profond.gan", contenu), profondeur=4) == "profondeur"


def test_limite_du_nombre_d_elements(tmp_path: Path) -> None:
    taches = "".join(
        f'<task id="{index}" name="t{index}" start="2026-11-24" duration="1"/>' for index in range(30)
    )
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR">'
        f"<tasks>{taches}</tasks></project>"
    ).encode("utf-8")
    assert _refus(_ecrire(tmp_path, "nombreux.gan", contenu), elements=10) == "elements"


def test_limite_de_texte(tmp_path: Path) -> None:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR">'
        "<description>" + "a" * 200 + "</description><tasks/></project>"
    ).encode("utf-8")
    assert _refus(_ecrire(tmp_path, "long.gan", contenu), texte=100) == "texte"


def test_limite_d_attributs(tmp_path: Path) -> None:
    attributs = " ".join(f'a{index}="{index}"' for index in range(12))
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?><project version="3.3.3330" locale="fr_FR">'
        f"<tasks><task {attributs}/></tasks></project>"
    ).encode("utf-8")
    assert _refus(_ecrire(tmp_path, "attributs.gan", contenu), attributs=4) == "attributs"


def test_limites_par_defaut_sont_documentees() -> None:
    assert LIMITES["octets"] == 8 * 1024 * 1024
    assert LIMITES["profondeur"] == 64
    assert LIMITES["elements"] == 20000
    assert LIMITES["texte"] == 1_000_000


def test_profil_et_document_s_accordent() -> None:
    chemin = FIXTURES / "m2-fs-base-entree.gan"
    assert lire_profil(chemin).empreinte == lire_document(chemin).empreinte


def test_sans_racine_reconnue_refus(tmp_path: Path) -> None:
    contenu = b'<?xml version="1.0" encoding="UTF-8"?><other/>'
    assert _refus(_ecrire(tmp_path, "autre.gan", contenu)) == "profil"
