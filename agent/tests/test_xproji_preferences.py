"""Préférences XProji : chemins, matching exact, exclusions et imports automatiques."""

import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from backend.app.db import engine, SessionLocal
from backend.app.services import xproji
from backend.app.services.xproji_folder import FOLDERS


PURCHASE_HEADER = ('Affaire', 'Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande')
TIME_HEADER = ('Affaire', 'Nom collab', 'Lot', 'Date pointage', 'Durée pointage',
               'Planifié / réel', 'Pointage validé')
DAY = '2026-12-05'
DUE = datetime(2026, 12, 5, 4, 15, tzinfo=timezone.utc)


def _reset_tables():
    xproji.initialize()
    with engine.begin() as connection:
        connection.execute(text('DELETE FROM xproji_project_snapshots'))
        connection.execute(text('DELETE FROM xproji_import_state'))
    xproji.initialize()


def _export(root, folder, rows, day=DAY):
    directory = root / folder
    directory.mkdir(parents=True, exist_ok=True)
    header = PURCHASE_HEADER if folder == 'Achats' else TIME_HEADER
    path = directory / f'{folder.upper()}_XPL_{day}.csv'
    lines = [';'.join(header), *(';'.join(row) for row in rows)]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def _purchase(code):
    return (code, 'Fournisseur', 'Article', 'Confirmée', '2026-12-01')


def _time(code):
    return (code, 'Alice', 'Montage', '2026-12-04', '2', 'Réelle', 'Oui')


@pytest.fixture
def pilot(tmp_path, monkeypatch, additional_xproji_exports):
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    monkeypatch.delenv('AGENT_OPERATOR_PERSON_ID', raising=False)
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    exports = tmp_path / 'exports'
    for folder in ('Achats', 'Pointages'):
        (exports / folder).mkdir(parents=True)
    additional_xproji_exports(exports)
    monkeypatch.setenv('AGENT_XPROJI_EXPORT_ROOT', str(exports))
    _reset_tables()
    prefix = 'XT-' + tmp_path.name[:16]
    return SimpleNamespace(client=TestClient(app), tmp_path=tmp_path, root=exports, prefix=prefix)


def _create(pilot, suffix, status='active'):
    code = f'{pilot.prefix}-{suffix}'
    response = pilot.client.post('/api/v1/projects', json={'code': code, 'title': code, 'status': status})
    assert response.status_code == 201, response.text
    return code, response.json()['id']


def _put(pilot, revision, selections=(), root_path=None, excluded=None):
    payload = {'revision': revision,
               'selections': [{'project_id': project_id, 'affair_code': code}
                              for project_id, code in selections]}
    if root_path is not None:
        payload['root_path'] = root_path
    if excluded is not None:
        payload['excluded_project_ids'] = excluded
    return pilot.client.put('/api/v1/xproji', json=payload)


def _selected_ids(body, key='automatic_selections'):
    return {row['project_id'] for row in body[key]}


def test_get_defaults_and_put_changes_root(pilot):
    other = pilot.tmp_path / 'other'
    for folder in FOLDERS:
        (other / folder).mkdir(parents=True)

    view = pilot.client.get('/api/v1/xproji').json()
    assert view['enabled'] is True
    assert view['revision'] == 0
    assert view['root_path'] == os.path.normpath(str(pilot.root))
    assert view['selections'] == [] and view['excluded_project_ids'] == []

    response = _put(pilot, 0, root_path=str(other))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['revision'] == 1
    assert body['root_path'] == os.path.normpath(str(other))
    assert pilot.client.get('/api/v1/xproji').json()['root_path'] == os.path.normpath(str(other))


@pytest.mark.parametrize('kind', ['relative', 'missing', 'file'])
def test_invalid_root_is_refused_without_side_effect(pilot, kind):
    if kind == 'relative':
        value = 'exports/absent'
    elif kind == 'missing':
        value = str(pilot.tmp_path / 'absent')
    else:
        path = pilot.tmp_path / 'export.txt'
        path.write_text('x', encoding='utf-8')
        value = str(path)

    response = _put(pilot, 0, root_path=value)
    assert response.status_code == 422, response.text
    view = pilot.client.get('/api/v1/xproji').json()
    assert view['revision'] == 0
    assert view['root_path'] == os.path.normpath(str(pilot.root))


def test_active_candidates_require_exact_unique_codes(pilot):
    exact_code, exact_id = _create(pilot, 'A-100')
    longer_code, longer_id = _create(pilot, 'A-1000')
    inactive_code, inactive_id = _create(pilot, 'B-200', status='paused')
    duplicate_code, duplicate_a = _create(pilot, 'DUP-1')
    _, duplicate_b = _create(pilot, 'DUP-1')
    _export(pilot.root, 'Achats', [_purchase(exact_code), _purchase(inactive_code),
                                   _purchase(duplicate_code)])
    _export(pilot.root, 'Pointages', [_time(exact_code), _time(inactive_code),
                                      _time(duplicate_code)])

    view = pilot.client.get('/api/v1/xproji').json()
    ours = {exact_id, longer_id, inactive_id, duplicate_a, duplicate_b}
    candidates = {row['project_id']: row['affair_code'] for row in view['automatic_candidates']
                  if row['project_id'] in ours}
    assert candidates == {exact_id: exact_code.casefold(), longer_id: longer_code.casefold()}

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200, preview.text
    assert _selected_ids(preview.json()) == {exact_id}


def test_exclusion_is_durable_and_filters_the_preview(pilot):
    first_code, first_id = _create(pilot, 'A-100')
    second_code, second_id = _create(pilot, 'B-200')
    _export(pilot.root, 'Achats', [_purchase(first_code), _purchase(second_code)])
    _export(pilot.root, 'Pointages', [_time(first_code), _time(second_code)])

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200, preview.text
    assert _selected_ids(preview.json()) == {first_id, second_id}

    saved = _put(pilot, 0, excluded=[second_id])
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body['revision'] == 1
    assert body['excluded_project_ids'] == [second_id]
    assert second_id not in _selected_ids(body, 'automatic_candidates')
    assert first_id in _selected_ids(body, 'automatic_candidates')

    reloaded = pilot.client.get('/api/v1/xproji').json()
    assert reloaded['excluded_project_ids'] == [second_id]
    filtered = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert filtered.status_code == 200, filtered.text
    assert _selected_ids(filtered.json()) == {first_id}


def test_duplicate_codes_and_unknown_projects_are_refused(pilot):
    _, first_id = _create(pilot, 'A-100')
    _, second_id = _create(pilot, 'B-200')

    duplicate = _put(pilot, 0, selections=[(first_id, 'X-1'), (second_id, 'x-1 ')])
    assert duplicate.status_code == 422, duplicate.text
    unknown = _put(pilot, 0, selections=[(first_id, 'X-2'), ('missing', 'X-3')])
    assert unknown.status_code == 422, unknown.text
    conflict = _put(pilot, 0, selections=[(first_id, 'X-4')], excluded=[first_id])
    assert conflict.status_code == 422, conflict.text

    view = pilot.client.get('/api/v1/xproji').json()
    assert view['revision'] == 0
    assert view['selections'] == [] and view['excluded_project_ids'] == []


def test_automatic_import_needs_no_manual_selection(pilot):
    code, project_id = _create(pilot, 'A-100')
    _export(pilot.root, 'Achats', [_purchase(code)])
    _export(pilot.root, 'Pointages', [_time(code)])

    view = pilot.client.get('/api/v1/xproji').json()
    assert view['selections'] == []
    assert project_id in _selected_ids(view, 'automatic_candidates')

    result = xproji.run_import(due=DUE)
    assert result is not None and result['status'] == 'success'
    assert (result['purchases'], result['entries']) == (1, 1)

    reloaded = pilot.client.get('/api/v1/xproji').json()
    assert reloaded['last_run']['status'] == 'success'
    assert _selected_ids(reloaded) == {project_id}


def test_variant_codes_do_not_both_become_automatic(pilot):
    plain_code, plain_id = _create(pilot, 'A-100')
    variant_code, variant_id = _create(pilot, 'A-100-A')
    _export(pilot.root, 'Achats', [_purchase(plain_code), _purchase(variant_code)])
    _export(pilot.root, 'Pointages', [_time(plain_code), _time(variant_code)])

    view = pilot.client.get('/api/v1/xproji').json()
    assert plain_id not in _selected_ids(view, 'automatic_candidates')
    assert variant_id not in _selected_ids(view, 'automatic_candidates')

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200, preview.text
    assert _selected_ids(preview.json()) == set()


def test_manual_reservation_uses_the_suffixless_form(pilot):
    auto_code, auto_id = _create(pilot, 'A-100')
    _, manual_id = _create(pilot, 'OTHER')
    affair = f'{auto_code}-A'
    _export(pilot.root, 'Achats', [_purchase(affair)])
    _export(pilot.root, 'Pointages', [_time(affair)])

    assert auto_id in _selected_ids(
        pilot.client.get('/api/v1/xproji').json(), 'automatic_candidates')

    saved = _put(pilot, 0, selections=[(manual_id, affair)])
    assert saved.status_code == 200, saved.text
    assert auto_id not in _selected_ids(saved.json(), 'automatic_candidates')

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200, preview.text
    assert auto_id not in _selected_ids(preview.json())


def test_two_manual_variants_are_allowed_and_keep_their_exact_rows(pilot):
    _, first_id = _create(pilot, 'FIRST')
    _, second_id = _create(pilot, 'SECOND')
    affair = f'{pilot.prefix}-VAR'
    _export(pilot.root, 'Achats', [
        (affair, 'Fournisseur Exact', 'Article', 'Confirmée', '2026-12-01'),
        (f'{affair}-A', 'Fournisseur Alias', 'Article', 'Confirmée', '2026-12-01'),
    ])
    _export(pilot.root, 'Pointages', [_time(affair), _time(f'{affair}-A')])

    saved = _put(pilot, 0, selections=[(first_id, affair), (second_id, f'{affair}-A')])
    assert saved.status_code == 200, saved.text
    assert saved.json()['revision'] == 1

    result = xproji.run_import(due=DUE)
    assert result is not None and result['status'] == 'success'
    assert result['purchases'] == 2

    with SessionLocal() as db:
        first = xproji.snapshot_for(db, first_id, include_details=True)
        second = xproji.snapshot_for(db, second_id, include_details=True)
    assert [record['supplier'] for record in first['achats']] == ['Fournisseur Exact']
    assert [record['supplier'] for record in second['achats']] == ['Fournisseur Alias']


def test_terminal_a_alias_flows_through_preview_import_and_read(pilot, additional_xproji_exports):
    code, project_id = _create(pilot, 'A-100')
    affair = f'{code}-a'
    _export(pilot.root, 'Achats', [_purchase(affair)])
    _export(pilot.root, 'Pointages', [_time(affair)])
    additional_xproji_exports(pilot.root, rows_by_kind={
        'ventes': [(affair, {'Numéro commande': 'V-42'})],
    })

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200, preview.text
    assert _selected_ids(preview.json()) == {project_id}

    result = pilot.client.post('/api/v1/xproji/run').json()
    assert result['status'] == 'success'
    assert result['source_counts']['ventes'] == 1

    with SessionLocal() as db:
        snapshot = xproji.snapshot_for(db, project_id, include_details=True)
        assert snapshot is not None
        assert len(snapshot['achats']) == 1
        assert snapshot['details']['ventes'][0]['Numéro commande'] == 'V-42'
        assert xproji.hours_by_project(db, [project_id]) == {project_id: 2.0}

    purchases = pilot.client.get(f'/api/v1/projects/{project_id}/purchases').json()
    assert purchases['source'] == 'xproji' and purchases['count'] == 1


def test_project_found_only_in_sales_keeps_workshop_fallback(pilot, additional_xproji_exports):
    code, project_id = _create(pilot, 'VENTES')
    _export(pilot.root, 'Achats', [])
    _export(pilot.root, 'Pointages', [])
    additional_xproji_exports(pilot.root, rows_by_kind={
        'ventes': [(code, {'Numéro commande': 'V-42'})],
    })

    preview = pilot.client.post('/api/v1/xproji/preview', json={'root_path': str(pilot.root)})
    assert preview.status_code == 200 and _selected_ids(preview.json()) == {project_id}
    assert len(preview.json()['source_dates']) == 8
    result = pilot.client.post('/api/v1/xproji/run').json()
    assert result['status'] == 'success' and result['source_counts']['ventes'] == 1
    assert pilot.client.get(f'/api/v1/projects/{project_id}/purchases').json().get('source') != 'xproji'
    with SessionLocal() as db:
        assert xproji.hours_by_project(db, [project_id]) == {}
        snapshot = xproji.snapshot_for(db, project_id, include_details=True)
        assert snapshot['details']['ventes'][0]['Numéro commande'] == 'V-42'


def test_existing_manual_selection_is_preserved(pilot):
    _, project_id = _create(pilot, 'OLD')
    affair = f'{pilot.prefix}-LEGACY'
    _export(pilot.root, 'Achats', [_purchase(affair)])
    _export(pilot.root, 'Pointages', [_time(affair)])

    saved = _put(pilot, 0, selections=[(project_id, affair)])
    assert saved.status_code == 200, saved.text
    assert saved.json()['revision'] == 1
    assert {row['project_id']: row['affair_code'] for row in saved.json()['selections']} == {
        project_id: affair.casefold()}

    patched = pilot.client.patch(f'/api/v1/projects/{project_id}', json={'status': 'paused'})
    assert patched.status_code == 200, patched.text
    assert project_id not in _selected_ids(pilot.client.get('/api/v1/xproji').json(),
                                           'automatic_candidates')

    result = xproji.run_import(due=DUE)
    assert result is not None and result['status'] == 'success'
    assert result['purchases'] == 1

    replayed = _put(pilot, 1, selections=[(project_id, affair)])
    assert replayed.status_code == 200, replayed.text
    body = replayed.json()
    assert body['revision'] == 1
    assert body['last_run']['status'] == 'success'
    assert body['selections'] == [{'project_id': project_id, 'affair_code': affair.casefold()}]

    purchases = pilot.client.get(f'/api/v1/projects/{project_id}/purchases').json()
    assert purchases['source'] == 'xproji'
    assert purchases['count'] == 1
