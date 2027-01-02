"""Synthetic tests for the durable project folder references (2 passes, no data)."""
import hashlib
import json
from pathlib import Path

import pytest

from backend.app.services import project_folder_references as references


def _entry(path, *, size=10, mtime_ns=100, sha256='', status='read', duplicate_of='',
           kind='document'):
    return {'path': path, 'size': size, 'mtime_ns': mtime_ns, 'sha256': sha256,
            'status': status, 'duplicate_of': duplicate_of, 'kind': kind,
            'reason': '', 'text': 'jamais conservé', 'pages': 1}


def _digest(seed):
    return hashlib.sha256(seed.encode()).hexdigest()


def _update(store, root, entries, version=3, **kwargs):
    return references.update_references(store, root, entries, version, **kwargs)


def _payload(store):
    return json.loads((store / 'references.json').read_text(encoding='utf-8'))


@pytest.fixture
def layout(tmp_path):
    root = tmp_path / 'affaire'
    root.mkdir()
    store = tmp_path / 'cache'
    store.mkdir()
    return store, root


def test_first_pass_records_stable_ids_and_no_text(layout):
    store, root = layout
    summary = _update(store, root, [_entry('a.pdf', sha256=_digest('a')),
                                    _entry('b/c.docx', sha256=_digest('b')),
                                    _entry('photo.png', status='media')])

    assert summary['written'] is True
    assert summary['needs_rescan'] is True
    assert summary['counts'] == {'new': 3, 'modified': 0, 'moved': 0, 'unchanged': 0,
                                 'retry': 0, 'removed': 0, 'total': 3}
    payload = _payload(store)
    assert payload['format'] == references.FORMAT
    assert payload['complete'] is True
    assert payload['root']['id'] == summary['root_id']
    assert payload['reader_version'] == 3
    assert payload['last_manifest'] is None
    paths = [row['path'] for row in payload['entries']]
    assert paths == sorted(paths) == ['a.pdf', 'b/c.docx', 'photo.png']
    assert len({row['id'] for row in payload['entries']}) == 3
    assert all('text' not in row and 'pages' not in row for row in payload['entries'])
    assert references.REFERENCES_NAME != references.MANIFEST_NAME


def test_second_identical_pass_is_unchanged_with_same_ids(layout):
    store, root = layout
    entries = [_entry('a.pdf', sha256=_digest('a')), _entry('b/c.docx', sha256=_digest('b'))]
    first = _update(store, root, entries)
    before = _payload(store)

    second = _update(store, root, entries)

    after = _payload(store)
    assert second['written'] is True
    assert second['needs_rescan'] is False
    assert second['counts']['unchanged'] == 2
    assert second['counts']['total'] == 2
    assert second['root_id'] == first['root_id']
    assert [row['id'] for row in after['entries']] == [row['id'] for row in before['entries']]
    assert {row['change'] for row in after['entries']} == {'unchanged'}


def test_hash_wins_over_identical_size_and_date(layout):
    store, root = layout
    _update(store, root, [_entry('plan.pdf', size=10, mtime_ns=5, sha256=_digest('a'))])

    summary = _update(store, root, [_entry('plan.pdf', size=10, mtime_ns=5, sha256=_digest('b'))])

    assert summary['counts']['modified'] == 1
    assert summary['counts']['unchanged'] == 0


def test_without_hash_size_and_date_decide(layout):
    store, root = layout
    _update(store, root, [_entry('notes.txt', size=10, mtime_ns=5)])

    same = _update(store, root, [_entry('notes.txt', size=10, mtime_ns=5)])
    changed = _update(store, root, [_entry('notes.txt', size=11, mtime_ns=5)])

    assert same['counts']['unchanged'] == 1
    assert changed['counts']['modified'] == 1


def test_unambiguous_move_keeps_the_file_identity(layout):
    store, root = layout
    _update(store, root, [_entry('ancien/rapport.pdf', sha256=_digest('r'))])
    origin = _payload(store)['entries'][0]['id']

    summary = _update(store, root, [_entry('nouveau/rapport.pdf', sha256=_digest('r'))])

    payload = _payload(store)
    assert summary['counts']['moved'] == 1
    assert summary['counts']['removed'] == 0
    assert summary['counts']['new'] == 0
    row = payload['entries'][0]
    assert (row['path'], row['previous_path'], row['change']) == \
        ('nouveau/rapport.pdf', 'ancien/rapport.pdf', 'moved')
    assert row['id'] == origin


def test_copies_are_never_merged_into_a_move(layout):
    store, root = layout
    _update(store, root, [_entry('source.pdf', sha256=_digest('c'))])
    origin = _payload(store)['entries'][0]['id']

    summary = _update(store, root, [_entry('copie-1.pdf', sha256=_digest('c')),
                                    _entry('copie-2.pdf', sha256=_digest('c'))])

    payload = _payload(store)
    assert summary['counts'] == {'new': 2, 'modified': 0, 'moved': 0, 'unchanged': 0,
                                 'retry': 0, 'removed': 1, 'total': 3}
    assert all(row['previous_path'] == '' for row in payload['entries'])
    assert all(row['id'] != origin for row in payload['entries'] if row['change'] == 'new')


def test_move_requires_the_same_hash_and_extension(layout):
    store, root = layout
    _update(store, root, [_entry('plan.pdf', sha256=_digest('x'))])

    summary = _update(store, root, [_entry('plan.dwg', sha256=_digest('x'))])

    assert summary['counts']['moved'] == 0
    assert summary['counts']['new'] == 1 and summary['counts']['removed'] == 1


def test_a_failed_reading_is_retried(layout):
    store, root = layout
    _update(store, root, [_entry('casse.pdf', status='error', sha256=_digest('e'))])

    summary = _update(store, root, [_entry('casse.pdf', status='read', sha256=_digest('e'))])

    assert summary['counts']['retry'] == 1
    assert summary['needs_rescan'] is True
    assert _payload(store)['entries'][0]['change'] == 'retry'


def test_reader_version_change_marks_the_rows_and_asks_a_rescan(layout):
    store, root = layout
    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))], version=3)

    summary = _update(store, root, [_entry('a.pdf', sha256=_digest('a'))], version=4)

    assert summary['counts']['modified'] == 1
    assert summary['needs_rescan'] is True
    assert _payload(store)['reader_version'] == 4


def test_a_removed_file_is_reported(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('parti.pdf', sha256=_digest('p'))])
    gone = {row['path']: row['id'] for row in _payload(store)['entries']}['parti.pdf']

    summary = _update(store, root, [_entry('garde.pdf', sha256=_digest('g'))])

    payload = _payload(store)
    assert summary['counts']['removed'] == 1
    removed = [row for row in payload['entries'] if row['change'] == 'removed']
    assert [row['path'] for row in removed] == ['parti.pdf']
    assert removed[0]['id'] == gone


def test_a_removal_alone_does_not_ask_a_rescan(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('parti.pdf', sha256=_digest('p'))])

    summary = _update(store, root, [_entry('garde.pdf', sha256=_digest('g'))])

    rows = {row['path']: row for row in _payload(store)['entries']}
    assert (rows['parti.pdf']['change'], rows['parti.pdf']['needs_rescan']) == ('removed', False)
    assert summary['needs_rescan'] is False


def test_each_row_says_whether_it_must_be_read_again(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('plan.pdf', sha256=_digest('p'))])

    summary = _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                                   _entry('plan.pdf', sha256=_digest('q'))])

    rows = {row['path']: row for row in _payload(store)['entries']}
    assert (rows['garde.pdf']['change'], rows['garde.pdf']['needs_rescan']) == \
        ('unchanged', False)
    assert (rows['plan.pdf']['change'], rows['plan.pdf']['needs_rescan']) == ('modified', True)
    assert summary['needs_rescan'] is True


def test_a_move_alone_does_not_ask_a_rescan(layout):
    store, root = layout
    _update(store, root, [_entry('ancien.pdf', sha256=_digest('m'))])

    summary = _update(store, root, [_entry('nouveau.pdf', sha256=_digest('m'))])

    row = _payload(store)['entries'][0]
    assert (row['change'], row['needs_rescan']) == ('moved', False)
    assert summary['needs_rescan'] is False


def test_a_new_file_in_the_second_pass_asks_a_rescan(layout):
    store, root = layout
    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))])

    summary = _update(store, root, [_entry('a.pdf', sha256=_digest('a')),
                                   _entry('arrive.pdf', sha256=_digest('z'))])

    rows = {row['path']: row for row in _payload(store)['entries']}
    assert rows['a.pdf']['needs_rescan'] is False
    assert (rows['arrive.pdf']['change'], rows['arrive.pdf']['needs_rescan']) == ('new', True)
    assert summary['needs_rescan'] is True


def test_a_current_error_row_asks_a_rescan(layout):
    store, root = layout
    _update(store, root, [_entry('casse.pdf', sha256=_digest('e'))])

    summary = _update(store, root, [_entry('casse.pdf', status='error', sha256=_digest('e'))])

    row = _payload(store)['entries'][0]
    assert (row['change'], row['needs_rescan']) == ('unchanged', True)
    assert summary['needs_rescan'] is True


def test_a_removed_row_is_reported_once(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('parti.pdf', sha256=_digest('p'))])
    second = _update(store, root, [_entry('garde.pdf', sha256=_digest('g'))])

    third = _update(store, root, [_entry('garde.pdf', sha256=_digest('g'))])

    payload = _payload(store)
    assert second['counts']['removed'] == 1
    assert third['counts']['removed'] == 0
    assert third['counts']['total'] == 1
    assert [row['path'] for row in payload['entries']] == ['garde.pdf']
    assert third['needs_rescan'] is False


def test_the_kind_of_each_row_is_kept(layout):
    store, root = layout
    entries = [_entry('plan.dwg', kind='cad', sha256=_digest('c')),
               _entry('photo.png', status='media', kind='media')]
    _update(store, root, entries)
    first = {row['path']: row['kind'] for row in _payload(store)['entries']}

    _update(store, root, entries)

    second = {row['path']: row['kind'] for row in _payload(store)['entries']}
    assert first == second == {'plan.dwg': 'cad', 'photo.png': 'media'}


def test_the_outside_folder_marker_stays_out_of_the_registry(layout):
    store, root = layout
    entries = [_entry('a.pdf', sha256=_digest('a')),
               _entry('analyses', size=0, mtime_ns=7, status='outside', kind='outside'),
               _entry('hors.txt', size=0, mtime_ns=7, status='outside', kind='outside')]

    first = _update(store, root, entries)

    assert [row['path'] for row in _payload(store)['entries']] == ['a.pdf', 'hors.txt']
    assert first['counts']['total'] == 2

    again = _update(store, root, entries)

    assert again['counts'] == {'new': 0, 'modified': 0, 'moved': 0, 'unchanged': 2,
                               'retry': 0, 'removed': 0, 'total': 2}
    assert again['needs_rescan'] is False


def test_an_enumeration_error_blocks_the_removals(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('dossier/plan.pdf', sha256=_digest('d'))])
    before = {row['path']: row for row in _payload(store)['entries']}

    summary = _update(store, root, [
        _entry('garde.pdf', sha256=_digest('g')),
        _entry('dossier', size=0, mtime_ns=0, status='error', kind='error')])

    payload = _payload(store)
    rows = {row['path']: row for row in payload['entries']}
    assert summary['removals_blocked'] is True
    assert payload['removals_blocked'] is True
    assert summary['counts']['removed'] == 0
    assert set(rows) == {'garde.pdf', 'dossier', 'dossier/plan.pdf'}
    kept = rows['dossier/plan.pdf']
    assert (kept['id'], kept['change'], kept['sha256']) == \
        (before['dossier/plan.pdf']['id'], 'new', _digest('d'))
    assert summary['needs_rescan'] is True

    resolved = _update(store, root, [_entry('garde.pdf', sha256=_digest('g'))])

    assert resolved['removals_blocked'] is False
    assert resolved['counts']['removed'] == 2


def test_a_document_error_does_not_block_a_real_removal(layout):
    store, root = layout
    _update(store, root, [_entry('casse.pdf', status='error', sha256=_digest('e')),
                          _entry('parti.pdf', sha256=_digest('p'))])

    summary = _update(store, root, [_entry('casse.pdf', status='error', sha256=_digest('e'))])

    assert summary['removals_blocked'] is False
    assert summary['counts']['removed'] == 1
    assert summary['counts']['retry'] == 1


def test_an_empty_inventory_never_erases_the_last_state(layout):
    store, root = layout
    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))])
    before = (store / references.REFERENCES_NAME).read_bytes()

    summary = _update(store, root, [])

    assert summary['written'] is False
    assert summary['needs_rescan'] is True
    assert (store / references.REFERENCES_NAME).read_bytes() == before


def test_a_partial_pass_writes_nothing(layout):
    store, root = layout

    summary = _update(store, root, [_entry('a.pdf', sha256=_digest('a'))], complete=False)

    assert summary['written'] is False
    assert not (store / references.REFERENCES_NAME).exists()


def test_the_last_manifest_is_summarized_not_copied(layout):
    store, root = layout
    (store / 'manifest.json').write_text(json.dumps({
        'version': 3, 'root': str(root), 'phase': 'complete', 'generated_at': '2027-01-01T10:00:00+00:00',
        'total': 1, 'counts': {'read': 1},
        'entries': [{'path': 'a.pdf', 'status': 'read', 'text': 'secret'}]}), encoding='utf-8')

    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))])

    summary = _payload(store)['last_manifest']
    assert summary == {'phase': 'complete', 'generated_at': '2027-01-01T10:00:00+00:00',
                       'total': 1, 'entries': 1, 'counts': {'read': 1}}
    assert 'secret' not in json.dumps(_payload(store))


def test_an_interrupted_write_keeps_the_previous_state(layout, monkeypatch):
    store, root = layout
    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))])
    before = (store / references.REFERENCES_NAME).read_bytes()

    def broken(path, payload):
        raise OSError(28, 'Espace insuffisant')

    monkeypatch.setattr(references, '_write_json', broken)
    with pytest.raises(OSError, match='Espace insuffisant'):
        _update(store, root, [_entry('a.pdf', sha256=_digest('b'))])

    assert (store / references.REFERENCES_NAME).read_bytes() == before


def test_another_root_is_not_compared_with_the_previous_one(layout, tmp_path):
    store, root = layout
    first = _update(store, root, [_entry('a.pdf', sha256=_digest('a'))])

    other = tmp_path / 'autre-affaire'
    other.mkdir()
    summary = _update(store, other, [_entry('b.pdf', sha256=_digest('b'))])

    payload = _payload(store)
    assert summary['root_id'] != first['root_id']
    assert summary['counts']['new'] == 1 and summary['counts']['removed'] == 0
    assert payload['root']['path'] == str(other)
    assert payload['needs_rescan'] is True


def test_duplicate_paths_are_refused(layout):
    store, root = layout
    with pytest.raises(ValueError, match='dupliqué'):
        _update(store, root, [_entry('a.pdf'), _entry('a.pdf')])
    assert not (store / references.REFERENCES_NAME).exists()


def test_the_public_signature_stays_as_agreed(layout):
    store, root = layout
    _update(store, root, [_entry('a.pdf', sha256=_digest('a'))], version=3)
    assert Path(store, 'references.json').is_file()


def test_load_restores_the_removals_blocked_flag(layout):
    store, root = layout
    _update(store, root, [_entry('garde.pdf', sha256=_digest('g')),
                          _entry('dossier/plan.pdf', sha256=_digest('d'))])
    loaded = references._load(store)
    assert loaded is not None and loaded['removals_blocked'] is False

    blocked = _update(store, root, [
        _entry('garde.pdf', sha256=_digest('g')),
        _entry('dossier', size=0, mtime_ns=0, status='error', kind='error')])

    assert blocked['removals_blocked'] is True
    loaded = references._load(store)
    assert loaded is not None
    assert loaded['removals_blocked'] is True
    assert loaded['complete'] is True
    assert 'dossier/plan.pdf' in {row['path'] for row in loaded['entries']}
    assert references._load(store / 'absent') is None
