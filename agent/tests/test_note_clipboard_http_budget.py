"""Qualify the four clipboard routes with the real parsers and disposable notes."""
import asyncio
from hashlib import sha256
import json
import struct
from types import SimpleNamespace
from urllib.parse import quote
from zlib import crc32

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.http_protection import HTTPProtection
from app.security import local_guard
from backend.app.db import get_db
from backend.app.project_note_schemas import NoteContent, NotePaste
from backend.app.routers import project_note_files, project_notes, workspace_notes
from backend.app.services import note_clipboard
from kiara_shared.agent_http import MIB, body_budget
from tests import test_project_notes_core as core
from tests.test_workspace_notes import client, screenshot, store


IMAGE_BYTES = 25 * MIB
COMMAND_BYTES = 2_100_001
BODY_BYTES = IMAGE_BYTES + COMMAND_BYTES + 8 * 1024
BOUNDARY = b'b' * 70
MEDIA = 'multipart/form-data; boundary=' + BOUNDARY.decode('ascii')
PATHS = ('/api/v1/projects/p/notes/paste-image', '/api/v1/projects/p/notes/n/paste-image',
         '/api/v1/notes/personal/paste-image', '/api/v1/notes/personal/n/paste-image')


@pytest.fixture
def guarded_client(client):
    original, ids = client
    app = FastAPI()
    app.middleware('http')(local_guard)
    app.add_middleware(HTTPProtection)
    for router in (project_note_files.router, project_note_files.clipboard_router, project_notes.router,
                   workspace_notes.router):
        app.include_router(router)
    app.dependency_overrides[get_db] = original.app.dependency_overrides[get_db]
    with TestClient(app, base_url='http://127.0.0.1:8001') as session:
        yield session, ids


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def form_bytes(command, image, *, filename='capture.png', extended_filename=False):
    first = (b'--' + BOUNDARY + b'\r\nContent-Disposition: form-data; name="command"; filename="note.json"\r\n'
             b'Content-Type: application/json\r\n\r\n')
    second = (b'\r\n--' + BOUNDARY + b'\r\nContent-Disposition: form-data; name="file"; filename="'
              + filename.encode('utf-8') + b'"')
    if extended_filename:
        second += b"; filename*=UTF-8''" + quote(filename, safe='').encode('ascii')
    second += b'\r\nContent-Type: image/png\r\n\r\n'
    return first + command + second + image + b'\r\n--' + BOUNDARY + b'--\r\n'


def command(content=None, *, revision=0, insert_at=0):
    return {'command_id': core.command(), 'title': 'Image fictive de recette', 'expected_revision': revision,
            'content': {'blocks': []} if content is None else content, 'attachment_ids': [], 'insert_at': insert_at}


def full_note_content():
    href = 'https://note-recette.invalid/' + 'a' * 2000
    blocks = [{'type': 'paragraph', 'runs': [{'text': 'a', 'href': href}, {'text': 'a', 'href': href}]}
              for _ in range(400)]
    skeleton = NoteContent.model_validate({'blocks': blocks})
    blank = SimpleNamespace(content=skeleton, insert_at=0)
    uid = 'ab697718-7c70-4edc-b875-2854493d4d7f'
    baseline = note_clipboard.with_image(blank, uid).model_dump(mode='json')
    count = 2_000_000 - len(json.dumps(baseline, ensure_ascii=False).encode('utf-8'))
    assert 0 < count <= 400 * 4999
    width, remainder = divmod(count, len(blocks))
    for index, block in enumerate(blocks):
        block['runs'][0]['text'] += 'a' * (width + (index < remainder))
    payload = NotePaste.model_validate(command(NoteContent.model_validate({'blocks': blocks}).model_dump(mode='json')))
    with_image = note_clipboard.with_image(payload, uid).model_dump(mode='json')
    assert len(json.dumps(with_image, ensure_ascii=False).encode('utf-8')) == 2_000_000
    return payload.model_dump(mode='json')


def full_png():
    image = screenshot()
    assert image[-8:-4] == b'IEND'
    data = b'\x00' * (IMAGE_BYTES - len(image) - 12)
    chunk_type = b'paDd'  # Valid private ancillary PNG chunk in the synthetic image.
    crc = crc32(data, crc32(chunk_type))
    assembled = image[:-12] + struct.pack('>I', len(data)) + chunk_type + data + struct.pack('>I', crc) + image[-12:]
    assert len(assembled) == IMAGE_BYTES
    return assembled


def test_maximum_note_and_image_leave_only_multipart_overhead(guarded_client):
    session, (project, _) = guarded_client
    endpoint = f'/api/v1/projects/{project}/notes/paste-image'
    cmd = compact(full_note_content())
    assert len(cmd) < COMMAND_BYTES
    command_part = cmd + b' ' * (COMMAND_BYTES - len(cmd))
    image = full_png()
    filename = '\U0001F4D6' * 251 + '.png'
    assert len(filename) == 255
    body = form_bytes(command_part, image, filename=filename, extended_filename=True)
    metadata = len(body) - len(image) - len(command_part)
    assert 4096 < metadata <= 8 * 1024 and len(body) <= BODY_BYTES

    response = session.post(endpoint, content=body, headers={'Content-Type': MEDIA})
    assert response.status_code == 201, response.text[:1200]
    note = response.json()['note']
    assert len(json.dumps(note['content'], ensure_ascii=False).encode('utf-8')) == 2_000_000
    assert note['revision'] == 2 and len(note['attachment_ids']) == 1
    image_path = endpoint.removesuffix('/paste-image') + f"/{note['id']}/attachments/{note['attachment_ids'][0]}/image"
    downloaded = session.get(image_path)
    assert downloaded.status_code == 200 and sha256(downloaded.content).digest() == sha256(image).digest()

    rejected = session.post(endpoint, files={'command': ('note.json', compact(command()), 'application/json'),
                                             'file': ('capture.png', image + b'x', 'image/png')})
    assert rejected.status_code == 413 and '25 Mio' in rejected.json()['detail']
    assert session.get(endpoint.removesuffix('/paste-image')).json()['total'] == 1
    print(json.dumps({'commande_octets': len(command_part), 'note_finale_octets': 2_000_000,
                      'image_octets': len(image), 'multipart_octets': metadata,
                      'requete_octets': len(body), 'http': response.status_code}))


@pytest.mark.parametrize('personal', (False, True))
@pytest.mark.parametrize('existing', (False, True))
def test_four_paste_routes_preserve_revision_image_and_command_replay(guarded_client, personal, existing):
    session, (project, _) = guarded_client
    root = '/api/v1/notes/personal' if personal else f'/api/v1/projects/{project}/notes'
    content = {'blocks': [{'type': 'paragraph', 'runs': [{'text': 'Texte fictif'}]}]}
    revision = 0
    selected = root
    if existing:
        created = session.post(root, json={'command_id': core.command(), 'title': 'Note témoin', 'content': content})
        assert created.status_code == 201, created.text
        head = created.json()['note']
        selected += '/' + head['id']
        revision = head['revision']
    payload = command(content, revision=revision)
    parts = {'command': ('note.json', compact(payload), 'application/json'),
             'file': ('capture.png', screenshot(), 'image/png')}
    first = session.post(selected + '/paste-image', files=parts)
    assert first.status_code == (200 if existing else 201), first.text
    note = first.json()['note']
    assert note['revision'] == (revision + 1 if existing else 1 if personal else 2)
    assert len(note['attachment_ids']) == 1
    assert session.post(selected + '/paste-image', files=parts).json() == {**first.json(), 'replayed': True}
    detail = root + '/' + note['id']
    assert session.get(detail).json() == note
    assert session.get(f"{detail}/attachments/{note['attachment_ids'][0]}/image").content == screenshot()


def test_only_exact_paste_paths_receive_the_clipboard_budget():
    for path in PATHS:
        assert body_budget(path) == body_budget(path + '/') == BODY_BYTES
    assert body_budget('/api/v1/projects/p/notes/n/attachments') == 26 * MIB
    assert body_budget('/api/v1/projects/p/notes/imports/preview') == 54 * MIB
    for path in ('/api/v1/projects/p/notes/n/paste-image/extra', '/api/v1/projects/p/notes/n/extra/paste-image',
                 '/api/v1/notes/paste-image', '/api/v1/notes/personal/n/restore',
                 '/api/v1/notes/personal/n/paste-image/extra'):
        assert body_budget(path) == 66 * MIB


@pytest.mark.parametrize('path', PATHS)
@pytest.mark.parametrize('declared', (True, False))
def test_oversized_paste_refuses_before_business_code(guarded_client, monkeypatch, path, declared):
    def forbidden(*args, **kwargs):
        pytest.fail('Aucune mutation de note ne doit recevoir cette requête hors budget')
    monkeypatch.setattr(project_note_files, 'apply_paste', forbidden)
    monkeypatch.setattr(workspace_notes, 'apply_paste', forbidden)
    client, _ = guarded_client
    headers = [(b'host', b'127.0.0.1:8001'), (b'content-type', MEDIA.encode('ascii'))]
    if declared:
        headers.append((b'content-length', str(BODY_BYTES + 1).encode('ascii')))
    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
             'method': 'POST', 'scheme': 'http', 'path': path, 'raw_path': path.encode('ascii'),
             'root_path': '', 'query_string': b'', 'headers': headers,
             'client': ('127.0.0.1', 50300), 'server': ('127.0.0.1', 8001)}
    prefix = b'--' + BOUNDARY + b'\r\nContent-Disposition: form-data; name="command"; filename="note.json"\r\n\r\n'
    chunk = b' ' * 65536
    remaining = BODY_BYTES + 1
    sent = []

    async def receive():
        nonlocal remaining
        assert not declared, 'Le corps annoncé trop long ne doit pas être lu'
        if not remaining:
            return {'type': 'http.disconnect'}
        if remaining == BODY_BYTES + 1:
            body = prefix + chunk[:len(chunk) - len(prefix)]
        else:
            body = chunk[:remaining]
        remaining -= len(body)
        return {'type': 'http.request', 'body': body, 'more_body': remaining > 0}

    async def send(message):
        sent.append(message)

    asyncio.run(client.app(scope, receive, send))
    assert [message['status'] for message in sent if message['type'] == 'http.response.start'] == [413]
    assert remaining == (BODY_BYTES + 1 if declared else 0)