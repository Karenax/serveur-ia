"""Passation unique du superviseur Basalt vers le superviseur Maya installé.

Lancé par ``kiara_basalt.py`` sous le pythonw de Maya, avec l'identité attendue
du superviseur Basalt. Il n'est jamais appelé depuis un environnement isolé :
les chemins doivent être exactement ceux de la production. Il revérifie que le
pointeur du lanceur est bien celui de ce superviseur Basalt, que son état est en
erreur, qu'aucun moteur n'est chargé, que la file est vide et que le port est
libre, puis il charge ``maya-l/kiara_maya.py`` par ``importlib`` et appelle sa
fonction ``supervise`` directement.

Le ``main`` de Maya est volontairement évité : il refuse une console dont
``running`` reste vrai à cause du pointeur Basalt encore publié. ``supervise``
publie lui-même le nouveau pointeur et restaure le précédent en cas d'échec.
Ce module ne modifie ni le pointeur ni l'état de Basalt.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import socket
import urllib.request

try:  # Le pythonw de Maya fournit psutil ; hors ligne, il peut manquer.
    import psutil
except ImportError:  # pragma: no cover - dépend de l'interpréteur appelant
    psutil = None

PROD_HOME = Path(r"D:\Kiara\donnees-lanceur")
PROD_RUN_DIR = PROD_HOME / "basalt"
PROD_STATE = PROD_RUN_DIR / "state.json"
PROD_POINTER = PROD_HOME / "session.json"
CONSOLE = "http://127.0.0.1:8765"
HOST = "127.0.0.1"
PORT = 8080
MAYA_SUPERVISOR = PROD_HOME / "maya-l" / "kiara_maya.py"
MAYA_PYTHONW = Path(r"E:\Maya\.venv\Scripts\pythonw.exe")


def read_json(path, fallback=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def local_opener():
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_console_client():
    """Charge ``console_client.py`` authentifié : copie déployée puis sources."""
    candidates = [
        Path(__file__).with_name("console_client.py"),
        Path(__file__).resolve().parents[2] / "lanceur" / "console_client.py",
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location("kiara_console_client_handoff", candidate)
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


def get_json(url, timeout=2):
    try:
        with local_opener().open(url, timeout=timeout) as response:
            return json.load(response)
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


def _norm(path):
    try:
        return os.path.normcase(str(Path(path).resolve()))
    except (TypeError, OSError):
        return ""


def production_arguments(args):
    """Refuse tout chemin ou toute écoute qui ne sont pas ceux de la production."""
    if _norm(args.run_dir) != _norm(PROD_RUN_DIR):
        return "dossier_exécution_hors_production"
    if _norm(args.state) != _norm(PROD_STATE):
        return "état_hors_production"
    if _norm(args.pointer) != _norm(PROD_POINTER):
        return "pointeur_hors_production"
    if str(args.console).rstrip("/") != CONSOLE:
        return "console_hors_production"
    if args.host != HOST or int(args.port) != PORT:
        return "écoute_hors_production"
    return None


def pointer_is_ours(pointer, expected):
    if not isinstance(pointer, dict) or not pointer.get("directory"):
        return False
    if _norm(pointer.get("directory")) != _norm(PROD_RUN_DIR):
        return False
    return (same_identity(pointer.get("worker"), expected)
            or same_identity(pointer.get("supervisor"), expected))


def basalt_state_error(state, expected):
    if not isinstance(state, dict):
        return False
    if str(state.get("status") or "").strip().lower() != "erreur":
        return False
    if not same_identity(state.get("supervisor"), expected):
        return False
    # Le serveur publié par le superviseur ne doit plus être vivant.
    server = state.get("server")
    if isinstance(server, dict) and valid_identity(server) and psutil is not None:
        try:
            process = psutil.Process(int(server["pid"]))
            if (abs(process.create_time() - float(server["created"])) < .01
                    and process.is_running()):
                return False
        except (KeyError, TypeError, ValueError, psutil.Error):
            pass
    return True


def _identity_matches(process, expected):
    """Même processus que ``expected`` : PID, date de création et vivacité."""
    try:
        return (process.pid == int(expected["pid"])
                and abs(process.create_time() - float(expected["created"])) < .01
                and process.is_running())
    except (KeyError, TypeError, ValueError, psutil.Error):
        return False


def _is_maya_redirector(process):
    """Le pythonw.exe du venv de Maya, unique intermédiaire toléré."""
    try:
        return _norm(process.exe()) == _norm(MAYA_PYTHONW)
    except psutil.Error:
        return False


def parent_is_expected(expected):
    """Le processus Basalt qui a lancé cette passation est-il encore vivant ?

    Le pythonw.exe du venv de Maya n'est qu'un redirecteur : il crée le vrai
    interpréteur et reste son parent. On accepte donc le parent attendu
    directement, ou exactement un intermédiaire dont l'exécutable est celui du
    venv de Maya et dont le propre parent est le superviseur attendu. Aucun
    autre ancêtre n'est examiné et l'identité (PID, date, vivacité) reste
    vérifiée à chaque niveau.
    """
    if psutil is None or not valid_identity(expected):
        return False
    try:
        parent = psutil.Process().parent()
    except psutil.Error:
        return False
    if parent is None:
        return False
    if _identity_matches(parent, expected):
        return True
    if not _is_maya_redirector(parent):
        return False
    try:
        grandparent = parent.parent()
    except psutil.Error:
        return False
    if grandparent is None:
        return False
    return _identity_matches(grandparent, expected)


def console_is_free(console):
    if not isinstance(console, dict):
        return False
    if queue_busy(console):
        return False
    if console.get("status") != "erreur":
        return False
    health = console.get("health") if isinstance(console.get("health"), dict) else {}
    if health.get("loaded") is True:
        return False
    live = get_json(f"http://{HOST}:{PORT}/health")
    return not (isinstance(live, dict) and live.get("loaded") is True)


def check(args, expected):
    """Contrôles de sécurité avant toute action ; renvoie un motif de refus."""
    reason = production_arguments(args)
    if reason:
        return reason
    if not valid_identity(expected):
        return "identité_invalide"
    if not parent_is_expected(expected):
        return "parent_basalt_absent"
    if not pointer_is_ours(read_json(args.pointer), expected):
        return "pointeur_étranger"
    if not basalt_state_error(read_json(args.state), expected):
        return "état_non_erreur"
    if not console_is_free(console_state(str(args.console))):
        return "console_occupée"
    if not port_available(HOST, PORT):
        return "port_occupé"
    return None


def load_maya():
    """Charge le superviseur Maya installé sans exécuter son ``main``."""
    if not MAYA_SUPERVISOR.is_file():
        return None
    spec = importlib.util.spec_from_file_location("kiara_maya_installed", MAYA_SUPERVISOR)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (Exception, SystemExit):
        return None
    return module


def parse(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--supervisor", required=True)
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--state", required=True)
    parser.add_argument("--pointer", required=True)
    parser.add_argument("--console", required=True)
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args(argv)
    try:
        expected = json.loads(args.supervisor)
    except ValueError:
        expected = None
    return args, expected


def main(argv=None):
    args, expected = parse(argv)
    if check(args, expected) is not None:
        return 2
    module = load_maya()
    if module is None:
        return 3
    lock = module.acquire_instance_lock()
    if lock is None:
        return 4
    # Fenêtre entre les premiers contrôles et la mutex : tout revérifier.
    if check(args, expected) is not None:
        return 5
    module.supervise()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
