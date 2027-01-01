"""Historique envoyé au modèle : contenu nul, appels d'outils, souvenirs masqués."""
import json
import secrets
import tempfile
import unittest
from pathlib import Path

from workspace import Workspace
from assistant_commands import execute, model_history

FORGOTTEN = 'Je préfère les réponses courtes et jamais de listes.'
PLACEHOLDER = '[Ancien souvenir oublié ou corrigé. Consulter les souvenirs actuels.]'


class OpenCodeHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Workspace(Path(self.tmp.name))
        self.p = self.w.action('a', {'action': 'project_create', 'title': 'Orion'})['id']

    def tearDown(self):
        self.w.shutdown()
        self.tmp.cleanup()

    def command(self, operation, project=None, **values):
        return execute(self.w, 'a', {'operation': operation, **values},
                       project=project, request_key=secrets.token_hex(16))

    def active_rules(self, text=FORGOTTEN):
        self.command('memory_add', text=text)
        memory = self.command('list')['memories'][0]
        self.command('memory_forget', id=memory['id'], revision=memory['revision'])

    def test_tool_call_with_null_content_is_kept_without_error(self):
        self.active_rules()
        call = {'role': 'assistant', 'content': None, 'id': 'msg_1', 'name': None,
                'tool_calls': [{'id': 'call_1', 'type': 'function',
                                'function': {'name': 'read', 'arguments': '{}'}}]}
        tool = {'role': 'tool', 'content': '{"ok":true}', 'tool_call_id': 'call_1'}
        history = [{'role': 'user', 'content': 'Bonjour'}, call, tool]
        before = json.dumps(history, sort_keys=True)
        result = model_history(self.w, 'a', None, history)
        self.assertEqual(result, history)
        self.assertIsNone(result[1]['content'])
        self.assertEqual(result[1]['tool_calls'], call['tool_calls'])
        self.assertEqual(result[2]['tool_call_id'], 'call_1')
        self.assertEqual(json.dumps(history, sort_keys=True), before)

    def test_tool_call_with_null_content_survives_in_project_scope(self):
        self.active_rules()
        call = {'role': 'assistant', 'content': None, 'tool_calls': [
            {'id': 'call_2', 'type': 'function', 'function': {'name': 'glob', 'arguments': '{}'}}]}
        history = [{'role': 'user', 'content': 'Cherche le fichier'},
                   call, {'role': 'tool', 'content': 'a.py', 'tool_call_id': 'call_2'}]
        self.assertEqual(model_history(self.w, 'a', self.p, history), history)

    def test_forgotten_text_is_masked_with_its_reply(self):
        self.active_rules()
        history = [{'role': 'user', 'content': 'Retiens : ' + FORGOTTEN},
                   {'role': 'assistant', 'content': 'Bien reçu.'},
                   {'role': 'user', 'content': 'Autre question'}]
        result = model_history(self.w, 'a', None, history)
        self.assertEqual(result[0], {'role': 'user', 'content': PLACEHOLDER})
        self.assertEqual(result[1], {'role': 'assistant', 'content': PLACEHOLDER})
        self.assertEqual(result[2], history[2])
        self.assertNotIn('réponses courtes', json.dumps(result))

    def test_multimodal_parts_are_inspected_and_preserved(self):
        self.active_rules()
        parts = [{'type': 'text', 'text': 'Retiens : ' + FORGOTTEN},
                 {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}}]
        history = [{'role': 'user', 'content': parts},
                   {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Noté.'}]}]
        result = model_history(self.w, 'a', None, history)
        self.assertEqual(result[0], {'role': 'user', 'content': PLACEHOLDER})
        self.assertEqual(result[1], {'role': 'assistant', 'content': PLACEHOLDER})

    def test_visible_multimodal_content_is_returned_untouched(self):
        self.active_rules()
        parts = [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,BBBB'}},
                 {'type': 'text', 'text': 'Décris cette image'}]
        history = [{'role': 'user', 'content': parts}]
        self.assertEqual(model_history(self.w, 'a', None, history), history)
        self.assertEqual(history[0]['content'], parts)

    def test_no_rules_returns_the_same_messages(self):
        history = [{'role': 'assistant', 'content': None, 'tool_calls': []},
                   {'role': 'tool', 'content': 'x', 'tool_call_id': 'call_0'}]
        self.assertEqual(model_history(self.w, 'a', None, history), history)


if __name__ == '__main__':
    unittest.main()
