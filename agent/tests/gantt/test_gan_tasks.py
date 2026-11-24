"""Recette de la carte GAN-D04 : tâches, groupes, jalons et liens."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.read_tasks import (
    TYPES_LIEN,
    TacheInvalide,
    lire_taches,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "scheduling"


def _ecrire(tmp_path: Path, nom: str, interieur: str) -> Path:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR"><tasks>'
        + interieur
        + "</tasks></project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def _refus(chemin: Path) -> str:
    with pytest.raises(TacheInvalide) as capture:
        lire_taches(chemin)
    return capture.value.chemin


def test_taches_du_corpus() -> None:
    taches = lire_taches(FIXTURES / "m2-fs-base-entree.gan")
    assert len(taches.taches) == 2
    premiere = taches.taches[0]
    assert premiere.id == "0"
    assert premiere.uid == "c10c3bab5937412c829c2fdd4bcb062a"
    assert premiere.nom == "t0"
    assert premiere.debut == date(2026, 11, 24)
    assert premiere.duree == 3
    assert premiere.avancement == 0
    assert premiere.deplie is True
    assert premiere.reunion is False
    assert premiere.jalon is False
    assert premiere.niveau == 1
    assert premiere.parent is None


def test_definitions_de_champs_lues() -> None:
    taches = lire_taches(FIXTURES / "m2-fs-base-entree.gan")
    noms = {definition.nom for definition in taches.definitions}
    assert {"name", "begindate", "enddate", "duration", "completion"} <= noms
    assert all(definition.id.startswith("tpd") for definition in taches.definitions)


def test_liens_types_et_duretes() -> None:
    taches = lire_taches(FIXTURES / "m7-fs-rubber-entree.gan")
    liens = taches.liens()
    assert liens
    premier = liens[0]
    assert premier.predecesseur == "1"
    assert premier.type == 2
    assert premier.nature == TYPES_LIEN[2] == "debut-debut"
    assert premier.difference == 0
    assert premier.durete == "Rubber"
    assert set(TYPES_LIEN) == {1, 2, 3, 4}


def test_decallage_negatif_conserve() -> None:
    taches = lire_taches(FIXTURES / "m10-lag-negatif-entree.gan")
    differences = {lien.difference for lien in taches.liens()}
    assert -2 in differences


def test_jalon_reconnu(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "jalon.gan",
        '<task id="0" name="Livraison" start="2026-12-01" duration="0" complete="0" expand="true"/>',
    )
    taches = lire_taches(fichier)
    assert taches.taches[0].jalon is True
    assert taches.jalons() == (taches.taches[0],)
    assert taches.taches[0].duree == 0


def test_groupe_et_hierarchie(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "groupe.gan",
        '<task id="0" name="Lot" expand="true">'
        '<task id="1" name="A" start="2026-12-01" duration="2" complete="50" expand="true"/>'
        '<task id="2" name="B" start="2026-12-03" duration="1" complete="100" expand="false"/>'
        "</task>",
    )
    taches = lire_taches(fichier)
    assert [tache.id for tache in taches.taches] == ["0", "1", "2"]
    groupe = taches.taches[0]
    assert groupe.niveau == 1 and groupe.parent is None and groupe.duree is None
    enfant = taches.taches[1]
    assert enfant.niveau == 2
    assert enfant.parent == "0"
    assert enfant.avancement == 50
    assert taches.taches[2].deplie is False


def test_champ_personnalise_rattache_a_sa_definition(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "champs.gan",
        '<taskproperties><taskproperty id="tpd1" name="priority" type="default" valuetype="int"/></taskproperties>'
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<taskproperty id="tpd1" value="2"/></task>',
    )
    taches = lire_taches(fichier)
    assert taches.taches[0].champs["priority"] == "2"
    assert taches.taches[0].priorite == "2"


def test_champ_sans_definition_refuse(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "inconnu.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<taskproperty id="tpdX" value="2"/></task>',
    )
    assert _refus(fichier).endswith("/taskproperty")


def test_duree_invalide_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "duree.gan",
        '<task id="0" name="A" start="2026-12-01" duration="trois" complete="0" expand="true"/>',
    )
    assert _refus(fichier) == "tasks/task[0]/duration"


def test_date_invalide_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "date.gan",
        '<task id="0" name="A" start="01/12/2026" duration="1" complete="0" expand="true"/>',
    )
    assert _refus(fichier) == "tasks/task[0]/start"


def test_avancement_hors_bornes_refuse(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "avancement.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="120" expand="true"/>',
    )
    assert _refus(fichier) == "tasks/task[0]/complete"


def test_type_de_lien_inconnu_refuse(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "lien.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="1" type="7" difference="0" hardness="Strong"/></task>',
    )
    assert _refus(fichier) == "tasks/task[0]/depend[0]/type"


def test_durete_inconnue_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "durete.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true">'
        '<depend id="1" type="2" difference="0" hardness="Elastic"/></task>',
    )
    assert _refus(fichier) == "tasks/task[0]/depend[0]/hardness"


def test_identifiant_en_double_refuse(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "double.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true"/>'
        '<task id="0" name="B" start="2026-12-02" duration="1" complete="0" expand="true"/>',
    )
    assert _refus(fichier) == "tasks"


def test_section_absente_refusee(tmp_path: Path) -> None:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR"><resources/></project>'
    )
    fichier = tmp_path / "sans-taches.gan"
    fichier.write_bytes(contenu.encode("utf-8"))
    assert _refus(fichier) == "tasks"


def test_notes_et_couleur_conservees(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "notes.gan",
        '<task id="0" name="A" start="2026-12-01" duration="1" complete="0" expand="true" color="#ff0000">'
        "<notes>Prévenir l'équipe</notes></task>",
    )
    tache = lire_taches(fichier).taches[0]
    assert tache.notes == "Prévenir l'équipe"
    assert tache.couleur == "#ff0000"


def test_vers_dict_est_serialisable() -> None:
    taches = lire_taches(FIXTURES / "m2-fs-base-entree.gan")
    charge = json.loads(json.dumps(taches.vers_dict()))
    assert charge["empreinte"] == taches.empreinte
    assert charge["taches"][0]["debut"] == "2026-11-24"
    assert charge["taches"][0]["liens"][0]["predecesseur"] == "1"
    assert charge["taches"][0]["liens"][0]["nature"] == "debut-debut"
    assert charge["definitions"][0]["valuetype"]


def test_valeur_brute_conservee() -> None:
    taches = lire_taches(FIXTURES / "m2-fs-base-entree.gan")
    brute = dict(taches.taches[0].brut)
    assert brute["name"] == "t0"
    assert brute["expand"] == "true"


def test_groupe_imbrique_jalon_et_homonymes(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "imbrique.gan",
        '<task id="0" name="Phase" expand="true">'
        '<task id="1" name="Recette" start="2026-12-01" duration="2" complete="100" expand="true">'
        "<notes>Contrôle final</notes></task>"
        '<task id="2" name="Recette" start="2026-12-03" duration="1" complete="0" expand="true"/>'
        '<task id="3" name="Jalon" start="2026-12-05" duration="0" complete="0" expand="true"/>'
        "</task>",
    )
    taches = lire_taches(fichier)
    identifiants = [tache.id for tache in taches.taches]
    assert identifiants == ["0", "1", "2", "3"]
    assert [tache.niveau for tache in taches.taches] == [1, 2, 2, 2]
    assert {tache.parent for tache in taches.taches[1:]} == {"0"}
    homonymes = [tache for tache in taches.taches if tache.nom == "Recette"]
    assert len(homonymes) == 2
    assert homonymes[0].avancement == 100
    assert homonymes[0].notes == "Contrôle final"
    assert taches.jalons()[0].id == "3"
