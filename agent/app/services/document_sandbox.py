"""Bound untrusted document parsing in a disposable, resource-limited process."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from ..operational_limits import DOCUMENT_IMPORT_BYTES

ROOT = Path(__file__).resolve().parents[2]
EXTRACTION_TIMEOUT_SECONDS = 90
EXTRACTION_MEMORY_BYTES = 1024**3
MAX_RESULT_BYTES = 16 * 1024**2
# Lecture d'un fichier local du dossier projet : ce n'est pas un envoi de document.
# La limite d'import ne s'y applique donc pas ; le confinement, l'intégrité de la
# copie, la durée, la mémoire et la taille du résultat restent bornés ci-dessous.
UNMETERED_KINDS = ('project_folder',)


def extract(path, filename, kind, *, python=None):
    with tempfile.TemporaryDirectory(prefix='agent-extract-') as directory:
        scratch = Path(directory).resolve()
        suffix = Path(filename).suffix.lower()
        source = scratch / ('input' + (suffix if re.fullmatch(r'\.[a-z0-9]{1,12}', suffix) else ''))
        if os.name == 'nt':
            # Low-integrity children may write only into locations explicitly labelled low.
            icacls = Path(os.environ['SystemRoot']) / 'System32/icacls.exe'
            subprocess.run([str(icacls), str(scratch), '/setintegritylevel', '(OI)(CI)L'],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
        with Path(path).open('rb') as original, source.open('xb') as staged:
            size = os.fstat(original.fileno()).st_size
            if kind not in UNMETERED_KINDS and size > DOCUMENT_IMPORT_BYTES:
                raise ValueError('Le document dépasse la limite de traitement.')
            remaining = size
            while remaining:
                chunk = original.read(min(remaining, 1024**2))
                if not chunk:
                    raise ValueError('Le document a changé pendant sa lecture.')
                staged.write(chunk)
                remaining -= len(chunk)
            if original.read(1):
                raise ValueError('Le document a changé pendant sa lecture.')
        output = scratch / 'result.json'
        request = scratch / 'request.json'
        request.write_text(json.dumps({'path': str(source), 'filename': Path(filename).name,
            'kind': kind, 'result': str(output), 'memory_bytes': EXTRACTION_MEMORY_BYTES}), encoding='utf-8')
        interpreter = Path(python or sys.executable).resolve()
        env = {name: os.environ[name] for name in ('SystemRoot', 'WINDIR', 'LANG', 'LC_CTYPE') if name in os.environ}
        env.update({name: str(scratch) for name in ('TEMP', 'TMP', 'TMPDIR', 'HOME', 'USERPROFILE')})
        env['PATH'] = str(interpreter.parent)
        env['KIARA_DOCUMENT_PARSER'] = '1'
        try:
            result = subprocess.run([str(interpreter), '-I', '-B', str(ROOT / 'scripts/extract_document_worker.py'),
                str(request)], env=env, cwd=scratch, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=EXTRACTION_TIMEOUT_SECONDS, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Extraction trop longue ; original conservé, traitement à reprendre') from exc
        if result.returncode or output.resolve() != output or not output.is_file() or output.stat().st_size > MAX_RESULT_BYTES:
            raise ValueError('Extraction interrompue ou capacité dépassée ; original conservé')
        response = json.loads(output.read_text(encoding='utf-8'))
        if not isinstance(response, dict) or type(response.get('ok')) is not bool:
            raise ValueError('Réponse du lecteur de document invalide.')
        if not response.get('ok'):
            raise ValueError(response.get('error') or 'Document illisible ; original conservé')
        expected = dict if kind in ('pdf_info', 'project_folder') else list
        if not isinstance(response.get('items'), expected):
            raise ValueError('Résultat du lecteur de document invalide.')
        if kind == 'mail_image':
            image = scratch / 'normalized.png'
            if image.resolve(strict=True) != image or image.stat().st_size > 128 * 1024**2:
                raise ValueError('Image normalisée invalide.')
            # The caller owns the outer temporary directory and consumes the PNG after this return.
            with tempfile.NamedTemporaryFile(dir=Path(path).parent, suffix='.png', delete=False) as target:
                with image.open('rb') as binary:
                    shutil.copyfileobj(binary, target)
            return [{'path': target.name}]
        return response['items']


def extract_cdc(path, filename):
    from backend.app.services.cdc_extraction import CdcExtractionError, ExtractedPage
    try:
        return [ExtractedPage(**item) for item in extract(path, filename, 'cdc')]
    except (ValueError, OSError) as exc:
        raise CdcExtractionError(str(exc)) from exc


def worker(request):
    from .process_limits import limit_process
    limit_process(request['memory_bytes'])
    if request['kind'] == 'pdf_info':
        from pypdf import PdfReader
        count = len(PdfReader(request['path']).pages)
        if count > 2000:
            raise ValueError('Document limité à 2000 pages')
        return {'pages': count}
    if request['kind'] == 'cdc':
        from backend.app.services.cdc_extraction import _extract_document_local
        items = [asdict(page) for page in _extract_document_local(Path(request['path']), request['filename'])]
    elif request['kind'] == 'project_folder':
        from backend.app.services.project_folder_reader import _extract_local
        items = _extract_local(Path(request['path']), request['filename'])
    elif request['kind'] == 'library':
        from .library_extraction import _extract_local
        items = _extract_local(Path(request['path']), request['filename'])
    elif request['kind'] == 'mail_attachment':
        from .mail_attachment_extraction import _extract_local
        items = _extract_local(Path(request['path']), request['filename'])
    elif request['kind'] == 'mail_pdfium':
        from .mail_attachment_extraction import _extract_pdfium
        items = _extract_pdfium(Path(request['path']))
    elif request['kind'] == 'mail_image':
        from .mail_attachment_extraction import _normalize_image
        normalized = _normalize_image(Path(request['path']))
        Path(normalized['path']).replace(Path(request['path']).with_name('normalized.png'))
        items = []
    else:
        raise ValueError('Format de commande d’extraction invalide')
    return items
