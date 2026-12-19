"""Recette isolée des routes Projets de Kiara sur le moteur local déjà chargé.

La passerelle, le registre d'accès et le dossier de travail sont temporaires et
liés à localhost ; le moteur réel sur 127.0.0.1:8080 est seulement interrogé.
Aucune écriture de production et aucune dépendance à pytest ou au backend.

Exécution (PYTHONPATH fourni pour lanceur/, shared/, agent/) :
    python maintenance/maya/recette_projets.py
"""

import http.client
import json
import os
import secrets
import tempfile
import threading

from kiara_shared.agent_http import PROJECT_PROGRESS_EXTRACTION_TOKENS
from remote import AccessStore, serve_gateway

ENGINE_HOST = '127.0.0.1'
ENGINE_PORT = int(os.environ.get('KIARA_RECETTE_ENGINE_PORT', '8080'))
PROGRESS_PATH = '/v1/project-progress/completions'
CHAT_PATH = '/v1/chat/completions'
TIMEOUT = 600

CODE_EXTRAIT = 'ZX-7412'
DATE_SYNTHESE = '14 mars 2042'
CODE_CHAT = 'CHAT-9631'
THINK_MARKER = '[THINK]'


def _connection(host, port):
    return http.client.HTTPConnection(host, port, timeout=TIMEOUT)


def engine_health():
    """GET /health sur le vrai moteur : chargé et nom de modèle courant."""
    connection = _connection(ENGINE_HOST, ENGINE_PORT)
    try:
        connection.request('GET', '/health')
        response = connection.getresponse()
        raw = response.read()
        if response.status != 200:
            raise RuntimeError('Santé moteur HTTP %d : %r' % (response.status, raw[:300]))
        live = json.loads(raw)
    finally:
        connection.close()
    if live.get('loaded') is not True:
        raise RuntimeError('Le moteur local ne signale pas un modèle chargé : %r' % (live,))
    model = live.get('model')
    return live, model if isinstance(model, str) and model else 'fred-qwen'


def _read_stream(response):
    """Lit le flux comme le consommateur réel, sans retenir le texte de réflexion.

    project_autonomy._read_brief_stream ignore reasoning_content et reasoning ;
    seule leur longueur est comptée ici, pour la signaler sans jamais l'exiger
    absente (Maya NemoChonk ramène reasoning_effort none à low et peut réfléchir).
    """
    content, usage = [], {}
    reasoning_size = 0
    stopped = done = refused = False
    for line in response:
        if not line.startswith(b'data:'):
            continue
        payload = line[5:].strip()
        if payload == b'[DONE]':
            done = True
            if not stopped:
                refused = True
            continue
        event = json.loads(payload)
        if event.get('project_progress') is True:
            continue
        error = event.get('error')
        if error:
            raise RuntimeError('Flux en erreur : %r' % (error,))
        if isinstance(event.get('usage'), dict):
            usage = event['usage']
        for choice in event.get('choices', []):
            delta = choice.get('delta') or {}
            if delta.get('tool_calls') or choice.get('finish_reason') not in (None, 'stop'):
                refused = True
            reasoning_size += len(delta.get('reasoning_content') or delta.get('reasoning') or '')
            content.append(delta.get('content') or '')
            if choice.get('finish_reason') == 'stop':
                stopped = True
    return {
        'content': ''.join(content), 'reasoning_size': reasoning_size, 'usage': usage,
        'stopped': stopped, 'done': done, 'refused': refused,
    }


def stream_post(port, path, body, token):
    connection = _connection(ENGINE_HOST, port)
    try:
        connection.request(
            'POST', path, json.dumps(body, ensure_ascii=False).encode('utf-8'),
            {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError('%s HTTP %d : %r' % (path, response.status, response.read(300)))
        if not response.getheader('Content-Type', '').startswith('text/event-stream'):
            raise RuntimeError('%s : flux SSE attendu' % path)
        return _read_stream(response)
    finally:
        connection.close()


def verify(label, expected, result):
    """Contrôle la réponse comme le vrai consommateur, réflexion mise à part."""
    content = result['content']
    problems = []
    if THINK_MARKER in content:
        problems.append('marqueur %s visible dans le contenu' % THINK_MARKER)
    if not result['done']:
        problems.append('flux non terminé ([DONE] absent)')
    if not result['stopped']:
        problems.append('finish_reason stop absent')
    if result['refused']:
        problems.append('réponse refusée (tool_calls, finish_reason inattendu ou [DONE] avant stop)')
    if expected not in content:
        problems.append('contenu attendu %r absent' % expected)
    usage = result['usage']
    prompt_tokens = usage.get('prompt_tokens')
    completion_tokens = usage.get('completion_tokens')
    if not (type(prompt_tokens) is int and prompt_tokens > 0):
        problems.append('usage.prompt_tokens absent')
    if not (type(completion_tokens) is int and completion_tokens > 0):
        problems.append('usage.completion_tokens absent')
    if problems:
        raise RuntimeError('%s : %s' % (label, ' ; '.join(problems)))
    print('OK %s : %d/%d jetons, réflexion séparée %d car.'
          % (label, prompt_tokens, completion_tokens, result['reasoning_size']))


def main():
    _, model = engine_health()
    print('Santé moteur : chargé (%s)' % model)

    folder = tempfile.TemporaryDirectory(prefix='kiara-recette-projets-')
    store = AccessStore(folder.name)
    store.agent_inference_token = 'agent-' + secrets.token_hex(24)
    gateway = serve_gateway(store, lambda: (ENGINE_PORT, model, ''), port=0)
    thread = threading.Thread(target=gateway.serve_forever, daemon=True)
    thread.start()
    try:
        token = store.agent_inference_token
        port = gateway.server_port

        messages = [{'role': 'user', 'content':
                     'Code fictif de recette : %s. Recopie uniquement ce code.' % CODE_EXTRAIT}]
        extraction = {
            'model': 'fred-qwen', 'messages': messages, 'stream': True,
            'max_tokens': PROJECT_PROGRESS_EXTRACTION_TOKENS, 'temperature': 0,
            'reasoning_effort': 'none',
            'chat_template_kwargs': {'enable_thinking': False},
        }
        # 'none' est bien la demande réelle ; Maya le ramène à 'low', donc une
        # réflexion séparée peut apparaître sans que la recette la refuse.
        verify('extraction none', CODE_EXTRAIT,
               stream_post(port, PROGRESS_PATH, extraction, token))

        messages = [{'role': 'user', 'content':
                     'Date fictive de recette : %s. Réponds uniquement par cette date.'
                     % DATE_SYNTHESE}]
        synthesis = {
            'model': 'fred-qwen', 'messages': messages, 'stream': True,
            'temperature': 0.35, 'reasoning_effort': 'high',
            'chat_template_kwargs': {'enable_thinking': True, 'reasoning_effort': 'high'},
        }
        verify('synthèse high', DATE_SYNTHESE,
               stream_post(port, PROGRESS_PATH, synthesis, token))

        messages = [{'role': 'user', 'content':
                     'Code fictif de recette : %s. Recopie uniquement ce code.' % CODE_CHAT}]
        chat = {
            'model': 'fred-qwen', 'messages': messages, 'stream': True,
            'stream_options': {'include_usage': True},
        }
        verify('chat agent', CODE_CHAT,
               stream_post(port, CHAT_PATH, chat, token))
    finally:
        gateway.shutdown()
        gateway.server_close()
        thread.join(timeout=5)
        try:
            store.workspace.shutdown()
        except Exception:
            pass
        folder.cleanup()


if __name__ == '__main__':
    main()
