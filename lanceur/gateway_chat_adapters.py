"""HTTP adapters for local context counts, remote estimates and provider replies."""

import http.client
import json
import time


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
            for p in (m.get('content') or [])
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
                'estimated': has_images,
                'model': data['model'],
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
