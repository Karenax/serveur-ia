"""Selected XProji snapshots and durable scheduling state for the pilot ERP."""

from __future__ import annotations

import csv
import hashlib
import json
import logging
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
from .xproji_schedule import PARIS, SCHEDULE_LABEL


DEFAULT_ROOT = r'H:\XPL\XPL'
RETRY_DELAY = timedelta(minutes=15)
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=15)
WORKSHOP_SOURCES = {'achats', 'pointages'}
_LOG = logging.getLogger(__name__)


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
    stream_health: Mapped[dict[str, dict]] = mapped_column(JSON, default=dict)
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
    purchase_remaining_known: Mapped[bool] = mapped_column(default=False)
    time_remaining_known: Mapped[bool] = mapped_column(default=False)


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
                                     'stream_health': "JSON NOT NULL DEFAULT '{}'",
                                     'details': "JSON NOT NULL DEFAULT '{}'"},
        'xproji_project_forecasts': {'purchase_remaining_known': "BOOLEAN NOT NULL DEFAULT 0",
                                     'time_remaining_known': "BOOLEAN NOT NULL DEFAULT 0"},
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
        # A rollback binary knows the old columns only. If it updates a payload
        # without its receipt, the next version must not trust that receipt.
        connection.exec_driver_sql("""
            CREATE TRIGGER IF NOT EXISTS xproji_invalidate_legacy_receipt
            AFTER UPDATE OF source_date, source_dates, achats, pointages, details ON xproji_project_snapshots
            WHEN NEW.stream_health = OLD.stream_health AND NEW.stream_health != '{}'
                 AND (NEW.source_date IS NOT OLD.source_date OR NEW.source_dates IS NOT OLD.source_dates
                      OR NEW.achats IS NOT OLD.achats OR NEW.pointages IS NOT OLD.pointages
                      OR NEW.details IS NOT OLD.details)
            BEGIN
                UPDATE xproji_project_snapshots SET stream_health = '{}' WHERE project_id = NEW.project_id;
            END
        """)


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


def _archived(projects) -> set[str]:
    return {project.id for project in projects if project.status == 'archived'}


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
                continue
            if new_root is not None:
                # The previous folder remains auditable, but is no longer a current source.
                row.stream_health = {
                    kind: {**(row.stream_health or {}).get(kind, {}), 'status': 'unverified',
                           'source_date': day, 'reason': 'source_folder_changed'}
                    for kind, day in _snapshot_dates(row).items()
                }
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
    return bool(WORKSHOP_SOURCES.intersection(_snapshot_dates(row)))


def snapshot_for(db: Session, project_id: str, *, include_details: bool = False) -> dict | None:
    row = db.get(ProjectSnapshot, project_id) if configured_root() else None
    if (row is not None and (include_details or _has_workshop_sources(row))
            and (row.mode == 'manual' or _current_automatic(db).get(project_id) == row.affair_code)):
        snapshot = {'source_date': row.source_date, 'source_dates': _snapshot_dates(row),
                    'stream_health': row.stream_health, 'achats': row.achats, 'pointages': row.pointages}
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
            if 'pointages' in _snapshot_dates(row) and
            (row.mode == 'manual' or automatic.get(row.project_id) == row.affair_code)}


def project_time_totals(db: Session, project_ids, *, now=None) -> dict:
    from .project_erp_read import project_time_totals as read
    return read(db, project_ids, now=now)


def project_source_health(db: Session, project_id: str, *, now=None) -> dict:
    from .project_erp_read import project_source_health as read
    return read(db, project_id, now=now)


def _current_automatic(db: Session) -> dict[str, str]:
    state = db.get_one(ImportState, 1)
    manual = dict(db.execute(select(ProjectSnapshot.project_id, ProjectSnapshot.affair_code)
                             .where(ProjectSnapshot.mode == 'manual')).tuples().all())
    return _automatic(_projects(db), manual, state.excluded_project_ids)


def _result(status: str, message: str = '', source_date: str | None = None,
            source_dates: dict[str, str] | None = None, source_counts: dict[str, int] | None = None,
            **diagnostic) -> dict:
    counts = source_counts or {}
    return {'status': status, 'message': message, 'source_date': source_date,
            'source_dates': source_dates or {}, 'source_counts': counts,
            'finished_at': datetime.now(timezone.utc).isoformat(),
            'purchases': counts.get('achats', 0), 'entries': counts.get('pointages', 0), **diagnostic}


def notify_project_import() -> None:
    try:
        from .project_autonomy import notify_delta
        notify_delta()
    except Exception as error:
        # The durable import is already committed; reconciliation will see it.
        _LOG.info('Réveil des projets reporté (%s).', type(error).__name__)


def _publish_streams(row, payload, stream_matches, source_dates, observed_at):
    from .xproji_csv import STREAMS

    days, health, details = dict(_snapshot_dates(row) or {}), dict(row.stream_health or {}), dict(row.details or {})
    changed = False
    for kind in STREAMS:
        matched = stream_matches[kind].get(row.project_id)
        day = source_dates[kind]
        if matched is None:
            # Exports are global. An absent affair is not a certified zero and
            # never erases a previous, project-scoped, accepted snapshot.
            missing = {'status': 'stale' if kind in days else 'missing',
                       'reason': 'affair_not_in_export', 'source_date': days.get(kind),
                       'observed_source_date': day, 'seen_rows': 0}
            previous = health.get(kind, {})
            if any(previous.get(key) != value for key, value in missing.items()):
                health[kind] = {**previous, **missing, 'observed_at': observed_at}
                changed = True
            continue
        records = payload[kind]
        identity = [kind, day, matched, records]
        fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False,
                                                separators=(',', ':')).encode()).hexdigest()
        if (health.get(kind, {}).get('fingerprint') == fingerprint
                and health[kind].get('status') in {'current', 'empty'}):
            continue  # Replay is not a new business observation.
        changed = True
        days[kind] = day
        health[kind] = {
            'status': 'current' if records else 'empty',
            'reason': None if records else 'no_actual_entries',
            'source_date': day, 'observed_at': observed_at, 'rows': len(records),
            'generation': uuid4().hex, 'fingerprint': fingerprint, **matched,
        }
        if kind in WORKSHOP_SOURCES:
            setattr(row, kind, records)
        else:
            details[kind] = records
    row.source_dates, row.stream_health, row.details = days, health, details
    row.source_date = min(days.values(), default=None)
    return changed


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
        projects = _projects(db)
        archived = _archived(projects)
        manual = _manual(rows)
        # A scheduled run never refreshes an archived ERP project, even when it
        # still carries an explicit XProji association. A manual run keeps its
        # operator-driven meaning and is not filtered.
        selected = manual if due is None else {project_id: code for project_id, code in manual.items()
                                               if project_id not in archived}
        # Archived codes still reserve their affair base for ambiguity checks.
        automatic = _automatic(projects, manual, state.excluded_project_ids)
        selections = selected | automatic
        obsolete = [row for project_id, row in rows.items()
                    if row.mode == 'automatic' and automatic.get(project_id) != row.affair_code
                    and not (due is not None and project_id in archived)]
        for row in obsolete:
            db.delete(row)
        if not selections:
            result = _result('empty', 'Aucun projet actif éligible ni projet ajouté manuellement.',
                             reason='no_project', scheduled_for=due_key)
            last = state.last_run or {}
            if due is None or last.get('reason') != 'no_project' or last.get('scheduled_for') != due_key:
                state.last_run = result
                db.commit()
            elif obsolete:
                db.commit()
            return result if due is None else None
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

    from .xproji_csv import ExportIssue, read_snapshot

    source_dates, stream_matches, source_hashes = {}, {}, {}
    try:
        matched: set[str] = set()
        source_date, data = read_snapshot(root, selections, matched=matched, source_dates=source_dates,
                                         stream_matches=stream_matches, source_hashes=source_hashes,
                                         not_after=now.astimezone(PARIS).date().isoformat())
        if due and source_date < due.astimezone(PARIS).date().isoformat():
            data = None
            result = _result('failed', 'Les huit exports XProji du jour ne sont pas encore disponibles.',
                             source_dates=source_dates, reason='older_sources', scheduled_for=due_key)
        else:
            counts = {kind: sum(len(row[kind]) for row in data.values()) for kind in source_dates}
            result = _result('success', source_date=source_date, source_dates=source_dates, source_counts=counts,
                             matched_projects=len(matched), unmatched_projects=len(selections) - len(matched),
                             source_hashes=source_hashes, scheduled_for=due_key)
    except (OSError, ValueError, csv.Error) as error:
        data = None
        issue = {'failed_stream': error.kind, 'reason': error.reason} if isinstance(error, ExportIssue) else {}
        result = _result('failed', 'Vérifiez la présence et le format des huit exports XProji datés.',
                         scheduled_for=due_key, **issue)

    changed = False
    with SessionLocal() as db:
        state = _lock_state(db)
        if state.lease_id != lease_id:
            return _result('busy', 'Un autre import a repris le traitement.')
        state.lease_id = state.lease_until = ''
        rows = _snapshots(db)
        projects = _projects(db)
        archived_now = _archived(projects)
        manual_now = _manual(rows)
        automatic_now = _automatic(projects, manual_now, state.excluded_project_ids)
        if due is None:
            expected_automatic = automatic
        else:
            # Archiving during the run is expected: revalidate the status under
            # the lock and only drop the newly archived projects from publication.
            newly_archived = archived_now - archived
            expected_automatic = {project_id: code for project_id, code in automatic.items()
                                  if project_id not in newly_archived}
        if state.revision != revision or manual_now != manual or automatic_now != expected_automatic:
            db.commit()
            return _result('cancelled', 'La sélection a changé pendant l’import. Relancez l’import.')
        if due is not None and data is not None:
            skipped = sorted(archived_now.intersection(data))
            if skipped:
                data = {project_id: payload for project_id, payload in data.items()
                        if project_id not in archived_now}
                counts = {kind: sum(len(row[kind]) for row in data.values())
                          for kind in result['source_dates']}
                result.update(source_counts=counts, purchases=counts.get('achats', 0),
                              entries=counts.get('pointages', 0), archived_skipped=len(skipped))
        if data is not None:
            if any(source_dates[kind] < previous_day for key in data if key in rows
                   for kind, previous_day in _snapshot_dates(rows[key]).items() if kind in source_dates):
                result = _result('failed', 'Un export est antérieur aux données affichées.',
                                 reason='older_than_published', scheduled_for=due_key)
            else:
                for project_id, payload in data.items():
                    row = rows.get(project_id)
                    if row is None:
                        if project_id not in matched:  # no snapshot is not the same as an empty one
                            continue
                        row = ProjectSnapshot(project_id=project_id, affair_code=selections[project_id], mode='automatic',
                                              source_dates={}, stream_health={}, details={})
                        db.add(row)
                    changed = _publish_streams(row, payload, stream_matches, source_dates, result['finished_at']) or changed
                if due is not None:
                    state.due_done = True
        state.last_run = result
        db.commit()
    if changed:
        notify_project_import()
    return result
