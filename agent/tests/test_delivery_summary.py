"""Bilan de livraison : appariement PO/BL, couverture en valeur et refus sûrs."""

import json

from backend.app.services import project_delivery_summary as delivery

PO_ITEMS = [
    "1 123456 - KOM - Texte 15% 2025-07-22 1 Each 15,000.00 15,000.00",
    "2 123456 - TUT 2 - Texte 85% 2026-07-10 1 Each 85,000.00 85,000.00",
]
# Section « Added Lines » d'un bon réel : la ligne nouvelle est repérée par
# « Ajout », les lignes de base sont recopiées avec une date différente.
ADDED_LINES = [
    "3 CP1 Ajout chose 2026-05-29 1 Piece 4,310.00 4,310.00",
    "1 123456 - KOM - Texte 15% 2025-06-30 1 Each 15,000.00 15,000.00",
    "2 123456 - TUT 2 - Texte 85% 2026-06-30 1 Each 85,000.00 85,000.00",
]
BL_ITEMS = [
    "1 ETUDES KOM 1,000 0,000",
    "2 12345D6789 Ind.ATUT2 0,400 0,600",
    "CP1 3 1,000 UN 0,000",
]
FA_ITEMS = [
    "1 ETUDES KOM 1,000 0,000",
    "2 12345D6789 Ind.ATUT2 0,600 0,400",
    "CP1 3 1,000 UN 0,000",
]


def purchase_order(items=None, *, base_total="100,000.00", modified_total="104,310.00",
                   reference="DL12345-2", added_lines=None):
    """Commande sur deux pages : numéro PO avant l'en-tête, totaux puis ajouts."""
    items = list(PO_ITEMS if items is None else items)
    added = list(ADDED_LINES if added_lines is None else added_lines)
    first = ["Po number " + reference, "PURCHASE ORDER", "Date 2025-07-22", *items]
    second = []
    if base_total is not None:
        second.append(f"| Total net value excluding EUR {base_total} |")
    if modified_total is not None:
        second.append(f"taxes EUR {modified_total}")
    if added:
        second.append("Added Lines")
        second.extend(added)
    pages = ["\n".join(first)]
    if second:
        pages.append("\n".join(second))
    return pages


def delivery_note(reference="BLTEST-25-12345", order="DL12345-2", items=None,
                  client_reference="COMCLIENT-2025-00001", extra=None):
    lines = [
        "Livraison n° : " + reference,
        "Date livraison : 12/01/2026",
        "Livraison : Livré à : 44340 VILLE",
    ]
    if client_reference:
        lines.append("Commande n° : " + client_reference)
    lines.append("Réf. commande client : " + order + " 44340 VILLE")
    lines.extend(BL_ITEMS if items is None else items)
    # Mentions légales du pied de page : des montants y figurent sans que le BL
    # soit une facture.
    lines.extend([
        "SARL Kiara - Téléphone : 01 23 45 67 89",
        "Capital social : 1 000 000,00 EUR",
        "12, rue des Lilas, 44340 VILLE",
    ])
    if extra:
        lines.extend(extra)
    return "\n".join(lines)


def invoice(reference="FA-2026-001", order="DL12345-2", items=None):
    lines = ["Facture n° : " + reference, "Réf. commande client : " + order]
    lines.extend(FA_ITEMS if items is None else items)
    return "\n".join(lines)


def standard():
    return delivery.summarize([*purchase_order(), delivery_note()])


def test_coverage_is_value_weighted_and_never_publishes_prices():
    result = standard()

    assert result["basis"] == "bl_value_weighted"
    # base : (15 000 x 1 + 85 000 x 0,4) / 100 000 ; modifié : + 4 310 x 1
    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["complete"] is False
    assert result["unjustified"] == []
    assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]
    assert result["delivery_notes_without_price"] == ["BLTEST-25-12345"]
    assert [(row["line"], row["code"], row["scope"], row["delivered"], row["remaining"])
            for row in result["lines"]] == [
        ("1", "KOM", "base", 1.0, 0.0),
        ("2", "TUT2", "base", 0.4, 0.6),
        ("3", "CP1", "added", 1.0, 0.0),
    ]
    assert [row["coverage"] for row in result["lines"]] == [100.0, 40.0, 100.0]
    assert all("price" not in row for row in result["lines"])


def test_summary_is_deterministic_json_without_money_names_or_dates():
    result = standard()

    first = json.dumps(result, sort_keys=True)
    second = json.dumps(delivery.summarize([*purchase_order(), delivery_note()]),
                        sort_keys=True)
    assert first == second
    for leaked in ("15,000", "85,000", "4,310", "100,000", "104,310", "EUR",
                   "2025", "2026", "ETUDES", "Texte", "Capital", "Téléphone"):
        assert leaked not in first


def test_partial_delivery_notes_are_accumulated_and_duplicates_ignored():
    first = delivery_note("BLTEST-25-1", items=[
        "1 ETUDES KOM 1,000 0,000",
        "2 12345D6789 Ind.ATUT2 0,200 0,800",
        "CP1 3 1,000 UN 0,000",
    ])
    second = delivery_note("BLTEST-25-2", items=["TUT2 2 0,200 UN 0,600"])
    result = delivery.summarize([*purchase_order(), first, second, first])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["delivery_notes_without_price"] == ["BLTEST-25-1", "BLTEST-25-2"]
    assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]


def test_order_reference_may_use_the_base_number():
    result = delivery.summarize([
        *purchase_order(),
        delivery_note(order="DL12345"),
    ])
    assert result["coverage"]["modified"] == 51.11


def test_client_order_reference_has_priority_over_customer_number():
    note = delivery_note(client_reference="COMCLIENT-2025-00001", order="DL12345-2")
    assert delivery.summarize([*purchase_order(), note])["coverage"]["base"] == 49.0

    generic_only = "\n".join(line for line in note.splitlines()
                             if not line.startswith("Réf. commande client"))
    assert delivery.summarize([*purchase_order(), generic_only]) == {}


def test_without_added_line_single_total_is_enough():
    result = delivery.summarize([
        *purchase_order(added_lines=[], base_total="100,000.00", modified_total=None),
        delivery_note(items=BL_ITEMS[:2]),
    ])
    assert result["coverage"] == {"base": 49.0, "modified": 49.0}
    assert all(row["scope"] == "base" for row in result["lines"])


def test_added_lines_beyond_eighteen_are_still_supported():
    items = [f"{index} 123456 - REF{index:02d} - Texte 10% 2025-07-22 1 Each "
             f"1 000,00 1 000,00" for index in range(1, 21)]
    added = ["21 CP9 Ajout livraison 2026-05-29 1 Piece 2 000,00 2 000,00"]
    result = delivery.summarize([
        *purchase_order(items=items, added_lines=added,
                        base_total="20 000,00", modified_total="22 000,00"),
        delivery_note(items=["1 ETUDES REF01 1,000 0,000"]),
    ])

    assert len(result["lines"]) == 21
    assert result["coverage"] == {"base": 5.0, "modified": 4.55}
    assert [row["scope"] for row in result["lines"]].count("added") == 1


def test_missing_totals_are_refused():
    assert delivery.summarize([
        *purchase_order(base_total=None, modified_total=None),
        delivery_note(),
    ]) == {}


def test_incoherent_totals_are_refused():
    assert delivery.summarize([
        *purchase_order(base_total="100,000.00", modified_total="999,999.00"),
        delivery_note(),
    ]) == {}


def test_unmarked_addition_is_ambiguous_and_refused():
    items = [*PO_ITEMS, "3 CP1 Complement 2026-05-29 1 Piece 4,310.00 4,310.00"]
    assert delivery.summarize([
        *purchase_order(items=items, added_lines=[]),
        delivery_note(),
    ]) == {}


def test_added_marker_without_matching_base_total_is_refused():
    assert delivery.summarize([
        *purchase_order(base_total="99,000.00"),
        delivery_note(),
    ]) == {}


def test_missing_delivery_note_is_not_applicable():
    assert delivery.summarize(purchase_order()) == {}
    assert delivery.summarize([]) == {}
    assert delivery.summarize(["Texte sans rapport"]) == {}


def test_priced_delivery_note_is_refused_to_avoid_billing_confusion():
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(extra=["Total EUR 104,310.00"]),
    ]) == {}


def test_legal_mentions_do_not_reject_a_complete_delivery_note():
    result = standard()
    assert result["delivery_notes_without_price"] == ["BLTEST-25-12345"]


def test_mismatched_order_reference_is_ignored_not_concatenated():
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(reference="BLTEST-99-00001", order="DL99999"),
    ]) == {}
    result = delivery.summarize([
        *purchase_order(),
        delivery_note(reference="BLTEST-99-00001", order="DL99999"),
        delivery_note(),
    ])
    assert result["delivery_notes_without_price"] == ["BLTEST-25-12345"]


def test_foreign_document_is_not_concatenated_to_the_delivery_note():
    note = delivery_note() + "\nCGV\n1 ETUDES KOM 5,000 0,000"
    result = delivery.summarize([*purchase_order(), note])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]


def test_delivery_note_identifier_requires_a_number_and_is_not_a_date():
    prose = "\n".join([
        "Livraison : Livré à : 44340 VILLE",
        "Date livraison : 12/01/2026",
        "1 ETUDES KOM 1,000 0,000",
    ])
    assert delivery.summarize([*purchase_order(), prose]) == {}
    dated = "\n".join(["Livraison n° : 12/01/2026", "1 ETUDES KOM 1,000 0,000"])
    assert delivery.summarize([*purchase_order(), dated]) == {}


def test_invoice_without_delivery_note_is_unjustified():
    result = delivery.summarize([*purchase_order(), invoice()])

    assert result["coverage"] == {"base": 0.0, "modified": 0.0}
    assert result["complete"] is False
    assert result["delivery_notes_without_price"] == []
    assert result["unjustified"] == [
        {"line": "1", "code": "KOM", "quantity": 1.0},
        {"line": "2", "code": "TUT2", "quantity": 0.6},
        {"line": "3", "code": "CP1", "quantity": 1.0},
    ]


def test_invoice_quantity_above_delivery_is_unjustified():
    result = delivery.summarize([*purchase_order(), delivery_note(), invoice()])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["unjustified"] == [{"line": "2", "code": "TUT2", "quantity": 0.2}]
    assert [row["invoiced"] for row in result["lines"]] == [1.0, 0.6, 1.0]


def test_ambiguous_or_unknown_line_code_is_refused():
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(items=[
            "1 ETUDES KOM 1,000 0,000",
            "2 12345D6789 Ind.AZZZ 0,400 0,600",
        ]),
    ]) == {}


def test_conflicting_duplicate_purchase_lines_are_refused():
    conflicting = ["1 123456 - KOM - Texte 15% 22/07/2025 2,000 Each 15 000,00 15 000,00"]
    assert delivery.summarize([
        *purchase_order(added_lines=conflicting),
        delivery_note(),
    ]) == {}


def test_duplicate_purchase_lines_with_another_date_are_accepted():
    assert standard()["coverage"] == {"base": 49.0, "modified": 51.11}
    assert len(standard()["lines"]) == 3


def test_delivery_note_without_valid_lines_is_refused():
    header_only = "\n".join([
        "Livraison n° : BLVIDE-25-1",
        "Réf. commande client : DL12345-2",
        "Aucune ligne de livraison",
    ])
    assert delivery.summarize([*purchase_order(), header_only]) == {}
    # Une pièce vide n'efface pas les lignes réellement livrées par une autre.
    partial = delivery.summarize([
        *purchase_order(),
        header_only,
        delivery_note(items=["1 ETUDES KOM 1,000 0,000"]),
    ])
    assert partial["delivery_notes_without_price"] == ["BLTEST-25-12345"]
    assert partial["coverage"]["base"] == 15.0


def test_weight_totals_are_delivery_totals_not_prices():
    note = delivery_note(extra=[
        "Poids net total : 0",
        "Poids brut total : 0",
        "Poids net total (kg) : 12,50",
    ])
    result = delivery.summarize([*purchase_order(), note])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["delivery_notes_without_price"] == ["BLTEST-25-12345"]


def test_order_reference_without_digits_is_ignored():
    note = "\n".join([
        "Livraison n° : BLTEST-25-12345",
        "Réf Commande : Etablissement de Nantes",
        "Commande n° : DL12345-2",
        *BL_ITEMS,
    ])
    assert delivery.summarize([*purchase_order(), note])["coverage"]["base"] == 49.0

    nameless = "\n".join([
        "Livraison n° : BLTEST-25-12345",
        "Réf Commande : Etablissement de Nantes",
        *BL_ITEMS,
    ])
    assert delivery.summarize([*purchase_order(), nameless]) == {}


def test_price_with_comma_decimals_is_refused():
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(extra=["1 ETUDES KOM 1,000 0,000 15 000,00"]),
    ]) == {}
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(extra=["Prix unitaire 15 000,00"]),
    ]) == {}
    assert delivery.summarize([
        *purchase_order(),
        delivery_note(extra=["Total HT 84 310,00"]),
    ]) == {}


def test_following_file_without_header_is_not_appended_to_the_delivery_note():
    result = delivery.summarize([
        *purchase_order(),
        delivery_note(),
        "1 ETUDES KOM 0,500 0,500",
        "1 AUTRE PIECE 2,000 0,000",
    ])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]


def test_delivery_note_continuation_page_must_repeat_its_header():
    first = delivery_note(items=BL_ITEMS[:2])
    second = "Livraison n° : BLTEST-25-12345\nCP1 3 1,000 UN 0,000"
    result = delivery.summarize([*purchase_order(), first, second])

    assert result["coverage"] == {"base": 49.0, "modified": 51.11}
    assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]


def test_purchase_order_continuation_page_without_header_is_kept():
    result = standard()

    assert ("3", "CP1", "added", 1.0) in [
        (row["line"], row["code"], row["scope"], row["delivered"])
        for row in result["lines"]
    ]
    # La page 2 du PO (totaux et ajouts, sans en-tête) est bien lue.
    assert result["coverage"] == {"base": 49.0, "modified": 51.11}


def test_final_acceptance_line_in_the_order_is_not_an_invoice():
    items = ["1 CP1 - FA Final Acceptance facture n° 4 2026-01-15 1 Each 4 000,00 4 000,00"]
    order = purchase_order(items=items, base_total="4 000,00", modified_total=None,
                           added_lines=[])
    note = delivery_note(order="DL12345-2", items=["CP1 1 1,000 UN 0,000"])
    result = delivery.summarize([*order, note])

    assert result["coverage"] == {"base": 100.0, "modified": 100.0}
    assert result["complete"] is True
    assert [(row["line"], row["code"], row["invoiced"]) for row in result["lines"]] == [
        ("1", "CP1", 0.0),
    ]


def test_format_summary_is_french_and_non_financial():
    text = delivery.format_summary(standard())

    assert "49,00" in text and "51,11" in text
    assert "BL" in text and "TUT2" in text and "0,6" in text
    assert "€" not in text and "EUR" not in text
    assert "15" not in text


def test_format_summary_handles_empty_result():
    text = delivery.format_summary({})
    assert "indisponible" in text


# Pièces synthétiques supplémentaires : une déclaration CE, une feuille LOP
# « points ouverts » et une note qui parle de commande sans en être une.
CE_DOCUMENT = "\n".join([
    "DÉCLARATION CE DE CONFORMITÉ",
    "Réf : KIA-CE-2026",
    "SN : 001",
    "Pied de page : DCE-2026-041",
])
LOP_SHEET = "\n".join([
    "Page 1 Feuille : Points ouverts",
    "A11 = 186 | B11 = 2026-07-01 | C11 = Equipe | D11 = issu du V&V plan, "
    "PO non recue | G11 = 1 | H11 = Action identifiee",
    "A12 = 187 | B12 = 2026-07-01 | D12 = issu du V&V plan | G12 = 4 | H12 = Solde",
    "A13 = 188 | B13 = 2026-07-02 | D13 = bon de commande non recu | G13 = 2",
])
PARASITE_NOTE = "\n".join([
    "Réunion du 12/01/2026",
    "PO n° 98765 reste à confirmer",
    "PO non recue a ce jour",
])


def test_lop_sheet_cells_mentioning_an_order_are_not_a_purchase_order():
    # « PO non reçue » dans une cellule D ne doit pas créer de commande : la
    # feuille n'est lue que comme points LOP, sans aucun bilan de livraison.
    assert delivery.summarize([LOP_SHEET]) == {
        "lop": {"non_closed": [186, 188], "count": 2, "b6": None,
                "conflict": False, "conflict_points": []},
    }
    assert delivery._segments([LOP_SHEET])[0] == []


def test_combined_order_delivery_note_ce_and_lop_keep_the_same_coverage():
    order, note = purchase_order(), delivery_note()
    orders = [
        [*order, note, CE_DOCUMENT, LOP_SHEET],
        [CE_DOCUMENT, LOP_SHEET, *order, note],
        [note, *order, LOP_SHEET, CE_DOCUMENT],
        [LOP_SHEET, CE_DOCUMENT, note, *order],
    ]
    for pieces in orders:
        result = delivery.summarize(pieces)
        assert result["coverage"] == {"base": 49.0, "modified": 51.11}
        assert result["remaining"] == [{"line": "2", "code": "TUT2", "quantity": 0.6}]
        assert result["delivery_notes_without_price"] == ["BLTEST-25-12345"]
        assert result["ce"] == {"declarations": 1, "serials": ["001"]}
        assert result["lop"]["non_closed"] == [186, 188]
        assert "PO" not in json.dumps(result)


def test_parasite_order_mention_in_another_piece_never_replaces_the_order():
    # Une note qui commence par « PO n° ... » garde son propre segment : la
    # couverture de la vraie commande reste lisible et identique.
    assert delivery.summarize([*purchase_order(), delivery_note(),
                               PARASITE_NOTE])["coverage"] == {
        "base": 49.0, "modified": 51.11}
    assert delivery.summarize([*purchase_order(), delivery_note(), CE_DOCUMENT,
                               PARASITE_NOTE, LOP_SHEET])["coverage"] == {
        "base": 49.0, "modified": 51.11}


def test_parasite_order_header_keeps_its_own_segment():
    documents, _, _ = delivery._segments([*purchase_order(), PARASITE_NOTE])
    assert len(documents) == 2
    assert delivery._parse_po(PARASITE_NOTE.splitlines()) is None


def test_other_pieces_alone_are_not_deliveries():
    assert delivery.summarize([PARASITE_NOTE]) == {}
    assert delivery.summarize([CE_DOCUMENT]) == {
        "ce": {"declarations": 1, "serials": ["001"]}}


def test_each_line_keeps_its_delivery_notes_and_reported_remainders():
    order = purchase_order(
        items=["1 123456 - KOM - Texte 100% 2025-07-22 1 Each 10 000,00 10 000,00"],
        base_total="10 000,00", modified_total=None, added_lines=[])
    first = delivery_note("BL-A-1", items=["1 ETUDES KOM 0,300 0,700"])
    second = delivery_note("BL-B-2", items=["1 ETUDES KOM 0,300 0,400"])

    row = delivery.summarize([*order, first, second])["lines"][0]

    assert row["scope"] == "base"
    assert row["delivered"] == 0.6
    # Les restes indiqués par les BL ne sont jamais sommés (0,7 + 0,4 = 1,1).
    assert row["delivery_notes"] == [
        {"reference": "BL-A-1", "delivered": 0.3, "remaining_reported": 0.7},
        {"reference": "BL-B-2", "delivered": 0.3, "remaining_reported": 0.4},
    ]
    # Le reliquat de ligne reste le cumul commandé - livré.
    assert row["remaining"] == 0.4


def test_single_delivery_note_is_not_confused_with_quantity_ordered():
    order = purchase_order(
        items=["1 123456 - KOM - Texte 100% 2025-07-22 4 Each 10 000,00 10 000,00"],
        base_total="10 000,00", modified_total=None, added_lines=[])
    note = delivery_note("BL-A-1", items=["1 ETUDES KOM 2,500 1,500"])

    row = delivery.summarize([*order, note])["lines"][0]

    assert row["quantity"] == 4.0 and row["delivered"] == 2.5
    assert row["delivery_notes"] == [
        {"reference": "BL-A-1", "delivered": 2.5, "remaining_reported": 1.5},
    ]
    assert row["remaining"] == 1.5


def test_line_weights_are_six_decimal_percentages_with_added_excluded_from_base():
    result = standard()

    rows = result["lines"]
    assert [(row["line"], row["scope"], row["weight_base"], row["weight_modified"])
            for row in rows] == [
        ("1", "base", 15.0, 14.380213),
        ("2", "base", 85.0, 81.487873),
        ("3", "added", 0.0, 4.131914),
    ]
    assert abs(sum(row["weight_base"] for row in rows) - 100.0) < 1e-6
    assert abs(sum(row["weight_modified"] for row in rows) - 100.0) < 1e-6


def test_contributions_recompute_coverage_from_weights_without_any_amount():
    result = standard()

    rows = result["lines"]
    # poids en % x couverture de la ligne en % / 100, arrondi à 6 décimales.
    assert [(row["contribution_base_points"], row["contribution_modified_points"])
            for row in rows] == [
        (15.0, 14.380213),
        (34.0, 32.595149),
        (0.0, 4.131914),
    ]
    base_sum = sum(row["contribution_base_points"] for row in rows)
    modified_sum = sum(row["contribution_modified_points"] for row in rows)
    # La somme des contributions retrouve la couverture publiée, sans montant.
    assert abs(base_sum - result["coverage"]["base"]) < 0.01
    assert abs(modified_sum - result["coverage"]["modified"]) < 0.01
    text = json.dumps(rows, sort_keys=True)
    for leaked in ("15,000", "85,000", "4,310", "100,000", "104,310", "EUR"):
        assert leaked not in text


def test_reported_remainders_and_weights_never_publish_money_names_or_dates():
    result = standard()

    assert set(result["recalculation"]) == {
        "line_weight_base", "line_weight_modified", "coverage_base",
        "coverage_modified", "contribution_base_points",
        "contribution_modified_points", "coverage_base_sum",
        "coverage_modified_sum", "checks", "delivery_note_remaining",
    }
    assert "Decimal non arrondi" in result["recalculation"]["contribution_base_points"]
    assert "somme des contribution_base_points" in result["recalculation"]["coverage_base_sum"]
    assert "somme des contribution_modified_points" in (
        result["recalculation"]["coverage_modified_sum"])
    # Vérifier les poids n'est pas valider les montants, et rien ne conclut.
    checks = result["recalculation"]["checks"]
    assert "validerait les valeurs lues" in checks
    assert "arithmetique des poids" in checks
    assert "ne concluent" in checks
    assert "reception" in result["scope"] and "avancement" in result["scope"]
    text = json.dumps(result, sort_keys=True)
    for leaked in ("15,000", "85,000", "4,310", "100,000", "104,310", "EUR",
                   "2025", "2026", "ETUDES", "Texte", "DL12345", "COMCLIENT"):
        assert leaked not in text
    assert all("price" not in json.dumps(row) for row in result["lines"])


def test_livraison_table_reads_each_note_line_from_the_original_data():
    order = purchase_order(
        items=["1 123456 - KOM - Texte 100% 2025-07-22 4 Each 10 000,00 10 000,00"],
        base_total="10 000,00", modified_total=None, added_lines=[])
    note = delivery_note("BL-A-1", items=["1 ETUDES KOM 2,500 1,500"])

    livraison = delivery.summarize([*order, note])["livraison"]

    assert livraison["table"] == [{
        "reference": "BL-A-1",
        "line_po": "1",
        "line_bl": "1",
        "code_read": "KOM",
        "delivered": 2.5,
        "remaining_reported": 1.5,
    }]
    assert livraison["reading_conflicts"] == []


def test_livraison_table_keeps_each_note_quantities_separately():
    order = purchase_order(
        items=["1 123456 - KOM - Texte 100% 2025-07-22 1 Each 10 000,00 10 000,00"],
        base_total="10 000,00", modified_total=None, added_lines=[])
    first = delivery_note("BL-A-1", items=["1 ETUDES KOM 0,300 0,700"])
    second = delivery_note("BL-B-2", items=["1 ETUDES KOM 0,300 0,400"])

    table = delivery.summarize([*order, first, second])["livraison"]["table"]

    # Chaque bon garde sa quantité livrée et son reste, sans somme des restes.
    assert [(row["reference"], row["delivered"], row["remaining_reported"])
            for row in table] == [
        ("BL-A-1", 0.3, 0.7),
        ("BL-B-2", 0.3, 0.4),
    ]
    assert all(row["code_read"] == "KOM" for row in table)


def test_livraison_key_states_the_line_number_key_and_normalized_limit():
    livraison = standard()["livraison"]

    assert "numero de ligne" in livraison["key"]
    assert "BL" in livraison["key"]
    assert "n'est pas a lui seul probant" in livraison["reading"]
    text = json.dumps(livraison, sort_keys=True)
    for leaked in ("15,000", "85,000", "100,000", "EUR", "2025", "2026",
                   "ETUDES", "Texte"):
        assert leaked not in text


def test_divergent_article_reading_cites_the_value_and_the_note():
    livraison = standard()["livraison"]

    # Le code lu sur le BL diffère du code normalisé de la commande : la
    # divergence est citée avec sa valeur et le bon concerné.
    assert livraison["reading_conflicts"] == [{
        "reference": "BLTEST-25-12345",
        "line_po": "2",
        "field": "code",
        "po_value": "TUT2",
        "read_value": "Ind.ATUT2",
    }]
    assert [row["code_read"] for row in livraison["table"]] == [
        "KOM", "Ind.ATUT2", "CP1"]


def test_delivery_note_line_number_differing_from_the_order_is_cited():
    order = purchase_order(
        items=["1 123456 - KOM - Texte 100% 2025-07-22 4 Each 10 000,00 10 000,00"],
        base_total="10 000,00", modified_total=None, added_lines=[])
    note = delivery_note("BL-A-1", items=["7 ETUDES KOM 2,500 1,500"])

    livraison = delivery.summarize([*order, note])["livraison"]

    assert livraison["table"][0]["line_po"] == "1"
    assert livraison["table"][0]["line_bl"] == "7"
    assert livraison["reading_conflicts"] == [{
        "reference": "BL-A-1",
        "line_po": "1",
        "field": "line",
        "po_value": "1",
        "read_value": "7",
    }]


def test_sensitive_reading_is_not_reproduced_in_the_table():
    assert delivery._code_read("Ind.ATUT2") == "Ind.ATUT2"
    assert delivery._code_read("KOM") == "KOM"
    assert delivery._code_read("Dupont") == ""
    assert delivery._code_read("Reception") == ""


def test_livraison_notes_contain_no_instruction_or_dictated_answer():
    text = json.dumps(standard()["livraison"], sort_keys=True).lower()

    for word in ("doit", "doivent", "conclure", "solde", "verdict", "corriger"):
        assert word not in text
