"""Managed Windows browser relay for Kiara Conversations.

The Python relay owns every start, sharing decision and shutdown. The visible
browser is driven by the packaged Node helper over one NDJSON exchange at a
time: one ``{action, ...}`` request receives one ``{ok: true, ...}`` or
``{ok: false, error}`` answer. No shell command is ever built from page data.
"""
import base64
import binascii
import json
import math
import os
from pathlib import Path
import queue
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
import browser_runtime
from file_lock import locked

# Manual actions accepted by the local relay. ``open`` and ``share`` never reach
# the child process; ``close`` stops the child and revokes sharing in Python.
MANUAL_ACTIONS = frozenset({"navigate", "back", "forward", "reload", "new_tab", "switch_tab",
                            "close_tab", "click", "wheel", "key", "text", "close"})
AGENT_ACTIONS = frozenset({"navigate", "back", "forward", "reload", "new_tab", "switch_tab",
                           "close_tab", "click", "wheel", "key", "text", "read", "activate",
                           "fill", "scroll"})
FIELDS = {
    "navigate": ("url",),
    "back": (),
    "forward": (),
    "reload": (),
    "new_tab": (),
    "switch_tab": ("id",),
    "close_tab": (),
    "click": ("x", "y"),
    "wheel": ("dy",),
    "key": ("key",),
    "text": ("text",),
    "read": (),
    "activate": ("ref",),
    "fill": ("ref", "text"),
    "scroll": ("dy",),
    "close": (),
}
JPEG = b"\xff\xd8\xff"
MAX_FRAME = 8 * 1024 * 1024
CONNECTIONS = ("direct", "wireguard")
BROWSER_PROXY_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

# The helper is never allowed to inherit debugging or module-loading hooks
# from the parent process (or from a harness that started Kiara).
DENIED_ENVIRONMENT = frozenset({"NODE_OPTIONS", "NODE_PATH", "NODE_DEBUG", "PWDEBUG", "DEBUG"})
DENIED_PREFIXES = ("PLAYWRIGHT_",)


class BrowserError(ValueError):
    """A recoverable browser failure, always reported in French."""


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _check(action, fields):
    if action not in AGENT_ACTIONS:
        raise BrowserError("Action navigateur inconnue.")
    expected = FIELDS[action]
    if set(fields) != set(expected):
        raise BrowserError("Paramètres navigateur invalides.")
    for name in expected:
        value = fields[name]
        if name in ("x", "y", "dy"):
            if not _number(value) or abs(value) > 100000:
                raise BrowserError("Coordonnées navigateur invalides.")
        elif name == "url":
            if (not isinstance(value, str) or not 1 <= len(value) <= 2048
                    or not re.match(r"^https?://[^\s]+$", value, re.I)):
                raise BrowserError("Adresse web invalide ; seules les adresses HTTP et HTTPS sont acceptées.")
        elif name == "id":
            if not isinstance(value, str) or not 1 <= len(value) <= 128:
                raise BrowserError("Onglet navigateur invalide.")
        elif name == "key":
            if not isinstance(value, str) or not 1 <= len(value) <= 32:
                raise BrowserError("Touche navigateur invalide.")
        elif name == "ref":
            if not isinstance(value, str) or not 1 <= len(value) <= 128:
                raise BrowserError("Élément de page invalide.")
        elif name == "text":
            if not isinstance(value, str) or len(value) > 10000:
                raise BrowserError("Texte de saisie invalide (10 000 caractères maximum).")


def _clip(value, limit=500):
    return value if isinstance(value, str) and len(value) <= limit else ""


class DesktopBrowser:
    """One dedicated Chromium profile, never a Chrome or Edge user profile."""

    def __init__(self, root, profile, downloads, *, spawn=None, timeout=20, connection_path=None,
                 remote=None):
        self.root = Path(root)
        self.profile = Path(profile)
        self.downloads = Path(downloads)
        self.spawn = spawn
        self.remote = remote
        self._runtime = None
        self.timeout = timeout
        # The preference lives beside the Chromium profile, never inside its
        # web data, and stays plain because it holds no secret.
        self.connection_path = Path(connection_path) if connection_path else (
            self.profile.parent / (self.profile.name + ".connexion"))
        self.tunnel = None
        self._connection = self._read_connection()
        self._io = threading.RLock()
        self._auth = threading.Lock()
        self._child = None
        self._lines = None
        self._reader = None
        self._shared = False
        self._generation = 0
        self._owner = None
        self._info = {"url": "", "title": "", "tabs": [], "tab": "", "downloads": []}

    @property
    def payload(self):
        """Dossier des fichiers du navigateur, local ou installé dans le cache."""
        return self._runtime if self._runtime is not None else self.root / "browser"

    @property
    def node(self):
        return self.payload / "node" / "node.exe"

    @property
    def script(self):
        return self.payload / "kiara_browser.cjs"

    @property
    def chromium(self):
        return self.payload / "chromium" / "chrome.exe"

    def _executable(self):
        """Le cache téléchargé peut livrer le Chromium sans interface graphique."""
        if self._runtime is not None:
            headless = self._runtime / "chromium" / "chrome-headless-shell.exe"
            if headless.is_file():
                return headless
        return self.chromium

    def installed(self):
        if self.spawn is not None:
            return True
        return all(path.is_file() for path in (self.node, self.script, self._executable()))

    def _prepare(self):
        """Télécharge le navigateur absent de l'installeur léger, sans repli."""
        if self._runtime is not None:
            return
        try:
            self._runtime = browser_runtime.ensure(self.remote)
        except browser_runtime.BrowserRuntimeError as error:
            raise BrowserError(str(error)) from None

    def running(self):
        child = self._child
        return child is not None and child.poll() is None

    def connection(self):
        return self._connection

    def _read_connection(self):
        try:
            with locked(self.connection_path):
                value = json.loads(self.connection_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return "direct"
        except (OSError, ValueError):
            return "wireguard"
        mode = value.get("connection") if isinstance(value, dict) else None
        return mode if mode in CONNECTIONS else "wireguard"

    def _save_connection(self, mode):
        self.connection_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, name = tempfile.mkstemp(prefix="connexion-", suffix=".tmp",
                                            dir=self.connection_path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(json.dumps({"connection": mode}, ensure_ascii=False))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, self.connection_path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _check_proxy(port, token):
        """Require the authenticated WireGuard browser proxy, never a fallback."""
        authorization = "Basic " + base64.b64encode(("kiara:" + token).encode()).decode()
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/kiara-browser-health",
            headers={"Proxy-Authorization": authorization})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        try:
            with opener.open(request, timeout=10) as response:
                status = response.status
                response.read(1024)
        except (OSError, ValueError, urllib.error.URLError):
            raise BrowserError("Le tunnel WireGuard ou le serveur Kiara est incompatible avec le "
                               "navigateur ; aucune connexion directe n’a été utilisée.") from None
        if status != 204:
            raise BrowserError("Le tunnel WireGuard ou le serveur Kiara est incompatible avec le "
                               "navigateur ; aucune connexion directe n’a été utilisée.")

    def _wireguard_proxy(self):
        if self.tunnel is None:
            raise BrowserError("Le tunnel WireGuard n’est pas disponible sur ce poste.")
        try:
            port, token = self.tunnel()
        except (OSError, ValueError) as error:
            raise BrowserError(str(error) or "Le tunnel WireGuard est indisponible.") from None
        if (type(port) is not int or not 1 <= port <= 65535 or not isinstance(token, str)
                or not BROWSER_PROXY_TOKEN.fullmatch(token)):
            raise BrowserError("Le tunnel WireGuard fournit un proxy navigateur invalide.")
        self._check_proxy(port, token)
        return port, token

    def set_connection(self, mode):
        """Change the persisted browser route, restarting it without any fallback."""
        if not isinstance(mode, str) or mode not in CONNECTIONS:
            raise BrowserError("Mode de connexion du navigateur invalide : choisissez Direct ou WireGuard.")
        with self._io:
            if mode == self._connection:
                return self._public(self.running())
            running = self.running()
            if running:
                self._stop()
            previous = self._connection
            self._connection = mode
            try:
                with locked(self.connection_path):
                    self._save_connection(mode)
            except OSError:
                self._connection = previous
                raise BrowserError("La préférence de connexion du navigateur n’a pas pu être enregistrée.")
            if running:
                try:
                    self._start()
                    self._apply(self._exchange({"action": "state"}, timeout=max(self.timeout, 40)))
                except BrowserError:
                    self._stop()
                    raise
            return self._public(self.running())

    def shared(self):
        with self._auth:
            return self._shared and self.running()

    def pilot_allowed(self):
        return self.shared()

    def share_generation(self):
        """Monotonic token: every revocation, restart or start invalidates it."""
        with self._auth:
            return self._generation

    def claim(self, generation, owner):
        """Reserve the shared browser for one turn; only one turn may act."""
        if not isinstance(owner, str) or not owner:
            raise BrowserError("Tour navigateur invalide.")
        with self._auth:
            if not (self.running() and self._shared and generation == self._generation):
                raise BrowserError("Le partage du navigateur n’est plus actif.")
            if self._owner is not None and self._owner != owner:
                raise BrowserError("Un autre tour utilise déjà le navigateur partagé.")
            self._owner = owner

    def release(self, owner):
        with self._auth:
            if self._owner is not None and self._owner == owner:
                self._owner = None

    def lease_valid(self, generation, owner):
        """An old agreement never survives a revocation, restart or new owner."""
        with self._auth:
            return bool(self._shared and self._owner is not None and self._owner == owner
                        and generation == self._generation and self.running())

    def _public(self, running):
        with self._auth:
            shared = bool(running and self._shared)
        return {"ok": True, "running": bool(running), "shared": shared,
                "connection": self._connection,
                "url": self._info["url"], "title": self._info["title"],
                "tabs": [dict(row) for row in self._info["tabs"]], "tab": self._info["tab"],
                "downloads": [dict(row) for row in self._info["downloads"]]}

    def _apply(self, value):
        for name in ("url", "title", "tab"):
            text = value.get(name)
            if isinstance(text, str):
                self._info[name] = _clip(text, 2048)
        tabs = value.get("tabs")
        if isinstance(tabs, list):
            rows = []
            for row in tabs[:200]:
                if isinstance(row, dict) and isinstance(row.get("id"), (str, int)):
                    rows.append({"id": str(row["id"]), "title": _clip(row.get("title")),
                                 "url": _clip(row.get("url"), 2048)})
            self._info["tabs"] = rows
        downloads = value.get("downloads")
        if isinstance(downloads, list):
            self._info["downloads"] = [{"name": _clip(row.get("name"), 255)}
                                       for row in downloads[:100]
                                       if isinstance(row, dict) and _clip(row.get("name"), 255)]

    def _start(self):
        if self._child is not None and self._child.poll() is None:
            return
        if self._child is not None:
            self._stop()
        if not self.installed():
            self._prepare()
        if not self.installed():
            raise BrowserError("Le navigateur intégré n’est pas installé. Réinstallez Kiara.")
        connection = self._connection
        proxy = self._wireguard_proxy() if connection == "wireguard" else None
        try:
            self.profile.mkdir(parents=True, exist_ok=True)
            self.downloads.mkdir(parents=True, exist_ok=True)
            command = [str(self.node), str(self.script), str(self.profile), str(self.downloads)]
            environment = {key: value for key, value in os.environ.items()
                           if key.upper() not in DENIED_ENVIRONMENT
                           and not key.upper().startswith(DENIED_PREFIXES)}
            for name in ("KIARA_BROWSER_CONNECTION", "KIARA_BROWSER_PROXY_PORT",
                         "KIARA_BROWSER_PROXY_TOKEN"):
                environment.pop(name, None)
            environment["KIARA_CHROMIUM"] = str(self._executable())
            environment["KIARA_BROWSER_CONNECTION"] = connection
            if proxy is not None:
                environment["KIARA_BROWSER_PROXY_PORT"] = str(proxy[0])
                environment["KIARA_BROWSER_PROXY_TOKEN"] = proxy[1]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            startup = None
            if os.name == "nt":
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = subprocess.SW_HIDE
            child = (self.spawn or subprocess.Popen)(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1,
                env=environment, creationflags=flags, startupinfo=startup)
        except (OSError, ValueError):
            raise BrowserError("Le navigateur intégré ne peut pas démarrer. "
                               "Vérifiez l’installation de Kiara avant de réessayer.") from None
        with self._auth:
            self._generation += 1
        self._child = child
        self._lines = queue.Queue()
        self._reader = threading.Thread(target=self._read_lines, args=(child, self._lines), daemon=True)
        self._reader.start()

    def _read_lines(self, child, lines):
        try:
            for line in child.stdout:
                lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            lines.put(None)

    def _send(self, child, payload):
        try:
            child.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            child.stdin.flush()
        except (OSError, ValueError):
            raise BrowserError("Le navigateur s’est arrêté. Rouvrez-le pour continuer.") from None

    def _exchange(self, payload, *, agent=False, owner=None, timeout=None):
        child = self._child
        if child is None or child.poll() is not None:
            raise BrowserError("Le navigateur n’est pas ouvert.")
        if agent:
            # Sharing is rechecked while holding the same lock that revokes it:
            # no agent command can start after a revocation.
            with self._auth:
                if not self._shared:
                    raise BrowserError("Le partage du navigateur a été arrêté.")
                if self._owner is not None and self._owner != owner:
                    raise BrowserError("Le partage du navigateur a changé de tour.")
                self._send(child, payload)
        else:
            self._send(child, payload)
        deadline = time.monotonic() + (timeout or self.timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._stop()
                raise BrowserError("Le navigateur ne répond pas. Rouvrez-le pour continuer.")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                self._stop()
                raise BrowserError("Le navigateur ne répond pas. Rouvrez-le pour continuer.") from None
            if line is None:
                self._stop()
                raise BrowserError("Le navigateur s’est arrêté. Rouvrez-le pour continuer.")
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if not isinstance(value, dict):
                continue
            if value.get("ok") is not True:
                raise BrowserError(str(value.get("error") or "Action navigateur impossible."))
            return value

    def _stop(self):
        with self._auth:
            self._shared = False
            self._generation += 1
            self._owner = None
        child = self._child
        self._child = None
        self._lines = None
        self._reader = None
        self._info = {"url": "", "title": "", "tabs": [], "tab": "", "downloads": []}
        if child is None:
            return
        try:
            child.stdin.write(json.dumps({"action": "close"}) + "\n")
            child.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            child.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            child.wait(timeout=3)
        except (AttributeError, subprocess.TimeoutExpired):
            try:
                child.kill()
                child.wait()
            except (AttributeError, OSError):
                pass

    def open(self):
        with self._io:
            if self._child is not None and self._child.poll() is None:
                return self._public(True)
            self._start()
            try:
                answer = self._exchange({"action": "state"}, timeout=max(self.timeout, 40))
            except BrowserError:
                self._stop()
                raise
            self._apply(answer)
            return self._public(True)

    def state(self):
        with self._io:
            if self._child is None or self._child.poll() is not None:
                self._stop()
                return self._public(False)
            try:
                answer = self._exchange({"action": "state"})
            except BrowserError:
                self._stop()
                raise
            self._apply(answer)
            return self._public(True)

    def share(self, enabled):
        if not isinstance(enabled, bool):
            raise BrowserError("Le partage du navigateur doit être activé ou désactivé.")
        with self._auth:
            if enabled and not self.running():
                raise BrowserError("Ouvrez le navigateur avant de le partager.")
            # Revocation is immediate: any pending approval is rechecked against
            # this value before it may perform an action. A new generation also
            # invalidates every agreement granted under the previous one.
            if enabled != self._shared:
                self._generation += 1
                self._owner = None
            self._shared = enabled
        return self._public(self.running())

    def close(self):
        with self._io:
            self._stop()
        return self._public(False)

    def command(self, action, *, agent=False, owner=None, **fields):
        _check(action, fields)
        if action not in (AGENT_ACTIONS if agent else MANUAL_ACTIONS):
            raise BrowserError("Action navigateur inconnue.")
        payload = {"action": action, **fields}
        with self._io:
            answer = self._exchange(payload, agent=agent, owner=owner)
            self._apply(answer)
            if not agent and not {"url", "tabs", "downloads"} <= set(answer):
                # Some manual answers only carry ``ok``; reload the snapshot so
                # every POST returns the same complete public state.
                try:
                    self._apply(self._exchange({"action": "state"}))
                except BrowserError:
                    pass
            return self._public(self.running())

    def read(self, *, agent=True, owner=None):
        with self._io:
            answer = self._exchange({"action": "read"}, agent=agent, owner=owner)
            self._apply(answer)
            elements = []
            rows = answer.get("elements")
            if isinstance(rows, list):
                for row in rows[:500]:
                    if isinstance(row, dict) and isinstance(row.get("ref"), str):
                        elements.append({"ref": _clip(row.get("ref"), 128),
                                         "role": _clip(row.get("role"), 64),
                                         "name": _clip(row.get("name"), 300)})
            return {"text": answer.get("text") if isinstance(answer.get("text"), str) else "",
                    "elements": elements, "url": self._info["url"], "title": self._info["title"],
                    "tab": self._info["tab"]}

    def frame(self, *, agent=True, owner=None):
        with self._io:
            answer = self._exchange({"action": "frame"}, agent=agent, owner=owner)
            self._apply(answer)
            public = self._public(self.running())
        image = answer.get("image")
        if not isinstance(image, str) or not image or len(image) > MAX_FRAME:
            raise BrowserError("La capture de la page est indisponible.")
        image = "".join(image.split())
        try:
            raw = base64.b64decode(image, validate=True)
        except (binascii.Error, ValueError):
            raise BrowserError("La capture de la page est invalide.") from None
        if not raw.startswith(JPEG):
            raise BrowserError("La capture de la page n’est pas une image JPEG.")
        # The frame route consumes the full state as well as the image.
        public["image"] = image
        return public
