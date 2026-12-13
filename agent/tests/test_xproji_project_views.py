"""Parité des vues projet XProji avec les formules XPilot de référence."""

from decimal import Decimal

from backend.app.services import xproji_project_views as views


def sale(customer, status, order, designation, ordered, delivered, invoiced, credited):
    return {
        "Raison sociale": customer,
        "Statut ligne": status,
        "Numéro commande": order,
        "Désignation article": designation,
        "Date commande": "2026-12-01",
        "Montant ligne commande (devise société)": ordered,
        "Montant livré": delivered,
        "Montant facturé": invoiced,
        "Montant avoir": credited,
        "Devise commande": "EUR",
    }


def purchase(supplier, label, status, day, amount):
    return {
        "supplier": supplier,
        "label": label,
        "status": status,
        "date": day,
        "payload": {
            "Nom fournisseur": supplier,
            "Désignation article": label,
            "Statut ligne": status,
            "Date commande": day,
            "Montant ligne commande (devise société)": amount,
        },
    }


def entry(person, label, day, hours, code, value=0, source="pointage"):
    return {
        "person": person,
        "label": label,
        "date": day,
        "hours": hours,
        "lot_code": code,
        "value": value,
        "source": source,
    }


def test_sales_totals_rates_and_lines_match_xpilot():
    rows = [
        sale("Client A", "Livrée", "CMD-1", "Vis M8", "1 000,00", "800,00", "500,00", "0"),
        sale("Client B", "En cours", "CMD-2", "Écrou", "500", "0", "0", "100,00"),
    ]

    result = views.sales_view(rows, Decimal("5000"))

    assert result["ordered_amount"] == 1500.0
    assert result["delivered_amount"] == 800.0
    assert result["invoiced_amount"] == 500.0
    assert result["credited_amount"] == 100.0
    assert result["net_invoiced_amount"] == 400.0
    assert result["remaining_to_deliver"] == 700.0
    assert result["delivery_rate"] == 53.3
    assert result["invoicing_rate"] == 26.7
    assert [item["status"] for item in result["status_totals"]] == ["En cours", "Livrée"]
    assert len(result["sales_lines"]) == 2

    first = result["sales_lines"][0]
    assert first["customer"] == "Client A"
    assert first["order_number"] == "CMD-1"
    assert first["designation"] == "Vis M8"
    assert first["ordered_amount"] == 1000.0
    assert first["delivered_amount"] == 800.0
    assert first["payload"]["Montant livré"] == "800,00"
    assert views.sales_view([], 0)["delivery_rate"] is None
    assert views.sales_view([rows[1], rows[1]])['ordered_amount'] == 1000


def test_sales_view_accepts_xpilot_style_keys():
    rows = [
        {
            "customer": "Client C",
            "status": "Livrée",
            "order_number": "CMD-3",
            "designation": "Rondelle",
            "ordered_amount": 250,
            "delivered_amount": 250,
            "invoiced_amount": 250,
            "credited_amount": 0,
        }
    ]

    result = views.sales_view(rows, 250)

    assert result["ordered_amount"] == 250.0
    assert result["delivery_rate"] == 100.0
    assert result["invoicing_rate"] == 100.0
    assert result["sales_lines"][0]["customer"] == "Client C"


def test_purchases_view_uses_payload_amounts_and_raf():
    rows = [
        purchase("Fournisseur A", "Vis M8", "Confirmée", "2026-12-01", "600,00"),
        purchase("Fournisseur B", "Écrous", "En cours", "2026-12-02", "200,00"),
    ]
    remaining = [
        {"id": "r1", "supplier": "Fournisseur A", "label": "Reste vis",
         "remaining_amount": "150,00", "note": "Livraison janvier"},
        {"id": "r2", "supplier": "Fournisseur B", "label": "Reste écrous",
         "remaining_amount": 50, "note": None},
    ]

    result = views.purchases_view(rows, "1 000,00", remaining)

    assert result["purchase_budget"] == 1000.0
    assert result["purchase_actual"] == 800.0
    assert result["purchase_remaining"] == 200.0
    assert result["purchase_cost"] == 1000.0
    assert result["purchase_result"] == 0.0
    assert result["supplier_totals"] == [
        {"supplier": "Fournisseur B", "actual_amount": 200.0},
        {"supplier": "Fournisseur A", "actual_amount": 600.0},
    ]
    assert result["purchase_lines"][0]["supplier"] == "Fournisseur A"
    assert result["purchase_lines"][0]["status"] == "Confirmée"
    assert result["purchase_lines"][0]["date"] == "2026-12-01"
    assert result["purchase_lines"][0]["missing_amount"] is False
    assert result["remaining_lines"][1] == {
        "id": "r2",
        "supplier": "Fournisseur B",
        "label": "Reste écrous",
        "remaining_amount": 50.0,
        "note": None,
    }


def test_purchases_without_payload_signal_missing_amount():
    rows = [{"supplier": "Ancien fournisseur", "label": "Ligne historique",
             "status": "Confirmée", "date": "2026-01-01"}]

    result = views.purchases_view(rows, 500, [])

    assert result["purchase_actual"] is None
    assert result["purchase_cost"] is None
    assert result["purchase_result"] is None
    assert result["purchase_lines"][0]["missing_amount"] is True
    assert result["purchase_lines"][0]["payload"] == {}


def test_time_view_matches_lot_budgets_and_totals():
    entries = [
        entry("Alice", "Management", "2026-12-01", "4", "management", "400"),
        entry("Bob", "Montage", "2026-12-02", "3,5", "Montage meca", "364,00"),
        entry("Chloé", "Divers", "2026-12-03", "2", "inconnu", "120"),
    ]

    result = views.time_view(
        entries,
        {"Management": "10", "montage_meca": 20},
        {"management": 2, "montage_meca": "5"},
    )

    lots = {lot["code"]: lot for lot in result["lots"]}
    assert len(result["lots"]) == 16
    assert lots["management"] == {
        "code": "management",
        "label": "Management",
        "budget_hours": 10.0,
        "booked_hours": 4.0,
        "remaining_hours": 2.0,
        "result_hours": 4.0,
        "booked_value": 400.0,
        "remaining_cost": 200.0,
    }
    assert lots["montage_meca"]["booked_hours"] == 3.5
    assert lots["montage_meca"]["result_hours"] == 11.5
    assert lots["3d"]["budget_hours"] == 0.0
    assert result["collaborators"] == [
        {"person": "Alice", "hours": 4.0, "booked_value": 400.0},
        {"person": "Bob", "hours": 3.5, "booked_value": 364.0},
        {"person": "Chloé", "hours": 2.0, "booked_value": 120.0},
    ]
    assert result["entries"][2]["lot_code"] == "non_classe"
    assert result["total"] == {
        "budget_hours": 30.0,
        "booked_hours": 9.5,
        "remaining_hours": 7.0,
        "result_hours": 13.5,
        "booked_value": 884.0,
    }


def test_time_view_accepts_explicit_total_budget():
    result = views.time_view(
        [entry("Alice", "Management", "2026-12-01", "1", "management", "100")],
        {"management": 5},
        {},
        hours_budget="12,5",
    )

    assert result["total"]["budget_hours"] == 12.5
    assert result["total"]["result_hours"] == 11.5


def test_financial_view_recomputes_hours_cost_and_margin():
    purchases = views.purchases_view(
        [
            purchase("Fournisseur A", "Vis", "Confirmée", "2026-12-01", "600"),
            purchase("Fournisseur B", "Écrous", "En cours", "2026-12-02", "200"),
        ],
        "1 000",
        [{"id": "r1", "supplier": "Fournisseur A", "label": None,
          "remaining_amount": "200", "note": None}],
    )
    time = views.time_view(
        [
            entry("Alice", "Management", "2026-12-01", "4", "management", "400"),
            entry("Bob", "Montage", "2026-12-02", "3", "montage_meca", "300"),
            entry("Chloé", "Divers", "2026-12-03", "2", "inconnu", "200"),
        ],
        {"management": 10, "montage_meca": 20},
        {"management": 2, "montage_meca": 5},
    )

    result = views.financial_view("5 000,00", purchases, time)

    assert result["sales_price"] == 5000.0
    assert result["purchase_cost"] == 1000.0
    assert result["purchase_result"] == 0.0
    assert result["hours_budget"] == 30.0
    assert result["hours_booked"] == 9.0
    assert result["hours_remaining"] == 7.0
    assert result["hours_result"] == 14.0
    # 900 € pointés + 2 h × 100 € + 5 h × 100 € de reste à faire.
    assert result["hours_cost"] == 1600.0
    assert result["projected_total_cost"] == 2600.0
    assert result["final_margin"] == 2400.0
    assert result["final_margin_rate"] == 48.0
    assert views.financial_view(0, purchases, time)["final_margin_rate"] is None
    assert views.financial_view(5000, purchases, time, coherent=False)["final_margin"] is None


def test_financial_view_parity_with_xpilot_reference_example():
    purchases = {
        "purchase_budget": 1200.0,
        "purchase_actual": 900.0,
        "purchase_remaining": 100.0,
    }
    time = {
        "lots": [
            {"booked_hours": 2.0, "remaining_hours": 1.0, "booked_value": 160.0, "remaining_cost": 80.0},
            {"booked_hours": 0.0, "remaining_hours": 3.0, "booked_value": 0.0, "remaining_cost": 0.0},
        ],
        "total": {
            "budget_hours": 10.0,
            "booked_hours": 2.0,
            "remaining_hours": 4.0,
            "booked_value": 160.0,
        },
    }

    situation = views.financial_view(2000, purchases, time)

    assert situation["purchase_cost"] == 1000.0
    assert situation["purchase_result"] == 200.0
    assert situation["hours_result"] == 4.0
    # Un lot sans taux rend la marge inconnue, pas plus optimiste.
    assert situation["actual_hours_cost"] == 160.0
    assert situation["hours_cost"] is None
    assert situation["projected_total_cost"] is None
    assert situation["final_margin"] is None
    assert situation["final_margin_rate"] is None



def test_partial_valuation_never_becomes_a_complete_financial_projection():
    entries = [entry("A", "3D", "2026-12-01", 4, "3d", "400"),
               entry("B", "3D", "2026-12-01", 6, "3d", None) | {"validated": False}]
    time = views.time_view(entries, {"3d": 20}, {"essais": 5})
    purchases = views.purchases_view([{"amount": 100}], 500, [])
    situation = views.financial_view(2000, purchases, time)
    assert time["total"]["booked_hours"] == 10
    assert time["coverage"]["provisional_hours"] == 6
    assert time["cost_coverage"]["confirmed_valued_hours"] == 4
    assert time["cost_coverage"]["remaining_unrated_hours"] == 5
    assert situation["actual_hours_cost"] is None
    assert situation["final_margin"] is None


def test_unparseable_amount_and_unestimated_work_are_not_zero():
    purchases = views.purchases_view([{"amount": "non disponible"}], 500)
    assert purchases["purchase_actual"] is None and purchases["purchase_remaining"] is None
    assert views.purchases_view([{"amount": 0}], 500, [])["purchase_cost"] == 0
    time = views.time_view([entry("A", "3D", "2026-12-01", 4, "3d", 400)], {"3d": 20})
    assert time["total"]["remaining_hours"] is None and time["total"]["result_hours"] is None
    assert views.sales_view([])["ordered_amount"] == 0
    assert views.sales_view([], observed=False)["ordered_amount"] is None


def test_duplicate_explicit_line_and_incomparable_currency_are_not_summed():
    row = sale("Client", "Livrée", "CMD-1", "Vis", "100", "80", "70", "0") | {"Ligne commande": "10"}
    assert views.sales_view([row, row])["net_invoiced_amount"] is None
    assert views.sales_view([row | {"Devise commande": "USD"}])["net_invoiced_amount"] is None
    assert views.sales_view([row | {"Statut ligne": "Annulée"}])["ordered_amount"] is None



def test_rounding_is_at_aggregation_and_not_at_every_input_row():
    rows = [entry("A", "3D", "2026-12-01", 1, "3d", "448,248"),
            entry("B", "3D", "2026-12-02", 1, "3d", "448,248"),
            entry("C", "3D", "2026-12-03", 1, "3d", "448,248")]
    total = views.time_view(rows, {"3d": 20})["total"]
    assert total["booked_value"] == 1344.74


def test_total_remaining_without_allocation_cannot_supply_a_rate():
    rows = [entry("A", "3D", "2026-12-01", 1, "3d", 100)]
    time = views.time_view(rows, {"3d": 20}, explicit_remaining_hours=2)
    purchases = views.purchases_view([{"amount": 100}], 500, [])
    assert time["total"]["remaining_hours"] == 2
    assert views.financial_view(1000, purchases, time)["final_margin"] is None
