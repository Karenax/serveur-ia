"""A successful extraction reply is no longer capped at 64 KiB.

Only HTTP error bodies stay bounded; the request body, cancellation and the
gateway scope checks keep their existing limits.
"""
import contextlib
import json
import threading
from types import SimpleNamespace

import pytest
from kiara_shared.agent_http import PROJECT_PROGRESS_ERROR_BYTES, PROJECT_PROGRESS_MAX_BYTES

from app.services import inference_scheduler, llm_activity, llm_usage
from backend.app.services import project_autonomy as worker


GATEWAY = "http://127.0.0.1:19871"
OLD_REPLY_CAP = 64 * 1024


class Reply:
    """Minimal http.client response: full reads, bounded error reads, SSE lines."""

    def __init__(self, status, body, content_type="application/json"):
        self.status = status
        self._body = body
        self.content_type = content_type
        self.read_sizes = []

    def getheader(self, name, default=""):
        return self.content_type if name.lower() == "content-type" else default

    def read(self, amount=None):
        self.read_sizes.append(amount)
        if amount is None:
            data, self._body = self._body, b""
            return data
        data, self._body = self._body[:amount], self._body[amount:]
        return data

    def __iter__(self):
        return iter(self._body.splitlines(keepends=True))

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False


class Connection:
    def __init__(self, reply, calls):
        self.reply = reply
        self.calls = calls
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        self.calls.append((method, path, json.loads(body), headers))

    def getresponse(self):
        return self.reply

    def close(self):
        self.closed = True


@pytest.fixture()
def transport(monkeypatch):
    state = SimpleNamespace(reply=None, calls=[], receipts=[], connections=[])

    def factory(host, port, timeout=None):
        connection = Connection(state.reply, state.calls)
        state.connections.append(connection)
        return connection

    monkeypatch.setattr("http.client.HTTPConnection", factory)
    monkeypatch.setenv("PB_API_KEY", "isolated-gateway-fixture-token")
    monkeypatch.setattr(worker.inputs, "local_gateway", lambda: GATEWAY)
    monkeypatch.setattr(inference_scheduler, "engine_key", lambda url: url)
    monkeypatch.setattr(inference_scheduler, "lease", lambda *args, **kwargs: contextlib.nullcontext())
    monkeypatch.setattr(llm_activity, "foreground", lambda **kwargs: contextlib.nullcontext())

    @contextlib.contextmanager
    def observe(provider, model):
        yield state.receipts.append

    monkeypatch.setattr(llm_usage, "observe_request", observe)
    return state


def completion(deep=False):
    return worker._completion(GATEWAY, [{"role": "user", "content": "Fixture"}], deep=deep)


def sse_frame(delta, finish=None):
    data = {"choices": [{"delta": delta, "finish_reason": finish}]}
    return b"data: " + json.dumps(data, ensure_ascii=False).encode() + b"\n"


def test_json_success_above_the_old_cap_is_returned_in_full(transport):
    content = "Synthèse vérifiée. " * 6000
    body = json.dumps({"choices": [{"message": {"role": "assistant", "content": content},
                                    "finish_reason": "stop"}]}, ensure_ascii=False).encode()
    assert len(body) > OLD_REPLY_CAP
    transport.reply = Reply(200, body)

    assert completion() == content
    assert transport.reply.read_sizes == [None]
    assert transport.receipts == [json.loads(body)]
    assert len(transport.calls) == 1
    assert transport.calls[0][1] == "/v1/project-progress/completions"
    assert transport.calls[0][2]["messages"] == [{"role": "user", "content": "Fixture"}]


def test_sse_success_above_the_old_cap_keeps_the_whole_answer(transport):
    answer = "La livraison est confirmée. " * 6000
    frames = [sse_frame({"reasoning_content": "x" * OLD_REPLY_CAP}),
              sse_frame({"content": answer}), sse_frame({}, "stop"),
              b'data: {"choices":[],"usage":{"completion_tokens":42000}}\n', b"data: [DONE]\n"]
    stream = b"".join(frames)
    assert len(answer.encode()) > OLD_REPLY_CAP
    transport.reply = Reply(200, stream, "text/event-stream")

    assert completion() == answer
    assert transport.receipts == [{"usage": {"completion_tokens": 42000}}]


def test_stream_without_a_stop_reason_is_still_refused(transport):
    transport.reply = Reply(200, sse_frame({"content": "Réponse incomplète"}) + b"data: [DONE]\n",
                            "text/event-stream")
    with pytest.raises(worker.inputs.InvalidResult):
        completion()


def test_cancellation_still_stops_a_long_successful_reply(transport, monkeypatch):
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(worker, "_STOP", stop)
    transport.reply = Reply(200, sse_frame({"content": "x" * OLD_REPLY_CAP}) + b"data: [DONE]\n",
                            "text/event-stream")
    with pytest.raises(OSError, match="Arrêt du suivi"):
        completion()


def test_http_error_body_read_stays_bounded(transport):
    transport.reply = Reply(503, b'{"error":{"message":"' + b"x" * (2 * OLD_REPLY_CAP) + b'"}}')
    with pytest.raises(OSError):
        completion()
    assert transport.reply.read_sizes == [PROJECT_PROGRESS_ERROR_BYTES + 1]


def test_background_budget_refusal_keeps_its_retry_delay(transport):
    body = json.dumps({"error": {"code": "background_budget", "retry_after_seconds": 90}}).encode()
    transport.reply = Reply(429, body)
    with pytest.raises(llm_activity.Deferred) as deferred:
        completion()
    assert deferred.value.retry_after_seconds == 90
    assert transport.reply.read_sizes == [PROJECT_PROGRESS_ERROR_BYTES + 1]


def test_request_body_limit_is_unchanged(transport):
    messages = [{"role": "user", "content": "x" * (PROJECT_PROGRESS_MAX_BYTES + 1)}]
    with pytest.raises(worker.inputs.InvalidResult):
        worker._completion(GATEWAY, messages, deep=False)
    assert transport.connections == []


def test_a_gateway_outside_the_local_scope_is_still_refused(transport):
    with pytest.raises(OSError, match="Passerelle locale indisponible"):
        worker._completion("http://127.0.0.1:19999", [{"role": "user", "content": "Fixture"}], deep=False)
    assert transport.connections == []
