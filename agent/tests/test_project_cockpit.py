"""Scoped cockpit reads after the project milestone feature was retired."""
import json

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from backend.app.db import get_db
from backend.app.models import CdcItem, Deliverable, Milestone, Project, SagePointage, Task, TimeEntry
from backend.app.project_deliverable_models import DeliverablePlan
from backend.app.project_planning_models import TaskPlan
from backend.app.project_planning_schemas import TaskPlanningCreate, TaskPlanningPatch
from backend.app.routers import project_cockpit as http
from backend.app.routers.portfolio_tools import planning as timeline
from backend.app.routers.projects import portfolio
from backend.app.services import project_cockpit as cockpit, project_dashboard, project_planning as commands, xproji
from backend.app.services.migration_guard import capture_baseline
from backend.app.services.project_operator import Operator, operator_context
from tests.test_project_reviews import store as review_store, transaction

store = review_store


def seed(store, *, count=6):
    factory, ids, *_ = store
    pid = ids['project']
    with transaction(factory) as db:
        tasks = [Task(project_id=pid, title=f'Étude {i:04}', status='done' if i == 0 else 'todo') for i in range(count)]
        tasks.extend([Task(project_id=pid, title='Sans plan'), Task(project_id=ids['foreign'], title='Secret')])
        db.add_all(tasks)
        db.flush()
        db.add_all([TaskPlan(task_id=t.id, project_id=pid,
                             parent_task_id=tasks[0].id if i else None, active=i != count - 1,
                             responsible_id=ids['person'] if i == 1 else None)
                    for i, t in enumerate(tasks[:count])])
        db.add_all([DeliverablePlan(deliverable_id=ids['deliverable'], project_id=pid, document_status='to_verify')])
        ids.update(tasks=[t.id for t in tasks])
    return ids


def test_structure_has_no_milestone_surface(store):
    ids = seed(store)
    with store[0]() as db:
        view = cockpit.structure(db, ids['project'])
        assert not {'current_milestone', 'threats', 'milestones_total', 'items'} & set(view)
        assert view['deadlines'] == []
        assert not {'current_milestone', 'next_deadline'} & set(view['dashboard'])
        summary = next(row for row in portfolio(db) if row['id'] == ids['project'])
        assert not {'jalon_en_cours', 'jalon_echeance'} & set(summary)
        agenda = timeline(ids['project'], db)
        assert not any(row['type'] == 'milestone' for row in agenda['entries'])


def test_task_and_document_pages_stay_scoped(store):
    ids = seed(store)
    with transaction(store[0]) as db:
        db.get(Task, ids['tasks'][1]).title = 'Vérifier 50% des écarts'
        db.get(Deliverable, ids['deliverable']).title = 'État réseau'
    with store[0]() as db, operator_context(Operator('scoped', 'reader', frozenset({ids['project']}))):
        assert cockpit.task_page(db, ids['project'], search='verifier 50%')['total'] == 1
        assert cockpit.document_page(db, ids['project'], search='etat')['total'] == 1
        assert cockpit.document_page(db, ids['project'], search='absent')['total'] == 0
        assert not any(row['title'] == 'Secret' for row in cockpit.task_page(db, ids['project'])['items'])
        assert next(row for row in cockpit.task_page(db, ids['project'])['items']
                    if row['id'] == ids['tasks'][1])['parent_title'] == 'Étude 0000'


def test_root_deadlines_rank_every_task_and_show_the_effective_date(store):
    ids = seed(store)
    pid = ids['project']
    with transaction(store[0]) as db:
        # More dated tasks than any first alphabetical page, all later.
        bulk = [Task(project_id=pid, title=f'Aaa {index:02}', due_date=f'2027-06-{index % 28 + 1:02}')
                for index in range(60)]
        due = Task(project_id=pid, title='Zzz due', due_date='2026-11-10')
        planned = Task(project_id=pid, title='Zzz plan', due_date='')
        later = Task(project_id=pid, title='Zzz later', due_date='2026-11-30')
        done = Task(project_id=pid, title='Zzz done', status='done', due_date='2026-11-01')
        inactive = Task(project_id=pid, title='Zzz inactive', due_date='2026-11-05')
        cancelled = Task(project_id=pid, title='Zzz cancelled', status='cancelled', due_date='2026-11-02')
        foreign = Task(project_id=ids['foreign'], title='Zzz foreign', due_date='2026-01-01')
        db.add_all([*bulk, due, planned, later, done, inactive, cancelled, foreign])
        db.flush()
        db.add_all([TaskPlan(task_id=row.id, project_id=pid) for row in bulk])
        db.add_all([TaskPlan(task_id=due.id, project_id=pid),
                    TaskPlan(task_id=planned.id, project_id=pid, end_date='2026-11-20', responsible_id=ids['person']),
                    TaskPlan(task_id=later.id, project_id=pid),
                    TaskPlan(task_id=done.id, project_id=pid),
                    TaskPlan(task_id=inactive.id, project_id=pid, active=False),
                    TaskPlan(task_id=cancelled.id, project_id=pid),
                    TaskPlan(task_id=foreign.id, project_id=ids['foreign'])])
        ids.update(due=due.id, planned=planned.id, later=later.id, foreign_task=foreign.id)
    with store[0]() as db:
        deadlines = cockpit.structure(db, pid)['deadlines']
        assert [row['id'] for row in deadlines] == [ids['due'], ids['planned'], ids['later']]
        assert [row['end_date'] for row in deadlines] == ['2026-11-10', '2026-11-20', '2026-11-30']
        assert [row['responsible'] for row in deadlines] == [None, 'Alice Recette', None]
        assert ids['foreign_task'] not in [row['id'] for row in deadlines]
        assert cockpit.structure(db, pid)['deadlines'][0]['title'] == 'Zzz due'


@pytest.mark.parametrize('estimated,reestimated', [(0, None), (24, None), (24, 7)])
def test_hours_and_task_progress_match_portfolio_and_timeline(store, estimated, reestimated):
    ids = seed(store)
    with transaction(store[0]) as db:
        project = db.get(Project, ids['project'])
        project.tdao_budget_h, project.remaining_hours = 30, reestimated
        db.add_all([TimeEntry(project_id=project.id, person='Recette', hours=4),
            SagePointage(batch_id='fictitious', affaire='  l4-0001  ', payload=json.dumps({'Heures': '3,5'})),
            SagePointage(batch_id='fictitious', affaire='L4-0002', payload=json.dumps({'Heures': '100'})),
            CdcItem(project_id=project.id, kind='function', title='Fonction', source_quote='Preuve', estimated_hours=estimated),
            CdcItem(project_id=project.id, kind='function', title='Rejet', source_quote='Preuve', estimated_hours=1000, knowledge_status='rejected')])
    with store[0]() as db:
        view = cockpit.structure(db, ids['project'])
        row = next(r for r in portfolio(db) if r['id'] == ids['project'])
        agenda = timeline(ids['project'], db)
        assert view['hours']['initial_hours'] == row['initial_hours'] == agenda['budget_hours'] == (estimated or 30)
        assert view['hours']['consumed_hours'] == row['consumed_hours'] == agenda['consumed_hours'] == 7.5
        assert view['hours']['raf'] == row['raf'] == agenda['remaining_hours']
        assert view['progress'] == row['avancement']
        assert not {'hourly_rate', 'margin_pct', 'sales'} & set(view['project'])


def test_batched_dashboard_keeps_clocks_without_milestones(store, monkeypatch):
    ids = seed(store)
    pid = ids['project']
    def time_totals(db, project_ids):
        assert project_ids == [pid]  # No unrelated project is handed to the adapter.
        return {pid: {'booked_hours': 80, 'validated_hours': 78, 'provisional_hours': 2,
                      'source_health': {'source': 'xproji', 'status': 'current', 'source_date': '2026-12-11'}}}
    monkeypatch.setattr(xproji, 'project_time_totals', time_totals, raising=False)
    monkeypatch.setattr(project_dashboard, 'business_day', lambda: '2026-12-12')
    with transaction(store[0]) as db:
        db.get(Project, pid).tdao_budget_h = 100
        db.get(Task, ids['tasks'][1]).status = 'done'
        db.get(Task, ids['tasks'][2]).due_date = '2026-12-01'
    with store[0]() as db, operator_context(Operator('scoped', 'reader', frozenset({pid}))):
        dashboard = cockpit.structure(db, pid)['dashboard']
        assert dashboard == project_dashboard.read_dashboard(db, pid) == timeline(pid, db)['dashboard']
        assert dashboard['hours']['consumed'] == 80 and dashboard['hours']['balance'] == 20
        assert dashboard['hours']['source_health']['source_date'] == '2026-12-11'
        with pytest.raises(HTTPException) as error:
            project_dashboard.read_dashboard(db, ids['foreign'])
        assert error.value.status_code == 404


def test_dashboard_missing_and_attested_empty_are_different(store, monkeypatch):
    factory, ids, *_ = store
    def totals(db, project_ids):
        return {ids['project']: {'booked_hours': None, 'source_health': {'source': 'xproji', 'status': 'missing', 'source_date': None}},
                ids['foreign']: {'booked_hours': 0, 'source_health': {'source': 'xproji', 'status': 'empty', 'source_date': '2026-12-11'}}}
    monkeypatch.setattr(xproji, 'project_time_totals', totals, raising=False)
    with factory() as db:
        by_id = {row['id']: row['dashboard'] for row in portfolio(db)}
        assert by_id[ids['project']]['hours']['consumed'] is None and by_id[ids['project']]['hours']['balance'] is None
        assert by_id[ids['foreign']]['hours']['consumed'] == 0
        assert by_id[ids['project']]['progress'] is None
        for row in by_id.values():
            assert row['hours']['budget'] is None
            assert row['hours']['remaining'] is None


def test_cockpit_alerts_never_propose_milestone_dates(store):
    ids = seed(store)
    with transaction(store[0]) as db:
        db.get(Task, ids['tasks'][1]).status = 'blocked'
        db.get(Task, ids['tasks'][1]).due_date = '2000-01-01'
        db.add(CdcItem(project_id=ids['project'], kind='open_point', title='Question', source_quote='Preuve'))
    with store[0]() as db:
        items = cockpit.alerts(db, ids['project'], limit=50)['items']
        assert 'date_proposal' not in {row['kind'] for row in items}
        assert 'milestone' not in {row['entity_kind'] for row in items}
        assert cockpit.alerts(db, ids['project'], kind='open_point')['total'] == 1


def test_cdc_alerts_are_open_contradictions_and_open_points_only(store):
    from backend.app.routers import operations

    ids = seed(store)
    with transaction(store[0]) as db:
        db.add_all([
            CdcItem(project_id=ids['project'], kind='requirement', title='Candidat coûteux', source_quote='Preuve',
                    estimated_hours=500),
            CdcItem(project_id=ids['project'], kind='open_point', title='Question ouverte', source_quote='Preuve'),
            CdcItem(project_id=ids['project'], kind='open_point', title='Question tranchée', source_quote='Preuve',
                    knowledge_status='confirmed'),
            CdcItem(project_id=ids['project'], kind='open_point', title='Question écartée', source_quote='Preuve',
                    knowledge_status='rejected'),
            CdcItem(project_id=ids['project'], kind='requirement', title='Contradiction ouverte', source_quote='Preuve',
                    knowledge_status='contradictory'),
            CdcItem(project_id=ids['project'], kind='requirement', title='Contradiction levée', source_quote='Preuve',
                    knowledge_status='rejected'),
            CdcItem(project_id=ids['foreign'], kind='open_point', title='Question étrangère', source_quote='Preuve')])
    with store[0]() as db, operator_context(Operator('scoped', 'reader', frozenset({ids['project']}))):
        items = cockpit.alerts(db, ids['project'])['items']
        assert sorted(row['title'] for row in items if row['kind'] == 'cdc_review') == ['Contradiction ouverte']
        assert sorted(row['title'] for row in items if row['kind'] == 'open_point') == ['Question ouverte']
        rows = operations.actions(db=db)['actions']
        assert not any(row['title'].startswith('Exigences CDC') for row in rows)
        cdc_rows = {row['kind']: row for row in rows if row['kind'] in {'cdc_review', 'open_point'}}
        assert cdc_rows['cdc_review']['count'] == 1 and cdc_rows['cdc_review']['tab'] == 'cdc'
        assert cdc_rows['open_point']['count'] == 1 and cdc_rows['open_point']['tab'] == 'cdc'
        counts = next(row for row in portfolio(db) if row['id'] == ids['project'])
        assert (counts['unconfirmed'], counts['open_points'], counts['contradictions'], counts['corrections']) == (3, 1, 1, 2)


def test_actions_never_publish_milestone_deadlines(store):
    from backend.app.routers import operations

    ids = seed(store)
    with transaction(store[0]) as db:
        db.add(Milestone(project_id=ids['project'], title='Visa client', due_date='2000-01-01'))
    with store[0]() as db, operator_context(Operator('scoped', 'reader', frozenset({ids['project']}))):
        rows = operations.actions(db=db)['actions']
        assert not any(row['tab'] == 'milestones' or row['kind'] == 'milestone' for row in rows)
        assert not any(row['title'] == 'Visa client' for row in rows)


def test_existing_task_commands_refresh_cockpit_and_revision(store):
    ids = seed(store)
    with transaction(store[0]) as db:
        created = commands.create_task(db, ids['project'], TaskPlanningCreate(expected_revision=0,
            title='Créée après retrait', planned_hours=3))
    with store[0]() as db:
        view = cockpit.structure(db, ids['project'])
        assert view['revision'] == created['revision'] == 1
        assert cockpit.task_page(db, ids['project'], search='créée')['items'][0]['id'] == created['task']['id']
    with transaction(store[0]) as db:
        commands.patch_task(db, ids['project'], created['task']['id'], TaskPlanningPatch(expected_revision=1, status='done'))
    with store[0]() as db:
        with pytest.raises(HTTPException) as exc:
            commands.patch_task(db, ids['project'], created['task']['id'], TaskPlanningPatch(expected_revision=1, title='Périmée'))
        assert exc.value.status_code == 409


@pytest.mark.parametrize('corruption', ['task_project', 'task_parent'])
def test_inconsistent_relations_refused_on_all_branches(store, corruption):
    ids = seed(store)
    with transaction(store[0]) as db:
        plan = db.get(TaskPlan, ids['tasks'][1])
        if corruption == 'task_project':
            plan.project_id = ids['foreign']
        else:
            plan.parent_task_id = ids['tasks'][-1]
    with store[0]() as db:
        for fn in (cockpit.structure, cockpit.task_page, cockpit.document_page, cockpit.alerts):
            with pytest.raises(HTTPException) as exc:
                fn(db, ids['project'])
            assert exc.value.status_code == 409


@pytest.mark.parametrize('fn', [cockpit.structure, cockpit.task_page, cockpit.document_page, cockpit.alerts])
def test_revision_fence_refuses_mixed_read(store, monkeypatch, fn):
    ids = seed(store)
    revisions = iter([0, 1])
    monkeypatch.setattr(cockpit, '_revision', lambda *_: next(revisions))
    with store[0]() as db, pytest.raises(HTTPException) as exc:
        fn(db, ids['project'])
    assert exc.value.status_code == 409


def test_http_reader_scope_and_invalid_pages(store):
    ids = seed(store)
    with transaction(store[0]) as db:
        db.get(Task, ids['tasks'][1]).due_date = '2026-12-15'
    app = FastAPI()
    app.include_router(http.router)
    def dependency():
        with store[0]() as db:
            yield db
    app.dependency_overrides[get_db] = dependency
    root = f"/api/v1/projects/{ids['project']}/cockpit"
    before = capture_baseline(store[2])
    with TestClient(app) as client, operator_context(Operator('reader', 'reader', frozenset([ids['project']]))):
        payload = client.get(root).json()
        assert not payload['can_edit'] and 'current_milestone' not in payload
        assert payload['deadlines'] == [{'id': ids['tasks'][1], 'title': 'Étude 0001', 'status': 'todo',
                                         'end_date': '2026-12-15', 'responsible': 'Alice Recette'}]
        assert client.get(root + '/items/tasks?limit=1').json()['total'] == 6
        assert client.get(root + '/alerts').status_code == 200
        for suffix in ('?limit=101', '?offset=-1', '?search=' + 'a' * 201):
            assert client.get(root + '/items/tasks' + suffix).status_code == 422
        assert client.get(root + '/items/unknown').status_code == 422
        assert client.get(root.replace(ids['project'], ids['foreign'])).status_code == 404
        # The retired milestone views are no longer routed.
        assert client.get(root + '/items/milestones').status_code == 422
    assert capture_baseline(store[2]) == before


def test_no_milestone_routes_are_registered():
    from app import main

    paths = {getattr(route, 'path', '') for route in main.app.routes}
    assert not any('/milestones' in path for path in paths)
    assert not any('/ganttproject' in path for path in paths)
