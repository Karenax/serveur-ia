"""Complète le texte d'un PDF du dossier projet par OCR Windows local.

Le lecteur de dossier signale ``empty`` ou ``partial`` quand des pages PDF ne
portent aucun texte extractible. Ce module relit alors ces seules pages avec le
profil OCR Windows déjà utilisé par la bibliothèque de sources
(``app.services.library_ocr``), sur une copie temporaire du PDF : l'original
n'est jamais modifié, aucune image n'est conservée et le dossier lu ne reçoit
aucune écriture.

Les repères de page et le texte déjà extrait sont conservés mot pour mot. Les
pages sont reconstituées à partir du seul résultat du lecteur (nombre de pages
et repères ``--- Page N ---`` / ``--- Page N (sans texte) ---``) : le PDF n'est
jamais rouvert hors sandbox, le lecteur PDFium multi-thread n'étant pas sûr. Un
bloc reconnu par OCR est explicitement balisé comme incertain : sa valeur doit
être vérifiée avant usage. Les statuts restent ``read`` si toutes les pages ont
du texte, sinon ``partial`` ou ``empty``. Une indisponibilité de l'OCR ne perd
pas le texte existant : elle est ajoutée à la raison et interdit la mise en
cache du résultat, afin qu'une tentative ultérieure puisse compléter le
document. Un résultat dont les repères ne permettent pas de reconstituer les
pages sans perte renonce à l'OCR et le signale.
"""
from __future__ import annotations

from collections import namedtuple
from importlib import import_module
import hashlib
from pathlib import Path
import re
import shutil
import tempfile

TRIGGER_STATUSES = frozenset({'empty', 'partial'})
OCR_MARKER = '[Texte OCR incertain — valeur à vérifier]'
AMBIGUOUS_NOTE = ('Pages du PDF non reconstituables sans perte ; OCR non tenté, '
                  'texte existant conservé.')
_HASH_CHUNK = 1024 * 1024
_MARKER_PREFIX = '--- Page '
_MISSING_MARKER = re.compile(r'^--- Page (?P<label>.+?) \(sans texte\) ---$')
_PLAIN_MARKER = re.compile(r'^--- Page (?P<label>.+?) ---$')

_Page = namedtuple('_Page', 'physical_page printed_page text')


class _FingerprintMismatch(ValueError):
    """La copie temporaire ne correspond plus à l'empreinte attendue."""


class _AmbiguousPages(ValueError):
    """Le résultat du lecteur ne permet pas de reconstituer les pages sans perte."""


def _ocr_backend():
    """Import différé : aucun accès base de données à l'import du module."""
    return import_module('app.services.library_ocr')


def _hash(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        while True:
            chunk = handle.read(_HASH_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _pages(result):
    """Pages reconstituées depuis le résultat du lecteur, sans rouvrir le PDF.

    Le nombre de pages et les repères produits par le lecteur suffisent : la
    position du repère donne la page physique, son libellé est conservé pour
    l'affichage. Un texte vide donne les pages ``1..N`` sans contenu. Toute
    forme ambiguë lève ``_AmbiguousPages`` afin qu'aucun texte ne soit perdu.
    """
    total = result['pages']
    text = result.get('text')
    if not isinstance(text, str):
        raise _AmbiguousPages(AMBIGUOUS_NOTE)
    if not text.strip():
        return [_Page(index, None, '') for index in range(1, total + 1)]
    lines = text.splitlines()
    markers = []
    for position, line in enumerate(lines):
        if not line.startswith(_MARKER_PREFIX):
            continue
        missing = _MISSING_MARKER.match(line)
        if missing is not None:
            marker = missing
        else:
            marker = _PLAIN_MARKER.match(line)
        if marker is None or not marker.group('label').strip():
            raise _AmbiguousPages(AMBIGUOUS_NOTE)
        markers.append((position, marker.group('label').strip(), missing is not None))
    if len(markers) != total or not markers or markers[0][0] != 0:
        raise _AmbiguousPages(AMBIGUOUS_NOTE)
    pages = []
    for index, (position, label, missing) in enumerate(markers):
        end = markers[index + 1][0] if index + 1 < len(markers) else len(lines)
        body = lines[position + 1:end]
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()
        if missing and body:
            raise _AmbiguousPages(AMBIGUOUS_NOTE)
        pages.append(_Page(index + 1, label, '' if missing else '\n'.join(body)))
    return pages


def _ambiguous(result):
    """Copie du résultat, texte intact, avec l'abandon de l'OCR signalé."""
    existing = str(result.get('reason') or '').strip()
    return {**result, 'reason': f'{existing} {AMBIGUOUS_NOTE}'.strip()}


def _short(exc):
    text = str(exc).strip()
    return text[:300] or type(exc).__name__


def _label(page):
    return getattr(page, 'printed_page', None) or getattr(page, 'physical_page', 0)


def _page_text(page):
    return (getattr(page, 'text', '') or '').strip()


def _applies(path, result):
    if not isinstance(result, dict):
        return False
    if result.get('status') not in TRIGGER_STATUSES:
        return False
    if Path(path).suffix.casefold() != '.pdf':
        return False
    pages = result.get('pages')
    return type(pages) is int and pages > 0


def _recognized_text(payload, page, expected_sha256):
    """Texte reconnu d'une page, après contrôle du contrat minimal."""
    if not isinstance(payload, dict):
        raise ValueError('Réponse OCR incompatible')
    text = payload.get('text')
    if not isinstance(text, str):
        raise ValueError('Réponse OCR incompatible')
    fingerprint = payload.get('original_sha256')
    if fingerprint is not None and str(fingerprint).lower() != expected_sha256:
        raise ValueError('Réponse OCR liée à un autre original')
    physical = payload.get('physical_page')
    if physical is not None and physical != getattr(page, 'physical_page', None):
        raise ValueError('Réponse OCR liée à une autre page')
    return text.strip()


def _merge(pages, ocr_texts, unavailable):
    """Reconstruit le texte en conservant les repères et le texte existants."""
    blocks = []
    missing = []
    recovered = []
    preserved = False
    for page in pages:
        label = _label(page)
        text = _page_text(page)
        physical = getattr(page, 'physical_page', None)
        if text:
            preserved = True
            blocks.append(f'--- Page {label} ---\n{text}')
        elif physical in ocr_texts:
            recovered.append(str(label))
            blocks.append(f'--- Page {label} (OCR incertain — valeur à vérifier) ---\n'
                          f'{OCR_MARKER}\n{ocr_texts[physical]}')
        else:
            missing.append(str(label))
            blocks.append(f'--- Page {label} (sans texte) ---')
    total = len(pages)
    notes = []
    if unavailable:
        notes.append(f'OCR Windows indisponible : {unavailable}')
    if recovered:
        notes.append('Texte OCR incertain ajouté pour les pages '
                     f'{", ".join(recovered)} ; valeur à vérifier.')
    if missing and recovered:
        notes.append(f'Page(s) sans texte : {", ".join(missing)} sur {total}.')
    elif missing and not recovered and not unavailable:
        notes.append(f'OCR sans texte pour les pages {", ".join(missing)}.')
    if recovered and not missing:
        status = 'read'
    elif recovered or preserved:
        status = 'partial'
    else:
        status = 'empty'
    text = '' if status == 'empty' else '\n\n'.join(blocks)
    return {
        'text': text,
        'status': status,
        'reason': ' '.join(notes),
        'pages': total,
        'ocr_unavailable': bool(unavailable),
    }


def complete(path, result, expected_sha256, *, root=None):
    """Complète par OCR les pages sans texte d'un résultat ``empty``/``partial``.

    ``root`` est le dossier lu, utilisé seulement pour refuser un répertoire
    temporaire qui tomberait à l'intérieur. L'empreinte attendue est celle de
    l'inventaire : elle est comparée avant et après l'OCR sur la copie.
    """
    if not _applies(path, result):
        return result
    try:
        pages = _pages(result)
    except _AmbiguousPages:
        return _ambiguous(result)
    if not pages:
        return result
    missing = [page for page in pages if not _page_text(page)]
    if not missing:
        return result
    expected = str(expected_sha256 or '').strip().lower()
    if len(expected) != 64:
        raise _FingerprintMismatch('Empreinte absente ou invalide ; OCR non tenté')
    ocr_texts = {}
    unavailable = ''
    attempted = False
    try:
        with tempfile.TemporaryDirectory(prefix='kiara-project-ocr-') as temporary:
            workdir = Path(temporary)
            if root is not None and _inside(workdir, root):
                raise ValueError('Répertoire temporaire dans le dossier lu')
            copy = workdir / 'original.pdf'
            shutil.copyfile(Path(path), copy)
            if _hash(copy) != expected:
                raise _FingerprintMismatch(
                    'Empreinte de la copie différente ; OCR refusé')
            try:
                settings = _ocr_backend().profile()
            except Exception as exc:
                settings = None
                unavailable = _short(exc)
            if settings is not None:
                attempted = True
                for page in missing:
                    try:
                        payload = _ocr_backend().recognize_page(
                            copy, getattr(page, 'physical_page', 0), workdir,
                            expected, settings)
                        text = _recognized_text(payload, page, expected)
                    except Exception as exc:
                        unavailable = _short(exc)
                        break
                    if text:
                        ocr_texts[getattr(page, 'physical_page', None)] = text
            if _hash(copy) != expected:
                raise _FingerprintMismatch(
                    'Copie modifiée pendant l’OCR ; résultat écarté')
    except _FingerprintMismatch:
        raise
    except (OSError, ValueError) as exc:
        unavailable = unavailable or _short(exc)
    if not ocr_texts and not unavailable and not attempted:
        return result
    return _merge(pages, ocr_texts, unavailable)


def _inside(child, parent):
    """Vrai si ``child`` est ``parent`` ou se trouve dessous (formes lexicales)."""
    try:
        return Path(child).resolve().is_relative_to(Path(parent).resolve())
    except (OSError, ValueError):
        return False
