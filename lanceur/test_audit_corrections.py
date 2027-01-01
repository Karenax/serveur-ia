"""Cross-contract regressions found by the October audit, using isolated data."""
import base64
from contextlib import contextmanager, closing
import secrets
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from client_storage import ClientStorage
from remote import AccessStore
from workspace import DEFAULT_LIMITS


@contextmanager
def fixture():
    with tempfile.TemporaryDirectory(prefix='fred-audit-') as folder:
        store = AccessStore(Path(folder))
        store.configure({'enabled': True, 'url': 'wireguard://10.77.0.1:8766'})
        case = SimpleNamespace(store=store, a=store.issue('A')['id'], b=store.issue('B')['id'])
        try: yield case
        finally:
            store.workspace.shutdown(); store.voice.close()


class AuditCorrections(unittest.TestCase):
    def test_project_conversations_export_with_archive_state_and_valid_backup(self):
        with fixture() as c:
            storage = ClientStorage(c.store)
            project = c.store.workspace.action(c.a, {'action':'project_create','title':'Export'})['id']
            identity = secrets.token_hex(16)
            c.store.workspace.action(c.a, {'action':'conversation_save','project':project,'id':identity,
                'title':'Conversation','messages':[{'role':'user','content':'Question'}],
                'revision':0,'reset_id':c.store.workspace.history_read(c.a)['reset_id']})
            for archived, revision in ((False,1),(True,2)):
                if archived: c.store.workspace.action(c.a, {'action':'conversation_archive','id':identity,'revision':1,'archived':True})
                storage.synchronize()
                path = storage.directory(c.a)/'donnees.sqlite3'
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(db.execute('SELECT archived,revision FROM conversations').fetchone(), (int(archived),revision))
                    self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                c.store.workspace.validate_backup(base64.b64encode(path.read_bytes()).decode(), {c.a})
            storage.close()

    def test_memory_edit_uses_delta_at_quota_boundary(self):
        with fixture() as c:
            w=c.store.workspace; project=w.action(c.b,{'action':'project_create','title':'Quota'})['id']
            memory=w.action(c.b,{'action':'memory_create','project':project,'text':'M'*1500})['id']
            w.admin_action({'action':'policy','owner':c.b,'limits':{**DEFAULT_LIMITS,'storage_mb':1}},{c.a,c.b})
            with patch.object(w,'usage',return_value=1024*1024-1000):
                revision=w.snapshot(c.b)['projects'][0]['memories'][0]['revision']
                saved=w.action(c.b,{'action':'memory_save','id':memory,'text':'M'*1500,'revision':revision})
                saved=w.action(c.b,{'action':'memory_save','id':memory,'text':'M'*1400,'revision':saved['revision']})
                with self.assertRaisesRegex(ValueError,'stockage'): w.action(c.b,{'action':'memory_save','id':memory,'text':'é'*1500,'revision':saved['revision']})

    def test_client_exports_skip_unchanged_owners_and_isolate_failed_client(self):
        with fixture() as c:
            storage=ClientStorage(c.store)
            storage.synchronize(incremental=True)
            with patch.object(storage,'publish',wraps=storage.publish) as publish:
                storage.synchronize(incremental=True)
                self.assertEqual(publish.call_count,0)
                with c.store.workspace.db() as db:db.execute("INSERT OR REPLACE INTO settings VALUES('worker','synthetic-heartbeat')")
                storage.synchronize(incremental=True)
                self.assertEqual(publish.call_count,0,'Worker lease heartbeats do not change exported client data')
                c.store.workspace.action(c.b,{'action':'project_create','title':'Une modification'})
                storage.synchronize(incremental=True)
                self.assertEqual(publish.call_count,1)
                self.assertEqual(publish.call_args.args[0]['client']['id'],c.b)
            original=storage.publish
            def broken(snapshot):
                if snapshot['client']['id']==c.a:raise sqlite3.OperationalError('Synthetic schema failure')
                return original(snapshot)
            storage.changed()
            with patch.object(storage,'publish',side_effect=broken):storage.synchronize(incremental=True)
            self.assertEqual(storage.client_status(c.a)['status'],'error')
            self.assertEqual(storage.client_status(c.b)['status'],'ready')
            storage.close()

    def test_knowledge_skips_unchanged_sources_but_refreshes_after_edit(self):
        from knowledge import Knowledge
        from test_knowledge import FixtureEngine
        with fixture() as c:
            index=Knowledge(c.store.workspace,FixtureEngine());c.store.workspace.knowledge=index
            try:
                with patch.object(index,'source_records',wraps=index.source_records) as read:
                    index.synchronize(encode=False);index.synchronize(encode=False)
                    self.assertEqual(read.call_count,1)
                    c.store.workspace.action(c.a,{'action':'project_create','title':'Index'})
                    index.synchronize(encode=False)
                    self.assertEqual(read.call_count,2)
            finally:index.close()


if __name__=='__main__':unittest.main()
