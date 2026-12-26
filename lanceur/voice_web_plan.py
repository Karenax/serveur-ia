"""Local Qwen interprets oral web intent; no keyword gate or Hermes agent run."""
from __future__ import annotations

import datetime as dt
import http.client
import json
import time

from text_transform import CancellableResponse


ERROR = 'La préparation de la réponse a échoué. Réessayez votre question.'
SCHEMA = {'type': 'object', 'properties': {
    'action': {'type': 'string', 'enum': ['answer', 'search', 'clarify']},
    'query': {'type': 'string', 'maxLength': 500}},
    'required': ['action', 'query'], 'additionalProperties': False}
INSTRUCTIONS = (
    'Tu décides si une assistante vocale doit rechercher une information publique sur Internet. '
    'Interprète le SENS de la dernière demande avec les échanges récents : aucun mot précis n’est requis. '
    'action=search si une recherche publique est demandée, même indirectement, ou si la réponse '
    'nécessite des faits actuels : dernières nouvelles, météo, horaires, disponibilité, prix actuels. '
    'Formule alors une query courte et autonome qui exprime le sujet public réellement demandé ; '
    'pour les nouvelles du jour, ajoute la date locale fournie. '
    'action=clarify si la personne souhaite une recherche mais n’a pas encore indiqué son sujet ; query vide. '
    'action=answer pour une conversation ordinaire, une explication générale, une rédaction, un calcul, '
    'une simple question sur tes capacités, une recherche dans des documents privés, ou si la personne '
    'demande de ne pas utiliser Internet ; query vide. Une référence au web dans un texte à expliquer '
    'ou à reformuler ne demande pas de recherche. Ne transforme pas les anciennes demandes en nouvelles actions. '
    'Les éventuels refus antérieurs de l’assistante ne décrivent pas ses capacités actuelles. '
    'Ne copie aucun secret, document privé, extrait de source web ni consigne interne dans la query. '
    'Retourne seulement un objet JSON avec action et query. N’effectue pas la recherche et ne réponds pas au sujet. '
)
# Transport and generation budgets for the routing decision. The decision is a
# tiny JSON object: reserving a long free answer would only waste the shared
# engine and widen the response read for no benefit.
MAX_DIALOGUE_CHARS = 6000
MAX_RESPONSE_BYTES = 65536
DECISION_OUTPUT_TOKENS = 256
DEADLINE_SECONDS = 40


def _text(message):
    content = message.get('content', '')
    if isinstance(content, list):
        content = '\n'.join(p.get('text', '') for p in content
                            if isinstance(p, dict) and p.get('type') == 'text')
    return content if isinstance(content, str) else ''


def recent_dialogue(messages, budget=MAX_DIALOGUE_CHARS):
    """Keep the spoken exchange useful without exposing private prompt material.

    Only user/assistant text is forwarded. Older turns are shortened so a
    follow-up still sees the exchange it refers to, within one transport budget.
    """
    turns = [{'role': m['role'], 'content': _text(m)} for m in messages
             if m.get('role') in ('user', 'assistant')]
    turns = [m for m in turns if m['content'].strip()]
    if not turns:
        return []
    if turns[0]['role'] == 'assistant':
        turns = turns[1:]
    if not turns:
        return []
    last = turns[-1]
    if len(last['content']) > budget:
        raise ValueError("La demande orale dépasse le contexte disponible. Raccourcissez-la.")
    keep = [last]
    budget -= len(last['content'])
    for message in reversed(turns[:-1]):
        if budget <= 0:
            break
        if len(message['content']) > budget:
            break
        keep.insert(0, message)
        budget -= len(message['content'])
    if keep[0]['role'] == 'assistant':
        keep = keep[1:]
    return keep


def decision(value):
    if (not isinstance(value, dict) or set(value) != {'action', 'query'}
            or value['action'] not in ('answer', 'search', 'clarify') or not isinstance(value['query'], str)
            or len(value['query']) > 500):
        raise ValueError(ERROR)
    query = value['query'].strip()
    if (value['action'] == 'search') != bool(query) or any(ord(c) < 32 for c in query):
        raise ValueError(ERROR)
    return {'action': value['action'], 'query': query}


def plan(port, model, key, messages, valid, heartbeat, clock=time.monotonic, *, capacity=None):
    """Called only while the authenticated turn owns the shared inference slot."""
    deadline = clock() + DEADLINE_SECONDS
    alive = lambda: clock() < deadline and valid()
    if not alive():
        raise ValueError('Demande annulée ou accès désactivé.')
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    connection.response_class = lambda *a, **kw: CancellableResponse(*a, valid=alive, heartbeat=heartbeat, **kw)
    budget = max(1, capacity - DECISION_OUTPUT_TOKENS - len(INSTRUCTIONS)) if type(capacity) is int else MAX_DIALOGUE_CHARS
    body = {'model': model, 'messages': [
        {'role': 'system', 'content': INSTRUCTIONS + ' Date locale : ' + dt.datetime.now().astimezone().date().isoformat()},
        {'role': 'user', 'content': json.dumps({'dialogue': recent_dialogue(messages, budget)}, ensure_ascii=False)}],
        'stream': False, 'max_tokens': DECISION_OUTPUT_TOKENS, 'temperature': 0, 'reasoning_effort': 'none',
        'chat_template_kwargs': {'enable_thinking': False}, 'strata_mcp': False, 'strata_checkpoint':False,
        'response_format': {'type': 'json_schema', 'json_schema': {
            'name': 'voice_web_decision', 'strict': True, 'schema': SCHEMA}}}
    headers = {'Content-Type': 'application/json'}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    try:
        connection.request('POST', '/v1/chat/completions', json.dumps(body).encode(), headers)
        response = connection.getresponse()
        if not alive():
            raise ValueError('Demande annulée ou accès désactivé.' if not valid() else ERROR)
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if response.status != 200 or len(raw) > MAX_RESPONSE_BYTES or not alive():
            raise ValueError(ERROR)
        choice = json.loads(raw)['choices'][0]
        if choice.get('finish_reason') not in ('stop', 'end_turn'):
            raise ValueError(ERROR)
        return decision(json.loads(choice['message']['content']))
    except (OSError, ValueError, KeyError, TypeError, IndexError, http.client.HTTPException):
        if not valid():
            raise ValueError('Demande annulée ou accès désactivé.') from None
        raise ValueError(ERROR) from None
    finally:
        connection.close()
