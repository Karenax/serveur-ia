"""Lecture isolée des fichiers de dossier projet (fixtures synthétiques uniquement)."""
import json
import zipfile
from email.message import EmailMessage
from types import SimpleNamespace
from xml.sax.saxutils import escape

import pytest

from backend.app.services.project_folder_reader import STATUSES, _extract_local, extract_file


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


def pdf_bytes(pages):
    """PDF minimal avec texte extractible, sans dépendance externe."""
    count = len(pages)
    font_id = 3 + 2 * count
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
    raw = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(raw)
        raw += f"{object_id} 0 obj\n".encode("ascii") + objects[object_id] + b"\nendobj\n"
    start = len(raw)
    size = font_id + 1
    raw += f"xref\n0 {size}\n".encode("ascii") + b"0000000000 65535 f \n"
    for object_id in range(1, size):
        raw += f"{offsets[object_id]:010d} 00000 n \n".encode("ascii")
    raw += (f"trailer\n<</Size {size}/Root 1 0 R>>\nstartxref\n{start}\n%%EOF\n").encode("ascii")
    return bytes(raw)


def write_pdf(path, pages):
    path.write_bytes(pdf_bytes(pages))
    return path


WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PRESENTATION_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


def word_part(paragraphs):
    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
        for text in paragraphs)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{WORD_NS}"><w:body>{body}</w:body></w:document>')


def slide_part(paragraphs):
    body = "".join(
        f'<a:p><a:r><a:t>{escape(text)}</a:t></a:r></a:p>' for text in paragraphs)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<p:sld xmlns:p="{PRESENTATION_NS}" xmlns:a="{DRAWING_NS}"><p:cSld><p:spTree>'
            f'<p:sp><p:txBody>{body}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>')


def write_zip(path, parts):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return path


def result_keys():
    return {"text", "status", "reason", "pages"}


def record_launch(launched, command):
    """Ne retenir que le lancement du worker d'extraction.

    Sur Windows, ``icacls`` est appelé avant la copie pour abaisser le niveau
    d'intégrité du dossier temporaire : c'est un lancement légitime, distinct
    du lecteur de document que ces tests interdisent.
    """
    if any(str(part).endswith("extract_document_worker.py") for part in command):
        launched.append(command)


def test_pdf_text_is_kept_page_by_page(tmp_path):
    path = write_pdf(tmp_path / "compte_rendu.pdf", [
        {"size": (595, 842), "lines": ["Compte rendu de la réunion", "Décision : livrer en mars"]},
        {"size": (595, 842), "lines": ["Suite du compte rendu", "Action : relancer le fournisseur"]},
    ])
    result = _extract_local(path, path.name)
    assert set(result) == result_keys()
    assert result["status"] == "read"
    assert result["pages"] == 2
    assert result["text"].index("--- Page 1 ---") < result["text"].index("Décision")
    assert "--- Page 2 ---" in result["text"] and "relancer le fournisseur" in result["text"]


def test_pdf_pages_without_text_are_signalled(tmp_path):
    path = write_pdf(tmp_path / "mixte.pdf", [
        {"size": (595, 842), "lines": ["Première page utile"]},
        {"size": (595, 842), "lines": []},
        {"size": (595, 842), "lines": ["Troisième page utile"]},
    ])
    result = _extract_local(path, path.name)
    assert result["status"] == "partial"
    assert result["pages"] == 3
    assert "Page 2 (sans texte)" in result["text"]
    assert "sans texte : 2" in result["reason"]


def test_pdf_without_any_text_is_empty(tmp_path):
    path = write_pdf(tmp_path / "scanne.pdf", [{"size": (595, 842), "lines": []}])
    result = _extract_local(path, path.name)
    assert result["status"] == "empty"
    assert result["pages"] == 1
    assert result["text"] == ""


def test_corrupt_pdf_reports_error(tmp_path):
    path = tmp_path / "casse.pdf"
    path.write_bytes(b"ceci n'est pas un PDF")
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert result["reason"]


def test_technical_drawing_is_reported_without_detailed_read(tmp_path):
    path = write_pdf(tmp_path / "dessin.pdf", [{"size": (1191, 1684), "lines": [
        "CARTOUCHE", "INDICE B", "ECHELLE 1:20", "TOLERANCE ±0,1",
        "CAO / DAO", "VUE DE FACE"]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert result["pages"] == 1
    assert "Dessin technique" in result["reason"]


def test_large_page_with_prose_is_not_a_drawing(tmp_path):
    prose = ["Cette note décrit le déroulement complet de la réunion de lancement " * 30,
             "INDICE", "ECHELLE 1:20", "CAO"]
    path = write_pdf(tmp_path / "note.pdf", [{"size": (1191, 1684), "lines": prose}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"]


def test_drawing_like_filename_alone_is_not_a_drawing(tmp_path):
    path = write_pdf(tmp_path / "plan_cao_tolerance_echelle_indice.pdf", [{"size": (595, 842), "lines": [
        "Réunion de chantier du 12 mars", "Le planning reste inchangé."]}])
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Réunion de chantier" in result["text"]


def test_workbook_sheets_are_read(tmp_path):
    from openpyxl import Workbook
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Suivi"
    sheet["A1"] = "Lot"
    sheet["B2"] = "Études"
    second = workbook.create_sheet("Synthèse")
    second["A1"] = "Total heures"
    second["B1"] = 12.5
    path = tmp_path / "suivi.xlsx"
    workbook.save(path)
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 2
    assert "Feuille Suivi" in result["text"] and "A1 = Lot" in result["text"]
    assert "Synthèse" in result["text"] and "12.5" in result["text"]


def test_word_document_is_read(tmp_path):
    path = write_zip(tmp_path / "note.docx", {"word/document.xml": word_part([
        "Objet : réunion de suivi", "Décision : valider le jalon"])})
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    assert "réunion de suivi" in result["text"] and "valider le jalon" in result["text"]


def test_word_macro_document_is_read_without_running_macros(tmp_path):
    path = write_zip(tmp_path / "modele.docm", {
        "word/document.xml": word_part(["Texte du modèle à macro"]),
        "word/vbaProject.bin": "macro fictive jamais exécutée".encode("utf-8"),
    })
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Texte du modèle à macro" in result["text"]
    assert "Macros non exécutées" in result["reason"]


def test_presentation_slides_are_read(tmp_path):
    for suffix in (".pptx", ".pptm"):
        path = write_zip(tmp_path / f"reunion{suffix}", {
            "ppt/slides/slide1.xml": slide_part(["Ouverture de la réunion", "Points à traiter"]),
            "ppt/slides/slide2.xml": slide_part(["Décisions et prochaines étapes"]),
        })
        result = _extract_local(path, path.name)
        assert result["status"] == "read"
        assert result["pages"] == 2
        assert "Diapositive 1" in result["text"] and "Ouverture de la réunion" in result["text"]
        assert "Décisions et prochaines étapes" in result["text"]


def gantt_xml():
    return ('<?xml version="1.0" encoding="UTF-8"?>'
           '<project name="Affaire fictive"><tasks>'
           '<task id="1" name="Phase 1" start="2026-01-05" duration="10" complete="40">'
           '<task id="2" name="Tâche A" start="2026-01-05" duration="3" complete="100">'
           '<task id="3" name="Sous-tâche A1" start="2026-01-06" duration="1" complete="0"/>'
           '</task>'
           '<task id="4" name="Tâche B" start="2026-01-08" duration="7" complete="0"/>'
           '</task></tasks></project>')


def check_gantt_result(path):
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    lines = result["text"].splitlines()
    assert lines[0] == "Projet : Affaire fictive"
    assert lines[1] == "Phase 1 | début : 2026-01-05 | durée : 10 | avancement : 40"
    assert lines[2] == "  Tâche A | début : 2026-01-05 | durée : 3 | avancement : 100"
    assert lines[3] == "    Sous-tâche A1 | début : 2026-01-06 | durée : 1 | avancement : 0"
    assert lines[4] == "  Tâche B | début : 2026-01-08 | durée : 7 | avancement : 0"
    assert result["reason"] == "4 tâche(s) hiérarchisées."


def test_gantt_archive_lists_every_task(tmp_path):
    path = write_zip(tmp_path / "planning.gan", {"project.xml": gantt_xml()})
    check_gantt_result(path)


def test_gantt_plain_xml_lists_every_task(tmp_path):
    path = tmp_path / "planning.gan"
    path.write_text(gantt_xml(), encoding="utf-8")
    check_gantt_result(path)


def test_mail_signals_attachments_without_reading_them(tmp_path):
    message = EmailMessage()
    message["From"] = "expediteur@example.test"
    message["To"] = "destinataire@example.test"
    message["Subject"] = "Compte rendu"
    message["Date"] = "Mon, 05 Jan 2026 09:30:00 +0100"
    message.set_content("Corps du message fictif.")
    message.add_attachment(b"%PDF-1.4 piece jointe fictive", maintype="application",
                           subtype="pdf", filename="annexe.pdf")
    path = tmp_path / "message.eml"
    path.write_bytes(message.as_bytes())
    result = _extract_local(path, path.name)
    assert result["status"] == "partial"
    assert "Corps du message fictif." in result["text"]
    assert "annexe.pdf" in result["text"]
    assert "annexe.pdf" in result["reason"]
    assert "piece jointe fictive" not in result["text"]


def test_mail_carries_subject_and_date_for_chronology(tmp_path):
    message = EmailMessage()
    message["From"] = "expediteur@example.test"
    message["To"] = "destinataire@example.test"
    message["Cc"] = "copie@example.test"
    message["Subject"] = "  Validation   du planning  "
    message["Date"] = "Mon, 05 Jan 2026 09:30:00 +0100"
    message.set_content("Corps du message fictif.")
    path = tmp_path / "message.eml"
    path.write_bytes(message.as_bytes())
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    lines = result["text"].splitlines()
    assert lines[0] == "Objet : Validation du planning"
    assert lines[1] == "Date : 2026-01-05 09:30+01:00"
    assert "Corps du message fictif." in result["text"]
    assert "destinataire@example.test" not in result["text"]
    assert "copie@example.test" not in result["text"]


def test_mail_without_headers_keeps_body_only(tmp_path):
    message = EmailMessage()
    message.set_content("Corps seul du message fictif.")
    path = tmp_path / "message.eml"
    path.write_bytes(message.as_bytes())
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"] == "Corps seul du message fictif."
    assert result["reason"] == ""



def test_html_ignores_scripts(tmp_path):
    path = tmp_path / "page.html"
    path.write_text('<html><body><p>Texte utile</p>'
                    '<script>alert("intrus")</script><style>p{color:red}</style>'
                    '</body></html>', encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Texte utile" in result["text"]
    assert "alert" not in result["text"] and "color:red" not in result["text"]


@pytest.mark.parametrize(("suffix", "content", "expected"), [
    (".txt", "Note libre sans mise en forme", "Note libre"),
    (".md", "# Titre du compte rendu", "Titre du compte rendu"),
    (".csv", "lot;heures\nEtudes;12\n", "Etudes;12"),
    (".tsv", "lot\theures\nEtudes\t12\n", "Etudes\t12"),
])
def test_text_formats_are_read_without_business_limit(tmp_path, suffix, content, expected):
    path = tmp_path / f"fichier{suffix}"
    path.write_text(content, encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    assert expected in result["text"]


def test_long_business_text_is_not_truncated(tmp_path):
    line = "Ligne de compte rendu fictif.\n"
    path = tmp_path / "long.txt"
    path.write_text(line * 100_000, encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"].count("Ligne de compte rendu fictif.") == 100_000


def test_empty_text_file_is_empty(tmp_path):
    path = tmp_path / "vide.txt"
    path.write_text("", encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "empty"
    assert result["text"] == ""


def test_unsupported_format_is_explicit(tmp_path):
    path = tmp_path / "modele.dwg"
    path.write_bytes(b"format non pris en charge")
    result = _extract_local(path, path.name)
    assert result["status"] == "unsupported"
    assert "dwg" in result["reason"]


def test_office_archive_gate_ignores_media_and_reports_huge_xml(tmp_path, monkeypatch):
    from backend.app.services import project_folder_reader
    media = write_zip(tmp_path / "volume.docx", {
        "word/document.xml": word_part(["Texte conservé"]),
        "word/media/image1.bin": b"0" * 2048,
    })
    assert _extract_local(media, media.name)["status"] == "read"
    monkeypatch.setattr(project_folder_reader, "MAX_XML_BYTES", 10)
    result = _extract_local(media, media.name)
    assert result["status"] == "error"
    assert "XML" in result["reason"]


def test_sandbox_returns_project_folder_payload(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "note.txt"
    original.write_text("Texte fictif", encoding="utf-8")
    payload = {"text": "Texte fictif", "status": "read", "reason": "", "pages": 1}
    run = document_sandbox.subprocess.run

    def wrapped(command, **kwargs):
        if "env" not in kwargs:
            return run(command, **kwargs)
        scratch = kwargs["cwd"]
        request = json.loads((scratch / "request.json").read_text(encoding="utf-8"))
        assert request["kind"] == "project_folder"
        assert (scratch / "input.txt").read_bytes() == original.read_bytes()
        (scratch / "result.json").write_text(json.dumps({"ok": True, "items": payload}),
                                             encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(document_sandbox.subprocess, "run", wrapped)
    assert document_sandbox.extract(original, original.name, "project_folder") == payload


def test_sandbox_rejects_a_non_dict_project_folder_result(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "note.txt"
    original.write_text("Texte fictif", encoding="utf-8")
    run = document_sandbox.subprocess.run

    def wrapped(command, **kwargs):
        if "env" not in kwargs:
            return run(command, **kwargs)
        (kwargs["cwd"] / "result.json").write_text(
            json.dumps({"ok": True, "items": [{"text": "faux"}]}), encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(document_sandbox.subprocess, "run", wrapped)
    with pytest.raises(ValueError, match="invalide"):
        document_sandbox.extract(original, original.name, "project_folder")


def test_sandbox_reads_a_local_file_larger_than_the_import_limit(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "volume.txt"
    content = "Ligne locale volumineuse.\n".encode("utf-8") * 256
    original.write_bytes(content)
    monkeypatch.setattr(document_sandbox, "DOCUMENT_IMPORT_BYTES", 64)
    assert len(content) > 64
    payload = {"text": "Texte lu", "status": "read", "reason": "", "pages": 1}
    run = document_sandbox.subprocess.run

    def wrapped(command, **kwargs):
        if "env" not in kwargs:
            return run(command, **kwargs)
        scratch = kwargs["cwd"]
        staged = scratch / "input.txt"
        assert staged.read_bytes() == content
        (scratch / "result.json").write_text(json.dumps({"ok": True, "items": payload}),
                                             encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(document_sandbox.subprocess, "run", wrapped)
    assert document_sandbox.extract(original, original.name, "project_folder") == payload
    assert original.read_bytes() == content


def test_sandbox_keeps_the_import_limit_for_other_kinds(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "document.txt"
    original.write_bytes(b"x" * 128)
    monkeypatch.setattr(document_sandbox, "DOCUMENT_IMPORT_BYTES", 64)
    launched = []

    def refuse(command, **kwargs):
        record_launch(launched, command)
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(document_sandbox.subprocess, "run", refuse)
    with pytest.raises(ValueError, match="limite"):
        document_sandbox.extract(original, original.name, "library")
    assert not launched
    assert original.read_bytes() == b"x" * 128


def test_sandbox_detects_a_local_file_changing_during_the_copy(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "mouvant.txt"
    original.write_bytes(b"abcdefghij")
    real_os = document_sandbox.os
    launched = []

    def wrapped(command, **kwargs):
        record_launch(launched, command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(document_sandbox, "os",
                        SimpleNamespace(name=real_os.name, environ=real_os.environ,
                                        fstat=lambda fd: SimpleNamespace(st_size=5)))
    monkeypatch.setattr(document_sandbox.subprocess, "run", wrapped)
    with pytest.raises(ValueError, match="changé"):
        document_sandbox.extract(original, original.name, "project_folder")
    assert not launched
    assert original.read_bytes() == b"abcdefghij"


def test_sandbox_keeps_the_result_capacity_for_a_local_file(tmp_path, monkeypatch):
    from app.services import document_sandbox
    original = tmp_path / "note.txt"
    original.write_text("Texte fictif", encoding="utf-8")
    monkeypatch.setattr(document_sandbox, "MAX_RESULT_BYTES", 16)
    run = document_sandbox.subprocess.run

    def wrapped(command, **kwargs):
        if "env" not in kwargs:
            return run(command, **kwargs)
        (kwargs["cwd"] / "result.json").write_text(
            json.dumps({"ok": True, "items": {"text": "x" * 64}}), encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(document_sandbox.subprocess, "run", wrapped)
    with pytest.raises(ValueError, match="capacité"):
        document_sandbox.extract(original, original.name, "project_folder")


def test_extract_file_reads_through_the_isolated_worker(tmp_path):
    original = tmp_path / "note.txt"
    original.write_text("Texte de recette isolée", encoding="utf-8")
    result = extract_file(original)
    assert set(result) == {"text", "status", "reason", "pages"}
    assert result["status"] in STATUSES
    assert result["status"] == "read"
    assert result["text"] == "Texte de recette isolée"
    assert result["pages"] == 1
    assert original.read_text(encoding="utf-8") == "Texte de recette isolée"


def test_missing_file_returns_error(tmp_path):
    result = extract_file(tmp_path / "absent.txt")
    assert result["status"] == "error"
    assert result["reason"]
