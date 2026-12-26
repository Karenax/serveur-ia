import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from opencode_desktop import DesktopEngine, eligible, for_profile
from opencode_note import SharedNote
from opencode_receipts import Receipts
from opencode_turn import Turn


class Remote:
    def open(self, path, *args, **kwargs):
        if path != "/v1/models":
            raise AssertionError(path)
        return io.BytesIO(b"{}")


class DesktopTests(unittest.TestCase):
    def test_installed_assistant_and_recipe_profile_selection(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True), \
                patch.object(sys, "platform", "win32"), patch.object(sys, "frozen", True, create=True):
            root = Path(folder)
            settings = root / "fred.dpapi"
            with patch.object(sys, "executable", str(root / "kiara-relay.exe")):
                self.assertIsNone(for_profile(Remote(), settings, None))
                (root / "opencode.exe").touch()
                engine = for_profile(Remote(), settings, None)
                self.assertEqual((engine.mode, engine.exe), ("assistant", root / "opencode.exe"))
                os.environ["KIARA_DESKTOP_RECIPE"] = "1"
                self.assertIsNone(for_profile(Remote(), settings, None))
                os.environ["KIARA_OPENCODE_PROFILE"] = "autre"
                self.assertIsNone(for_profile(Remote(), settings, None))
                os.environ["KIARA_OPENCODE_PROFILE"] = "fred"
                self.assertEqual(for_profile(Remote(), settings, None).mode, "assistant")

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.body = {"conversation_id": "discussion", "turn_id": "a" * 32, "model": "fred-qwen",
                     "stream": True, "messages": [{"role": "user", "content": "question"}]}
        self.engine = DesktopEngine(Remote(), None, Path(self.dir.name) / "profil.dpapi", "agent")
        self.note = SharedNote(Path(self.dir.name) / "note.txt", self.engine.note_lock)
        self.turn = Turn(self.engine.remote, self.body, self.body["turn_id"], self.note)
        self.engine.active[self.turn.request] = self.turn

    def test_existing_special_routes(self):
        self.assertTrue(eligible(self.body))
        for field in ("voice_conversation", "text_transform", "resume_of", "tools"):
            self.assertFalse(eligible({**self.body, field: True}))
        for content in ("[[kiara-personal:123]]", [{"type": "image_url"}]):
            self.assertFalse(eligible({**self.body, "messages": [{"role": "user", "content": content}]}))
        for field in ("conversation_id", "turn_id"):
            self.assertFalse(eligible({**self.body, field: None}))
        self.assertFalse(eligible({**self.body, "model": "autre"}))

    def propose(self):
        result = []
        args = {"revision": self.note.read()["revision"], "texte": "Texte de recette"}
        worker = threading.Thread(target=lambda: result.append(self.turn.change_note(args)))
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.turn.cancel)
        end = time.monotonic() + 2
        while not self.turn.approval and time.monotonic() < end:
            time.sleep(.01)
        self.assertIsNotNone(self.turn.approval)
        self.assertFalse(self.note.path.exists())
        ticket = self.turn.approval["request_id"]
        return worker, result, {"request_id": ticket, "conversation_id": "discussion", "decision": "once"}

    def test_approval_is_bound_to_turn_conversation_and_exact_proposal(self):
        worker, result, approval = self.propose()
        self.assertIsNone(self.engine.decision("autre", approval))
        self.assertIsNone(self.engine.decision(self.turn.request, {**approval, "conversation_id": "autre"}))
        self.assertFalse(self.engine.decision(self.turn.request, {**approval, "request_id": "autre"}))
        self.assertTrue(self.engine.decision(self.turn.request, approval))
        worker.join(2)
        self.assertTrue(result[0]["enregistre"])
        self.assertEqual(self.note.read()["texte"], "Texte de recette")
        self.assertFalse(self.engine.decision(self.turn.request, approval))

    def test_refusal_and_stop_leave_file_intact(self):
        worker, result, approval = self.propose()
        self.assertTrue(self.engine.decision(self.turn.request, {**approval, "decision": "deny"}))
        worker.join(2)
        self.assertFalse(result[0]["enregistre"])
        worker, result, approval = self.propose()
        self.assertTrue(self.engine.cancel(self.turn.request))
        worker.join(2)
        self.assertFalse(result[0]["enregistre"])
        self.assertFalse(self.note.path.exists())

    def test_revision_and_other_paths(self):
        revision = self.note.read()["revision"]
        self.note.replace(revision, "Première modification")
        with self.assertRaises(ValueError):
            self.note.replace(revision, "Écraser")
        with self.assertRaises(ValueError):
            self.turn.mcp({"method": "tools/call", "params": {"name": "lire_note", "arguments": {"path": "autre"}}})
        assistant = Turn(self.engine.remote, self.body, self.turn.request)
        self.assertEqual(assistant.tool_names(), ["kiara_rechercher"])
        with self.assertRaises(ValueError):
            assistant.mcp({"method": "tools/call", "params": {"name": "lire_note", "arguments": {}}})


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "profil.sqlite3"
        self.request = "c" * 32
        self.body = {"conversation_id": "discussion", "turn_id": self.request,
                     "messages": [{"role": "user", "content": "question"}]}
        self.receipts = self.reopen()

    def reopen(self):
        # Reversible stand-in lets these tests inspect storage on any platform.
        return Receipts(self.path, lambda data, decrypt=False: data[::-1])

    def test_completed_turn_survives_restart_and_duplicate_cannot_write_again(self):
        self.assertTrue(self.receipts.begin(self.body))
        result = {"text": "marqueur-confidentiel"}
        self.receipts.finish(self.request, "completed", result)
        recovered = self.reopen()
        self.assertFalse(recovered.begin({**self.body, "history_revision": 9}))
        recovered.finish(self.request, "cancelled")
        self.assertEqual(recovered.lookup(self.request, "discussion")["text"], result["text"])
        self.assertNotIn(result["text"].encode(), self.path.read_bytes())
        self.assertIsNone(recovered.lookup(self.request, "autre-fil"))
        with self.assertRaises(ValueError):
            recovered.begin({**self.body, "conversation_id": "autre-fil"})
        with self.assertRaises(ValueError):
            recovered.begin({**self.body, "messages": [{"role": "user", "content": "modifiée"}]})

    def test_interrupted_turn_and_expired_receipt_both_reject_reexecution(self):
        self.receipts.begin(self.body)
        recovered = self.reopen()
        self.assertEqual(recovered.lookup(self.request, "discussion")["status"], "interrupted")
        self.assertFalse(recovered.begin(self.body))
        another = {**self.body, "turn_id": "d" * 32}
        recovered.begin(another)
        recovered.finish(another["turn_id"], "completed", {"text": "réponse"})
        with recovered.db() as db:
            db.execute("UPDATE turns SET updated=0 WHERE request=?", (another["turn_id"],))
        expired = self.reopen()
        self.assertEqual(expired.lookup(another["turn_id"], "discussion")["status"], "unavailable")
        self.assertFalse(expired.begin(another))

    def test_recovery_rechecks_document_and_profile_before_disclosing_answer(self):
        source = {"document_id": "document-1", "revision": 3}
        project, document, query = "projet-1", "document-1", "fiche de recette"
        test = self

        class Workspace(Remote):
            sources = [source]

            def open(self, path, body=None):
                if path == "/v1/models":
                    return super().open(path)
                test.assertEqual(path, "/v1/workspace/action")
                test.assertEqual(json.loads(body), {"action": "search", "project": project,
                                                    "document": document, "query": query})
                return io.BytesIO(json.dumps({"sources": self.sources}).encode())

        self.receipts.begin(self.body)
        self.receipts.finish(self.request, "completed", {"text": "réponse privée", "project_id": project,
                             "document_id": document, "queries": [query], "sources": [source]})
        remote = Workspace()
        engine = DesktopEngine(remote, None, self.path.with_suffix(".dpapi"), "assistant")
        engine.receipts = self.reopen()
        self.assertEqual(engine.reconcile(self.request, "discussion")["text"], "réponse privée")
        remote.sources = []
        lost = engine.reconcile(self.request, "discussion")
        self.assertEqual(lost["status"], "unavailable")
        self.assertNotIn("text", lost)
        self.assertNotIn("sources", lost)
        engine.receipts = Receipts(self.path.with_name("autre-profil.sqlite3"), self.receipts.protect)
        self.assertIsNone(engine.reconcile(self.request, "discussion"))
