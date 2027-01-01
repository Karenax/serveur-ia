"""Publication, exact previews, task-only application, scope and preserved legacy data.

The template commands are exercised at the service boundary: they own the
transaction (callers commit/rollback) and never touch milestones.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.db_support import backup_sqlite, configure_sqlite
from backend.app.db import Base
from backend.app.models import Milestone, Project, Task
from backend.app.project_identity_models import IDENTITY_TABLES, ProjectProfile, ProjectReference
from backend.app.project_planning_models import PlanningTemplateVersion, ProjectPlanningState, TaskPlan
from backend.app.project_planning_schemas import TaskPlanningCreate, TaskPlanningPatch
from backend.app.services import planning_templates as templates, project_planning as planning
from backend.app.services.planning_revision import revision
from backend.app.services.project_operator import Operator, operator_context
from backend.app.services.project_planning_migration import install_planning_schema
from backend.app.services.project_planning_rules import TemplateDefinition, default_template


@contextmanager
def transaction(factory):
    with factory() as db:
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


class CatalogCreate(BaseModel):
    code: str
    name: str
    typology_id: str | None = None
    definition: TemplateDefinition


class CatalogPatch(BaseModel):
    expected_revision: int = 0
    name: str | None = None
    active: bool | None = None


class Publish(BaseModel):
    expected_revision: int = 0
    definition: TemplateDefinition


class Preview(BaseModel):
    expected_revision: int = 0
    start_date: str = ''
    excluded_dates: list[str] = Field(default_factory=list)
    forecast_policy: Literal['preserve', 'fill_empty', 'replace'] = 'fill_empty'
    update_tasks: bool = False


class Apply(Preview):
    expected_preview_sha256: str


@pytest.fixture
def store(tmp_path):
    path = tmp_path / 'templates.db'
    engine = create_engine(f'sqlite:///{path}', connect_args={'check_same_thread': False})
    configure_sqlite(engine)
    Base.metadata.create_all(engine, tables=[Project.__table__, Milestone.__table__, Task.__table__, *IDENTITY_TABLES])
    factory = sessionmaker(bind=engine, autoflush=False)
    with transaction(factory) as db:
        projects = [Project(code=f'TPL-{index}', title=f'Projet fictif {index}', hourly_rate=97, margin_pct=11)
                    for index in (1, 2)]
        db.add_all(projects)
        db.flush()
        milestones = [Milestone(project_id=row.id, title='FAT', contractual_date='2026-10-02') for row in projects]
        tasks = [Task(project_id=projects[0].id, title='Groupe'), Task(project_id=projects[0].id, title='Études'),
                 Task(project_id=projects[0].id, title='Contrôle'), Task(project_id=projects[1].id, title='Autre projet')]
        db.add_all([*milestones, *tasks])
        db.flush()
        ids = {'projects': [row.id for row in projects], 'milestones': [row.id for row in milestones],
               'tasks': [row.id for row in tasks]}
    backup = tmp_path / 'before-l2.db'
    install_planning_schema(engine, backup=lambda: backup_sqlite(path, backup))
    yield factory, ids
    engine.dispose()


@pytest.fixture
def template(store):
    factory, _ = store
    with transaction(factory) as db:
        return templates.create_template(db, CatalogCreate(code='STANDARD', name='Cycle standard',
                                                           definition=definition()))


def definition(tasks=None):
    value = default_template().model_dump()
    value['tasks'] = [
        {'key': 'group', 'title': 'Groupe du modèle'},
        {'key': 'design', 'title': 'Études du modèle', 'parent_key': 'group', 'milestone_code': 'pdr',
         'start_offset_workdays': 0, 'end_offset_workdays': 1, 'planned_hours': 8, 'design': True},
        {'key': 'control', 'title': 'Contrôle du modèle', 'parent_key': 'group', 'milestone_code': 'livraison',
         'start_offset_workdays': 1, 'end_offset_workdays': 2, 'planned_hours': 4, 'manufacturing': True},
    ] if tasks is None else tasks
    return TemplateDefinition.model_validate(value)


def preview(factory, project_id, version_id, revision_=0, **values):
    payload = Preview(expected_revision=revision_, start_date='2026-10-02',
                      excluded_dates=['2026-10-05'], **values)
    with factory() as db:
        return templates.preview_application(db, project_id, version_id, payload), payload


def apply(factory, project_id, version_id, inputs, view):
    payload = Apply(**inputs.model_dump(), expected_preview_sha256=view['preview_sha256'])
    with transaction(factory) as db:
        return templates.apply_template(db, project_id, version_id, payload)


def tasks_of(factory, project_id):
    with factory() as db:
        return planning.read_planning(db, project_id)['tasks']


def test_publication_freezes_versions_and_never_modifies_existing_planning(store, template):
    factory, ids = store
    initial = tasks_of(factory, ids['projects'][0])
    with transaction(factory) as db:
        first = templates.read_version(db, template['id'], template['version']['id'])
    changed = definition()
    changed.tasks[1].planned_hours = 20
    with transaction(factory) as db:
        version = templates.publish_version(db, template['id'], Publish(expected_revision=0, definition=changed))
    assert version['number'] == 2
    with transaction(factory) as db:
        assert templates.read_version(db, template['id'], first['id']) == first
    assert tasks_of(factory, ids['projects'][0]) == initial
    with pytest.raises(HTTPException) as error:
        with transaction(factory) as db:
            templates.publish_version(db, template['id'], Publish(expected_revision=0, definition=changed))
    assert error.value.status_code == 409


def test_catalog_lists_pages_searches_archives_and_keeps_versions(store, template):
    factory, ids = store
    with factory() as db:
        assert templates.list_templates(db, search='CYCLE', limit=1)['total'] == 1
        assert templates.list_templates(db, search='%')['total'] == 0
        assert templates.template_detail(db, template['id'])['latest_version']['id'] == template['version']['id']
        assert templates.list_templates(db)['can_manage'] is True
        versions = templates.versions(db, template['id'])
        assert versions['total'] == 1 and versions['items'][0]['number'] == 1
        assert templates.mapping_proposals(db, ids['projects'][0]) == {'revision': 0, 'items': []}
        with pytest.raises(HTTPException):
            templates.list_templates(db, limit=201)
    with transaction(factory) as db:
        assert templates.patch_template(db, template['id'], CatalogPatch(name='Cycle renommé'))['revision'] == 1
    with factory() as db:
        assert templates.template_detail(db, template['id'])['revision'] == 1
    with transaction(factory) as db:
        assert templates.patch_template(db, template['id'], CatalogPatch(expected_revision=1, active=False))['active'] is False
    with factory() as db:
        assert templates.list_templates(db)['total'] == 0
        assert templates.list_templates(db, include_inactive=True)['total'] == 1
        assert templates.read_version(db, template['id'], template['version']['id'])['number'] == 1


def test_preview_is_readonly_uses_workdays_and_returns_tasks_only(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    before = tasks_of(factory, project_id)
    view, _ = preview(factory, project_id, template['version']['id'])
    assert tasks_of(factory, project_id) == before
    assert 'milestones' not in view and 'milestone_map' not in view and 'milestones' not in view['changes']
    design = next(row for row in view['tasks'] if row['id'] == view['task_map']['design'])
    full = next(row for row in view['tasks'] if row['id'] == view['task_map']['group'])
    assert design['start_date'] == '2026-10-02' and design['end_date'] == '2026-10-06'
    assert full['planned_hours'] == 12 and full['end_date'] == '2026-10-07'
    assert len(view['tasks']) == len(before) + 3
    assert all(key.startswith('new-task:') for key in view['task_map'].values())
    assert view['changes']['calendar'] == {'before': [], 'after': ['2026-10-05']}


def test_application_matches_preview_exactly_preserves_manual_rows_and_does_not_duplicate(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    view, inputs = preview(factory, project_id, template['version']['id'])
    result = apply(factory, project_id, template['version']['id'], inputs, view)
    mapping = {view['task_map'][key]: value for key, value in result['task_map'].items()}
    expected = deepcopy(view['tasks'])
    for row in expected:
        for field in ('id', 'parent_id'):
            row[field] = mapping.get(row[field], row[field])
    actual = tasks_of(factory, project_id)

    def comparable(rows):
        return sorted(({key: row[key] for key in row if key != 'milestone_id'} for row in rows),
                      key=lambda row: row['id'])

    assert comparable(actual) == comparable(expected)
    with factory() as db:
        assert planning.read_planning(db, project_id)['revision'] == 1
        assert db.get(ProjectPlanningState, project_id).excluded_dates == ['2026-10-05']
        assert db.get(TaskPlan, result['task_map']['group']).planned_hours == 12
        assert all(db.get(TaskPlan, task_id) is None for task_id in ids['tasks'][:3])
        assert db.query(Milestone).filter_by(project_id=project_id).count() == 1
        assert all(row.milestone_id is None for row in db.query(TaskPlan).filter_by(project_id=project_id))
    view, inputs = preview(factory, project_id, template['version']['id'], revision_=1)
    repeated = apply(factory, project_id, template['version']['id'], inputs, view)
    assert repeated['task_map'] == result['task_map']
    with factory() as db:
        assert db.query(Task).filter_by(project_id=project_id).count() == 6


def test_apply_requires_the_exact_preview_and_stale_commands_roll_back(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    view, inputs = preview(factory, project_id, template['version']['id'])
    before = tasks_of(factory, project_id)
    with pytest.raises(HTTPException) as error:
        with transaction(factory) as db:
            templates.apply_template(db, project_id, template['version']['id'],
                                     Apply(**inputs.model_dump(), expected_preview_sha256='0' * 64))
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        with transaction(factory) as db:
            templates.apply_template(db, project_id, template['version']['id'],
                                     Apply(**{**inputs.model_dump(), 'update_tasks': True},
                                           expected_preview_sha256=view['preview_sha256']))
    assert error.value.status_code == 409
    assert tasks_of(factory, project_id) == before
    with transaction(factory) as db:
        planning.patch_task(db, project_id, ids['tasks'][1], TaskPlanningPatch(
            expected_revision=revision(db, project_id), title='Édition après aperçu'))
    edited = tasks_of(factory, project_id)
    with pytest.raises(HTTPException) as error:
        with transaction(factory) as db:
            templates.apply_template(db, project_id, template['version']['id'],
                                     Apply(**inputs.model_dump(), expected_preview_sha256=view['preview_sha256']))
    assert error.value.status_code == 409
    assert tasks_of(factory, project_id) == edited


def test_legacy_definition_keeps_its_tasks_and_publishes_no_milestone_work(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    view, inputs = preview(factory, project_id, template['version']['id'])
    applied = apply(factory, project_id, template['version']['id'], inputs, view)
    legacy = definition().model_dump()
    legacy['milestones'] = [{'code': 'pdr', 'title': 'Revue de conception'},
                            {'code': 'livraison', 'title': 'Livraison'}]
    legacy['tasks'][1]['planned_hours'] = 16
    with transaction(factory) as db:
        published = templates.publish_version(db, template['id'], Publish(
            expected_revision=0, definition=TemplateDefinition.model_validate(legacy)))
    with factory() as db:
        stored = templates.read_version(db, template['id'], published['id'])
    assert [row['code'] for row in stored['definition']['milestones']] == ['pdr', 'livraison']
    view, inputs = preview(factory, project_id, published['id'], revision_=1, update_tasks=True)
    assert 'milestones' not in view
    result = apply(factory, project_id, published['id'], inputs, view)
    assert result['task_map'] == applied['task_map']
    with factory() as db:
        assert all(row.milestone_id is None for row in db.query(TaskPlan).filter_by(project_id=project_id))
        assert db.query(Milestone).filter_by(project_id=project_id).count() == 1
        assert db.get(TaskPlan, applied['task_map']['design']).planned_hours == 16


def test_definition_without_milestones_stays_readable_and_applicable(store, template):
    factory, ids = store
    payload = {'name': 'Modèle sans jalon', 'tasks': [
        {'key': 'task', 'title': 'Tâche sans jalon', 'planned_hours': 3}]}
    stored_value = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with transaction(factory) as db:
        row = PlanningTemplateVersion(template_id=template['id'], number=2, definition=stored_value,
                                      sha256=hashlib.sha256(stored_value.encode('utf-8')).hexdigest(),
                                      actor_id='recette')
        db.add(row)
        db.flush()
        version_id = row.id
    with factory() as db:
        stored = templates.read_version(db, template['id'], version_id)
    assert 'milestones' not in stored['definition'] and stored['definition']['tasks'][0]['key'] == 'task'
    view, inputs = preview(factory, ids['projects'][0], version_id)
    assert view['task_map'] == {'task': 'new-task:task'}
    applied = apply(factory, ids['projects'][0], version_id, inputs, view)
    assert set(applied['task_map']) == {'task'} and not applied['task_map']['task'].startswith('new-task:')


def test_new_version_preserves_existing_tasks_unless_update_is_explicit(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    view, inputs = preview(factory, project_id, template['version']['id'])
    applied = apply(factory, project_id, template['version']['id'], inputs, view)
    updated = definition()
    updated.tasks[1].planned_hours = 20
    updated.tasks[1].title = 'Études révisées'
    with transaction(factory) as db:
        published = templates.publish_version(db, template['id'], Publish(expected_revision=0, definition=updated))
    view, inputs = preview(factory, project_id, published['id'], revision_=1)
    assert apply(factory, project_id, published['id'], inputs, view)['task_map'] == applied['task_map']
    with factory() as db:
        assert db.get(TaskPlan, applied['task_map']['design']).planned_hours == 8
    view, inputs = preview(factory, project_id, published['id'], revision_=2, update_tasks=True)
    apply(factory, project_id, published['id'], inputs, view)
    with factory() as db:
        assert db.get(TaskPlan, applied['task_map']['group']).planned_hours == 24
        assert db.get(Task, applied['task_map']['design']).title == 'Études révisées'


def test_removed_template_tasks_and_manual_children_are_preserved(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    view, inputs = preview(factory, project_id, template['version']['id'])
    applied = apply(factory, project_id, template['version']['id'], inputs, view)
    with transaction(factory) as db:
        manual = planning.create_task(db, project_id, TaskPlanningCreate(
            expected_revision=revision(db, project_id), title='Enfant manuel'))
        planning.patch_task(db, project_id, manual['task']['id'], TaskPlanningPatch(
            expected_revision=revision(db, project_id), parent_task_id=applied['task_map']['group'],
            planned_hours=5))
    updated = definition()
    updated.tasks = [updated.tasks[0], updated.tasks[2]]
    with transaction(factory) as db:
        published = templates.publish_version(db, template['id'], Publish(expected_revision=0, definition=updated))
    view, inputs = preview(factory, project_id, published['id'], revision_=3, update_tasks=True)
    apply(factory, project_id, published['id'], inputs, view)
    with factory() as db:
        assert db.get(TaskPlan, applied['task_map']['group']).planned_hours == 17
        assert db.get(Task, applied['task_map']['design']) is not None
        assert db.get(TaskPlan, manual['task']['id']).planned_hours == 5


def test_reader_scope_and_foreign_project_are_refused_without_writes(store, template):
    factory, ids = store
    reader = Operator('reader', 'reader', frozenset({ids['projects'][0]}))
    with operator_context(reader):
        with factory() as db:
            view = templates.preview_application(db, ids['projects'][0], template['version']['id'],
                                                 Preview(start_date='2026-10-02'))
            assert view['task_map']
            with pytest.raises(HTTPException) as error:
                templates.preview_application(db, ids['projects'][1], template['version']['id'], Preview())
            assert error.value.status_code == 404
        with pytest.raises(HTTPException) as error:
            with transaction(factory) as db:
                templates.apply_template(db, ids['projects'][0], template['version']['id'],
                                         Apply(expected_preview_sha256='0' * 64))
        assert error.value.status_code == 403
        with pytest.raises(HTTPException) as error:
            with transaction(factory) as db:
                templates.publish_version(db, template['id'], Publish(definition=definition()))
        assert error.value.status_code == 403
    with factory() as db:
        assert sorted(row.title for row in db.query(Task).filter_by(project_id=ids['projects'][0])) == [
            'Contrôle', 'Groupe', 'Études']


def test_two_concurrent_publications_create_only_one_new_immutable_version(store, template):
    factory, _ = store

    def publish(_):
        try:
            with transaction(factory) as db:
                templates.publish_version(db, template['id'], Publish(expected_revision=0, definition=definition()))
            return 201
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(publish, [1, 2])) == [201, 409]
    with factory() as db:
        assert [row.number for row in db.query(PlanningTemplateVersion).filter_by(template_id=template['id']).order_by(
            PlanningTemplateVersion.number)] == [1, 2]


def test_invalid_calendar_and_corrupted_hash_have_explicit_errors(store, template):
    factory, ids = store
    project_id = ids['projects'][0]
    for values in ({'start_date': '9999-12-31'}, {'excluded_dates': ['']},
                   {'excluded_dates': ['2026-10-05', '2026-10-05']}):
        with factory() as db:
            with pytest.raises(HTTPException) as error:
                templates.preview_application(db, project_id, template['version']['id'], Preview(**values))
        assert error.value.status_code == 422
    with transaction(factory) as db:
        row = PlanningTemplateVersion(template_id=template['id'], number=2,
                                      definition=json.dumps(definition().model_dump()),
                                      sha256='0' * 64, actor_id='recette')
        db.add(row)
        db.flush()
        invalid_id = row.id
    with factory() as db:
        with pytest.raises(HTTPException) as error:
            templates.preview_application(db, project_id, invalid_id, Preview())
    assert error.value.status_code == 409


def test_classified_template_requires_the_same_project_typology(store, template):
    factory, ids = store
    with transaction(factory) as db:
        reference = ProjectReference(kind='typology', code='AUTRE', normalized_code='autre', label='Autre')
        db.add(reference)
        db.flush()
        db.add(ProjectProfile(project_id=ids['projects'][0], typology_id=reference.id))
        typology_id = reference.id
    with transaction(factory) as db:
        classified = templates.create_template(db, CatalogCreate(
            code='SPECIAL', name='Planning spécial', typology_id=typology_id, definition=definition()))
    view, _ = preview(factory, ids['projects'][0], classified['version']['id'])
    assert view['task_map']
    with factory() as db:
        with pytest.raises(HTTPException) as error:
            templates.preview_application(db, ids['projects'][1], classified['version']['id'], Preview())
    assert error.value.status_code == 422


def test_adding_first_child_to_previous_leaf_requires_explicit_task_update(store):
    factory, ids = store
    project_id = ids['projects'][0]
    with transaction(factory) as db:
        first = templates.create_template(db, CatalogCreate(
            code='EVOLUTIF', name='Modèle évolutif', definition=definition([
                {'key': 'group', 'title': 'Travail initial', 'planned_hours': 40}])))
    view, inputs = preview(factory, project_id, first['version']['id'])
    apply(factory, project_id, first['version']['id'], inputs, view)
    with transaction(factory) as db:
        second = templates.publish_version(db, first['id'], Publish(expected_revision=0, definition=definition()))
    with factory() as db:
        with pytest.raises(HTTPException) as error:
            templates.preview_application(db, project_id, second['id'], Preview(expected_revision=1))
    assert error.value.status_code == 422
    view, inputs = preview(factory, project_id, second['id'], revision_=1, update_tasks=True)
    assert view['changes']['planned_hours_delta'] == -28
    apply(factory, project_id, second['id'], inputs, view)
    with factory() as db:
        assert planning.read_planning(db, project_id)['revision'] == 2
