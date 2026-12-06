"""XProji de bout en bout : sélection, import, Atelier et créneau nocturne."""

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from backend.app.db import engine, SessionLocal
from backend.app.services import xproji


PURCHASE_HEADER = ('Affaire', 'Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande')
TIME_HEADER = ('Affaire', 'Nom collab', 'Lot', 'Date pointage', 'Durée pointage',
               'Planifié / réel', 'Pointage validé')
DUE = datetime(2026, 12, 5, 3, 15, tzinfo=timezone.utc)


def _export(root, folder, day, header, rows):
    directory = root / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{folder.upper()}_XPL_{day}.csv'
    lines = [';'.join(header), *(';'.join(row) for row in rows)]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def _reset_tables():
    xproji.initialize()
    with engine.begin() as connection:
        connection.execute(text('DELETE FROM xproji_project_snapshots'))
        connection.execute(text('DELETE FROM xproji_import_state'))
    xproji.initialize()


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    monkeypatch.delenv('AGENT_OPERATOR_PERSON_ID', raising=False)
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.setenv('AGENT_XPROJI_EXPORT_ROOT', str(tmp_path))
    _reset_tables()

    purchases = _export(tmp_path, 'Achats', '2026-12-05', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
        ('A-100', 'Fournisseur B', 'Écrous', 'En cours', '2026-12-02'),
        ('B-200', 'Fournisseur C', 'Tôle', 'Confirmée', '2026-12-03'),
        ('Z-999', 'Fournisseur X', 'Hors périmètre', 'Confirmée', '2026-12-04'),
    ])
    times = _export(tmp_path, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3,5', 'Réelle', 'Oui'),
        ('A-100', 'Alice', 'Montage', '2026-12-05', '8', 'Planifiée', 'Oui'),
        ('B-200', 'Chloé', 'Usinage', '2026-12-04', '1', 'Réelle', 'Oui'),
        ('Z-999', 'Émile', 'Autre', '2026-12-04', '7', 'Réelle', 'Oui'),
    ])

    client = TestClient(app)

    def create_project(suffix):
        code = f'XP-{tmp_path.name[:20]}-{suffix}'
        response = client.post('/api/v1/projects', json={'code': code, 'title': code})
        assert response.status_code == 201, response.text
        return code, response.json()['id']

    _, p1 = create_project('a')
    _, p2 = create_project('b')
    _, p3 = create_project('c')
    return SimpleNamespace(client=client, root=tmp_path, purchases=purchases,
                           times=times, p1=p1, p2=p2, p3=p3)


def _select(pilot, revision, pairs):
    response = pilot.client.put('/api/v1/xproji', json={
        'revision': revision,
        'selections': [{'project_id': project_id, 'affair_code': code}
                       for project_id, code in pairs],
    })
    assert response.status_code == 200, response.text
    return response.json()


def _first_import(pilot):
    return _select(pilot, 0, [(pilot.p1, 'A-100'), (pilot.p2, 'b-200')])


def test_first_import_keeps_only_selected_affairs(pilot):
    body = _first_import(pilot)
    assert body['enabled'] is True
    assert body['revision'] == 1
    assert {row['project_id']: row['affair_code'] for row in body['selections']} == {pilot.p1: 'a-100', pilot.p2: 'b-200'}

    response = pilot.client.post('/api/v1/xproji/run')
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['status'] == 'success'
    assert result['source_date'] == '2026-12-05'
    assert (result['purchases'], result['entries']) == (3, 2)

    first = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert first['source'] == 'xproji'
    assert first['source_date'] == '2026-12-05'
    assert [row['supplier'] for row in first['rows']] == ['Fournisseur A', 'Fournisseur B']
    second = pilot.client.get(f'/api/v1/projects/{pilot.p2}/purchases').json()
    assert second['count'] == 1 and second['rows'][0]['label'] == 'Tôle'
    out_of_scope = pilot.client.get(f'/api/v1/projects/{pilot.p3}/purchases').json()
    assert out_of_scope.get('source') != 'xproji' and out_of_scope['rows'] == []

    tracking = pilot.client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()
    assert tracking['source'] == 'xproji'
    assert tracking['total_hours'] == 3.5
    assert [entry['person'] for entry in tracking['entries']] == ['Alice']
    assert pilot.client.get(f'/api/v1/projects/{pilot.p3}/time-tracking').json()['entries'] == []


def test_second_run_is_replayed_without_duplicates(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    replay = pilot.client.post('/api/v1/xproji/run')
    assert replay.status_code == 200, replay.text
    assert replay.json()['status'] == 'success'
    assert (replay.json()['purchases'], replay.json()['entries']) == (3, 2)

    purchases = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert purchases['count'] == 2
    view = pilot.client.get('/api/v1/xproji').json()
    assert view['last_run']['status'] == 'success'
    assert view['revision'] == 1


def test_missing_required_export_preserves_the_last_snapshot(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'

    pilot.times.unlink()
    failed = pilot.client.post('/api/v1/xproji/run')
    assert failed.status_code == 200, failed.text
    assert failed.json()['status'] == 'failed'
    assert pilot.client.get('/api/v1/xproji').json()['last_run']['status'] == 'failed'

    purchases = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert purchases['source'] == 'xproji' and purchases['count'] == 2
    tracking = pilot.client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()
    assert tracking['source'] == 'xproji' and tracking['total_hours'] == 3.5


def test_removing_a_project_masks_it_and_deletes_its_snapshot(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'

    removed = _select(pilot, 1, [(pilot.p1, 'A-100')])
    assert removed['revision'] == 2
    assert removed['last_run'] is None
    assert [row['project_id'] for row in removed['selections']] == [pilot.p1]

    masked = pilot.client.get(f'/api/v1/projects/{pilot.p2}/purchases').json()
    assert masked.get('source') != 'xproji' and masked['rows'] == []
    assert pilot.client.get(f'/api/v1/projects/{pilot.p2}/time-tracking').json()['entries'] == []
    kept = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert kept['source'] == 'xproji' and kept['count'] == 2


def test_obsolete_revision_is_refused(pilot):
    _first_import(pilot)
    response = pilot.client.put('/api/v1/xproji', json={
        'revision': 0,
        'selections': [{'project_id': pilot.p1, 'affair_code': 'A-100'}],
    })
    assert response.status_code == 409, response.text
    view = pilot.client.get('/api/v1/xproji').json()
    assert view['revision'] == 1
    assert len(view['selections']) == 2


def test_non_admin_cannot_read_or_manage_the_import(pilot, monkeypatch):
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'editor')
    assert pilot.client.get('/api/v1/xproji').status_code == 403
    assert pilot.client.put('/api/v1/xproji', json={
        'revision': 0,
        'selections': [{'project_id': pilot.p1, 'affair_code': 'A-100'}],
    }).status_code == 403
    assert pilot.client.post('/api/v1/xproji/run').status_code == 403


def test_scheduled_run_deduplicates_the_same_paris_slot(pilot):
    _first_import(pilot)

    result = xproji.run_import(due=DUE)
    assert result is not None and result['status'] == 'success'
    assert result['source_date'] == '2026-12-05'
    with SessionLocal() as db:
        state = db.get_one(xproji.ImportState, 1)
        assert state.due == DUE.isoformat()
        assert state.due_done is True

    assert xproji.run_import(due=DUE) is None
    assert xproji.run_import(due=DUE) is None

    snapshot = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert snapshot['source'] == 'xproji' and snapshot['count'] == 2
