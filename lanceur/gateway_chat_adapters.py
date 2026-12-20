"""HTTP adapters for local context counts, remote estimates and Hermes replies."""

import http.client
import json
import secrets
import time

from workspace_types import Conflict, Denied
from hermes_conversations import HermesTurnFailure


COMPLETE_CHAT_REASONS = frozenset({'stop', 'tool_calls', 'function_call'})
CHAT_RECEIPT_BYTES = 16 * 1024 * 1024


def estimated_context(handler, data, selection):
    # A local tokenizer cannot measure another provider. Return an
    # explicit visible-history estimate, without an inference call.
    characters = sum(
        len(m['content'])
        if isinstance(m.get('content'), str)
        else sum(
            len(p.get('text', ''))
            for p in m.get('content', [])
            if p.get('type') == 'text'
        )
        for m in data['messages']
    )
    capacity = selection.get('capabilities', {}).get('context_length')
    if type(capacity) is not int or capacity <= 0:
        capacity = None
    if not handler.access_valid():
        return handler.respond(403, {'error': {'message': 'Accès désactivé.'}})
    return handler.respond(
        200,
        {
            'tokens': (characters + 2) // 3 + 6 * len(data['messages']),
            'capacity': capacity,
            'estimated': True,
            'model': data['model'],
            'scope': 'visible_history',
            'agent_context': True,
        },
    )


def hermes_reply(handler, store, data, turn, conversation, project, document):
    request = handler.headers.get('X-Qwen-Request') or turn or secrets.token_hex(16)
    if turn and turn != request:
        return handler.respond(
            400, {'error': {'message': 'Identité d’envoi incohérente.'}}
        )
    if not conversation:
        return handler.respond(
            409,
            {
                'error': {
                    'code': 'client_update_required',
                    'message': 'Mettez à jour le client pour utiliser votre assistant Hermes.',
                }
            },
        )
    stream = None
    sent = False
    try:
        stream = store.hermes.stream(
            handler.identity, data, request, conversation, project, document
        )
        answer = []
        reasoning = []
        final_sources = []
        finish_reason = None
        usage = None
        for block in stream:
            if not handler.access_valid():
                raise Denied('Accès désactivé.')
            if data.get('stream'):
                if not sent:
                    handler.send_response(200)
                    handler.send_header('Content-Type', 'text/event-stream')
                    handler.send_header('Cache-Control', 'no-store')
                    handler.send_header('Connection', 'close')
                    handler.end_headers()
                    sent = True
                handler.wfile.write(block)
                handler.wfile.flush()
            elif block.strip() != b'data: [DONE]':
                event = json.loads(block[6:])
                if event.get('error'):
                    raise ValueError('Réponse de l’assistant interrompue.')
                if event.get('workspace_sources'):
                    final_sources = event['workspace_sources']
                if isinstance(event.get('usage'), dict):
                    usage = event['usage']
                for choice in event.get('choices', []):
                    delta = choice.get('delta', {})
                    answer.append(delta.get('content', ''))
                    reasoning.append(delta.get('reasoning_content', ''))
                    finish_reason = choice.get('finish_reason') or finish_reason
        if not data.get('stream'):
            if not finish_reason:
                raise ValueError('Confirmation de fin absente.')
            handler.respond(
                200,
                {
                    'id': 'chatcmpl-' + request,
                    'object': 'chat.completion',
                    'choices': [
                        {
                            'index': 0,
                            'message': {
                                'role': 'assistant',
                                'content': ''.join(answer),
                                'reasoning_content': ''.join(reasoning),
                            },
                            'finish_reason': finish_reason,
                        }
                    ],
                    'workspace_sources': final_sources,
                    **({'usage': usage} if usage is not None else {}),
                },
            )
    except BlockingIOError as error:
        if not sent:
            handler.respond(429, {'error': {'message': str(error)}})
    except Conflict as error:
        if not sent:
            handler.respond(409, {'error': {'code': 'conversation_conflict', 'message': str(error)}})
        else:
            try:
                handler.wfile.write(('data: ' + json.dumps({'error': {'message': str(error)}}) + '\n\n').encode())
                handler.wfile.flush()
            except OSError:
                pass
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        detail = (
            {'code': error.reason, 'message': str(error)}
            if isinstance(error, HermesTurnFailure)
            else {'code': 'agent_unavailable',
                  'message': 'L’assistant a été interrompu. Reconnectez-vous pour retrouver son état.'}
        )
        if sent:
            try:
                handler.wfile.write(('data: ' + json.dumps({'error': detail}) + '\n\n').encode())
                handler.wfile.flush()
            except OSError:
                pass
        else:
            if not isinstance(error, HermesTurnFailure):
                detail['message'] = 'Votre assistant est indisponible. Vérifiez son état dans la console serveur.'
            handler.respond(503, {'error': detail})
    finally:
        if stream:
            stream.close()
    return


def local_context(handler, store, data, live_model, upstream_port, key):
    # Use the backend tokenizer without starting an inference or joining its queue.
    effort = data.get('reasoning_effort', 'none')
    count_request = {
        'model': live_model or data['model'],
        'messages': [],
        'output_config': {'effort': effort},
    }
    if effort == 'none':
        count_request['thinking'] = {'type': 'disabled'}
    systems = []
    has_images = False
    for message in data['messages']:
        if message['role'] == 'system':
            systems.append(message['content'])
            continue
        content = message['content']
        if isinstance(content, list):
            has_images |= any(part.get('type') == 'image_url' for part in content)
            content = ''.join(
                part['text'] for part in content if part.get('type') == 'text'
            )
        if message.get('reasoning_content'):
            content = [
                {'type': 'thinking', 'thinking': message['reasoning_content']},
                {'type': 'text', 'text': content},
            ]
        count_request['messages'].append({'role': message['role'], 'content': content})
    if systems:
        count_request['system'] = '\n'.join(systems)
    counter = http.client.HTTPConnection('127.0.0.1', upstream_port, timeout=10)
    try:
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Authorization'] = 'Bearer ' + key
        counter.request('GET', '/props', headers=headers)
        props_response = counter.getresponse()
        props = json.loads(props_response.read())
        capacity = props.get('default_generation_settings', {}).get('n_ctx')
        counter.request(
            'POST',
            '/v1/messages/count_tokens',
            body=json.dumps(count_request),
            headers=headers,
        )
        counted = counter.getresponse()
        result = json.loads(counted.read())
        tokens = result.get('input_tokens')
        if (
            props_response.status != 200
            or counted.status != 200
            or type(capacity) is not int
            or capacity <= 0
            or type(tokens) is not int
            or tokens < 0
        ):
            raise ValueError('Comptage du contexte indisponible.')
        return handler.respond(
            200,
            {
                'tokens': tokens,
                'capacity': capacity,
                'estimated': has_images or bool(store.hermes),
                'model': data['model'],
                **(
                    {'scope': 'visible_history', 'agent_context': True}
                    if store.hermes
                    else {}
                ),
            },
        )
    except (OSError, ValueError, http.client.HTTPException):
        return handler.respond(
            503, {'error': {'message': 'Comptage du contexte indisponible.'}}
        )
    finally:
        counter.close()


def forward_model_response(
    handler, response, item, scheduler, request_valid, streaming, *, on_event=None, max_body_bytes=None
):
    complete = False
    reasons = {}
    if response.status != 200:
        item['backend_error'] = True
    if streaming and response.status == 200:
        seen_choices = set()
        while True:
            if not request_valid():
                raise ValueError('Demande annulée ou accès désactivé.')
            line = response.readline(2 * 1024 * 1024)
            if not line:
                break
            if not request_valid():
                raise ValueError('Demande annulée ou accès désactivé.')
            if line.strip() == b'data: [DONE]':
                if not seen_choices or seen_choices != reasons.keys():
                    if not item.get('backend_error'):
                        raise ValueError('Réponse interrompue avant la fin du flux.')
                    break
                complete = True
            elif line.startswith(b'data: '):
                try:
                    event = json.loads(line[6:])
                    if on_event:
                        on_event(event)
                    if item.get('slots', 1) > 1:
                        progress = event.get('prompt_progress')
                        if isinstance(progress, dict):
                            scheduler.prompt_progress(item, progress.get('processed'))
                    for choice in event.get('choices') or ():
                        index = choice.get('index', 0)
                        seen_choices.add(index)
                        delta = choice.get('delta') or {}
                        if any(delta.get(key) for key in ('content', 'reasoning_content', 'reasoning', 'tool_calls', 'function_call')):
                            scheduler.fragment(item)
                        reason = choice.get('finish_reason')
                        if isinstance(reason, str) and reason:
                            reasons[index] = reason
                            scheduler.progress(item)
                    if event.get('error'):
                        item['backend_error'] = True
                    if isinstance(event.get('usage'), dict):
                        scheduler.usage(item, event['usage'])
                        tokens = event['usage'].get('completion_tokens')
                        if isinstance(tokens, int) and tokens >= 0:
                            seconds = max(time.time() - item['started'], 0.001)
                            scheduler.last_tokens_per_second = round(
                                tokens / seconds, 2
                            )
                except (ValueError, AttributeError, TypeError):
                    pass
            handler.wfile.write(line)
            handler.wfile.flush()
    else:
        receipt = bytearray() if response.status == 200 else None
        size = 0
        while True:
            block = response.read1(65536)
            if not block:
                break
            if not request_valid():
                raise ValueError('Session expirée ou demande annulée.')
            size += len(block)
            if max_body_bytes is not None and size > max_body_bytes:
                raise ValueError('Réponse du moteur trop volumineuse.')
            scheduler.fragment(item)
            handler.wfile.write(block)
            if receipt is not None:
                if len(receipt) + len(block) <= CHAT_RECEIPT_BYTES:
                    receipt.extend(block)
                else:
                    receipt = None
        if receipt and not getattr(response, 'length', None):
            try:
                result = json.loads(receipt)
                scheduler.usage(item, result.get('usage'))
                item['backend_error'] = bool(result.get('error'))
                choices = result.get('choices') or []
                reasons = {index: choice.get('finish_reason') for index, choice in enumerate(choices)}
                complete = bool(reasons) and all(isinstance(reason, str) and reason for reason in reasons.values())
            except (ValueError, AttributeError, TypeError):
                pass
        handler.wfile.flush()
    if complete:
        item['finish_reason'] = next(
            (reason for reason in reasons.values() if reason not in COMPLETE_CHAT_REASONS),
            next(iter(reasons.values())),
        )
    if streaming and not complete and not item.get('backend_error'):
        raise ValueError('Réponse interrompue avant la fin du flux.')
    item['succeeded'] = (complete and not item.get('backend_error')
                         and item.get('finish_reason') in COMPLETE_CHAT_REASONS)
