"""Ingestion mail partagée (upload, bulk, scan dossier)."""
from app.operational_limits import DOCUMENT_IMPORT_BYTES
from sqlalchemy.orm import Session
from ..models import Project, Source, SourceArtifact, Proposal, MemoryDatasetMapping, AuditLog
from .ingestion import sha256_bytes, parse_eml, extract_candidates
from .resolution import choose_candidate, merge_ai_hints, resolve_project
from .mail_learning import build_learning_context
from .project_automation import safe_archived_brain_ids
import json
from ..config import RAW_DIR
import uuid
from pathlib import Path


def _audit(db: Session, event_type: str, project_id: str | None, actor: str, payload: dict):
    db.add(AuditLog(event_type=event_type, project_id=project_id, actor=actor,
                    payload=payload, correlation_id=str(uuid.uuid4())))


def _ensure_mapping(db: Session, project_id: str, purpose: str) -> MemoryDatasetMapping:
    m = db.query(MemoryDatasetMapping).filter_by(project_id=project_id, purpose=purpose, engine="eg2").first()
    if not m:
        m = MemoryDatasetMapping(project_id=project_id, purpose=purpose, engine="eg2",
                                 dataset_name=__import__("app.services.eg2_memory", fromlist=["dataset_name_for"]).dataset_name_for(project_id, purpose),
                                 engine_version="eg2-v1")
        db.add(m)
        db.flush()
    return m


async def ingest_eml_bytes(db: Session, raw: bytes, mem, candidate_project_id: str | None = None,
                           origin: str = "upload", origin_path: str | None = None,
                           defer_analysis: bool = False, *, assigned_project: Project | None = None) -> dict:
    """Ingère un .eml brut. Idempotent par sha256. IA locale/API si configurée, sinon heuristique."""
    result, project_id = _store_eml_bytes(db, raw, candidate_project_id, origin, origin_path,
                                          defer_analysis, assigned_project=assigned_project)
    if project_id:
        from .projections import process

        await process(db, mem, project_id)
    return result


def ingest_bulk_eml(factory, raw: bytes, candidate_project_id: str | None, filename: str | None) -> dict:
    """Commit one bulk source, then project it on the shared projection loop."""
    with factory() as db:
        result, project_id = _store_eml_bytes(db, raw, candidate_project_id, "bulk-upload", filename)
    if project_id:
        from .projections import process_in_worker

        process_in_worker(factory, project_id)
    return result


def _explicit_mail_origin(brain_id: str) -> dict:
    """Only an explicit import by the owner of the uniquely linked affair is evidence."""
    from backend.app.db import SessionLocal
    from backend.app.models import BrainLink, ProjectOwnership, Project as ErpProject
    from backend.app.services.project_operator import current_operator

    actor = current_operator()
    if actor.role == "reader" or actor.project_ids is None:
        return {}
    with SessionLocal() as erp:
        links = erp.query(BrainLink).filter_by(brain_project_id=brain_id).limit(2).all()
        if len(links) != 1 or links[0].project_id not in actor.project_ids:
            return {}
        pid = links[0].project_id
        owner = erp.get(ProjectOwnership, pid)
        project = erp.get(ErpProject, pid)
        if not owner or owner.owner_id != actor.id or not project or project.status != "active":
            return {}
        return {"erp_project_id": pid, "erp_assignment": {"actor": actor.id, "method": "project-upload"}}


def _store_eml_bytes(db: Session, raw: bytes, candidate_project_id: str | None,
                     origin: str, origin_path: str | None, defer_analysis: bool = False,
                     *, assigned_project: Project | None = None) -> tuple[dict, str | None]:
    # The return value carries the post-commit projection scope without an ORM object.
    h = sha256_bytes(raw)
    from .mail_identity import fingerprint, remember_identity
    from ..models import MailIdentity
    from .project_access import require_brain
    if assigned_project is not None:
        require_brain(assigned_project.id)
    if candidate_project_id:
        require_brain(candidate_project_id)
    identity = db.get(MailIdentity, fingerprint(raw))
    existing = db.query(Source).filter_by(sha256=h).first()
    if not existing and identity:
        existing = db.get(Source, identity.source_id)
    if existing:
        from .project_access import filter_sources
        if not filter_sources(db.query(Source.id).filter_by(id=existing.id)).first():
            return {"status": "duplicate"}, None
        return {"status": "duplicate", "source_id": existing.id, "sha256": h}, None
    parsed = parse_eml(raw)
    if assigned_project is not None and not (parsed["sender"] or parsed["subject"] or parsed["message_id"]):
        from fastapi import HTTPException
        raise HTTPException(422, "Le fichier ne contient pas de message EML reconnu.")
    dest = RAW_DIR / f"{h}.eml"
    if not dest.exists():
        dest.write_bytes(raw)
    from .triage import _explicit_reference, _real_projects, TRIAGE_THRESHOLD
    # L'état d'archive est lu avant toute liste IA : échec fermé si indéterminé.
    archived = safe_archived_brain_ids(db)
    manual_target = assigned_project
    if manual_target is None and candidate_project_id:
        manual_target = db.get(Project, candidate_project_id)
    scope = [manual_target] if manual_target is not None else _real_projects(db)
    archived_scope = [p for p in scope if archived is not None and p.id in archived]
    # Une affaire archivée n'entre ni dans l'apprentissage, ni dans la
    # résolution automatique, ni dans les listes transmises à l'IA.
    projects = [] if archived is None else [p for p in scope if p.id not in archived]
    learning = build_learning_context(db, projects)
    reso = resolve_project(parsed, projects, None, learning)
    manual_archived = archived is not None and manual_target is not None \
        and manual_target.id in archived
    archived_reference = _explicit_reference(parsed, archived_scope)

    def automatic_blocked(project_id: str) -> bool:
        return archived is None or project_id in archived

    # --- IA : boost résolution + extraction ---
    ai_cfg = {}
    ai_used = False
    coverage = None
    ai_summary = None
    ai_items: list[dict] | None = None
    try:
        from .settings_service import get_section
        from .ai_client import classify_email
        ai_cfg = get_section(db, "ai")
        # Attribution manuelle à une archive : source conservée, aucun appel IA.
        if ai_cfg.get("enabled") and not defer_analysis and archived is not None and not manual_archived:
            proj_dicts = [{"code": p.code, "name": p.name, "aliases": p.aliases or [],
                           **learning.describe(p.id)} for p in projects]
            clf = classify_email({**ai_cfg, "mail_routing_only": assigned_project is None}, parsed["subject"], parsed["body_text"], parsed["sender"], proj_dicts,
                                 None, parsed["to"] + parsed["cc"])
            if clf:
                ai_used = True
                coverage = clf.get("coverage")
                ai_summary = clf.get("summary")
                ai_items = clf.get("items", []) if assigned_project is not None else None
                # croise hints IA avec projets connus -> complète la résolution déterministe
                merge_ai_hints(reso, projects, clf.get("project_hints", []))
                # Les indices IA suggèrent un projet ; ils ne le valident pas.
    except Exception:
        pass
    project_id = None
    needs_extraction = False
    auto_classified = False
    status = "resolution_pending"
    if assigned_project is not None:
        project_id = assigned_project.id
        status = "resolved"
    elif reso["auto"] and not defer_analysis and not automatic_blocked(reso["candidates"][0]["project_id"]):
        project_id = reso["candidates"][0]["project_id"]
        status = "resolved"
    elif not defer_analysis and manual_target is not None:
        project_id = manual_target.id
        status = "resolved"
    s = Source(source_type="email", status=status, project_id=project_id,
               author=parsed["sender"], participants=parsed["to"] + parsed["cc"],
               original_uri=str(dest), sha256=h, mime_type="message/rfc822",
               captured_at=parsed["captured_at"],
               source_metadata={**(_explicit_mail_origin(project_id) if assigned_project is not None else {}),
                                "subject": parsed["subject"], "message_id": parsed["message_id"],
                                "in_reply_to": parsed["in_reply_to"], "references": parsed["references"],
                                "attachments": parsed["attachments"], "resolution": reso,
                                "origin": origin, "origin_path": origin_path, "raw_path": str(dest),
                                **({"mail_body_coverage": coverage} if coverage else {}),
                                "ai_used": ai_used, "ai_summary": ai_summary})
    db.add(s)
    db.flush()
    remember_identity(db, s.id, raw)
    db.add(SourceArtifact(source_id=s.id, kind="body_text", content_text=parsed["body_text"],
                          content_json={"subject": parsed["subject"]}))
    if ai_summary:
        db.add(SourceArtifact(source_id=s.id, kind="ai_summary", content_text=ai_summary,
                              content_json={"provider": "ai"}))
    _audit(db, "source.received.v1", project_id, origin, {"source_id": s.id, "origin_path": origin_path,
                                                          "ai_used": ai_used})
    if status == "resolved":
        # Une affaire archivée ne reçoit aucune projection EG2 automatique.
        target_archived = automatic_blocked(project_id)
        if not target_archived:
            from .projections import enqueue
            enqueue(db, project_id, "evidence", source_id=s.id)
        needs_extraction = bool(not target_archived and ai_cfg.get("enabled")
                                and (ai_items is None or parsed["attachments"]))
        item_count = 0
        if not target_archived:
            cands = ai_items if ai_items is not None else (
                [] if needs_extraction else extract_candidates(parsed["body_text"], parsed["subject"]))
            from .triage import store_mail_candidates
            item_count = store_mail_candidates(db, s, project_id, cands,
                                               'IA' if ai_items is not None else 'heuristique')
        if not target_archived and (assigned_project is not None or needs_extraction):
            from .mail_enrichment import enqueue as enqueue_enrichment
            enqueue_enrichment(db, s, assigned_project or db.get(Project, project_id),
                               needs_ai=needs_extraction, items=item_count)
        _audit(db, "proposal.created.v1", project_id, "system", {"source_id": s.id})
    else:
        _audit(db, "project.resolution_required.v1", None, "system",
               {"source_id": s.id, "candidates": reso["candidates"]})
        best = choose_candidate([c for c in reso["candidates"]
                                 if not automatic_blocked(c["project_id"])], TRIAGE_THRESHOLD)
        explicit_best = bool(best and {"explicit_code", "explicit_alias"}
                             & set(best.get("reasons", [])))
        # Référence exacte à une archive : pas de bascule automatique vers une
        # autre affaire sur un indice faible.
        archive_blocks_auto = archived_reference and not explicit_best
        suggested = None if archive_blocks_auto else (
            best if best and any(p.id == best["project_id"] for p in projects) else None)
        proposal_value = {"candidates": reso["candidates"]}
        if archive_blocks_auto:
            proposal_value["archived_reference"] = True
        proposal = Proposal(project_id=suggested["project_id"] if suggested else None,
                        source_id=s.id, kind="project_attach",
                        subject=f"Rattacher mail: {parsed['subject'][:100]}",
                        value=json.dumps(proposal_value, ensure_ascii=False),
                        confidence=suggested["score"] if suggested else 0.3,
                        reason=("suggestion de projet : " + ", ".join(suggested.get("reasons", [])))
                        if suggested else ("référence à une affaire archivée : classement manuel"
                                           if archive_blocks_auto else "résolution ambiguë"))
        db.add(proposal)
        db.flush()
        if not defer_analysis and not archive_blocks_auto:
            from .triage import auto_classify_proposal
            if auto_classify_proposal(db, proposal, ai_cfg):
                auto_classified = True
                project_id, status = s.project_id, s.status
    db.commit()
    result = {"status": status, "source_id": s.id, "sha256": h,
              "project_id": project_id, "candidates": reso["candidates"],
              "subject": parsed["subject"]}
    if status == "resolved":
        from .mail_team import sync_classified_mail
        sync_classified_mail(s)
    if assigned_project is not None or (status == "resolved" and not auto_classified and needs_extraction):
        from .mail_enrichment import wake
        wake()
    terminal_blocked = bool(project_id and automatic_blocked(project_id))
    return result, None if auto_classified or assigned_project is not None or terminal_blocked else project_id


DEFAULT_WATCH_DIR = str(Path.home() / "Downloads" / "Infomaniak-IA")


def mail_scan_directory(folder, allowed):
    from backend.app.services.document_file_access import _absolute

    requested, root = Path(_absolute(folder)), Path(_absolute(allowed))
    if not requested.is_relative_to(root):
        raise PermissionError('Dossier EML hors périmètre')
    canonical_root = root.resolve()
    resolved = requested.resolve()
    if not resolved.is_relative_to(canonical_root):
        raise PermissionError('Dossier EML hors périmètre')
    return resolved


def scan_folder(folder: str | Path, db_factory, mem, candidate_project_id: str | None = None,
                limit: int = 500) -> dict:
    """Scan synchrone d'un dossier *.eml (appelé depuis endpoint)."""
    import asyncio
    import hashlib
    import os
    from bisect import bisect_right
    from sqlalchemy.dialects.sqlite import insert
    from ..models import AppSetting
    from backend.app.services.document_file_access import _handle_path

    p = folder if isinstance(folder, Path) else Path(folder).resolve()
    if not p.is_dir():
        return {"error": f"Dossier introuvable: {folder}", "scanned": 0}
    files = sorted(p.glob("*.eml"))
    def setting_key(kind, path):
        return "mail-scan-" + kind + ":" + hashlib.sha256(str(path).encode("utf-8")).hexdigest()

    def save_setting(db, key, value):
        stmt = insert(AppSetting).values(key=key, value=value)
        db.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))

    cursor_key = setting_key("cursor", p)
    with db_factory() as db:
        cursor = db.get(AppSetting, cursor_key)
        last = cursor.value.get("name") if cursor else None
    if last:
        index = bisect_right(files, p / last)
        files = files[index:] + files[:index]
    stats = {"folder": str(p), "scanned": 0, "imported": 0, "duplicates": 0,
             "resolved": 0, "pending": 0, "errors": []}
    last_scanned = None
    for f in files[:max(500, limit)]:
        if stats["imported"] + len(stats["errors"]) >= limit:
            break
        stats["scanned"] += 1
        last_scanned = f.name
        signature = None
        source_id = None
        failure = None
        key = setting_key("file", f)
        try:
            if f.resolve(strict=True) != f or not f.is_file():
                raise ValueError('Fichier EML redirigé ou non régulier')
            with f.open('rb') as stream:
                if _handle_path(stream) != f:
                    raise ValueError('Emplacement du fichier EML modifié')
                stamp = os.fstat(stream.fileno())
                signature = [stamp.st_size, stamp.st_mtime_ns, stamp.st_ctime_ns, stamp.st_ino]
                with db_factory() as db:
                    prior = db.get(AppSetting, key)
                    if prior and prior.value.get("signature") == signature:
                        previous_id = prior.value.get("source_id")
                        if previous_id and db.get(Source, previous_id) is not None:
                            source_id = previous_id
                            stats["duplicates"] += 1
                            continue
                raw = stream.read(DOCUMENT_IMPORT_BYTES + 1)
            if not raw:
                raise ValueError('fichier EML vide')
            if len(raw) > DOCUMENT_IMPORT_BYTES:
                raise ValueError('fichier trop volumineux')
            with db_factory() as db:
                res = asyncio.run(ingest_eml_bytes(db, raw, mem, candidate_project_id,
                                                   origin="folder-scan", origin_path=str(f)))
            source_id = res["source_id"]
            if res["status"] == "duplicate":
                stats["duplicates"] += 1
            else:
                stats["imported"] += 1
                if res["status"] == "resolved":
                    stats["resolved"] += 1
                else:
                    stats["pending"] += 1
        except Exception as e:
            stats["errors"].append(f"{f.name}: {e}")
            failure = str(e)[:1024]
        with db_factory() as db:
            save_setting(db, key, {"name": f.name, "signature": signature,
                                   "source_id": source_id, "error": failure})
            db.commit()
    if last_scanned is not None:
        with db_factory() as db:
            save_setting(db, cursor_key, {"name": last_scanned})
            db.commit()
    return stats
