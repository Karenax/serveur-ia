"""Isolation, persistence, quotas, parsing, tools, gateway and backup integration."""
import base64
import io
import json
from pathlib import Path
import secrets
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'client-qwen'))
from workspace import Workspace,Denied,Conflict,extract,DEFAULT_LIMITS,HISTORY_RESET_ID,GLOBAL_BYTES,LEGACY_SNAPSHOT_BYTES
from scheduler import Scheduler

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='fred-workspace-');self.home=Path(self.tmp.name);self.w=Workspace(self.home)
        self.p=self.act('project_create',title='Projet A')['id']
    def tearDown(self):self.w.shutdown();self.tmp.cleanup()
    def act(self,action,**values):return self.w.action('a',{'action':action,'reset_id':HISTORY_RESET_ID,**values})
    def document(self,content='Le budget approuvé est de 2500 euros.'):
        return self.act('document_create',project=self.p,title='Budget',text=content)['id']

    def test_owner_isolation_on_all_objects(self):
        d=self.document();m=self.act('memory_create',project=self.p,text='Préférer le français')['id']
        for action,v in [('document_get',{'id':d}),('document_download',{'id':d}),('document_delete',{'id':d}),('memory_delete',{'id':m}),('project_save',{'id':self.p}),('search',{'project':self.p,'query':'budget'}),('document_create',{'project':self.p,'title':'attack','text':'x'})]:
            with self.subTest(action=action),self.assertRaises(Denied):self.w.action('b',{'action':action,**v})
        self.assertEqual(self.w.snapshot('b')['projects'],[])

    def test_revision_conflicts_retain_original(self):
        d=self.document();self.act('document_save',id=d,project=self.p,title='Budget',text='budget 3500',revision=1)
        with self.assertRaises(Conflict):self.act('document_save',id=d,project=self.p,title='Budget',text='budget 1',revision=1)
        self.assertEqual(self.act('document_get',id=d)['text'],'budget 3500')
        self.act('project_save',id=self.p,title='Nouveau',instructions='clair',revision=1)
        with self.assertRaises(Conflict):self.act('project_save',id=self.p,title='Ancien',instructions='',revision=1)

    def test_document_search_citations_and_delete(self):
        d=self.document();result=self.act('search',project=self.p,query='budget euros')
        self.assertEqual(result['sources'][0]['document'],d);self.assertIn('2500',result['sources'][0]['text'])
        self.act('document_delete',id=d,revision=1)
        self.assertEqual(self.act('search',project=self.p,query='budget euros')['sources'],[])

    def test_explicit_memory_and_permissions(self):
        self.document();m=self.act('memory_create',project=self.p,text='Utiliser les euros')['id']
        context,sources=self.w.context('a',[{'role':'user','content':'Quel budget ?'}],self.p)
        self.assertIn('Utiliser les euros',context[0]['content']);self.assertTrue(sources)
        self.assertNotIn('assistants',self.w.snapshot('a'))
        self.assertNotIn('assistants',self.w.snapshot('a')['capabilities'])
        revision=self.w.snapshot('a')['projects'][0]['memories'][0]['revision']
        saved=self.act('memory_save',id=m,text='Utiliser les dollars',revision=revision)
        self.act('memory_delete',id=m,revision=saved['revision'])
        self.assertFalse(self.w.snapshot('a')['projects'][0]['memories'])

    def test_general_preferences_stay_with_account_and_affair_in_project_chat(self):
        from memory_service import mutate_memory
        affair_a = '11111111-2222-3333-4444-555555555555'
        affair_b = '66666666-7777-8888-9999-aaaaaaaaaaaa'

        def preference(owner, text, scope='global'):
            with self.w.db(owner) as db:
                mutate_memory(self.w, db, owner, None, 'memory_add',
                              {'text': text, 'category': 'preference', 'scope': scope})

        preference('a', 'Préférence globale de A')
        preference('a', 'Préférence personnelle non globale de A', scope='current')
        preference('b', 'Préférence globale de B')
        current = {
            'a': {affair_a: ['Mémoire privée de l’affaire A'],
                  affair_b: ['Mémoire privée de l’affaire B']},
            'b': {affair_a: ['Mémoire privée de B sur l’affaire A'],
                  affair_b: ['Mémoire privée de B sur l’affaire B']},
        }

        def context(owner, identity, query):
            if identity not in current.get(owner, {}):
                raise Denied('Accès projet refusé.')
            return {'title': 'Affaire fictive', 'items': [], 'memories': current[owner][identity]}

        self.w.agent_context = context
        question = [{'role': 'user', 'content': 'Quelle est la prochaine étape ?'}]
        _, _, instructions = self.w.context('a', question, affair_a, separate=True)
        self.assertIn('Préférence globale de A', instructions)
        self.assertNotIn('Préférence globale de B', instructions)
        self.assertNotIn('Préférence personnelle non globale de A', instructions)
        self.assertIn('Mémoire privée de l’affaire A', instructions)
        self.assertNotIn('Mémoire privée de l’affaire B', instructions)

        _, _, other = self.w.context('b', question, affair_b, separate=True)
        self.assertIn('Préférence globale de B', other)
        self.assertNotIn('Préférence globale de A', other)
        self.assertIn('Mémoire privée de B sur l’affaire B', other)
        self.assertNotIn('Mémoire privée de l’affaire A', other)

        with self.assertRaises(Denied):
            self.w.context('c', question, affair_a, separate=True)

    def test_project_context_recalls_a_late_complete_memory_within_a_small_window(self):
        project = '11111111-2222-3333-4444-555555555555'

        filler = [('Notes diverses pour les comptes rendus. ' * 45) + str(index) for index in range(12)]
        useful = 'La réserve de l’avenant concerne uniquement le coffret électrique.'
        current = [*filler, useful]

        def context(owner, identity, query):
            if owner != 'a' or identity != project:
                raise Denied('Accès projet refusé.')
            return {'title': 'Affaire fictive', 'items': [], 'memories': current}

        self.w.agent_context = context
        question = [{'role': 'user', 'content': 'Notes de préparation. ' * 100 + 'Quelle réserve pour l’avenant électrique ?'}]
        _, _, instructions = self.w.context('a', question, project, separate=True, context_window=16384)
        self.assertIn(useful, instructions)
        self.assertNotIn(filler[-1], instructions)
        with self.assertRaises(Denied):
            self.w.context('b', question, project, separate=True, context_window=16384)
        current.remove(useful)
        _, _, instructions = self.w.context('a', question, project, separate=True, context_window=16384)
        self.assertNotIn(useful, instructions)

    def test_document_context_rejects_other_project(self):
        d=self.document();p=self.act('project_create',title='Autre')['id']
        with self.assertRaises(Denied):self.w.context('a',[{'role':'user','content':'budget'}],p,document=d)

    def test_conversation_publish_is_explicit_and_versioned(self):
        id=secrets.token_hex(16);messages=[{'role':'user','content':'privé'},{'role':'assistant','content':'réponse'}]
        self.assertEqual(self.w.snapshot('a')['projects'][0]['conversations'],[])
        self.act('conversation_save',project=self.p,id=id,title='Discussion',messages=messages)
        with self.assertRaises(Conflict):self.act('conversation_save',project=self.p,id=id,title='Discussion',messages=messages,revision=0)
        with self.assertRaises(Denied):self.w.action('b',{'action':'conversation_get','id':id})
        self.assertEqual(self.act('conversation_get',id=id)['messages'],messages)

    def test_move_archive_restore_and_delete_published_conversation(self):
        identity=secrets.token_hex(16);messages=[{'role':'user','content':'À conserver'}]
        target=self.act('project_create',title='Projet B')['id']
        self.act('conversation_save',project=self.p,id=identity,title='Discussion',messages=messages)
        self.assertEqual(self.act('conversation_move',id=identity,project=target,revision=1)['revision'],2)
        projects={p['id']:p for p in self.w.snapshot('a')['projects']}
        self.assertEqual(projects[self.p]['conversations'],[])
        self.assertEqual(projects[target]['conversations'][0]['id'],identity)
        with self.assertRaises(Conflict):self.act('conversation_archive',id=identity,archived=True,revision=1)
        self.act('conversation_archive',id=identity,archived=True,revision=2)
        reloaded=Workspace(self.home);stored=reloaded.action('a',{'action':'conversation_get','id':identity})
        self.assertEqual(stored['messages'],messages);self.assertEqual(stored['archived'],1)
        # Publishing an edited message must preserve the archive state.
        self.act('conversation_save',id=identity,project=target,title='Renommée',messages=messages,revision=3)
        self.assertEqual(self.act('conversation_get',id=identity)['archived'],1)
        self.act('conversation_archive',id=identity,archived=False,revision=4)
        self.act('conversation_delete',id=identity,revision=5)
        with self.assertRaises(Denied):self.act('conversation_get',id=identity)

    def test_conversation_actions_reject_other_owner_and_archived_destination(self):
        identity=secrets.token_hex(16);self.act('conversation_save',id=identity,project=self.p,title='Privée',messages=[])
        other=self.w.action('b',{'action':'project_create','title':'Autre accès'})['id']
        with self.assertRaises(Denied):self.act('conversation_move',id=identity,project=other,revision=1)
        for action,values in [('conversation_move',{'project':other}),('conversation_archive',{'archived':True}),('conversation_delete',{})]:
            with self.subTest(action=action),self.assertRaises(Denied):self.w.action('b',{'action':action,'id':identity,'revision':1,**values})
        target=self.act('project_create',title='Archivé')['id']
        self.act('project_save',id=target,title='Archivé',instructions='',archived=True,revision=1)
        with self.assertRaises(ValueError):self.act('conversation_move',id=identity,project=target,revision=1)
        with self.assertRaises(ValueError):self.act('conversation_archive',id=identity,archived=1,revision=1)
        self.assertEqual(self.act('conversation_get',id=identity)['revision'],1)

    def test_legacy_profile_configuration_retires_without_erasing_user_history(self):
        from workspace import LEGACY_SCHEMA
        legacy=sqlite3.connect(':memory:');legacy.executescript(LEGACY_SCHEMA)
        identity=secrets.token_hex(16)
        legacy.execute('INSERT INTO projects VALUES(?,?,?,?,0,1,?)',(self.p,'a','Ancien projet','',time.time()))
        legacy.execute('INSERT INTO conversations VALUES(?,?,?,?,?,?,?)',(identity,'a',self.p,'Ancienne discussion','[]',1,time.time()))
        legacy.execute("INSERT INTO assistants VALUES('code','Code','Anciennes consignes','documents',1)")
        legacy.execute('INSERT INTO documents VALUES(?,?,?,?,?,?,?,1,?)',(identity,'a',self.p,'Note','Texte conservé',None,'note',time.time()))
        old={'currentId':identity,'conversations':[{'id':identity,'title':'Ancienne discussion','messages':[{'role':'user','content':'Ancien texte'}]}]}
        legacy.execute('INSERT INTO client_histories VALUES(?,?,1,?)',('a',json.dumps(old),time.time()))
        raw=legacy.serialize();legacy.close()
        validated=self.w.validate_backup(base64.b64encode(raw).decode(),{'a'})
        self.w.restore(validated)
        self.assertEqual(self.w.history_read('a')['history'],old)
        self.assertEqual(self.w.snapshot('a')['projects'][0]['conversations'][0]['title'],'Ancienne discussion')
        self.assertEqual(self.act('document_get',id=identity)['text'],'Texte conservé')
        with self.w.db() as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='assistants'").fetchone())
            self.assertNotIn('assistant',{r[1] for r in db.execute('PRAGMA table_info(jobs)')})
        # Subsequent writes and restarts keep the restored history.
        self.act('conversation_save',id=identity,project=self.p,title='Nouvelle',messages=[],revision=1)
        self.assertEqual(Workspace(self.home).snapshot('a')['projects'][0]['conversations'][0]['title'],'Nouvelle')

    def test_old_clients_cannot_republish_deleted_discussions(self):
        with self.assertRaises(Conflict):
            self.w.action('a',{'action':'conversation_save','id':secrets.token_hex(16),'project':self.p,'title':'Ancienne','messages':[]})

    def test_storage_and_project_quotas(self):
        self.w.admin_action({'action':'policy','owner':'a','limits':{**DEFAULT_LIMITS,'projects':1,'storage_mb':1}},{'a'})
        with self.assertRaises(ValueError):self.act('project_create',title='Débordement')
        with self.assertRaises(ValueError):self.document('x'*500000)
        self.assertEqual(self.w.snapshot('a')['projects'][0]['documents'],[])

    def test_phase_quotas_accept_20480_and_refuse_20481(self):
        self.assertEqual(DEFAULT_LIMITS['storage_mb'],20480)
        self.assertEqual(GLOBAL_BYTES,80*1024*1024*1024)
        self.assertLess(LEGACY_SNAPSHOT_BYTES,80*1024*1024*1024)
        self.w.admin_action({'action':'policy','owner':'a','limits':{**DEFAULT_LIMITS,'storage_mb':20480,'projects':7}},{'a'})
        with self.w.db() as db:self.assertEqual(self.w.policy(db,'a')['storage_mb'],20480)
        with self.assertRaisesRegex(ValueError,'20480 Mo'):self.w.admin_action({'action':'policy','owner':'a','limits':{**DEFAULT_LIMITS,'storage_mb':20481,'projects':9}},{'a'})
        with self.w.db() as db:
            policy=self.w.policy(db,'a')
        self.assertEqual((policy['storage_mb'],policy['projects'],policy['web']),(20480,7,False))
        with patch.object(self.w,'policy',return_value={'storage_mb':1024*1024,'projects':50,'web':False}),patch.object(self.w,'usage',return_value=GLOBAL_BYTES-1):
            with self.assertRaisesRegex(ValueError,'80 Go'):self.w.quota(None,'a',2)

    def test_quota_refuses_new_writes_short_of_volume_margin(self):
        with patch.object(self.w,'policy',return_value={'storage_mb':20480,'projects':50,'web':False}),patch.object(self.w,'usage',return_value=0),patch('workspace.require_free_space',side_effect=ValueError('Espace disque insuffisant pour enregistrer ces données.')):
            with self.assertRaisesRegex(ValueError,'Espace disque insuffisant'):
                self.w.quota(None,'a',1)

    def test_legacy_backup_refuses_a_snapshot_above_its_limit(self):
        self.document()
        with patch.multiple('workspace',LEGACY_SNAPSHOT_BYTES=1):
            with self.assertRaisesRegex(ValueError,'format historique'):self.w.backup()









    def test_bounded_parsers_utf8_pdf_and_docx(self):
        self.assertEqual(extract('note.txt','Résumé français'.encode()),['Résumé français'])
        for name,raw in [('x.txt',b'\xff'),('x.exe',b'MZ'),('x.pdf',b'not pdf'),('empty.txt',b''),('binary.txt',b'abc\x00')]:
            with self.subTest(name=name),self.assertRaises(ValueError):extract(name,raw)
        from docx import Document
        d=Document();d.add_paragraph('Budget approuvé : 2500 euros');data=io.BytesIO();d.save(data)
        self.assertIn('2500',extract('budget.docx',data.getvalue())[0])
        from pypdf import PdfWriter
        writer=PdfWriter();writer.add_blank_page(200,200);data=io.BytesIO();writer.write(data)
        with self.assertRaisesRegex(ValueError,'OCR'):extract('scan.pdf',data.getvalue())


    def test_real_extraction_subprocess_upload(self):
        raw='Le budget est de 2500 euros.'.encode();d=self.act('document_upload',project=self.p,title='budget.txt',data=base64.b64encode(raw).decode())['id']
        self.assertEqual(self.act('document_get',id=d)['text'],raw.decode())
        self.assertEqual(base64.b64decode(self.act('document_download',id=d)['data']),raw)

    def test_backup_roundtrip_and_foreign_owner_rejection(self):
        d=self.document();value=self.w.backup()
        with self.assertRaises(ValueError):self.w.validate_backup(value,{'b'})
        raw=self.w.validate_backup(value,{'a'});self.w.restore(raw)
        self.assertEqual(self.act('document_get',id=d)['text'],'Le budget approuvé est de 2500 euros.')
        self.assertTrue(self.act('search',project=self.p,query='budget')['sources'])

    def test_backup_rejects_modified_schema(self):
        raw=base64.b64decode(self.w.backup());db=sqlite3.connect(':memory:');db.deserialize(raw);db.execute('CREATE TABLE evil(x)');bad=base64.b64encode(db.serialize()).decode();db.close()
        with self.assertRaisesRegex(ValueError,'Schéma'):self.w.validate_backup(bad,{'a'})

    def test_backup_handles_missing_prefix_table_and_keeps_prefixes(self):
        d=self.document();view={'currentId':'c','conversations':[{'id':'c','title':'Discussion','messages':[]}]}
        prefix=[{'role':'user','content':'Ancien message'}]
        with self.w.db() as db:
            db.execute('INSERT OR REPLACE INTO client_histories VALUES(?,?,1,?)',('a',json.dumps(view),time.time()))
            db.execute("INSERT OR REPLACE INTO history_prefixes VALUES('a','c',?)",(json.dumps(prefix),))
        raw=base64.b64decode(self.w.backup());db=sqlite3.connect(':memory:');db.deserialize(raw)
        self.assertEqual(json.loads(db.execute("SELECT messages FROM history_prefixes WHERE conversation='c'").fetchone()[0]),prefix)
        db.close()
        # A rollback image without the durable prefix table or its trigger must
        # still be backed up, with its histories and documents kept.
        with self.w.db() as db:
            db.execute('DROP TRIGGER history_prefixes_cleanup');db.execute('DROP TABLE history_prefixes')
        raw=base64.b64decode(self.w.backup());db=sqlite3.connect(':memory:');db.deserialize(raw)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM client_histories').fetchone()[0],1)
        self.assertEqual(db.execute('SELECT text FROM documents WHERE id=?',(d,)).fetchone()[0],'Le budget approuvé est de 2500 euros.')
        db.close()

    def test_file_backed_backup_validates_restores_and_keeps_legacy_wrapper(self):
        d=self.document();archive=Path(self.tmp.name)/'snapshot.sqlite3'
        self.assertEqual(self.w.backup_to(archive),archive)
        self.assertEqual(archive.read_bytes()[18:20],b'\x01\x01')
        self.assertFalse(Path(str(archive)+'-wal').exists())
        before=archive.read_bytes()
        validated=self.w.validate_backup_file(archive,{'a'})
        try:
            self.assertTrue(validated.is_file())
            self.assertEqual(archive.read_bytes(),before)
            self.w.restore_file(validated)
            self.assertEqual(self.act('document_get',id=d)['text'],'Le budget approuvé est de 2500 euros.')
        finally:validated.unlink(missing_ok=True)
        self.assertIsInstance(self.w.backup(),str)
        raw=self.w.validate_backup(self.w.backup(),{'a'})
        self.assertEqual(raw[:16],b'SQLite format 3\x00')

    def test_file_backed_backup_rejects_foreign_owner_truncation_and_garbage(self):
        self.document();archive=Path(self.tmp.name)/'snapshot.sqlite3';self.w.backup_to(archive)
        with self.assertRaises(ValueError):self.w.validate_backup_file(archive,{'b'})
        good=archive.read_bytes();archive.write_bytes(good[:-4096])
        with self.assertRaises(ValueError):self.w.validate_backup_file(archive,{'a'})
        garbage=Path(self.tmp.name)/'garbage.sqlite3';garbage.write_bytes(b'not a database')
        with self.assertRaises(ValueError):self.w.validate_backup_file(garbage,{'a'})
        with self.assertRaises(ValueError):self.w.validate_backup_file(Path(self.tmp.name)/'absent.sqlite3',{'a'})

    def test_file_backed_validation_upgrades_a_known_legacy_schema_on_a_copy(self):
        self.document()
        raw=base64.b64decode(self.w.backup())
        db=sqlite3.connect(':memory:');db.deserialize(raw);db.execute('DROP TABLE client_histories')
        legacy=db.serialize();db.close();legacy=legacy[:18]+b'\x01\x01'+legacy[20:]
        source=Path(self.tmp.name)/'legacy.sqlite3';source.write_bytes(legacy);before=source.read_bytes()
        validated=self.w.validate_backup_file(source,{'a'})
        try:
            self.assertNotEqual(validated,source)
            self.assertEqual(source.read_bytes(),before)
            self.assertFalse(Path(str(validated)+'-wal').exists())
            self.w.restore_file(validated)
            self.assertIsNone(self.w.history_read('a')['history'])
        finally:validated.unlink(missing_ok=True)

    def test_backup_restores_agent_project_grant_and_rejects_invalid_bindings(self):
        from agent_access import AgentAccess
        from types import SimpleNamespace

        store = SimpleNamespace(workspace=self.w, lock=threading.RLock(), valid_owner=lambda owner: owner == 'a')
        access = AgentAccess(store)
        project_id = '5aa712eb-e182-4da9-8c00-a4da4f34a1bd'
        access.set_operator('a', role='owner', project_ids=[project_id])
        restored = self.w.validate_backup(self.w.backup(), {'a'})
        access.revoke('a')
        self.w.restore(restored)
        self.assertEqual(access.operator_for('a')['project_ids'], [project_id])
        self.assertEqual(access.operator_for('a')['role'], 'owner')

        for owner, role in [('missing', 'owner'), ('a', 'admin')]:
            with self.subTest(owner=owner, role=role), self.w.db() as db:
                db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (
                    'agent-access:' + owner, json.dumps({'role': role, 'project_ids': [project_id], 'person_id': None})))
                db.commit()
                with self.assertRaisesRegex(ValueError, 'Habilitation Agent'):
                    self.w.validate_backup(self.w.backup(), {'a'})
                db.execute('DELETE FROM settings WHERE key=?', ('agent-access:' + owner,))

    def test_agent_catalogue_rejects_restoring_legacy_projects_but_allows_inspection(self):
        legacy = self.w.backup()
        self.w.agent_catalogue = lambda owner: None
        self.assertIsInstance(self.w.validate_backup(legacy, {'a'}), bytes)
        with self.assertRaisesRegex(ValueError, 'projets historiques'):
            self.w.validate_backup(legacy, {'a'}, for_restore=True)
        with tempfile.TemporaryDirectory() as folder:
            clean = Workspace(folder)
            clean.history_write('a', {'history': {'currentId': 'a', 'conversations': [
                {'id': 'a', 'title': 'Discussion', 'messages': []}]}, 'revision': 0,
                'reset_id': HISTORY_RESET_ID})
            clean.agent_catalogue = self.w.agent_catalogue
            self.assertIsInstance(clean.validate_backup(clean.backup(), {'a'}, for_restore=True), bytes)

    def test_drafts_are_encrypted_and_windows_cannot_clear_each_other(self):
        from draft_store import DraftStore
        from client import protect
        settings=self.home/'local-settings.json';a=DraftStore(settings,protect);b=DraftStore(settings,protect)
        draft={'id':secrets.token_hex(16),'project':self.p,'title':'Privé','text':'brouillon confidentiel','revision':1}
        a.write(draft);b.write({**draft,'text':'autre fenêtre'});b.write(None)
        self.assertEqual(a.read()['draft'],draft);self.assertIsNone(b.read()['draft']);self.assertNotIn(b'confidentiel',a.path.read_bytes())
        recovered=DraftStore(settings,protect)
        with patch.object(DraftStore,'active',return_value=False):self.assertEqual(recovered.read()['draft'],draft)
        self.assertFalse(a.path.exists());self.assertEqual(recovered.read()['draft'],draft)

    def test_bad_drafts_preserve_previous_content(self):
        from draft_store import DraftStore
        from client import protect
        store=DraftStore(self.home/'local-settings.json',protect)
        draft={'id':secrets.token_hex(16),'project':self.p,'title':'Note','text':'Texte','revision':1};store.write(draft);before=store.path.read_bytes()
        for changes in [{'revision':False},{'id':'../../outside'},{'text':None},{'secret':'unexpected'}]:
            with self.assertRaises(ValueError):store.write({**draft,**changes})
        self.assertEqual(store.path.read_bytes(),before)

class GatewayWorkspaceTests(unittest.TestCase):
    def test_authenticated_gateway_with_real_wireguard(self):
        from test_remote import RemoteTests
        from wireguard_access import Engine
        from client import Remote
        fixture=RemoteTests();fixture.setUp()
        engine=Engine({'role':'server','wireguard':{'private_key':fixture.wireguard.vault()['private_key']},'listen_port':0,'upstream_port':fixture.gateway.server_port,'peers':fixture.wireguard.peers()})
        remote=Remote(fixture.profile,endpoint=f'127.0.0.1:{engine.port}')
        try:
                def post(value):
                    with remote.open('/v1/workspace/action',json.dumps(value).encode()) as response:return json.load(response)
                p=post({'action':'project_create','title':'Via tunnel'})['id']
                with remote.open('/v1/workspace') as response:self.assertEqual(json.load(response)['projects'][0]['id'],p)
                d=post({'action':'document_create','project':p,'title':'note','text':'Texte privé'})['id']
                self.assertEqual(post({'action':'document_get','id':d})['text'],'Texte privé')
                remote.close()
                self.assertEqual(post({'action':'document_get','id':d})['text'],'Texte privé')
                fixture.store.revoke(fixture.access['id'])
                with self.assertRaises(urllib.error.HTTPError) as error:remote.open('/v1/workspace')
                self.assertEqual(error.exception.code,401)
        finally:
            if remote.bridge:remote.bridge.close()
            engine.close();fixture.tearDown()

    def test_encrypted_operations_backup_contains_spaces_and_restores(self):
        from app import Controller
        from test_remote import RemoteTests
        fixture=RemoteTests();fixture.setUp()
        try:
            c=Controller(fixture.temporary.name,include_legacy=False);c.remote=fixture.store;c.wireguard=fixture.wireguard
            owner=fixture.access['id'];w=c.remote.workspace
            p=w.action(owner,{'action':'project_create','title':'Original'})['id']
            d=w.action(owner,{'action':'document_upload','project':p,'title':'privé.txt','data':base64.b64encode('texte confidentiel de test'.encode()).decode()})['id']
            backup=c.operations.backup('workspace backup password example')
            self.assertNotIn(b'texte confidentiel',Path(backup['file']).read_bytes())
            w.action(owner,{'action':'document_save','id':d,'project':p,'title':'Modifié','text':'nouvelle version','revision':1})
            fixture.store.configure({'enabled':False,'url':'wireguard://10.77.0.1:8766'})
            with patch.object(c,'processes',return_value=[]),patch.object(c,'supervisor',return_value=None):
                c.operations.restore({'file':backup['file'],'password':'workspace backup password example'})
            restored=w.action(owner,{'action':'document_get','id':d});self.assertIn('confidentiel',restored['text'])
            self.assertEqual(base64.b64decode(w.action(owner,{'action':'document_download','id':d})['data']),'texte confidentiel de test'.encode())
        finally:fixture.tearDown()

if __name__=='__main__':unittest.main()
