from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, UUID4, model_validator
from ..schemas import DomainInput as BaseModel, IsoDate, TaskStatus, ProjectStatus, ProjectCode
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import BrainLink, Deliverable, Milestone, Project, ProjectOwnership, Task
from ..services import milestones as milestone_service
from ..services import project_planning as planning_service
from ..services import project_deliverables as deliverable_service
from ..services.project_dashboard import read_dashboards
from ..services.client_directory import client_directory
from ..services.project_creation import initialize_knowledge, project_creation
from ..services.planning_revision import begin_change, record_change
from ..services.project_operator import current_operator, require_project_access
from ..project_planning_schemas import PlanningTaskStatus
from app.services.project_access import filter_erp

router = APIRouter(prefix="/api/v1", tags=["projects"])
internal_router = APIRouter(include_in_schema=False)


class ProjectCreate(BaseModel):
    code: ProjectCode = ""
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: ProjectStatus = "active"
    folder_name: str | None = Field(default=None, min_length=1, max_length=255)
    folder_reference: str = Field(default="", max_length=1024)

    @model_validator(mode="after")
    def requires_manual_title(self):
        if self.folder_name is None and self.title is None:
            raise ValueError("Titre du projet requis")
        if self.folder_reference and self.folder_name is None:
            raise ValueError("Nom du dossier requis")
        return self


class TaskCreate(BaseModel):
    title: str = Field(min_length=1)
    status: TaskStatus = "todo"
    due_date: IsoDate = ""
    expected_revision: int | None = Field(default=None, ge=0)


class DeliverableCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    status: TaskStatus = "todo"
    expected_revision: int | None = Field(default=None, ge=0)


class MilestoneCreate(BaseModel):
    title: str = Field(min_length=1)
    due_date: IsoDate = ""
    contractual_date: IsoDate = ""
    forecast_date: IsoDate = ""
    actual_date: IsoDate = ""
    expected_revision: int | None = Field(default=None, ge=0)


@router.get("/project-catalogue")
def project_catalogue(db: Session = Depends(get_db)):
    projects = db.query(Project.id, Project.code, Project.title, Project.status, BrainLink.brain_project_id)
    projects = projects.outerjoin(BrainLink, BrainLink.project_id == Project.id)
    projects = filter_erp(projects, Project.id).order_by(Project.created_at.desc(), Project.id)
    return [{"id": project.id, "code": project.code, "title": project.title,
             "status": project.status, "brain_project_id": project.brain_project_id}
            for project in projects]


@router.get("/portfolio")
def portfolio(db: Session = Depends(get_db)):
    """One scoped projection for the portfolio and the per-project cockpit."""
    projects = filter_erp(db.query(Project), Project.id).order_by(Project.created_at.desc()).all()
    if not projects:
        return []
    links = {link.project_id: link for link in db.query(BrainLink).filter(
        BrainLink.project_id.in_([project.id for project in projects]))}
    dashboards = read_dashboards(db, projects)
    out = []
    for project in projects:
        result = dashboards[project.id]
        overview = result.dashboard
        current = overview["current_milestone"]
        upcoming = overview["next_deadline"]
        link = links.get(project.id)
        legacy = result.legacy_tasks
        # Older clients pair these two fields. Use the deadline's own title,
        # not the separately identified open stage.
        legacy_jalon = upcoming or current
        out.append({
            "id": project.id, "code": project.code, "title": project.title, "status": project.status,
            "client_name": project.client_name or "",
            "jalon_en_cours": legacy_jalon["title"] if legacy_jalon else "—",
            "jalon_echeance": upcoming["due_date"] if upcoming else "",
            "avancement": round(100 * legacy["done"] / legacy["total"]) if legacy["total"] else 0,
            **result.legacy_hours,
            **result.cdc_counts,
            "brain_project_id": link.brain_project_id if link else None,
            "brain_code": link.brain_code if link else None,
            "taches": f"{legacy['done']}/{legacy['total']}",
            "en_retard": overview["tasks"]["overdue"],
            "correction_label": (
                f"{result.cdc_counts['corrections']} action(s) à corriger" if result.cdc_counts["corrections"] else "RAS"
            ),
            "dashboard": overview,
        })
    return out


class ProjectPatch(BaseModel):
    code: ProjectCode | None = None
    title: str | None = Field(default=None, min_length=1)
    status: ProjectStatus | None = None
    remaining_hours: float | None = Field(default=None, ge=0, le=1e12)


@router.patch("/projects/{project_id}")
def patch_project(project_id: str, payload: ProjectPatch, db: Session = Depends(get_db)):
    if payload.status is not None:
        from ..services.project_autonomy import _write_lock, initialize_policy

        require_project_access(project_id, write=True)
        _write_lock(db)
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Projet introuvable")
    if payload.status is not None and payload.status != p.status:
        from time import time
        from ..services.project_autonomy_anticipation import lifecycle

        actor, planning = begin_change(db, project_id)
        record_change(db, actor, planning, "project_lifecycle", {"status": p.status}, {"status": payload.status})
        lifecycle(db, project_id, actor.id, time(), payload.status)
        initialize_policy(db, project_id, payload.status)
    for field in ("code", "title", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(p, field, value)
    if "remaining_hours" in payload.model_fields_set:
        p.remaining_hours = payload.remaining_hours
    db.commit()
    return {"id": p.id, "code": p.code, "title": p.title, "status": p.status}


@router.post("/projects", status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    return _create_project(db, payload)


@internal_router.post("/internal/kiara/project-creation/{project_id}", status_code=201)
def create_reserved_project(project_id: UUID4, payload: ProjectCreate, db: Session = Depends(get_db)):
    identifier = str(project_id)
    operator = require_project_access(identifier)
    if operator.project_ids is None:
        raise HTTPException(403, "Réservation de projet requise")
    if db.get(Project, identifier) is not None:
        raise HTTPException(409, "Ce projet existe déjà")
    return _create_project(db, payload, identifier)


def _create_project(db, payload, identifier=None):
    operator = current_operator()
    if payload.folder_name is not None:
        if operator.personnel:
            raise HTTPException(403, "Création manuelle requise pour ce compte")
        from .scan import _create_project as create_folder_project, _selected_preview

        preview = _selected_preview(payload.folder_name, payload.folder_reference, None, None)
        return create_folder_project(db, preview, payload.code, payload.title, identifier=identifier,
                                     status=payload.status)
    with project_creation(db) as (erp, brain, directories):
        if identifier is not None and erp.get(Project, identifier) is not None:
            raise HTTPException(409, "Ce projet existe déjà")
        p = Project(id=identifier, code=payload.code, title=payload.title, status=payload.status)
        erp.add(p)
        erp.flush()
        if operator.personnel:
            # L'identité signée attribue l'affaire, jamais le corps de requête.
            erp.add(ProjectOwnership(project_id=p.id, owner_id=operator.id))
            erp.flush()
        from .network_links import _ensure_required
        _ensure_required(erp, p.id)
        milestone_service.seed(erp, p.id)
        from ..services.project_autonomy import initialize_policy
        initialize_policy(erp, p.id, p.status)
        initialize_knowledge(erp, brain, p)
        directories.enter_context(client_directory(erp, p.id))
        return {"id": p.id, "code": p.code, "title": p.title, "status": p.status}


@router.get("/projects/{project_id}")
def get_project(project_id: str, db: Session = Depends(get_db)):
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Projet introuvable")
    planning = planning_service.read_planning(db, project_id)
    livrables = db.query(Deliverable).filter_by(project_id=project_id).all()
    return {
        "id": p.id, "code": p.code, "title": p.title, "status": p.status,
        "remaining_hours": p.remaining_hours,
        "planning_revision": planning["revision"],
        "tasks": planning["tasks"],
        "deliverables": [{"id": d.id, "title": d.title, "status": d.status} for d in livrables],
        "milestones": planning["milestones"],
    }


@router.post("/projects/{project_id}/tasks", status_code=201)
def add_task(project_id: str, payload: TaskCreate, db: Session = Depends(get_db)):
    actor, state = begin_change(db, project_id, payload.expected_revision)
    t = Task(project_id=project_id, title=payload.title, status=payload.status, due_date=payload.due_date)
    db.add(t)
    db.flush()
    result = {"id": t.id, "title": t.title, "status": t.status,
              "due_date": t.due_date, "revision": state.revision}
    record_change(db, actor, state, "task_created", {}, {"task": result})
    db.commit()
    return result


class TaskPatch(BaseModel):
    title: str | None = None
    status: PlanningTaskStatus | None = None
    due_date: IsoDate | None = None
    expected_revision: int | None = Field(default=None, ge=0)


class MilestonePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    due_date: IsoDate | None = None
    contractual_date: IsoDate | None = None
    forecast_date: IsoDate | None = None
    actual_date: IsoDate | None = None
    workflow_status: Literal['pending', 'open', 'validated', 'blocked', 'skipped'] | None = None
    expected_revision: int | None = Field(default=None, ge=0)


class DeliverablePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: TaskStatus | None = None
    expected_revision: int | None = Field(default=None, ge=0)


@router.patch("/projects/{project_id}/tasks/{task_id}")
def patch_task(project_id: str, task_id: str, payload: TaskPatch,
               db: Session = Depends(get_db)):
    result = planning_service.patch_legacy_task(db, project_id, task_id,
        payload.model_dump(exclude_unset=True, exclude={"expected_revision"}), payload.expected_revision)
    db.commit()
    return {**result["task"], "revision": result["revision"]}


@router.patch("/projects/{project_id}/milestones/{milestone_id}")
def patch_milestone(project_id: str, milestone_id: str, payload: MilestonePatch,
                    db: Session = Depends(get_db)):
    result = planning_service.patch_legacy_milestone(db, project_id, milestone_id,
        payload.model_dump(exclude_unset=True, exclude={"expected_revision"}), payload.expected_revision)
    db.commit()
    return {**result["milestone"], "revision": result["revision"]}


@router.patch("/projects/{project_id}/deliverables/{deliverable_id}")
def patch_deliverable(project_id: str, deliverable_id: str, payload: DeliverablePatch,
                      db: Session = Depends(get_db)):
    try:
        result = deliverable_service.patch_legacy_deliverable(db, project_id, deliverable_id,
            payload.model_dump(exclude_unset=True, exclude={'expected_revision'}), payload.expected_revision)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.post("/projects/{project_id}/deliverables", status_code=201)
def add_deliverable(project_id: str, payload: DeliverableCreate, db: Session = Depends(get_db)):
    try:
        result = deliverable_service.create_legacy_deliverable(db, project_id, **payload.model_dump())
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.post("/projects/{project_id}/milestones", status_code=201)
def add_milestone(project_id: str, payload: MilestoneCreate, db: Session = Depends(get_db)):
    actor, state = begin_change(db, project_id, payload.expected_revision)
    from ..services.milestones import apply_dates, describe
    m = Milestone(project_id=project_id, title=payload.title)
    db.add(m)
    db.flush()
    apply_dates(db, m, {"contractual_date": payload.contractual_date,
                       "forecast_date": payload.forecast_date or payload.due_date,
                       "actual_date": payload.actual_date}, {"kind": "manual", "label": "Saisie manuelle", "actor": actor.id})
    result = {**describe(m), "revision": state.revision}
    record_change(db, actor, state, "milestone_created", {}, {"milestone": result})
    db.commit()
    return result
