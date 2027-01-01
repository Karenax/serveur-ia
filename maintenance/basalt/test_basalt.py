"""Tests hors ligne de l'adaptateur et du superviseur Basalt.

Aucun moteur, aucune console et aucune écriture de production : les profils et
dossiers d'état sont temporaires, et le handler natif est simulé.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import http.server
import secrets
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import kiara_basalt as supervisor
import kiara_maya_handoff as handoff
import kiara_server as adapter


def sample_profile(directory: Path, **overrides):
    profile = {
        "model_name": "Mistral-5-Nano-Uncensored-Basalt",
        "model_label": "Mistral 5 Nano Uncensored (Basalt)",
        "exe": str(directory / "bin" / "basalt.exe"),
        "model": str(directory / "model.basalt"),
        "args": ["--max-context", "524288", "--gpu", "0", "--kv", "int8"],
        "host": "127.0.0.1",
        "port": 8080,
        "env": {"BT_TEST": "1"},
        "log": str(directory / "engine.log"),
        "api_key": "",
    }
    profile.update(overrides)
    return profile


def write_profile(directory: Path, profile) -> Path:
    path = directory / "basalt.json"
    path.write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
    return path


class ProfileTests(unittest.TestCase):
    def test_native_argv_converts_without_config_or_serve_server(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            path = write_profile(directory, sample_profile(directory))
            argv = adapter.build_native_argv(adapter.load_profile(path))
        self.assertIn("--engine-bin", argv)
        self.assertIn("--model", argv)
        self.assertIn("--alias", argv)
        self.assertEqual(argv[argv.index("--alias") + 1], "Mistral-5-Nano-Uncensored-Basalt")
        self.assertEqual(argv[argv.index("--host") + 1], "127.0.0.1")
        self.assertEqual(argv[argv.index("--port") + 1], "8080")
        self.assertIn("524288", argv)
        self.assertNotIn("serve.server", argv)
        self.assertNotIn("--config", argv)

    def test_pool_workers_auto_is_left_to_native_default(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            profile = sample_profile(directory, args=["--pool-workers", "auto", "--gpu", "0"])
            argv = adapter.build_native_argv(profile)
        self.assertNotIn("--pool-workers", argv)
        self.assertNotIn("auto", argv)

    def test_reserved_flags_are_refused(self):
        with tempfile.TemporaryDirectory() as name:
            profile = sample_profile(Path(name), args=["--host", "0.0.0.0"])
            with self.assertRaises(ValueError):
                adapter.build_native_argv(profile)

    def test_non_loopback_is_refused(self):
        with tempfile.TemporaryDirectory() as name:
            profile = sample_profile(Path(name), host="0.0.0.0")
            with self.assertRaises(ValueError):
                adapter.validate_profile(profile)

    def test_missing_model_name_is_refused(self):
        with tempfile.TemporaryDirectory() as name:
            profile = sample_profile(Path(name))
            profile.pop("model_name")
            with self.assertRaises(ValueError):
                adapter.validate_profile(profile)

    def test_optional_api_key_is_forwarded(self):
        with tempfile.TemporaryDirectory() as name:
            profile = sample_profile(Path(name), api_key="secret")
            argv = adapter.build_native_argv(profile)
        self.assertEqual(argv[argv.index("--api-key") + 1], "secret")

    def test_disk_conversation_cache_is_never_forwarded(self):
        with tempfile.TemporaryDirectory() as name:
            profile = sample_profile(Path(name), args=[
                "--max-context", "524288", "--kv", "int8",
                "--conversation-cache-disk-mib", "1024",
                "--conversation-cache-dir", r"C:\cache"])
            argv = adapter.build_native_argv(profile)
        self.assertNotIn("--conversation-cache-disk-mib", argv)
        self.assertNotIn("--conversation-cache-dir", argv)
        self.assertNotIn(r"C:\cache", argv)
        self.assertNotIn("1024", argv)

    def test_await_supervisor_requires_go(self):
        self.assertTrue(adapter.await_supervisor(io.StringIO("GO\n")))
        self.assertTrue(adapter.await_supervisor(io.StringIO(" go \n")))
        self.assertFalse(adapter.await_supervisor(io.StringIO("NON\n")))
        self.assertFalse(adapter.await_supervisor(io.StringIO("")))


class EnrichmentTests(unittest.TestCase):
    def test_health_keeps_native_loaded_and_context(self):
        body = {"status": "ok", "service": "basalt", "model": "alias",
                "loaded": False, "max_context": 524288}
        out = adapter.enrich_payload(body, adapter.metadata_for(
            adapter.validate_profile(sample_profile(Path(".")))), loaded=True, health=True)
        self.assertFalse(out["loaded"])
        self.assertEqual(out["max_context"], 524288)
        self.assertEqual(out["service"], "basalt")
        self.assertEqual(out["family"], "nemochonk")
        self.assertEqual(out["version"], "0.3.18")
        self.assertEqual(out["thinking_levels"], ["low", "high", "max"])
        self.assertTrue(out["history_thinking"])
        self.assertEqual(out["vision"], "dynamic")
        self.assertFalse(out["video"])

    def test_metadata_advertises_model_defaults(self):
        metadata = adapter.metadata_for(adapter.validate_profile(sample_profile(Path("."))))
        self.assertEqual(metadata["thinking_default"], "high")
        self.assertEqual(metadata["thinking"]["default"], "high")
        self.assertEqual(metadata["defaults"]["reasoning_effort"], "high")
        self.assertEqual(metadata["defaults"]["temperature"], 1.0)
        self.assertEqual(metadata["defaults"]["top_p"], 1.0)
        self.assertEqual(metadata["defaults"]["min_p"], 0.005)
        self.assertFalse(metadata["videos"])
        self.assertFalse(metadata["video"])
        self.assertEqual(metadata["max_text_file"], 2097152)

    def test_native_log_is_redirected_without_conversation_cache(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            profile = adapter.validate_profile(
                sample_profile(directory, log=str(directory / "run" / "engine.log")))
            fake = mock.Mock()
            fake.model_config.return_value = {"log": r"C:\Users\x\.cache\basalt\a\engine.log"}
            serve = mock.Mock()
            serve.engine.modelfile = fake
            with mock.patch.dict(sys.modules, {"serve": serve, "serve.engine": serve.engine}):
                adapter.configure_native_log(profile)
                config = fake.model_config(None, None)
                root = fake.cache_root()
            self.assertEqual(config["log"], str(directory / "run" / "engine.log"))
            self.assertEqual(Path(root), directory / "run")
            argv = adapter.build_native_argv(profile)
        self.assertNotIn("--conversation-cache-disk-mib", argv)

    def test_status_does_not_replace_native_vision_object(self):
        body = {"service": "basalt", "model": "alias", "loaded": True,
                "vision": {"enabled": True}}
        out = adapter.enrich_payload(body, adapter.metadata_for(
            adapter.validate_profile(sample_profile(Path(".")))))
        self.assertEqual(out["vision"], {"enabled": True})
        self.assertEqual(out["vision_mode"], "dynamic")


class WrapperTests(unittest.TestCase):
    class FakeBase:
        def __init__(self):
            self.events = []

        def _json(self, code, obj, headers=None):
            self.events.append((code, obj, headers))

        def do_GET(self):
            self._json(200, {"status": "ok", "service": "basalt", "model": "alias",
                             "loaded": True, "max_context": 524288,
                             "vision": {"enabled": True}})

        def do_POST(self):
            self._json(200, {"native": True})

    def make_wrapper(self):
        def make_handler(target, surface=None, web_port=None, api_script=b""):
            return self.FakeBase
        metadata = adapter.metadata_for(adapter.validate_profile(sample_profile(Path("."))))
        return adapter._wrap_make_handler(make_handler, metadata)(None)

    def new_handler(self):
        handler = object.__new__(self.make_wrapper())
        handler.events = []
        return handler

    def test_safe_get_is_served_and_enriched(self):
        handler = self.new_handler()
        handler.path = "/health"
        handler.do_GET()
        code, body, _ = handler.events[-1]
        self.assertEqual(code, 200)
        self.assertEqual(body["family"], "nemochonk")
        self.assertTrue(body["loaded"])

    def test_admin_get_is_denied_before_native(self):
        handler = self.new_handler()
        handler.path = "/shutdown"
        handler.do_GET()
        self.assertEqual(handler.events[-1][0], 404)
        self.assertEqual(len(handler.events), 1)

    def test_native_inference_post_passes_through(self):
        handler = self.new_handler()
        handler.path = "/v1/messages"
        handler.do_POST()
        self.assertEqual(handler.events[-1][1], {"native": True})

    def test_mutation_post_and_delete_are_denied(self):
        handler = self.new_handler()
        handler.path = "/shutdown"
        handler.do_POST()
        handler.path = "/api/pricing"
        handler.do_POST()
        handler.do_DELETE()
        self.assertEqual([event[0] for event in handler.events], [404, 404, 404])

    def test_route_helpers(self):
        self.assertTrue(adapter.get_allowed("/metrics?requests=all"))
        self.assertTrue(adapter.get_allowed("/web/monitor.js"))
        self.assertTrue(adapter.get_allowed("/fonts/geist.woff2"))
        self.assertFalse(adapter.get_allowed("/api/pricing"))
        self.assertTrue(adapter.post_allowed("/v1/messages/count_tokens"))
        self.assertFalse(adapter.post_allowed("/sleep"))


class SupervisorDecisionTests(unittest.TestCase):
    def test_launch_command_keeps_launcher_literals(self):
        space = {"config": Path(r"D:\Kiara\donnees-lanceur\basalt\basalt.json"),
                 "host": "127.0.0.1", "port": 8080}
        command = supervisor.launch_command(space)
        self.assertIn("--await-supervisor", command)
        self.assertIn("serve.server", command)
        self.assertIn("--config", command)
        self.assertEqual(command[command.index("--config") + 1], str(space["config"]))
        self.assertTrue(command[0].endswith("python.exe"))

    def test_engine_ready_requires_basalt_loaded_and_alias(self):
        self.assertTrue(supervisor.engine_ready(
            {"service": "basalt", "loaded": True, "model": "alias"}, "alias"))
        self.assertFalse(supervisor.engine_ready(
            {"service": "basalt", "loaded": False, "model": "alias"}, "alias"))
        self.assertFalse(supervisor.engine_ready(
            {"service": "maya", "loaded": True, "model": "alias"}, "alias"))
        self.assertFalse(supervisor.engine_ready(
            {"service": "basalt", "loaded": True, "model": "other"}, "alias"))

    def test_zero_free_c_disk_never_stops_and_free_ram_threshold_stays_active(self):
        self.assertFalse(supervisor.guard_breached(100, 20, 100))
        self.assertFalse(supervisor.guard_breached(100, 20, 39))
        # C: totalement plein : mesure informative seulement, aucun arrêt.
        self.assertFalse(supervisor.guard_breached(100, 20, 0))
        # RAM globale utilisée : plus de plafond, mesure publiée seulement.
        self.assertFalse(supervisor.guard_breached(189.19, 66.67, 0))
        self.assertFalse(supervisor.guard_breached(400, 66.67, 39))
        self.assertFalse(supervisor.guard_breached(400, 66.67, None))
        # Le seuil de RAM libre reste actif, C: plein compris.
        self.assertTrue(supervisor.guard_breached(100, 5, 0))
        # C: illisible : le contrôle de RAM libre reste actif.
        self.assertFalse(supervisor.guard_breached(100, 20, None))
        self.assertTrue(supervisor.guard_breached(100, 5, None))

    def test_machine_guard_reports_c_disk_without_breaching(self):
        memory = mock.Mock(total=200 * 2 ** 30, available=100 * 2 ** 30)
        usage = mock.Mock(free=0)
        fake = mock.Mock(virtual_memory=mock.Mock(return_value=memory),
                         disk_usage=mock.Mock(return_value=usage))
        with mock.patch.object(supervisor, "psutil", fake):
            used, free, disk = supervisor.machine_guard()
        self.assertAlmostEqual(used, 100.0)
        self.assertAlmostEqual(free, 100.0)
        self.assertAlmostEqual(disk, 0.0)
        self.assertFalse(supervisor.guard_breached(used, free, disk))

    def test_health_lost_after_thirty_seconds_only(self):
        watch = supervisor.HealthWatch(30)
        self.assertFalse(watch.observe(True, now=0))
        self.assertFalse(watch.observe(False, now=1))
        self.assertFalse(watch.observe(False, now=30.9))
        self.assertTrue(watch.observe(False, now=31.1))
        self.assertFalse(watch.observe(True, now=32))
        self.assertFalse(watch.observe(False, now=33))
        self.assertFalse(watch.observe(False, now=62.9))
        self.assertTrue(watch.observe(False, now=63.1))
        self.assertFalse(supervisor.HealthWatch(30).observe(True, now=100))

    def test_unloaded_native_engine_gets_one_bounded_probe(self):
        recovery = supervisor.NativeRecovery()
        cfg = {"model_name": "nano"}
        health = {"service": "basalt", "model": "nano", "loaded": False}
        release = threading.Event()
        with mock.patch.object(supervisor, "validate_chat", side_effect=lambda *a: release.wait(5)) as probe:
            for other in ({}, {**health, "service": "maya"}, {**health, "loaded": True}):
                self.assertFalse(recovery.waiting(other, "http://localhost", cfg, 0))
            self.assertTrue(recovery.waiting(health, "http://localhost", cfg, 1))
            self.assertTrue(recovery.waiting(health, "http://localhost", cfg, 119))
            self.assertFalse(recovery.waiting(health, "http://localhost", cfg, 121))
            release.set()
            recovery.thread.join(5)
            self.assertEqual(recovery.result, "valide")
            self.assertFalse(recovery.waiting(health, "http://localhost", cfg, 150))
            probe.assert_called_once()

    def test_fallback_is_refused_for_planned_stop_and_guards(self):
        base = dict(ready=True, exit_code=1, guard_stop=False, planned_stop=False,
                    port_free=True, pointer_ours_value=True, console_free=True)
        self.assertTrue(supervisor.should_fallback(**base))
        self.assertFalse(supervisor.should_fallback(**{**base, "planned_stop": True}))
        self.assertFalse(supervisor.should_fallback(**{**base, "guard_stop": True}))
        self.assertFalse(supervisor.should_fallback(**{**base, "port_free": False}))
        self.assertFalse(supervisor.should_fallback(**{**base, "console_free": False}))
        self.assertFalse(supervisor.should_fallback(**{**base, "pointer_ours_value": False}))
        self.assertFalse(supervisor.should_fallback(**{**base, "fallback_allowed": False}))

    def test_startup_failure_allows_fallback_but_exit_zero_does_not(self):
        base = dict(ready=False, exit_code=None, guard_stop=False, planned_stop=False,
                    port_free=True, pointer_ours_value=True, console_free=True)
        self.assertTrue(supervisor.should_fallback(**base))
        self.assertFalse(supervisor.should_fallback(**{**base, "exit_code": 0}))
        self.assertTrue(supervisor.should_fallback(**{**base, "exit_code": 3}))

    def test_isolated_settings_do_not_touch_production(self):
        with tempfile.TemporaryDirectory() as name, mock.patch.dict(os.environ, {
            "KIARA_BASALT_HOME": name,
            "KIARA_BASALT_RUN_DIR": str(Path(name) / "run"),
            "KIARA_BASALT_CONFIG": str(Path(name) / "run" / "custom.json"),
            "KIARA_BASALT_CONSOLE": "http://127.0.0.1:18765",
            "KIARA_BASALT_PORT": "18080",
        }, clear=False):
            space = supervisor.settings()
        self.assertEqual(space["run_dir"], Path(name) / "run")
        self.assertEqual(space["config"], Path(name) / "run" / "custom.json")
        self.assertEqual(space["console"], "http://127.0.0.1:18765")
        self.assertEqual(space["port"], 18080)

    def test_fallback_only_from_production_or_explicit_false_env(self):
        prod = {"home": supervisor.PROD_HOME, "run_dir": supervisor.PROD_RUN_DIR,
                "pointer": supervisor.PROD_POINTER, "console": supervisor.CONSOLE,
                "host": supervisor.HOST, "port": supervisor.PORT}
        isolated = {**prod, "run_dir": Path(r"D:\temp\basalt-run")}
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KIARA_BASALT_NO_FALLBACK", None)
            self.assertTrue(supervisor.fallback_permitted(prod))
            self.assertFalse(supervisor.fallback_permitted(isolated))
        with mock.patch.dict(os.environ, {"KIARA_BASALT_NO_FALLBACK": "1"}):
            self.assertFalse(supervisor.fallback_permitted(prod))
            self.assertFalse(supervisor.fallback_permitted(isolated))
        with mock.patch.dict(os.environ, {"KIARA_BASALT_NO_FALLBACK": "0"}):
            self.assertTrue(supervisor.fallback_permitted(isolated))

    def test_externally_written_stopped_status_is_planned(self):
        with tempfile.TemporaryDirectory() as name:
            space = {"state": Path(name) / "state.json"}
            supervisor.write_json(space["state"], {"status": "erreur"})
            self.assertFalse(supervisor.state_reports_stopped(space))
            supervisor.write_json(space["state"], {"status": "arrêté"})
            self.assertTrue(supervisor.state_reports_stopped(space))
            supervisor.write_json(space["state"], {"status": "stopped"})
            self.assertTrue(supervisor.state_reports_stopped(space))

    def test_startup_fallback_needs_production_free_pointer_and_port(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            space = {"home": directory, "run_dir": directory / "run",
                     "pointer": directory / "session.json", "console": supervisor.CONSOLE,
                     "host": "127.0.0.1", "port": 18080}
            with mock.patch.dict(os.environ, {"KIARA_BASALT_NO_FALLBACK": "0"}), \
                    mock.patch.object(supervisor, "port_available", return_value=True):
                self.assertTrue(supervisor.startup_fallback_allowed(space))
                with mock.patch.object(supervisor, "pointer_conflict", return_value=True):
                    self.assertFalse(supervisor.startup_fallback_allowed(space))
            with mock.patch.dict(os.environ, {"KIARA_BASALT_NO_FALLBACK": "0"}), \
                    mock.patch.object(supervisor, "port_available", return_value=False):
                self.assertFalse(supervisor.startup_fallback_allowed(space))
            with mock.patch.dict(os.environ, {"KIARA_BASALT_NO_FALLBACK": "1"}), \
                    mock.patch.object(supervisor, "port_available", return_value=True):
                self.assertFalse(supervisor.startup_fallback_allowed(space))

    def test_maya_launch_keeps_basalt_pointer(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            run_dir, pointer = directory / "basalt", directory / "session.json"
            maya_python, maya_supervisor = directory / "maya.exe", directory / "maya.py"
            handoff = directory / "handoff.py"
            for path in (maya_python, maya_supervisor, handoff):
                path.write_text("", encoding="utf-8")
            identity_value = {"pid": 900, "created": 1000.0}
            supervisor.write_json(pointer, {"directory": str(run_dir), "worker": identity_value})
            space = {"run_dir": run_dir, "pointer": pointer,
                     "state": directory / "state.json", "console": supervisor.CONSOLE,
                     "host": "127.0.0.1", "port": 18080}
            state = {"supervisor": identity_value}
            with mock.patch.object(supervisor, "MAYA_PYTHON", maya_python), \
                    mock.patch.object(supervisor, "MAYA_SUPERVISOR", maya_supervisor), \
                    mock.patch.object(supervisor, "MAYA_HANDOFF", handoff), \
                    mock.patch.object(supervisor, "production_defaults", return_value=True), \
                    mock.patch.object(supervisor.subprocess, "Popen") as popen, \
                    mock.patch.object(supervisor, "wait_pointer_change", return_value=False):
                popen.return_value.pid = 4242
                self.assertTrue(supervisor.launch_maya_supervisor(space, state))
                self.assertEqual(popen.call_count, 1)
                command = popen.call_args.args[0]
            self.assertIn(str(handoff), command)
            self.assertIn(json.dumps(identity_value), command)
            self.assertEqual(supervisor.read_json(pointer)["directory"], str(run_dir))
            self.assertEqual(state["fallback"]["status"], "demarre")
            self.assertFalse(state["fallback"]["pointer_replaced"])

    def test_maya_handoff_is_refused_outside_production(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            maya_python, maya_supervisor = directory / "maya.exe", directory / "maya.py"
            handoff = directory / "handoff.py"
            for path in (maya_python, maya_supervisor, handoff):
                path.write_text("", encoding="utf-8")
            space = {"run_dir": directory / "basalt", "pointer": directory / "session.json",
                     "state": directory / "state.json", "console": supervisor.CONSOLE,
                     "host": "127.0.0.1", "port": 18080}
            state = {"supervisor": {"pid": 900, "created": 1000.0}}
            with mock.patch.object(supervisor, "MAYA_PYTHON", maya_python), \
                    mock.patch.object(supervisor, "MAYA_SUPERVISOR", maya_supervisor), \
                    mock.patch.object(supervisor, "MAYA_HANDOFF", handoff), \
                    mock.patch.object(supervisor, "production_defaults", return_value=False), \
                    mock.patch.object(supervisor.subprocess, "Popen") as popen:
                self.assertFalse(supervisor.launch_maya_supervisor(space, state))
            self.assertEqual(popen.call_count, 0)
            self.assertEqual(state["fallback"]["status"], "passation_indisponible")

    def test_running_console_with_own_supervisor_and_no_engine_is_free_for_fallback(self):
        """La console vaut running=True à cause du seul superviseur Basalt."""
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            run_dir = directory / "basalt"
            pointer = directory / "session.json"
            own = {"pid": 4242, "created": 1700000000.0}
            supervisor.write_json(pointer, {"directory": str(run_dir), "worker": own})
            space = {"run_dir": run_dir, "pointer": pointer,
                     "config": directory / "basalt.json",
                     "host": "127.0.0.1", "port": 18080,
                     "console": "http://127.0.0.1:18765"}
            state = {"status": "erreur", "running": True,
                     "queue": {"active": 0, "waiting": 0}, "health": {}}
            with mock.patch.object(supervisor, "engine_health", return_value={}):
                self.assertTrue(supervisor.console_free_for_fallback(space, state, own))
                self.assertFalse(supervisor.console_free_for_fallback(
                    space, {**state, "queue": {"active": 0, "waiting": 1}}, own))
                self.assertFalse(supervisor.console_free_for_fallback(
                    space, {**state, "status": "pret"}, own))
                self.assertFalse(supervisor.console_free_for_fallback(
                    space, {**state, "status": "chargement"}, own))
                self.assertFalse(supervisor.console_free_for_fallback(
                    space, {**state, "health": {"loaded": True}}, own))
                self.assertFalse(supervisor.console_free_for_fallback(
                    space, state, {"pid": 4243, "created": 1700000000.0}))
                self.assertFalse(supervisor.console_free_for_fallback(space, None, own))

            # Un moteur réellement chargé sur le port interdit le secours.
            with mock.patch.object(supervisor, "engine_health",
                                   return_value={"loaded": True}):
                self.assertFalse(supervisor.console_free_for_fallback(space, state, own))

    def test_idle_console_stays_free_without_any_supervisor(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            space = {"run_dir": directory / "basalt",
                     "pointer": directory / "session.json",
                     "config": directory / "basalt.json", "host": "127.0.0.1",
                     "port": 18080, "console": "http://127.0.0.1:18765"}
            with mock.patch.object(supervisor, "engine_health", return_value={}):
                self.assertTrue(supervisor.console_free_for_fallback(
                    space, {"status": "arrete", "running": False, "queue": {}},
                    {"pid": 4242, "created": 1700000000.0}))

    def test_atomic_json_round_trip(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "state.json"
            supervisor.write_json(path, {"état": "prêt", "n": 1})
            self.assertEqual(supervisor.read_json(path), {"état": "prêt", "n": 1})


COMPARE = HERE.parent.parent / "recherche" / "basalt-rtx40" / "compare.py"


class HandoffTests(unittest.TestCase):
    def test_only_production_paths_are_accepted(self):
        production = mock.Mock(run_dir=str(handoff.PROD_RUN_DIR),
                               state=str(handoff.PROD_STATE),
                               pointer=str(handoff.PROD_POINTER),
                               console=handoff.CONSOLE, host=handoff.HOST,
                               port=handoff.PORT)
        self.assertIsNone(handoff.production_arguments(production))
        self.assertIsNotNone(handoff.production_arguments(
            mock.Mock(run_dir=r"D:\temp\basalt", state=str(handoff.PROD_STATE),
                      pointer=str(handoff.PROD_POINTER), console=handoff.CONSOLE,
                      host=handoff.HOST, port=handoff.PORT)))
        self.assertIsNotNone(handoff.production_arguments(
            mock.Mock(run_dir=str(handoff.PROD_RUN_DIR), state=str(handoff.PROD_STATE),
                      pointer=str(handoff.PROD_POINTER),
                      console="http://127.0.0.1:18765", host=handoff.HOST,
                      port=handoff.PORT)))
        self.assertIsNotNone(handoff.production_arguments(
            mock.Mock(run_dir=str(handoff.PROD_RUN_DIR), state=str(handoff.PROD_STATE),
                      pointer=str(handoff.PROD_POINTER), console=handoff.CONSOLE,
                      host=handoff.HOST, port=18080)))

    def test_pointer_must_belong_to_expected_supervisor(self):
        expected = {"pid": 5, "created": 2.5}
        pointer = {"directory": str(handoff.PROD_RUN_DIR), "worker": expected}
        self.assertTrue(handoff.pointer_is_ours(pointer, expected))
        self.assertFalse(handoff.pointer_is_ours(pointer, {"pid": 5, "created": 3.5}))
        self.assertFalse(handoff.pointer_is_ours(
            {"directory": r"D:\temp", "worker": expected}, expected))
        self.assertFalse(handoff.pointer_is_ours({}, expected))

    def test_state_must_be_error_and_owned_by_expected_supervisor(self):
        expected = {"pid": 5, "created": 2.5}
        state = {"status": "erreur", "supervisor": expected}
        self.assertTrue(handoff.basalt_state_error(state, expected))
        self.assertFalse(handoff.basalt_state_error({**state, "status": "pret"}, expected))
        self.assertFalse(handoff.basalt_state_error(
            {**state, "supervisor": {"pid": 6, "created": 2.5}}, expected))


class ConsoleAuthTests(unittest.TestCase):
    """La console factice exige un jeton ou un cookie, comme Kiara 4.0.74."""

    @classmethod
    def setUpClass(cls):
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def authorized(self):
                token = type(self).current
                if type(self).mode == 'refuse' or token is None:
                    return False
                if self.headers.get('X-Launcher-Token') == token:
                    return True
                return f'kiara_launcher={token}' in self.headers.get('Cookie', '')

            def do_GET(self):
                if self.path == '/':
                    token = None if type(self).mode == 'no-token' else secrets.token_urlsafe(16)
                    type(self).current = token
                    body = b'<meta name="launcher-token" content="' + (token or '').encode() + b'">'
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    if token:
                        self.send_header('Set-Cookie',
                                         f'kiara_launcher={token}; Path=/api/; HttpOnly; SameSite=Strict')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if self.path == '/api/state':
                    if not self.authorized():
                        body = b'{"error": "Rechargez la page du lanceur."}'
                        self.send_response(403)
                    else:
                        body = b'{"running": false, "queue": {"active": 0, "waiting": 0}}'
                        self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

        cls.handler = Handler
        cls.handler.mode = 'ok'
        cls.handler.current = None
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self):
        type(self).handler.mode = 'ok'
        type(self).handler.current = None

    def raw_state(self, token=None):
        headers = {'X-Launcher-Token': token} if token else {}
        request = urllib.request.Request(self.base + '/api/state', headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(request, timeout=5)

    def test_unauthenticated_state_is_forbidden(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.raw_state()
        self.assertEqual(caught.exception.code, 403)

    def test_console_json_rotates_session_and_rejects_the_previous_token(self):
        first = supervisor.console_json(self.base)
        previous = self.handler.current
        second = supervisor.console_json(self.base)
        self.assertFalse(first['running'])
        self.assertEqual(second['queue'], {'active': 0, 'waiting': 0})
        self.assertNotEqual(previous, self.handler.current)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.raw_state(previous)
        self.assertEqual(caught.exception.code, 403)

    def test_supervisor_and_handoff_read_an_authenticated_state(self):
        self.assertFalse(supervisor.console_state(self.base)['running'])
        self.assertFalse(handoff.console_state(self.base)['running'])

    def test_refused_authentication_is_reported_then_handled(self):
        self.handler.mode = 'refuse'
        with self.assertRaises(urllib.error.HTTPError) as caught:
            supervisor.console_json(self.base)
        self.assertNotIn(self.handler.current or '\0', str(caught.exception))
        self.assertIsNone(supervisor.console_state(self.base))
        self.assertIsNone(handoff.console_state(self.base))

    def test_missing_session_is_reported_then_handled(self):
        self.handler.mode = 'no-token'
        with self.assertRaises(ValueError):
            supervisor.console_json(self.base)
        self.assertIsNone(supervisor.console_state(self.base))
        self.assertIsNone(handoff.console_state(self.base))

    def test_maya_console_state_uses_the_same_authenticated_session(self):
        spec = importlib.util.spec_from_file_location(
            'kiara_maya_console_auth', HERE.parent / 'maya' / 'kiara_maya.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {'psutil': mock.Mock()}):
            spec.loader.exec_module(module)
        module.CONSOLE = self.base
        self.assertFalse(module.console_state()['running'])
        self.handler.mode = 'refuse'
        self.assertIsNone(module.console_state())


class CompareConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not COMPARE.is_file():
            raise unittest.SkipTest(f"banc absent : {COMPARE}")
        spec = importlib.util.spec_from_file_location("basalt_compare_banc", COMPARE)
        injected = "psutil" not in sys.modules
        if injected:
            # basalt_test_config ne mesure rien : un psutil factice suffit à
            # importer le banc hors ligne, sans dépendance du poste.
            sys.modules["psutil"] = mock.Mock()
        try:
            cls.compare = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.compare)
        except BaseException as error:  # psutil ou plateforme absente
            raise unittest.SkipTest(f"banc non importable : {error}")
        finally:
            if injected:
                sys.modules.pop("psutil", None)

    def test_rewrites_kiara_profile_args_not_flattened_keys(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            out = directory / "out"
            out.mkdir()
            profile = sample_profile(directory)
            profile["args"] = ["--max-context", "1000", "--kv", "int8",
                               "--gpu", "0", "--pool-workers", "auto"]
            source = write_profile(directory, profile)
            before = source.read_text(encoding="utf-8")
            path, meta = self.compare.basalt_test_config(
                out, source, 2048, 4096, "fp8", 6)
            data = json.loads(path.read_text(encoding="utf-8"))
            args = data["args"]
            self.assertEqual(args[args.index("--max-context") + 1], "2048")
            self.assertEqual(args[args.index("--vram-reserve-mib") + 1], "4096")
            self.assertEqual(args[args.index("--kv") + 1], "fp8")
            self.assertEqual(args[args.index("--pool-workers") + 1], "6")
            self.assertEqual(data["host"], "127.0.0.1")
            self.assertEqual(data["port"], 8080)
            self.assertEqual(data["log"], str(out / "basalt-engine.log"))
            self.assertNotIn("max_context", data)
            self.assertEqual(source.read_text(encoding="utf-8"), before)
            self.assertTrue(meta["config_production_untouched"])

    def test_absent_pool_workers_is_removed(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            out = directory / "out"
            out.mkdir()
            profile = sample_profile(directory)
            profile["args"] = ["--pool-workers", "auto", "--gpu", "0"]
            source = write_profile(directory, profile)
            path, _ = self.compare.basalt_test_config(out, source, 2048, 2048, "int8", None)
            args = json.loads(path.read_text(encoding="utf-8"))["args"]
        self.assertNotIn("--pool-workers", args)


if __name__ == "__main__":
    unittest.main()
