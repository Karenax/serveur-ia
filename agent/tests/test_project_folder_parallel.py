"""Synthetic tests for the parallel scheduling of the project folder corpus.

Only disposable folders and fake readers are used: no real project data, no
mapped drive. Nothing here starts a parser process.
"""
import hashlib
import json
import os
from pathlib import Path
import threading
import types
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.app.services import project_folder_corpus as corpus


def _write(root, name, text):
    path = root / name
    path.write_text(text, encoding='utf-8')
    return path


def _row(root, relative, *, kind='document', sha256=None):
    data = (root / relative).read_bytes()
    return {
        'path': relative,
        'size': len(data),
        'kind': kind,
        'sha256': hashlib.sha256(data).hexdigest() if sha256 is None else sha256,
        'duplicate_of': '',
        'reason': '',
        'mtime_ns': (root / relative).stat().st_mtime_ns,
    }


def _install(monkeypatch, rows, extract):
    reader = types.SimpleNamespace(extract_file=extract)
    inventory = types.SimpleNamespace(
        inventory=lambda base: [dict(row) for row in rows],
        safe_file=lambda base, relative: Path(base) / relative,
    )
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory, reader))
    monkeypatch.setattr(corpus, '_extract',
                        lambda path: reader.extract_file(Path(path)))


def _read(root, cache, **kwargs):
    return list(corpus.read_folder(root, cache, **kwargs))


def _read_result(path):
    return {'text': Path(path).read_text(encoding='utf-8'), 'status': 'read',
            'reason': '', 'pages': 1}


@pytest.fixture
def parallel_root(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    names = ['a-lent.txt', 'b.txt', 'c.txt', 'd.txt']
    for name in names:
        _write(root, name, name[0])
    return root, tmp_path / 'cache', names


def test_slow_head_does_not_starve_the_other_workers(monkeypatch, parallel_root):
    """With two workers, the slow head must not hold back files beyond the queue.

    The head file waits until the three later documents have started. A pool fed
    only by the reading order would leave ``c.txt`` and ``d.txt`` unqueued while
    the head waits, so the handshake would never complete.
    """
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '2')
    rows = [_row(root, name) for name in names]
    head = names[0]
    started = []
    finished = []
    lock = threading.Lock()
    others_started = threading.Event()

    def extract(path):
        name = Path(path).name
        with lock:
            started.append(name)
            if len([item for item in started if item != head]) == len(names) - 1:
                others_started.set()
        if name == head:
            # Bounded wait: the test fails instead of hanging on a regression.
            others_started.wait(10)
        result = _read_result(path)
        with lock:
            finished.append(name)
        return result

    _install(monkeypatch, rows, extract)

    entries = _read(root, cache)

    assert others_started.is_set(), 'les fichiers suivants n’ont jamais démarré'
    assert [entry['path'] for entry in entries] == names
    assert {entry['status'] for entry in entries} == {'read'}
    assert [entry['text'] for entry in entries] == [name[0] for name in names]
    # The head did finish, but after at least one of the later files.
    assert set(finished) == set(names)
    assert finished[0] != head


def test_emission_stays_ordered_when_later_files_finish_first(monkeypatch, parallel_root):
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '2')
    rows = [_row(root, name) for name in names]
    head = names[0]
    others_done = threading.Event()
    seen = []

    def extract(path):
        name = Path(path).name
        if name == head:
            others_done.wait(10)
        else:
            seen.append(name)
            if len(seen) == len(names) - 1:
                others_done.set()
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    entries = _read(root, cache, progress=lambda index, total, row: None)

    assert seen == [names[1], names[2], names[3]]
    assert [entry['path'] for entry in entries] == sorted(names) == names


def test_progress_is_emitted_in_order_and_never_ahead(monkeypatch, parallel_root):
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '4')
    rows = [_row(root, name) for name in names]
    seen = []

    def extract(path):
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    _read(root, cache, progress=lambda index, total, row: seen.append(
        (index, total, row['path'])))

    assert [item[0] for item in seen] == [1, 2, 3, 4]
    assert {item[1] for item in seen} == {4}
    assert [item[2] for item in seen] == names


def test_every_document_is_queued_before_the_first_result(monkeypatch, parallel_root):
    """The whole document set reaches the pool before any result is awaited."""
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '2')
    rows = [_row(root, name) for name in names]
    record = {'at_first_result': None, 'submitted': 0}

    class RecordingPool(ThreadPoolExecutor):
        def submit(self, fn, *args, **kwargs):
            record['submitted'] += 1
            future = super().submit(fn, *args, **kwargs)
            original = future.result

            def result(*inner, **kw):
                if record['at_first_result'] is None:
                    record['at_first_result'] = record['submitted']
                return original(*inner, **kw)

            future.result = result
            return future

    monkeypatch.setattr(corpus, 'ThreadPoolExecutor', RecordingPool)
    _install(monkeypatch, rows, _read_result)

    entries = _read(root, cache)

    assert [entry['path'] for entry in entries] == names
    assert record['submitted'] == len(names)
    assert record['at_first_result'] == len(names)


def test_a_failing_document_does_not_stop_the_queue(monkeypatch, parallel_root):
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '2')
    rows = [_row(root, name) for name in names]
    calls = []

    def extract(path):
        name = Path(path).name
        calls.append(name)
        if name == names[0]:
            raise RuntimeError('lecteur en échec')
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    entries = _read(root, cache)

    assert [entry['path'] for entry in entries] == names
    assert [entry['status'] for entry in entries] == ['error', 'read', 'read', 'read']
    assert 'lecteur en échec' in entries[0]['reason']
    assert sorted(calls) == sorted(names)


def test_single_worker_keeps_the_reading_ordered(monkeypatch, parallel_root):
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '1')
    rows = [_row(root, name) for name in names]
    order = []

    def extract(path):
        order.append(Path(path).name)
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    entries = _read(root, cache)

    assert [entry['path'] for entry in entries] == names
    assert order == names
    assert {entry['status'] for entry in entries} == {'read'}


def test_non_document_rows_are_emitted_without_a_worker_slot(monkeypatch, parallel_root):
    root, cache, names = parallel_root
    monkeypatch.setenv('KIARA_PROJECT_FOLDER_WORKERS', '2')
    rows = [_row(root, names[0]), _row(root, names[1], kind='media'),
            _row(root, names[2]), _row(root, names[3], kind='cad')]
    calls = []

    def extract(path):
        calls.append(Path(path).name)
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    entries = _read(root, cache)

    assert [entry['path'] for entry in entries] == names
    assert [entry['status'] for entry in entries] == ['read', 'media', 'read', 'cad']
    assert sorted(calls) == [names[0], names[2]]


def test_document_cache_version_invalidates_the_previous_classifier(monkeypatch, parallel_root):
    """A cache written by the old PDF plan classifier must not be reused."""
    root, cache, names = parallel_root
    rows = [_row(root, names[1])]
    sha256 = rows[0]['sha256']
    legacy = cache / 'documents' / sha256[:2] / f'{sha256}.txt.v1.json'
    legacy.parent.mkdir(parents=True)
    legacy.write_text(json.dumps({
        'version': 1, 'sha256': sha256, 'suffix': '.txt', 'status': 'read',
        'text': 'classement de plans obsolète', 'reason': '', 'pages': 1,
        'stored_at': '2026-12-31T00:00:00+00:00'}, ensure_ascii=False), encoding='utf-8')
    calls = []

    def extract(path):
        calls.append(Path(path).name)
        return _read_result(path)

    _install(monkeypatch, rows, extract)

    entry = _read(root, cache)[0]

    assert corpus.CACHE_VERSION >= 2
    assert calls == [names[1]]
    assert entry['text'] == 'b'
    current = cache / 'documents' / sha256[:2] / f'{sha256}.txt.v{corpus.CACHE_VERSION}.json'
    payload = json.loads(current.read_text(encoding='utf-8'))
    assert payload['version'] == corpus.CACHE_VERSION
    assert payload['text'] == 'b'


def _fake_windows(monkeypatch):
    monkeypatch.setattr(corpus, '_windows', lambda: True)


def test_extended_form_handles_very_long_paths(monkeypatch):
    _fake_windows(monkeypatch)
    folder = 'C:\\' + '\\'.join('segment-' + 'x' * 40 for _ in range(6))
    target = folder + '\\plan.pdf'
    assert len(target) > 260

    extended = corpus._extended(target)

    assert str(extended) == '\\\\?\\' + target
    assert len(str(extended)) == len(target) + 4
    assert corpus._comparable(extended) == corpus._comparable(target)
    assert corpus._within(target, folder)
    assert not corpus._within(folder + 'X\\plan.pdf', folder)
    # A very long path already extended is left untouched, so the rewrite is
    # safe to apply twice.
    assert str(corpus._extended(extended)) == str(extended)


def test_extended_form_handles_a_very_long_unc_path(monkeypatch):
    _fake_windows(monkeypatch)
    share = '\\\\srv\\partage'
    folder = share + '\\' + '\\'.join('dossier-' + 'y' * 40 for _ in range(6))
    target = folder + '\\plan.pdf'
    assert len(target) > 260

    assert str(corpus._extended(target)) == '\\\\?\\UNC\\' + target[2:]
    assert corpus._comparable(corpus._extended(target)) == corpus._comparable(target)
    assert corpus._within(target, folder)
    assert str(corpus._extended(corpus._extended(target))) == str(corpus._extended(target))


@pytest.mark.skipif(os.name != 'nt', reason='chemins étendus Win32')
def test_very_long_folder_is_read_through_the_extended_form(monkeypatch, tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    deep = root
    for _ in range(6):
        deep = deep / ('segment-' + 'x' * 40)
    target_plain = deep / 'plan.txt'
    assert len(str(target_plain)) > 260
    try:
        corpus._extended(deep).mkdir(parents=True)
        corpus._extended(target_plain).write_text('long', encoding='utf-8')
        plain_reachable = target_plain.is_file()
    except OSError:
        pytest.skip('chemins très longs indisponibles dans cet environnement')
    if not plain_reachable:
        pytest.skip('accès direct aux chemins très longs indisponible')

    relative = target_plain.relative_to(root).as_posix()
    digest = hashlib.sha256(b'long').hexdigest()
    rows = [{'path': relative, 'size': 4, 'kind': 'document', 'sha256': digest,
             'duplicate_of': '', 'reason': '',
             'mtime_ns': target_plain.stat().st_mtime_ns}]
    base_seen = []

    def safe_file(base, relative_path):
        base_seen.append(str(base))
        return Path(base) / Path(*relative_path.split('/'))

    reader = types.SimpleNamespace(extract_file=lambda path: {
        'text': Path(path).read_text(encoding='utf-8'), 'status': 'read',
        'reason': '', 'pages': 1})
    inventory = types.SimpleNamespace(
        inventory=lambda base: [dict(row) for row in rows], safe_file=safe_file)
    monkeypatch.setattr(corpus, '_dependencies', lambda: (inventory, reader))
    monkeypatch.setattr(corpus, '_extract', lambda path: reader.extract_file(Path(path)))

    entries = _read(root, tmp_path / 'cache')

    assert [entry['path'] for entry in entries] == [relative]
    assert (entries[0]['status'], entries[0]['text']) == ('read', 'long')
    assert base_seen and base_seen[0].startswith('\\\\?\\')
