"""Tests du rapport HTML autonome (GAN-G07)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.reports import html, projection

TACHES = [
    {"cle": "1", "nom": "Cadrage", "type": "tache", "debut": "2027-02-15", "duree": 5,
     "avancement": 100, "fin_affichee": "2027-02-19"},
    {"cle": "2", "nom": "Conception", "type": "tache", "debut": "2027-02-22", "duree": 8,
     "avancement": 40, "fin_affichee": "2027-03-03"},
    {"cle": "3", "nom": "Revue", "type": "jalon", "debut": "2027-03-04", "duree": 0,
     "avancement": 0, "fin_affichee": "2027-03-04"},
]

COLONNES = ("cle", "nom", "type", "debut", "duree", "avancement")


def rapport(taches=None, colonnes=COLONNES, **selection):
    choix = projection.Selection(colonnes=colonnes, **selection)
    return projection.projeter(9, TACHES if taches is None else taches, choix)


def ressources():
    return ({"cle": "r1", "nom": "Ada", "role": "Concepteur", "courriel": "ada@exemple.fr"},)


CALENDRIER = {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                          "vendredi": True, "samedi": False, "dimanche": False},
              "feries": ["2027-05-01"]}


def test_le_document_est_un_html_francais_autonome():
    document = html.generer(rapport(), html.OptionsRapport(), ressources=ressources(),
                            calendrier=CALENDRIER)
    assert document.contenu.startswith("<!DOCTYPE html>")
    assert 'lang="fr"' in document.contenu
    assert '<meta charset="utf-8">' in document.contenu
    assert html.verifier_autonomie(document.contenu) == []


def test_le_titre_la_revision_et_la_periode_figurent_en_tete():
    document = html.generer(rapport(debut="2027-02-01"), html.OptionsRapport())
    assert "Planning" in document.contenu
    assert "révision 9" in document.contenu
    assert "Du 2027-02-01" in document.contenu
    assert document.revision == 9
    assert len(document.empreinte) == 64


def test_un_nom_de_tache_ne_devient_jamais_du_balisage():
    piege = [{"cle": "1", "nom": '<script>alert("x")</script>', "type": "tache",
              "debut": "2027-02-15", "duree": 3, "avancement": 0,
              "fin_affichee": "2027-02-17"}]
    document = html.generer(rapport(piege), html.OptionsRapport())
    assert "<script>alert" not in document.contenu
    assert "&lt;script&gt;" in document.contenu
    assert html.verifier_autonomie(document.contenu) == []


def test_les_sections_choisies_seulement_sont_ecrites():
    document = html.generer(rapport(), html.OptionsRapport(sections=("synthese",)))
    assert 'id="synthese"' in document.contenu
    assert 'id="taches"' not in document.contenu
    assert 'id="diagramme"' not in document.contenu
    assert document.sections == ("synthese",)


def test_deux_generations_donnent_les_memes_octets():
    premier = html.generer(rapport(), html.OptionsRapport(), ressources=ressources(),
                           calendrier=CALENDRIER)
    second = html.generer(rapport(), html.OptionsRapport(), ressources=ressources(),
                          calendrier=CALENDRIER)
    assert premier.contenu == second.contenu
    assert premier.sha256 == second.sha256
    assert premier.octets == len(premier.contenu.encode("utf-8"))


def test_le_diagramme_est_un_svg_en_ligne_avec_echelle():
    document = html.generer(rapport(), html.OptionsRapport())
    assert "<svg" in document.contenu
    assert "px par jour" in document.contenu
    assert "2027" in document.contenu


def test_les_ressources_et_leurs_roles_sont_tabulés():
    document = html.generer(rapport(), html.OptionsRapport(sections=("ressources",)),
                            ressources=ressources())
    assert "Ada" in document.contenu
    assert "Concepteur" in document.contenu
    assert "<caption>" in document.contenu


def test_un_rapport_sans_ressource_le_dit():
    document = html.generer(rapport(), html.OptionsRapport(sections=("ressources",)))
    assert "Aucune ressource fournie" in document.contenu


def test_un_calendrier_absent_nest_pas_affirme():
    document = html.generer(rapport(), html.OptionsRapport(sections=("calendrier",)))
    assert "Aucun calendrier fourni" in document.contenu


def test_le_calendrier_nomme_les_jours_travailles_et_les_feries():
    document = html.generer(rapport(), html.OptionsRapport(sections=("calendrier",)),
                            calendrier=CALENDRIER)
    assert "Lundi, Mardi" in document.contenu
    assert "Samedi" not in document.contenu
    assert "2027-05-01" in document.contenu


def test_un_rapport_vide_reste_lisible_et_le_dit():
    document = html.generer(rapport(taches=[]), html.OptionsRapport())
    assert "Aucune tâche" in document.contenu
    assert any("sans ligne" in message for message in document.avertissements)


def test_une_section_ou_un_theme_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        html.options({"sections": ("annexe",)})
    assert "annexe" in str(refus.value)
    with pytest.raises(ContratInvalide):
        html.options({"theme": "fluo"})
    with pytest.raises(ContratInvalide):
        html.options({"sections": ()})
    with pytest.raises(ContratInvalide):
        html.options({"format": "docx"})


def test_le_theme_sombre_change_la_palette():
    clair = html.generer(rapport(), html.OptionsRapport(theme="clair"))
    sombre = html.generer(rapport(), html.OptionsRapport(theme="sombre"))
    assert "--fond: #ffffff;" in clair.contenu
    assert "--fond: #15181d;" in sombre.contenu
    assert clair.sha256 != sombre.sha256


def test_le_dictionnaire_rendu_ne_porte_pas_tout_le_document():
    document = html.generer(rapport(), html.OptionsRapport())
    donnees = document.vers_dict()
    assert donnees["revision"] == 9
    assert donnees["octets"] == document.octets
    assert len(donnees["sha256"]) == 64
    assert "contenu" not in donnees
