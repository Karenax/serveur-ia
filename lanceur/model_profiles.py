"""Switch between the prepared Strata profiles without restarting the console."""

import logging
import threading
import time
from pathlib import Path

from core import defaults_from_config, read_json, validate, write_json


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
        self.job = {'phase': 'idle'}

    @property
    def busy(self):
        return self.job['phase'] in ('loading', 'restoring')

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
        if basalt:
            profiles.append({'id': BASALT, 'label': BASALT_LABEL})
            current = BASALT
        return {'profiles': profiles, 'current': current, **self.job}

    def _apply(self, data):
        home = self.console.home
        write_json(home / JOURNAL, data)
        recover_profile(home)
        self.console.base = data['base-strata.json']

    def select(self, key):
        console = self.console
        if key == BASALT:
            raise ValueError('Ce modèle est chargé par son superviseur externe.')
        if not isinstance(key, str) or key not in LABELS:
            raise ValueError('Profil de modèle inconnu.')
        run = console.current_run()
        if self.busy or (run.get('status') in ('chargement', 'validation_cuda') and console.supervisor(run)):
            raise ValueError('Un modèle est déjà en cours de chargement.')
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
            queue = remote.scheduler.snapshot()
            if (remote.maintenance or remote.publication.pending() or remote.publication.active or
                remote.active or remote.agent_active or queue['active'] or queue['waiting']):
                raise ValueError('Kiara traite une demande ou une maintenance. Réessayez ensuite.')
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
