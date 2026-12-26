"""Restaure une paire d'archives synthétiques sur un second serveur sans Hermes."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / "toolchain/agent-python/Scripts/python.exe"


def agent_worker(action, data):
    from app.db import SessionLocal, init_db, engine
    from app.models import Source, SourceArtifact, AuditLog, MeetingRecording, Project as BrainProject
    from app.services import workspace_jobs as jobs
    from app.workspace_models import TriageJob
    from backend.app.db import init_db as init_erp, engine as erp, SessionLocal as ERP
    from backend.app.models import Project, CdcSource, CdcAnalysisJob
    jobs.init_workspace_db()
    init_db()
    init_erp()
    try:
        if action == "seed":
            with ERP() as db:
                project = Project(code="RECETTE", title="Chantier de recette")
                db.add(project)
                db.flush()
                pid = project.id
                cdc = CdcSource(project_id=pid, filename="clauses.txt", pages=2)
                db.add(cdc)
                db.flush()
                db.add(CdcAnalysisJob(project_id=pid, source_id=cdc.id, status="running", completed_batches=1, total_batches=2))
                db.commit()
            with SessionLocal() as db:
                source = Source(source_type="email", status="resolution_pending", original_uri="test://recette-mail",
                    sha256=secrets.token_hex(32), source_metadata={"subject":"Réunion de chantier fictive"})
                db.add(source)
                db.flush()
                db.add(SourceArtifact(source_id=source.id, kind="body_text", content_text="Visite de chantier à Brest."))
                brain = BrainProject(code="RECETTE", name="Chantier de recette")
                recording = Source(source_type="audio", status="resolved", original_uri="test://recette-reunion",
                                   sha256=secrets.token_hex(32))
                db.add_all([brain, recording])
                db.flush()
                db.add(MeetingRecording(project_id=brain.id, source_id=recording.id, erp_project_id=pid,
                      title="Réunion fictive", filename="recette.wav", job_kind="transcription", job_status="running"))
                db.commit()
                state = jobs.enqueue(db)
                assert state["total"] == 1 and state["status"] == "queued", state
            return
        with SessionLocal() as db:
            meeting = db.query(MeetingRecording).one()
            assert meeting.job_status == "interrupted" and not meeting.published_meeting_id
            job = db.query(TriageJob).one()
            identity = job.id
            assert job.status == ("interrupted" if action == "resume" else "completed")
        with ERP() as db:
            cdc = db.query(CdcAnalysisJob).one()
            assert cdc.status == "interrupted" and cdc.completed_batches == 1 and cdc.total_batches == 2
        jobs.start_worker()
        assert jobs._thread.is_alive()
        if action == "resume":
            with SessionLocal() as db:
                jobs.change_state(db, identity, "retry")
        end = time.monotonic() + 40
        while time.monotonic() < end:
            with SessionLocal() as db:
                job = db.get(TriageJob, identity)
                if job.status in ("failed", "completed"):
                    assert job.status == "completed" and job.processed == job.total == 1, (job.status, job.error)
                    assert db.query(AuditLog).filter_by(correlation_id=identity, event_type="triage.proposed.v1").count() == 1
                    print(f"Mail après {action} : 1 traité, 1 trace de classement.")
                    return
            time.sleep(.2)
        raise TimeoutError("Le worker mail n’a pas terminé")
    finally:
        jobs.stop_worker()
        engine.dispose()
        erp.dispose()


def agent_process(action, data):
    for folder in ("brain", "erp", "storage"):
        (data / folder).mkdir(exist_ok=True, parents=True)
    env = {k:v for k,v in os.environ.items() if not k.startswith(("AGENT_", "PB_"))}
    env.update(PYTHONPATH=os.pathsep.join(str(ROOT / p) for p in ("shared","agent")),
        PB_DATABASE_URL="sqlite:///" + (data/"brain/project_brain.db").as_posix(), PB_STORAGE_DIR=str(data/"storage"),
        MINIPILOT_HOME=str(data/"erp"), PB_INFOMANIAK_DIR="", PB_MEMORY_ENGINE="fake", PYTHONUTF8="1")
    subprocess.run([AGENT, "-B", __file__, action, str(data)], env=env, check=True, timeout=120)


def verify(root):
    sys.path[:0] = [str(ROOT / "shared"), str(ROOT / "lanceur")]
    from app import Controller
    from agent_service import AgentService
    from command_journal import request_key
    from hermes_fred import HermesFred
    from wg_crypto import private_directory
    source, target = root/"source", root/"destination"
    private_directory(root)
    data = source/"projets"
    agent_process("seed", data)
    def controller(home):
        c = Controller(home, include_legacy=False)
        assert c.hermes is None
        return c
    def close(c):
        c.operations.backups.close()
        c.remote.workspace.shutdown()
        c.remote.voice.close()
        c.wireguard.close()
    c = controller(source/"lanceur")
    phrase = secrets.token_urlsafe(32)
    try:
        c.wireguard.configure({"public_host":"127.0.0.1","listen_port":51820})
        owner = c.wireguard.create_android("Fred recette isolée", "fixture")["id"]
        c.agent_service = AgentService(c.remote, data, AGENT, start_workers=False)
        w = c.remote.workspace
        project = w.action(owner, {"action":"project_create","title":"Recette restauration"})["id"]
        reminder = w.action(owner, {"action":"assistant","operation":"reminder_create","text":"Vérifier le devis",
            "request_key":request_key(),"project":project,"timezone":"UTC",
            "at":(datetime.now(timezone.utc)+timedelta(seconds=5)).isoformat()})["id"]
        archive = c.operations.backups.create(phrase)["file"]
        assert Path(archive).resolve().is_relative_to(root)
    finally:
        close(c)
    c = controller(target/"lanceur")
    pair = {}
    try:
        # Exercise a genuine service stop on the empty destination. Neither
        # loopback listener uses the production port or its account registry.
        hermes = HermesFred(c.remote, lambda: (0, "recette", ""), port=0, private_port=0)
        try:
            hermes.start()
            process = hermes.service.process
            assert process is not None and process.poll() is None and hermes.service.status()["available"]
        finally:
            hermes.close()
        assert process.poll() is not None and not hermes.service.status()["available"]
        print("Processus Hermes de destination démarré puis arrêté avant restauration.", flush=True)
        c.operations.restorations.restore_sync({"file":archive,"password":phrase},
            on_inspected=lambda summary:pair.update(summary["agent"]))
        service = AgentService(c.remote, target/"inactif", AGENT, start_workers=False)
        restored = Path(service.restore_archive(pair["file"], target, phrase))
        assert restored.resolve().is_relative_to(target)
    finally:
        close(c)
    for cycle in (1, 2):
        c = controller(target/"lanceur")
        try:
            w = c.remote.workspace
            if cycle == 1:
                assert not c.remote.metadata()["enabled"] and not c.remote.valid_owner(owner)
                # Restore disables remote accounts. Reactivate only the copied
                # registry. No gateway or WireGuard listener is started.
                c.remote.configure({"enabled":True,"url":"wireguard://10.77.0.1:8766"})
                assert not c.remote.valid_owner(owner)
                assert next(x["status"] for x in c.remote.metadata()["clients"] if x["id"] == owner) == "suspended"
                c.remote.policy({"id":owner, "suspended":False})
            assert c.remote.valid_owner(owner)
            w.start(c.remote.valid_owner)
            end = time.monotonic()+15
            while time.monotonic()<end:
                with closing(sqlite3.connect(w.path)) as db:
                    count = db.execute("SELECT COUNT(*) FROM notifications WHERE owner=? AND type='assistant_reminder' AND json_extract(target,'$.id')=?",(owner,reminder)).fetchone()[0]
                if count:
                    break
                time.sleep(.2)
            assert count == 1, count
            with w.db(owner) as db:
                row=db.execute("SELECT json_extract(payload,'$.state') FROM assistant_items WHERE id=? AND owner=? AND project=?",
                               (reminder, owner, project)).fetchone()
                assert row[0]=="completed"
            agent_process("resume" if cycle==1 else "restart",restored)
            assert c.hermes is None
            print(f"Démarrage {cycle} : Hermes désactivé, rappel enregistré une fois.", flush=True)
        finally:
            close(c)


if __name__ == "__main__":
    if len(sys.argv)>1:
        agent_worker(sys.argv[1],Path(sys.argv[2]))
    else:
        import zoneinfo
        try:
            zoneinfo.ZoneInfo("UTC")
        except zoneinfo.ZoneInfoNotFoundError:
            fallback = ROOT / "toolchain/security-2026-11-11/strata-venv/Lib/site-packages/tzdata/zoneinfo"
            zoneinfo.reset_tzpath([str(fallback.resolve(strict=True))])
        with tempfile.TemporaryDirectory(dir="D:/temp",prefix="kiara-restauration-workers-") as directory:
            verify(Path(directory))
