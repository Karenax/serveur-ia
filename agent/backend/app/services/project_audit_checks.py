"""Read-only, scoped controls for the industrial phase of a project."""

from datetime import date

from sqlalchemy import and_, func, inspect, select

from ..models import CdcEvidenceAnchor, CdcItem, CdcSource, CdcSourcePage, Deliverable, Task
from ..project_deliverable_models import DeliverableChecklistItem, DeliverablePlan
from ..project_planning_models import PlanningTaskEdge, TaskPlan
from ..project_review_models import ProjectReview
from . import project_audit_phase
from .project_dashboard import iso_day

PRIORITY = {"critical": 0, "important": 1, "watch": 2, "information": 3}
TARGET_FAMILY = {"jalons": "planning", "pilotage": "planning", "temps": "operations", "documents": "documents"}
FOCUS = {
    "kickoff": ("scope", "review"),
    "studies": ("requirements", "documents"),
    "procurement": ("purchases", "documents"),
    "manufacturing": ("purchases", "documents", "hours"),
    "testing": ("requirements", "documents"),
    "installation": ("hours", "purchases", "customer"),
    "acceptance": ("requirements", "reserves", "customer"),
    "closure": ("reserves", "hours", "purchases", "customer"),
    # Without an active tag the phase is unknown: keep the general controls
    # instead of asking the owner to estimate a phase.
    "unknown": ("documents", "reserves"),
}


def _finding(code, target, text, *, priority="important", identity=None, state=None,
             dates=None, gap=None, cause=None, **details):
    """A precise observation: what is seen, when, the measured gap and its known cause.

    A constat is displayed with the analysis. It is never asked back, reminded
    or turned into an approval proposal.
    """
    finding = {"id": code, "target": target, "priority": priority, "text": text,
               "nature": "constat", "object_id": identity, **details}
    if state:
        finding["state"] = state
    if dates:
        finding["dates"] = dates
    if gap is not None:
        finding["gap"] = gap
    if cause:
        finding["cause"] = cause
    return finding


def _question(code, target, question, text, *, priority="important", identity=None, **details):
    """A concrete value or contradiction that only the owner can settle."""
    return {"id": code, "target": target, "priority": priority, "question": question,
            "text": text, "nature": "question", "object_id": identity, **details}


def rechecked(audit, finding):
    """Absence from a new list only resolves a point inside verified coverage."""
    if not audit or audit.get("limited"):
        return False
    if finding.get("phase") and audit["phase"]["id"] != finding["phase"]:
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
        return [_finding("audit-invalid-gantt", "pilotage",
            "Les dates et marges du planning ne peuvent pas être calculées : une date ou un lien est incohérent.",
            priority="important", cause="Le planning ne respecte pas le contrat de calcul des dates.")], {
                "available": False}
    causes = {diagnostic.tache: explanation for diagnostic in plan.diagnostics
              if (explanation := {
                  "PREDECESSEUR_SANS_DATE": "un prédécesseur sans date ne peut pas fixer le début de la tâche",
                  "SANS_DATE": "la tâche n’a ni date ni prérequis daté",
                  "DATE_DECALEE": "le début prévu tombe un jour non ouvré et le calendrier le décale",
              }.get(diagnostic.code))}
    checks, lines = [], []
    for task_id, row in active.items():
        margin = margins.marges.get(task_id)
        slot = plan.intervalles.get(task_id)
        end = slot.fin_affichee.isoformat() if slot and slot.fin_affichee else None
        due = iso_day(row.due_date)
        delay = bool(end and due and end > due)
        gap = (date.fromisoformat(end) - date.fromisoformat(due)).days if delay else None
        if margin and (margin.critique or delay or task_id in linked):
            lines.append({"task_id": task_id, "title": row.title, "calculated_end": end, "due_date": due,
                          "total_margin_days": margin.marge_totale, "free_margin_days": margin.marge_libre,
                          "critical": margin.critique})
        if margin and margin.critique and row.responsible_id is None:
            when = (f"fin calculée le {end}, échéance au {due}" if end and due else
                    f"fin calculée le {end}" if end else "aucune date calculée")
            checks.append(_finding("audit-critical-owner", "pilotage",
                f"Tâche « {row.title} » sur le chemin critique sans responsable affecté ({when}).",
                priority="critical", identity=task_id, due_date=due, calculated_end=end,
                dates={"calculated_end": end, "due_date": due},
                cause="Aucun responsable n’est affecté dans le planning."))
        if delay:
            checks.append(_finding("audit-gantt-delay", "pilotage",
                f"Tâche « {row.title} » : fin calculée le {end}, échéance au {due}, "
                f"soit {gap} jour{'s' if gap > 1 else ''} de retard.",
                priority="critical" if margin and margin.critique else "important", identity=task_id,
                due_date=due, calculated_end=end, dates={"calculated_end": end, "due_date": due},
                gap=gap, gap_unit="days",
                cause=causes.get(task_id) or
                "La durée et les liens du planning placent la fin après l’échéance."))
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
                f"« {active[diagnostic.tache].title} » : {explanation}",
                identity=diagnostic.tache, cause=explanation.rstrip(".")))
    return checks, {"available": True, "project_end": margins.fin_projet, "dependency_count": len(plan.instantane.liens),
                    "lines": lines, "limited": False}


def _requirements(db, pid, *, summary=None):
    from .cdc_generation import exact_quote

    anchors = (select(CdcEvidenceAnchor.item_id, CdcEvidenceAnchor.quote,
                      CdcSourcePage.extracted_text, CdcSourcePage.id, CdcSource.sha256)
        .join(CdcItem, and_(CdcItem.id == CdcEvidenceAnchor.item_id, CdcItem.project_id == pid))
        .join(CdcSource, and_(CdcSource.id == CdcEvidenceAnchor.source_id, CdcSource.project_id == pid))
        .join(CdcSourcePage, and_(CdcSourcePage.id == CdcEvidenceAnchor.source_page_id,
                                 CdcSourcePage.source_id == CdcSource.id,
                                 CdcSourcePage.physical_page == CdcEvidenceAnchor.physical_page))
        .where(CdcSource.status == "ready", func.trim(CdcEvidenceAnchor.quote) != "")
        .order_by(CdcEvidenceAnchor.id))
    located = {}
    ambiguous = set()
    for item_id, quote, page, page_id, source_hash in db.execute(anchors):
        passage = exact_quote(quote, page)
        if not passage:
            continue
        start = page.index(passage)
        if exact_quote(quote, page[start + len(passage):]):
            ambiguous.add(item_id)
            continue
        located.setdefault(item_id, []).append({"page_id": page_id, "sha256": source_hash,
                                                "start": start, "end": start + len(passage)})
    query = select(CdcItem).where(
        CdcItem.project_id == pid, CdcItem.kind.in_(("requirement", "constraint", "function")),
        CdcItem.knowledge_status.notin_(("rejected", "superseded"))).order_by(CdcItem.id)
    checks = []
    items = db.scalars(query).all()
    if summary is not None:
        summary.update(total=len(items), located=sum(item.id in located for item in items),
                       ambiguous=sum(item.id in ambiguous for item in items),
                       confirmed=sum(item.knowledge_status == "confirmed" for item in items))
    for item in items:
        missing = []
        if item.id in ambiguous:
            missing.append("localisation de la citation à vérifier")
        elif item.id not in located:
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
            checks.append(_finding("audit-requirement", "documents",
                f"Exigence « {item.title} » à démontrer : {', '.join(missing)}.",
                identity=item.id, state="to_demonstrate", missing=missing, locations=located.get(item.id, []),
                cause="Champ du cahier des charges non renseigné : " + ", ".join(missing) + "."))
    return checks


def _documents(db, pid):
    versions = db.execute(select(CdcSource.filename, CdcSource.revision, CdcSource.id,
        CdcSource.sha256).where(CdcSource.project_id == pid, CdcSource.status == "ready",
        CdcSource.sha256.is_not(None), CdcSource.filename != "", CdcSource.revision != "")
        .order_by(CdcSource.filename, CdcSource.revision, CdcSource.sha256, CdcSource.id))
    groups = {}
    for name, revision, source_id, sha in versions:
        groups.setdefault((name, revision), {}).setdefault(sha, {"source_id": source_id, "sha256": sha})
    conflicts = []
    for (name, revision), choices in groups.items():
        if len(choices) > 1:
            labels = ", ".join(f"{i} · {sha[:12]}" for i, sha in enumerate(choices, 1))
            conflicts.append(_question("audit-document-conflict", "documents",
                f"Quelle pièce « {name} » fait foi ? Indique son numéro parmi {labels}.",
                f"{len(choices)} contenus distincts portent le même nom « {name} » et l’indice {revision}.",
                identity=f"{name}:{revision}", state="conflict", versions=list(choices.values())))
    return conflicts


def _reserves(db, pid, rows, available):
    """Explicit unfinished reserve tasks and configured reserve checklist gates."""
    from unicodedata import normalize

    def reserve(value):
        folded = normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
        return folded.startswith(("reserve ", "reserve:", "reserve-", "levee de reserve"))

    checks = [_finding("audit-open-reserve", "pilotage",
                f"Réserve « {row.title} » encore ouverte : une levée reste à décider avant la clôture.",
                priority="critical", identity=row.id, state="decision_required",
                cause="La réserve n’est pas levée dans le planning.")
        for row in rows if row.status != "done" and reserve(row.title)]
    if available:
        items = db.execute(select(DeliverableChecklistItem.id, DeliverableChecklistItem.label)
            .join(DeliverablePlan, and_(DeliverablePlan.project_id == pid, DeliverablePlan.active.is_(True),
                DeliverablePlan.deliverable_id == DeliverableChecklistItem.deliverable_id))
            .join(Deliverable, and_(Deliverable.project_id == pid, Deliverable.id == DeliverablePlan.deliverable_id))
            .where(DeliverableChecklistItem.project_id == pid, DeliverableChecklistItem.active.is_(True),
                   DeliverableChecklistItem.completed.is_(False)).order_by(DeliverableChecklistItem.id))
        checks.extend(_finding("audit-open-reserve", "documents",
            f"Réserve « {label} » encore ouverte dans le livrable : une levée reste à décider.",
            priority="critical", identity=key, state="decision_required",
            cause="La réserve n’est pas levée dans le livrable.") for key, label in items if reserve(label))
    return checks


def _hours(metrics, health):
    budget, consumed, remaining = (metrics[name] for name in ("budget_hours", "consumed_hours", "remaining_hours"))
    pointages = health.get("pointages", {})
    comparable = pointages.get("complete") and pointages.get("status") in {"current", "empty"}
    forecast = round(consumed + remaining, 2) if comparable and consumed is not None and remaining is not None else None
    overrun = round(max(0, forecast - budget), 2) if forecast is not None and budget is not None else None
    checks = []
    if overrun:
        checks.append(_finding("audit-hours-overrun", "temps",
            f"Prévision à terminaison de {forecast:g} h pour {budget:g} h, soit {overrun:g} h de dépassement.",
            dates={"source_date": pointages.get("source_date")},
            gap=overrun, gap_unit="hours",
            cause="Prévision calculée à partir des heures consommées et du reste à faire déclarés."))
    return {"budget": budget, "consumed": consumed, "remaining": remaining, "forecast": forecast,
            "overrun": overrun, "source_date": pointages.get("source_date"), "source_status": pointages.get("status")}, checks


def current_phase(db, pid, rows=None):
    """The phase comes from active task tags only, or stays unknown.

    No project milestone is read, and the owner is never asked to estimate it.
    """
    rows = _task_rows(db, pid) if rows is None else rows
    tags = {tag for row in rows if row.status == "in_progress" for tag, yes in
            (("studies", row.design), ("manufacturing", row.manufacturing)) if yes}
    return project_audit_phase.identify((), tags)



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
            checks.append(_finding("audit-kickoff-scope", "documents",
                                   "Aucun cahier des charges prêt n’est rattaché à l’affaire.",
                                   cause="Le cahier des charges n’a pas été importé dans le projet."))
        if "review" in focus and not (ProjectReview.__tablename__ in tables and db.scalar(
            select(ProjectReview.id).where(ProjectReview.project_id == pid, ProjectReview.status == "published").limit(1)
        )):
            checks.append(_finding("audit-kickoff-review", "documents",
                                   "Aucune revue de lancement publiée n’est enregistrée.",
                                   cause="Le compte rendu de lancement n’a pas été publié."))
        if "requirements" in focus or (phase["id"] == "unknown" and db.scalar(
                select(CdcSource.id).where(CdcSource.project_id == pid, CdcSource.status == "ready").limit(1))):
            audit["requirements"] = {}
            checks.extend(_requirements(db, pid, summary=audit["requirements"]))
        if "documents" in focus:
            checks.extend(_documents(db, pid))
        if "reserves" in focus:
            checks.extend(_reserves(db, pid, rows, deliverables))
    checks.sort(key=lambda finding: (PRIORITY[finding["priority"]], finding.get("due_date") or "9999-12-31",
                                     finding["id"], finding.get("object_id") or ""))
    # Every observed line and constat is kept. The flag only reports a real
    # remaining limit, never a fixed ceiling.
    audit["limited"] = bool(audit.get("purchases_limited", False))
    audit["checks"] = checks
    return audit
