"""Tests de la projection commune des rapports (GAN-G05)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.reports import projection


def tache(cle, debut, fin, duree=5, avancement=0, cout="1200.00"):
    return {"cle": cle, "nom": f"Tâche {cle}", "type": "tache", "debut": debut,
            "fin_affichee": fin, "duree": duree, "avancement": avancement,
            "responsable": None, "cout": cout}


TACHES = [
    tache("1", "2027-02-15", "2027-02-19"),
    tache("2", "2027-02-22", "2027-02-26", duree=3, avancement=50),
    tache("3", "2027-03-01", "2027-03-05", duree=2),
]


def test_une_selection_par_periode_retient_les_bonnes_lignes():
    rapport = projection.projeter(4, TACHES, projection.Selection(debut="2027-02-22", fin="2027-02-28"))
    assert [ligne.valeurs["cle"] for ligne in rapport.lignes] == ["2"]
    assert rapport.sans_donnees is False


def test_une_selection_par_tache_est_respectee_et_les_absentes_signalees():
    rapport = projection.projeter(4, TACHES, projection.Selection(taches=("1", "99")))
    assert [ligne.valeurs["cle"] for ligne in rapport.lignes] == ["1"]
    assert any("99" in message for message in rapport.avertissements)


def test_une_periode_sans_ligne_produit_un_rapport_vide_explicite():
    rapport = projection.projeter(4, TACHES, projection.Selection(debut="2028-01-01"))
    assert rapport.lignes == ()
    assert rapport.sans_donnees is True


def test_les_colonnes_de_cout_sont_masquees_sans_droit():
    selection = projection.Selection(colonnes=("cle", "nom", "cout"))
    sans = projection.projeter(4, TACHES, selection, can_view_costs=False)
    assert sans.colonnes == ("cle", "nom")
    assert sans.colonnes_masquees == ("cout",)
    assert any("coût masquées" in message for message in sans.avertissements)
    avec = projection.projeter(4, TACHES, selection, can_view_costs=True)
    assert "cout" in avec.colonnes
    assert avec.lignes[0].valeurs["cout"] == "1200.00"


def test_une_colonne_inconnue_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        projection.projeter(4, TACHES, projection.Selection(colonnes=("cle", "budget")))
    assert "budget" in str(refus.value)


def test_une_colonne_reservee_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        projection.projeter(4, TACHES, projection.Selection(colonnes=("cle", "notes_privees")))
    assert "réservées" in str(refus.value)


def test_une_periode_inversee_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        projection.selection({"debut": "2027-03-01", "fin": "2027-02-01"})
    assert "inversée" in str(refus.value)


def test_un_rendu_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        projection.selection({"rendu": "camembert"})
    assert "camembert" in str(refus.value)


def test_un_champ_de_selection_inconnu_est_refuse():
    with pytest.raises(ContratInvalide):
        projection.selection({"periodes": ["2027"]})


def test_deux_rendus_de_la_meme_revision_sont_identiques():
    selection = projection.Selection(colonnes=("cle", "nom", "duree"))
    tableau = projection.projeter(7, TACHES, selection)
    diagramme = projection.projeter(
        7, TACHES, projection.Selection(colonnes=("cle", "nom", "duree"), rendu="gantt"))
    assert tableau.rendu == "tableau"
    assert diagramme.rendu == "gantt"
    assert projection.identiques(tableau, diagramme)
    autre = projection.projeter(8, TACHES, selection)
    assert not projection.identiques(tableau, autre)


def test_les_totaux_ne_comptent_pas_deux_fois():
    rapport = projection.projeter(4, TACHES, projection.Selection(colonnes=("cle", "duree", "avancement")))
    assert rapport.totaux["lignes"] == 3
    assert rapport.totaux["duree"] == 10
    assert rapport.totaux["avancement_moyen"] == round(50 / 3, 2)


def test_le_rapport_est_serialisable():
    rapport = projection.projeter(4, TACHES, projection.Selection())
    donnees = rapport.vers_dict()
    assert donnees["revision"] == 4
    assert len(donnees["empreinte"]) == 64
    assert donnees["sans_donnees"] is False


def test_la_legende_est_transmise():
    rapport = projection.projeter(4, TACHES, projection.Selection(legende=False, titre="Comité"))
    assert rapport.titre == "Comité"
    assert rapport.vers_dict()["titre"] == "Comité"
