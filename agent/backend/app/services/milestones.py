"""Project date primitives shared with the autonomy analysis.

The Projets milestone feature is retired: this module only keeps the date
normalisation, qualification and append-only history primitives that the
autonomy worker still reads on historical rows.
"""
import re
import unicodedata
from datetime import date

from ..models import MilestoneChange

DATE_FIELDS = ("contractual_date", "forecast_date", "actual_date")
ALIASES = {
    "Lancement du projet": ("kick off", "kickoff", "lancement du projet"),
    "Validation du CDC": ("validation du cdc", "validation cdc"),
    "Revue de conception": ("revue de conception", "design review"),
    "Fin des études": ("fin des etudes", "fin etudes"),
    "FAT": ("fat", "factory acceptance test", "recette usine"),
    "Livraison": ("livraison", "delivery", "livree", "livre"),
    "SAT": ("sat", "site acceptance test", "recette site"),
    "Réception définitive": ("reception definitive", "final acceptance"),
    "Réception": ("reception", "reception projet"),
    "Remise offre": ("remise offre", "remise de offre", "remise de l offre", "remise des offres"),
    "Réception commande": ("reception commande", "reception de commande", "reception de la commande",
                           "accuse reception commande", "commande recue"),
    "RLP": ("rlp",),
    "KOM": ("kom", "kick off meeting", "kickoff meeting"),
    "PDR": ("pdr", "preliminary design review"),
    "CDR": ("cdr", "critical design review"),
    "FDR": ("fdr", "final design review"),
    "Go fabrication": ("go fabrication", "go fab", "lancement fabrication"),
    "Réception CISS": ("reception ciss", "ciss"),
    "Mise en service": ("mise en service", "mise en route"),
    "Validation client": ("validation client", "validation du client", "recette client"),
    "Clôture": ("cloture", "cloture du projet", "cloture finale"),
}


# Historical display order, kept for the standalone Gantt engine which still
# reads legacy milestone rows of old projects.
LEGACY_MILESTONES = (
    "Lancement du projet", "Validation du CDC", "Revue de conception",
    "Fin des études", "FAT", "Livraison", "SAT", "Réception définitive",
)
WORKFLOW_MILESTONES = (
    "Réception", "Remise offre", "Réception commande", "RLP", "KOM", "PDR", "CDR", "FDR",
    "Go fabrication", "Réception CISS", "Livraison", "Mise en service", "Validation client", "Clôture",
)


def normalized(value):
    plain = "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def canonical_title(title):
    value = normalized(title)
    return next((key for key, names in ALIASES.items() if value in names), title.strip())


def order(m, position=None):
    if position is not None:
        return (position, m.title, m.id)
    title = canonical_title(m.title)
    if title in LEGACY_MILESTONES:
        return (LEGACY_MILESTONES.index(title), m.title, m.id)
    if title in WORKFLOW_MILESTONES:
        return (WORKFLOW_MILESTONES.index(title), m.title, m.id)
    return (99, m.title, m.id)


def describe(m):
    baseline = m.contractual_date or ""
    current = m.actual_date or m.forecast_date or ""
    try:
        variance = (date.fromisoformat(current) - date.fromisoformat(baseline)).days if baseline and current else None
    except ValueError:
        variance = None  # Old archives may contain a non-ISO single due date.
    return {"id": m.id, "title": m.title, "due_date": m.due_date or "",
            **{field: getattr(m, field) or "" for field in DATE_FIELDS},
            "date_sources": m.date_sources or {}, "variance_days": variance,
            "state": "completed" if m.actual_date else "overdue" if m.due_date and m.due_date < date.today().isoformat()
            else "scheduled" if m.due_date else "undated"}


def apply_dates(db, milestone, changes, evidence):
    sources = dict(milestone.date_sources or {})
    applied = []
    for field, value in changes.items():
        if field not in (*DATE_FIELDS, "title") or value is None:
            continue
        previous = getattr(milestone, field) or ""
        if previous == value:
            continue
        change = MilestoneChange(project_id=milestone.project_id, milestone_id=milestone.id,
                                 field=field, previous=previous, value=value, evidence=evidence)
        db.add(change)
        applied.append(change)
        setattr(milestone, field, value)
        if field in DATE_FIELDS:
            sources[field] = evidence
    milestone.date_sources = sources
    milestone.due_date = milestone.forecast_date or milestone.contractual_date or ""
    return applied


def dates_in(text):
    """Only explicit day/month/year. No implicit year or relative date inference."""
    found = set()
    for pattern, order in ((r"\b(\d{4})-(\d{2})-(\d{2})\b", "ymd"),
                           (r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", "dmy")):
        for match in re.finditer(pattern, text):
            a, b, c = map(int, match.groups())
            try:
                found.add(date(a, b, c).isoformat() if order == "ymd" else date(c, b, a).isoformat())
            except ValueError:
                pass
    months = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
    names = {normalized(name): i + 1 for i, name in enumerate(months)}
    for day, month, year in re.findall(r"\b(\d{1,2})(?:er)?\s+(\w+)\s+(\d{4})\b", normalized(text)):
        try:
            found.add(date(int(year), names[month], int(day)).isoformat())
        except (ValueError, KeyError):
            pass
    return found


def date_type_in(quote, field):
    text = normalized(quote)
    if re.search(r"\b(pas|non|jamais)\b", text):
        return False
    patterns = {
        "contractual_date": r"\b(contractuel\w*|contrat|commande|engagement ferme)\b",
        "forecast_date": r"\b(prevu\w*|prevision\w*|planning|planifi\w*|estim\w*|report\w*|replanifi\w*|objectif|scheduled|forecast)\b",
        "actual_date": r"\b(realise\w*|effectue\w*|termine\w*|livre\w*|receptionne\w*|acheve\w*|completed|actual|tenu\w*|a eu lieu)\b",
    }
    if field not in patterns or not re.search(patterns[field], text):
        return False
    # Never label a negative, conditional or future completion as an actual date.
    if field == "actual_date" and re.search(r"\b(pas|non|jamais|sera|seront|devrait|prevu\w*|prevision\w*|si)\b", text):
        return False
    return True


def title_in_quote(title, quote):
    key = canonical_title(title)
    text = normalized(quote)
    names = ALIASES.get(key, (normalized(title),))
    # A short title such as "Réception" must not claim the opening words of
    # "Réception commande" or "Réception CISS" in the same passage.
    competitors = [name for values in ALIASES.values() for name in values]
    for name in names:
        for match in re.finditer(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", text):
            start = match.start()
            if any(other != name and other.startswith(name + " ") and text.startswith(other, start)
                   for other in competitors):
                continue
            return True
    return False
