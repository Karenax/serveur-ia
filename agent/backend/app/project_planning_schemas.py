"""Bounded L2 commands; privileges and monetary fields are never caller inputs."""
from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from .project_identity_schemas import RevisionCommand
from .schemas import DomainInput, IsoDate
from .services.project_planning_rules import TemplateDefinition

PlanningTaskStatus = Literal["todo", "assigned", "in_progress", "blocked", "done", "cancelled"]


class PlanningTemplateCreate(DomainInput):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    typology_id: str | None = Field(default=None, min_length=1, max_length=36)
    definition: TemplateDefinition


class PlanningTemplatePatch(RevisionCommand):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    typology_id: str | None = Field(default=None, min_length=1, max_length=36)
    active: bool | None = None

    @model_validator(mode="after")
    def no_null(self):
        if any(getattr(self, key) is None for key in self.model_fields_set - {"typology_id"}):
            raise ValueError("Le nom et l'état ne peuvent être nuls")
        return self


class PlanningTemplatePublish(RevisionCommand):
    definition: TemplateDefinition


class PlanningTemplatePreview(RevisionCommand):
    start_date: IsoDate = ""
    excluded_dates: list[IsoDate] = Field(default_factory=list, max_length=3660)
    milestone_mapping: dict[str, str] = Field(default_factory=dict, max_length=100)
    forecast_policy: Literal["preserve", "fill_empty", "replace"] = "fill_empty"
    update_tasks: bool = False

    @model_validator(mode="after")
    def valid_mappings(self):
        if any(not value or len(value) > 36 for value in self.milestone_mapping.values()):
            raise ValueError("Identifiant de jalon invalide")
        if any(not value for value in self.excluded_dates) or len(set(self.excluded_dates)) != len(self.excluded_dates):
            raise ValueError("Exclusions de calendrier vides ou dupliquées")
        return self


class PlanningTemplateApply(PlanningTemplatePreview):
    expected_preview_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class GanttProjectMilestone(DomainInput):
    title: str = Field(min_length=1, max_length=255)
    forecast_date: IsoDate = Field(min_length=10)


class GanttProjectPreview(DomainInput):
    filename: str = Field(min_length=1, max_length=255)
    start_date: IsoDate = Field(min_length=10)
    planned_end_date: IsoDate = Field(min_length=10)
    milestones: list[GanttProjectMilestone] = Field(max_length=1000)

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.planned_end_date < self.start_date:
            raise ValueError("La fin du planning précède son début")
        return self


class GanttProjectApply(GanttProjectPreview):
    expected_revision: int = Field(ge=0)
    expected_identity_revision: int = Field(ge=0)
    include_project_dates: bool
    selected_milestones: list[int] = Field(max_length=1000)


class MilestonePlanningPatch(RevisionCommand):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    position: int | None = Field(default=None, ge=0, le=100000)
    workflow_status: Literal["pending", "open", "validated", "blocked", "skipped"] | None = None
    comment: str | None = Field(default=None, max_length=20000)
    active: bool | None = None
    contractual_date: IsoDate | None = None
    forecast_date: IsoDate | None = None
    actual_date: IsoDate | None = None

    @model_validator(mode="after")
    def no_null(self):
        for key in self.model_fields_set - {"code", "position", "expected_revision"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} ne peut être nul")
        return self


class TaskPlanningPatch(RevisionCommand):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    status: PlanningTaskStatus | None = None
    parent_task_id: str | None = Field(default=None, min_length=1, max_length=36)
    milestone_id: str | None = Field(default=None, min_length=1, max_length=36)
    responsible_id: str | None = Field(default=None, min_length=1, max_length=36)
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    start_date: IsoDate | None = None
    end_date: IsoDate | None = None
    planned_hours: FiniteFloat | None = Field(default=None, ge=0, le=1000000)
    design: bool | None = None
    manufacturing: bool | None = None
    comment: str | None = Field(default=None, max_length=20000)
    active: bool | None = None

    @model_validator(mode="after")
    def no_null(self):
        for key in self.model_fields_set - {"parent_task_id", "milestone_id", "responsible_id", "expected_revision"}:
            if getattr(self, key) is None:
                raise ValueError(f"{key} ne peut être nul")
        return self


class TaskPlanningCreate(TaskPlanningPatch):
    title: str = Field(min_length=1, max_length=255)


class BaselineMetadataPatch(RevisionCommand):
    label: str | None = Field(default=None, min_length=1, max_length=255)
    comment: str | None = Field(default=None, max_length=20000)
    active: bool | None = None

    @model_validator(mode="after")
    def no_null(self):
        if any(getattr(self, key) is None for key in self.model_fields_set - {"expected_revision"}):
            raise ValueError("Les métadonnées de référence ne peuvent être nulles")
        if self.label is not None and not self.label.strip():
            raise ValueError("Le nom de référence est requis")
        return self


# ---------------------------------------------------------------------------
# Commandes du moteur Gantt (GAN-B06). Chaque commande porte sa révision
# attendue, un identifiant de demande et, pour l'application, le condensat de
# l'aperçu et la version du moteur qui l'a produit. Une commande n'accepte
# jamais de champ inconnu : DomainInput interdit les extras.
# ---------------------------------------------------------------------------

Weekday = Literal["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
GanttPriority = Literal["basse", "normale", "haute", "urgente"]
GanttLinkType = Literal[1, 2, 3, 4]
GanttHardness = Literal["forte", "souple"]
GanttConstraintCode = Literal[0, 1, 2, 3]


class GanttCommand(DomainInput):
    """Socle commun : la révision attendue et la demande traçable."""

    expected_revision: int = Field(ge=0)
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")


class GanttPreviewed(GanttCommand):
    """Application d'un aperçu : le condensat et la version engagent l'appelant."""

    expected_preview_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    engine_version: str = Field(min_length=1, max_length=32)


class GanttWeek(DomainInput):
    lundi: bool = True
    mardi: bool = True
    mercredi: bool = True
    jeudi: bool = True
    vendredi: bool = True
    samedi: bool = False
    dimanche: bool = False


class GanttTaskCreate(GanttCommand):
    title: str = Field(min_length=1, max_length=255)
    parent_task_id: str | None = Field(default=None, min_length=1, max_length=36)
    duration_days: int = Field(default=1, ge=0, le=10000)
    start_date: IsoDate | None = None
    constraint_code: GanttConstraintCode | None = None
    constraint_date: IsoDate | None = None
    priority: GanttPriority = "normale"
    responsible_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def constraint_complete(self):
        if (self.constraint_code is None) != (self.constraint_date is None):
            raise ValueError("Une contrainte exige son code et sa date")
        return self


class GanttTaskCreateApply(GanttTaskCreate, GanttPreviewed):
    pass


class GanttTaskPatch(GanttCommand):
    task_id: str = Field(min_length=1, max_length=36)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    duration_days: int | None = Field(default=None, ge=0, le=10000)
    start_date: IsoDate | None = None
    parent_task_id: str | None = Field(default=None, min_length=1, max_length=36)
    constraint_code: GanttConstraintCode | None = None
    constraint_date: IsoDate | None = None
    priority: GanttPriority | None = None
    responsible_id: str | None = Field(default=None, min_length=1, max_length=36)

    @model_validator(mode="after")
    def au_moins_un_champ(self):
        if not self.model_fields_set - {"expected_revision", "request_id", "task_id"}:
            raise ValueError("Aucun champ à modifier")
        return self


class GanttTaskPatchApply(GanttTaskPatch, GanttPreviewed):
    pass


class GanttTaskMove(GanttCommand):
    task_id: str = Field(min_length=1, max_length=36)
    parent_task_id: str | None = Field(default=None, max_length=36)
    order_index: int = Field(ge=0, le=100000)


class GanttTaskMoveApply(GanttTaskMove, GanttPreviewed):
    pass


class GanttAbsence(DomainInput):
    """Indisponibilité d'une ressource, bornes incluses."""

    debut: IsoDate
    fin: IsoDate


class GanttResourceCommand(GanttCommand):
    action: Literal["creer", "modifier", "supprimer"]
    resource_id: str | None = Field(default=None, min_length=1, max_length=36)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, max_length=120)
    contacts: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    active: bool | None = None
    #: Taux par profil, en unité monétaire du projet. Absent = inchangé.
    rates: dict[str, float] | None = None
    #: Indisponibilités. Absent = inchangées ; liste vide = toutes retirées.
    absences: list[GanttAbsence] | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def coherent(self):
        if self.action == "creer" and not self.name:
            raise ValueError("Une ressource créée a un nom")
        if self.action in ("modifier", "supprimer") and not self.resource_id:
            raise ValueError("Modifier ou supprimer exige une ressource")
        for absence in self.absences or ():
            if absence.fin < absence.debut:
                raise ValueError("Une indisponibilité se termine avant de commencer")
        for profil, valeur in (self.rates or {}).items():
            if not profil or valeur < 0:
                raise ValueError("Un taux de ressource est un nombre positif nommé")
        return self


class GanttResourceApply(GanttResourceCommand, GanttPreviewed):
    pass


class GanttAllocationCommand(GanttCommand):
    action: Literal["creer", "modifier", "supprimer"]
    task_id: str = Field(min_length=1, max_length=36)
    resource_id: str = Field(min_length=1, max_length=36)
    load_percent: float = Field(default=100.0, ge=0, le=1000)
    responsible: bool = False
    role: str | None = Field(default=None, max_length=120)


class GanttAllocationApply(GanttAllocationCommand, GanttPreviewed):
    pass


class GanttLinkCommand(GanttCommand):
    action: Literal["creer", "supprimer"]
    predecessor_task_id: str = Field(min_length=1, max_length=36)
    successor_task_id: str = Field(min_length=1, max_length=36)
    link_type: GanttLinkType = 2
    lag_days: int = Field(default=0, ge=-3650, le=3650)
    hardness: GanttHardness = "forte"

    @model_validator(mode="after")
    def pas_de_boucle(self):
        if self.predecessor_task_id == self.successor_task_id:
            raise ValueError("Un lien relie deux tâches différentes")
        return self


class GanttLinkApply(GanttLinkCommand, GanttPreviewed):
    pass


class GanttCalendarCommand(GanttCommand):
    action: Literal["creer", "modifier", "supprimer"]
    calendar_id: str | None = Field(default=None, min_length=1, max_length=36)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    week: GanttWeek | None = None
    holidays: list[IsoDate] | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def coherent(self):
        if self.action == "creer" and not self.name:
            raise ValueError("Un calendrier créé a un nom")
        if self.action == "supprimer" and not self.calendar_id:
            raise ValueError("Supprimer exige un calendrier")
        return self


class GanttCalendarApply(GanttCalendarCommand, GanttPreviewed):
    pass


class GanttImportCommand(GanttCommand):
    format: Literal["gan"]
    filename: str = Field(min_length=1, max_length=255)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    include_calendar: bool = True
    include_resources: bool = True


class GanttImportApply(GanttImportCommand, GanttPreviewed):
    pass


class GanttCancelCommand(GanttCommand):
    target_request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")
    reason: str = Field(min_length=1, max_length=255)


class GanttCancelApply(GanttCancelCommand, GanttPreviewed):
    pass


class GanttAlert(DomainInput):
    code: str = Field(min_length=1, max_length=64)
    gravite: Literal["bloquant", "avertissement"]
    chemin: str = Field(min_length=1, max_length=255)
    message: str = Field(min_length=1, max_length=500)


class GanttCauseJalon(DomainInput):
    cause: str = Field(min_length=1, max_length=64)
    reference: str | None = None
    message: str = Field(min_length=1, max_length=500)


class GanttPreviewResponse(DomainInput):
    revision: int = Field(ge=0)
    engine_version: str = Field(min_length=1, max_length=32)
    preview_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    alertes: list[GanttAlert] = Field(default_factory=list, max_length=500)
    taches_impactees: list[str] = Field(default_factory=list, max_length=2000)


class GanttApplyResponse(DomainInput):
    revision: int = Field(ge=0)
    engine_version: str = Field(min_length=1, max_length=32)
    changes: int = Field(ge=0)
    request_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{7,63}$")
