import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from app.db import Base as BrainBase
from app import models, workspace_models
from backend.app import models as erp_models
from backend.app.db import Base as ErpBase
from sqlalchemy import create_engine


def test_preparation_preserves_sources_and_rejects_ambiguous_owners(tmp_path):
    path = Path(__file__).resolve().parents[2] / "recherche/limites-llm/preparer_reprise.py"
    spec = importlib.util.spec_from_file_location("preparer_reprise", path)
    planner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(planner)
    brain, erp, out = [tmp_path / name for name in ("brain.db", "erp.db", "registre.db")]
    for base, dest in [(BrainBase, brain), (ErpBase, erp)]:
        engine = create_engine("sqlite:///" + dest.as_posix())
        base.metadata.create_all(engine)
        engine.dispose()
    from sqlalchemy.orm import Session
    engine = create_engine("sqlite:///" + brain.as_posix())
    with Session(engine) as db:
        for i in range(4):
            project = models.Project(id=str(i), code=str(i), name="Fictif")
            source = models.Source(id=str(i), project_id=str(i), source_type="email",
                                   status="resolved" if i < 3 else "rejected",
                                   original_uri="test://mail", sha256=str(i)*64,
                                   source_metadata={"attachments": [{"filename": "test.txt"}]})
            db.add_all([project, source])
            db.flush()
            db.add(workspace_models.MailEnrichmentJob(source_id=str(i), project_id=str(i), status="completed"))
        db.add(models.AuditLog(event_type="source_reassigned", actor="recette",
                               payload={"source_id":"1", "previous_project":"ancien"}))
        db.commit()
    engine.dispose()
    engine = create_engine("sqlite:///" + erp.as_posix())
    with Session(engine) as db:
        for i in range(2):
            project = erp_models.Project(id=str(i), title="Fictif")
            db.add(project)
            db.flush()
            db.add_all([erp_models.ProjectOwnership(project_id=str(i), owner_id="compte"+str(i)),
                        erp_models.BrainLink(project_id=str(i), brain_project_id=str(i))])
        db.commit()
    engine.dispose()
    before = [p.read_bytes() for p in (brain, erp)]
    assert planner.prepare(brain, erp, out) == {"à comparer sur copie":1, "revue humaine":2}
    with closing(sqlite3.connect(out)) as db:
        rows = db.execute("SELECT source_id, indices, statut, motif FROM revue ORDER BY source_id").fetchall()
        assert rows[0][1:3] == ("avec pièces", "à comparer sur copie")
        assert "réaffectation" in rows[1][3] and "propriétaire" in rows[2][3]
    assert [p.read_bytes() for p in (brain, erp)] == before
    with pytest.raises(FileExistsError):
        planner.prepare(brain, erp, out)
