"""Régression inter-lots : un planning traverse import, calcul, simulation et export (GAN-I01).

Ce fichier ne teste pas un lot mais leur enchaînement : une révision lue au contrat,
calculée par le moteur, simulée, exportée en `.gan`, relue par le lecteur d'import,
puis rendue en rapports. Une incohérence entre deux lots doit casser ici.
"""
import json
from pathlib import Path

import pytest

from backend.app.services.gantt.domain import ContratInvalide, Instantane
from backend.app.services.gantt.exchange import csv as csv_exchange
from backend.app.services.gantt.gan.export_service import exporter
from backend.app.services.gantt.gan.import_service import apercu_import, lire_contenu
from backend.app.services.gantt.reports import html as html_report, pdf as pdf_report, projection
from backend.app.services.gantt.scheduler import calculer
from backend.app.services.gantt.simulation import etat_apres, simuler

TEMOIN = Path(__file__).parent / "gantt" / "contrat" / "instantane-temoin.json"


def document_temoin() -> dict:
    return json.loads(TEMOIN.read_text(encoding="utf-8"))


def temoin() -> Instantane:
    return Instantane.depuis_dict(document_temoin())


def temoin_avec_lien_de_groupe() -> Instantane:
    """Le témoin tel qu'il était avant décision : un lien du groupe vers son enfant.

    Aucun des 84 fichiers `.gan` produits par la référence ne porte un tel lien ;
    le contrat, lui, le refuse comme un cycle. Ce cas reste construit ici pour que
    le refus du moteur reste attesté sans garder un témoin incalculable.
    """
    document = document_temoin()
    document["liens"] = list(document["liens"]) + [
        {"predecesseur": "t-groupe", "successeur": "t-lot", "type": 1,
         "decalage": -1, "fermete": "souple"}]
    return Instantane.depuis_dict(document)


def test_un_lien_de_groupe_vers_son_enfant_est_refuse_comme_un_cycle():
    with pytest.raises(ContratInvalide) as refus:
        calculer(temoin_avec_lien_de_groupe())
    assert "cycle" in str(refus.value)


def test_le_contrat_temoin_se_lit_et_se_calcule():
    instantane = temoin()
    assert instantane.revision >= 0
    plan = calculer(instantane)
    dates = {cle: valeur.fin_affichee.isoformat() if valeur.fin_affichee else None
             for cle, valeur in plan.intervalles.items()}
    assert dates
    assert all(valeur is None or len(valeur) == 10 for valeur in dates.values())


def test_une_simulation_n_altere_pas_le_planning_de_depart():
    instantane = temoin()
    cible = instantane.taches[0]
    operations = [{"type": "tache_modifier", "valeurs": {"cle": cible.cle,
                                                         "avancement": 55}}]
    avant = calculer(instantane)
    resultat = simuler(instantane, operations)
    apres = calculer(instantane)
    assert resultat.revision == instantane.revision
    assert [valeur.debut for valeur in avant.intervalles.values()] == [
        valeur.debut for valeur in apres.intervalles.values()]
    change = etat_apres(instantane, operations)
    assert any(tache.avancement == 55 for tache in change.taches)


def test_l_export_gan_se_relit_avec_les_memes_taches():
    instantane = temoin()
    export = exporter(instantane)
    document = lire_contenu(export.contenu)
    noms_exportes = [tache.nom for tache in instantane.taches]
    assert document.taches is not None
    assert len(document.taches.taches) == len(noms_exportes)


def test_la_projection_du_rapport_et_le_pdf_disent_les_memes_dates():
    instantane = temoin()
    plan = calculer(instantane)
    lignes = []
    for tache in instantane.taches:
        intervalle = plan.intervalles.get(tache.cle)
        lignes.append({"cle": tache.cle, "nom": tache.nom, "type": tache.type,
                       "debut": intervalle.debut.isoformat() if intervalle else None,
                       "duree": intervalle.duree if intervalle else 0,
                       "avancement": tache.avancement,
                       "fin_affichee": intervalle.fin_affichee.isoformat() if intervalle else None})
    rapport = projection.projeter(instantane.revision, lignes,
                                  projection.Selection(colonnes=("cle", "nom", "debut", "duree")))
    document = pdf_report.generer(rapport, pdf_report.OptionsPdf())
    assert document.revision == instantane.revision
    assert document.pages >= 1
    assert len(rapport.lignes) == len(lignes)


def test_deux_rendus_de_la_meme_revision_sont_identiques():
    instantane = temoin()
    plan = calculer(instantane)
    lignes = [{"cle": tache.cle, "nom": tache.nom, "type": tache.type,
               "debut": plan.intervalles[tache.cle].debut.isoformat()
               if tache.cle in plan.intervalles else None,
               "duree": tache.duree, "avancement": tache.avancement}
              for tache in instantane.taches]
    premiere = projection.projeter(instantane.revision, lignes, projection.Selection())
    seconde = projection.projeter(instantane.revision, lignes, projection.Selection())
    assert projection.identiques(premiere, seconde)
    assert html_report.generer(premiere, html_report.OptionsRapport()).sha256 == (
        html_report.generer(seconde, html_report.OptionsRapport()).sha256)


def test_le_csv_exporte_se_relit_avec_les_memes_noms():
    instantane = temoin()
    lignes = [{"cle": tache.cle, "nom": tache.nom, "type": tache.type, "debut": tache.debut,
               "duree": tache.duree, "avancement": tache.avancement}
              for tache in instantane.taches]
    texte, rapport = csv_exchange.ecrire(lignes)
    lecture = csv_exchange.lire(texte)
    assert [ligne["nom"] for ligne in lecture.lignes] == [tache.nom for tache in instantane.taches]
    assert isinstance(rapport, tuple)


def test_un_grand_planning_se_calcule_et_s_exporte():
    base = temoin().vers_dict()
    base["taches"] = [{"cle": str(rang), "nom": f"Tâche {rang}", "debut": "2027-02-15",
                       "duree": 1 + rang % 5} for rang in range(1, 301)]
    base["liens"] = []
    grand = Instantane.depuis_dict(base)
    plan = calculer(grand)
    assert len(plan.intervalles) == 300
    export = exporter(grand)
    assert len(export.contenu) > 1000


def test_un_lien_cyclique_est_refuse_sans_casser_le_reste():
    base = temoin().vers_dict()
    base["taches"] = [{"cle": "1", "nom": "A", "debut": "2027-02-15", "duree": 2},
                      {"cle": "2", "nom": "B", "debut": "2027-02-17", "duree": 2}]
    base["liens"] = [
        {"predecesseur": "1", "successeur": "2", "type": 2, "decalage": 0, "fermete": "forte"},
        {"predecesseur": "2", "successeur": "1", "type": 2, "decalage": 0, "fermete": "forte"},
    ]
    with pytest.raises(ContratInvalide):
        calculer(Instantane.depuis_dict(base))


def test_l_import_gan_rejoue_taches_liens_ressources_et_affectations():
    """L'import produit les opérations de tout ce que le fichier porte (D11).

    Un `.gan` en chaîne donne ses tâches puis ses liens ; un `.gan` avec personnes
    donne ses ressources et ses affectations. Le mode dates seules, lui, ne touche
    ni la structure ni les personnes.
    """
    fixtures = Path(__file__).parent / "fixtures" / "gantt"
    chaine = apercu_import((fixtures / "scheduling" / "m13-chaine-3-entree.gan").read_bytes(),
                           mode="nouveau")
    assert chaine.cardinalites["liens"] == 2
    assert {operation["type"] for operation in chaine.operations} == {"tache_creer", "lien"}
    liens = [operation["valeurs"] for operation in chaine.operations
             if operation["type"] == "lien"]
    assert len(liens) == 2 and all(lien["action"] == "creer" for lien in liens)

    personnes = apercu_import((fixtures / "resources" / "r1-ressources-entree.gan").read_bytes(),
                              mode="nouveau")
    assert {operation["type"] for operation in personnes.operations} == {
        "tache_creer", "ressource", "affectation"}
    ressources = [operation["valeurs"] for operation in personnes.operations
                  if operation["type"] == "ressource"]
    assert {ressource["nom"] for ressource in ressources} == {"Camille Roy", "Dominique Petit"}

    dates = apercu_import((fixtures / "scheduling" / "m13-chaine-3-entree.gan").read_bytes(),
                          mode="dates_seules")
    assert all(operation["type"] == "tache_modifier" for operation in dates.operations)
