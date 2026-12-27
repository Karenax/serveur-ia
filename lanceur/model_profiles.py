"""Switch between the prepared Strata profiles without restarting the console."""

import logging
import subprocess
import threading
import time
from pathlib import Path

from core import HIDDEN, available_port, defaults_from_config, read_json, validate, write_json


LABELS = {'qwen4': 'Qwen4 AtomicChat', 'flash-next': 'Qwen3.8 Flash Next'}
CONFIG_FILES = ('base-strata.json', 'reglages.json', 'reglages-par-defaut.json',
                'derniers-reglages-valides.json')
JOURNAL = 'application-profil-strata.json'
NETWORK = ('host', 'port', 'api_key', 'cors_origins', 'trusted_origins')
BASALT = 'basalt'
BASALT_MODEL = 'Mistral-5-Nano-Uncensored-Basalt'
BASALT_LABEL = 'M5nano (Basalt)'


def basalt_state(live):
    """Status of the Basalt engine run by its own supervisor, None if not detected."""
    if (not isinstance(live, dict) or live.get('family') != 'nemochonk'
            or live.get('model') != BASALT_MODEL):
        return None
    return 'pret' if live.get('loaded') is True else 'chargement'


def recover_profile(home):
    journal = home / JOURNAL
    if journal.exists():
        payload = read_json(journal)
        if not isinstance(payload, dict) or set(payload) != set(CONFIG_FILES):
            raise ValueError('Impossible de reprendre l’enregistrement du profil Strata.')
        for name in CONFIG_FILES:
            write_json(home / name, payload[name])
        journal.unlink()


class ModelProfiles:
    def __init__(self, controller):
        self.console = controller
        self.basalt_worker = None
        self.job = {'phase': 'idle'}

    @property
    def busy(self):
        return self.job['phase'] in ('loading', 'restoring') or self.basalt_pending()

    def basalt_pending(self):
        worker = self.basalt_worker
        if worker is None:
            return False
        pointer = read_json(self.console.home / 'session.json', {})
        # Windows may run the venv launcher and its Python supervisor under
        # different PIDs. The console verifies the supervisor's creation time.
        if Path(pointer.get('directory') or '') == self.console.home / BASALT:
            run = self.console.current_run()
            if run.get('engine') == BASALT and self.console.supervisor(run):
                self.basalt_worker = None
                return False
        if pointer.get('worker', {}).get('pid') == worker.pid:
            self.basalt_worker = None
            return False
        if worker.poll() is None:
            return True
        self.basalt_worker = None
        self.console.last_error = 'M5nano a quitté le démarrage. Vérifiez le journal Basalt et réessayez.'
        return False

    def basalt_config(self):
        directory = self.console.home / BASALT
        config = read_json(directory / 'basalt.json', {})
        if (isinstance(config, dict) and config.get('model_name') == BASALT_MODEL
                and (directory / 'kiara_basalt.py').is_file()):
            return config
        return None

    def start_basalt(self):
        console = self.console
        config = self.basalt_config()
        if not config:
            raise ValueError('Le profil M5nano est indisponible.')
        if console.processes() or console.supervisor(console.current_run()):
            raise ValueError('Arrêtez le moteur actif avant de charger M5nano.')
        if config.get('host') != '127.0.0.1' or config.get('port') != console.settings()['port']:
            raise ValueError('Vérifiez le port local de Basalt dans les réglages du serveur.')
        exe = Path(config.get('exe') or '')
        python = exe.parent.parent / '.venv' / 'Scripts' / 'pythonw.exe'
        script = console.home / BASALT / 'kiara_basalt.py'
        if not all(path.is_file() for path in (exe, python, Path(config.get('model') or ''))):
            raise ValueError('Vérifiez les fichiers de Basalt et le disque du modèle M5nano.')
        remote = console.remote
        with remote.lock:
            self.check_idle(remote)
            available_port(config['host'], config['port'])
            self.basalt_worker = subprocess.Popen(
                [str(python), '-E', '-s', '-B', str(script)], cwd=script.parent,
                creationflags=HIDDEN | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
            console.last_error = ''
            console.operations.desired = False
            self.job = {'phase': 'idle'}
        return self.status()

    @staticmethod
    def check_idle(remote):
        queue = remote.scheduler.snapshot()
        if (remote.maintenance or remote.publication.pending() or remote.publication.active or
                remote.active or remote.agent_active or queue['active'] or queue['waiting']):
            raise ValueError('Kiara traite une demande ou une maintenance. Réessayez ensuite.')

    def path(self, key):
        return self.console.home / 'profils-strata' / key

    def status(self, basalt=None):
        profiles = []
        current = None
        for key, label in LABELS.items():
            path = self.path(key)
            settings = read_json(path / 'reglages.json', {})
            if settings.get('model_name') and (path / 'base-strata.json').is_file():
                profiles.append({'id': key, 'label': label})
                if self.console.base.get('model_name') == settings['model_name']:
                    current = key
        if basalt or self.basalt_config():
            profiles.append({'id': BASALT, 'label': BASALT_LABEL})
            pointer = read_json(self.console.home / 'session.json', {})
            if basalt or Path(pointer.get('directory') or '') == self.console.home / BASALT:
                current = BASALT
        if self.basalt_pending():
            return {'profiles': profiles, 'current': BASALT, 'phase': 'loading', 'target': BASALT}
        return {'profiles': profiles, 'current': current, **self.job}

    def _apply(self, data):
        home = self.console.home
        write_json(home / JOURNAL, data)
        recover_profile(home)
        self.console.base = data['base-strata.json']

    def select(self, key):
        console = self.console
        if not isinstance(key, str) or (key not in LABELS and key != BASALT):
            raise ValueError('Profil de modèle inconnu.')
        run = console.current_run()
        if self.busy or (run.get('status') in ('chargement', 'validation_cuda') and console.supervisor(run)):
            raise ValueError('Un modèle est déjà en cours de chargement.')
        if key == BASALT:
            return self.start_basalt()
        if run.get('engine') == BASALT and (console.processes() or console.supervisor(run)):
            raise ValueError('Arrêtez M5nano avant de changer de moteur.')
        path = self.path(key)
        base = read_json(path / 'base-strata.json', {})
        settings = read_json(path / 'reglages.json', {})
        if not settings.get('model_name') or base.get('model_name') != settings['model_name']:
            raise ValueError('Ce profil de modèle est indisponible.')
        current = console.settings()
        network = {name: current[name] for name in NETWORK}
        base = {**base, **network}
        settings = validate({**settings, **network}, check_paths=True)
        if not Path(base.get('vision', {}).get('exe', '')).is_file() or not Path(base['vision'].get('mmproj', '')).is_file():
            raise ValueError('Les fichiers de lecture des images de ce modèle sont indisponibles.')
        previous = {name: read_json(console.home / name, current) for name in CONFIG_FILES}
        running = bool(console.processes() or console.supervisor(run))
        old_engine = read_json(run.get('config_path', ''), {}) if running else {}
        selected = dict.fromkeys(CONFIG_FILES, settings)
        selected['base-strata.json'] = base
        remote = console.remote
        with remote.lock:
            self.check_idle(remote)
            remote.publication.model_switch = True
        self.job = {'phase': 'loading', 'target': key}
        try:
            threading.Thread(target=self._switch, args=(selected, previous, old_engine, running),
                             daemon=True, name='strata-model-switch').start()
        except Exception:
            remote.publication.model_switch = False
            self.job = {'phase': 'idle'}
            raise
        return self.status()

    def _wait_ready(self, name):
        controller = self.console
        deadline = time.monotonic() + 720
        while time.monotonic() < deadline:
            run = controller.current_run()
            if run.get('status') == 'pret' and run.get('model') == name:
                return
            if run.get('status') == 'erreur' or not controller.supervisor(run):
                raise RuntimeError(run.get('error') or 'Le démarrage du modèle a été interrompu.')
            time.sleep(2)
        raise RuntimeError('Le chargement du modèle a dépassé douze minutes.')

    def _switch(self, selected, previous, old_engine, running):
        console = self.console
        key = self.job['target']
        stopped = False
        try:
            with console.lock:
                if running:
                    console.stop()
                stopped = True
                self._apply(selected)
                console.start(selected['reglages.json'])
                console.operations.desired = False
            self._wait_ready(selected['reglages.json']['model_name'])
            console.operations.desired = True
            self.job = {'phase': 'ready', 'target': key}
        except Exception as error:
            logging.getLogger(__name__).exception('Échec du changement de modèle Strata')
            self.job = {'phase': 'restoring', 'target': key}
            restored = False
            try:
                if stopped:
                    with console.lock:
                        console.stop()
                        self._apply(previous)
                        if running:
                            settings = defaults_from_config(old_engine) if old_engine else previous['reglages.json']
                            console.start(settings, persist=False, base=old_engine or None)
                            console.operations.desired = False
                    if running:
                        self._wait_ready(settings['model_name'])
                        console.operations.desired = True
                        restored = True
                console.last_error = str(error)
            except Exception as rollback_error:
                console.last_error = f'{error} · Retour au modèle précédent : {rollback_error}'
            self.job = {'phase': 'error', 'target': key, 'restored': restored}
        finally:
            with console.remote.lock:
                console.remote.publication.model_switch = False
