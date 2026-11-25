"""Tests de l'échange CSV (GAN-G01)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange import csv as csv_gantt


def test_aller_retour_simple_en_point_virgule():
    lignes = [{"cle": "1", "nom": "Cadrage", "debut": "2027-02-15", "duree": "5"}]
    texte, rapport = csv_gantt.ecrire(lignes)
    assert texte.splitlines()[0].startswith("cle;nom;type;debut")
    lecture = csv_gantt.lire(texte)
    assert lecture.lignes[0]["nom"] == "Cadrage"
    assert lecture.lignes[0]["debut"] == "2027-02-15"
    assert rapport == ()


def test_le_delimiteur_est_deduit_de_l_entete():
    lecture = csv_gantt.lire("cle,nom\n1,Cadrage\n")
    assert lecture.profil.delimiteur == ","
    assert lecture.lignes[0]["nom"] == "Cadrage"


def test_une_note_multiligne_reste_une_seule_valeur():
    contenu = 'cle;nom;notes\n1;Cadrage;"ligne 1\nligne 2"\n'
    lecture = csv_gantt.lire(contenu)
    assert lecture.lignes[0]["notes"] == "ligne 1\nligne 2"
    assert any("note multiligne" in message for message in lecture.rapport)


def test_un_bom_est_ignore():
    contenu = "cle;nom\n1;Cadrage\n".encode("utf-8-sig")
    lecture = csv_gantt.lire(contenu, csv_gantt.ProfilCsv(encodage="utf-8-sig"))
    assert lecture.lignes[0]["nom"] == "Cadrage"
    assert "BOM ignoré" in lecture.rapport


def test_une_date_francaise_est_convertie():
    lecture = csv_gantt.lire(
        "cle;debut\n1;15/02/2027\n", csv_gantt.ProfilCsv(format_date="fr"))
    assert lecture.lignes[0]["debut"] == "2027-02-15"


def test_une_date_invalide_est_refusee_avec_sa_ligne():
    lecture = csv_gantt.lire("cle;debut\n1;hier\n")
    assert lecture.lignes == ()
    assert "ligne 2" in lecture.refus[0]


def test_une_ligne_incoherente_est_refusee_sans_etre_inseree():
    lecture = csv_gantt.lire("cle;nom\n1;Cadrage;trop\n2;Revue\n")
    assert [ligne["cle"] for ligne in lecture.lignes] == ["2"]
    assert lecture.refus[0].startswith("ligne 2 : 3 valeurs pour 2 colonnes")


def test_une_valeur_de_formule_est_neutralisee_a_l_export():
    texte, rapport = csv_gantt.ecrire([{"cle": "1", "nom": "=1+1"}])
    assert "'=1+1" in texte
    assert "nom : valeur neutralisée" in rapport


def test_une_valeur_ambigue_garde_son_contenu():
    texte, _ = csv_gantt.ecrire([{"cle": "1", "nom": "Lot - phase 2"}])
    assert "Lot - phase 2" in texte


def test_un_profil_porte_ses_colonnes():
    profil = csv_gantt.ProfilCsv(colonnes=("cle", "nom"))
    texte, _ = csv_gantt.ecrire([{"cle": "1", "nom": "Cadrage", "debut": "2027-02-15"}], profil)
    assert texte.splitlines()[0] == "cle;nom"
    assert "2027" not in texte


def test_un_encodage_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        csv_gantt.lire(b"cle;nom\n", csv_gantt.ProfilCsv(encodage="cp1252"))
    assert "encodage" in str(refus.value)


def test_un_delimiteur_non_pris_en_charge_est_refuse():
    with pytest.raises(ContratInvalide):
        csv_gantt.lire("cle;nom\n1;A\n", csv_gantt.ProfilCsv(delimiteur="|"))


def test_un_contenu_vide_est_refuse():
    with pytest.raises(ContratInvalide):
        csv_gantt.lire("   ")


def test_un_entete_incomplet_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        csv_gantt.lire("cle;;nom\n1;x;A\n")
    assert "en-tête incomplet" in str(refus.value)


def test_un_encodage_latin_1_reste_lisible():
    contenu = "cle;nom\n1;Café\n".encode("iso-8859-1")
    lecture = csv_gantt.lire(contenu, csv_gantt.ProfilCsv(encodage="iso-8859-1"))
    assert lecture.lignes[0]["nom"] == "Café"
