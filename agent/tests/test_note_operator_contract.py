"""Expected operator contract on note writes and clipboard pastes across a session change."""
# ruff: noqa: F811
import json

from tests import test_project_notes_core as core
from tests.test_workspace_notes import client, screenshot, store  # noqa: F401


def paste_request(session, url, command, *, operator=None):
    data = {'expected_operator_id': operator} if operator else None
    return session.post(url + '/paste-image', data=data, files={
        'command': ('note.json', json.dumps(command), 'application/json'),
        'file': ('capture.png', screenshot(), 'image/png')})


def note_body():
    return {'command_id': core.command(), 'title': 'Note fictive',
            'content': {'blocks': [{'type': 'paragraph', 'runs': [{'text': 'Saisie'}]}]}}


def save_body(revision):
    return {**note_body(), 'expected_revision': revision}


def paste_body(revision):
    return {**save_body(revision), 'insert_at': 0}


def test_project_note_command_rejects_changed_operator(client, monkeypatch):
    session, (project, _) = client
    root = f'/api/v1/projects/{project}/notes'
    created = session.post(root + '?expected_operator_id=local', json=note_body())
    assert created.status_code == 201, created.text
    result = created.json()
    detail = f'{root}/{result["note"]["id"]}'
    before = session.get(detail).json()

    monkeypatch.setenv('AGENT_OPERATOR_ID', 'autre')
    save = {'command_id': core.command(), 'expected_revision': 1, 'title': 'Tentative',
            'content': {'blocks': []}}
    restore = {'command_id': core.command(), 'expected_revision': 1,
               'version_id': result['command_version_id']}
    assert session.put(detail + '?expected_operator_id=local', json=save).status_code == 409
    assert session.post(root + '?expected_operator_id=local', json={**note_body(), 'command_id': core.command()}).status_code == 409
    assert session.post(detail + '/restore?expected_operator_id=local', json=restore).status_code == 409
    assert session.get(detail).json() == before

    # A client that does not declare the operator keeps its existing behaviour.
    assert session.put(detail, json={**save, 'title': 'Depuis autre'}).status_code == 200
    assert session.get(detail).json()['actor_id'] == 'autre'


def test_project_paste_rejects_changed_operator_without_attachment(client, monkeypatch):
    session, (project, _) = client
    root = f'/api/v1/projects/{project}/notes'
    created = session.post(root + '?expected_operator_id=local', json=note_body())
    assert created.status_code == 201, created.text
    note = created.json()['note']
    detail = f'{root}/{note["id"]}'
    before = session.get(detail).json()

    monkeypatch.setenv('AGENT_OPERATOR_ID', 'autre')
    command = {**paste_body(note['revision']), 'command_id': core.command(), 'attachment_ids': []}
    rejected = paste_request(session, detail, command, operator='local')
    assert rejected.status_code == 409, rejected.text
    assert session.get(detail).json() == before
    assert session.get(detail + '/attachments').json()['items'] == []

    assert paste_request(session, detail, {**command, 'command_id': core.command()}).status_code == 200


def test_personal_note_writes_reject_changed_operator(client, monkeypatch):
    session, _ = client
    root = '/api/v1/notes/personal'
    created = session.post(root + '?expected_operator_id=local', json=note_body())
    assert created.status_code == 201, created.text
    result = created.json()
    detail = f'{root}/{result["note"]["id"]}'

    monkeypatch.setenv('AGENT_OPERATOR_ID', 'autre')
    save = {'command_id': core.command(), 'expected_revision': 1, 'title': 'Tentative',
            'content': {'blocks': []}}
    restore = {'command_id': core.command(), 'expected_revision': 1,
               'version_id': result['note']['version_id']}
    command = {**paste_body(1), 'command_id': core.command(), 'attachment_ids': []}
    assert session.put(detail + '?expected_operator_id=local', json=save).status_code == 409
    assert session.post(detail + '/restore?expected_operator_id=local', json=restore).status_code == 409
    assert paste_request(session, detail, command, operator='local').status_code == 409
    assert session.post(root + '?expected_operator_id=local', json={**note_body(), 'command_id': core.command()}).status_code == 409
    assert session.get(root).json()['total'] == 0

    # A client that does not declare the operator keeps its existing behaviour.
    assert session.post(root, json={**note_body(), 'command_id': core.command()}).status_code == 201
