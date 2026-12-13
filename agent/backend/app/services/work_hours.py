"""Interpret ERP amounts and hours without substituting zero for missing data."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import json
import math
import re
import unicodedata


def column_key(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().casefold())


def decimal_amount(value, *, money=False):
    """Parse the French exports and ungrouped decimals; refuse invalid/unknown values."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (Decimal, int, float)):
        raw = str(value)
    elif isinstance(value, str):
        raw = value.strip().replace("\u202f", " ").replace("\u00a0", " ").replace("−", "-")
        if len(raw) > 64:
            return None
        if money:
            raw = re.sub(r"(?:\s*(?:EUR|€)$|^(?:EUR|€)\s*)", "", raw, flags=re.IGNORECASE).strip()
        negative = raw.startswith("(") and raw.endswith(")")
        if negative:
            raw = raw[1:-1].strip()
            if raw[:1] in "+-":
                return None
        if re.fullmatch(r"[+-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)", raw):
            raw = raw.replace(",", ".")
        elif re.fullmatch(r"[+-]?[0-9]{1,3}(?: [0-9]{3})+(?:[.,][0-9]+)?", raw):
            raw = raw.replace(" ", "").replace(",", ".")
        elif re.fullmatch(r"[+-]?[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]+", raw):
            raw = raw.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]+", raw):
            raw = raw.replace(",", "")
        else:
            return None
        if negative:
            raw = "-" + raw
    else:
        return None
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return None
    if not number.is_finite() or abs(number) > 10**12 or number.as_tuple().exponent < -12:
        return None
    return number


def day_value(value):
    """Accept an exact date, not an inferred year or a timestamp."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            return date.fromisoformat(text).isoformat()
        if re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", text):
            return datetime.strptime(text, "%d/%m/%Y").date().isoformat()
    except ValueError:
        pass
    return None


_HOUR_KEYS = {
    "dureepointage", "dureedupointage", "dureeenheures", "dureeheures", "dureeh",
    "heure", "heures", "heurespointees", "nombreheures", "nbheures", "tempspasseheures",
}
_VALIDATION_KEYS = {"pointagevalide", "valide", "validationpointage"}


def _picked(values, keys):
    found = {str(value).strip() for key, value in values.items()
             if key in keys and value is not None and str(value).strip()}
    return next(iter(found)) if len(found) == 1 else None


def sage_time_fields(payload):
    normalized = {column_key(key): value for key, value in payload.items()}
    kind = column_key(normalized.get("planifiereel"))
    planned = kind in {"planifie", "planifiee", "previsionnel", "previsionnelle"}
    kind_uncertain = bool(kind and not planned and kind not in {"reel", "reelle"})
    hours = decimal_amount(_picked(normalized, _HOUR_KEYS))
    valid = column_key(_picked(normalized, _VALIDATION_KEYS))
    amount = decimal_amount(normalized.get("valeurpointage"), money=True)
    return {
        "hours": float(hours) if hours is not None and hours >= 0 and not kind_uncertain else None,
        "planned": planned,
        "validated": True if valid in {"oui", "true", "1"} else False if valid in {"non", "false", "0"} else None,
        "value": float(amount) if amount is not None else None,
        "lot_code": normalized.get("codelot"),
    }


def sage_hours(raw):
    """Legacy hour tally. New projections expose None/coverage separately."""
    try:
        payload = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return 0.0
    if not isinstance(payload, dict):
        return 0.0
    fields = sage_time_fields(payload)
    return 0.0 if fields["planned"] else fields["hours"] or 0.0


def is_confirmed_entry(entry):
    # XProji sets a false marker for known provisional actual entries; Sage keeps
    # None when the validating column is absent. Manual hours are separate.
    return ("validated" not in entry and entry.get("source") not in {"sage", "manuel"}
            or entry.get("validated") is True)


def duration_summary(entries):
    booked, confirmed, provisional, unverified, manual = [], [], [], [], []
    invalid = 0
    for entry in entries:
        if entry.get("planned"):
            continue
        value = decimal_amount(entry.get("hours"))
        if value is None or value < 0:
            invalid += 1
            continue
        hours = float(value)
        booked.append(hours)
        if entry.get("source") == "manuel":
            manual.append(hours)
        elif is_confirmed_entry(entry):
            confirmed.append(hours)
        elif entry.get("validated") is False:
            provisional.append(hours)
        else:
            unverified.append(hours)
    return {
        "booked_hours": math.fsum(booked) if booked else None,
        "validated_hours": math.fsum(confirmed),
        "provisional_hours": math.fsum(provisional),
        "unverified_hours": math.fsum(unverified),
        "manual_hours": math.fsum(manual),
        "invalid_rows": invalid,
    }


def summarize(initial, consumed, reestimated=None):
    remaining = reestimated if reestimated is not None else max(0, initial - consumed)
    return {"initial_hours": round(initial, 2), "consumed_hours": round(consumed, 2),
            "raf": round(remaining, 2), "remaining_mode": "reestimated" if reestimated is not None else "budget_balance",
            "overrun_hours": round(max(0, consumed - initial), 2)}


def project_hours(project, cdc_hours, consumed, *, strict=False):
    """Shared operational budget precedence; strict mode preserves unknowns."""
    if not strict:
        return summarize(cdc_hours or project.tdao_budget_h or 0, consumed, project.remaining_hours)
    initial = cdc_hours if cdc_hours is not None else project.tdao_budget_h or None
    known_delta = initial is not None and consumed is not None
    remaining = project.remaining_hours if project.remaining_hours is not None else (
        max(0, initial - consumed) if known_delta else None)
    return {
        "initial_hours": None if initial is None else round(initial, 2),
        "consumed_hours": None if consumed is None else round(consumed, 2),
        "raf": None if remaining is None else round(remaining, 2),
        "remaining_mode": "reestimated" if project.remaining_hours is not None else
                          "budget_balance" if known_delta else "unknown",
        "overrun_hours": round(max(0, consumed - initial), 2) if known_delta else None,
    }
