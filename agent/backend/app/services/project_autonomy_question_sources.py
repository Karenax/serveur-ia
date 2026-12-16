"""Use explicit, project-bound evidence to answer a narrow audit question."""
from datetime import date
from decimal import Decimal
import re

from sqlalchemy import select

from ..models import Milestone
from . import progress_evidence as evidence
from . import project_autonomy_inputs as inputs
from . import project_autonomy_memory as memory

HOURS = re.compile(r"\b(\d{1,6}(?:[.,]\d{1,3})?)\s*(?:h\b|heures?\b)", re.I)
DATED = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b")
UNCERTAIN = re.compile(
    r"(?i)\b(normalement|peut-être|probablement|hypothèse|environ|estim[ée]e?|estimation|à confirmer"
    r"|sous réserve|si\s|devrait|pourrait|je pense|je dirais|a priori|vers\s+\d|pas encore|ou bien)\b"
)


def answer_values(question, text):
    if question["id"] == "missing-remaining":
        return {format(Decimal(value.replace(",", ".")).normalize(), "f") for value in HOURS.findall(text)}
    if question["id"] == "missing-milestone-date":
        values = set()
        for raw in DATED.findall(text):
            try:
                if "/" in raw:
                    day, month, year = map(int, raw.split("/"))
                    values.add(date(year, month, day).isoformat())
                else:
                    values.add(date.fromisoformat(raw).isoformat())
            except ValueError:
                continue
        return values
    return set()


def search(db, brain, scope, questions):
    supported = [row for row in questions if row.data["id"] in {"missing-remaining", "missing-milestone-date"}]
    if not supported:
        return {}
    ids = {row.data["object_id"] for row in supported if row.data.get("object_id")}
    titles = {identifier: title for identifier, title in db.execute(select(Milestone.id, Milestone.title).where(
        Milestone.project_id == scope.project_id, Milestone.id.in_(ids)))}
    catalog, _ = inputs._bounded_proof_catalog(db, brain, scope)
    findings = {row.key: {} for row in supported}
    for ref in catalog:
        proof = evidence.load_proof(db, brain, scope, ref)
        if proof is None:
            continue
        for row in supported:
            for passage in re.split(r"\n+|(?<=[.!?])\s+", proof["text"]):
                quote = passage.strip()
                if not quote or len(quote) > 400 or UNCERTAIN.search(quote):
                    continue
                normalized = quote.casefold()
                if row.data["id"] == "missing-remaining":
                    if "reste à faire" not in normalized:
                        continue
                else:
                    title = titles.get(row.data.get("object_id"))
                    if not title or title.casefold() not in normalized or not re.search(
                        r"\b(date|jalon|échéance)\b", normalized
                    ):
                        continue
                if re.search(r"\b(?:n['’]est pas|ne reste pas|sans|aucun|aucune)\b", normalized):
                    continue
                values = answer_values(row.data, quote)
                for value in values:
                    findings[row.key].setdefault(value, {
                        "quote": quote, "artifact": proof["artifact_id"],
                        "source_id": proof["source_id"], "locator": proof["locator"],
                    })
    return findings


def resolve(db, brain, scope, row, findings, now, *, for_review=False):
    if len(findings) != 1 or row.data.get("answer"):
        return False
    match, = findings.values()
    memory.apply_change(db, brain, scope, row, memory.QuestionChange(
        revision=row.revision, status="pending_validation" if for_review else "resolved",
        answer=match["quote"], kind="fact",
        artifacts=[match["artifact"]]), now, actor="kiara")
    return True
