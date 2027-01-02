"""Tests synthétiques de la complétion OCR des PDF du dossier projet.

Les pages sont reconstituées depuis le résultat du lecteur : aucun test n'ouvre
de PDF et le lecteur PDFium multi-thread est surveillé pour rester inutilisé.
"""
import hashlib
import json
from pathlib import Path
import types

import pytest

from backend.app.services import project_folder_corpus as corpus
from backend.app.services import project_folder_ocr as ocr
from backend.app.services import project_folder_reader as reader


@pytest.fixture(autouse=True)
def _reader_never_called(monkeypatch):
    """Interdit tout réappel du lecteur PDF (PDFium multi-thread non sûr)."""
    calls = []

    def fail(path):
        calls.append(path)
        raise AssertionError('le lecteur PDF ne doit jamais être rappelé')

    monkeypatch.setattr(reader, '_pdf_pages', fail)
    return calls


def _blocks(*pages):
    """Texte du lecteur : ``(libellé, texte)`` ou ``(libellé, None)`` sans texte."""
    blocks = []
    for label, text in pages:
        if text is None:
            blocks.append(f'--- Page {label} (sans texte) ---')
        else:
            blocks.append(f'--- Page {label} ---\n{text}')
    return '\n\n'.join(blocks)


class _Backend:
    """Profil et reconnaissance factices : aucun PowerShell, aucune image."""

    def __init__(self, texts, profile_error=None, page_errors=None):
        self.texts = dict(texts)
        self.profile_error = profile_error
        self.page_errors = dict(page_errors or {})
        self.calls = []
        self.storages = []
        self.copy_hashes = []

    def profile(self):
        if self.profile_error is not None:
            raise self.profile_error
        return {'language': 'fr-FR', 'render': {'contract': 1}}

    def recognize_page(self, original, page, storage, expected_hash, settings):
        self.calls.append((page, expected_hash))
        self.storages.append(Path(storage))
        self.copy_hashes.append(hashlib.sha256(Path(original).read_bytes()).hexdigest())
        if page in self.page_errors:
            raise self.page_errors[page]
        return {'text': self.texts.get(page, ''), 'original_sha256': expected_hash,
                'physical_page': page, 'profile': settings}


def _pdf(tmp_path, name='doc.pdf', content=b'%PDF-1.4 synthetique'):
    path = tmp_path / name
    path.write_bytes(content)
    return path, hashlib.sha256(content).hexdigest()


def _install(monkeypatch, backend):
    monkeypatch.setattr(ocr, '_ocr_backend', lambda: backend)


def _result(status, pages, text='', reason=''):
    return {'text': text, 'status': status, 'reason': reason, 'pages': pages}


def test_module_has_no_reader_accessor():
    assert not hasattr(ocr, '_reader')


def test_empty_pdf_is_completed_and_explicitly_flagged(monkeypatch, tmp_path,
                                                       _reader_never_called):
    path, digest = _pdf(tmp_path)
    backend = _Backend({1: 'Première page', 2: 'Deuxième page'})
    _install(monkeypatch, backend)

    completed = ocr.complete(path, _result('empty', 2, reason='Aucun texte'), digest)

    assert (completed['status'], completed['pages']) == ('read', 2)
    assert completed['text'].count(ocr.OCR_MARKER) == 2
    assert '--- Page 1 (OCR incertain — valeur à vérifier) ---' in completed['text']
    assert 'Première page' in completed['text'] and 'Deuxième page' in completed['text']
    assert 'valeur à vérifier' in completed['reason']
    assert backend.calls == [(1, digest), (2, digest)]
    assert all(item == digest for item in backend.copy_hashes)
    assert all(not storage.exists() for storage in backend.storages)
    assert sorted(item.name for item in tmp_path.iterdir()) == ['doc.pdf']
    assert path.read_bytes() == b'%PDF-1.4 synthetique'
    assert completed['ocr_unavailable'] is False
    assert _reader_never_called == []


def test_partial_pdf_keeps_existing_text_and_only_ocrs_missing_pages(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    backend = _Backend({2: 'Suite reconnue'})
    _install(monkeypatch, backend)
    text = _blocks((1, 'TEXTE EXISTANT'), (2, None))

    completed = ocr.complete(path, _result('partial', 2, text=text), digest)

    assert completed['status'] == 'read'
    assert '--- Page 1 ---\nTEXTE EXISTANT' in completed['text']
    assert 'Suite reconnue' in completed['text']
    assert ocr.OCR_MARKER in completed['text']
    assert backend.calls == [(2, digest)]


def test_existing_page_text_is_preserved_with_its_blank_lines(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    _install(monkeypatch, _Backend({2: 'Seconde'}))
    original = 'Ligne A\n\nLigne B'
    text = _blocks((1, original), (2, None))

    completed = ocr.complete(path, _result('partial', 2, text=text), digest)

    assert f'--- Page 1 ---\n{original}' in completed['text']
    assert ('--- Page 2 (OCR incertain — valeur à vérifier) ---\n'
            f'{ocr.OCR_MARKER}\nSeconde') in completed['text']


def test_printed_labels_are_kept_while_physical_pages_are_ocrd(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    backend = _Backend({2: 'Reconnu'})
    _install(monkeypatch, backend)
    text = _blocks(('I', 'Couverture'), ('II', None))

    completed = ocr.complete(path, _result('partial', 2, text=text), digest)

    assert '--- Page I ---\nCouverture' in completed['text']
    assert ('--- Page II (OCR incertain — valeur à vérifier) ---\n'
            f'{ocr.OCR_MARKER}\nReconnu') in completed['text']
    assert backend.calls == [(2, digest)]


@pytest.mark.parametrize('text,pages', [
    ('TEXTE SANS REPERE', 2),
    (_blocks((1, 'un seule page')), 3),
    ('préambule\n' + _blocks((1, 'texte')), 1),
    (_blocks((1, None)) + '\ntexte hors repère', 1),
    ('--- Page 1\nTEXTE', 1),
])
def test_ambiguous_pages_renounce_ocr_and_keep_the_text(monkeypatch, tmp_path, text, pages):
    path, digest = _pdf(tmp_path)
    backend = _Backend({1: 'jamais'})
    _install(monkeypatch, backend)

    result = _result('partial', pages, text=text, reason='Motif initial')
    completed = ocr.complete(path, result, digest)

    assert completed['text'] == text
    assert completed['status'] == 'partial'
    assert 'Motif initial' in completed['reason']
    assert ocr.AMBIGUOUS_NOTE in completed['reason']
    assert 'ocr_unavailable' not in completed
    assert backend.calls == []


def test_unrecognized_page_leaves_a_partial_result(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    _install(monkeypatch, _Backend({2: ''}))
    text = _blocks((1, 'TEXTE'), (2, None))

    completed = ocr.complete(path, _result('partial', 2, text=text), digest)

    assert completed['status'] == 'partial'
    assert '--- Page 2 (sans texte) ---' in completed['text']
    assert completed['reason'] == 'OCR sans texte pour les pages 2.'


def test_all_pages_unrecognized_stay_empty(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    _install(monkeypatch, _Backend({}))

    completed = ocr.complete(path, _result('empty', 2), digest)

    assert (completed['status'], completed['text']) == ('empty', '')
    assert completed['reason'] == 'OCR sans texte pour les pages 1, 2.'


def test_unavailable_ocr_keeps_the_result_and_reports_the_reason(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    backend = _Backend({}, profile_error=RuntimeError('aucune langue installée'))
    _install(monkeypatch, backend)

    completed = ocr.complete(path, _result('empty', 2), digest)

    assert completed['status'] == 'empty'
    assert 'OCR Windows indisponible : aucune langue installée' in completed['reason']
    assert completed['ocr_unavailable'] is True
    assert backend.calls == []
    assert all(not storage.exists() for storage in backend.storages)


def test_failure_on_a_later_page_keeps_the_pages_already_recovered(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    backend = _Backend({1: 'Page un'}, page_errors={2: RuntimeError('moteur interrompu')})
    _install(monkeypatch, backend)

    completed = ocr.complete(path, _result('empty', 2), digest)

    assert completed['status'] == 'partial'
    assert 'Page un' in completed['text']
    assert 'OCR Windows indisponible : moteur interrompu' in completed['reason']
    assert 'Page(s) sans texte : 2 sur 2.' in completed['reason']


@pytest.mark.parametrize('status', ['cad', 'read', 'unsupported', 'error'])
def test_identified_plans_and_other_statuses_are_never_ocrd(monkeypatch, tmp_path, status):
    path, digest = _pdf(tmp_path)
    backend = _Backend({1: 'jamais'})
    _install(monkeypatch, backend)

    result = _result(status, 1, text=_blocks((1, None)))
    assert ocr.complete(path, result, digest) == result
    assert backend.calls == []


def test_non_pdf_and_page_less_results_are_ignored(monkeypatch, tmp_path):
    text_path = tmp_path / 'note.txt'
    text_path.write_text('vide', encoding='utf-8')
    backend = _Backend({1: 'jamais'})
    _install(monkeypatch, backend)

    assert ocr.complete(text_path, _result('empty', 1), 'a' * 64)['status'] == 'empty'
    pdf, digest = _pdf(tmp_path)
    assert ocr.complete(pdf, _result('empty', 0), digest)['pages'] == 0
    assert backend.calls == []


def test_copy_fingerprint_mismatch_refuses_ocr(monkeypatch, tmp_path):
    path, _digest = _pdf(tmp_path)
    backend = _Backend({1: 'jamais'})
    _install(monkeypatch, backend)

    with pytest.raises(ValueError, match='Empreinte de la copie différente'):
        ocr.complete(path, _result('empty', 1), '0' * 64)

    assert backend.calls == []
    assert all(not storage.exists() for storage in backend.storages)


def test_pages_without_text_but_already_complete_are_not_reopened(monkeypatch, tmp_path):
    path, digest = _pdf(tmp_path)
    backend = _Backend({1: 'jamais'})
    _install(monkeypatch, backend)

    result = _result('partial', 1, text=_blocks((1, 'déjà lu')))
    assert ocr.complete(path, result, digest) == result
    assert backend.calls == []


def _row(root, relative, data):
    return {'path': relative, 'size': len(data), 'kind': 'document',
            'sha256': hashlib.sha256(data).hexdigest(), 'duplicate_of': '',
            'reason': '', 'mtime_ns': (root / relative).stat().st_mtime_ns}


def _install_corpus(monkeypatch, root, row, extract, backend):
    inventory = types.SimpleNamespace(
        inventory=lambda base: [dict(row)],
        safe_file=lambda base, relative: Path(root) / relative)
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory, None))
    monkeypatch.setattr(corpus, '_extract', lambda path: extract)
    monkeypatch.setattr(ocr, '_ocr_backend', lambda: backend)


def test_corpus_completes_empty_pdf_and_caches_the_ocr_text(monkeypatch, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    data = b'%PDF-1.4 synthetique'
    (root / 'doc.pdf').write_bytes(data)
    row = _row(root, 'doc.pdf', data)
    backend = _Backend({1: 'Contenu reconnu'})
    _install_corpus(monkeypatch, root, row,
                    {'text': '', 'status': 'empty', 'reason': 'Aucun texte', 'pages': 1},
                    backend)
    cache = tmp_path / 'cache'

    entry = corpus._read_document(row, root, cache)

    assert (entry['status'], entry['text']) == ('read', entry['text'])
    assert 'Contenu reconnu' in entry['text'] and ocr.OCR_MARKER in entry['text']
    assert backend.calls
    cached = list((cache / 'documents').rglob('*.json'))
    assert len(cached) == 1
    payload = json.loads(cached[0].read_text(encoding='utf-8'))
    assert payload['version'] == corpus.CACHE_VERSION
    assert payload['status'] == 'read' and 'Contenu reconnu' in payload['text']


def test_corpus_does_not_cache_a_result_when_ocr_is_unavailable(monkeypatch, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    data = b'%PDF-1.4 synthetique'
    (root / 'doc.pdf').write_bytes(data)
    row = _row(root, 'doc.pdf', data)
    backend = _Backend({}, profile_error=RuntimeError('OCR absent'))
    _install_corpus(monkeypatch, root, row,
                    {'text': '', 'status': 'empty', 'reason': 'Aucun texte', 'pages': 1},
                    backend)
    cache = tmp_path / 'cache'

    entry = corpus._read_document(row, root, cache)

    assert entry['status'] == 'empty'
    assert 'OCR Windows indisponible : OCR absent' in entry['reason']
    documents = cache / 'documents'
    assert not documents.exists() or not list(documents.rglob('*.json'))


def test_corpus_discards_a_file_modified_during_ocr(monkeypatch, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    data = b'%PDF-1.4 synthetique'
    (root / 'doc.pdf').write_bytes(data)
    row = _row(root, 'doc.pdf', data)
    backend = _Backend({1: 'Texte'})

    def mutating_recognize(original, page, storage, expected_hash, settings):
        (root / 'doc.pdf').write_bytes(data + b'X')
        return {'text': 'Texte', 'original_sha256': expected_hash, 'physical_page': page}

    backend.recognize_page = mutating_recognize
    _install_corpus(monkeypatch, root, row,
                    {'text': '', 'status': 'empty', 'reason': '', 'pages': 1},
                    backend)
    cache = tmp_path / 'cache'

    entry = corpus._read_document(row, root, cache)

    assert entry['status'] == 'error'
    assert 'modifié pendant l’OCR' in entry['reason']
    documents = cache / 'documents'
    assert not documents.exists() or not list(documents.rglob('*.json'))
