"""Private Hermes provider and MCP ingress; only model calls reserve the GPU."""
from __future__ import annotations
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler
import json
import socket
import threading
from core import health
from http_boundary import BoundedHTTPServer, json_body
from text_transform import CancellableResponse


def repeated_tool_exchange(context, messages):
    """Compare the last tool exchange by arguments and result, independent of call IDs."""
    split = len(messages)
    while split and isinstance(messages[split - 1], dict) and messages[split - 1].get('role') == 'tool':
        split -= 1
    before_tools = messages[split - 1] if split else None
    calls = before_tools.get('tool_calls') if isinstance(before_tools, dict) else None
    if split == len(messages) or not isinstance(calls, list) or not calls:
        context.pop('last_tool_exchange', None)
        return False
    arguments = [call.get('function') for call in calls if isinstance(call, dict)]
    results = [message.get('content') for message in messages[split:]]
    signature = hashlib.sha256(json.dumps([arguments, results], sort_keys=True).encode()).digest()
    previous, repeats = context.get('last_tool_exchange', (None, 0))
    repeats = repeats + 1 if signature == previous else 1
    context['last_tool_exchange'] = signature, repeats
    return repeats >= 3


def _local_slots(port, key, timeout=1.0):
    """Concurrent serving capacity advertised by the local Basalt engine (1..4)."""
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        headers = {'Authorization': 'Bearer ' + key} if key else {}
        connection.request('GET', '/v1/status', headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                return 1
            body = response.read(64 * 1024 + 1)
        if len(body) > 64 * 1024:
            return 1
        status = json.loads(body)
        concurrency = status.get('concurrency') if isinstance(status, dict) else None
        serving = concurrency.get('serving') if isinstance(concurrency, dict) else None
        if (not isinstance(status, dict) or status.get('family') != 'nemochonk'
                or status.get('loaded') is not True
                or type(serving) is not int or not 1 <= serving <= 4):
            return 1
        return serving
    except (OSError, ValueError, AttributeError, http.client.HTTPException):
        return 1
    finally:
        connection.close()


class HermesPrivateServer:
    def __init__(self, store, backend, *, port=0):
        self.store, self.backend = store, backend
        self.accounts = self.conversations = self.tools = None
        self.models = None
        outer = self

        def bound(owner, *, run=None, request=None):
            context = outer.conversations.context(owner) if owner and outer.conversations else None
            if not context or not outer.conversations.valid(owner, context): return None
            if request and request != context['request_id']: return None
            if request and not run: return context
            if not run: return None
            context.get('remote_ready', threading.Event()).wait(2)
            return context if context.get('remote') == run and outer.conversations.valid(owner, context) else None

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass

            def respond(self, status, body):
                raw = json.dumps(body, ensure_ascii=False).encode()
                try:
                    self.send_response(status)
                    self.send_header('Content-Type', 'application/json; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError: pass

            def authorized(self, kind):
                value = self.headers.get('Authorization', '')
                token = value[7:] if value.startswith('Bearer ') else ''
                return outer.accounts.authenticate_private(token, kind) if outer.accounts else None

            def body(self, maximum=10 * 1024 * 1024):
                return json_body(self, maximum)

            def do_GET(self):
                owner = self.authorized('inference')
                if not owner or not outer.store.valid_owner(owner):
                    return self.respond(401, {'error': {'message': 'Fournisseur privé non autorisé.'}})
                port, model, key = outer.backend()
                if self.path == '/v1/models':
                    return self.respond(200, {'object': 'list', 'data': [{'id': 'fred-qwen', 'object': 'model', 'owned_by': 'fred-local'}]})
                if self.path == '/health':
                    return self.respond(200, {'loaded': bool(health('127.0.0.1', port).get('loaded'))})
                return self.respond(404, {'error': {'message': 'Route privée non disponible.'}})

            def do_POST(self):
                if self.path=='/v1/provider/credential':
                    owner=self.authorized('inference')
                    context=outer.conversations.context(owner) if owner and outer.conversations else None
                    if not context or not outer.conversations.valid(owner,context) or not outer.models:
                        return self.respond(401,{'error':{'message':'Aucune demande fournisseur autorisée.'}})
                    try:
                        value=self.body(4096)
                        selection=context.get('model_selection',{})
                        if set(value)!={'model_id','request_id'} or value['model_id']!=selection.get('id') or not bound(owner,request=value['request_id']):
                            raise ValueError('Modèle fournisseur non autorisé.')
                        outer.conversations.storage.check(owner)
                        credential=outer.models.credential(owner,selection)
                        if not outer.conversations.valid(owner,context):raise ValueError('Demande désactivée.')
                        return self.respond(200,credential)
                    except Exception:return self.respond(403,{'error':{'message':'Connexion au fournisseur non autorisée ou indisponible.'}})
                if self.path == '/mcp':
                    owner = self.authorized('tool')
                    if not owner: return self.respond(401, {'error': 'Outil non autorisé.'})
                    try:
                        message = self.body(2 * 1024 * 1024)
                        context = outer.conversations.context(owner)
                        if message.get('method') == 'tools/call':
                            params = message.get('params', {})
                            meta = params.get('_meta', {}) if isinstance(params,dict) else None
                            context = bound(owner,run=meta.get('fred_run_id') or self.headers.get('X-Fred-Run'),request=self.headers.get('X-Fred-Request')) if isinstance(meta,dict) else None
                        result = outer.tools.dispatch(owner, context, message)
                        if result is None:
                            try:
                                self.send_response(202); self.send_header('Content-Length', '0'); self.end_headers()
                            except OSError: pass
                        else: self.respond(200, result)
                    except (ValueError, OSError, TypeError): self.respond(400, {'error': 'Appel d’outil invalide.'})
                    return
                if self.path != '/v1/chat/completions': return self.respond(404, {'error': {'message': 'Route privée non disponible.'}})
                owner = self.authorized('inference')
                context = bound(owner,run=self.headers.get('X-Fred-Run'),request=self.headers.get('X-Fred-Request'))
                if not context or not outer.conversations.valid(owner, context):
                    return self.respond(401, {'error': {'message': 'Aucune demande agent autorisée.'}})
                if outer.models and not context.get('model_selection',{}).get('local'):
                    return self.respond(403, {'error': {'message': 'Ce tour utilise un autre fournisseur.'}})
                item = connection = None
                sent = False
                try:
                    data = self.body()
                    outer.conversations.storage.check(owner)
                    messages = data.get('messages')
                    if not isinstance(messages, list) or not 1 <= len(messages) <= 2000: raise ValueError('Messages invalides.')
                    # Every destination/model/auth choice belongs to Kiara; this
                    # endpoint cannot proxy URLs or execute Strata host tools.
                    allowed = {'messages', 'stream', 'max_tokens', 'max_completion_tokens', 'temperature', 'top_p',
                               'top_k', 'min_p', 'seed', 'presence_penalty', 'frequency_penalty',
                               'repetition_penalty', 'chat_template_kwargs', 'tools', 'tool_choice',
                               'response_format', 'parallel_tool_calls', 'stream_options', 'reasoning_effort'}
                    data = {k: v for k, v in data.items() if k in allowed}
                    if context.get('text_only'):
                        for field in ('tools', 'tool_choice', 'parallel_tool_calls'):
                            data.pop(field, None)
                    from hermes_reasoning import enforce_local_reasoning
                    data=enforce_local_reasoning(data,context.get('reasoning_request'))
                    data['strata_mcp'] = False
                    # Strata uses -1 for the remaining context, including reasoning.
                    data.pop('max_completion_tokens', None)
                    data['max_tokens'] = -1
                    if data.get('stream'):
                        options = data.get('stream_options')
                        data['stream_options'] = {**(options if isinstance(options, dict) else {}), 'include_usage': True}
                    with outer.conversations.lock:
                        context['model_calls'] += 1
                        tool_loop = context.get('model_block') == 'tool_loop' or repeated_tool_exchange(context, messages)
                        if tool_loop:
                            context['model_block'] = 'tool_loop'
                    if tool_loop:
                        return self.respond(422, {'error': {
                            'code': 'tool_loop', 'message': 'Un outil a renvoyé plusieurs fois le même résultat.',
                        }})
                    admission_port = admission_model = None
                    slots = 1
                    if data.get('stream'):
                        admission_port, admission_model, admitted_key = outer.backend()
                        slots = _local_slots(admission_port, admitted_key)
                    item = outer.store.scheduler.submit(owner, inactivity_only=True, slots=slots)
                    item['route'] = 'hermes_local'
                    outer.store.scheduler.wait(item,
                        lambda: outer.conversations.valid(owner, context),
                        lambda position: context.update(inference_phase='queued' if position else 'thinking'))
                    context['inference_phase'] = 'thinking'
                    port, model, key = outer.backend()
                    if slots > 1:
                        if (port != admission_port or model != admission_model
                                or _local_slots(port, key) < slots):
                            raise ValueError('Le moteur local a changé pendant l’attente.')
                        # Basalt only exposes per-request prefill progress when code asks.
                        data['return_progress'] = True
                    state = health('127.0.0.1', port)
                    if not state.get('loaded'): raise ValueError('Le modèle local n’est pas chargé.')
                    data['model'] = state.get('model') or model
                    headers = {'Content-Type': 'application/json'}
                    if key: headers['Authorization'] = 'Bearer ' + key
                    def valid():
                        return not item['cancelled'] and outer.conversations.valid(owner, context)

                    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
                    connection.response_class = lambda *args, **kwargs: CancellableResponse(
                        *args, valid=valid, progress_at=lambda: item['progress'], **kwargs)
                    if not valid(): raise PermissionError('Demande désactivée.')
                    outer.store.scheduler.track_local(item, port, key)
                    connection.request('POST', '/v1/chat/completions', json.dumps(data).encode(), headers)
                    upstream = connection.sock

                    def abort():
                        try: upstream.shutdown(socket.SHUT_RDWR)
                        except (OSError, AttributeError): pass

                    with outer.store.scheduler.condition:
                        item['abort'] = abort
                        if item['cancelled']: abort()
                    response = connection.getresponse()
                    self.send_response(response.status)
                    self.send_header('Content-Type', 'text/event-stream' if data.get('stream') and response.status == 200 else 'application/json')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Connection', 'close')
                    self.end_headers(); sent = True
                    from gateway_chat_adapters import forward_model_response

                    def on_event(event):
                        callback = context.get('on_reasoning')
                        choices = event.get('choices') or []
                        if callback and choices:
                            delta = choices[0].get('delta') or {}
                            callback(delta.get('reasoning_content') or delta.get('reasoning'))

                    forward_model_response(self, response, item, outer.store.scheduler, valid,
                                           data.get('stream'), on_event=on_event,
                                           max_body_bytes=8 * 1024 * 1024)
                    context['tokens'] += item.get('completion_tokens', 0)
                except (ValueError, OSError, TypeError, http.client.HTTPException):
                    if not sent:
                        try: self.respond(503, {'error': {'message': 'Le fournisseur local n’a pas pu terminer la génération.'}})
                        except OSError: pass
                    elif data.get('stream'):
                        try:
                            self.wfile.write(b'data: {"error":{"message":"Le fournisseur local a interrompu la generation."}}\n\n')
                            self.wfile.flush()
                        except OSError: pass
                finally:
                    context['inference_phase'] = ''
                    if connection: connection.close()
                    if item: outer.store.scheduler.finish(item)

        self.server = BoundedHTTPServer(('127.0.0.1', port), Handler)
        self.server.daemon_threads = True
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)
        self.thread = None

    def start(self):
        if self.thread and self.thread.is_alive(): return
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True, name='fred-hermes-private')
        self.thread.start()

    def close(self):
        if self.thread: self.server.shutdown()
        self.server.server_close()
