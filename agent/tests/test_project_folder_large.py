"""Volumes et tri CAO de la lecture d'un dossier projet (fixtures synthétiques).

La lecture d'un fichier déjà présent dans le dossier projet ne dépend d'aucun
plafond de pages ni de cellules, alors que l'import CDC conserve les siens. Les
protections d'archive et de sandbox restent appliquées, et le tri CAO repose sur
les métadonnées logicielles et la géométrie, jamais sur un nom de fichier.
"""
import pytest

from backend.app.services import cdc_extraction
from backend.app.services.cdc_extraction import CdcExtractionError, _extract_pdf, _extract_xlsx
from backend.app.services.project_folder_reader import _extract_local, extract_file

# ---- Fixtures PDF minimales, sans dépendance externe -----------------------


def _pdf_literal(text):
    out = []
    for char in text:
        if char in "()\\":
            out.append("\\" + char)
        elif 32 <= ord(char) < 127:
            out.append(char)
        else:
            out.extend("\\%03o" % byte for byte in char.encode("cp1252"))
    return "".join(out)


def _pdf_content(lines):
    parts = ["BT", "/F1 10 Tf", "14 TL", "40 800 Td"]
    for index, line in enumerate(lines):
        if index:
            parts.append("T*")
        parts.append(f"({_pdf_literal(line)}) Tj")
    parts.append("ET")
    return "\n".join(parts).encode("ascii")


def pdf_bytes(pages, producer=None):
    """PDF minimal avec texte extractible et producteur facultatif."""
    count = len(pages)
    font_id = 3 + 2 * count
    info_id = font_id + 1
    objects = {
        1: b"<</Type/Catalog/Pages 2 0 R>>",
        2: (f"<</Type/Pages/Kids[{' '.join(f'{3 + 2 * index} 0 R' for index in range(count))}]"
            f"/Count {count}>>").encode("ascii"),
    }
    for index, page in enumerate(pages):
        width, height = page["size"]
        page_id = 3 + 2 * index
        stream = _pdf_content(page["lines"])
        objects[page_id] = (f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {width} {height}]"
                            f"/Resources<</Font<</F1 {font_id} 0 R>>>>"
                            f"/Contents {page_id + 1} 0 R>>").encode("ascii")
        objects[page_id + 1] = (b"<</Length " + str(len(stream)).encode("ascii")
                                + b">>stream\n" + stream + b"\nendstream")
    objects[font_id] = (b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica"
                        b"/Encoding/WinAnsiEncoding>>")
    if producer:
        objects[info_id] = (f"<</Producer ({_pdf_literal(producer)})"
                            f"/Creator ({_pdf_literal(producer)})>>").encode("ascii")
    raw = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(raw)
        raw += f"{object_id} 0 obj\n".encode("ascii") + objects[object_id] + b"\nendobj\n"
    start = len(raw)
    size = info_id + 1 if producer else font_id + 1
    raw += f"xref\n0 {size}\n".encode("ascii") + b"0000000000 65535 f \n"
    for object_id in range(1, size):
        raw += f"{offsets[object_id]:010d} 00000 n \n".encode("ascii")
    info = f"/Info {info_id} 0 R" if producer else ""
    raw += (f"trailer\n<</Size {size}/Root 1 0 R{info}>>\nstartxref\n{start}\n%%EOF\n"
            ).encode("ascii")
    return bytes(raw)


def write_pdf(path, pages, producer=None):
    path.write_bytes(pdf_bytes(pages, producer))
    return path


def write_workbook(path, cells):
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Suivi"
    for coordinate, value in cells.items():
        sheet[coordinate] = value
    workbook.save(path)
    return path


# ---- Volumes : aucun plafond en lecture dossier projet ---------------------


def test_folder_pdf_is_read_beyond_the_cdc_page_limit(tmp_path):
    pages = [{"size": (595, 842), "lines": [f"Compte rendu page {index}"]}
             for index in range(1, 2002)]
    path = write_pdf(tmp_path / "gros_dossier.pdf", pages)
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 2001
    assert "2000" not in result["reason"]
    assert "--- Page 2001 ---" in result["text"]


def test_cdc_pdf_keeps_its_page_limit_and_accepts_an_explicit_one(tmp_path, monkeypatch):
    monkeypatch.setattr(cdc_extraction, "MAX_PDF_PAGES", 2)
    path = write_pdf(tmp_path / "note.pdf", [
        {"size": (595, 842), "lines": [f"Page {index}"]} for index in range(1, 4)])
    with pytest.raises(CdcExtractionError, match="limité à 2 pages"):
        _extract_pdf(path)
    assert len(_extract_pdf(path, max_pages=None)) == 3
    assert len(_extract_pdf(path, max_pages=3)) == 3


def test_folder_workbook_is_read_beyond_the_cell_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(cdc_extraction, "MAX_EXTRACTED_CELLS", 3)
    path = write_workbook(tmp_path / "suivi.xlsx", {
        "A1": "Lot", "A2": "Études", "B1": "Heures", "B2": 12.5, "C3": "Validé"})
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    for expected in ("A1 = Lot", "B2 = 12.5", "C3 = Validé"):
        assert expected in result["text"]
    with pytest.raises(CdcExtractionError, match="Plus de 3 cellules"):
        _extract_xlsx(path)
    assert len(_extract_xlsx(path, max_cells=None)) == 1


# ---- Protections conservées hors des plafonds retirés ---------------------


def test_workbook_xml_decompression_gate_still_applies(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr("backend.app.services.project_folder_reader.MAX_XML_BYTES", 10)
    path = tmp_path / "classeur.xlsx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert "XML" in result["reason"]


def test_workbook_archive_entry_gate_still_applies(tmp_path, monkeypatch):
    import zipfile
    monkeypatch.setattr("backend.app.services.project_folder_reader.MAX_ARCHIVE_ENTRIES", 1)
    path = tmp_path / "classeur.xlsx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
        archive.writestr("xl/workbook.xml", "<workbook/>")
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert "parties" in result["reason"]


def test_extract_file_still_reads_through_the_sandbox(tmp_path, monkeypatch):
    from app.services import document_sandbox
    calls = {}

    def fake_extract(path, filename, kind):
        calls.update(path=path, filename=filename, kind=kind)
        return {"text": "Lu par la sandbox", "status": "read", "reason": "", "pages": 1}

    monkeypatch.setattr(document_sandbox, "extract", fake_extract)
    source = tmp_path / "note.pdf"
    source.write_bytes(b"%PDF-1.4\n")
    result = extract_file(source)
    assert result == {"text": "Lu par la sandbox", "status": "read", "reason": "", "pages": 1}
    assert calls["kind"] == "project_folder" and calls["filename"] == "note.pdf"


# ---- Tri CAO : métadonnées logicielles et géométrie ----------------------


def _sparse_cad_text():
    """Texte de plan sans cartouche complet : les marqueurs seuls ne concluent pas."""
    return ["ASSEMBLAGE 1234", "REPERE 5", "PORTE 120"]


@pytest.mark.parametrize("producer", [
    "CATIA V5 R2021", "SOLIDWORKS 2023 SP4", "Autodesk AutoCAD 2022",
    "DraftSight 2021", "Siemens NX 12",
])
def test_cad_software_plan_is_sorted_without_cartouche_markers(tmp_path, producer):
    path = write_pdf(tmp_path / "extrait.pdf", [
        {"size": (1191, 842), "lines": _sparse_cad_text()}], producer=producer)
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert result["pages"] == 1
    assert "Dessin technique" in result["reason"]
    assert "produit par" in result["reason"]


def test_cad_software_plan_without_text_is_reported_as_a_drawing(tmp_path):
    path = write_pdf(tmp_path / "muet.pdf", [{"size": (2384, 1684), "lines": []}],
                     producer="SolidWorks 2022")
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert "SolidWorks" in result["reason"]


def test_cad_software_prose_on_a_large_page_is_not_a_drawing(tmp_path):
    prose = [("Cette note décrit le déroulement complet de la réunion de lancement "
              "et les décisions prises avec le fournisseur. " * 25)]
    path = write_pdf(tmp_path / "note.pdf", [{"size": (1191, 1684), "lines": prose}],
                     producer="CATIA V5 R2021")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"]


def test_cad_software_on_a_normal_page_keeps_the_text(tmp_path):
    path = write_pdf(tmp_path / "note.pdf", [
        {"size": (595, 842), "lines": ["Réunion de chantier du 12 mars", "ASSEMBLAGE 1234"]}],
        producer="CATIA V5 R2021")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Réunion de chantier" in result["text"]


def test_unrelated_producer_is_not_a_drawing(tmp_path):
    path = write_pdf(tmp_path / "note.pdf", [
        {"size": (1191, 1684), "lines": _sparse_cad_text()}],
        producer="Microsoft Word 2019")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "ASSEMBLAGE" in result["text"]


def test_folder_pdf_triage_ignores_the_file_name(tmp_path):
    path = write_pdf(tmp_path / "plan_catia_solidworks_cao.pdf", [
        {"size": (595, 842), "lines": ["Note de service", "Le planning reste inchangé."]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Note de service" in result["text"]


# ---- Plans français et anglais : normes, cartouche, format et cotes --------


def _english_plan(dimensions=()):
    """Cartouche anglais : DRAWN, CHECKED, SST, SCALE et normes de cotation."""
    return ["DRAWN J. SMITH", "CHECKED M. DURAND", "SST", "SCALE 1:50",
            "ISO 2768-mK", "ASME Y14.5-2018", *dimensions]


def test_english_title_block_plan_is_sorted(tmp_path):
    path = write_pdf(tmp_path / "sheet.pdf", [{"size": (842, 1191), "lines":
        _english_plan(["45 mm", "120 mm", "M8x1.25", "R12.5"])}])
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert "norme ISO 2768" in result["reason"]
    assert "cartouche" in result["reason"]
    assert "format A3" in result["reason"]


def test_french_plan_with_cotation_norms_is_sorted(tmp_path):
    path = write_pdf(tmp_path / "plan.pdf", [{"size": (595, 842), "lines": [
        "CARTOUCHE", "INDICE C", "ECHELLE 1:25", "ISO 2768-mK", "ISO 1101",
        "TOLERANCE ±0,2", "VUE DE FACE", "COUPE A-A"]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert "ISO 2768" in result["reason"] and "ISO 1101" in result["reason"]
    assert "format A4" in result["reason"]


@pytest.mark.parametrize("size, label", [
    ((2384, 3370), "A0"), ((1684, 2384), "A1"), ((1191, 1684), "A2"),
    ((842, 1191), "A3"), ((595, 842), "A4")])
def test_iso_drawing_format_is_recognised(tmp_path, size, label):
    path = write_pdf(tmp_path / "feuille.pdf", [{"size": size, "lines": [
        "DRAWN A. MARTIN", "CHECKED B. PETIT", "SCALE 1:100",
        "ISO 2768-mK"]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert f"format {label}" in result["reason"]


def test_dense_dimensioned_plan_exceeds_the_word_ceiling(tmp_path):
    lines = ["CARTOUCHE", "INDICE D", "ECHELLE 1:20", "ISO 2768-mK",
             "VUE DE FACE", "TOLERANCE ±0,1"]
    lines += [f"{value} mm" for value in range(1, 131)]
    path = write_pdf(tmp_path / "plan_cote.pdf", [{"size": (842, 1191), "lines": lines}])
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert "cotes" in result["reason"]


def test_english_narrative_notice_is_preserved(tmp_path):
    notice = ("The general arrangement was drawn and checked by the design "
              "office before the review meeting. " * 30)
    path = write_pdf(tmp_path / "notice.pdf", [{"size": (842, 1191), "lines": [notice]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "general arrangement" in result["text"]


def test_english_sentences_near_a_title_block_are_not_a_drawing(tmp_path):
    path = write_pdf(tmp_path / "note.pdf", [{"size": (842, 1191), "lines": [
        "The layout was drawn and checked by the design office last week.",
        "The supplier confirmed that the delivery schedule is unchanged."]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "supplier confirmed" in result["text"]


def test_title_block_fields_alone_do_not_conclude(tmp_path):
    path = write_pdf(tmp_path / "feuille.pdf", [{"size": (842, 1191), "lines": [
        "DRAWN J. SMITH", "CHECKED M. DURAND", "SST"]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "DRAWN" in result["text"]


def test_cotation_norms_without_title_block_stay_readable(tmp_path):
    path = write_pdf(tmp_path / "specification.pdf", [{"size": (842, 1191), "lines": [
        "ISO 2768-mK", "ISO 1101", "Surface finish Ra 1,6", "Heat treatment",
        "12 mm", "45 mm"]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "ISO 2768" in result["text"]


def test_dimensions_alone_do_not_make_a_drawing(tmp_path):
    path = write_pdf(tmp_path / "releve.pdf", [{"size": (595, 842), "lines":
        [f"{value} mm" for value in range(1, 41)]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "40 mm" in result["text"]


def test_homogeneous_drawing_bundle_is_sorted(tmp_path):
    sheet = {"size": (842, 1191), "lines": [
        "DRAWN A. MARTIN", "CHECKED B. PETIT", "SST", "SCALE 1:50", "ISO 2768-m"]}
    path = write_pdf(tmp_path / "liasse.pdf", [sheet] * 5)
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["pages"] == 5
    assert "liasse homogène" in result["reason"]


def test_mixed_bundle_keeps_the_narrative(tmp_path):
    sheet = {"size": (842, 1191), "lines": [
        "DRAWN A. MARTIN", "CHECKED B. PETIT", "SST", "SCALE 1:50", "ISO 2768-m"]}
    note = {"size": (842, 1191), "lines": ["Compte rendu de réunion",
                                           "Le planning reste inchangé."]}
    path = write_pdf(tmp_path / "dossier.pdf", [sheet, note, sheet])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Compte rendu" in result["text"]
