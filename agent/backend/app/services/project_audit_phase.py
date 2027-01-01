"""Identify the audit phase of a project, without storage or project writes.

Only the tags carried by active, in-progress tasks are signals. Project
milestones, their workflow codes and their dates are never read: without an
explicit active tag the phase stays unknown.
"""
from __future__ import annotations

import re
import unicodedata

PHASE_LABELS = {
    "kickoff": "Lancement",
    "studies": "Études",
    "procurement": "Approvisionnement",
    "manufacturing": "Fabrication",
    "testing": "Essais",
    "installation": "Installation",
    "acceptance": "Réception",
    "closure": "Clôture",
    "unknown": "Phase inconnue",
}

ACTIVE_TAGS = ("studies", "manufacturing")


def normalized(value) -> str:
    """Casefold, strip accents and punctuation, collapse spaces."""
    if not isinstance(value, str):
        return ""
    plain = "".join(
        char for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def _result(phase, basis):
    return {
        "id": phase,
        "label": PHASE_LABELS[phase],
        "basis": basis,
        "milestone_ids": [],
    }


def identify(milestones, active_tags):
    """Return {id, label, basis, milestone_ids} from active task tags only.

    ``milestones`` is accepted for call compatibility and deliberately ignored:
    no project milestone is read to estimate the phase. ``active_tags`` holds
    the ids ("studies", "manufacturing") carried by in-progress tasks.
    """
    tags = {
        str(tag).strip().casefold()
        for tag in (active_tags or ())
        if isinstance(tag, str)
    }
    known = [tag for tag in ACTIVE_TAGS if tag in tags]
    if len(known) == 1:
        return _result(known[0], "active_tag")
    return _result("unknown", "unknown")
