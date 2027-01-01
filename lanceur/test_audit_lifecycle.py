"""Data preservation and semantic intent guards."""
import json
import tempfile
import unittest

from assistant_commands import check_intent
from workspace import Workspace


class AuditLifecycleTests(unittest.TestCase):
    def test_missing_reset_marker_preserves_current_server_history(self):
        with tempfile.TemporaryDirectory() as folder:
            first=Workspace(folder)
            history={'currentId':'one','conversations':[{'id':'one','title':'À garder','messages':[]}]}
            with first.db() as db:
                db.execute('INSERT INTO client_histories VALUES(?,?,1,1)',('a',json.dumps(history)))
                db.execute("DELETE FROM settings WHERE key='history_reset_id'")
                db.execute('PRAGMA user_version=1')
            first.shutdown()
            second=Workspace(folder)
            try:
                self.assertEqual(second.history_read('a')['history'],history)
                with second.db() as db:self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],2)
            finally:second.shutdown()

    def test_negative_quoted_and_explanatory_requests_do_not_authorize_writes(self):
        for operation, phrase in (
            ('memory_forget','N’oublie pas mon adresse.'),
            ('memory_add','Ne mémorise pas cette information.'),
            ('reminder_cancel','Explique la phrase « annule mon rappel » sans rien modifier.'),
            ('task_cancel','Ne supprime jamais ma tâche.'),
            ('task_cancel','Ne supprime rien.'),
            ('memory_update','Traduis « modifie mon souvenir ».'),
        ):
            with self.subTest(phrase=phrase),self.assertRaises(ValueError):check_intent(operation,phrase)
        for operation, phrase in (
            ('memory_add','Mémorise mon adresse.'),
            ('memory_forget','Oublie mon adresse.'),
            ('reminder_cancel','Annule mon rappel.'),
            ('memory_update','Peux-tu modifier mon souvenir ?'),
            ('memory_add','Ne supprime rien, mais mémorise ma préférence.'),
            ('reminder_create','N’oublie pas de me rappeler mon rendez-vous.'),
        ):
            with self.subTest(phrase=phrase):check_intent(operation,phrase)


if __name__=='__main__':unittest.main()
