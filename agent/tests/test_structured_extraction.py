"""Tableaux de livraison PDF et lignes de tableur gardent leurs colonnes.

Les documents sont synthétiques : aucune donnée réelle n'est lue ni modifiée.
"""
import io

from openpyxl import Workbook

from app.services.library_extraction import _extract_local
from backend.app.services.cdc_extraction import (
    _extract_document_local,
    _extract_xlsx,
    _is_costing_header,
    _layout_rows,
)

BL_COLUMNS = (36, 110, 250, 310, 420)
ORDER_COLUMNS = (36, 100, 150, 330, 390, 470)


def _escape(text):
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _text_pdf(rows, columns):
    """PDF minimal dont chaque valeur est posée à l'abscisse de sa colonne."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
        NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica'),
        NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})
    page = writer.add_blank_page(width=595, height=842)
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'):
        DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
    parts, y = [], 780
    for values in rows:
        for x, value in zip(columns, values):
            if value:
                parts.append(f"BT /F1 8 Tf 1 0 0 1 {x} {y} Tm ({_escape(value)}) Tj ET")
        y -= 16
    stream = DecodedStreamObject()
    stream.set_data("\n".join(parts).encode("cp1252"))
    page[NameObject('/Contents')] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def _delivery_note():
    return _text_pdf([
        ("BON DE LIVRAISON FICTIF B-102",),
        ("Poste", "Article", "Qté", "Reste à livrer", "Commande"),
        ("P1", "Vis M8", "12", "", "CMD-4471"),
        ("P2", "Ecrou M8", "", "4", "CMD-4471"),
    ], BL_COLUMNS)


def _customer_order():
    return _text_pdf([
        ("COMMANDE CLIENT FICTIVE C-88",),
        ("N° ligne", "Référence", "Désignation", "Qté", "Prix unitaire", "Montant HT"),
        ("1", "ART-77", "Câble 3G2.5", "25", "12,40", "310,00"),
    ], ORDER_COLUMNS)


def _prose_note():
    return _text_pdf([
        ("NOTE FICTIVE",),
        ("Le poste de travail reçoit la commande client 4471",),
        ("Article 5 : vérifier le serrage avant la mise en service.",),
    ], BL_COLUMNS)


def _write(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_delivery_note_pdf_keeps_item_columns_and_remaining_quantity(tmp_path):
    path = _write(tmp_path, "bl.pdf", _delivery_note())
    pages = _extract_document_local(path, "bl.pdf")
    assert len(pages) == 1 and pages[0].physical_page == 1
    text = pages[0].text
    assert "Poste\tArticle\tQté\tReste à livrer\tCommande" in text
    assert "P1\tVis M8\t12\t\tCMD-4471" in text
    # La quantité est vide : le 4 reste dans la colonne « reste à livrer ».
    assert "P2\tEcrou M8\t\t4\tCMD-4471" in text
    # Une citation qui traverse les colonnes reste retrouvable (espaces libres).
    assert "p2 ecrou m8 4 cmd-4471" in " ".join(text.casefold().split())


def test_customer_order_pdf_keeps_line_and_price_columns(tmp_path):
    path = _write(tmp_path, "commande.pdf", _customer_order())
    text = _extract_document_local(path, "commande.pdf")[0].text
    assert "N° ligne\tRéférence\tDésignation\tQté\tPrix unitaire\tMontant HT" in text
    assert "1\tART-77\tCâble 3G2.5\t25\t12,40\t310,00" in text


def test_plain_pdf_without_costing_table_is_unchanged(tmp_path):
    path = _write(tmp_path, "note.pdf", _prose_note())
    text = _extract_document_local(path, "note.pdf")[0].text
    assert "\t" not in text
    assert "Le poste de travail reçoit la commande client 4471" in text
    assert "Article 5 : vérifier le serrage avant la mise en service." in text


def test_prose_mentions_are_not_mistaken_for_a_costing_header():
    assert _is_costing_header("Poste Article Qté Reste à livrer Commande")
    assert _is_costing_header("N° ligne Référence Désignation Qté Prix unitaire Montant HT")
    assert not _is_costing_header("Le poste de travail reçoit la commande client 4471")
    assert not _is_costing_header("Le prix de l'article 5 est indiqué dans l'annexe.")
    assert not _is_costing_header("Article et quantité disponibles pour la commande du site")


def test_layout_rows_keep_empty_column_and_whole_words():
    columns = (0, 10, 46, 54, 72)

    def place(values):
        line = ""
        for column, value in zip(columns, values):
            if value:
                line = line.ljust(column) + value
        return line

    layout = "\n".join([
        place(("Poste", "Article", "Qté", "Reste à livrer", "Commande")),
        "",
        place(("P2", "Ecrou M8 avec une observation longue", "", "4", "CMD-4471")),
    ])
    rows = _layout_rows(layout).splitlines()
    assert rows[0].split("\t") == ["Poste", "Article", "Qté", "Reste à livrer", "Commande"]
    # L'article déborde sur la colonne Qté vide : il n'est pas coupé en deux.
    assert rows[1].split("\t") == ["P2", "Ecrou M8 avec une observation longue", "", "4", "CMD-4471"]


def _observation_workbook():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Réception"
    sheet["B4"] = "Article"
    sheet["C4"] = "Qté"
    sheet["B5"] = "Vis M8"
    sheet["C5"] = 3
    sheet["D5"] = "Observation\nligne deux\nligne trois"
    sheet["B7"] = "Ecrou"
    return workbook


def test_library_sheet_row_keeps_wrapped_observation_and_real_locator(tmp_path):
    path = tmp_path / "suivi.xlsx"
    _observation_workbook().save(path)
    passages = _extract_local(path, "suivi.xlsx")
    assert [row["locator"]["range"] for row in passages] == ["B4:C4", "B5:D5", "B7:B7"]
    observation = passages[1]
    assert observation["locator"] == {"sheet": "Réception", "range": "B5:D5"}
    assert "D5=Observation ligne deux ligne trois" in observation["text"]
    assert "\n" not in observation["text"]
    assert passages[2]["text"] == "B7=Ecrou"


def test_cdc_sheet_cell_keeps_coordinate_line_for_wrapped_observation(tmp_path):
    path = tmp_path / "suivi.xlsx"
    _observation_workbook().save(path)
    page = _extract_xlsx(path)[0]
    assert page.printed_page == "Réception"
    lines = page.text.splitlines()
    assert lines[0] == "Feuille : Réception"
    assert "B5 = Vis M8 | C5 = 3 | D5 = Observation ligne deux ligne trois" in lines
    assert len(lines) == 4  # une ligne par ligne renseignée du classeur


def test_library_pdf_keeps_page_locator_and_item_columns(tmp_path):
    path = _write(tmp_path, "bl.pdf", _delivery_note())
    passages = _extract_local(path, "bl.pdf")
    assert passages[0]["locator"]["physical_page"] == 1
    assert "P1\tVis M8\t12\t\tCMD-4471" in passages[0]["text"]
