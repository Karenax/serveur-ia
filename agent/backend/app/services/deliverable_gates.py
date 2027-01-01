"""Milestone readiness from explicit associations and current human visa evidence."""
from fastapi import HTTPException
from sqlalchemy import and_, inspect, or_

from ..models import Deliverable
from ..project_deliverable_models import (
    DELIVERABLE_TABLES, DeliverableChecklistItem, DeliverableMilestone, DeliverablePlan,
)
from . import project_deliverables as commands
from .planning_revision import revision
from .project_identity import _project


def milestone_gates(db, project_id, milestone_id):
    _project(db, project_id)
    commands._milestone(db, project_id, milestone_id)
    present = set(inspect(db.connection()).get_table_names())
    required = {table.name for table in DELIVERABLE_TABLES}
    if not present.intersection(required):
        # An isolated pre-L3 domain remains usable; real startup explicitly
        # installs L3 before exposing the new HTTP routes.
        return {'milestone_id': milestone_id, 'revision': revision(db, project_id), 'checks': [],
                'blocking_checks': [], 'can_validate': True}
    if not required <= present:
        raise HTTPException(409, 'Schéma de livrables incomplet : vérifier la migration L3')
    check = DeliverableChecklistItem
    links = db.query(DeliverableMilestone.deliverable_id).filter_by(project_id=project_id, milestone_id=milestone_id, active=True)
    query = db.query(check, Deliverable).join(Deliverable, Deliverable.id == check.deliverable_id).join(
        DeliverablePlan, DeliverablePlan.deliverable_id == Deliverable.id).filter(
        check.project_id == project_id, Deliverable.project_id == project_id, DeliverablePlan.project_id == project_id,
        DeliverablePlan.active.is_(True), check.active.is_(True), check.is_gate.is_(True),
        or_(check.milestone_id == milestone_id, and_(check.milestone_id.is_(None), check.deliverable_id.in_(links))))
    rows = query.order_by(Deliverable.title, check.position, check.id).all()
    if rows:
        from .project_deliverable_archive_store import require_schema
        require_schema(db)
    latest, file_errors = {}, {}
    values = []
    for item, owner in rows:
        if owner.id not in latest:
            latest[owner.id] = commands._latest(db, owner)
            if latest[owner.id]:
                try:
                    commands._verify_file(db, latest[owner.id])
                except HTTPException as exc:
                    file_errors[owner.id] = str(exc.detail)
        version = latest[owner.id]
        reason = None
        if version is None:
            reason = 'Publier une version avant le visa humain'
        elif owner.id in file_errors:
            reason = file_errors[owner.id]
        elif (not item.completed or item.completed_version_id != version.id or not item.proof.strip()
              or not item.completed_by or not item.completed_at):
            reason = 'Visa humain requis pour la dernière version'
        values.append({'id': item.id, 'label': item.label, 'deliverable_id': owner.id, 'deliverable_title': owner.title,
                       'version_id': version.id if version else None, 'ready': reason is None, 'reason': reason})
    return {'milestone_id': milestone_id, 'revision': revision(db, project_id), 'checks': values,
            'blocking_checks': [value for value in values if not value['ready']],
            'can_validate': all(value['ready'] for value in values)}
