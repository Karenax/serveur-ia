"""Mermaid generation, reference persistence and the tool's input contract."""
import unittest

from conversation_diagrams import flowchart, reference, without_diagram
from hermes_tools import FredTools
import test_hermes_conversations

LINKS = [{'from': 'Dépôt', 'to': 'Valider ?'}, {'from': 'Valider ?', 'to': 'Archivage', 'label': 'Oui → Archivage'},
         {'from': 'Valider ?', 'to': 'Dépôt', 'label': 'Non'}]


class MermaidTurnTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_hermes_conversations.ConversationsTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def test_graph_is_displayed_and_recovered_without_reading_it_aloud(self):
        fixture = self.fixture
        created = []

        class Renderer:
            def create(self, owner, title, source, alt):
                created.append((owner, title, source, alt))
                return 'c' * 32

        fixture.store.diagrams = Renderer()
        verify = lambda owner, context: fixture.manager.context(owner) is context and fixture.manager.valid(owner, context)
        tools = FredTools(fixture.store.workspace, verify, diagrams=fixture.store.diagrams)
        request = {'jsonrpc': '2.0', 'id': 42, 'method': 'tools/call',
                   'params': {'name':'fred_mermaid', 'arguments': {
                       'title': 'Circuit de validation', 'links': LINKS}}}

        def call_tool(owner):
            context = fixture.manager.context(owner)
            for _ in range(2):
                result = tools.dispatch(owner, context, request)['result']
                self.assertFalse(result['isError'])

        fixture.service.before_open = call_tool
        events = fixture.run_turn()
        self.assertEqual(len(created), 1)
        spoken = ''.join(choice.get('delta', {}).get('content', '') for event in events
                         for choice in event.get('choices', []))
        self.assertEqual(spoken, fixture.service.output)
        visible = spoken + reference('c' * 32)
        self.assertEqual(next(event['hermes_answer']['text'] for event in events if 'hermes_answer' in event), visible)
        self.assertEqual(fixture.completed()['text'], visible)
        self.assertEqual(fixture.run_turn()[1]['hermes_answer']['text'], visible)
        self.assertEqual(len(created), 1)

    def test_only_structured_labels_and_existing_links(self):
        title, source, alt = flowchart('Circuit de validation', LINKS)
        self.assertEqual(title, 'Circuit de validation')
        self.assertIn('n1{"Valider ?"}', source)
        self.assertIn('Valider ? → Dépôt (Non)', alt)
        with self.assertRaises(ValueError):
            flowchart('Circuit', [{'from':'<img src=x>', 'to':'Dépôt'}])
        with self.assertRaises(ValueError):
            flowchart('Circuit', [{'from':'Dépôt'}])
        self.assertEqual(without_diagram('Réponse' + reference('a' * 32)), 'Réponse')
