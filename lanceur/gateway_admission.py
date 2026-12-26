"""Admission, authentication and private browser identity for the Kiara gateway."""

import hmac
import json
from urllib.parse import urlsplit

from publication_window import PROBE_PATHS, WAIT_HEADER, WAIT_MESSAGE

AGENT_INFERENCE_IDENTITY = 'kiara-internal-agent-inference'


class GatewayAdmission:
    def handle_one_request(self):
        self._publication_admitted = False
        try:
            super().handle_one_request()
        finally:
            if self._publication_admitted:
                self.server.publication.finish()

    def parse_request(self):
        store = self.server.access_store
        publication = self.server.publication
        if not super().parse_request():
            return False
        if publication is None:
            return True
        path = self.path.partition('?')[0]
        probe = self.command in ('GET', 'HEAD') and path in PROBE_PATHS
        if probe:
            self.publication_response(waiting=publication.pending())
            return False
        if (self.command, path) in (('GET', '/v1/status'), ('POST', '/v1/cancel')):
            return True
        continuation = False
        if path in ('/v1/models', '/v1/chat/completions', '/v1/embeddings'):
            token = self.headers.get('Authorization', '')
            agent_token = store.agent_inference_token
            continuation = bool(
                agent_token
                and token.isascii()
                and hmac.compare_digest(token, 'Bearer ' + agent_token)
            )
        self._publication_admitted = publication.admit(continuation=continuation)
        if not self._publication_admitted:
            self.publication_response(waiting=True)
        return self._publication_admitted

    def publication_response(self, *, waiting):
        self.close_connection = True
        self.send_response(503 if waiting else 204)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        body = b''
        if waiting:
            body = json.dumps(
                {
                    'detail': WAIT_MESSAGE,
                    'error': {'code': 'publication_wait', 'message': WAIT_MESSAGE},
                },
                ensure_ascii=False,
            ).encode()
            self.send_header(WAIT_HEADER, 'waiting')
            self.send_header('Retry-After', '2')
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command != 'HEAD' and body:
            self.wfile.write(body)

    def agent_web_request(self):
        if getattr(self, '_browser_access', None):
            return False
        path = urlsplit(self.path).path
        if not self.server.agent_web_origin:
            return False
        from agent_web import portal_prefix

        return (
            self.server.browser_only
            or portal_prefix(path, self.server.portal_prefixes) is not None
        )

    def browser_conversation(self, path, identity, active):
        store = self.server.access_store
        bridge = store.agent_bridge
        operator = bridge.project_operator_for(identity) if bridge else None
        if operator is None:
            return self.respond(403, {'error': {'message': 'Accès Kiara refusé.'}})
        self._browser_access = lambda: (
            active()
            and store.agent_bridge is bridge
            and bridge.project_operator_for(identity) == operator
        )
        self.identity = identity
        self.session = ''
        self.internal_agent = False
        self.path = path
        return self.do_GET() if self.command == 'GET' else self.do_POST()

    def access_valid(self):
        store = self.server.access_store
        browser = getattr(self, '_browser_access', None)
        return (
            browser()
            if browser
            else store.authenticate(self.access_token) == self.identity
        )

    def authorized(self, session=True):
        store = self.server.access_store
        if store.maintenance:
            self.close_connection = True
            self.respond(
                503,
                {
                    'error': {
                        'code': 'maintenance',
                        'message': 'Serveur en maintenance : réessayer après la restauration.',
                    }
                },
            )
            return False
        if getattr(self, '_browser_access', None):
            if self.access_valid():
                return True
            self.close_connection = True
            self.respond(403, {'error': {'message': 'Accès Kiara refusé.'}})
            return False
        # Native client; arbitrary browser pages cannot submit authenticated commands.
        if self.headers.get('Origin'):
            self.close_connection = True
            self.respond(
                403,
                {'error': {'message': 'Utiliser le client Windows ou un client API.'}},
            )
            return False
        key = self.headers.get('Authorization', '')
        identity = store.authenticate(key[7:]) if key.startswith('Bearer ') else None
        if not identity:
            self.close_connection = True
            code, message = store.denial(key[7:] if key.startswith('Bearer ') else '')
            self.respond(401, {'error': {'code': code, 'message': message}})
            return False
        if identity == AGENT_INFERENCE_IDENTITY and self.path not in (
            '/v1/models',
            '/v1/chat/completions',
            '/v1/project-progress/completions',
            '/v1/project-progress/count-tokens',
            '/v1/embeddings',
        ):
            self.close_connection = True
            self.respond(403, {'error': {'message': 'Route interdite à ce service.'}})
            return False
        self.session = self.headers.get('X-Qwen-Session', '')
        self.identity = identity
        self.internal_agent = identity == AGENT_INFERENCE_IDENTITY
        self.access_token = key[7:]
        return True
