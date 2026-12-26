"""Recette Basalt sur données fictives. Utiliser les runtimes Agent et lanceur du candidat."""
import argparse
import asyncio
import json
import re
import urllib.request
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time


def measure(folder, port, model, count, concurrent_chat, eg2):
    from remote import AccessStore, serve_gateway

    os.environ.update(AGENT_TESTING="1", MINIPILOT_HOME=str(folder), PB_MEMORY_ENGINE="eg2" if eg2 else "fake",
                      PB_STORAGE_DIR=str(folder / "storage"), PB_DATABASE_URL="sqlite:///" + (folder / "brain.db").as_posix())
    from app.db import SessionLocal, engine, init_db
    from app.models import KnowledgeItem, Project, ProvenanceLink, Source, SourceArtifact
    from app.services import ai_client, mail_enrichment
    from app.services.settings_service import save_section
    from app.services.workspace_jobs import init_workspace_db
    from app.workspace_models import MailEnrichmentJob

    store = AccessStore(folder)
    token = secrets.token_urlsafe(40)
    store.agent_inference_token = token
    gateway = serve_gateway(store, lambda: (port, model, ""), port=0)
    threading.Thread(target=gateway.serve_forever, daemon=True).start()
    os.environ.update(AGENT_KIARA_INFERENCE_URL=f"http://127.0.0.1:{gateway.server_port}", PB_API_KEY=token)
    original = ai_client._post_json

    generation_started = threading.Event()

    def observe(*args, **kwargs):
        generation_started.set()
        result = original(*args, **kwargs)
        print("Mesures moteur", result.get("usage"), flush=True)
        return result

    try:
        ai_client._post_json = observe
        init_workspace_db()
        init_db()
        facts = [f"Le lot FICTIF-R{i:02} exige une inspection du raccord T{i:02} le {(i-1)%28+1:02} mars 2027, "
                 f"avec un contrôle de pression à {120+i} bars." for i in range(1, count + 1)]
        body = "\n".join(facts)
        with SessionLocal() as db:
            project = Project(code="TEST-RECETTE", name="Fictif")
            db.add(project)
            db.flush()
            source = Source(original_uri="test://mail", sha256="f"*64, source_type="email", status="resolved",
                            project_id=project.id, source_metadata={"subject": "Essais de recette fictifs"})
            db.add(source)
            db.flush()
            db.add(SourceArtifact(source_id=source.id, kind="body_text", content_text=body))
            from app.services.projections import enqueue
            enqueue(db, project.id, "evidence", source_id=source.id)
            project_id = project.id
            job = mail_enrichment.enqueue(db, source, project, True)
            sid, jid = source.id, job.id
            save_section(db, "ai", {"enabled": True, "timeout_s": 300})
            db.commit()
        start = time.monotonic()
        if concurrent_chat:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=1) as pool:
                worker = pool.submit(mail_enrichment.process_next, sid, worker_stage="extraction")
                if not generation_started.wait(timeout=30):
                    raise RuntimeError("Le traitement de fond n’a pas commencé")
                time.sleep(1)
                chat_start = time.monotonic()
                reply = original(os.environ["AGENT_KIARA_INFERENCE_URL"] + "/v1/chat/completions",
                                 {"model": "fred-qwen", "stream": True, "max_tokens": 40,
                                  "messages": [{"role": "user", "content": "Réponds uniquement par le mot bleu."}],
                                  "reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}},
                                 headers={"Authorization": "Bearer " + token}, timeout=180)
                assert "bleu" in reply["choices"][0]["message"]["content"].lower()
                print(f"Chat concurrent terminé en {time.monotonic()-chat_start:.1f} s", flush=True)
                if not worker.result():
                    print("Reprise du mail après le chat", flush=True)
                    mail_enrichment.process_next(sid, worker_stage="extraction")
        else:
            mail_enrichment.process_next(sid, worker_stage="extraction")
        elapsed = time.monotonic() - start
        with SessionLocal() as db:
            rows = db.query(KnowledgeItem, ProvenanceLink).join(ProvenanceLink).filter_by(source_id=sid).all()
            covered, values = set(), set()
            for item, link in rows:
                loc = link.locator or {}
                if loc.get("mode") != "exact":
                    continue
                quote = body[loc["start"]:loc["end"]]
                for i, fact in enumerate(facts, 1):
                    if quote in fact and f"R{i:02}" in quote:
                        covered.add(i)
                        value = (item.subject + " " + item.value).casefold()
                        day = (i-1) % 28 + 1
                        date_pattern = rf"\b0?{day} mars 2027\b|\b2027-03-{day:02}\b|\b{day:02}/03/2027\b"
                        if (f"t{i:02}" in value and str(120+i) in value and "bar" in value
                                and re.search(date_pattern, value)):
                            values.add(i)
            print(f"{elapsed:.1f} s, {len(rows)} connaissances, {len(covered)}/{count} citations localisées")
            print(f"Valeurs portant raccord, pression, unité et date au format reconnu : {len(values)}/{count}")
            assert db.get(MailEnrichmentJob, jid).stage == "memory"
            assert len(covered) == len(rows) == count
        if eg2:
            # The physical embedding service computes vectors. The index and source stay in this temporary profile.
            os.environ.pop("AGENT_KIARA_INFERENCE_URL")
            os.environ.pop("PB_API_KEY")
            url = "http://127.0.0.1:1234"
            with urllib.request.urlopen(url + "/v1/models", timeout=5) as response:
                models = json.load(response)["data"]
            embedding_model = next(m["id"] for m in models if "embeddinggemma" in m["id"].lower())
            with SessionLocal() as db:
                save_section(db, "memory", {"embedding_endpoint": url, "embedding_model": embedding_model})
                db.commit()
        mail_enrichment.process_next(sid, worker_stage="memory")
        with SessionLocal() as db:
            assert db.get(MailEnrichmentJob, jid).status == "completed"
        if eg2:
            from app.services.memory_factory import get_memory_adapter
            adapter = get_memory_adapter(SessionLocal)
            assert Path(adapter.path).resolve().is_relative_to(folder.resolve())
            hits = asyncio.run(adapter.recall(project_id, "pression du raccord", ["evidence"]))
            assert any(row.get("source_id") == sid and "FICTIF-R" in row["excerpt"] for row in hits)
            print("Preuve rappelée depuis l’index isolé avec les vecteurs EG2 réels")
    finally:
        ai_client._post_json = original
        gateway.shutdown()
        gateway.server_close()
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--model", default="Mistral-5-Nano-Uncensored-Basalt")
    parser.add_argument("--count", type=int, choices=range(1, 100), metavar="1..99", default=45)
    parser.add_argument("--concurrent-chat", action="store_true")
    parser.add_argument("--eg2", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir="D:/temp") as temp:
        measure(Path(temp), args.port, args.model, args.count, args.concurrent_chat, args.eg2)
