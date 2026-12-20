"""Conversation ERP : attendue sur la boucle ASGI, même portée et même session."""
import asyncio
import json
import uuid

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.db import SessionLocal as Brain
from app.models import Source
from app.services import local_dispatch

client = TestClient(app)


@pytest.fixture
def context(monkeypatch):
    monkeypatch.delenv("AGENT_OPERATOR_PROJECT_IDS", raising=False)
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", "owner")
    code = "CHAT-" + uuid.uuid4().hex[:10]
    pids, bids, sources = [], [], []
    for index in range(2):
        pid = client.post("/api/v1/projects", json={"code": code + str(index),
                                                     "title": f"Conversation {index}"}).json()["id"]
        bid = client.get(f"/api/v1/projects/{pid}/brain").json()["brain_project_id"]
        with Brain() as db:
            source = Source(project_id=bid, status="resolved", source_type="email", author="Fictif",
                            original_uri="test://chat", sha256=uuid.uuid4().hex * 2)
            db.add(source)
            db.commit()
            sources.append(source.id)
        pids.append(pid)
        bids.append(bid)
    return {"pids": pids, "bids": bids, "sources": sources, "code": code}


def role(monkeypatch, value, projects=None):
    monkeypatch.setenv("AGENT_OPERATOR_ROLE", value)
    monkeypatch.setenv("AGENT_OPERATOR_ID", "test-operator")
    if projects is not None:
        monkeypatch.setenv("AGENT_OPERATOR_PROJECT_IDS", json.dumps(projects))


def test_erp_chat_runs_on_the_server_loop_and_releases_its_session(context, monkeypatch):
    import httpx
    from app import db as brain_db
    from app.routers import core
    from app.services import ai_client, settings_service

    monkeypatch.setenv("AGENT_BRAIN_TRANSPORT", "internal")
    visible, foreign = context["bids"]
    with Brain() as db:
        settings_service.save_section(db, "ai", {"enabled": True, "provider": "ollama"})
    role(monkeypatch, "reader", [context["pids"][0]])

    def no_dispatch(*args, **kwargs):
        pytest.fail("Le POST ERP utilise toujours le répartiteur réflexif")

    monkeypatch.setattr(local_dispatch, "call", no_dispatch)

    opened, closed = [], []
    real_session = brain_db.SessionLocal

    def session_factory():
        session = real_session()
        opened.append(session)
        original_close = session.close

        def close():
            closed.append(session)
            original_close()

        session.close = close
        return session

    monkeypatch.setattr(brain_db, "SessionLocal", session_factory)

    model_history = []

    def model(_cfg, messages, *args, **kwargs):
        model_history.append(messages[1])
        return "Le diamètre est de 50 mm [P1]."

    monkeypatch.setattr(ai_client, "chat_text", model)

    recalls = []
    entered = asyncio.Event()
    interrupted = asyncio.Event()

    class Memory:
        async def recall(self, project_id, query, scopes):
            recalls.append((project_id, asyncio.get_running_loop()))
            if query == "Rappel à interrompre":
                entered.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    interrupted.set()
            return [{"scope": "evidence", "level": "proposed", "text": "Diamètre fictif 50 mm",
                     "source_id": context["sources"][0]}]

    monkeypatch.setattr(core, "get_memory_adapter", lambda *_: Memory())

    async def scenario():
        running_loop = asyncio.get_running_loop()
        path = "/api/v1/brain/chat"
        history = [{"role": "assistant", "content": "Hypothèse précédente"}]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://testserver") as http:
            refused = await http.post(path, json={"query": "Projet étranger", "project_id": foreign})
            assert refused.status_code == 404
            assert not opened and not recalls
            request = asyncio.create_task(http.post(
                path, json={"query": "Rappel à interrompre", "project_id": visible,
                            "include_evidence": True, "history": history}))
            await asyncio.wait_for(entered.wait(), 5)
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
            await asyncio.wait_for(interrupted.wait(), 5)
            assert closed == opened and len(closed) == 1
            assert not model_history
            replies = await asyncio.gather(*(
                http.post(path, json={"query": "Diamètre ?", "project_id": project_id,
                                      "include_evidence": True, "history": history})
                for project_id in (None, visible)
            ))
        for reply in replies:
            assert reply.status_code == 200, reply.text
            body = reply.json()
            assert body["answer"] == "Le diamètre est de 50 mm [P1]."
            assert body["projects_queried"] == [context["code"] + "0"]
            assert [cite["source_id"] for cite in body["citations"]] == [context["sources"][0]]
        assert model_history == history * 2
        assert recalls == [(visible, running_loop)] * 3
        assert len({id(session) for session in opened}) == 3
        assert set(closed) == set(opened)

    asyncio.run(scenario())
