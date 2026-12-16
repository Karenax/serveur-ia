"""Prepare and review project changes under the ERP transaction owned by the caller."""
from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, inspect, select

from ..models import Milestone, MilestoneCandidate, Project, Task
from ..project_autonomy_models import (
    ProjectAutonomyProposal as Proposal, ProjectAutonomyProposalEvent as Event,
    ProjectAutonomyQuestion as Question,
)
from ..project_planning_models import MilestonePlan, TaskPlan
from . import milestone_proposals, milestones, planning_revision, progress_evidence as evidence
from . import project_autonomy_gantt_impact as gantt_impact
from . import project_autonomy_memory as memory
from . import project_autonomy_question_sources as source_questions
from .gantt import access, apply as gantt_apply
from .gantt.domain import ContratInvalide
from .project_autonomy_inputs import digest
from .project_dashboard import read_dashboard
from .project_operator import require_project_access
from .xproji import ProjectForecast

DATE_KIND = Literal["contractual_date", "forecast_date", "actual_date"]
ALLOWED_GANTT = {"tache_creer", "tache_modifier", "tache_deplacer", "lien", "lien_supprimer",
                 "affectation", "affectation_supprimer"}


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RemainingHours(Command):
    kind: Literal["remaining_hours"]
    hours: Annotated[float, Field(strict=True, ge=0, le=1e12, allow_inf_nan=False)] | None


class MilestoneDate(Command):
    kind: Literal["milestone_date"]
    milestone_id: memory.ArtifactId
    field: DATE_KIND
    date: date | None


class EvidenceDate(Command):
    kind: Literal["evidence_date"]
    candidate_id: memory.ArtifactId


class Planning(Command):
    kind: Literal["gantt"]
    operations: list[dict] = Field(min_length=1, max_length=20)


Change = Annotated[RemainingHours | MilestoneDate | EvidenceDate | Planning, Field(discriminator="kind")]
SHA256 = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Prepare(Command):
    change: Change
    reason: memory.Detail
    artifacts: list[memory.ArtifactId] = Field(default_factory=list, max_length=8)


class Decision(Command):
    revision: memory.REVISION
    preview_sha256: SHA256
    action: Literal["accept", "reject", "defer"]
    reason: memory.Detail | None = None
    until: AwareDatetime | None = None


class Correct(Prepare):
    revision: memory.REVISION
    preview_sha256: SHA256


def _milestone(db, pid, target):
    row = db.get(Milestone, target)
    plan = db.get(MilestonePlan, target)
    if row is None or row.project_id != pid or plan is not None and (plan.project_id != pid or not plan.active):
        raise HTTPException(404, "Jalon actif introuvable dans ce projet.")
    return row


def _date_impact(db, milestone, field, proposed):
    before = {name: getattr(milestone, name) or None for name in milestones.DATE_FIELDS}
    after = {**before, field: proposed}
    def effective(values):
        return values["forecast_date"] or values["contractual_date"]

    return {"target": milestone.id, "title": milestone.title, "field": field, "before": before[field],
            "after": proposed, "unit": "date", "dates_before": before, "dates_after": after,
            "deadline_before": effective(before), "deadline_after": effective(after),
            "linked_tasks": db.scalar(select(func.count(TaskPlan.task_id)).where(
                TaskPlan.project_id == milestone.project_id, TaskPlan.milestone_id == milestone.id,
                TaskPlan.active.is_(True))),
            "reschedules_tasks": False}


def _hours_impact(db, pid, hours):
    forecast = db.get(ProjectForecast, pid) if inspect(db.connection()).has_table(ProjectForecast.__tablename__) else None
    if forecast and (forecast.time_remaining_known or forecast.time_remaining):
        raise HTTPException(409, "Un reste à faire par lot existe. Utilisez la prévision détaillée de l’affaire.")
    project = db.get(Project, pid)
    dashboard = read_dashboard(db, pid)["hours"]
    consumed, budget = dashboard["consumed"], dashboard["budget"]
    before = dashboard["remaining"]
    after = hours if hours is not None else (max(budget - consumed, 0)
        if budget is not None and consumed is not None else None)

    def at_completion(remaining):
        return round(consumed + remaining, 2) if consumed is not None and remaining is not None else None

    before_total, after_total = at_completion(before), at_completion(after)
    return {"target": pid, "field": "remaining_hours", "before": project.remaining_hours, "after": hours,
            "unit": "hours", "effective_before": before, "effective_after": after,
            "consumed": consumed, "budget": budget, "at_completion_before": before_total,
            "at_completion_after": after_total,
            "over_budget_after": round(max(0, after_total - budget), 2)
            if after_total is not None and budget is not None else None,
            "source_health": (dashboard.get("source_health") or {}).get("status")}


def _planning_operations(operations):
    for operation in operations:
        if set(operation) != {"type", "valeurs"} or not isinstance(operation["type"], str):
            raise HTTPException(422, "Opération de planning invalide.")
        values = operation["valeurs"]
        if operation["type"] not in ALLOWED_GANTT or not isinstance(values, dict):
            raise HTTPException(422, "Cette opération n’est pas disponible dans les propositions Kiara.")
        if {"cout_manuel", "taux", "cout", "devise"} & values.keys():
            raise HTTPException(422, "Les opérations de chiffrage utilisent leur circuit dédié.")
        if values.get("type") == "jalon":
            raise HTTPException(422, "Utilisez le circuit des jalons pour créer ou convertir un jalon.")
        references = values.keys() & {"cle", "tache", "ressource", "predecesseur", "successeur", "parent"}
        if any(values[key] is not None and not isinstance(values[key], str) for key in references):
            raise HTTPException(422, "Référence de planning invalide.")


def _candidate(db, brain, scope, candidate_id):
    rows = milestone_proposals.review_progress_candidates(db, brain, scope)
    item = next((row for row in rows if row["id"] == candidate_id), None)
    if item is None:
        raise HTTPException(409, "Le dossier de preuves du jalon a changé.")
    return item


def calculate(db, brain, scope, change):
    pid = scope.project_id
    kind = change["kind"]
    if kind == "gantt":
        access.require_simulation(pid)
        _planning_operations(change["operations"])
        try:
            snapshot, simulation, impact = gantt_impact.preview(db, pid, change["operations"])
        except ContratInvalide as exc:
            raise HTTPException(422, str(exc)) from None
        jalons = {task.cle for task in snapshot.taches if task.type == "jalon"}
        for operation in change["operations"]:
            values = operation["valeurs"]
            if values.get("cle") in jalons and (
                operation["type"] != "tache_modifier" or values.keys() - {"cle", "nom", "debut"}
            ):
                raise HTTPException(422, "Seuls le titre et la date prévisionnelle du jalon sont modifiables ici.")
        if impact["tronque"]:
            raise HTTPException(422, "Le lot dépasse la capacité de l’aperçu. Divisez les opérations.")
        if not (impact["structure"]["total"] or impact["taches"]["total"] or impact["jalons"]["total"]
                or impact["liens"]["total_ajoutees"] or impact["liens"]["total_retires"]
                or any(impact["affectations"][key] for key in (
                    "total_ajoutees", "total_retires", "total_modifiees"))):
            raise HTTPException(422, "Ce lot ne change pas le planning.")
        stamp = digest(snapshot.vers_dict())
        return {**impact, "planning_revision": snapshot.revision, "base_sha256": stamp,
                "simulation_sha256": simulation.condensat}, (snapshot, simulation)
    if kind == "remaining_hours":
        return _hours_impact(db, pid, change["hours"]), None
    if kind == "evidence_date":
        item = _candidate(db, brain, scope, change["candidate_id"])
        target = _milestone(db, pid, item["milestone_id"])
        return {**_date_impact(db, target, item["date_type"], item["date"]),
                "planning_revision": planning_revision.revision(db, pid), "group": item["group_revision"],
                "competing_dates": item["competing_dates"]}, item
    target = _milestone(db, pid, change["milestone_id"])
    if change["field"] == "actual_date" and change["date"] and change["date"] > date.today().isoformat():
        raise HTTPException(422, "Une réalisation ne peut pas être datée dans le futur.")
    return {**_date_impact(db, target, change["field"], change["date"]),
            "planning_revision": planning_revision.revision(db, pid)}, None


def _record(db, row, action, actor, now, details=None):
    row.revision += 1
    db.add(Event(project_id=row.project_id, proposal_id=row.id, revision=row.revision,
                 data={"action": action, "actor": actor, "at": now, **(details or {})}))


def _references(db, brain, scope, artifact_ids):
    refs = []
    for identity in sorted(set(artifact_ids)):
        proof = evidence.get_primary_proof(brain, scope, identity, erp_db=db)
        if proof is None:
            raise HTTPException(404, "Justificatif introuvable dans ce projet.")
        refs.append(evidence.proof_reference(proof))
    return refs


def prepare(db, brain, scope, command, now, *, question=None, parent=None, actor=None, scenario=None):
    if not scope.active:
        raise HTTPException(409, "Le projet n’est pas actif.")
    change = command.change.model_dump(mode="json")
    impact, _ = calculate(db, brain, scope, change)
    if change["kind"] != "gantt" and impact["before"] == impact["after"]:
        raise HTTPException(422, "La valeur proposée est déjà en vigueur.")
    refs = _references(db, brain, scope, command.artifacts)
    binding = {"key": question.key, "revision": question.revision} if question else None
    fingerprint = digest([scope.project_id, change, impact, refs])
    if scenario:
        fingerprint = digest([fingerprint, scenario])
    existing = db.scalar(select(Proposal).where(Proposal.project_id == scope.project_id,
                                                Proposal.fingerprint == fingerprint))
    if existing is not None:
        if binding and existing.status in {"pending", "deferred"} and existing.data["question"] != binding:
            existing.data = {**existing.data, "question": binding,
                             "preview_sha256": digest([change, impact, refs, binding])}
            _record(db, existing, "refreshed", actor or scope.operator.id, now)
        return existing
    data = {"change": change, "impact": impact, "preview_sha256": digest([change, impact, refs, binding]),
            "reason": command.reason, "proofs": refs, "question": binding, "parent": parent,
            "origin": "kiara" if actor == "kiara" else "request"}
    if scenario:
        data["scenario"] = scenario
    row = Proposal(project_id=scope.project_id, id=uuid4().hex, revision=0, status="pending",
                   created_at=now, fingerprint=fingerprint, data=data)
    db.add(row)
    _record(db, row, "prepared", actor or scope.operator.id, now)
    db.flush()
    return row


def _question(db, scope, data):
    binding = data.get("question")
    if binding is None:
        return None
    row = db.get(Question, (scope.project_id, binding["key"]))
    if row is None or row.revision != binding["revision"]:
        raise HTTPException(409, "La réponse a changé. Préparez un nouvel aperçu.")
    return row


def _current_proofs(db, brain, scope, data):
    return all(evidence.proof_is_current(db, brain, scope, ref) for ref in data["proofs"])


def _display_gantt_impact(db, project_id, impact):
    liens, affectations = impact["liens"], impact["affectations"]
    keys = {link[field] for part in ("ajoutees", "retirees")
            for link in liens[part] for field in ("predecesseur", "successeur")}
    keys.update(item["tache"] for part in ("ajoutees", "retirees", "modifiees") for item in affectations[part])
    names = {row["cle"]: (row["apres"] or row["avant"] or {}).get("nom")
             for row in impact["structure"]["lignes"] if row["cle"] in keys}
    for model in (Task, Milestone):
        names.update(dict(db.execute(select(model.id, model.title).where(
            model.project_id == project_id, model.id.in_(keys - names.keys()))).all()))
    return {**impact, "noms_taches": names}


def _validate_request(row, revision, preview):
    if row.revision != revision or row.data["preview_sha256"] != preview:
        raise HTTPException(409, "La proposition a changé. Relisez son aperçu.")
    if row.status not in {"pending", "deferred"}:
        raise HTTPException(409, "Proposition déjà traitée.")


def view(db, brain, scope, row, *, check_impact=True):
    data = row.data
    refs = []
    for ref in data["proofs"]:
        proof = evidence.load_proof(db, brain, scope, ref)
        if proof:
            refs.append({"source_id": proof["source_id"], "artifact_id": proof["artifact_id"],
                         "label": proof.get("label"), "locator": proof["locator"]})
    visible = len(refs) == len(data["proofs"])
    current = visible and scope.active
    if current and data.get("scenario"):
        from .project_autonomy_anticipation import allowed

        current = allowed(db, scope.project_id, data["scenario"])
    change = data["change"]
    if change["kind"] == "evidence_date":
        if row.status in {"pending", "deferred"}:
            try:
                dossier = _candidate(db, brain, scope, change["candidate_id"])
                refs = dossier["evidences"]
            except HTTPException:
                visible = current = False
        elif row.status == "accepted":
            # The native history resolves accepted evidence under current scope.
            refs = []
    if current and row.status in {"pending", "deferred"}:
        try:
            _question(db, scope, data)
            if check_impact:
                fresh, _ = calculate(db, brain, scope, change)
                current = fresh == data["impact"]
        except HTTPException:
            current = False
    result = data.get("result") if visible else None
    undo = None
    if row.status == "accepted" and change["kind"] == "gantt" and result:
        current_revision = planning_revision.revision(db, row.project_id)
        if current_revision == result["revision"] and gantt_apply.annulation_disponible(
            db, row.project_id, current_revision
        ):
            undo = {"planning_revision": current_revision, "service": "gantt"}
    pending = current and row.status in {"pending", "deferred"}
    impact = data["impact"] if visible else None
    if impact and change["kind"] == "gantt" and check_impact:
        impact = _display_gantt_impact(db, row.project_id, impact)
    return {"id": row.id, "project_id": row.project_id, "revision": row.revision,
            "status": row.status if current or row.status not in {"pending", "deferred"} else "stale",
            "created_at": row.created_at, "reason": data["reason"] if visible else None, "sources": refs,
            "change": change if visible else {"kind": change["kind"]},
            "impact": impact, "preview_sha256": data["preview_sha256"],
            "question": data["question"], "parent": data.get("parent"), "until": data.get("until"),
            "result": result, "undo": undo, "from_scenario": bool(data.get("scenario")),
            "requires_validation": pending,
            "validation_message": "Examine l’aperçu et valide la proposition pour appliquer le changement."
            if pending else None,
            "can_validate": pending and scope.operator.role != "reader"
            and (change["kind"] != "gantt" or access.peut("ecriture", project_id=row.project_id))}


def _apply(db, brain, scope, row, impact, details):
    change = row.data["change"]
    pid, kind = scope.project_id, change["kind"]
    if kind == "remaining_hours":
        db.get(Project, pid).remaining_hours = change["hours"]
        return {"field": "remaining_hours", "value": change["hours"]}
    if kind == "gantt":
        snapshot, result = details
        request = gantt_apply.Demande(row.id, snapshot.revision, result.condensat, result.version_moteur,
                                      snapshot, tuple(change["operations"]))
        return gantt_apply.appliquer(db, pid, request)
    if kind == "evidence_date":
        candidate = db.get(MilestoneCandidate, change["candidate_id"])
        result = milestone_proposals.decide_progress_candidate(db, brain, candidate, decision="accept",
            expected_revision=impact["planning_revision"], expected_group=impact["group"],
            expected_value=impact["before"] or "", milestone_id=impact["target"])
        return {"revision": result["revision"], "field": impact["field"], "value": impact["after"]}
    actor, state = planning_revision.begin_change(db, pid, impact["planning_revision"])
    target = _milestone(db, pid, change["milestone_id"])
    field = change["field"]
    milestones.apply_dates(db, target, {field: change["date"] or ""},
                           {"kind": "manual", "label": "Proposition Kiara validée", "actor": actor.id})
    planning_revision.record_change(db, actor, state, "milestone_changed",
        {"milestone": {"id": target.id, "title": target.title, field: impact["before"] or ""}},
        {"milestone": {"id": target.id, "title": target.title, field: change["date"] or ""}})
    return {"revision": state.revision, "field": field, "value": change["date"]}


def decide(db, brain, scope, row, command, now):
    require_project_access(scope.project_id, write=True)
    data = row.data
    if row.status == "accepted" and command.action == "accept" and (
        command.revision == row.revision - 1 and command.preview_sha256 == data["preview_sha256"]
    ):
        return
    _validate_request(row, command.revision, command.preview_sha256)
    if command.action == "reject" and not command.reason:
        raise HTTPException(422, "Indiquez le motif du refus.")
    if command.action == "defer":
        if not command.until or command.until.timestamp() <= now:
            raise HTTPException(422, "Choisissez une date de reprise future.")
    elif command.until:
        raise HTTPException(422, "La date de reprise est réservée au report.")
    question = None
    if command.action == "accept":
        if data.get("scenario"):
            from .project_autonomy_anticipation import allowed

            if not allowed(db, scope.project_id, data["scenario"]):
                raise HTTPException(409, "L’autorisation des scénarios automatiques a été retirée. Relance la comparaison.")
        if not scope.active:
            raise HTTPException(409, "Le projet n’est pas actif.")
        if data["change"]["kind"] != "evidence_date":
            brain.connection().exec_driver_sql("BEGIN")
        if not _current_proofs(db, brain, scope, data):
            raise HTTPException(409, "Un justificatif a changé. Préparez un nouvel aperçu.")
        question = _question(db, scope, data)
        impact, details = calculate(db, brain, scope, data["change"])
        if impact != data["impact"]:
            raise HTTPException(409, "Les données ont changé. Préparez un nouvel aperçu.")
        result = _apply(db, brain, scope, row, impact, details)
        row.data = {**data, "result": result, "until": None}
        row.status = "accepted"
    elif command.action == "reject":
        if data["change"]["kind"] == "evidence_date":
            change = data["change"]
            impact, _ = calculate(db, brain, scope, change)
            if impact != data["impact"]:
                raise HTTPException(409, "Le dossier a changé. Actualisez la proposition.")
            milestone_proposals.decide_progress_candidate(db, brain,
                db.get(MilestoneCandidate, change["candidate_id"]), decision="reject",
                expected_revision=impact["planning_revision"], expected_group=impact["group"],
                expected_value=impact["before"] or "", milestone_id=impact["target"])
        row.status = "rejected"
        row.data = {**data, "until": None}
    else:
        row.status = "deferred"
        row.data = {**data, "until": command.until.isoformat()}
    _record(db, row, row.status, scope.operator.id, now, {"reason": command.reason})
    if question is not None:
        memory.apply_change(db, brain, scope, question,
                            memory.QuestionChange(revision=question.revision, status="resolved"), now)
    db.flush()


def correct(db, brain, scope, row, command, now):
    _validate_request(row, command.revision, command.preview_sha256)
    if row.data.get("scenario"):
        raise HTTPException(409, "Relance la comparaison pour préparer un nouvel aperçu de ce scénario.")
    if "artifacts" not in command.model_fields_set:
        command = command.model_copy(update={"artifacts": [ref["artifact_id"] for ref in row.data["proofs"]]})
    new = prepare(db, brain, scope, command, now, parent=row.id)
    if new.id == row.id or new.status not in {"pending", "deferred"}:
        raise HTTPException(409, "La correction doit produire une nouvelle proposition à valider.")
    row.status = "superseded"
    _record(db, row, "superseded", scope.operator.id, now, {"replacement": new.id})
    return new


def reverse(db, brain, scope, row, now):
    if row.status != "accepted":
        raise HTTPException(409, "Seule une proposition appliquée peut être corrigée de cette manière.")
    impact = row.data["impact"]
    kind = row.data["change"]["kind"]
    if kind == "remaining_hours":
        if db.get(Project, scope.project_id).remaining_hours != impact["after"]:
            raise HTTPException(409, "Le reste à faire a été modifié depuis cette décision.")
        change = RemainingHours(kind=kind, hours=impact["before"])
    elif kind in {"milestone_date", "evidence_date"}:
        result = row.data["result"]
        if planning_revision.revision(db, scope.project_id) != result["revision"]:
            raise HTTPException(409, "Le planning a été modifié depuis cette décision.")
        change = MilestoneDate(kind="milestone_date", milestone_id=impact["target"],
                               field=impact["field"], date=impact["before"])
    else:
        raise HTTPException(422, "Utilisez l’aperçu d’annulation du Gantt pour ce lot de planning.")
    return prepare(db, brain, scope, Prepare(change=change,
                   reason="Rétablir la valeur antérieure à la décision."), now, parent=row.id)


def from_reply(db, brain, scope, question, value, now):
    answer = value.get("answer")
    if not answer or value.get("status") != "pending_validation" or value.get("kind") == "hypothesis":
        return None
    kind = value["id"]
    values = milestones.dates_in(answer) if kind == "missing-milestone-date" else source_questions.answer_values(value, answer)
    if len(values) != 1:
        return None
    amount, = values
    if kind == "missing-remaining":
        change = RemainingHours(kind="remaining_hours", hours=float(amount))
    elif kind == "missing-milestone-date" and value.get("object_id"):
        fields = [field for field in milestones.DATE_FIELDS if milestones.date_type_in(answer, field)]
        if len(fields) != 1:
            return None
        candidate = next((item for item in milestone_proposals.review_progress_candidates(db, brain, scope)
                          if (item["milestone_id"], item["date_type"], item["date"])
                          == (value["object_id"], fields[0], amount)), None)
        change = (EvidenceDate(kind="evidence_date", candidate_id=candidate["id"]) if candidate else
                  MilestoneDate(kind="milestone_date", milestone_id=value["object_id"], field=fields[0], date=amount))
    else:
        return None
    command = Prepare(change=change, reason=answer,
                      artifacts=[ref["artifact_id"] for ref in value.get("proofs", [])])
    try:
        return prepare(db, brain, scope, command, now, question=question, actor="kiara")
    except HTTPException as exc:
        if exc.status_code not in {404, 409, 422}:
            raise
        return None


def register_evidence_dates(db, brain, scope, matched, now):
    for candidate in milestone_proposals.review_progress_candidates(db, brain, scope):
        key = (candidate["milestone_id"], candidate["date_type"], candidate["date"])
        if key in matched:
            prepare(db, brain, scope, Prepare(change=EvidenceDate(kind="evidence_date", candidate_id=candidate["id"]),
                reason="Date explicite relevée dans les pièces de l’affaire."), now, actor="kiara")
