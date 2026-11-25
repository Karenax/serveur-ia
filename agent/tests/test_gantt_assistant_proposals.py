"""Propositions applicables : reçu, approbation, rejeu, péremption (GAN-H04)."""
import json

import pytest

from backend.app.services.gantt.assistant_proposals import (
    DUREE_VIE,
    Journal,
    RefusProposition,
    approuver,
    creer,
    refuser,
    verifier,
)
from backend.app.services.gantt.domain import ContratInvalide

OPERATIONS = [{"type": "tache_modifier", "valeurs": {"cle": "1", "debut": "2027-02-22"}}]


def proposition(maintenant=1_000_000.0, **partiel):
    arguments = dict(projet="p1", operateur="ada", conversation="conv-7", revision=12,
                     condensat="c" * 64, operations=OPERATIONS,
                     intention="décale la revue de cinq jours", maintenant=maintenant)
    arguments.update(partiel)
    return creer(**arguments)


def test_un_recu_porte_projet_operateur_conversation_revision_et_contenu():
    p = proposition()
    assert p.projet == "p1"
    assert p.operateur == "ada"
    assert p.conversation == "conv-7"
    assert p.revision == 12
    assert p.expire_le == int(1_000_000 + DUREE_VIE)
    assert p.identifiant_requete().startswith("prop-")
    assert len(p.empreinte) == 64


def test_un_recu_se_verifie_dans_son_contexte():
    p = proposition()
    relue = verifier(p.recu, projet="p1", operateur="ada", revision_courante=12,
                     conversation="conv-7", maintenant=1_000_100.0)
    assert relue.operations == tuple(OPERATIONS)
    assert relue.empreinte == p.empreinte


def test_un_autre_operateur_ne_peut_pas_utiliser_le_recu():
    p = proposition()
    with pytest.raises(RefusProposition) as refus:
        verifier(p.recu, projet="p1", operateur="linus", revision_courante=12)
    assert refus.value.code == "autre_operateur"


def test_un_autre_projet_ou_une_autre_conversation_sont_refuses():
    p = proposition()
    with pytest.raises(RefusProposition) as refus:
        verifier(p.recu, projet="p2", operateur="ada", revision_courante=12)
    assert refus.value.code == "hors_projet"
    with pytest.raises(RefusProposition) as refus:
        verifier(p.recu, projet="p1", operateur="ada", revision_courante=12,
                 conversation="conv-8")
    assert refus.value.code == "autre_conversation"


def test_une_revision_perimee_est_refusee():
    p = proposition()
    with pytest.raises(RefusProposition) as refus:
        verifier(p.recu, projet="p1", operateur="ada", revision_courante=13,
                 maintenant=1_000_100.0)
    assert refus.value.code == "revision_perimee"


def test_un_recu_expire_le_dit():
    p = proposition()
    with pytest.raises(RefusProposition) as refus:
        verifier(p.recu, projet="p1", operateur="ada", revision_courante=12,
                 maintenant=1_000_000 + DUREE_VIE + 1)
    assert refus.value.code == "expiree"


def test_un_recu_modifie_ne_passe_plus_la_signature():
    p = proposition()
    contenu = json.loads(__import__("base64").urlsafe_b64decode(p.recu + "=" * (-len(p.recu) % 4)))
    contenu["charge"] = contenu["charge"].replace('"p1"', '"p2"')
    falsifie = __import__("base64").urlsafe_b64encode(
        json.dumps(contenu).encode("utf-8")).decode("ascii").rstrip("=")
    with pytest.raises(RefusProposition) as refus:
        verifier(falsifie, projet="p2", operateur="ada", revision_courante=12)
    assert refus.value.code == "recu_falsifie"


def test_un_recu_illisible_est_nomme():
    with pytest.raises(RefusProposition) as refus:
        verifier("pas-un-recu", projet="p1", operateur="ada", revision_courante=12)
    assert refus.value.code == "recu_illisible"


def test_approuver_puis_rejouer_ne_double_pas_l_ecriture():
    p = proposition()
    journal = Journal()
    appels = []

    def appliquer(operations):
        appels.append(operations)
        return {"revision": 13}

    premier = approuver(p, journal=journal, revision_courante=12, appliquer=appliquer)
    second = approuver(p, journal=journal, revision_courante=12, appliquer=appliquer)
    assert premier["etat"] == "approuvee"
    assert premier["rejoue"] is False
    assert second["rejoue"] is True
    assert len(appels) == 1
    assert journal.taille() == 1


def test_approuver_une_proposition_perimee_est_refuse():
    p = proposition()
    with pytest.raises(RefusProposition) as refus:
        approuver(p, journal=Journal(), revision_courante=13)
    assert refus.value.code == "revision_perimee"


def test_refuser_trace_le_refus_sans_appliquer():
    p = proposition()
    refus = refuser(p, motif="trop de décalage")
    assert refus["etat"] == "refusee"
    assert refus["motif"] == "trop de décalage"
    assert refus["empreinte"] == p.empreinte
    assert "operations" not in refus


def test_une_proposition_sans_operation_ou_sans_projet_est_refusee():
    with pytest.raises(ContratInvalide):
        creer(projet="p1", operateur="ada", conversation="c", revision=1, condensat="c" * 64,
              operations=[], intention="rien")
    with pytest.raises(ContratInvalide):
        creer(projet="", operateur="ada", conversation="c", revision=1, condensat="c" * 64,
              operations=OPERATIONS, intention="rien")
    with pytest.raises(ContratInvalide):
        creer(projet="p1", operateur="ada", conversation="c", revision=1, condensat="",
              operations=OPERATIONS, intention="rien")


def test_le_recu_se_serialise_pour_l_ecran():
    donnees = proposition().vers_dict()
    assert donnees["nombre_operations"] == 1
    assert donnees["projet"] == "p1"
    assert isinstance(donnees["issues"], dict)
