"""Separate informative observations from the few questions worth asking.

A *constat* states what was observed: its dates, the measured gap and the known
cause. It stays in the analysis and is never turned into an automatic question,
a reminder or an approval proposal.

A *question* is reserved for a concrete value or contradiction that only the
project owner can settle, and that the application cannot derive from the
project records.
"""

TARGET_FAMILY = {"jalons": "planning", "pilotage": "planning",
                 "temps": "operations", "documents": "documents"}

# Concrete unknowns and contradictions: the only identifiers that may become a
# durable question. Nothing else is asked, reminded or proposed automatically.
QUESTION_IDS = frozenset({"missing-remaining", "audit-document-conflict"})

# Observations reported as constats in the analysis, with their dates, gap and
# known cause. Grouped identifiers keep the shared diagnostic prefix.
CONSTAT_IDS = frozenset({
    "audit-critical-owner",
    "audit-customer-delay",
    "audit-deliverable-gate",
    "audit-document-conflict-withdrawn",
    "audit-finance-coverage",
    "audit-gantt-delay",
    "audit-gate-evidence",
    "audit-gates-unavailable",
    "audit-hours-overrun",
    "audit-invalid-gantt",
    "audit-kickoff-review",
    "audit-kickoff-scope",
    "audit-open-reserve",
    "audit-requirement",
    "audit-supplier-delay",
    "deadline-at-risk",
    "missing-milestone",
    "missing-milestone-date",
    "no-primary-evidence",
    "open-blockers",
    "time-freshness",
    "unassigned-tasks",
})
CONSTAT_PREFIXES = ("audit-gantt-prerequisite-",)

# Identifiers that may still be persisted by an older release and must never be
# asked again, even though they were once automatic questions.
OBSOLETE_IDS = frozenset(CONSTAT_IDS | {"audit-phase-unknown"})


def is_question(identifier):
    return isinstance(identifier, str) and identifier in QUESTION_IDS


def is_constat(identifier):
    return isinstance(identifier, str) and (
        identifier in CONSTAT_IDS or identifier.startswith(CONSTAT_PREFIXES))


def is_obsolete(identifier):
    """An old automatic question that is now only an informative constat."""
    return is_constat(identifier) or identifier == "audit-phase-unknown"


def dedupe(items):
    """One item per concrete point: identifier and target object."""
    seen, result = set(), []
    for item in items:
        key = (item.get("id"), item.get("object_id"))
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result
