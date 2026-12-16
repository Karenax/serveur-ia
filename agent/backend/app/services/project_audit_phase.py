"""Identify the audit phase of a project, without storage or project writes.

Only open or blocked milestones are signals. Planned or hypothetical dates are
never read: a future date does not make a phase current. Canonical workflow
codes take precedence over title aliases, which take precedence over the tags
of active tasks.
"""
from __future__ import annotations

import re
import unicodedata

SIGNAL_STATUSES = frozenset({"open", "blocked"})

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

# PROJECT_WORKFLOW codes. remise_offre belongs to the commercial start of the
# project, before the order is received.
CANONICAL_PHASES = {
    "reception": "kickoff",
    "remise_offre": "kickoff",
    "recp_commande": "kickoff",
    "rlp": "kickoff",
    "kom": "kickoff",
    "pdr": "studies",
    "cdr": "studies",
    "fdr": "studies",
    "go_fabrication": "manufacturing",
    "reception_ciss": "testing",
    "livraison": "installation",
    "mise_en_service": "installation",
    "validation_client": "acceptance",
    "cloture": "closure",
}

# Exact normalized title/code aliases, including the historical milestone
# titles kept authoritative for projects created before the shared workflow.
PHASE_ALIASES = {
    "kickoff": (
        "reception", "reception projet", "reception initiale",
        "remise offre", "remise des offres", "remise de offre", "remise de l offre",
        "kick off", "kickoff", "lancement du projet",
        "kick off meeting", "kickoff meeting",
        "reception commande", "reception de commande", "reception de la commande",
        "accuse reception commande", "commande recue", "rlp", "kom", "lancement",
    ),
    "procurement": (
        "approvisionnement", "approvisionnements", "achat", "achats",
    ),
    "studies": (
        "pdr", "cdr", "fdr",
        "preliminary design review", "critical design review", "final design review",
        "etudes", "etude", "fin des etudes", "fin etudes",
        "revue de conception", "design review", "validation du cdc", "validation cdc",
    ),
    "manufacturing": ("go fabrication", "go fab", "fabrication", "lancement fabrication"),
    "testing": (
        "reception ciss", "ciss", "essais", "essai", "test", "tests",
        "fat", "factory acceptance test", "recette usine",
        "sat", "site acceptance test", "recette site",
    ),
    "installation": (
        "livraison", "delivery", "livree", "livre",
        "mise en service", "mise en route", "installation",
    ),
    "acceptance": (
        "validation client", "validation du client", "recette client",
        "reception client", "reception du client",
        "reception definitive", "reception finale", "final acceptance",
    ),
    "closure": ("cloture", "cloture projet", "cloture du projet", "cloture finale"),
}

ACTIVE_TAGS = ("studies", "manufacturing")

_ALIAS_LOOKUP = {
    _alias: phase for phase, aliases in PHASE_ALIASES.items() for _alias in aliases
}


def normalized(value) -> str:
    """Casefold, strip accents and punctuation, collapse spaces."""
    if not isinstance(value, str):
        return ""
    plain = "".join(
        char for char in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def _row_phase(row):
    """Return (phase, basis) for one milestone, or (None, None)."""
    if not isinstance(row, dict):
        return None, None
    code = row.get("code")
    canonical = CANONICAL_PHASES.get(normalized(code).replace(" ", "_"))
    if canonical is not None:
        return canonical, "canonical_code"
    for value in (code, row.get("title")):
        alias = _ALIAS_LOOKUP.get(normalized(value))
        if alias is not None:
            return alias, "alias"
    return None, None


def _signal(row) -> bool:
    return isinstance(row, dict) and row.get("workflow_status") in SIGNAL_STATUSES


def _result(phase, basis, milestone_ids):
    return {
        "id": phase,
        "label": PHASE_LABELS[phase],
        "basis": basis,
        "milestone_ids": milestone_ids,
    }


def declared(value):
    """Recognize an explicit phase answer, without extracting one from arbitrary prose."""
    answer = normalized(value)
    for prefix in ("nous sommes en ", "on est en ", "le projet est en ", "en phase de ", "en phase ", "en "):
        if answer.startswith(prefix):
            answer = answer.removeprefix(prefix)
            break
    phase = next((key for key, label in PHASE_LABELS.items() if key != "unknown" and normalized(label) == answer),
                 _ALIAS_LOOKUP.get(answer))
    return _result(phase, "declaration", []) if phase else None


def _ids(rows):
    seen, result = set(), []
    for row in rows:
        identity = row.get("id")
        if identity not in seen:
            seen.add(identity)
            result.append(identity)
    return result


def identify(milestones, active_tags):
    """Return {id, label, basis, milestone_ids} for the current audit phase.

    ``milestones`` is a list of dicts with id/code/title/workflow_status.
    ``active_tags`` holds the ids ("studies", "manufacturing") of tags carried
    by active, in-progress tasks. Dates are deliberately ignored.
    """
    canonical, aliased = {}, {}
    for row in milestones or ():
        if not _signal(row):
            continue
        phase, basis = _row_phase(row)
        if phase is None:
            continue
        group = canonical if basis == "canonical_code" else aliased
        group.setdefault(phase, []).append(row)

    for group, basis in ((canonical, "canonical_code"), (aliased, "alias")):
        if not group:
            continue
        rows = [row for phase_rows in group.values() for row in phase_rows]
        if len(group) > 1:
            return _result("unknown", "conflicting_milestones", _ids(rows))
        phase = next(iter(group))
        return _result(phase, basis, _ids(group[phase]))

    tags = {
        str(tag).strip().casefold()
        for tag in (active_tags or ())
        if isinstance(tag, str)
    }
    known = [tag for tag in ACTIVE_TAGS if tag in tags]
    if len(known) == 1:
        return _result(known[0], "active_tag", [])
    return _result("unknown", "unknown", [])
