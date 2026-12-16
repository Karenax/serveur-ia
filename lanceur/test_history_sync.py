"""Server histories, offline recovery, conflicts and persistent client settings."""
import base64
import copy
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
import urllib.error
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'client-qwen'))
from history_sync import HistorySync,merge,fingerprints
from workspace import Workspace,Conflict,HISTORY_RESET_ID
from test_remote import client

def history(text='Texte initial',identity='conversation'):
    return {'currentId':identity,'conversations':[{'id':identity,'title':'Discussion','messages':[{'role':'user','content':text}]}]}

class FakeRemote:
    def __init__(self):
        self.connected=True;self.reachable=True;self.code='';self.active_requests=0;self.activity_lock=threading.RLock()
        self.value={'history':None,'revision':0,'reset_id':HISTORY_RESET_ID}
    def open(self,path,body=None):
        if not self.connected and self.code!='model_unloaded':raise urllib.error.URLError('Hors ligne')
        if path != '/v1/history':raise urllib.error.HTTPError(path,404,'Not found',{},io.BytesIO())
        if body is not None:
            data=json.loads(body)
            if data['revision']!=self.value['revision']:raise urllib.error.HTTPError(path,409,'history_conflict',{},io.BytesIO())
            self.value={'history':data['history'],'revision':self.value['revision']+1,'reset_id':HISTORY_RESET_ID}
        return io.BytesIO(json.dumps(self.value).encode())

class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.home=Path(self.tmp.name);self.remote=FakeRemote()
    def tearDown(self):self.tmp.cleanup()
    def sync(self,name='first'):
        return HistorySync(self.remote,self.home/(name+'.history.dpapi'),client.protect)

    def test_extended_history_survives_legacy_server_and_desktop_writes(self):
        from history_pages import dispatch
        from kiara_shared import history_local, history_store
        workspace = Workspace(self.home)
        original = history()
        original['conversations'][0]['messages'] = [
            {'role':'user', 'content':f'{index:04d} ' + 'x' * 9_500} for index in range(1_050)]
        state = dispatch(workspace,'a',{'action':'index'})
        marker = {key:state[key] for key in ('revision','generation','reset_id')}
        dispatch(workspace,'a',{'action':'save','currentId':'conversation','order':['conversation'],
                                'changed':{'conversation':original['conversations'][0]},**marker})
        path=self.home/'large.history.dpapi'
        history_local.write(path,client.protect,original,'')
        server_view=workspace.history_read('a')
        desktop_view=history_store.read(path,client.protect)
        self.assertEqual(server_view['history'],desktop_view['history'])
        self.assertLessEqual(len(server_view['history']['conversations'][0]['messages']),900)
        old_message={'role':'assistant','content':'Ajout après retour'}
        server_view['history']['conversations'][0]['messages'].append(old_message)
        workspace.history_write('a',{key:server_view[key] for key in ('history','revision','generation','reset_id')})
        history_store.write(path,client.protect,server_view['history'],desktop_view['revision'])
        expected=[*original['conversations'][0]['messages'],old_message]
        self.assertEqual(history_local.read(path,client.protect)['history']['conversations'][0]['messages'],expected)
        restored=workspace.validate_backup(workspace.backup(),{'a'})
        workspace.restore(restored)
        state=dispatch(workspace,'a',{'action':'index'})
        self.assertEqual(state['conversations'][0]['count'],len(expected))
        previous=dispatch(workspace,'a',{'action':'page','id':'conversation','offset':0,
                                         'revision':state['revision'],'generation':state['generation']})
        self.assertEqual(previous['messages'][0],expected[0])

    def test_paged_sync_reads_only_changed_conversations_and_keeps_legacy_history(self):
        from history_pages import ROUTE, dispatch
        workspace = Workspace(self.home)
        calls = []

        def request(path, raw=None):
            self.assertEqual(path, ROUTE)
            value = json.loads(raw)
            calls.append(value)
            return io.BytesIO(json.dumps(dispatch(workspace, 'a', value)).encode())

        self.remote.open = request
        initial = history()
        initial['conversations'][0]['messages'] *= 83
        initial['conversations'] += history('Autre discussion', 'second')['conversations']
        first = self.sync()
        first.synchronize(initial)
        second = self.sync('second')
        calls.clear()
        second.synchronize()
        self.assertEqual([call['offset'] for call in calls if call.get('id') == 'conversation'], [0, 40, 80])
        calls.clear()
        second.synchronize()
        self.assertEqual([call['action'] for call in calls], ['index'])
        changed = copy.deepcopy(initial)
        changed['conversations'][1]['title'] = 'Renommée'
        self.remote.connected = False
        second.write(changed, second.read()['revision'])
        self.remote.connected = True
        second.synchronize()
        self.assertEqual(list(calls[-1]['changed']), ['second'])
        self.assertEqual(workspace.history_read('a')['history'], changed)
        calls.clear()
        self.assertEqual(first.synchronize()['history'], changed)
        self.assertEqual([call['id'] for call in calls if call['action'] == 'page'], ['second'])
        state = dispatch(workspace, 'a', {'action': 'index'})
        with self.assertRaises(Conflict):
            dispatch(workspace, 'a', {'action': 'page', 'id': 'second', 'offset': 0,
                                      'revision': state['revision'] - 1, 'generation': state['generation']})
        workspace.validate_backup(workspace.backup(), {'a'})

        large = copy.deepcopy(changed)
        large['conversations'][1]['messages'][0]['content'] = '🧪' * 150_000
        calls.clear()
        real_open = self.remote.open

        def watch_upload(path, raw):
            value = json.loads(raw)
            if value['action'] == 'part':
                self.assertEqual(workspace.history_read('a')['history'], changed)
            return real_open(path, raw)

        self.remote.open = watch_upload
        self.remote.connected = False
        first.write(large, first.read()['revision'])
        self.remote.connected = True
        first.synchronize()
        self.assertEqual([call['action'] for call in calls], ['index', 'page', 'begin', 'part', 'part', 'commit'])
        self.assertEqual(workspace.history_read('a')['history'], large)

    def test_fresh_pc_loads_server_without_empty_overwrite(self):
        first=self.sync();initial=history('Texte confidentiel');first.synchronize(initial)
        second=self.sync('second');placeholder=history('',identity='placeholder');placeholder['conversations'][0]['messages']=[];result=second.synchronize(placeholder)
        self.assertEqual(result['history'],initial);self.assertEqual(self.remote.value['revision'],1)
        self.assertNotIn(b'Texte confidentiel',first.path.read_bytes())
        self.assertEqual(HistorySync(self.remote,first.path,client.protect).read()['history'],initial)

    def test_offline_write_is_uploaded_after_reconnection(self):
        sync=self.sync();result=sync.synchronize(history());self.remote.connected=False
        changed=history('Modifié hors connexion');sync.write(changed,result['revision'])
        self.assertEqual(sync.read()['history'],changed);self.assertTrue(sync.status()['pending'])
        self.remote.connected=True;self.assertTrue(sync.synchronize()['server_synced'])
        self.assertEqual(self.remote.value['history'],changed)

    def test_archive_survives_offline_sync_and_reopening(self):
        from history_store import validate,HistoryError
        sync=self.sync();initial=sync.synchronize(history());self.remote.connected=False
        archived=history();archived['conversations'][0]['archived']=True
        sync.write(archived,initial['revision'])
        self.remote.connected=True;sync.synchronize()
        placeholder=history('',identity='placeholder');placeholder['conversations'][0]['messages']=[]
        reopened=self.sync('second').synchronize(placeholder)
        self.assertTrue(reopened['history']['conversations'][0]['archived'])
        invalid=copy.deepcopy(archived);invalid['conversations'][0]['archived']=1
        with self.assertRaises(HistoryError):validate(invalid)

    def test_concurrent_edits_preserve_both_texts(self):
        one=self.sync();a=one.synchronize(history());two=self.sync('second');b=two.synchronize(history(''))
        self.remote.connected=False
        one.write(history('Texte premier PC'),a['revision']);two.write(history('Texte deuxième PC'),b['revision'])
        self.remote.connected=True;one.synchronize();result=two.synchronize()
        self.assertEqual(result['merged'],1)
        contents={row['messages'][0]['content'] for row in result['history']['conversations']}
        self.assertEqual(contents,{'Texte premier PC','Texte deuxième PC'})

    def test_background_revision_conflict_requires_merge(self):
        sync=self.sync();result=sync.synchronize(history())
        self.remote.value={'history':history('Modification distante'),'revision':2,'reset_id':HISTORY_RESET_ID}
        sync.write(history('Modification locale'),result['revision']);sync.flush()
        self.assertTrue(sync.status()['needs_merge']);self.assertEqual(self.remote.value['history'],history('Modification distante'))
        merged=sync.synchronize();self.assertEqual(merged['merged'],1)

    def test_deletions_and_independent_edits_survive_merge(self):
        original=history();original['conversations'].extend(history('Autre texte','second')['conversations'])
        local=copy.deepcopy(original);local['conversations']=local['conversations'][1:];local['currentId']='second'
        server=copy.deepcopy(original);server['conversations'][1]['messages'][0]['content']='Autre texte modifié'
        merged,count=merge(local,server,fingerprints(original))
        self.assertEqual(count,0);self.assertEqual(len(merged['conversations']),1)
        self.assertEqual(merged['conversations'][0]['messages'][0]['content'],'Autre texte modifié')

    def test_history_remains_available_with_model_stopped(self):
        sync=self.sync();result=sync.synchronize(history());self.remote.connected=False;self.remote.code='model_unloaded'
        sync.write(history('Modèle arrêté'),result['revision']);sync.flush()
        self.assertTrue(sync.status()['server_synced']);self.assertEqual(self.remote.value['history'],history('Modèle arrêté'))

    def test_corrupt_metadata_does_not_destroy_local_history(self):
        sync=self.sync();initial=history();sync.synchronize(initial)
        sync.meta_path.write_bytes(client.protect(b'[]'))
        reopened=self.sync();self.assertEqual(reopened.read()['history'],initial)
        self.assertEqual(reopened.synchronize()['history'],initial)

    def test_server_history_isolation_revision_and_backup_migration(self):
        workspace=Workspace(self.home);initial=history('Historique privé')
        try:
            workspace.history_write('a',{'history':initial,'revision':0,'reset_id':HISTORY_RESET_ID})
            self.assertIsNone(workspace.history_read('b')['history'])
            owner=workspace.admin()['owners'][0];self.assertEqual(owner['projects'],0);self.assertEqual(owner['conversations'],1);self.assertGreater(owner['used_bytes'],0)
            with self.assertRaises(Conflict):workspace.history_write('a',{'history':history('Écrasement'),'revision':0,'reset_id':HISTORY_RESET_ID})
            self.assertEqual(Workspace(self.home).history_read('a')['history'],initial)
            backup=workspace.backup();raw=workspace.validate_backup(backup,{'a'});workspace.restore(raw)
            self.assertEqual(workspace.history_read('a')['history'],initial)
            with self.assertRaises(ValueError):workspace.validate_backup(backup,{'b'})
            db=sqlite3.connect(':memory:');db.deserialize(base64.b64decode(backup));db.execute('DROP TABLE client_histories')
            legacy=base64.b64encode(db.serialize()).decode();db.close()
            migrated=workspace.validate_backup(legacy,{'a'});workspace.restore(migrated)
            self.assertIsNone(workspace.history_read('a')['history'])
            workspace.history_write('a',{'history':initial,'revision':0,'reset_id':HISTORY_RESET_ID})
        finally:workspace.stop.set()

    def test_missing_marker_preserves_valid_cache_and_existing_recovery_archive(self):
        import history_store
        path=self.home/'legacy.history.dpapi';old=history('À effacer')
        history_store.write(path,client.protect,old,'')
        recovery=path.with_name(path.stem+'.unreadable-old.dpapi')
        recovery.write_bytes(client.protect(b'ancienne copie'))
        sync=HistorySync(self.remote,path,client.protect)
        self.assertEqual(sync.read()['history'],old);self.assertTrue(recovery.exists())
        new=history('Nouvelle discussion')
        history_store.write(path,client.protect,new,sync.read()['revision'])
        sync.synchronize(new)
        self.assertEqual(HistorySync(self.remote,path,client.protect).read()['history'],new)
        self.assertEqual(self.remote.value['history'],new)

    def test_server_rejects_old_client_history_upload_after_reset(self):
        workspace=Workspace(self.home)
        with self.assertRaises(Conflict):workspace.history_write('a',{'history':history('Ancienne copie'),'revision':0})
        self.assertIsNone(workspace.history_read('a')['history'])

    def test_preferences_survive_restart_and_preserve_identity(self):
        profile={'url':'wireguard://10.77.0.1:8766','token':'isolated-settings-fixture-identity'}
        with patch.dict(os.environ,{'LOCALAPPDATA':str(self.home)}):
            key=client.local_key(profile);client.save_endpoint(profile,'127.0.0.1:51820')
            values={'theme':'dark','font':'serif','text_size':'large','thinking':False,'sidebar_collapsed':True,'corrector_text':'Mon brouillon confidentiel'}
            client.save_preferences(profile,values);saved=client.client_settings(profile)
            self.assertEqual(saved['preferences'],values);self.assertEqual(saved['endpoint'],'127.0.0.1:51820')
            self.assertEqual(client.local_key(profile),key)
            self.assertNotIn(b'Mon brouillon',client.settings_path(profile).read_bytes())
            with self.assertRaises(ValueError):client.save_preferences(profile,{'font':'invalid'})
            self.assertEqual(client.client_settings(profile)['preferences'],values)

if __name__=='__main__':unittest.main()
