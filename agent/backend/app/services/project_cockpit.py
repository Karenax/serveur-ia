"""Scoped ERP cockpit reads. Complete aggregates, bounded independent layers.

No mirror graph database, no implicit plan creation or migration. Commands stay
in the existing L2/L3 services. A revision fence refuses a mixed planning read.
"""
from fastapi import HTTPException
from sqlalchemy import case, func, literal, select, union_all
from sqlalchemy.orm import aliased

from ..models import CdcItem, Deliverable, Milestone, MilestoneCandidate, Project, Task
from ..project_deliverable_models import DeliverableFileVersion, DeliverableMilestone, DeliverablePlan
from ..project_identity_models import ProjectProfile
from ..project_planning_models import MilestonePlan, ProjectPlanningState, TaskPlan
from .deliverable_queries import _search
from .project_identity import _project
from .project_dashboard import PENDING_DATE_STATUSES, business_day, read_dashboards, read_date_decisions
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


def _milestones(db, project_id):
    return db.query(Milestone, MilestonePlan).outerjoin(MilestonePlan, MilestonePlan.milestone_id == Milestone.id).filter(
        Milestone.project_id == project_id, func.coalesce(MilestonePlan.active, True).is_(True))


def _assert_relations(db, project_id):
    for model, plan, key in ((Task, TaskPlan, TaskPlan.task_id), (Milestone, MilestonePlan, MilestonePlan.milestone_id),
                             (Deliverable, DeliverablePlan, DeliverablePlan.deliverable_id)):
        if db.query(model.id).join(plan, key == model.id).filter(model.project_id == project_id,
                                                               plan.project_id != project_id).first():
            raise HTTPException(409, 'Relations de cockpit incohérentes : vérifier le rattachement au projet')
    if db.query(TaskPlan.task_id).join(Task, Task.id == TaskPlan.task_id).join(
            Milestone, Milestone.id == TaskPlan.milestone_id).filter(Task.project_id == project_id,
                                                                   Milestone.project_id != project_id).first():
        raise HTTPException(409, 'Une tâche est liée à un jalon étranger')
    parent = aliased(Task)
    if db.query(TaskPlan.task_id).join(Task, Task.id == TaskPlan.task_id).join(
            parent, parent.id == TaskPlan.parent_task_id).filter(Task.project_id == project_id,
                                                               parent.project_id != project_id).first():
        raise HTTPException(409, 'Une tâche est liée à un parent étranger')
    if db.query(DeliverableMilestone.id).join(Deliverable, Deliverable.id == DeliverableMilestone.deliverable_id).join(
            Milestone, Milestone.id == DeliverableMilestone.milestone_id).filter(
            ((Deliverable.project_id == project_id) | (DeliverableMilestone.project_id == project_id)),
            ((Deliverable.project_id != project_id) | (Milestone.project_id != project_id)
             | (DeliverableMilestone.project_id != project_id))).first():
        raise HTTPException(409, 'Un livrable est lié à un jalon étranger')


def _milestone_context(db, project_id, milestone_id, unassigned):
    if milestone_id and unassigned:
        raise HTTPException(422, 'Choisir un jalon ou les éléments sans jalon')
    if milestone_id and not db.query(Milestone.id).filter_by(id=milestone_id, project_id=project_id).first():
        raise HTTPException(404, 'Jalon introuvable dans ce projet')


def structure(db, project_id, *, search='', show_past=False, offset=0, limit=50):
    _page(offset, limit, search)
    actor = _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    project = db.get(Project, project_id)
    profile = db.get(ProjectProfile, project_id)
    data = read_dashboards(db, [project])[project_id]
    tasks = data.legacy_tasks
    docs = _documents(db, project_id)
    milestones = _milestones(db, project_id)
    all_milestones = data.milestones
    preferred = data.dashboard['current_milestone']
    current = next((row for row in all_milestones if preferred and row['id'] == preferred['id']), None)
    threats = milestone_threats(db, project_id, current['id'] if current else None)
    matching = {row.id for row, _ in _search(db, milestones, search, (Milestone.title, MilestonePlan.code))}
    if search.strip():
        task_ids = _search(db, _tasks(db, project_id), search, (Task.title, TaskPlan.comment)).with_entities(TaskPlan.milestone_id)
        matching.update(row[0] for row in task_ids if row[0])
        document_ids = _search(db, docs, search, (Deliverable.title, DeliverablePlan.comment)).with_entities(Deliverable.id)
        matching.update(row[0] for row in db.query(DeliverableMilestone.milestone_id).filter(
            DeliverableMilestone.project_id == project_id, DeliverableMilestone.active.is_(True),
            DeliverableMilestone.deliverable_id.in_(document_ids)))
    visible = [row for row in all_milestones if row['id'] in matching and (show_past or not row['past'])]
    page = visible[offset:offset + limit]
    identities = [row['id'] for row in page]
    task_counts = dict(_tasks(db, project_id).with_entities(TaskPlan.milestone_id, func.count(Task.id)).filter(
        TaskPlan.milestone_id.in_(identities)).group_by(TaskPlan.milestone_id).all())
    links = DeliverableMilestone
    linked = db.query(links.milestone_id, func.count(func.distinct(links.deliverable_id))).join(
        Deliverable, Deliverable.id == links.deliverable_id).outerjoin(DeliverablePlan, DeliverablePlan.deliverable_id == Deliverable.id).filter(
        links.project_id == project_id, links.active.is_(True), links.milestone_id.in_(identities),
        func.coalesce(DeliverablePlan.active, True).is_(True)).group_by(links.milestone_id)
    doc_counts = dict(linked.all())
    for row in page:
        row['task_count'], row['deliverable_count'] = task_counts.get(row['id'], 0), doc_counts.get(row['id'], 0)
    attached = db.query(links.deliverable_id).filter_by(project_id=project_id, active=True)
    value = {'project': {'id': project.id, 'code': project.code, 'title': project.title, 'status': project.status,
        'client_name': project.client_name, 'start_date': profile.start_date if profile else '',
        'planned_end_date': profile.planned_end_date if profile else ''}, 'can_edit': actor.role != 'reader',
        'current_milestone': current, 'tasks': tasks, 'dashboard': data.dashboard, 'threats': threats,
        'progress': round(100 * tasks['done'] / tasks['total']) if tasks['total'] else 0,
        'hours': data.legacy_hours, 'deliverables_total': docs.count(),
        'milestones_total': len(all_milestones), 'items': page, 'total': len(visible), 'offset': offset, 'limit': limit,
        'unassigned_tasks': _tasks(db, project_id).filter(TaskPlan.milestone_id.is_(None)).count(),
        'unassigned_deliverables': docs.filter(~Deliverable.id.in_(attached)).count()}
    return _finish(db, project_id, start, value)


def task_page(db, project_id, *, milestone_id=None, unassigned=False, search='', offset=0, limit=25):
    _page(offset, limit, search)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    _milestone_context(db, project_id, milestone_id, unassigned)
    query = _search(db, _tasks(db, project_id), search, (Task.title, TaskPlan.comment))
    if milestone_id:
        query = query.filter(TaskPlan.milestone_id == milestone_id)
    elif unassigned:
        query = query.filter(TaskPlan.milestone_id.is_(None))
    total = query.count()
    rows = [_task(row, plan) for row, plan in query.order_by(Task.title, Task.id).offset(offset).limit(limit)]
    parents = {row.id: row.title for row in db.query(Task).filter(Task.project_id == project_id,
        Task.id.in_([row['parent_id'] for row in rows if row['parent_id']]))}
    for row in rows:
        row['parent_title'] = parents.get(row['parent_id'])
    return _finish(db, project_id, start, {'items': rows, 'total': total, 'offset': offset, 'limit': limit})


def document_page(db, project_id, *, milestone_id=None, unassigned=False, search='', offset=0, limit=25):
    _page(offset, limit, search)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    _milestone_context(db, project_id, milestone_id, unassigned)
    query = _search(db, _documents(db, project_id), search, (Deliverable.title, DeliverablePlan.comment))
    links = db.query(DeliverableMilestone.deliverable_id).filter_by(project_id=project_id, active=True)
    if milestone_id:
        query = query.filter(Deliverable.id.in_(links.filter(DeliverableMilestone.milestone_id == milestone_id)))
    elif unassigned:
        query = query.filter(~Deliverable.id.in_(links))
    total = query.count()
    values = [{'id': row.id, 'title': row.title, 'status': row.status,
               'document_status': plan.document_status if plan else 'draft'}
              for row, plan in query.order_by(Deliverable.title, Deliverable.id).offset(offset).limit(limit)]
    selected = {row['id'] for row in values}
    milestone_ids = {}
    for link in db.query(DeliverableMilestone).filter_by(project_id=project_id, active=True).filter(
            DeliverableMilestone.deliverable_id.in_(selected)).order_by(DeliverableMilestone.milestone_id):
        milestone_ids.setdefault(link.deliverable_id, []).append(link.milestone_id)
    latest_versions = {}
    for version in db.query(DeliverableFileVersion).filter(
            DeliverableFileVersion.project_id == project_id,
            DeliverableFileVersion.deliverable_id.in_(selected)).order_by(
            DeliverableFileVersion.deliverable_id, DeliverableFileVersion.number.desc()):
        latest_versions.setdefault(version.deliverable_id, version.id)
    for row in values:
        row['milestone_ids'] = milestone_ids.get(row['id'], [])
        row['latest_version_id'] = latest_versions.get(row['id'])
    return _finish(db, project_id, start, {'items': values, 'total': total, 'offset': offset, 'limit': limit})


def _alert_statements(db, project_id, today):
    active_tasks = func.coalesce(TaskPlan.active, True).is_(True)
    active_milestones = func.coalesce(MilestonePlan.active, True).is_(True)
    active_docs = func.coalesce(DeliverablePlan.active, True).is_(True)
    statements = []

    def entry(entry_kind, entity, model, condition, severity, due, joins=(), milestone=None):
        statement = select(literal(entry_kind).label('kind'), literal(entity).label('entity_kind'), model.id.label('id'),
                           model.title.label('title'), literal(severity).label('severity'), due.label('due_date'),
                           (milestone if milestone is not None else literal(None)).label('milestone_id'))
        for other, on in joins:
            statement = statement.outerjoin(other, on)
        statements.append((entry_kind, statement.where(model.project_id == project_id, condition)))

    entry('overdue', 'task', Task, active_tasks & Task.status.notin_(['done', 'cancelled']) & (Task.due_date != '')
          & (Task.due_date < today), 'high', Task.due_date, [(TaskPlan, TaskPlan.task_id == Task.id)],
          TaskPlan.milestone_id)
    entry('blocked', 'task', Task, active_tasks & (Task.status == 'blocked'), 'high', Task.due_date,
          [(TaskPlan, TaskPlan.task_id == Task.id)], TaskPlan.milestone_id)
    forecast = func.coalesce(func.nullif(Milestone.forecast_date, ''), func.nullif(Milestone.contractual_date, ''), Milestone.due_date)
    entry('overdue', 'milestone', Milestone, active_milestones & (Milestone.actual_date == '') & (forecast != '')
          & (forecast < today) & func.coalesce(MilestonePlan.workflow_status, 'pending').notin_(['validated', 'skipped']),
          'high', forecast, [(MilestonePlan, MilestonePlan.milestone_id == Milestone.id)], Milestone.id)
    entry('blocked', 'milestone', Milestone, active_milestones & (MilestonePlan.workflow_status == 'blocked'),
          'high', forecast, [(MilestonePlan, MilestonePlan.milestone_id == Milestone.id)], Milestone.id)
    entry('document_review', 'deliverable', Deliverable, active_docs & DeliverablePlan.document_status.in_(['to_verify', 'to_revise']),
          'normal', literal(''), [(DeliverablePlan, DeliverablePlan.deliverable_id == Deliverable.id)])
    candidate_ids = [candidate['id'] for _, candidate in read_date_decisions(db, [project_id])]
    if candidate_ids:
        entry('date_proposal', 'candidate', MilestoneCandidate,
              MilestoneCandidate.status.in_(PENDING_DATE_STATUSES) & MilestoneCandidate.id.in_(candidate_ids), 'normal', literal(''))
    entry('cdc_review', 'cdc', CdcItem, CdcItem.knowledge_status.notin_(['confirmed', 'rejected', 'superseded']),
          'normal', literal(''))
    entry('open_point', 'cdc', CdcItem, (CdcItem.kind == 'open_point') & CdcItem.knowledge_status.notin_(['rejected', 'superseded']),
          'normal', literal(''))
    return statements


def milestone_threats(db, project_id, milestone_id, limit=4):
    """Points liés au jalon par une relation établie (tâche, jalon), sans pagination."""
    if not milestone_id:
        return {'total': 0, 'items': []}
    combined = union_all(*[statement for _, statement in _alert_statements(db, project_id, business_day())]).subquery()
    linked = combined.c.milestone_id == milestone_id
    total = db.scalar(select(func.count()).select_from(combined).where(linked)) or 0
    rows = db.execute(select(combined).where(linked).order_by(
        case((combined.c.severity == 'high', 0), else_=1), combined.c.due_date,
        combined.c.entity_kind, combined.c.title, combined.c.id).limit(limit)).mappings()
    return {'total': total, 'items': [dict(row) for row in rows]}


def alerts(db, project_id, *, kind=None, milestone_id=None, offset=0, limit=25):
    _page(offset, limit)
    _project(db, project_id)
    start = _revision(db, project_id)
    _assert_relations(db, project_id)
    if milestone_id and not db.query(Milestone.id).filter_by(id=milestone_id, project_id=project_id).first():
        raise HTTPException(404, 'Jalon introuvable dans ce projet')
    statements = _alert_statements(db, project_id, business_day())
    if kind:
        statements = [statement for entry_kind, statement in statements if entry_kind == kind]
    else:
        statements = [statement for _, statement in statements]
    if not statements:
        return _finish(db, project_id, start, {'items': [], 'total': 0, 'offset': offset, 'limit': limit})
    combined = union_all(*statements).subquery()
    conditions = []
    if milestone_id:
        conditions.append(combined.c.milestone_id == milestone_id)
    if kind in {'overdue', 'blocked'} and not milestone_id:
        conditions.append(combined.c.entity_kind == 'task')
    total = db.scalar(select(func.count()).select_from(combined).where(*conditions))
    rows = db.execute(select(combined).where(*conditions).order_by(case((combined.c.severity == 'high', 0), else_=1),
         combined.c.due_date, combined.c.entity_kind, combined.c.title, combined.c.id, combined.c.kind)
         .offset(offset).limit(limit)).mappings()
    return _finish(db, project_id, start, {'items': [dict(row) for row in rows], 'total': total,
                                         'offset': offset, 'limit': limit})
