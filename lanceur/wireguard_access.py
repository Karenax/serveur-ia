"""Autonomous WireGuard server and per-recipient portable clients."""
import atexit
import base64
import hashlib
import json
import ipaddress
from pathlib import Path
import queue
import re
import secrets
import socket
import os
import tempfile
import subprocess
import threading
import time
import psutil
from core import HOME,ROOT,HIDDEN,read_json,write_json
from wg_crypto import keypair,protect,private_directory

SERVER_IP='10.77.0.1'
UDP_PORT=51820
ENGINE=ROOT/'client-qwen/wireguard-bridge.exe'
DESKTOP_ENROLLMENT_SECONDS = 600

def network_routes(port):
    routes=[]
    for values in psutil.net_if_addrs().values():
        for value in values:
            if value.family!=socket.AF_INET or not value.netmask:continue
            address=ipaddress.ip_address(value.address)
            if address.is_loopback or address.is_link_local or not address.is_private:continue
            route={'endpoint':f'{address}:{port}','network':str(ipaddress.ip_network(f'{address}/{value.netmask}',strict=False))}
            if route not in routes:routes.append(route)
    return routes[:16]

def validate_settings(data):
    host=data.get('public_host','').strip()
    if not host or len(host)>253 or not re.fullmatch(r'[A-Za-z0-9.:-]+',host) or host.startswith('-'):
        raise ValueError('Indiquer l’IP publique fixe ou le nom DNS du serveur, sans protocole ni port.')
    port=data.get('listen_port',UDP_PORT)
    if isinstance(port,bool) or not isinstance(port,int) or not 1<=port<=65535:
        raise ValueError('Port UDP attendu entre 1 et 65535.')
    return {'public_host':host,'listen_port':port}

class Engine:
    def __init__(self,config,executable=ENGINE):
        self.lock=threading.RLock();self.events=queue.Queue()
        self.process=subprocess.Popen([str(executable)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL,creationflags=HIDDEN)
        def read():
            for line in self.process.stdout:
                try:self.events.put(json.loads(line))
                except ValueError:pass
            self.events.put({'error':'Le moteur WireGuard s’est arrêté.'})
        self.reader=threading.Thread(target=read,daemon=True);self.reader.start()
        try:
            self.send(config)
            status=self.events.get(timeout=20)
            if not status.get('ready'):raise ValueError(status.get('error','Démarrage WireGuard impossible.'))
            self.port=status['udp_port']
        except (OSError,ValueError,KeyError,queue.Empty):
            self.close()
            raise ValueError('Le serveur WireGuard ne démarre pas. Vérifier si son port UDP est déjà utilisé.')
    def send(self,data):
        self.process.stdin.write(json.dumps(data).encode()+b'\n');self.process.stdin.flush()
    def update(self,peers):
        with self.lock:
            try:
                self.send({'peers':peers})
                result=self.events.get(timeout=10)
                if not result.get('peers_updated'):raise ValueError()
            except (OSError,ValueError,queue.Empty):
                raise ValueError('Mise à jour du tunnel impossible. Désactiver puis réactiver WireGuard.')
    def running(self):return self.process.poll() is None
    def close(self):
        with self.lock:
            try:self.process.stdin.close()
            except OSError:pass
            try:self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=4)
            self.reader.join(timeout=1)
            self.process.stdout.close()

class WireGuardAccess:
    def __init__(self,store,home=HOME):
        self.store=store;self.home=Path(home)
        self.settings_path=self.home/'wireguard.json'
        self.directory=self.home/'wireguard-prive'
        self.vault_path=self.directory/'secrets.dpapi'
        self.lock=threading.RLock();self.engine=None
        self._enrollment_tickets = {}
        if not self.settings_path.exists():write_json(self.settings_path,{'public_host':'','listen_port':UDP_PORT,'public_key':''})
        self.store.on_access_changed = self.refresh_peers
        self.store.redeem_windows_enrollment = self.redeem_desktop_enrollment
        atexit.register(self.close)

    def refresh_peers(self):
        """Apply a policy immediately, closing the tunnel if updating it fails."""
        with self.lock:
            if self.engine and self.engine.running():
                try:self.engine.update(self.peers())
                except (ValueError, OSError):
                    self.close()
                    raise ValueError('Accès désactivé. Le tunnel a été arrêté car sa mise à jour a échoué ; réactivez WireGuard dans la console.')

    def settings(self):return read_json(self.settings_path)
    def vault(self):
        if not self.vault_path.exists():
            private_directory(self.directory)
            private,public=keypair()
            values=self.settings();values['public_key']=public;write_json(self.settings_path,values)
            self.save_vault({'private_key':private,'peers':{}})
        return json.loads(protect(self.vault_path.read_bytes(),decrypt=True))
    def note_draft_storage_key(self):
        with self.lock:
            data = self.vault()
            if 'note_draft_storage_key' not in data:
                data['note_draft_storage_key'] = secrets.token_hex(32)
                self.save_vault(data)
            key = data['note_draft_storage_key']
            if not isinstance(key, str) or not re.fullmatch(r'[0-9a-f]{64}', key):
                raise ValueError('Clé de protection des images en attente invalide.')
            return key

    def save_vault(self,data):
        if 'note_draft_storage_key' not in data and self.vault_path.exists():
            # A rollback to a vault written before image protection must keep the key.
            try:
                previous = json.loads(protect(self.vault_path.read_bytes(), decrypt=True))
            except (OSError, ValueError):
                previous = {}
            if isinstance(previous, dict) and 'note_draft_storage_key' in previous:
                data = {**data, 'note_draft_storage_key': previous['note_draft_storage_key']}
        temporary=self.vault_path.with_suffix('.tmp')
        temporary.write_bytes(protect(json.dumps(data).encode()))
        temporary.replace(self.vault_path)
    def configure(self,data):
        with self.lock:
            old=self.settings();new=validate_settings(data)
            if self.engine and self.engine.running() and old['listen_port']!=new['listen_port']:
                raise ValueError('Désactiver WireGuard avant de changer le port UDP.')
            values={**old,**new};write_json(self.settings_path,values)
            self.vault()
            self.store.configure({'enabled':self.store.metadata()['enabled'],'url':'wireguard://10.77.0.1:8766'})
            return self.status()
    def peers(self):
        vault=self.vault()
        return [{'public_key':c['wireguard_public_key'],'address':c['address'],
                 'preshared_key':vault['peers'][c['id']]} for c in self.store.metadata()['clients']
                if not c['revoked'] and not c.get('suspended') and (not c.get('expires_epoch') or c['expires_epoch']>time.time()) and c.get('wireguard_public_key') and c['id'] in vault['peers']]
    def new_peer(self,access):
        with self.lock:
            settings=validate_settings(self.settings());vault=self.vault()
            allocated={c.get('address') for c in self.store.metadata()['clients']}
            address=next((f'10.77.0.{n}/32' for n in range(2,255) if f'10.77.0.{n}/32' not in allocated),None)
            if address is None:raise ValueError('Toutes les adresses clients sont occupées.')
            private,public=keypair();psk=base64.b64encode(secrets.token_bytes(32)).decode()
            vault['peers'][access['id']]=psk;self.save_vault(vault)
            self.store.set_peer(access['id'],public,address)
            host=settings['public_host'];host=f'[{host}]' if ':' in host else host
            return {'transport':'wireguard','url':'wireguard://10.77.0.1:8766','token':access['token'],
                    'local_routes':network_routes(settings['listen_port']),
                    'wireguard':{'private_key':private,'server_public_key':self.settings()['public_key'],
                                 'preshared_key':psk,'address':address,'endpoint':f"{host}:{settings['listen_port']}"}}
    def create_client(self,name,model,resume=None):
        with self.lock:
            self.vault();private_directory(self.home/'clients')
            result=self.store.executable(name,model,self.new_peer,resume=resume)
            if self.engine and self.engine.running():
                try:self.engine.update(self.peers())
                except ValueError:
                    self.store.revoke(result['id'])
                    raise
            return {**result,'message':'EXE personnel prêt. Remettez-le à son destinataire : aucun login requis.'}

    def create_android(self, name, model, owner='', kind='phone', resume=None):
        """Issue a portable JSON profile without requiring a Windows release."""
        from devices import fields
        fields({'name':name, 'owner':owner, 'kind':kind})
        access = self._create_profile(name, model, 'android', owner, kind, resume)
        return {'id':access['id'],'name':access['name'],'download':'/api/remote/profile/'+access['id'],
                'message':'Profil Android personnel prêt. Importez ce fichier dans le téléphone ou la tablette.'}

    def create_desktop(self, name, model, owner='', kind='pc', resume=None):
        from devices import fields
        fields({'name': name, 'owner': owner, 'kind': kind})
        access = self._create_profile(name, model, 'windows', owner, kind, resume)
        return {'id': access['id'], 'name': access['name'], 'message': 'Accès Kiara créé.'}

    def issue_desktop_enrollment(self, name, model, owner=''):
        """Reserve a short-lived Windows activation without creating an access."""
        from devices import fields
        from kiara_shared.profiles import DESKTOP_ENROLLMENT_PREFIX

        fields({'name': name, 'owner': owner, 'kind': 'pc'})
        with self.lock:
            now = time.monotonic()
            self._enrollment_tickets = {
                digest: ticket for digest, ticket in self._enrollment_tickets.items() if ticket[3] > now
            }
            if len(self._enrollment_tickets) >= 100:
                raise ValueError('Trop de codes d’activation sont en attente. Réessayez plus tard.')
            code = DESKTOP_ENROLLMENT_PREFIX + secrets.token_urlsafe(32)
            digest = hashlib.sha256(code.encode('ascii')).digest()
            self._enrollment_tickets[digest] = (name, model, owner, now + DESKTOP_ENROLLMENT_SECONDS)
        return {'name': name.strip(), 'code': code, 'expires_in': DESKTOP_ENROLLMENT_SECONDS,
                'message': 'Code d’activation prêt.'}

    def redeem_desktop_enrollment(self, code):
        """Consume the ticket and provision exactly one Windows access."""
        from kiara_shared.profiles import desktop_enrollment_ticket

        digest = hashlib.sha256(desktop_enrollment_ticket(code).encode('ascii')).digest()
        with self.lock:
            ticket = self._enrollment_tickets.get(digest)
            if ticket is None:
                raise ValueError('Code d’activation indisponible.')
            name, model, owner, expires = ticket
            if expires <= time.monotonic():
                self._enrollment_tickets.pop(digest)
                raise ValueError('Code d’activation indisponible.')
            with self.store.lock:
                if self.store.maintenance or not read_json(self.store.path, {}).get('enabled'):
                    raise ValueError('Code d’activation indisponible.')
            self._enrollment_tickets.pop(digest)
            access = self._create_profile(name, model, 'windows', owner, 'pc', None)
            try:
                if not self.store.valid_owner(access['id']):
                    raise ValueError('Code d’activation indisponible.')
                return self.desktop_access_code(access['id'], audit_event='desktop_enrollment_redeemed')
            except Exception:
                self.store.revoke(access['id'])
                raise

    def _create_profile(self, name, model, platform, owner, kind, resume):
        android = platform == 'android'
        with self.lock:
            self.vault()
            access=self.store.issue(name,resume=resume,platform=platform)
            target=self.directory/'profils-restaures.dpapi'
            temporary=None
            try:
                from signing import public
                from profiles import match
                profile={**self.new_peer(access), 'version':__import__('operations').VERSION,
                         'protocol':3, 'update_public_key':public(self.home), 'client_name':access['name']}
                if isinstance(model,str) and model:profile['model']=model
                from device_fingerprints import DeviceFingerprints
                registry = read_json(self.store.path)
                record = next(c for c in registry['clients'] if c['id'] == access['id'])
                match(record, profile, self.settings()['public_key'], self.vault()['peers'][access['id']],
                      fingerprints=DeviceFingerprints(registry))
                raw=json.dumps(profile,ensure_ascii=False,indent=2).encode('utf-8')
                if len(raw)>65536:raise ValueError('Le profil Kiara dépasse 64 Ko.')
                profiles=json.loads(protect(target.read_bytes(),decrypt=True)) if target.exists() else {}
                if not isinstance(profiles,dict):raise ValueError('Registre des profils personnels illisible.')
                profiles[access['id']]=profile
                descriptor,name=tempfile.mkstemp(prefix='profil-',suffix='.tmp',dir=self.directory)
                temporary=Path(name)
                with os.fdopen(descriptor,'wb') as stream:
                    stream.write(protect(json.dumps(profiles,ensure_ascii=False).encode('utf-8')));stream.flush();os.fsync(stream.fileno())
                os.replace(temporary,target)
                with self.store.lock:
                    data=read_json(self.store.path)
                    next(c for c in data['clients'] if c['id']==access['id'])['android_profile' if android else 'desktop_profile']=True
                    write_json(self.store.path,data)
                self.store.device({'id':access['id'],'owner':owner,'kind':kind})
                self.refresh_peers()
                self.store.audit('android_profile_created' if android else 'desktop_profile_created', access['id'])
            except Exception:
                self.store.revoke(access['id'])
                raise
            finally:
                if temporary:temporary.unlink(missing_ok=True)
            return access

    def desktop_access_code(self, identity, *, audit_event='desktop_access_code_copied'):
        from kiara_shared.profiles import encode_access_code
        from profiles import match
        from releases import profile as legacy_profile

        if not isinstance(identity, str) or not re.fullmatch(r'[0-9a-f]{16}', identity):
            raise ValueError('Accès Kiara inconnu.')
        with self.lock, self.store.lock:
            active = next((c for c in self.store.metadata()['clients']
                           if c['id'] == identity and not c['revoked'] and not c.get('hermes_pending')), None)
            if active is None:
                raise ValueError('Accès Kiara inconnu ou révoqué.')
            registry = read_json(self.store.path)
            raw_record = next(c for c in registry['clients'] if c['id'] == identity)
            saved = self.directory / 'profils-restaures.dpapi'
            profiles = json.loads(protect(saved.read_bytes(), decrypt=True)) if saved.exists() else {}
            if not isinstance(profiles, dict):
                raise ValueError('Registre des profils personnels illisible.')
            personal = profiles.get(identity)
            if personal is None:
                try:
                    personal = legacy_profile(self.home / 'clients' / f'{identity}.exe')
                except OSError as error:
                    raise ValueError('Aucun code d’accès disponible pour ce client.') from error
            settings = self.settings()
            psk = self.vault()['peers'].get(identity)
            if not psk:
                raise ValueError('Le tunnel de cet accès n’est pas configuré.')
            from device_fingerprints import DeviceFingerprints
            match(raw_record, personal, settings['public_key'], psk, fingerprints=DeviceFingerprints(registry))
            self.store.audit(audit_event, identity)
            return encode_access_code({**personal, 'client_name': active['name'],
                                       'local_routes': network_routes(settings['listen_port'])})

    def android_profile(self, identity):
        """Admin-only download; never reveal an archived/revoked identity."""
        import re
        if not isinstance(identity,str) or not re.fullmatch('[0-9a-f]{16}',identity):
            raise ValueError('Appareil inconnu.')
        with self.lock, self.store.lock:
            record=next((c for c in self.store.metadata()['clients'] if c['id']==identity and not c['revoked']),None)
            path=self.directory/'profils-restaures.dpapi'
            if record is None or not record.get('android_profile') or not path.is_file():
                raise ValueError('Profil Android absent ou révoqué.')
            profiles=json.loads(protect(path.read_bytes(),decrypt=True))
            profile=profiles.get(identity)
            registry = read_json(self.store.path)
            raw_record = next(c for c in registry['clients'] if c['id'] == identity)
            from profiles import match
            from device_fingerprints import DeviceFingerprints
            match(raw_record, profile, self.settings()['public_key'], self.vault()['peers'].get(identity),
                  fingerprints=DeviceFingerprints(registry))
            profile={**profile,'client_name':record['name'],
                     'local_routes':network_routes(self.settings().get('listen_port',UDP_PORT))}
            raw=json.dumps(profile,ensure_ascii=False,indent=2).encode('utf-8')
            if len(raw)>65536:raise ValueError('Profil Android trop volumineux.')
            return raw

    def replace(self, identity, model, platform='android', name=None, owner=None, kind=None):
        if platform not in ('android','windows'):raise ValueError('Plateforme attendue : Android ou Windows.')
        with self.lock:
            old=next((c for c in self.store.metadata()['clients'] if c['id']==identity),None)
            if old is None:raise ValueError('Appareil à remplacer inconnu.')
            name=old['name'] if name is None else name
            owner=old['device_owner'] if owner is None else owner
            kind=('phone' if platform=='android' else 'pc') if kind is None else kind
            from devices import fields
            fields({'name':name,'owner':owner,'kind':kind})
            result=self.create_android(name,model,owner,kind) if platform=='android' else self.create_desktop(name,model,owner,kind)
            try:
                self.store.delete(identity)
                self.store.audit('device_replaced', identity)
            except Exception:
                self.store.revoke(result['id'])
                raise
            return {**result,'replaces_id':identity,'message':'Nouvel accès créé ; ancien appareil révoqué et archivé. Ses conversations et fichiers restent conservés dans son espace distinct.'}

    def policy(self, values):
        with self.lock:
            return self.store.policy(values)
    def activate(self,gateway_ready=True):
        with self.lock:
            if self.store.maintenance:raise ValueError('Le serveur est en maintenance ; WireGuard ne peut pas être activé.')
            if not gateway_ready:raise ValueError('La passerelle IA locale ne fonctionne pas sur le port 8766.')
            settings=validate_settings(self.settings())
            if self.engine and self.engine.running():self.engine.update(self.peers())
            else:
                self.engine=Engine({'role':'server','wireguard':{'private_key':self.vault()['private_key']},
                                    'listen_port':settings['listen_port'],'upstream_port':8766,'peers':self.peers()})
            self.store.configure({'enabled':True,'url':'wireguard://10.77.0.1:8766'})
            return {'message':f"WireGuard actif en UDP {settings['listen_port']}. La box et le pare-feu Windows doivent autoriser ce port."}
    def revoke(self,identity):
        with self.lock:
            self.store.revoke(identity)
            return {'message':'Accès personnel révoqué dans l’API et dans le tunnel WireGuard.'}
    def delete(self,identity):
        with self.lock:
            result=self.store.delete(identity)
            return result
    def deactivate(self):
        with self.lock:
            self.store.configure({'enabled':False,'url':self.store.metadata()['url']})
            self.close()
            return {'message':'Accès WireGuard arrêté.'}
    def close(self):
        if self.engine:self.engine.close();self.engine=None
    def status(self):
        values=self.settings();running=bool(self.engine and self.engine.running())
        return {**values,'running':running,'compiled':ENGINE.is_file(),
                'firewall':read_json(self.home/'wireguard-fw.json',{'state':'unknown'}),
                'message':f"WireGuard écoute en UDP {values['listen_port']}." if running else 'WireGuard est arrêté.',
                'api_address':'wireguard://10.77.0.1:8766'}

def firewall(home=HOME):
    settings=read_json(Path(home)/'wireguard.json')
    port=validate_settings(settings)['listen_port']
    helper=HOME/'Autoriser-WireGuard.ps1'
    subprocess.Popen(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(helper),
                      '-Port',str(port),'-Program',str(ENGINE),'-ResultPath',str(Path(home)/'wireguard-fw.json')],creationflags=HIDDEN)
    return {'message':'Vérification de l’autorisation Windows. Une validation administrateur apparaît seulement si la règle WireGuard doit être créée ou modifiée.'}
