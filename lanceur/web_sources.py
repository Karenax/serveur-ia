"""Recherche Internet générique du portail Kiara, sans runtime Hermes.

Le fournisseur est injecté par l'appelant (tests, connecteur web Kiara). Sans
fournisseur configuré, la recherche est explicitement indisponible : aucun
résultat n'est inventé, aucun détail d'installation ni clé personnelle n'est
lu ou divulgué.
"""
from __future__ import annotations

import ipaddress
from urllib.parse import parse_qsl, unquote, urlsplit


NAMES = frozenset({'web_search', 'web_extract'})
ORIGIN = 'web'
ERROR = 'Recherche Internet indisponible.'
MAX_BYTES = 400_000
_PRIVATE_QUERY = {'access_token', 'api_key', 'apikey', 'auth_token', 'authorization', 'client_secret',
                  'credential', 'credentials', 'jwt', 'password', 'passwd', 'secret', 'session_id',
                  'signature', 'token', 'awsaccesskeyid', 'x_amz_security_token', 'x_amz_signature',
                  'x-amz-signature', 'x-amz-security-token'}


def public_url(value):
    """A public HTTP URL without credentials, private network or personal token."""
    if not isinstance(value, str) or not value or len(value) > 4000 or any(ord(c) < 32 for c in value):
        return False
    try:
        parsed = urlsplit(value)
        hostname = (parsed.hostname or '').lower().rstrip('.')
        if (parsed.scheme not in {'https', 'http'} or not hostname or parsed.username or parsed.password
                or parsed.port not in {None, 80, 443}
                or hostname in {'localhost', 'metadata.google.internal', 'metadata.goog'}
                or hostname.endswith(('.localhost', '.local', '.internal'))
                or any(unquote(key).lower() in _PRIVATE_QUERY and val for key, val in parse_qsl(parsed.query))):
            return False
        try:
            if not ipaddress.ip_address(hostname).is_global:
                return False
        except ValueError:
            if '.' not in hostname:
                return False
        return True
    except (ValueError, UnicodeError):
        return False


def arguments_for(name, value):
    """Validate one bounded web request before it reaches a provider."""
    if name not in NAMES or not isinstance(value, dict):
        raise ValueError('Outil web invalide.')
    if name == 'web_search':
        if set(value) - {'query', 'limit'}:
            raise ValueError('Paramètres de recherche invalides.')
        query, limit = value.get('query'), value.get('limit', 5)
        if (not isinstance(query, str) or not query.strip() or len(query) > 2000 or '\x00' in query
                or type(limit) is not int or not 1 <= limit <= 10):
            raise ValueError('Recherche web hors limites.')
        return {'query': query.strip(), 'limit': limit}
    if set(value) - {'urls', 'char_limit'}:
        raise ValueError('Paramètres de lecture invalides.')
    urls, chars = value.get('urls'), value.get('char_limit', 15000)
    if (not isinstance(urls, list) or not 1 <= len(urls) <= 5
            or type(chars) is not int or not 2000 <= chars <= 50000):
        raise ValueError('Lecture web hors limites.')
    normalized = []
    for item in urls:
        url = (item.get('url') or item.get('href')) if isinstance(item, dict) else item
        if not public_url(url):
            raise ValueError('Seules les URLs web publiques sans identifiants sont autorisées.')
        normalized.append(url)
    return {'urls': normalized, 'char_limit': chars}


def _string(value, maximum):
    return value[:maximum] if isinstance(value, str) else ''


def clean_result(name, value, arguments):
    """Whitelist provider result fields, drop diagnostic exceptions and private paths."""
    if not isinstance(value, dict) or value.get('success') is False or value.get('error'):
        return {'success': False, 'error': ERROR}
    if name == 'web_search':
        data = value.get('data')
        rows = data.get('web') if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return {'success': False, 'error': ERROR}
        items = []
        for row in rows[:arguments['limit']]:
            if isinstance(row, dict) and public_url(row.get('url')):
                items.append({'url': row['url'], 'title': _string(row.get('title'), 500),
                    'description': _string(row.get('description'), 3000), 'position': len(items) + 1})
        return {'success': True, 'data': {'web': items}}
    rows = value.get('results')
    if not isinstance(rows, list):
        return {'success': False, 'error': ERROR}
    items = []
    for row in rows[:5]:
        if not isinstance(row, dict) or not public_url(row.get('url')):
            continue
        error = 'Page inaccessible ou refusée.' if row.get('error') else None
        item = {'url': row['url'], 'title': _string(row.get('title'), 500),
            'content': '' if error else _string(row.get('content'), arguments['char_limit'] + 1000), 'error': error}
        if row.get('truncated') is True:
            item['truncated'] = True
        if row.get('blocked_by_policy'):
            item['blocked_by_policy'] = True
        items.append(item)
    return {'results': items}


def as_sources(name, value, maximum=10):
    """Convert one cleaned web result into citable Kiara sources."""
    if name == 'web_search':
        data = value.get('data') if isinstance(value, dict) else None
        rows = data.get('web', []) if isinstance(value, dict) and value.get('success') is True and isinstance(data, dict) else []
    else:
        rows = value.get('results', []) if isinstance(value, dict) else []
    result = []
    if not isinstance(rows, list):
        return result
    for row in rows[:maximum]:
        if (not isinstance(row, dict) or row.get('error') or row.get('blocked_by_policy')
                or not public_url(row.get('url'))):
            continue
        title = row.get('title')
        passage = row.get('description') if name == 'web_search' else row.get('content')
        result.append({'url': row['url'], 'title': title[:200] if isinstance(title, str) else '',
                       'text': passage[:3000] if isinstance(passage, str) else '',
                       'origin': ORIGIN, 'retrieved': name == 'web_extract'})
    return result


class UnavailableWeb:
    """Aucun fournisseur web Kiara configuré : la recherche reste indisponible."""

    def call(self, name, arguments, cancel=None, valid=None):
        raise ValueError(ERROR)

    def status(self):
        return {'search_backend': '', 'extract_backend': '',
                'search_available': False, 'extract_available': False}


_PROVIDER = None


def configure(value):
    """Install an explicit Kiara web provider, or None for the unavailable state."""
    global _PROVIDER
    if value is not None and not callable(getattr(value, 'call', None)):
        raise ValueError('Fournisseur web invalide.')
    _PROVIDER = value
    return _PROVIDER


def provider():
    """The explicitly configured provider, or None."""
    return _PROVIDER


def active_provider():
    return _PROVIDER if _PROVIDER is not None else UnavailableWeb()
