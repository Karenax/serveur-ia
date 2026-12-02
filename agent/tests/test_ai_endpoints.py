from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.error import HTTPError

from pydantic import ValidationError
import pytest

from app.routers.settings import AISettings, MemorySettings
from app.services import ai_endpoints
from backend.app.routers.brain import BrainAiSettings, BrainMemorySettings


def test_approved_settings_and_legacy_settings_use_the_same_policy(monkeypatch):
    endpoint = 'https://models.example.test/api'
    monkeypatch.setenv(ai_endpoints.ALLOWED_ENDPOINTS_ENV, '["https://models.example.test/api"]')
    assert AISettings(base_url=endpoint).base_url == endpoint
    assert MemorySettings(embedding_endpoint=endpoint).embedding_endpoint == endpoint
    assert ai_endpoints.allowed_endpoint(endpoint + '/v1/embeddings', request_url=True)
    assert MemorySettings().embedding_endpoint == 'http://127.0.0.1:1234'
    assert AISettings(base_url='http://127.0.0.1:8766').base_url == 'http://127.0.0.1:8766'
    with pytest.raises(ValidationError):
        BrainAiSettings(provider='openai_compatible', base_url='https://other.example.test', model='fictif')
    with pytest.raises(ValidationError):
        BrainMemorySettings(embedding_endpoint='http://models.example.test/api')


def test_existing_destination_is_checked_before_opening_a_connection(monkeypatch):
    from app.services import connection_health

    monkeypatch.delenv(ai_endpoints.ALLOWED_ENDPOINTS_ENV, raising=False)
    monkeypatch.setattr(ai_endpoints._opener, 'open', lambda *_args, **_kw: pytest.fail('Connexion inattendue.'))
    outcome = connection_health.guarded(connection_health.llm_check, {
        'enabled': True, 'provider': 'openai_compatible', 'model': 'fictif',
        'base_url': 'https://unapproved.example.test/api', 'api_key': 'fictive',
    })
    assert outcome['state'] == 'error'


def test_provider_client_does_not_follow_redirects():
    paths = []

    class Fixture(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            paths.append(self.path)
            self.send_response(302)
            self.send_header('Location', '/destination')
            self.end_headers()

    with HTTPServer(('127.0.0.1', 0), Fixture) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            address = f'http://127.0.0.1:{server.server_port}/models'
            with pytest.raises(HTTPError) as error:
                ai_endpoints.open_provider_request(address, timeout=1)
            with error.value as response:
                assert response.code == 302
            assert paths == ['/models']
        finally:
            server.shutdown()
            worker.join(3)


def test_changing_provider_destination_requires_resupplying_the_key(monkeypatch):
    from app.db import SessionLocal
    from app.services import settings_service

    monkeypatch.delenv('PB_API_KEY', raising=False)
    monkeypatch.delenv('AGENT_KIARA_INFERENCE_URL', raising=False)
    with SessionLocal() as db:
        settings_service.save_section(db, 'ai', {'base_url': 'http://127.0.0.1:1234', 'api_key': 'fictive'})
        assert settings_service.get_section(db, 'ai')['api_key'] == 'fictive'
        settings_service.save_section(db, 'ai', {'base_url': 'http://127.0.0.1:11434'})
        assert not settings_service.get_section(db, 'ai')['api_key']
