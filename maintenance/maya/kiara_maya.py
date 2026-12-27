"""Autonomous supervisor for the Maya-L engine (login or on demand).

Runs under E:/Maya/.venv/Scripts/pythonw.exe and mirrors the contracts of
lanceur/runtime.py: it owns one hidden ``serve.server`` process, publishes an
atomic state.json for its run directory and the atomic session.json pointer
the Kiara launcher reads, protects the free-RAM floor and validates the model
before declaring the engine ready.

It changes nothing when the console is not up, when the engine port is busy,
when the console queue has work, or when the console reports a running model.
A failed startup stops only this supervisor's own tree, restores the previous
session pointer, and asks the console to start the Qwen profile instead (only
when port 8080 is free). An intentional stop is never followed by a relaunch.
"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import psutil

PYTHON = Path(r'E:\Maya\.venv\Scripts\python.exe')
ENGINE_CWD = Path(r'E:\Maya')
LAUNCHER_HOME = Path(r'D:\Kiara\donnees-lanceur')
RUN_DIR = LAUNCHER_HOME / 'maya-l'
CONFIG_PATH = RUN_DIR / 'maya.json'
STATE_PATH = RUN_DIR / 'state.json'
POINTER_PATH = LAUNCHER_HOME / 'session.json'
PROFILE_PATH = RUN_DIR / 'experts.nc_eprof'
HOST = '127.0.0.1'
PORT = 8080
CONSOLE = 'http://127.0.0.1:8765'
CONSOLE_WAIT_SECONDS = 180
LOAD_DEADLINE_SECONDS = 90 * 60
MIN_FREE_RAM_GIB = 6.0
MUTEX_NAME = r'Local\KiaraMayaLSupervisor-8080'
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def read_json(path, fallback=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return copy.deepcopy(fallback)


def write_json(path, value):
    """Atomic JSON write, same contract as lanceur/core.py."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        deadline = time.monotonic() + 2
        while True:
            try:
                os.replace(name, path)
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.05)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def identity(process):
    return {'pid': process.pid, 'created': process.create_time()}


def stop_own_tree(server):
    """Stop an explicit process identity and its descendants, never by name."""
    if server is None:
        return
    try:
        if not server.is_running():
            return
    except psutil.Error:
        return
    victims = {}
    try:
        for child in server.children(recursive=True):
            victims[child.pid] = child
        victims[server.pid] = server
    except psutil.Error:
        victims[server.pid] = server
    alive = []
    for process in reversed(list(victims.values())):
        try:
            process.terminate()
            alive.append(process)
        except psutil.NoSuchProcess:
            pass
        except psutil.Error:
            pass
    if alive:
        try:
            psutil.wait_procs(alive, timeout=12)
        except psutil.Error:
            pass


def local_opener():
    # Localhost calls must never inherit an HTTP proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_json(url, timeout=2):
    try:
        with local_opener().open(url, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None


def get_text(url, timeout=2):
    try:
        with local_opener().open(url, timeout=timeout) as response:
            return response.read().decode('utf-8', errors='replace')
    except (OSError, ValueError):
        return None


def post_json(url, payload, headers=None, timeout=10):
    data = json.dumps(payload, ensure_ascii=False).encode()
    request = urllib.request.Request(url, data=data, method='POST', headers={'Content-Type': 'application/json', **(headers or {})})
    with local_opener().open(request, timeout=timeout) as response:
        return response.status, json.load(response)


def load_console_client():
    """Charge ``console_client.py`` authentifié : copie déployée puis sources.

    Le superviseur installé dispose d'une copie à côté de lui ; en sources, on
    lit le client canonique de ``lanceur``. Seule une version exposant
    ``console_json`` est retenue.
    """
    candidates = [
        Path(__file__).with_name('console_client.py'),
        Path(__file__).resolve().parents[2] / 'lanceur' / 'console_client.py',
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location('kiara_console_client_maya', candidate)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (Exception, SystemExit):
            continue
        reader = getattr(module, 'console_json', None)
        if callable(reader):
            return reader
    return None


console_json = load_console_client()


def console_state():
    """État de la console via une session authentifiée ; panne vaut indisponible."""
    if console_json is None:
        return None
    try:
        return console_json(CONSOLE)
    except (OSError, ValueError):
        return None


def wait_console():
    deadline = time.monotonic() + CONSOLE_WAIT_SECONDS
    while time.monotonic() < deadline:
        state = console_state()
        if isinstance(state, dict):
            return state
        time.sleep(1)
    return None


def port_available(host, port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name == 'nt':
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind((host, port))
        return True
    except OSError:
        return False


def queue_busy(state):
    queue = state.get('queue') if isinstance(state.get('queue'), dict) else {}
    for field in ('active', 'waiting'):
        try:
            if int(queue.get(field) or 0) > 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def console_busy(state):
    return (bool(state.get('running')) or state.get('status') in ('chargement', 'validation_cuda')
            or queue_busy(state))


def model_active(state):
    return bool(state.get('running')) or state.get('status') in ('chargement', 'validation_cuda')


def wait_queue_free(state):
    """Wait up to 180 s for a busy queue; an already active model is not waited on."""
    deadline = time.monotonic() + CONSOLE_WAIT_SECONDS
    while isinstance(state, dict) and console_busy(state):
        if model_active(state) or time.monotonic() >= deadline:
            return state
        time.sleep(2)
        state = console_state()
    return state


def engine_ready(health, model_name=''):
    if not isinstance(health, dict):
        return False
    if health.get('loaded') is not True:
        return False
    if str(health.get('service') or '').lower() != 'maya':
        return False
    if not model_name or health.get('model') != model_name:
        return False
    return True


def engine_health(api_key='', timeout=2):
    host = '127.0.0.1' if HOST == '0.0.0.0' else HOST
    request = urllib.request.Request(f'http://{host}:{PORT}/health')
    if api_key:
        request.add_header('Authorization', 'Bearer ' + api_key)
    try:
        with local_opener().open(request, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


def validate_chat(config):
    host = '127.0.0.1' if HOST == '0.0.0.0' else HOST
    headers = {'Content-Type': 'application/json'}
    if config.get('api_key'):
        headers['Authorization'] = 'Bearer ' + config['api_key']
    payload = {
        'model': config.get('model_name', 'maya-l'),
        'messages': [{'role': 'user', 'content': 'Réponds seulement : bonjour.'}],
        'max_tokens': 64,
        'temperature': 0,
        'seed': 42,
        'chat_template_kwargs': {'enable_thinking': False},
    }
    request = urllib.request.Request(f'http://{host}:{PORT}/v1/chat/completions', data=json.dumps(payload).encode(), headers=headers)
    with local_opener().open(request, timeout=300) as response:
        answer = json.load(response)
    usage = answer.get('usage') if isinstance(answer.get('usage'), dict) else {}
    if not answer.get('choices') or (usage.get('completion_tokens') or 0) < 1:
        raise RuntimeError('La validation Maya n’a pas produit de réponse.')
    return {'completion_tokens': usage.get('completion_tokens')}


def acquire_instance_lock():
    """One supervisor per Windows session; the named mutex dies with the process."""
    if os.name != 'nt':
        return object()
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return handle


def save_session(directory, worker):
    write_json(POINTER_PATH, {'directory': str(directory), 'worker': worker})


def restore_pointer(previous):
    if previous is None:
        try:
            POINTER_PATH.unlink()
        except OSError:
            pass
        return
    write_json(POINTER_PATH, previous)


def read_pointer():
    try:
        return json.loads(POINTER_PATH.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None


def launch_fallback_qwen(state):
    """Ask the Kiara console for the Qwen profile; only when port 8080 is free."""
    if not port_available(HOST, PORT):
        state['fallback'] = {'status': 'port_occupe'}
        return
    html = get_text(CONSOLE + '/', timeout=4)
    match = None
    if html:
        match = (re.search(r'<meta[^>]*name="launcher-token"[^>]*content="([^"]+)"', html)
                 or re.search(r'<meta[^>]*content="([^"]+)"[^>]*name="launcher-token"', html))
    settings = get_json(CONSOLE + '/api/settings', timeout=4)
    if not match or not isinstance(settings, dict):
        state['fallback'] = {'status': 'console_indisponible'}
        return
    try:
        code, body = post_json(CONSOLE + '/api/start', settings,
                               {'X-Launcher-Token': match.group(1),
                                'Origin': CONSOLE})
        state['fallback'] = {'status': 'demande', 'code': code, 'reponse': body}
    except urllib.error.HTTPError as error:
        try:
            body = json.loads(error.read().decode('utf-8', errors='replace'))
        except (OSError, ValueError):
            body = {}
        state['fallback'] = {'status': 'refus', 'code': error.code, 'reponse': body}
    except (OSError, ValueError) as error:
        state['fallback'] = {'status': 'erreur', 'error': str(error)}


def supervise():
    state = {
        'status': 'chargement',
        'started': dt.datetime.now().astimezone().isoformat(),
        'started_epoch': time.time(),
        'engine': 'maya',
        'config_path': str(CONFIG_PATH),
        'host': HOST, 'port': PORT, 'min_free_ram_gib': MIN_FREE_RAM_GIB,
        'model': '',
        'supervisor': identity(psutil.Process()),
    }

    def save():
        write_json(STATE_PATH, state)

    config = read_json(CONFIG_PATH)
    if not isinstance(config, dict):
        state.update(status='erreur', error='Configuration Maya illisible.')
        save()
        return state
    state['model'] = config.get('model_name', '')
    state['supervisor'] = identity(psutil.Process())
    save()

    previous_pointer = read_pointer()
    published = False
    server = None
    startup_failure = False
    ram_guard = False
    failure = None

    def stop_and_mark(error, *, allow_fallback=True):
        nonlocal startup_failure, failure
        state.update(status='erreur', error=str(error))
        save()
        stop_own_tree(server)
        startup_failure = allow_fallback
        failure = error

    try:
        server_env = os.environ.copy()
        engine_env = config.get('env') if isinstance(config.get('env'), dict) else {}
        server_env.update({str(key): str(value) for key, value in engine_env.items()})
        server_env['MAYA_NC_PROFILE'] = str(PROFILE_PATH)
        command = [str(PYTHON), '-E', '-s', '-B', '-u', str(Path(__file__).with_name('kiara_server.py')),
                   'serve.server', '--engine', 'maya',
                   '--config', str(CONFIG_PATH), '--host', HOST, '--port', str(PORT)]
        save_session(RUN_DIR, state['supervisor'])
        published = True
        with (RUN_DIR / 'server.stdout.log').open('wb') as stdout, \
                (RUN_DIR / 'server.stderr.log').open('wb') as stderr:
            server = psutil.Popen(command, cwd=str(ENGINE_CWD), env=server_env,
                                  stdout=stdout, stderr=stderr, creationflags=HIDDEN)
        try:
            state['server'] = identity(server)
        except psutil.Error:
            state['server'] = {'pid': server.pid, 'created': None}
        save()

        deadline = time.monotonic() + LOAD_DEADLINE_SECONDS
        low_since = None
        while time.monotonic() < deadline:
            code = server.poll()
            if code is not None:
                if code != 0:
                    raise RuntimeError('Le moteur Maya a quitté pendant le chargement ; consulter son journal.')
                # A clean exit during loading is an intentional stop, not a failure.
                state.update(status='arrete', stopped_epoch=time.time())
                save()
                return state
            free = psutil.virtual_memory().available / 2 ** 30
            state['available_ram_gib'] = round(free, 2)
            if free < MIN_FREE_RAM_GIB:
                if low_since is None:
                    low_since = time.monotonic()
                if time.monotonic() - low_since >= 8:
                    ram_guard = True
                    raise RuntimeError(
                        f'Protection RAM : moins de {MIN_FREE_RAM_GIB:g} Go disponibles pendant le chargement. '
                        'Le modèle est arrêté.')
            else:
                low_since = None
            if engine_ready(engine_health(config.get('api_key', '')), config.get('model_name', '')):
                state['loaded_seconds'] = round(time.time() - state['started_epoch'], 1)
                break
            save()
            time.sleep(2)
        else:
            raise RuntimeError('Le chargement n’est pas terminé après 90 minutes.')

        state['status'] = 'validation_cuda'
        save()
        state['validation'] = validate_chat(config)
        state.update(status='pret', ready_seconds=round(time.time() - state['started_epoch'], 1))
        save()

        server.wait()
        state.update(status='arrete', stopped_epoch=time.time())
        save()
    except Exception as error:  # noqa: BLE001 - the supervisor must always publish its state
        stop_and_mark(error, allow_fallback=not ram_guard)
    finally:
        if server is not None and server.poll() is None:
            stop_own_tree(server)
        if startup_failure and failure is not None:
            # Release this run so the console can start Qwen, then only keep
            # the released pointer if the console accepted the request.
            if published:
                write_json(POINTER_PATH, {})
            launch_fallback_qwen(state)
            save()
            if state.get('fallback', {}).get('code') != 200 and published:
                restore_pointer(previous_pointer)
        elif failure is not None and published:
            # RAM protection or another startup abort without fallback.
            restore_pointer(previous_pointer)
    return state


def main():
    lock = acquire_instance_lock()
    if lock is None:
        return 0
    config = read_json(CONFIG_PATH)
    missing_engine = not ENGINE_CWD.is_dir() or not PYTHON.is_file()
    invalid_config = not isinstance(config, dict) or not config.get('model_name')
    if missing_engine or invalid_config:
        # No usable Maya engine: hand over to Qwen once the console is up and free.
        state = wait_console()
        if not isinstance(state, dict) or console_busy(state):
            return 0
        launch_fallback_qwen({})
        return 0
    state = wait_console()
    if state is None:
        return 0
    state = wait_queue_free(state)
    if not isinstance(state, dict) or console_busy(state):
        return 0
    if not port_available(HOST, PORT):
        return 0
    supervise()
    return 0


if __name__ == '__main__':
    sys.exit(main())
