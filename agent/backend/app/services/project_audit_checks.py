"""Read-only, scoped controls for the industrial phase of a project."""

from sqlalchemy import and_, func, inspect, select

from ..models import CdcEvidenceAnchor, CdcItem, CdcSource, CdcSourcePage, Deliverable, Milestone, Task
from ..project_autonomy_models import ProjectAutonomyNote, ProjectAutonomyQuestion
from ..project_deliverable_models import DeliverableChecklistItem, DeliverablePlan
from ..project_planning_models import MilestonePlan, PlanningTaskEdge, TaskPlan
from ..project_review_models import ProjectReview
from . import project_audit_phase
from .project_dashboard import iso_day

LIMIT = 16
MAX_FINDINGS = 80
PRIORITY = {"critical": 0, "important": 1, "watch": 2, "information": 3}
TARGET_FAMILY = {"jalons": "planning", "pilotage": "planning", "temps": "operations", "documents": "documents"}
FOCUS = {
    "kickoff": ("scope", "review"),
    "studies": ("requirements", "documents", "gates"),
    "procurement": ("purchases", "documents"),
    "manufacturing": ("purchases", "documents", "gates", "hours"),
    "testing": ("requirements", "gates", "documents"),
    "installation": ("gates", "hours", "purchases", "customer"),
    "acceptance": ("gates", "requirements", "reserves", "customer"),
    "closure": ("gates", "reserves", "hours", "purchases", "customer"),
    "unknown": (),
}


def _finding(code, target, question, explanation, *, priority="important", identity=None, **details):
    return {"id": code, "target": target, "priority": priority, "question": question,
            "text": explanation, "object_id": identity, **details}


def rechecked(audit, finding):
    """Absence from a new list only resolves a point inside verified coverage."""
    if not audit or audit.get("limited") or audit["phase"]["id"] != finding.get("phase"):
        return False
    if TARGET_FAMILY.get(finding["target"]) not in audit.get("families", ()):
        return False
    code = finding["id"]
    stream = {"audit-supplier-delay": "achats", "audit-customer-delay": "ventes"}.get(code)
    if stream:
        coverage = audit.get("flows", {}).get(stream, {})
        return bool(coverage.get("complete") and coverage.get("status") in {"current", "empty"})
    if code == "audit-hours-overrun":
        return (audit.get("hours") or {}).get("overrun") is not None
    if code.startswith(("audit-gantt-", "audit-critical-owner")):
        return bool((audit.get("planning") or {}).get("available"))
    return True


def _planning_rows(db, pid):
    milestones = db.execute(select(Milestone.id, Milestone.title, MilestonePlan.code, MilestonePlan.workflow_status)
        .join(MilestonePlan, and_(MilestonePlan.milestone_id == Milestone.id, MilestonePlan.project_id == pid))
        .where(Milestone.project_id == pid, MilestonePlan.active.is_(True))
        .order_by(MilestonePlan.position, Milestone.id))
    return [dict(row._mapping) for row in milestones]


def _task_rows(db, pid):
    return db.execute(select(Task.id, Task.title, Task.status, Task.due_date, TaskPlan.responsible_id,
                             TaskPlan.design, TaskPlan.manufacturing, TaskPlan.start_date)
        .outerjoin(TaskPlan, and_(TaskPlan.task_id == Task.id, TaskPlan.project_id == pid))
        .where(Task.project_id == pid, Task.status != "cancelled", func.coalesce(TaskPlan.active, True).is_(True))
        .order_by(Task.id)).all()


def _planning(db, pid, rows):
    from .gantt import critical_path, legacy, scheduler

    active = {item.id: item for item in rows if item.status != "done"}
    linked = {item for left, right in db.execute(select(PlanningTaskEdge.predecessor_task_id,
        PlanningTaskEdge.successor_task_id).where(PlanningTaskEdge.project_id == pid)) for item in (left, right)}
    if not any(row.start_date or row.id in linked for row in rows):
        return [], None
    try:
        plan = scheduler.calculer(legacy.instantane_projet(db, pid))
        margins = critical_path.analyser(plan)
    except ValueError:
        return [_finding("audit-invalid-gantt", "pilotage", "Quel lien ou quelle date faut-il corriger dans le planning ?",
                         "Les dates et marges du planning ne peuvent pas être calculées.")], {"available": False}
    checks, lines = [], []
    for task_id, row in active.items():
        margin = margins.marges.get(task_id)
        slot = plan.intervalles.get(task_id)
        end = slot.fin_affichee.isoformat() if slot and slot.fin_affichee else None
        due = iso_day(row.due_date)
        delay = bool(end and due and end > due)
        if margin and (margin.critique or delay or task_id in linked):
            lines.append({"task_id": task_id, "title": row.title, "calculated_end": end, "due_date": due,
                          "total_margin_days": margin.marge_totale, "free_margin_days": margin.marge_libre,
                          "critical": margin.critique})
        if margin and margin.critique and row.responsible_id is None:
            checks.append(_finding("audit-critical-owner", "pilotage", f"Qui pilote la tâche « {row.title} » ?",
                "La tâche est sur le chemin critique et aucun responsable n’est affecté.",
                priority="critical", identity=task_id, due_date=due))
        if delay:
            checks.append(_finding("audit-gantt-delay", "pilotage", f"Comment tenir l’échéance de « {row.title} » ?",
                f"Le Gantt calcule une fin au {end} pour une échéance au {due}.",
                priority="critical" if margin and margin.critique else "important", identity=task_id,
                due_date=due, calculated_end=end))
    for diagnostic in plan.diagnostics:
        if diagnostic.tache in active:
            explanation = {
                "PREDECESSEUR_SANS_DATE": "Un prédécesseur sans date ne peut pas fixer le début de la tâche.",
                "SANS_DATE": "La tâche n’a ni date ni prérequis daté.",
                "DATE_DECALEE": "Le début prévu est un jour non ouvré. Le calendrier décale la date.",
            }.get(diagnostic.code)
            if not explanation:
                continue
            checks.append(_finding("audit-gantt-prerequisite-" + diagnostic.code, "pilotage",
                f"Quel prérequis vérifier pour « {active[diagnostic.tache].title} » ?",
                explanation, identity=diagnostic.tache))
    return checks, {"available": True, "project_end": margins.fin_projet, "dependency_count": len(plan.instantane.liens),
                    "lines": lines[:LIMIT], "limited": len(lines) > LIMIT}


def _requirements(db, pid):
    anchored = (select(CdcEvidenceAnchor.id)
        .join(CdcSource, and_(CdcSource.id == CdcEvidenceAnchor.source_id, CdcSource.project_id == pid))
        .join(CdcSourcePage, and_(CdcSourcePage.id == CdcEvidenceAnchor.source_page_id,
                                 CdcSourcePage.source_id == CdcSource.id))
        .where(CdcEvidenceAnchor.item_id == CdcItem.id, CdcSource.status == "ready",
               func.trim(CdcEvidenceAnchor.quote) != "",
               func.instr(CdcSourcePage.extracted_text, CdcEvidenceAnchor.quote) > 0).correlate(CdcItem).exists())
    query = select(CdcItem, anchored.label("anchored")).where(
        CdcItem.project_id == pid, CdcItem.kind.in_(("requirement", "constraint", "function")),
        CdcItem.knowledge_status.notin_(("rejected", "superseded"))).order_by(CdcItem.id)
    checks = []
    for item, has_anchor in db.execute(query):
        missing = []
        if not has_anchor:
            missing.append("source vérifiable du cahier des charges")
        if not (item.acceptance_criterion or "").strip():
            missing.append("critère d’acceptation")
        if not (item.responsible_party or "").strip():
            missing.append("responsable")
        # A CDC anchor proves the requirement's origin. Validation of the item
        # still does not attest execution of its acceptance test.
        if item.knowledge_status != "confirmed":
            missing.append("validation de l’exigence")
        if missing:
            checks.append(_finding("audit-requirement", "documents", f"Comment démontrer « {item.title} » ?",
                "À démontrer · " + ", ".join(missing) + ".", identity=item.id, state="to_demonstrate"))
    return checks


def _documents(db, pid):
    versions = db.execute(select(CdcSource.filename, CdcSource.revision,
        func.count(func.distinct(CdcSource.sha256))).where(CdcSource.project_id == pid, CdcSource.status == "ready",
        CdcSource.sha256.is_not(None), CdcSource.filename != "", CdcSource.revision != "")
        .group_by(CdcSource.filename, CdcSource.revision)
        .having(func.count(func.distinct(CdcSource.sha256)) > 1)
        .order_by(CdcSource.filename, CdcSource.revision)).all()
    return [_finding("audit-document-conflict", "documents", f"Quelle pièce « {name} » fait foi ?",
        f"{count} contenus distincts portent le même nom et l’indice {revision}.",
        identity=f"{name}:{revision}", state="conflict") for name, revision, count in versions]


def _gates(db, pid, phase, available):
    from fastapi import HTTPException

    from .deliverable_gates import milestone_gates

    if not available:
        return [_finding("audit-gates-unavailable", "documents", "Où sont enregistrés les visas attendus ?",
                         "Les données de visa ne sont pas disponibles.", priority="watch")]
    checks = []
    gate_labels = []
    for milestone_id in phase["milestone_ids"]:
        try:
            result = milestone_gates(db, pid, milestone_id)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            checks.append(_finding("audit-gates-unavailable", "documents", "Où sont enregistrés les visas attendus ?",
                                   "Les données de visa du jalon sont incomplètes.", identity=milestone_id))
            continue
        gate_labels.extend(project_audit_phase.normalized(item["label"]) for item in result["checks"])
        for item in result["blocking_checks"]:
            checks.append(_finding("audit-deliverable-gate", "documents", f"Qui valide « {item['label']} » ?",
                f"Visa ou pièce en attente pour « {item['deliverable_title']} ».",
                priority="critical", identity=item["id"], state="decision_required"))
    if phase["id"] in {"testing", "acceptance", "closure"}:
        expected = ("essai", "fat", "sat") if phase["id"] == "testing" else ("pv", "proces verbal")
        if not any(term in label.split() or " " in term and term in label
                   for label in gate_labels for term in expected):
            checks.append(_finding("audit-gate-evidence", "documents",
                "Où sont enregistrées les preuves des essais ?" if phase["id"] == "testing"
                else "Où est le procès-verbal de réception ?",
                "Le contrôle attendu n’est pas identifié dans les visas du jalon.", state="to_demonstrate"))
    return checks


def _reserves(db, pid, rows, available):
    """Explicit unfinished reserve tasks and configured reserve checklist gates."""
    from unicodedata import normalize

    def reserve(value):
        folded = normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
        return folded.startswith(("reserve ", "reserve:", "reserve-", "levee de reserve"))

    checks = [_finding("audit-open-reserve", "pilotage", f"Peut-on lever « {row.title} » ?",
                "Cette réserve reste ouverte. Une décision humaine est nécessaire avant la clôture.",
                priority="critical", identity=row.id, state="decision_required")
        for row in rows if row.status != "done" and reserve(row.title)]
    if available:
        items = db.execute(select(DeliverableChecklistItem.id, DeliverableChecklistItem.label)
            .join(DeliverablePlan, and_(DeliverablePlan.project_id == pid, DeliverablePlan.active.is_(True),
                DeliverablePlan.deliverable_id == DeliverableChecklistItem.deliverable_id))
            .join(Deliverable, and_(Deliverable.project_id == pid, Deliverable.id == DeliverablePlan.deliverable_id))
            .where(DeliverableChecklistItem.project_id == pid, DeliverableChecklistItem.active.is_(True),
                   DeliverableChecklistItem.completed.is_(False)).order_by(DeliverableChecklistItem.id))
        checks.extend(_finding("audit-open-reserve", "documents", f"Peut-on lever « {label} » ?",
            "La réserve est ouverte dans le livrable. Une décision humaine reste nécessaire.",
            priority="critical", identity=key, state="decision_required") for key, label in items if reserve(label))
    return checks


def _hours(metrics, health):
    budget, consumed, remaining = (metrics[name] for name in ("budget_hours", "consumed_hours", "remaining_hours"))
    pointages = health.get("pointages", {})
    comparable = pointages.get("complete") and pointages.get("status") in {"current", "empty"}
    forecast = round(consumed + remaining, 2) if comparable and consumed is not None and remaining is not None else None
    overrun = round(max(0, forecast - budget), 2) if forecast is not None and budget is not None else None
    checks = []
    if overrun:
        checks.append(_finding("audit-hours-overrun", "temps", "Comment traiter le dépassement d’heures prévu ?",
            f"Prévision à terminaison de {forecast:g} h pour {budget:g} h, soit {overrun:g} h de dépassement."))
    return {"budget": budget, "consumed": consumed, "remaining": remaining, "forecast": forecast,
            "overrun": overrun, "source_date": pointages.get("source_date"), "source_status": pointages.get("status")}, checks


def current_phase(db, pid, rows=None):
    rows = _task_rows(db, pid) if rows is None else rows
    tags = {tag for row in rows if row.status == "in_progress" for tag, yes in
            (("studies", row.design), ("manufacturing", row.manufacturing)) if yes}
    phase = project_audit_phase.identify(_planning_rows(db, pid), tags)
    if phase["basis"] != "unknown":
        return phase
    answer = db.scalar(select(ProjectAutonomyQuestion.data).where(
        ProjectAutonomyQuestion.project_id == pid,
        ProjectAutonomyQuestion.data["id"].as_string() == "audit-phase-unknown"))
    if not answer or answer["status"] != "resolved" or answer.get("kind") != "declaration":
        return phase
    declared = project_audit_phase.declared(answer.get("answer"))
    if not declared:
        return phase
    basis = ProjectAutonomyNote.data["business_audit"]["phase"]["basis"].as_string()
    superseded_at = db.scalar(select(func.max(ProjectAutonomyNote.observed_at)).where(
        ProjectAutonomyNote.project_id == pid, basis.in_(("canonical_code", "alias", "active_tag"))))
    return phase if (superseded_at or 0) >= (answer.get("answered_at") or 0) else declared


def observe(db, brain, scope, families, metrics, health, today, refs):
    pid = scope.project_id
    rows = _task_rows(db, pid)
    phase = current_phase(db, pid, rows)
    focus = FOCUS[phase["id"]]
    audit = {"phase": phase, "focus": list(focus), "families": list(families), "checks": []}
    checks = audit["checks"]
    tables = set(inspect(db.connection()).get_table_names())
    deliverables = {DeliverablePlan.__tablename__, DeliverableChecklistItem.__tablename__} <= tables
    if "planning" in families:
        if phase["id"] == "unknown":
            checks.append(_finding("audit-phase-unknown", "pilotage", "Quelle est la phase actuelle de cette affaire ?",
                "Les jalons en cours indiquent plusieurs phases." if phase["basis"] == "conflicting_milestones" else
                "Les jalons et tâches en cours ne suffisent pas à déterminer la phase."))
        if PlanningTaskEdge.__tablename__ in tables:
            planning, audit["planning"] = _planning(db, pid, rows)
            checks.extend(planning)
    if "operations" in families:
        audit["hours"], hours = _hours(metrics, health)
        if "hours" in focus or phase["id"] == "unknown":
            checks.extend(hours)
        if {"purchases", "customer"}.intersection(focus):
            from .project_audit_purchases import observe_purchases

            audit["flows"], purchases, audit["purchases_limited"] = observe_purchases(
                db, brain, scope, health, today, refs, focus)
            checks.extend(purchases)
    if "documents" in families:
        if "scope" in focus and not db.scalar(select(CdcSource.id).where(CdcSource.project_id == pid,
                                                                         CdcSource.status == "ready").limit(1)):
            checks.append(_finding("audit-kickoff-scope", "documents", "Quel cahier des charges valide le périmètre ?",
                                   "Aucun cahier des charges prêt n’est rattaché à l’affaire."))
        if "review" in focus and not (ProjectReview.__tablename__ in tables and db.scalar(
            select(ProjectReview.id).where(ProjectReview.project_id == pid, ProjectReview.status == "published").limit(1)
        )):
            checks.append(_finding("audit-kickoff-review", "documents", "Le compte rendu de lancement a-t-il été publié ?",
                                   "Aucune revue de lancement publiée n’est enregistrée."))
        if "requirements" in focus:
            checks.extend(_requirements(db, pid))
        if "documents" in focus:
            checks.extend(_documents(db, pid))
        if "gates" in focus:
            checks.extend(_gates(db, pid, phase, deliverables))
        if "reserves" in focus:
            checks.extend(_reserves(db, pid, rows, deliverables))
    checks.sort(key=lambda finding: (PRIORITY[finding["priority"]], finding.get("due_date") or "9999-12-31",
                                     finding["id"], finding.get("object_id") or ""))
    audit["limited"] = len(checks) > MAX_FINDINGS or audit.get("purchases_limited", False)
    audit["checks"] = checks[:MAX_FINDINGS]
    return audit
