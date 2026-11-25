"""Recette de la carte GAN-D05 : calendrier de projet et exceptions."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from backend.app.services.gantt.calendar import CalendrierTravail
from backend.app.services.gantt.gan.read_calendars import (
    ATTRIBUTS_JOURS,
    CalendrierInvalide,
    lire_calendrier,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt" / "scheduling"


def _ecrire(tmp_path: Path, nom: str, interieur: str) -> Path:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="3.3.3330" locale="fr_FR">'
        + interieur
        + "<tasks/></project>"
    )
    fichier = tmp_path / nom
    fichier.write_bytes(contenu.encode("utf-8"))
    return fichier


def _semaine(jours: dict[str, str] | None = None) -> str:
    valeurs = {attribut: "1" for attribut in ATTRIBUTS_JOURS}
    valeurs.update({attribut: "0" for attribut in ("mon", "tue", "wed", "thu", "fri")})
    if jours:
        valeurs.update(jours)
    attributs = " ".join(f'{nom}="{valeur}"' for nom, valeur in valeurs.items())
    return (
        "<calendars><day-types>"
        f'<default-week id="1" name="default" {attributs}/>'
        '<only-show-weekends value="false"/><overriden-day-types/>'
        "</day-types></calendars>"
    )


def test_semaine_type_du_corpus() -> None:
    calendrier = lire_calendrier(FIXTURES / "m2-fs-base-entree.gan")
    assert calendrier.semaine.jours == (True, True, True, True, True, False, False)
    assert calendrier.semaine.nom == "default"
    assert calendrier.semaine.id == "1"
    assert calendrier.feries == ()
    assert calendrier.ignores == ()
    assert calendrier.pret_pour_recalcul is True
    assert calendrier.avertissements == ()


def test_jour_ferie_applique_sous_calendars() -> None:
    calendrier = lire_calendrier(FIXTURES / "m16-ferie-mois1-entree.gan")
    assert calendrier.feries == (date(2026, 11, 25),)
    assert calendrier.pret_pour_recalcul is True
    assert calendrier.travaille(date(2026, 11, 25)) is False
    assert calendrier.travaille(date(2026, 11, 24)) is True


def test_jours_ouvres_identiques_sur_une_periode_connue() -> None:
    sans_ferie = lire_calendrier(FIXTURES / "m2-fs-base-entree.gan")
    avec_ferie = lire_calendrier(FIXTURES / "m16-ferie-mois1-entree.gan")
    debut, fin = date(2026, 11, 23), date(2026, 11, 30)
    assert sans_ferie.jours_ouvres(debut, fin) == [
        date(2026, 11, 23),
        date(2026, 11, 24),
        date(2026, 11, 25),
        date(2026, 11, 26),
        date(2026, 11, 27),
    ]
    assert avec_ferie.jours_ouvres(debut, fin) == [
        date(2026, 11, 23),
        date(2026, 11, 24),
        date(2026, 11, 26),
        date(2026, 11, 27),
    ]
    assert avec_ferie.compter(debut, fin) == 4


def test_le_moteur_compte_les_memes_jours() -> None:
    calendrier = lire_calendrier(FIXTURES / "m16-ferie-mois1-entree.gan")
    travail = CalendrierTravail(semaine=(True, True, True, True, True, False, False), feries=("2026-11-25",))
    debut, fin = date(2026, 11, 20), date(2026, 12, 5)
    attendus = [
        debut + timedelta(days=delta)
        for delta in range((fin - debut).days)
        if travail.travaille(debut + timedelta(days=delta))
    ]
    assert calendrier.jours_ouvres(debut, fin) == attendus


def test_ferie_sous_day_types_ignore_et_signale() -> None:
    calendrier = lire_calendrier(FIXTURES / "m11-jour-ferie-entree.gan")
    assert calendrier.feries == ()
    assert len(calendrier.ignores) == 1
    assert calendrier.ignores[0].emplacement == "day-types/days"
    assert calendrier.ignores[0].applique is False
    assert calendrier.pret_pour_recalcul is False
    assert any("A05-m11" in texte for texte in calendrier.avertissements)
    assert calendrier.travaille(date(2026, 11, 25)) is True


def test_mois_lu_en_base_un() -> None:
    # m17 : month="10" tombe en octobre, donc le 25 novembre reste ouvré.
    calendrier = lire_calendrier(FIXTURES / "m17-ferie-mois0-entree.gan")
    assert calendrier.feries == (date(2026, 10, 25),)
    assert calendrier.travaille(date(2026, 11, 25)) is True
    assert calendrier.travaille(date(2026, 10, 26)) is True


def test_calendrier_absent_est_signale(tmp_path: Path) -> None:
    fichier = _ecrire(tmp_path, "sans-calendrier.gan", "<tasks/>")
    calendrier = lire_calendrier(fichier)
    assert calendrier.base_absente is True
    assert calendrier.semaine.jours == (True, True, True, True, True, False, False)
    assert calendrier.pret_pour_recalcul is False
    assert calendrier.avertissements


def test_jour_travaille_exceptionnel(tmp_path: Path) -> None:
    interieur = (
        "<calendars>"
        '<date year="2026" month="11" date="28" type="WORKING_DAY"/>'
        "<day-types>"
        '<default-week id="1" name="default" mon="0" tue="0" wed="0" thu="0" fri="0" sat="1" sun="1"/>'
        "</day-types></calendars>"
    )
    calendrier = lire_calendrier(_ecrire(tmp_path, "ajout.gan", interieur))
    assert calendrier.ajoutes == (date(2026, 11, 28),)
    assert calendrier.travaille(date(2026, 11, 28)) is True
    assert calendrier.pret_pour_recalcul is True


def test_semaine_personnalisee(tmp_path: Path) -> None:
    interieur = _semaine({"sat": "0", "wed": "1"})
    calendrier = lire_calendrier(_ecrire(tmp_path, "semaine.gan", interieur))
    assert calendrier.semaine.jours == (True, True, False, True, True, True, False)
    assert calendrier.travaille(date(2026, 11, 25)) is False
    assert calendrier.travaille(date(2026, 11, 28)) is True


def test_semaine_sans_jour_travaille_refusee(tmp_path: Path) -> None:
    interieur = _semaine({attribut: "1" for attribut in ATTRIBUTS_JOURS})
    fichier = _ecrire(tmp_path, "vide.gan", interieur)
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin == "calendars/day-types/default-week"


def test_code_de_jour_inconnu_refuse(tmp_path: Path) -> None:
    interieur = _semaine({"wed": "2"})
    fichier = _ecrire(tmp_path, "code.gan", interieur)
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin.endswith("/wed")


def test_date_impossible_refusee(tmp_path: Path) -> None:
    interieur = (
        "<calendars>"
        '<date year="2026" month="2" date="31" type="HOLIDAY"/>'
        '<day-types><default-week id="1" name="default" mon="0" tue="0" wed="0" thu="0" fri="0" sat="1" sun="1"/></day-types>'
        "</calendars>"
    )
    fichier = _ecrire(tmp_path, "impossible.gan", interieur)
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin == "calendars/date[0]"


def test_mois_hors_bornes_refuse(tmp_path: Path) -> None:
    interieur = (
        "<calendars>"
        '<date year="2026" month="13" date="1" type="HOLIDAY"/>'
        '<day-types><default-week id="1" name="default" mon="0" tue="0" wed="0" thu="0" fri="0" sat="1" sun="1"/></day-types>'
        "</calendars>"
    )
    fichier = _ecrire(tmp_path, "mois.gan", interieur)
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin.endswith("/month")


def test_type_de_jour_inconnu_refuse(tmp_path: Path) -> None:
    interieur = (
        "<calendars>"
        '<date year="2026" month="11" date="25" type="FETE"/>'
        '<day-types><default-week id="1" name="default" mon="0" tue="0" wed="0" thu="0" fri="0" sat="1" sun="1"/></day-types>'
        "</calendars>"
    )
    fichier = _ecrire(tmp_path, "type.gan", interieur)
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin.endswith("/type")


def test_day_types_absent_refuse(tmp_path: Path) -> None:
    fichier = _ecrire(tmp_path, "sans-day-types.gan", "<calendars><date year=\"2026\" month=\"11\" date=\"25\"/></calendars>")
    with pytest.raises(CalendrierInvalide) as capture:
        lire_calendrier(fichier)
    assert capture.value.chemin == "calendars/day-types"


def test_vers_dict_est_serialisable() -> None:
    calendrier = lire_calendrier(FIXTURES / "m16-ferie-mois1-entree.gan")
    charge = json.loads(json.dumps(calendrier.vers_dict()))
    assert charge["semaine"]["jours"][:5] == [True] * 5
    assert charge["jours"][0]["jour"] == "2026-11-25"
    assert charge["jours"][0]["applique"] is True
    assert charge["pret_pour_recalcul"] is True
    assert "feries" in charge["contraintes_de_calcul"]


def test_tout_le_corpus_se_lit() -> None:
    fichiers = sorted(FIXTURES.parent.rglob("*.gan"))
    assert len(fichiers) >= 40
    semaines = set()
    for fichier in fichiers:
        calendrier = lire_calendrier(fichier)
        assert len(calendrier.semaine.jours) == 7
        semaines.add(calendrier.semaine.jours)
    assert (True, True, True, True, True, False, False) in semaines
