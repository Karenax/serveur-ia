"""Guided restoration, durable rollback and explicit client resynchronization."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from core import read_json, write_json
from wg_crypto import private_directory, protect


class IncompatibleHermesAccess(ValueError):
    pass


def atomic(path, raw):
    import tempfile
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name+'.', suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def allowed_paths(home):
    from operations import FILES
    from conversation_media_backup import STORES
    return {entry[0] for entry in STORES.values()} | set(FILES + ['wireguard-prive/secrets.dpapi', 'wireguard-prive/profils-restaures.dpapi',
                       'wireguard-prive/signature.dpapi', 'recherche-web.dpapi',
                       'espaces-prives/espaces.sqlite3', 'sauvegardes/catalogue.json','appareils-activite.json', 'hermes-fred'])


def recover(home):
    """Called before opening the database or accepting HTTP requests.

    Personal files keep their own durable journal inside the lot 1 service;
    the backup manager calls its startup recovery just after this one.
    """
    home = Path(home)
    # Crash-left private extractions are removed once, when the backup manager
    # starts. Never sweep the shared staging here: a live preview or restore
    # recovery may own another extraction.
    journal_path = home / 'securite' / 'restauration.json'
    if not journal_path.exists():return None
    from kiara_shared.file_lock import locked
    with locked(home / 'conversation-images.worker'):
        return _recover_journal(home, journal_path)


def _recovery_paths(home):
    """Small files a failed streamed restoration must put back exactly."""
    from operations import FILES
    return set(FILES) | {
        'sauvegardes/catalogue.json', 'appareils-activite.json',
        'recherche-web.dpapi', 'wireguard-prive/secrets.dpapi',
        'wireguard-prive/profils-restaures.dpapi', 'wireguard-prive/signature.dpapi'}


def _recover_v3(home, journal_path, journal, descriptor):
    """Restore the file-backed return point after an interrupted restoration."""
    import backup_v3
    from backup_stream import MAX_LOGICAL_BYTES, MAX_WIRE_BYTES, copy_stream, stream_hash
    from hermes_backup import HermesBackup
    current = descriptor.get('version') == 3
    reference = descriptor.get('v3') if current else descriptor
    if not isinstance(reference, dict):
        raise RuntimeError('Descripteur de retour illisible ; démarrage refusé.')
    source = Path(reference.get('file', ''))
    approved = (home / 'sauvegardes').resolve()
    if not source.is_absolute() or not source.resolve().is_relative_to(approved):
        raise RuntimeError('Point de retour hors de l’emplacement approuvé ; démarrage refusé.')
    password = reference.get('password')
    expected = reference.get('sha256')
    owners = reference.get('owners')
    if (not isinstance(password, str) or not password or not isinstance(expected, str)
            or not re.fullmatch('[0-9a-f]{64}', expected)
            or not isinstance(owners, list) or any(
                not isinstance(owner, str) or not re.fullmatch('[0-9a-f]{16}', owner)
                for owner in owners)):
        raise RuntimeError('Descripteur de retour illisible ; démarrage refusé.')
    # A new descriptor carries the exact prior bytes (or absence) of the small
    # files; the v3 archive only supplies Workspace, Hermes and conversation
    # media. The map is validated against a strict whitelist before any write.
    originals = descriptor.get('files') if current else None
    decoded = None
    if originals is not None:
        if not isinstance(originals, dict) or set(originals) - _recovery_paths(home):
            raise RuntimeError('Fichiers de retour invalides ; démarrage refusé.')
        decoded = {}
        for name, raw in originals.items():
            if raw is None:
                decoded[name] = None
            elif isinstance(raw, str) and len(raw) <= 32 * 1024 * 1024:
                try:
                    decoded[name] = base64.b64decode(raw, validate=True)
                except ValueError:
                    raise RuntimeError('Fichiers de retour illisibles ; démarrage refusé.') from None
            else:
                raise RuntimeError('Fichiers de retour illisibles ; démarrage refusé.')
    staging = home / 'sauvegardes' / 'staging'
    folder = None
    try:
        size = source.stat().st_size
        if size > MAX_WIRE_BYTES:
            raise RuntimeError('Point de retour trop volumineux ; démarrage refusé.')
        import shutil as _shutil
        if _shutil.disk_usage(staging).free < size * 3 // 4 + 1024 * 1024 * 1024:
            raise RuntimeError('Espace disque insuffisant pour le retour ; démarrage refusé.')
        if stream_hash(source, limit=MAX_WIRE_BYTES)[1] != expected:
            raise RuntimeError('Point de retour modifié ; démarrage refusé.')
        result = backup_v3.read_bundle(source, password, staging)
        folder = result.get('staging') or None
        files = result['package']['files']
        if decoded is not None:
            # Exact prior state first: present files are rewritten, absent ones
            # are removed so a failed restoration leaves nothing behind.
            if any(name.startswith('wireguard-prive/') for name in decoded):
                private_directory(home / 'wireguard-prive')
            for name, raw in decoded.items():
                path = home / name
                if raw is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic(path, raw)
        else:
            # Older descriptors only carry the archive. Restore its small
            # configuration, but never the portable access registry form.
            from operations import FILES
            for name in FILES:
                if name in files and name != 'acces-distants.json':
                    atomic(home / name, json.dumps(files[name], ensure_ascii=False).encode('utf-8'))
            wireguard = home / 'wireguard-prive'
            private_directory(wireguard)
            if 'vault' in files:
                atomic(wireguard / 'secrets.dpapi', protect(json.dumps(files['vault']).encode()))
            atomic(wireguard / 'profils-restaures.dpapi',
                   protect(json.dumps(files.get('profiles', {})).encode()))
            if 'signing_seed' in files:
                atomic(wireguard / 'signature.dpapi',
                       protect(base64.b64decode(files['signing_seed'], validate=True)))
            if 'web_key' in files:
                atomic(home / 'recherche-web.dpapi',
                       protect(base64.b64decode(files['web_key'], validate=True)))
            else:
                (home / 'recherche-web.dpapi').unlink(missing_ok=True)
        workspace_target = home / 'espaces-prives' / 'espaces.sqlite3'
        private_directory(workspace_target.parent)
        temporary = workspace_target.with_suffix('.recover.tmp')
        try:
            copy_stream(files['workspace'], temporary, limit=MAX_LOGICAL_BYTES)
            for suffix in ('-wal', '-shm'):
                Path(str(workspace_target) + suffix).unlink(missing_ok=True)
            os.replace(temporary, workspace_target)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        if 'hermes' in files:
            HermesBackup(home / 'hermes-fred').restore_files(files['hermes'], set(owners))
        if 'conversation_media' in files:
            from conversation_media_backup import restore as restore_media
            restore_media(home, files['conversation_media'], set(owners))
        # Personal files own a separate durable journal, replayed by
        # PersonalFilesBackup once the service exists.
        journal.update(state='recovered', phase='rollback', active=False, finished=time.time(),
                       message='Restauration interrompue : état antérieur récupéré, accès distant désactivé.')
        access = read_json(home / 'acces-distants.json')
        if isinstance(access, dict):
            write_json(home / 'acces-distants.json', {**access, 'enabled': False})
        write_json(journal_path, journal)
        try:
            (home / 'securite' / 'retour-restauration.dpapi').unlink(missing_ok=True)
        except OSError:
            pass
        return journal
    except RuntimeError:
        raise
    except Exception as error:
        raise RuntimeError('Retour après interruption impossible ; démarrage refusé et fichiers conservés.') from error
    finally:
        # Only this recovery's own private extraction is removed.
        if folder is not None:
            import shutil
            shutil.rmtree(folder, ignore_errors=True)


def _recover_journal(home, journal_path):
    journal = read_json(journal_path)
    if not isinstance(journal, dict):raise ValueError('Journal de restauration illisible ; démarrage refusé.')
    if journal.get('state') != 'applying':return journal
    source = home / 'securite' / 'retour-restauration.dpapi'
    try:
        document = json.loads(protect(source.read_bytes(), decrypt=True))
        if isinstance(document, dict) and document.get('version') in (2, 3) and document.get('format') == 3:
            return _recover_v3(home, journal_path, journal, document)
        originals = document
        if not isinstance(originals, dict) or set(originals) - allowed_paths(home):raise ValueError('Chemins de retour invalides.')
        decoded = {name: base64.b64decode(raw, validate=True) if raw is not None else None for name,raw in originals.items()}
        for name, raw in decoded.items():
            if name == 'hermes-fred': continue
            path = home / name
            if name in ('espaces-prives/espaces.sqlite3', 'conversation-images.sqlite3', 'conversation-diagrams.sqlite3'):
                for suffix in ('-wal','-shm'):Path(str(path)+suffix).unlink(missing_ok=True)
            if raw is None:path.unlink(missing_ok=True)
            else:atomic(path, raw)
        if 'hermes-fred' in decoded:
            from hermes_backup import HermesBackup
            from operations import registered_profile_ids
            access_raw = decoded.get('acces-distants.json')
            files = {'acces-distants.json': json.loads(access_raw)} if access_raw else {}
            owners = registered_profile_ids(files)
            package = json.loads(decoded['hermes-fred']) if decoded['hermes-fred'] is not None else {'version': 1, 'files': {}}
            HermesBackup(home / 'hermes-fred').restore(package, owners)
        journal.update(state='recovered',phase='rollback',active=False,finished=time.time(),
                       message='Restauration interrompue : état antérieur récupéré, accès distant désactivé.')
        access=read_json(home/'acces-distants.json')
        if isinstance(access,dict):write_json(home/'acces-distants.json',{**access,'enabled':False})
        write_json(journal_path,journal)
        return journal
    except Exception as error:
        raise RuntimeError('Retour après interruption impossible ; démarrage refusé et fichiers conservés.') from error


def _materialize_legacy_package(inspected, staging):
    """Expose a JSON v1/v2 package through the same file-backed apply path.

    Only small legacy limits (Workspace 256 MiB, Hermes 144 MiB) reach here, so
    the bounded decode cannot reproduce the 80 GiB memory problem. The archive
    itself is never rewritten; only a private staging copy is produced.
    """
    from hermes_backup import FileEntry, FilePackage
    files = inspected['package']['files']
    if isinstance(files.get('workspace'), Path):
        return
    staging = Path(staging)
    staging.mkdir(parents=True, exist_ok=True)
    private_directory(staging)
    if 'workspace' in files:
        raw = base64.b64decode(files['workspace'], validate=True)
        if len(raw) > 256 * 1024 * 1024:
            raise ValueError('Base des espaces invalide.')
        workspace = staging / 'workspace.sqlite3'
        with workspace.open('wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        files['workspace'] = workspace
    hermes = files.get('hermes')
    if hermes is not None:
        root = staging / 'hermes'
        root.mkdir(parents=True, exist_ok=True)
        entries = {}
        for name, value in hermes['files'].items():
            data = base64.b64decode(value['data'], validate=True)
            if len(data) != value['bytes'] or hashlib.sha256(data).hexdigest() != value['sha256']:
                raise ValueError('Intégrité de fichier Hermes sauvegardé invalide.')
            target = root
            for component in Path(name).parts:
                target = target / component
            if not target.resolve().is_relative_to(root.resolve()):
                raise ValueError('Chemin de sauvegarde Hermes invalide.')
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('wb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            entries[name] = FileEntry(name, target, value['kind'], value['bytes'], value['sha256'])
        files['hermes'] = FilePackage(root, entries)


def validate_package(controller, package, *, streamed=False):
    from operations import FILES
    from core import validate
    from profiles import validate_access, match, public_key
    from wireguard_access import validate_settings
    if not isinstance(package,dict) or package.get('version')!=1 or not isinstance(package.get('files'),dict):
        raise ValueError('Contenu de sauvegarde invalide.')
    files=package['files']
    if set(files)-set(FILES+['vault','profiles','signing_seed','workspace','web_key','hermes','personal_files','conversation_media']):raise ValueError('Contenu de sauvegarde invalide.')
    if streamed:
        from hermes_backup import FilePackage
        if not isinstance(files.get('workspace'), Path):
            raise ValueError('Instantané Workspace fichier attendu.')
        if 'hermes' in files and not isinstance(files['hermes'], FilePackage):
            raise ValueError('Instantané Hermes fichier attendu.')
    else:
        # Formats 1/2 are JSON only: they can never inject Path-backed objects.
        from hermes_backup import FilePackage
        if isinstance(files.get('workspace'), Path) or isinstance(files.get('hermes'), FilePackage):
            raise ValueError('Contenu de sauvegarde invalide.')
    for name in ('reglages.json','reglages-par-defaut.json','derniers-reglages-valides.json'):
        if name in files:validate(files[name])
    for name in ('base-strata.json','exploitation.json'):
        if name in files and not isinstance(files[name],dict):raise ValueError('Configuration invalide.')
    if 'voix.json' in files and (not isinstance(files['voix.json'],dict) or set(files['voix.json'])!={'enabled'} or type(files['voix.json']['enabled']) is not bool):raise ValueError('Configuration vocale invalide.')
    if 'hermes-integration.json' in files:
        config = files['hermes-integration.json']
        if (not isinstance(config, dict) or type(config.get('enabled')) is not bool or
                set(config) - {'enabled', 'port', 'private_port', 'version'} or
                any(type(config.get(key, default)) is not int or not 1 <= config.get(key, default) <= 65535
                    for key,default in [('port',8643),('private_port',8768)]) or
                config.get('port',8643) == config.get('private_port',8768) or
                ('version' in config and config['version'] != 1)):
            raise ValueError('Configuration Hermes sauvegardée invalide.')
    if 'hermes-models.json' in files:
        from hermes_models import normalize_policy
        normalize_policy(files['hermes-models.json'])
    accounts=files.get('comptes.json',[])
    if not isinstance(accounts,list):raise ValueError('Comptes invalides.')
    for account in accounts:
        try:
            valid=isinstance(account,dict) and type(account.get('enabled')) is bool and len(bytes.fromhex(account.get('salt','')))==16 and len(bytes.fromhex(account.get('password_hash','')))==64
        except (ValueError,TypeError):valid=False
        if not valid:raise ValueError('Compte sauvegardé invalide.')
    vault=files.get('vault')
    if vault is not None:
        if not isinstance(vault,dict) or not isinstance(vault.get('peers'),dict):raise ValueError('Coffre WireGuard invalide.')
        for key in [vault.get('private_key'),*vault['peers'].values()]:
            if not isinstance(key,str) or len(base64.b64decode(key,validate=True))!=32:raise ValueError('Clé WireGuard invalide.')
    settings=files.get('wireguard.json',{})
    if settings:
        if not isinstance(settings,dict):raise ValueError('Configuration WireGuard invalide.')
        if settings.get('public_host'):validate_settings(settings)
        elif type(settings.get('listen_port')) is not int or not 1<=settings['listen_port']<=65535:raise ValueError('Port WireGuard invalide.')
    access=validate_access(files['acces-distants.json']) if 'acces-distants.json' in files else {'clients':[]}
    from device_fingerprints import FIELD as DEVICE_FINGERPRINTS
    if DEVICE_FINGERPRINTS in access:
        raise ValueError('Le registre des accès de la sauvegarde doit être portable.')
    records={r['id']:r for r in access['clients']+access.get('deleted_clients',[])}
    if 'conversation_media' in files:
        from conversation_media_backup import validated_rows
        for _ in validated_rows(files['conversation_media'], set(records)):
            pass
    if 'personal_files' in files:
        from personal_files_backup import validate_snapshot
        validate_snapshot(files['personal_files'], set(records))
    if 'hermes' in files:
        from hermes_backup import HermesBackup
        hermes = HermesBackup(controller.home / 'hermes-fred')
        if streamed:
            hermes.validate_files(files['hermes'], set(records))
        else:
            hermes.validate(files['hermes'], set(records))
    if 'workspace' in files:
        if streamed:
            files['workspace'] = controller.remote.workspace.validate_backup_file(
                files['workspace'], set(records), for_restore=True)
        else:
            controller.remote.workspace.validate_backup(files['workspace'], set(records), for_restore=True)
    profiles=files.get('profiles',{})
    if not isinstance(profiles,dict):raise ValueError('Profils invalides.')
    server_key=settings.get('public_key')
    if vault and server_key and public_key(vault['private_key'])!=server_key:raise ValueError('Clés serveur incompatibles.')
    for identity,profile in profiles.items():
        if identity not in records or not vault or identity not in vault['peers']:raise ValueError('Profil sans accès ou clé partagée.')
        match(records[identity],profile,server_key,vault['peers'][identity])
    if 'web_key' in files:
        if not 1<=len(base64.b64decode(files['web_key'],validate=True))<=500:raise ValueError('Clé de recherche invalide.')
    seed=base64.b64decode(files['signing_seed'],validate=True) if 'signing_seed' in files else None
    if seed is not None:
        if len(seed)!=32:raise ValueError('Clé de signature invalide.')
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        pinned=base64.b64encode(Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
        if any(p.get('update_public_key') and p['update_public_key']!=pinned for p in profiles.values()):raise ValueError('Signature incompatible avec les profils.')
    return files


class RestoreManager:
    def __init__(self, controller):
        self.controller=controller
        self.lock=threading.Lock()
        self.previews={}
        self.thread=None
        self.callbacks=None
        self.job=read_json(controller.home/'securite'/'restauration.json',{}) or {}

    def status(self):
        return {'state':self.job.get('state','idle'),'phase':self.job.get('phase',''),
                'active':bool(self.job.get('active')), 'message':self.job.get('message','Aucune restauration en cours.'),
                'retry_allowed':self.job.get('state')=='applying' and not self.lock.locked(),
                'job':dict(self.job)}

    def preview(self, data):
        backups = self.controller.operations.backups
        inspected = None
        try:
            inspected = backups.inspect(data)
            streamed = inspected.get('format') == 3
            files = validate_package(self.controller, inspected['package'], streamed=streamed)
            password = backups.resolve_password(data.get('password'))
            path = Path(inspected['summary']['file'])
            token = secrets.token_urlsafe(32)
            self.previews = {k: v for k, v in self.previews.items() if v['expires_at'] > time.time()}
            digest = backups.archive_digest(path)
            if digest != inspected['summary']['sha256']:
                raise ValueError('La sauvegarde a changé pendant sa vérification ; réessayez.')
            self.previews[token] = {'file': str(path.resolve()), 'sha256': digest,
                                    'password_hash': hashlib.sha256(password.encode()).hexdigest(),
                                    'expires_at': time.time() + 300}
            effects = ['Interruption des accès et arrêt coordonné du modèle.',
                       'Point de retour automatique avant toute modification.',
                       'Accès distant désactivé après restauration.',
                       'Reprise explicite des historiques dans les clients.',
                       'Les données Hermes seront remplacées par celles de la sauvegarde.' if 'hermes' in files else
                       'Les données Hermes actuelles seront conservées. La restauration s’arrêtera si leurs accès sont absents de la sauvegarde.']
            if 'conversation_media' in files:
                effects.append('Les images et les schémas des conversations seront restaurés avec leur propriétaire.')
            if 'personal_files' in files:
                effects.append('Les fichiers personnels, leurs versions et leur corbeille seront remplacés par ceux de la sauvegarde.')
            return {'summary': inspected['summary'], 'restore_token': token,
                    'expires_at': self.previews[token]['expires_at'], 'effects': effects}
        finally:
            # One explicit cleanup, including when validation fails. Only this
            # preview's own extraction is dropped; another reader keeps theirs.
            backups.release_extraction(
                inspected['summary'].get('sha256') if inspected else None)

    def start(self, data):
        if data.get('confirm') is not True:raise ValueError('Confirmer la restauration et son interruption du service.')
        if not self.lock.acquire(False):raise ValueError('Une restauration est déjà en cours.')
        backups = self.controller.operations.backups
        inspected = None
        try:
            preview=self.previews.pop(data.get('restore_token'),None)
            password=backups.resolve_password(data.get('password'))
            inspected=backups.inspect(data)
            digest=backups.archive_digest(Path(inspected['summary']['file']))
            if not preview or preview['expires_at']<time.time() or preview['sha256']!=digest or inspected['summary']['sha256']!=digest or preview['file']!=str(Path(inspected['summary']['file']).resolve()) or preview['password_hash']!=hashlib.sha256(password.encode()).hexdigest():
                raise ValueError('Vérifiez à nouveau la sauvegarde avant de la restaurer.')
            validate_package(self.controller,inspected['package'],streamed=inspected.get('format')==3)
            self.job={'id':secrets.token_hex(12),'state':'preparing','phase':'validation','active':True,'started':time.time(),'message':'Restauration préparée.'}
            digest = inspected['summary'].get('sha256')
            def worker():
                try:self._restore(data, inspected, password, True)
                except Exception as error:
                    if self.job.get('state')=='applying':
                        self.job.update(phase='recovery_failed',active=True,message='Retour incomplet : accès bloqués. Corrigez le stockage puis réessayez le retour.')
                    else:
                        message = str(error) if isinstance(error, IncompatibleHermesAccess) else 'Restauration refusée ou interrompue ; état précédent conservé ou récupéré.'
                        self.job.update(state='failed',active=False,finished=time.time(),message=message)
                    write_json(self.controller.home/'securite'/'restauration.json',self.job)
                finally:
                    backups.release_extraction(digest)
                    self.lock.release()
            self.thread=threading.Thread(target=worker,daemon=True,name='fred-restore');self.thread.start()
            return self.status()
        except Exception:
            if inspected is not None:backups.release_extraction(inspected['summary'].get('sha256'))
            self.lock.release();raise

    def restore_sync(self, data, guided=False, *, on_inspected=None):
        if not self.lock.acquire(False):raise ValueError('Une restauration est déjà en cours.')
        inspected = None
        backups = self.controller.operations.backups
        try:
            c=self.controller
            if not guided and (c.processes() or c.supervisor(c.current_run()) or c.remote.metadata()['enabled']):
                raise ValueError('Arrêter le modèle et désactiver WireGuard avant la restauration.')
            inspected=backups.inspect(data)
            password=backups.resolve_password(data.get('password'))
            validate_package(c,inspected['package'],streamed=inspected.get('format')==3)
            if on_inspected is not None:
                on_inspected(inspected['summary'])
            self.job={'id':secrets.token_hex(12),'state':'preparing','active':True,'started':time.time(),'message':'Préparation de la restauration.'}
            return self._restore(data,inspected,password,guided)
        except Exception:
            if self.job.get('state')=='preparing':
                self.job.update(state='failed',active=False,finished=time.time(),message='Restauration refusée avant modification ; état précédent conservé.')
                write_json(self.controller.home/'securite'/'restauration.json',self.job)
            elif self.job.get('state')=='applying':
                self.job.update(phase='recovery_failed',active=True,message='Retour incomplet : accès bloqués. Corrigez le stockage puis réessayez le retour.')
                write_json(self.controller.home/'securite'/'restauration.json',self.job)
            if inspected is not None:backups.release_extraction(inspected['summary'].get('sha256'))
            raise
        finally:self.lock.release()

    def _restore(self, data, inspected, password, guided):
        c=self.controller
        if inspected.get('format')==3 or c.operations.backups._use_v3():
            return self._restore_streamed(data, inspected, password, guided)
        # Prevent backup workers and restores from collecting mixed generations.
        from kiara_shared.file_lock import locked
        from conversation_media_backup import STORES, restore as restore_media
        with c.operations.backups.exclusive(), locked(c.home / 'conversation-images.worker'):
            import shutil
            if shutil.disk_usage(c.home).free < len(json.dumps(inspected['package']).encode())*3+16*1024*1024:
                raise ValueError('Espace disque insuffisant pour la restauration et son point de retour.')
            current_access=read_json(c.remote.path,{})
            from server_state import installation_id
            archive_origin=inspected.get('security',{}).get('installation_id')
            current_id=installation_id(c.home)
            files=inspected['package']['files']
            if archive_origin:trusted_registry=archive_origin==current_id
            else:
                archived_records={r['id']:r for r in files.get('acces-distants.json',{}).get('clients',[])}
                from device_fingerprints import DeviceFingerprints
                portable_access=DeviceFingerprints(current_access).portable()
                current_records=portable_access.get('clients',[])+portable_access.get('deleted_clients',[])
                trusted_registry=bool(files.get('wireguard.json',{}).get('public_key') and files['wireguard.json']['public_key']==c.wireguard.settings().get('public_key') and any(r['id'] in archived_records and r['hash']==archived_records[r['id']]['hash'] for r in current_records))
            with c.lock:
                c.remote.maintenance=True;c.remote.workspace.maintenance=True
                c.operations.desired=False
            workspace=c.remote.workspace
            restart_reminders=bool(workspace.thread and workspace.thread.is_alive())
            valid_callback=workspace.valid
            self.callbacks=(valid_callback,) if restart_reminders else None
            journal=c.home/'securite'/'restauration.json'
            staging=c.home/'securite'/'retour-restauration.dpapi'
            private_directory(journal.parent)
            hermes_token = None
            from personal_files_backup import PersonalFilesBackup
            personal=files.get('personal_files')
            personal_bridge=PersonalFilesBackup(c)
            personal_plan=None
            personal_completed=False
            try:
                hermes_token = c.operations.hermes_quiesce(restoring=True)
                for record in c.remote.metadata()['clients']:
                    c.remote.scheduler.cancel(record['id'])
                workspace.shutdown()
                c.voice.close()
                if guided:
                    c.wireguard.deactivate()
                    c.stop()
                if c.processes() or c.supervisor(c.current_run()) or c.remote.metadata()['enabled']:
                    raise ValueError('Le modèle et les accès doivent être arrêtés avant restauration.')
                with c.lock,c.wireguard.lock,c.remote.lock,workspace.lock:
                    original_workspace=base64.b64decode(workspace.backup())
                    originals={name:base64.b64encode((c.home/name).read_bytes()).decode() if (c.home/name).is_file() else None for name in allowed_paths(c.home) if name != 'hermes-fred' and name not in {entry[0] for entry in STORES.values()}}
                    originals['espaces-prives/espaces.sqlite3']=base64.b64encode(original_workspace).decode()
                    if 'conversation_media' in files:
                        import sqlite3
                        from contextlib import closing
                        for name, *_ in STORES.values():
                            path = c.home / name
                            originals[name] = None
                            if path.exists():
                                with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as src, closing(sqlite3.connect(':memory:')) as snapshot:
                                    src.backup(snapshot)
                                    originals[name] = base64.b64encode(snapshot.serialize()).decode()
                    from operations import registered_profile_ids
                    original_owners = registered_profile_ids({'acces-distants.json': read_json(c.remote.path)})
                    original_hermes = c.operations.hermes_export(original_owners)
                    if original_hermes is not None and 'hermes' not in files and 'acces-distants.json' in files:
                        restored_owners = registered_profile_ids(files)
                        if original_owners - restored_owners:
                            from hermes_backup import HermesBackup
                            try:
                                HermesBackup(c.home / 'hermes-fred').validate(original_hermes, restored_owners)
                            except ValueError as error:
                                raise IncompatibleHermesAccess('Des accès liés aux données Hermes actuelles manquent dans cette sauvegarde. Choisissez une autre sauvegarde.') from error
                    if 'hermes' in files:
                        originals['hermes-fred'] = base64.b64encode(json.dumps(original_hermes).encode()).decode() if original_hermes is not None else None
                    atomic(staging,protect(json.dumps(originals).encode()))
                    del originals, original_workspace, original_hermes
                    self.job.update(state='applying',phase='restore',message='Restauration des données ; accès fermés.')
                    write_json(journal,self.job)
                    # Reuse validation and the portable return archive without
                    # re-encoding/encrypting/decrypting the accepted package.
                    result=c.operations._restore_legacy({'password':password}, package=inspected['package'])
                    # Prepare only after the return archive captured the prior
                    # personal state; backup_snapshot resolves stale plans.
                    if personal is not None:
                        personal_plan=personal_bridge.prepare(personal, registered_profile_ids(files))
                    if 'conversation_media' in files:
                        restore_media(c.home, files['conversation_media'], registered_profile_ids(files))
                    extras=inspected.get('extras',{})
                    # Only explicitly supported configuration; never restore journals or DPAPI automation credentials.
                    for name,value in extras.items():
                        if name in ('derniers-reglages-valides.json','appareils-activite.json'):write_json(c.home/name,value)
                    if 'appareils-activite.json' in extras:c.remote.activity=extras['appareils-activite.json']
                    if 'sauvegardes-planification.json' in extras:
                        schedule=extras['sauvegardes-planification.json']
                        c.operations.backups.configure({**{key:schedule[key] for key in ('time','frequency','weekday','retention') if key in schedule},'enabled':False})
                    security=inspected.get('security',{})
                    if 'revocations.json' in security:c.remote.revocations.merge(security['revocations.json'])
                    if not trusted_registry:
                        access=read_json(c.remote.path)
                        for record in access['clients']:record['suspended']=True
                        write_json(c.remote.path,access)
                    if hasattr(c.operations.backups,'register_legacy'):
                        c.operations.backups.register_legacy(result['rollback'],password=password)
                    from server_state import new_generation
                    new_generation(c.home)
                    if personal_plan is not None:
                        personal_bridge.apply(personal_plan)
                    c.base=read_json(c.base_path)
                    c.operations.desired=False
                    self.job.update(state='completed',phase='complete',active=False,finished=time.time(),result=result,
                                    message='Restauration vérifiée. Accès distant désactivé ; reprise explicite des clients requise.')
                    write_json(journal,self.job)
                    personal_completed=True
                    if personal_plan is not None:
                        # The global journal now proves the commit. If finalizing
                        # is interrupted, the service finishes it at next start.
                        try:personal_bridge.commit(personal_plan)
                        except Exception:pass
                        else:personal_plan=None
                    return result
            except BaseException:
                personal_failure=None
                if personal_plan is not None and not personal_completed:
                    try:personal_bridge.cancel(personal_plan)
                    except Exception as error:personal_failure=error
                if self.job.get('state')=='applying':
                    recover(c.home)
                    self.job=read_json(journal)
                    c.base=read_json(c.base_path)
                    c.operations.backups.data=read_json(c.operations.backups.path)
                    c.remote.activity=read_json(c.remote.activity_path,{})
                c.operations.desired=False
                if personal_failure is not None:
                    raise RuntimeError('Retour des fichiers personnels incomplet ; accès fermés, vérifier le service avant reprise.') from personal_failure
                raise
            finally:
                hermes_token = hermes_token or c.operations.hermes_pause
                if self.job.get('state')!='applying':c.remote.maintenance=False;workspace.maintenance=False
                if restart_reminders and not self.job.get('state')=='applying':workspace.start(valid_callback)
                if self.job.get('state') != 'applying':
                    c.operations.hermes_resume(hermes_token, restored=bool(hermes_token and hermes_token['restoring']) or self.job.get('state') in ('completed', 'recovered'))
                else:
                    # Retain the closed facade and admission block until durable recovery succeeds.
                    self.hermes_token = hermes_token
                    c.operations.hermes_release_closed(hermes_token)

    def _restore_streamed(self, data, inspected, password, guided):
        """Transactional restoration of a file-backed (v3) bundle."""
        c = self.controller
        from kiara_shared.file_lock import locked
        from conversation_media_backup import STORES
        from operations import registered_profile_ids
        backups = c.operations.backups
        files = inspected['package']['files']
        digest = inspected['summary'].get('sha256')
        work = None
        try:
            if not isinstance(files.get('workspace'), Path):
                work = backups._new_staging('legacy')
                _materialize_legacy_package(inspected, work)
            with backups.exclusive(), locked(c.home / 'conversation-images.worker'):
                import shutil
                # The rollback needs a plaintext capture plus its one-third
                # larger wire archive; the restored state must also fit.
                volume = backups._stream_volume()
                archive_size = inspected['summary'].get('size') or 0
                needed = max(volume * 7 // 3, archive_size * 3 // 4) + 1024 * 1024 * 1024
                if shutil.disk_usage(c.home).free < needed:
                    raise ValueError('Espace disque insuffisant pour la restauration et son point de retour.')
                current_access = read_json(c.remote.path, {})
                from server_state import installation_id
                archive_origin = inspected.get('security', {}).get('installation_id')
                current_id = installation_id(c.home)
                if archive_origin:
                    trusted_registry = archive_origin == current_id
                else:
                    archived_records = {r['id']: r for r in files.get('acces-distants.json', {}).get('clients', [])}
                    from device_fingerprints import DeviceFingerprints
                    portable_access = DeviceFingerprints(current_access).portable()
                    current_records = portable_access.get('clients', []) + portable_access.get('deleted_clients', [])
                    trusted_registry = bool(
                        files.get('wireguard.json', {}).get('public_key')
                        and files['wireguard.json']['public_key'] == c.wireguard.settings().get('public_key')
                        and any(r['id'] in archived_records and r['hash'] == archived_records[r['id']]['hash']
                                for r in current_records))
                with c.lock:
                    c.remote.maintenance = True
                    c.remote.workspace.maintenance = True
                    c.operations.desired = False
                workspace = c.remote.workspace
                restart_reminders = bool(workspace.thread and workspace.thread.is_alive())
                valid_callback = workspace.valid
                self.callbacks = (valid_callback,) if restart_reminders else None
                journal = c.home / 'securite' / 'restauration.json'
                descriptor = c.home / 'securite' / 'retour-restauration.dpapi'
                private_directory(journal.parent)
                hermes_token = None
                from personal_files_backup import PersonalFilesBackup
                personal = files.get('personal_files')
                personal_bridge = PersonalFilesBackup(c)
                personal_plan = None
                personal_completed = False
                owners = registered_profile_ids(files)
                original_owners = registered_profile_ids({'acces-distants.json': read_json(c.remote.path)})
                rollback = None
                try:
                    hermes_token = c.operations.hermes_quiesce(restoring=True)
                    for record in c.remote.metadata()['clients']:
                        c.remote.scheduler.cancel(record['id'])
                    workspace.shutdown()
                    c.voice.close()
                    if guided:
                        c.wireguard.deactivate()
                        c.stop()
                    if c.processes() or c.supervisor(c.current_run()) or c.remote.metadata()['enabled']:
                        raise ValueError('Le modèle et les accès doivent être arrêtés avant restauration.')
                    with c.lock, c.wireguard.lock, c.remote.lock, workspace.lock:
                        # A portable v3 return point with the operator's phrase.
                        rollback = backups.create_rollback(password)
                        # Exact prior bytes (or absence) of the small files, so
                        # an interrupted restore replays them precisely.
                        originals = {}
                        for name in _recovery_paths(c.home):
                            path = c.home / name
                            originals[name] = (base64.b64encode(path.read_bytes()).decode()
                                               if path.is_file() else None)
                        atomic(descriptor, protect(json.dumps({
                            'version': 3, 'format': 3,
                            'v3': {'file': rollback['file'], 'sha256': rollback['sha256'],
                                   'password': rollback['password'],
                                   'owners': sorted(original_owners)},
                            'files': originals}).encode()))
                        del originals
                        self.job.update(state='applying', phase='restore',
                                        message='Restauration des données en flux ; accès fermés.')
                        write_json(journal, self.job)
                        result = c.operations._apply_streamed(inspected, owners)
                        result['rollback'] = rollback['file']
                        if personal is not None:
                            personal_plan = personal_bridge.prepare(personal, owners)
                        extras = inspected.get('extras', {})
                        for name, value in extras.items():
                            if name in ('derniers-reglages-valides.json', 'appareils-activite.json'):
                                write_json(c.home / name, value)
                        if 'appareils-activite.json' in extras:
                            c.remote.activity = extras['appareils-activite.json']
                        if 'sauvegardes-planification.json' in extras:
                            schedule = extras['sauvegardes-planification.json']
                            backups.configure({**{key: schedule[key] for key in ('time', 'frequency', 'weekday', 'retention') if key in schedule}, 'enabled': False})
                        security = inspected.get('security', {})
                        if 'revocations.json' in security:
                            c.remote.revocations.merge(security['revocations.json'])
                        if not trusted_registry:
                            access = read_json(c.remote.path)
                            for record in access['clients']:
                                record['suspended'] = True
                            write_json(c.remote.path, access)
                        from server_state import new_generation
                        new_generation(c.home)
                        if personal_plan is not None:
                            personal_bridge.apply(personal_plan)
                        c.base = read_json(c.base_path)
                        c.operations.desired = False
                        self.job.update(state='completed', phase='complete', active=False,
                                        finished=time.time(), result=result,
                                        message='Restauration vérifiée. Accès distant désactivé ; reprise explicite des clients requise.')
                        write_json(journal, self.job)
                        personal_completed = True
                        descriptor.unlink(missing_ok=True)
                        try:
                            backups.register_rollback(rollback)
                        except Exception:
                            pass
                        if personal_plan is not None:
                            try: personal_bridge.commit(personal_plan)
                            except Exception: pass
                            else: personal_plan = None
                        return result
                except BaseException:
                    personal_failure = None
                    if personal_plan is not None and not personal_completed:
                        try: personal_bridge.cancel(personal_plan)
                        except Exception as error: personal_failure = error
                    if self.job.get('state') == 'applying':
                        recover(c.home)
                        self.job = read_json(journal)
                        c.base = read_json(c.base_path)
                        backups.data = read_json(backups.path)
                        c.remote.activity = read_json(c.remote.activity_path, {})
                    c.operations.desired = False
                    if personal_failure is not None:
                        raise RuntimeError('Retour des fichiers personnels incomplet ; accès fermés, vérifier le service avant reprise.') from personal_failure
                    raise
                finally:
                    hermes_token = hermes_token or c.operations.hermes_pause
                    if self.job.get('state') != 'applying':
                        c.remote.maintenance = False
                        workspace.maintenance = False
                    if restart_reminders and self.job.get('state') != 'applying':
                        workspace.start(valid_callback)
                    if self.job.get('state') != 'applying':
                        c.operations.hermes_resume(hermes_token, restored=bool(hermes_token and hermes_token['restoring']) or self.job.get('state') in ('completed', 'recovered'))
                    else:
                        self.hermes_token = hermes_token
                        c.operations.hermes_release_closed(hermes_token)
        finally:
            backups.release_extraction(digest)
            if work is not None:
                backups._cleanup_staging(work)

    def recover_now(self):
        c=self.controller
        if not self.lock.acquire(False):raise ValueError('Une restauration est déjà en cours.')
        try:
            with c.operations.backups.exclusive():
                self.job=recover(c.home) or {}
                if self.job.get('state')=='recovered':
                    c.base=read_json(c.base_path);c.operations.backups.data=read_json(c.operations.backups.path)
                    c.remote.activity=read_json(c.remote.activity_path,{})
                    c.remote.maintenance=False;c.remote.workspace.maintenance=False
                    if self.callbacks and self.callbacks[0]:c.remote.workspace.start(*self.callbacks)
                    c.operations.hermes_resume(getattr(self, 'hermes_token', None), restored=True)
                    self.hermes_token = None
                    from personal_files_backup import PersonalFilesBackup
                    PersonalFilesBackup(c).recover_pending()
                return self.status()
        finally:self.lock.release()
