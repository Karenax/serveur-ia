"""Browser sessions for Kiara on a dedicated HTTPS origin behind a local proxy."""

import hashlib
import html
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from agent_gateway import proxy
from http_boundary import PortalHTTPServer
from kiara_shared.thunderbird import PREFIX as THUNDERBIRD_PREFIX
from releases import DESKTOP_INSTALLER as WINDOWS_INSTALLER, windows_installer


COOKIE = '__Host-kiara-agent'
SESSION_SECONDS = 8 * 60 * 60
WINDOWS_DOWNLOAD = "/telechargements/" + WINDOWS_INSTALLER
LINUX_DOWNLOAD = '/telechargements/kiara-linux-amd64.deb'
OLD_WINDOWS_DOWNLOAD = '/telechargements/Kiara_3.5.63_x64-setup.exe'
PREVIOUS_WINDOWS_DOWNLOAD = '/telechargements/Kiara_4.0.0_x64-setup.exe'
WINDOWS_4_0_33_DOWNLOAD = '/telechargements/Kiara_4.0.33_x64-setup.exe'


class BrowserSessions:
    def __init__(self, path, origin):
        self.path = path
        self.origin = origin
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS portal_sessions (
                digest TEXT PRIMARY KEY, identity TEXT NOT NULL, credential_hash TEXT NOT NULL,
                expires REAL NOT NULL)''')

    def create(self, identity, credential_hash):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('DELETE FROM portal_sessions WHERE expires <= ?', (now,))
            if db.execute('SELECT count(*) FROM portal_sessions').fetchone()[0] >= 4096:
                return None
            db.execute('INSERT INTO portal_sessions VALUES (?, ?, ?, ?)',
                       (self.key(token), identity, credential_hash, now + SESSION_SECONDS))
        return token

    def key(self, token):
        return hashlib.sha256(f'{self.origin}\0{token}'.encode('ascii')).hexdigest()

    def identity(self, token):
        if not token:
            return None
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT identity, credential_hash FROM portal_sessions WHERE digest = ? AND expires > ?',
                              (self.key(token), time.time())).fetchone()

    def remove(self, token):
        if token:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute('DELETE FROM portal_sessions WHERE digest = ?', (self.key(token),))


def validate_origin(origin):
    url = urlsplit(origin)
    if url.scheme != 'https' or not url.hostname or not re.fullmatch(r'[a-zA-Z0-9.-]+(?::[0-9]{1,5})?', url.netloc) or origin != f'https://{url.netloc}':
        raise ValueError('Origine HTTPS du portail Kiara invalide.')
    if url.port is not None and not 1 <= url.port <= 65535:
        raise ValueError('Port HTTPS du portail Kiara invalide.')
    return url


SHARED_PORTAL_PREFIXES = ('/kiara', '/agent')


def portal_prefix(path, prefixes):
    return next((prefix for prefix in prefixes if path == prefix or path.startswith(prefix + '/')), None)


def agent_web_handler(store, origin, prefixes=('',)):
    url = validate_origin(origin)
    sessions = BrowserSessions(Path(store.home) / 'portal-sessions.sqlite3', origin)
    installer = Path(store.home) / "installateurs" / WINDOWS_INSTALLER
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_content(self, code, data, content_type, *, cookie=None, location=None, nonce=None, settings_panel=False):
            self.send_response(code)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            ancestors = "'self'" if settings_panel else "'none'"
            policy = f"default-src 'none'; frame-ancestors {ancestors}; base-uri 'none'; form-action 'self'"
            if nonce:
                policy += f"; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; img-src data: blob:; media-src 'self'"
            self.send_header('Content-Security-Policy', policy)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'same-origin')
            if cookie is not None:
                age = SESSION_SECONDS if cookie else 0
                self.send_header('Set-Cookie', f'{COOKIE}={cookie}; Max-Age={age}; Path=/; Secure; HttpOnly; SameSite=Strict')
            if location is not None:
                self.send_header('Location', location)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(data)

        def respond(self, code, data):
            self.send_content(code, json.dumps(data, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

        def page(self, code=200, message='', signed_in=False, *, windows=False):
            prefix = self.portal_prefix
            action = prefix + '/connexion' + ('?destination=windows' if windows else '')
            content = (
                f'<p><a href="{prefix}/app">Ouvrir Kiara</a></p><form method="post" action="{prefix}/deconnexion">'
                '<button>Se déconnecter</button></form>' if signed_in else
                f'<form method="post" action="{action}">'
                '<label for="access">Clé d’accès Kiara</label> '
                '<input id="access" name="access" type="password" autocomplete="current-password" required maxlength="256"> '
                '<button>Se connecter</button></form>'
            )
            if signed_in and installer.is_file():
                content = (f'<p><a href="{prefix}{WINDOWS_DOWNLOAD}">Télécharger Kiara 4 pour Windows</a></p>'
                           '<p>Installateur non signé. Au premier lancement, sélectionnez votre EXE personnel Kiara.</p>'
                           + content)
            if signed_in and (Path(store.home) / 'installateurs/linux/amd64.json').is_file():
                content += f'<p><a href="{prefix}{LINUX_DOWNLOAD}">Télécharger Kiara pour Debian ou Ubuntu (AMD64)</a></p>'
            status = f'<p role="alert">{html.escape(message)}</p>' if message else ''
            nonce = secrets.token_urlsafe(24)
            style = (
                'html{color-scheme:light dark}body{margin:0;padding:32px;min-height:100vh;'
                'box-sizing:border-box;display:grid;place-items:center;font:15px/1.5 "Segoe UI",system-ui,sans-serif}'
                'main{width:min(100%,410px);padding:26px;box-sizing:border-box;border:1px solid GrayText;'
                'border-radius:12px;background:Canvas;color:CanvasText}'
                'h1{margin:0 0 20px;font-size:26px}form{display:grid;gap:9px} [role=alert]{font-weight:600}'
                'input,button{font:inherit;padding:9px 12px;border:1px solid GrayText;border-radius:6px}'
                'button{background:CanvasText;color:Canvas;justify-self:start;cursor:pointer}'
                ':focus-visible{outline:2px solid Highlight;outline-offset:3px}'
            )
            markup = ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
                      '<meta name="viewport" content="width=device-width,initial-scale=1">'
                      f'<title>Kiara</title><style nonce="{nonce}">{style}</style></head>'
                      f'<body><main><h1>Kiara</h1>{status}{content}</main></body></html>')
            self.send_content(code, markup.encode(), 'text/html; charset=utf-8', nonce=nonce)

        def download_installer(self, active):
            if not active():
                return self.respond(403, {'detail': 'Accès Kiara refusé.'})
            try:
                stream = installer.open('rb')
            except FileNotFoundError:
                return self.respond(404, {'detail': 'Installateur Kiara indisponible.'})
            except OSError:
                return self.respond(503, {'detail': 'Impossible de lire l’installateur Kiara.'})
            with stream:
                try:
                    release, _ = windows_installer(store.home, stream=stream)
                except ValueError:
                    return self.respond(503, {'detail': 'Impossible de vérifier l’installateur Kiara.'})
                self.send_response(200)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Disposition', f'attachment; filename="{WINDOWS_INSTALLER}"')
                self.send_header('Content-Length', str(release['bytes']))
                self.send_header('Cache-Control', 'private, no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                if self.command == 'HEAD':
                    return
                try:
                    while active() and (block := stream.read(256 * 1024)):
                        self.wfile.write(block)
                except (ConnectionError, TimeoutError):
                    return

        def session_token(self):
            try:
                cookies = SimpleCookie()
                cookies.load(self.headers.get('Cookie', ''))
                token = cookies[COOKIE].value
                return token if re.fullmatch(r'[A-Za-z0-9_-]{43}', token) else ''
            except (CookieError, KeyError):
                return ''

        def login(self, previous_token, *, windows=False):
            lengths = self.headers.get_all('Content-Length', [])
            try:
                if (self.headers.get('Transfer-Encoding') or len(lengths) != 1
                        or not 1 <= int(lengths[0]) <= 2048
                        or self.headers.get_content_type() != 'application/x-www-form-urlencoded'):
                    raise ValueError()
                length = int(lengths[0])
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError()
                values = parse_qs(raw.decode('ascii'), max_num_fields=1)
                access = values['access'][0]
            except (KeyError, UnicodeError, ValueError):
                return self.page(400, 'Saisissez votre clé d’accès Kiara.', windows=windows)
            identity = store.authenticate(access)
            bridge = store.agent_bridge
            if not identity or not bridge or not bridge.project_operator_for(identity):
                return self.page(403, 'Accès Kiara refusé. Vérifiez votre clé ou contactez votre administrateur.', windows=windows)
            sessions.remove(previous_token)
            token = sessions.create(identity, hashlib.sha256(access.encode()).hexdigest())
            if token is None:
                return self.page(503, 'Connexion indisponible. Réessayez dans un instant.', windows=windows)
            destination = WINDOWS_DOWNLOAD if windows else '/app'
            return self.send_content(303, b'', 'text/plain', cookie=token, location=self.portal_prefix+destination)

        def dispatch(self):
            if self.headers.get_all('Host') != [url.netloc] or not self.path.startswith('/') or self.path.startswith('//'):
                return self.respond(400, {'detail': 'Adresse du portail Kiara invalide.'})
            origin_header = self.headers.get_all('Origin')
            if ((origin_header and origin_header != [origin])
                    or (self.command not in ('GET', 'HEAD') and origin_header != [origin])):
                return self.respond(403, {'detail': 'Cette requête doit provenir du portail Kiara.'})
            parsed = urlsplit(self.path)
            prefix = portal_prefix(parsed.path, prefixes)
            if prefix is None:
                return self.respond(404, {'detail': 'Page Kiara indisponible.'})
            self.portal_prefix = prefix
            if prefix and parsed.path == prefix and self.command in ('GET', 'HEAD'):
                return self.send_content(303, b'', 'text/plain', location=prefix+'/')
            if prefix and parsed.path == prefix:
                return self.respond(404, {'detail': 'Page Kiara indisponible.'})
            path = parsed.path[len(prefix):]
            if path in (OLD_WINDOWS_DOWNLOAD, PREVIOUS_WINDOWS_DOWNLOAD, WINDOWS_4_0_33_DOWNLOAD) and self.command in ('GET', 'HEAD'):
                return self.send_content(303, b'', 'text/plain', location=prefix+WINDOWS_DOWNLOAD)
            token = self.session_token()
            if self.command == 'POST' and path == '/connexion':
                return self.login(token, windows=parsed.query == 'destination=windows')
            if self.command == 'POST' and path == '/deconnexion':
                sessions.remove(token)
                return self.send_content(303, b'', 'text/plain', cookie='', location=prefix+'/')
            credentials = sessions.identity(token)
            identity, credential_hash = credentials or (None, None)

            def active():
                return bool(identity and sessions.identity(token) == credentials
                            and store.valid_owner(identity, credential_hash=credential_hash))

            if path == '/' and self.command in ('GET', 'HEAD'):
                return self.page(signed_in=active())
            if not active():
                if path == WINDOWS_DOWNLOAD and self.command == 'GET':
                    return self.page(message='Connectez-vous pour télécharger Kiara 4 pour Windows. '
                                     'L’installateur est non signé.', windows=True)
                if self.command in ('GET', 'HEAD') and (path == '/app' or path.startswith('/app/')):
                    return self.send_content(303, b'', 'text/plain', cookie='', location=prefix+'/')
                return self.respond(401, {'detail': 'Reconnectez-vous à Kiara.'})
            if path == WINDOWS_DOWNLOAD and self.command in ('GET', 'HEAD'):
                return self.download_installer(lambda: active() and bool(
                    store.agent_bridge and store.agent_bridge.project_operator_for(identity)))
            if path == LINUX_DOWNLOAD and self.command in ('GET', 'HEAD'):
                from gateway_desktop_downloads import linux_installer
                from kiara_shared.linux_releases import filename
                def allowed():
                    return active() and store.agent_bridge and store.agent_bridge.project_operator_for(identity)
                if not allowed():
                    return self.respond(403, {'detail': 'Accès Kiara refusé.'})
                try:
                    with linux_installer(store.home) as (stream, release):
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/vnd.debian.binary-package')
                        self.send_header('Content-Disposition', f'attachment; filename="{filename(release)}"')
                        self.send_header('Content-Length', str(release['bytes']))
                        self.send_header('Cache-Control', 'private, no-store')
                        self.send_header('X-Content-Type-Options', 'nosniff')
                        self.end_headers()
                        if self.command == 'GET':
                            while (block := stream.read(256 * 1024)) and allowed():
                                self.wfile.write(block)
                except (ConnectionError, TimeoutError):
                    return
                except (OSError, ValueError):
                    return self.respond(503, {'detail': 'Installateur Linux indisponible.'})
                return
            if path.startswith(THUNDERBIRD_PREFIX):
                return self.respond(403, {'detail': 'Cette action est réservée au poste Thunderbird.'})
            from personal_file_http import matches as personal_matches, browser as personal_files
            if personal_matches(path):
                return personal_files(self, store, path, identity, active, parsed.query)
            browser_conversation = getattr(self, 'browser_conversation', None)
            if browser_conversation and (not parsed.query or path == '/app/conversations/content'
                                         or (path == '/app/device-settings' and parsed.query == 'section=notifications')):
                from web_conversations import ROUTES, render, render_companion
                if self.command in ('GET', 'HEAD') and path in ('/app/conversations/content', '/app/device-settings', '/app/compagnon'):
                    if not store.agent_bridge or not store.agent_bridge.project_operator_for(identity):
                        return self.respond(403, {'detail': 'Accès Kiara refusé.'})
                    if (path == '/app/conversations/content'
                            and (self.headers.get('Sec-Fetch-Dest') or '').lower() == 'document'):
                        # A browser opening the embedded address directly gets the real
                        # Bureau, never the historical standalone document.
                        location = prefix + '/app/conversations'
                        if parsed.query:
                            location += '?' + parsed.query
                        return self.send_content(303, b'', 'text/plain', location=location)
                    if (path == '/app/compagnon'
                            and (self.headers.get('Sec-Fetch-Dest') or '').lower() == 'document'):
                        # Same rule as the embedded conversations content: a
                        # direct document navigation returns to the Bureau under
                        # its authenticated prefix, never the standalone companion.
                        return self.send_content(303, b'', 'text/plain',
                                                 location=prefix + '/app/conversations')
                    nonce = secrets.token_urlsafe(24)
                    try:
                        if path == '/app/compagnon':
                            page = render_companion(identity, nonce, prefix)
                        else:
                            panel = path == '/app/device-settings'
                            page = render(identity, prefix, nonce, settings_panel=panel,
                                          notifications=panel and parsed.query == 'section=notifications')
                    except (OSError, ValueError):
                        return self.respond(503, {'detail': 'Conversations est indisponible.'})
                    return self.send_content(200, page, 'text/html; charset=utf-8', nonce=nonce, settings_panel=True)
                if path in ROUTES.get(self.command, ()):
                    return browser_conversation(path, identity, active)
            return proxy(self, store, path, parsed.query, identity, active, browser=True, browser_prefix=prefix)

        do_HEAD = do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = dispatch

    return Handler


def serve_agent_web(store, origin, port):
    return PortalHTTPServer(('127.0.0.1', port), agent_web_handler(store, origin))
