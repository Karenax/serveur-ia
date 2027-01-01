"""The Kiara server runs OpenRouter and portal tools without any Hermes component."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import read_json, write_json
from openrouter_gateway import MODEL_ID, OpenRouterModels
from workspace_types import Denied


class ServerWithoutHermesTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.owner = "a" * 16
        self.store = Mock(home=directory.name,
                          valid_owner=lambda owner: owner == self.owner)

    def test_old_hermes_model_policy_does_not_activate_openrouter(self):
        write_json(Path(self.store.home) / "hermes-models.json",
                   {"shared_accounts": [self.owner], "exposed_models": [MODEL_ID]})
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "fixture-only"}):
            models = OpenRouterModels(self.store)
            self.assertEqual([], models.catalog(self.owner))
            with self.assertRaises(Denied):
                models.select(self.owner, MODEL_ID)

    def test_openrouter_policy_uses_the_renamed_file(self):
        write_json(Path(self.store.home) / "openrouter-models.json",
                   {"shared_accounts": [self.owner], "exposed_models": [MODEL_ID]})
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "fixture-only"}):
            models = OpenRouterModels(self.store)
            self.assertEqual([MODEL_ID], [row["id"] for row in models.catalog(self.owner)])
            self.assertNotIn(MODEL_ID, [row["id"] for row in models.catalog("b" * 16)])

    def test_no_hermes_server_module_is_imported(self):
        program = (
            "import json, sys\n"
            "import openrouter_gateway, portal_tools, assistant_commands, operations\n"
            "print(json.dumps(sorted({name for name in sys.modules\n"
            "                         if name.split('.')[0].startswith('hermes')})))\n"
        )
        result = subprocess.run([sys.executable, "-c", program],
                                cwd=Path(__file__).resolve().parent,
                                capture_output=True, text=True, timeout=120)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual([], json.loads(result.stdout))

    def test_historical_hermes_pending_record_is_refused(self):
        from remote import AccessStore

        store = AccessStore(self.store.home)
        try:
            store.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
            access = store.issue("Compte hérité")
            data = read_json(store.path)
            record = next(client for client in data["clients"] if client["id"] == access["id"])
            record["hermes_pending"] = True
            write_json(store.path, data)
            self.assertEqual("agent_provisioning", store.denial(access["token"])[0])
            self.assertIsNone(store.authenticate(access["token"]))
        finally:
            store.workspace.shutdown()
            store.voice.close()


if __name__ == "__main__":
    unittest.main()
