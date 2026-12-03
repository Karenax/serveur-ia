"""Brain and ERP settings share authorization, key masking and probe results."""
from io import BytesIO
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import ai_client, connection_health, local_dispatch
from backend.app.routers import brain


ERP_SETTINGS = '/api/v1/brain/ai-settings'
ERP_TEST = '/api/v1/brain/ai-test'
BRAIN_SETTINGS = '/v1/settings'
BRAIN_AI = '/v1/settings/ai'
BRAIN_TEST = '/v1/settings/ai/test'
FIXTURE_KEY = 'cle-uniquement-fictive'


def _deny_internal_dispatch(*args, **kwargs):
    pytest.fail('Le transport HTTP doit contourner le pont interne')


def test_ai_settings_through_both_facades_keep_key_and_record_probe(monkeypatch):
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    monkeypatch.delenv('PB_API_KEY', raising=False)
    monkeypatch.delenv('AGENT_KIARA_INFERENCE_URL', raising=False)
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'internal')
    monkeypatch.setattr(connection_health, '_last_llm_test', {})
    model = {'provider': 'openai_compatible', 'model': 'modèle-fictif',
             'base_url': 'http://127.0.0.1:9', 'enabled': True}
    http = TestClient(app)

    saved = http.put(BRAIN_AI, json={**model, 'api_key': FIXTURE_KEY})
    assert saved.status_code == 200 and saved.json()['api_key_set'] is True
    assert 'api_key' not in saved.json() and FIXTURE_KEY not in saved.text
    updated = http.put(ERP_SETTINGS, json={**model, 'api_key': ''})
    assert updated.status_code == 200 and updated.json() == saved.json()

    raw_settings = http.get(BRAIN_SETTINGS)
    assert raw_settings.status_code == 200
    assert raw_settings.json() == local_dispatch.call('GET', BRAIN_SETTINGS)
    assert FIXTURE_KEY not in raw_settings.text
    assert http.get(ERP_SETTINGS).json()['api_key_set'] is True
    assert 'api_key' not in http.get(ERP_SETTINGS).json()
    assert FIXTURE_KEY not in http.get(ERP_SETTINGS).text

    calls = []

    def pretend_connection(config):
        assert config['api_key'] == FIXTURE_KEY
        assert config['model'] == model['model']
        calls.append(config['provider'])
        return {'ok': True, 'reply': 'Réponse de recette'}

    monkeypatch.setattr(ai_client, 'check_connection', pretend_connection)
    direct = http.post(BRAIN_TEST)
    assert direct.status_code == 200
    bridged = http.post(ERP_TEST)
    assert bridged.status_code == 200 and bridged.json() == direct.json()
    assert calls == ['openai_compatible', 'openai_compatible']
    assert connection_health._last_llm_test['value']['state'] == 'ok'
    assert FIXTURE_KEY not in json.dumps(connection_health._last_llm_test)

    invalid = {'timeout_s': 0}
    assert http.put(BRAIN_AI, json=invalid).status_code == 422
    with pytest.raises(HTTPException) as bad:
        local_dispatch.call('PUT', BRAIN_AI, invalid)
    assert bad.value.status_code == 422
    cleared = http.put(ERP_SETTINGS, json={**model, 'clear_api_key': True})
    assert cleared.status_code == 200 and cleared.json()['api_key_set'] is False
    assert http.get(BRAIN_SETTINGS).json()['ai']['api_key_set'] is False


@pytest.mark.parametrize('role,scope', [('reader', None), ('owner', '[]')])
def test_narrowed_operators_cannot_read_modify_or_probe_settings(monkeypatch, role, scope):
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', role)
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    if scope is not None:
        monkeypatch.setenv('AGENT_OPERATOR_PROJECT_IDS', scope)
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'internal')
    monkeypatch.setattr(ai_client, 'check_connection', lambda *args: pytest.fail('Sondage interdit'))
    http = TestClient(app)
    for method, native, bridged in (('GET', BRAIN_SETTINGS, ERP_SETTINGS), ('PUT', BRAIN_AI, ERP_SETTINGS),
                                    ('POST', BRAIN_TEST, ERP_TEST)):
        assert http.request(method, native).status_code == 403
        assert http.request(method, bridged).status_code == 403
        with pytest.raises(HTTPException) as refused:
            local_dispatch.call(method, native, {})
        assert refused.value.status_code == 403


def test_erp_settings_keeps_explicit_http_transport(monkeypatch):
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'owner')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'http')
    monkeypatch.setenv('MINIPILOT_BRAIN_URL', 'http://127.0.0.1:9')
    monkeypatch.setattr(local_dispatch, 'call', _deny_internal_dispatch)
    http = TestClient(app)
    payload = {'provider': 'none', 'base_url': 'http://127.0.0.1:9', 'model': 'fictif'}
    calls = []

    def fake_urlopen(request, *, timeout):
        url = urlsplit(request.full_url)
        assert (url.hostname, url.port) == ('127.0.0.1', 9)
        data = json.loads(request.data) if request.data is not None else None
        calls.append((request.get_method(), url.path, timeout, data))
        reply = {'ai': {**payload, 'api_key_set': True}} if url.path == BRAIN_SETTINGS else {'ok': True}
        return BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(brain.urllib.request, 'urlopen', fake_urlopen)
    assert http.get(ERP_SETTINGS).json()['api_key_set'] is True
    assert http.put(ERP_SETTINGS, json={**payload, 'api_key': ''}).json() == {'ok': True}
    assert http.post(ERP_TEST).json() == {'ok': True}
    assert calls == [('GET', BRAIN_SETTINGS, 10, None), ('PUT', BRAIN_AI, 15, payload),
                     ('POST', BRAIN_TEST, 90, {})]


@pytest.mark.parametrize('upstream_status,expected_status', [(404, 404), (500, 502), (None, 502)])
def test_http_transport_returns_a_reference_without_upstream_details(
        monkeypatch, caplog, upstream_status, expected_status):
    monkeypatch.setenv('AGENT_OPERATOR_ROLE', 'reader')
    monkeypatch.delenv('AGENT_OPERATOR_PROJECT_IDS', raising=False)
    monkeypatch.setenv('AGENT_BRAIN_TRANSPORT', 'http')
    endpoint = 'http://127.0.0.1:49191'
    monkeypatch.setenv('MINIPILOT_BRAIN_URL', endpoint)
    private = f'{endpoint} D:/stockage-fictif/projets.db {FIXTURE_KEY}'
    body = BytesIO(private.encode())

    def upstream(request, *, timeout):
        if upstream_status is None:
            raise URLError(private)
        raise HTTPError(request.full_url, upstream_status, private, {}, body)

    monkeypatch.setattr(brain.urllib.request, 'urlopen', upstream)
    response = TestClient(app).get('/api/v1/brain/projects')
    assert response.status_code == expected_status
    reference = re.search(r'Référence ([0-9a-f]{12})\.$', response.json()['detail'])
    assert reference and f'[{reference[1]}]' in caplog.text
    for marker in (endpoint, 'D:/stockage-fictif', FIXTURE_KEY):
        assert marker not in response.text and marker not in caplog.text
    if upstream_status is not None:
        assert body.closed
