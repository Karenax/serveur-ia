"""Repli pypdfium2 de la lecture PDF d'un dossier projet (fixtures synthétiques).

Ces tests ne lisent aucun PDF réel : un faux moteur local est injecté à la
place de pypdfium2 pour vérifier l'ordre des moteurs, les repères de page, la
fermeture des ressources et la conservation de l'erreur pypdf.
"""
import sys

from backend.app.services import cdc_extraction, project_folder_reader
from backend.app.services.cdc_extraction import _text_page
from backend.app.services.project_folder_reader import (
    _cad_sample_indexes, _extract_local, _pdf_pages)

PROSE = ["Compte rendu de reunion", "Decision : livrer en mars"]
DRAWING = ["CARTOUCHE", "INDICE B", "ECHELLE 1:20", "TOLERANCE \u00b10,1",
           "CAO / DAO", "VUE DE FACE"]


def broken_pdf(tmp_path, name="casse.pdf"):
    """Fichier qui n'est pas un PDF lisible : pypdf leve une erreur de parsing."""
    path = tmp_path / name
    path.write_bytes(b"%PDF-1.4\nxref corrompu\n")
    return path


class FakeTextPage:
    """Textpage factice : mémorise les bornes demandées et sa fermeture."""

    def __init__(self, text, log):
        self.text = text
        self.log = log

    def get_text_bounded(self, *args, **kwargs):
        self.log.append(("text", args, kwargs))
        return self.text

    def close(self):
        self.log.append("textpage:closed")


class FakePage:
    def __init__(self, text, size, log, unreadable=False):
        self.text = text
        self.size = size
        self.log = log
        self.unreadable = unreadable

    def get_size(self):
        return self.size

    def get_textpage(self):
        if self.unreadable:
            raise RuntimeError("textpage illisible")
        self.log.append("textpage:opened")
        return FakeTextPage(self.text, self.log)

    def close(self):
        self.log.append("page:closed")


class FakeDocument:
    def __init__(self, pages, log, metadata=None, fail_len=False):
        self.pages = pages
        self.log = log
        self.metadata = metadata or {}
        self.fail_len = fail_len

    def __len__(self):
        if self.fail_len:
            raise RuntimeError("document interrompu")
        return len(self.pages)

    def __getitem__(self, index):
        return self.pages[index]

    def get_metadata_dict(self):
        return self.metadata

    def close(self):
        self.log.append("document:closed")


class FakePdfium:
    """Faux module pypdfium2 : PdfDocument(path) sans mot de passe."""

    def __init__(self, pages, metadata=None, fail_len=False, refuse=False):
        self.pages = pages
        self.metadata = metadata
        self.fail_len = fail_len
        self.refuse = refuse
        self.calls = []
        self.log = []

    def PdfDocument(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if self.refuse:
            raise RuntimeError("mot de passe requis")
        return FakeDocument([FakePage(text, size, self.log, unreadable)
                             for text, size, unreadable in self.pages],
                            self.log, self.metadata, self.fail_len)


def install_pdfium(monkeypatch, pdfium):
    monkeypatch.setitem(sys.modules, "pypdfium2", pdfium)


def use_pypdf(monkeypatch, pages=None, error=None):
    """Remplace la lecture pypdf par un résultat fixé ou une erreur."""
    def fake(path, max_pages=None):
        if error is not None:
            raise error
        return pages
    monkeypatch.setattr(cdc_extraction, "_extract_pdf", fake)


def test_pypdf_parsing_failure_uses_local_pdfium(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False),
                         (PROSE[1], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert result["pages"] == 2
    assert "--- Page 1 ---" in result["text"]
    assert "--- Page 2 ---" in result["text"]
    assert "Decision : livrer en mars" in result["text"]
    assert "document:closed" in pdfium.log


def test_pdfium_text_is_read_page_by_page_and_bounded(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False),
                         (PROSE[1], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    _extract_local(path, path.name)
    bounded = [entry for entry in pdfium.log if isinstance(entry, tuple)]
    assert bounded and all(args == () and kwargs == {} for _, args, kwargs in bounded)
    # Une textpage est refermée avant sa page : une seule page ouverte à la fois.
    opened = 0
    for event in [entry for entry in pdfium.log if isinstance(entry, str)]:
        if event == "textpage:opened":
            opened += 1
        elif event == "textpage:closed":
            opened -= 1
        else:  # page ou document refermé : plus aucune textpage en attente
            assert opened == 0


def test_empty_pypdf_text_uses_pdfium(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    use_pypdf(monkeypatch, pages=[_text_page("", 1)])
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    result = _extract_local(path, path.name)
    assert result["status"] == "read"
    assert PROSE[0] in result["text"]


def test_pypdf_text_is_kept_and_pdfium_not_solicited(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    use_pypdf(monkeypatch, pages=[_text_page("Texte pypdf", 1), _text_page("Suite", 2)])
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    pages = _pdf_pages(path)
    assert [page.text for page in pages] == ["Texte pypdf", "Suite"]
    assert pdfium.calls == []


def test_pdfium_missing_page_text_keeps_its_marker(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False),
                         ("", (595.0, 842.0), False),
                         (PROSE[1], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    result = _extract_local(path, path.name)
    assert result["status"] == "partial"
    assert result["pages"] == 3
    assert "--- Page 2 (sans texte) ---" in result["text"]
    assert "2" in result["reason"]


def test_unreadable_page_is_reported_without_text(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False),
                         (PROSE[1], (595.0, 842.0), True)])
    install_pdfium(monkeypatch, pdfium)
    result = _extract_local(path, path.name)
    assert result["status"] == "partial"
    assert "page:closed" in pdfium.log
    assert "document:closed" in pdfium.log


def test_no_password_is_supplied_to_the_local_engine(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)])
    install_pdfium(monkeypatch, pdfium)
    _extract_local(path, path.name)
    assert pdfium.calls
    for args, kwargs in pdfium.calls:
        assert args == (str(path),)
        assert kwargs.get("password") is None


def test_both_engines_failing_keep_the_pypdf_error(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    use_pypdf(monkeypatch, error=RuntimeError("Stream ended unexpectedly"))
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)], refuse=True)
    install_pdfium(monkeypatch, pdfium)
    monkeypatch.setattr(project_folder_reader, "_pdf_pages_fitz", lambda _path: [])
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert "Stream ended unexpectedly" in result["reason"]


def test_missing_pdfium_keeps_the_pypdf_error(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    use_pypdf(monkeypatch, error=RuntimeError("AES lib manquante"))
    monkeypatch.setitem(sys.modules, "pypdfium2", None)
    monkeypatch.setattr(project_folder_reader, "_pdf_pages_fitz", lambda _path: [])
    result = _extract_local(path, path.name)
    assert result["status"] == "error"
    assert "AES lib manquante" in result["reason"]


def test_pdfium_open_failure_closes_nothing_and_returns_no_page(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)], refuse=True)
    install_pdfium(monkeypatch, pdfium)
    assert project_folder_reader._pdf_pages_pdfium(path) == []


def test_interrupted_enumeration_closes_the_document(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path)
    pdfium = FakePdfium([(PROSE[0], (595.0, 842.0), False)], fail_len=True)
    install_pdfium(monkeypatch, pdfium)
    assert project_folder_reader._pdf_pages_pdfium(path) == []
    assert pdfium.log == ["document:closed"]


def test_drawing_samples_read_by_pdfium_skip_detailed_read(tmp_path, monkeypatch):
    path = broken_pdf(tmp_path, "dessin.pdf")
    lines = [(line, (1191.0, 1684.0), False) for line in DRAWING]
    pdfium = FakePdfium(lines, metadata={"Producer": "Autodesk AutoCAD"})
    install_pdfium(monkeypatch, pdfium)

    def refuse(_path):
        raise AssertionError("aucune lecture detaillee ne doit avoir lieu")

    monkeypatch.setattr(project_folder_reader, "_pdf_pages", refuse)
    result = _extract_local(path, path.name)
    samples = _cad_sample_indexes(len(lines))
    assert result["status"] == "cad"
    assert result["text"] == ""
    assert result["pages"] == len(lines)
    assert pdfium.log.count("textpage:opened") == len(samples)
    assert f"liasse homogène de {len(samples)} pages concordantes" in result["reason"]
    assert "Dessin technique probable" in result["reason"]
