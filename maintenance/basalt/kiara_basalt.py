"""Superviseur autonome du moteur Basalt pour Kiara.

Lancé par la tâche utilisateur (ou à la demande) sous le Python de Basalt ou
sous pythonw. Il possède un seul processus ``kiara_server.py serve.server
--config basalt.json``, dans un JobObject Windows (commit privé 95 Gio,
KILL_ON_JOB_CLOSE), publie ``state.json`` et le pointeur ``session.json`` du
lanceur, vérifie le chargement, une génération courte et la santé toutes les
cinq secondes, puis surveille la RAM globale et mesure l'espace libre de C:
à titre informatif.

L'adaptateur est lancé avec ``--await-supervisor`` et attend ``GO`` sur stdin
avant d'importer Basalt. Le processus est affecté au JobObject et son
appartenance est vérifiée avant l'autorisation : aucun moteur ne démarre hors
du garde.

Il ne démarre rien si la console Kiara (8765) n'est pas prête, si sa file
travaille, si le port 8080 est occupé ou si le pointeur appartient à un autre
moteur vivant. Un arrêt demandé (code 0, ou état arrêté écrit de l'extérieur)
n'est jamais suivi d'une relance.

Après un échec de démarrage, une panne inattendue après disponibilité ou une
santé perdue pendant 30 s, il arrête son propre arbre, ferme le job, attend la
libération du port et une console libre, puis démarre le superviseur Maya
installé. Le pointeur reste celui de Basalt pendant ce lancement : Maya le
remplace lui-même. Une protection mémoire ne déclenche jamais ce secours, et
un environnement isolé n'appelle jamais la production.
"""
from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

try:  # Les tests hors production n'ont pas besoin de psutil.
    import psutil
except ImportError:  # pragma: no cover - dépend de l'interpréteur appelant
    psutil = None

BASALT_ROOT = Path(r"E:\Basalt-RTX40\basalt-rtx40-v0.3.18-windows-x64")
BASALT_PYTHON = BASALT_ROOT / ".venv" / "Scripts" / "python.exe"
MAYA_PYTHON = Path(r"E:\Maya\.venv\Scripts\pythonw.exe")
MAYA_SUPERVISOR = Path(r"D:\Kiara\donnees-lanceur\maya-l\kiara_maya.py")
MAYA_HANDOFF = Path(__file__).resolve().with_name("kiara_maya_handoff.py")

HOST = "127.0.0.1"
PORT = 8080
CONSOLE = "http://127.0.0.1:8765"
PROD_HOME = Path(r"D:\Kiara\donnees-lanceur")
PROD_RUN_DIR = PROD_HOME / "basalt"
PROD_POINTER = PROD_HOME / "session.json"

CONSOLE_WAIT_SECONDS = 180
LOAD_DEADLINE_SECONDS = 90 * 60
MIN_FREE_RAM_GIB = 6.0
MAX_USED_RAM_GIB = 175.0
HEALTH_PERIOD_SECONDS = 5
HEALTH_LOST_SECONDS = 30
POINTER_CHANGE_SECONDS = 10
FALLBACK_SETTLE_SECONDS = 3
JOB_COMMIT_GIB = 95.0
AWAIT_FLAG = "--await-supervisor"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

STOPPED_STATUSES = frozenset({
    "arrete", "arret", "arrêt", "arrêté", "arrêtée", "stopped", "stop",
    "stopping", "termine", "terminé", "terminée",
})
FALSE_VALUES = frozenset({"0", "false", "no", "off", "non"})


def settings() -> dict:
    """Chemins et adresses de production, surchargeables pour une recette isolée."""
    home = Path(os.environ.get("KIARA_BASALT_HOME", str(PROD_HOME)))
    run_dir = Path(os.environ.get("KIARA_BASALT_RUN_DIR", str(home / "basalt")))
    config = Path(os.environ.get("KIARA_BASALT_CONFIG", str(run_dir / "basalt.json")))
    pointer = Path(os.environ.get("KIARA_BASALT_POINTER", str(home / "session.json")))
    host = os.environ.get("KIARA_BASALT_HOST", HOST)
    port = int(os.environ.get("KIARA_BASALT_PORT", PORT))
    if host not in ("127.0.0.1", "::1"):
        raise ValueError("Le superviseur Basalt doit écouter en loopback.")
    return {
        "home": home,
        "run_dir": run_dir,
        "config": config,
        "state": run_dir / "state.json",
        "pointer": pointer,
        "console": os.environ.get("KIARA_BASALT_CONSOLE", CONSOLE).rstrip("/"),
        "host": host,
        "port": port,
        "mutex": rf"Local\KiaraBasaltSupervisor-{port}",
    }


def production_defaults(space) -> bool:
    """Vrai si tous les chemins et l'écoute sont ceux de la production."""
    return (
        Path(space["home"]) == PROD_HOME
        and Path(space["run_dir"]) == PROD_RUN_DIR
        and Path(space["pointer"]) == PROD_POINTER
        and space["console"] == CONSOLE
        and space["host"] == HOST
        and space["port"] == PORT
    )


def fallback_permitted(space) -> bool:
    """Le secours ne vise jamais la production depuis un environnement isolé.

    Hors production par défaut, il faut une autorisation explicite
    (``KIARA_BASALT_NO_FALLBACK=0``). La valeur vraie l'interdit partout.
    """
    value = os.environ.get("KIARA_BASALT_NO_FALLBACK")
    if value is not None:
        text = value.strip().lower()
        if text in FALSE_VALUES:
            return True
        if text:
            return False
    return production_defaults(space)


def read_json(path, fallback=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return copy.deepcopy(fallback)


def write_json(path, value):
    """Écriture JSON atomique, même contrat que lanceur/core.py."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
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
    return {"pid": process.pid, "created": process.create_time()}


def same_process(value):
    if psutil is None or not isinstance(value, dict):
        return None
    try:
        process = psutil.Process(int(value["pid"]))
        return process if abs(process.create_time() - float(value["created"])) < .01 \
            and process.is_running() else None
    except (KeyError, TypeError, ValueError, psutil.Error):
        return None


def stop_own_tree(server):
    """Arrête une identité explicite et ses descendants, jamais par nom."""
    if server is None or psutil is None:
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


def load_job_guard():
    """Charge le JobGarde éprouvé de maintenance/maya sans le modifier.

    Une copie exacte de ``guarded_compare.py`` accompagne le superviseur dans
    le dossier installé ; en sources, on lit celui de ``maintenance/maya``.
    """
    candidates = [
        Path(__file__).with_name("guarded_compare.py"),
        Path(__file__).resolve().parents[2] / "maintenance" / "maya" / "guarded_compare.py",
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location("kiara_guarded_compare", candidate)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (Exception, SystemExit):  # garde inutilisable sur ce poste
            continue
        return getattr(module, "JobGarde", None)
    return None


def local_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_console_client():
    """Charge ``console_client.py`` authentifié : copie déployée puis sources.

    Le superviseur installé dispose d'une copie à côté de lui ; en sources, on
    lit le client canonique de ``lanceur``. Seule une version exposant
    ``console_json`` est retenue.
    """
    candidates = [
        Path(__file__).with_name("console_client.py"),
        Path(__file__).resolve().parents[2] / "lanceur" / "console_client.py",
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location("kiara_console_client_basalt", candidate)
        if spec is None or spec.loader is None:
            continue
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except (Exception, SystemExit):
            continue
        reader = getattr(module, "console_json", None)
        if callable(reader):
            return reader
    return None


console_json = load_console_client()


def console_state(base):
    """État de la console via une session authentifiée ; panne vaut indisponible."""
    if console_json is None:
        return None
    try:
        return console_json(base, timeout=2)
    except (OSError, ValueError):
        return None


def port_available(host, port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name == "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind((host, port))
        return True
    except OSError:
        return False


def queue_busy(state):
    queue = state.get("queue") if isinstance(state.get("queue"), dict) else {}
    for field in ("active", "waiting"):
        try:
            if int(queue.get(field) or 0) > 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def console_busy(state):
    return (bool(state.get("running")) or state.get("status") in ("chargement", "validation_cuda")
            or queue_busy(state))


def same_identity(value, expected):
    """Même processus : PID et date de création, jamais le seul PID."""
    if not isinstance(value, dict) or not isinstance(expected, dict):
        return False
    try:
        return (int(value.get("pid")) == int(expected.get("pid"))
                and abs(float(value.get("created")) - float(expected.get("created"))) < .01)
    except (TypeError, ValueError):
        return False


def valid_identity(value):
    try:
        return int(value["pid"]) > 0 and float(value["created"]) >= 0
    except (KeyError, TypeError, ValueError):
        return False


def pointer_owned_by(space, supervisor_identity):
    """Le pointeur publié est celui de ce superviseur Basalt, pas d'un autre."""
    if not valid_identity(supervisor_identity):
        return False
    pointer = read_pointer(space)
    if not isinstance(pointer, dict) or not pointer.get("directory"):
        return False
    if _pointer_dir(pointer) != _run_dir_key(space):
        return False
    return (same_identity(pointer.get("worker"), supervisor_identity)
            or same_identity(pointer.get("supervisor"), supervisor_identity))


def console_health_loaded(space, console=None):
    """Le moteur réellement chargé est-il annoncé ? Une absence vaut non chargé."""
    health = console.get("health") if isinstance(console, dict) else None
    if isinstance(health, dict) and health.get("loaded") is True:
        return True
    config = read_json(space["config"])
    key = config.get("api_key", "") if isinstance(config, dict) else ""
    live = engine_health(f"http://{space['host']}:{space['port']}", key)
    return isinstance(live, dict) and live.get("loaded") is True


def console_free_for_fallback(space, console, supervisor_identity):
    """Console utilisable par le secours, même si ``running`` reste vrai.

    La console de production calcule ``running = bool(servers) or
    bool(supervisor)``. Après arrêt complet de notre arbre, notre pointeur
    encore publié la maintient donc à vrai alors qu'aucun moteur ne tourne.
    Ce cas n'est accepté que si le pointeur est celui de ce superviseur, l'état
    en erreur, aucune santé chargée et la file vide.
    """
    if not isinstance(console, dict):
        return False
    if queue_busy(console):
        return False
    if not console_busy(console):
        return True
    if console.get("status") != "erreur":
        return False
    if not pointer_owned_by(space, supervisor_identity):
        return False
    return not console_health_loaded(space, console)


def wait_console(base, seconds=CONSOLE_WAIT_SECONDS):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = console_state(base)
        if isinstance(state, dict):
            return state
        time.sleep(1)
    return None


def wait_queue_free(base, state, seconds=CONSOLE_WAIT_SECONDS):
    deadline = time.monotonic() + seconds
    while isinstance(state, dict) and console_busy(state):
        if bool(state.get("running")) or state.get("status") in ("chargement", "validation_cuda"):
            return state
        if time.monotonic() >= deadline:
            return state
        time.sleep(2)
        state = console_state(base)
    return state


def engine_ready(health, model_name):
    if not isinstance(health, dict):
        return False
    if health.get("loaded") is not True:
        return False
    if str(health.get("service") or "").lower() != "basalt":
        return False
    return bool(model_name) and health.get("model") == model_name


class HealthWatch:
    """Santé perdue en continu depuis ``seconds`` ; une réponse saine remet à zéro."""

    def __init__(self, seconds=HEALTH_LOST_SECONDS):
        self.seconds = seconds
        self.since = None

    def observe(self, healthy, now=None):
        now = time.monotonic() if now is None else now
        if healthy:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= self.seconds


def engine_health(base, api_key="", timeout=2):
    request = urllib.request.Request(base + "/health")
    if api_key:
        request.add_header("Authorization", "Bearer " + api_key)
    try:
        with local_opener().open(request, timeout=timeout) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


class NativeRecovery:
    """Redémarre une seule fois le moteur natif derrière son serveur encore vivant."""

    def __init__(self):
        self.started = None
        self.thread = None
        self.result = None

    def waiting(self, health, base, config, now):
        if (not isinstance(health, dict) or health.get("service") != "basalt"
                or health.get("model") != config["model_name"] or health.get("loaded") is not False):
            return False
        if self.started is None or now - self.started >= 600:
            if self.thread is not None and self.thread.is_alive():
                return False
            self.started = now
            self.result = "en_cours"

            def probe():
                try:
                    validate_chat(base, config)
                    self.result = "valide"
                except Exception:
                    self.result = "echec"

            self.thread = threading.Thread(target=probe, daemon=True, name="basalt-recharge")
            self.thread.start()
        return self.result == "en_cours" and now - self.started < 120


def validate_chat(base, config):
    """Génération courte, déterministe, avec l'alias du profil."""
    headers = {"Content-Type": "application/json"}
    if config.get("api_key"):
        headers["Authorization"] = "Bearer " + config["api_key"]
    payload = {
        "model": config.get("model_name", ""),
        "messages": [{"role": "user", "content": "Réponds seulement : bonjour."}],
        "max_tokens": 32,
        "temperature": 0,
        "seed": 42,
    }
    request = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(payload).encode(),
                                     headers=headers)
    with local_opener().open(request, timeout=300) as response:
        answer = json.load(response)
    usage = answer.get("usage") if isinstance(answer.get("usage"), dict) else {}
    if not answer.get("choices") or (usage.get("completion_tokens") or 0) < 1:
        raise RuntimeError("La validation Basalt n'a pas produit de réponse.")
    return {"completion_tokens": usage.get("completion_tokens")}


def guard_breached(used_gib=None, free_gib=None, disk_free_gib=None):
    """Protection de la mémoire globale, indépendante du moteur.

    Seuls les deux seuils RAM arrêtent le moteur. ``disk_free_gib`` reste
    accepté pour les appelants existants et n'est qu'une mesure informative :
    même à 0 Gio libres sur C:, aucun arrêt n'est déclenché. Une mesure
    indisponible (psutil absent, C: illisible) n'invalide pas les contrôles RAM.
    """
    if used_gib is not None and used_gib > MAX_USED_RAM_GIB:
        return True
    if free_gib is not None and free_gib < MIN_FREE_RAM_GIB:
        return True
    return False


def machine_guard():
    """Mesures RAM globales et espace libre de C:, ce dernier à titre informatif."""
    if psutil is None:
        return None, None, None
    memory = psutil.virtual_memory()
    used = (memory.total - memory.available) / 2 ** 30
    free = memory.available / 2 ** 30
    try:
        disk = psutil.disk_usage("C:\\").free / 2 ** 30
    except OSError:
        disk = None
    return used, free, disk


def acquire_instance_lock(name):
    """Un superviseur par session Windows ; le mutex nommé meurt avec le processus."""
    if os.name != "nt":
        return object()
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, name)
    if not handle:
        return None
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return None
    return handle


def launch_command(space):
    """Commande du serveur : les littéraux serve.server et --config sont requis par le lanceur."""
    adapter = Path(__file__).with_name("kiara_server.py")
    return [str(BASALT_PYTHON), "-E", "-s", "-B", "-u", str(adapter),
            AWAIT_FLAG, "serve.server", "--config", str(space["config"]),
            "--host", space["host"], "--port", str(space["port"])]


def engine_env(config):
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    values = config.get("env") if isinstance(config.get("env"), dict) else {}
    env.update({str(key): str(value) for key, value in values.items()})
    return env


def read_pointer(space):
    return read_json(space["pointer"])


def _pointer_dir(pointer):
    try:
        return os.path.normcase(str(Path(pointer["directory"]).resolve())) if pointer.get("directory") else ""
    except (KeyError, TypeError, OSError):
        return ""


def _run_dir_key(space):
    return os.path.normcase(str(Path(space["run_dir"]).resolve()))


def pointer_ours(space):
    pointer = read_pointer(space)
    if not isinstance(pointer, dict) or not pointer.get("directory"):
        return True
    return _pointer_dir(pointer) == _run_dir_key(space)


def pointer_conflict(space):
    """Un autre pointeur vivant interdit de le remplacer."""
    pointer = read_pointer(space)
    if not isinstance(pointer, dict) or not pointer.get("directory"):
        return False
    if _pointer_dir(pointer) == _run_dir_key(space):
        return False
    return same_process(pointer.get("worker")) is not None \
        or same_process(pointer.get("supervisor")) is not None


def save_session(space, worker):
    if pointer_conflict(space):
        raise RuntimeError("Le pointeur du lanceur désigne un autre moteur vivant.")
    write_json(space["pointer"], {"directory": str(space["run_dir"]), "worker": worker})


def restore_pointer(space, previous):
    if not pointer_ours(space):
        return False
    if previous is None:
        try:
            Path(space["pointer"]).unlink()
        except OSError:
            pass
        return True
    write_json(space["pointer"], previous)
    return True


def wait_port_free(space, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if port_available(space["host"], space["port"]):
            return True
        time.sleep(1)
    return port_available(space["host"], space["port"])


def console_available(space):
    state = console_state(space["console"])
    if not isinstance(state, dict):
        return None
    return wait_queue_free(space["console"], state)


def should_fallback(*, ready, exit_code, guard_stop, planned_stop,
                    port_free, pointer_ours_value, console_free,
                    fallback_allowed=True):
    """Décide du secours Maya ; un arrêt demandé ou une protection n'y donne jamais lieu."""
    if (guard_stop or planned_stop or not port_free or not pointer_ours_value
            or not console_free or not fallback_allowed):
        return False
    return exit_code != 0


def startup_fallback_allowed(space):
    """Au démarrage sans moteur : production autorisée, pointeur et port libres."""
    return (fallback_permitted(space) and not pointer_conflict(space)
            and port_available(space["host"], space["port"]))


def state_reports_stopped(space):
    """Un état « arrêté » écrit de l'extérieur vaut un arrêt demandé."""
    data = read_json(space["state"])
    if not isinstance(data, dict):
        return False
    status = str(data.get("status") or "").strip().lower()
    return status in STOPPED_STATUSES


def pointer_replaced(space):
    """Maya a publié un autre dossier que celui de Basalt."""
    pointer = read_pointer(space)
    if not isinstance(pointer, dict) or not pointer.get("directory"):
        return False
    return _pointer_dir(pointer) != _run_dir_key(space)


def wait_pointer_change(space, seconds=POINTER_CHANGE_SECONDS):
    """Attend que Maya remplace le pointeur ; ne réécrit jamais ce pointeur."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if pointer_replaced(space):
            return True
        time.sleep(.5)
    return pointer_replaced(space)


def launch_maya_supervisor(space, state, previous_pointer=None, supervisor_identity=None):
    """Passe la main au superviseur Maya installé via une passation dédiée.

    Le pointeur reste sur Basalt (superviseur en erreur) pendant tout le
    lancement : ``operations.watch`` ne voit pas un pointeur vide et ne relance
    pas Strata. ``kiara_maya_handoff.py`` s'exécute sous le pythonw de Maya,
    revérifie l'identité de ce superviseur et appelle directement la fonction
    supervisée de Maya ; il publie lui-même le nouveau pointeur. On attend ce
    changement sans jamais écraser un pointeur déjà remplacé.
    """
    if not MAYA_PYTHON.is_file() or not MAYA_SUPERVISOR.is_file():
        state["fallback"] = {"status": "maya_indisponible"}
        return False
    expected = supervisor_identity if supervisor_identity is not None \
        else state.get("supervisor")
    if not valid_identity(expected):
        state["fallback"] = {"status": "identite_inconnue"}
        return False
    if not production_defaults(space) or not MAYA_HANDOFF.is_file():
        state["fallback"] = {"status": "passation_indisponible"}
        return False
    if pointer_conflict(space):
        state["fallback"] = {"status": "pointeur_change"}
        return False
    command = [str(MAYA_PYTHON), "-E", "-s", "-B", str(MAYA_HANDOFF),
               "--supervisor", json.dumps(expected),
               "--run-dir", str(space["run_dir"]),
               "--pointer", str(space["pointer"]),
               "--state", str(space["state"]),
               "--console", space["console"],
               "--host", space["host"], "--port", str(space["port"])]
    try:
        process = subprocess.Popen(command, cwd=str(MAYA_SUPERVISOR.parent),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   creationflags=HIDDEN | NEW_GROUP, close_fds=True)
    except OSError as error:
        state["fallback"] = {"status": "erreur", "error": str(error)}
        if _previous_pointer_is_ours(space, previous_pointer):
            restore_pointer(space, previous_pointer)
        return False
    state["fallback"] = {"status": "demarre", "pid": process.pid}
    state["fallback"]["pointer_replaced"] = wait_pointer_change(space)
    return True


def launch_maya_main(space, state):
    """Démarre le superviseur Maya installé comme au démarrage normal.

    Réservé au démarrage sans moteur Basalt, pointeur vide et console réellement
    au repos : aucun superviseur précédent ne s'opposerait alors au ``main``.
    """
    if not MAYA_PYTHON.is_file() or not MAYA_SUPERVISOR.is_file():
        state["fallback"] = {"status": "maya_indisponible"}
        return False
    command = [str(MAYA_PYTHON), "-E", "-s", "-B", str(MAYA_SUPERVISOR)]
    try:
        process = subprocess.Popen(command, cwd=str(MAYA_SUPERVISOR.parent),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL,
                                   creationflags=HIDDEN | NEW_GROUP, close_fds=True)
    except OSError as error:
        state["fallback"] = {"status": "erreur", "error": str(error)}
        return False
    state["fallback"] = {"status": "demarre", "pid": process.pid, "mode": "direct"}
    return True


def _previous_pointer_is_ours(space, previous):
    if not isinstance(previous, dict) or not previous.get("directory"):
        return True
    return _pointer_dir(previous) == _run_dir_key(space)


def _start_guarded(space, config, garde, stdout, stderr):
    """Lance l'adaptateur, l'affecte au job, vérifie, puis autorise l'import Basalt."""
    server = psutil.Popen(launch_command(space), cwd=str(BASALT_ROOT),
                          env=engine_env(config), stdin=subprocess.PIPE,
                          stdout=stdout, stderr=stderr, creationflags=HIDDEN)
    try:
        garde.affecter(server.pid)
        if not garde.verifier_appartenance(server.pid):
            raise RuntimeError("Le moteur Basalt n'est pas visible dans le JobObject.")
        if server.poll() is not None:
            raise RuntimeError("Le moteur Basalt a quitté avant l'autorisation du superviseur.")
        server.stdin.write(b"GO\n")
        server.stdin.flush()
    except BaseException:
        try:
            server.stdin.close()
        except (OSError, ValueError):
            pass
        stop_own_tree(server)
        raise
    return server


def _close_stdin(server):
    stdin = getattr(server, "stdin", None)
    if stdin:
        try:
            stdin.close()
        except (OSError, ValueError):
            pass


def supervise(space=None):
    space = space or settings()
    state = {
        "status": "chargement",
        "started": dt.datetime.now().astimezone().isoformat(),
        "started_epoch": time.time(),
        "engine": "basalt",
        "config_path": str(space["config"]),
        "host": space["host"], "port": space["port"],
        "min_free_ram_gib": MIN_FREE_RAM_GIB,
        "max_used_ram_gib": MAX_USED_RAM_GIB,
        "model": "",
        "supervisor": identity(psutil.Process()) if psutil is not None else {},
    }

    def save():
        write_json(space["state"], state)

    config = read_json(space["config"])
    if not isinstance(config, dict) or not config.get("model_name"):
        state.update(status="erreur", error="Configuration Basalt illisible.")
        save()
        return state
    try:
        config_port = int(config.get("port", space["port"]))
    except (TypeError, ValueError):
        config_port = None
    if config.get("host", space["host"]) != space["host"] or config_port != space["port"]:
        state.update(status="erreur",
                     error="L'adresse du profil Basalt ne correspond pas à l'écoute du superviseur.")
        save()
        return state
    state["model"] = config.get("model_name", "")
    save()

    base = f"http://{space['host']}:{space['port']}"
    previous_pointer = read_pointer(space)
    published = False
    server = None
    garde = None
    failure = None
    ready = False
    guard_stop = False
    planned_stop = False

    try:
        save_session(space, state["supervisor"])
        published = True
        guard_class = load_job_guard()
        if guard_class is None:
            guard_stop = True
            raise RuntimeError(
                "Garde JobObject introuvable : copier guarded_compare.py à côté du superviseur.")
        try:
            garde = guard_class(JOB_COMMIT_GIB)
        except Exception:
            guard_stop = True  # sans garde, aucun secours non protégé
            raise
        with (space["run_dir"] / "server.stdout.log").open("wb") as stdout, \
                (space["run_dir"] / "server.stderr.log").open("wb") as stderr:
            server = _start_guarded(space, config, garde, stdout, stderr)
        try:
            state["server"] = identity(server)
        except psutil.Error:
            state["server"] = {"pid": server.pid, "created": None}
        try:
            state["job"] = garde.lire_limites()
        except OSError:
            guard_stop = True  # garde non vérifiable : pas de secours non protégé
            raise
        save()

        deadline = time.monotonic() + LOAD_DEADLINE_SECONDS
        low_since = None
        while time.monotonic() < deadline:
            code = server.poll()
            if code is not None:
                if code == 0:
                    state.update(status="arrete", stopped_epoch=time.time())
                    planned_stop = True
                    save()
                    return state
                raise RuntimeError("Le moteur Basalt a quitté pendant le chargement ; consulter son journal.")
            used, free, disk = machine_guard()
            if used is not None:
                state.update(used_ram_gib=round(used, 2), available_ram_gib=round(free, 2),
                             c_free_gib=None if disk is None else round(disk, 2))
                if guard_breached(used, free, disk):
                    if low_since is None:
                        low_since = time.monotonic()
                    if time.monotonic() - low_since >= 8:
                        guard_stop = True
                        raise RuntimeError(
                            f"Protection mémoire : RAM globale > {MAX_USED_RAM_GIB:g} Gio "
                            f"ou moins de {MIN_FREE_RAM_GIB:g} Gio libres. Le modèle est arrêté.")
                else:
                    low_since = None
            if engine_ready(engine_health(base, config.get("api_key", "")), config.get("model_name", "")):
                state["loaded_seconds"] = round(time.time() - state["started_epoch"], 1)
                ready = True
                break
            save()
            time.sleep(2)
        else:
            raise RuntimeError("Le chargement Basalt n'est pas terminé après 90 minutes.")

        state["status"] = "validation_cuda"
        save()
        state["validation"] = validate_chat(base, config)
        state.update(status="pret", ready_seconds=round(time.time() - state["started_epoch"], 1))
        save()

        # Après disponibilité : une santé perdue 30 s de suite déclenche le secours.
        health_watch = HealthWatch(HEALTH_LOST_SECONDS)
        recovery = NativeRecovery()
        while True:
            code = server.poll()
            if code is not None:
                if code == 0:
                    state.update(status="arrete", stopped_epoch=time.time())
                    planned_stop = True
                    save()
                    return state
                raise RuntimeError("Le moteur Basalt s'est arrêté de façon inattendue ; consulter son journal.")
            health = engine_health(base, config.get("api_key", ""))
            healthy = engine_ready(health, config.get("model_name", ""))
            recovering = False
            if not healthy and not state_reports_stopped(space):
                recovering = recovery.waiting(health, base, config, time.monotonic())
            if recovery.started is not None:
                state["recharge_native"] = recovery.result
            if health_watch.observe(healthy) and not recovering:
                raise RuntimeError(
                    f"Le moteur Basalt ne répond plus ou n'est plus chargé depuis "
                    f"{HEALTH_LOST_SECONDS} s ; consulter son journal.")
            used, free, disk = machine_guard()
            if used is not None:
                state.update(used_ram_gib=round(used, 2), available_ram_gib=round(free, 2),
                             c_free_gib=None if disk is None else round(disk, 2))
                if guard_breached(used, free, disk):
                    guard_stop = True
                    raise RuntimeError(
                        f"Protection mémoire : RAM globale > {MAX_USED_RAM_GIB:g} Gio "
                        f"ou moins de {MIN_FREE_RAM_GIB:g} Gio libres. Le modèle est arrêté.")
            save()
            time.sleep(HEALTH_PERIOD_SECONDS)
    except Exception as error:  # noqa: BLE001 - le superviseur publie toujours son état
        # Un état « arrêté » écrit par l'API avant notre erreur vaut arrêt demandé.
        if state_reports_stopped(space):
            planned_stop = True
        state.update(status="erreur", error=str(error))
        save()
        failure = error
    finally:
        exit_code = server.poll() if server is not None else None
        if server is not None:
            _close_stdin(server)
            if exit_code is None:
                stop_own_tree(server)
        if garde is not None:
            try:
                garde.fermer()
            except Exception:  # noqa: BLE001 - la fermeture ne doit pas masquer l'état
                pass
        if failure is not None and published:
            # Laisse retomber un arrêt piloté par l'API (qui tue les enfants),
            # puis vérifie l'état et le pointeur avant toute décision.
            time.sleep(FALLBACK_SETTLE_SECONDS)
            if state_reports_stopped(space):
                planned_stop = True
            state["cleanup"] = {"port_free": False, "console_free": False}
            save()
            port_free = wait_port_free(space)
            console = console_available(space)
            console_free = console_free_for_fallback(space, console, state["supervisor"])
            state["cleanup"] = {"port_free": port_free, "console_free": console_free}
            save()
            allowed = should_fallback(
                ready=ready, exit_code=exit_code, guard_stop=guard_stop,
                planned_stop=planned_stop, port_free=port_free,
                pointer_ours_value=pointer_ours(space), console_free=console_free,
                fallback_allowed=fallback_permitted(space))
            if allowed:
                # Recontrôle après stabilisation, juste avant la passation.
                port_still_free = port_available(space["host"], space["port"])
                console_still_free = console_free_for_fallback(
                    space, console_state(space["console"]), state["supervisor"])
                if port_still_free and console_still_free:
                    if not launch_maya_supervisor(space, state, previous_pointer):
                        restore_pointer(space, previous_pointer)
                else:
                    state["fallback"] = {
                        "status": "port_occupe" if not port_still_free else "console_indisponible"}
                    restore_pointer(space, previous_pointer)
            else:
                if not fallback_permitted(space):
                    state["fallback"] = {"status": "environnement_isole"}
                elif not port_free:
                    state["fallback"] = {"status": "port_occupe"}
                elif not console_free:
                    state["fallback"] = {"status": "console_indisponible"}
                elif guard_stop:
                    state["fallback"] = {"status": "protection"}
                elif planned_stop:
                    state["fallback"] = {"status": "arret_demande"}
                restore_pointer(space, previous_pointer)
            save()
    return state


def main():
    try:
        space = settings()
    except (OSError, ValueError):
        return 0
    if acquire_instance_lock(space["mutex"]) is None:
        return 0
    config = read_json(space["config"])
    engine_available = BASALT_ROOT.is_dir() and BASALT_PYTHON.is_file()
    config_valid = isinstance(config, dict) and bool(config.get("model_name"))
    state = wait_console(space["console"])
    if not isinstance(state, dict):
        return 0
    state = wait_queue_free(space["console"], state)
    if not isinstance(state, dict) or console_busy(state):
        return 0
    if pointer_conflict(space):
        return 0
    if not engine_available or not config_valid:
        # Moteur absent : le secours Maya reste possible, jamais un autre Qwen.
        # En environnement isolé, il faut KIARA_BASALT_NO_FALLBACK=0.
        current = identity(psutil.Process()) if psutil is not None else {}
        info = {"status": "erreur",
                "error": "Moteur Basalt indisponible." if not engine_available
                else "Configuration Basalt illisible.",
                "engine": "basalt", "supervisor": current}
        write_json(space["state"], info)
        pointer = read_pointer(space)
        empty_pointer = not (isinstance(pointer, dict) and pointer.get("directory"))
        console = console_state(space["console"])
        console_idle = (isinstance(console, dict) and not console_busy(console)
                        and not console_health_loaded(space, console))
        if startup_fallback_allowed(space):
            if empty_pointer and console_idle:
                # Aucun pointeur ni superviseur en cours : le main Maya convient.
                launch_maya_main(space, info)
            elif pointer_owned_by(space, current):
                launch_maya_supervisor(space, info, pointer, supervisor_identity=current)
            else:
                info["fallback"] = {"status": "pointeur_conserve"}
        write_json(space["state"], info)
        return 0
    if not port_available(space["host"], space["port"]):
        return 0
    supervise(space)
    return 0


if __name__ == "__main__":
    sys.exit(main())
