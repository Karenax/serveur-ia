"""Vues pures des onglets projet XProji, alignées sur les formules XPilot.

Les fonctions de ce module ne lisent ni ne modifient la base : elles reçoivent
les lignes déjà importées et restituent des structures sérialisables. Les
montants sont calculés en ``Decimal`` puis exposés en ``float`` pour l'API.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from typing import Any, Iterable, Mapping
import unicodedata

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


def _key(value: object) -> str:
    """Clé de comparaison insensible aux accents, casse et ponctuation."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().casefold())


def _decimal(value: object) -> Decimal:
    """Montant ou durée au format ERP français, arrondi au centième."""
    if isinstance(value, Decimal | int | float) and not isinstance(value, bool):
        try:
            number = Decimal(str(value))
            return number.quantize(HUNDREDTH, rounding=ROUND_HALF_UP) if number.is_finite() else ZERO
        except InvalidOperation:
            return ZERO
    text = str(value or "").strip()
    if not text:
        return ZERO
    negative = text.startswith("(") and text.endswith(")")
    text = text.replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    text = re.sub(r"[^\d,.\-+]", "", text)
    if not text:
        return ZERO
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    else:
        text = text.replace(",", ".")
    try:
        amount = Decimal(text).quantize(HUNDREDTH, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return ZERO
    return -amount if negative and amount > ZERO else amount


def _money(value: object) -> Decimal:
    return _decimal(value)


def _rate(value: Decimal, reference: Decimal) -> Decimal | None:
    if reference <= ZERO:
        return None
    return (value / reference * Decimal("100")).quantize(TENTH, rounding=ROUND_HALF_UP)


def _number(value: Decimal) -> float:
    return float(value)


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
    return {
        _key(column): value
        for column, value in row.items()
        if value not in (None, "")
    }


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


def _sales_line(row: Mapping[str, Any]) -> dict[str, Any]:
    normalized = _normalized_map(row)
    ordered = _money(
        _find(
            normalized,
            (*SALES_AMOUNT_FIELDS, "ordered_amount", "ordered"),
            prefixes=("Montant ligne commande",),
        )
    )
    delivered = _money(
        _find(
            normalized,
            ("Montant livré", "delivered_amount", "delivered"),
            prefixes=("Montant livr",),
        )
    )
    invoiced = _money(
        _find(
            normalized,
            ("Montant facturé", "invoiced_amount", "invoiced"),
            prefixes=("Montant factur",),
        )
    )
    credited = _money(_find(normalized, ("Montant avoir", "credited_amount", "credited")))
    return {
        "customer": _text(
            normalized,
            ("Raison sociale", "Nom client", "Client", "Code client", "customer"),
            "Client non renseigné",
        ),
        "status": _text(
            normalized,
            (
                "Statut ligne",
                "Statut commande",
                "Statut vente",
                "Statut",
                "État",
                "status",
            ),
            "Non renseigné",
        ),
        "order_number": _text(
            normalized,
            ("Numéro commande", "Num commande", "N° commande", "order_number"),
        ),
        "designation": _text(
            normalized,
            ("Désignation article", "Désignation", "Libellé", "designation"),
        ),
        "ordered_amount": _number(ordered),
        "delivered_amount": _number(delivered),
        "invoiced_amount": _number(invoiced),
        "credited_amount": _number(credited),
        "payload": _jsonable(dict(row)),
    }


def sales_view(rows: Iterable[Mapping[str, Any]], sales_price: object = None) -> dict[str, Any]:
    """Synthèse des ventes d'un projet selon les règles XPilot."""
    lines = [_sales_line(row) for row in rows]

    totals: dict[str, dict[str, Any]] = {}
    ordered_total = delivered_total = invoiced_total = credited_total = ZERO
    for line in lines:
        ordered = _decimal(line["ordered_amount"])
        delivered = _decimal(line["delivered_amount"])
        invoiced = _decimal(line["invoiced_amount"])
        credited = _decimal(line["credited_amount"])
        ordered_total += ordered
        delivered_total += delivered
        invoiced_total += invoiced
        credited_total += credited
        bucket = totals.setdefault(
            line["status"],
            {
                "status": line["status"],
                "line_count": 0,
                "ordered_amount": ZERO,
                "delivered_amount": ZERO,
                "invoiced_amount": ZERO,
            },
        )
        bucket["line_count"] += 1
        bucket["ordered_amount"] += ordered
        bucket["delivered_amount"] += delivered
        bucket["invoiced_amount"] += invoiced

    ordered_total = _money(ordered_total)
    delivered_total = _money(delivered_total)
    invoiced_total = _money(invoiced_total)
    credited_total = _money(credited_total)
    net_invoiced = _money(invoiced_total - credited_total)
    return {
        "sales_price": None if sales_price is None else _number(_money(sales_price)),
        "ordered_amount": _number(ordered_total),
        "delivered_amount": _number(delivered_total),
        "invoiced_amount": _number(invoiced_total),
        "credited_amount": _number(credited_total),
        "net_invoiced_amount": _number(net_invoiced),
        "remaining_to_deliver": _number(_money(ordered_total - delivered_total)),
        "delivery_rate": (
            None if (rate := _rate(delivered_total, ordered_total)) is None else _number(rate)
        ),
        "invoicing_rate": (
            None if (rate := _rate(net_invoiced, ordered_total)) is None else _number(rate)
        ),
        "status_totals": [
            {
                "status": bucket["status"],
                "line_count": bucket["line_count"],
                "ordered_amount": _number(_money(bucket["ordered_amount"])),
                "delivered_amount": _number(_money(bucket["delivered_amount"])),
                "invoiced_amount": _number(_money(bucket["invoiced_amount"])),
            }
            for _, bucket in sorted(totals.items(), key=lambda item: item[0].casefold())
        ],
        "sales_lines": lines,
    }


def _purchase_line(row: Mapping[str, Any]) -> tuple[dict[str, Any], Decimal, bool]:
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
    label = _text(
        normalized, ("Désignation article", "Désignation", "Libellé", "label")
    ) or _text(fallback, ("label", "Désignation article", "Désignation"))
    day = _text(normalized, ("Date commande", "Date")) or _text(fallback, ("date",))

    raw_amount = _find(
        normalized,
        (*PURCHASE_AMOUNT_FIELDS, "amount"),
    )
    if raw_amount in (None, ""):
        raw_amount = _find(fallback, ("amount", *PURCHASE_AMOUNT_FIELDS))
    missing = raw_amount in (None, "")
    amount = ZERO if missing else _money(raw_amount)
    return (
        {
            "supplier": supplier,
            "label": label,
            "status": status,
            "date": day,
            "amount": None if missing else _number(amount),
            "payload": _jsonable(payload),
            "missing_amount": missing,
        },
        amount,
        missing,
    )


def purchases_view(
    rows: Iterable[Mapping[str, Any]],
    budget: object = None,
    remaining_lines: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Synthèse des achats et du reste à faire, selon les règles XPilot."""
    lines: list[dict[str, Any]] = []
    actual = ZERO
    supplier_totals: dict[str, Decimal] = {}
    incomplete_suppliers: set[str] = set()
    for row in rows:
        line, amount, missing = _purchase_line(row)
        lines.append(line)
        if missing:
            incomplete_suppliers.add(line['supplier'])
        actual += amount
        supplier_totals[line["supplier"]] = (
            supplier_totals.get(line["supplier"], ZERO) + amount
        )

    normalized_remaining: list[dict[str, Any]] = []
    remaining_total = ZERO
    seen_ids: set[str] = set()
    for line in remaining_lines or ():
        raw_id = line.get("id")
        line_id = str(raw_id) if raw_id not in (None, "") else ""
        if line_id and line_id in seen_ids:
            continue
        if line_id:
            seen_ids.add(line_id)
        amount = _money(line.get("remaining_amount"))
        remaining_total += amount
        normalized_remaining.append(
            {
                "id": line_id,
                "supplier": str(line.get("supplier") or "").strip(),
                "label": line.get("label"),
                "remaining_amount": _number(amount),
                "note": line.get("note"),
            }
        )

    actual = _money(actual)
    remaining_total = _money(remaining_total)
    budget_value = _money(budget)
    cost = _money(actual + remaining_total)
    return {
        "purchase_budget": None if budget is None else _number(budget_value),
        "purchase_actual": None if incomplete_suppliers else _number(actual),
        "purchase_remaining": _number(remaining_total),
        "purchase_cost": None if incomplete_suppliers else _number(cost),
        "purchase_result": None if budget is None or incomplete_suppliers else _number(_money(budget_value - cost)),
        "supplier_totals": [
            {"supplier": supplier, "actual_amount": None if supplier in incomplete_suppliers else _number(_money(amount))}
            for supplier, amount in sorted(
                supplier_totals.items(), key=lambda item: (item[1], item[0].casefold())
            )
        ],
        "purchase_lines": lines,
        "remaining_lines": normalized_remaining,
    }


def _lot_lookup() -> dict[str, str]:
    lookup = {_key(code): code for code, _ in LOTS}
    lookup.update({_key(label): code for code, label in LOTS})
    lookup.update({_key(alias): code for code, aliases in LOT_ALIASES.items() for alias in aliases})
    return lookup


def _lot_amounts(values: Mapping[str, Any] | None) -> dict[str, Decimal]:
    lookup = _lot_lookup()
    amounts: dict[str, Decimal] = {}
    for key, value in (values or {}).items():
        code = lookup.get(_key(key))
        if code is not None:
            amounts[code] = amounts.get(code, ZERO) + _money(value)
    return amounts


def time_view(
    entries: Iterable[Mapping[str, Any]],
    budget_by_lot: Mapping[str, Any] | None = None,
    remaining_by_lot: Mapping[str, Any] | None = None,
    *,
    hours_budget: object = 0,
) -> dict[str, Any]:
    """Temps passé et reste à faire par lot, avec les règles XPilot."""
    lookup = _lot_lookup()
    budgets = _lot_amounts(budget_by_lot)
    remaining = _lot_amounts(remaining_by_lot)

    booked: dict[str, Decimal] = {code: ZERO for code, _ in LOTS}
    value_by_lot: dict[str, Decimal] = {code: ZERO for code, _ in LOTS}
    valued_hours: dict[str, Decimal] = booked.copy()
    collaborators: dict[str, Decimal] = {}
    values_by_person: dict[str, Decimal] = {}
    normalized_entries: list[dict[str, Any]] = []
    total_booked = ZERO
    total_value = ZERO
    for entry in entries:
        hours = _money(entry.get("hours"))
        raw_value = entry.get('value')
        has_value = raw_value not in (None, '')
        value = _money(raw_value)
        code = lookup.get(_key(entry.get('lot_code'))) or lookup.get(_key(entry.get('label'))) or UNCLASSIFIED_LOT
        if code in booked:
            booked[code] += hours
            value_by_lot[code] += value
            if has_value:
                valued_hours[code] += hours
        person = str(entry.get("person") or "").strip() or 'Non renseigné'
        collaborators[person] = collaborators.get(person, ZERO) + hours
        if has_value:
            values_by_person[person] = values_by_person.get(person, ZERO) + value
        total_booked += hours
        total_value += value
        normalized_entries.append(
            {
                "person": person,
                "label": entry.get("label"),
                "date": _jsonable(entry.get("date")),
                "hours": _number(hours),
                "value": _number(value) if has_value else None,
                "lot_code": code,
                "source": entry.get("source"),
                **({"validated": entry['validated']} if 'validated' in entry else {}),
            }
        )

    lots: list[dict[str, Any]] = []
    for code, label in LOTS:
        budget = _money(budgets.get(code, ZERO))
        booked_hours = _money(booked[code])
        remaining_hours = _money(remaining.get(code, ZERO))
        remaining_cost = _money(remaining_hours * value_by_lot[code] / valued_hours[code]) if valued_hours[code] else ZERO
        lots.append(
            {
                "code": code,
                "label": label,
                "budget_hours": _number(budget),
                "booked_hours": _number(booked_hours),
                "remaining_hours": _number(remaining_hours),
                "result_hours": _number(
                    _money(budget - booked_hours - remaining_hours)
                ),
                "booked_value": _number(_money(value_by_lot[code])),
                "remaining_cost": _number(remaining_cost),
            }
        )

    total_budget = (
        _money(hours_budget) if _decimal(hours_budget) != ZERO else _money(
            sum((budgets.get(code, ZERO) for code, _ in LOTS), ZERO)
        )
    )
    total_remaining = _money(
        sum((remaining.get(code, ZERO) for code, _ in LOTS), ZERO)
    )
    total_booked = _money(total_booked)
    total_value = _money(total_value)
    return {
        "lots": lots,
        "collaborators": [
            {"person": person, "hours": _number(_money(hours)),
             "booked_value": _number(values_by_person[person]) if person in values_by_person else None}
            for person, hours in sorted(
                collaborators.items(), key=lambda item: (-item[1], item[0].casefold())
            )
        ],
        "entries": normalized_entries,
        "total": {
            "budget_hours": _number(total_budget),
            "booked_hours": _number(total_booked),
            "remaining_hours": _number(total_remaining),
            "result_hours": _number(
                _money(total_budget - total_booked - total_remaining)
            ),
            "booked_value": _number(total_value) if values_by_person or not normalized_entries else None,
        },
    }


def financial_view(
    sales_price: object,
    purchases: Mapping[str, Any],
    time: Mapping[str, Any],
) -> dict[str, Any]:
    """Situation financière à terminaison, avec les règles XPilot."""
    price = _money(sales_price)
    has_budget = purchases.get('purchase_budget') is not None
    has_purchases = purchases.get('purchase_actual') is not None
    purchase_budget = _money(purchases.get("purchase_budget"))
    purchase_actual = _money(purchases.get("purchase_actual"))
    purchase_remaining = _money(purchases.get("purchase_remaining"))
    purchase_cost = _money(purchase_actual + purchase_remaining)

    total = time.get("total") or {}
    hours_budget = _money(total.get("budget_hours"))
    hours_booked = _money(total.get("booked_hours"))
    hours_remaining = _money(total.get("remaining_hours"))
    hours_result = _money(hours_budget - hours_booked - hours_remaining)

    has_hours_cost = total.get('booked_value') is not None
    remaining_cost = sum((_money(lot['remaining_cost']) for lot in time.get('lots', ())), ZERO)
    hours_cost = _money(_money(total.get('booked_value')) + remaining_cost)

    projected_total_cost = _money(purchase_cost + hours_cost)
    final_margin = _money(price - projected_total_cost)
    has_costs = has_purchases and has_hours_cost
    has_margin = has_costs and price > ZERO
    margin_rate = _rate(final_margin, price) if has_margin else None
    return {
        "sales_price": _number(price) if sales_price is not None else None,
        "purchase_budget": _number(purchase_budget) if has_budget else None,
        "purchase_actual": _number(purchase_actual) if has_purchases else None,
        "purchase_remaining": _number(purchase_remaining),
        "purchase_cost": _number(purchase_cost) if has_purchases else None,
        "purchase_result": _number(_money(purchase_budget - purchase_cost)) if has_budget and has_purchases else None,
        "hours_budget": _number(hours_budget),
        "hours_booked": _number(hours_booked),
        "hours_remaining": _number(hours_remaining),
        "hours_result": _number(hours_result),
        "hours_cost": _number(hours_cost) if has_hours_cost else None,
        "projected_total_cost": _number(projected_total_cost) if has_costs else None,
        "final_margin": _number(final_margin) if has_margin else None,
        "final_margin_rate": None if margin_rate is None else _number(margin_rate),
    }
