"""SQLite local, sans login, sans serveur externe."""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine, text
from app.db_support import configure_sqlite, record_schema, backup_sqlite
from sqlalchemy.orm import DeclarativeBase, sessionmaker

APP_DIR = Path(os.environ.get("MINIPILOT_HOME", str(Path.home() / ".minipilot")))
APP_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = APP_DIR / "minipilot.db"

engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
configure_sqlite(engine)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


ERP_SCHEMA_VERSION = 14

_LEGACY_COLUMNS = {
    "milestones": {
        "contractual_date": "VARCHAR(32) DEFAULT ''",
        "forecast_date": "VARCHAR(32) DEFAULT ''",
        "actual_date": "VARCHAR(32) DEFAULT ''",
        "date_sources": "JSON DEFAULT '{}'",
    },
    "projects": {
        "hourly_rate": "FLOAT DEFAULT 85",
        "margin_pct": "FLOAT DEFAULT 10",
        "remaining_hours": "FLOAT",
        "client_name": "VARCHAR(255) DEFAULT ''",
        "offer_number": "VARCHAR(64) DEFAULT ''",
        "tdao_prix_vente": "FLOAT DEFAULT 0",
        "tdao_budget_h": "FLOAT DEFAULT 0",
    },
    "cdc_sources": {
        "sha256": "VARCHAR(64) DEFAULT ''",
        "storage_path": "VARCHAR(1024) DEFAULT ''",
        "content_type": "VARCHAR(120) DEFAULT ''",
        "extracted_at": "DATETIME",
        "extraction_error": "TEXT",
    },
    "cdc_items": {
        "estimated_hours": "FLOAT DEFAULT 0",
        "unit_price": "FLOAT DEFAULT 0",
        "created_at": "DATETIME",
        "human_id": "VARCHAR(32) DEFAULT ''",
        "knowledge_status": "VARCHAR(32) DEFAULT 'candidate'",
        "criterion": "TEXT",
        "acceptance_criterion": "TEXT",
        "responsible_party": "VARCHAR(120) DEFAULT ''",
    },
}


class Base(DeclarativeBase):
    pass


def _backup() -> None:
    """Copie SQLite cohérente avant migration ; aucune purge automatique."""
    from datetime import datetime

    if not DB_PATH.exists() or DB_PATH.stat().st_size == 0:
        return
    backup_dir = APP_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_sqlite(DB_PATH, backup_dir / f"minipilot-{stamp}.db")


def _install_legacy_columns(engine) -> None:
    with engine.begin() as conn:
        # Keep SQLite DDL and the date backfill in a single transaction.
        conn.exec_driver_sql("BEGIN IMMEDIATE")
        for table, additions in _LEGACY_COLUMNS.items():
            present = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            for column, definition in additions.items():
                if column not in present:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            if table == "milestones" and "forecast_date" not in present:
                conn.exec_driver_sql("UPDATE milestones SET forecast_date=due_date WHERE due_date IS NOT NULL")


def init_db() -> None:
    from . import models  # noqa: F401
    from . import project_identity_models  # noqa: F401
    from . import project_planning_models  # noqa: F401
    from . import project_deliverable_models  # noqa: F401
    from . import project_review_models  # noqa: F401
    from . import project_knowledge_models  # noqa: F401
    from . import project_autonomy_models  # noqa: F401
    from . import note_evidence_models  # noqa: F401
    from . import personal_note_models  # noqa: F401
    from . import personal_document_models  # noqa: F401
    from .services.project_identity_migration import install_identity_schema
    from .services.project_planning_migration import (install_gantt_schema,
                                                     install_planning_schema)
    from .services.project_deliverable_migration import install_deliverable_schema, validate_deliverable_schema
    from .services.project_review_migration import install_review_schema, validate_review_schema
    from .services.project_document_migration import validate_document_schema, install_document_schema
    from .services.document_job_schema import validate_job_schema, install_job_schema
    from .services.project_note_schema import validate_note_schema, install_note_schema
    from .services.note_evidence_outbox import validate_outbox_schema, install_outbox_schema

    # Planning depends on identity, Gantt depends on planning.
    planning_installers = (install_planning_schema, install_gantt_schema)
    protected_domains = (
        (validate_deliverable_schema, install_deliverable_schema),
        (validate_review_schema, install_review_schema),
        (validate_document_schema, install_document_schema),
        (validate_job_schema, install_job_schema),
        (validate_note_schema, install_note_schema),
    )

    from sqlalchemy import inspect
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    backed_up = False

    def ensure_backup():
        nonlocal backed_up
        if not backed_up:
            _backup()
            backed_up = True

    # All guarded domains must pass preflight before any installer writes.
    for validate, _ in protected_domains:
        validate(engine, require_prerequisites=False)
    validate_outbox_schema(engine)

    # Recording a new version is itself a write. Reuse its backup for all domains.
    if tables:
        with engine.connect() as connection:
            version_installed = 'schema_migrations' in tables and connection.execute(
                text("SELECT 1 FROM schema_migrations WHERE domain='erp' AND version=:version"),
                {"version": ERP_SCHEMA_VERSION},
            ).first() is not None
        if not version_installed:
            ensure_backup()

    # Validate existing L1 constraints before create_all can conceal a partial
    # installation. Existing databases require a successful backup before DDL.
    if "projects" in tables:
        install_identity_schema(engine, backup=ensure_backup)
        for install in planning_installers:
            install(engine, backup=ensure_backup)
    # L3 is always installed explicitly, never hidden inside create_all.
    from .project_planning_models import GANTT_TABLES
    gantt_tables = {table.name for table in GANTT_TABLES}
    runtime_tables = [table for table in Base.metadata.sorted_tables
                      if table.name not in gantt_tables
                      and not table.name.startswith('project_deliverable_')
                      and not table.name.startswith('project_document_')
                      and not table.name.startswith('project_note')
                      and table.name != 'note_evidence_outbox'
                      and not table.name.startswith('foresight_')
                      and table.name not in {'project_reviews', 'project_review_publications', 'project_review_events'}]
    if tables and (any(table.name not in tables for table in runtime_tables) or
                   any(not columns.keys() <= {c["name"] for c in inspector.get_columns(name)}
                       for name, columns in _LEGACY_COLUMNS.items() if name in tables)):
        ensure_backup()
    Base.metadata.create_all(bind=engine, tables=runtime_tables)
    for install in planning_installers:
        install(engine, backup=ensure_backup)
    for _, install in protected_domains:
        install(engine, backup=ensure_backup)
    install_outbox_schema(engine, backup=ensure_backup)
    _install_legacy_columns(engine)
    for version in range(2, ERP_SCHEMA_VERSION + 1):
        record_schema(engine, "erp", version)
    # A single Agent process owns this ERP database. Runs interrupted by its
    # previous shutdown remain visible and can be manually restarted.
    with engine.begin() as conn:
        conn.execute(text("UPDATE cdc_llm_runs SET status='failed', "
                          "error_message='Analyse interrompue ; relancer depuis la source conservée' "
                          "WHERE status='running'"))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
