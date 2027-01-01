"""Use explicit, project-bound evidence to answer a narrow audit question."""
from decimal import Decimal
import re

from . import progress_evidence as evidence
from . import project_autonomy_inputs as inputs
from . import project_autonomy_memory as memory

HOURS = re.compile(r"\b(\d{1,6}(?:[.,]\d{1,3})?)\s*(?:h\b|heures?\b)", re.I)
OTHER_SCOPE = re.compile(
    r"\b(?:rendez[- ]vous|réunion|rdv|lot|tâche|poste|phase|câblage|consomm[ée]es?|"
    r"pass[ée]es?|budget|durée|à|vers|avant|après|depuis|entre|pas|jamais|sans|aucun|aucune|"
    r"non|sauf|moins|plus|ne|déjà|hier|demain)\b|n['’]|\d\s*h\s*\d|[-−]\s*\d", re.I
)
TOTAL = re.compile(r"\b(?:reste(?:nt)?|restant(?:es?)?|raf|total|à faire|à prévoir)\b", re.I)
UNCERTAIN = re.compile(
    r"(?i)\b(normalement|peut-être|probablement|hypothèse|environ|estim[ée]e?|estimation|à confirmer"
    r"|sous réserve|si\s|devrait|pourrait|je pense|je dirais|a priori|vers\s+\d|pas encore|ou bien)\b"
)


def answer_values(question, text):
    if question.get("id") == "missing-remaining":
        values = {format(Decimal(value.replace(",", ".")).normalize(), "f") for value in HOURS.findall(text)}
        if len(values) != 1:
            return values
        if OTHER_SCOPE.search(re.sub(r"\bà\s+(?:faire|prévoir)\b", "", text, flags=re.I)):
            return set()
        if TOTAL.search(text) or HOURS.fullmatch(text.strip(" .!?")) or UNCERTAIN.search(text):
            return values
    return set()


def search(db, brain, scope, questions):
    supported = [row for row in questions if row.data.get("id") == "missing-remaining"]
    if not supported:
        return {}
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
                if "reste à faire" not in quote.casefold():
                    continue
                if re.search(r"\b(?:n['’]est pas|ne reste pas|sans|aucun|aucune)\b", quote.casefold()):
                    continue
                for value in answer_values(row.data, quote):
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
