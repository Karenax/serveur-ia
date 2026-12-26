"""Inference-only loopback gateway behind the embedded WireGuard server."""
from __future__ import annotations
import datetime as dt
import hashlib
import hmac
import http.client
from http.server import BaseHTTPRequestHandler
from http_boundary import BoundedHTTPServer, json_body
import json
import os
import re
from pathlib import Path
import tempfile
import secrets
import socket
import select
import shutil
import struct
import threading
import time
from device_fingerprints import DeviceFingerprints, FIELD as DEVICE_FINGERPRINTS, PILOT_ENV, PILOT_SECONDS
from devices import Revocations, fields as device_fields
from scheduler import InteractiveBusy, Scheduler
from text_transform import CancellableResponse, TextTransforms, transform_request
from voice_web import VoiceWeb, CAPABILITIES as VOICE_WEB_CAPABILITIES
from voice_web_plan import plan as plan_voice_web
from voice_response import configure as configure_oral_response, respond as stream_oral_response, INSTRUCTION as ORAL_PROTOCOL
from accounts import Accounts
from operations import VERSION
from publication_window import PublicationWindow
from gateway_admission import AGENT_INFERENCE_IDENTITY, GatewayAdmission
from gateway_chat_adapters import COMPLETE_CHAT_REASONS, estimated_context, forward_model_response, hermes_reply, local_context
from kiara_shared.agent_http import (
    PROJECT_PROGRESS_MAX_BYTES, PROJECT_PROGRESS_REPLY_BYTES,
)
from kiara_shared.releases import DESKTOP_DOWNLOAD, DESKTOP_RELEASE
from workspace import Workspace, Conflict, Denied, IDENTITY_INSTRUCTIONS
from urllib.parse import urlsplit
from core import HOME, ROOT, PYTHON as PYTHON, HIDDEN as HIDDEN, context_capacity, read_json, write_json, health

GATEWAY_PORT = 8766

class GatewayHTTPServer(BoundedHTTPServer):
    def server_close(self):
        if getattr(self,'workspace',None):self.workspace.shutdown()
        if getattr(self,'voice',None):self.voice.close()
        if getattr(self,'voice_max',None):self.voice_max.close()
        super().server_close()
def secure_url(value):
    if not isinstance(value, str):
        raise ValueError('Adresse privée WireGuard attendue.')
    value = value.strip().rstrip('/')
    parsed = urlsplit(value)
    if value and (parsed.scheme != 'wireguard' or parsed.hostname != '10.77.0.1' or parsed.port != 8766 or parsed.username or parsed.password or parsed.path not in ('', '/v1') or parsed.query or parsed.fragment):
        raise ValueError('L’API distante utilise uniquement wireguard://10.77.0.1:8766.')
    try:
        parsed.port
    except ValueError:
        raise ValueError('Port privé invalide.')
    return value.removesuffix('/v1')

class AccessStore:
    def __init__(self, home=HOME):
        self.home = Path(home)
        home = self.home
        self.path = home / 'acces-distants.json'
        self.lock = threading.RLock()
        self.publication = PublicationWindow(home / 'publication-window.json', self.lock)
        self.active = 0
        self.agent_active = 0
        from gateway_embeddings import EmbeddingQueue
        self.embedding_queue = EmbeddingQueue()
        self.maintenance = False
        self.on_access_changed = None
        self.storage = None
        self.hermes = None
        self.agent_bridge = None
        self.agent_inference_token = None
        self.scheduler = Scheduler()
        self.text_transforms = TextTransforms()
        self.voice_web = VoiceWeb(self)
        self.accounts = Accounts(home)
        self.workspace = Workspace(home)
        from written_turns import WrittenTurns
        self.written_turns = WrittenTurns(self.workspace)
        from portal_actions import PortalApprovals
        self.portal_approvals = PortalApprovals()
        from agent_gateway import project_context
        self.workspace.agent_context = lambda owner, project, query: project_context(self, owner, project, query)
        self.workspace.access_lock=self.lock
        from voice import VoiceService
        self.voice = VoiceService(home)
        from voice_max import AdvancedVoice
        self.voice_max = AdvancedVoice(ROOT/'toolchain/voice-max-server')
        from notifications import Notifications
        self.notifications = Notifications(self.workspace)
        self.seen = read_json(home / 'connexions.json', {})
        self.activity_path = home / 'appareils-activite.json'
        self.activity = read_json(self.activity_path, {})
        from client_usage import ClientUsage
        self.usage = ClientUsage(home)
        self.seen_saved_at = 0
        if not self.path.exists():
            write_json(self.path, {'enabled': False, 'url': '', 'clients': []})
        else:
            data=read_json(self.path)
            changed=False
            for client in data.get('clients',[]):
                for field in ('max_tokens','max_completion_tokens'):
                    if field in client:client.pop(field);changed=True
            if changed:write_json(self.path,data)
        self.revocations = Revocations(home)
        records = read_json(self.path, {})
        for client in records.get('clients', []) + records.get('deleted_clients', []):
            if client.get('revoked'):
                self.revocations.revoke(client['id'], 'migration')
        from conversation_images import ConversationImages
        self.images = ConversationImages.configured(home, self.valid_owner)
        from conversation_diagrams import ConversationDiagrams
        self.diagrams = ConversationDiagrams.configured(home)
        from personal_files import PersonalFiles
        self.personal_files = PersonalFiles(home, self.valid_owner)

    def _access_changed(self):
        if self.on_access_changed:
            self.on_access_changed()

    def _public_device(self, client, revoked):
        record = {k:v for k,v in client.items() if k != 'hash'}
        declaration = self.activity.get(client['id'], {})
        record.update(revoked=bool(client.get('revoked') or client['id'] in revoked),
                      device_kind=client.get('device_kind', 'unknown'), device_owner=client.get('device_owner', ''),
                      device_version=client.get('device_version', ''), reported_kind=declaration.get('kind', 'unknown'),
                      reported_version=declaration.get('version', ''), last_transport=declaration.get('transport', 'unknown'),
                      last_activity_epoch=self.seen.get(client['id'], declaration.get('epoch')),
                      has_android_profile=bool(client.get('android_profile') and (self.home/'wireguard-prive/profils-restaures.dpapi').is_file()))
        record['status'] = 'revoked' if record['revoked'] else 'suspended' if client.get('suspended') else 'expired' if client.get('expires_epoch') and client['expires_epoch'] <= time.time() else 'authorized'
        return record

    def metadata(self):
        with self.lock:
            data = read_json(self.path, {'enabled': False, 'url': '', 'clients': []})
            revoked = self.revocations.snapshot()['revocations']
            clients = [self._public_device(c, revoked) for c in data['clients']]
            archived = [self._public_device(c, revoked) for c in data.get('deleted_clients', [])]
            if self.storage:
                for client in clients+archived:client['storage']=self.storage.client_status(client['id'])
            if self.hermes:
                for client in clients+archived:client['hermes']=self.hermes.public(client['id'])
        return {**{k:v for k,v in data.items() if k not in ('deleted_clients', DEVICE_FINGERPRINTS)}, 'clients': clients, 'archived_clients': archived, 'maintenance':self.maintenance, 'active': self.active, 'queue': self.scheduler.snapshot(), 'last_connections': dict(self.seen), 'accounts':self.accounts.metadata(), **({'hermes':self.hermes.status()} if self.hermes else {})}

    def configure(self, values):
        if not isinstance(values.get('enabled'), bool):
            raise ValueError('Activation invalide.')
        url = secure_url(values.get('url', ''))
        with self.lock:
            data = read_json(self.path)
            data.update(enabled=values['enabled'], url=url)
            write_json(self.path, data)
            if not values['enabled']:
                for client in data['clients']:
                    self.scheduler.cancel(client['id']);self.accounts.invalidate(client['id'])
            self.audit('remote_enabled' if values['enabled'] else 'remote_disabled')
        self._access_changed()
        return self.metadata()

    def issue(self, name, resume=None, platform='windows'):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or any(ord(c)<32 or ord(c)==127 for c in name):
            raise ValueError('Nom du client attendu, entre 1 et 80 caractères.')
        identity = resume or secrets.token_hex(8)
        token = 'qwen_' + identity + '_' + secrets.token_urlsafe(32)
        client = {'id': identity, 'name': name.strip(), 'created': dt.datetime.now().astimezone().isoformat(),
                  'revoked': False}
        with self.lock:
            data = read_json(self.path)
            fingerprints = DeviceFingerprints(data)
            digest = hashlib.sha256(token.encode()).hexdigest()
            if resume:
                previous=next((c for c in data['clients'] if c['id']==resume),None)
                if not previous or not previous.get('hermes_pending') or previous.get('revoked') or previous.get('suspended') or self.revocations.contains(resume):
                    raise ValueError('Seule une création Hermes incomplète peut être reprise.')
                previous['hash']=fingerprints.issued_hash(identity,digest);client=previous
            elif len(data['clients']) >= 100:
                raise ValueError('Maximum de 100 accès enregistrés.')
            else:
                client['hash']=fingerprints.issued_hash(identity,digest)
                data['clients'].append(client)
            client['creation_platform']=platform
            if self.hermes:client['hermes_pending']=True
            write_json(self.path, data)
            self.audit('client_created', identity)
        if self.hermes:
            with self.lock:
                pending=read_json(self.path)
                next(c for c in pending['clients'] if c['id']==identity)['hermes_pending']=True
                write_json(self.path,pending)
            try:
                self.hermes.ensure(identity,client['name'])
                with self.lock:
                    pending=read_json(self.path)
                    next(c for c in pending['clients'] if c['id']==identity).pop('hermes_pending',None)
                    write_json(self.path,pending)
            except Exception:
                self.audit('hermes_provisioning_failed',identity)
                raise ValueError('Création Hermes incomplète ; reprenez cette fiche dans la console.') from None
        return {'id': identity, 'name': client['name'], 'token': token, 'url': data['url']}

    def device(self, values):
        update = device_fields(values)
        with self.lock:
            data = read_json(self.path)
            client = next((c for c in data['clients'] if c['id'] == values.get('id')), None)
            if client is None:
                raise ValueError('Appareil inconnu.')
            for field in ('kind', 'owner', 'version'):
                if field in update: client['device_'+field] = update[field]
            if 'name' in update: client['name'] = update['name']
            write_json(self.path, data)
            self.audit('device_configured', client['id'])
        return self.metadata()

    def heartbeat(self, identity, values):
        declaration = device_fields(values, declaration=True)
        with self.lock:
            if not self.valid_owner(identity):
                raise Denied('Accès appareil désactivé.')
            now = time.time()
            self.seen[identity] = now
            self.activity[identity] = {**self.activity.get(identity, {}), **declaration, 'epoch': now}
            write_json(self.activity_path, self.activity)
            write_json(self.home/'connexions.json', self.seen)
            self.seen_saved_at = now
            if self.storage:self.storage.changed(identity or None)
            return {'id': identity, 'server_epoch': now, 'declared': declaration}

    def usage_summary(self, period='day'):
        with self.lock:
            data = read_json(self.path,{})
            records = data.get('clients',[]) + [{**row,'deleted':True} for row in data.get('deleted_clients',[])]
        return self.usage.summary(records,period)

    def valid_owner(self, identity, *, credential_hash=None):
        with self.lock:
            if self.maintenance: return False
            data = read_json(self.path, {})
            if not data.get('enabled'): return False
            try:
                if self.revocations.contains(identity): return False
                fingerprints = DeviceFingerprints(data)
                if fingerprints.version == 2: fingerprints.key()
                return any(c['id'] == identity and not c['revoked'] and not c.get('suspended')
                           and not c.get('hermes_pending')
                           and (not c.get('expires_epoch') or c['expires_epoch'] > time.time())
                           and (credential_hash is None or fingerprints.matches(c, credential_hash))
                           for c in data.get('clients', []))
            except (ValueError, OSError, KeyError, TypeError):
                return False

    def configure_fingerprints(self, action):
        with self.lock:
            from profiles import validate_access
            data = validate_access(read_json(self.path))
            fingerprints = DeviceFingerprints(data)
            if action == 'status':
                return {'version': fingerprints.version,
                        'pilot': os.environ.get(PILOT_ENV) == '1' and fingerprints.armed()}
            if self.maintenance:
                raise ValueError('Attendez la fin de la maintenance.')
            if action == 'pilot':
                if os.environ.get(PILOT_ENV) != '1' or fingerprints.version != 1:
                    raise ValueError('Le pilote des empreintes doit être autorisé au démarrage.')
                data[DEVICE_FINGERPRINTS] = {'version': 1, 'pilot_until': int(time.time()) + PILOT_SECONDS}
            elif action in ('rotate', 'legacy', 'recover'):
                if data['enabled']:
                    raise ValueError('Désactivez les accès distants avant de changer les empreintes.')
                if action in ('rotate', 'recover') and fingerprints.version != 2:
                    raise ValueError('Le registre protégé doit être actif.')
                if action == 'recover':
                    try:
                        fingerprints.key()
                    except (OSError, ValueError):
                        pass
                    else:
                        raise ValueError('La clé du registre est lisible. Utilisez le retour normal.')
                data = fingerprints.portable(verify=action != 'recover')
                if action == 'rotate':
                    data = DeviceFingerprints.protect_registry(data)
            else:
                raise ValueError('Action inconnue pour le registre des empreintes.')
            write_json(self.path, data)
            configured = DeviceFingerprints(data)
            return {'version': configured.version, 'pilot': configured.armed()}

    def set_peer(self, identity, public_key, address):
        with self.lock:
            data=read_json(self.path)
            client=next(c for c in data['clients'] if c['id']==identity)
            client.update(wireguard_public_key=public_key,address=address)
            write_json(self.path,data)

    def rename(self, identity, name):
        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(ord(c)<32 or ord(c)==127 for c in name):
            raise ValueError('Nom du client attendu, entre 1 et 80 caractères, sans caractères de contrôle.')
        with self.lock:
            data=read_json(self.path)
            client=next((c for c in data['clients'] if c['id']==identity),None)
            if client is None:raise ValueError('Client inconnu.')
            client['name']=name.strip()
            write_json(self.path,data)
            self.audit('client_renamed',identity)
        return {'message':'Client renommé. Le prochain téléchargement de son EXE utilisera ce nom.'}

    def delete(self, identity):
        # Revoke without nesting the store lock around the tunnel callback.
        self.revoke(identity)
        with self.lock:
            # Revoke first: a write failure must never leave the old EXE authorized.
            data=read_json(self.path)
            record=next(c for c in data['clients'] if c['id']==identity)
            data.setdefault('deleted_clients',[]).append(record)
            data['clients']=[c for c in data['clients'] if c['id']!=identity]
            write_json(self.path,data)
            self.seen.pop(identity,None)
            write_json(self.home/'connexions.json',self.seen)
            self.audit('client_deleted',identity)
        return {'message':'Client supprimé et accès désactivé. Ses conversations et fichiers sont conservés sur le serveur.'}

    def executable(self, name, model, profile_factory=None, resume=None):
        data = self.metadata()
        if not data['url']:
            raise ValueError('Configurer WireGuard avant de générer un client.')
        if profile_factory is None:
            raise ValueError('Le client nécessite son profil WireGuard personnel.')
        from releases import release_binary, status
        release=status(self.home)
        if not release['verified']:raise ValueError('La version cliente doit être signée et vérifiée avant distribution.')
        source = release_binary(release['release'])
        access = self.issue(name,resume=resume)
        directory = self.home / 'clients'
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / (access['id'] + '.exe')
        fd,name=tempfile.mkstemp(prefix='client-',suffix='.exe',dir=directory);os.close(fd)
        temporary=Path(name)
        try:
            from signing import public
            from profiles import match
            values={**profile_factory(access), 'version':release['release']['version'], 'protocol':3, 'update_public_key':public(self.home),'client_name':access['name']}
            registry=read_json(self.path)
            record=next(c for c in registry['clients'] if c['id']==access['id'])
            match(record,values,fingerprints=DeviceFingerprints(registry))
            profile=json.dumps(values,ensure_ascii=False).encode()
            shutil.copyfile(source, temporary)
            with temporary.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=release['release']['sha256']:raise ValueError('Binaire client modifié pendant la préparation.')
            with temporary.open('ab') as stream:
                stream.write(profile)
                stream.write(struct.pack('<I', len(profile)) + b'QWENPROFILE1')
                stream.flush();os.fsync(stream.fileno())
            os.replace(temporary,target)
        except Exception:
            self.revoke(access['id'])
            raise
        finally:temporary.unlink(missing_ok=True)
        return {'id': access['id'], 'name': access['name'], 'download': '/api/remote/client/' + access['id']}

    def revoke(self, identity):
        committed = False
        try:
            with self.lock:
                data = read_json(self.path)
                if not any(client['id'] == identity for client in data['clients']):
                    raise ValueError('Client inconnu.')
                # Commit the monotonic ledger before any fallible metadata mutation.
                self.revocations.revoke(identity)
                committed = True
                self.scheduler.cancel(identity)
                self.accounts.invalidate(identity)
                self.notifications.revoke(identity)
                for client in data['clients']:
                    if client['id'] == identity:client['revoked'] = True
                write_json(self.path, data)
                self.audit('revoke', identity)
        finally:
            if committed:self._access_changed()
        return self.metadata()

    def policy(self, values):
        identity = values.get('id')
        suspended = values.get('suspended', False)
        days = values.get('days')
        if not isinstance(suspended, bool) or (days is not None and (type(days) is not int or not 0 <= days <= 3650)):
            raise ValueError('Politique invalide : durée 0–3650 jours.')
        with self.lock:
            data = read_json(self.path)
            client = next((c for c in data['clients'] if c['id'] == identity), None)
            if client is None: raise ValueError('Client inconnu.')
            client.update(suspended=suspended);client.pop('max_tokens',None)
            if days is not None: client['expires_epoch'] = time.time()+days*86400 if days else None
            write_json(self.path, data)
            self.scheduler.cancel(identity)
            if suspended or (days is not None and days):self.accounts.invalidate(identity)
            self.audit('policy', identity)
        self._access_changed()
        return self.metadata()

    def audit(self, event, identity='', *, reference=None):
        with self.lock:
            path = self.home / 'audit.json'
            rows = read_json(path, [])
            row = {'epoch': time.time(), 'event': event, 'client': identity}
            if reference is not None:
                row['reference'] = reference
            rows.append(row)
            write_json(path, rows[-1000:])
            if self.storage:self.storage.changed()

    def inference_failure(self,status,detail,request):
        # Administrative diagnostics only: never record prompts, audio or keys.
        # Previous versions discarded the upstream reason and kept only '(503)'.
        with self.lock:
            path=self.home/'inference-errors.json'
            rows=read_json(path,[])
            rows.append({'epoch':time.time(),'status':status,'detail':str(detail)[:1500],'request':request})
            write_json(path,rows[-50:])

    def denial(self,token):
        if self.maintenance:return 'maintenance','Serveur en maintenance : réessayer après la restauration.'
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self.lock:data=read_json(self.path)
        if not data['enabled']:return 'remote_disabled','Accès distant désactivé sur le serveur.'
        try:
            fingerprints=DeviceFingerprints(data)
            record=next((c for c in data['clients'] if fingerprints.matches(c,digest)),None)
        except (ValueError,OSError):return 'access_denied','Registre de sécurité indisponible : accès refusé.'
        if record:
            try:revoked = self.revocations.contains(record['id'])
            except (ValueError, OSError):return 'access_denied','Registre de sécurité indisponible : accès refusé.'
            if record['revoked'] or revoked:return 'access_revoked','Accès client révoqué sur le serveur.'
            if record.get('suspended'):return 'access_suspended','Compte client suspendu sur le serveur.'
            if record.get('expires_epoch') and record['expires_epoch']<=time.time():return 'access_expired','Accès client expiré.'
            if record.get('hermes_pending'):return 'agent_provisioning','Création de l’assistant en cours ; reprendre la fiche dans la console serveur.'
        return 'access_denied','Accès client invalide.'

    def authenticate(self, token):
        if not isinstance(token, str) or not 20 <= len(token) <= 256:
            return None
        with self.lock:
            service_token = self.agent_inference_token
            if not self.maintenance and service_token and hmac.compare_digest(token, service_token):
                return AGENT_INFERENCE_IDENTITY
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.lock:
            data = read_json(self.path)
            if self.maintenance or not data['enabled']: return None
            try:
                revoked = self.revocations.snapshot()['revocations']
                fingerprints = DeviceFingerprints(data)
                if fingerprints.version == 2: fingerprints.key()
            except (ValueError, OSError):return None
            for client in data['clients']:
                if client['id'] not in revoked and not client['revoked'] and not client.get('suspended', False) and not client.get('hermes_pending') and (not client.get('expires_epoch') or client['expires_epoch'] > time.time()) and fingerprints.matches(client, digest):
                    if os.environ.get(PILOT_ENV) == '1' and fingerprints.armed():
                        try:
                            from profiles import validate_access
                            write_json(self.path, DeviceFingerprints.protect_registry(validate_access(data)))
                        except (OSError, ValueError):
                            # The previous generation stays authorized during the pilot window.
                            pass
                    now = time.time()
                    self.seen[client['id']] = now
                    self.usage.touch(client['id'],now)
                    if now-self.seen_saved_at >= 30:
                        write_json(self.home/'connexions.json', self.seen)
                        self.seen_saved_at = now
                    if self.storage:self.storage.changed()
                    return client['id']
        return None

from kiara_shared.attachments import capabilities, validate_parts, normalize_reasoning

def normalize_external_chat(value):
    """Prepare OpenAI-compatible client history before strict validation."""
    messages = value.get('messages')
    if not isinstance(messages, list) or not 1 <= len(messages) <= 1000:
        return  # chat_request reports the schema error.
    for message in messages:
        if not isinstance(message, dict):
            return
        if message.get('role') == 'assistant' and 'reasoning' in message:
            # Hermes sends both aliases to loopback providers on replay.
            alias = message.pop('reasoning')
            if alias is not None:
                if not isinstance(alias, str) or message.get('reasoning_content') not in (None, '', alias):
                    raise ValueError('Champs de réflexion incompatibles dans la réponse précédente.')
                message['reasoning_content'] = alias

    # A tool result may legitimately be empty. Never fall back to an older
    # question when a new user turn contains only whitespace.
    last = next((m for m in reversed(messages) if m.get('role') != 'system'), {})
    if last.get('role') == 'tool':
        return
    content = last.get('content')
    if isinstance(content, list):
        nonempty = any(isinstance(p, dict) and (p.get('type') == 'image_url' or
                       (p.get('type') == 'text' and isinstance(p.get('text'), str) and p['text'].strip()))
                       for p in content)
    else:
        nonempty = isinstance(content, str) and content.strip()
    if last.get('role') != 'user' or not nonempty:
        raise ValueError('Message vide. Saisissez une demande ou joignez une image.')


def chat_request(value, model):
    if not isinstance(value, dict):
        raise ValueError('Requête de chat invalide.')
    allowed = {'model', 'messages', 'stream', 'max_tokens', 'max_completion_tokens', 'temperature',
               'top_p', 'top_k', 'min_p', 'seed', 'presence_penalty', 'frequency_penalty',
               'repetition_penalty', 'chat_template_kwargs', 'tools', 'tool_choice', 'response_format',
               'parallel_tool_calls', 'stream_options', 'reasoning_effort', 'store'}
    if set(value) - allowed:
        raise ValueError('Paramètre non admis par cette passerelle API.')
    messages = value.get('messages')
    if not isinstance(messages, list) or not 1 <= len(messages) <= 1000:
        raise ValueError('Historique de conversation invalide.')
    for message in messages:
        if not isinstance(message, dict) or set(message) - {'role', 'content', 'reasoning_content', 'tool_calls', 'tool_call_id', 'name'} or message.get('role') not in ('system', 'user', 'assistant', 'tool'):
            raise ValueError('Message de conversation invalide.')
        if isinstance(message.get('content'),list):validate_parts(message['content'],message['role'])
        elif not isinstance(message.get('content'), str) and not (message.get('content') is None and isinstance(message.get('tool_calls'), list)):
            raise ValueError('Message texte, image ou appel d’outil attendu.')
        if 'reasoning_content' in message and not isinstance(message['reasoning_content'], str):
            raise ValueError('Texte de réflexion invalide.')
    value = dict(value)
    if 'store' in value and type(value.pop('store')) is not bool:
        raise ValueError('Option de stockage API invalide.')
    value['model'] = model
    value['strata_mcp'] = False  # Client-side tools are permitted; no host tools execute through this gateway.
    # Strata explicitly supports -1: generate until EOS or the remaining context.
    # Ignore old clients' output caps, including their default 4096-token ceiling.
    value['max_tokens'] = -1
    value.pop('max_completion_tokens', None)
    if not isinstance(value.get('stream', False), bool):
        raise ValueError('Mode de réponse invalide.')
    template = value.get('chat_template_kwargs', {})
    if not isinstance(template, dict) or set(template) - {'enable_thinking','reasoning_effort'} or ('enable_thinking' in template and not isinstance(template['enable_thinking'], bool)):
        raise ValueError('Réglage de réflexion invalide.')
    if 'reasoning_effort' in value:value['reasoning_effort']=normalize_reasoning(value['reasoning_effort'])
    if 'reasoning_effort' in template:template['reasoning_effort']=normalize_reasoning(template['reasoning_effort'])
    return value

PERSONAL_NAME = re.compile(r'\[\[kiara-personal-name:([^\]\r\n]{1,255})\]\]')
PERSONAL_REQUEST = re.compile(
    r'(?i)^\s*(?:(?:peux|pourrais)[ -]tu\s+)?'
    r'(?:lis|lire|ouvre|ouvrir|analyse|analyser|consulte|consulter|résume|résumer)'
    r'\s+(?:le\s+fichier\s+|la\s+pièce\s+jointe\s+)?'
    r'(?:[`"«“]([^`"»”\r\n]{1,180})[`"»”]|([^`"«“\r\n]{1,180}?))'
    r'\s+(?:dans|depuis|de)\s+mes\s+fichiers\b')


def _personal_request_text(text):
    return isinstance(text, str) and ('[[kiara-personal' in text or PERSONAL_REQUEST.match(text) is not None)


def _last_user_index(messages):
    if not isinstance(messages, list) or not messages:
        return None
    index = len(messages) - 1
    if not isinstance(messages[index], dict) or messages[index].get('role') != 'user':
        return None
    return index


def personal_attachment_requested(messages):
    index = _last_user_index(messages)
    if index is None:
        return False
    content = messages[index].get('content')
    if isinstance(content, list):
        return any(isinstance(part, dict) and part.get('type') == 'text'
                   and _personal_request_text(part.get('text')) for part in content)
    return _personal_request_text(content)


def _expand_personal_text(store, owner, text, turn=None):
    """Expand one last-user-message string, for this request only."""
    from personal_file_chat import PersonalFilesError, expand_text, resolve_named
    if not _personal_request_text(text):
        return text

    def named(match):
        try:
            name = next(group for group in match.groups() if group is not None).strip()
            metadata = resolve_named(store, owner, name)
        except PersonalFilesError as error:
            return '\n\n[' + str(error) + ']\n'
        return '[[kiara-personal:' + metadata['reference'] + ']]'

    request = PERSONAL_REQUEST.match(text)
    if request and '[[kiara-personal' not in text:
        text += '\n\n' + named(request)
    else:
        text = PERSONAL_NAME.sub(named, text)
    return expand_text(store, owner, text, turn=turn)


def _personal_reference_count(text):
    """Files one text part asks to read, counted before any read happens."""
    if not isinstance(text, str):
        return 0
    from personal_file_chat import MARKER
    count = len(MARKER.findall(text)) + len(PERSONAL_NAME.findall(text))
    if not count and PERSONAL_REQUEST.match(text) is not None:
        count = 1
    return count


def _too_many_personal(text):
    from personal_file_chat import MARKER, TOO_MANY
    if not _personal_request_text(text):
        return text
    replaced = PERSONAL_NAME.sub(TOO_MANY, text)
    replaced = MARKER.sub(TOO_MANY, replaced)
    if replaced == text and PERSONAL_REQUEST.match(text) is not None:
        replaced += '\n\n' + TOO_MANY
    return replaced


def personal_attachment_turn(*, internal_agent, external_api, text_transform,
                             voice_conversation, project, document, path):
    """True only for a private local conversation turn, never for agents."""
    return (not internal_agent and not external_api
            and not text_transform and not voice_conversation
            and project is None and document is None
            and path == '/v1/chat/completions')


def expand_personal_attachments(store, owner, messages, *, capacity=None):
    """Expand personal file markers in the last user message only.

    Returns ``(messages, expanded)``. The original list and every earlier
    message (including assistant and tool turns) are left untouched: a document
    can never cause a read through the history. The four-file ceiling and the
    reading budget apply to the whole turn, even when its text is split into
    several parts. The returned content is only sent to the local Qwen request
    and is never written to a conversation.
    """
    index = _last_user_index(messages)
    if index is None:
        return messages, False
    message = messages[index]
    content = message.get('content')
    if isinstance(content, str):
        values = [content]
    elif isinstance(content, list):
        values = [part.get('text') for part in content
                  if isinstance(part, dict) and part.get('type') == 'text'
                  and isinstance(part.get('text'), str)]
    else:
        return messages, False
    total = sum(_personal_reference_count(value) for value in values)
    if not total:
        return messages, False
    from personal_file_chat import MAX_FILES, TurnBudget
    if total > MAX_FILES:
        expanded_values = [_too_many_personal(value) for value in values]
    else:
        turn = TurnBudget(capacity, total)
        expanded_values = [_expand_personal_text(store, owner, value, turn)
                           for value in values]
    if isinstance(content, str):
        expanded = expanded_values[0]
        if expanded == content:
            return messages, False
        result = list(messages)
        result[index] = {**message, 'content': expanded}
        return result, True
    changed = False
    iterator = iter(expanded_values)
    parts = []
    for part in content:
        if (isinstance(part, dict) and part.get('type') == 'text'
                and isinstance(part.get('text'), str)):
            value = next(iterator)
            if value != part['text']:
                part = {**part, 'text': value}
                changed = True
        parts.append(part)
    if not changed:
        return messages, False
    result = list(messages)
    result[index] = {**message, 'content': parts}
    return result, True



class GatewayRoutes(GatewayAdmission):
    """Native HTTP routes, also used by authenticated portal conversations."""

    def do_HEAD(self):
        if self.agent_web_request():
            return super().dispatch()
        self.send_error(501)

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, *args):
        pass

    def respond(self, code, data):
        content = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(content)

    def business_write(self):
        store = self.server.access_store
        if self.agent_web_request():
            return super().dispatch()
        if urlsplit(self.path).path.startswith('/v1/business/'):
            from agent_gateway import handle
            return handle(self, store)
        return self.respond(404, {'error': {'message': 'Route non disponible.'}})

    do_PATCH = do_DELETE = business_write

    def do_PUT(self):
        store = self.server.access_store
        if self.agent_web_request():
            return super().dispatch()
        from personal_file_http import CONTENT as PERSONAL_CONTENT, handle as personal_files
        if urlsplit(self.path).path == PERSONAL_CONTENT:
            return personal_files(self, store, self.path)
        return self.business_write()

    def do_GET(self):
        store = self.server.access_store
        backend = self.server.backend
        scheduler = store.scheduler
        if self.agent_web_request():
            return super().dispatch()
        from personal_file_http import matches as personal_matches, handle as personal_files
        if personal_matches(urlsplit(self.path).path):
            return personal_files(self, store, self.path)
        if urlsplit(self.path).path.startswith('/v1/business/') and self.path not in (DESKTOP_RELEASE, DESKTOP_DOWNLOAD):
            from agent_gateway import handle
            return handle(self, store)
        if urlsplit(self.path).path == '/v1/client/codex/models':
            if not self.authorized():return
            from urllib.parse import parse_qs
            if set(parse_qs(urlsplit(self.path).query))-{'client_version'}:
                return self.respond(400,{'error':{'message':'Paramètre de catalogue inconnu.'}})
            try:
                from codex_assets import catalogue as codex_catalogue
                value=codex_catalogue(context_capacity(health('127.0.0.1', backend()[0])))
                if not self.access_valid():return self.respond(403,{'error':{'message':'Accès désactivé.'}})
                return self.respond(200,value)
            except (OSError,ValueError):return self.respond(503,{'error':{'message':'Catalogue Qwen indisponible.'}})
        if self.path == '/v1/client/codex':
            if not self.authorized():return
            from codex_assets import payload as codex_payload
            try:
                value=codex_payload(store.home, context_capacity(health('127.0.0.1', backend()[0])))
                if not self.access_valid():return self.respond(403,{'error':{'message':'Accès désactivé.'}})
                return self.respond(200,value)
            except (OSError,ValueError):return self.respond(503,{'error':{'message':'Les fichiers Codex sont indisponibles. Réessayez plus tard.'}})
        if self.path == '/v1/agent/state':
            if not self.authorized():return
            if store.hermes:
                return self.respond(200, store.hermes.status(self.identity))
            return self.respond(200, {'enabled':True,'available':True,'engine':'kiara','runs':[]})
        if self.path in ('/v1/client/android/release', '/v1/client/android/download'):
            if not self.authorized(): return
            from android_releases import status as android_status
            try:
                release, source = android_status()
            except ValueError as error:
                return self.respond(503, {'error': {'message': str(error)}})
            if self.path.endswith('/release'):
                return self.respond(200, release)
            with source.open('rb') as stream:
                self.send_response(200)
                self.send_header('Content-Type', 'application/vnd.android.package-archive')
                self.send_header('Content-Length', str(os.fstat(stream.fileno()).st_size))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Connection', 'close')
                self.end_headers()
                while chunk := stream.read(65536):
                    if not self.access_valid(): return
                    self.wfile.write(chunk)
            return
        if self.path == '/v1/voice/status':
            if not self.authorized():return
            return self.respond(200,store.voice.status())
        if self.path == '/v1/voice/max/status':
            if not self.authorized():return
            return self.respond(200,store.voice_max.status())
        if self.path in ('/v1/voice/max/package','/v1/voice/max/package/download'):
            if not self.authorized():return
            from voice_max_package import package
            try:
                catalogue, source = package(store.home)
            except ValueError as error:
                return self.respond(503, {'error': {'message': str(error)}})
            if self.path.endswith('/package'):
                return self.respond(200, catalogue)
            with source.open('rb') as stream:
                self.send_response(200)
                self.send_header('Content-Type', 'application/zip')
                self.send_header('Content-Length', str(os.fstat(stream.fileno()).st_size))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Connection', 'close')
                self.end_headers()
                while block := stream.read(256*1024):
                    if not self.access_valid():return
                    self.wfile.write(block)
            return
        if self.path == '/v1/notifications':
            if not self.authorized(): return
            try:
                with store.lock:
                    if not self.access_valid(): raise Denied('Accès désactivé.')
                    result = store.notifications.snapshot(self.identity)
                return self.respond(200, result)
            except Denied as error: return self.respond(403, {'error': {'message': str(error)}})
            except (ValueError, OSError, TypeError) as error: return self.respond(400, {'error': {'message': str(error)}})
        if self.path=='/v1/history':
            if not self.authorized():return
            return self.respond(200,store.workspace.history_read(self.identity))
        if self.path=='/v1/workspace':
            if not self.authorized():return
            return self.respond(200,store.workspace.snapshot(self.identity))
        from gateway_desktop_downloads import ROUTES as DESKTOP_ROUTES, handle as desktop_download
        if self.path in DESKTOP_ROUTES:
            return desktop_download(self, store)
        if self.path in ('/v1/client/release','/v1/client/download'):
            if not self.authorized():return
            from releases import release_binary, status
            release=status(store.home)
            if not release['verified']:return self.respond(503, {'error':{'message':'Version serveur absente ou invalide.'}})
            if self.path.endswith('/release'):
                record=next((c for c in store.metadata()['clients'] if c['id']==self.identity),{})
                return self.respond(200,{**release['release'],'client_name':record.get('name','Client')})
            source=release_binary(release['release'])
            self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(source.stat().st_size));self.send_header('Cache-Control','no-store');self.end_headers()
            with source.open('rb') as stream:shutil.copyfileobj(stream,self.wfile)
            return
        if self.path == '/v1/status':
            if not self.authorized(): return
            from kiara_shared.version import COMMAND_NONCE_VERSION
            return self.respond(200, {'version': VERSION, 'protocol': 3, 'agent_protocol':4,
                'command_nonce_version':COMMAND_NONCE_VERSION,'server_time_ms':int(time.time()*1000),
                'queue': scheduler.snapshot(self.identity),
                'written_resume': True, 'conversation_images': store.images is not None})
        if urlsplit(self.path).path != '/v1/models' or urlsplit(self.path).query:
            return self.respond(404, {'error': {'message': 'Route non disponible.'}})
        if not self.authorized():
            return
        if not self.internal_agent and store.hermes and hasattr(store.hermes, 'model_catalog'):
            try:
                catalog = store.hermes.model_catalog(self.identity)
                if not self.access_valid():
                    raise Denied('Accès désactivé.')
                from public_embeddings import catalogue
                engine=getattr(getattr(store.workspace,'knowledge',None),'engine',None)
                return self.respond(200, {**catalog,'data':catalog['data']+catalogue(engine)})
            except Denied as error:
                return self.respond(403, {'error': {'message': str(error)}})
            except (OSError, ValueError, RuntimeError):
                return self.respond(503, {'error': {'message': 'Liste des modèles Hermes indisponible.'}})
        upstream_port, model, _ = backend()
        live = health('127.0.0.1', upstream_port)
        from public_embeddings import catalogue
        extra=[] if self.internal_agent else catalogue(getattr(getattr(store.workspace,'knowledge',None),'engine',None))
        if not self.internal_agent and not store.hermes:
            from openrouter_gateway import OpenRouterModels
            try:
                extra = OpenRouterModels(store).catalog(self.identity) + extra
                if not self.access_valid():
                    raise Denied('Accès désactivé.')
            except (Denied, ValueError, OSError):
                return self.respond(503, {'error': {'message': 'Catalogue des modèles indisponible.'}})
        if not live.get('loaded'):
            if extra:return self.respond(200,{'object':'list','data':extra})
            return self.respond(503, {'error': {'code':'model_unloaded', 'message': 'Serveur connecté, mais le modèle n’est pas chargé. Le lancer dans la console serveur.'}})
        live_model=live.get('model')
        if isinstance(live_model,str) and live_model:model=live_model
        model_caps=capabilities(live)
        model_caps['loaded_model'] = model
        context=context_capacity(live)
        if context is not None:model_caps['context_length']=context
        local_entry = {'id': 'fred-qwen', 'name': model, 'object': 'model', 'owned_by': 'local',
                       'capabilities': model_caps}
        self.respond(200, {'object': 'list', 'default_model': 'fred-qwen', 'data': [local_entry]+extra})

    def do_POST(self):
        store = self.server.access_store
        backend = self.server.backend
        scheduler = store.scheduler
        if self.agent_web_request():
            return super().dispatch()
        from personal_file_http import COMMAND as PERSONAL_COMMAND, handle as personal_files
        if urlsplit(self.path).path == PERSONAL_COMMAND:
            return personal_files(self, store, self.path)
        if urlsplit(self.path).path.startswith('/v1/business/'):
            from agent_gateway import handle
            return handle(self, store)
        if self.path == '/v1/responses':
            from gateway_responses import handle as responses
            return responses(self, store, backend)
        from gateway_commands import ROUTES as COMMAND_ROUTES, handle as command
        from gateway_voice import MAX_ROUTES, LOW_ROUTES, max_voice, low_voice
        from gateway_embeddings import handle as embeddings
        from conversation_images import ROUTE as IMAGE_ROUTE, handle as conversation_images
        if self.path == IMAGE_ROUTE:return conversation_images(self,store)
        from conversation_diagrams import ROUTE as DIAGRAM_ROUTE, lookup as diagram_lookup
        if self.path == DIAGRAM_ROUTE:return diagram_lookup(self,store)
        if self.path in COMMAND_ROUTES:return command(self,store)
        if self.path in MAX_ROUTES:return max_voice(self,store)
        if self.path in LOW_ROUTES:return low_voice(self,store)
        if self.path=='/v1/embeddings':return embeddings(self,store)
        if self.path == '/v1/project-progress/count-tokens':
            if not self.authorized():
                return
            if not self.internal_agent:
                self.close_connection = True
                return self.respond(403, {'error': {'message': 'Route réservée au service Projets.'}})
            try:
                raw = json_body(self, PROJECT_PROGRESS_MAX_BYTES)
                if set(raw) != {'messages'} or not isinstance(raw['messages'], list) or not raw['messages']:
                    raise ValueError()
                if any(not isinstance(m, dict) or set(m) != {'role', 'content'} or
                       m['role'] not in ('system', 'user') or not isinstance(m['content'], str) for m in raw['messages']):
                    raise ValueError()
                port, model, key = backend()
                from voice_context import token_count
                count = token_count(port, model, key, raw['messages'])
                return self.respond(200, {'tokens': count})
            except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException):
                return self.respond(400, {'error': {'message': 'Comptage du contexte indisponible.'}})
        if self.path == '/v1/cancel':
            from gateway_cancel import handle as cancel
            return cancel(self, store, scheduler)
        if self.path not in ('/v1/chat/completions', '/v1/context', '/v1/project-progress/completions'):
            self.close_connection = True
            return self.respond(404, {'error': {'message': 'Route non disponible.'}})
        return self.handle_chat()

    def handle_chat(self):
        store = self.server.access_store
        backend = self.server.backend
        scheduler = store.scheduler
        from hermes_models import ModelUnavailable
        if not self.authorized():
            return
        project_progress = self.path == '/v1/project-progress/completions'
        if project_progress and not self.internal_agent:
            self.close_connection = True
            return self.respond(403, {'error': {'message': 'Route réservée au service Projets.'}})
        if self.headers.get('Transfer-Encoding') or not self.headers.get('Content-Type', '').startswith('application/json'):
            self.close_connection = True
            return self.respond(415, {'error': {'message': 'Corps JSON attendu.'}})
        try:
            raw = json_body(self, PROJECT_PROGRESS_MAX_BYTES if project_progress else 10 * 1024 * 1024)
            deep_progress = (project_progress and raw.get('reasoning_effort') == 'high'
                             and raw.get('chat_template_kwargs') == {'enable_thinking': True, 'reasoning_effort': 'high'})
            if project_progress:
                fields = {'model', 'messages', 'max_tokens', 'temperature', 'reasoning_effort', 'chat_template_kwargs', 'stream'}
                if set(raw) - fields:
                    raise ValueError('Le suivi projet utilise le moteur local sans outil.')
                if deep_progress:
                    # Ignore even older workers' output caps, like a normal Kiara turn.
                    raw.pop('max_tokens', None)
                elif ('max_tokens' not in raw and (raw.get('reasoning_effort') != 'none'
                      or raw.get('chat_template_kwargs') != {'enable_thinking': False})):
                    raise ValueError('Mode de lecture des extraits invalide.')
                elif 'max_tokens' in raw and (type(raw['max_tokens']) is not int or raw['max_tokens'] <= 0):
                    raise ValueError('Limite de sortie invalide.')
                if raw.get('stream') is True:
                    raw['stream_options'] = {'include_usage': True}
            if self.internal_agent and any(field in raw for field in (
                    'project_id', 'document_id', 'assistant_id', 'conversation_id', 'turn_id',
                    'text_transform', 'voice_conversation', 'voice_realtime')):
                raise ValueError('Paramètre de conversation Kiara interdit au service Projets.')
            upstream_port, model, key = backend()
            conversation=raw.pop('conversation_id',None)
            turn=raw.pop('turn_id',None)
            resume_of=raw.pop('resume_of',None)
            requested_model = raw.get('model')
            external_api = (bool(store.hermes) or self.internal_agent or str(requested_model).startswith('fred-model-')) and (
                self.path == '/v1/chat/completions' or project_progress) and conversation is None and turn is None
            raw.pop('history_revision',None)
            if isinstance(raw.get('messages'),list):
                for message in raw['messages']:
                    if isinstance(message,dict):message.pop('turn_id',None)
            project=raw.pop('project_id',None);raw.pop('assistant_id',None);document=raw.pop('document_id',None)
            text_transform='text_transform' in raw
            voice_conversation='voice_conversation' in raw
            voice_realtime=raw.pop('voice_realtime',False)
            if type(voice_realtime) is not bool or voice_realtime and (not voice_conversation or raw.get('stream') is not True):
                raise ValueError('Mode de réponse vocale invalide.')
            external_api = external_api and not text_transform and not voice_conversation
            if external_api and not self.internal_agent:
                normalize_external_chat(raw)
            if voice_conversation and (raw.pop('voice_conversation') is not True or text_transform or self.path!='/v1/chat/completions'):
                raise ValueError('Mode de conversation vocale invalide.')
            if voice_conversation and (turn!=self.headers.get('X-Qwen-Request') or not isinstance(conversation,str) or not 1<=len(conversation)<=128):
                raise ValueError('Identité de conversation vocale invalide.')
            if text_transform and self.path!='/v1/chat/completions':raise ValueError('Transformation réservée à la route de génération.')
            personal_attachment = personal_attachment_turn(
                internal_agent=self.internal_agent, external_api=external_api,
                text_transform=text_transform, voice_conversation=voice_conversation,
                project=project, document=document, path=self.path,
            ) and personal_attachment_requested(raw.get('messages'))
            if resume_of is not None and (self.internal_agent or external_api
                    or text_transform or voice_conversation or personal_attachment or not conversation or not turn
                    or self.path != '/v1/chat/completions'):
                raise ValueError('La reprise est réservée aux réponses écrites de la conversation.')
            if (self.path == '/v1/chat/completions' and isinstance(conversation, str) and isinstance(turn, str)
                    and conversation and turn
                    and not self.internal_agent and not external_api and not project and not document
                    and not text_transform and not voice_conversation and not personal_attachment
                    and resume_of is None and not any(field in raw for field in (
                        'tools', 'tool_choice', 'parallel_tool_calls', 'response_format'))
                    and not any(isinstance(message, dict) and (
                        'tool_calls' in message or message.get('role') == 'tool')
                        for message in raw.get('messages') or ())):
                from conversation_images import chat_image_reply, image_request
                prompt = image_request(raw.get('messages'))
                if prompt:
                    chat_request(raw, model)
                    return chat_image_reply(self, store, conversation, turn, prompt)
            selection = None
            connector = None
            if not store.hermes and str(requested_model).startswith('fred-model-'):
                if (personal_attachment or self.internal_agent or text_transform or voice_conversation
                        or project or document or personal_attachment_requested(raw.get('messages'))):
                    raise Denied('Ce parcours nécessite le modèle local.')
                from openrouter_gateway import OpenRouterModels
                connector = OpenRouterModels(store)
                selection = connector.select(self.identity, requested_model)
            if not personal_attachment and not self.internal_agent and not text_transform and not voice_conversation and store.hermes and hasattr(store.hermes, 'select_model'):
                selection = store.hermes.select_model(self.identity, raw.get('model'))
            data = chat_request(transform_request(raw) if text_transform else raw, selection['id'] if selection else model);sources=[]
            written = (not store.hermes and not self.internal_agent and not personal_attachment and not text_transform
                       and not voice_conversation and self.path == '/v1/chat/completions' and bool(conversation)
                       and bool(turn) and data.get('stream') is True)
            # Named Kiara turns share the portal protocol with older native clients.
            # Plain API integrations and calls with their own tools keep their tool loop.
            portal_tools = (written
                            and resume_of is None and not any(k in raw for k in ('tools','tool_choice','response_format','parallel_tool_calls'))
                            and raw['messages'][-1].get('role') == 'user'
                            and isinstance(raw['messages'][-1].get('content'), str))
            user_request = raw['messages'][-1].get('content') if portal_tools else None
            if resume_of is not None and not store.hermes:
                if not written or selection is not None or any(field in raw for field in ('tools','tool_choice','parallel_tool_calls','response_format')) or any(
                        message.get('role') == 'tool' or 'tool_calls' in message for message in raw.get('messages', [])):
                    raise ValueError('La reprise accepte uniquement une réponse écrite.')
            if written and self.headers.get('X-Qwen-Request') != turn:
                raise ValueError('Identité de réponse invalide.')
            if resume_of is not None and store.hermes:
                data['resume_of'] = resume_of
            if external_api:
                # Standard OpenAI clients own their conversation and tool loop.
                # Preserve their output budget instead of the Kiara chat's unlimited default.
                cap=raw.get('max_completion_tokens',raw.get('max_tokens'))
                if cap is not None and (type(cap) is not int or cap<=0):raise ValueError('Limite de sortie API invalide.')
                if cap is not None:data['max_tokens']=cap
            if voice_conversation:
                if any(field in raw for field in ('tools','tool_choice','parallel_tool_calls','response_format')):
                    raise ValueError('Les outils ne sont pas disponibles en conversation vocale directe.')
                from voice_context import OUTPUT_TOKENS
                data['max_tokens']=OUTPUT_TOKENS
                data['reasoning_effort']='none'
                data['strata_checkpoint']=True
                data['chat_template_kwargs']={'enable_thinking':False}
                data['messages']=[{k:v for k,v in message.items() if k!='reasoning_content'} for message in data['messages']]
                data['messages'].insert(0,{'role':'system','content':'Tu es Kiara, une assistante en conversation orale. Réponds en français naturel. Respecte le contenu, le format et la longueur demandés par la personne. Si une transcription est ambiguë, demande une précision sans inventer ce qui a été dit.'})
            web_query = None
            routing_messages = data['messages'] if voice_conversation else None
            if voice_conversation:data['messages'][0]['content'] += ' ' + VOICE_WEB_CAPABILITIES
            if not text_transform and not voice_conversation:
                from hermes_reasoning import request_reasoning
                request_reasoning(data,selection.get('capabilities',{}) if selection else capabilities({}))
            direct_request=store.text_transforms.request_id(self.headers.get('X-Qwen-Request') or secrets.token_hex(16)) if text_transform or voice_conversation else None
            if direct_request and store.text_transforms.cancelled(self.identity,direct_request):raise ValueError('Demande annulée.')
            # Personal attachments are read for the last user message only,
            # in a private local generation. No Hermes agent, no tool, no
            # workspace/project context and no external provider take part.
            personal_live = None
            if personal_attachment:
                for field in ('tools', 'tool_choice', 'parallel_tool_calls'):
                    data.pop(field, None)
                # The read budget follows the loaded model's context, cached for
                # this turn instead of being probed twice.
                personal_live = health('127.0.0.1', upstream_port)
                data['messages'], _ = expand_personal_attachments(
                    store, self.identity, data['messages'],
                    capacity=context_capacity(personal_live))
            if not connector and not personal_attachment and not external_api and not text_transform and (voice_conversation or not (store.hermes and self.path=='/v1/chat/completions')) and (project or document or getattr(store.workspace,'knowledge',None)):
                data['messages'],sources=store.workspace.context(self.identity,data['messages'],project,document,**({'voice_conversation':conversation} if voice_conversation else {}))
            if (personal_attachment or not store.hermes) and not external_api and not self.internal_agent and not text_transform and not voice_conversation:
                if not any(m['role']=='system' and IDENTITY_INSTRUCTIONS in m['content'] for m in data['messages']):
                    data['messages'].insert(0,{'role':'system','content':IDENTITY_INSTRUCTIONS})
        except Denied as error:
            return self.respond(403, {'error': {'code': 'model_access_denied', 'message': str(error)}})
        except ModelUnavailable as error:
            return self.respond(503, {'error': {'code': 'model_unavailable', 'message': str(error)}})
        except (OSError, ValueError, TypeError, KeyError) as error:
            return self.respond(400, {'error': {'message': str(error)}})
        local = selection is None or selection.get('local', True)
        live=personal_live if personal_live is not None else (health('127.0.0.1', upstream_port) if local else {})
        if local and not live.get('loaded'):
            return self.respond(503, {'error': {'code':'model_unavailable' if selection else 'model_unloaded', 'message': 'Serveur connecté, mais le modèle n’est pas chargé. Le lancer dans la console serveur.'}})
        selected_caps = selection.get('capabilities', {}) if selection else {}
        vision = live.get('images') is True if local else selected_caps.get('vision') is True or selected_caps.get('images') is True
        if any(isinstance(m.get('content'),list) and any(p.get('type')=='image_url' for p in m['content']) for m in data['messages']) and not vision:
            return self.respond(400,{'error':{'code':'image_not_supported','message':'Le modèle chargé ne dispose pas de la vision. Choisissez un modèle avec prise en charge des images.'}})
        live_model=live.get('model')
        if not store.hermes and not connector and conversation and requested_model and requested_model not in ('fred-qwen', model, live_model):
            return self.respond(503, {'error': {'code': 'model_unavailable', 'message': 'Ce modèle est indisponible.'}})
        if external_api and local:data['model']=live_model or model
        if (selection is None or external_api and local) and isinstance(live_model,str) and live_model:data['model']=live_model
        oral_context=None
        if voice_conversation:
            if voice_realtime:data=configure_oral_response(data,commands=True)
            from voice_context import bounded_messages,token_count,context_budget
            try:
                voice_capacity,data['max_tokens']=context_budget(live)
                data['messages'],tokens,removed=bounded_messages(data['messages'],lambda values:token_count(upstream_port,data['model'],key,values),limit=voice_capacity-data['max_tokens'])
                if voice_realtime:data['strata_prefix']={'messages':1}
                from voice_context import image_budget,IMAGE_TOKENS
                oral_context={'capacity':voice_capacity,'input_tokens':tokens,'output_tokens':data['max_tokens'],'omitted_messages':removed,
                              'estimated':bool(image_budget(data['messages'])),'image_tokens_reserved':image_budget(data['messages'])}
            except (OSError,ValueError,http.client.HTTPException) as error:
                return self.respond(400,{'error':{'code':'voice_context_limit','message':str(error)}})
        if self.path == '/v1/context' and not local:
            return estimated_context(self, data, selection)
        if store.hermes and not personal_attachment and not external_api and not text_transform and not voice_conversation and self.path=='/v1/chat/completions':
            return hermes_reply(self, store, data, turn, conversation, project, document)
        if self.path == '/v1/context':
            return local_context(self, store, data, live_model, upstream_port, key)
        try:
            priority = self.headers.get('X-Kiara-Inference-Priority') if self.internal_agent else None
            item = scheduler.submit(self.identity, direct_request or self.headers.get('X-Qwen-Request') or None,
                                    background=project_progress or priority in ('background', 'project-analysis'),
                                    idle_only=project_progress or priority == "resumable-mail", inactivity_only=True)
            item['route'] = ('project_followup' if project_progress else 'cloud_direct' if not local else
                             'corrector' if text_transform else 'voice' if voice_conversation else
                             'personal_files' if personal_attachment else 'chat_local')
            if not local:
                item['provider_timeout'] = True
            if text_transform or voice_conversation:
                with scheduler.condition:item['voice_conversation' if voice_conversation else 'text_transform']=True
                if store.text_transforms.cancelled(self.identity,item['id']):scheduler.cancel(self.identity,item['id'])
        except InteractiveBusy:
            return self.respond(429, {'error': {'code': 'interactive_busy', 'message': 'Le moteur est déjà utilisé.'}})
        except ValueError as error:
            return self.respond(429, {'error': {'message': str(error)}})
        recording = False
        if written:
            try:
                store.written_turns.begin(self.identity, conversation, turn, resume_of, project, document)
                recording = True
            except (Conflict, ValueError) as error:
                scheduler.finish(item)
                return self.respond(409 if isinstance(error, Conflict) else 400, {'error': {'message': str(error)}})
        recovery = {'text': '', 'reasoning_content': ''}
        recoverable = recording and not project and not document and not sources
        def remember(event):
            nonlocal recoverable
            if not recoverable:
                return
            for choice in event.get('choices') or ():
                if choice.get('index', 0) != 0:
                    continue
                delta = choice.get('delta') or {}
                for field, chunk in (('text', delta.get('content')), ('reasoning_content', delta.get('reasoning_content') or delta.get('reasoning'))):
                    if isinstance(chunk, str):
                        if len(recovery[field]) + len(chunk) > 250000:
                            recoverable = False
                            return
                        recovery[field] += chunk

        connection = None
        response = None
        headers_sent = False
        active_registered = False
        try:
            # Context extraction and model health checks can outlive a
            # suspension/revocation. Commit the first private response only
            # while that access is still valid, serialized with revocation.
            with store.lock:
                if item['cancelled'] or not self.access_valid():
                    raise Denied('Demande annulée ou accès désactivé.')
                store.active += 1
                active_registered = True
                if data.get('stream'):
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/event-stream')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    headers_sent = True
                    if oral_context:
                        self.wfile.write(('data: '+json.dumps({'voice_context':oral_context})+'\n\n').encode());self.wfile.flush()
                    if sources:
                        self.wfile.write(('data: '+json.dumps({'workspace_sources':sources},ensure_ascii=False)+'\n\n').encode());self.wfile.flush()
            reported_progress = None

            def heartbeat(position=None):
                nonlocal reported_progress
                if select.select([self.connection], [], [], 0)[0] and self.connection.recv(1, socket.MSG_PEEK) == b'':
                    raise OSError('Client déconnecté.')
                if headers_sent:
                    frame=': qwen-keepalive\n\n' if position is None else ': qwen-queue '+json.dumps({'position': position})+'\n\n'
                    if project_progress and item['started'] is not None:
                        progress = item['progress']
                        if progress > (reported_progress or item['started']):
                            frame = 'data: {"project_progress":true}\n\n'
                            reported_progress = progress
                    self.wfile.write(frame.encode())
                    self.wfile.flush()
            request_valid = lambda: (not item['cancelled'] and self.access_valid()
                and (not web_query or store.voice_web.permitted(self.identity)))
            scheduler.wait(item, request_valid, heartbeat)
            heartbeat(0)
            if voice_realtime:
                def emit_oral_text(text):
                    if not request_valid():raise Denied('Demande annulée ou accès désactivé.')
                    scheduler.progress(item)
                    frame={'choices':[{'index':0,'delta':{'content':text}}]}
                    self.wfile.write(('data: '+json.dumps(frame,ensure_ascii=False)+'\n\n').encode());self.wfile.flush()
                route=stream_oral_response(upstream_port,data['model'],key,data,request_valid,lambda:heartbeat(0),emit_oral_text,commands=True)
                if route['action']=='command':
                    from assistant_commands import execute, oral_result
                    from command_journal import derived_key as command_request_key
                    with store.lock:
                        result=execute(store.workspace,self.identity,route['command'],project=project,
                                       request_key=command_request_key(item['id']),valid=request_valid,origin='Conversation vocale',
                                       request_text='\n'.join(m['content'] if isinstance(m.get('content'),str) else '\n'.join(p.get('text','') for p in m.get('content',[]) if p.get('type')=='text') for m in routing_messages[-1:] if m['role']=='user'))
                    emit_oral_text(oral_result(result,route['command']['operation']))
                    self.wfile.write(('data: '+json.dumps({'assistant_result':result},ensure_ascii=False)+'\n\n').encode());self.wfile.flush()
                if route['action']!='search':
                    self.wfile.write(b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n');self.wfile.flush()
                    item['succeeded']=True;return
                # Only an actual search pays for a separate public-query
                # decision. The ordinary answer stays a single model call.
                # Workspace instructions/documents must never supply the
                # provider query through the first, context-rich generation.
                if not store.voice_web.permitted(self.identity):
                    raise Denied('La recherche Internet n’est pas autorisée pour votre accès.')
                public_route=plan_voice_web(upstream_port,data['model'],key,routing_messages,request_valid,lambda:heartbeat(0),
                                           capacity=context_capacity(live))
                if public_route['action']!='search':
                    raise Denied('Précisez le sujet public à rechercher sur Internet.')
                web_query=public_route['query'];data.pop('response_format',None)
                data['messages'][0]['content']=data['messages'][0]['content'].rsplit(ORAL_PROTOCOL,1)[0]
            elif voice_conversation:
                route=plan_voice_web(upstream_port,data['model'],key,routing_messages,request_valid,lambda:heartbeat(0),
                                           capacity=context_capacity(live))
                if route['action']=='search':web_query=route['query']
                elif route['action']=='clarify':
                    data['messages'].insert(-1,{'role':'system','content':'La personne souhaite une recherche Internet mais son sujet manque. Confirme que tu peux rechercher et demande sur quel sujet.'})
                    data['messages'],tokens,removed=bounded_messages(data['messages'],lambda values:token_count(upstream_port,data['model'],key,values),limit=voice_capacity-data['max_tokens'])
                    if voice_realtime:data['strata_prefix']={'messages':1}
                    oral_context.update(input_tokens=tokens,omitted_messages=oral_context['omitted_messages']+removed)
                    if headers_sent:
                        self.wfile.write(('data: '+json.dumps({'voice_context':oral_context})+'\n\n').encode());self.wfile.flush()
            if web_query:
                last_web_heartbeat = time.monotonic()
                def web_valid():
                    nonlocal last_web_heartbeat
                    if (item['cancelled'] or store.text_transforms.cancelled(self.identity,item['id'])
                            or not self.access_valid()):
                        return False
                    if not store.voice_web.permitted(self.identity):return False
                    if time.monotonic()-last_web_heartbeat>=5:
                        heartbeat();scheduler.progress(item);last_web_heartbeat=time.monotonic()
                    return True
                def web_progress(message):
                    if not web_valid():raise Denied('Recherche arrêtée : demande annulée ou accès désactivé.')
                    if headers_sent:
                        self.wfile.write(('data: '+json.dumps({'hermes_status':{'phase':'tool','message':message}},ensure_ascii=False)+'\n\n').encode());self.wfile.flush()
                data['messages'],web_sources=store.voice_web.prepare(self.identity,web_query,data['messages'],web_valid,web_progress)
                # Apply the same oral budget after adding external passages.
                data['messages'],tokens,removed=bounded_messages(data['messages'],lambda values:token_count(upstream_port,data['model'],key,values),limit=voice_capacity-data['max_tokens'])
                if voice_realtime:data['strata_prefix']={'messages':1}
                oral_context.update(input_tokens=tokens,omitted_messages=oral_context['omitted_messages']+removed)
                if not web_valid():raise Denied('Recherche arrêtée : demande annulée ou accès désactivé.')
                sources.extend(web_sources)
                if headers_sent:
                    self.wfile.write(('data: '+json.dumps({'voice_context':oral_context},ensure_ascii=False)+'\n\n').encode())
                    if sources:self.wfile.write(('data: '+json.dumps({'workspace_sources':sources},ensure_ascii=False)+'\n\n').encode())
                    self.wfile.flush()
            heartbeat(0)
            store.audit('inference_started', self.identity)
            def deliver_portal(stream, followup, active_valid):
                from portal_actions import run
                context = {'request_id':turn, 'conversation_id':conversation, 'project_id':project,
                           'document_id':document, 'user_request':user_request}
                def emit(event):
                    nonlocal recoverable
                    if not active_valid():
                        raise Denied('Accès désactivé.')
                    if event.get('workspace_sources'):
                        recoverable = False
                    remember(event)
                    self.wfile.write(('data: '+json.dumps(event,ensure_ascii=False)+'\n\n').encode())
                    self.wfile.flush()
                def portal_progress(frame):
                    scheduler.progress(item)
                    if any(choice.get('delta') for choice in frame.get('choices', [])):
                        scheduler.fragment(item)
                    if isinstance(frame.get('usage'), dict):
                        scheduler.usage(item, frame['usage'])

                run(store,self.identity,context,data,stream,followup,emit,active_valid,
                    lambda: heartbeat(0), portal_progress)
                emit({'choices':[{'index':0,'delta':{},'finish_reason':'stop'}]})
                self.wfile.write(b'data: [DONE]\n\n'); self.wfile.flush()
                item['succeeded'] = True

            if portal_tools:
                from portal_actions import prepare
                data = prepare(data, local=local)
            if not local:
                from external_api import complete, response_body
                models = connector or store.hermes.models
                valid = lambda: not item['cancelled'] and self.access_valid() and models.valid(self.identity,selection)
                if connector:
                    result = connector.complete(self.identity, selection, data, valid, heartbeat=lambda:heartbeat(0))
                else:
                    result = complete(models,self.identity,selection,data,valid,heartbeat=lambda:heartbeat(0))
                if portal_tools:
                    import io
                    deliver_portal(io.BytesIO(response_body(result, True)), None, valid)
                    return
                if connector and recording and result.get('choices'):
                    remember({'choices':[{'delta':result['choices'][0].get('message', {})}]})
                payload=response_body(result,data.get('stream',False))
                if not valid():raise ValueError('Demande annulée ou accès désactivé.')
                if not headers_sent:
                    self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
                    self.send_header('Connection','close');self.end_headers();headers_sent=True
                self.wfile.write(payload);self.wfile.flush()
                item['succeeded'] = bool(result['choices']) and all(
                    choice.get('finish_reason') in COMPLETE_CHAT_REASONS for choice in result['choices']
                )
                return
            # Fixed local destination. No user URL, forwarded identity or remote API key reaches Strata.
            headers = {'Content-Type': 'application/json'}
            if key:
                headers['Authorization'] = 'Bearer ' + key
            # A second check covers access changes while the request was
            # queued. Keep network I/O outside the access mutex so an
            # unavailable engine cannot delay a later revocation.
            with store.lock:
                if not request_valid():
                    raise Denied('Demande annulée ou accès désactivé.')
            for attempt in range(3):
                with store.lock:
                    if not request_valid():
                        raise Denied('Demande annulée ou accès désactivé.')
                connection = http.client.HTTPConnection('127.0.0.1', upstream_port, timeout=15)
                connection.response_class = lambda *args, **kwargs: CancellableResponse(
                    *args, valid=request_valid, heartbeat=heartbeat if headers_sent or project_progress else None,
                    progress_at=lambda: item['progress'], **kwargs)
                scheduler.track_local(item, upstream_port, key)
                connection.request('POST', '/v1/chat/completions', json.dumps(data).encode(), headers)
                upstream_socket = connection.sock
                def abort(sock=upstream_socket):
                    try: sock.shutdown(socket.SHUT_RDWR)
                    except OSError: pass
                with scheduler.condition:
                    item['abort'] = abort
                    if item['cancelled']: abort()
                response = connection.getresponse()
                if not request_valid():
                    raise Denied('Demande annulée ou accès désactivé.')
                if response.status==200:break
                raw=response.read(16384)
                try:detail=json.loads(raw).get('error',{}).get('message','Refus sans détail.')
                except (ValueError,AttributeError):detail='Réponse du moteur sans détail JSON.'
                store.inference_failure(response.status,detail,item['id'])
                retry=response.getheader('Retry-After')
                # Retry only an explicit, temporary refusal before any model
                # output. A partial answer or an unknown failure is never replayed.
                if voice_conversation and response.status==503 and retry and attempt<2:
                    try:delay=float(retry)
                    except ValueError:delay=-1
                    if 0<=delay<=2:
                        response.close();connection.close()
                        until=time.monotonic()+max(.1,delay)
                        while time.monotonic()<until:
                            if not request_valid():raise ValueError('Demande annulée ou accès désactivé.')
                            time.sleep(.05)
                        heartbeat(0);continue
                message='Le modèle local est temporairement indisponible. Réessayez dans un instant.' if response.status==503 else 'Le modèle local n’a pas pu traiter cette demande. Réessayez.'
                if headers_sent:
                    self.wfile.write(('data: '+json.dumps({'error':{'code':'model_temporarily_unavailable','message':message}})+'\n\n').encode());self.wfile.flush()
                else:self.respond(response.status,{'error':{'code':'model_temporarily_unavailable','message':message}})
                return
            if project_progress and not deep_progress and not data.get('stream'):
                # The extraction is consumed atomically. An interactive request
                # can preempt it before any provisional JSON reaches the worker.
                body = response.read(PROJECT_PROGRESS_REPLY_BYTES + 1)
                if len(body) > PROJECT_PROGRESS_REPLY_BYTES or not request_valid():
                    raise ValueError('Extraction interrompue.')
                result = json.loads(body)
                choices = result.get('choices') if isinstance(result, dict) else None
                if not isinstance(choices, list) or not choices or any(not isinstance(choice, dict) for choice in choices):
                    raise ValueError('Résultat d’extraction invalide.')
                if not request_valid():
                    raise Denied('Demande annulée ou accès désactivé.')
                item['succeeded'] = all(choice.get('finish_reason') == 'stop' for choice in choices)
                headers_sent = True
                return self.respond(200, result)
            if not headers_sent:
                self.send_response(response.status)
                self.send_header('Content-Type', 'text/event-stream' if data.get('stream') and response.status == 200 else 'application/json; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Connection', 'close')
                self.end_headers()
            headers_sent = True
            if portal_tools:
                from contextlib import closing, contextmanager
                @contextmanager
                def followup(body):
                    with closing(http.client.HTTPConnection('127.0.0.1', upstream_port, timeout=15)) as conn:
                        conn.response_class = connection.response_class
                        conn.request('POST','/v1/chat/completions',json.dumps(body).encode(),headers)
                        with conn.getresponse() as reply:
                            if reply.status != 200:
                                raise ValueError('Le moteur ne peut pas poursuivre cette action.')
                            yield reply
                deliver_portal(response, followup, request_valid)
                return
            forward_model_response(self, response, item, scheduler, request_valid, data.get('stream'), on_event=remember if recording else None)
        except InteractiveBusy:
            if headers_sent:
                try:
                    self.wfile.write(b'data: {"error":{"code":"interactive_busy","message":"Le moteur est deja utilise."}}\n\n')
                    self.wfile.flush()
                except OSError:
                    pass
                return
            self.respond(429, {'error': {'code': 'interactive_busy', 'message': 'Le moteur est déjà utilisé.'}})
        except (OSError, ValueError, http.client.HTTPException) as error:
            if item.get('idle_only') and item.get('preempted'):
                detail = {'error': {'code': 'project_yielded', 'message': 'Une conversation utilise le moteur.'}}
                if not headers_sent:
                    return self.respond(429, detail)
                try:
                    self.wfile.write(('data: ' + json.dumps(detail) + '\n\n').encode())
                    self.wfile.flush()
                except OSError:
                    pass
                return
            if headers_sent:
                try:
                    self.wfile.write(('data: '+json.dumps({'error': {'message': str(error)}})+'\n\n').encode())
                    self.wfile.flush()
                except OSError: pass
            if not headers_sent:
                if not self.access_valid():
                    code, message = store.denial(getattr(self, 'access_token', ''))
                    self.respond(503 if code == 'maintenance' else 401, {'error': {'code': code, 'message': message}})
                else:
                    self.respond(503, {'error': {'message': 'Le modèle local est indisponible ou ne répond pas.'}})
        finally:
            try:
                if response is not None:
                    response.close()
            finally:
                if connection:
                    connection.close()
                if active_registered:
                    with store.lock:
                        store.active -= 1
                try:
                    if recording:
                        saved = recoverable and item.get('succeeded') and self.access_valid()
                        store.written_turns.finish(self.identity, turn, 'completed' if saved else 'interrupted',
                                                   json.dumps(recovery, ensure_ascii=False) if saved else None)
                finally:
                    scheduler.finish(item)


def serve_gateway(store, backend, port=GATEWAY_PORT, *, agent_web_origin=None, browser_only=False):
    """Serve the WireGuard gateway or the private portal on the selected loopback port."""
    web_handler = BaseHTTPRequestHandler
    prefixes = ()
    if agent_web_origin:
        from agent_web import SHARED_PORTAL_PREFIXES, agent_web_handler
        prefixes = ('',) if browser_only else SHARED_PORTAL_PREFIXES
        web_handler = agent_web_handler(store, agent_web_origin, prefixes)

    class Handler(GatewayRoutes, web_handler):
        pass

    server_class = BoundedHTTPServer if browser_only else GatewayHTTPServer
    server = server_class(('127.0.0.1', port), Handler)
    server.access_store = store
    server.backend = backend
    server.publication = getattr(store, 'publication', None)
    server.agent_web_origin = agent_web_origin
    server.browser_only = browser_only
    server.portal_prefixes = prefixes
    if not browser_only:
        server.workspace = store.workspace
        server.voice = store.voice
        server.voice_max = store.voice_max
        store.workspace.start(lambda owner: store.valid_owner(owner))
    server.daemon_threads = True
    return server
