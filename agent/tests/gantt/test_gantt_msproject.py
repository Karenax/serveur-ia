"""Tests de l'échange Microsoft Project MSPDI (GAN-G03)."""
import pytest

from backend.app.services.gantt.domain import ContratInvalide
from backend.app.services.gantt.exchange.msproject import mspdi

NS = 'xmlns="http://schemas.microsoft.com/project"'


def document(taches: str, nom="Projet Kiara"):
    return f'<Project {NS}><Name>{nom}</Name><Tasks>{taches}</Tasks></Project>'.encode("utf-8")


def tache(uid, nom, start="2027-02-15T08:00:00", duree="PT40H0M0S", jalon=0, liens=()):
    morceaux = [
        f"<Task><UID>{uid}</UID><Name>{nom}</Name><Start>{start}</Start>"
        f"<Duration>{duree}</Duration><Milestone>{jalon}</Milestone>",
    ]
    for cible in liens:
        morceaux.append(f"<PredecessorLink><PredecessorUID>{cible}</PredecessorUID></PredecessorLink>")
    morceaux.append("</Task>")
    return "".join(morceaux)


def test_une_tache_se_lit_avec_sa_duree_en_jours():
    lecture = mspdi.lire(document(tache(1, "Cadrage")))
    assert lecture.projet == "Projet Kiara"
    assert lecture.taches[0].duree_jours == 5.0
    assert lecture.taches[0].debut == "2027-02-15"


def test_un_jalon_est_reconnu():
    lecture = mspdi.lire(document(tache(1, "Livraison", duree="PT0H0M0S", jalon=1)))
    assert lecture.taches[0].jalon is True
    assert any("jalon sans durée" in message for message in lecture.rapport)


def test_les_predecesseurs_sont_lus():
    lecture = mspdi.lire(document(tache(2, "Revue", liens=(1,))))
    assert lecture.taches[0].predecesseurs == ("1",)
    assert any("liens convertis" in message for message in lecture.rapport)


def test_une_duree_hors_format_est_refusee_localement():
    lecture = mspdi.lire(document(tache(1, "Cadrage", duree="cinq jours")))
    assert lecture.taches[0].duree_jours == 0.0
    assert any("Duration" in message for message in lecture.refus)


def test_une_date_illisible_est_signalee():
    lecture = mspdi.lire(document(tache(1, "Cadrage", start="bientôt")))
    assert lecture.taches[0].debut is None
    assert any("Start" in message for message in lecture.refus)


def test_une_tache_sans_uid_est_refusee():
    lecture = mspdi.lire(document("<Task><Name>Sans clé</Name></Task>"))
    assert lecture.taches == ()
    assert "sans UID" in lecture.refus[0]


def test_une_racine_inattendue_est_refusee():
    with pytest.raises(ContratInvalide) as refus:
        mspdi.lire(b"<Planning></Planning>")
    assert "Project attendu" in str(refus.value)


def test_un_xml_illisible_est_refuse():
    with pytest.raises(ContratInvalide) as refus:
        mspdi.lire(b"<Project><Tasks>")
    assert "XML illisible" in str(refus.value)


def test_un_contenu_non_xml_est_refuse():
    with pytest.raises(ContratInvalide):
        mspdi.lire(b"PK\x03\x04binaire")


def test_un_mpp_est_refuse_en_nommant_le_format():
    with pytest.raises(ContratInvalide) as refus:
        mspdi.format_du_nom("planning.mpp")
    assert "binaire non pris en charge" in str(refus.value)
    with pytest.raises(ContratInvalide):
        mspdi.format_du_nom("planning.mpx")


def test_une_extension_mspdi_est_acceptee():
    assert mspdi.format_du_nom("planning.xml") == "mspdi"
    with pytest.raises(ContratInvalide):
        mspdi.format_du_nom("planning.gan")


def test_l_ecriture_produit_du_mspdi_relisible():
    class Tache:
        cle = "1"
        nom = "Cadrage"
        duree = 5
        debut = "2027-02-15"
        type = "tache"
        parent = None

    sortie = mspdi.ecrire([Tache()])
    assert "PT40H0M0S" in sortie.contenu
    assert "Cadrage" in sortie.contenu
    lecture = mspdi.lire(sortie.contenu.encode("utf-8"))
    assert lecture.taches[0].duree_jours == 5.0
    assert any("huit heures par jour" in message for message in sortie.rapport)


def test_l_ecriture_signale_les_champs_non_representes():
    sortie = mspdi.ecrire([])
    assert any("baselines" in message for message in sortie.rapport)
    assert any("absences" in message for message in sortie.rapport)


def test_une_tache_sans_duree_devient_un_jalon():
    class Tache:
        cle = "9"
        nom = "Jalon"
        duree = 0
        debut = None
        type = "tache"
        parent = None

    sortie = mspdi.ecrire([Tache()])
    assert "<Milestone>1</Milestone>" in sortie.contenu

def test_protege_les_declarations_et_le_budget_xml(monkeypatch):
    from backend.app.services.gantt.domain import ContratInvalide

    with pytest.raises(ContratInvalide, match="déclarations XML interdites"):
        mspdi.lire(b"<!DOCTYPE Project><Project/>")
    monkeypatch.setattr(mspdi, 'LIMITE_OCTETS', 8)
    with pytest.raises(ContratInvalide, match="maximum"):
        mspdi.lire(b"<Project/>")
