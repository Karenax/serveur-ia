"""Exact ERP/source bindings for the project's derived, autonomous views.

This port never resolves authority from a model-produced reference, a Brain ID,
an index, or the absence of another BrainLink. It does not import, classify,
authorize approval, change a source, or fall back to a real user's identity.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timezone
import hashlib
import json
import re

from fastapi import HTTPException
from sqlalchemy import and_, or_, select

from app.models import MeetingRecording, Source, SourceArtifact
from ..db import SessionLocal as ERP
from ..models import BrainLink, Project
from .project_operator import Operator, operator_context, require_project_access

VERSION = 1
WORKER_ID = "kiara-project-progress"
MAX_PAGE = 200
PRIMARY_KINDS = frozenset({
    "attachment_text", "body_text", "document_page", "document_text", "note_text",
    "published_note_text", "sheet_row", "transcription", "web_page", "ocr",
})
_NOTE_FIELDS = ("erp_project_id", "note_id", "note_version_id", "note_revision", "note_sha256")
_PROOF_FIELDS = (
    "erp_project_id", "brain_project_id", "scope_stamp", "source_id", "source_sha256",
    "source_version", "artifact_id", "artifact_sha256", "kind", "locator",
)
_LOCATOR_FIELDS = (
    "physical_page", "printed_page", "document_part", "ordinal", "sheet", "range",
    "attachment_index", "attachment_sha256", "archive_member",
)
_HASH = re.compile(r"[0-9a-f]{64}")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utc(value):
    return value.replace(tzinfo=value.tzinfo or timezone.utc).astimezone(timezone.utc).isoformat() if value else None


@dataclass(frozen=True)
class ProjectScope:
    project_id: str
    brain_project_id: str | None
    shared_brain: bool
    operator: Operator
    stamp: str
    active: bool
    worker: bool


@contextmanager
def worker_context(project_id):
    """Call only after a trusted job admission check. Grants no ERP write authority."""
    require_project_access(project_id)
    with operator_context(Operator(WORKER_ID, "reader", frozenset({project_id}))):
        yield


def project_scope(db, project_id, *, worker=False) -> ProjectScope:
    """Capture the exact ERP mapping under the current operator, not the browser selector."""
    if not isinstance(project_id, str) or not project_id or len(project_id) > 128:
        raise HTTPException(404, "Projet introuvable")
    actor = require_project_access(project_id)
    if worker and actor != Operator(WORKER_ID, "reader", frozenset({project_id})):
        raise HTTPException(403, "Le traitement de fond doit être limité à cette affaire.")
    row = db.execute(select(Project.status, BrainLink.brain_project_id, BrainLink.updated_at)
                     .outerjoin(BrainLink, BrainLink.project_id == Project.id).where(Project.id == project_id)).first()
    if row is None or worker and row.status != "active":
        raise HTTPException(404, "Projet introuvable")
    brain_id = row.brain_project_id
    shared = brain_id is not None and db.scalar(select(BrainLink.project_id).where(
        BrainLink.brain_project_id == brain_id, BrainLink.project_id != project_id).limit(1)) is not None
    stamp = digest(json.dumps([VERSION, project_id, brain_id, _utc(row.updated_at)], separators=(",", ":")))
    return ProjectScope(project_id, brain_id, shared, actor, stamp, row.status == "active", worker)


def _scope_current(erp, scope):
    try:
        # Even an authorized operator cannot reuse a scope captured for another principal.
        return project_scope(erp, scope.project_id, worker=scope.worker) == scope and scope.active
    except HTTPException:
        return False


def _as_dict(value):
    return value if isinstance(value, dict) else {}


def _restricted(meta):
    return (any(meta.get(flag) for flag in ("derived", "ai_generated", "superseded", "private", "personal"))
            or meta.get("visibility") in ("private", "personal")
            or meta.get("origin_kind") in ("progress", "progress_note", "assistant_summary", "personal_note", "personal_file"))


def _declared_origins(*metadata):
    # A null, unexpected type or empty explicit owner is not a positive grant.
    return [meta["erp_project_id"] for meta in metadata if "erp_project_id" in meta]


def _artifact_rows(brain, scope):
    source_origin = Source.source_metadata["erp_project_id"].as_string()
    artifact_origin = SourceArtifact.content_json["erp_project_id"].as_string()
    # Restrict most out-of-scope rows before retrieving passage text. Reviewed
    # recordings also carry the authorizing identity in their own canonical row.
    reviewed = select(MeetingRecording.id).where(
        MeetingRecording.source_id == Source.id, MeetingRecording.project_id == scope.brain_project_id,
        MeetingRecording.erp_project_id == scope.project_id, MeetingRecording.revision > 0,
        MeetingRecording.reviewed_revision == MeetingRecording.revision).exists()
    return (select(Source, SourceArtifact).join(SourceArtifact, SourceArtifact.source_id == Source.id)
            .where(Source.project_id == scope.brain_project_id, Source.status == "resolved",
                   SourceArtifact.kind.in_(PRIMARY_KINDS),
                   or_(source_origin.is_(None), source_origin == scope.project_id),
                   or_(artifact_origin.is_(None), artifact_origin == scope.project_id),
                   or_(source_origin == scope.project_id, artifact_origin == scope.project_id,
                       and_(SourceArtifact.kind == "transcription", reviewed)))
            .execution_options(populate_existing=True))


def _current_note(erp, scope, source_meta, artifact):
    from ..models import Meeting
    from ..project_note_models import NoteVersion, ProjectNote
    from .project_notes import _value

    details = _as_dict(artifact.content_json)
    expected_origin = "erp_note" if artifact.kind == "note_text" else "published_erp_note"
    if source_meta.get("origin_kind") != expected_origin or details.get("origin_kind") != expected_origin:
        return None
    if any(source_meta.get(key) is None or source_meta[key] != details.get(key) for key in _NOTE_FIELDS):
        return None
    version = erp.scalar(select(NoteVersion).join(ProjectNote, ProjectNote.current_version_id == NoteVersion.id).where(
        ProjectNote.project_id == scope.project_id, ProjectNote.id == source_meta["note_id"],
        ProjectNote.revision == NoteVersion.revision, NoteVersion.project_id == scope.project_id,
        NoteVersion.note_id == ProjectNote.id, NoteVersion.id == source_meta["note_version_id"],
        NoteVersion.revision == source_meta["note_revision"], NoteVersion.sha256 == source_meta["note_sha256"]
    ).execution_options(populate_existing=True))
    if version is None or version.actor_id == WORKER_ID:
        return None
    try:
        value = _value(version)
    except HTTPException:
        return None
    if value.get("operation") == "delete" or artifact.content_text != value["title"] + "\n" + value["plain_text"]:
        return None
    if artifact.kind == "published_note_text":
        meeting_id = source_meta.get("meeting_id")
        if not meeting_id or meeting_id != details.get("meeting_id") or not erp.scalar(
            select(Meeting.id).where(Meeting.id == meeting_id, Meeting.project_id == scope.project_id)
        ):
            return None
    locator = {key: source_meta[key] for key in _NOTE_FIELDS}
    return version.sha256, version.id, "note:" + version.note_id, value["title"], locator, (
        f"/api/v1/projects/{scope.project_id}/notes/{version.note_id}/versions/{version.id}")


def _current_recording(brain, scope, source, artifact):
    from app.services.meeting_audio import transcript_text

    details = _as_dict(artifact.content_json)
    recording_id = details.get("recording_id")
    if not isinstance(recording_id, str) or not recording_id:
        return None
    recording = brain.scalar(select(MeetingRecording).where(
        MeetingRecording.id == recording_id, MeetingRecording.source_id == source.id,
        MeetingRecording.project_id == scope.brain_project_id, MeetingRecording.erp_project_id == scope.project_id,
        MeetingRecording.revision > 0, MeetingRecording.reviewed_revision == MeetingRecording.revision
    ).execution_options(populate_existing=True))
    if (recording is None or recording.revision != details.get("revision")
            or details.get("segments") != recording.segments or details.get("speaker_names") != recording.speaker_names):
        return None
    try:
        if artifact.content_text != transcript_text(recording.segments, recording.speaker_names):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    return (source.sha256, str(recording.revision), "recording:" + recording.id, recording.title,
            {"recording_id": recording.id, "revision": recording.revision},
            f"/api/v1/workspace/sources/{source.id}/passages")


def _current_library(brain, scope, source, meta, details):
    from app.source_library_models import LibraryItem, LibraryVersion

    item_id, version_id = meta.get("library_item_id"), meta.get("library_version_id")
    if not all(isinstance(value, str) and value for value in (item_id, version_id)):
        return None
    row = brain.execute(select(LibraryVersion.content_sha256, LibraryVersion.source_id, LibraryVersion.provenance,
                               LibraryItem.title).join(LibraryItem, LibraryItem.id == LibraryVersion.item_id).where(
        LibraryVersion.id == version_id, LibraryVersion.item_id == item_id,
        LibraryItem.project_id == scope.brain_project_id, LibraryItem.current_source_id == source.id)).first()
    if not row or row.content_sha256 != meta.get("content_sha256"):
        return None
    if any(owner != scope.project_id for owner in _declared_origins(_as_dict(row.provenance))):
        return None
    if row.source_id != source.id and (meta.get("extraction_version_id") != source.id
                                      or details.get("extraction_version_id") != source.id
                                      or details.get("content_version_id") != version_id):
        return None
    return row.content_sha256, version_id, "library:" + item_id, row.title


def _current_attachment(meta, details):
    if (type(details.get("attachment_index")) is not int or details["attachment_index"] < 0
            or not isinstance(details.get("attachment_sha256"), str)
            or not _HASH.fullmatch(details["attachment_sha256"])):
        return False
    extraction = _as_dict(meta.get("attachment_extraction"))
    parts = extraction.get("parts")
    return (isinstance(parts, list) and details.get("extraction_version") is not None
            and extraction.get("version") == details.get("extraction_version")
            and any(part.get("index") == details["attachment_index"] and part.get("sha256") == details["attachment_sha256"]
                    for part in parts if isinstance(part, dict)))


def _proof(erp, brain, scope, source, artifact, *, include_text):
    if (source.project_id != scope.brain_project_id or source.status != "resolved"
            or artifact.source_id != source.id or not _HASH.fullmatch(source.sha256 or "")):
        return None
    meta, details = _as_dict(source.source_metadata), _as_dict(artifact.content_json)
    text = artifact.content_text
    if (not isinstance(text, str) or not text.strip() or artifact.kind not in PRIMARY_KINDS
            or _restricted(meta) or _restricted(details) or details.get("visual_review_required")
            or details.get("extraction_status") not in (None, "extracted", "ocr_extracted")):
        return None
    owners = _declared_origins(meta, details)
    if any(owner != scope.project_id for owner in owners) or (not owners and artifact.kind != "transcription"):
        return None
    if meta.get("origin_kind") in ("erp_note", "published_erp_note") and artifact.kind not in ("note_text", "published_note_text"):
        return None
    if artifact.kind in ("note_text", "published_note_text"):
        capture = _current_note(erp, scope, meta, artifact)
    elif artifact.kind == "transcription":
        capture = _current_recording(brain, scope, source, artifact)
    else:
        if artifact.kind in ("attachment_text", "body_text") and source.source_type != "email":
            return None
        if artifact.kind == "attachment_text" and not _current_attachment(meta, details):
            return None
        if meta.get("origin_kind") == "library_import" or "library_item_id" in meta or "library_version_id" in meta:
            document = _current_library(brain, scope, source, meta, details)
            if document is None:
                return None
        else:
            document = (source.sha256, source.id, "source:" + source.id,
                        meta.get("subject") or meta.get("filename") or "Source du projet")
        locator = {key: details[key] for key in _LOCATOR_FIELDS if type(details.get(key)) in (str, int)}
        capture = (*document, locator, f"/api/v1/workspace/sources/{source.id}/passages")
    if capture is None:
        return None
    source_hash, version, root, label, locator, url = capture
    if not isinstance(source_hash, str) or not _HASH.fullmatch(source_hash):
        return None
    return {"erp_project_id": scope.project_id, "brain_project_id": scope.brain_project_id,
            "scope_stamp": scope.stamp, "source_id": source.id, "source_sha256": source_hash,
            "source_version": version, "artifact_id": artifact.id, "artifact_sha256": digest(text),
            "root_id": root, "kind": artifact.kind, "label": str(label)[:240], "locator": locator,
            "source_url": url, "created_at": _utc(artifact.created_at), "source_date": _utc(source.captured_at),
            "text_chars": len(text),
            **({"text": text} if include_text else {})}


@contextmanager
def _erp_session(existing):
    if existing is not None:
        yield existing
    else:
        with ERP() as session:
            yield session


def _scan_proofs(erp, brain, scope, query, *, limit, after_id="", include_text, recent):
    result = []
    cursor_id, cursor_date = after_id, None
    while len(result) < limit:
        if recent:
            page = query.order_by(SourceArtifact.created_at.desc(), SourceArtifact.id)
            if cursor_date is not None:
                page = page.where(or_(SourceArtifact.created_at < cursor_date,
                                      and_(SourceArtifact.created_at == cursor_date, SourceArtifact.id > cursor_id)))
        else:
            page = query.where(SourceArtifact.id > cursor_id).order_by(SourceArtifact.id)
        rows = list(brain.execute(page.limit(MAX_PAGE)))
        if not rows:
            break
        for source, artifact in rows:
            value = _proof(erp, brain, scope, source, artifact, include_text=include_text)
            if value is not None:
                result.append(value)
                if len(result) == limit:
                    return result
        cursor_id, cursor_date = rows[-1][1].id, rows[-1][1].created_at
    return result


def primary_proofs(brain, scope, *, limit=100, after_id="", include_text=True, recent=False, erp_db=None,
                   source_ids=None):
    """Read proof rows by stable ID, or select the latest eligible rows."""
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE or not isinstance(after_id, str) or recent and after_id:
        raise ValueError("Invalid proof page")
    with _erp_session(erp_db) as erp:
        if not _scope_current(erp, scope) or not scope.brain_project_id:
            return []
        query = _artifact_rows(brain, scope)
        if source_ids is not None:
            query = query.where(Source.id.in_(source_ids))
        return _scan_proofs(erp, brain, scope, query, limit=limit, after_id=after_id,
                            include_text=include_text, recent=recent)


def scoped_sources(brain, scope, *, erp_db=None):
    """Only sources with at least one primary proof in the authorized project."""
    ids, after_id = set(), ""
    while batch := primary_proofs(brain, scope, after_id=after_id, limit=MAX_PAGE, include_text=False, erp_db=erp_db):
        ids.update(proof["source_id"] for proof in batch)
        after_id = batch[-1]["artifact_id"]
    # Re-check origin rather than returning an unbound identity from an index.
    with _erp_session(erp_db) as erp:
        if not ids or not _scope_current(erp, scope):
            return []
        return list(brain.scalars(select(Source).where(Source.id.in_(ids), Source.status == "resolved",
                    Source.project_id == scope.brain_project_id).order_by(Source.id).execution_options(populate_existing=True)))


def get_primary_proof(brain, scope, artifact_id, *, include_text=True, erp_db=None):
    """Direct lookup; verification is the same as for the project-wide scan."""
    if not isinstance(artifact_id, str) or not 1 <= len(artifact_id) <= 128:
        return None
    with _erp_session(erp_db) as erp:
        if not _scope_current(erp, scope) or not scope.brain_project_id:
            return None
        row = brain.execute(_artifact_rows(brain, scope).where(SourceArtifact.id == artifact_id)).first()
        if row is None:
            return None
        return _proof(erp, brain, scope, *row, include_text=include_text)


def proof_reference(proof):
    """Keep only the versioned binding, without duplicating document text."""
    return {field: proof[field] for field in _PROOF_FIELDS}


def load_proof(db, brain, scope, ref):
    """A former reference is not authorization. Resolve it and compare its full revision."""
    if not isinstance(ref, dict) or ref.get("erp_project_id") != scope.project_id:
        return None
    current = get_primary_proof(brain, scope, ref.get("artifact_id"), erp_db=db)
    if current is None or any(ref.get(field) != current[field] for field in _PROOF_FIELDS):
        return None
    for field in ("quote", "citation"):
        if field in ref and (not isinstance(ref[field], str) or not ref[field].strip() or ref[field] not in current["text"]):
            return None
    return current


def proof_is_current(db, brain, scope, proof):
    return load_proof(db, brain, scope, proof) is not None
