import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openrouter_gateway import MODEL_ID, NATIVE_MODEL, ModelUnavailable, OpenRouterModels
from workspace_types import Denied


class OpenRouterTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.owner = "a" * 16
        self.other = "b" * 16
        self.store = Mock(home=directory.name, valid_owner=lambda owner: owner in (self.owner, self.other))
        self.models = OpenRouterModels(self.store)
        self.environment = patch.dict(os.environ, {"OPENROUTER_API_KEY": "fixture-only", "LOCALAPPDATA": directory.name})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.policy([MODEL_ID])

    def policy(self, exposed):
        self.path = Path(self.store.home) / "hermes-models.json"
        self.path.write_text(json.dumps({"shared_accounts": [self.owner], "exposed_models": exposed}))

    @unittest.skipUnless(os.name == "nt", "Chemin du profil Windows")
    def test_existing_literal_key_is_read_without_importing_profile_variables(self):
        from openrouter_gateway import _credential

        del os.environ["OPENROUTER_API_KEY"]
        path = Path(self.store.home) / "hermes" / ".env"
        path.parent.mkdir()
        original = b'IGNORED_KIARA_FIXTURE=another\nexport OPENROUTER_API_KEY="fixture-literal" # recette\n'
        path.write_bytes(original)
        self.assertEqual("fixture-literal", _credential())
        self.assertNotIn("IGNORED_KIARA_FIXTURE", os.environ)
        self.assertNotIn("OPENROUTER_API_KEY", os.environ)
        self.assertEqual(original, path.read_bytes())
        path.write_bytes(b"OPENROUTER_API_KEY=${IGNORED_KIARA_FIXTURE}\n")
        self.assertIsNone(_credential())

    def test_account_exposure_revocation_and_missing_credential(self):
        self.assertEqual(NATIVE_MODEL, self.models.catalog(self.owner)[0]["name"])
        self.assertEqual([], self.models.catalog(self.other))
        with self.assertRaises(Denied):
            self.models.select(self.other, MODEL_ID)
        self.assertIsNone(self.models.select(self.owner, "fred-qwen"))
        with self.assertRaises(ValueError):
            self.models.select(self.owner, "fred-model-unknown")
        selected = self.models.select(self.owner, MODEL_ID)
        self.policy([])
        self.assertFalse(self.models.valid(self.owner, selected))
        self.policy(None)
        self.assertTrue(self.models.valid(self.owner, selected))
        self.store.valid_owner = lambda _: False
        self.assertFalse(self.models.valid(self.owner, selected))
        self.store.valid_owner = lambda _: True
        del os.environ["OPENROUTER_API_KEY"]
        self.assertFalse(self.models.catalog(self.owner)[0]["available"])
        with self.assertRaises(ModelUnavailable):
            self.models.select(self.owner, MODEL_ID)
        self.path.write_text("invalid")
        self.assertEqual([], self.models.catalog(self.owner))

    @patch("openrouter_gateway.http.client.HTTPSConnection")
    def test_provider_request_and_public_reply(self, connect):
        transport = connect.return_value
        response = io.BytesIO(json.dumps({
            "model": NATIVE_MODEL, "choices": [{"index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": "Bien reçu.", "reasoning": "Analyse"}}],
        }).encode())
        response.status = 200
        transport.getresponse.return_value = response
        data = {"messages": [{"role": "user", "content": "Bonjour."}], "stream": True,
                "chat_template_kwargs": {"enable_thinking": False}, "resume_of": "private"}
        selection = self.models.select(self.owner, MODEL_ID)
        result = self.models.complete(self.owner, selection, data, lambda: True)
        connect.assert_called_once_with("openrouter.ai", timeout=10)
        method, path, body, headers = transport.request.call_args.args
        self.assertEqual(("POST", "/api/v1/chat/completions"), (method, path))
        self.assertEqual({"model": NATIVE_MODEL, "reasoning": {"enabled": False}, "stream": False,
                          "messages": data["messages"]}, json.loads(body))
        self.assertEqual("Bearer fixture-only", headers["Authorization"])
        self.assertEqual(MODEL_ID, result["model"])
        self.assertEqual("Analyse", result["choices"][0]["message"]["reasoning_content"])

    @patch("openrouter_gateway.http.client.HTTPSConnection")
    def test_share_revoked_during_provider_call(self, connect):
        stopped = threading.Event()
        def delayed():
            self.policy([])
            stopped.wait(4)
            raise OSError()
        transport = connect.return_value
        transport.sock.shutdown.side_effect = lambda _: stopped.set()
        transport.getresponse.side_effect = delayed
        selected = self.models.select(self.owner, MODEL_ID)
        with self.assertRaises(Denied):
            self.models.complete(self.owner, selected, {"messages": []}, lambda: True)
        self.assertTrue(stopped.is_set())
        transport.close.assert_called_once()

    @patch("openrouter_gateway.http.client.HTTPSConnection")
    def test_gateway_catalogue_execution_and_revocation_without_hermes(self, connect):
        from remote import AccessStore, serve_gateway

        store = AccessStore(self.store.home)
        store.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
        first = store.issue("Compte de recette")
        other = store.issue("Second compte")
        self.owner = first["id"]
        self.policy([MODEL_ID])
        gateway = serve_gateway(store, lambda: (49998, "unloaded", ""), 0)
        worker = threading.Thread(target=gateway.serve_forever, daemon=True)
        worker.start()
        def request(access, path, body=None):
            req = Request(f"http://127.0.0.1:{gateway.server_port}" + path,
                          data=None if body is None else json.dumps(body).encode(),
                          headers={"Authorization": "Bearer " + access["token"], "Content-Type": "application/json"})
            with urlopen(req, timeout=6) as response:
                return json.load(response)
        try:
            self.assertIsNone(store.hermes)
            self.assertIn(MODEL_ID, [r["id"] for r in request(first, "/v1/models")["data"]])
            body = {"model": MODEL_ID, "messages": [{"role": "user", "content": "Bonjour."}], "stream": False}
            response = io.BytesIO(json.dumps({"model": NATIVE_MODEL, "choices": [
                {"message": {"role": "assistant", "content": "direct"}, "finish_reason": "stop"}]}).encode())
            response.status = 200
            connect.return_value.getresponse.return_value = response
            reply = request(first, "/v1/chat/completions", body)
            self.assertEqual(MODEL_ID, reply["model"])
            self.assertEqual("direct", reply["choices"][0]["message"]["content"])
            with self.assertRaises(HTTPError) as denied:
                request(other, "/v1/chat/completions", body)
            self.assertEqual(403, denied.exception.code)
            self.policy([])
            with self.assertRaises(HTTPError) as revoked:
                request(first, "/v1/chat/completions", body)
            self.assertEqual(403, revoked.exception.code)
            connect.return_value.request.assert_called_once()
        finally:
            gateway.shutdown()
            gateway.server_close()
            worker.join()


if __name__ == "__main__":
    unittest.main()
