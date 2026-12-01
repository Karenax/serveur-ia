"""Streaming body budgets and response headers, independent of Content-Length."""
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from kiara_shared.agent_http import AgentUploadSlots, UPLOAD_BUSY, body_budget


class BodyBudgetExceeded(Exception):
    pass


class HTTPProtection:
    """Count bytes as consumers read them; do not preload or copy request bodies."""
    def __init__(self, app):
        self.app = app
        self._upload_slots = AgentUploadSlots()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        maximum = body_budget(scope['path'])
        consumed = 0
        exceeded = False
        started = False
        rejected = False

        async def bounded_receive():
            nonlocal consumed, exceeded
            if exceeded:
                raise BodyBudgetExceeded()
            message = await receive()
            if message['type'] == 'http.request':
                consumed += len(message.get('body', b''))
                if consumed > maximum:
                    exceeded = True
                    raise BodyBudgetExceeded()
            return message

        async def protected_send(message):
            nonlocal started, rejected
            if rejected:
                return
            if exceeded:
                # Some multipart/JSON handlers translate parser exceptions to
                # 400. Preserve the actual cause and never emit a successful ACK.
                if started:
                    raise BodyBudgetExceeded()
                rejected = True
                await JSONResponse({'detail': 'Requête trop volumineuse'}, status_code=413)(scope, receive, send)
                return
            if message['type'] == 'http.response.start':
                started = True
                headers = MutableHeaders(scope=message)
                headers['X-Content-Type-Options'] = 'nosniff'
                headers['X-Frame-Options'] = 'DENY'
                headers['Referrer-Policy'] = 'no-referrer'
                headers['Permissions-Policy'] = 'camera=(), geolocation=(), microphone=(self)'
                path = scope['path']
                if not path.startswith(('/assets/', '/static/')):
                    headers['Cache-Control'] = 'private, no-store'
                # Original downloads declare a stricter, route-specific policy.
                if not headers.get('Content-Security-Policy'):
                    docs = path in {'/docs', '/redoc', '/docs/oauth2-redirect'}
                    scripts = "'self' 'unsafe-inline' https://cdn.jsdelivr.net" if docs else "'self'"
                    frames = "'self' blob: data:"
                    # srcdoc mail frames inherit the parent's policy: their own
                    # stricter CSP blocks remote images until explicit opt-in.
                    headers['Content-Security-Policy'] = (
                        "default-src 'self'; script-src " + scripts + "; style-src 'self' 'unsafe-inline'"
                        + (' https://cdn.jsdelivr.net' if docs else '')
                        + "; img-src 'self' data: blob: https: http:; font-src 'self' data:; "
                        + "connect-src 'self'; frame-src " + frames
                        + "; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'")
            await send(message)

        slot = self._upload_slots.for_request(scope['method'], scope['path'])
        if slot is not None and not slot.acquire(blocking=False):
            return await JSONResponse({'detail': UPLOAD_BUSY}, status_code=429)(scope, receive, protected_send)
        try:
            await self.app(scope, bounded_receive, protected_send)
        except Exception:
            if not exceeded or started:
                raise
            if not rejected:
                await JSONResponse({'detail': 'Requête trop volumineuse'}, status_code=413)(scope, receive, send)
        finally:
            if slot is not None:
                slot.release()
