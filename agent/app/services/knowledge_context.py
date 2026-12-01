"""Read-only qualification of retained facts; never rewrite human decisions."""
from collections import defaultdict
import unicodedata

from sqlalchemy import func

from ..models import KnowledgeItem, MeetingRecording, ProvenanceLink, Source, SourceArtifact
from .current_evidence import is_current_evidence

REVIEW_LABELS = {
    'historical_source': 'La source a été remplacée : vérifier la version applicable.',
    'unavailable_source': 'La preuve actuelle est indisponible : vérifier la source.',
    'conflicting_values': 'Plusieurs valeurs sont retenues pour ce sujet : choisir la valeur applicable.',
    'critical_default': 'Information engageante retenue par défaut : confirmer avant engagement.',
}


def critical_information(kind, subject):
    text = unicodedata.normalize('NFKD', f'{kind} {subject}'.casefold())
    text = ''.join(char for char in text if not unicodedata.combining(char))
    return kind in {'requirement', 'constraint', 'risk', 'milestone'} or any(
        word in text for word in ('contract', 'securite', 'pression', 'tension', 'responsabilite', 'echeance'))


def contexts(db, items):
    """Batch provenance and competing values, scoped to the supplied projects."""
    if not items:
        return {}
    from backend.app.services.project_operator import current_operator
    writable = current_operator().role != 'reader'
    ids = [item.id for item in items]
    projects = {item.project_id for item in items}
    links = defaultdict(list)
    # Stay below SQLite's parameter budget for a full review list.
    for start in range(0, len(ids), 400):
        for link, source in db.query(ProvenanceLink, Source).outerjoin(
                Source, Source.id == ProvenanceLink.source_id).filter(
                ProvenanceLink.knowledge_item_id.in_(ids[start:start + 400])):
            links[link.knowledge_item_id].append(source)
    conflicts = set(db.query(KnowledgeItem.project_id, KnowledgeItem.kind, KnowledgeItem.subject).filter(
        KnowledgeItem.project_id.in_(projects), KnowledgeItem.status == 'validated').group_by(
        KnowledgeItem.project_id, KnowledgeItem.kind, KnowledgeItem.subject).having(
        func.count(func.distinct(KnowledgeItem.value)) > 1).all())
    current_cache = {}
    result = {}
    for item in items:
        bound = links[item.id]
        visible = [source for source in bound if source and source.project_id == item.project_id]
        active = []
        for source in visible:
            if source.id not in current_cache:
                current_cache[source.id] = is_current_evidence(source)
            if current_cache[source.id]:
                active.append(source)
        source_state = ('current' if active else 'historical' if visible and all(
            (source.source_metadata or {}).get('superseded') for source in visible)
            else 'unavailable' if bound else 'unproven')
        reasons = []
        if source_state == 'historical':
            reasons.append('historical_source')
        elif source_state == 'unavailable':
            reasons.append('unavailable_source')
        if (item.project_id, item.kind, item.subject) in conflicts:
            reasons.append('conflicting_values')
        if item.validated_by == 'auto-default' and critical_information(item.kind, item.subject):
            reasons.append('critical_default')
        result[item.id] = {'source_state': source_state, 'needs_review': bool(reasons),
            'review_reasons': reasons, 'review_messages': [REVIEW_LABELS[reason] for reason in reasons],
            'source_id': (active or visible)[0].id if active or visible else None,
            'can_confirm': writable and item.status == 'validated' and item.validated_by == 'auto-default'
                and source_state == 'current' and 'conflicting_values' not in reasons}
    return result


def usable_as_current(item, context):
    # A historical human decision remains available with an explicit reserve.
    # An auto-retained fact must not silently claim an obsolete source is current.
    return item.validated_by != 'auto-default' or context['source_state'] not in {'historical', 'unavailable'}


def source_citation(db, source_id, project_id, locator=None, excerpt=None):
    source = db.get(Source, source_id) if source_id else None
    # A mismatched provenance remains in the canonical history, but must never
    # appear as supporting evidence in a different project's workspace.
    if not source or source.status == "discarded" or source.project_id != project_id:
        return None
    locator = locator or {}
    artifact = db.get(SourceArtifact, locator.get("artifact_id")) if locator.get("artifact_id") else None
    if artifact and (artifact.source_id != source.id or (artifact.content_json or {}).get("superseded")):
        artifact = None
    if not artifact:
        artifact = next((row for row in db.query(SourceArtifact).filter_by(source_id=source.id)
                         .order_by(SourceArtifact.created_at.desc()).all()
                         if row.content_text and row.kind != "audio_pending" and
                         not (row.content_json or {}).get("superseded")), None)
    text = artifact.content_text or "" if artifact else ""
    if excerpt is None:
        excerpt = str(locator.get("quote") or "")
        if not excerpt and locator.get("mode") == "exact":
            start, end = locator.get("start"), locator.get("end")
            if isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= len(text):
                excerpt = text[start:end]
        excerpt = excerpt or text[:1800]
    meta = source.source_metadata or {}
    recording = None
    if locator.get("recording_id"):
        candidate = db.get(MeetingRecording, str(locator["recording_id"]))
        if candidate and candidate.project_id == project_id and candidate.source_id == source.id:
            recording = candidate
    return {"source_id": source.id, "source_type": source.source_type,
            "title": str(meta.get("subject") or meta.get("filename") or "Source")[:512],
            "author": source.author or "", "excerpt": str(excerpt)[:1800], "locator": locator,
            "source_url": f"/v1/sources/{source.id}",
            "recording_id": recording.id if recording else None,
            "erp_project_id": recording.erp_project_id if recording else None,
            "audio_url": f"/api/v1/projects/{recording.erp_project_id}/recordings/{recording.id}/audio" if recording else None}
