"""Recette isolée de la voix et de la correction de texte sur le moteur local chargé.

La passerelle, le registre d'accès et le dossier de travail sont temporaires et
liés à localhost ; le moteur réel sur 127.0.0.1:8080 est seulement interrogé pour
l'inférence. Aucune écriture de production, aucun mock, aucun Hermes.

Exécution (PYTHONPATH fourni pour lanceur/, shared/, agent/) :
    python maintenance/maya/recette_voix.py
"""

import http.client
import json
import os
import secrets
import tempfile
import threading

from remote import AccessStore, serve_gateway

ENGINE_HOST = '127.0.0.1'
ENGINE_PORT = int(os.environ.get('KIARA_RECETTE_ENGINE_PORT', '8080'))
CHAT_PATH = '/v1/chat/completions'
TIMEOUT = 150

CODE_VOIX = 'VOIX-4821'
TEXTE_FAUTIF = '  Bonjour, je vous envoi le document demain. Merci de votre aide.  '
# Formes complètes acceptées pour la correction : le présent « envoie » et le
# futur « enverrai » sont tous deux grammaticaux et conservent l'événement et
# l'échéance « demain ». Une simple recherche de « envoie » acceptait aussi une
# réponse partielle ou une autre phrase ; on compare donc la phrase entière
# normalisée à ces deux formes explicites.
TEXTES_CORRIGES = (
    'Bonjour, je vous envoie le document demain. Merci de votre aide.',
    'Bonjour, je vous enverrai le document demain. Merci de votre aide.',
)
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
    """Lit le flux comme le consommateur réel et sépare le contenu de la réflexion."""
    content, reasoning_size = [], 0
    stopped = done = False
    for line in response:
        if not line.startswith(b'data:'):
            continue
        payload = line[5:].strip()
        if payload == b'[DONE]':
            done = True
            continue
        event = json.loads(payload)
        if event.get('voice_context') is not None or event.get('workspace_sources') is not None:
            continue
        error = event.get('error')
        if error:
            raise RuntimeError('Flux en erreur : %r' % (error,))
        for choice in event.get('choices', []):
            delta = choice.get('delta') or {}
            reasoning_size += len(delta.get('reasoning_content') or delta.get('reasoning') or '')
            content.append(delta.get('content') or '')
            if choice.get('finish_reason') == 'stop':
                stopped = True
    return {'content': ''.join(content).strip(), 'reasoning_size': reasoning_size,
            'stopped': stopped, 'done': done}


def stream_post(port, body, token, request):
    connection = _connection(ENGINE_HOST, port)
    try:
        connection.request(
            'POST', CHAT_PATH, json.dumps(body, ensure_ascii=False).encode('utf-8'),
            {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token,
             'X-Qwen-Request': request})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError('HTTP %d : %r' % (response.status, response.read(300)))
        if not response.getheader('Content-Type', '').startswith('text/event-stream'):
            raise RuntimeError('Flux SSE attendu.')
        return _read_stream(response)
    finally:
        connection.close()


def _stream_problems(result):
    """Problèmes de flux communs à la voix et à la correction."""
    content = result['content']
    problems = []
    if THINK_MARKER in content:
        problems.append('marqueur %s visible dans le contenu' % THINK_MARKER)
    if not result['done']:
        problems.append('flux non terminé ([DONE] absent)')
    if not result['stopped']:
        problems.append('finish_reason stop absent')
    if not content:
        problems.append('contenu final vide')
    return problems


def verify(label, expected, result):
    """Contrôle la réponse comme le vrai consommateur, réflexion mise à part."""
    content = result['content']
    problems = _stream_problems(result)
    if expected.casefold() not in content.casefold():
        problems.append('contenu attendu %r absent' % expected)
    if problems:
        raise RuntimeError('%s : %s' % (label, ' ; '.join(problems)))
    print('OK %s : flux complet, réflexion séparée %d car., contenu : « %s »'
          % (label, result['reasoning_size'], content))


def _normalise_sentence(texte):
    """Réduit les espaces pour comparer des phrases entières, pas des fragments."""
    return ' '.join(texte.split())


def verify_correction(result):
    """Correction : contrôles de flux identiques, puis phrase entière comparée.

    La grammaire admet « envoie » comme « enverrai » avec « demain » : les deux
    formes explicites de TEXTES_CORRIGES sont acceptées, toute autre phrase est
    refusée. Les contrôles de flux, de fin et de réflexion non divulguée restent
    ceux du consommateur réel.
    """
    problems = _stream_problems(result)
    content = _normalise_sentence(result['content'])
    if content not in TEXTES_CORRIGES:
        problems.append('phrase corrigée inattendue %r (formes admises : %s)'
                        % (content, ' | '.join(TEXTES_CORRIGES)))
    if problems:
        raise RuntimeError('correction : %s' % ' ; '.join(problems))
    print('OK correction : flux complet, réflexion séparée %d car., contenu : « %s »'
          % (result['reasoning_size'], result['content']))


def voice_body(request, model):
    return {
        'voice_conversation': True,
        'conversation_id': 'recette-voix-' + secrets.token_hex(4),
        'turn_id': request,
        'model': model,
        'messages': [{'role': 'user', 'content':
                     'Répète exactement ce code court de test : %s. Ne dis rien d’autre.'
                     % CODE_VOIX}],
        'stream': True,
    }


def correction_body():
    return {'text_transform': {'mode': 'correct', 'text': TEXTE_FAUTIF}, 'stream': True}


def main():
    _, model = engine_health()
    print('Santé moteur : chargé (%s)' % model)

    with tempfile.TemporaryDirectory(prefix='kiara-recette-voix-') as folder:
        store = AccessStore(folder)
        store.configure({'enabled': True, 'url': 'wireguard://10.77.0.1:8766'})
        access = store.issue('Recette voix locale')
        store.hermes = None
        store.workspace.context = lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError('La voix et la correction ne lisent ni documents ni souvenirs.'))
        gateway = serve_gateway(store, lambda: (ENGINE_PORT, model, ''), 0)
        thread = threading.Thread(target=gateway.serve_forever, daemon=True)
        thread.start()
        try:
            request = secrets.token_hex(16)
            verify('voix', CODE_VOIX, stream_post(
                gateway.server_port, voice_body(request, model), access['token'], request))
            request = secrets.token_hex(16)
            verify_correction(stream_post(
                gateway.server_port, correction_body(), access['token'], request))
        finally:
            gateway.shutdown()
            gateway.server_close()
            thread.join(timeout=5)
            try:
                store.workspace.shutdown()
            except Exception:
                pass
    print('2 contrôles réussis.')


if __name__ == '__main__':
    main()
