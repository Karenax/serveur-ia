"""Project-scoped observations and input selection shared by ERP read models.

An absent affair, an unqualified legacy import, and an attested zero are
different. Selecting a source does not certify its budget or accounting fields.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import defer

from app.db_support import utc_iso
from ..models import Project, SageAchat, SageBatch, SagePointage, TimeEntry
from .project_operator import require_project_access
from .work_hours import column_key, day_value, decimal_amount, duration_summary, sage_time_fields
from . import xproji
from .xproji_csv import STREAMS, base_code
from .xproji_schedule import PARIS, latest_due


SAGE_MODELS = {'achats': SageAchat, 'pointages': SagePointage}


def _documents(raw):
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw or '{}')
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _age(value, expected_day, today):
    stamp = value.get('source_date')
    if stamp and (not day_value(stamp) or stamp > today):
        return {**value, 'status': 'invalid', 'reason': 'invalid_source_date', 'complete': False, 'available': False}
    if value['status'] in {'current', 'empty'} and stamp and stamp < expected_day:
        return {**value, 'status': 'stale', 'reason': 'older_than_expected'}
    return value


def _health(source, status='missing', reason='no_import', **details):
    return {'source': source, 'status': status, 'reason': reason, 'source_date': None, 'observed_at': None,
            'rows': None, 'generation': None, 'available': False, 'complete': False, **details}


def _select_source(preferred, alternate):
    """Use one source for each stream. Only a proven newer fallback displaces good history."""
    if not alternate['available']:
        return preferred if preferred['status'] != 'missing' or alternate['status'] == 'missing' else alternate
    if not preferred['available']:
        return alternate
    if not preferred['complete'] and alternate['complete']:
        return alternate
    if (alternate['complete'] and alternate['source_date'] and
            (not preferred['source_date'] or alternate['source_date'] > preferred['source_date'])):
        return alternate
    return preferred


class ProjectImports:
    """One bounded batch of scoped read inputs. Does not read the export folder."""

    def __init__(self, db, project_ids, streams=STREAMS, *, now=None):
        self.db = db
        ids = tuple(dict.fromkeys(project_ids))
        for project_id in ids:
            require_project_access(project_id)
        if ids:
            connection = db.connection()
            if connection.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
                # sqlite3 can leave SELECT in legacy autocommit. Pin a read
                # transaction so health/count/details represent the same import.
                connection.exec_driver_sql("BEGIN")
        self.projects = {row.id: row for row in db.scalars(select(Project).where(Project.id.in_(ids)))} if ids else {}
        if set(ids) != self.projects.keys():
            raise HTTPException(404, "Projet introuvable")

        now = now or datetime.now(timezone.utc)
        now = now.replace(tzinfo=PARIS) if now.tzinfo is None else now
        today = now.astimezone(PARIS).date().isoformat()
        expected_day = latest_due(now).date().isoformat()
        streams = tuple(streams)
        self.snapshots = {}
        self.forecast_revisions = {}
        self.health = {pid: {} for pid in ids}
        self.sage_batches = {kind: {} for kind in SAGE_MODELS}
        self.sage_codes = {}
        if not ids:
            return

        catalogue = xproji._projects(db)
        exact_counts = Counter(row.code.strip().casefold() for row in catalogue)
        sage_codes = {pid: row.code.strip().casefold() for pid, row in self.projects.items()
                      if row.code.strip() and exact_counts[row.code.strip().casefold()] == 1}
        self.sage_codes = sage_codes

        state = None
        auto, manual, base_counts, reserved = {}, {}, Counter(), set()
        if xproji.configured_root() is not None:
            state = db.get(xproji.ImportState, 1)
            if state is not None:
                manual = dict(db.execute(select(xproji.ProjectSnapshot.project_id, xproji.ProjectSnapshot.affair_code)
                                         .where(xproji.ProjectSnapshot.mode == 'manual')).all())
                reserved = {base_code(code) for code in manual.values()}
                base_counts.update(base_code(row.code) for row in catalogue)
                auto = xproji._automatic(catalogue, manual, state.excluded_project_ids)
                allowed = {pid: code for pid, code in (auto | manual).items() if pid in self.projects}
                for row in db.scalars(select(xproji.ProjectSnapshot)
                                      .options(defer(xproji.ProjectSnapshot.achats), defer(xproji.ProjectSnapshot.pointages))
                                      .where(xproji.ProjectSnapshot.project_id.in_(allowed))):
                    if allowed[row.project_id] == row.affair_code:
                        self.snapshots[row.project_id] = row
                self.forecast_revisions = dict(db.execute(
                    select(xproji.ProjectForecast.project_id, xproji.ProjectForecast.revision)
                    .where(xproji.ProjectForecast.project_id.in_(ids))).all())

        prior_sage = None
        if set(streams) & SAGE_MODELS.keys():
            prior_sage = db.scalar(select(SageBatch).where(SageBatch.status == "success")
                                   .order_by(SageBatch.finished_at.desc(), SageBatch.id.desc()).limit(1))
        meta = _documents(prior_sage.sources) if prior_sage else {}
        published = meta.get('published_batch_id') or (prior_sage.id if prior_sage else None)
        sage_sources = {item['source']: item for item in meta.get('items', [])
                        if isinstance(item, dict) and 'source' in item}

        for kind in streams:
            by_affair = defaultdict(dict)
            model = SAGE_MODELS.get(kind)
            if model is not None and sage_codes:
                code_expr = func.lower(func.trim(model.affaire))
                for code, batch_id, count in db.execute(
                    select(code_expr, model.batch_id, func.count()).where(code_expr.in_(set(sage_codes.values())))
                    .group_by(code_expr, model.batch_id)
                ):
                    by_affair[code][batch_id] = count
            for pid, project in self.projects.items():
                row = self.snapshots.get(pid)
                last = (state.last_run or {}) if state else {}
                if row is not None:
                    receipt = (row.stream_health or {}).get(kind)
                    stamp = (xproji._snapshot_dates(row) or {}).get(kind)
                    if receipt:
                        xp = _health('xproji', **receipt)
                        xp['available'] = bool(stamp)
                        xp['complete'] = receipt.get('status') in {'current', 'empty'}
                    elif stamp:
                        xp = _health('xproji', 'unverified', 'legacy_snapshot', source_date=stamp, available=True)
                    else:
                        xp = _health('xproji', reason='affair_not_in_export')
                else:
                    base = base_code(project.code)
                    is_candidate = pid in auto or pid in manual
                    collision = (state is not None and pid not in state.excluded_project_ids and
                                 project.status == 'active' and base and
                                 (base_counts[base] > 1 or base in reserved) and not is_candidate)
                    if collision:
                        xp = _health('xproji', 'ambiguous', 'ambiguous_affair_code')
                    elif is_candidate and last.get('status') == 'success':
                        xp = _health('xproji', reason='affair_not_in_export',
                                     observed_at=last.get('finished_at'),
                                     observed_source_date=(last.get('source_dates') or {}).get(kind), seen_rows=0)
                    else:
                        xp = _health('xproji', reason='not_selected' if state and not is_candidate else 'no_import')
                if state and (pid in auto or pid in manual) and last.get('status') == 'failed' and (
                    last.get('failed_stream') in {None, kind}
                ):
                    xp['last_attempt_status'] = 'failed'
                    if xp['available'] and xp['status'] in {'current', 'empty'}:
                        xp.update(status='stale', reason='last_import_failed')
                    elif xp['status'] == 'missing' and last.get('failed_stream') == kind:
                        xp.update(status=last.get('reason') or 'invalid', reason='last_import_failed')
                xp = _age(xp, expected_day, today)

                if model is None:
                    chosen = xp
                else:
                    code = sage_codes.get(pid)
                    counts = by_affair.get(code, {})
                    if not code and project.code.strip():
                        sage = _health('sage', 'ambiguous', 'ambiguous_affair_code')
                    elif len(counts) != 1:
                        sage = (_health('sage', 'ambiguous', 'multiple_batches') if counts else
                                _health('sage', reason='affair_not_in_export' if prior_sage else 'no_import'))
                    else:
                        batch, count = next(iter(counts.items()))
                        source = sage_sources.get(kind, {}) if batch == published else {}
                        stamp = source.get('source_date')
                        current = bool(stamp and source.get('sha256'))
                        sage = _health('sage', 'current' if current else 'unverified',
                                       None if current else 'unattested_export_date', source_date=stamp,
                                       observed_at=(meta.get('observed_at') or utc_iso(prior_sage.finished_at)
                                                    if batch == published and prior_sage else None),
                                       rows=count, generation=batch or None, available=True, complete=current)
                        self.sage_batches[kind][pid] = batch
                    chosen = _select_source(xp, _age(sage, expected_day, today))
                # Only expose data of this project and this source, not paths,
                # whole-file fingerprints, other codes or global batch counters.
                self.health[pid][kind] = {key: value for key, value in chosen.items() if key not in {'affair_code', 'fingerprint'}}

    def sage_payloads(self, project_id, kind):
        batch = self.sage_batches[kind].get(project_id)
        if self.health[project_id][kind]['source'] != 'sage' or project_id not in self.sage_batches[kind]:
            return []
        model = SAGE_MODELS[kind]
        code = self.sage_codes[project_id]
        rows = self.db.scalars(select(model.payload).where(
            model.batch_id == batch, func.lower(func.trim(model.affaire)) == code).order_by(model.row_number, model.id))
        return [_documents(payload) for payload in rows]

    def xproji_records(self, project_id, kind):
        receipt = self.health[project_id][kind]
        if receipt['source'] != 'xproji' or not receipt['available']:
            return None
        row = self.snapshots[project_id]
        return getattr(row, kind) if kind in SAGE_MODELS else (row.details or {}).get(kind, [])


def _pointage_fields(payload):
    by_key = {column_key(key): value for key, value in payload.items()}

    def first(keys):
        return next((by_key[key] for key in keys if by_key.get(key)), "")

    return {**sage_time_fields(payload), 'source': 'sage',
            'person': first(('nomcollab', 'nom', 'nomsalarie', 'salarie', 'employe', 'intervenant', 'collaborateur')),
            'label': first(('lot', 'tache', 'libelle', 'objet', 'description')),
            'date': day_value(first(('datepointage', 'date'))) or ''}


def time_source(db, imports, *, now=None):
    """Time detail and aggregate consumers use identical source/validation rules."""
    now = now or datetime.now(PARIS)
    today = (now.replace(tzinfo=PARIS) if now.tzinfo is None else now.astimezone(PARIS)).date().isoformat()
    ids = list(imports.projects)
    records = {pid: [] for pid in ids}
    use_xproji = [pid for pid in ids if imports.health[pid]['pointages']['source'] == 'xproji'
                  and imports.health[pid]['pointages']['available']]
    # Read JSON for the pointage stream only, in one query.
    if use_xproji:
        for pid, values in db.execute(select(xproji.ProjectSnapshot.project_id, xproji.ProjectSnapshot.pointages)
                                      .where(xproji.ProjectSnapshot.project_id.in_(use_xproji))):
            records[pid].extend({'source': 'xproji', **entry} for entry in values)
    use_sage = {code: pid for pid, code in imports.sage_codes.items()
                if imports.health[pid]['pointages']['source'] == 'sage' and imports.health[pid]['pointages']['available']}
    if use_sage:
        code_expr = func.lower(func.trim(SagePointage.affaire))
        for code, batch, payload in db.execute(
            select(code_expr, SagePointage.batch_id, SagePointage.payload).where(code_expr.in_(use_sage))
            .order_by(SagePointage.row_number, SagePointage.id)
        ):
            pid = use_sage[code]
            if batch != imports.sage_batches['pointages'][pid]:
                continue
            entry = _pointage_fields(_documents(payload))
            if not entry['planned']:
                # A future actual timestamp is not an observed hour.
                if entry['date'] and entry['date'] > today:
                    entry['hours'] = None
                records[pid].append(entry)
    if ids:
        for entry in db.scalars(select(TimeEntry).where(TimeEntry.project_id.in_(ids)).order_by(TimeEntry.id)):
            records[entry.project_id].append(
                {'source': 'manuel', 'id': entry.id, 'person': entry.person, 'date': entry.date,
                 'label': entry.label, 'hours': entry.hours})
    return records


def _possible_manual_overlap(entries):
    manual, imported = set(), set()
    for entry in entries:
        day = day_value(entry.get('date'))
        person, label = (column_key(entry.get(key)) for key in ('person', 'label'))
        hours = decimal_amount(entry.get('hours'))
        if day and person and label and hours is not None:
            (manual if entry['source'] == 'manuel' else imported).add((day, person, label, hours))
    return len(manual & imported)


def time_observation(health, entries):
    result = duration_summary(entries)
    status = {**health}
    overlap = _possible_manual_overlap(entries)
    if result['invalid_rows']:
        status.update(status='partial', reason='invalid_time_rows', complete=False)
    elif overlap:
        status.update(status='partial', reason='possible_manual_overlap', complete=False)
    if overlap:
        status['possible_manual_overlap'] = overlap  # preserve both rows; don't silently deduplicate
    if result['booked_hours'] is None and health['available'] and not result['invalid_rows']:
        if (health['source'] == 'xproji' and health['rows'] == 0) or (
            health['source'] == 'sage' and health['complete'] and (health['rows'] or 0) > 0
        ):
            result['booked_hours'] = 0.0  # matching, fully parsed rows attest no real activity
            if status['status'] == 'current':
                status.update(status='empty', reason='no_actual_entries')
    return {**result, 'source_health': status}


def project_time_totals(db, project_ids, *, now=None):
    imports = ProjectImports(db, project_ids, ('pointages',), now=now)
    rows = time_source(db, imports, now=now)
    return {pid: time_observation(imports.health[pid]['pointages'], row) for pid, row in rows.items()}


def project_source_health(db, project_id, *, now=None):
    imports = ProjectImports(db, [project_id], now=now)
    return {'source_health': imports.health[project_id],
            'forecast_revision': imports.forecast_revisions.get(project_id, 0)}
