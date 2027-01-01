"""Mermaid generation and the tool's input contract."""
import unittest

from conversation_diagrams import flowchart, reference, without_diagram

LINKS = [{'from': 'Dépôt', 'to': 'Valider ?'}, {'from': 'Valider ?', 'to': 'Archivage', 'label': 'Oui → Archivage'},
         {'from': 'Valider ?', 'to': 'Dépôt', 'label': 'Non'}]


class MermaidTurnTests(unittest.TestCase):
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
