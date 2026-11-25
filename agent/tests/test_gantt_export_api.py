"""Recette de la carte GAN-D14 : export versionné d'une révision."""
from __future__ import annotations

import json
from datetime import date

import pytest

from backend.app.services.gantt.domain import (
    Absence,
    Affectation,
    Calendrier,
    Instantane,
    Lien,
    Projet,
    Ressource,
    Tache,
)
from backend.app.services.gantt.gan.export_service import DURETES, PROFIL, exporter
from backend.app.services.gantt.gan.import_service import lire_contenu
from backend.app.services.gantt.gan.read_calendars import lire_calendrier
from backend.app.services.gantt.gan.read_links import lire_liens
from backend.app.services.gantt.gan.read_resources import lire_ressources
from backend.app.services.gantt.gan.read_tasks import lire_taches


def _instantane() -> Instantane:
    taches = (
        Tache(cle="t0", nom="Étude", duree=3, debut="2026-11-23", avancement=0),
        Tache(cle="t1", nom="Recette", duree=2, debut="2026-11-30", avancement=50),
        Tache(cle="lot", nom="Lot", duree=0, type="groupe"),
    )
    liens = (Lien(predecesseur="t0", successeur="t1", type=1, decalage=2, fermete="forte"),)
    ressources = (
        Ressource(cle="r0", nom="Camille Roy", role="Chef", courriel="camille@exemple.test",
                  telephone="0600000001", taux=(("standard", 40.0),)),
        Ressource(cle="r1", nom="Dominique Petit", role="Dev", taux=(("standard", 55.0),)),
    )
    affectations = (Affectation(tache="t0", ressource="r0", role="Chef", charge=50.0, responsable=True),)
    absences = (Absence(ressource="r1", debut="2026-11-25", fin="2026-11-26"),)
    return Instantane(
        projet=Projet(cle="p1", nom="Projet fictif"),
        taches=taches,
        liens=liens,
        ressources=ressources,
        affectations=affectations,
        absences=absences,
        calendrier=Calendrier(semaine=(True, True, True, True, True, False, False),
                              feries=("2026-12-25",)),
        revision=7,
    )


def _relire(tmp_path, export):
    fichier = tmp_path / "export.gan"
    fichier.write_bytes(export.contenu)
    return fichier


def test_metadonnees_de_l_export() -> None:
    export = exporter(_instantane())
    assert export.nom == "Projet_fictif-r7.gan"
    assert export.media_type == "application/xml"
    assert export.taille == len(export.contenu)
    assert export.revision == 7
    assert export.profil == PROFIL
    assert export.contenu.startswith(b'<?xml version="1.0" encoding="UTF-8"?>')
    assert not export.contenu.startswith(b"\xef\xbb\xbf")


def test_determinisme() -> None:
    premier = exporter(_instantane())
    second = exporter(_instantane())
    assert premier.contenu == second.contenu
    assert premier.empreinte == second.empreinte


def test_taches_et_liens_relus(tmp_path) -> None:
    fichier = _relire(tmp_path, exporter(_instantane()))
    taches = lire_taches(fichier)
    assert [tache.nom for tache in taches.taches] == ["Étude", "Recette", "Lot"]
    assert taches.taches[0].debut == date(2026, 11, 23)
    assert taches.taches[0].duree == 3
    assert taches.taches[1].avancement == 50
    liens = lire_liens(fichier, taches=taches)
    assert liens.liens[0].cible == "1"
    assert liens.liens[0].type == 1
    assert liens.liens[0].difference == 2
    assert liens.liens[0].durete == "Strong"


def test_ressources_allocations_absences(tmp_path) -> None:
    fichier = _relire(tmp_path, exporter(_instantane()))
    ressources = lire_ressources(fichier)
    assert [(r.nom, r.taux) for r in ressources.ressources] == [
        ("Camille Roy", 40.0),
        ("Dominique Petit", 55.0),
    ]
    assert ressources.affectations[0].charge == 50.0
    assert ressources.affectations[0].responsable is True
    assert [(a.ressource_id, a.debut, a.fin) for a in ressources.absences] == [
        ("1", date(2026, 11, 25), date(2026, 11, 26))
    ]


def test_calendrier_relu(tmp_path) -> None:
    fichier = _relire(tmp_path, exporter(_instantane()))
    calendrier = lire_calendrier(fichier)
    assert calendrier.semaine.jours == (True, True, True, True, True, False, False)
    assert calendrier.feries == (date(2026, 12, 25),)


def test_rapport_de_compatibilite() -> None:
    instantane = _instantane()
    tache = Tache(cle="t9", nom="Chiffrage", duree=1, debut="2026-12-01", cout_manuel="1200")
    instantane = Instantane(
        projet=instantane.projet,
        taches=instantane.taches + (tache,),
        liens=instantane.liens,
        ressources=instantane.ressources,
        affectations=instantane.affectations,
        absences=instantane.absences,
        calendrier=instantane.calendrier,
        revision=instantane.revision,
    )
    export = exporter(instantane)
    assert any("coût manuel" in ligne for ligne in export.rapport)


def test_vers_dict_serialisable() -> None:
    export = exporter(_instantane())
    charge = json.loads(json.dumps(export.vers_dict()))
    assert charge["nom"] == "Projet_fictif-r7.gan"
    assert charge["taille"] == export.taille
    assert charge["empreinte"] == export.empreinte
    assert charge["profil"] == PROFIL
    assert DURETES["forte"] == "Strong"


def test_contenu_relu_par_le_lecteur(tmp_path) -> None:
    fichier = _relire(tmp_path, exporter(_instantane()))
    document = lire_contenu(export_contenu(fichier))
    assert document.profil.nom == "ganttproject-3"


def export_contenu(chemin):
    return chemin.read_bytes()


def test_uid_ecrit_pour_apparier_un_reimport(tmp_path) -> None:
    """Chaque tâche exportée porte un `uid` égal à sa clé Kiara (D10, D13)."""
    export = exporter(_instantane())
    taches = lire_taches(_relire(tmp_path, export))
    assert {tache.uid for tache in taches.taches} == {"t0", "t1", "lot"}


def test_jalon_ecrit_comme_jalon(tmp_path) -> None:
    """Un jalon sort avec `meeting="true"`, comme dans la référence."""
    instantane = Instantane(
        projet=Projet(cle="p1", nom="Projet fictif"),
        taches=(Tache(cle="j1", nom="Revue", type="jalon", duree=0, debut="2026-11-27"),),
        calendrier=Calendrier(), revision=2,
    )
    export = exporter(instantane)
    assert 'meeting="true"' in export.contenu.decode("utf-8")
    taches = lire_taches(_relire(tmp_path, export))
    assert taches.taches[0].jalon is True


def test_reimport_dates_seules_apparie_par_uid(tmp_path) -> None:
    """Un planning exporté puis renommé reste apparié par identité, pas par nom."""
    from backend.app.services.gantt.gan.import_service import apercu_import
    from backend.app.services.gantt.gan.mapping import ObjetConnu

    export = exporter(_instantane())
    renomme = export.contenu.decode("utf-8").replace('name="Étude"', 'name="Étude renommée"')
    contenu = renomme.encode("utf-8")
    apercu = apercu_import(
        contenu, mode="dates_seules",
        connues=[ObjetConnu(cle="t0", uid="t0", nom="Étude", genre="tache")])
    assert [(operation["type"], operation["valeurs"]["cle"])
            for operation in apercu.operations] == [("tache_modifier", "t0")]


def test_route_declaree() -> None:
    from backend.app.routers.project_gantt_exports import router

    chemins = {route.path for route in router.routes}
    assert "/api/v1/projects/{project_id}/gantt/exports/gan" in chemins
