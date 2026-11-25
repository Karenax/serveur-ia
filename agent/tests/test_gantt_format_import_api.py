"""Imports d'échange ramenés sur la transaction commune (GAN-G12)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide, Instantane
from backend.app.services.gantt.exchange import csv as csv_exchange
from backend.app.services.gantt.exchange import format_imports, ical, spreadsheet
from backend.app.services.gantt.exchange.msproject import mspdi
from backend.app.services.gantt.simulation import simuler

INSTANTANE = {
    "format": "kiara.contrat-calcul/1", "version_moteur": "1.0.0", "revision": 1,
    "projet": {"cle": "p1", "nom": "Projet"},
    "calendrier": {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                               "vendredi": True, "samedi": False, "dimanche": False},
                   "feries": []},
    "taches": [], "liens": [], "ressources": [], "affectations": [], "absences": [],
}

CSV = "cle;nom;type;debut;duree;avancement\n1;Cadrage;tache;2027-02-15;5;0\n2;Revue;jalon;2027-03-01;0;0\n"


def instantane() -> Instantane:
    return Instantane.depuis_dict(INSTANTANE)


def test_un_csv_devient_des_operations_du_contrat():
    proposition = format_imports.proposer(CSV, "csv")
    assert proposition.format == "csv"
    assert len(proposition.operations) == 2
    assert proposition.operations[0]["type"] == "tache_creer"
    assert proposition.operations[0]["valeurs"]["cle"].startswith("csv-")
    assert proposition.operations[1]["valeurs"]["type"] == "jalon"
    assert len(proposition.empreinte) == 64


def test_les_operations_proposees_sont_acceptees_par_la_simulation():
    proposition = format_imports.proposer(CSV, "csv")
    resultat = simuler(instantane(), [dict(operation) for operation in proposition.operations])
    cles = {operation["valeurs"]["cle"] for operation in proposition.operations}
    projetees = {tache["cle"] for tache in resultat.projection["taches"]}
    assert cles <= projetees
    assert len(resultat.diff.ajoutees) == len(proposition.operations)


def test_une_ligne_sans_nom_ou_avec_duree_illisible_est_refusee_et_dite():
    contenu = "nom;duree\n;3\nSans durée;abc\nCorrecte;4\n"
    proposition = format_imports.proposer(contenu, "csv")
    assert len(proposition.operations) == 1
    assert any("nom absent" in refus for refus in proposition.refus)
    assert any("illisible" in refus for refus in proposition.refus)


def test_un_classeur_xlsx_devient_des_operations_avec_ses_prefixes():
    contenu, _ = spreadsheet.ecrire(
        [{"cle": "1", "nom": "Conception", "type": "tache", "debut": "2027-02-20",
          "duree": 4, "avancement": 20}],
        colonnes=("cle", "nom", "type", "debut", "duree", "avancement"))
    proposition = format_imports.proposer(contenu, "xlsx")
    assert proposition.format == "xlsx"
    assert proposition.operations[0]["valeurs"]["cle"].startswith("xlsx-")
    assert proposition.operations[0]["valeurs"]["debut"] == "2027-02-20"


def test_un_mspdi_devient_des_operations_et_ses_limites_sont_dites():
    ecriture = mspdi.ecrire([
        mspdi.TacheMs("1", "Étude", "2027-02-15", None, 3, False, None, ()),
        mspdi.TacheMs("2", "Jalon", "2027-02-20", None, 0, True, None, ("1",)),
    ], "Projet")
    proposition = format_imports.proposer(ecriture.contenu.encode("utf-8"), "mspdi")
    assert proposition.format == "mspdi"
    assert len(proposition.operations) == 2
    assert proposition.operations[1]["valeurs"]["type"] == "jalon"
    assert any("MSPDI proposée" in ligne for ligne in proposition.rapport)


def test_un_ical_est_propose_en_lecture_seule_avec_son_motif():
    contenu = ("BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:a\nDTSTART;VALUE=DATE:20270501\n"
               "SUMMARY:Férié\nEND:VEVENT\nEND:VCALENDAR\n")
    proposition = format_imports.proposer(contenu, "ical")
    assert proposition.lecture_seule is True
    assert proposition.operations == ()
    assert "calendrier" in (proposition.motif or "")
    assert any("2027-05-01" in ligne for ligne in proposition.avertissements)


def test_un_format_ou_un_contenu_vide_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        format_imports.proposer(CSV, "mpp")
    assert "mpp" in str(refus.value)
    with pytest.raises(ContratInvalide):
        format_imports.proposer(b"", "csv")


def test_trop_de_lignes_est_refuse_en_nommant_la_limite():
    contenu = "nom;duree\n" + "".join(f"T{rang};1\n" for rang in range(1, 260))
    with pytest.raises(ContratInvalide) as refus:
        format_imports.proposer(contenu, "csv")
    assert str(format_imports.MAX_OPERATIONS) in str(refus.value)


def test_la_proposition_se_serialise():
    proposition = format_imports.proposer(CSV, "csv")
    donnees = proposition.vers_dict()
    assert donnees["nombre_operations"] == 2
    assert donnees["format"] == "csv"
    assert isinstance(donnees["operations"][0], dict)


def test_les_routes_d_import_d_echange_sont_declarees():
    from backend.app.routers.project_gantt_format_imports import router

    chemins = {route.path for route in router.routes}
    prefixe = "/api/v1/projects/{project_id}/gantt/imports/format"
    assert f"{prefixe}/preview" in chemins
    assert f"{prefixe}/formats" in chemins


def test_les_formats_annonces_correspondent_aux_lecteurs():
    from backend.app.routers.project_gantt_format_imports import formats_acceptes

    assert set(formats_acceptes()) == set(format_imports.FORMATS)
    assert csv_exchange.FORMATS_DATE
    assert mspdi.EXTENSIONS[".xml"] == "mspdi"
    assert ical.__name__.endswith("ical")
