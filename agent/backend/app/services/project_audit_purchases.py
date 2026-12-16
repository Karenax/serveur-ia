"""Identify evidenced supplier and customer deadlines without disclosing ERP amounts."""

import hashlib
import re

from . import progress_evidence
from .project_audit_phase import normalized
from .project_erp_read import ProjectImports
from .work_hours import column_key, day_value, decimal_amount

FLOWS = ("achats", "ventes", "budget", "affaire_a_terminaison")
OPEN = {"ouverte", "ouvert", "en cours", "commandee", "commande", "partiellement receptionnee",
        "partiellement receptionne", "non receptionnee", "non receptionne", "partiellement livree",
        "partiellement livre", "non livree", "non livre"}
CLOSED = {"soldee", "solde", "cloturee", "cloture", "annulee", "annule", "receptionnee", "receptionne",
          "livree", "livre"}
LIMIT = 16


def _late_lines(rows, today, *, client=False):
    seen = set()
    date_fields = ("datelivrevisee", "datelivprevue", "datelivcontractuelle") if client else (
        "daterecrevisee", "daterecprevue", "datereccontractuelle")
    remaining_field = "quantiterestantaliv" if client else "quantiterestantarec"
    for row in rows:
        payload = row.get("payload")
        values = {column_key(key): value for key, value in (payload if isinstance(payload, dict) else row).items()}
        status = normalized(values.get("statutligne") or values.get("statut") or row.get("status"))
        remaining = decimal_amount(values.get(remaining_field))
        if status in CLOSED or (remaining is not None and remaining <= 0):
            continue
        if remaining is None and status not in OPEN:
            continue
        due = next((day for key in date_fields if (day := day_value(values.get(key)))), None)
        reference = str(values.get("numerocommande") or (values.get("referenceclient") if client else "") or "").strip()
        line = str(values.get("lignecommande") or "").strip()
        if not reference or not due or due >= today or (reference, line) in seen:
            continue
        seen.add((reference, line))
        yield reference, line, due


def observe_purchases(db, brain, scope, health, today, refs, focus):
    from .project_audit_checks import _finding

    pid = scope.project_id
    coverage = {key: {field: health.get(key, {}).get(field) for field in ("status", "source_date", "complete")}
                for key in FLOWS}
    checks = []
    gaps = [name for name, info in coverage.items()
            if not info["complete"] or info["status"] not in {"current", "empty"}]
    if "purchases" in focus and gaps:
        titles = {"achats": "achats", "ventes": "ventes", "budget": "budget", "affaire_a_terminaison": "prévision"}
        checks.append(_finding("audit-finance-coverage", "temps",
            "Quels imports faut-il actualiser avant de relire la valorisation et la marge ?",
            "Flux incomplets ou non confirmés à jour · " + ", ".join(titles[name] for name in gaps) + ".",
            priority="watch", state="incomplete_sources"))
    streams = tuple(stream for stream, topic in (("achats", "purchases"), ("ventes", "customer"))
                    if topic in focus and coverage[stream]["status"] == "current" and coverage[stream]["complete"])
    if not streams:
        return coverage, checks, False

    imports = ProjectImports(db, [pid], streams)
    late = []
    for stream in streams:
        rows = imports.xproji_records(pid, stream)
        if rows is None:
            rows = imports.sage_payloads(pid, stream) if stream == "achats" else []
        late.extend((stream, reference, line, due)
                    for reference, line, due in _late_lines(rows, today, client=stream == "ventes"))
    late.sort(key=lambda item: (item[3], item[0], item[1], item[2]))
    mail = []
    if late:
        for ref in refs:
            if ref["kind"] == "body_text":
                proof = progress_evidence.load_proof(db, brain, scope, ref)
                if proof:
                    mail.append(proof["text"])
    for stream, reference, line, due in late[:LIMIT]:
        quoted_reference = re.compile(r"(?<!\w)" + re.escape(reference) + r"(?!\w)", re.IGNORECASE)
        matched = len(reference) >= 4 and any(quoted_reference.search(body) for body in mail)
        reply = ("Un échange attribué mentionne cette commande. Vérifie s’il contient une réponse exploitable."
                 if matched else "Aucun échange examiné ne mentionne cette commande.")
        client = stream == "ventes"
        question = (f"Quelle date de livraison a été communiquée au client pour la commande {reference} ?"
                    if client else f"Quelle date de réception le fournisseur confirme-t-il pour la commande {reference} ?")
        draft = (f"Bonjour, nous revenons vers vous au sujet de la livraison de la commande {reference}. "
                 "Pouvez-vous nous confirmer le créneau de réception souhaité ?" if client else
                 f"Bonjour, pouvez-vous confirmer la nouvelle date de livraison et le solde restant pour "
                 f"la commande {reference} ? Merci.")
        checks.append(_finding("audit-customer-delay" if client else "audit-supplier-delay", "temps", question,
            f"{'La livraison' if client else 'La réception'} attendue le {due} est échue. {reply}",
            priority="important", identity=hashlib.sha256(f"{reference}\0{line}".encode()).hexdigest(),
            due_date=due, state="overdue", search_reference=reference, draft=draft,
            attributed_exchange=matched, exchanges_examined=bool(mail)))
    return coverage, checks, len(late) > LIMIT
