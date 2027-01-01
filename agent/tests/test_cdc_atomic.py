"""Import CDC atomique : source, pages et job d'analyse dans une transaction.

Aucune IA n'est appelée : ces scénarios vérifient le contrat de la base. Un
import réussi doit avoir écrit la source, ses pages et le job `queued` complet
(verification) dans un seul commit, et n'avoir réveillé le worker qu'après ce
commit. Un verrou ou une erreur de base doit annuler l'import entier et le
signaler comme échec récupérable, jamais comme un succès sans données.
"""
import io
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MINIPILOT_HOME", tempfile.mkdtemp(prefix="agent-cdc-atomic-"))

from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.db import init_db  # noqa: E402
from app.main import app  # noqa: E402
from backend.app.db import Base, SessionLocal, engine, init_db as init_erp  # noqa: E402
from backend.app.models import CdcAnalysisJob, CdcSource, CdcSourcePage  # noqa: E402
from backend.app.routers import cdc as cdc_router  # noqa: E402
from backend.app.services import cdc_jobs  # noqa: E402

CDC_TEXT = (
    "Le support doit supporter une charge de 250 kg sans deformation.\n"
    "La machine doit demarrer automatiquement a 7h.\n"
)


def setup_function(_):
    Base.metadata.drop_all(bind=engine)
    init_erp()
    init_db()


@pytest.fixture
def client():
    return TestClient(app)


def _project(client, code):
    return client.post("/api/v1/projects", json={"code": code, "title": code}).json()["id"]


def _upload(project_id, db, name="cdc.txt", text=CDC_TEXT):
    return cdc_router.store_uploaded_source(
        project_id,
        SimpleNamespace(file=io.BytesIO(text.encode("utf-8")), filename=name,
                        content_type="text/plain"),
        db)


def _counts(pid, db):
    return (db.query(CdcSource).filter_by(project_id=pid).count(),
            db.query(CdcSourcePage).join(
                CdcSource, CdcSource.id == CdcSourcePage.source_id).filter(
                CdcSource.project_id == pid).count(),
            db.query(CdcAnalysisJob).filter_by(project_id=pid).count())


def test_import_writes_source_pages_and_job_in_a_single_commit(client, monkeypatch):
    pid = _project(client, "ATOM-1")
    commits: list[dict] = []
    woken: dict = {}

    def seen_at_wake():
        # le worker ne doit être réveillé qu'une fois la transaction validée :
        # une autre connexion doit déjà voir la source, ses pages et le job.
        with SessionLocal() as other:
            woken["counts"] = _counts(pid, other)

    monkeypatch.setattr(cdc_jobs, "_wake", SimpleNamespace(set=seen_at_wake))

    with SessionLocal() as db:
        real_commit = db.commit

        def counting_commit():
            db.flush()
            commits.append({"counts": _counts(pid, db)})
            real_commit()

        db.commit = counting_commit
        result = _upload(pid, db)

    assert result["status"] == "ready"
    assert result["analysis"]["status"] == "queued"
    # un seul commit, contenant déjà la source, sa page et son job
    assert commits == [{"counts": (1, 1, 1)}]
    assert woken["counts"] == (1, 1, 1)

    with SessionLocal() as db:
        job = db.query(CdcAnalysisJob).filter_by(project_id=pid).one()
        assert job.source_id == result["source_id"]
        assert job.status == "queued"
        # l'import normal planifie l'analyse complète, verification comprise
        assert job.options == {"auto": True, "pages_per_batch": 2, "verify": True}
        assert _counts(pid, db) == (1, 1, 1)


def test_locked_database_rolls_back_whole_import_and_stays_recoverable(client, monkeypatch):
    pid = _project(client, "ATOM-2")
    attempts: list[int] = []
    woken: list[int] = []
    monkeypatch.setattr(cdc_jobs, "_wake", SimpleNamespace(set=lambda: woken.append(1)))

    def locked_commit():
        attempts.append(1)
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    with SessionLocal() as db:
        db.commit = locked_commit
        with pytest.raises(HTTPException) as failure:
            _upload(pid, db)

    assert failure.value.status_code == 503
    assert "verrouillée" in failure.value.detail
    # pas de faux retry : un seul essai, et l'échec est signalé
    assert len(attempts) == 1
    assert woken == []
    with SessionLocal() as db:
        assert _counts(pid, db) == (0, 0, 0)

    # l'import reste possible juste après : rien de partiel n'a été conservé
    with SessionLocal() as db:
        recovered = _upload(pid, db)
    assert recovered["status"] == "ready"
    assert recovered["analysis"]["status"] == "queued"
    with SessionLocal() as db:
        assert _counts(pid, db) == (1, 1, 1)


def test_other_database_error_is_raised_and_leaves_nothing_behind(client, monkeypatch):
    pid = _project(client, "ATOM-3")
    woken: list[int] = []
    monkeypatch.setattr(cdc_jobs, "_wake", SimpleNamespace(set=lambda: woken.append(1)))

    def broken_commit():
        raise OperationalError("COMMIT", {}, Exception("disk I/O error"))

    with SessionLocal() as db:
        db.commit = broken_commit
        with pytest.raises(OperationalError):
            _upload(pid, db)

    assert woken == []
    with SessionLocal() as db:
        assert _counts(pid, db) == (0, 0, 0)


def test_duplicate_upload_reports_running_analysis_without_second_job(client):
    pid = _project(client, "ATOM-4")
    with SessionLocal() as db:
        first = _upload(pid, db)
    with SessionLocal() as db:
        again = _upload(pid, db)

    assert first["status"] == "ready"
    assert again["status"] == "duplicate"
    # doublon déjà en cours : la réponse le signale sans créer d'analyse en double
    assert again["analysis"]["id"] == first["analysis"]["id"]
    with SessionLocal() as db:
        assert _counts(pid, db) == (1, 1, 1)


def test_retry_of_automatic_job_keeps_verification(client):
    pid = _project(client, "ATOM-5")
    with SessionLocal() as db:
        job_id = _upload(pid, db)["analysis"]["id"]
        job = db.get(CdcAnalysisJob, job_id)
        assert job.options["verify"] is True
        # job automatique interrompu, avec des options antérieures à la garantie
        job.status = "failed"
        job.error = "Panne du moteur"
        job.options = {"auto": True, "pages_per_batch": 2}
        db.commit()

    response = client.post(f"/api/v1/projects/{pid}/cdc/jobs/{job_id}/retry")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "queued"
    with SessionLocal() as db:
        job = db.get(CdcAnalysisJob, job_id)
        assert job.status == "queued"
        assert job.options == {"auto": True, "pages_per_batch": 2, "verify": True}
