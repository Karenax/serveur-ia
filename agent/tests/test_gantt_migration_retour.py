"""GAN-I03 : répéter la migration Gantt et le retour arrière sur des copies.

Les tests travaillent sur des fichiers SQLite temporaires, jamais sur la base
utilisateur. Ils rejouent l'ordre réel : sauvegarde du fichier, migration,
écritures post-bascule, export de ces écritures, restauration, comparaison.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import sessionmaker
import pytest

from backend.app.db import Base
from backend.app.models import Milestone, Project, Task
from backend.app.project_planning_models import GANTT_TABLES, PlanningMilestoneParent
from backend.app.services.project_planning_migration import install_gantt_schema

NOMS = {table.name for table in GANTT_TABLES}


def empreinte(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def ouvrir(chemin: Path):
    engine = create_engine(f"sqlite:///{chemin}")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def semer(engine, projets: int = 2, taches: int = 5) -> None:
    Base.metadata.create_all(engine, tables=[Project.__table__, Task.__table__, Milestone.__table__])
    with sessionmaker(bind=engine)() as session:
        for rang in range(1, projets + 1):
            session.add(Project(id=f"prj-{rang}", title=f"Projet {rang}"))
        for rang in range(1, taches + 1):
            session.add(Task(id=f"t-{rang}", project_id=f"prj-{1 + rang % projets}",
                             title=f"Tâche {rang}", due_date=f"2026-12-{rang:02d}"))
        session.commit()


def etat_metier(engine) -> dict:
    """Comptes, identifiants, titres et échéances des tables métier."""
    with sessionmaker(bind=engine)() as session:
        projets = sorted((projet.id, projet.title) for projet in session.scalars(select(Project)))
        taches = sorted((tache.id, tache.project_id, tache.title, tache.due_date)
                        for tache in session.scalars(select(Task)))
    return {"projets": projets, "taches": taches,
            "comptes": {"projets": len(projets), "taches": len(taches)}}


@pytest.fixture()
def copie(tmp_path):
    chemin = tmp_path / "planning.db"
    engine = ouvrir(chemin)
    semer(engine)
    engine.dispose()
    return chemin


def test_migration_sur_copie_avec_sauvegarde_mesuree(copie, tmp_path):
    avant_empreinte = empreinte(copie)
    avant_etat = etat_metier(ouvrir(copie))
    sauvegarde = tmp_path / "planning-avant-migration.db"
    install_gantt_schema(ouvrir(copie), backup=lambda: shutil.copy2(copie, sauvegarde))

    assert sauvegarde.exists()
    assert empreinte(sauvegarde) == avant_empreinte
    engine = ouvrir(copie)
    assert NOMS.issubset(set(inspect(engine).get_table_names()))
    assert etat_metier(engine) == avant_etat
    engine.dispose()


def test_restauration_compare_comptes_identites_et_empreintes(copie, tmp_path):
    avant_etat = etat_metier(ouvrir(copie))
    sauvegarde = tmp_path / "planning-avant-migration.db"
    install_gantt_schema(ouvrir(copie), backup=lambda: shutil.copy2(copie, sauvegarde))

    # Écritures post-bascule : renommage et ajout, exportés avant tout retour.
    engine = ouvrir(copie)
    with sessionmaker(bind=engine)() as session:
        session.get(Task, "t-1").title = "Tâche renommée après bascule"
        session.add(Task(id="t-neuve", project_id="prj-1", title="Ajout après bascule",
                         due_date="2027-01-15"))
        session.commit()
    apres_bascule = etat_metier(engine)
    journal = tmp_path / "ecritures-post-bascule.json"
    journal.write_text(json.dumps({"taches": apres_bascule["taches"]},
                                  ensure_ascii=False), encoding="utf-8")
    engine.dispose()

    # Retour : le fichier sauvegardé remplace la base migrée.
    shutil.copy2(sauvegarde, copie)
    restaure = ouvrir(copie)
    assert etat_metier(restaure) == avant_etat
    assert not (NOMS & set(inspect(restaure).get_table_names()))
    restaure.dispose()

    # Les écritures exportées se rejouent après restauration, à l'identique.
    engine = ouvrir(copie)
    with sessionmaker(bind=engine)() as session:
        for tache_id, projet_id, titre, echeance in json.loads(
                journal.read_text(encoding="utf-8"))["taches"]:
            tache = session.get(Task, tache_id)
            if tache is None:
                session.add(Task(id=tache_id, project_id=projet_id, title=titre,
                                 due_date=echeance))
            else:
                tache.title, tache.due_date = titre, echeance
        session.commit()
    rejoue = etat_metier(engine)
    engine.dispose()
    assert rejoue["taches"] == apres_bascule["taches"]
    assert rejoue["comptes"] == apres_bascule["comptes"]


def test_interruption_pendant_la_sauvegarde_ne_change_rien(copie):
    avant_empreinte = empreinte(copie)

    def sauvegarde_qui_echoue():
        raise OSError("disque plein")

    with pytest.raises(OSError, match="disque plein"):
        install_gantt_schema(ouvrir(copie), backup=sauvegarde_qui_echoue)

    assert empreinte(copie) == avant_empreinte
    engine = ouvrir(copie)
    assert not (NOMS & set(inspect(engine).get_table_names()))
    engine.dispose()


def test_reprise_apres_migration_partielle(copie):
    avant_etat = etat_metier(ouvrir(copie))
    install_gantt_schema(ouvrir(copie), backup=lambda: None)
    engine = ouvrir(copie)
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE project_planning_absences")
    engine.dispose()

    sauvegardes = []
    resultat = install_gantt_schema(ouvrir(copie),
                                    backup=lambda: sauvegardes.append("avant"))
    assert resultat["created_tables"] == ["project_planning_absences"]
    assert sauvegardes == ["avant"]
    engine = ouvrir(copie)
    assert NOMS.issubset(set(inspect(engine).get_table_names()))
    assert etat_metier(engine) == avant_etat
    engine.dispose()


def test_reprise_si_creation_de_l_index_de_rattachement_echoue(copie):
    engine = ouvrir(copie)
    table = PlanningMilestoneParent.__table__
    Base.metadata.create_all(engine, tables=[ancienne for ancienne in GANTT_TABLES if ancienne is not table])
    sauvegardes = []

    def interruption(connection, cursor, statement, params, context, many):
        if statement.startswith("CREATE INDEX") and table.name in statement:
            raise RuntimeError("interruption avant l’index du rattachement")

    event.listen(engine, "before_cursor_execute", interruption)
    try:
        with pytest.raises(RuntimeError, match="interruption avant l’index"):
            install_gantt_schema(engine, backup=lambda: sauvegardes.append(empreinte(copie)))
        assert table.name not in inspect(engine).get_table_names()
    finally:
        event.remove(engine, "before_cursor_execute", interruption)

    resultat = install_gantt_schema(engine, backup=lambda: sauvegardes.append(empreinte(copie)))
    assert resultat["created_tables"] == [table.name]
    assert len(inspect(engine).get_indexes(table.name)) == 1
    assert install_gantt_schema(engine, backup=lambda: pytest.fail("seconde sauvegarde inutile")) == {
        "created_tables": [],
    }
    assert len(sauvegardes) == 2 and sauvegardes[0] == sauvegardes[1]
    engine.dispose()


def test_migration_jamais_relancee_deux_fois(copie):
    install_gantt_schema(ouvrir(copie), backup=lambda: None)
    empreinte_migree = empreinte(copie)
    sauvegardes = []
    resultat = install_gantt_schema(ouvrir(copie),
                                   backup=lambda: sauvegardes.append("avant"))
    assert resultat["created_tables"] == []
    assert sauvegardes == []
    assert empreinte(copie) == empreinte_migree
