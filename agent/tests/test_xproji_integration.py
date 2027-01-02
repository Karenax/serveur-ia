"""XProji de bout en bout : sélection, import, Atelier et créneau nocturne."""

from datetime import datetime, timedelta, timezone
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
DUE = datetime(2026, 12, 5, 4, 15, tzinfo=timezone.utc)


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
def pilot(tmp_path, monkeypatch, additional_xproji_exports):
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

    additional = additional_xproji_exports(tmp_path, rows_by_kind={
        'ventes': [('A-100', {'Numéro commande': 'V-1', 'Montant facturé': '15,50', 'Montant avoir': '0'}),
                   ('Z-999', {'Numéro commande': 'V-2'})],
        'affaire_a_terminaison': [('A-100', {'Statut affaire Xproji': 'En cours'})],
    })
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
                           times=times, additional=additional, p1=p1, p2=p2, p3=p3)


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


def _set_status(project_id, status):
    from backend.app.models import Project
    with SessionLocal() as db:
        db.get(Project, project_id).status = status
        db.commit()


def _snapshot_row(project_id):
    with SessionLocal() as db:
        row = db.get(xproji.ProjectSnapshot, project_id)
        return None if row is None else {'mode': row.mode, 'source_date': row.source_date,
                                         'purchases': len(row.achats)}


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
    assert len(result['source_dates']) == 8
    assert result['source_counts']['ventes'] == 1
    assert result['source_counts']['affaire_a_terminaison'] == 1
    with SessionLocal() as db:
        snapshot = xproji.snapshot_for(db, pilot.p1, include_details=True)
        assert [row['Numéro commande'] for row in snapshot['details']['ventes']] == ['V-1']
        assert snapshot['details']['affaire_a_terminaison'][0]['Statut affaire Xproji'] == 'En cours'
        assert xproji.snapshot_for(db, pilot.p3, include_details=True) is None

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

    pilot.additional['budget'].unlink()
    failed = pilot.client.post('/api/v1/xproji/run')
    assert failed.status_code == 200, failed.text
    assert failed.json()['status'] == 'failed'
    assert pilot.client.get('/api/v1/xproji').json()['last_run']['status'] == 'failed'

    purchases = pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    assert purchases['source'] == 'xproji' and purchases['count'] == 2
    tracking = pilot.client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()
    assert tracking['source'] == 'xproji' and tracking['total_hours'] == 3.5


def test_manual_run_uses_the_export_date_of_each_workshop_view(pilot):
    _first_import(pilot)
    _export(pilot.root, 'Achats', '2026-12-06', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
    ])

    result = pilot.client.post('/api/v1/xproji/run').json()
    assert result['status'] == 'success'
    assert result['source_dates']['achats'] == '2026-12-06'
    assert result['source_dates']['ventes'] == '2026-12-05'
    assert pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()['source_date'] == '2026-12-06'
    assert pilot.client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()['source_date'] == '2026-12-05'

    (pilot.root / 'Achats' / 'ACHATS_XPL_2026-12-06.csv').unlink()
    failed = pilot.client.post('/api/v1/xproji/run').json()
    assert failed['status'] == 'failed' and 'antérieur' in failed['message']
    assert pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()['source_date'] == '2026-12-06'


def test_project_views_use_imported_data_and_keep_forecasts_after_a_new_import(pilot, monkeypatch):
    _first_import(pilot)
    _export(pilot.root, 'Achats', '2026-12-05', (*PURCHASE_HEADER, 'Montant ligne commande (devise société)'), [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01', '600'),
        ('C-300', 'Hors sélection', 'Tôle', 'Confirmée', '2026-12-01', '90000'),
    ])
    _export(pilot.root, 'Pointages', '2026-12-05', (*TIME_HEADER, 'Code lot', 'Valeur pointage'), [
        ('A-100', 'Alice', 'Management de projet', '2026-12-04', '4', 'Réelle', 'Oui', '1', '400'),
        ('A-100', 'Alice', 'Management de projet', '2026-12-05', '50', 'Planifiée', 'Oui', '1', '5000'),
    ])
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    path = f'/api/v1/projects/{pilot.p1}/xproji-views'
    first = pilot.client.get(path).json()
    assert first['sales']['net_invoiced_amount'] == 15.5
    assert first['details']['affaire_a_terminaison'][0]['Statut affaire Xproji'] == 'En cours'
    assert first['purchases']['purchase_actual'] == 600
    assert first['purchases']['purchase_result'] is None
    assert first['time']['collaborators'] == [{'person': 'Alice', 'hours': 4, 'booked_value': 400}]

    reference = pilot.client.put(f'{path}/reference', json={
        'revision': 0, 'purchase_budget': 1000, 'sales_price': 2000, 'hours_by_lot': {'management': 10},
    })
    assert reference.status_code == 200, reference.text
    raf = pilot.client.put(f'{path}/purchase-remaining', json={'revision': 1, 'lines': [
        {'supplier': 'Fournisseur A', 'label': 'À engager', 'remaining_amount': '150.00'},
    ]})
    assert raf.status_code == 200, raf.text
    timed = pilot.client.put(f'{path}/time-remaining', json={'revision': 2, 'lots': {'management': 2}})
    assert timed.status_code == 200, timed.text
    assert timed.json()['financial']['purchase_result'] == 250
    assert timed.json()['financial']['hours_result'] == 4
    assert timed.json()['financial']['hours_cost'] == 600
    assert timed.json()['financial']['final_margin'] == 650
    assert pilot.client.put(f'{path}/time-remaining', json={'revision': 2, 'lots': {}}).status_code == 409

    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    assert pilot.client.get(path).json()['purchases']['remaining_lines'][0]['remaining_amount'] == 150
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'editor')
    limited = pilot.client.get(path).json()
    assert limited['financial'] is None and limited['purchases'] is None and limited['details'] == {}
    assert 'value' not in limited['time']['entries'][0] and 'booked_value' not in limited['time']['lots'][0]
    assert 'payload' not in pilot.client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()['rows'][0]
    assert pilot.client.put(f'{path}/purchase-remaining', json={'revision': 3, 'lines': []}).status_code == 403
    monkeypatch.setenv('AGENT_OPERATOR_PROJECT_IDS', '["another-project"]')
    assert pilot.client.get(path).status_code == 404


def test_linked_tdao_previews_budgets_and_requires_the_project_code(pilot, monkeypatch):
    from openpyxl import Workbook
    from backend.app.models import NetworkLink, Project
    from backend.app.routers import scan

    filename = pilot.root / 'TDAO-Recette.xlsx'
    path = f'/api/v1/projects/{pilot.p1}/xproji-views/reference/tdao'
    assert pilot.client.get(path).status_code == 422
    with SessionLocal() as db:
        code = db.get(Project, pilot.p1).code
        db.add(NetworkLink(project_id=pilot.p1, code='dernier_tdao', libelle='TDAO', chemin=str(filename)))
        db.commit()
    monkeypatch.setattr(scan, '_scan_path', lambda path, **kwargs: (filename, filename))
    workbook = Workbook()
    workbook.active.title = 'Accueil'
    workbook.active['E8'] = code
    hours = workbook.create_sheet('Chiffrage')
    hours['J135'], hours['K138'], hours['N138'] = 'TOTAL HEURES PREVUES', 12, 4
    hours['N123'], hours['N124'] = '2 000,55 EUR', 750.40
    workbook.save(filename)

    preview = pilot.client.get(path)
    assert preview.status_code == 200, preview.text
    assert preview.json()['hours_by_lot']['management'] == '12'
    assert preview.json()['hours_by_lot']['3d'] == '4'
    assert preview.json()['sales_price'] == '2001'
    assert preview.json()['purchase_budget'] == '750'
    assert pilot.client.get(path.removesuffix('/reference/tdao')).json()['revision'] == 0

    workbook.active['E8'] = 'AUTRE-AFFAIRE'
    workbook.save(filename)
    assert pilot.client.get(path).status_code == 422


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



def test_missing_affair_preserves_the_last_good_stream_without_fabricating_zero(pilot):
    from backend.app.routers.workshop import read_project_metrics

    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    with SessionLocal() as db:
        before = xproji.project_source_health(db, pilot.p1, now=now)['source_health']
    assert before['pointages']['status'] == 'current'
    day = '2026-12-06'
    _export(pilot.root, 'Achats', day, PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01')
    ])
    _export(pilot.root, 'Pointages', day, TIME_HEADER, [
        ('B-200', 'Chloé', 'Usinage', '2026-12-06', '1', 'Réelle', 'Oui')
    ])
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    with SessionLocal() as db:
        after = xproji.project_source_health(db, pilot.p1, now=datetime(2026, 12, 6, 12, tzinfo=timezone.utc))
        observed = xproji.project_time_totals(db, [pilot.p1], now=datetime(2026, 12, 6, 12, tzinfo=timezone.utc))
        summary = read_project_metrics(db, pilot.p1, summary=True)
    assert after['source_health']['achats']['source_date'] == day
    time_health = after['source_health']['pointages']
    assert time_health['status'] == 'stale' and time_health['reason'] == 'affair_not_in_export'
    assert time_health['source_date'] == '2026-12-05'
    assert time_health['observed_source_date'] == day
    assert time_health['generation'] == before['pointages']['generation']
    assert observed[pilot.p1]['booked_hours'] == 3.5
    assert not {'entries', 'collaborators'} & summary['time'].keys()
    assert summary['financial']['final_margin'] is None
    assert 'fingerprint' not in time_health


def test_workshop_fallback_is_per_stream_and_explicit_empty_is_known(pilot):
    client = pilot.client
    _first_import(pilot)
    _export(pilot.root, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('Z-999', 'Hors projet', 'Montage', '2026-12-04', '1', 'Réelle', 'Oui')
    ])
    # Sage relies on the canonical project code, not the manual external alias.
    from backend.app.models import Project, SageAchat, SageBatch, SagePointage
    with SessionLocal() as db:
        code = db.get(Project, pilot.p1).code
        db.query(SageAchat).delete()
        db.query(SagePointage).delete()
        db.query(SageBatch).delete()
        db.commit()
    sage = {'achats': ('achats.csv', f'Affaire;Fournisseur\n{code};Sage\n'.encode()),
            'pointages': ('pointages.csv', f'Affaire;Nom;Heures\n{code};A;7\n'.encode())}
    assert client.post('/api/v1/sage/run', files=sage).status_code == 200
    assert client.post('/api/v1/xproji/run').json()['status'] == 'success'
    purchases = client.get(f'/api/v1/projects/{pilot.p1}/purchases').json()
    time = client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()
    assert purchases['source'] == 'xproji' and purchases['count'] == 2
    assert time['source'] == 'sage' and time['total_hours'] == 7
    _export(pilot.root, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-05', '8', 'Planifiée', 'Oui')
    ])
    assert client.post('/api/v1/xproji/run').json()['status'] == 'success'
    time = client.get(f'/api/v1/projects/{pilot.p1}/time-tracking').json()
    assert time['source'] == 'xproji' and time['total_hours'] == 0


def test_legacy_update_invalidates_the_new_receipt(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    with engine.begin() as conn:
        conn.execute(text("UPDATE xproji_project_snapshots SET pointages='[]' WHERE project_id=:p"),
                     {'p': pilot.p1})
    with SessionLocal() as db:
        observed = xproji.project_source_health(db, pilot.p1)['source_health']['pointages']
    assert observed['status'] == 'unverified' and observed['generation'] is None



def test_exact_manual_overlap_keeps_rows_but_marks_the_projection_partial(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    assert pilot.client.post(f'/api/v1/projects/{pilot.p1}/time-entries', json={
        'person': 'Alice', 'date': '2026-12-04', 'hours': 3.5, 'label': 'Montage',
    }).status_code == 201
    with SessionLocal() as db:
        data = xproji.project_time_totals(db, [pilot.p1])[pilot.p1]
    assert data['booked_hours'] == 7.0 and data['validated_hours'] == 3.5 and data['manual_hours'] == 3.5
    assert data['source_health']['status'] == 'partial'
    assert data['source_health']['reason'] == 'possible_manual_overlap'



def test_scheduled_import_skips_an_archived_manual_project(pilot):
    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    _set_status(pilot.p1, 'archived')

    _export(pilot.root, 'Achats', '2026-12-06', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A2', 'Vis M8', 'Confirmée', '2026-12-01'),
        ('B-200', 'Fournisseur C2', 'Tôle', 'Confirmée', '2026-12-03'),
    ])
    _export(pilot.root, 'Pointages', '2026-12-06', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-05', '4', 'Réelle', 'Oui'),
        ('B-200', 'Chloé', 'Usinage', '2026-12-05', '2', 'Réelle', 'Oui'),
    ])
    result = xproji.run_import(due=DUE)
    assert result['status'] == 'success'
    assert result['source_dates']['achats'] == '2026-12-06'
    assert (result['purchases'], result['entries']) == (1, 1)
    assert _snapshot_row(pilot.p1) == {'mode': 'manual', 'source_date': '2026-12-05', 'purchases': 2}
    assert _snapshot_row(pilot.p2) == {'mode': 'manual', 'source_date': '2026-12-06', 'purchases': 1}

    # An explicit operator run keeps its previous meaning for the archived association.
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    assert _snapshot_row(pilot.p1) == {'mode': 'manual', 'source_date': '2026-12-05', 'purchases': 1}


def test_scheduled_import_preserves_an_archived_automatic_snapshot_until_reactivation(pilot):
    code = f'D-{pilot.root.name[:16]}'
    created = pilot.client.post('/api/v1/projects', json={'code': code, 'title': code})
    assert created.status_code == 201, created.text
    project_id = created.json()['id']
    _export(pilot.root, 'Achats', '2026-12-05', PURCHASE_HEADER, [
        (code, 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
    ])
    _export(pilot.root, 'Pointages', '2026-12-05', TIME_HEADER, [
        (code, 'Alice', 'Montage', '2026-12-04', '2', 'Réelle', 'Oui'),
    ])
    first = xproji.run_import(due=DUE)
    assert first['status'] == 'success' and first['purchases'] == 1
    assert _snapshot_row(project_id) == {'mode': 'automatic', 'source_date': '2026-12-05', 'purchases': 1}

    _set_status(project_id, 'archived')
    _export(pilot.root, 'Achats', '2026-12-06', PURCHASE_HEADER, [
        (code, 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
        (code, 'Fournisseur B', 'Écrous', 'Confirmée', '2026-12-02'),
    ])
    _export(pilot.root, 'Pointages', '2026-12-06', TIME_HEADER, [
        (code, 'Alice', 'Montage', '2026-12-05', '5', 'Réelle', 'Oui'),
    ])
    kept = xproji.run_import(due=DUE + timedelta(hours=1))
    assert kept['status'] == 'success'
    assert _snapshot_row(project_id) == {'mode': 'automatic', 'source_date': '2026-12-05', 'purchases': 1}

    _set_status(project_id, 'active')
    resumed = xproji.run_import(due=DUE + timedelta(hours=2))
    assert resumed['status'] == 'success' and resumed['purchases'] == 2
    assert _snapshot_row(project_id) == {'mode': 'automatic', 'source_date': '2026-12-06', 'purchases': 2}


def test_scheduled_import_revalidates_archiving_before_publication(pilot, monkeypatch):
    from backend.app.services import xproji_csv

    _first_import(pilot)
    assert pilot.client.post('/api/v1/xproji/run').json()['status'] == 'success'
    _export(pilot.root, 'Achats', '2026-12-06', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A2', 'Vis M8', 'Confirmée', '2026-12-01'),
        ('B-200', 'Fournisseur C2', 'Tôle', 'Confirmée', '2026-12-03'),
        ('B-200', 'Fournisseur D2', 'Écrous', 'Confirmée', '2026-12-03'),
    ])
    original = xproji_csv.read_snapshot

    def archive_after_reading(*args, **kwargs):
        data = original(*args, **kwargs)
        _set_status(pilot.p1, 'archived')
        return data

    monkeypatch.setattr(xproji_csv, 'read_snapshot', archive_after_reading)
    result = xproji.run_import(due=DUE)
    assert result['status'] == 'success'
    assert result['archived_skipped'] == 1
    assert result['purchases'] == 2
    assert _snapshot_row(pilot.p1) == {'mode': 'manual', 'source_date': '2026-12-05', 'purchases': 2}
    assert _snapshot_row(pilot.p2)['purchases'] == 2


def test_upgrading_old_sqlite_keeps_rows_and_marks_receipts_unverified(tmp_path, monkeypatch):
    from sqlalchemy import create_engine

    isolated = create_engine("sqlite://")
    original = {
        "xproji_import_state": ("id INTEGER PRIMARY KEY, revision INTEGER, root_path TEXT, excluded_project_ids JSON, "
                                "last_run JSON, lease_id TEXT, lease_until TEXT, due TEXT, due_attempts INTEGER, "
                                "due_done BOOLEAN, retry_after TEXT"),
        "xproji_project_snapshots": ("project_id TEXT PRIMARY KEY, affair_code TEXT, mode TEXT, source_date TEXT, "
                                     "source_dates JSON, achats JSON, pointages JSON, details JSON"),
        "xproji_project_forecasts": ("project_id TEXT PRIMARY KEY, revision INTEGER, purchase_remaining JSON, time_remaining JSON, "
                                     "purchase_budget TEXT, sales_price TEXT, hours_budget_by_lot JSON"),
    }
    try:
        with isolated.begin() as conn:
            for name, columns in original.items():
                conn.exec_driver_sql(f"CREATE TABLE {name} ({columns})")
            conn.exec_driver_sql("INSERT INTO xproji_project_snapshots (project_id, affair_code, achats, pointages) "
                                 "VALUES ('synthetic','S-01','[]','[]')")
            conn.exec_driver_sql("INSERT INTO xproji_project_forecasts (project_id, revision, time_remaining) "
                                 """VALUES ('synthetic',2,'{"3d":"7"}')""")
        receipts = []
        monkeypatch.setattr(xproji, "engine", isolated)
        monkeypatch.setattr(xproji, "_backup", lambda: receipts.append("backup"))
        monkeypatch.setenv("AGENT_XPROJI_EXPORT_ROOT", str(tmp_path))
        xproji.initialize()
        xproji.initialize()
        assert receipts == ["backup"]
        with isolated.begin() as conn:
            assert conn.exec_driver_sql("SELECT achats, pointages, stream_health FROM xproji_project_snapshots").one() == (
                "[]", "[]", "{}")
            values = conn.exec_driver_sql("SELECT revision, time_remaining, purchase_remaining_known, "
                                          "time_remaining_known FROM xproji_project_forecasts").one()
            assert values == (2, '{"3d":"7"}', 0, 0)
    finally:
        isolated.dispose()
