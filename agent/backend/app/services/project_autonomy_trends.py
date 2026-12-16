"""Business trends from comparable, versioned weekly audit observations."""

from collections import defaultdict
from datetime import date
from math import ceil, isfinite

WEEKS = 4
MAX_RISKS = 8


def _days(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _known(values):
    return all(type(value) in (float, int) and isfinite(value) for value in values)


def _rising(values):
    return all(left < right for left, right in zip(values, values[1:]))


def _format(number):
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _risk(points, identity, label, detail, values, *, level="warning", horizon=None):
    return {"id": identity, "label": label, "detail": detail, "level": level, "horizon_weeks": horizon,
            "points": [{"week": point["week"], "revision": point["revision"], "value": value}
                       for point, value in zip(points, values, strict=True)]}


def _hour_risks(points, business, limits):
    hours = [(note.get("hours") or {}) for note in business]
    budgets = [row.get("budget") for row in hours]
    forecasts = [row.get("forecast") for row in hours]
    remaining = [row.get("remaining") for row in hours]
    dates = [_days(row.get("source_date")) for row in hours]
    if (not _known(budgets + forecasts + remaining) or not all(dates)
            or not _rising(dates) or len(set(budgets)) != 1
            or any(row.get("source_status") not in {"current", "empty"} for row in hours)):
        limits.append("Il faut un budget stable, des pointages à jour et un reste à faire déclaré sur les quatre semaines.")
        return []
    risks = []
    budget = budgets[0]
    if _rising(forecasts):
        slope = (forecasts[-1] - forecasts[0]) / (WEEKS - 1)
        gap = budget - forecasts[-1]
        horizon = max(0, ceil(gap / slope))
        detail = (f"La prévision passe de {_format(forecasts[0])} à {_format(forecasts[-1])} h pour "
                  f"un budget de {_format(budget)} h. Hausse moyenne de {_format(slope)} h par semaine.")
        risks.append(_risk(points, "budget-overrun-projection", "Dépassement d’heures projeté", detail, forecasts,
                           level="critical" if horizon <= WEEKS else "warning", horizon=horizon))
    if _rising(remaining):
        risks.append(_risk(points, "remaining-hours-rise", "Reste à faire en hausse",
                           f"Le reste à faire déclaré passe de {_format(remaining[0])} à {_format(remaining[-1])} h.",
                           remaining))
    return risks


def _planning_risks(points, business, limits):
    tasks = defaultdict(list)
    for note in business:
        plan = note.get("planning") or {}
        for row in plan.get("lines", ()):
            tasks[row["task_id"]].append(row)
    if not tasks or any(len(rows) < WEEKS for rows in tasks.values()):
        limits.append("Certaines tâches n’ont pas quatre dates ou marges comparables.")
    risks = []
    for identity, rows in sorted(tasks.items()):
        if len(rows) != WEEKS:
            continue
        label = rows[-1]["title"]
        ends = [_days(row.get("calculated_end")) for row in rows]
        margin = [row.get("total_margin_days") for row in rows]
        if all(ends) and _rising(ends):
            slip = (ends[-1] - ends[0]).days
            risks.append(_risk(points, f"task-slip:{identity}", "Report répété d’une tâche",
                               f"« {label} » a été repoussée de {slip} jours en quatre semaines.",
                               [day.isoformat() for day in ends], level="critical" if slip >= 14 else "warning"))
        if _known(margin) and _rising(list(reversed(margin))):
            risks.append(_risk(points, f"margin-drop:{identity}", "Marge de tâche en baisse",
                               f"La marge totale de « {label} » passe de {margin[0]:g} à {margin[-1]:g} jours ouvrés.",
                               margin, level="critical" if margin[-1] <= 0 else "warning"))
    return risks


def _supplier_risks(points, business):
    suppliers = defaultdict(list)
    for note in business:
        flow = (note.get("flows") or {}).get("achats") or {}
        if flow.get("status") != "current" or not flow.get("complete") or note.get("limited"):
            continue
        for row in note.get("checks", ()):
            if row["id"] == "audit-supplier-delay" and row.get("object_id") and row.get("due_date"):
                suppliers[row["object_id"]].append(row)
    risks = []
    for identity, rows in suppliers.items():
        if len(rows) != WEEKS or any(row.get("attributed_exchange") is not False for row in rows):
            continue
        values = [row["due_date"] for row in rows]
        detail = ("La réception en retard revient dans quatre bilans. "
                  "Aucun des échanges examinés ne mentionne la commande." if all(row.get("exchanges_examined") for row in rows)
                  else "La réception en retard revient dans quatre bilans. La couverture des échanges reste insuffisante.")
        risks.append(_risk(points, f"supplier-deadline:{identity}", "Réception fournisseur à vérifier",
                           detail, values, level="warning", horizon=0))
    return risks


def analyse(points):
    """Report only trends with four consecutive observations of the same scope."""
    window = {_days(point["week"]): point for point in points}
    dates = sorted(day for day in window if day is not None)
    if dates:
        first = len(dates) - 1
        while first and (dates[first] - dates[first - 1]).days == 7:
            first -= 1
        dates = dates[first:][-WEEKS:]
    points = [window[day] for day in dates]
    if len(points) < WEEKS:
        return {"weeks": len(points), "risks": [], "limits": ["Série hebdomadaire incomplète."]}
    business = [point["note"].get("business_audit") or {} for point in points]
    scopes = {((audit.get("phase") or {}).get("id"), tuple(sorted(point["note"].get("families", ()))))
              for point, audit in zip(points, business, strict=True)}
    if len(scopes) != 1 or next(iter(scopes))[0] in {None, "unknown"}:
        return {"weeks": len(points), "risks": [], "limits": ["Le périmètre des quatre bilans a changé."]}
    limits = []
    risks = _hour_risks(points, business, limits) + _planning_risks(points, business, limits)
    risks.extend(_supplier_risks(points, business))
    risks.sort(key=lambda row: (row["level"] != "critical",
                                row["horizon_weeks"] if row["horizon_weeks"] is not None else float("inf"), row["id"]))
    if len(risks) > MAX_RISKS:
        limits.append("Seuls les risques prioritaires sont affichés.")
    return {"weeks": len(points), "risks": risks[:MAX_RISKS], "limits": limits}
