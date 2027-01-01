"""Durable follow-up for project questions, without writes to business records."""
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select

from app import db as brain_db
from ..models import Meeting
from ..project_autonomy_models import (
    ProjectAutonomyPreferences as Preferences,
    ProjectAutonomyQuestion as Question,
    ProjectAutonomyQuestionEvent as Event,
)
from . import progress_evidence as evidence
from . import project_autonomy_findings as kinds
from .project_autonomy_inputs import digest

Level = Literal["silent", "discreet", "balanced", "sustained"]
Detail = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
ArtifactId = Annotated[str, StringConstraints(min_length=1, max_length=128)]
REVISION = Annotated[int, Field(strict=True, ge=0)]
ACTIVE = {"open", "unconfirmed", "deferred", "waiting"}


class LevelChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: REVISION
    level: Level


class QuestionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: REVISION
    status: Literal["open", "waiting", "deferred", "unconfirmed", "pending_validation", "resolved", "dismissed"]
    answer: Detail | None = None
    clear_answer: bool = False
    kind: Literal["declaration", "fact", "hypothesis", "decision"] | None = None
    reason: Detail | None = None
    remind_at: AwareDatetime | None = None
    condition: Detail | None = None
    meeting_id: ArtifactId | None = None
    artifacts: list[ArtifactId] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def check_details(self):
        if bool(self.answer) != bool(self.kind):
            raise ValueError("Précisez la nature et le texte de la réponse.")
        if self.clear_answer and self.answer:
            raise ValueError("Choisissez entre remplacer la réponse et la retirer.")
        if self.status == "deferred" and self.remind_at is None:
            raise ValueError("Précisez la date de relance.")
        if self.status == "waiting" and not (self.condition or self.remind_at or self.meeting_id):
            raise ValueError("Précisez la condition ou la date de reprise.")
        if self.status not in {"waiting", "deferred"} and (self.remind_at or self.condition):
            raise ValueError("Une relance exige un report ou une mise en attente.")
        if self.meeting_id and self.status != "waiting":
            raise ValueError("Un rappel lié à une réunion exige une mise en attente.")
        if self.status == "dismissed" and not self.reason:
            raise ValueError("Précisez le motif du classement.")
        if (self.kind == "fact" and not self.artifacts) or (self.artifacts and not self.answer):
            raise ValueError("Associez un justificatif à la réponse documentée.")
        if self.kind == "hypothesis" and self.status == "resolved":
            raise ValueError("Une hypothèse doit rester à confirmer.")
        return self


def settings(db, project_id, mode):
    row = db.get(Preferences, project_id)
    if row:
        return row.history[-1]
    return {"revision": 0, "level": "balanced" if mode == "off" else "silent"}


def set_level(db, project_id, mode, change, actor, now):
    current = settings(db, project_id, mode)
    if current["revision"] != change.revision:
        raise HTTPException(409, "Le niveau a changé. Actualisez le projet.")
    if current["level"] == change.level:
        return current
    value = {"revision": change.revision + 1, "level": change.level, "actor": actor, "at": now}
    row = db.get(Preferences, project_id)
    if row is None:
        db.add(Preferences(project_id=project_id, history=[value]))
    else:
        row.history = [*row.history, value]
    return value


def keep_initial_level(db, project_id, mode, actor, now):
    if db.get(Preferences, project_id) is None:
        value = {**settings(db, project_id, mode), "revision": 1, "actor": actor, "at": now}
        db.add(Preferences(project_id=project_id, history=[value]))


def _all_rows(db, project_id):
    return select(Question).where(Question.project_id == project_id)


def rows(db, project_id):
    """Only concrete questions and manual entries are listed, asked or reminded."""
    identifier = func.coalesce(Question.data["id"].as_string(), "")
    return _all_rows(db, project_id).where(
        identifier.notin_(tuple(sorted(kinds.OBSOLETE_IDS))),
        *[identifier.not_like(prefix + "%") for prefix in kinds.CONSTAT_PREFIXES])


def _manual_trace(data):
    return any(data.get(field) for field in ("answer", "changed_at", "reason",
                                             "condition", "remind_at", "meeting_id"))


def neutralize(db, project_id, now):
    """Archive the automatic questions that became informative constats.

    Answers, decisions and the event history are preserved; only the automatic
    reminder disappears. The operation is idempotent.
    """
    changed = 0
    for row in db.scalars(_all_rows(db, project_id)):
        data = row.data
        if not kinds.is_obsolete(data.get("id")) or data.get("status") not in ACTIVE:
            continue
        data = {**data, "status": "archived", "resolution": "constat",
                "remind_at": None, "condition": None, "meeting_id": None}
        if not _manual_trace(data):
            data["reason"] = "Constat informatif : aucune question automatique."
        _record(db, row, data, "kiara", now, "neutralized")
        changed += 1
    return changed



def _record(db, row, data, actor, now, action):
    row.revision += 1
    row.data = data
    db.add(Event(project_id=row.project_id, key=row.key, revision=row.revision,
                 data={"actor": actor, "at": now, "action": action, "value": data}))


def _has_current_proofs(db, brain, scope, data):
    if data.get("selected_version"):
        from .project_audit_checks import _documents

        current = next((item for item in _documents(db, scope.project_id)
                        if item["object_id"] == data.get("object_id")), None)
        if not current or current["versions"] != data.get("versions"):
            return False
    return all(evidence.proof_is_current(db, brain, scope, proof) for proof in data.get("proofs", []))


def visible(db, brain, scope, data, *, withdrawn=False):
    if not withdrawn and _has_current_proofs(db, brain, scope, data):
        return data
    scheduled = data["status"] in {"deferred", "waiting"} and (data.get("remind_at") or data.get("meeting_id"))
    return {**data, "answer": None, "kind": None, "proofs": [], "selected_version": None,
            "reason": None, "condition": None,
            "status": data["status"] if scheduled else "unconfirmed", "proofs_withdrawn": True}


def reconcile(db, project_id, findings, now, *, business=None):
    from .project_audit_checks import rechecked

    neutralize(db, project_id, now)
    seen = {digest([item["id"], item.get("object_id")]): item for item in findings
            if kinds.is_question(item.get("id"))}
    current = {row.key: row for row in db.scalars(_all_rows(db, project_id))}
    for key, finding in seen.items():
        if key not in current:
            row = Question(project_id=project_id, key=key, revision=0, detected=True, data={})
            db.add(row)
            _record(db, row, {**finding, "status": "open", "occurrence": uuid4().hex,
                              "first_seen_at": now}, "kiara", now, "detected")
    if not current:
        return
    scope = evidence.project_scope(db, project_id, worker=True)
    with brain_db.SessionLocal() as brain:
        for key, row in current.items():
            if not kinds.is_question(row.data.get("id")):
                continue
            detected = key in seen
            data = row.data
            if not _has_current_proofs(db, brain, scope, data):
                data = visible(db, brain, scope, data, withdrawn=True)
            if detected:
                if data.get("id") == "audit-document-conflict" and data.get("versions") != seen[key].get("versions"):
                    data = {**seen[key], "status": "open", "occurrence": uuid4().hex, "first_seen_at": now}
                data = {**data, **seen[key]}
                if not row.detected:
                    data = {**data, "occurrence": uuid4().hex}
                if not row.detected and data.get("resolution") == "observation":
                    data = {**data, "status": "open", "resolution": None}
            elif (data["status"] in {"open", "waiting", "deferred"}
                  and (not data.get("phase") or rechecked(business, data))):
                data = {**data, "status": "resolved", "resolution": "observation",
                        "remind_at": None, "condition": None, "meeting_id": None}
            if row.detected != detected or row.data != data:
                row.detected = detected
                _record(db, row, data, "kiara", now, "reconciled")



def apply_change(db, brain, scope, row, change, now, *, actor=None):
    actor = actor or scope.operator.id
    if row.revision != change.revision:
        raise HTTPException(409, "La question a changé. Actualisez le projet.")
    if change.remind_at and change.remind_at.timestamp() <= now:
        raise HTTPException(422, "Choisissez une date de relance future.")
    if change.meeting_id and not db.scalar(select(Meeting.id).where(
        Meeting.id == change.meeting_id, Meeting.project_id == scope.project_id
    )):
        raise HTTPException(404, "Réunion introuvable dans ce projet.")
    proofs = []
    for artifact in dict.fromkeys(change.artifacts):
        proof = evidence.get_primary_proof(brain, scope, artifact, erp_db=db)
        if proof is None:
            raise HTTPException(404, "Justificatif introuvable dans ce projet.")
        proofs.append(evidence.proof_reference(proof))
    data = dict(visible(db, brain, scope, row.data))
    if change.clear_answer:
        data.update(answer=None, kind=None, proofs=[], proofs_withdrawn=False, answered_at=None, answered_by=None)
    if change.answer is not None:
        data.update(answer=change.answer, kind=change.kind, proofs=proofs, proofs_withdrawn=False,
                    answered_at=now, answered_by=actor)
    if data.get("id") == "audit-document-conflict":
        data.pop("selected_version", None)
        if change.status == "resolved":
            versions = data.get("versions", [])
            answer = data.get("answer") or ""
            if not answer.isascii() or not answer.isdigit() or len(answer) > 4 or not 1 <= int(answer) <= len(versions):
                raise HTTPException(422, "Choisissez le numéro de la pièce à retenir.")
            data["selected_version"] = versions[int(answer) - 1]
    data.update(status=change.status, reason=change.reason, condition=change.condition,
                meeting_id=change.meeting_id, remind_at=change.remind_at.isoformat() if change.remind_at else None,
                resolution=None)
    if data.get("kind") == "hypothesis" and data["status"] == "resolved":
        raise HTTPException(422, "Une hypothèse doit rester à confirmer.")
    if data != row.data:
        data["changed_at"] = now
        _record(db, row, data, actor, now, "updated")
    return data
