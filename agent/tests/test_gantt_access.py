"""Habilitations Gantt : rôles, portée, jetons d'aperçu et champs financiers (GAN-B07)."""
import json
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from backend.app.project_planning_schemas import GanttTaskMoveApply
from backend.app.services.gantt import access
from backend.app.services.project_operator import Operator, operator_context

PROJET_A = "prj-alpha"
PROJET_B = "prj-beta"
CONDENSAT = "b" * 64
MOTEUR = "kiara-moteur/1"
INSTANT = 1_700_000_000.0


def operateur(role, portee=None, identifiant="poste-fred"):
    return Operator(identifiant, role, None if portee is None else frozenset(portee))


def refus(callable_, code):
    with pytest.raises(HTTPException) as erreur:
        callable_()
    assert erreur.value.status_code == code
    return erreur.value


def jeton_valide(**options):
    valeurs = {"revision": 4, "condensat": CONDENSAT, "engine_version": MOTEUR,
               "operator": operateur("editor"), "maintenant": INSTANT}
    valeurs.update(options)
    with operator_context(valeurs.pop("operator")):
        return access.emettre_jeton_apercu(PROJET_A, **valeurs)


def test_matrice_proprietaire():
    with operator_context(operateur("owner")):
        assert access.facultes() == frozenset(access.FACULTES)
        for faculte in access.FACULTES:
            assert access.require_faculte(PROJET_A, faculte).role == "owner"


def test_matrice_editeur():
    with operator_context(operateur("editor")):
        assert access.facultes() == frozenset({"lecture", "simulation", "ecriture", "exports"})
        assert access.require_ecriture(PROJET_A).role == "editor"
        refus(lambda: access.require_couts(PROJET_A), 403)
        refus(lambda: access.require_partage(PROJET_A), 403)


def test_matrice_lecteur():
    with operator_context(operateur("reader")):
        assert access.facultes() == frozenset({"lecture", "simulation", "exports"})
        assert access.require_lecture(PROJET_A).role == "reader"
        assert access.require_exports(PROJET_A).role == "reader"
        message = refus(lambda: access.require_ecriture(PROJET_A), 403).detail
        assert "Consultation seule" in message


def test_portee_prime_sur_le_role():
    with operator_context(operateur("owner", [PROJET_A])):
        assert access.require_ecriture(PROJET_A).role == "owner"
        message = refus(lambda: access.require_lecture(PROJET_B), 404).detail
        assert message == "Projet introuvable"
        assert access.drapeaux(PROJET_B)["can_read"] is False


def test_lecteur_borne_ne_divulgue_pas_les_autres_projets():
    with operator_context(operateur("reader", [PROJET_A])):
        refus(lambda: access.require_simulation(PROJET_B), 404)
        assert access.peut("lecture", project_id=PROJET_B) is False
        assert access.peut("lecture", project_id=PROJET_A) is True


def test_portee_nulle_signifie_tous_les_projets():
    with operator_context(operateur("owner")):
        assert access.require_lecture(PROJET_A).id == "poste-fred"
        assert access.require_lecture(PROJET_B).id == "poste-fred"


def test_drapeaux_par_role():
    with operator_context(operateur("editor", [PROJET_A])):
        assert access.drapeaux(PROJET_A) == {"can_read": True, "can_simulate": True, "can_edit": True,
                                             "can_view_costs": False, "can_export": True, "can_share": False}
        assert access.drapeaux(PROJET_B) == {"can_read": False, "can_simulate": False, "can_edit": False,
                                             "can_view_costs": False, "can_export": False, "can_share": False}


def test_faculte_inconnue():
    with operator_context(operateur("owner")):
        with pytest.raises(ValueError):
            access.require_faculte(PROJET_A, "administration")
        with pytest.raises(ValueError):
            access.peut("administration")


def test_jeton_apercu_aller_retour():
    jeton = jeton_valide()
    assert jeton.count(".") == 1
    lu = access.verifier_jeton_apercu(jeton, project_id=PROJET_A, revision=4, condensat=CONDENSAT,
                                      moteur=MOTEUR, operator=operateur("editor"), maintenant=INSTANT + 10)
    assert (lu.projet, lu.operateur, lu.revision, lu.moteur) == (PROJET_A, "poste-fred", 4, MOTEUR)


def test_jeton_apercu_apres_redemarrage_sans_secret_durable(monkeypatch):
    monkeypatch.delenv("AGENT_GANTT_PREVIEW_SECRET", raising=False)
    initial = jeton_valide()
    monkeypatch.setattr(access, "_secret_ephemere", b"secret de recette apres redemarrage")
    refus(lambda: access.lire_jeton_apercu(initial), 403)
    assert access.lire_jeton_apercu(jeton_valide()).revision == 4


def test_jeton_apercu_avec_secret_durable_et_rotation(monkeypatch):
    monkeypatch.setenv("AGENT_GANTT_PREVIEW_SECRET", "premier-secret-de-recette-" * 2)
    initial = jeton_valide()
    monkeypatch.setattr(access, "_secret_ephemere", b"secret de recette apres redemarrage")
    assert access.lire_jeton_apercu(initial).revision == 4
    monkeypatch.setenv("AGENT_GANTT_PREVIEW_SECRET", "nouveau-secret-de-recette-" * 2)
    refus(lambda: access.lire_jeton_apercu(initial), 403)
    assert access.lire_jeton_apercu(jeton_valide()).revision == 4


def test_jeton_autre_projet():
    jeton = jeton_valide()
    refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_B, operator=operateur("owner"),
                                               maintenant=INSTANT + 10), 403)


def test_jeton_autre_operateur():
    jeton = jeton_valide()
    message = refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, operator=operateur("editor", identifiant="poste-voisin"),
                                                          maintenant=INSTANT + 10), 403).detail
    assert "autre opérateur" in message


def test_jeton_autre_portee():
    jeton = jeton_valide()
    refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, operator=operateur("reader", [PROJET_B]),
                                               maintenant=INSTANT + 10), 404)


def test_jeton_expire():
    jeton = jeton_valide()
    message = refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, operator=operateur("editor"),
                                                          maintenant=INSTANT + access.DUREE_JETON_SECONDES + 1), 410).detail
    assert "relancez la simulation" in message


def test_jeton_revision_depassee():
    jeton = jeton_valide()
    refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, revision=5, operator=operateur("editor"),
                                               maintenant=INSTANT + 10), 409)


def test_jeton_condensat_different():
    jeton = jeton_valide()
    refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, condensat="c" * 64,
                                               operator=operateur("editor"), maintenant=INSTANT + 10), 409)


def test_jeton_moteur_different():
    jeton = jeton_valide()
    refus(lambda: access.verifier_jeton_apercu(jeton, project_id=PROJET_A, moteur="kiara-moteur/2",
                                               operator=operateur("editor"), maintenant=INSTANT + 10), 409)


def test_jeton_falsifie():
    jeton = jeton_valide()
    corps, signature = jeton.split(".")
    refus(lambda: access.verifier_jeton_apercu(corps + "." + signature[:-1] + ("a" if signature[-1] != "a" else "b"),
                                               project_id=PROJET_A, operator=operateur("editor")), 403)
    refus(lambda: access.verifier_jeton_apercu("x" + jeton, project_id=PROJET_A, operator=operateur("editor")), 403)


def test_jeton_malforme():
    for valeur in ("", "abc", "a.b.c", ".", "a.", 12, None):
        refus(lambda valeur=valeur: access.lire_jeton_apercu(valeur), 403)


def test_jeton_refuse_hors_portee_a_l_emission():
    with operator_context(operateur("editor", [PROJET_A])):
        refus(lambda: access.emettre_jeton_apercu(PROJET_B, revision=1, condensat=CONDENSAT,
                                                  engine_version=MOTEUR, maintenant=INSTANT), 404)


def test_changement_de_role_entre_simulation_et_application():
    commande = GanttTaskMoveApply(expected_revision=4, request_id="demande-0001", task_id="t1", order_index=1,
                                  expected_preview_sha256=CONDENSAT, engine_version=MOTEUR)
    jeton = jeton_valide()
    with operator_context(operateur("editor")):
        access.verifier_jeton_apercu(jeton, project_id=PROJET_A, revision=4, condensat=CONDENSAT,
                                     moteur=MOTEUR, maintenant=INSTANT + 10)
        assert access.verifier_application(commande, project_id=PROJET_A, revision_courante=4,
                                           moteur_courant=MOTEUR).role == "editor"
    with operator_context(operateur("reader")):
        refus(lambda: access.verifier_application(commande, project_id=PROJET_A, revision_courante=4,
                                                  moteur_courant=MOTEUR), 403)
    with operator_context(operateur("owner", [PROJET_B])):
        refus(lambda: access.verifier_application(commande, project_id=PROJET_A, revision_courante=4), 404)


def test_application_revision_depassee():
    commande = GanttTaskMoveApply(expected_revision=3, request_id="demande-0002", task_id="t1", order_index=1,
                                  expected_preview_sha256=CONDENSAT, engine_version=MOTEUR)
    with operator_context(operateur("editor")):
        message = refus(lambda: access.verifier_application(commande, project_id=PROJET_A,
                                                            revision_courante=4), 409).detail
        assert "Révision" in message


def test_application_sans_apercu_refusee():
    commande = SimpleNamespace(expected_revision=4)
    with operator_context(operateur("editor")):
        refus(lambda: access.verifier_application(commande, project_id=PROJET_A, revision_courante=4), 422)


def test_application_version_de_moteur_differente():
    commande = GanttTaskMoveApply(expected_revision=4, request_id="demande-0003", task_id="t1", order_index=1,
                                  expected_preview_sha256=CONDENSAT, engine_version="kiara-moteur/0")
    with operator_context(operateur("editor")):
        refus(lambda: access.verifier_application(commande, project_id=PROJET_A, revision_courante=4,
                                                  moteur_courant=MOTEUR), 409)


PROJECTION = {
    "revision": 4,
    "projet": {"id": PROJET_A, "budget_hours": 120},
    "ressources": [{"id": "r1", "nom": "Camille", "cout_horaire": 75.5, "devise": "EUR"}],
    "affectations": [{"tache": "t1", "ressource": "r1", "charge": 0.5, "cout": 300.0,
                      "detail": {"montant": 12.0, "heures": 4}}],
    "alertes": [{"code": "depassement", "message": "Le budget est dépassé"}],
}


def test_couts_masques_pour_editeur():
    with operator_context(operateur("editor", [PROJET_A])):
        filtree = access.filtrer_couts(PROJECTION, project_id=PROJET_A)
    assert "cout_horaire" not in filtree["ressources"][0]
    assert "devise" not in filtree["ressources"][0]
    assert "cout" not in filtree["affectations"][0]
    assert filtree["affectations"][0]["detail"] == {"heures": 4}
    assert filtree["projet"]["budget_hours"] == 120
    assert filtree["alertes"][0]["message"] == "Le budget est dépassé"
    assert PROJECTION["ressources"][0]["cout_horaire"] == 75.5


def test_couts_visibles_pour_proprietaire():
    with operator_context(operateur("owner")):
        assert access.filtrer_couts(PROJECTION, project_id=PROJET_A) is PROJECTION


def test_couts_masques_hors_portee():
    with operator_context(operateur("editor", [PROJET_B])):
        refus(lambda: access.filtrer_couts(PROJECTION, project_id=PROJET_A), 404)


def test_couts_masques_sans_inventer_de_zero():
    masquee = access.masquer_couts({"cout": 10, "enfants": [{"prix": 2, "titre": "Lot"}]})
    assert masquee == {"enfants": [{"titre": "Lot"}]}


def test_reference_liee_au_projet():
    with operator_context(operateur("reader", [PROJET_A])):
        ref = access.reference(PROJET_A, genre="tache", identifiant="t1")
        assert ref.describe() == {"project_id": PROJET_A, "kind": "tache", "id": "t1"}
        assert access.verifier_reference(ref, project_id=PROJET_A, genre="tache") == ref
        refus(lambda: access.verifier_reference(ref, project_id=PROJET_B), 404)
        refus(lambda: access.verifier_reference(ref, project_id=PROJET_A, genre="jalon"), 404)
        refus(lambda: access.verifier_reference(access.reference(PROJET_B, genre="tache", identifiant="t1"),
                                                project_id=PROJET_A), 404)


def test_reference_invalide():
    with pytest.raises(ValueError):
        access.reference(PROJET_A, genre="dossier", identifiant="x")
    with pytest.raises(ValueError):
        access.reference(PROJET_A, genre="tache", identifiant="")
    with pytest.raises(ValueError):
        access.reference(PROJET_A, genre="tache", identifiant="t" * 65)


def test_operateur_configure_par_environnement(monkeypatch):
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "reader")
    monkeypatch.setenv("AGENT_OPERATOR_ID", "poste-fred")
    monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", json.dumps([PROJET_A]))
    assert access.require_lecture(PROJET_A).role == "reader"
    refus(lambda: access.require_ecriture(PROJET_A), 403)
    refus(lambda: access.require_lecture(PROJET_B), 404)
    monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", "prj-alpha")
    with pytest.raises(ValueError):
        access.require_lecture(PROJET_A)


def test_secret_de_jeton_trop_court(monkeypatch):
    jeton = jeton_valide()
    monkeypatch.setenv("AGENT_GANTT_PREVIEW_SECRET", "court")
    with pytest.raises(ValueError):
        access.lire_jeton_apercu(jeton)
