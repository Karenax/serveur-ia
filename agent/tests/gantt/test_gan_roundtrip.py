"""Recette de la carte GAN-D13 : aller-retour différentiel .gan."""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.app.services.gantt.gan.mapping import ObjetConnu, proposer
from backend.app.services.gantt.gan.read_calendars import lire_calendrier
from backend.app.services.gantt.gan.read_links import lire_liens
from backend.app.services.gantt.gan.read_resources import lire_ressources
from backend.app.services.gantt.gan.read_tasks import lire_taches
from backend.app.services.gantt.gan.reader import lire_document_importe
from backend.app.services.gantt.gan.writer import ecrire_document

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "gantt"


def _fichiers() -> list[Path]:
    return sorted(FIXTURES.rglob("*.gan"))


def _relire(tmp_path: Path, texte: str, nom: str) -> Path:
    fichier = tmp_path / nom
    fichier.write_bytes(texte.encode("utf-8"))
    return fichier


def _etat(chemin: Path) -> dict:
    """État métier comparable : identifiants, dates, liens, calendrier, ressources."""
    taches = lire_taches(chemin)
    liens = lire_liens(chemin, taches=taches)
    calendrier = lire_calendrier(chemin)
    ressources = lire_ressources(chemin, taches=taches)
    rangs = {tache.id: index for index, tache in enumerate(taches.taches)}
    return {
        "taches": [
            (
                tache.niveau,
                tache.nom,
                tache.debut.isoformat() if tache.debut else None,
                tache.duree,
                tache.avancement,
                tache.jalon,
                tache.notes,
            )
            for tache in taches.taches
        ],
        "liens": [
            (rangs.get(lien.source, lien.source), rangs.get(lien.cible, lien.cible), lien.type, lien.difference, lien.durete)
            for lien in liens.liens
        ],
        "semaine": calendrier.semaine.jours,
        "feries": tuple(jour.isoformat() for jour in calendrier.feries),
        "ignores": tuple(jour.jour.isoformat() for jour in calendrier.ignores),
        "ressources": [(ressource.id, ressource.nom, ressource.role_id, ressource.taux) for ressource in ressources.ressources],
        "affectations": [
            (rangs.get(affectation.tache_id, affectation.tache_id), affectation.ressource_id, affectation.charge)
            for affectation in ressources.affectations
        ],
        "absences": [
            (absence.ressource_id, absence.debut.isoformat(), absence.fin.isoformat())
            for absence in ressources.absences
        ],
    }


def test_chaque_fixture_survit_a_l_aller_retour(tmp_path: Path) -> None:
    fichiers = _fichiers()
    assert len(fichiers) >= 40
    for index, fichier in enumerate(fichiers):
        avant = _etat(fichier)
        ecriture = ecrire_document(lire_document_importe(fichier))
        sortie = _relire(tmp_path, ecriture.xml, f"retour-{index}.gan")
        apres = _etat(sortie)
        assert apres == avant, fichier


def test_aller_retour_kirara_est_idempotent(tmp_path: Path) -> None:
    fichier = FIXTURES / "scheduling" / "m20-groupe-pred-entree.gan"
    premier = ecrire_document(lire_document_importe(fichier))
    second = ecrire_document(lire_document_importe(_relire(tmp_path, premier.xml, "un.gan")))
    assert premier.xml == second.xml


def test_reexport_identique_sans_doublon(tmp_path: Path) -> None:
    fichier = FIXTURES / "scheduling" / "m13-chaine-3-entree.gan"
    premier = ecrire_document(lire_document_importe(fichier))
    sortie = _relire(tmp_path, premier.xml, "reexport.gan")
    connues = [
        ObjetConnu(cle=f"t{index}", uid=tache.uid or "", nom=tache.nom, genre="tache")
        for index, tache in enumerate(lire_taches(sortie).taches)
    ]
    proposition = proposer(lire_document_importe(sortie), mode="fusion", connues=connues)
    assert proposition.creations == ()
    assert proposition.suppressions == ()
    assert proposition.doublons == ()


def test_modification_d_une_tache_puis_reecriture(tmp_path: Path) -> None:
    fichier = FIXTURES / "scheduling" / "m13-chaine-3-entree.gan"
    ecriture = ecrire_document(lire_document_importe(fichier))
    texte = ecriture.xml.replace(
        'name="t1" meeting="false" start="2026-11-20"',
        'name="t1" meeting="false" start="2026-11-24"',
        1,
    )
    assert texte != ecriture.xml
    sortie = _relire(tmp_path, texte, "modifiee.gan")
    taches = lire_taches(sortie)
    assert taches.taches[1].debut.isoformat() == "2026-11-24"
    assert taches.taches[0].debut.isoformat() == "2026-11-24"


def test_version_historique_conservee(tmp_path: Path) -> None:
    contenu = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<project version="2.8.12" locale="fr_FR">'
        '<tasks><task id="0" uid="u0" name="A" start="2026-12-01" duration="2" complete="0" expand="true"/></tasks>'
        "</project>"
    )
    source = tmp_path / "v2.gan"
    source.write_bytes(contenu.encode("utf-8"))
    ecriture = ecrire_document(lire_document_importe(source))
    assert 'version="2.8.12"' in ecriture.xml
    sortie = _relire(tmp_path, ecriture.xml, "v2-sortie.gan")
    assert lire_document_importe(sortie).version_profil == "2.8.12"


def test_egalite_semantique_entre_deux_exports(tmp_path: Path) -> None:
    fichier = FIXTURES / "resources" / "r4-cout-manuel-entree.gan"
    document = lire_document_importe(fichier)
    premier = ecrire_document(document)
    second = ecrire_document(lire_document_importe(_relire(tmp_path, premier.xml, "egal.gan")))
    assert _etat(_relire(tmp_path, premier.xml, "a.gan")) == _etat(_relire(tmp_path, second.xml, "b.gan"))
