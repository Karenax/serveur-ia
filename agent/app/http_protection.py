"""Streaming body budgets and response headers, independent of Content-Length."""
import asyncio
from time import monotonic

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

from kiara_shared.agent_http import AgentUploadSlots, PORTFOLIO_IMPORT_PATH, UPLOAD_BUSY, body_budget

PORTFOLIO_UPLOAD_SECONDS = 15 * 60  # Same request horizon as the desktop business transport.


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
        method, path = scope['method'], scope['path']
        maximum = body_budget(path)
        deadline = (monotonic() + PORTFOLIO_UPLOAD_SECONDS
                    if method == 'POST' and path.rstrip('/') == PORTFOLIO_IMPORT_PATH else None)
        consumed = 0
        rejection = None
        started = False
        rejected = False

        async def bounded_receive():
            nonlocal consumed, deadline, rejection
            if rejection is not None:
                raise BodyBudgetExceeded()
            try:
                message = await receive() if deadline is None else await asyncio.wait_for(receive(), deadline - monotonic())
            except asyncio.TimeoutError:
                rejection = 408, 'Délai de réception du fichier dépassé'
                raise BodyBudgetExceeded() from None
            if message['type'] == 'http.request':
                consumed += len(message.get('body', b''))
                if consumed > maximum:
                    rejection = 413, 'Requête trop volumineuse'
                    raise BodyBudgetExceeded()
                if not message.get('more_body'):
                    deadline = None
            return message

        async def secured_send(message):
            if message['type'] == 'http.response.start':
                headers = MutableHeaders(scope=message)
                headers['X-Content-Type-Options'] = 'nosniff'
                headers['X-Frame-Options'] = 'DENY'
                headers['Referrer-Policy'] = 'no-referrer'
                headers['Permissions-Policy'] = 'camera=(), geolocation=(), microphone=(self)'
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
                        + "; img-src 'self' data: blob: https:; font-src 'self' data:; "
                        + "connect-src 'self'; frame-src " + frames
                        + "; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'")
            await send(message)

        async def reject():
            nonlocal rejected
            rejected = True
            status, detail = rejection
            await JSONResponse({'detail': detail}, status_code=status)(scope, receive, secured_send)

        async def protected_send(message):
            nonlocal started
            if rejected:
                return
            if rejection is not None:
                # Multipart/JSON parsers can translate a body error into 400.
                if started:
                    raise BodyBudgetExceeded()
                await reject()
                return
            if message['type'] == 'http.response.start':
                started = True
            await secured_send(message)

        slot = self._upload_slots.for_request(method, path)
        if slot is not None and not slot.acquire(blocking=False):
            return await JSONResponse({'detail': UPLOAD_BUSY}, status_code=429)(scope, receive, secured_send)
        try:
            await self.app(scope, bounded_receive, protected_send)
        except Exception:
            if rejection is None or started:
                raise
            if not rejected:
                await reject()
        finally:
            if slot is not None:
                slot.release()
