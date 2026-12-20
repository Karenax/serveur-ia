"""Adaptateur local Kiara -> serveur Basalt (E:/Basalt-RTX40/.../serve/server.py).

Lance le serveur Basalt avec sa page native (/#monitor), ses mesures et ses
routes de journal, mais sans son administration. Le profil Kiara est converti
en arguments natifs Basalt : aucun ``serve.server`` ni ``--config`` n'est
transmis au moteur.

Appel attendu (cwd racine Basalt, Python du venv Basalt) :
    python.exe -E -s -B -u kiara_server.py serve.server --config basalt.json \
        --host 127.0.0.1 --port 8080

Le profil est un JSON Kiara : model_name, exe, model, args, host, port, env,
log, api_key facultative et model_label.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BASALT_ROOT = Path(r"E:\Basalt-RTX40\basalt-rtx40-v0.3.14-windows-x64")
VERSION = "0.3.14"
FAMILY = "nemochonk"
THINKING_LEVELS = ("low", "high", "max")
# Le modèle NemoChonk-Nano documente le raisonnement « high » par défaut.
DEFAULT_THINKING = "high"
DEFAULT_TEMPERATURE = 1.0
DEFAULT_TOP_P = 1.0
DEFAULT_MIN_P = 0.005
MAX_TEXT_FILE = 2097152
AWAIT_FLAG = "--await-supervisor"
GO_LINE = "GO"

# GET : page native, états, mesures, propriétés et journal.
GET_ALLOWED = frozenset({
    "", "/api-monitor", "/web", "/web/", "/fonts/",
    "/health", "/api/health", "/v1/models", "/models",
    "/metrics", "/v1/status", "/status", "/props", "/slots",
    "/api/monitor", "/api/state/stream", "/api/logs", "/api/logs/stream",
})
GET_ASSET_PREFIXES = ("/web/", "/fonts/")

# POST : inférence, jetons et gabarits uniquement.
POST_ALLOWED = frozenset({
    "/v1/chat/completions", "/v1/completions", "/v1/messages",
    "/v1/messages/count_tokens", "/v1/responses",
    "/tokenize", "/detokenize", "/apply-template",
})

# Routes enrichies par les capacités Kiara, jamais les mesures ni l'état natif.
ENRICH_PATHS = frozenset({"/health", "/api/health", "/status", "/v1/status"})

# Options du serveur fixées par le profil : elles ne peuvent pas venir des args.
RESERVED_ARGS = frozenset({
    "serve.server", "--config", "--engine-bin", "--model", "--alias",
    "--host", "--port", "--api-key", "--api-key-file", AWAIT_FLAG,
})

# Aucun cache de conversation sur disque : le défaut natif de Basalt est zéro.
CONVERSATION_DISK_ARGS = ("--conversation-cache-disk-mib", "--conversation-cache-dir")

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})


def _route(target: str) -> str:
    """Chemin normalisé comme le serveur Basalt : sans requête ni « / » final."""
    return target.split("?")[0].rstrip("/")


def _absolute(value: str, base: Path) -> str:
    """Un chemin relatif du profil est relatif à son dossier, pas au cwd."""
    path = Path(os.path.expandvars(os.path.expanduser(str(value))))
    return str(path if path.is_absolute() else base / path)


def validate_profile(profile: dict, base: Path | None = None) -> dict:
    """Contrôle un profil Kiara et rend une copie normalisée."""
    if not isinstance(profile, dict):
        raise ValueError("le profil doit être un objet JSON")
    base = Path(base or ".")
    for key in ("model_name", "exe", "model"):
        value = profile.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"le profil doit définir {key}")
    host = str(profile.get("host") or "127.0.0.1")
    if host not in LOOPBACK_HOSTS:
        raise ValueError("le profil Basalt doit écouter en loopback (127.0.0.1 ou ::1)")
    try:
        port = int(profile.get("port", 8080))
    except (TypeError, ValueError):
        raise ValueError("le port du profil doit être un entier") from None
    if not 1 <= port <= 65535:
        raise ValueError("le port du profil doit être compris entre 1 et 65535")
    args = profile.get("args") or []
    if not isinstance(args, list) or any(not isinstance(word, str) for word in args):
        raise ValueError("les args du profil doivent être une liste de chaînes")
    env = profile.get("env") or {}
    if not isinstance(env, dict):
        raise ValueError("env doit être un objet")
    api_key = profile.get("api_key") or ""
    if not isinstance(api_key, str):
        raise ValueError("api_key doit être une chaîne")
    label = profile.get("model_label") or profile["model_name"]
    if not isinstance(label, str) or not label.strip():
        raise ValueError("model_label doit être une chaîne")
    return {
        **profile,
        "model_name": profile["model_name"].strip(),
        "exe": _absolute(profile["exe"], base),
        "model": _absolute(profile["model"], base),
        "args": list(args),
        "host": host,
        "port": port,
        "env": {str(k): str(v) for k, v in env.items()},
        "api_key": api_key,
        "model_label": label.strip(),
    }


def load_profile(path) -> dict:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as error:
        raise ValueError(f"profil Basalt illisible : {error}") from None
    except ValueError as error:
        raise ValueError(f"profil Basalt invalide : {error}") from None
    return validate_profile(raw, Path(path).parent)


def _clean_args(args: list[str]) -> list[str]:
    """Retire les options déjà fixées et traduit --pool-workers auto en défaut natif."""
    out: list[str] = []
    index = 0
    while index < len(args):
        word = args[index]
        if "\0" in word:
            raise ValueError("argument Basalt invalide (NUL)")
        name = word.split("=", 1)[0]
        if word == "serve.server":
            index += 1
            continue
        if name == "--config":
            index += 1
            if index < len(args):
                index += 1
            continue
        if name == "--pool-workers":
            value = word.split("=", 1)[1] if "=" in word else (args[index + 1] if index + 1 < len(args) else "")
            if value.lower() == "auto":
                index += 2 if "=" not in word else 1
                continue
        if name in RESERVED_ARGS:
            raise ValueError(f"le profil ne doit pas redéfinir {name}")
        out.append(word)
        index += 1
    return out


def _without_disk_conversation(args: list[str]) -> list[str]:
    """Retire tout cache de conversation sur disque ; le défaut natif reste zéro."""
    out: list[str] = []
    index = 0
    while index < len(args):
        word = args[index]
        name = word.split("=", 1)[0]
        if name in CONVERSATION_DISK_ARGS:
            index += 1 if "=" in word else 2
            continue
        out.append(word)
        index += 1
    return out


def build_native_argv(profile: dict) -> list[str]:
    """Convertit le profil Kiara en argv natif Basalt, sans --config ni serve.server."""
    profile = validate_profile(profile)
    argv = [
        "--engine-bin", profile["exe"],
        "--model", profile["model"],
        "--alias", profile["model_name"],
        "--host", profile["host"],
        "--port", str(profile["port"]),
        *_without_disk_conversation(_clean_args(profile["args"])),
    ]
    if profile["api_key"]:
        argv += ["--api-key", profile["api_key"]]
    return argv


def metadata_for(profile: dict) -> dict:
    """Capacités annoncées à Kiara ; le chargement et les mesures restent natifs."""
    return {
        "family": FAMILY,
        "model_label": profile.get("model_label") or profile["model_name"],
        "version": VERSION,
        "thinking": {"levels": list(THINKING_LEVELS), "default": DEFAULT_THINKING, "history": True},
        "thinking_levels": list(THINKING_LEVELS),
        "thinking_default": DEFAULT_THINKING,
        "history_thinking": True,
        "vision_mode": "dynamic",
        "video": False,
        "videos": False,
        "max_text_file": MAX_TEXT_FILE,
        "defaults": {
            "thinking": DEFAULT_THINKING,
            "history_thinking": True,
            "reasoning_effort": DEFAULT_THINKING,
            "temperature": DEFAULT_TEMPERATURE,
            "top_p": DEFAULT_TOP_P,
            "min_p": DEFAULT_MIN_P,
        },
    }


def enrich_payload(body: dict, metadata: dict, loaded=None, *, health=False, model=None) -> dict:
    """Ajoute les capacités sans écraser l'état, le modèle ni le contexte natifs."""
    out = dict(body)
    for key, value in metadata.items():
        out.setdefault(key, value)
    if health and "vision" not in out:
        out["vision"] = "dynamic"
    if "loaded" not in out and loaded is not None:
        out["loaded"] = loaded
    if "model" not in out and model:
        out["model"] = model
    return out


def get_allowed(path: str) -> bool:
    path = _route(path)
    return path in GET_ALLOWED or path.startswith(GET_ASSET_PREFIXES)


def post_allowed(path: str) -> bool:
    return _route(path) in POST_ALLOWED


def _shown_service(target):
    try:
        return target.shown() if hasattr(target, "shown") else target
    except Exception:
        return None


def _shown_loaded(target):
    service = _shown_service(target)
    try:
        loader = getattr(service, "loaded", None)
        return bool(loader()) if callable(loader) else None
    except Exception:
        return None


def _shown_model(target):
    model = getattr(_shown_service(target), "model", None)
    return model if isinstance(model, str) and model else None


def _wrap_make_handler(make_handler, metadata):
    """Décore make_handler : liste blanche de routes et états enrichis."""

    def make_kiara_handler(target, surface=None, web_port=None, api_script=b""):
        Base = make_handler(target, surface=surface, web_port=web_port, api_script=api_script)

        class KiaraHandler(Base):
            def _json(self, code, obj, headers=None):
                route = _route(self.path)
                if code == 200 and isinstance(obj, dict) and route in ENRICH_PATHS:
                    obj = enrich_payload(obj, metadata, _shown_loaded(target),
                                         health=route in ("/health", "/api/health"),
                                         model=_shown_model(target))
                super()._json(code, obj, headers)

            def do_GET(self):
                if not get_allowed(self.path):
                    return self._json(404, {"error": {"message": "not found"}})
                return super().do_GET()

            def do_POST(self):
                if not post_allowed(self.path):
                    return self._json(404, {"error": {"message": "not found"}})
                return super().do_POST()

            def do_DELETE(self):
                return self._json(404, {"error": {"message": "not found"}})

        return KiaraHandler

    return make_kiara_handler


def profile_path_from_argv(argv: list[str]) -> str:
    for index, word in enumerate(argv):
        if word == "--config" and index + 1 < len(argv):
            return argv[index + 1]
        if word.startswith("--config="):
            return word.split("=", 1)[1]
    raise SystemExit("kiara_server.py attend serve.server --config <profil.json>")


def await_supervisor(stream=None) -> bool:
    """Autorisation explicite du superviseur : le moteur n'est importé qu'après GO."""
    stream = stream or sys.stdin
    try:
        line = stream.readline()
    except (OSError, ValueError):
        return False
    return isinstance(line, str) and line.strip().upper() == GO_LINE


def configure_native_log(profile: dict) -> None:
    """Place le journal du moteur dans le dossier du profil, jamais dans ~/.cache.

    Le serveur natif déduit ``engine.log`` de ``modelfile.cache_root()``. On
    redirige cette racine vers le dossier du journal du profil, puis on fixe le
    chemin exact du journal. Aucun cache de conversation disque n'est activé.
    """
    log = profile.get("log")
    if not log:
        return
    log_path = Path(log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    from serve.engine import modelfile  # noqa: E402 - après sys.path

    original = modelfile.model_config

    def model_config(spec, engine_bin):
        config = original(spec, engine_bin)
        config["log"] = str(log_path)
        return config

    modelfile.cache_root = lambda: log_path.parent
    modelfile.cache_dir = lambda mf: log_path.parent
    modelfile.model_config = model_config


def main() -> int:
    raw = list(sys.argv[1:])
    wait_for_go = AWAIT_FLAG in raw
    argv = [word for word in raw if word != AWAIT_FLAG]
    if wait_for_go and not await_supervisor(sys.stdin):
        return 7
    profile = load_profile(profile_path_from_argv(argv))
    if str(BASALT_ROOT) not in sys.path:
        sys.path.insert(0, str(BASALT_ROOT))
    import serve.handler as handler  # noqa: E402 - après sys.path
    import serve.server as basalt    # noqa: E402 - après sys.path

    handler.make_handler = _wrap_make_handler(handler.make_handler, metadata_for(profile))
    configure_native_log(profile)
    sys.argv = [sys.argv[0], *build_native_argv(profile)]
    return basalt.main()


if __name__ == "__main__":
    sys.exit(main())
