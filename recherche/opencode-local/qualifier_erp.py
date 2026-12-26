"""Contrat OpenCode/Workspace/Agent sur des projets ERP et des preuves Brain réels de recette."""
import io
import json
import os
from contextlib import contextmanager, nullcontext
from pathlib import Path
import secrets
import socket
import threading
import time
from types import SimpleNamespace
import uuid

import pytest
import uvicorn


@pytest.fixture
def local_agent():
    home = Path(os.environ.get("MINIPILOT_HOME", "")).resolve()
    if os.environ.get("AGENT_TESTING") != "1" or not home.is_relative_to(Path("D:/temp").resolve()):
        pytest.fail("Lancez ce fichier avec le Python Agent pour créer les bases de recette dans D:/temp.")
    from app.main import app
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_config=None, access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and worker.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            assert server.started
            yield port
        finally:
            server.should_exit = True
            worker.join(10)
            assert not worker.is_alive()


@pytest.mark.parametrize("during_generation", ("allowed", "revoke_owner", "change_passage"))
def test_opencode_erp_brain_source_chain_and_revocation(local_agent, monkeypatch, tmp_path, during_generation):
    from app.db import SessionLocal as Brain
    from app.models import Project as BrainProject, Source, SourceArtifact
    from backend.app.db import SessionLocal as Erp
    from backend.app.models import BrainLink, Project, ProjectOwnership

    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "lanceur"))
    monkeypatch.syspath_prepend(str(root / "client-qwen"))
    from agent_gateway import AgentBridge, project_catalogue, project_context
    from opencode_desktop import run_native
    from opencode_turn import Turn, sources_accessible
    from workspace import Denied, Workspace

    key = secrets.token_bytes(32)
    monkeypatch.setenv("AGENT_KIARA_KEY", key.hex())
    owners = [secrets.token_hex(8) for _ in range(3)]
    pids, sids = [], []
    labels = ["MICA-481", "GRENAT-927"]
    # A shared knowledge project forces both SQL and document filters to honor ERP ownership.
    bid = str(uuid.uuid4())
    with Brain.begin() as brain, Erp.begin() as erp:
        brain.add(BrainProject(id=bid, code=bid, name="Base commune fictive"))
        brain.flush()
        for owner, label in zip(owners, labels):
            project = Project(title="Affaire de recette")
            erp.add(project)
            erp.flush()
            pids.append(project.id)
            erp.add_all([ProjectOwnership(project_id=project.id, owner_id=owner),
                         BrainLink(project_id=project.id, brain_project_id=bid)])
            source = Source(project_id=bid, source_type="document", status="resolved",
                            original_uri="test://preuve", sha256=uuid.uuid4().hex,
                            source_metadata={"erp_project_id": project.id, "subject": "PV de contrôle"})
            brain.add(source)
            brain.flush()
            sids.append(source.id)
            brain.add(SourceArtifact(source_id=source.id, kind="body_text",
                                     content_text=f"Résultat du contrôle : code {label}.",
                                     content_json={"physical_page": 2}))

    def operator(owner):
        return {"id": owner, "role": "owner", "project_ids": None, "person_id": None}

    gateway = SimpleNamespace(agent_bridge=AgentBridge(local_agent, key, operator))
    workspace = Workspace(tmp_path / "workspace")
    workspace.agent_context = lambda owner, project, query: project_context(gateway, owner, project, query)
    workspace.agent_catalogue = lambda owner: project_catalogue(gateway, owner)
    command = {"method": "tools/call", "params": {"name": "rechercher", "arguments": {"query": "code contrôle"}}}
    generation_started = threading.Event()
    answer_produced = threading.Event()
    checked_after_generation = threading.Event()

    def revoke():
        with Erp.begin() as erp:
            assert erp.query(ProjectOwnership).filter_by(project_id=pids[0], owner_id=owners[0]).delete() == 1

    @contextmanager
    def model_response():
        def lines():
            generation_started.set()
            text = {"choices": [{"index": 0, "delta": {"role": "assistant", "content": labels[0]}}]}
            yield b"data: " + json.dumps(text).encode() + b"\n\n"
            # Leave several native polling intervals with real model text available.
            time.sleep(1)
            if during_generation == "revoke_owner" and not answer_produced.is_set():
                revoke()
            elif during_generation == "change_passage" and not answer_produced.is_set():
                with Brain.begin() as db:
                    artifact = db.query(SourceArtifact).filter_by(source_id=sids[0]).one()
                    artifact.content_text = "Résultat du contrôle : code révisé."
            answer_produced.set()
            yield b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n'
            yield b"data: [DONE]\n\n"
        yield lines()

    class ClientTransport:
        def __init__(self, owner):
            self.owner = owner

        def open(self, path, body=None, request_id=None):
            if path == "/v1/models":
                return io.BytesIO(b'{"data":[{"id":"fred-qwen","available":true}]}')
            if path == "/v1/chat/completions":
                assert self.owner == owners[0] and request_id
                assert labels[0] in json.dumps(json.loads(body)["messages"])
                return model_response()
            assert path == "/v1/workspace/action"
            if answer_produced.is_set():
                checked_after_generation.set()
            return io.BytesIO(json.dumps(workspace.action(self.owner, json.loads(body))).encode())

    def open_turn(owner, project):
        return Turn(ClientTransport(owner), {"project_id": project}, secrets.token_hex(16))

    try:
        # Agents sign requests without supplying a whitelist; the ERP resolves the account's rights.
        previous = None
        for position, owner in enumerate(owners[:2]):
            turn = open_turn(owner, pids[position])
            rows = json.loads(turn.mcp(command)["content"][0]["text"])
            assert {r["agent_source_id"] for r in rows} == {sids[position]}
            assert all(r["agent_project_id"] == pids[position] and r["page"] == 2 for r in rows)
            assert labels[position] in rows[0]["text"] and labels[1 - position] not in json.dumps(rows)
            if position == 0:
                previous = turn
            with pytest.raises(Denied):
                open_turn(owner, pids[1 - position]).mcp(command)
        for project in pids:
            with pytest.raises(Denied):
                open_turn(owners[2], project).mcp(command)
        def check_sources():
            return sources_accessible(previous.remote, pids[0], None, previous.queries, previous.sources.values())

        assert check_sources()
        body = {"conversation_id": "recette", "project_id": pids[0],
                "messages": [{"role": "user", "content": "code contrôle"}]}
        native_turn = Turn(ClientTransport(owners[0]), body, secrets.token_hex(16))
        emitted = []

        def emit(event):
            if "hermes_answer" in event or "workspace_sources" in event:
                assert checked_after_generation.is_set(), "Des données ont quitté le relais avant la relecture."
            emitted.append(event)

        native_root = tmp_path / "native"
        native_root.mkdir()
        binary = root / "installation-kiara/versions/4.0.75-opencode-recette/opencode.exe"
        guard = nullcontext() if during_generation == "allowed" else pytest.raises(ValueError)
        with guard:
            run_native(binary, native_root, native_turn, emit)
        assert generation_started.is_set() and answer_produced.is_set() and checked_after_generation.is_set()
        if during_generation == "allowed":
            assert any(row.get("hermes_answer") == {"text": labels[0], "final": True} for row in emitted)
            assert any(s["agent_source_id"] == sids[0] for row in emitted for s in row.get("workspace_sources", []))
        else:
            assert not any("hermes_answer" in row or "workspace_sources" in row for row in emitted)
            assert labels[0] not in json.dumps(emitted)
        if during_generation == "change_passage":
            assert not check_sources()
        if during_generation != "revoke_owner":
            revoke()
        with pytest.raises(Denied):
            check_sources()
        with pytest.raises(Denied):
            previous.mcp(command)
        with pytest.raises(Denied):
            workspace.context(owners[0], [{"role": "user", "content": "code contrôle"}], pids[0], separate=True)
        assert sids[1] in open_turn(owners[1], pids[1]).mcp(command)["content"][0]["text"]
    finally:
        workspace.shutdown()


if __name__ == "__main__":
    import sys
    import tempfile

    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root / name) for name in ("shared", "agent", "agent/tests")]
    # The inter-service scenario imports both sets of installed dependencies.
    sys.path.append(str(root / "toolchain/build-python/Lib/site-packages"))
    os.environ["TEMP"] = os.environ["TMP"] = "D:/temp"
    import conftest as isolated_agent

    with tempfile.TemporaryDirectory(dir="D:/temp", prefix="bascule-erp-") as directory:
        raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", "--basetemp", directory, __file__],
                                     plugins=[isolated_agent]))
