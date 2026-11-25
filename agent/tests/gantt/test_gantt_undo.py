"""Tests de l'historique, de l'annulation et du brouillon (GAN-F10)."""
from datetime import datetime, timezone

import pytest

from backend.app.services.gantt import undo
from backend.app.services.gantt.domain import ContratInvalide


def instantane(taches=(), affectations=()):
    return {"taches": list(taches), "affectations": list(affectations)}


def evenement(operations, cle="e1", annule=None):
    return undo.Evenement(identifiant=cle, acteur="fred", horodatage="2026-11-24T10:00:00",
                          revision=4, operations=tuple(operations), annule=annule)


def test_annuler_une_creation_produit_une_suppression():
    contre = undo.inverser(
        evenement([{"type": "tache", "valeurs": {"action": "creer", "task_id": "9"}}]),
        instantane([{"cle": "9"}]))
    assert contre.applicable
    assert contre.operations[0] == {"type": "tache", "valeurs": {"action": "supprimer", "task_id": "9"}}


def test_annuler_une_modification_restaure_l_etat_anterieur():
    contre = undo.inverser(
        evenement([{"type": "tache", "valeurs": {"action": "modifier", "task_id": "1",
                                                 "avant": {"title": "Cadrage", "duration_days": 5}}}]),
        instantane([{"cle": "1"}]))
    assert contre.operations[0]["valeurs"] == {
        "action": "modifier", "task_id": "1", "title": "Cadrage", "duration_days": 5}


def test_une_tache_retiree_depuis_refuse_la_contre_operation():
    contre = undo.inverser(
        evenement([{"type": "tache", "valeurs": {"action": "modifier", "task_id": "1",
                                                 "avant": {"title": "Cadrage"}}}]),
        instantane([]))
    assert not contre.applicable
    assert "modifiée ou retirée depuis" in contre.refus[0]


def test_une_tache_sans_etat_anterieur_est_refusee():
    contre = undo.inverser(
        evenement([{"type": "tache", "valeurs": {"action": "modifier", "task_id": "1"}}]),
        instantane([{"cle": "1"}]))
    assert not contre.applicable
    assert "état antérieur absent" in contre.refus[0]


def test_une_suppression_de_tache_n_est_pas_reversible():
    contre = undo.inverser(
        evenement([{"type": "tache", "valeurs": {"action": "supprimer", "task_id": "1"}}]),
        instantane([]))
    assert "non reversible" in contre.refus[0]


def test_une_affectation_recreee_depuis_refuse_l_annulation():
    contre = undo.inverser(
        evenement([{"type": "affectation", "valeurs": {"action": "supprimer", "task_id": "1",
                                                       "resource_id": "r1",
                                                       "avant": {"load_percent": 50}}}]),
        instantane(affectations=[{"tache": "1", "ressource": "r1", "charge": 80}]))
    assert "recréée depuis" in contre.refus[0]


def test_une_affectation_deja_retiree_n_est_pas_annulee_deux_fois():
    contre = undo.inverser(
        evenement([{"type": "affectation", "valeurs": {"action": "creer", "task_id": "1",
                                                       "resource_id": "r1"}}]),
        instantane(affectations=[]))
    assert "déjà retirée" in contre.refus[0]


def test_une_affectation_modifiee_revient_a_sa_charge_anterieure():
    contre = undo.inverser(
        evenement([{"type": "affectation", "valeurs": {"action": "modifier", "task_id": "1",
                                                       "resource_id": "r1",
                                                       "avant": {"load_percent": 50}}}]),
        instantane(affectations=[{"tache": "1", "ressource": "r1", "charge": 90}]))
    assert contre.operations[0]["valeurs"] == {
        "action": "modifier", "task_id": "1", "resource_id": "r1", "load_percent": 50}


def test_un_lien_cree_puis_annule_est_supprime():
    contre = undo.inverser(
        evenement([{"type": "lien", "valeurs": {"action": "creer", "predecessor_id": "1",
                                                "successor_id": "2"}}]),
        instantane())
    assert contre.operations[0]["valeurs"] == {
        "action": "supprimer", "predecesseur": "1", "successeur": "2"}


def test_une_action_inconnue_est_refusee_et_non_ignoree():
    contre = undo.inverser(
        evenement([{"type": "import", "valeurs": {"action": "creer"}}]), instantane())
    assert "action non annulable" in contre.refus[0]


def test_annuler_deux_fois_le_meme_evenement_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        undo.inverser(evenement([{"type": "tache", "valeurs": {}}], annule="e0"), instantane())
    assert "déjà annulé" in str(refus.value)


def test_le_journal_est_lisible_et_trie_du_plus_recent():
    journal = undo.journal([
        {"identifiant": "e1", "acteur": "fred", "horodatage": "2026-11-24T10:00:00", "revision": 4,
         "operations": [{"type": "tache", "valeurs": {}}]},
        {"identifiant": "e2", "acteur": "anna", "horodatage": "2026-11-24T11:00:00", "revision": 5,
         "operations": [{"type": "affectation", "valeurs": {}}], "causalite": "e1"},
    ])
    assert [valeur["identifiant"] for valeur in journal] == ["e2", "e1"]
    assert journal[0]["acteur"] == "anna"
    assert journal[0]["causalite"] == "e1"
    assert journal[1]["resume"] == "tache"


def test_un_evenement_sans_identifiant_est_refuse():
    with pytest.raises(ContratInvalide):
        undo.lire_evenements([{"acteur": "fred"}])


def test_le_brouillon_porte_operateur_revision_et_heure():
    brouillon = undo.conserver_brouillon(
        "fred", 4, [{"type": "tache", "valeurs": {"action": "creer"}}],
        datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc))
    assert brouillon.cle == "brouillon-fred-4"
    assert brouillon.horodatage == "2026-11-24T12:00:00+00:00"
    assert brouillon.operations[0]["type"] == "tache"


def test_un_brouillon_d_une_autre_revision_est_perime():
    brouillon = undo.conserver_brouillon("fred", 4, [])
    with pytest.raises(ContratInvalide) as refus:
        undo.restaurer_brouillon(brouillon, 7)
    assert "périmé" in str(refus.value)


def test_un_brouillon_a_la_bonne_revision_se_reprend():
    brouillon = undo.conserver_brouillon("fred", 4, [{"type": "lien", "valeurs": {}}])
    assert undo.restaurer_brouillon(brouillon, 4).operations[0]["type"] == "lien"


def test_un_brouillon_sans_operateur_est_refuse():
    with pytest.raises(ContratInvalide):
        undo.conserver_brouillon("  ", 4, [])
