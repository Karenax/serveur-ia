"""Include only source parents used by a project's knowledge, including its inbox."""
from collections import defaultdict
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import select


def library_content_hash(source):
    metadata = source.get('source_metadata')
    if isinstance(metadata, dict) and metadata.get('origin_kind') == 'library_import' and metadata.get('library_item_id'):
        return metadata.get('content_sha256')
    return None


def referenced_sources(brain):
    return {row['source_id'] for name in ('proposals', 'provenance_links', 'memory_projections', 'meeting_recordings')
            for row in brain.get(name, []) if row.get('source_id')}


def validate_detached_sources(brain):
    used = referenced_sources(brain)
    if any(row.get('project_id') is None and row['id'] not in used for row in brain.get('sources', [])):
        raise HTTPException(400, 'Source non classée sans relation au projet : import global interdit')


def select_project_content(brain, project_id, *, shared):
    """Keep only the ERP affair's evidence and its dependent rows in an individual archive.

    A restored affair can share its canonical Brain core with the affair it was copied
    from. The raw audio source is deduplicated by content, so both affairs' recordings
    reference the same source row. That common evidence is only accepted when the
    recordings themselves prove it: every declared owner of the source must still hold
    a recording on it. Knowledge derived from that evidence keeps the same scope, while
    everything specific to one affair (recording, frozen transcription, conversation)
    remains in that affair's export only.
    """
    reason = "Des connaissances ne peuvent pas être attribuées à une seule affaire. Utilisez la sauvegarde globale."
    owners = defaultdict(set)
    def declare(identifier, owner):
        if owner is not None:
            if not isinstance(owner, str) or not owner:
                raise HTTPException(409, reason)
            owners[identifier].add(owner)

    def scope_of(identifier):
        if not isinstance(identifier, str) or not identifier:
            raise HTTPException(409, reason)
        scope = owners[identifier]
        if not scope:
            raise HTTPException(409, reason)
        return scope

    def inherit(identifier, scope):
        if not isinstance(identifier, str) or not identifier:
            raise HTTPException(409, reason)
        expected = owners[identifier]
        common = expected & scope if expected else set(scope)
        if not common:
            raise HTTPException(409, reason)
        owners[identifier] = common

    def joint_scope(row, fields):
        scopes = [scope_of(row[field]) for field in fields if row.get(field)]
        common = set.intersection(*scopes) if scopes else set()
        if not common:
            raise HTTPException(409, reason)
        return common

    audio_sources = set()
    for row in brain.get("sources", []):
        meta = row.get("source_metadata") or {}
        if not isinstance(meta, dict) or meta.get("origin_kind") in {"erp_note", "published_erp_note"} and not meta.get("erp_project_id"):
            raise HTTPException(409, reason)
        declare(row["id"], meta.get("erp_project_id"))
        if row.get('source_type') == 'meeting':
            audio_sources.add(row['id'])
    recorded = defaultdict(set)
    recording_sources = {}
    for row in brain.get("meeting_recordings", []):
        declare(row["source_id"], row.get("erp_project_id"))
        declare(row["id"], row.get("erp_project_id"))
        if row.get("source_id") and isinstance(row.get("erp_project_id"), str) and row["erp_project_id"]:
            recorded[row["source_id"]].add(row["erp_project_id"])
        recording_sources[row['id']] = row['source_id']
    for row in brain.get("assistant_threads", []):
        declare(row["id"], row.get("erp_project_id"))
    for name, column in (("source_artifacts", "content_json"), ("proposals", "locator"), ("provenance_links", "locator")):
        for row in brain.get(name, []):
            details = row.get(column) or {}
            if isinstance(details, dict) and row.get("source_id"):
                declare(row["source_id"], details.get("erp_project_id"))
    for row in brain.get("audit_logs", []):
        data = row.get("payload") or {}
        if isinstance(data, dict):
            declare(row["id"], data.get("erp_project_id"))
    for identifier, scope in owners.items():
        if len(scope) > 1 and (identifier not in audio_sources or scope != recorded.get(identifier)):
            raise HTTPException(409, reason)
    if not shared and all(scope == {project_id} for scope in owners.values()):
        return False

    # Keep provenance intact. A fact synthesized from multiple affairs cannot be
    # separated into a self-contained value by dropping just one of its links.
    for link in brain.get("provenance_links", []):
        inherit(link["knowledge_item_id"], scope_of(link["source_id"]))
    for fact in brain.get("knowledge_items", []):
        if fact.get("supersedes_id") and scope_of(fact["id"]) != scope_of(fact["supersedes_id"]):
            raise HTTPException(409, reason)
    # A frozen transcription follows the recording it belongs to, never the audio
    # source that several restored affairs may legitimately share.
    bound = set()
    for row in brain.get("source_artifacts", []):
        details = row.get("content_json") or {}
        recording_id = details.get("recording_id") if row.get('kind') == 'transcription' and isinstance(details, dict) else None
        if recording_id:
            if recording_sources.get(recording_id) != row['source_id']:
                raise HTTPException(409, reason)
            inherit(row["id"], joint_scope({'recording_id':recording_id,'source_id':row['source_id']}, ('recording_id','source_id')))
            bound.add(row["id"])
    for table, fields in (
        ("source_artifacts", ("source_id",)), ("provenance_links", ("source_id", "knowledge_item_id")),
        ("proposals", ("source_id",)), ("validation_decisions", ("proposal_id", "resulting_knowledge_id")),
        ("memory_projections", ("source_id", "knowledge_item_id")), ("mail_enrichment_jobs", ("source_id",)),
    ):
        for row in brain.get(table, []):
            if row.get("id") in bound:
                continue
            inherit(row["id"], joint_scope(row, fields))
    for row in brain.get("audit_logs", []):
        data = row.get("payload") or {}
        fields = ("recording_id", "knowledge_id", "knowledge_item_id", "proposal_id", "source_id")
        if isinstance(data, dict) and any(data.get(field) for field in fields):
            inherit(row["id"], joint_scope(data, fields))
    dropped = False
    for table, rows in brain.items():
        if table in {"projects", "memory_dataset_mappings"}:
            continue
        retained = [row for row in rows if project_id in scope_of(row.get("id"))]
        dropped |= len(retained) != len(rows)
        brain[table] = retained
    return dropped


def include_source_parents(session, metadata, brain):
    project = brain['projects'][0]['id']
    present = {row['id'] for row in brain.get('sources', [])}
    missing = referenced_sources(brain) - present
    table = metadata.tables['sources']
    rows = session.execute(select(table).where(table.c.id.in_(missing))).mappings().all()
    if {row['id'] for row in rows} != missing or any(row['project_id'] not in (None, project) for row in rows):
        raise HTTPException(409, 'Preuve liée à un autre projet ou absente : utiliser la sauvegarde globale')
    def serial(row):
        return {key: value.isoformat() if isinstance(value, datetime) else value for key, value in row.items()}
    brain['sources'].extend(serial(row) for row in rows)
    artifacts = metadata.tables['source_artifacts']
    brain['source_artifacts'] = [serial(row) for row in session.execute(select(artifacts).where(
        artifacts.c.source_id.in_({row['id'] for row in brain['sources']}))).mappings()]
    validate_detached_sources(brain)
    return brain
