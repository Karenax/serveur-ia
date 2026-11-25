"""Travaux d'export : file, suivi, annulation, reprise et expiration (GAN-G09)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.app.services.gantt.domain import ContratInvalide, Instantane
from backend.app.services.gantt.exchange import csv as csv_exchange
from backend.app.services.gantt.reports import jobs

CONTRAT = {
    "format": "kiara.contrat-calcul/1",
    "version_moteur": "1.0.0",
    "revision": 12,
    "projet": {"cle": "p1", "nom": "Refonte du portail"},
    "calendrier": {"semaine": {"lundi": True, "mardi": True, "mercredi": True, "jeudi": True,
                               "vendredi": True, "samedi": False, "dimanche": False},
                   "feries": ["2027-05-01"]},
    "taches": [
        {"cle": "1", "nom": "Cadrage", "debut": "2027-02-15", "duree": 5, "avancement": 100},
        {"cle": "2", "nom": "Conception", "debut": "2027-02-22", "duree": 8, "avancement": 40},
    ],
    "liens": [], "ressources": [], "affectations": [], "absences": [],
}


def instantane() -> Instantane:
    return Instantane.depuis_dict(CONTRAT)


def manifeste(racine, travail_id):
    return json.loads((racine / travail_id / "manifeste.json").read_text(encoding="utf-8"))


def ecrire_manifeste(racine, travail_id, donnees):
    (racine / travail_id / "manifeste.json").write_text(
        json.dumps(donnees, ensure_ascii=False), encoding="utf-8")


@pytest.mark.parametrize("format_", ["csv", "xlsx", "mspdi", "png", "html", "pdf"])
def test_chaque_format_produit_un_fichier_nomme(tmp_path, format_):
    travail = jobs.enfiler(instantane(), format_, projet="p1", demandeur="Ada",
                           racine_demandee=tmp_path)
    assert travail.etat == "termine"
    assert travail.nom_fichier.endswith(f"-r12.{jobs.EXTENSIONS[format_]}")
    assert travail.octets and travail.octets > 0
    assert len(travail.empreinte) == 64
    contenu, nom, media_type = jobs.telecharger(travail.id, tmp_path)
    assert nom == travail.nom_fichier
    assert len(contenu) == travail.octets
    assert media_type == jobs.FORMATS[format_]


def test_le_csv_du_travail_se_relit(tmp_path):
    travail = jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path)
    contenu, _, _ = jobs.telecharger(travail.id, tmp_path)
    lecture = csv_exchange.lire(contenu.decode("utf-8"))
    assert [ligne["nom"] for ligne in lecture.lignes] == ["Cadrage", "Conception"]


def test_un_export_differe_attend_puis_s_execute(tmp_path):
    travail = jobs.enfiler(instantane(), "pdf", racine_demandee=tmp_path, differer=True)
    assert travail.etat == "en_attente"
    assert travail.nom_fichier is None
    assert jobs.suivre(travail.id, tmp_path).etat == "en_attente"
    fait = jobs.executer(travail.id, tmp_path)
    assert fait.etat == "termine"
    assert jobs.suivre(travail.id, tmp_path).octets > 0


def test_un_travail_en_attente_s_annule_et_se_reprend(tmp_path):
    travail = jobs.enfiler(instantane(), "html", racine_demandee=tmp_path, differer=True)
    annule = jobs.annuler(travail.id, tmp_path)
    assert annule.etat == "annule"
    repris = jobs.reprendre(travail.id, tmp_path)
    assert repris.etat == "termine"


def test_un_travail_termine_ne_s_annule_pas(tmp_path):
    travail = jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path)
    with pytest.raises(ContratInvalide) as refus:
        jobs.annuler(travail.id, tmp_path)
    assert "rien à annuler" in str(refus.value)
    with pytest.raises(ContratInvalide):
        jobs.reprendre(travail.id, tmp_path)
    with pytest.raises(ContratInvalide):
        jobs.executer(travail.id, tmp_path)


def test_un_echec_porte_un_code_stable_et_reste_rejouable(tmp_path):
    travail = jobs.enfiler(instantane(), "png", racine_demandee=tmp_path, differer=True)
    donnees = manifeste(tmp_path, travail.id)
    donnees["revision"] = 99
    ecrire_manifeste(tmp_path, travail.id, donnees)
    echoue = jobs.executer(travail.id, tmp_path)
    assert echoue.etat == "echec"
    assert echoue.code == "contrat"
    assert "révision" in (echoue.erreur or "")
    donnees = manifeste(tmp_path, travail.id)
    assert donnees["etat"] == "echec"
    donnees["revision"] = 12
    ecrire_manifeste(tmp_path, travail.id, donnees)
    assert jobs.reprendre(travail.id, tmp_path).etat == "termine"


def test_un_fichier_expire_et_ne_se_telecharge_plus(tmp_path):
    travail = jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path)
    plus_tard = datetime.now(timezone.utc) + timedelta(hours=2)
    expires = jobs.purger(tmp_path, maintenant=plus_tard)
    assert travail.id in expires
    assert jobs.suivre(travail.id, tmp_path).etat == "expire"
    with pytest.raises(ContratInvalide) as refus:
        jobs.telecharger(travail.id, tmp_path)
    assert "expiré" in str(refus.value)


def test_un_travail_interrompu_passe_en_echec_et_se_reprend(tmp_path):
    travail = jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path, differer=True)
    donnees = manifeste(tmp_path, travail.id)
    donnees.update({"etat": "en_cours",
                    "modifie_le": "2020-01-01T00:00:00Z"})
    ecrire_manifeste(tmp_path, travail.id, donnees)
    jobs.purger(tmp_path)
    suivi = jobs.suivre(travail.id, tmp_path)
    assert suivi.etat == "echec"
    assert suivi.code == "interrompu"
    assert jobs.reprendre(travail.id, tmp_path).etat == "termine"


def test_le_nombre_de_travaux_conserves_est_borne(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "TRAVAUX_MAX", 2)
    premiers = [jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path) for _ in range(3)]
    jobs.purger(tmp_path)
    restants = {travail.id for travail in jobs.lister(tmp_path, limite=10)}
    assert len(restants) == 2
    plus_ancien = sorted(premiers, key=lambda travail: (travail.cree_le, travail.id))[0]
    assert plus_ancien.id not in restants


def test_les_limites_et_les_formats_inconnus_sont_refuses(tmp_path):
    with pytest.raises(ContratInvalide) as refus:
        jobs.enfiler(instantane(), "bmp", racine_demandee=tmp_path)
    assert "bmp" in str(refus.value)
    with pytest.raises(ContratInvalide):
        jobs.suivre("../../etc", tmp_path)
    with pytest.raises(ContratInvalide):
        jobs.suivre("000000000000", tmp_path)


def test_un_instantane_trop_gros_est_refuse(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs, "INSTANTANE_MAX", 100)
    with pytest.raises(ContratInvalide) as refus:
        jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path)
    assert "instantané" in str(refus.value)


def test_le_journal_donne_etat_messages_et_empreinte(tmp_path):
    travail = jobs.enfiler(instantane(), "pdf", racine_demandee=tmp_path,
                           selection={"colonnes": ["cle", "nom", "duree"]})
    journal = jobs.journal(travail.id, tmp_path)
    assert journal["etat"] == "termine"
    assert journal["revision"] == 12
    assert journal["selection"]["colonnes"] == ["cle", "nom", "duree"]
    assert journal["empreinte"] == travail.empreinte
    assert isinstance(journal["messages"], list)


def test_le_travail_dit_s_il_est_telechargeable(tmp_path):
    en_attente = jobs.enfiler(instantane(), "csv", racine_demandee=tmp_path, differer=True)
    assert en_attente.vers_dict()["telechargeable"] is False
    jobs.executer(en_attente.id, tmp_path)
    assert jobs.suivre(en_attente.id, tmp_path).vers_dict()["telechargeable"] is True


def test_les_routes_de_travaux_sont_declarees():
    from backend.app.routers.project_gantt_format_exports import router

    chemins = {route.path for route in router.routes}
    prefixe = "/api/v1/projects/{project_id}/gantt/reports"
    assert prefixe in chemins
    assert f"{prefixe}/{{travail_id}}" in chemins
    assert f"{prefixe}/{{travail_id}}/fichier" in chemins
    assert f"{prefixe}/{{travail_id}}/annuler" in chemins
    assert f"{prefixe}/{{travail_id}}/reprendre" in chemins
    assert f"{prefixe}/purger" in chemins
