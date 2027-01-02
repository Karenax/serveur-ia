"""Formats réels : courriel MIME sous extension PDF, JSON inerte, CAO DWF.

Toutes les pièces sont synthétiques : aucun fichier réel, aucune donnée de
production, aucun accès réseau. Les tests n'exécutent rien du contenu lu.
"""
from __future__ import annotations

import hashlib

from backend.app.services import project_folder_inventory as inventory_module
from backend.app.services.project_folder_inventory import inventory
from backend.app.services.project_folder_reader import _extract_local

MAIL_FLAG = "Format réel"
MAIL_BODY = "Corps du message fictif, jamais interprété."


def mail_bytes(subject="Compte rendu de réunion",
               sender="expediteur@example.test",
               recipient="destinataire@example.test",
               date="Fri, 01 Jan 2027 09:00:00 +0100",
               body=MAIL_BODY) -> bytes:
    """Courriel MIME minimal, en-têtes contrôlés par le test."""
    head = []
    if subject is not None:
        head.append(f"Subject: {subject}")
    if sender is not None:
        head.append(f"From: {sender}")
    if recipient is not None:
        head.append(f"To: {recipient}")
    if date is not None:
        head.append(f"Date: {date}")
    head += [
        "MIME-Version: 1.0",
        "Content-Type: text/plain; charset=utf-8",
        "Content-Transfer-Encoding: 8bit",
    ]
    return ("\r\n".join(head) + "\r\n\r\n" + body + "\r\n").encode("utf-8")


def pdf_bytes(lines) -> bytes:
    """PDF d'une page avec texte extractible, sans dépendance externe."""
    stream = ("BT /F1 10 Tf 14 TL 40 800 Td\n"
              + "\n".join(f"({line}) Tj T*" for line in lines) + "\nET\n").encode("ascii")
    objects = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        (b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]"
         b"/Resources<</Font<</F1 5 0 R>>>>/Contents 4 0 R>>"),
        b"<</Length " + str(len(stream)).encode("ascii") + b">>stream\n" + stream
        + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    raw = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(raw))
        raw += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    start = len(raw)
    size = len(objects) + 1
    raw += f"xref\n0 {size}\n".encode("ascii") + b"0000000000 65535 f \n"
    for offset in offsets:
        raw += f"{offset:010d} 00000 n \n".encode("ascii")
    raw += (f"trailer\n<</Size {size}/Root 1 0 R>>\nstartxref\n{start}\n%%EOF\n").encode("ascii")
    return bytes(raw)


def write(path, content: bytes):
    path.write_bytes(content)
    return path


def test_misnamed_mime_mail_pdf_is_read_as_a_mail(tmp_path):
    path = write(tmp_path / "note_reçue.pdf", mail_bytes())
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    assert MAIL_BODY in result["text"]
    assert MAIL_FLAG in result["reason"]
    assert "courriel MIME" in result["reason"]


def test_mail_reader_is_used_for_the_body_not_the_pdf_engines(tmp_path):
    """Le corps et les pièces jointes suivent la lecture de courriel."""
    frontiers = "=-=frontiere-fictive=-="
    raw = (
        "Subject: Transmission du devis\r\n"
        "From: expediteur@example.test\r\n"
        "To: destinataire@example.test\r\n"
        "Date: Fri, 01 Jan 2027 09:00:00 +0100\r\n"
        "MIME-Version: 1.0\r\n"
        f"Content-Type: multipart/mixed; boundary=\"{frontiers}\"\r\n\r\n"
        f"--{frontiers}\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n\r\n"
        "Voir la pièce jointe.\r\n"
        f"--{frontiers}\r\n"
        "Content-Type: application/pdf; name=\"annexe.pdf\"\r\n"
        "Content-Disposition: attachment; filename=\"annexe.pdf\"\r\n"
        "Content-Transfer-Encoding: base64\r\n\r\n"
        "JVBERi0xLjQgcGllY2Ugam9pbnRlIGZpY3RpdmU=\r\n"
        f"--{frontiers}--\r\n"
    ).encode("utf-8")
    path = write(tmp_path / "devis.pdf", raw)
    result = _extract_local(path, path.name)
    # Le corps est lu, mais la pièce jointe n'est que nommée : lecture partielle.
    assert result["status"] == "partial"
    assert "Voir la pièce jointe." in result["text"]
    assert "annexe.pdf" in result["text"]
    assert "annexe.pdf" in result["reason"]
    assert "Pièces jointes non lues" in result["reason"]
    assert "JVBERi0" not in result["text"]
    assert MAIL_FLAG in result["reason"]


def test_real_pdf_keeping_header_like_text_is_still_a_pdf(tmp_path):
    path = write(tmp_path / "compte_rendu.pdf", pdf_bytes([
        "Subject: compte rendu",
        "From: service etudes",
        "To: direction",
        "Date: 1 janvier 2027",
    ]))
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "--- Page 1 ---" in result["text"]
    assert MAIL_FLAG not in result["reason"]


def test_pdf_signature_alone_prevents_the_mail_detection(tmp_path):
    """Une signature « %PDF- » présente écarte la lecture de courriel."""
    raw = b"%PDF-1.4\n" + mail_bytes()
    path = write(tmp_path / "scanne.pdf", raw)
    result = _extract_local(path, path.name)
    # Le fichier reste traité comme un PDF, fût-il illisible : aucun courriel.
    assert result["status"] in {"error", "empty", "partial"}
    assert MAIL_FLAG not in result["reason"]
    assert MAIL_BODY not in result["text"]


def test_missing_header_keeps_the_pdf_reading(tmp_path):
    missing_headers = {
        "subject": {"subject": None},
        "from": {"sender": None},
        "to": {"recipient": None},
        "date": {"date": None},
    }
    for index, (missing, kwargs) in enumerate(missing_headers.items()):
        path = write(tmp_path / f"courriel_{index}.pdf", mail_bytes(**kwargs))
        result = _extract_local(path, path.name)
        assert result["status"] == "error", (missing, result)
        assert MAIL_FLAG not in result["reason"]
        assert MAIL_BODY not in result["text"]


def test_conflicting_duplicate_header_is_not_concordant(tmp_path):
    raw = (
        "Subject: Premier objet\r\n"
        "Subject: Autre objet\r\n"
        "From: expediteur@example.test\r\n"
        "To: destinataire@example.test\r\n"
        "Date: Fri, 01 Jan 2027 09:00:00 +0100\r\n"
        "\r\n" + MAIL_BODY + "\r\n"
    ).encode("utf-8")
    path = write(tmp_path / "contradictoire.pdf", raw)
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert MAIL_FLAG not in result["reason"]


def test_identical_duplicate_headers_stay_concordant(tmp_path):
    """Deux en-têtes répétés à l'identique ne contredisent pas le message."""
    raw = (
        "Subject: Même objet\r\n"
        "Subject: Même objet\r\n"
        "From: expediteur@example.test\r\n"
        "To: destinataire@example.test\r\n"
        "Date: Fri, 01 Jan 2027 09:00:00 +0100\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "Content-Transfer-Encoding: 8bit\r\n"
        "\r\n" + MAIL_BODY + "\r\n"
    ).encode("utf-8")
    path = write(tmp_path / "repete.pdf", raw)
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert MAIL_BODY in result["text"]
    assert MAIL_FLAG in result["reason"]


def test_binary_content_is_never_taken_for_a_mail(tmp_path):
    raw = mail_bytes()
    binary = raw.replace(b"\r\n\r\n", b"\r\n\r\n\x00\x01", 1)
    path = write(tmp_path / "binaire.pdf", binary)
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert MAIL_FLAG not in result["reason"]


def test_mail_without_body_is_read_with_its_object_and_date(tmp_path):
    """Sans corps, l'objet et la date restent les repères du courriel."""
    path = write(tmp_path / "vide.pdf", mail_bytes(body=""))
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert "Objet : Compte rendu de réunion" in result["text"]
    assert "Date : 2027-01-01 09:00" in result["text"]
    assert MAIL_BODY not in result["text"]
    assert result["pages"] == 1
    assert MAIL_FLAG in result["reason"]


def test_json_is_returned_as_inert_utf8_text(tmp_path):
    source = ('{\n  "total": 3,\n  "lignes": [\n    {"lot": "Études", "heures": 12.5}\n  ],\n'
              '  "commentaire": "Total : 3 lignes"\n}\n')
    path = tmp_path / "export.json"
    path.write_text(source, encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 1
    assert result["reason"] == ""
    # Le texte est restitué tel quel : ni analyse, ni remise en forme.
    assert result["text"] == source.strip("\n")
    assert '"total": 3' in result["text"]


def test_json_with_bom_and_unicode_is_decoded_without_alteration(tmp_path):
    payload = '{"objet": "Réunion — décision", "nombre": 2}'
    path = tmp_path / "bom.json"
    path.write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"] == payload


def test_invalid_json_is_still_only_text(tmp_path):
    path = tmp_path / "brut.json"
    path.write_text("{ceci n'est pas du JSON", encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["text"] == "{ceci n'est pas du JSON"


def test_empty_json_is_empty(tmp_path):
    path = tmp_path / "vide.json"
    path.write_text("   \n", encoding="utf-8")
    result = _extract_local(path, path.name)
    assert result["status"] == "empty"


def test_dwf_and_dwfx_design_files_are_cad(tmp_path):
    root = tmp_path / "Affaire"
    (root / "cao").mkdir(parents=True)
    for name in ("trace.dwf", "trace.DWFX", "publie.dwfx"):
        (root / "cao" / name).write_bytes(b"dessin factice " + name.encode())
    result = {entry["path"]: entry for entry in inventory(root)}
    assert set(result) == {
        "cao/trace.dwf", "cao/trace.DWFX", "cao/publie.dwfx",
    }
    for entry in result.values():
        assert entry["kind"] == "cad"
        assert entry["sha256"] == ""
        assert entry["duplicate_of"] == ""


def test_dwf_stays_out_of_the_document_workflow(tmp_path):
    root = tmp_path / "Affaire"
    root.mkdir()
    path = write(root / "plan.dwfx", b"dessin")
    result = {entry["path"]: entry for entry in inventory(root)}
    assert result["plan.dwfx"]["kind"] == "cad"
    assert inventory_module._classify(path.name) == "cad"


def test_json_is_a_hashed_text_document(tmp_path):
    root = tmp_path / "Affaire"
    (root / "a").mkdir(parents=True)
    (root / "b").mkdir(parents=True)
    payload = b'{"lot": "Etudes", "heures": 12}'
    (root / "a" / "export.json").write_bytes(payload)
    (root / "b" / "copie.json").write_bytes(payload)
    result = {entry["path"]: entry for entry in inventory(root)}
    for relative in ("a/export.json", "b/copie.json"):
        entry = result[relative]
        assert entry["kind"] == "document"
        assert entry["sha256"] == hashlib.sha256(payload).hexdigest()
        # Un texte n'est pas dédoublonné : chaque JSON garde son propre chemin.
        assert entry["duplicate_of"] == ""
        assert entry["reason"] == ""
