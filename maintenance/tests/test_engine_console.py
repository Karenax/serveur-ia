"""Engine supervisors must authenticate to the local Kiara console."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import unittest

from maintenance.engine_console import console_state


class ConsoleHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path == '/':
            self.server.generation += 1
            token = f'test-session-{self.server.generation}'
            self.send_response(200)
            if self.server.mode == 'cookie':
                self.send_header('Set-Cookie', f'kiara_launcher={token}; HttpOnly')
                body = b'<html></html>'
            else:
                body = f'<meta name="launcher-token" content="{token}">'.encode()
            self.end_headers()
            self.wfile.write(body)
            return
        token = f'test-session-{self.server.generation}'
        authenticated = (self.headers.get('Cookie') == f'kiara_launcher={token}'
                         if self.server.mode == 'cookie'
                         else self.headers.get('X-Launcher-Token') == token)
        if self.path != '/api/state' or not authenticated or self.server.deny:
            self.send_error(403)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({'running': False, 'queue': {'active': 0}}).encode())


class EngineConsoleTests(unittest.TestCase):
    def test_cookie_and_legacy_token_are_refreshed_and_refusal_is_safe(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), ConsoleHandler)
        server.generation = 0
        server.deny = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f'http://127.0.0.1:{server.server_port}'
            for mode in ('cookie', 'legacy'):
                server.mode = mode
                self.assertEqual(console_state(base)['running'], False)
                self.assertEqual(console_state(base)['queue']['active'], 0)
            self.assertEqual(server.generation, 4)
            server.deny = True
            self.assertIsNone(console_state(base))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
