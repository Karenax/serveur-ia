"""Recette de la carte GAN-D12 : écriture du profil .gan cible."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.reader import lire_document_importe
from backend.app.services.gantt.gan.read_calendars import lire_calendrier
from backend.app.services.gantt.gan.read_links import lire_liens
from backend.app.services.gantt.gan.read_resources import lire_ressources
from backend.app.services.gantt.gan.read_tasks import lire_taches
from backend.app.services.gantt.gan.writer import (
    DECLARATION,
    EcritureRefusee,
    ecrire_document,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _ecrire(tmp_path: Path, nom: str, interieur: str) -> Path:
    contenu = (
        DECLARATION
        + '<project version="3.3.3330" locale="fr_FR">'
        + interieur
        + "</project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def _relire(tmp_path: Path, texte: str, nom: str = "sortie.gan") -> Path:
    fichier = tmp_path / nom
    fichier.write_bytes(texte.encode("utf-8"))
    return fichier


def test_entete_encodage_et_fin_de_fichier() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    ecriture = ecrire_document(document)
    assert ecriture.xml.startswith(DECLARATION)
    assert ecriture.xml.endswith("\n")
    assert "\ufeff" not in ecriture.xml
    assert b"\xef\xbb\xbf" not in ecriture.xml.encode("utf-8")


def test_determinisme() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    premier = ecrire_document(document)
    second = ecrire_document(document)
    assert premier.xml == second.xml
    assert premier.empreinte() == second.empreinte()


def test_aller_retour_simple(tmp_path: Path) -> None:
    source = FIXTURES / "scheduling" / "m2-fs-base-entree.gan"
    ecriture = ecrire_document(lire_document_importe(source))
    sortie = _relire(tmp_path, ecriture.xml)
    avant = lire_taches(source)
    apres = lire_taches(sortie)
    assert [(tache.nom, tache.debut, tache.duree) for tache in apres.taches] == [
        (tache.nom, tache.debut, tache.duree) for tache in avant.taches
    ]
    assert [lien.cible for lien in lire_liens(sortie).liens] == ["1"]
    assert lire_calendrier(sortie).semaine.jours == lire_calendrier(source).semaine.jours


def test_renumerotation_et_liens(tmp_path: Path) -> None:
    source = _ecrire(
        tmp_path,
        "bruts.gan",
        '<tasks><task id="5" uid="u5" name="A" start="2026-12-01" duration="2" complete="0" expand="true">'
        '<depend id="9" type="1" difference="0" hardness="Strong"/></task>'
        '<task id="9" uid="u9" name="B" start="2026-12-03" duration="1" complete="0" expand="true"/></tasks>',
    )
    ecriture = ecrire_document(lire_document_importe(source))
    assert dict(ecriture.correspondances) == {"5": "0", "9": "1"}
    sortie = _relire(tmp_path, ecriture.xml)
    taches = lire_taches(sortie)
    assert [tache.id for tache in taches.taches] == ["0", "1"]
    lien = taches.taches[0].liens[0]
    assert lien.predecesseur == "1"
    assert lien.type == 1


def test_reference_invalide_refusee(tmp_path: Path) -> None:
    source = _ecrire(
        tmp_path,
        "cassee.gan",
        '<tasks><task id="0" uid="u0" name="A" start="2026-12-01" duration="2" complete="0" expand="true">'
        '<depend id="7" type="1" difference="0" hardness="Strong"/></task></tasks>',
    )
    with pytest.raises(EcritureRefusee) as capture:
        ecrire_document(lire_document_importe(source))
    assert any("7" in reference for reference in capture.value.references)


def test_groupe_imbrique_conserve(tmp_path: Path) -> None:
    source = _ecrire(
        tmp_path,
        "groupe.gan",
        '<tasks><task id="0" name="Lot" expand="true">'
        '<task id="1" uid="u1" name="A" start="2026-12-01" duration="2" complete="0" expand="true"/>'
        '<task id="2" uid="u2" name="B" start="2026-12-03" duration="1" complete="0" expand="false"/>'
        "</task></tasks>",
    )
    ecriture = ecrire_document(lire_document_importe(source))
    sortie = _relire(tmp_path, ecriture.xml)
    taches = lire_taches(sortie)
    assert [tache.niveau for tache in taches.taches] == [1, 2, 2]
    assert taches.taches[1].parent == "0"


def test_calendrier_preserve(tmp_path: Path) -> None:
    source = FIXTURES / "scheduling" / "m16-ferie-mois1-entree.gan"
    ecriture = ecrire_document(lire_document_importe(source))
    sortie = _relire(tmp_path, ecriture.xml)
    avant = lire_calendrier(source)
    apres = lire_calendrier(sortie)
    assert apres.feries == avant.feries
    assert apres.semaine.jours == avant.semaine.jours

    ignore = FIXTURES / "scheduling" / "m11-jour-ferie-entree.gan"
    ecriture = ecrire_document(lire_document_importe(ignore))
    sortie = _relire(tmp_path, ecriture.xml, "ignore.gan")
    assert [jour.jour for jour in lire_calendrier(sortie).ignores] == [
        jour.jour for jour in lire_calendrier(ignore).ignores
    ]


def test_ressources_et_taux(tmp_path: Path) -> None:
    source = FIXTURES / "resources" / "r1-ressources-entree.gan"
    ecriture = ecrire_document(lire_document_importe(source))
    sortie = _relire(tmp_path, ecriture.xml)
    avant = lire_ressources(source)
    apres = lire_ressources(sortie)
    assert [(r.nom, r.taux) for r in apres.ressources] == [(r.nom, r.taux) for r in avant.ressources]
    assert [(a.tache_id, a.ressource_id, a.charge) for a in apres.affectations] == [
        (a.tache_id, a.ressource_id, a.charge) for a in avant.affectations
    ]


def test_extension_non_reecrite_dans_le_rapport(tmp_path: Path) -> None:
    source = _ecrire(
        tmp_path,
        "extension.gan",
        '<extension-metier a="1"><reglage/></extension-metier><tasks/>',
    )
    ecriture = ecrire_document(lire_document_importe(source))
    assert any("extension" in ligne for ligne in ecriture.rapport)
    assert "extension-metier" not in ecriture.xml


def test_vers_dict_serialisable() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    ecriture = ecrire_document(document)
    charge = json.loads(json.dumps(ecriture.vers_dict()))
    assert charge["taches"] == 2
    assert charge["correspondances"]["0"] == "0"
    assert charge["empreinte"] == ecriture.empreinte()
