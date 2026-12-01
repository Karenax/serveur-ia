"""ICS upload wire budgets and valid ingress behaviour on the real Agent app."""
import asyncio
import hashlib
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.main import app
from kiara_shared.agent_http import body_budget


MIB = 1024**2
PREVIEW = '/api/v1/workspace/sources/calendar/preview'
ATTACH = '/api/v1/meeting-sessions/{sid}/calendar-context'


def _calendar_at_file_limit():
    start = (b'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n'
             b'UID:fixture-ics\r\nDTSTART:20261201T130000Z\r\nSUMMARY:Revue\r\nX-RECETTE:')
    finish = b'\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n'
    return start + b'x' * (MIB - len(start) - len(finish)) + finish


def test_calendar_valid_file_limit_and_metadata_are_preserved(monkeypatch):
    monkeypatch.setenv('AGENT_MEETING_SESSIONS_ENABLED', '1')
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    client = TestClient(app)
    data = _calendar_at_file_limit()
    assert len(data) == MIB
    files = {'file': ('fixture.ics', data, 'text/calendar')}
    preview = client.post(PREVIEW, files=files)
    assert preview.status_code == 200, preview.text
    assert preview.json()['sha256'] == hashlib.sha256(data).hexdigest()
    assert preview.json()['events'][0]['uid'] == 'fixture-ics'

    created = client.post('/api/v1/meeting-sessions', json={'command_id': str(uuid4()), 'title': 'Séance fictive'})
    assert created.status_code == 201, created.text
    session = created.json()
    url = ATTACH.format(sid=session['id'])
    fields = {'uid': 'fixture-ics', 'command_id': str(uuid4()), 'expected_revision': str(session['revision'])}
    response = client.post(url, data=fields, files=files)
    assert response.status_code == 200, response.text
    assert response.json()['revision'] == session['revision'] + 1
    assert client.post(url, data=fields, files=files).json() == response.json()

    larger = {'file': ('fixture.ics', data + b' ', 'text/calendar')}
    assert client.post(PREVIEW, files=larger).status_code == 413
    next_fields = {**fields, 'command_id': str(uuid4()), 'expected_revision': str(response.json()['revision'])}
    assert client.post(url, data=next_fields, files=larger).status_code == 413
    current = client.get('/api/v1/meeting-sessions/' + session['id'])
    assert current.status_code == 200 and current.json()['revision'] == response.json()['revision']


def test_only_calendar_routes_get_two_mib():
    assert body_budget(PREVIEW) == 2 * MIB
    assert body_budget(ATTACH.format(sid='session') + '/') == 2 * MIB
    assert body_budget('/api/v1/meeting-sessions/sid/extra/calendar-context') == 66 * MIB
    assert body_budget('/api/v1/projects/id/notes/note/paste-image') == 66 * MIB
    assert body_budget('/api/v1/projects/id/recordings/rec/cancel') == 272 * MIB
    assert body_budget('/api/v1/meeting-sessions/sid/chunks/micro/10') == 272 * MIB
    assert body_budget('/api/v1/projects/id/gantt/imports/preview') == 9 * MIB
    assert body_budget('/api/v1/projects/import-json') == 220 * MIB


@pytest.mark.parametrize('path', (PREVIEW, ATTACH.format(sid='missing')))
@pytest.mark.parametrize('declared_length', (True, False))
def test_agent_rejects_oversized_calendar_before_the_handler(path, declared_length, monkeypatch):
    from app.routers import session_calendar, source_library

    def no_handler(*args, **kwargs):
        pytest.fail('Le traitement du calendrier aurait dû être précédé du refus de transport')

    monkeypatch.setattr(session_calendar, 'attach_context', no_handler)
    monkeypatch.setattr(source_library, 'calendar_preview', no_handler)
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    sent = []
    received = []
    headers = [(b'host', b'testserver'), (b'content-type', b'multipart/form-data; boundary=fixture')]
    if declared_length:
        headers.append((b'content-length', str(2 * MIB + 1).encode('ascii')))
    first = (b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="fixture.ics"\r\n\r\n'
             + b'x' * 65536)
    second = b'x' * (2 * MIB + 1 - len(first))
    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
             'method': 'POST', 'scheme': 'http', 'path': path, 'raw_path': path.encode('ascii'),
             'root_path': '', 'query_string': b'', 'headers': headers,
             'client': ('127.0.0.1', 50300), 'server': ('testserver', 80)}

    async def receive():
        assert not declared_length, 'Le corps annoncé trop long ne doit pas être lu'
        frame = len(received)
        received.append(frame)
        if frame < 2:
            return {'type': 'http.request', 'body': (first, second)[frame], 'more_body': frame == 0}
        return {'type': 'http.disconnect'}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    assert [message['status'] for message in sent if message['type'] == 'http.response.start'] == [413]
    assert received == ([] if declared_length else [0, 1])
