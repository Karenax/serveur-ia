import io
import json
import secrets
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from portal_actions import PortalApprovals, prepare, run
from remote import AccessStore
from workspace_types import Conflict


def backend(*frames):
    data = b"".join(b"data: " + json.dumps(frame).encode() + b"\n\n" for frame in frames)
    return io.BytesIO(data + b"data: [DONE]\n\n")


def action(operation, **fields):
    arguments = json.dumps(dict(operation=operation, **fields))
    def choice(delta, reason=None):
        return {"choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
    return backend(choice({"tool_calls": [{"index": 0, "function": {"name": "fred_assistant", "arguments": arguments[:6]}}]}),
                   choice({"tool_calls": [{"index": 0, "function": {"arguments": arguments[6:]}}]}),
                   choice({}, "tool_calls"))


class PortalActionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = AccessStore(directory.name)
        self.addCleanup(self.store.workspace.shutdown)
        self.addCleanup(self.store.voice.close)
        self.owner = self.store.issue("Recette")["id"]
        self.store.configure({"enabled": True, "url": "wireguard://10.77.0.1:8766"})
        self.context = {"request_id": secrets.token_hex(16), "conversation_id": "recette",
                        "user_request": "Programme un rappel demain."}
        self.body = prepare({"messages": [{"role": "user", "content": self.context["user_request"]}]})

    def test_decision_is_required_and_only_the_current_turn_can_answer(self):
        for decision in ("deny", "once"):
            self.context["request_id"] = secrets.token_hex(16)
            turn = self.context["request_id"]
            visited = []
            def emit(frame):
                if "hermes_approval" not in frame:
                    return
                ticket = frame["hermes_approval"]
                self.assertIn("Essai", ticket["description"])
                key = (self.owner, "recette", turn)
                self.assertEqual(self.store.portal_approvals.reconcile(*key)["approval"], ticket)
                value = dict(action="approval", decision=decision, request_id=ticket["request_id"], conversation_id="recette")
                with self.assertRaises(Conflict):
                    self.store.portal_approvals.decide(self.owner, value, "autre")
                with self.assertRaises(Conflict):
                    self.store.portal_approvals.decide("autre", value, turn)
                self.store.portal_approvals.decide(self.owner, value, turn)
                with self.assertRaises(Conflict):
                    self.store.portal_approvals.decide(self.owner, value, turn)
                visited.append(True)

            at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            stream = action("reminder_create", title="Essai", at=at, timezone="UTC")
            run(self.store,self.owner,self.context,self.body,stream,None,emit,lambda:True,lambda:None,lambda frame:None)
            self.assertEqual(visited, [True])
            with self.store.workspace.db() as db:
                count = db.execute("SELECT COUNT(*) FROM assistant_items WHERE owner=? AND kind='reminder'", (self.owner,)).fetchone()[0]
            self.assertEqual(count, int(decision == "once"))

    def test_read_only_tool_can_feed_a_followup_without_asking_for_approval(self):
        self.context["user_request"] = "Quels rappels sont programmés ?"
        output = []
        @contextmanager
        def followup(body):
            self.assertEqual(body["messages"][-1]["role"], "tool")
            yield backend({"choices":[{"delta":{"content":"Aucun rappel"},"finish_reason":"stop"}]})
        run(self.store,self.owner,self.context,self.body,action("reminder_list"),followup,
            output.append,lambda:True,lambda:None,lambda frame:None)
        self.assertEqual(output[-1]["choices"][0]["delta"]["content"], "Aucun rappel")
        self.assertFalse(any("hermes_approval" in frame for frame in output))

    def test_external_model_lookup_is_answered_locally(self):
        body = prepare({"messages": [{"role":"user","content":"Quels rappels ?"}]}, local=False)
        self.assertEqual([tool["function"]["name"] for tool in body["tools"]], ["fred_assistant"])
        frames = []
        run(self.store,self.owner,self.context,body,action("reminder_list"),None,
            frames.append,lambda:True,lambda:None,lambda frame:None)
        self.assertIn("Aucun rappel", frames[-1]["choices"][0]["delta"]["content"])

    def test_invalid_reminder_never_requests_approval(self):
        frames = []
        with self.assertRaises(ValueError):
            run(self.store,self.owner,self.context,self.body,action("reminder_create",text="Sans date"),None,
                frames.append,lambda:True,lambda:None,lambda frame:None)
        self.assertFalse(frames)
