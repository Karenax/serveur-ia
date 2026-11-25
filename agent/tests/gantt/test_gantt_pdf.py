"""Tests des rapports PDF (GAN-G08)."""
import io

import pytest
from pypdf import PdfReader

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.reports import pdf, projection

COLONNES = ("cle", "nom", "type", "debut", "duree", "avancement", "responsable")

TACHES = [
    {"cle": "1", "nom": "Cadrage", "type": "tache", "debut": "2027-02-15", "duree": 5,
     "avancement": 100, "fin_affichee": "2027-02-19", "responsable": "Ada"},
    {"cle": "2", "nom": "Conception", "type": "groupe", "debut": "2027-02-22", "duree": 8,
     "avancement": 40, "fin_affichee": "2027-03-03", "responsable": "Ada"},
    {"cle": "3", "nom": "Revue", "type": "jalon", "debut": "2027-03-04", "duree": 0,
     "avancement": 0, "fin_affichee": "2027-03-04", "responsable": None},
]

RESSOURCES = ({"cle": "r1", "nom": "Ada", "role": "Architecte", "courriel": "ada@exemple.fr"},)
CALENDRIER = {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                          "vendredi": True, "samedi": False, "dimanche": False},
              "feries": ["2027-05-01"]}


def rapport(taches=None, **selection):
    return projection.projeter(9, TACHES if taches is None else taches,
                               projection.Selection(colonnes=COLONNES, **selection))


def test_un_pdf_est_produit_avec_son_entete_pdf():
    document = pdf.generer(rapport(), pdf.OptionsPdf())
    assert document.contenu.startswith(b"%PDF-1.4") or document.contenu[:5] == b"%PDF-"
    assert document.contenu.rstrip().endswith(b"%%EOF")
    assert document.pages >= 1
    assert document.octets == len(document.contenu)
    assert len(document.sha256) == 64


def test_deux_generations_donnent_les_memes_octets():
    premier = pdf.generer(rapport(), pdf.OptionsPdf(), ressources=RESSOURCES,
                          calendrier=CALENDRIER)
    second = pdf.generer(rapport(), pdf.OptionsPdf(), ressources=RESSOURCES,
                         calendrier=CALENDRIER)
    assert premier.contenu == second.contenu
    assert premier.sha256 == second.sha256
    assert b"D:20000101000000" in premier.contenu


def test_le_texte_reste_extractible_avec_les_noms_de_tache():
    document = pdf.generer(rapport(), pdf.OptionsPdf(), ressources=RESSOURCES,
                           calendrier=CALENDRIER)
    lecteur = PdfReader(io.BytesIO(document.contenu))
    morceaux = [page.extract_text() or "" for page in lecteur.pages]
    texte = "\n".join(morceaux)
    assert "Cadrage" in texte
    assert "Revue" in texte
    assert "Synthèse" in texte
    assert "Tâches" in texte
    assert "Ada" in texte
    assert "2027-05-01" in texte
    assert len(lecteur.pages) == document.pages


def test_le_paysage_change_la_taille_de_page():
    portrait = pdf.generer(rapport(), pdf.OptionsPdf(format="a4"))
    paysage = pdf.generer(rapport(), pdf.OptionsPdf(format="a4", orientation="paysage"))
    assert b"/MediaBox [ 0 0 595" in portrait.contenu
    assert b"/MediaBox [ 0 0 841" in paysage.contenu


def test_un_grand_planning_est_pagine():
    taches = [{"cle": str(rang), "nom": f"Tâche {rang}", "type": "tache",
               "debut": "2027-02-15", "duree": 3, "avancement": 0,
               "fin_affichee": "2027-02-17", "responsable": None}
              for rang in range(1, 121)]
    document = pdf.generer(rapport(taches), pdf.OptionsPdf())
    assert document.pages > 1
    assert b"/Type /Page" in document.contenu


def test_la_pagination_peut_etre_desactivee_et_est_alors_dite():
    document = pdf.generer(rapport(), pdf.OptionsPdf(pagination=False))
    assert any("pagination désactivée" in message for message in document.avertissements)


def test_les_sections_choisies_seulement_sont_ecrites():
    sans_diagramme = pdf.generer(rapport(), pdf.OptionsPdf(sections=("synthese",)))
    complet = pdf.generer(rapport(), pdf.OptionsPdf())
    assert sans_diagramme.octets < complet.octets
    assert sans_diagramme.sections == ("synthese",)


def test_une_section_ou_un_format_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        pdf.options({"sections": ("annexe",)})
    assert "annexe" in str(refus.value)
    with pytest.raises(ContratInvalide):
        pdf.options({"sections": ()})
    with pytest.raises(ContratInvalide):
        pdf.options({"format": "a5"})
    with pytest.raises(ContratInvalide):
        pdf.options({"orientation": "diagonale"})
    with pytest.raises(ContratInvalide):
        pdf.options({"echelle": 33})
    with pytest.raises(ContratInvalide):
        pdf.options({"police": "Comic"})
    with pytest.raises(ContratInvalide):
        pdf.options({"marge": 400})


def test_un_rapport_sans_ligne_reste_un_pdf_lisible():
    document = pdf.generer(rapport(taches=[]), pdf.OptionsPdf())
    assert document.contenu.startswith(b"%PDF-")
    assert any("sans ligne" in message for message in document.avertissements)


def test_les_ressources_et_le_calendrier_sont_nommes():
    avec = pdf.generer(rapport(), pdf.OptionsPdf(sections=("ressources", "calendrier")),
                       ressources=RESSOURCES, calendrier=CALENDRIER)
    sans = pdf.generer(rapport(), pdf.OptionsPdf(sections=("ressources", "calendrier")))
    assert avec.octets > sans.octets
    assert avec.avertissements == rapport().avertissements


def test_le_dictionnaire_rendu_ne_porte_pas_les_octets():
    document = pdf.generer(rapport(), pdf.OptionsPdf())
    donnees = document.vers_dict()
    assert donnees["revision"] == 9
    assert donnees["format"] == "a4"
    assert donnees["pages"] == document.pages
    assert "contenu" not in donnees
