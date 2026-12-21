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
OMITTED = '[Texte tronqué : caractères omis après le budget de lecture.]'


class ExtractError(Exception):
    """The document could not be parsed safely."""


class ExtractUnsupported(ExtractError):
    """No safe extractor is available for this format."""


def _budget(value):
    if type(value) is not int or value < 1:
        return 1
    return value


def _bounded(values, budget):
    """Stop at the budget, cut the last value and flag the omission explicitly."""
    pages, total, truncated = [], 0, False
    for value in values:
        value = value or ''
        remaining = budget - total
        if remaining <= 0:
            truncated = True
            break
        if len(value) > remaining:
            pages.append(value[:remaining])
            truncated = True
            break
        pages.append(value)
        total += len(value)
    if truncated:
        pages.append(OMITTED)
    return pages, truncated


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


def _pdf(path, budget):
    from itertools import islice
    from pypdf import PdfReader
    with open(path, 'rb') as handle:
        reader = PdfReader(handle, strict=True)
        if reader.is_encrypted:
            raise ExtractError('PDF protégé : fournir une copie déverrouillée.')
        count = len(reader.pages)

        def pages():
            for page in islice(reader.pages, MAX_PAGES):
                content = page.get_contents()
                if content and len(content.get_data()) > MAX_PAGE_INSTRUCTIONS:
                    raise ExtractError('Page PDF trop complexe.')
                yield page.extract_text() or ''

        extracted, truncated = _bounded(pages(), budget)
        if count > MAX_PAGES:
            extracted.append(f'[PDF : seules les {MAX_PAGES} premières pages ont été extraites.]')
            truncated = True
    return extracted, truncated


def _docx(path, budget):
    infos = _zip_guard(path, 'DOCX')
    if not any(item.filename == 'word/document.xml' for item in infos):
        raise ExtractError('DOCX invalide.')
    from docx import Document
    with open(path, 'rb') as handle:
        document = Document(handle)

        def blocks():
            for paragraph in document.paragraphs:
                yield paragraph.text
            for table in document.tables:
                for row in table.rows:
                    yield ' | '.join(cell.text for cell in row.cells)

        pages, truncated = _bounded(blocks(), budget)
    return ['\n'.join(pages)], truncated


def _xlsx(path, budget):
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
                            raise ExtractError('Classeur trop volumineux.')
                        yield '\t'.join('' if value is None else str(value) for value in row)

            pages, truncated = _bounded(values(), budget)
        finally:
            workbook.close()
    return ['\n'.join(pages)], truncated


def _pptx(path, budget):
    try:
        from pptx import Presentation
    except ImportError:
        raise ExtractUnsupported('Présentation PowerPoint') from None
    _zip_guard(path, 'Présentation PowerPoint')
    with open(path, 'rb') as handle:
        presentation = Presentation(handle)

        def blocks():
            for slide in presentation.slides:
                for shape in slide.shapes:
                    if getattr(shape, 'has_text_frame', False):
                        yield shape.text_frame.text

        pages, truncated = _bounded(blocks(), budget)
    return ['\n'.join(pages)], truncated


def _extract(name, path, budget):
    suffix = Path(name).suffix.lower()
    if suffix == '.pdf':
        pages, truncated = _pdf(path, budget)
    elif suffix == '.docx':
        pages, truncated = _docx(path, budget)
    elif suffix in ('.xlsx', '.xlsm'):
        pages, truncated = _xlsx(path, budget)
    elif suffix == '.pptx':
        pages, truncated = _pptx(path, budget)
    else:
        raise ExtractUnsupported('Format sans extracteur isolé')
    return {'pages': pages, 'truncated': truncated}


def _run(name, path, budget, timeout, memory_limit):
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
                       'budget': _budget(budget)}).encode('utf-8')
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


def extract_file(name, path, budget, *, timeout=TIMEOUT, memory_limit=MAX_MEMORY):
    """Extract text from a server-side document path, bounded by ``budget``."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ExtractError('Document introuvable.')
    return _run(name, path, budget, timeout, memory_limit)


def extract_bytes(name, raw, budget, *, timeout=TIMEOUT, memory_limit=MAX_MEMORY):
    """Fallback for callers that only hold bytes (tests, small imports)."""
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ExtractError('Document vide.')
    handle = tempfile.NamedTemporaryFile(prefix='kiara-extract-', suffix=Path(name).suffix,
                                         delete=False)
    try:
        with handle:
            handle.write(raw)
        return extract_file(name, handle.name, budget, timeout=timeout,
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
        result = _extract(name, source, budget)
    except ExtractUnsupported as error:
        result = {'unsupported': True, 'format': str(error)[:200]}
    except Exception as error:  # The parent turns this into an explicit message.
        result = {'error': str(error)[:500]}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode('utf-8'))


if __name__ == '__main__':
    if len(sys.argv) == 2 and sys.argv[1] == '--worker':
        _worker()
