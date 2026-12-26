"""Kiara signatures bind each Agent request to a server-selected operator."""

from fastapi.testclient import TestClient
from fastapi import HTTPException
import pytest
import uuid

from app.main import app
from kiara_shared.agent_auth import issue


def test_transcription_events_follow_the_current_erp_brain_link(monkeypatch):
    from app.db import SessionLocal as BrainSession
    from app.models import AuditLog, MeetingRecording, Project as BrainProject, Source
    from backend.app.db import SessionLocal as ErpSession
    from backend.app.models import BrainLink, Project

    project_id, brain_id, obsolete_id, source_id, recording_id, obsolete_recording = [str(uuid.uuid4()) for _ in range(6)]
    with ErpSession.begin() as db:
        db.add(Project(id=project_id, title='Recette'))
        db.flush()
        db.add(BrainLink(project_id=project_id, brain_project_id=brain_id))
    with BrainSession.begin() as db:
        db.add_all([BrainProject(id=i, name='Recette', code=i) for i in (brain_id, obsolete_id)])
        db.flush()
        db.add(Source(id=source_id, project_id=brain_id, source_type='meeting', original_uri='fixture', sha256=uuid.uuid4().hex))
        db.flush()
        for pid, rid in ((brain_id, recording_id), (obsolete_id, obsolete_recording)):
            db.add(MeetingRecording(id=rid, project_id=pid, source_id=source_id,
                                    erp_project_id=project_id, title='Privé', filename='fixture.wav'))
            db.add(AuditLog(id=rid, project_id=pid, event_type='meeting.transcription.completed.v1',
                            actor='audio-worker', payload={'recording_id': rid, 'revision': 1}))
    key = b't' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    client = TestClient(app)
    path = '/internal/kiara/transcriptions'
    for projects, expected in (([project_id], [recording_id]), ([], [])):
        actor = {'id': 'device-a', 'role': 'reader', 'project_ids': projects, 'person_id': None}
        response = client.get(path, headers={'X-Kiara-Agent-Context': issue(key, 'GET', path, actor)})
        assert response.status_code == 200
        assert [event['id'] for event in response.json()['events']] == expected


def test_signed_context_and_replay(monkeypatch):
    key = bytes.fromhex('ab' * 32)
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    client = TestClient(app)
    operator = {'id': 'client-a', 'role': 'reader', 'project_ids': [], 'person_id': None}
    target = '/api/v1/session'
    assert client.get(target).status_code == 403
    token = issue(key, 'GET', target, operator)
    response = client.get(target, headers={'X-Kiara-Agent-Context': token})
    assert response.status_code == 200
    assert response.json()['operator']['id'] == 'client-a'
    assert response.json()['operator']['role'] == 'reader'
    assert client.get(target, headers={'X-Kiara-Agent-Context': token}).status_code == 403
    token = issue(key, 'GET', target, operator)
    assert client.get(target + '?x=1', headers={'X-Kiara-Agent-Context': token}).status_code == 403
    token = issue(key, 'POST', '/api/v1/projects', operator)
    response = client.post('/api/v1/projects', json={'code': 'TEST', 'title': 'Test'},
                           headers={'X-Kiara-Agent-Context': token})
    assert response.status_code == 403


def test_invalid_and_expired_context(monkeypatch):
    key = bytes.fromhex('cd' * 32)
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    client = TestClient(app)
    operator = {'id': 'client-a', 'role': 'owner', 'project_ids': None, 'person_id': None}
    target = '/api/v1/session'
    for token in (issue(key, 'GET', target, operator, now=1),
                  issue(b'x' * 32, 'GET', target, operator), 'malformed'):
        assert client.get(target, headers={'X-Kiara-Agent-Context': token}).status_code == 403


def test_private_session_inventory_requires_the_managed_service_identity(monkeypatch):
    client = TestClient(app)
    path = '/internal/kiara/personal-sessions'
    monkeypatch.delenv('AGENT_KIARA_KEY', raising=False)
    assert client.get(path).status_code == 404
    key = b'i' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    owner = {'id': 'client-a', 'role': 'owner', 'project_ids': None, 'person_id': None}
    service = {**owner, 'id': 'kiara-service'}
    assert client.get(path, headers={'X-Kiara-Agent-Context': issue(key, 'GET', path, owner)}).status_code == 404
    response = client.get(path, headers={'X-Kiara-Agent-Context': issue(key, 'GET', path, service)})
    assert response.status_code == 200 and isinstance(response.json()['sessions'], list)


def test_project_scope_is_applied_to_portfolio_and_direct_access(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv('AGENT_KIARA_KEY', raising=False)
    code = uuid.uuid4().hex[:10]
    projects = [client.post('/api/v1/projects', json={'code': code + str(index), 'title': 'Test'}).json()['id']
                for index in range(2)]
    brain_id = client.get(f'/api/v1/projects/{projects[0]}/brain').json()['brain_project_id']
    assert brain_id
    key = b'z' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    operator = {'id': 'client-a', 'role': 'reader', 'project_ids': [projects[0]], 'person_id': None}

    def get(target):
        return client.get(target, headers={'X-Kiara-Agent-Context': issue(key, 'GET', target, operator)})

    response = get('/api/v1/portfolio')
    assert response.status_code == 200
    assert [item['id'] for item in response.json()] == [projects[0]]
    catalogue = get('/api/v1/project-catalogue')
    assert catalogue.status_code == 200
    assert catalogue.json() == [{'id': projects[0], 'code': code + '0', 'title': 'Test',
                                  'status': 'active', 'brain_project_id': brain_id}]
    assert get('/api/v1/projects/' + projects[0]).status_code == 200
    assert get('/api/v1/projects/' + projects[1]).status_code == 404

    project_path = '/api/v1/projects/' + projects[0]
    payload = {'status': 'archived'}
    token = issue(key, 'PATCH', project_path, operator)
    assert client.patch(project_path, json=payload, headers={'X-Kiara-Agent-Context': token}).status_code == 403
    editor = {**operator, 'role': 'editor'}
    token = issue(key, 'PATCH', project_path, editor)
    assert client.patch(project_path, json=payload, headers={'X-Kiara-Agent-Context': token}).status_code == 200
    assert get('/api/v1/project-catalogue').json()[0]['status'] == 'archived'

    create_path = '/api/v1/projects'
    new_project = {'title': 'Nouveau projet Kiara'}
    token = issue(key, 'POST', create_path, editor)
    assert client.post(create_path, json=new_project, headers={'X-Kiara-Agent-Context': token}).status_code == 403
    owner = {**operator, 'role': 'owner', 'project_ids': None}
    token = issue(key, 'POST', create_path, owner)
    created = client.post(create_path, json=new_project, headers={'X-Kiara-Agent-Context': token})
    assert created.status_code == 201
    token = issue(key, 'GET', '/api/v1/project-catalogue', owner)
    visible = client.get('/api/v1/project-catalogue', headers={'X-Kiara-Agent-Context': token}).json()
    assert any(row['id'] == created.json()['id'] and row['title'] == new_project['title'] for row in visible)


def test_scoped_reader_creates_reserved_project_without_changing_edit_access(monkeypatch):
    key = b'p' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    identifier = str(uuid.uuid4())
    session = {'id': 'reader-creation', 'role': 'reader', 'project_ids': [identifier], 'person_id': None}
    client = TestClient(app)

    def request(method, path, **kwargs):
        context = issue(key, method, path, session)
        return client.request(method, path, headers={'X-Kiara-Agent-Context': context}, **kwargs)

    other = f'/internal/kiara/project-creation/{uuid.uuid4()}'
    assert request('POST', other, json={'title': 'Hors du périmètre'}).status_code == 404
    path = f'/internal/kiara/project-creation/{identifier}'
    response = request('POST', path, json={'title': 'Projet de recette pour un lecteur'})
    assert response.status_code == 201
    assert response.json()['id'] == identifier
    link = request('GET', f'/api/v1/projects/{identifier}/brain').json()
    assert link['linked'] and link['brain_project_id']
    assert request('POST', path, json={'title': 'Tentative de doublon'}).status_code == 409
    catalogue = request('GET', '/api/v1/project-catalogue').json()
    assert [row['id'] for row in catalogue] == [identifier]
    assert request('PATCH', f'/api/v1/projects/{identifier}', json={'title': 'Modification'}).status_code == 403
    assert request('POST', '/api/v1/projects/import', json={'folder': 'C:/exemple'}).status_code == 403


def test_managed_capture_status_does_not_claim_server_devices(monkeypatch):
    from app.services import native_audio

    key = b'n' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    monkeypatch.setattr(native_audio, '_inventory', {'installed': True})
    operator = {'id': 'client-a', 'role': 'owner', 'project_ids': None, 'person_id': None}
    path = '/api/v1/workspace/native-capture'
    response = TestClient(app).get(path, headers={'X-Kiara-Agent-Context': issue(key, 'GET', path, operator)})
    assert response.status_code == 200
    value = response.json()
    assert value['installed'] is False and value['ready'] is False and value['devices'] == []
    assert isinstance(value['owners'], list) and isinstance(value['recovery'], list)


def test_kiara_chat_context_resolves_only_the_authorized_erp_project(monkeypatch):
    from app.routers import kiara_admin
    from backend.app.db import SessionLocal
    from backend.app.models import BrainLink, Project

    brain_id = str(uuid.uuid4())
    with SessionLocal.begin() as db:
        project = Project(title='Recette Agent')
        other = Project(title='Autre projet')
        db.add_all([project, other])
        db.flush()
        project_id, other_id = project.id, other.id
        db.add(BrainLink(project_id=project_id, brain_project_id=brain_id))

    calls = []

    async def search(db, **query):
        calls.append(query)
        return {'items': [{'title': 'Note', 'excerpt': 'Extrait', 'level': 'validated'}]}

    monkeypatch.setattr(kiara_admin, 'search', search)
    key = b'c' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    operator = {'id': 'client-a', 'role': 'reader', 'project_ids': [project_id], 'person_id': None}
    client = TestClient(app)

    def request(project):
        path = f'/internal/kiara/projects/{project}/context?q=essai'
        return client.get(path, headers={'X-Kiara-Agent-Context': issue(key, 'GET', path, operator)})

    assert request(other_id).status_code == 404
    response = request(project_id)
    assert response.status_code == 200
    assert response.json()['items'][0]['level'] == 'validated'
    assert calls == [{'query': 'essai', 'project_id': brain_id, 'limit': 18}]
    with SessionLocal.begin() as db:
        db.get(Project, project_id).status = 'archived'
    assert request(project_id).status_code == 409
    assert len(calls) == 1


def test_kiara_chat_context_keeps_shared_brain_sources_in_the_selected_affair(monkeypatch):
    from app.db import SessionLocal as BrainSession
    from app.models import Project as BrainProject, Source
    from app.routers import kiara_admin
    from app.services.project_access import filter_sources
    from backend.app.db import SessionLocal
    from backend.app.models import BrainLink, Project
    from backend.app.services.project_operator import current_operator

    brain_id = str(uuid.uuid4())
    with SessionLocal.begin() as db:
        first = Project(title='Affaire Alpha')
        second = Project(title='Affaire Bravo')
        db.add_all([first, second])
        db.flush()
        first_id, second_id = first.id, second.id
        db.add_all([BrainLink(project_id=project, brain_project_id=brain_id)
                    for project in (first_id, second_id)])
    with BrainSession.begin() as db:
        db.add(BrainProject(id=brain_id, name='Connaissance partagée', code='PARTAGEE'))
        db.flush()
        for erp, label in ((first_id, 'ALPHA'), (second_id, 'BRAVO')):
            db.add(Source(project_id=brain_id, status='resolved', source_type='document',
                          original_uri='test://shared', sha256=uuid.uuid4().hex,
                          source_metadata={'erp_project_id': erp, 'label': label}))

    scopes = []

    async def search(db, *, query, project_id=None, **ignored):
        assert project_id == brain_id
        scopes.append(current_operator().project_ids)
        visible = filter_sources(db.query(Source).filter(Source.project_id == project_id)).all()
        return {'items': [{'title': row.source_metadata['label'],
                           'excerpt': row.source_metadata['label'], 'level': 'validated'}
                          for row in visible]}

    monkeypatch.setattr(kiara_admin, 'search', search)
    monkeypatch.setattr('backend.app.routers.project_autonomy.conversation_reading', lambda *a, **k: None)
    key = b's' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    owner = {'id': 'client-a', 'role': 'owner', 'project_ids': None, 'person_id': None}
    client = TestClient(app)

    def request(project):
        path = f'/internal/kiara/projects/{project}/context'
        token = issue(key, 'POST', path, owner)
        return client.post(path, json={'query': 'preuve'}, headers={'X-Kiara-Agent-Context': token})

    answers = {project: [item['title'] for item in request(project).json()['items']]
               for project in (first_id, second_id)}
    assert answers == {first_id: ['ALPHA'], second_id: ['BRAVO']}
    assert scopes == [frozenset({first_id}), frozenset({second_id})]
    # The former companion sent the Brain identifier: the context route only
    # answers for an ERP affair, never for a shared knowledge base.
    assert request(brain_id).status_code == 404
    assert scopes == [frozenset({first_id}), frozenset({second_id})]


def test_kiara_publication_keeps_erp_scope_and_private_history(monkeypatch):
    from backend.app.db import SessionLocal
    from backend.app.models import Project

    with SessionLocal.begin() as db:
        projects = [Project(title='Publication Kiara') for _ in range(2)]
        db.add_all(projects)
        db.flush()
        source, destination = (project.id for project in projects)
    key = b'p' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    operator = {'id': 'device-a', 'role': 'editor', 'project_ids': [source, destination], 'person_id': None}
    client = TestClient(app)
    identity = uuid.uuid4().hex

    def request(method, path, body=None, actor=operator):
        token = issue(key, method, path, actor)
        return client.request(method, path, json=body, headers={'X-Kiara-Agent-Context': token})

    path = f'/internal/kiara/projects/{source}/conversations'
    new_path = f'/internal/kiara/projects/{destination}/conversations'
    save = {'action': 'conversation_save', 'id': identity, 'title': 'Discussion',
            'messages': [{'role': 'user', 'content': 'Texte privé'}]}
    assert request('POST', path, save, {**operator, 'role': 'reader'}).status_code == 403
    assert request('POST', path, save).json() == {'revision': 1}
    assert request('POST', path, save).status_code == 409
    other = {**operator, 'id': 'device-b'}
    assert request('GET', path + '?id=' + identity, actor=other).status_code == 404
    assert request('GET', '/internal/kiara/conversations', actor=other).json() == []
    move = {'action': 'conversation_move', 'id': identity, 'destination': destination, 'revision': 1}
    assert request('POST', path, move, {**operator, 'project_ids': [source]}).status_code == 404
    assert request('POST', path, move).json() == {'revision': 2}
    assert request('GET', new_path + '?id=' + identity).json()['messages'] == save['messages']
    assert request('GET', '/internal/kiara/conversations', actor={**operator, 'project_ids': [source]}).json() == []
    archive = {'action': 'conversation_archive', 'id': identity, 'archived': True, 'revision': 2}
    assert request('POST', new_path, archive).json() == {'revision': 3}
    assert request('GET', '/internal/kiara/conversations').json()[0]['archived'] is True
    remove = {'action': 'conversation_delete', 'id': identity, 'revision': 3}
    assert request('POST', new_path, remove).json() == {'deleted': True}
    assert request('GET', '/internal/kiara/conversations').json() == []


def test_kiara_project_memories_require_scope_device_and_current_revision(monkeypatch):
    from backend.app.db import SessionLocal
    from backend.app.models import Project

    with SessionLocal.begin() as db:
        project = Project(title='Mémoires Kiara')
        db.add(project)
        db.flush()
        project_id = project.id
    key = b'm' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    device = {'id': 'device-a', 'role': 'editor', 'project_ids': [project_id], 'person_id': None}
    client = TestClient(app)
    path = f'/internal/kiara/projects/{project_id}/memories'
    index = f'/internal/kiara/memories?project={project_id}'

    def request(method, route, body=None, actor=device):
        return client.request(method, route, json=body,
                              headers={'X-Kiara-Agent-Context': issue(key, method, route, actor)})

    create = {'action': 'memory_create', 'text': 'Préférence privée'}
    assert request('POST', path, create, {**device, 'role': 'reader'}).status_code == 403
    added = request('POST', path, create)
    assert added.status_code == 200
    record = added.json()
    assert request('GET', index, actor={**device, 'id': 'device-b'}).json() == []
    assert request('GET', index, actor={**device, 'project_ids': []}).status_code == 404
    change = {'action': 'memory_save', **record, 'text': 'Préférence corrigée'}
    assert request('POST', path, change).json() == {'revision': '2'}
    assert request('POST', path, change).status_code == 409
    assert request('GET', index).json()[0]['text'] == 'Préférence corrigée'
    remove = {'action': 'memory_delete', 'id': record['id'], 'revision': '2'}
    assert request('POST', path, remove).json() == {'deleted': True}
    assert request('GET', index).json() == []


def test_personal_identities_are_scoped_by_server_ownership_not_by_the_gateway(monkeypatch):
    """Un accès Kiara réel ne reçoit que les projets que le serveur lui attribue."""
    from backend.app.db import SessionLocal
    from backend.app.models import BrainLink, Project, ProjectOwnership

    alpha, bravo = uuid.uuid4().hex[:16], uuid.uuid4().hex[:16]
    newcomer = uuid.uuid4().hex[:16]
    brain = {owner: str(uuid.uuid4()) for owner in (alpha, bravo)}
    with SessionLocal.begin() as db:
        for owner in (alpha, bravo):
            project = Project(title='Affaire de ' + owner)
            db.add(project)
            db.flush()
            db.add_all([ProjectOwnership(project_id=project.id, owner_id=owner),
                        BrainLink(project_id=project.id, brain_project_id=brain[owner])])
            brain[owner] = (brain[owner], project.id)
    own = {owner: project for owner, (_, project) in brain.items()}
    key = b'o' * 32
    monkeypatch.setenv('AGENT_KIARA_KEY', key.hex())
    client = TestClient(app)

    def request(method, path, actor, body=None):
        token = issue(key, method, path, actor)
        return client.request(method, path, json=body, headers={'X-Kiara-Agent-Context': token})

    def owner(identity, role='owner'):
        return {'id': identity, 'role': role, 'project_ids': None, 'person_id': None}

    for identity in (alpha, bravo):
        session = request('GET', '/api/v1/session', owner(identity)).json()['operator']
        assert session['project_ids'] == [own[identity]]
        assert session['can_create_project'] is True
        assert session['can_administer'] is False
        catalogue = request('GET', '/api/v1/project-catalogue', owner(identity)).json()
        assert [row['id'] for row in catalogue] == [own[identity]]
        assert [row['id'] for row in request('GET', '/api/v1/portfolio', owner(identity)).json()] == [
            own[identity]]
        assert request('GET', '/api/v1/projects/' + own[identity], owner(identity)).status_code == 200
        assert request('PATCH', '/api/v1/projects/' + own[identity], owner(identity),
                       {'title': 'Titre ' + identity[:4]}).status_code == 200
        # La réponse d'autonomie porte l'affaire ERP dans son corps : propre et
        # conforme, elle atteint le domaine au lieu d'un refus de connaissance.
        reply_path = f'/api/v1/projects/{own[identity]}/autonomy/dialog/reply'
        reply = {'project_id': own[identity], 'questions': [{'key': 'a' * 64, 'revision': 0}],
                 'text': 'Réponse de recette.'}
        reached = request('POST', reply_path, owner(identity), reply)
        assert reached.status_code == 404
        assert reached.json()['detail'] == 'Question introuvable dans ce projet.'

    # Ni lecture directe, ni recherche, ni connaissance, ni contexte hors attribution.
    foreign = {alpha: bravo, bravo: alpha}
    for identity in (alpha, bravo):
        other = foreign[identity]
        assert request('GET', '/api/v1/projects/' + own[other], owner(identity)).status_code == 404
        assert request('PATCH', '/api/v1/projects/' + own[other], owner(identity),
                       {'title': 'Intrusion'}).status_code == 404
        assert request('GET', '/v1/sources?project_id=' + brain[other][0], owner(identity)).status_code == 404
        assert request('GET', f'/internal/kiara/projects/{own[other]}/context', owner(identity)).status_code == 404
        assert request('GET', f'/internal/kiara/memories?project={own[other]}',
                       owner(identity)).status_code == 404
        # Un autre projet ERP, dans le chemin ou dans le corps, reste refusé.
        assert request('POST', f'/api/v1/projects/{own[other]}/autonomy/dialog/reply', owner(identity),
                       {'project_id': own[other], 'questions': [{'key': 'a' * 64, 'revision': 0}],
                        'text': 'Réponse de recette.'}).status_code == 404
        assert request('POST', f'/api/v1/projects/{own[identity]}/autonomy/dialog/reply', owner(identity),
                       {'project_id': own[other], 'questions': [{'key': 'a' * 64, 'revision': 0}],
                        'text': 'Réponse de recette.'}).status_code == 404

    # Guard direct : sur cette route ERP explicite, seul le corps est contrôlé
    # avec le périmètre ERP, sans exiger un identifiant de connaissance.
    from app.services.project_access import authorize
    from backend.app.services.project_operator import Operator, operator_context
    reply_route = f'/api/v1/projects/{own[alpha]}/autonomy/dialog/reply'
    with operator_context(Operator('recette', 'owner', frozenset({own[alpha]}))):
        authorize('POST', reply_route, body={'project_id': own[alpha]})
        with pytest.raises(HTTPException) as denied:
            authorize('POST', reply_route, body={'project_id': own[bravo]})
        with pytest.raises(HTTPException) as denied_brain:
            authorize('POST', reply_route,
                      body={'project_id': own[alpha], 'brain_project_id': brain[bravo][0]})
    assert denied.value.status_code == 404
    assert denied_brain.value.status_code == 404

    assert request('GET', '/api/v1/project-catalogue', owner(newcomer)).json() == []
    assert request('GET', '/api/v1/portfolio', owner(newcomer)).json() == []
    session = request('GET', '/api/v1/session', owner(newcomer)).json()['operator']
    assert session['project_ids'] == [] and session['can_administer'] is False
    assert request('PATCH', '/api/v1/projects/' + own[alpha], owner(newcomer), {'title': 'Intrusion'}).status_code == 404

    # Le périmètre signé reste une borne : une portée large ne l'élargit jamais.
    narrowed = {**owner(alpha), 'project_ids': [own[bravo]]}
    assert request('GET', '/api/v1/project-catalogue', narrowed).json() == []

    # Création manuelle atomique par l'un, invisible pour l'autre.
    created = request('POST', '/api/v1/projects', owner(alpha), {'title': 'Affaire créée par A'})
    assert created.status_code == 201
    identifier = created.json()['id']
    with SessionLocal() as db:
        assert db.get(ProjectOwnership, identifier).owner_id == alpha
        assert db.query(BrainLink).filter_by(project_id=identifier).count() == 1
    assert identifier in [row['id'] for row in request('GET', '/api/v1/project-catalogue', owner(alpha)).json()]
    assert identifier not in [row['id'] for row in request('GET', '/api/v1/project-catalogue', owner(bravo)).json()]
    assert request('GET', '/api/v1/projects/' + identifier, owner(bravo)).status_code == 404
    # Ni dossier serveur, ni import, ni rattachement pour un compte personnel.
    assert request('POST', '/api/v1/projects', owner(alpha),
                   {'title': 'Dossier', 'folder_name': 'Client'}).status_code == 403
    assert request('POST', '/api/v1/projects/import', owner(alpha), {'folder': 'C:/exemple'}).status_code == 403
    assert request('PATCH', '/api/v1/projects/' + identifier + '/brain', owner(alpha), {}).status_code == 403
    # Un lecteur personnel ne crée pas.
    reader = owner(alpha, 'reader')
    assert request('POST', '/api/v1/projects', reader, {'title': 'Interdit'}).status_code == 403
    assert request('GET', '/api/v1/session', reader).json()['operator']['can_create_project'] is False

    # Les identités techniques et les anciens contextes non hexadécimaux gardent leur portée signée.
    service = {'id': 'kiara-service', 'role': 'owner', 'project_ids': None, 'person_id': None}
    visible = [row['id'] for row in request('GET', '/api/v1/project-catalogue', service).json()]
    assert {own[alpha], own[bravo], identifier} <= set(visible)
    legacy = {'id': 'device-a', 'role': 'owner', 'project_ids': None, 'person_id': None}
    assert {own[alpha], own[bravo]} <= {row['id'] for row in
                                        request('GET', '/api/v1/project-catalogue', legacy).json()}


def test_mail_projects_remain_separate_for_two_accounts_and_an_empty_account(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("AGENT_KIARA_KEY", raising=False)
    projects = []
    for _ in range(2):
        project = client.post("/api/v1/projects", json={"code": uuid.uuid4().hex, "title": "Affaire fictive"}).json()["id"]
        brain = client.get(f"/api/v1/projects/{project}/brain").json()["brain_project_id"]
        projects.append((project, brain))

    key = b"q" * 32
    monkeypatch.setenv("AGENT_KIARA_KEY", key.hex())
    for account, allowed in enumerate(([projects[0][0]], [projects[1][0]], [])):
        operator = {"id": f"compte-test-{account}", "role": "reader", "project_ids": allowed, "person_id": None}
        def request(method, path, **kwargs):
            headers = {"X-Kiara-Agent-Context": issue(key, method, path, operator)}
            return client.request(method, path, headers=headers, **kwargs)
        catalogue = request("GET", "/api/v1/project-catalogue")
        assert catalogue.status_code == 200 and [row["id"] for row in catalogue.json()] == allowed
        for project, brain in projects:
            direct = request("GET", f"/api/v1/projects/{project}")
            assert direct.status_code == (200 if project in allowed else 404)
            if project not in allowed:
                assert request("GET", f"/internal/kiara/projects/{project}/context?q=essai").status_code == 404
                assert request("POST", "/v1/projects/chat", json={"query": "Essai", "project_id": brain}).status_code == 404
