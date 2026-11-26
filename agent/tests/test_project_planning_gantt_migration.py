"""GAN-B04 : installation additive des tables Gantt, après sauvegarde.

Les tests travaillent sur une base SQLite fichier temporaire, jamais sur la base
utilisateur. Ils vérifient les quatre promesses de la carte :

* une base neuve reçoit les sept tables, une seule fois ;
* une base déjà installée n'est ni sauvegardée ni modifiée ;
* une installation partielle est reprise table par table ;
* un schéma divergent est refusé avant toute sauvegarde et tout DDL ;

et la promesse de B03 : les données métier existantes restent lisibles.
"""
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import sessionmaker
import pytest

from backend.app.db import Base
from backend.app.models import Project, Task
from backend.app.project_planning_models import GANTT_TABLES
from backend.app.services.project_planning_migration import install_gantt_schema

NOMS = {table.name for table in GANTT_TABLES}


@pytest.fixture()
def base(tmp_path):
    chemin = Path(tmp_path) / "gantt.db"
    engine = create_engine(f"sqlite:///{chemin}")

    @event.listens_for(engine, "connect")
    def _foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine, tables=[Project.__table__, Task.__table__])
    yield engine
    engine.dispose()


def test_base_neuve_installee(base):
    sauvegardes = []
    resultat = install_gantt_schema(base, backup=lambda: sauvegardes.append("avant"))
    assert sorted(resultat["created_tables"]) == sorted(NOMS)
    assert sauvegardes == ["avant"]
    assert NOMS.issubset(set(inspect(base).get_table_names()))


def test_repetition_sans_effet(base):
    install_gantt_schema(base, backup=lambda: None)
    sauvegardes = []
    resultat = install_gantt_schema(base, backup=lambda: sauvegardes.append("avant"))
    assert resultat["created_tables"] == []
    assert sauvegardes == []


def test_installation_partielle_reprise(base):
    install_gantt_schema(base, backup=lambda: None)
    with base.begin() as connection:
        connection.exec_driver_sql("DROP TABLE project_planning_absences")
    sauvegardes = []
    resultat = install_gantt_schema(base, backup=lambda: sauvegardes.append("avant"))
    assert resultat["created_tables"] == ["project_planning_absences"]
    assert sauvegardes == ["avant"]
    assert NOMS.issubset(set(inspect(base).get_table_names()))


def test_base_gantt_anterieure_ajoute_les_taux_apres_sauvegarde(base):
    install_gantt_schema(base, backup=lambda: None)
    with sessionmaker(bind=base).begin() as session:
        session.add(Project(id="p", title="Projet existant"))
    with base.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE project_planning_resources DROP COLUMN rates")
        connection.exec_driver_sql(
            "INSERT INTO project_planning_resources "
            "(id, project_id, name, contacts, phone, active, created_at) "
            "VALUES ('r', 'p', 'Ressource existante', '', '', 1, CURRENT_TIMESTAMP)"
        )

    sauvegardes = []

    def sauvegarde():
        sauvegardes.append({c["name"] for c in inspect(base).get_columns("project_planning_resources")})

    assert install_gantt_schema(base, backup=sauvegarde) == {"created_tables": []}
    assert len(sauvegardes) == 1 and "rates" not in sauvegardes[0]
    with base.connect() as connection:
        assert connection.exec_driver_sql(
            "SELECT id, name, rates FROM project_planning_resources"
        ).one() == ("r", "Ressource existante", "{}")
    install_gantt_schema(base, backup=sauvegarde)
    assert len(sauvegardes) == 1


def test_schema_divergent_refuse_avant_tout(base):
    with base.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE project_planning_absences (id VARCHAR(36) PRIMARY KEY)")
    sauvegardes = []
    with pytest.raises(ValueError, match="Schéma Gantt incompatible"):
        install_gantt_schema(base, backup=lambda: sauvegardes.append("avant"))
    assert sauvegardes == []
    assert "project_planning_task_details" not in set(inspect(base).get_table_names())


def test_socle_absent_refuse(tmp_path):
    engine = create_engine(f"sqlite:///{Path(tmp_path) / 'vide.db'}")
    with pytest.raises(ValueError, match="Project et Task"):
        install_gantt_schema(engine, backup=lambda: None)
    engine.dispose()


def test_sauvegarde_avant_tout_ddl(base):
    vues = []

    def sauvegarde():
        vues.append(set(inspect(base).get_table_names()))

    install_gantt_schema(base, backup=sauvegarde)
    assert vues and not (NOMS & vues[0])


def test_donnees_metier_preservees(base):
    with sessionmaker(bind=base)() as session:
        session.add(Project(id="prj-1", title="Projet existant"))
        session.add(Task(id="t-1", project_id="prj-1", title="Tâche existante",
                         due_date="2026-11-30"))
        session.commit()

    install_gantt_schema(base, backup=lambda: None)

    with sessionmaker(bind=base)() as session:
        projet = session.get(Project, "prj-1")
        tache = session.get(Task, "t-1")
        assert projet.title == "Projet existant"
        assert tache.due_date == "2026-11-30"
        assert session.scalar(select(Task).where(Task.project_id == "prj-1")) is not None


def test_tables_gantt_exclues_du_create_all_courant():
    """Les tables Gantt ne doivent pas être créées en silence par init_db.

    db.py retire explicitement GANTT_TABLES de runtime_tables : la seule voie
    d'installation est install_gantt_schema, avec sa validation et sa
    sauvegarde.
    """
    source = (Path(__file__).resolve().parents[1] / "backend" / "app" / "db.py").read_text(
        encoding="utf-8")
    assert "gantt_tables = {table.name for table in GANTT_TABLES}" in source
    assert "table.name not in gantt_tables" in source
