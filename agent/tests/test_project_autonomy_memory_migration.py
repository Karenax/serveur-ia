"""Ancienne ERP sans mémoire d'autonomie : migration additive, sauvegarde et aucune relance."""
import sqlite3

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

from app.db_support import configure_sqlite
from backend.app import db as erp_db
from backend.app.models import Project
from backend.app.project_autonomy_models import (
    ProjectAutonomyNote, ProjectAutonomyPreferences, ProjectAutonomyQuestion, ProjectAutonomyQuestionEvent,
    ProjectAutonomyState,
)
from backend.app.services import project_autonomy_memory as memory

LATE_TABLES = ("project_autonomy_preferences", "project_autonomy_questions", "project_autonomy_question_events",
               "project_autonomy_schedules", "project_autonomy_audits", "project_autonomy_audit_requests",
               "project_autonomy_solicitations", "project_autonomy_question_contacts",
               "project_autonomy_proposals", "project_autonomy_proposal_events",
               "project_autonomy_solicitation_reads")


def test_old_erp_reads_old_state_and_gains_memory_without_relaunch(tmp_path, monkeypatch):
    path = tmp_path / "legacy-erp.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}", connect_args={"check_same_thread": False})
    configure_sqlite(engine)
    erp_db.Base.metadata.create_all(engine)
    # Reproduce the previous release: the durable memory tables did not exist yet.
    with engine.begin() as conn:
        for name in LATE_TABLES:
            conn.execute(text(f"DROP TABLE {name}"))
    sessions = sessionmaker(bind=engine, autoflush=False)
    with sessions() as db:
        db.add(Project(id="erp-old", code="OLD-1", title="Ancienne affaire"))
        db.flush()
        db.add(ProjectAutonomyState(project_id="erp-old", mode="observe", revision=3, status="partial",
                                    reason="model_error", next_due=2_000_000_000.0, head=2, cursor=1))
        db.add(ProjectAutonomyNote(project_id="erp-old", revision=1, created_at=1.0, observed_at=1.0,
                                   digest="d" * 64, input_fingerprint="f" * 64, data={"resume": "Note conservée"}))
        db.commit()

    monkeypatch.setattr(erp_db, "engine", engine)
    monkeypatch.setattr(erp_db, "DB_PATH", path)
    monkeypatch.setattr(erp_db, "APP_DIR", tmp_path)
    erp_db.init_db()

    # The pre-migration copy exists, predates the new tables and keeps the old state.
    backups = sorted((tmp_path / "backups").glob("*.db"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as copy:
        names = {row[0] for row in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not set(LATE_TABLES) & names
        assert copy.execute("SELECT mode, revision, status, next_due FROM project_autonomy_states").fetchone() == (
            "observe", 3, "partial", 2_000_000_000.0)

    with engine.connect() as conn:
        names = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    assert set(LATE_TABLES) <= names

    with sessions() as db:
        state = db.get(ProjectAutonomyState, "erp-old")
        assert (state.mode, state.revision, state.status, state.reason, state.next_due) == (
            "observe", 3, "partial", "model_error", 2_000_000_000.0)
        note = db.scalars(select(ProjectAutonomyNote)).one()
        assert note.data == {"resume": "Note conservée"} and note.digest == "d" * 64
        # Reading the old project only exposes defaults; nothing is written or rescheduled.
        assert memory.settings(db, "erp-old", state.mode) == {"revision": 0, "level": "silent"}
        for model in (ProjectAutonomyPreferences, ProjectAutonomyQuestion, ProjectAutonomyQuestionEvent):
            assert db.scalar(select(func.count()).select_from(model)) == 0

    # A second start reuses the existing base and does not relaunch the migration.
    erp_db.init_db()
    assert sorted((tmp_path / "backups").glob("*.db")) == backups
    engine.dispose()
