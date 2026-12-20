"""Server-controlled destinations for provider requests."""

import ipaddress
import json
import os
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


DEFAULT_EMBEDDING_ENDPOINT = 'http://127.0.0.1:1234'
ALLOWED_ENDPOINTS_ENV = 'AGENT_AI_ALLOWED_ENDPOINTS'


def _parts(value):
    invalid = 'Adresse du serveur IA invalide.'
    if (not isinstance(value, str) or not value or len(value) > 1024
            or any(character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value)
            or any(character in value for character in '\\?#')):
        raise ValueError(invalid)
    try:
        parsed = urlsplit(value)
        hostname, port = parsed.hostname, parsed.port
    except ValueError:
        raise ValueError(invalid) from None
    if (parsed.scheme not in {'http', 'https'} or not hostname or not hostname.isascii()
            or parsed.username is not None or parsed.password is not None or port == 0
            or '%' in parsed.path or '//' in parsed.path
            or any(piece in {'.', '..'} for piece in parsed.path.split('/'))):
        raise ValueError(invalid)
    port = port or (443 if parsed.scheme == 'https' else 80)
    return parsed.scheme, hostname, port, parsed.path.rstrip('/')


def _loopback(hostname):
    if hostname == 'localhost':
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _approved():
    try:
        candidates = json.loads(os.environ.get(ALLOWED_ENDPOINTS_ENV, '[]'))
        if not isinstance(candidates, list):
            raise ValueError()
        endpoints = [_parts(item) for item in candidates]
        if any(scheme != 'https' for scheme, _, _, _ in endpoints):
            raise ValueError()
    except ValueError:
        raise ValueError('Liste serveur des destinations IA invalide.') from None
    return endpoints


def allowed_endpoint(value, *, request_url=False, loopback_only=False):
    """Allow an exact configured API base, or its fixed route at request time."""
    parts = _parts(value)
    scheme, hostname, _, path = parts
    if _loopback(hostname):
        return value.rstrip('/')
    if not loopback_only and scheme == 'https':
        for approved in _approved():
            if parts[:3] == approved[:3] and (path == approved[3] or (
                    request_url and path.startswith(approved[3] + '/'))):
                return value.rstrip('/')
    raise ValueError('Destination IA non autorisée par la configuration du serveur.')


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = build_opener(ProxyHandler({}), _NoRedirect())


def open_provider_request(request, *, timeout):
    url = request.full_url if isinstance(request, Request) else request
    allowed_endpoint(url, request_url=True)
    return _opener.open(request, timeout=timeout)
