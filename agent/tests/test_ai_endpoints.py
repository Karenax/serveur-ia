"""The configured provider destination is revalidated before every use."""
import pytest

from app.services import ai_client, ai_endpoints, connection_health


def _forbid_request(*_args, **_kwargs):
    pytest.fail("Une destination non approuvée ne doit pas ouvrir de connexion.")


def test_legacy_settings_require_the_exact_approved_base_at_use(monkeypatch):
    monkeypatch.delenv(ai_endpoints.ALLOWED_ENDPOINTS_ENV, raising=False)
    monkeypatch.setattr(ai_client.ai_routing, "resolve", lambda value: value)
    legacy = {
        "enabled": True, "provider": "openai_compatible", "model": "fixture",
        "base_url": "https://unapproved.example.test/api", "api_key": "fictive",
    }
    memory = {"embedding_endpoint": legacy["base_url"], "embedding_model": "fixture"}
    monkeypatch.setattr(ai_client, "_post_json", _forbid_request)
    monkeypatch.setattr(connection_health, "http_json", _forbid_request)

    assert not ai_client.check_connection(legacy)["ok"]
    with pytest.raises(ValueError, match="non autorisée"):
        ai_client.chat_text(legacy, [{"role": "user", "content": "Question fictive"}],
                            raise_errors=True)
    with pytest.raises(ValueError, match="non autorisée"):
        connection_health.llm_check(legacy)
    with pytest.raises(ValueError, match="non autorisée"):
        connection_health.embedding_check(legacy, memory)


def test_exact_approved_base_still_serves_its_fixed_route(monkeypatch):
    endpoint = "https://provider.test/approved"
    monkeypatch.setenv(ai_endpoints.ALLOWED_ENDPOINTS_ENV, '["https://provider.test/approved"]')
    assert ai_endpoints.allowed_endpoint(endpoint) == endpoint
    assert ai_endpoints.allowed_endpoint(
        endpoint + "/v1/chat/completions", request_url=True)
    with pytest.raises(ValueError, match="non autorisée"):
        ai_endpoints.allowed_endpoint("https://provider.test/approved/legacy")
    with pytest.raises(ValueError, match="non autorisée"):
        ai_endpoints.allowed_endpoint("https://other.test/approved/v1/chat/completions",
                                      request_url=True)


def test_unapproved_fallback_is_refused_before_any_request(monkeypatch):
    monkeypatch.setenv(ai_endpoints.ALLOWED_ENDPOINTS_ENV, '["https://primary.test/api"]')
    cfg = {"enabled": True, "provider": "openai_compatible",
           "base_url": "https://primary.test/api", "model": "principal"}
    monkeypatch.setattr(ai_client, "_post_json", _forbid_request)
    monkeypatch.setattr(ai_client.ai_routing, "resolve", lambda _cfg: {
        "using_fallback": True, "base_url": "https://unapproved.example.test",
        "model": "rescue", "provider": "openai_compatible",
    })
    with pytest.raises(ValueError, match="non autorisée"):
        ai_client._post_llm(cfg, "https://primary.test/api/v1/chat/completions", {})


def test_loopback_fallback_remains_available(monkeypatch):
    assert ai_endpoints.allowed_endpoint(
        "http://127.0.0.1:1234", loopback_only=True) == "http://127.0.0.1:1234"
    assert ai_endpoints.allowed_endpoint(
        "http://[::1]:1234", loopback_only=True) == "http://[::1]:1234"
