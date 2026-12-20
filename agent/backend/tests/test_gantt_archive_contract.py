"""Contrat des archives Gantt : v1 sans rattachements, v2 avec groupes de jalons."""
import pytest
from fastapi import HTTPException

from backend.app.services import project_planning_archive as archive


def _section(rows, version):
    return {'format': archive.GANTT_FORMAT, 'version': version, 'tables': rows,
            'sha256': archive.gantt_sha256(rows)}


def _tables(**overrides):
    base = {'projects': [{'id': 'prj-a'}], 'tasks': [], 'milestones': []}
    base.update(overrides)
    return base


def test_export_sans_rattachement_reste_en_version_1():
    tables = _tables(
        project_planning_task_details=[
            {'task_id': 't-1', 'project_id': 'prj-a'}],
        project_planning_calendars=[],
        project_planning_task_edges=[],
        project_planning_resources=[],
        project_planning_allocations=[],
        project_planning_absences=[],
        project_planning_exchange_identities=[],
        project_planning_milestone_edges=[],
        project_planning_milestone_parents=[],
    )
    section = archive.export_gantt(tables)
    assert section['version'] == 1
    assert archive.GANTT_MILESTONE_PARENTS not in section['tables']


def test_export_avec_groupe_de_jalon_passe_en_version_2():
    parents = [{'milestone_id': 'm-1', 'project_id': 'prj-a', 'parent_task_id': 't-1'}]
    tables = _tables(
        tasks=[{'id': 't-1'}],
        milestones=[{'id': 'm-1'}],
        project_planning_task_details=[
            {'task_id': 't-1', 'project_id': 'prj-a'}],
        project_planning_calendars=[],
        project_planning_task_edges=[],
        project_planning_resources=[],
        project_planning_allocations=[],
        project_planning_absences=[],
        project_planning_exchange_identities=[],
        project_planning_milestone_edges=[],
        project_planning_milestone_parents=parents,
    )
    section = archive.export_gantt(tables)
    assert section['version'] == 2
    assert section['tables'][archive.GANTT_MILESTONE_PARENTS] == parents
    archive.validate_gantt(section, tables)


def test_rattachement_de_jalon_hors_projet_est_refuse():
    parents = [{'milestone_id': 'm-1', 'project_id': 'prj-a', 'parent_task_id': 'absent'}]
    tables = _tables(
        tasks=[{'id': 't-1'}],
        milestones=[{'id': 'm-1'}],
        project_planning_task_details=[
            {'task_id': 't-1', 'project_id': 'prj-a'}],
        project_planning_calendars=[],
        project_planning_task_edges=[],
        project_planning_resources=[],
        project_planning_allocations=[],
        project_planning_absences=[],
        project_planning_exchange_identities=[],
        project_planning_milestone_edges=[],
        project_planning_milestone_parents=parents,
    )
    section = archive.export_gantt(tables)
    with pytest.raises(HTTPException):
        archive.validate_gantt(section, tables)
