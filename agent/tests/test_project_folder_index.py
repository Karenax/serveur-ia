"""Synthetic tests for the project folder indexer (no real data, no drive)."""
import asyncio
import contextlib
import hashlib
import json
import logging
import types
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db import Base
from app.models import (AppSetting, MemoryDatasetMapping, MemoryProjection, Project,
                        Source, SourceArtifact)
from backend.app.services import project_folder_corpus as corpus
from backend.app.services import project_folder_index as index
from backend.app.services import project_folder_schedule as schedule

ERP = 'erp-test'
BRAIN = 'brain-test'
OWNER = 'owner-test'


@pytest.fixture(autouse=True)
def _isolated_synthesis_lock(monkeypatch):
    """Keep every test off the real service state: the lock is stubbed by default."""
    @contextlib.contextmanager
    def lock(name):
        yield
    monkeypatch.setattr(schedule, '_named_lock', lock)


class Memory:
    """Minimal EG2 port: records evidence and refs, never contacts an engine."""

    def __init__(self, state=None):
        self.state = state if state is not None else {}
        self.evidence = []
        self.forgotten = []
        self.index = {}
        self.profile = 'eg2-test'
        self.fail_forget = False
        self.health_calls = 0
        self.state.setdefault('validate_calls_at_health', None)

    async def health(self):
        self.health_calls += 1
        self.state['validate_calls_at_health'] = self.state.get('calls')
        # The projection queue compares the active engine with the one recorded on
        # the dataset mapping, which comes from the same memory configuration.
        return {'engine': settings.memory_engine}

    async def remember_evidence(self, project_id, content, metadata):
        self.evidence.append((project_id, content, metadata))
        ref = f'ref-{len(self.evidence)}'
        self.index[ref] = {'project': project_id, 'source': metadata.get('source_id'),
                           'content': content, 'profile': self.profile}
        return ref

    async def forget_projection(self, project_id, ref):
        if self.fail_forget:
            return False
        self.forgotten.append(ref)
        self.index.pop(ref, None)
        return True

    def projection_present(self, project_id, ref, source_id, content):
        entry = self.index.get(ref)
        return bool(entry and entry['project'] == project_id and entry['source'] == source_id
                    and entry['profile'] == self.profile and entry['content'] == content)


class SearchMemory(Memory):
    """EG2 port that also records the packed search migration of one project."""

    def __init__(self, state=None):
        super().__init__(state)
        self.prepared = []
        self.prepare_error = None
        self.fail_remember = False

    def prepare_search(self, project_id, *, batch_size=500):
        self.prepared.append(project_id)
        self.state['calls_at_prepare'] = self.state.get('calls')
        if self.prepare_error is not None:
            raise self.prepare_error
        return {'project': project_id, 'synced': 0, 'invalid': 0}

    async def remember_evidence(self, project_id, content, metadata):
        if self.fail_remember:
            raise RuntimeError('EG2 indisponible')
        return await super().remember_evidence(project_id, content, metadata)


@pytest.fixture
def brain(tmp_path):
    engine = create_engine('sqlite:///' + (tmp_path / 'brain.db').as_posix())
    Base.metadata.create_all(engine, tables=[
        Project.__table__, AppSetting.__table__, MemoryDatasetMapping.__table__,
        MemoryProjection.__table__, Source.__table__, SourceArtifact.__table__])
    yield sessionmaker(bind=engine, autoflush=False)
    engine.dispose()


class Harness:
    """Fake inventory and reader over real temporary files, driven by specs."""

    def __init__(self, monkeypatch, root):
        self.root = root
        self.specs = []
        self.calls = 0
        monkeypatch.setattr(corpus, '_dependencies', lambda: (
            types.SimpleNamespace(inventory=self.inventory,
                                  safe_file=lambda scan, rel: Path(scan) / rel),
            types.SimpleNamespace(extract_file=self.extract)))
        monkeypatch.setattr(corpus, '_extract', lambda path: self.extract(path))
        monkeypatch.setattr(corpus, '_ocr_module',
                            lambda: types.SimpleNamespace(complete=self.ocr))

    def rows(self):
        rows = []
        for spec in self.specs:
            data = b''
            path = self.root / spec['relative']
            if path.is_file():
                data = path.read_bytes()
            rows.append({
                'path': spec['relative'],
                'size': len(data),
                'kind': spec.get('kind', 'document'),
                'sha256': spec.get('sha256', hashlib.sha256(data).hexdigest()),
                'duplicate_of': spec.get('duplicate_of', ''),
                'reason': '',
                'mtime_ns': path.stat().st_mtime_ns if path.is_file() else 0,
            })
        return rows

    def inventory(self, scan):
        return [dict(row) for row in self.rows()]

    def _relative(self, path):
        """Name the read file, tolerating a plain root and an extended-length path."""
        resolved = Path(path).resolve()
        base = self.root.resolve()
        bases = []
        for item in (base, corpus._extended(base)):
            for spelling in (item, corpus._extended(item)):
                if spelling not in bases:
                    bases.append(spelling)
        for item in bases:
            for candidate in (resolved, corpus._extended(resolved)):
                try:
                    return candidate.relative_to(item).as_posix()
                except ValueError:
                    continue
        raise AssertionError(f'Chemin hors du dossier temporaire : {resolved}')

    def extract(self, path):
        self.calls += 1
        resolved = Path(path).resolve()
        relative = self._relative(resolved)
        spec = next(item for item in self.specs if item['relative'] == relative)
        text = spec.get('text')
        if text is None:
            text = resolved.read_text(encoding='utf-8')
        return {'status': spec.get('status', 'read'), 'text': text, 'pages': 1, 'reason': ''}

    def ocr(self, path, result, sha256, *, root=None):
        return {**result, 'ocr_unavailable': False}


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    cache = tmp_path / 'cache'
    (root / 'notes.txt').write_text('Alpha memo\nligne 2', encoding='utf-8')
    (root / 'plan.dwg').write_bytes(b'CAD-BYTES')
    (root / 'empty.txt').write_bytes(b'')
    (root / 'copy.txt').write_text('Alpha memo\nligne 2', encoding='utf-8')
    return root, cache


def _base_specs():
    return [
        {'relative': 'notes.txt', 'kind': 'document'},
        {'relative': 'plan.dwg', 'kind': 'cad'},
        {'relative': 'empty.txt', 'kind': 'document', 'status': 'empty', 'text': ''},
        {'relative': 'copy.txt', 'kind': 'document', 'duplicate_of': 'notes.txt'},
    ]


def _sync(root, cache, brain, memory, validate=None):
    return index.sync_folder(erp_id=ERP, brain_id=BRAIN, owner_id=OWNER, root=root, cache=cache,
                             brain_factory=brain, memory=memory,
                             validate=validate or (lambda: None))


def _sources(brain, **filters):
    with brain() as db:
        return db.query(Source).filter_by(**filters).order_by(Source.id).all()


def _snapshot(source):
    return (source.id, source.status, dict(source.source_metadata or {}), source.sha256)


def test_first_sync_indexes_only_indexable_text(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()

    summary = _sync(root, cache, brain, memory)

    assert summary['files'] == 4
    assert summary['indexed_created'] == 1
    assert summary['skipped_cad'] == 1
    assert summary['skipped_empty'] == 1
    assert summary['skipped_duplicate'] == 1
    assert summary['projections'] == {'indexed': 1, 'failed': 0, 'forgotten': 0}
    real = hashlib.sha256((root / 'notes.txt').read_bytes()).hexdigest()
    with brain() as db:
        sources = db.query(Source).all()
        assert len(sources) == 1
        source = sources[0]
        metadata = dict(source.source_metadata)
        assert source.project_id == BRAIN
        assert source.status == 'resolved'
        assert source.source_type == 'document'
        assert source.sha256 != real
        assert metadata['origin_kind'] == 'project_folder'
        assert metadata['erp_project_id'] == ERP
        assert metadata['owner_id'] == OWNER
        assert metadata['relative_path'] == 'notes.txt'
        assert metadata['sha256'] == real
        assert metadata['status'] == 'read'
        assert metadata['file_id']
        assert isinstance(metadata['mtime_ns'], int)
        assert source.original_uri.startswith('project-folder://')
        assert str(root) not in source.original_uri
        assert '\\' not in source.original_uri
        artifact = db.query(SourceArtifact).one()
        assert artifact.kind == 'body_text'
        assert 'notes.txt' in artifact.content_text
        assert 'Alpha memo' in artifact.content_text
        projection = db.query(MemoryProjection).one()
        assert projection.status == 'indexed' and projection.purpose == 'evidence'
        assert projection.external_ref
    assert len(memory.evidence) == 1
    assert 'notes.txt' in memory.evidence[0][1] and 'Alpha memo' in memory.evidence[0][1]
    assert 'Alpha memo' not in json.dumps(summary)


def test_second_identical_sync_does_no_work(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    calls = harness.calls

    summary = _sync(root, cache, brain, memory)

    assert summary['indexed_created'] == 0
    assert summary['indexed_unchanged'] == 1
    assert summary['indexed_retried'] == 0
    assert summary['projections'] == {'indexed': 0, 'failed': 0, 'forgotten': 0}
    assert harness.calls == calls
    assert len(_sources(brain)) == 1
    assert len(memory.evidence) == 1


def test_modified_file_creates_new_version_and_retires_previous(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    old = _sources(brain)[0]
    old_ref = old.sha256

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    summary = _sync(root, cache, brain, memory)

    assert summary['indexed_replaced'] == 1
    assert summary['superseded'] == 1
    current = _sources(brain, status='resolved')
    assert len(current) == 1
    assert current[0].sha256 != old_ref
    superseded = [source for source in _sources(brain) if source.status != 'resolved']
    assert len(superseded) == 1
    assert superseded[0].source_metadata['superseded'] is True
    with brain() as db:
        old_artifact = db.query(SourceArtifact).filter_by(source_id=superseded[0].id).one()
        assert old_artifact.content_json['superseded'] is True
    assert 'ref-1' in memory.forgotten
    contents = [entry[1] for entry in memory.evidence]
    assert any('Alpha memo v2' in text for text in contents)


def test_cad_empty_duplicate_creation_is_skipped_by_construction(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    assert [source.source_metadata['relative_path'] for source in _sources(brain)] == ['notes.txt']


def test_incomplete_enumeration_never_removes_a_source(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)

    (root / 'notes.txt').unlink()
    harness.specs = [{'relative': 'unreadable', 'kind': 'error', 'sha256': ''}]
    summary = _sync(root, cache, brain, memory)

    assert summary['removals_blocked'] is True
    assert summary['complete'] is False
    assert summary['superseded'] == 0
    assert _sources(brain, status='resolved')


def test_removal_retires_source_and_purges_eg2(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)

    for name in ('notes.txt', 'plan.dwg', 'empty.txt', 'copy.txt'):
        (root / name).unlink()
    harness.specs = []
    summary = _sync(root, cache, brain, memory)

    assert summary['superseded'] == 1
    source = _sources(brain)[0]
    assert source.status != 'resolved'
    assert source.source_metadata['superseded'] is True
    with brain() as db:
        assert db.query(MemoryProjection).one().status == 'forgotten'
    assert 'ref-1' in memory.forgotten


def test_failed_eg2_purge_is_retried_on_the_next_pass(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    for name in ('notes.txt', 'plan.dwg', 'empty.txt', 'copy.txt'):
        (root / name).unlink()
    harness.specs = []

    memory.fail_forget = True
    first = _sync(root, cache, brain, memory)
    assert first['superseded'] == 1
    with brain() as db:
        projection = db.query(MemoryProjection).one()
        assert projection.status == 'obsolete' and projection.external_ref == 'ref-1'

    memory.fail_forget = False
    second = _sync(root, cache, brain, memory)
    assert second['purge_retried'] == 1
    with brain() as db:
        assert db.query(MemoryProjection).one().status == 'forgotten'
    assert 'ref-1' in memory.forgotten


def test_failed_projection_is_retried_without_rescanning_text(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    with brain() as db:
        projection = db.query(MemoryProjection).one()
        projection.status = 'failed'
        projection.external_ref = None
        db.commit()
    calls = harness.calls

    summary = _sync(root, cache, brain, memory)

    assert summary['indexed_retried'] == 1
    assert summary['indexed_created'] == 0
    assert harness.calls == calls
    with brain() as db:
        assert db.query(MemoryProjection).one().status == 'indexed'
    assert len(memory.evidence) == 2


def test_validate_runs_before_reading_mutation_and_eg2(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    state = {'calls': 0}

    def validate():
        state['calls'] += 1

    memory = Memory(state)
    _sync(root, cache, brain, memory, validate)
    assert state['calls'] == 3
    assert state['validate_calls_at_health'] == 3

    (root / 'notes.txt').write_text('new text', encoding='utf-8')

    def denied():
        state['calls'] += 1
        raise PermissionError('accès perdu')

    with pytest.raises(PermissionError):
        _sync(root, cache, brain, memory, denied)


def test_lost_access_before_mutation_writes_nothing(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    calls = {'count': 0}

    def validate():
        calls['count'] += 1
        if calls['count'] == 2:
            raise PermissionError('accès perdu')

    with pytest.raises(PermissionError):
        _sync(root, cache, brain, memory, validate)
    assert _sources(brain) == []
    assert memory.health_calls == 0


def test_other_sources_accounts_and_projects_are_untouched(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    foreign = [
        Source(project_id=BRAIN, source_type='document', status='resolved', original_uri='kiara://x',
               sha256='1' * 64,
               source_metadata={'origin_kind': 'erp_note', 'erp_project_id': ERP, 'owner_id': OWNER}),
        Source(project_id=BRAIN, source_type='document', status='resolved', original_uri='kiara://y',
               sha256='2' * 64,
               source_metadata={'origin_kind': 'project_folder', 'erp_project_id': ERP,
                                'owner_id': 'another', 'file_id': 'zzz'}),
        Source(project_id='brain-other', source_type='document', status='resolved', original_uri='kiara://z',
               sha256='3' * 64,
               source_metadata={'origin_kind': 'project_folder', 'erp_project_id': ERP,
                                'owner_id': OWNER, 'file_id': 'zzz'}),
    ]
    with brain() as db:
        db.add_all(foreign)
        db.commit()
        before = {source.id: _snapshot(source) for source in db.query(Source).all()}

    _sync(root, cache, brain, Memory())

    with brain() as db:
        after = {source.id: _snapshot(source) for source in db.query(Source).all()}
    for identifier, snapshot in before.items():
        assert after[identifier] == snapshot


def test_failed_purge_of_a_replaced_version_is_retried_while_current_exists(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    memory.fail_forget = True
    _sync(root, cache, brain, memory)
    with brain() as db:
        statuses = {row.status for row in db.query(MemoryProjection).all()}
    assert statuses == {'indexed', 'obsolete'}

    memory.fail_forget = False
    summary = _sync(root, cache, brain, memory)
    assert summary['superseded'] == 0
    assert summary['purge_retried'] == 1
    with brain() as db:
        assert {row.status for row in db.query(MemoryProjection).all()} == {'indexed', 'forgotten'}


def test_moved_file_gets_a_new_version_and_retires_the_old_path(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)

    (root / 'notes.txt').rename(root / 'renamed.txt')
    harness.specs = [{'relative': 'renamed.txt', 'kind': 'document'}]
    summary = _sync(root, cache, brain, memory)

    assert summary['moved'] == 1
    assert summary['indexed_replaced'] == 1
    assert summary['superseded'] == 1
    current = _sources(brain, status='resolved')
    assert [source.source_metadata['relative_path'] for source in current] == ['renamed.txt']


def test_returning_version_revives_the_superseded_source(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)
    original = _sources(brain)[0]
    identifier = original.id

    harness.specs = [{'relative': 'notes.txt', 'kind': 'document',
                      'duplicate_of': 'copy.txt'}]
    first = _sync(root, cache, brain, memory)
    assert first['superseded'] == 1
    assert _sources(brain)[0].status != 'resolved'

    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    second = _sync(root, cache, brain, memory)

    assert second['indexed_revived'] == 1
    assert second['indexed_created'] == 0
    sources = _sources(brain)
    assert len(sources) == 1 and sources[0].id == identifier
    assert sources[0].status == 'resolved'
    assert sources[0].source_metadata.get('superseded') is None
    with brain() as db:
        assert db.query(MemoryProjection).one().status == 'indexed'
        assert db.query(SourceArtifact).one().content_json.get('superseded') is None


def test_identical_content_gets_a_distinct_source_digest(folder, monkeypatch, brain):
    root, cache = folder
    (root / 'a.txt').write_text('contenu identique', encoding='utf-8')
    (root / 'b.txt').write_text('contenu identique', encoding='utf-8')
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'a.txt', 'kind': 'document'},
                     {'relative': 'b.txt', 'kind': 'document'}]
    summary = _sync(root, cache, brain, Memory())

    assert summary['indexed_created'] == 2
    sources = _sources(brain)
    assert len({source.sha256 for source in sources}) == 2
    assert len({source.source_metadata['sha256'] for source in sources}) == 1
    assert len({source.source_metadata['file_id'] for source in sources}) == 2


def test_rename_with_the_same_digest_creates_the_version_at_the_new_path(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)
    old = _sources(brain)[0]
    old_digest = old.sha256
    file_id = old.source_metadata['file_id']

    (root / 'notes.txt').rename(root / 'renamed.txt')
    harness.specs = [{'relative': 'renamed.txt', 'kind': 'document'}]
    summary = _sync(root, cache, brain, memory)

    assert summary['moved'] == 1
    assert summary['indexed_replaced'] == 1
    assert summary['superseded'] == 1
    sources = _sources(brain)
    assert len(sources) == 2
    assert len({source.sha256 for source in sources}) == 2
    current = _sources(brain, status='resolved')
    assert len(current) == 1
    renamed = current[0]
    assert renamed.sha256 != old_digest
    assert renamed.source_metadata['relative_path'] == 'renamed.txt'
    assert renamed.source_metadata['file_id'] == file_id
    assert renamed.original_uri.endswith('/renamed.txt')
    with brain() as db:
        artifact = db.query(SourceArtifact).filter_by(source_id=renamed.id).one()
        assert artifact.content_text.startswith('renamed.txt\n\n')
        assert artifact.content_json['relative_path'] == 'renamed.txt'
        projection = db.query(MemoryProjection).filter_by(source_id=renamed.id).one()
        assert projection.status == 'indexed' and projection.external_ref
    assert 'renamed.txt' in memory.evidence[-1][1]
    assert 'notes.txt' not in memory.evidence[-1][1]
    assert old_digest in [source.sha256 for source in _sources(brain)
                          if source.status != 'resolved']


def test_returning_to_the_previous_path_revives_the_original_version(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)
    original_id = _sources(brain)[0].id

    (root / 'notes.txt').rename(root / 'renamed.txt')
    harness.specs = [{'relative': 'renamed.txt', 'kind': 'document'}]
    _sync(root, cache, brain, memory)

    (root / 'renamed.txt').rename(root / 'notes.txt')
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    summary = _sync(root, cache, brain, memory)

    assert summary['indexed_revived'] == 1
    assert summary['indexed_created'] == 0
    assert summary['superseded'] == 1
    sources = _sources(brain)
    assert len(sources) == 2
    current = _sources(brain, status='resolved')
    assert len(current) == 1 and current[0].id == original_id
    assert current[0].source_metadata['relative_path'] == 'notes.txt'
    superseded = [source for source in sources if source.status != 'resolved']
    assert [source.source_metadata['relative_path'] for source in superseded] == ['renamed.txt']
    with brain() as db:
        artifact = db.query(SourceArtifact).filter_by(source_id=original_id).one()
        assert artifact.content_json.get('superseded') is None
        assert artifact.content_json['relative_path'] == 'notes.txt'
        assert artifact.content_text.startswith('notes.txt\n\n')
        projection = db.query(MemoryProjection).filter_by(source_id=original_id).one()
        assert projection.status == 'indexed' and projection.external_ref


def test_a_failed_purge_of_the_renamed_version_is_retried_on_the_same_file_id(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)

    (root / 'notes.txt').rename(root / 'renamed.txt')
    harness.specs = [{'relative': 'renamed.txt', 'kind': 'document'}]
    memory.fail_forget = True
    first = _sync(root, cache, brain, memory)
    assert first['superseded'] == 1
    with brain() as db:
        statuses = {row.status for row in db.query(MemoryProjection).all()}
    assert statuses == {'indexed', 'obsolete'}

    memory.fail_forget = False
    second = _sync(root, cache, brain, memory)
    assert second['purge_retried'] == 1
    assert second['superseded'] == 0
    with brain() as db:
        statuses = {row.status for row in db.query(MemoryProjection).all()}
    assert statuses == {'indexed', 'forgotten'}
    file_ids = {source.source_metadata['file_id'] for source in _sources(brain)}
    assert len(file_ids) == 1


def test_files_exclude_outside_and_count_a_pdf_cad_status(folder, monkeypatch, brain):
    root, cache = folder
    (root / 'drawing.pdf').write_bytes(b'%PDF-1.7 CAD')
    harness = Harness(monkeypatch, root)
    harness.specs = [
        {'relative': 'notes.txt', 'kind': 'document'},
        {'relative': 'drawing.pdf', 'kind': 'document', 'status': 'cad'},
        {'relative': 'ailleurs', 'kind': 'outside', 'status': 'outside'},
    ]
    summary = _sync(root, cache, brain, Memory())

    assert summary['files'] == 2
    assert summary['skipped_cad'] == 1
    assert summary['skipped_other'] == 1
    assert summary['indexed_created'] == 1


def test_an_unreadable_new_version_never_revives_the_previous_one(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)
    original_id = _sources(brain)[0].id

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    _sync(root, cache, brain, memory)
    current = _sources(brain, status='resolved')
    assert len(current) == 1 and current[0].id != original_id
    current_source = current[0]
    current_digest = current_source.source_metadata['sha256']

    (root / 'notes.txt').write_text('Alpha memo v3 illisible', encoding='utf-8')
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document', 'status': 'error',
                      'text': ''}]
    summary = _sync(root, cache, brain, memory)

    # The confirmed new digest makes the last readable version stale: it is
    # retired and purged, never revived from the earlier one.
    assert summary['indexed_revived'] == 0
    assert summary['superseded'] == 1
    sources = _sources(brain)
    assert len(sources) == 2
    assert _sources(brain, status='resolved') == []
    stale = [source for source in sources if source.id == current_source.id][0]
    assert stale.source_metadata['superseded'] is True
    assert stale.source_metadata['sha256'] == current_digest
    superseded = [source for source in sources if source.status != 'resolved']
    superseded_ids = {source.id for source in superseded}
    assert len(superseded_ids) == len(superseded) == 2
    assert superseded_ids == {original_id, current_source.id}
    with brain() as db:
        stale_projection = db.query(MemoryProjection).filter_by(source_id=stale.id).one()
        assert stale_projection.status == 'forgotten'
        assert stale_projection.external_ref in memory.forgotten
    assert _sources(brain, status='resolved') == []


def test_an_error_without_a_hash_keeps_the_previous_version_as_the_trace(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)
    before = _sources(brain)[0]
    digest = before.source_metadata['sha256']

    harness.specs = [{'relative': 'notes.txt', 'kind': 'document', 'status': 'error',
                      'sha256': '', 'text': ''}]
    summary = _sync(root, cache, brain, memory)

    assert summary['skipped_error'] == 1
    assert summary['superseded'] == 0
    current = _sources(brain, status='resolved')
    assert len(current) == 1 and current[0].id == before.id
    assert current[0].source_metadata['sha256'] == digest


def test_a_readable_return_resumes_after_an_unreadable_new_version(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    memory = Memory()
    _sync(root, cache, brain, memory)

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    _sync(root, cache, brain, memory)
    v2 = _sources(brain, status='resolved')[0]
    v2_id = v2.id

    (root / 'notes.txt').write_text('Alpha memo v3 illisible', encoding='utf-8')
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document', 'status': 'error',
                      'text': ''}]
    _sync(root, cache, brain, memory)
    assert _sources(brain, status='resolved') == []

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    harness.specs = [{'relative': 'notes.txt', 'kind': 'document'}]
    summary = _sync(root, cache, brain, memory)

    assert summary['indexed_revived'] == 1
    assert summary['indexed_created'] == 0
    assert summary['superseded'] == 0
    current = _sources(brain, status='resolved')
    assert len(current) == 1 and current[0].id == v2_id
    assert current[0].source_metadata['sha256'] == v2.source_metadata['sha256']
    assert 'Alpha memo v2' in memory.evidence[-1][1]
    with brain() as db:
        projection = db.query(MemoryProjection).filter_by(source_id=v2_id).one()
        assert projection.status == 'indexed' and projection.external_ref


def test_a_lost_or_reprofiled_eg2_index_is_reprojected_without_rescan(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    calls = harness.calls

    memory.index.clear()  # EG2 database lost: the row still says indexed.
    first = _sync(root, cache, brain, memory)

    assert first['indexed_retried'] == 1
    assert first['indexed_created'] == 0
    assert first['indexed_unchanged'] == 1
    assert harness.calls == calls
    assert len(memory.evidence) == 2
    with brain() as db:
        projection = db.query(MemoryProjection).one()
        assert projection.status == 'indexed'
        assert projection.external_ref == f'ref-{len(memory.evidence)}'
        assert projection.external_ref in memory.index

    memory.profile = 'eg2-other'  # Embedding profile changed: old vectors unusable.
    second = _sync(root, cache, brain, memory)

    assert second['indexed_retried'] == 1
    assert harness.calls == calls
    with brain() as db:
        projection = db.query(MemoryProjection).one()
        assert projection.status == 'indexed'
        assert memory.index[projection.external_ref]['profile'] == 'eg2-other'
    assert len(memory.evidence) == 3


def test_the_real_eg2_adapter_confirms_ref_profile_and_passage_count(tmp_path):
    from app.services.eg2_memory import EG2MemoryAdapter

    class Channel:
        profile = 'eg2-test'
        model = 'text-embedding-embeddinggemma-2'

        async def embed(self, texts, query=False):
            return [[1.0, 0.0] for _text in texts]

    class Other(Channel):
        profile = 'eg2-other'

    async def run():
        project, source = 'brain-test', 'source-test'
        content = 'Alpha memo\n\nligne 2'
        adapter = EG2MemoryAdapter(channel=Channel(), path=tmp_path / 'eg2.db')
        ref = await adapter.remember_evidence(project, content, {'source_id': source})
        assert adapter.projection_present(project, ref, source, content) is True
        assert adapter.projection_present(project, ref, source, content + ' v2') is False
        assert adapter.projection_present('brain-other', ref, source, content) is False
        changed = EG2MemoryAdapter(channel=Other(), path=adapter.path)
        assert changed.projection_present(project, ref, source, content) is False
        lost = EG2MemoryAdapter(channel=Channel(), path=tmp_path / 'absent.db')
        assert lost.projection_present(project, ref, source, content) is False
        with adapter._connect() as db:
            db.execute("DELETE FROM passages WHERE project=? AND ref=? AND ordinal=?",
                       (project, ref, 0))
        assert adapter.projection_present(project, ref, source, content) is False

    asyncio.run(run())


PUBLIC_KEYS = {
    'erp_project_id', 'brain_project_id', 'owner_id', 'files', 'complete',
    'removals_blocked', 'indexed_created', 'indexed_replaced', 'indexed_revived',
    'indexed_unchanged', 'indexed_retried', 'superseded', 'purge_retried', 'moved',
    'skipped_cad', 'skipped_empty', 'skipped_duplicate', 'skipped_unsupported',
    'skipped_error', 'skipped_other', 'projections',
}


def test_search_migration_runs_after_a_clean_pass_even_without_new_text(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    state = {'calls': 0}

    def validate():
        state['calls'] += 1

    memory = SearchMemory(state)
    first = _sync(root, cache, brain, memory, validate)

    assert first['complete'] is True
    assert first['projections'] == {'indexed': 1, 'failed': 0, 'forgotten': 0}
    assert memory.prepared == [BRAIN]
    # The migration only ever names this pass's project, never another one.
    assert set(memory.prepared) == {BRAIN}
    # Rights are revalidated right before it: the fourth call of this pass.
    assert state['calls_at_prepare'] == 4

    before = state['calls']
    calls = harness.calls
    second = _sync(root, cache, brain, memory, validate)

    assert second['indexed_unchanged'] == 1
    assert second['indexed_created'] == 0
    assert second['indexed_retried'] == 0
    assert second['projections'] == {'indexed': 0, 'failed': 0, 'forgotten': 0}
    assert harness.calls == calls
    # No text changed, yet the historical index is caught up in this same pass.
    assert memory.prepared == [BRAIN, BRAIN]
    assert state['calls'] == before + 3


def test_search_migration_is_skipped_on_an_incomplete_scan(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = SearchMemory()
    _sync(root, cache, brain, memory)
    assert memory.prepared == [BRAIN]

    (root / 'notes.txt').unlink()
    harness.specs = [{'relative': 'unreadable', 'kind': 'error', 'sha256': ''}]
    summary = _sync(root, cache, brain, memory)

    assert summary['complete'] is False
    assert summary['removals_blocked'] is True
    assert memory.prepared == [BRAIN]


def test_search_migration_is_skipped_when_a_projection_failed(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = SearchMemory()
    _sync(root, cache, brain, memory)
    assert memory.prepared == [BRAIN]

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    memory.fail_remember = True
    summary = _sync(root, cache, brain, memory)

    assert summary['projections']['failed'] == 1
    assert memory.prepared == [BRAIN]


def test_a_failed_search_migration_is_logged_without_business_content(
        folder, monkeypatch, brain, caplog):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = SearchMemory()
    memory.prepare_error = RuntimeError('Alpha memo notes.txt')

    with caplog.at_level(logging.WARNING, logger=index.__name__):
        summary = _sync(root, cache, brain, memory)

    assert memory.prepared == [BRAIN]
    assert set(summary) == PUBLIC_KEYS
    assert summary['indexed_created'] == 1
    assert summary['projections'] == {'indexed': 1, 'failed': 0, 'forgotten': 0}
    assert _sources(brain, status='resolved')
    message = caplog.text
    assert 'RuntimeError' in message
    assert 'Alpha memo' not in message
    assert 'notes.txt' not in message
    assert str(root) not in message


def test_a_validate_failure_before_the_search_migration_is_never_hidden(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    state = {'calls': 0}

    def validate():
        state['calls'] += 1
        if state['calls'] == 4:
            raise PermissionError('accès perdu')

    memory = SearchMemory(state)

    with pytest.raises(PermissionError):
        _sync(root, cache, brain, memory, validate)

    assert memory.prepared == []
    # The canonical pass was committed before the optional cache step.
    assert _sources(brain, status='resolved')


def _write_cache(cache, digest, suffix, *, text='ancien', status='read', version=None,
                 raw=None):
    """Write one extraction cache exactly as the corpus does, or a corrupt one."""
    path = corpus._cache_path(cache, digest, suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        path.write_text(raw, encoding='utf-8')
        return path
    payload = corpus._cache_payload(digest, suffix.lower(), {
        'status': status, 'text': text, 'pages': 1, 'reason': ''})
    if version is not None:
        payload['version'] = version
    path.write_text(json.dumps(payload), encoding='utf-8')
    return path


def test_a_stale_extraction_cache_is_removed_after_a_clean_pass(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    kept = corpus._cache_path(cache, hashlib.sha256(
        (root / 'notes.txt').read_bytes()).hexdigest(), '.txt')
    assert kept.is_file()
    stale = _write_cache(cache, hashlib.sha256(b'disparu').hexdigest(), '.txt')
    unknown = cache / 'documents' / 'zz' / 'inconnu.bin'
    unknown.parent.mkdir(parents=True, exist_ok=True)
    unknown.write_bytes(b'garder')

    summary = _sync(root, cache, brain, memory)

    assert summary['complete'] is True
    assert not stale.exists()
    assert kept.is_file()
    assert unknown.is_file()


def test_an_invalid_cache_payload_makes_the_cleanup_abstain(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = Memory()
    _sync(root, cache, brain, memory)
    broken = _write_cache(cache, hashlib.sha256(b'casse').hexdigest(), '.txt',
                          raw='{pas du json')
    other = _write_cache(cache, hashlib.sha256(b'autre').hexdigest(), '.txt')

    _sync(root, cache, brain, memory)

    assert broken.is_file()
    assert other.is_file()


def test_a_concurrent_synthesis_lock_keeps_the_caches(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    _sync(root, cache, brain, Memory())
    stale = _write_cache(cache, hashlib.sha256(b'disparu').hexdigest(), '.txt')

    def busy(name):
        raise schedule.LockBusy('synthese en cours')
    monkeypatch.setattr(schedule, '_named_lock', busy)

    _sync(root, cache, brain, Memory())

    assert stale.is_file()


def test_no_cache_is_removed_while_the_scan_is_incomplete(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    _sync(root, cache, brain, Memory())
    stale = _write_cache(cache, hashlib.sha256(b'disparu').hexdigest(), '.txt')

    harness.specs = [{'relative': 'illisible', 'kind': 'error', 'sha256': ''}]
    summary = _sync(root, cache, brain, Memory())

    assert summary['complete'] is False
    assert stale.is_file()


def test_a_link_inside_the_private_cache_makes_the_cleanup_abstain(
        folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    _sync(root, cache, brain, Memory())
    stale = _write_cache(cache, hashlib.sha256(b'disparu').hexdigest(), '.txt')
    target = root / 'notes.txt'
    link = cache / 'documents' / stale.name[:2] / 'lien.txt'
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip('Liens symboliques indisponibles sur ce système')

    _sync(root, cache, brain, Memory())

    assert stale.is_file()


class PruneMemory(Memory):
    """EG2 port that records the optional embedding cache pruning."""

    def __init__(self, state=None):
        super().__init__(state)
        self.pruned = 0
        self.prune_error = None

    def prune_embedding_cache(self):
        self.pruned += 1
        if self.prune_error is not None:
            raise self.prune_error


def test_embedding_cache_is_pruned_once_after_removed_passages(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = PruneMemory()
    _sync(root, cache, brain, memory)
    assert memory.pruned == 0

    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')
    summary = _sync(root, cache, brain, memory)

    assert summary['projections']['forgotten'] == 1
    assert memory.pruned == 1


def test_a_failing_embedding_prune_never_breaks_the_pass(folder, monkeypatch, brain):
    root, cache = folder
    harness = Harness(monkeypatch, root)
    harness.specs = _base_specs()
    memory = PruneMemory()
    memory.prune_error = PermissionError('accès refusé')
    _sync(root, cache, brain, memory)
    (root / 'notes.txt').write_text('Alpha memo v2', encoding='utf-8')

    summary = _sync(root, cache, brain, memory)

    assert summary['complete'] is True
    assert memory.pruned == 1
