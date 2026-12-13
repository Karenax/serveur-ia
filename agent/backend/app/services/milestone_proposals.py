"""Cited date proposals and explicit, revision-bound review.

Generating a proposal never writes a business date. ERP planning revision and
immutable proof identity are checked again for every human decision.
"""
from collections import defaultdict
from datetime import date
import hashlib
import json
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.dialects.sqlite import insert

from ..models import Milestone, MilestoneCandidate, MilestoneChange
from ..project_planning_models import MilestonePlan
from . import milestones
from .planning_revision import begin_change, record_change
from .project_operator import require_project_access

PROOF_KIND = "progress_primary_v1"
PENDING = "progress_pending"  # Hidden from old binaries that cannot revalidate it.
ACCEPTED_KIND = "progress_date_accepted_v1"
UNDO_KIND = "progress_date_undone_v1"
REVIEW_FORMAT = "kiara.progress-date/v1"
STORED_ACTIONS = {"accepted": "candidate_accepted", "rejected": "milestone_changed",
                  "undone": "milestone_changed"}
IDENTITY_FIELDS = ("erp_project_id", "brain_project_id", "source_id", "artifact_id",
                   "source_sha256", "artifact_sha256", "source_version", "scope_stamp")
PROOF_FIELDS = (*IDENTITY_FIELDS, "kind", "locator")
DISPLAY_FIELDS = (*PROOF_FIELDS, "root_id", "source_url", "label")
PROPOSAL_LIMIT = 100
QUOTED_PROOFS = 24
_SENTENCES = re.compile(r"[\r\n]+|(?<=[.!?])\s+(?=[A-ZÀ-Ü«])")
_UNCERTAIN = re.compile(
    r"\b(pas|non|jamais|si|sous reserve|a confirmer|hypothese|annul\w*|"
    r"exemple|pourrait|aurait|simul\w*|ficti\w*)\b")
_IRREAL = re.compile(r"\b(sera|seront|devra\w*|devrai\w*|pourra\w*)\b")


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _unique_date(target, project_targets, field, value, quote, document, today):
    if (not isinstance(field, str) or field not in milestones.DATE_FIELDS
            or not isinstance(value, str) or not isinstance(quote, str)
            or not 1 <= len(quote) <= 600 or not isinstance(document, str)):
        return False
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    if field == "actual_date" and value > today.isoformat():
        return False

    def qualifies(text):
        normalized = milestones.normalized(text)
        return bool(
            not _UNCERTAIN.search(normalized)
            and not (field == "actual_date" and _IRREAL.search(normalized))
            and milestones.dates_in(text) == {value}
            and milestones.title_in_quote(target.title, text)
            and not any(other.id != target.id and milestones.title_in_quote(other.title, text)
                        for other in project_targets)
            and [key for key in milestones.DATE_FIELDS if milestones.date_type_in(text, key)] == [field]
        )

    # A model cannot crop "pas" or another date/title out of the original
    # sentence. Ambiguous clauses may still be read manually in the source.
    if not qualifies(quote):
        return False
    clauses = [text for text in _SENTENCES.split(document) if quote in text]
    return bool(clauses and all(len(text) <= 2400 and qualifies(text) for text in clauses))


def _canonical(db, brain, scope, submitted):
    from .progress_evidence import load_proof
    return load_proof(db, brain, scope, submitted)


def _seal(proof):
    return {key: proof[key] for key in PROOF_FIELDS if key in proof}


def _quote_span(text, quote):
    start = text.index(quote)
    return [start, start + len(quote), hashlib.sha256(quote.encode("utf-8")).hexdigest()]


def _quote_text(text, span):
    if (not isinstance(text, str) or not isinstance(span, list) or len(span) != 3
            or type(span[0]) is not int or type(span[1]) is not int
            or not 0 <= span[0] < span[1] <= len(text) or span[1] - span[0] > 600):
        return None
    quote = text[span[0]:span[1]]
    return quote if hashlib.sha256(quote.encode("utf-8")).hexdigest() == span[2] else None


def _reference(proof, quote):
    # Only canonical metadata; never send raw model output or document bodies.
    return {"quote": quote,
            "evidence": {**{key: proof[key] for key in DISPLAY_FIELDS if key in proof},
                         "kind": PROOF_KIND, "primary_kind": proof.get("kind"),
                         "label": proof.get("label") or "Source du projet"}}


def is_progress_candidate(candidate):
    return (candidate.evidence or {}).get("kind") == PROOF_KIND


def _targets(db, project_id):
    return {row.id: row for row in db.query(Milestone).outerjoin(MilestonePlan, MilestonePlan.milestone_id == Milestone.id)
            .filter(Milestone.project_id == project_id,
                    or_(MilestonePlan.milestone_id.is_(None), MilestonePlan.active.is_(True)))}


def store_progress_date_candidates(db, brain, scope, proposals, *, today=None):
    """Persist only canonical, exact, fully typed proofs in the caller's transaction."""
    from .progress_evidence import project_scope
    current_scope = project_scope(db, scope.project_id, worker=scope.worker)
    if not scope.active or current_scope != scope:
        return 0
    scope = current_scope
    targets = _targets(db, scope.project_id)
    created = 0
    for proposal in proposals[:PROPOSAL_LIMIT]:
        if not isinstance(proposal, dict) or not isinstance(proposal.get("milestone_id"), str):
            continue
        target = targets.get(proposal["milestone_id"])
        if not target:
            continue
        field, value, quote = (proposal.get(key) for key in ("date_type", "date", "quote"))
        proof = _canonical(db, brain, scope, proposal.get("proof"))
        if not proof or not _unique_date(target, targets.values(), field, value, quote,
                                        proof.get("text"), today or date.today()):
            continue
        current = getattr(target, field) or ""
        if current == value:
            continue
        # The same bytes we already declined stay declined even when re-chunked,
        # rephrased or reimported in a duplicate attachment.
        fingerprint = _digest([PROOF_KIND, target.id, field, value,
                               proof["source_sha256"], proof["artifact_sha256"]])
        evidence = {"kind": PROOF_KIND, "milestone_id": target.id, "proof": _seal(proof),
                    "quote_span": _quote_span(proof["text"], quote)}
        result = db.execute(insert(MilestoneCandidate).values(
            project_id=scope.project_id, title=target.title, date_type=field, value=value,
            quote="", evidence=evidence, fingerprint=fingerprint,
            base_value=current, confidence=0.0, status=PENDING
        ).on_conflict_do_nothing(index_elements=["project_id", "fingerprint"]))
        created += result.rowcount
    return created


def _groups(db, brain, scope, *, target_id=None, date_type=None):
    if not scope.active:
        return {}, {}
    targets = _targets(db, scope.project_id)
    query = db.query(MilestoneCandidate).filter(
        MilestoneCandidate.project_id == scope.project_id, MilestoneCandidate.status == PENDING,
        MilestoneCandidate.evidence["kind"].as_string() == PROOF_KIND)
    if target_id is not None:
        query = query.filter(MilestoneCandidate.evidence["milestone_id"].as_string() == target_id,
                             MilestoneCandidate.date_type == date_type)
    groups = defaultdict(list)
    proofs = {}
    today = date.today()
    for candidate in query.order_by(MilestoneCandidate.created_at, MilestoneCandidate.id):
        data = candidate.evidence
        target = targets.get(data.get("milestone_id"))
        field = candidate.date_type
        if not target or field not in milestones.DATE_FIELDS or (getattr(target, field) or "") == candidate.value:
            continue
        seal = data.get("proof")
        key = _digest(seal)
        if key not in proofs:
            proofs[key] = _canonical(db, brain, scope, seal)
        proof = proofs[key]
        quote = _quote_text(proof.get("text"), data.get("quote_span")) if proof else None
        if quote and _unique_date(target, targets.values(), field, candidate.value, quote, proof["text"], today):
            groups[target.id, field].append((candidate, {**proof, "verified_quote": quote}))
    return targets, groups


def _group_revision(target, field, all_rows):
    return _digest([target.project_id, target.id, field, getattr(target, field) or "",
                    sorted((candidate.id, candidate.fingerprint) for candidate, _ in all_rows)])


def review_progress_candidates(db, brain, scope):
    targets, groups = _groups(db, brain, scope)
    result = []
    for (target_id, field), all_rows in groups.items():
        target = targets[target_id]
        current = getattr(target, field) or ""
        by_value = defaultdict(list)
        for candidate, proof in all_rows:
            by_value[candidate.value].append((candidate, proof))
        token = _group_revision(target, field, all_rows)
        for value, rows in by_value.items():
            first, primary = rows[0]
            alternatives = sorted(set(by_value) - {value})
            # These are pointers to admissible passages, not independent votes.
            links = [_reference(proof, proof["verified_quote"]) for _, proof in rows[:QUOTED_PROOFS]]
            result.append({"id": first.id, "title": target.title, "date_type": field, "date": value,
                           **_reference(primary, primary["verified_quote"]), "origin": "progress", "confidence": None,
                           "current_value": current, "conflict": bool(current or alternatives),
                           "milestone_id": target.id, "group_revision": token, "proof_count": len(rows),
                           "evidences": links, "competing_dates": alternatives})
    return result


def _record_review(db, actor, state, target, field, previous, decision, *,
                   candidate=None, proof_fingerprints=(), superseded_fingerprints=()):
    after = getattr(target, field) or ""
    audit = {"format": REVIEW_FORMAT, "decision": decision, "field": field,
             "proposal_date": candidate.value if candidate else None,
             "proof_fingerprints": list(proof_fingerprints),
             "superseded_fingerprints": list(superseded_fingerprints)}
    snapshot = {"id": target.id, "title": target.title}
    previous_value = {"milestone": {**snapshot, field: previous}}
    next_value = {"milestone": {**snapshot, field: after}, "progress_review": audit}
    if candidate:
        next_value["candidate_id"] = candidate.id
    # Keep the existing on-disk enum and typed milestone/candidate pointers.
    # Older importers already validate and remap these exact fields.
    record_change(db, actor, state, STORED_ACTIONS[decision], previous_value, next_value)


def planning_review_action(change):
    """Display the more precise operation without changing the portable action."""
    before, after = change.previous, change.value
    if not isinstance(before, dict) or not isinstance(after, dict):
        return change.action
    review = after.get("progress_review")
    if not isinstance(review, dict) or review.get("format") != REVIEW_FORMAT:
        return change.action
    decision, field = review.get("decision"), review.get("field")
    if (not isinstance(decision, str) or decision not in STORED_ACTIONS
            or change.action != STORED_ACTIONS[decision] or field not in milestones.DATE_FIELDS):
        return change.action
    first, last = before.get("milestone"), after.get("milestone")
    if (not isinstance(first, dict) or not isinstance(last, dict) or not first.get("id")
            or first.get("id") != last.get("id") or not isinstance(first.get(field), str)
            or not isinstance(last.get(field), str)):
        return change.action
    proposal = review.get("proposal_date")
    proofs, superseded = review.get("proof_fingerprints"), review.get("superseded_fingerprints")
    if not all(isinstance(group, list) and all(isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key)
               for key in group) for group in (proofs, superseded)):
        return change.action
    if decision == "undone":
        valid = (proposal is None and not after.get("candidate_id") and not proofs and not superseded
                 and first[field] != last[field])
    else:
        valid = (isinstance(after.get("candidate_id"), str) and bool(after["candidate_id"])
                 and bool(proofs) and isinstance(proposal, str)
                 and milestones.dates_in(proposal) == {proposal}
                 and (proposal == last[field] != first[field] if decision == "accepted"
                      else first[field] == last[field] != proposal and not superseded))
    return f"progress_date_{decision}" if valid else change.action


def decide_progress_candidate(db, brain, candidate, *, decision, expected_revision,
                              expected_group, expected_value, milestone_id=None):
    from .progress_evidence import project_scope
    if expected_revision is None or expected_group is None or expected_value is None:
        raise HTTPException(422, "La décision exige la révision, le dossier de preuves et la valeur affichée")
    if decision not in {"accept", "reject"} or not is_progress_candidate(candidate):
        raise HTTPException(422, "Décision de jalon invalide")
    actor, state = begin_change(db, candidate.project_id, expected_revision)
    # Pin a freshly read Brain snapshot through the route's ERP commit.
    # No cross-store writes are performed.
    brain.connection().exec_driver_sql("BEGIN")
    if candidate.status != PENDING:
        raise HTTPException(409, "Proposition déjà traitée")
    scope = project_scope(db, candidate.project_id)
    if not scope.active:
        raise HTTPException(409, "Projet archivé")
    target_id = candidate.evidence["milestone_id"]
    field = candidate.date_type
    if milestone_id is not None and milestone_id != target_id:
        raise HTTPException(409, "La preuve ne concerne pas ce jalon")
    targets, groups = _groups(db, brain, scope, target_id=target_id, date_type=field)
    target = targets.get(target_id)
    all_rows = groups.get((target_id, field), [])
    selected = [(row, proof) for row, proof in all_rows if row.value == candidate.value]
    if not target or not any(row.id == candidate.id for row, _ in selected):
        raise HTTPException(409, "Proposition périmée ou preuve non vérifiable ; actualisez la liste")
    current = getattr(target, field) or ""
    if expected_value != current or _group_revision(target, field, all_rows) != expected_group:
        raise HTTPException(409, "Le dossier de preuves ou la date a changé ; actualisez la liste")

    fingerprints = [row.fingerprint for row, _ in selected]
    for row, _ in selected:
        row.status = "accepted" if decision == "accept" else "rejected"
    if decision == "reject":
        _record_review(db, actor, state, target, field, current, "rejected",
                       candidate=candidate, proof_fingerprints=fingerprints)
        return {"status": "rejected", "revision": state.revision}

    # Accepting one value arbitrates the whole *reviewed* field dossier.
    # Preserve the alternatives as discarded history, not immediate new alerts.
    superseded = [row for row, _ in all_rows if row.value != candidate.value]
    for row in superseded:
        row.status = "superseded"
    change_id = str(uuid4())
    prior_source = (target.date_sources or {}).get(field)
    public = {"kind": ACCEPTED_KIND, "label": "Date validée dans le dossier de preuves",
              "change_id": change_id, "actor": actor.id, "candidate_id": candidate.id}
    [change] = milestones.apply_dates(db, target, {field: candidate.value}, public)
    change.id = change_id
    change.evidence = {**public, "prior_source": prior_source, "proof_fingerprints": fingerprints,
                       "proofs": [{**_seal(proof), "quote_span": row.evidence["quote_span"]} for row, proof in selected]}
    _record_review(db, actor, state, target, field, current, "accepted", candidate=candidate,
                   proof_fingerprints=fingerprints, superseded_fingerprints=[row.fingerprint for row in superseded])
    return {**milestones.describe(target), "revision": state.revision}


def _latest_field_change(db, milestone, field):
    return db.query(MilestoneChange).filter_by(project_id=milestone.project_id, milestone_id=milestone.id,
                                              field=field).order_by(MilestoneChange.created_at.desc(),
                                                                    MilestoneChange.id.desc()).first()


def can_undo_change(db, milestone, change):
    data = change.evidence or {}
    if change.field not in milestones.DATE_FIELDS or data.get("kind") != ACCEPTED_KIND or data.get("portable_history"):
        return False
    source = (milestone.date_sources or {}).get(change.field)
    if (not isinstance(source, dict) or source.get("change_id") != change.id
            or (getattr(milestone, change.field) or "") != change.value):
        return False
    latest = _latest_field_change(db, milestone, change.field)
    return bool(latest and latest.id == change.id)


def undo_progress_change(db, project_id, milestone_id, change_id, *, expected_revision):
    from .progress_evidence import project_scope
    require_project_access(project_id, write=True)
    if expected_revision is None:
        raise HTTPException(422, "Le retour exige la révision du planning affiché")
    actor, state = begin_change(db, project_id, expected_revision)
    if not project_scope(db, project_id).active:
        raise HTTPException(409, "Projet archivé")
    target = db.query(Milestone).filter_by(project_id=project_id, id=milestone_id).first()
    change = db.query(MilestoneChange).filter_by(project_id=project_id, milestone_id=milestone_id,
                                                id=change_id).first()
    if not target or not change:
        raise HTTPException(404, "Modification de jalon introuvable")
    if not can_undo_change(db, target, change):
        raise HTTPException(409, "La date ou sa source a changé depuis cette décision ; aucun retour appliqué")
    field = change.field
    public = {"kind": UNDO_KIND, "label": "Date restaurée depuis l’historique",
              "restored_from": change_id, "actor": actor.id}
    [restored] = milestones.apply_dates(db, target, {field: change.previous}, public)
    restored.evidence = {**public, "prior_source": change.evidence.get("prior_source")}
    _record_review(db, actor, state, target, field, change.value, "undone")
    return {**milestones.describe(target), "revision": state.revision}


def progress_history_evidence(db, brain, scope, change):
    data = change.evidence or {}
    if data.get("kind") in {ACCEPTED_KIND, UNDO_KIND}:
        public = {key: data[key] for key in ("kind", "label", "actor", "change_id", "restored_from", "candidate_id")
                  if key in data}
        proofs = []
        for saved in data.get("proofs", []):
            proof = _canonical(db, brain, scope, saved)
            quote = _quote_text(proof.get("text"), saved.get("quote_span")) if proof else None
            if quote:
                proofs.append(_reference(proof, quote))
        if proofs:
            public.update(proofs=proofs[:QUOTED_PROOFS], proof_count=len(proofs))
        if change.evidence.get("proofs") and not proofs:
            public["label"] = "Source remplacée ou indisponible"
        return public
    return None

