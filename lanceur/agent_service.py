"""Own the local Kiara project service and expose it through the Kiara gateway."""

import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from tempfile import TemporaryDirectory
from pathlib import Path
from zipfile import BadZipFile

import psutil

from agent_access import AgentAccess
from agent_gateway import AgentBridge
from core import HIDDEN, ROOT, stop_processes, write_json
from kiara_shared.agent_auth import issue
from kiara_shared.agent_workers import validate_groups
from wg_crypto import private_directory

WEB_FIELDS = {'web_origin', 'web_port'}
DOCUMENT_FIELDS = {
    'document_roots': ('AGENT_DOCUMENT_ROOTS', list),
    'document_write_roots': ('AGENT_DOCUMENT_WRITE_ROOTS', list),
    'document_drive_mappings': ('AGENT_DOCUMENT_DRIVE_MAPPINGS', dict),
    'document_project_root': ('AGENT_DOCUMENT_PROJECT_ROOT', str),
    # Lecture seule, réservée au planificateur serveur des dossiers de projet.
    'folder_scan_roots': ('AGENT_FOLDER_SCAN_ROOTS', list),
}


def project_service_configuration_path(home):
    current = home / 'project-service.json'
    legacy = home / 'agent-service.json'
    return current if current.exists() or not legacy.exists() else legacy


def _read_configuration(path):
    try:
        with path.open(encoding='utf-8-sig') as stream:
            values = json.load(stream)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise ValueError(f'Le fichier {path.name} est illisible.') from error
    if not isinstance(values, dict):
        raise ValueError(f'Vérifiez les champs de {path.name}.')
    return values


def _project_environment(suffix, default=None):
    return os.environ.get(f'KIARA_PROJECT_{suffix}', os.environ.get(f'KIARA_AGENT_{suffix}', default))


def service_configuration(home):
    variables = {'data': 'DATA_DIR', 'python': 'PYTHON', 'speech_python': 'SPEECH_PYTHON',
                 'speech_models': 'SPEECH_MODELS_DIR', 'thunderbird_device': 'THUNDERBIRD_DEVICE',
                 'start_workers': 'START_WORKERS', 'autonomy_enabled': 'AUTONOMY_ENABLED'}
    path = project_service_configuration_path(home)
    values = _read_configuration(path)
    if values is not None and values.keys() - variables.keys() - WEB_FIELDS - DOCUMENT_FIELDS.keys() - {'worker_groups'}:
        raise ValueError(f'Vérifiez les champs de {path.name}.')
    file_settings = values or {}
    settings = {key: _project_environment(suffix) or file_settings.get(key) for key, suffix in variables.items()}
    # Win32_Process.Create ne transmet pas les variables du script de démarrage.
    packaged_python = ROOT / 'toolchain/agent-portable-e47-20261202/python.exe'
    if (values is not None and not _project_environment('PYTHON')
            and (ROOT / 'dependances/kiara-shared/kiara-shared.build-manifest.json').is_file()
            and not (ROOT / '.git').exists() and packaged_python.is_file()):
        settings['python'] = str(packaged_python)
    workers = settings['start_workers']
    if workers in ('0', '1'):
        settings['start_workers'] = workers == '1'
    elif workers is not None and type(workers) is not bool:
        raise ValueError(f'start_workers doit être un booléen dans {path.name} ou 0/1 dans KIARA_PROJECT_START_WORKERS.')
    autonomy_enabled = settings['autonomy_enabled']
    if autonomy_enabled in ('0', '1'):
        settings['autonomy_enabled'] = autonomy_enabled == '1'
    elif autonomy_enabled is not None and type(autonomy_enabled) is not bool:
        raise ValueError(f'autonomy_enabled doit être un booléen dans {path.name} ou 0/1 dans KIARA_PROJECT_AUTONOMY_ENABLED.')
    if autonomy_enabled is None:
        settings.pop('autonomy_enabled')
    document_settings = {}
    for key, (variable, kind) in DOCUMENT_FIELDS.items():
        override = os.environ.get(variable)
        if override is None and key not in file_settings:
            continue
        try:
            value = json.loads(override) if override is not None else file_settings[key]
            if not isinstance(value, kind):
                raise ValueError
            if key == 'document_project_root' and value and not Path(value).is_absolute():
                raise ValueError
            if key == 'folder_scan_roots' and not all(
                    isinstance(entry, str) and entry and Path(entry).is_absolute() for entry in value):
                raise ValueError
        except ValueError as error:
            raise ValueError(f'Configuration documentaire de Kiara invalide pour {key} ({variable}).') from error
        document_settings[variable] = json.dumps(value)
    if values is None and not document_settings and all(value is None for value in settings.values()):
        return None
    for key, value in settings.items():
        if key in ('start_workers', 'thunderbird_device', 'autonomy_enabled'):
            continue
        if value is None and key not in ('data', 'python'):
            continue
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError(f'Indiquez un chemin absolu pour {key} dans {path.name} ou KIARA_PROJECT_{variables[key]}.')
    if document_settings:
        settings['document_settings'] = document_settings
    if 'worker_groups' in file_settings:
        settings['worker_groups'] = validate_groups(file_settings['worker_groups'])
    return settings


def web_configuration(home):
    values = _read_configuration(project_service_configuration_path(home)) or {}
    origin = _project_environment('WEB_ORIGIN', values.get('web_origin'))
    if origin is None or origin == '':
        return None
    if not isinstance(origin, str):
        raise ValueError('Origine HTTPS de Kiara invalide.')
    from agent_web import validate_origin
    validate_origin(origin)
    port = _project_environment('WEB_PORT', values.get('web_port', 8767))
    if isinstance(port, str) and port.isascii() and port.isdecimal():
        port = int(port)
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError('Port local du portail Kiara invalide.')
    return origin, port


def _agent_pythonpath(python):
    agent = str(ROOT / 'agent')
    development = ROOT / '.kiara-dev' / 'lanceur'
    if (ROOT / '.git').exists() and Path(os.environ.get('KIARA_DATA_DIR', development)).resolve() == development:
        return os.pathsep.join((agent, str(ROOT / 'shared')))
    wheelhouse = ROOT / 'dependances/kiara-shared'
    if not os.path.lexists(wheelhouse):
        return os.pathsep.join((agent, str(ROOT / 'shared')))
    try:
        subprocess.run([str(python), '-I', '-B', '-X', 'utf8',
                        str(ROOT / 'maintenance/build_shared_wheel.py'), '--check-installed',
                        '--output', str(wheelhouse)], cwd=ROOT, stdin=subprocess.DEVNULL,
                       capture_output=True, encoding='utf-8', check=True, timeout=30, creationflags=HIDDEN)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError('Service Projets : la wheel kiara-shared installée ne correspond pas au paquet vérifié.') from error
    return agent


class AgentService:
    def __init__(self, store, data, python, *, inference_port=None, speech_python=None, speech_models=None,
                 start_workers=None, thunderbird_device=None,
                 document_settings=None, worker_groups=None, autonomy_enabled=None):
        self.store = store
        self.data = Path(data).resolve()
        self.python = Path(python).resolve()
        if inference_port is not None and (type(inference_port) is not int or not 1 <= inference_port <= 65535):
            raise ValueError('Port d’inférence du service Projets invalide')
        self.inference_port = inference_port
        self.speech_python = speech_python or _project_environment('SPEECH_PYTHON')
        self.speech_models = speech_models or _project_environment('SPEECH_MODELS_DIR')
        self.start_workers = start_workers is not False
        self.autonomy_enabled = autonomy_enabled is not False
        self.worker_groups = None if worker_groups is None else tuple(validate_groups(worker_groups))
        self.document_settings = document_settings or {}
        self.thunderbird_device = thunderbird_device or _project_environment('THUNDERBIRD_DEVICE') or None
        if self.thunderbird_device is not None and (
                not isinstance(self.thunderbird_device, str) or not re.fullmatch('[0-9a-f]{16}', self.thunderbird_device)):
            raise ValueError('Identifiant du poste Thunderbird invalide dans la configuration du service Projets.')
        self.inference_token = None
        self.access = AgentAccess(store)
        self.lock = threading.RLock()
        self.process = None
        self.startup_error = ''
        self.restart_timer = None
        self.restart_attempts = 0
        self.healthy_since = 0

    def running(self):
        with self.lock:
            return self.process is not None and self.process.poll() is None and self.store.agent_bridge is not None

    @property
    def document_project_root(self):
        return json.loads(self.document_settings.get('AGENT_DOCUMENT_PROJECT_ROOT', '""'))

    def _archive_tool(self, script, *paths):
        env = {name: value for name, value in os.environ.items() if not name.startswith(('PB_', 'AGENT_'))}
        env['PYTHONPATH'] = _agent_pythonpath(self.python)
        try:
            subprocess.run([str(self.python), '-B', '-c', script, *(str(path) for path in paths)], cwd=ROOT / 'agent',
                           env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           check=True, creationflags=HIDDEN)
        except subprocess.CalledProcessError as error:
            raise ValueError('La sauvegarde ou la restauration des données des projets a échoué.') from error

    def backup_archive(self, target, password):
        from agent_archive import extract_archive, write_archive
        target = Path(target).resolve()
        if target.is_relative_to(self.data) or target.exists():
            raise ValueError('Choisissez une nouvelle archive hors du dossier des données des projets.')
        # Create the encrypted temporary file in the destination so it inherits
        # the destination's Windows ACL.
        pending = target.parent / ('.agent-verification-' + secrets.token_hex(16) + '.tmp')
        pending_created = False
        try:
            with TemporaryDirectory(prefix='agent-backup-', dir=self.data.parent) as folder:
                stage = Path(folder)
                private_directory(stage)
                snapshot = stage / 'snapshot'
                with self.lock:
                    _agent_pythonpath(self.python)
                    client_root = self.document_project_root
                    restart = self.running()
                    if restart:
                        self.stop()
                    try:
                        self._archive_tool(
                            'from pathlib import Path; import sys; from app.services.backup import create_backup; '
                            'out, data, *roots = map(Path, sys.argv[1:]); '
                            'create_backup(out, data / "brain/project_brain.db", data / "erp", data / "storage", '
                            'client_root=roots[0] if roots else None)',
                            snapshot, self.data, *([client_root] if client_root else []))
                    finally:
                        if restart:
                            self.start()
                write_archive(snapshot, pending, password)
                pending_created = True
            # The encrypted snapshot is self-contained. Release the capture
            # directory before creating the decrypted ZIP and its extracted copy.
            with TemporaryDirectory(prefix='agent-verify-', dir=self.data.parent) as folder:
                verification = Path(folder)
                private_directory(verification)
                check = verification / 'verified'
                check.mkdir()
                extract_archive(pending, check, password)
                self._archive_tool('from pathlib import Path; import sys; from app.services.backup import verify_backup; '
                                   'verify_backup(Path(sys.argv[1]))', check)
            pending.rename(target)
            pending_created = False
        finally:
            if pending_created:
                pending.unlink(missing_ok=True)
        return target

    def restore_archive(self, source, parent, password):
        from agent_archive import extract_archive
        parent = Path(parent).resolve(strict=True)
        if parent.is_relative_to(self.data):
            raise ValueError('Choisissez un dossier hors des données des projets en service.')
        with TemporaryDirectory(prefix='agent-restore-', dir=parent) as folder:
            stage = Path(folder)
            private_directory(stage)
            snapshot = stage / 'snapshot'
            snapshot.mkdir()
            try:
                extract_archive(source, snapshot, password)
            except BadZipFile as error:
                raise ValueError('Le contenu de la sauvegarde des projets est illisible.') from error
            recovery = parent / ('agent-restaure-' + secrets.token_hex(8))
            recovery.mkdir()
            destination = recovery / 'data'
            try:
                private_directory(recovery)
                # The native restore records the final absolute path in SQLite.
                self._archive_tool('from pathlib import Path; import sys; from app.services.backup import restore_backup; '
                                   'restore_backup(*map(Path, sys.argv[1:]))', snapshot, destination)
            except Exception:
                if recovery.resolve() == recovery and recovery.parent == parent:
                    shutil.rmtree(recovery)
                raise
        return destination

    def set_thunderbird_device(self, identity):
        if identity is not None and (not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{16}', identity)):
            raise ValueError('Choisissez un poste Kiara actif.')
        with self.lock, self.store.lock:
            if _project_environment('THUNDERBIRD_DEVICE'):
                raise ValueError('Le poste Thunderbird est défini dans la configuration de démarrage.')
            if identity is not None:
                operator = self.access.operator_for(identity)
                if not operator or operator['role'] == 'reader':
                    raise ValueError('Ce poste doit avoir le droit de modifier les projets.')
            home = self.store.home
            path = project_service_configuration_path(home)
            settings = _read_configuration(path) or {}
            if identity is None:
                settings.pop('thunderbird_device', None)
            else:
                settings['thunderbird_device'] = identity
            write_json(path, settings)
            self.thunderbird_device = identity
            if self.store.agent_bridge is not None:
                self.store.agent_bridge.thunderbird_device = identity

    def enable_meetings(self):
        """Enable the meeting workspace from the local launcher administration."""
        with self.lock:
            if not self.running():
                raise ValueError('Démarrez le service Projets avant d’activer les réunions.')
            bridge = self.store.agent_bridge
            operator = {'id': 'kiara-service', 'role': 'owner', 'project_ids': None, 'person_id': None}
            path = '/api/v1/workspace/fusion-settings'
            current = self._admin_request(bridge, operator, path, 'GET')
            if current.get('enabled') is True:
                return
            keys = ('live_transcription_enabled', 'proactive_enabled', 'auto_enhancement_enabled',
                    'mode', 'onboarding_complete')
            if any(key not in current for key in keys):
                raise ValueError('Les réglages Réunions reçus sont incomplets.')
            body = {'enabled': True, **{key: current[key] for key in keys}}
            result = self._admin_request(bridge, operator, path, 'PUT', body)
            if result.get('enabled') is not True:
                raise ValueError('Impossible d’activer les réunions. Vérifiez la configuration du service Projets.')

    def link_project_knowledge(self, project_id):
        if not isinstance(project_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', project_id):
            raise ValueError('Choisissez un projet.')
        with self.lock:
            if not self.running():
                raise ValueError('Démarrez le service Projets avant de relier un projet.')
            bridge = self.store.agent_bridge
            operator = {'id': 'kiara-service', 'role': 'owner', 'project_ids': None, 'person_id': None}
            path = f'/api/v1/projects/{project_id}/brain/ensure'
            result = self._admin_request(bridge, operator, path, 'POST')
            if result.get('linked') is not True or not result.get('brain_project_id'):
                raise ValueError('La liaison du projet n’a pas été confirmée.')

    def _admin_request(self, bridge, operator, path, method, body=None):
        connection = http.client.HTTPConnection('127.0.0.1', bridge.port, timeout=20)
        try:
            headers = {'X-Kiara-Agent-Context': issue(bridge.key, method, path, operator)}
            if body is not None:
                headers['Content-Type'] = 'application/json'
                body = json.dumps(body).encode()
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            limit = 128 * 1024
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError('La réponse du service Projets est trop volumineuse.')
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError('La réponse du service Projets est invalide.')
            if response.status != 200:
                detail = payload.get('detail')
                raise ValueError(detail if isinstance(detail, str) else 'Le service Projets a refusé la commande.')
            return payload
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
            raise ValueError('Le service Projets ne répond pas correctement.') from error
        finally:
            connection.close()

    def management_data(self):
        with self.lock:
            if not self.running():
                raise ValueError('Le service Projets est indisponible.')
            bridge = self.store.agent_bridge
            operator = {'id': 'kiara-service', 'role': 'owner', 'project_ids': None, 'person_id': None}
            results = []
            for path in ('/api/v1/project-catalogue', '/internal/kiara/personal-sessions'):
                connection = http.client.HTTPConnection('127.0.0.1', bridge.port, timeout=10)
                try:
                    connection.request('GET', path, headers={'X-Kiara-Agent-Context': issue(bridge.key, 'GET', path, operator)})
                    response = connection.getresponse()
                    payload = response.read(4 * 1024 * 1024 + 1)
                    if response.status != 200 or len(payload) > 4 * 1024 * 1024:
                        raise ValueError('Impossible de lire le catalogue des projets.')
                    results.append(json.loads(payload))
                except (OSError, http.client.HTTPException, json.JSONDecodeError) as error:
                    raise ValueError('Impossible de lire le catalogue des projets.') from error
                finally:
                    connection.close()
            projects, sessions = results
            if not isinstance(projects, list) or not isinstance(sessions, dict) or not isinstance(sessions.get('sessions'), list):
                raise ValueError('La réponse du catalogue des projets est invalide.')
            return {'projects': [{'id': row['id'], 'code': row['code'], 'title': row['title'], 'status': row['status'],
                                  'knowledge_linked': bool(row.get('brain_project_id'))}
                                 for row in projects], 'sessions': sessions['sessions'],
                    'sessions_truncated': bool(sessions.get('sessions_truncated'))}

    def start(self):
        with self.lock:
            self._cancel_restart()
            self.restart_attempts = 0
            try:
                self._start()
            except (OSError, ValueError, RuntimeError) as error:
                self.startup_error = (str(error) if isinstance(error, (ValueError, RuntimeError))
                                      else 'Le service Projets ne démarre pas. Vérifiez les droits du dossier des données et de l’environnement Python.')
                raise
            self.startup_error = ''

    def preflight(self):
        """Validate the configured service files without starting the project service."""
        for path, label in ((self.python, 'l’interpréteur Python'),
                            (self.data / 'brain/project_brain.db', 'base Brain'),
                            (self.data / 'erp/minipilot.db', 'base MiniPilot')):
            if not path.is_file():
                raise ValueError(f'Service Projets : {label} introuvable. Vérifiez sa configuration.')
        if not (self.data / 'storage').is_dir():
            raise ValueError('Stockage des projets introuvable.')
        if self.document_project_root:
            root = Path(self.document_project_root)
            try:
                if not root.is_dir() or root.resolve(strict=True) != root:
                    raise ValueError('Le dossier client est introuvable ou redirigé.')
            except (OSError, RuntimeError) as error:
                raise ValueError('Le dossier client est inaccessible.') from error
            for setting in ('AGENT_DOCUMENT_ROOTS', 'AGENT_DOCUMENT_WRITE_ROOTS', 'AGENT_FOLDER_SCAN_ROOTS'):
                for value in json.loads(self.document_settings.get(setting, '[]')):
                    shared = Path(os.path.normpath(value))
                    if root.is_relative_to(shared) or shared.is_relative_to(root):
                        raise ValueError('Utilisez des dossiers distincts pour les partages et le dossier client.')
        env = {'PYTHONPATH': _agent_pythonpath(self.python)}
        speech = self.speech_python
        if speech:
            speech_python = Path(speech).resolve()
            if not speech_python.is_file():
                raise ValueError('Environnement Python audio introuvable.')
            env['PB_SPEECH_PYTHON'] = str(speech_python)
        if self.speech_models:
            models = Path(self.speech_models).resolve()
            if not (models / 'models.json').is_file():
                raise ValueError('Configuration des modèles audio introuvable.')
            env['PB_SPEECH_MODELS_DIR'] = str(models)
        meeting_models = _project_environment('MEETING_SPEECH_MODELS_DIR')
        versioned_models = ROOT / 'audio-reunions'
        if not meeting_models and (versioned_models / 'models.json').is_file():
            meeting_models = versioned_models
        if meeting_models:
            models = Path(meeting_models).resolve()
            if not (models / 'models.json').is_file():
                raise ValueError('Configuration des modèles de réunion introuvable.')
            env['PB_MEETING_SPEECH_MODELS_DIR'] = str(models)
        return env

    def _start(self):
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                return
            runtime_env = self.preflight()
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                port = probe.getsockname()[1]
            key = secrets.token_bytes(32)
            env = {name: value for name, value in os.environ.items()
                   if not name.startswith(('PB_', 'AGENT_'))}
            env.update(self.document_settings)
            env['AGENT_PROJECT_FILES_ON_CLIENT'] = '1'
            xproji_root = _project_environment('XPROJI_EXPORT_ROOT')
            if xproji_root:
                if not Path(xproji_root).is_absolute():
                    raise ValueError('Indiquez un chemin absolu dans KIARA_PROJECT_XPROJI_EXPORT_ROOT.')
                env['AGENT_XPROJI_EXPORT_ROOT'] = xproji_root
                env['AGENT_XPROJI_WORKER'] = '1'
            env.update(PB_STORAGE_DIR=str(self.data / 'storage'),
                       MINIPILOT_HOME=str(self.data / 'erp'),
                       PB_DATABASE_URL='sqlite:///' + (self.data / 'brain/project_brain.db').as_posix(),
                       AGENT_KIARA_KEY=key.hex(),
                       AGENT_KIARA_PARENT_PIPE='1')
            env['AGENT_DOCUMENT_JOBS_ENABLED'] = '1'
            if not self.start_workers:
                env['AGENT_START_WORKERS'] = '0'
            if self.worker_groups is not None:
                env['AGENT_WORKER_GROUPS'] = json.dumps(self.worker_groups)
            if not self.autonomy_enabled:
                env['AGENT_PROJECT_AUTONOMY_ENABLED'] = '0'
            inference_token = None
            if self.inference_port is not None:
                inference_token = 'kiara-agent-' + secrets.token_urlsafe(32)
                env['PB_API_KEY'] = inference_token
                env['AGENT_KIARA_INFERENCE_URL'] = f'http://127.0.0.1:{self.inference_port}'
            env.update(runtime_env)
            directory = self.data / 'logs'
            private_directory(directory)
            log = directory / 'service.log'
            if log.exists() and log.stat().st_size >= 4 * 1024 * 1024:
                log.replace(directory / 'service-previous.log')
            with log.open('ab') as stream:
                process = subprocess.Popen([str(self.python), '-m', 'uvicorn', 'app.main:app',
                                            '--host', '127.0.0.1', '--port', str(port),
                                            '--workers', '1', '--no-access-log'],
                                           cwd=ROOT / 'agent', env=env, stdin=subprocess.PIPE,
                                           stdout=stream, stderr=subprocess.STDOUT, creationflags=HIDDEN)
            self.process = process
            if inference_token:
                with self.store.lock:
                    self.store.agent_inference_token = inference_token
                    self.inference_token = inference_token
            operator = {'id': 'kiara-service', 'role': 'owner', 'project_ids': None, 'person_id': None}
            # Imports and migrations can take longer on a busy server; do not
            # kill a healthy process just as its health endpoint becomes ready.
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and process.poll() is None:
                connection = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
                try:
                    token = issue(key, 'GET', '/health', operator)
                    connection.request('GET', '/health', headers={'X-Kiara-Agent-Context': token})
                    response = connection.getresponse()
                    data = json.loads(response.read())
                    if response.status == 200 and data.get('service') == 'agent' and data.get('status') == 'ok':
                        self.store.agent_bridge = AgentBridge(port, key, self.access.operator_for, self.thunderbird_device,
                                                             project_access=self.access)
                        self.healthy_since = time.monotonic()
                        threading.Thread(target=self._watch, args=(process,), daemon=True,
                                         name='kiara-agent-watch').start()
                        return
                except (OSError, ValueError, http.client.HTTPException):
                    pass
                finally:
                    connection.close()
                time.sleep(.2)
            self._stop_child()
            raise RuntimeError('Le service Projets ne répond pas au contrôle de santé.')

    def _watch(self, process):
        """Retire the old credentials before restarting an unexpectedly exited child."""
        code = process.wait()
        with self.lock:
            if self.process is not process:
                return
            self._stop_child()
            self.startup_error = f'Le service Projets s’est arrêté (code {code}).'
            if time.monotonic() - self.healthy_since >= 300:
                self.restart_attempts = 0
            self._schedule_restart()

    def _cancel_restart(self):
        if self.restart_timer is not None:
            self.restart_timer.cancel()
            self.restart_timer = None

    def _schedule_restart(self):
        delays = (2, 5, 15, 30, 60)
        if self.restart_attempts >= len(delays):
            self.startup_error += ' Relancez le service après avoir vérifié son journal.'
            return

        def retry():
            with self.lock:
                if self.restart_timer is not timer:
                    return
                self.restart_timer = None
                try:
                    self._start()
                except (OSError, ValueError, RuntimeError) as error:
                    self.startup_error = f'Échec de la reprise du service Projets ({type(error).__name__}).'
                    self._schedule_restart()
                else:
                    self.startup_error = ''

        timer = threading.Timer(delays[self.restart_attempts], retry)
        timer.daemon = True
        self.restart_attempts += 1
        self.restart_timer = timer
        timer.start()

    def stop(self):
        with self.lock:
            self._cancel_restart()
            self._stop_child()

    def _stop_child(self):
        with self.lock:
            self.store.agent_bridge = None
            with self.store.lock:
                if self.inference_token and self.store.agent_inference_token == self.inference_token:
                    self.store.agent_inference_token = None
                self.inference_token = None
            if self.process is None:
                return
            if self.process.poll() is None:
                # A Windows venv may start the interpreter as a child of
                # python.exe. Stop that child before taking the snapshot.
                try:
                    stop_processes([psutil.Process(self.process.pid)])
                except psutil.NoSuchProcess:
                    pass
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=10)
            if self.process.stdin is not None:
                self.process.stdin.close()
            self.process = None
