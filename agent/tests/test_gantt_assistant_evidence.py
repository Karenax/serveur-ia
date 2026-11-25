"""Preuves d'une suggestion : sources autorisées, dates explicites ou déduites (GAN-H06)."""
import pytest

from backend.app.services.gantt.assistant_evidence import (
    delimitée,
    rattacher,
    resume,
)
from backend.app.services.gantt.domain import ContratInvalide

MAIL = {"cle": "m1", "genre": "mail", "titre": "Réunion du 12", "date": "2027-03-08",
        "extrait": "Nous visons une livraison le 2027-03-08 au plus tard.",
        "lien": "mailto:m1@exemple"}
CR = {"cle": "cr1", "genre": "compte_rendu", "titre": "Comité", "date": "2027-03-15",
      "extrait": "Le comité retient le 2027-03-15 pour la recette.", "lien": "doc:cr1"}


def test_une_preuve_autorisee_est_citee_avec_sa_provenance():
    dossier = rattacher(tache="1", sources=[MAIL])
    assert len(dossier.preuves) == 1
    preuve = dossier.preuves[0]
    assert preuve.nature == "explicite"
    assert preuve.confirmation == "confirmee"
    assert preuve.date_citee == "2027-03-08"
    assert preuve.provenance == "mail:m1"


def test_une_source_non_autorisee_n_est_pas_citee():
    dossier = rattacher(tache="1", sources=[{**MAIL, "autorisee": False}])
    assert dossier.preuves == ()
    assert dossier.ignorees == ("m1",)


def test_une_date_absente_de_l_extrait_reste_a_confirmer():
    sans_date = {"cle": "m2", "genre": "mail", "titre": "Échange", "date": "2027-04-01",
                 "extrait": "On en reparle la semaine prochaine."}
    dossier = rattacher(tache="1", sources=[sans_date], date_proposee="2027-04-05")
    preuve = dossier.preuves[0]
    assert preuve.nature == "inferree"
    assert preuve.confirmation == "a_confirmer"
    assert preuve.date_citee == "2027-04-05"


def test_deux_dates_explicites_differentes_produisent_une_contradiction():
    dossier = rattacher(tache="1", sources=[MAIL, CR])
    assert len(dossier.preuves) == 2
    assert dossier.contradictions
    assert any("cr1" in message for message in dossier.contradictions)


def test_le_resume_distingue_confirmees_et_a_confirmer():
    sans_date = {"cle": "n1", "genre": "note", "titre": "Note", "date": None,
                 "extrait": "Livraison envisagée en mars."}
    dossier = rattacher(tache="1", sources=[MAIL, CR, sans_date],
                        date_proposee="2027-03-20")
    contenu = resume(dossier)
    assert contenu["preuves"] == 3
    assert contenu["confirmees"] == 2
    assert contenu["a_confirmer"] == 1
    assert contenu["contradictions"] >= 1
    assert contenu["date_la_plus_citee"] in ("2027-03-08", "2027-03-15")


def test_une_source_vide_est_ignoree():
    dossier = rattacher(tache="1", sources=[{**MAIL, "extrait": "   "}])
    assert dossier.preuves == ()
    assert dossier.ignorees == ("m1",)


def test_un_genre_inconnu_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        rattacher(tache="1", sources=[{**MAIL, "genre": "tweet"}])
    assert "tweet" in str(refus.value)


def test_une_tache_vide_est_refusee():
    with pytest.raises(ContratInvalide):
        rattacher(tache="", sources=[MAIL])


def test_une_citation_est_delimitée_et_ne_devient_pas_du_balisage():
    texte = delimitée("<b>livraison</b> le 2027-03-08")
    assert texte.startswith("« ") and texte.endswith(" »")
    assert "<b>" not in texte
    assert "‹b›" in texte


def test_le_dossier_se_serialise():
    donnees = rattacher(tache="1", sources=[MAIL]).vers_dict()
    assert donnees["tache"] == "1"
    assert donnees["preuves"][0]["source"]["cle"] == "m1"
    assert isinstance(donnees["contradictions"], list)
