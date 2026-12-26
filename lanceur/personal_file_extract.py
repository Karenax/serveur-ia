"""Isolated, budgeted extraction for Mes fichiers attachments.

Only a server-side path returned by ``PersonalFiles.open_version`` is ever
given to a parser. No client name or client path reaches pypdf, python-docx,
openpyxl or python-pptx. Each extraction runs in its own process, under a
watchdog, and stops as soon as the text budget is reached, so a very large
PDF or DOCX never has to be read whole in the conversation process.

Text formats are read directly by ``personal_file_chat`` and never come here.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

MAX_OUTPUT = 4 * 1024 * 1024
MAX_SPEC = 64 * 1024
MAX_PAGES = 2500
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_BYTES = 64 * 1024 * 1024
MAX_PAGE_INSTRUCTIONS = 4 * 1024 * 1024
MAX_MEMORY = 384 * 1024 * 1024
MAX_ROWS = 200_000
TIMEOUT = 30
STRUCTURED = {'.pdf', '.docx', '.xlsx', '.xlsm', '.pptx'}


class ExtractError(Exception):
    """The document could not be parsed safely."""


class ExtractUnsupported(ExtractError):
    """No safe extractor is available for this format."""


def _budget(value):
    if type(value) is not int or value < 1:
        return 1
    return value


def _bounded(values, budget, offset=0):
    """Window over the extracted text. Separators count in the cursor."""
    parts, remaining = [], budget
    for index, value in enumerate(values):
        for piece in (("\n" if index else ""), value or ""):
            if offset >= len(piece):
                offset -= len(piece)
                continue
            piece = piece[offset:]
            offset = 0
            parts.append(piece[:remaining])
            if len(piece) > remaining:
                return ["".join(parts)], True
            remaining -= len(piece)
    if offset:
        raise ExtractError("Le début demandé se trouve après la fin du document.")
    return ["".join(parts)], False


def _zip_guard(path, label):
    """Refuse an archive whose declared expansion could exhaust the worker."""
    import zipfile
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile as error:
        raise ExtractError(f'{label} invalide.') from error
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ExtractError(f'{label} trop complexe : trop de membres.')
    if sum(item.file_size for item in infos) > MAX_ZIP_BYTES:
        raise ExtractError(f'{label} décompressé trop volumineux.')
    return infos


def _pdf(path, budget, offset):
    from itertools import islice
    from pypdf import PdfReader
    with open(path, 'rb') as handle:
        reader = PdfReader(handle, strict=True)
        if reader.is_encrypted:
            raise ExtractError('PDF protégé : fournir une copie déverrouillée.')
        count = len(reader.pages)
        if count > MAX_PAGES:
            raise ExtractError(f"PDF de {count} pages. Divisez-le en fichiers d’au plus {MAX_PAGES} pages puis joignez les parties.")

        def pages():
            for page in islice(reader.pages, MAX_PAGES):
                content = page.get_contents()
                if content and len(content.get_data()) > MAX_PAGE_INSTRUCTIONS:
                    raise ExtractError('Page PDF trop complexe.')
                yield page.extract_text() or ''

        extracted, truncated = _bounded(pages(), budget, offset)
    return extracted, truncated


def _docx(path, budget, offset):
    infos = _zip_guard(path, 'DOCX')
    if not any(item.filename == 'word/document.xml' for item in infos):
        raise ExtractError('DOCX invalide.')
    from docx import Document
    with open(path, 'rb') as handle:
        document = Document(handle)

        def blocks():
            from docx.table import Table
            for block in document.iter_inner_content():
                if isinstance(block, Table):
                    for row in block.rows:
                        yield ' | '.join(cell.text for cell in row.cells)
                else:
                    yield block.text

        pages, truncated = _bounded(blocks(), budget, offset)
    return ['\n'.join(pages)], truncated


def _xlsx(path, budget, offset):
    try:
        import openpyxl
    except ImportError:
        raise ExtractUnsupported('Classeur Excel') from None
    _zip_guard(path, 'Classeur Excel')
    # The blob name has no extension: always hand a stream, never a path.
    with open(path, 'rb') as handle:
        workbook = openpyxl.load_workbook(handle, read_only=True, data_only=True)
        try:
            rows = 0

            def values():
                nonlocal rows
                for sheet in workbook.worksheets:
                    yield f'--- {sheet.title} ---'
                    for row in sheet.iter_rows(values_only=True):
                        rows += 1
                        if rows > MAX_ROWS:
                            raise ExtractError(f'Plus de {MAX_ROWS} lignes. Répartissez les feuilles en plusieurs fichiers.')
                        yield '\t'.join('' if value is None else str(value) for value in row)

            pages, truncated = _bounded(values(), budget, offset)
        finally:
            workbook.close()
    return ['\n'.join(pages)], truncated


def _pptx(path, budget, offset):
    try:
        from pptx import Presentation
    except ImportError:
        raise ExtractUnsupported('Présentation PowerPoint') from None
    _zip_guard(path, 'Présentation PowerPoint')
    with open(path, 'rb') as handle:
        presentation = Presentation(handle)

        def shape_text(shapes):
            for shape in shapes:
                if shape.has_text_frame:
                    yield shape.text_frame.text
                elif shape.has_table:
                    for row in shape.table.rows:
                        yield ' | '.join(cell.text for cell in row.cells)
                elif hasattr(shape, 'shapes'):
                    yield from shape_text(shape.shapes)

        pages, truncated = _bounded((text for slide in presentation.slides
                                     for text in shape_text(slide.shapes)), budget, offset)
    return ['\n'.join(pages)], truncated


def _extract(name, path, budget, offset=0):
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf':
        pages, truncated = _pdf(path, budget, offset)
    elif suffix == '.docx':
        pages, truncated = _docx(path, budget, offset)
    elif suffix in ('.xlsx', '.xlsm'):
        pages, truncated = _xlsx(path, budget, offset)
    elif suffix == '.pptx':
        pages, truncated = _pptx(path, budget, offset)
    else:
        raise ExtractUnsupported('Format sans extracteur isolé')
    return {'pages': pages, 'truncated': truncated}


def _run(name, path, budget, timeout, memory_limit, offset):
    """Run one extraction in a separate process, never in the caller."""
    try:
        import psutil
    except ImportError:
        # The watchdog is mandatory: never start a worker it could not observe.
        raise ExtractError('Surveillance mémoire du document indisponible.') from None
    try:
        from core import PYTHON
        executable = str(PYTHON)
    except Exception:
        executable = sys.executable
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    spec = json.dumps({'name': str(name), 'path': str(path),
                       'budget': min(_budget(budget), (MAX_OUTPUT - 1024) // 6), 'offset': offset}).encode('utf-8')
    process = subprocess.Popen(
        [executable, str(Path(__file__).resolve()), '--worker'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=flags, cwd=str(Path(__file__).resolve().parent))
    finished = threading.Event()
    exceeded = threading.Event()

    def monitor():
        try:
            observed = psutil.Process(process.pid)
        except psutil.Error:
            return
        while not finished.wait(0.1):
            try:
                if observed.memory_info().rss > memory_limit:
                    exceeded.set()
                    process.kill()
                    return
            except psutil.Error:
                return

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        output, errors = process.communicate(spec, timeout=timeout)
        if exceeded.is_set():
            raise ExtractError('Document trop complexe : limite mémoire atteinte.')
        if process.returncode or len(output) > MAX_OUTPUT:
            raise ExtractError('Extraction du document refusée.')
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise ExtractError('Extraction trop longue.') from None
    finally:
        finished.set()
    result = json.loads(output)
    if result.get('unsupported'):
        raise ExtractUnsupported(result.get('format') or 'Format')
    if result.get('error'):
        raise ExtractError(str(result['error'])[:500])
    pages = result.get('pages')
    if not isinstance(pages, list) or not all(isinstance(page, str) for page in pages):
        raise ExtractError('Réponse d’extraction invalide.')
    return pages, bool(result.get('truncated'))


def extract_file(name, path, budget, *, offset=0, timeout=TIMEOUT, memory_limit=MAX_MEMORY):
    """Extract text from a server-side document path, bounded by ``budget``."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ExtractError('Document introuvable.')
    if type(offset) is not int or offset < 0:
        raise ExtractError("Position de lecture invalide.")
    return _run(name, path, budget, timeout, memory_limit, offset)


def extract_bytes(name, raw, budget, *, offset=0, timeout=TIMEOUT, memory_limit=MAX_MEMORY):
    """Fallback for callers that only hold bytes (tests, small imports)."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ExtractError('Document vide.')
    handle = tempfile.NamedTemporaryFile(prefix='kiara-extract-', suffix=Path(name).suffix,
                                         delete=False)
    try:
        with handle:
            handle.write(raw)
        return extract_file(name, handle.name, budget, offset=offset, timeout=timeout,
                            memory_limit=memory_limit)
    finally:
        try:
            Path(handle.name).unlink()
        except OSError:
            pass


def _worker():
    try:
        spec = json.loads(sys.stdin.buffer.read(MAX_SPEC))
        name = spec.get('name')
        path = spec.get('path')
        budget = _budget(spec.get('budget'))
        if not isinstance(name, str) or not isinstance(path, str):
            raise ExtractError('Requête d’extraction invalide.')
        source = Path(path)
        if source.is_symlink() or not source.is_file():
            raise ExtractError('Document introuvable.')
        result = _extract(name, source, budget, spec.get("offset", 0))
    except ExtractUnsupported as error:
        result = {'unsupported': True, 'format': str(error)[:200]}
    except Exception as error:  # The parent turns this into an explicit message.
        result = {'error': str(error)[:500]}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))


if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == '--worker':
        _worker()
