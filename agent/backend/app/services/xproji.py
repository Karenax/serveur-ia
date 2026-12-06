"""Selected XProji snapshots and durable scheduling state for the pilot ERP."""

from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime, timedelta, timezone
from math import fsum
import os
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import ForeignKey, JSON, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, defer, mapped_column

from ..db import SessionLocal, _backup, engine
from ..models import Project
from .xproji_schedule import SCHEDULE_LABEL


DEFAULT_ROOT = r'H:\XPL\XPL'
RETRY_DELAY = timedelta(minutes=15)
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=15)
WORKSHOP_SOURCES = {'achats', 'pointages'}


class PilotImportBase(DeclarativeBase):
    pass


class ImportState(PilotImportBase):
    __tablename__ = 'xproji_import_state'
    id: Mapped[int] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(default=0)
    root_path: Mapped[str] = mapped_column(default='')
    excluded_project_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    last_run: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    lease_id: Mapped[str] = mapped_column(default='')
    lease_until: Mapped[str] = mapped_column(default='')
    due: Mapped[str] = mapped_column(default='')
    due_attempts: Mapped[int] = mapped_column(default=0)
    due_done: Mapped[bool] = mapped_column(default=False)
    retry_after: Mapped[str] = mapped_column(default='')


class ProjectSnapshot(PilotImportBase):
    __tablename__ = 'xproji_project_snapshots'
    project_id: Mapped[str] = mapped_column(ForeignKey(Project.__table__.c.id, ondelete='CASCADE'), primary_key=True)
    affair_code: Mapped[str] = mapped_column(unique=True)
    mode: Mapped[str] = mapped_column(default='manual')
    source_date: Mapped[str | None]
    source_dates: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    achats: Mapped[list[dict]] = mapped_column(JSON, default=list)
    pointages: Mapped[list[dict]] = mapped_column(JSON, default=list)
    details: Mapped[dict[str, list[dict]]] = mapped_column(JSON, default=dict, deferred=True)


class ProjectForecast(PilotImportBase):
    __tablename__ = 'xproji_project_forecasts'
    project_id: Mapped[str] = mapped_column(ForeignKey(Project.__table__.c.id, ondelete='CASCADE'), primary_key=True)
    revision: Mapped[int] = mapped_column(default=0)
    purchase_remaining: Mapped[list[dict]] = mapped_column(JSON, default=list)
    time_remaining: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    purchase_budget: Mapped[str | None]
    sales_price: Mapped[str | None]
    hours_budget_by_lot: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)


def configured_root() -> Path | None:
    root = os.environ.get('AGENT_XPROJI_EXPORT_ROOT', '').strip()
    if root or os.environ.get('AGENT_XPROJI_WORKER') == '1':
        return Path(root or DEFAULT_ROOT)
    return None


def _effective_root(state: ImportState) -> Path:
    root = configured_root()
    if root is None:
        raise RuntimeError('Import XProji désactivé.')
    return Path(state.root_path) if state.root_path else root


def worker_enabled() -> bool:
    return configured_root() is not None and os.environ.get('AGENT_XPROJI_WORKER') == '1'


def initialize() -> None:
    if not configured_root():
        return
    tables = PilotImportBase.metadata.tables
    inspector = inspect(engine)
    migrations = {
        'xproji_import_state': {'root_path': "TEXT NOT NULL DEFAULT ''",
                                'excluded_project_ids': "JSON NOT NULL DEFAULT '[]'"},
        'xproji_project_snapshots': {'mode': "TEXT NOT NULL DEFAULT 'manual'",
                                     'source_dates': "JSON NOT NULL DEFAULT '{}'",
                                     'details': "JSON NOT NULL DEFAULT '{}'"},
    }
    missing = []
    for table, columns in migrations.items():
        if inspector.has_table(table):
            present = {column['name'] for column in inspector.get_columns(table)}
            missing.extend((table, name, ddl) for name, ddl in columns.items() if name not in present)
    if missing or any(not inspector.has_table(name) for name in tables):
        _backup()
    if any(not inspector.has_table(name) for name in tables):
        PilotImportBase.metadata.create_all(engine)
    with engine.begin() as connection:
        for table, name, ddl in missing:
            connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {ddl}'))
        connection.execute(ImportState.__table__.insert().prefix_with('OR IGNORE').values(id=1))


def _snapshots(db: Session) -> dict[str, ProjectSnapshot]:
    query = select(ProjectSnapshot).options(defer(ProjectSnapshot.achats), defer(ProjectSnapshot.pointages))
    return {row.project_id: row for row in db.scalars(query.order_by(ProjectSnapshot.project_id))}


def _lock_state(db: Session) -> ImportState:
    db.execute(text('BEGIN IMMEDIATE'))
    return db.get_one(ImportState, 1)


def _projects(db: Session) -> list:
    return db.execute(select(Project.id, Project.code, Project.title, Project.status)
                      .order_by(Project.code, Project.title, Project.id)).all()


def _manual(rows: dict[str, ProjectSnapshot]) -> dict[str, str]:
    return {project_id: row.affair_code for project_id, row in rows.items() if row.mode == 'manual'}


def _automatic(projects, manual: dict[str, str], excluded: list[str]) -> dict[str, str]:
    from .xproji_csv import base_code

    codes = {project.id: project.code.strip().casefold() for project in projects}
    bases = {project_id: base_code(code) for project_id, code in codes.items()}
    counts = Counter(bases.values())
    reserved = {base_code(code) for code in manual.values()}
    excluded_ids = set(excluded)
    return {project.id: codes[project.id] for project in projects
            if project.status == 'active' and project.id not in manual and project.id not in excluded_ids
            and codes[project.id] and counts[bases[project.id]] == 1
            and bases[project.id] not in reserved}


def _choices(selections: dict[str, str]) -> list[dict]:
    return [{'project_id': project_id, 'affair_code': code} for project_id, code in selections.items()]


def _validated_root(value: str) -> Path:
    from .xproji_folder import validate_export_root

    try:
        return validate_export_root(value)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    except OSError as error:
        raise HTTPException(422, 'Indiquez un dossier XProji accessible sur le serveur.') from error


def view(db: Session) -> dict:
    enabled = configured_root() is not None
    state = db.get_one(ImportState, 1) if enabled else None
    projects = _projects(db) if enabled else []
    rows = _snapshots(db) if enabled else {}
    manual = _manual(rows)
    exclusion = state.excluded_project_ids if state else []
    automatic = _automatic(projects, manual, exclusion)
    return {
        'enabled': enabled, 'automatic': worker_enabled(), 'schedule': SCHEDULE_LABEL, 'revision': state.revision if state else 0,
        'projects': [dict(row._mapping) for row in projects],
        'root_path': str(_effective_root(state)) if state else '', 'default_root': DEFAULT_ROOT,
        'selections': _choices(manual), 'excluded_project_ids': exclusion,
        'automatic_eligible': _choices(_automatic(projects, {}, [])),
        'automatic_candidates': _choices(automatic),
        'automatic_selections': _choices({project_id: row.affair_code for project_id, row in rows.items()
                                          if row.mode == 'automatic' and automatic.get(project_id) == row.affair_code}),
        'last_run': state.last_run if state else None,
    }


def preview(db: Session, value: str) -> dict:
    from .xproji_csv import find_matching_projects

    root = _validated_root(value)
    state = db.get_one(ImportState, 1)
    automatic = _automatic(_projects(db), _manual(_snapshots(db)), state.excluded_project_ids)
    source_dates = {}
    try:
        source_date, matched = find_matching_projects(root, automatic, source_dates=source_dates)
    except (OSError, ValueError, csv.Error) as error:
        raise HTTPException(422, 'Vérifiez la présence et le format des huit exports XProji datés.') from error
    return {'source_date': source_date, 'source_dates': source_dates,
            'automatic_selections': _choices({key: automatic[key] for key in automatic if key in matched})}


def replace_selection(db: Session, revision: int, choices: list[tuple[str, str]],
                      root_path: str | None = None, excluded_project_ids: list[str] | None = None) -> dict:
    choices = [(project_id, code.strip().casefold()) for project_id, code in choices]
    selections = dict(choices)
    codes = set(selections.values())
    if len(choices) != len(selections) or len(codes) != len(selections) or '' in codes:
        raise HTTPException(422, 'Chaque projet doit avoir un code affaire distinct.')
    new_root = None
    if root_path is not None:
        current_root = str(_effective_root(db.get_one(ImportState, 1)))
        db.rollback()
        if root_path != current_root:
            new_root = str(_validated_root(root_path))
    state = _lock_state(db)
    if state.revision != revision:
        raise HTTPException(409, 'La sélection a changé. Rechargez-la avant d’enregistrer.')
    existing = _snapshots(db)
    projects = _projects(db)
    project_ids = {row.id for row in projects}
    excluded = set(state.excluded_project_ids if excluded_project_ids is None else excluded_project_ids)
    if excluded & selections.keys():
        raise HTTPException(422, 'Un projet exclu ne peut pas être sélectionné manuellement.')
    if not selections.keys() <= project_ids or (excluded_project_ids is not None and not excluded <= project_ids):
        raise HTTPException(422, 'Un projet sélectionné est introuvable.')
    if selections != _manual(existing) or excluded != set(state.excluded_project_ids) or (
            new_root is not None and new_root != str(_effective_root(state))):
        automatic = _automatic(projects, selections, list(excluded))
        for project_id, row in existing.items():
            if selections.get(project_id) == row.affair_code:
                row.mode = 'manual'
            elif row.mode == 'manual' or automatic.get(project_id) != row.affair_code:
                db.delete(row)
        db.flush()
        for project_id, code in selections.items():
            if project_id not in existing or existing[project_id].affair_code != code:
                db.add(ProjectSnapshot(project_id=project_id, affair_code=code))
        state.revision += 1
        if new_root is not None:
            state.root_path = new_root
        state.excluded_project_ids = sorted(excluded)
        state.last_run = None
        state.due = state.retry_after = ''
        state.due_attempts = 0
        state.due_done = False
    db.commit()
    return view(db)


def _snapshot_dates(row: ProjectSnapshot) -> dict[str, str]:
    if not row.source_dates and row.source_date:
        return {'achats': row.source_date, 'pointages': row.source_date}
    return row.source_dates


def _has_workshop_sources(row: ProjectSnapshot) -> bool:
    return row.mode == 'manual' or bool(WORKSHOP_SOURCES.intersection(_snapshot_dates(row)))


def snapshot_for(db: Session, project_id: str, *, include_details: bool = False) -> dict | None:
    row = db.get(ProjectSnapshot, project_id) if configured_root() else None
    if (row is not None and (include_details or _has_workshop_sources(row))
            and (row.mode == 'manual' or _current_automatic(db).get(project_id) == row.affair_code)):
        snapshot = {'source_date': row.source_date, 'source_dates': _snapshot_dates(row),
                    'achats': row.achats, 'pointages': row.pointages}
        if include_details:
            snapshot['details'] = row.details
        return snapshot
    return None


def hours_by_project(db: Session, project_ids: list[str]) -> dict[str, float]:
    if not project_ids or not configured_root():
        return {}
    rows = list(db.scalars(select(ProjectSnapshot).where(ProjectSnapshot.project_id.in_(project_ids))))
    automatic = _current_automatic(db) if any(row.mode == 'automatic' for row in rows) else {}
    return {row.project_id: fsum(entry['hours'] for entry in row.pointages) for row in rows
            if _has_workshop_sources(row) and (row.mode == 'manual' or automatic.get(row.project_id) == row.affair_code)}


def _current_automatic(db: Session) -> dict[str, str]:
    state = db.get_one(ImportState, 1)
    manual = dict(db.execute(select(ProjectSnapshot.project_id, ProjectSnapshot.affair_code)
                             .where(ProjectSnapshot.mode == 'manual')).tuples().all())
    return _automatic(_projects(db), manual, state.excluded_project_ids)


def _result(status: str, message: str = '', source_date: str | None = None,
            source_dates: dict[str, str] | None = None, source_counts: dict[str, int] | None = None) -> dict:
    counts = source_counts or {}
    return {'status': status, 'message': message, 'source_date': source_date,
            'source_dates': source_dates or {}, 'source_counts': counts,
            'finished_at': datetime.now(timezone.utc).isoformat(),
            'purchases': counts.get('achats', 0), 'entries': counts.get('pointages', 0)}


def run_import(due: datetime | None = None) -> dict | None:
    """Use one persistent claim for manual and scheduled runs, with a revision check at publish."""
    if configured_root() is None:
        return None
    now = datetime.now(timezone.utc)
    due_key = due.isoformat() if due else None
    with SessionLocal() as db:
        state = _lock_state(db)
        if state.lease_until > now.isoformat():
            return _result('busy', 'Un import est déjà en cours.') if due is None else None
        root = _effective_root(state)
        rows = _snapshots(db)
        manual = _manual(rows)
        automatic = _automatic(_projects(db), manual, state.excluded_project_ids)
        selections = manual | automatic
        obsolete = [row for project_id, row in rows.items()
                    if row.mode == 'automatic' and automatic.get(project_id) != row.affair_code]
        for row in obsolete:
            db.delete(row)
        if not selections:
            if obsolete:
                db.commit()
            return _result('empty', 'Aucun projet actif éligible ni projet ajouté manuellement.') if due is None else None
        if due_key is not None:
            if state.due != due_key:
                state.due, state.due_attempts, state.due_done, state.retry_after = due_key, 0, False, ''
            if state.due_done or state.due_attempts >= MAX_ATTEMPTS or state.retry_after > now.isoformat():
                if obsolete:
                    db.commit()
                return None
            state.due_attempts += 1
            state.retry_after = (now + RETRY_DELAY).isoformat()
        revision = state.revision
        lease_id = uuid4().hex
        state.lease_id, state.lease_until = lease_id, (now + LEASE).isoformat()
        db.commit()

    from .xproji_csv import read_snapshot

    data = None
    source_dates = {}
    workshop_matches: set[str] = set()
    try:
        matched: set[str] = set()
        source_date, data = read_snapshot(root, selections, matched=matched, source_dates=source_dates,
                                         workshop_matches=workshop_matches)
        data = {key: payload for key, payload in data.items() if key in manual or key in matched}
        if due and source_date < due.date().isoformat():
            data = None
            result = _result('failed', 'Les huit exports XProji du jour ne sont pas encore disponibles.')
        else:
            counts = {kind: sum(len(row[kind]) for row in data.values()) for kind in source_dates}
            result = _result('success', source_date=source_date, source_dates=source_dates, source_counts=counts)
    except (OSError, ValueError, csv.Error):
        data = None
        result = _result('failed', 'Vérifiez la présence et le format des huit exports XProji datés.')

    with SessionLocal() as db:
        state = _lock_state(db)
        if state.lease_id != lease_id:
            return _result('busy', 'Un autre import a repris le traitement.')
        state.lease_id = state.lease_until = ''
        rows = _snapshots(db)
        if (state.revision != revision or _manual(rows) != manual or
                _automatic(_projects(db), manual, state.excluded_project_ids) != automatic):
            db.commit()
            return _result('cancelled', 'La sélection a changé pendant l’import. Relancez l’import.')
        if data is not None:
            if any(source_dates[kind] < previous_day for key in data if key in rows
                   for kind, previous_day in _snapshot_dates(rows[key]).items() if kind in source_dates):
                result = _result('failed', 'Un export est antérieur aux données affichées.')
            else:
                for project_id, payload in data.items():
                    row = rows.get(project_id)
                    if row is None:
                        row = ProjectSnapshot(project_id=project_id, affair_code=selections[project_id], mode='automatic')
                        db.add(row)
                    row.source_date = source_date
                    row.source_dates = {kind: day for kind, day in source_dates.items()
                                        if project_id in manual or project_id in workshop_matches or kind not in WORKSHOP_SOURCES}
                    row.achats, row.pointages = payload['achats'], payload['pointages']
                    row.details = {kind: values for kind, values in payload.items() if kind not in WORKSHOP_SOURCES}
                if due is not None:
                    state.due_done = True
        state.last_run = result
        db.commit()
    return result
