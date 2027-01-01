"""Scoped ERP cockpit reads. Complete aggregates, bounded independent layers.

No mirror graph database, no implicit plan creation or migration. Commands stay
in the existing L2/L3 services. A revision fence refuses a mixed planning read.
"""
from fastapi import HTTPException
from sqlalchemy import case, func, literal, select, union_all
from sqlalchemy.orm import aliased

from ..models import CdcItem, Deliverable, Project, Task
from ..project_deliverable_models import DeliverableFileVersion, DeliverablePlan
from ..project_identity_models import ProjectPerson, ProjectProfile
from ..project_planning_models import ProjectPlanningState, TaskPlan
from .deliverable_queries import _search
from .project_identity import _project
from .project_dashboard import business_day, read_dashboards
from .project_planning import _task


def _revision(db, project_id):
    return db.scalar(select(ProjectPlanningState.revision).where(ProjectPlanningState.project_id == project_id)) or 0


def _finish(db, project_id, expected, value):
    if _revision(db, project_id) != expected:
        raise HTTPException(409, 'Le projet a changé pendant le chargement ; recharger le cockpit')
    return {**value, 'revision': expected}


def _page(offset, limit, search=''):
    if not 0 <= offset <= 1000000 or not 1 <= limit <= 100 or len(search) > 200:
        raise HTTPException(422, 'Pagination ou recherche du cockpit invalide')


def _tasks(db, project_id):
    return db.query(Task, TaskPlan).outerjoin(TaskPlan, TaskPlan.task_id == Task.id).filter(
        Task.project_id == project_id, func.coalesce(TaskPlan.active, True).is_(True))


def _documents(db, project_id):
    return db.query(Deliverable, DeliverablePlan).outerjoin(DeliverablePlan, DeliverablePlan.deliverable_id == Deliverable.id).filter(
        Deliverable.project_id == project_id, func.coalesce(DeliverablePlan.active, True).is_(True))


DEADLINE_COUNT = 3


def _deadlines(db, project_id):
    """Next dated open tasks over the whole project, ranked in SQL.

    The effective date is the task's own due date, otherwise its plan end
    date. A Python slice of an alphabetical first page would miss late tasks.
    """
    end_date = func.coalesce(func.nullif(func.trim(Task.due_date), ''), TaskPlan.end_date, '')
    rows = db.query(Task.id, Task.title, Task.status, end_date.label('end_date'),
                    ProjectPerson.first_name, ProjectPerson.last_name).outerjoin(
        TaskPlan, TaskPlan.task_id == Task.id).outerjoin(
        ProjectPerson, ProjectPerson.id == TaskPlan.responsible_id).filter(
        Task.project_id == project_id, Task.status.notin_(['done', 'cancelled']),
        func.coalesce(TaskPlan.active, True).is_(True), end_date != '').order_by(
        end_date, Task.title, Task.id).limit(DEADLINE_COUNT).all()
    return [{'id': row.id, 'title': row.title, 'status': row.status, 'end_date': row.end_date,
             'responsible': ' '.join(filter(None, (row.first_name, row.last_name))) or None}
            for row in rows]


def _assert_relations(db, project_id):
    for model, plan, key in ((Task, TaskPlan, TaskPlan.task_id),
                             (Deliverable, DeliverablePlan, DeliverablePlan.deliverable_id)):
        if db.query(model.id).join(plan, key == model.id).filter(model.project_id == project_id,
                                                               plan.project_id != project_id).first():
            raise HTTPException(409, 'Relations de cockpit incohérentes : vérifier le rattachement au projet')
    parent = aliased(Task)
    if db.query(TaskPlan.task_id).join(Task, Task.id == TaskPlan.task_id).join(
            parent, parent.id == TaskPlan.parent_task_id).filter(Task.project_id == project_id,
                                                               parent.project_id != project_id).first():
        raise HTTPException(409, 'Une tâche est liée à un parent étranger')


def structure(db, project_id):
    actor = _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    project = db.get(Project, project_id)
    profile = db.get(ProjectProfile, project_id)
    data = read_dashboards(db, [project])[project_id]
    tasks = data.legacy_tasks
    docs = _documents(db, project_id)
    value = {'project': {'id': project.id, 'code': project.code, 'title': project.title, 'status': project.status,
        'client_name': project.client_name, 'start_date': profile.start_date if profile else '',
        'planned_end_date': profile.planned_end_date if profile else ''}, 'can_edit': actor.role != 'reader',
        'tasks': tasks, 'dashboard': data.dashboard,
        'progress': round(100 * tasks['done'] / tasks['total']) if tasks['total'] else 0,
        'hours': data.legacy_hours, 'deliverables_total': docs.count(),
        'deadlines': _deadlines(db, project_id)}
    return _finish(db, project_id, start, value)


def task_page(db, project_id, *, search='', offset=0, limit=25):
    _page(offset, limit, search)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    query = _search(db, _tasks(db, project_id), search, (Task.title, TaskPlan.comment))
    total = query.count()
    rows = [_task(row, plan) for row, plan in query.order_by(Task.title, Task.id).offset(offset).limit(limit)]
    parents = {row.id: row.title for row in db.query(Task).filter(Task.project_id == project_id,
        Task.id.in_([row['parent_id'] for row in rows if row['parent_id']]))}
    for row in rows:
        row['parent_title'] = parents.get(row['parent_id'])
    return _finish(db, project_id, start, {'items': rows, 'total': total, 'offset': offset, 'limit': limit})


def document_page(db, project_id, *, search='', offset=0, limit=25):
    _page(offset, limit, search)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    query = _search(db, _documents(db, project_id), search, (Deliverable.title, DeliverablePlan.comment))
    total = query.count()
    values = [{'id': row.id, 'title': row.title, 'status': row.status,
               'document_status': plan.document_status if plan else 'draft'}
              for row, plan in query.order_by(Deliverable.title, Deliverable.id).offset(offset).limit(limit)]
    selected = {row['id'] for row in values}
    latest_versions = {}
    for version in db.query(DeliverableFileVersion).filter(
            DeliverableFileVersion.project_id == project_id,
            DeliverableFileVersion.deliverable_id.in_(selected)).order_by(
            DeliverableFileVersion.deliverable_id, DeliverableFileVersion.number.desc()):
        latest_versions.setdefault(version.deliverable_id, version.id)
    for row in values:
        row['latest_version_id'] = latest_versions.get(row['id'])
    return _finish(db, project_id, start, {'items': values, 'total': total, 'offset': offset, 'limit': limit})


def _alert_statements(db, project_id, today):
    active_tasks = func.coalesce(TaskPlan.active, True).is_(True)
    active_docs = func.coalesce(DeliverablePlan.active, True).is_(True)
    statements = []

    def entry(entry_kind, entity, model, condition, severity, due, joins=()):
        statement = select(literal(entry_kind).label('kind'), literal(entity).label('entity_kind'), model.id.label('id'),
                           model.title.label('title'), literal(severity).label('severity'), due.label('due_date'))
        for other, on in joins:
            statement = statement.outerjoin(other, on)
        statements.append((entry_kind, statement.where(model.project_id == project_id, condition)))

    entry('overdue', 'task', Task, active_tasks & Task.status.notin_(['done', 'cancelled']) & (Task.due_date != '')
          & (Task.due_date < today), 'high', Task.due_date, [(TaskPlan, TaskPlan.task_id == Task.id)])
    entry('blocked', 'task', Task, active_tasks & (Task.status == 'blocked'), 'high', Task.due_date,
          [(TaskPlan, TaskPlan.task_id == Task.id)])
    entry('document_review', 'deliverable', Deliverable, active_docs & DeliverablePlan.document_status.in_(['to_verify', 'to_revise']),
          'normal', literal(''), [(DeliverablePlan, DeliverablePlan.deliverable_id == Deliverable.id)])
    entry('cdc_review', 'cdc', CdcItem, CdcItem.knowledge_status == 'contradictory', 'normal', literal(''))
    entry('open_point', 'cdc', CdcItem, (CdcItem.kind == 'open_point') & CdcItem.knowledge_status.notin_(
        ['confirmed', 'rejected', 'superseded']), 'normal', literal(''))
    return statements


def alerts(db, project_id, *, kind=None, offset=0, limit=25):
    _page(offset, limit)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    statements = _alert_statements(db, project_id, business_day())
    if kind:
        statements = [statement for entry_kind, statement in statements if entry_kind == kind]
    else:
        statements = [statement for _, statement in statements]
    if not statements:
        return _finish(db, project_id, start, {'items': [], 'total': 0, 'offset': offset, 'limit': limit})
    combined = union_all(*statements).subquery()
    total = db.scalar(select(func.count()).select_from(combined))
    rows = db.execute(select(combined).order_by(case((combined.c.severity == 'high', 0), else_=1),
         combined.c.due_date, combined.c.entity_kind, combined.c.title, combined.c.id, combined.c.kind)
         .offset(offset).limit(limit)).mappings()
    return _finish(db, project_id, start, {'items': [dict(row) for row in rows], 'total': total,
                                         'offset': offset, 'limit': limit})
