"""Reproducible, reader-safe alternatives bound to one Gantt snapshot."""

from datetime import date

from sqlalchemy import select

from ..models import Task
from .gantt import critical_path, legacy, resource_load, scheduler, simulation
from .gantt.calendar import CalendrierTravail, decaler
from .gantt.domain import ContratInvalide
from .project_autonomy_inputs import digest

LABELS = {"delay": "Reporter de cinq jours ouvrés", "reinforce": "Partager la charge avec un renfort",
          "reassign": "Réaffecter la charge"}
NO_PLAN = "Aucune tâche ouverte et datée ne permet de simuler ces scénarios."
NO_RESOURCE = "Aucune ressource active de même rôle n’a la capacité nécessaire sur cette période."
MAX_TASKS = 200
MAX_RESOURCES = 40


def _unavailable(issue):
    return {"baseline": None, "options": [
        {"id": key, "label": title, "available": False, "reason": issue} for key, title in LABELS.items()]}


def _allocation(task, resource, action, **fields):
    return {"type": "affectation", "valeurs": {"action": action, "tache": task, "ressource": resource, **fields}}


def _recipient(snapshot, load, task, allocation, share):
    active = {row.cle: row for row in snapshot.ressources if row.active}
    original = active.get(allocation.ressource)
    if original is None:
        return None
    expected_role = allocation.role or original.role
    if not expected_role:
        return None
    occupied = {row.ressource for row in snapshot.affectations if row.tache == task.cle}
    original_days = load.par_ressource.get(original.cle)
    task_days = {day.jour for day in original_days.jours if task.cle in day.taches} if original_days else set()
    if not task_days:
        return None
    for candidate in sorted(active.values(), key=lambda row: (row.nom.casefold(), row.cle)):
        if candidate.cle in occupied or candidate.role != expected_role:
            continue
        workload = load.par_ressource.get(candidate.cle)
        if workload and sum(day.jour in task_days and day.capacite - day.charge + 1e-8 >= share / 100
                            for day in workload.jours) == len(task_days):
            return candidate
    return None


def _changes(snapshot, load, task, calendar, start):
    start_after = decaler(calendar, start, 5).isoformat()
    yield "delay", [{"type": "tache_modifier", "valeurs": {"cle": task.cle, "debut": start_after}}], None, None
    allocations = sorted((row for row in snapshot.affectations if row.tache == task.cle and row.charge > 0),
                         key=lambda row: (-row.charge, row.ressource))
    origin = allocations[0] if allocations else None
    for key in ("reinforce", "reassign"):
        if not origin:
            yield key, [], None, "La charge de la tâche n’est pas affectée dans le planning."
            continue
        share = round(origin.charge / 2, 4) if key == "reinforce" else origin.charge
        recipient = _recipient(snapshot, load, task, origin, share)
        if not recipient or not share:
            yield key, [], None, NO_RESOURCE
            continue
        first = (_allocation(task.cle, origin.ressource, "modifier", charge=origin.charge - share)
                 if key == "reinforce" else _allocation(task.cle, origin.ressource, "supprimer"))
        move = _allocation(task.cle, recipient.cle, "creer", charge=share, role=origin.role or recipient.role,
                           responsable=origin.responsable if key == "reassign" else False)
        yield key, [first, move], {"name": recipient.nom, "share_pct": share}, None


def compare(db, project_id, *, today, avoid=()):
    connection = db.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql("BEGIN")
    rows = db.execute(select(Task.id, Task.status, Task.due_date).where(Task.project_id == project_id)
                      .limit(MAX_TASKS + 1)).all()
    if len(rows) > MAX_TASKS:
        return _unavailable("Le planning dépasse la taille de comparaison automatique.")
    open_tasks = {row.id: row for row in rows if row.status in {"todo", "in_progress", "blocked"}}
    if not open_tasks:
        return _unavailable(NO_PLAN)
    try:
        snapshot = legacy.instantane_projet(db, project_id)
        if len(snapshot.taches) > MAX_TASKS or len(snapshot.ressources) > MAX_RESOURCES:
            return _unavailable("Le planning dépasse la taille de comparaison automatique.")
        initial = scheduler.calculer(snapshot)
        margins = critical_path.analyser(initial)
        calendar = CalendrierTravail.depuis_contrat(snapshot.calendrier)
        tasks = [task for task in snapshot.taches if task.cle in open_tasks and task.type == "tache"
                 and not task.debut_observe and not task.fin_observee
                 and open_tasks[task.cle].status != "in_progress" and task.cle in margins.marges
                 and initial.intervalles[task.cle].debut >= date.fromisoformat(today)]
        if not tasks:
            return _unavailable(NO_PLAN)
        task = min(tasks, key=lambda row: (margins.marges[row.cle].marge_totale,
                                           initial.intervalles[row.cle].debut, row.cle))
        load = resource_load.charges(initial)
    except ValueError:
        return _unavailable("Le planning actuel ne permet pas de calculer des variantes fiables.")
    def finish(plan):
        return max((slot.fin_affichee.isoformat() for slot in plan.intervalles.values() if slot.fin_affichee), default=None)

    base = {"revision": snapshot.revision, "sha256": digest(snapshot.vers_dict()), "task": task.nom,
            "task_end": initial.intervalles[task.cle].fin_affichee.isoformat(), "project_end": finish(initial),
            "due_date": open_tasks[task.cle].due_date or None, "margin_days": margins.marges[task.cle].marge_totale,
            "overload": load.total.depassement, "load": load.total.charge}
    options = []
    for key, operations, proposed, reason in _changes(snapshot, load, task, calendar, initial.intervalles[task.cle].debut):
        option = {"id": key, "label": LABELS[key], "available": False, "reason": reason, "avoided": key in avoid}
        options.append(option)
        if not operations:
            continue
        try:
            result = simulation.simuler(snapshot, operations)
            after = critical_path.analyser(result.plan)
            end = result.plan.intervalles[task.cle].fin_affichee.isoformat()
            workload = resource_load.charges(result.plan)
        except (ContratInvalide, KeyError):
            option["reason"] = "La variante est incompatible avec les contraintes du planning."
            continue
        if key == "delay" and end == base["task_end"]:
            option["reason"] = "Les contraintes en vigueur empêchent le report simulé."
            continue
        option.update(available=True, operations=operations, responsible=proposed,
                      task_end=end, project_end=finish(result.plan), margin_days=after.marges[task.cle].marge_totale,
                      load=workload.total.charge, overload=workload.total.depassement,
                      dependency_count=len(snapshot.liens),
                      assumption="Charge répartie à durée inchangée. Compétence à confirmer."
                      if proposed else "Les dépendances et le calendrier en vigueur sont conservés.",
                      sha256=digest([project_id, base["sha256"], key, result.condensat]))
    return {"baseline": base, "options": sorted(options, key=lambda option: option["avoided"])}


def public(comparison):
    return {**comparison, "options": [{key: value for key, value in option.items() if key != "operations"}
                                      for option in comparison["options"]]}
