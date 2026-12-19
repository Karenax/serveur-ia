"""Recette isolée de la vision sur le vrai HermesFred et le moteur local chargé.

La passerelle, le registre d'accès et le dossier de travail sont temporaires et
liés à localhost ; le moteur réel sur 127.0.0.1:8080 est seulement interrogé pour
l'inférence. Un seul message utilisateur OpenAI porte un texte et une image PNG
intégrée. Aucun mock, aucune écriture de production, aucun journal.

Exécution (PYTHONPATH fourni pour lanceur/, shared/, agent/) :
    python maintenance/maya/recette_vision.py
"""

import base64
import json
import secrets
import sys
import tempfile
from pathlib import Path

from core import health
from hermes_fred import HermesFred
from remote import AccessStore

ENGINE_HOST = '127.0.0.1'
ENGINE_PORT = 8080
IMAGE = Path('E:/Maya/docs/media/setup-tui/03-compiling.png')
PROMPT = ('Quelle opération est en cours et à quel pourcentage ? '
          'Réponds en une phrase sans outil.')


def image_message():
    """Un seul message user OpenAI avec le texte et l'image lue en base64."""
    encoded = base64.b64encode(IMAGE.read_bytes()).decode('ascii')
    return {'role': 'user', 'content': [
        {'type': 'text', 'text': PROMPT},
        {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + encoded}}]}


def main():
    state = health(ENGINE_HOST, ENGINE_PORT, timeout=5)
    model = state.get('model')
    if not state.get('loaded') or not isinstance(model, str) or not model:
        raise RuntimeError('La recette exige le modèle local déjà chargé sur %s:%d.'
                           % (ENGINE_HOST, ENGINE_PORT))

    with tempfile.TemporaryDirectory(prefix='maya-recette-vision-') as folder:
        store = AccessStore(folder)
        store.configure({'enabled': True, 'url': 'wireguard://10.77.0.1:8766'})
        owner = store.issue('Recette vision Maya')['id']
        hermes = HermesFred(store, lambda: (ENGINE_PORT, model, ''), port=0, private_port=0)
        store.hermes = store.workspace.hermes = hermes
        try:
            hermes.start()
            request = secrets.token_hex(16)
            conversation = secrets.token_hex(16)
            frames = []
            for raw in hermes.stream(owner, {'messages': [image_message()],
                                             'reasoning_effort': 'none'},
                                     request, conversation):
                for line in raw.splitlines():
                    if line.startswith(b'data: ') and line != b'data: [DONE]':
                        frames.append(json.loads(line[6:]))
            content = ''.join(value.get('choices', [{}])[0].get('delta', {}).get('content', '')
                              for value in frames)
            result = hermes.action(owner, {'action': 'reconcile', 'request_id': request,
                                           'conversation_id': conversation})
            print(content)
            print('reconcile : ' + result['status'])
            if result['status'] != 'completed' or not content.strip():
                raise AssertionError('Une réponse vision doit être finalisée et non vide.')
        finally:
            hermes.close()
            store.workspace.shutdown()
            store.voice.close()


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
