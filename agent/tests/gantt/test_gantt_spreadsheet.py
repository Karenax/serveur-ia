"""Tests de l'échange tableur Excel (GAN-G02)."""
import io

import pytest
from openpyxl import Workbook, load_workbook

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange import spreadsheet


def classeur_en_bytes(entetes, lignes, feuille="Planning"):
    classeur = Workbook()
    onglet = classeur.active
    onglet.title = feuille
    onglet.append(list(entetes))
    for ligne in lignes:
        onglet.append(list(ligne))
    tampon = io.BytesIO()
    classeur.save(tampon)
    classeur.close()
    return tampon.getvalue()


def test_aller_retour_avec_accents_et_dates():
    contenu, rapport = spreadsheet.ecrire(
        [{"cle": "1", "nom": "Réunion café", "debut": "2027-02-15", "duree": "5"}])
    lecture = spreadsheet.lire(contenu)
    assert lecture.lignes[0]["nom"] == "Réunion café"
    assert lecture.lignes[0]["debut"] == "2027-02-15"
    assert rapport == ()


def test_les_valeurs_sont_typees():
    contenu = classeur_en_bytes(
        ["cle", "duree", "jalon", "debut"],
        [["1", 5, True, spreadsheet.date(2027, 2, 15)]],
    )
    lecture = spreadsheet.lire(contenu)
    ligne = lecture.lignes[0]
    assert ligne["duree"] == 5.0
    assert ligne["jalon"] is True
    assert ligne["debut"] == "2027-02-15"


def test_les_feuilles_sont_nommees_et_choisies():
    premier = classeur_en_bytes(["cle"], [["1"]], feuille="Tâches")
    assert spreadsheet.feuilles(premier) == ("Tâches",)
    assert spreadsheet.lire(premier, feuille="Tâches").lignes[0]["cle"] == "1"
    with pytest.raises(ContratInvalide) as refus:
        spreadsheet.lire(premier, feuille="Absente")
    assert "absente" in str(refus.value)


def test_un_csv_renomme_en_xlsx_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        spreadsheet.lire(b"cle;nom\n1;Cadrage\n")
    assert "CSV renommé" in str(refus.value)


def test_une_archive_sans_classeur_est_refusee():
    tampon = io.BytesIO()
    import zipfile

    with zipfile.ZipFile(tampon, "w") as archive:
        archive.writestr("lisez-moi.txt", "rien")
    with pytest.raises(ContratInvalide) as refus:
        spreadsheet.lire(tampon.getvalue())
    assert "workbook.xml" in str(refus.value)


def test_une_formule_non_evaluee_est_signalee():
    classeur = Workbook()
    onglet = classeur.active
    onglet.append(["cle", "total"])
    onglet.append(["1", "=1+1"])
    tampon = io.BytesIO()
    classeur.save(tampon)
    classeur.close()
    lecture = spreadsheet.lire(tampon.getvalue())
    assert "formule non évaluée" in lecture.refus[0]


def test_une_valeur_de_formule_est_neutralisee_a_l_ecriture():
    contenu, rapport = spreadsheet.ecrire([{"cle": "1", "nom": "=1+1"}])
    assert "nom : valeur neutralisée" in rapport
    lecture = spreadsheet.lire(contenu)
    assert lecture.lignes[0]["nom"] == "'=1+1"


def test_une_date_avec_heure_est_ramenee_a_la_date():
    classeur = Workbook()
    onglet = classeur.active
    onglet.append(["cle", "debut"])
    onglet.append(["1", spreadsheet.datetime(2027, 2, 15, 9, 30)])
    tampon = io.BytesIO()
    classeur.save(tampon)
    classeur.close()
    lecture = spreadsheet.lire(tampon.getvalue())
    assert lecture.lignes[0]["debut"] == "2027-02-15"
    assert any("date et heure" in message for message in lecture.rapport)


def test_un_en_tete_incomplet_est_refuse():
    contenu = classeur_en_bytes(["cle", ""], [["1", "x"]])
    with pytest.raises(ContratInvalide) as refus:
        spreadsheet.lire(contenu)
    assert "en-tête incomplet" in str(refus.value)


def test_trop_de_lignes_est_refuse_a_l_ecriture():
    with pytest.raises(ContratInvalide):
        spreadsheet.ecrire([{"cle": str(rang)} for rang in range(spreadsheet.LIGNES_MAX + 1)])


def test_un_contenu_vide_est_refuse():
    with pytest.raises(ContratInvalide):
        spreadsheet.lire(b"")
    with pytest.raises(ContratInvalide):
        spreadsheet.ecrire([], feuille="  ")


def test_un_classeur_ecrit_se_relit():
    contenu, _ = spreadsheet.ecrire([{"cle": "1", "nom": "Cadrage"}], colonnes=("cle", "nom"))
    classeur = load_workbook(io.BytesIO(contenu))
    onglet = classeur.active
    assert onglet.max_column == 2
    assert onglet.cell(row=1, column=1).value == "cle"
    classeur.close()
