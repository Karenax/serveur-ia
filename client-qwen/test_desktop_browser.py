"""Browser relay checks with a child-process double; no browser is started."""
import base64
import io
import json
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
import unittest
from unittest import mock

import client
import wg_bridge
from desktop_browser import BrowserError, DesktopBrowser
from opencode_desktop import DesktopEngine, for_profile
from opencode_turn import Turn

JPEG = b"\xff\xd8\xff\xe0" + b"jpeg-body"


class Remote:
    def open(self, path, *args, **kwargs):
        if path != "/v1/models":
            raise AssertionError(path)
        return io.BytesIO(b"{}")


class _Reader:
    def __init__(self, lines):
        self.lines = lines

    def __iter__(self):
        return self

    def __next__(self):
        line = self.lines.get()
        if line is None:
            raise StopIteration
        return line


class _Writer:
    def __init__(self, child):
        self.child = child
        self.parts = []

    def write(self, text):
        self.parts.append(text)
        joined = "".join(self.parts)
        while "\n" in joined:
            line, joined = joined.split("\n", 1)
            if line.strip():
                self.child.receive(line.strip())
        self.parts = [joined]

    def flush(self):
        pass

    def close(self):
        self.child.lines.put(None)


class FakeChild:
    def __init__(self, handler):
        self.handler = handler
        self.lines = queue.Queue()
        self.stdout = _Reader(self.lines)
        self.stdin = _Writer(self)
        self.returncode = None

    def receive(self, line):
        command = json.loads(line)
        answer = self.handler(command)
        if answer is not None:
            self.lines.put(json.dumps(answer, ensure_ascii=False) + "\n")
        if command.get("action") == "close":
            self.returncode = 0
            self.lines.put(None)

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.returncode = -9
        self.lines.put(None)


class Spawn:
    def __init__(self, handler=None):
        self.calls = []
        self.commands = []
        self.child = None
        self.handler = handler or self.answer
        self.lock = threading.Lock()

    def __call__(self, command, **options):
        with self.lock:
            self.calls.append((command, options))
            self.child = FakeChild(self.handler)
            return self.child

    def answer(self, command):
        with self.lock:
            self.commands.append(dict(command))
        if command["action"] == "state":
            return {"ok": True, "url": "https://example.test/page", "title": "Recette",
                    "tabs": [{"id": "1", "title": "Recette", "url": "https://example.test/page"}],
                    "tab": "1", "downloads": [{"name": "fiche.pdf"}]}
        if command["action"] == "read":
            return {"ok": True, "text": "Texte de la page", "url": "https://example.test/page",
                    "title": "Recette", "elements": [{"ref": "e1", "role": "button", "name": "Suivant"},
                                                       {"ref": "e2", "role": "textbox", "name": "Nom"}]}
        if command["action"] == "frame":
            return {"ok": True, "image": base64.b64encode(JPEG).decode()}
        return {"ok": True, **command}


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "exe"
        self.spawn = Spawn()
        self.browser = DesktopBrowser(self.root, Path(self.directory.name) / "profil",
                                      Path(self.directory.name) / "telechargements", spawn=self.spawn)

    def open(self):
        self.browser.open()
        return self.browser

    def test_open_is_deferred_and_manual_actions_are_bounded(self):
        self.assertEqual(self.browser.state()["running"], False)
        self.assertEqual(self.spawn.calls, [])
        state = self.open().state()
        self.assertTrue(state["running"])
        self.assertFalse(state["shared"])
        self.assertEqual(state["tabs"][0]["id"], "1")
        self.assertEqual(state["downloads"], [{"name": "fiche.pdf"}])
        command, options = self.spawn.calls[0]
        self.assertEqual(command, [str(self.root / "browser" / "node" / "node.exe"),
                                   str(self.root / "browser" / "kiara_browser.cjs"),
                                   str(Path(self.directory.name) / "profil"),
                                   str(Path(self.directory.name) / "telechargements")])
        self.assertEqual(options["env"]["KIARA_CHROMIUM"],
                         str(self.root / "browser" / "chromium" / "chrome.exe"))
        self.assertTrue(options["creationflags"] == 0 or options["creationflags"] > 0)
        self.browser.command("navigate", url="https://example.test/autre")
        with self.assertRaises(BrowserError):
            self.browser.command("navigate", url="file:///secret.txt")
        with self.assertRaises(BrowserError):
            self.browser.command("navigate", url="https://example.test", extra=True)
        with self.assertRaises(BrowserError):
            self.browser.command("eval", text="alert(1)")

    def test_environment_is_cleaned_and_the_window_is_hidden(self):
        with mock.patch.dict(os.environ, {
                "NODE_OPTIONS": "--require hook.js", "NODE_PATH": "C:/hooks",
                "NODE_DEBUG": "module", "PWDEBUG": "1", "DEBUG": "pw:api",
                "PLAYWRIGHT_BROWSERS_PATH": "C:/playwright", "KIARA_TEST_KEEP": "1"}):
            spawn = Spawn()
            browser = DesktopBrowser(self.root, Path(self.directory.name) / "environnement",
                                     Path(self.directory.name) / "d3", spawn=spawn)
            self.addCleanup(browser.close)
            browser.open()
        environment = spawn.calls[0][1]["env"]
        for name in ("NODE_OPTIONS", "NODE_PATH", "NODE_DEBUG", "PWDEBUG", "DEBUG",
                     "PLAYWRIGHT_BROWSERS_PATH"):
            self.assertNotIn(name, environment)
        self.assertEqual(environment["KIARA_TEST_KEEP"], "1")
        if os.name == "nt":
            startup = spawn.calls[0][1]["startupinfo"]
            self.assertTrue(startup.dwFlags & 1)  # STARTF_USESHOWWINDOW
            self.assertEqual(startup.wShowWindow, 0)  # SW_HIDE

    def test_manual_command_always_returns_the_complete_state(self):
        self.open()
        value = self.browser.command("close_tab")
        self.assertTrue(value["ok"])
        self.assertEqual(value["running"], True)
        for name in ("shared", "url", "title", "tabs", "tab", "downloads"):
            self.assertIn(name, value)
        self.assertEqual([c["action"] for c in self.spawn.commands].count("close_tab"), 1)
        value = self.browser.command("navigate", url="https://example.test/autre")
        self.assertEqual(value["tabs"][0]["id"], "1")
        self.assertEqual(value["downloads"], [{"name": "fiche.pdf"}])

    def test_share_is_required_revocable_and_close_stops_the_child(self):
        self.open()
        with self.assertRaises(BrowserError):
            self.browser.read()
        self.browser.share(True)
        self.assertEqual(self.browser.read()["elements"][0]["ref"], "e1")
        self.browser.command("click", agent=True, x=10, y=20)
        self.browser.share(False)
        with self.assertRaises(BrowserError):
            self.browser.command("click", agent=True, x=10, y=20)
        self.browser.command("reload")
        self.browser.close()
        self.assertFalse(self.browser.running())
        self.assertFalse(self.browser.shared())
        self.assertEqual(self.browser.state()["running"], False)
        with self.assertRaises(BrowserError):
            self.browser.read()

    def test_frame_returns_state_and_jpeg_without_sharing(self):
        self.open().share(True)
        result = self.browser.frame()
        self.assertTrue(result["ok"])
        for name in ("running", "shared", "url", "title", "tabs", "tab", "downloads"):
            self.assertIn(name, result)
        self.assertNotIn("data:", result["image"])
        self.assertEqual(base64.b64decode(result["image"]), JPEG)

        # The Bureau view reads the frame without any sharing.
        self.browser.share(False)
        direct = self.browser.frame(agent=False)
        self.assertEqual(direct["image"], result["image"])
        self.assertFalse(direct["shared"])
        with self.assertRaises(BrowserError):
            self.browser.frame()

        def broken(_):
            return {"ok": True, "image": base64.b64encode(b"<html>").decode()}

        browser = DesktopBrowser(self.root, Path(self.directory.name) / "p2",
                                 Path(self.directory.name) / "d2", spawn=Spawn(broken))
        browser.open()
        browser.share(True)
        with self.assertRaises(BrowserError):
            browser.frame()
        browser.close()


class BrowserConnectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "exe"
        self.spawn = Spawn()
        self.browser = DesktopBrowser(self.root, Path(self.directory.name) / "profil",
                                      Path(self.directory.name) / "telechargements", spawn=self.spawn)

    def preference(self):
        with self.browser.connection_path.open(encoding="utf-8") as stream:
            return json.load(stream)

    def test_direct_is_the_default_and_the_preference_is_outside_web_data(self):
        self.assertEqual(self.browser.connection(), "direct")
        self.assertEqual(self.browser.state()["connection"], "direct")
        self.assertFalse(self.browser.connection_path.is_relative_to(self.browser.profile))
        self.browser.set_connection("direct")
        self.assertEqual(self.spawn.calls, [])

    def test_wireguard_change_stops_and_relaunches_with_the_proxy_environment(self):
        token = "a" * 43
        self.browser.tunnel = lambda: (41234, token)
        self.browser.open()
        self.browser.share(True)
        calls = len(self.spawn.calls)
        with mock.patch.object(DesktopBrowser, "_check_proxy") as check:
            value = self.browser.set_connection("wireguard")
        check.assert_called_once_with(41234, token)
        self.assertTrue(value["running"])
        self.assertFalse(value["shared"])
        self.assertEqual(value["connection"], "wireguard")
        self.assertGreater(len(self.spawn.calls), calls)
        environment = self.spawn.calls[-1][1]["env"]
        self.assertEqual(environment["KIARA_BROWSER_CONNECTION"], "wireguard")
        self.assertEqual(environment["KIARA_BROWSER_PROXY_PORT"], "41234")
        self.assertEqual(environment["KIARA_BROWSER_PROXY_TOKEN"], token)
        self.assertEqual(self.preference(), {"connection": "wireguard"})
        self.assertEqual(self.browser.connection(), "wireguard")

    def test_failed_wireguard_switch_persists_without_direct_fallback(self):
        self.browser.open()
        self.browser.share(True)

        def missing():
            raise ValueError("Le tunnel WireGuard est indisponible.")

        self.browser.tunnel = missing
        with self.assertRaises(BrowserError):
            self.browser.set_connection("wireguard")
        self.assertFalse(self.browser.running())
        self.assertFalse(self.browser.shared())
        self.assertEqual(self.browser.connection(), "wireguard")
        self.assertEqual(self.preference(), {"connection": "wireguard"})
        calls = len(self.spawn.calls)
        with self.assertRaises(BrowserError):
            self.browser.open()
        self.assertEqual(len(self.spawn.calls), calls)

    def test_direct_removes_any_inherited_proxy_secret(self):
        with mock.patch.dict(os.environ, {"KIARA_BROWSER_CONNECTION": "wireguard",
                                          "KIARA_BROWSER_PROXY_PORT": "1",
                                          "KIARA_BROWSER_PROXY_TOKEN": "b" * 43}):
            self.browser.open()
        environment = self.spawn.calls[-1][1]["env"]
        self.assertEqual(environment["KIARA_BROWSER_CONNECTION"], "direct")
        self.assertNotIn("KIARA_BROWSER_PROXY_PORT", environment)
        self.assertNotIn("KIARA_BROWSER_PROXY_TOKEN", environment)

    def test_health_requires_authentication_and_no_content(self):
        class Response:
            def __init__(self, status):
                self.status = status

            def read(self, _):
                return b""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class Opener:
            def __init__(self, status):
                self.status = status
                self.request = None

            def open(self, request, timeout=None):
                self.request = request
                return Response(self.status)

        opener = Opener(204)
        with mock.patch("desktop_browser.urllib.request.build_opener", return_value=opener):
            DesktopBrowser._check_proxy(43210, "c" * 43)
        expected = "Basic " + base64.b64encode(("kiara:" + "c" * 43).encode()).decode()
        self.assertEqual(opener.request.get_header("Proxy-authorization"), expected)
        self.assertEqual(opener.request.full_url, "http://127.0.0.1:43210/kiara-browser-health")
        with mock.patch("desktop_browser.urllib.request.build_opener",
                        return_value=Opener(200)):
            with self.assertRaises(BrowserError):
                DesktopBrowser._check_proxy(43210, "c" * 43)

    def test_bridge_receives_a_distinct_browser_token_and_port(self):
        class Process:
            def __init__(self):
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO((json.dumps({"ready": True, "port": 41000,
                                                      "browser_port": 41001}) + "\n").encode())
                self.returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout=None):
                return 0

            def kill(self):
                pass

        profile = {"url": "wireguard://10.77.0.1:8766", "transport": "wireguard",
                   "token": "qwen_" + "a" * 16 + "_" + "b" * 43,
                   "wireguard": {"private_key": base64.b64encode(b"k" * 32).decode(),
                                 "server_public_key": base64.b64encode(b"s" * 32).decode(),
                                 "preshared_key": base64.b64encode(b"p" * 32).decode(),
                                 "address": "10.77.0.2/32", "endpoint": "203.0.113.5:51820"}}
        process = Process()
        with mock.patch("wg_bridge.bridge_executable", return_value=Path("bridge.exe")), \
                mock.patch("wg_bridge.subprocess.Popen", return_value=process):
            bridge = wg_bridge.Bridge(profile)
        try:
            self.assertEqual(bridge.browser_port, 41001)
            self.assertNotEqual(bridge.browser_token, bridge.key)
            self.assertEqual(len(bridge.browser_token), 43)
            payload = json.loads(process.stdin.getvalue())
            self.assertEqual(payload["browser_token"], bridge.browser_token)
        finally:
            bridge.close()

    def test_remote_reuses_one_browser_tunnel_without_changing_the_endpoint(self):
        profile = {"url": "wireguard://10.77.0.1:8766", "transport": "wireguard",
                   "token": "qwen_" + "a" * 16 + "_" + "b" * 43,
                   "wireguard": {"private_key": base64.b64encode(b"k" * 32).decode(),
                                 "server_public_key": base64.b64encode(b"s" * 32).decode(),
                                 "preshared_key": base64.b64encode(b"p" * 32).decode(),
                                 "address": "10.77.0.2/32", "endpoint": "203.0.113.5:51820"}}

        class FakeBridge:
            created = 0
            closed = 0

            def __init__(self, _):
                FakeBridge.created += 1
                self.process = type("Process", (), {"poll": lambda _: None})()
                self.browser_port = 41001
                self.browser_token = "d" * 43

            def close(self):
                FakeBridge.closed += 1

        remote = client.Remote(profile)
        endpoint = remote.endpoint
        with mock.patch("client.Bridge", FakeBridge):
            self.assertEqual(remote.browser_tunnel(), (41001, "d" * 43))
            self.assertEqual(remote.browser_tunnel(), (41001, "d" * 43))
        self.assertEqual(FakeBridge.created, 1)
        self.assertEqual(remote.endpoint, endpoint)
        remote.close()
        self.assertEqual(FakeBridge.closed, 1)


class AuthTests(unittest.TestCase):
    class Handler:
        def __init__(self, local=True, session=True, origin=None, host="127.0.0.1:1234"):
            self.local = local
            self.session = session
            self.headers = {"Host": host}
            if origin is not None:
                self.headers["Origin"] = origin

        def local_request(self):
            return self.local

        def local_session(self, name, cookie):
            return self.session and name == "kiara_chat"

    class Engine:
        class Browser:
            pass

        browser = Browser()

    def test_session_is_required_and_api_keys_are_ignored(self):
        handler = self.Handler()
        self.assertTrue(client.browser_read_allowed(handler, "cookie", self.Engine()))
        self.assertFalse(client.browser_read_allowed(self.Handler(session=False), "cookie", self.Engine()))
        self.assertFalse(client.browser_read_allowed(self.Handler(local=False), "cookie", self.Engine()))
        self.assertFalse(client.browser_read_allowed(handler, "cookie", None))
        self.assertFalse(client.browser_read_allowed(handler, "cookie", type("E", (), {"browser": None})()))
        handler.headers["Authorization"] = "Bearer api-key"
        self.assertFalse(client.browser_write_allowed(handler, "cookie", self.Engine()))

    def test_post_requires_the_exact_loopback_origin(self):
        engine = self.Engine()
        self.assertTrue(client.browser_write_allowed(self.Handler(origin="http://127.0.0.1:1234"),
                                                     "cookie", engine))
        self.assertFalse(client.browser_write_allowed(self.Handler(origin="http://127.0.0.1:9999"),
                                                      "cookie", engine))
        self.assertFalse(client.browser_write_allowed(self.Handler(origin="https://kiara.example"),
                                                      "cookie", engine))
        self.assertFalse(client.browser_write_allowed(self.Handler(origin=None), "cookie", engine))


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.spawn = Spawn()
        self.browser = DesktopBrowser(Path(self.directory.name), Path(self.directory.name) / "profil",
                                      Path(self.directory.name) / "downloads", spawn=self.spawn)
        self.browser.open()
        self.body = {"conversation_id": "discussion", "turn_id": "a" * 32,
                     "messages": [{"role": "user", "content": "regarde la page"}]}

    def turn(self):
        turn = Turn(Remote(), self.body, self.body["turn_id"], browser=self.browser)
        self.addCleanup(turn.cancel)
        return turn

    def test_tools_require_sharing_at_the_start_of_the_turn(self):
        before = self.turn()
        self.browser.share(True)
        self.assertEqual(before.tool_names(), ["kiara_rechercher"])
        self.assertNotIn("lire_page", [t["name"] for t in before.mcp({"method": "tools/list"})["tools"]])
        turn = self.turn()
        names = [t["name"] for t in turn.mcp({"method": "tools/list"})["tools"]]
        for name in ("lire_page", "naviguer", "cliquer", "remplir", "defiler"):
            self.assertIn(name, names)
        self.assertNotIn("capturer_page", names)
        self.assertIn("kiara_lire_page", turn.tool_names())
        turn.vision = True
        self.assertIn("capturer_page", [t["name"] for t in turn.mcp({"method": "tools/list"})["tools"]])
        self.assertIn("kiara_capturer_page", turn.tool_names())
        self.browser.share(False)
        self.assertEqual(turn.tool_names(), ["kiara_rechercher"])
        with self.assertRaises(ValueError):
            turn.mcp({"method": "tools/call", "params": {"name": "lire_page", "arguments": {}}})

    def test_read_scroll_and_vision_without_approval(self):
        self.browser.share(True)
        turn = self.turn()
        turn.vision = True
        read = turn.mcp({"method": "tools/call", "params": {"name": "lire_page", "arguments": {}}})
        self.assertIn("Texte de la page", read["content"][0]["text"])
        result = turn.mcp({"method": "tools/call", "params": {"name": "defiler", "arguments": {"dy": 120}}})
        self.assertTrue(json.loads(result["content"][0]["text"])["effectue"])
        self.assertIn("scroll", [c["action"] for c in self.spawn.commands])
        self.assertIsNone(turn.approval)

    def approve(self, call, decision="once"):
        result = []
        before = len(self.spawn.commands)
        self.last_approval = None
        worker = threading.Thread(target=lambda: result.append(call()))
        worker.start()
        self.addCleanup(worker.join, 3)
        end = time.monotonic() + 2
        while self.turn_for_approval.approval is None and time.monotonic() < end:
            time.sleep(.01)
        self.assertIsNotNone(self.turn_for_approval.approval)
        self.last_approval = dict(self.turn_for_approval.approval)
        self.assertEqual([], [c for c in self.spawn.commands[before:]
                               if c["action"] in ("activate", "fill", "navigate")])
        ticket = self.turn_for_approval.approval["request_id"]
        self.assertTrue(self.turn_for_approval.decide(ticket, decision))
        worker.join(2)
        return json.loads(result[0]["content"][0]["text"])

    def test_click_and_fill_need_approval_and_recheck_state(self):
        self.browser.share(True)
        turn = self.turn_for_approval = self.turn()
        value = self.approve(lambda: turn.mcp({"method": "tools/call",
                             "params": {"name": "cliquer", "arguments": {"ref": "e1"}}}))
        self.assertTrue(value["effectue"])
        self.assertIn("activate", [c["action"] for c in self.spawn.commands])
        description = self.last_approval["description"]
        self.assertIn("example.test", description)
        self.assertIn("Suivant", description)
        self.assertIn("bouton", description)
        self.assertNotIn("e1", description)

        turn = self.turn_for_approval = self.turn()
        value = self.approve(lambda: turn.mcp({"method": "tools/call",
                             "params": {"name": "remplir", "arguments": {"ref": "e2", "text": "bonjour"}}}))
        self.assertTrue(value["effectue"])
        description = self.last_approval["description"]
        self.assertIn("Nom", description)
        self.assertIn("champ de saisie", description)
        self.assertIn("bonjour", description)
        self.assertNotIn("e2", description)
        fill = [c for c in self.spawn.commands if c["action"] == "fill"][-1]
        self.assertEqual((fill["ref"], fill["text"]), ("e2", "bonjour"))

    def test_revocation_then_new_share_invalidates_old_agreements(self):
        self.browser.share(True)
        turn = self.turn()
        self.assertTrue(turn.browser_available())
        self.browser.share(False)
        self.browser.share(True)
        self.assertFalse(turn.browser_available())
        self.assertEqual(turn.tool_names(), ["kiara_rechercher"])
        with self.assertRaises(ValueError):
            turn.mcp({"method": "tools/call", "params": {"name": "lire_page", "arguments": {}}})

    def test_only_one_turn_holds_the_share(self):
        self.browser.share(True)
        first = self.turn()
        self.assertTrue(first.browser_available())
        other = Turn(Remote(), {**self.body, "turn_id": "b" * 32}, "b" * 32, browser=self.browser)
        self.addCleanup(other.cancel)
        self.assertFalse(other.browser_available())
        self.assertEqual(other.tool_names(), ["kiara_rechercher"])
        first.cancel()
        third = self.turn()
        self.assertTrue(third.browser_available())

    def test_changed_element_is_refused_before_sending(self):
        reads = []

        def handler(command):
            if command["action"] == "read":
                reads.append(command)
                name = "Supprimer" if len(reads) > 1 else "Suivant"
                return {"ok": True, "text": "", "url": "https://example.test/page", "title": "Recette",
                        "elements": [{"ref": "e1", "role": "button", "name": name}]}
            return {"ok": True, "url": "https://example.test/page", "title": "Recette",
                    "tabs": [{"id": "1", "title": "Recette", "url": "https://example.test/page"}],
                    "tab": "1", "downloads": []}

        spawn = Spawn(handler)
        browser = DesktopBrowser(Path(self.directory.name), Path(self.directory.name) / "revalidation",
                                 Path(self.directory.name) / "downloads", spawn=spawn)
        browser.open()
        browser.share(True)
        self.addCleanup(browser.close)
        turn = Turn(Remote(), self.body, self.body["turn_id"], browser=browser)
        self.addCleanup(turn.cancel)
        self.turn_for_approval = turn
        value = self.approve(lambda: turn.mcp({"method": "tools/call",
                             "params": {"name": "cliquer", "arguments": {"ref": "e1"}}}))
        self.assertFalse(value["effectue"])
        self.assertIn("changé", value["message"])
        self.assertNotIn("activate", [c["action"] for c in spawn.commands])

    def test_revocation_while_waiting_cancels_the_action(self):
        self.browser.share(True)
        turn = self.turn_for_approval = self.turn()
        result = []
        worker = threading.Thread(target=lambda: result.append(turn.mcp({"method": "tools/call",
                             "params": {"name": "naviguer", "arguments": {"url": "https://example.test/"}}})))
        worker.start()
        self.addCleanup(worker.join, 3)
        end = time.monotonic() + 2
        while turn.approval is None and time.monotonic() < end:
            time.sleep(.01)
        self.assertIsNotNone(turn.approval)
        self.browser.share(False)
        worker.join(2)
        self.assertFalse(worker.is_alive())
        value = json.loads(result[0]["content"][0]["text"])
        self.assertFalse(value.get("effectue", False))
        self.assertIn("autoris", value.get("message", ""))
        self.assertNotIn("navigate", [c["action"] for c in self.spawn.commands])

    def test_capture_requires_approval_and_a_vision_model(self):
        self.browser.share(True)
        turn = self.turn_for_approval = self.turn()
        with self.assertRaises(ValueError):
            turn.mcp({"method": "tools/call", "params": {"name": "capturer_page", "arguments": {}}})
        turn.vision = True

        def call():
            return turn.mcp({"method": "tools/call", "params": {"name": "capturer_page", "arguments": {}}})

        result = []
        worker = threading.Thread(target=lambda: result.append(call()))
        worker.start()
        self.addCleanup(worker.join, 3)
        end = time.monotonic() + 2
        while turn.approval is None and time.monotonic() < end:
            time.sleep(.01)
        self.assertIn("non fiable", turn.approval["description"])
        self.assertTrue(turn.decide(turn.approval["request_id"], "once"))
        worker.join(2)
        image = result[0]["content"][0]
        self.assertEqual(image["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(image["data"]), JPEG)


class EngineTests(unittest.TestCase):
    def test_profile_downloads_are_isolated_under_kiara(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "bureau.dpapi"
            with mock.patch.dict(os.environ, {
                    "KIARA_OPENCODE_PROFILE": "bureau",
                    "KIARA_OPENCODE_EXE": str(Path(folder) / "opencode.exe"),
                    "USERPROFILE": folder, "HOME": folder}), \
                    mock.patch.object(DesktopBrowser, "installed", return_value=True):
                engine = for_profile(Remote(), profile, lambda payload, **_: payload)
            self.assertIsNotNone(engine)
            self.addCleanup(engine.close)
            self.assertIsNotNone(engine.browser)
            self.assertEqual(engine.browser.downloads,
                             Path(folder) / "Downloads" / "Kiara" / "bureau")
            self.assertEqual(engine.browser.node,
                             engine.browser.root / "browser" / "node" / "node.exe")

    def test_profile_without_installed_browser_has_no_browser(self):
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "bureau.dpapi"
            with mock.patch.dict(os.environ, {
                    "KIARA_OPENCODE_PROFILE": "bureau",
                    "KIARA_OPENCODE_EXE": str(Path(folder) / "opencode.exe"),
                    "USERPROFILE": folder, "HOME": folder}), \
                    mock.patch.object(DesktopBrowser, "installed", return_value=False):
                engine = for_profile(Remote(), profile, lambda payload, **_: payload)
            self.assertIsNotNone(engine)
            self.addCleanup(engine.close)
            self.assertIsNone(engine.browser)

    def test_relay_close_stops_the_shared_browser(self):
        with tempfile.TemporaryDirectory() as folder:
            spawn = Spawn()
            browser = DesktopBrowser(Path(folder), Path(folder) / "p", Path(folder) / "d", spawn=spawn)
            browser.open()
            browser.share(True)
            engine = DesktopEngine(Remote(), None, Path(folder) / "profil.dpapi", "assistant")
            engine.browser = browser
            engine.close()
            self.assertFalse(browser.running())
            self.assertFalse(browser.shared())
            self.assertIn("close", [c["action"] for c in spawn.commands])


if __name__ == "__main__":
    unittest.main()
