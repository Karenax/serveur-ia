"""Recette de la carte GAN-D10 : rapprochement et diff d'import."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.mapping import (
    APPARIE,
    CANDIDAT,
    CREE,
    IGNORE,
    MODES,
    MappingInvalide,
    ObjetConnu,
    proposer,
)
from backend.app.services.gantt.gan.reader import lire_document_importe

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _tache(uid: str, nom: str, debut: str = "2026-12-01", duree: int = 2) -> str:
    return (
        f'<task id="{uid}" uid="{uid}" name="{nom}" start="{debut}" duration="{duree}" '
        'complete="0" expand="true"/>'
    )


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


def _document(tmp_path: Path, nom: str, taches: str, ressources: str = "") -> object:
    fichier = _ecrire(tmp_path, nom, f"<tasks>{taches}</tasks>{ressources}")
    return lire_document_importe(fichier)


def _connu(cle: str, uid: str, nom: str, projet: str = "p1") -> ObjetConnu:
    return ObjetConnu(cle=cle, uid=uid, nom=nom, genre="tache", projet=projet)


def test_modes_declares() -> None:
    assert MODES == ("nouveau", "sous_planning", "fusion", "dates_seules")


def test_renommage_avec_uid_conserve(tmp_path: Path) -> None:
    document = _document(tmp_path, "renomme.gan", _tache("u1", "Nouveau nom"))
    proposition = proposer(document, mode="fusion", connues=[_connu("t1", "u1", "Ancien nom")])
    item = proposition.correspondances[0]
    assert item.action == APPARIE
    assert item.cle == "t1"
    assert proposition.creations == ()
    assert proposition.suppressions == ()


def test_reimport_identique_sans_doublon(tmp_path: Path) -> None:
    document = _document(tmp_path, "identique.gan", _tache("u1", "A") + _tache("u2", "B"))
    connues = [_connu("t1", "u1", "A"), _connu("t2", "u2", "B")]
    proposition = proposer(document, mode="fusion", connues=connues)
    assert [item.action for item in proposition.correspondances] == [APPARIE, APPARIE]
    assert proposition.creations == ()
    assert proposition.suppressions == ()
    assert proposition.doublons == ()
    assert proposition.decision_requise is False


def test_remplacement_de_fichier_propose_les_suppressions(tmp_path: Path) -> None:
    document = _document(tmp_path, "remplace.gan", _tache("u1", "A"))
    connues = [_connu("t1", "u1", "A"), _connu("t2", "u2", "Disparue")]
    proposition = proposer(document, mode="fusion", connues=connues)
    assert proposition.suppressions == ("t2",)
    assert proposition.decision_requise is True


def test_uid_identique_autre_projet(tmp_path: Path) -> None:
    document = _document(tmp_path, "autre-projet.gan", _tache("u1", "A"))
    connues = [_connu("t1", "u1", "A", projet="autre")]
    proposition = proposer(document, mode="fusion", connues=connues, projet="p1")
    item = proposition.correspondances[0]
    assert item.action == CANDIDAT
    assert "autre" in (item.raison or "")
    assert proposition.creations == ()


def test_deux_ressources_homonymes(tmp_path: Path) -> None:
    ressources = (
        '<resources><resource id="0" name="Camille Roy"/><resource id="1" name="Camille Roy"/></resources>'
    )
    document = _document(tmp_path, "homonymes.gan", _tache("u1", "A"), ressources)
    connues = [
        ObjetConnu(cle="r1", uid=None, nom="Camille Roy", genre="ressource", projet="p1"),
        ObjetConnu(cle="r2", uid=None, nom="Camille Roy", genre="ressource", projet="p1"),
    ]
    proposition = proposer(document, mode="fusion", connues=connues)
    items = proposition.par_action(CANDIDAT)
    assert items
    assert all(item.genre == "ressource" for item in items)
    assert "HOMONYME" in (items[0].raison or "")


def test_mode_nouveau_cree_tout_sans_supprimer(tmp_path: Path) -> None:
    document = _document(tmp_path, "nouveau.gan", _tache("u1", "A"))
    proposition = proposer(
        document, mode="nouveau", connues=[_connu("t1", "u1", "A")]
    )
    assert proposition.par_action(CREE)
    assert proposition.suppressions == ()
    assert proposition.decision_requise is False


def test_mode_dates_seules_ne_cree_rien(tmp_path: Path) -> None:
    document = _document(tmp_path, "dates.gan", _tache("u1", "A") + _tache("u2", "Nouvelle"))
    connues = [_connu("t1", "u1", "A")]
    proposition = proposer(document, mode="dates_seules", connues=connues)
    actions = {(item.uid, item.action) for item in proposition.correspondances}
    assert ("u1", APPARIE) in actions
    assert ("u2", IGNORE) in actions
    assert proposition.creations == ()
    assert proposition.dates_seules is True
    assert proposition.suppressions == ()


def test_differences_depuis_la_derniere_importation(tmp_path: Path) -> None:
    document = _document(tmp_path, "diff.gan", _tache("u1", "A", debut="2026-12-08"))
    proposition = proposer(
        document,
        mode="fusion",
        connues=[_connu("t1", "u1", "A")],
        origine={"u1": "2026-12-01"},
    )
    assert proposition.differences == ("u1: 2026-12-01 -> 2026-12-08",)


def test_doublon_d_uid_signale(tmp_path: Path) -> None:
    taches = (
        '<task id="0" uid="u1" name="A" start="2026-12-01" duration="2" complete="0" expand="true"/>'
        '<task id="1" uid="u1" name="B" start="2026-12-02" duration="2" complete="0" expand="true"/>'
    )
    document = _document(tmp_path, "doublon.gan", taches)
    proposition = proposer(document, mode="sous_planning", connues=[])
    assert proposition.doublons == ("u1",)
    assert proposition.decision_requise is True


def test_references_hors_perimetre(tmp_path: Path) -> None:
    taches = (
        '<task id="0" uid="u1" name="A" start="2026-12-01" duration="2" complete="0" expand="true">'
        '<depend id="9" type="1" difference="0" hardness="Strong"/></task>'
    )
    document = _document(tmp_path, "reference.gan", taches)
    proposition = proposer(document, mode="fusion", connues=[])
    assert any("lien 0 -> 9" in reference for reference in proposition.references_hors_perimetre)


def test_mode_inconnu_refuse(tmp_path: Path) -> None:
    document = _document(tmp_path, "mode.gan", _tache("u1", "A"))
    with pytest.raises(MappingInvalide):
        proposer(document, mode="magique")


def test_corpus_et_vers_dict() -> None:
    document = lire_document_importe(FIXTURES / "scheduling" / "m2-fs-base-entree.gan")
    proposition = proposer(document, mode="nouveau")
    charge = json.loads(json.dumps(proposition.vers_dict()))
    assert charge["mode"] == "nouveau"
    assert len(charge["correspondances"]) == 2
    assert charge["dates_seules"] is False
    tache = document.taches.taches[0]
    assert tache.debut == date(2026, 11, 24)
