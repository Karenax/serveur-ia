"""Vues pures des onglets projet XProji, alignées sur les formules XPilot.

Les fonctions de ce module ne lisent ni ne modifient la base : elles reçoivent
les lignes déjà importées et restituent des structures sérialisables. Les
montants sont calculés en ``Decimal`` puis exposés en ``float`` pour l'API.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable, Mapping

from .work_hours import column_key as _key, day_value, decimal_amount, duration_summary, is_confirmed_entry

ZERO = Decimal("0.00")
HUNDREDTH = Decimal("0.01")
TENTH = Decimal("0.1")

# Lots de référence XPilot (time_tracking.TIME_TRACKING_LOTS).
LOTS: tuple[tuple[str, str], ...] = (
    ("chiffrage", "Chiffrage / AVP"),
    ("management", "Management"),
    ("qualite", "Qualite"),
    ("suivi_etudes_meca", "Suivi d'etudes"),
    ("3d", "3D"),
    ("2d", "2D"),
    ("vr", "VR"),
    ("calcul", "Calcul"),
    ("supply_meca", "Supply"),
    ("suivi_etudes_autom", "Suivi automatismes"),
    ("elec_prog", "Elec / prog"),
    ("supply_autom", "Supply Autom"),
    ("chantier", "Chantier"),
    ("montage_meca", "Montage meca"),
    ("cablage", "Cablage"),
    ("essais", "Essais MAP"),
)
LOT_LABELS = dict(LOTS)
UNCLASSIFIED_LOT = "non_classe"
LOT_ALIASES = {
    'chiffrage': ('Chiffrage / AVP / consultation', 'Chiffrage BE'),
    'management': ('Management de projet',),
    'suivi_etudes_meca': ('Suivi etudes mecaniques', 'Suivi étude (HR)'),
    '3d': ('3D avant CDR', '3D apres CDR'),
    '2d': ('BPF',),
    'supply_meca': ('Supply meca', 'Supply Chain', 'Suivi realisation'),
    'suivi_etudes_autom': ('Suivi etudes automatismes', 'Suivi étude automatisme'),
    'elec_prog': ('Etudes elec - Prog', 'Élec'),
    'supply_autom': ('Suivi automatisme',),
    'chantier': ('Suivi chantier',),
    'montage_meca': ('Montage mecanique',),
    'cablage': ('Cablage electrique',),
    'essais': ('Essais / MaP', 'Essais'),
}

SALES_AMOUNT_FIELDS = (
    "Montant ligne commande (devise société)",
    "Montant ligne commande",
)

PURCHASE_AMOUNT_FIELDS = (
    "Montant ligne commande (devise société)",
    "Montant",
)

SUPPLIER_FIELDS = (
    "Nom fournisseur",
    "Nom du fournisseur",
    "Raison sociale",
    "Raison sociale fournisseur",
    "Intitulé fournisseur",
    "Libellé fournisseur",
)

PURCHASE_STATUS_FIELDS = (
    "Statut",
    "Statut achat",
    "Statut commande",
    "Statut ligne",
    "État",
    "Etat",
    "Etat ligne commande",
)


def _quantize(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return value.quantize(HUNDREDTH, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _money(value: object) -> Decimal | None:
    return decimal_amount(value, money=True)


def _rate(value: Decimal | None, reference: Decimal | None) -> Decimal | None:
    if value is None or reference is None or reference <= ZERO:
        return None
    try:
        return (value / reference * Decimal("100")).quantize(TENTH, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None


def _number(value: Decimal | None) -> float | None:
    return _ratio(_quantize(value))


def _ratio(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _sum_known(values: Iterable[Decimal | None]) -> Decimal | None:
    total = ZERO
    for value in values:
        if value is None:
            return None
        total += value
    return total


def _minus(a: Decimal | None, b: Decimal | None) -> Decimal | None:
    return None if a is None or b is None else a - b


def _jsonable(value: Any) -> Any:
    """Convertit récursivement Decimal et dates pour une sortie JSON."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _normalized_map(row: Mapping[str, Any]) -> dict[str, Any]:
    result = {}
    for column, value in row.items():
        key = _key(column)
        if value not in (None, ""):
            if key in result and result[key] != value:
                result[key] = None  # never choose arbitrarily between conflicting synonyms
            elif key not in result:
                result[key] = value
    return result


def _find(
    normalized: Mapping[str, Any],
    aliases: Iterable[str],
    *,
    prefixes: Iterable[str] = (),
) -> Any:
    for alias in aliases:
        value = normalized.get(_key(alias))
        if value not in (None, ""):
            return value
    normalized_prefixes = tuple(_key(prefix) for prefix in prefixes)
    for column, value in normalized.items():
        if value not in (None, "") and any(
            column.startswith(prefix) for prefix in normalized_prefixes
        ):
            return value
    return None


def _text(
    normalized: Mapping[str, Any],
    aliases: Iterable[str],
    default: str = "",
) -> str:
    value = _find(normalized, aliases)
    if value in (None, ""):
        return default
    return str(value).strip()


_CANCELLED = {"annule", "annulee", "annulation", "cancelled", "canceled"}
_SALE_VALUES = ("ordered_amount", "delivered_amount", "invoiced_amount", "credited_amount")


def _currency_known(values: Mapping[str, Any]) -> bool:
    # No conversion, cross-divisa arithmetic or guessed exchange rate here.
    return all(not values.get(key) or str(values[key]).strip().upper() in {"EUR", "€"}
               for key in ("devisecommande", "devisesociete", "devise"))


def _line_identity(values: Mapping[str, Any]) -> tuple[str, str] | None:
    order = _text(values, ("Numéro commande", "Num commande", "N° commande", "order_number"))
    line = _text(values, ("Ligne commande", "Numéro ligne commande", "order_line"))
    return (order.casefold(), line.casefold()) if order and line else None


def _repeated_line_keys(maps: Iterable[Mapping[str, Any]]) -> set[tuple[str, str]]:
    seen, repeated = set(), set()
    for values in maps:
        key = _line_identity(values)
        if key is not None and key in seen:
            repeated.add(key)
        elif key is not None:
            seen.add(key)
    return repeated


def _sales_line(row: Mapping[str, Any]) -> dict[str, Any]:
    normalized = _normalized_map(row)
    money = {
        "ordered_amount": _money(_find(normalized, (*SALES_AMOUNT_FIELDS, "ordered_amount", "ordered"))),
        "delivered_amount": _money(_find(normalized, ("Montant livré", "delivered_amount", "delivered"))),
        "invoiced_amount": _money(_find(normalized, ("Montant facturé", "invoiced_amount", "invoiced"))),
        "credited_amount": _money(_find(normalized, ("Montant avoir", "credited_amount", "credited"))),
    }
    status = _text(normalized,
                   ("Statut ligne", "Statut commande", "Statut vente", "Statut", "État", "status"),
                   "Non renseigné")
    if not _currency_known(normalized) or (
        _key(status) in _CANCELLED and any(value != ZERO for value in money.values())
    ):
        money = dict.fromkeys(_SALE_VALUES)
    elif money["credited_amount"] is not None and money["credited_amount"] < ZERO:
        money["credited_amount"] = None  # refund sign convention not established by this export
    return {
        "customer": _text(normalized, ("Raison sociale", "Nom client", "Client", "Code client", "customer"),
                          "Client non renseigné"),
        "status": status, "order_number": _text(normalized, ("Numéro commande", "Num commande", "N° commande", "order_number")),
        "designation": _text(normalized, ("Désignation article", "Désignation", "Libellé", "designation")),
        **money, "payload": _jsonable(dict(row)),
    }


def sales_view(rows: Iterable[Mapping[str, Any]], sales_price: object = None, *, observed: bool = True) -> dict[str, Any]:
    """Typed amounts; a missing field does not prove that no sale took place."""
    lines = [_sales_line(row) for row in rows]
    repeated = _repeated_line_keys(_normalized_map(line["payload"]) for line in lines)
    groups: dict[str, list[dict]] = {}
    for line in lines:
        groups.setdefault(line["status"], []).append(line)

    def totals(items):
        if not observed or repeated:
            return dict.fromkeys(_SALE_VALUES)
        return {key: _sum_known(_money(item[key]) for item in items) for key in _SALE_VALUES}

    amounts = totals(lines)
    net = _minus(amounts["invoiced_amount"], amounts["credited_amount"])
    return {
        "sales_price": _number(_money(sales_price)),
        **{key: _number(value) for key, value in amounts.items()},
        "net_invoiced_amount": _number(net),
        "remaining_to_deliver": _number(_minus(amounts["ordered_amount"], amounts["delivered_amount"])),
        "delivery_rate": _ratio(_rate(amounts["delivered_amount"], amounts["ordered_amount"])),
        "invoicing_rate": _ratio(_rate(net, amounts["ordered_amount"])),
        "status_totals": [
            {"status": status, "line_count": len(group),
             **{key: _number(value) for key, value in totals(group).items() if key != "credited_amount"}}
            for status, group in sorted(groups.items(), key=lambda item: item[0].casefold())
        ],
        "coverage": {"rows": len(lines), "ambiguous_line_ids": len(repeated),
                     **{key: sum(line[key] is not None for line in lines) for key in _SALE_VALUES}},
        "sales_lines": [{**line, **{key: _number(line[key]) for key in _SALE_VALUES}} for line in lines],
    }


def _purchase_line(row: Mapping[str, Any]) -> dict:
    payload = row.get("payload")
    payload = dict(payload) if isinstance(payload, Mapping) else {}
    normalized = _normalized_map(payload)
    fallback = _normalized_map(row)
    supplier = _text(normalized, SUPPLIER_FIELDS) or _text(
        fallback, (*SUPPLIER_FIELDS, "supplier"), "Fournisseur non renseigné"
    )
    status = _text(normalized, PURCHASE_STATUS_FIELDS) or _text(
        fallback, (*PURCHASE_STATUS_FIELDS, "status"), "Non renseigné"
    )
    label = _text(normalized, ("Désignation article", "Désignation", "Libellé", "label")) or _text(
        fallback, ("label", "Désignation article", "Désignation"))
    day = day_value(_text(normalized, ("Date commande", "Date")) or _text(fallback, ("date",))) or ""

    raw = _find(normalized, (*PURCHASE_AMOUNT_FIELDS, "amount"))
    if raw in (None, ""):
        raw = _find(fallback, ("amount", *PURCHASE_AMOUNT_FIELDS))
    amount = _money(raw)
    if not _currency_known(normalized) or not _currency_known(fallback) or (
        _key(status) in _CANCELLED and amount != ZERO
    ):
        amount = None
    # Receipts and invoices are not interchangeable with contractual commitments.
    extras = {key: _money(_find(normalized, (column,))) for key, column in (
        ("received_amount", "Montant réceptionné"), ("invoiced_amount", "Montant facturé"),
        ("credited_amount", "Montant avoir"),
    )}
    if not _currency_known(normalized) or not _currency_known(fallback):
        extras = dict.fromkeys(extras)
    if extras["credited_amount"] is not None and extras["credited_amount"] < ZERO:
        extras["credited_amount"] = None
    return {
        "supplier": supplier, "label": label, "status": status, "date": day,
        "amount": amount, "payload": _jsonable(payload), "missing_amount": amount is None, **extras,
    }


def purchases_view(
    rows: Iterable[Mapping[str, Any]],
    budget: object = None,
    remaining_lines: Iterable[Mapping[str, Any]] | None = None,
    *,
    observed: bool = True,
) -> dict[str, Any]:
    """Distinguish committed purchases, receipts, invoices and manual estimates."""
    lines = [_purchase_line(row) for row in rows]
    repeated = _repeated_line_keys(_normalized_map(line["payload"]) for line in lines)
    by_supplier: dict[str, list[Decimal | None]] = {}
    for line in lines:
        by_supplier.setdefault(line["supplier"], []).append(_money(line["amount"]))

    def total(key):
        return _sum_known(_money(line[key]) for line in lines) if observed and not repeated else None

    actual = total("amount")
    future = []
    seen_ids: set[str] = set()
    repeated_future = False
    for line in remaining_lines or ():
        line_id = str(line.get("id") or "")
        if line_id and line_id in seen_ids:
            repeated_future = True
        if line_id:
            seen_ids.add(line_id)
        amount = _money(line.get("remaining_amount"))
        if amount is not None and amount < ZERO:
            amount = None
        future.append({"id": line_id, "supplier": str(line.get("supplier") or "").strip(),
                       "label": line.get("label"), "remaining_amount": _number(amount), "note": line.get("note")})

    remaining = (_sum_known(_money(line["remaining_amount"]) for line in future)
                 if remaining_lines is not None and not repeated_future else None)
    projected = actual + remaining if actual is not None and remaining is not None else None
    budget_amount = _money(budget)
    received, invoiced, credited = (total(key) for key in ("received_amount", "invoiced_amount", "credited_amount"))
    return {
        "purchase_budget": _number(budget_amount),
        "purchase_actual": _number(actual),  # compatibility: commitments, not paid invoices
        "purchase_committed": _number(actual),
        "purchase_received": _number(received),
        "purchase_invoiced": _number(invoiced),
        "purchase_net_invoiced": _number(_minus(invoiced, credited)),
        "purchase_remaining": _number(remaining),
        "purchase_cost": _number(projected),
        "purchase_result": _number(_minus(budget_amount, projected)),
        "supplier_totals": [
            {"supplier": supplier, "actual_amount": _number(_sum_known(amounts)) if not repeated else None}
            for supplier, amounts in sorted(by_supplier.items(),
                                           key=lambda item: (_sum_known(item[1]) or ZERO, item[0].casefold()))
        ],
        "coverage": {"rows": len(lines), "known_amount_rows": sum(not line["missing_amount"] for line in lines),
                     "ambiguous_line_ids": len(repeated), "remaining_explicit": remaining is not None},
        "purchase_lines": [{key: _number(value) if isinstance(value, Decimal) else value
                            for key, value in line.items()} for line in lines],
        "remaining_lines": future,
    }


def _lot_lookup() -> dict[str, str]:
    lookup = {_key(code): code for code, _ in LOTS}
    lookup.update({_key(label): code for code, label in LOTS})
    lookup.update({_key(alias): code for code, aliases in LOT_ALIASES.items() for alias in aliases})
    return lookup


def _lot_amounts(values: Mapping[str, Any] | None) -> dict[str, Decimal | None]:
    lookup = _lot_lookup()
    amounts: dict[str, Decimal | None] = {}
    for key, value in (values or {}).items():
        code = lookup.get(_key(key))
        if code is not None:
            amount = _money(value)
            if code in amounts or amount is None or amount < ZERO:
                amounts[code] = None  # incomparable or conflicting estimates
            else:
                amounts[code] = amount
    return amounts


def time_view(
    entries: Iterable[Mapping[str, Any]],
    budget_by_lot: Mapping[str, Any] | None = None,
    remaining_by_lot: Mapping[str, Any] | None = None,
    *,
    hours_budget: object = None,
    observed_empty: bool = False,
    explicit_remaining_hours: object = None,
) -> dict[str, Any]:
    """Operational time, validated accounting coverage and estimated time are separate."""
    entries = [entry for entry in entries if not entry.get("planned")]
    lookup = _lot_lookup()
    budgets, remaining = _lot_amounts(budget_by_lot), _lot_amounts(remaining_by_lot)
    normalized_entries: list[dict[str, Any]] = []
    detail_by_lot: dict[str, list[tuple[Decimal | None, bool, Decimal | None]]] = {}
    detail_by_person: dict[str, list[tuple[Decimal | None, bool, Decimal | None]]] = {}

    for entry in entries:
        hours = decimal_amount(entry.get("hours"))
        if hours is not None and hours < ZERO:
            hours = None
        value = _money(entry.get("value"))
        confirmed = is_confirmed_entry(entry)
        code = lookup.get(_key(entry.get("lot_code"))) or lookup.get(_key(entry.get("label"))) or UNCLASSIFIED_LOT
        person = str(entry.get("person") or "").strip() or "Non renseigné"
        detail_by_lot.setdefault(code, []).append((hours, confirmed, value))
        detail_by_person.setdefault(person, []).append((hours, confirmed, value))
        normalized_entries.append({
            "person": person, "label": entry.get("label"), "date": _jsonable(entry.get("date")),
            "hours": _number(hours), "value": _number(value), "lot_code": code, "source": entry.get("source"),
            **({"validated": entry['validated']} if "validated" in entry else {}),
        })

    def priced(row):
        hours, confirmed, value = row
        return hours is not None and confirmed and value is not None

    def booked_value(rows, *, allow_empty=False):
        if not rows:
            return ZERO if allow_empty else None
        values = []
        for hours, confirmed, value in rows:
            if hours == ZERO:
                values.append(ZERO if value in (None, ZERO) else None)
            else:
                values.append(value if priced((hours, confirmed, value)) else None)
        return _sum_known(values)

    def observed_hours(rows):
        if not rows:
            return ZERO if observed_empty else None
        known = [row[0] for row in rows if row[0] is not None]
        return sum(known, ZERO) if known else None

    lots: list[dict[str, Any]] = []
    rated_remaining = ZERO
    for code, label in LOTS:
        budget = budgets.get(code, ZERO) if budget_by_lot else None
        rows = detail_by_lot.get(code, [])
        booked_hours = observed_hours(rows)
        remaining_hours = remaining.get(code, ZERO) if remaining_by_lot is not None else None
        actual_value = booked_value(rows, allow_empty=observed_empty)
        confirmed_rows = [row for row in rows if row[1]]
        confirmed_value = booked_value(confirmed_rows)
        confirmed_hours = _sum_known(row[0] for row in confirmed_rows)
        rate = (confirmed_value / confirmed_hours if confirmed_value is not None and
                confirmed_hours and confirmed_hours > ZERO else None)
        remaining_cost = (ZERO if remaining_hours == ZERO else
                          remaining_hours * rate if remaining_hours is not None and rate is not None else None)
        if remaining_cost is not None:
            rated_remaining += remaining_hours
        delta = _minus(_minus(budget, booked_hours), remaining_hours)
        lots.append({"code": code, "label": label, "budget_hours": _number(budget),
                     "booked_hours": _number(booked_hours), "remaining_hours": _number(remaining_hours),
                     "result_hours": _number(delta), "booked_value": _number(actual_value),
                     "remaining_cost": _number(remaining_cost)})

    all_rows = [row for rows in detail_by_lot.values() for row in rows]
    total_budget = _money(hours_budget)
    if total_budget is None and budgets and len(budgets) == len(budget_by_lot or {}):
        total_budget = _sum_known(budgets.values())
    total_remaining = (_sum_known(remaining.values()) if remaining_by_lot is not None and
                       len(remaining) == len(remaining_by_lot) else None)
    if remaining_by_lot is None:
        total_remaining = _money(explicit_remaining_hours)  # known overall, not assumed allocated
        if total_remaining is not None and total_remaining < ZERO:
            total_remaining = None
    total_booked = observed_hours(all_rows)
    basics = duration_summary(entries)
    basics['booked_hours'] = _number(total_booked)
    total_value = booked_value(all_rows, allow_empty=observed_empty)
    return {
        "lots": lots,
        "collaborators": [
            {"person": person, "hours": _number(observed_hours(rows)), "booked_value": _number(booked_value(rows))}
            for person, rows in sorted(detail_by_person.items(),
                                       key=lambda item: (-(observed_hours(item[1]) or ZERO), item[0].casefold()))
        ],
        "entries": normalized_entries,
        "coverage": {**basics, "unclassified_hours": _number(observed_hours(detail_by_lot.get(UNCLASSIFIED_LOT, []))),
                     "remaining_explicit": total_remaining is not None},
        "cost_coverage": {
            "confirmed_valued_hours": _number(sum((hours for hours, confirmed, value in all_rows
                                                  if priced((hours, confirmed, value))), ZERO)),
            "remaining_rated_hours": _number(rated_remaining) if total_remaining is not None else None,
            "remaining_unrated_hours": _number(_minus(total_remaining, rated_remaining)),
            "remaining_cost_known": total_remaining is not None and total_remaining == rated_remaining,
        },
        "total": {
            "budget_hours": _number(total_budget),
            "booked_hours": _number(total_booked),
            "remaining_hours": _number(total_remaining),
            "result_hours": _number(_minus(_minus(total_budget, total_booked), total_remaining)),
            "booked_value": _number(total_value),
        },
    }


def financial_view(sales_price: object, purchases: Mapping[str, Any], time: Mapping[str, Any], *,
                   coherent: bool = True) -> dict[str, Any]:
    """No projected margin until the necessary inputs and rates are known."""
    price = _money(sales_price)
    purchase_budget = _money(purchases.get("purchase_budget"))
    purchase_actual = _money(purchases.get("purchase_actual"))
    purchase_remaining = _money(purchases.get("purchase_remaining"))
    purchase_cost = (purchase_actual + purchase_remaining
                     if purchase_actual is not None and purchase_remaining is not None else None)

    total = time.get("total") or {}
    hours_budget = _money(total.get("budget_hours"))
    hours_booked = _money(total.get("booked_hours"))
    hours_remaining = _money(total.get("remaining_hours"))
    hours_result = _minus(_minus(hours_budget, hours_booked), hours_remaining)
    actual_hours_cost = _money(total.get('booked_value'))
    per_lot = [(decimal_amount(lot.get("remaining_hours")), _money(lot.get("remaining_cost")))
               for lot in time.get("lots", ())]
    remaining_cost = None
    coverage = time.get('cost_coverage') or {}
    if hours_remaining == ZERO and coverage.get('remaining_cost_known', True):
        remaining_cost = ZERO
    elif (hours_remaining is not None and all(hours is not None and hours >= ZERO for hours, _ in per_lot)
          and sum((hours for hours, _ in per_lot), ZERO) == hours_remaining):
        remaining_cost = _sum_known(
            cost if cost is not None and cost > ZERO else ZERO if hours == ZERO else None
            for hours, cost in per_lot
        )
        # An explicitly observed zero rate is allowed; it is not the same as
        # an old placeholder zero for a remaining lot with no known rate.
        if remaining_cost is None and coverage.get('remaining_cost_known') is True:
            remaining_cost = _sum_known(cost for _, cost in per_lot)
    if coverage.get('remaining_cost_known') is False:
        remaining_cost = None
    hours_cost = (actual_hours_cost + remaining_cost
                  if actual_hours_cost is not None and remaining_cost is not None else None)

    projected = purchase_cost + hours_cost if coherent and purchase_cost is not None and hours_cost is not None else None
    margin = _minus(price, projected) if price is not None and price > ZERO else None
    return {
        "sales_price": _number(price),
        "purchase_budget": _number(purchase_budget),
        "purchase_actual": _number(purchase_actual),
        "purchase_remaining": _number(purchase_remaining),
        "purchase_cost": _number(purchase_cost),
        "purchase_result": _number(_minus(purchase_budget, purchase_cost)),
        "hours_budget": _number(hours_budget),
        "hours_booked": _number(hours_booked),
        "hours_remaining": _number(hours_remaining),
        "hours_result": _number(hours_result),
        "actual_hours_cost": _number(actual_hours_cost),
        "hours_cost": _number(hours_cost),
        "projected_total_cost": _number(projected),
        "final_margin": _number(margin),
        "final_margin_rate": _ratio(_rate(margin, price)),
    }
