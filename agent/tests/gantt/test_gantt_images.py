"""Tests de l'export d'images (GAN-G06)."""
import io
import zipfile

import pytest
from PIL import Image

from backend.app.services.gantt.domain import (Affectation, Calendrier, ContratInvalide,
                                               Instantane, Projet, Ressource, Tache)
from backend.app.services.gantt.reports import images, projection
from backend.app.services.gantt.resource_load import charges
from backend.app.services.gantt.scheduler import calculer


def charge():
    instantane = Instantane(
        projet=Projet("p", "Projet"),
        taches=(Tache("1", "Conception", duree=3, debut="2026-11-24"),
                Tache("2", "Revue", duree=2, debut="2026-11-24")),
        ressources=(Ressource("r1", "Ada", role="Concepteur"),),
        affectations=(Affectation("1", "r1"), Affectation("2", "r1")),
        calendrier=Calendrier())
    return charges(calculer(instantane))


def tache(cle, debut, duree=5, avancement=0, type_="tache", nom=None):
    return {"cle": cle, "nom": nom or f"Tâche {cle}", "type": type_, "debut": debut,
            "duree": duree, "avancement": avancement, "fin_affichee": debut}


TACHES = [
    tache("1", "2027-02-15"),
    tache("2", "2027-02-22", duree=3, avancement=50),
    tache("3", "2027-03-01", duree=0, type_="jalon"),
]


def rapport(taches=None, **selection):
    choix = projection.Selection(colonnes=("cle", "nom", "type", "debut", "duree", "avancement"))
    if selection:
        choix = projection.Selection(**{**choix.vers_dict(), **selection})
    return projection.projeter(11, TACHES if taches is None else taches, choix)


def ouvrir(contenu: bytes) -> Image.Image:
    return Image.open(io.BytesIO(contenu))


def test_une_image_png_est_lisible_a_la_largeur_demandee():
    resultat = images.generer(rapport(), images.ProfilImage(largeur=1200))
    assert len(resultat.feuilles) == 1
    assert resultat.feuilles[0].largeur == 1200
    image = ouvrir(resultat.feuilles[0].contenu)
    assert image.format == "PNG"
    assert image.size == (1200, resultat.feuilles[0].hauteur)
    assert resultat.sans_donnees is False


def test_une_image_jpeg_sort_avec_son_extension_et_sur_fond_opaque():
    resultat = images.generer(rapport(), images.ProfilImage(format="jpg", fond="papier"))
    assert resultat.profil.format == "jpeg"
    image = ouvrir(resultat.feuilles[0].contenu)
    assert image.format == "JPEG"
    assert image.mode == "RGB"
    assert any("JPEG" in message for message in resultat.avertissements)


def test_deux_rendus_de_la_meme_revision_sont_identiques():
    premier = images.generer(rapport(), images.ProfilImage())
    second = images.generer(rapport(), images.ProfilImage())
    assert premier.feuilles[0].contenu == second.feuilles[0].contenu
    assert projection.identiques(rapport(), rapport())


def test_un_grand_planning_est_decoupe_en_pages_numerotees():
    taches = [tache(str(rang), "2027-02-15", duree=2) for rang in range(1, 61)]
    resultat = images.generer(rapport(taches), images.ProfilImage(hauteur_max=600))
    assert len(resultat.feuilles) > 1
    assert [feuille.numero for feuille in resultat.feuilles] == list(
        range(1, len(resultat.feuilles) + 1))
    assert resultat.feuilles[0].total == len(resultat.feuilles)
    assert "1" in resultat.feuilles[0].taches
    assert "60" in resultat.feuilles[-1].taches


def test_trop_de_pages_est_refuse_en_nommant_le_remède():
    taches = [tache(str(rang), "2027-02-15", duree=2) for rang in range(1, 121)]
    with pytest.raises(ContratInvalide) as refus:
        images.generer(rapport(taches), images.ProfilImage(hauteur_max=360, pages_max=1))
    assert "pages nécessaires" in str(refus.value)
    assert "réduisez la plage" in str(refus.value)


def test_une_echelle_trop_large_est_reduite_et_dite():
    taches = [tache("1", "2027-01-04", duree=200)]
    resultat = images.generer(rapport(taches), images.ProfilImage(largeur=800, echelle=8))
    assert resultat.echelle_retenue < 8
    assert any("échelle réduite" in message for message in resultat.avertissements)
    assert ouvrir(resultat.feuilles[0].contenu).width == 800


def test_un_rapport_sans_ligne_dit_quil_ny_a_rien_a_voir():
    resultat = images.generer(rapport(taches=[]), images.ProfilImage())
    assert resultat.sans_donnees is True
    assert any("sans ligne" in message for message in resultat.avertissements)
    assert len(resultat.feuilles[0].contenu) > 0


def test_les_colonnes_necessaires_sont_exigees():
    choix = projection.Selection(colonnes=("cle", "nom"))
    sans_dates = projection.projeter(11, TACHES, choix)
    with pytest.raises(ContratInvalide) as refus:
        images.generer(sans_dates, images.ProfilImage())
    assert "debut" in str(refus.value)


def test_le_rendu_pert_est_refuse_en_le_disant():
    with pytest.raises(ContratInvalide) as refus:
        images.profil({"rendu": "pert"})
    assert "PERT" in str(refus.value)


def test_un_profil_hors_limites_est_refuse():
    with pytest.raises(ContratInvalide):
        images.profil({"largeur": 20000})
    with pytest.raises(ContratInvalide):
        images.profil({"echelle": 0.1})
    with pytest.raises(ContratInvalide):
        images.profil({"fond": "fluo"})
    with pytest.raises(ContratInvalide):
        images.profil({"format": "bmp"})
    with pytest.raises(ContratInvalide):
        images.profil({"zoom": 2})


def test_la_charge_est_dessinee_avec_les_donnees_du_moteur():
    with pytest.raises(ContratInvalide) as refus:
        images.generer(rapport(), images.ProfilImage(rendu="charge"))
    assert "charge" in str(refus.value)
    resultat = images.generer(rapport(), images.ProfilImage(rendu="charge"), charges=charge())
    image = ouvrir(resultat.feuilles[0].contenu)
    assert image.width == 1494
    assert image.height > images.ENTETE
    assert resultat.sans_donnees is False


def test_larchive_dimpression_contient_les_pages_et_le_manifeste():
    resultat = images.generer(rapport(), images.ProfilImage())
    contenu = images.archive_impression(resultat)
    with zipfile.ZipFile(io.BytesIO(contenu)) as archive:
        noms = archive.namelist()
        assert noms[0].startswith("planning-page-1")
        manifeste = archive.read("impression.txt").decode("utf-8")
    assert "revision : 11" in manifeste
    assert "pages : 1" in manifeste
    assert images.archive_impression(resultat) == contenu


def test_limage_porte_sa_tracabilite_dans_le_dict():
    resultat = images.generer(rapport(), images.ProfilImage())
    donnees = resultat.vers_dict()
    assert donnees["revision"] == 11
    assert len(donnees["empreinte"]) == 64
    assert donnees["feuilles"][0]["numero"] == 1
    assert donnees["feuilles"][0]["octets"] > 100
    assert "contenu" not in donnees["feuilles"][0]
