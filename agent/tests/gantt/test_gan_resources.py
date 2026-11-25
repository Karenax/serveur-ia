"""Recette de la carte GAN-D07 : ressources, rôles, affectations et absences."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from backend.app.services.gantt.gan.read_resources import (
    CODES,
    FINANCIERS,
    RessourceInvalide,
    lire_ressources,
    rapprocher,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "resources"


def _ecrire(tmp_path: Path, nom: str, interieur: str) -> Path:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR">'
        + interieur
        + '<tasks><task id="0" name="A" start="2026-11-23" duration="2" complete="0" expand="true"/>'
        '<task id="1" name="B" start="2026-11-25" duration="2" complete="0" expand="true"/></tasks>'
        "</project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def test_ressources_du_corpus() -> None:
    ressources = lire_ressources(FIXTURES / "r1-ressources-entree.gan")
    assert len(ressources.ressources) == 2
    premiere = ressources.ressources[0]
    assert premiere.id == "0"
    assert premiere.nom == "Camille Roy"
    assert premiere.role_id == "0"
    assert premiere.telephone == "0600000001"
    assert premiere.taux == 40.0
    assert dict(premiere.taux_detail) == {"standard": 40.0}
    assert ressources.taux_porte is True
    assert len(ressources.affectations) == 2


def test_deux_homonymes_avec_roles_distincts(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "homonymes.gan",
        '<roles roleset-name="Equipe"><role id="0" name="Chef de projet"/>'
        '<role id="1" name="Développeuse"/></roles>'
        '<resources><resource id="0" name="Camille Roy" function="0" contacts="camille@exemple.test" phone="0600000001"/>'
        '<resource id="1" name="Camille Roy" function="1" contacts="" phone="0600000002"/></resources>',
    )
    ressources = lire_ressources(fichier)
    assert len(ressources.ressources) == 2
    assert {ressource.id for ressource in ressources.ressources} == {"0", "1"}
    assert ressources.role(ressources.ressources[0].role_id).nom == "Chef de projet"
    assert ressources.role(ressources.ressources[1].role_id).nom == "Développeuse"
    assert ressources.ressources[0].contacts == "camille@exemple.test"


def test_rapprochement_explicite_et_correspondances_multiples(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "rapprochement.gan",
        '<resources><resource id="0" name="Camille Roy"/><resource id="1" name="Inconnue"/></resources>',
    )
    ressources = lire_ressources(fichier)
    correspondances = rapprocher(ressources, ["Camille Roy", "camille  roy", "Dominique Petit"])
    assert correspondances[0].candidats == ("Camille Roy", "camille  roy")
    assert correspondances[0].multiple is True
    assert correspondances[1].candidats == ()
    assert correspondances[1].multiple is False


def test_affectation_a_cinquante_pour_cent(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "moitie.gan",
        '<resources><resource id="0" name="Camille Roy" function="0"/></resources>'
        '<allocations><allocation task-id="0" resource-id="0" function="0" responsible="true" load="50.0"/></allocations>',
    )
    ressources = lire_ressources(fichier)
    affectation = ressources.affectations[0]
    assert affectation.tache_id == "0"
    assert affectation.ressource_id == "0"
    assert affectation.charge == 50.0
    assert affectation.responsable is True
    assert ressources.affectations_de("0") == (affectation,)
    assert ressources.affectations_de("1") == ()


def test_taux_lu_et_masque(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "taux.gan",
        '<resources><resource id="0" name="Camille Roy" contacts="camille@exemple.test" rate="420.5"/></resources>',
    )
    ressources = lire_ressources(fichier)
    assert ressources.ressources[0].taux == 420.5
    assert "taux" not in ressources.vers_dict()["ressources"][0]
    assert "taux_detail" not in ressources.vers_dict()["ressources"][0]
    assert ressources.vers_dict(financier=True)["ressources"][0]["taux"] == 420.5
    assert ressources.sans_financier().ressources[0].taux is None
    assert ressources.sans_financier().ressources[0].taux_detail == {}
    assert FINANCIERS == ("taux", "taux_detail")


def test_taux_du_corpus_lus_par_ressource() -> None:
    ressources = lire_ressources(FIXTURES / "r1-ressources-entree.gan")
    assert ressources.taux_porte is True
    detail = {ressource.id: dict(ressource.taux_detail) for ressource in ressources.ressources}
    assert detail == {"0": {"standard": 40.0}, "1": {"standard": 55.0}}
    assert [ressource.taux for ressource in ressources.ressources] == [40.0, 55.0]
    assert "TAUX_ABSENT" not in CODES


def test_reference_absente_signalee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "absente.gan",
        '<resources><resource id="0" name="Camille Roy"/></resources>'
        '<allocations>'
        '<allocation task-id="0" resource-id="9" function="0" responsible="false" load="100.0"/>'
        '<allocation task-id="7" resource-id="0" function="0" responsible="false" load="100.0"/>'
        "</allocations>",
    )
    ressources = lire_ressources(fichier)
    codes = sorted(ecart.code for ecart in ressources.ecarts)
    assert codes == ["RESSOURCE_INCONNUE", "TACHE_INCONNUE"]
    assert ressources.ecarts[0].ressource == "9"
    assert ressources.ecarts[1].tache == "7"


def test_charge_hors_bornes_signalee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "charge.gan",
        '<resources><resource id="0" name="Camille Roy"/></resources>'
        '<allocations><allocation task-id="0" resource-id="0" load="150.0"/></allocations>',
    )
    ressources = lire_ressources(fichier)
    assert [ecart.code for ecart in ressources.ecarts] == ["CHARGE_HORS_BORNES"]


def test_absence_lue(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "absence.gan",
        '<resources><resource id="0" name="Camille Roy"/></resources>'
        '<vacations><vacation start="2026-11-23" end="2026-11-25" resourceid="0"/></vacations>',
    )
    ressources = lire_ressources(fichier)
    assert len(ressources.absences) == 1
    absence = ressources.absences[0]
    assert absence.ressource_id == "0"
    assert absence.debut == date(2026, 11, 23)
    assert absence.fin == date(2026, 11, 25)
    assert ressources.absences_de("0") == (absence,)


def test_absence_inversee_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "inversee.gan",
        '<resources><resource id="0" name="Camille Roy"/></resources>'
        '<vacations><vacation start="2026-11-25" end="2026-11-23" resourceid="0"/></vacations>',
    )
    with pytest.raises(RessourceInvalide) as capture:
        lire_ressources(fichier)
    assert capture.value.chemin == "vacations/vacation[0]"


def test_charge_illisible_refusee(tmp_path: Path) -> None:
    fichier = _ecrire(
        tmp_path,
        "illisible.gan",
        '<resources><resource id="0" name="Camille Roy"/></resources>'
        '<allocations><allocation task-id="0" resource-id="0" load="moitié"/></allocations>',
    )
    with pytest.raises(RessourceInvalide) as capture:
        lire_ressources(fichier)
    assert capture.value.chemin == "allocations/allocation[0]/load"


def test_vers_dict_est_serialisable() -> None:
    ressources = lire_ressources(FIXTURES / "r1-ressources-entree.gan")
    charge = json.loads(json.dumps(ressources.vers_dict()))
    assert charge["ressources"][0]["nom"] == "Camille Roy"
    assert charge["affectations"][0]["charge"] == 100.0
    assert charge["ecarts"] == []


def test_empreinte_partagee_avec_les_taches() -> None:
    from backend.app.services.gantt.gan.read_tasks import lire_taches

    taches = lire_taches(FIXTURES / "r1-ressources-entree.gan")
    ressources = lire_ressources(FIXTURES / "r1-ressources-entree.gan", taches=taches)
    assert ressources.empreinte == taches.empreinte
