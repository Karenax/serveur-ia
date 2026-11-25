"""Recette de la carte GAN-D06 : résolution des relations entre tâches."""
from __future__ import annotations

import json
from pathlib import Path

from backend.app.services.gantt.gan.read_links import CODES, lire_liens
from backend.app.services.gantt.gan.read_tasks import TYPES_LIEN, lire_taches

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "scheduling"


def _ecrire(tmp_path: Path, nom: str, taches: str) -> Path:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR"><tasks>'
        + taches
        + "</tasks></project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def test_lien_du_corpus_oriente_source_vers_cible() -> None:
    liens = lire_liens(FIXTURES / "m7-fs-rubber-entree.gan")
    assert len(liens.liens) == 1
    lien = liens.liens[0]
    assert lien.source == "0"
    assert lien.cible == "1"
    assert lien.nature == "debut-debut"
    assert lien.durete == "Rubber"
    assert lien.souple is True
    assert liens.ecarts == ()
    assert liens.cycles == ()


def test_les_quatre_types_sont_couverts_par_le_corpus() -> None:
    types: set[int] = set()
    for fichier in sorted(FIXTURES.glob("*.gan")):
        for lien in lire_liens(fichier).liens:
            types.add(lien.type)
    assert types == set(TYPES_LIEN)


def test_reference_vers_une_tache_lue_plus_tard() -> None:
    liens = lire_liens(FIXTURES / "m2-fs-base-entree.gan")
    assert [lien.source for lien in liens.liens] == ["0"]
    assert [lien.cible for lien in liens.liens] == ["1"]
    assert liens.resolus == liens.liens
    assert liens.successeurs("0") == ("1",)
    assert liens.predecesseurs("1") == ("0",)


def test_lien_casse_isole_avec_tache_et_identifiant(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "casse.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="9" type="1" difference="0" hardness="Strong"/></task>',
    )
    liens = lire_liens(fichier)
    assert len(liens.liens) == 1
    assert liens.resolus == ()
    assert len(liens.ecarts) == 1
    ecart = liens.ecarts[0]
    assert ecart.code == "CIBLE_INCONNUE"
    assert ecart.tache == "0"
    assert ecart.cible == "9"
    assert "9" in ecart.message


def test_relation_soi_meme(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "soi.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="0" type="1" difference="0" hardness="Strong"/></task>',
    )
    liens = lire_liens(fichier)
    assert liens.resolus == ()
    codes = [ecart.code for ecart in liens.ecarts]
    assert "SOI_MEME" in codes


def test_doublon_signale(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "doublon.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="1" type="1" difference="0" hardness="Strong"/>'
        '<depend id="1" type="1" difference="0" hardness="Strong"/></task>'
        '<task id="1" name="B" start="2026-12-02" duration="1" complete="0" expand="true"/>',
    )
    liens = lire_liens(fichier)
    assert len(liens.liens) == 2
    assert [ecart.code for ecart in liens.ecarts] == ["DOUBLON"]


def test_cycle_detecte_et_nomme(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "cycle.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="1" type="1" difference="0" hardness="Strong"/></task>'
        '<task id="1" name="B" start="2026-12-02" duration="1" complete="0" expand="true">'
        '<depend id="0" type="1" difference="0" hardness="Strong"/></task>',
    )
    liens = lire_liens(fichier)
    assert liens.cycles == (("0", "1"),)
    assert [ecart.code for ecart in liens.ecarts] == ["CYCLE"]
    assert "0 -> 1" in liens.ecarts[0].message


def test_chaine_sans_cycle(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "chaine.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="1" type="1" difference="0" hardness="Strong"/></task>'
        '<task id="1" name="B" start="2026-12-02" duration="1" complete="0" expand="true">'
        '<depend id="2" type="1" difference="1" hardness="Strong"/></task>'
        '<task id="2" name="C" start="2026-12-05" duration="1" complete="0" expand="true"/>',
    )
    liens = lire_liens(fichier)
    assert liens.cycles == ()
    assert liens.ecarts == ()
    assert liens.successeurs("0") == ("1",)
    assert liens.successeurs("1") == ("2",)
    assert liens.predecesseurs("2") == ("1",)


def test_groupe_porte_un_lien(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "groupe.gan",
        '<task id="0" name="Lot" expand="true">'
        '<task id="1" name="A" start="2026-12-01" duration="1" complete="0" expand="true"/></task>'
        '<task id="2" name="B" start="2026-12-08" duration="1" complete="0" expand="true">'
        '<depend id="0" type="1" difference="0" hardness="Strong"/></task>',
    )
    liens = lire_liens(fichier)
    assert liens.liens[0].cible == "0"
    assert liens.resolus[0].cible == "0"
    assert liens.ecarts == ()


def test_par_tache_indexe_les_liens_resolus() -> None:
    liens = lire_liens(FIXTURES / "m13-chaine-3-entree.gan")
    index = liens.par_tache()
    assert set(index) <= {lien.source for lien in liens.resolus}
    for source, valeurs in index.items():
        assert source in {lien.source for lien in valeurs}


def test_empreinte_et_serialisation() -> None:
    taches = lire_taches(FIXTURES / "m7-fs-rubber-entree.gan")
    liens = lire_liens(FIXTURES / "m7-fs-rubber-entree.gan", taches=taches)
    assert liens.empreinte == taches.empreinte
    charge = json.loads(json.dumps(liens.vers_dict()))
    assert charge["liens"][0]["source"] == "0"
    assert charge["liens"][0]["souple"] is True
    assert charge["ecarts"] == []
    assert "CIBLE_INCONNUE" in CODES
