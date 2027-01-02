"""Synthetic tests for the project folder corpus reader (no real data, no drive)."""
import hashlib
import json
import os
from pathlib import Path
import stat
import types

import pytest

from backend.app.services import project_folder_corpus as corpus


def _row(root, relative, *, kind='document', sha256=None, size=None, duplicate_of='',
         reason='', mtime_ns=None):
    path = root / relative
    data = path.read_bytes()
    return {
        'path': relative,
        'size': len(data) if size is None else size,
        'kind': kind,
        'sha256': hashlib.sha256(data).hexdigest() if sha256 is None else sha256,
        'duplicate_of': duplicate_of,
        'reason': reason,
        'mtime_ns': path.stat().st_mtime_ns if mtime_ns is None else mtime_ns,
    }


def _install(monkeypatch, rows, extract=None, safe_file=None):
    state = {'calls': 0}

    def default_extract(path):
        state['calls'] += 1
        return {'text': Path(path).read_text(encoding='utf-8'), 'status': 'read',
                'reason': '', 'pages': 1}

    reader = types.SimpleNamespace(extract_file=extract or default_extract)
    inventory = types.SimpleNamespace(
        inventory=lambda root: [dict(row) for row in rows],
        safe_file=safe_file or (lambda root, relative: Path(root) / relative),
    )
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory, reader))
    monkeypatch.setattr(corpus, '_extract',
                        lambda path: reader.extract_file(Path(path)))
    return state


@pytest.fixture
def layout(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    (root / 'a').mkdir()
    (root / 'b.txt').write_text('deux', encoding='utf-8')
    (root / 'a' / 'plan.dwg').write_bytes(b'cad')
    (root / 'a' / 'photo.png').write_bytes(b'png')
    return root, tmp_path / 'cache'


def _read(root, cache, **kwargs):
    return list(corpus.read_folder(root, cache, **kwargs))


def _cache_files(cache):
    directory = cache / 'documents'
    return list(directory.rglob('*.json')) if directory.exists() else []


def test_one_entry_per_file_sorted_with_reader_merge(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt'), _row(root, 'a/plan.dwg', kind='cad'),
            _row(root, 'a/photo.png', kind='media')]
    _install(monkeypatch, rows)
    seen = []

    entries = _read(root, cache, progress=lambda i, t, r: seen.append((i, t, r)))

    assert [entry['path'] for entry in entries] == ['a/photo.png', 'a/plan.dwg', 'b.txt']
    by_path = {entry['path']: entry for entry in entries}
    assert by_path['b.txt']['status'] == 'read'
    assert by_path['b.txt']['text'] == 'deux'
    assert by_path['b.txt']['pages'] == 1
    assert by_path['a/plan.dwg']['status'] == 'cad' and by_path['a/plan.dwg']['text'] == ''
    assert by_path['a/photo.png']['status'] == 'media' and by_path['a/photo.png']['text'] == ''
    assert [item[0] for item in seen] == [1, 2, 3]
    assert {item[1] for item in seen} == {3}
    assert all('text' not in item[2] for item in seen)
    assert all(set(item[2]) == set(corpus.FIELDS) | {'status', 'pages'} for item in seen)


def test_read_is_deterministic_across_runs(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt'), _row(root, 'a/photo.png', kind='media'),
            _row(root, 'a/plan.dwg', kind='cad')]
    _install(monkeypatch, rows)

    first = [(e['path'], e['status']) for e in _read(root, cache / 'one')]
    second = [(e['path'], e['status']) for e in _read(root, cache / 'two')]

    assert first == second == sorted(first)


def test_successful_extraction_is_reused_from_cache(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    state = _install(monkeypatch, rows)

    assert _read(root, cache)[0]['text'] == 'deux'
    assert state['calls'] == 1

    replay = {'calls': 0}

    def replaying(path):
        replay['calls'] += 1
        return {'text': 'rejoué', 'status': 'read', 'reason': '', 'pages': 2}

    _install(monkeypatch, rows, extract=replaying)
    cached = _read(root, cache)

    assert replay['calls'] == 0
    assert cached[0]['status'] == 'read'
    assert cached[0]['text'] == 'deux'
    assert cached[0]['pages'] == 1


def test_failed_extraction_is_never_reused(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    state = _install(monkeypatch, rows,
                     extract=lambda path: {'text': '', 'status': 'error',
                                           'reason': 'illisible', 'pages': 0})

    entry = _read(root, cache)[0]

    assert (entry['status'], entry['reason']) == ('error', 'illisible')
    assert _cache_files(cache) == []

    retry = {'calls': 0}

    def retrying(path):
        retry['calls'] += 1
        return {'text': 'deux', 'status': 'read', 'reason': '', 'pages': 1}

    _install(monkeypatch, rows, extract=retrying)
    assert _read(root, cache)[0]['text'] == 'deux'
    assert retry['calls'] == 1


def test_raising_reader_is_reported_and_not_cached(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]

    def boom(path):
        raise RuntimeError('lecteur indisponible')

    _install(monkeypatch, rows, extract=boom)
    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert 'lecteur indisponible' in entry['reason']
    assert _cache_files(cache) == []


def test_partial_result_is_cached_with_pages(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    _install(monkeypatch, rows,
             extract=lambda path: {'text': 'de', 'status': 'partial',
                                   'reason': 'tronqué', 'pages': 7})

    assert _read(root, cache)[0]['pages'] == 7

    def forbidden(path):
        raise AssertionError('extraction partielle rejouée')

    _install(monkeypatch, rows, extract=forbidden)
    cached = _read(root, cache)[0]

    assert (cached['status'], cached['text'], cached['reason'], cached['pages']) == \
        ('partial', 'de', 'tronqué', 7)


def test_cad_and_unsupported_classifications_are_cached_without_text(monkeypatch, layout):
    """A classified document is judged once per fingerprint and suffix."""
    root, cache = layout
    rows = [_row(root, 'a/plan.dwg', kind='document'),
            _row(root, 'a/photo.png', kind='document')]

    def classifying(path):
        name = Path(path).name
        if name.endswith('.dwg'):
            return {'text': 'dessin masqué', 'status': 'cad', 'reason': 'PDF dessin',
                    'pages': 3}
        return {'text': 'binaire', 'status': 'unsupported', 'reason': 'format inconnu',
                'pages': 0}

    _install(monkeypatch, rows, extract=classifying)
    entries = _read(root, cache)
    by_path = {entry['path']: entry for entry in entries}

    assert by_path['a/plan.dwg']['status'] == 'cad'
    assert by_path['a/plan.dwg']['text'] == '' and by_path['a/plan.dwg']['pages'] == 3
    assert by_path['a/plan.dwg']['reason'] == 'PDF dessin'
    assert by_path['a/photo.png']['status'] == 'unsupported'
    assert by_path['a/photo.png']['text'] == ''
    stored = sorted(_cache_files(cache))
    assert len(stored) == 2
    for path in stored:
        assert json.loads(path.read_text(encoding='utf-8'))['text'] == ''

    def forbidden(path):
        raise AssertionError('classement rejoué sur un document inchangé')

    state = _install(monkeypatch, rows, extract=forbidden)
    replayed = {entry['path']: entry for entry in _read(root, cache)}

    assert state['calls'] == 0
    assert replayed['a/plan.dwg']['status'] == 'cad'
    assert (replayed['a/plan.dwg']['text'], replayed['a/plan.dwg']['pages']) == ('', 3)
    assert (replayed['a/photo.png']['status'], replayed['a/photo.png']['text']) == \
        ('unsupported', '')


def test_cad_cache_ignores_any_cached_text(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'a/plan.dwg', kind='document')]
    _install(monkeypatch, rows,
             extract=lambda path: {'text': '', 'status': 'cad', 'reason': 'PDF dessin',
                                   'pages': 1})
    _read(root, cache)
    path = _cache_files(cache)[0]
    payload = json.loads(path.read_text(encoding='utf-8'))
    payload['text'] = 'texte hérité'
    path.write_text(json.dumps(payload), encoding='utf-8')

    state = _install(monkeypatch, rows, extract=lambda path: {'text': 'x', 'status': 'read',
                                                             'reason': '', 'pages': 1})
    entry = _read(root, cache)[0]

    assert state['calls'] == 0
    assert (entry['status'], entry['text']) == ('cad', '')


def test_unknown_reader_status_is_refused(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    _install(monkeypatch, rows,
             extract=lambda path: {'text': 'x', 'status': 'mystery', 'reason': '', 'pages': 1})

    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert 'mystery' in entry['reason']
    assert entry['text'] == ''
    assert _cache_files(cache) == []


def test_missing_fingerprint_skips_extraction(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt', sha256='')]
    state = _install(monkeypatch, rows)

    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert state['calls'] == 0


def test_fingerprint_mismatch_refuses_extraction(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt', sha256='0' * 64)]
    state = _install(monkeypatch, rows)

    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert 'Empreinte différente' in entry['reason']
    assert state['calls'] == 0


def test_file_modified_during_extraction_is_discarded(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]

    def mutate(path):
        Path(path).write_text('deuxX', encoding='utf-8')
        return {'text': 'deux', 'status': 'read', 'reason': '', 'pages': 1}

    _install(monkeypatch, rows, extract=mutate)
    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert 'modifié' in entry['reason']
    assert _cache_files(cache) == []


def test_safe_file_rejection_is_reported(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    state = _install(monkeypatch, rows,
                     safe_file=lambda base, relative: (_ for _ in ()).throw(
                         ValueError('hors racine')))

    entry = _read(root, cache)[0]

    assert entry['status'] == 'error'
    assert 'hors racine' in entry['reason']
    assert state['calls'] == 0


def test_other_kinds_keep_their_status_without_text(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'a/photo.png', kind='duplicate', duplicate_of='a/plan.dwg'),
            _row(root, 'a/plan.dwg', kind='outside'),
            _row(root, 'b.txt', kind='temporary')]
    state = _install(monkeypatch, rows)

    entries = _read(root, cache)

    assert {entry['status'] for entry in entries} == {'duplicate', 'outside', 'temporary'}
    assert all(entry['text'] == '' for entry in entries)
    assert state['calls'] == 0


def test_cache_inside_root_and_missing_root_are_refused(monkeypatch, layout):
    root, cache = layout
    _install(monkeypatch, [])

    with pytest.raises(ValueError, match='cache'):
        list(corpus.read_folder(root, root / 'cache'))
    with pytest.raises(ValueError, match='introuvable'):
        list(corpus.read_folder(root / 'absent', cache))
    with pytest.raises(TypeError):
        list(corpus.read_folder(root, cache, progress=42))


def test_invalid_inventory_contract_is_explicit(monkeypatch, layout):
    root, cache = layout
    _install(monkeypatch, [{'path': '../evasion', 'kind': 'document', 'size': 1,
                            'sha256': 'a' * 64, 'duplicate_of': '', 'reason': '',
                            'mtime_ns': 1}])

    with pytest.raises(ValueError, match='non relatif'):
        _read(root, cache)

    _install(monkeypatch, [{'path': 'b.txt', 'kind': 'inconnu', 'size': 1,
                            'sha256': 'a' * 64, 'duplicate_of': '', 'reason': '',
                            'mtime_ns': 1}])
    with pytest.raises(ValueError, match='type inconnu'):
        _read(root, cache)


def test_manifest_and_progress_describe_the_reading(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt'), _row(root, 'a/plan.dwg', kind='cad'),
            _row(root, 'a/photo.png', kind='media')]
    _install(monkeypatch, rows)

    entries = _read(root, cache)

    manifest = json.loads((cache / 'manifest.json').read_text(encoding='utf-8'))
    progress = json.loads((cache / 'progress.json').read_text(encoding='utf-8'))
    assert manifest['phase'] == 'complete'
    assert manifest['total'] == len(entries) == 3
    assert {entry['path'] for entry in manifest['entries']} == \
        {'a/photo.png', 'a/plan.dwg', 'b.txt'}
    assert all('text' not in entry for entry in manifest['entries'])
    assert {entry['status'] for entry in manifest['entries']} == {'read', 'cad', 'media'}
    assert progress['phase'] == 'done'
    assert (progress['done'], progress['total']) == (3, 3)
    assert progress['counts'] == {'read': 1, 'cad': 1, 'media': 1}


def test_nothing_is_written_inside_the_read_folder(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt'), _row(root, 'a/photo.png', kind='media')]
    _install(monkeypatch, rows)
    before = sorted(str(path.relative_to(root)) for path in root.rglob('*'))

    _read(root, cache)

    after = sorted(str(path.relative_to(root)) for path in root.rglob('*'))
    assert before == after
    assert (cache / 'manifest.json').is_file() and not (root / 'cache').exists()


def test_atomic_replace_retries_a_windows_sharing_violation(monkeypatch, tmp_path):
    """WinError 5 on os.replace is retried briefly, then the write succeeds."""
    payload = tmp_path / 'progress.json'
    payload.write_text('{"phase": "old"}', encoding='utf-8')
    attempts = []
    delays = []
    real_replace = corpus.os.replace

    def flaky(source, target):
        attempts.append((Path(source), Path(target)))
        if len(attempts) <= 2:
            raise PermissionError(13, 'Accès refusé', str(target), 5)
        real_replace(source, target)

    monkeypatch.setattr(corpus.os, 'replace', flaky)
    monkeypatch.setattr(corpus.time, 'sleep', delays.append)

    corpus._write_json(payload, {'phase': 'reading', 'done': 2})

    assert len(attempts) == 3
    assert delays == [0.02, 0.04]
    assert json.loads(payload.read_text(encoding='utf-8')) == {'phase': 'reading', 'done': 2}
    assert sorted(path.name for path in tmp_path.iterdir()) == ['progress.json']


def test_temporary_name_never_repeats_the_final_name(monkeypatch, tmp_path):
    """The temporary name stays short: Win32 has no room for the final name again."""
    target = tmp_path / ('a' * 120 + '.json')
    captured = {}
    real_replace = corpus.os.replace

    def capture(source, destination):
        captured['source'] = Path(source)
        real_replace(source, destination)

    monkeypatch.setattr(corpus.os, 'replace', capture)

    corpus._write_json(target, {'phase': 'reading'})

    temporary = captured['source']
    assert target.is_file()
    assert temporary.parent == target.parent
    assert temporary.name.startswith('.') and temporary.name.endswith('.tmp')
    assert len(temporary.name) == len('.') + 32 + len('.tmp')
    assert target.name not in temporary.name
    assert len(str(temporary)) <= len(str(target))
    assert sorted(path.name for path in tmp_path.iterdir()) == [target.name]


def test_documents_cache_write_stays_reachable_with_a_long_store(monkeypatch, tmp_path):
    """A deep documents cache still writes: only the short temporary is added."""
    store = tmp_path / ('cache-' + 'd' * 60)
    sha256 = hashlib.sha256(b'contrat').hexdigest()
    target = corpus._cache_path(store, sha256, '.docx')
    real_replace = corpus.os.replace
    seen = []

    def capture(source, destination):
        seen.append(len(str(source)))
        real_replace(source, destination)

    monkeypatch.setattr(corpus.os, 'replace', capture)

    corpus._write_json(target, {'version': corpus.CACHE_VERSION, 'sha256': sha256})

    assert target.is_file()
    assert len(seen) == 1 and seen[0] <= len(str(target))
    assert [path.name for path in target.parent.iterdir()] == [target.name]


def test_atomic_replace_gives_up_after_bounded_retries(monkeypatch, tmp_path):
    payload = tmp_path / 'progress.json'
    attempts = []

    def blocked(source, target):
        attempts.append(target)
        raise PermissionError(13, 'Accès refusé', str(target), 5)

    monkeypatch.setattr(corpus.os, 'replace', blocked)
    monkeypatch.setattr(corpus.time, 'sleep', lambda seconds: None)

    with pytest.raises(PermissionError):
        corpus._write_json(payload, {'phase': 'reading'})

    assert len(attempts) == corpus.REPLACE_ATTEMPTS
    assert not payload.exists()
    assert list(tmp_path.iterdir()) == []


def test_atomic_replace_does_not_retry_other_errors(monkeypatch, tmp_path):
    attempts = []

    def broken(source, target):
        attempts.append(target)
        raise OSError(28, 'Espace insuffisant')

    monkeypatch.setattr(corpus.os, 'replace', broken)
    monkeypatch.setattr(corpus.time, 'sleep', lambda seconds: None)

    with pytest.raises(OSError, match='Espace insuffisant'):
        corpus._write_json(tmp_path / 'progress.json', {'phase': 'reading'})

    assert len(attempts) == 1
    assert list(tmp_path.iterdir()) == []


def test_sharing_violation_detection_covers_windows_codes():
    assert corpus._is_sharing_violation(PermissionError(13, 'refusé'))
    assert corpus._is_sharing_violation(OSError(32, 'partagé', None, 32))
    assert corpus._is_sharing_violation(OSError(28, 'plein', None, 28)) is False


def test_progress_survives_a_contended_replacement(monkeypatch, layout):
    """A busy progress.json must not abort the reading: the write is retried."""
    root, cache = layout
    rows = [_row(root, 'b.txt'), _row(root, 'a/photo.png', kind='media')]
    _install(monkeypatch, rows)
    real_replace = corpus.os.replace
    failures = {'left': 2}

    def contended(source, target):
        if Path(target).name == 'progress.json' and failures['left']:
            failures['left'] -= 1
            raise PermissionError(13, 'Accès refusé', str(target), 5)
        real_replace(source, target)

    monkeypatch.setattr(corpus.os, 'replace', contended)
    monkeypatch.setattr(corpus.time, 'sleep', lambda seconds: None)

    entries = _read(root, cache)

    assert [entry['path'] for entry in entries] == ['a/photo.png', 'b.txt']
    assert failures['left'] == 0
    progress = json.loads((cache / 'progress.json').read_text(encoding='utf-8'))
    assert (progress['phase'], progress['done']) == ('done', 2)


def test_workers_default_six_and_never_capped(monkeypatch):
    monkeypatch.delenv('KIARA_PROJECT_FOLDER_WORKERS', raising=False)
    assert corpus.DEFAULT_WORKERS == 6
    assert corpus._workers() == 6

    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '96')
    assert corpus._workers() == 96

    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '0')
    assert corpus._workers() == 6
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', 'many')
    assert corpus._workers() == 6


def test_extraction_no_longer_spawns_a_second_process(monkeypatch, layout):
    """The reader already bounds extraction in its confined subprocess."""
    root, _cache = layout
    assert not hasattr(corpus, '_extract_isolated')
    assert not hasattr(corpus, '_extraction_worker')
    assert not hasattr(corpus, 'multiprocessing')

    state = {'calls': 0}

    def extract(path):
        state['calls'] += 1
        return {'text': Path(path).read_text(encoding='utf-8'), 'status': 'read',
                'reason': '', 'pages': 1}

    reader = types.SimpleNamespace(extract_file=extract)
    inventory = types.SimpleNamespace(
        inventory=lambda base: [], safe_file=lambda base, relative: Path(base) / relative)
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory, reader))

    payload = corpus._extract(root / 'b.txt')

    assert payload == {'text': 'deux', 'status': 'read', 'reason': '', 'pages': 1}
    assert state['calls'] == 1


def test_error_payload_never_carries_text_nor_reaches_cache(monkeypatch, layout):
    root, cache = layout
    rows = [_row(root, 'b.txt')]
    _install(monkeypatch, rows,
             extract=lambda path: {'text': 'contenu partiel', 'status': 'error',
                                   'reason': '', 'pages': 4})

    entry = _read(root, cache)[0]

    assert (entry['status'], entry['text'], entry['pages']) == ('error', '', 0)
    assert entry['reason'] == 'Lecture en erreur sans motif'
    assert _cache_files(cache) == []


def _fake_windows(monkeypatch):
    monkeypatch.setattr(corpus, '_windows', lambda: True)


def test_extended_form_is_a_prefix_rewrite(monkeypatch):
    _fake_windows(monkeypatch)

    assert str(corpus._extended(r'C:\temp\kiara')) == r'\\?\C:\temp\kiara'
    assert str(corpus._extended(r'\\srv\partage\kiara')) == r'\\?\UNC\srv\partage\kiara'


def test_extended_form_is_idempotent(monkeypatch):
    _fake_windows(monkeypatch)

    assert str(corpus._extended(r'\\?\C:\temp\kiara')) == r'\\?\C:\temp\kiara'
    assert str(corpus._extended(r'\\?\UNC\srv\partage\kiara')) == \
        r'\\?\UNC\srv\partage\kiara'
    assert str(corpus._extended(r'\\?\unc\srv\partage\kiara')) == \
        r'\\?\unc\srv\partage\kiara'


def test_extended_form_off_windows_is_the_plain_path(monkeypatch):
    monkeypatch.setattr(corpus, '_windows', lambda: False)
    root = Path('dossier')

    assert corpus._extended(root) == root


def test_within_tolerates_mixed_extended_and_plain_forms(monkeypatch):
    _fake_windows(monkeypatch)
    extended = r'\\?\C:\race\dossier'
    plain = r'C:\race\dossier'

    assert corpus._within(plain + r'\a.txt', extended)
    assert corpus._within(extended + r'\a.txt', plain)
    assert corpus._within(extended, extended)
    assert corpus._within(r'\\?\UNC\srv\p\a.txt', r'\\srv\p')
    assert not corpus._within(plain + r'X\a.txt', extended)
    assert not corpus._within(plain, extended + r'\sous')
    assert not corpus._within(r'\\?\UNC\srv\autre', r'\\?\UNC\srv\p')


def test_extended_folder_is_given_to_inventory_and_guard(monkeypatch, layout):
    root, cache = layout
    seen = {}
    safe_calls = []

    def inventory(base):
        seen['base'] = str(base)
        return [_row(root, 'b.txt')]

    def safe_file(base, relative):
        safe_calls.append(str(base))
        return root / relative

    inventory_module = types.SimpleNamespace(inventory=inventory, safe_file=safe_file)
    reader = types.SimpleNamespace(extract_file=lambda path: {
        'text': Path(path).read_text(encoding='utf-8'), 'status': 'read',
        'reason': '', 'pages': 1})
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory_module, reader))
    monkeypatch.setattr(corpus, '_extract', lambda path: reader.extract_file(Path(path)))
    _fake_windows(monkeypatch)

    entries = _read(root, cache)

    assert entries[0]['status'] == 'read' and entries[0]['text'] == 'deux'
    assert seen['base'].startswith('\\\\?\\')
    assert corpus._comparable(seen['base']) == corpus._comparable(root.resolve())
    assert safe_calls == [seen['base']]


def test_cache_guard_still_sees_an_inside_root_across_forms(monkeypatch, layout):
    root, _cache = layout
    _install(monkeypatch, [])
    _fake_windows(monkeypatch)

    with pytest.raises(ValueError, match='cache'):
        list(corpus.read_folder(root, root / 'cache'))


def test_root_symbolic_link_is_refused(monkeypatch, tmp_path):
    real = tmp_path / 'reel'
    real.mkdir()
    (real / 'b.txt').write_text('deux', encoding='utf-8')
    link = tmp_path / 'lien'
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('liens symboliques indisponibles')
    _install(monkeypatch, [_row(real, 'b.txt')])

    with pytest.raises(ValueError, match='lien'):
        list(corpus.read_folder(link, tmp_path / 'cache'))


def test_root_reparse_point_is_refused_before_resolve():
    class Junction:
        st_mode = stat.S_IFDIR | 0o777
        st_file_attributes = 0x400

        def lstat(self):
            return self

    class Folder:
        st_mode = stat.S_IFDIR | 0o777
        st_file_attributes = 0x10

        def lstat(self):
            return self

    with pytest.raises(ValueError, match='lien'):
        corpus._refuse_linked_root(Junction())
    assert corpus._refuse_linked_root(Folder()) is None
