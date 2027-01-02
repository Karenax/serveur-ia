"""Déclarations CE lues par document entier et points LOP non clos.

Les textes de ces tests sont synthétiques : aucun nom, montant ni donnée réelle.
"""

from backend.app.services import project_delivery_summary as delivery

PADDING = "\n".join("Caractéristique technique " + "x" * 60 for _ in range(12))


def ce_document(serial="001", reference="KIA-CE-2026", footer="DCE-2026-041"):
    """Déclaration dont la référence, la série et le pied DCE sont éloignés."""
    return "\n".join([
        "DÉCLARATION CE DE CONFORMITÉ",
        "Réf : " + reference,
        "SN : " + serial,
        PADDING,
        "Pied de page : " + footer,
        "Zone de marquage",
    ])


LOP_SHEET = "\n".join([
    "Feuille : LOP suivi des points",
    "A11 = N° | B11 = Désignation | G11 = Statut | H11 = Action | K11 = Clôture",
    "A12 = 41 | B12 = Armoire | G12 = 2 | H12 = Action identifiée "
    "| K12 = Point clos pour le fournisseur",
    "A13 = 42 | B13 = Coffret | G13 = 4 | H13 = En cours de traitement | K13 = En attente",
    "A14 = 43 | B14 = Câblage | G14 = 1 | H14 = Soldé | K14 = Point clos pour le lot 4",
    "A15 = 44 | B15 = Chemins de câbles | G15 = 3 "
    "| H15 = Action en cours de finalisation | K15 = ",
    "A6 = Points non clos extraits | B6 = 3",
])


def test_ce_declarations_are_read_on_the_whole_document():
    result = delivery.summarize([ce_document("001"), ce_document("002")])

    # La fenêtre de 400 caractères est levée : le pied DCE reste lu.
    assert result["ce"] == {"declarations": 2, "serials": ["001", "002"]}


def test_ce_declarations_are_deduplicated_and_keep_leading_zeros():
    document = ce_document("007")

    assert delivery.summarize([document, document])["ce"] == {
        "declarations": 1, "serials": ["007"]}


def test_ce_document_without_dce_footer_or_reference_is_ignored():
    assert delivery.summarize([ce_document(footer="")]) == {}
    assert delivery.summarize([ce_document(reference="")]) == {}
    assert delivery.summarize(["SN : 001\nRéf : DCE-2026-041"]) == {}


def test_ce_format_summary_keeps_serial_zeros():
    text = delivery.format_summary({"ce": {"declarations": 2,
                                           "serials": ["001", "007"]}})
    assert "Déclarations CE : 2 | SN 001, 007." in text


def test_lop_reads_all_rows_and_keeps_open_action_despite_closed_column():
    result = delivery.summarize([LOP_SHEET])

    # 41 reste ouvert car H est ouverte, même si K le dit clos pour le fournisseur.
    assert result["lop"] == {"non_closed": [41, 42, 44], "count": 3, "b6": 3,
                             "conflict": True, "conflict_points": [41]}


def test_lop_conflict_lists_point_numbers_without_free_text():
    text = delivery.format_summary(delivery.summarize([LOP_SHEET]))

    assert "Points non clos extraits : 3 | B6 = 3" in text
    assert "points en conflit H/K : 41." in text
    for leaked in ("Armoire", "Coffret", "Câblage", "fournisseur", "lot 4"):
        assert leaked not in text


def test_lop_status_g_alone_is_enough_on_a_lop_sheet():
    sheet = "\n".join([
        "Feuille : LOP points ouverts",
        "A12 = 41 | B12 = Repère | G12 = 2",
        "A13 = 42 | B13 = Repère | G13 = 4",
    ])
    result = delivery.summarize([sheet])

    assert result["lop"] == {"non_closed": [41], "count": 1, "b6": None,
                             "conflict": False, "conflict_points": []}


def test_lop_rows_without_point_number_are_ignored():
    sheet = "\n".join([
        LOP_SHEET,
        "A16 = Total | G16 = 1 | H16 = Action identifiée",
        "A17 = Synthèse | G17 = 2 | H17 = Action identifiée",
    ])
    result = delivery.summarize([sheet])

    assert result["lop"]["non_closed"] == [41, 42, 44]
    assert result["lop"]["count"] == 3


def test_lop_summary_is_read_only_with_the_exact_label():
    without_label = "A6 = Points en attente | B6 = 45"
    with_label = "A6 = Points non clos extraits | B6 = 45"

    assert delivery.summarize([LOP_SHEET.replace(
        "A6 = Points non clos extraits | B6 = 3", without_label)])["lop"]["b6"] is None
    assert delivery.summarize([LOP_SHEET.replace(
        "A6 = Points non clos extraits | B6 = 3", with_label)])["lop"]["b6"] == 45


def test_other_sheet_types_do_not_create_points():
    text = "\n".join([
        "Feuille : Chiffrage",
        "A2 = 1 | B2 = Poste | G2 = 3 | H2 = Unité | K2 = 12",
        "A3 = 2 | B3 = Poste | G3 = 2 | H3 = Unité | K3 = 8",
    ])
    assert delivery.summarize([text]) == {}


def test_lop_sheet_is_counted_next_to_another_sheet_of_the_workbook():
    text = "\n".join([LOP_SHEET, "Feuille : Chiffrage",
                      "A2 = 1 | B2 = Poste | G2 = 3 | H2 = Unité"])
    result = delivery.summarize([text])

    assert result["lop"]["count"] == 3
    assert result["lop"]["non_closed"] == [41, 42, 44]


def test_lop_without_any_signal_is_not_read():
    # Feuille « Feuille : Suivi » sans libellé, statut H ni clôture K reconnus.
    text = "Feuille : Suivi\nA12 = 41 | B12 = Repère | G12 = 2"
    assert delivery.summarize([text]) == {}
