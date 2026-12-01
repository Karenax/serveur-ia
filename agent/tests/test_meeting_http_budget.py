"""Body admission for short audio-session commands on the real Agent app."""

import asyncio
import json
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.main import app
from kiara_shared.agent_http import body_budget


SESSIONS = '/api/v1/meeting-sessions'
CONTROLS = (
    'resume', 'pause', 'finalize', 'cancel', 'browser-capture/reserve', 'browser-capture/release',
    'transcription/retry', 'transcription/batch', 'transcription/batch/cancel',
)


def test_control_budget_leaves_other_session_paths_with_their_own_limits():
    for path in ('assign-project', 'notes', 'segments/segment', 'other/cancel'):
        assert body_budget(f'{SESSIONS}/session/{path}') == 66 * 1024**2
    assert body_budget(f'{SESSIONS}/session/chunks/micro/10') == 272 * 1024**2
    assert body_budget(f'{SESSIONS}/session/calendar-context') == 2 * 1024**2


@pytest.mark.parametrize('action', CONTROLS)
@pytest.mark.parametrize('declared_length', (True, False))
def test_agent_rejects_long_commands_before_processing(action, declared_length, monkeypatch):
    path = f'{SESSIONS}/session/{action}'
    assert body_budget(path + '/') == 1024
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    headers = [(b'host', b'testserver'), (b'content-type', b'application/json')]
    if declared_length:
        headers.append((b'content-length', b'1025'))
    scope = {
        'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
        'method': 'POST', 'scheme': 'http', 'path': path, 'raw_path': path.encode('ascii'),
        'root_path': '', 'query_string': b'', 'headers': headers,
        'client': ('127.0.0.1', 50300), 'server': ('testserver', 80),
    }
    received, sent = [], []

    async def receive():
        assert not declared_length
        received.append(True)
        if len(received) == 1:
            return {'type': 'http.request', 'body': b' ' * 512, 'more_body': True}
        if len(received) == 2:
            return {'type': 'http.request', 'body': b' ' * 513, 'more_body': False}
        return {'type': 'http.disconnect'}

    async def send(message):
        sent.append(message)

    asyncio.run(app(scope, receive, send))
    assert [message['status'] for message in sent if message['type'] == 'http.response.start'] == [413]
    assert len(received) == (0 if declared_length else 2)


def test_cancel_accepts_command_at_limit_and_replays_its_receipt(monkeypatch):
    monkeypatch.setenv('AGENT_MEETING_SESSIONS_ENABLED', '1')
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    client = TestClient(app)
    created = client.post(SESSIONS, json={'command_id': str(uuid4()), 'title': 'Séance fictive'})
    assert created.status_code == 201, created.text
    session = created.json()
    path = f"{SESSIONS}/{session['id']}/cancel"
    body = json.dumps({'command_id': str(uuid4()), 'expected_revision': session['revision']}).encode()
    limited = body.ljust(1024)
    headers = {'Content-Type': 'application/json'}
    assert client.post(path, content=limited + b' ', headers=headers).status_code == 413
    result = client.post(path, content=limited, headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()['revision'] == session['revision'] + 1
    assert client.post(path, content=body, headers=headers).json() == result.json()
