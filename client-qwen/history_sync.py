"""Server-owned history with an encrypted offline cache and optimistic merging."""
import copy
import hashlib
import json
import secrets
import threading
import urllib.error
from pathlib import Path
import history_store
from kiara_shared import history_local

def fingerprints(history):
    return {row['id']:hashlib.sha256(json.dumps(row,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            for row in history['conversations']}

def authoritative_turns(local, server):
    """Replace a cached partial turn by its server result without copying the chat.

    A matching turn id authorizes only the assistant result. User messages and
    conversation scope must still agree; unrelated simultaneous edits keep the
    existing conflict-copy behavior.
    """
    if any(local.get(k) != server.get(k) for k in ('id', 'project_id', 'document_id', 'archived', 'model')):
        return None
    left, right = local['messages'], server['messages']
    if len(left) > len(right): return None
    changed = False
    for index, message in enumerate(left):
        target = right[index]
        if message == target: continue
        same_turn = message.get('turn_id') and message.get('turn_id') == target.get('turn_id')
        if same_turn and message['role'] == target['role'] == 'assistant' and not target.get('interrupted'):
            changed = True; continue
        normalized = {k:v for k,v in message.items() if not ((k=='reasoning_content' and not v) or (k=='interrupted' and not v))}
        other = {k:v for k,v in target.items() if not ((k=='reasoning_content' and not v) or (k=='interrupted' and not v))}
        if normalized != other: return None
    for index in range(len(left),len(right)):
        message=right[index]
        if message['role']!='assistant' or not message.get('turn_id') or index==0 or right[index-1].get('turn_id')!=message['turn_id'] or right[index-1]['role']!='user':
            return None
        changed=True
    if not changed:return None
    return {**copy.deepcopy(local), 'messages':copy.deepcopy(right)}

def merge(local,server,base):
    """Keep independent edits; conflicting messages become a separate conversation."""
    left={r['id']:r for r in local['conversations']};right={r['id']:r for r in server['conversations']}
    lh=fingerprints(local);rh=fingerprints(server);rows=[];current=local['currentId'];conflicts=0
    for identity in dict.fromkeys([*left,*right]):
        l=left.get(identity);r=right.get(identity);before=base.get(identity)
        if l==r:
            if l is not None:rows.append(copy.deepcopy(l))
        elif before and lh.get(identity)==before:
            if r is not None:rows.append(copy.deepcopy(r))
        elif before and rh.get(identity)==before:
            if l is not None:rows.append(copy.deepcopy(l))
        elif l is None:
            if r is not None:rows.append(copy.deepcopy(r))
        elif r is None:rows.append(copy.deepcopy(l))
        else:
            reconciled=authoritative_turns(l,r)
            if reconciled is not None:
                rows.append(reconciled);continue
            rows.append(copy.deepcopy(r));branch=copy.deepcopy(l);branch['id']=secrets.token_hex(16)
            branch['title']=branch['title'][:103]+' (copie locale)';branch.pop('server_revision',None)
            rows.append(branch);conflicts+=1
            if current==identity:current=branch['id']
    if not rows:raise history_store.HistoryError('Conserver au moins une conversation.')
    if current not in {r['id'] for r in rows}:current=rows[0]['id']
    return history_store.validate({'conversations':rows,'currentId':current},extended=True),conflicts

class HistorySync:
    def __init__(self,remote,path,protect):
        self.remote=remote;self.path=Path(path);self.meta_path=self.path.with_suffix('.sync.dpapi');self.protect=protect
        self.lock=threading.RLock();self.worker_lock=threading.Lock();self.worker=None
        self.paged = False
        self.reset_path=self.path.with_suffix('.reset-id')
        with history_store.LOCK,history_store.locked(self.path):
            from history_migrations import migrate_cache
            quarantined=migrate_cache(self.path,self.meta_path,self.reset_path,protect)
        try:self.meta=json.loads(protect(self.meta_path.read_bytes(),decrypt=True))
        except (OSError,ValueError):self.meta={}
        if not isinstance(self.meta,dict) or not isinstance(self.meta.get('base',{}),dict):self.meta={}
        self.meta['reset_id']=history_store.HISTORY_RESET_ID
        self.result={'server_synced':False,'pending':True,'message':'Copie locale chargée · connexion au serveur nécessaire.'}
        if quarantined:self.result['message']='Ancien historique conservé dans une copie de récupération · connexion au serveur nécessaire.'

    def status(self):return dict(self.result)

    def read(self):
        value=history_local.read(self.path,self.protect)
        return {'history':value['history'],'revision':value['revision'],**self.status()}

    def write(self,history,revision):
        with self.lock:
            result=history_local.write(self.path,self.protect,history,revision)
            self.result={'server_synced':False,'pending':True,'message':'Copie locale chiffrée enregistrée · synchronisation en attente.'}
        self.schedule();return {'saved':True,'revision':result['revision'],**self.status()}

    def request(self, path, body=None):
        with self.remote.activity_lock:self.remote.active_requests+=1
        try:
            with self.remote.open(path,json.dumps(body,ensure_ascii=False).encode() if body is not None else None) as response:return json.load(response)
        finally:
            with self.remote.activity_lock:self.remote.active_requests-=1

    def api(self, body=None, *, cached=None, base=None):
        path = '/v1/history/pages'
        if body is None:
            try:
                index = self.request(path, {'action': 'index'})
            except urllib.error.HTTPError as error:
                if error.code not in (404, 405):
                    raise
                self.paged = False
            else:
                self.paged = True
                rows = []
                cached_rows = {row['id']: row for row in cached['conversations']} if cached else {}
                hashes = fingerprints(cached) if cached else {}
                marker = {key: index[key] for key in ('revision', 'generation')}
                for entry in index['conversations']:
                    row = entry['details']
                    identity = row['id']
                    if hashes.get(identity) == entry['hash']:
                        rows.append(cached_rows[identity])
                        continue
                    messages = []
                    offset = 0 if entry['count'] else None
                    while offset is not None:
                        page = self.request(path, {'action': 'page', 'id': identity, 'offset': offset, **marker})
                        messages.extend(page['messages'])
                        offset = page['next']
                    rows.append({**row, 'messages': messages})
                index['history'] = history_store.validate({'conversations': rows, 'currentId': index['currentId']},extended=True) if rows else None
                index['hashes'] = {entry['details']['id']: entry['hash'] for entry in index['conversations']}
                return index
        elif self.paged:
            history = body['history']
            if base is None:
                base = self.meta.get('full_base', self.meta.get('base', {})) if self.meta.get('server_revision') == body['revision'] else {}
            hashes = fingerprints(history)
            rows = {row['id']: row for row in history['conversations']}
            delta = {key: value for key, value in body.items() if key != 'history'}
            delta.update(action='save', currentId=history['currentId'], order=list(rows),
                         changed={identity: row for identity, row in rows.items() if hashes[identity] != base.get(identity)})
            try:
                return self.upload(path, delta)
            except urllib.error.HTTPError as error:
                if error.code not in (404, 405):
                    raise
                self.paged = False
        return self.request('/v1/history', body)

    def upload(self, path, delta):
        changes = json.dumps(delta['changed'], ensure_ascii=False, separators=(',', ':'))
        if len(changes.encode()) <= 256 * 1024:
            return self.request(path, delta)
        step = 128 * 1024
        fragments = [changes[offset:offset + step] for offset in range(0, len(changes), step)]
        manifest = {key: value for key, value in delta.items() if key != 'changed'}
        upload = self.request(path, {**manifest, 'action': 'begin', 'parts': len(fragments)})['upload']
        marker = {key: delta[key] for key in ('revision', 'generation')}
        for position, fragment in enumerate(fragments):
            self.request(path, {**marker, 'action': 'part', 'upload': upload, 'position': position, 'fragment': fragment})
        return self.request(path, {**marker, 'action': 'commit', 'upload': upload})

    def remember(self,history,local,server_revision,generation=None):
        legacy=local['legacy']
        self.meta={'server_revision':server_revision,'local_revision':legacy['revision'],'base':fingerprints(legacy['history']),
                   'full_revision':local['revision'],'full_base':fingerprints(history),'reset_id':history_store.HISTORY_RESET_ID,
                   'generation':generation or self.meta.get('generation','')}
        history_store.atomic(self.meta_path,self.protect(json.dumps(self.meta,ensure_ascii=False).encode()))

    def synchronize(self,initial=None):
        with self.worker_lock,self.lock:
            try:
                local=history_local.read(self.path,self.protect);server=self.api(cached=local['history']);history=local['history'];conflicts=0
                if server.get('reset_id')!=history_store.HISTORY_RESET_ID:
                    raise history_store.HistoryError('Mettre à jour le serveur pour utiliser ce client sans profils.')
                if history is not None and server.get('generation') and self.meta.get('generation')!=server['generation'] and (self.meta.get('generation') or server.get('restored')):
                    self.result={'server_synced':False,'pending':True,'needs_merge':True,'requires_restore_ack':True,'message':'État serveur différent : confirmer sa reprise. Votre copie locale sera conservée.'}
                    return {**local,**self.status()}
                if not self.paged and history is not None and history != local['legacy']['history']:
                    self.result={'server_synced':False,'pending':True,'needs_merge':True,'message':'Copie locale complète conservée. Le serveur utilise un ancien format d’historique.'}
                    return {'history':history,'revision':local['revision'],**self.status()}
                if history is None:
                    # A fresh empty placeholder must never replace an existing server history.
                    history=server['history'] or history_store.validate(initial,extended=self.paged)
                    if server['history'] and initial and any(r.get('messages') for r in initial.get('conversations',[])):
                        history,conflicts=merge(history_store.validate(initial,extended=self.paged),server['history'],{})
                elif server['history'] and local['revision']!=self.meta.get('full_revision',self.meta.get('local_revision')):
                    if server['revision']!=self.meta.get('server_revision'):
                        history,conflicts=merge(history,server['history'],self.meta.get('full_base',self.meta.get('base',{})))
                elif server['history']:history=server['history']
                if history!=server['history']:
                    saved=self.api({'history':history,'revision':server['revision'],'reset_id':history_store.HISTORY_RESET_ID,'generation':server.get('generation','')},base=server.get('hashes'));server['revision']=saved['revision']
                if history!=local['history']:
                    local=history_local.write(self.path,self.protect,history,local['revision'])
                self.remember(history,local,server['revision'],server.get('generation',''))
                self.result={'server_synced':True,'pending':False,'message':'Historique enregistré sur le serveur · copie locale chiffrée.','merged':conflicts}
                return {'history':history,'revision':local['revision'],**self.status()}
            except Exception as error:
                self.result={'server_synced':False,'pending':True,'message':'Copie locale conservée · '+str(error)}
                raise

    def available(self):
        return self.remote.connected or (getattr(self.remote,'reachable',False) and getattr(self.remote,'code','') in ('model_unloaded','no_models'))

    def acknowledge_restore(self,confirmed=False):
        if confirmed is not True:raise history_store.HistoryError('Confirmez la reprise de l’historique du serveur.')
        with self.worker_lock,self.lock:
            local=history_local.read(self.path,self.protect);server=self.api()
            if server.get('reset_id')!=history_store.HISTORY_RESET_ID or not server.get('generation'):
                raise history_store.HistoryError('État de reprise serveur incompatible.')
            if not self.result.get('requires_restore_ack'):raise history_store.HistoryError('Aucune reprise à confirmer ; resynchronisez le client.')
            backup=self.path.with_name(self.path.stem+'.avant-restauration-'+secrets.token_hex(6)+'.dpapi')
            if self.path.exists():history_store.atomic(backup,self.path.read_bytes())
            prefixes=history_local.prefix_path(self.path)
            if prefixes.exists():history_store.atomic(history_local.prefix_path(backup),prefixes.read_bytes())
            history=server['history'] or {'conversations':[{'id':secrets.token_hex(16),'title':'Nouvelle conversation','messages':[]}],'currentId':''}
            if not history['currentId']:history['currentId']=history['conversations'][0]['id']
            saved=history_local.write(self.path,self.protect,history,local['revision'])
            self.remember(history,saved,server['revision'],server['generation'])
            self.result={'server_synced':True,'pending':False,'message':'Historique serveur repris ; copie précédente chiffrée conservée.','restore_backup':str(backup)}
            return {'history':history,'revision':saved['revision'],**self.status()}

    def schedule(self):
        if not self.available() or 'server_revision' not in self.meta or self.result.get('needs_merge'):return
        if not self.worker_lock.acquire(blocking=False):return
        def work():
            try:
                while self.available():
                    with self.lock:
                        local=history_local.read(self.path,self.protect);revision=self.meta['server_revision']
                        if not local['history'] or local['revision']==self.meta.get('full_revision',self.meta.get('local_revision')):break
                    # Writes can continue in the encrypted cache during an upload.
                    saved=self.api({'history':local['history'],'revision':revision,'reset_id':history_store.HISTORY_RESET_ID,'generation':self.meta.get('generation','')})
                    with self.lock:
                        self.remember(local['history'],local,saved['revision'])
                        latest=history_local.read(self.path,self.protect)
                        pending=latest['revision']!=local['revision']
                        self.result={'server_synced':not pending,'pending':pending,'message':'Synchronisation en cours…' if pending else 'Historique enregistré sur le serveur · copie locale chiffrée.'}
            except Exception as error:
                self.result={'server_synced':False,'pending':True,'needs_merge':isinstance(error,urllib.error.HTTPError) and error.code==409,'message':'Copie locale conservée · synchronisation en attente : '+str(error)}
            finally:self.worker_lock.release()
        self.worker=threading.Thread(target=work,daemon=True);self.worker.start()

    def flush(self):
        self.schedule()
        worker=self.worker
        if worker and worker.is_alive():worker.join(timeout=5)
        return self.status()
