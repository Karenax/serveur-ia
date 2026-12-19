"""L2 additive planning tables; importing registers metadata, never migrates."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import (Boolean, CheckConstraint, DateTime, Float, ForeignKey,
                        ForeignKeyConstraint, Integer, JSON, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def uid():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc)


class PlanningTemplate(Base):
    __tablename__ = "project_planning_templates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    normalized_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    search_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    typology_id: Mapped[str | None] = mapped_column(ForeignKey("project_references.id"), nullable=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PlanningTemplateVersion(Base):
    __tablename__ = "project_planning_template_versions"
    __table_args__ = (UniqueConstraint("template_id", "number"), CheckConstraint("number >= 1"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    template_id: Mapped[str] = mapped_column(ForeignKey("project_planning_templates.id"), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class ProjectPlanningState(Base):
    __tablename__ = "project_planning_states"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_template_version_id: Mapped[str | None] = mapped_column(ForeignKey("project_planning_template_versions.id"), nullable=True)
    excluded_dates: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class MilestonePlan(Base):
    __tablename__ = "project_milestone_plans"
    __table_args__ = (UniqueConstraint("project_id", "code"), CheckConstraint("position IS NULL OR position >= 0"),
                     CheckConstraint("workflow_status IN ('pending','open','validated','blocked','skipped')"))
    milestone_id: Mapped[str] = mapped_column(ForeignKey("milestones.id"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    workflow_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TaskPlan(Base):
    __tablename__ = "project_task_plans"
    __table_args__ = (CheckConstraint("planned_hours >= 0 AND planned_hours <= 1000000"),
                     CheckConstraint("priority IN ('low','normal','high','urgent')"),
                     CheckConstraint("parent_task_id IS NULL OR parent_task_id != task_id"),
                     UniqueConstraint("project_id", "template_id", "template_key"),
                     CheckConstraint("(template_id IS NULL AND template_key IS NULL) OR "
                                     "(template_id IS NOT NULL AND template_key IS NOT NULL)"))
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    parent_task_id: Mapped[str | None] = mapped_column(ForeignKey("tasks.id"), nullable=True, index=True)
    milestone_id: Mapped[str | None] = mapped_column(ForeignKey("milestones.id"), nullable=True)
    responsible_id: Mapped[str | None] = mapped_column(ForeignKey("project_people.id"), nullable=True)
    template_id: Mapped[str | None] = mapped_column(ForeignKey("project_planning_templates.id"), nullable=True)
    template_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    start_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    end_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    planned_hours: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    design: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    manufacturing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PlanningBaseline(Base):
    __tablename__ = "project_planning_baselines"
    __table_args__ = (CheckConstraint("kind IN ('initial','contractual','review','amendment')"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    planning_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningChange(Base):
    __tablename__ = "project_planning_changes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), nullable=False, index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_id: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    previous: Mapped[dict] = mapped_column(JSON, nullable=False)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


PLANNING_TABLES = tuple(model.__table__ for model in (
    PlanningTemplate, PlanningTemplateVersion, ProjectPlanningState, MilestonePlan, TaskPlan, PlanningBaseline, PlanningChange))
IMMUTABLE_TABLES = tuple(model.__tablename__ for model in (PlanningTemplateVersion, PlanningBaseline, PlanningChange))


# ---------------------------------------------------------------------------
# Métadonnées Gantt (GAN-B03) : graphe, calendriers, ressources et identité
# d'échange. Elles ne remplacent aucune table métier et ne renomment rien :
# TaskPlan garde les dates saisies, ces tables ajoutent ce que le calcul exige.
#
# Les clés composites ne sont pas décoratives : une arête ne peut lier que deux
# tâches de son propre projet, un parent ne peut venir que du même projet, et
# supprimer un calendrier ou une ressource encore référencés échoue au lieu de
# laisser un trou.
# ---------------------------------------------------------------------------


class PlanningCalendar(Base):
    """Semaine type et jours fériés d'un projet.

    week est un objet de sept booléens (lundi d'abord, true = travaillé),
    holidays une liste de dates civiles ISO. La forme est celle du contrat de
    calcul (GAN-B02), pour qu'un calendrier se projette sans transformation.
    """

    __tablename__ = "project_planning_calendars"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_planning_calendar_name"),
        CheckConstraint("length(week) > 2", name="ck_planning_calendar_week"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Standard")
    week: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    holidays: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningTaskDetail(Base):
    """Ce que TaskPlan ne porte pas : parent Gantt, contrainte, calendrier, ordre.

    Une ligne par tâche planifiée. La clé est la tâche métier elle-même, sans
    doublon possible. Le parent est une clé composite (project_id, task_id) :
    un parent d'un autre projet est refusé par la base.
    """

    __tablename__ = "project_planning_task_details"
    __table_args__ = (
        UniqueConstraint("project_id", "task_id", name="uq_planning_task_detail_project"),
        ForeignKeyConstraint(["project_id", "parent_task_id"],
                             ["project_planning_task_details.project_id",
                              "project_planning_task_details.task_id"],
                             name="fk_planning_task_detail_parent",
                             ondelete="CASCADE"),
        CheckConstraint("constraint_code BETWEEN 0 AND 3",
                        name="ck_planning_detail_constraint"),
        CheckConstraint("start_date = '' OR length(start_date) = 10",
                        name="ck_planning_detail_start"),
        CheckConstraint("end_date = '' OR length(end_date) = 10",
                        name="ck_planning_detail_end"),
        CheckConstraint("actual_start = '' OR length(actual_start) = 10",
                        name="ck_planning_detail_actual_start"),
        CheckConstraint("actual_end = '' OR length(actual_end) = 10",
                        name="ck_planning_detail_actual_end"),
    )
    task_id: Mapped[str] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_task_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    calendar_id: Mapped[str | None] = mapped_column(
        ForeignKey("project_planning_calendars.id", ondelete="RESTRICT"), nullable=True,
        index=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    constraint_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    constraint_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    start_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    end_date: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    actual_start: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    actual_end: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    custom_properties: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    origin: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningTaskEdge(Base):
    """Arête du graphe : quatre types, décalage signé, fermeté forte ou souple."""

    __tablename__ = "project_planning_task_edges"
    __table_args__ = (
        UniqueConstraint("project_id", "predecessor_task_id", "successor_task_id",
                         name="uq_planning_edge"),
        ForeignKeyConstraint(["project_id", "predecessor_task_id"],
                             ["project_planning_task_details.project_id",
                              "project_planning_task_details.task_id"],
                             name="fk_planning_edge_predecessor", ondelete="CASCADE"),
        ForeignKeyConstraint(["project_id", "successor_task_id"],
                             ["project_planning_task_details.project_id",
                              "project_planning_task_details.task_id"],
                             name="fk_planning_edge_successor", ondelete="CASCADE"),
        CheckConstraint("link_type BETWEEN 1 AND 4", name="ck_planning_edge_type"),
        CheckConstraint("hardness IN ('forte', 'souple')", name="ck_planning_edge_hardness"),
        CheckConstraint("predecessor_task_id <> successor_task_id",
                        name="ck_planning_edge_not_self"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    predecessor_task_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    successor_task_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    link_type: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    lag_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hardness: Mapped[str] = mapped_column(String(8), nullable=False, default="forte")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningMilestoneEdge(Base):
    """Relation Gantt dont au moins une extrémité est un jalon métier."""

    __tablename__ = "project_planning_milestone_edges"
    __table_args__ = (
        UniqueConstraint("project_id", "predecessor_id", "successor_id"),
        CheckConstraint("predecessor_id <> successor_id"),
        CheckConstraint("link_type BETWEEN 1 AND 4"),
        CheckConstraint("hardness IN ('forte', 'souple')"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    predecessor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    successor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    link_type: Mapped[int] = mapped_column(Integer, nullable=False)
    lag_days: Mapped[int] = mapped_column(Integer, nullable=False)
    hardness: Mapped[str] = mapped_column(String(8), nullable=False)


class PlanningMilestoneParent(Base):
    """Groupe parent d’un jalon, avec rattachement limité au projet."""

    __tablename__ = "project_planning_milestone_parents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["project_id", "parent_task_id"],
            ["project_planning_task_details.project_id", "project_planning_task_details.task_id"],
            name="fk_planning_milestone_parent",
            ondelete="CASCADE",
        ),
    )
    milestone_id: Mapped[str] = mapped_column(
        ForeignKey("milestones.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    parent_task_id: Mapped[str] = mapped_column(String(36), nullable=False)


class PlanningResource(Base):
    __tablename__ = "project_planning_resources"
    __table_args__ = (UniqueConstraint("project_id", "name",
                                       name="uq_planning_resource_name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contacts: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    rates: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict, server_default="{}")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningAllocation(Base):
    """Affectation d'une ressource à une tâche, en pourcentage de charge."""

    __tablename__ = "project_planning_allocations"
    __table_args__ = (
        UniqueConstraint("task_id", "resource_id", name="uq_planning_allocation"),
        ForeignKeyConstraint(["project_id", "task_id"],
                             ["project_planning_task_details.project_id",
                              "project_planning_task_details.task_id"],
                             name="fk_planning_allocation_task", ondelete="CASCADE"),
        CheckConstraint("load_percent >= 0", name="ck_planning_allocation_load"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    resource_id: Mapped[str] = mapped_column(
        ForeignKey("project_planning_resources.id", ondelete="RESTRICT"), nullable=False,
        index=True)
    role: Mapped[str | None] = mapped_column(String(120), nullable=True)
    load_percent: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    responsible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningAbsence(Base):
    __tablename__ = "project_planning_absences"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_planning_absence_order"),
        CheckConstraint("length(start_date) = 10 AND length(end_date) = 10",
                        name="ck_planning_absence_dates"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    resource_id: Mapped[str] = mapped_column(
        ForeignKey("project_planning_resources.id", ondelete="CASCADE"), nullable=False,
        index=True)
    start_date: Mapped[str] = mapped_column(String(10), nullable=False)
    end_date: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


class PlanningExchangeIdentity(Base):
    """Correspondance entre un objet Kiara et son identifiant dans un autre outil.

    Deux unicitées : un même identifiant externe ne peut désigner deux objets du
    projet, et un objet ne peut avoir qu'une identité par schéma. Un schéma est
    un nom d'outil ou de format, jamais un chemin de fichier.
    """

    __tablename__ = "project_planning_exchange_identities"
    __table_args__ = (
        UniqueConstraint("project_id", "scheme", "external_id",
                         name="uq_planning_exchange_external"),
        UniqueConstraint("project_id", "entity_kind", "entity_id", "scheme",
                         name="uq_planning_exchange_entity"),
        CheckConstraint("entity_kind IN ('task', 'milestone', 'resource', 'calendar', 'project')",
                        name="ck_planning_exchange_kind"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_kind: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    scheme: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=now)


GANTT_MODELS = (PlanningCalendar, PlanningTaskDetail, PlanningTaskEdge, PlanningResource,
                PlanningAllocation, PlanningAbsence, PlanningExchangeIdentity, PlanningMilestoneEdge,
                PlanningMilestoneParent)
#: Tables Gantt de GAN-B03. Volontairement hors de PLANNING_TABLES : l'installateur
#: L2 existant reste à sept tables, et GAN-B04 installe celles-ci avec sa propre
#: validation et sa propre sauvegarde.
GANTT_TABLES = tuple(model.__table__ for model in GANTT_MODELS)
