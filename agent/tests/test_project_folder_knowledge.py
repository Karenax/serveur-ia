"""Tests synthétiques des compléments de connaissance du dossier (aucune donnée réelle).

Les bases ERP et Brain sont des SQLite temporaires en mémoire de test. Le
manifeste est fabriqué à la main : aucun dossier, aucun accès réseau et aucune
écriture ne sont nécessaires.
"""
import hashlib
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.app.db as backend_db
from app.db import Base as BrainBase
from app.models import (KnowledgeItem, Project as BrainProject, ProvenanceLink,
                        Source, SourceArtifact)
from backend.app.db import Base as ErpBase
from backend.app.models import (BrainLink, Milestone, Project, ProjectOwnership,
                                Task)
from backend.app.services import project_folder_knowledge as knowledge

ERP = 'affaire-test'
BRAIN = 'brain-test'
OWNER = 'owner-test'
OTHER = 'autre-affaire'

A = 'a' * 64
B = 'b' * 64
C = 'c' * 64


def _sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    erp_engine = create_engine('sqlite:///' + (tmp_path / 'erp.db').as_posix())
    ErpBase.metadata.create_all(erp_engine, tables=[
        Project.__table__, ProjectOwnership.__table__, BrainLink.__table__,
        Task.__table__, Milestone.__table__])
    brain_engine = create_engine('sqlite:///' + (tmp_path / 'brain.db').as_posix())
    BrainBase.metadata.create_all(brain_engine, tables=[
        BrainProject.__table__, Source.__table__, SourceArtifact.__table__,
        KnowledgeItem.__table__, ProvenanceLink.__table__])
    Erp = sessionmaker(bind=erp_engine, autoflush=False)
    Brain = sessionmaker(bind=brain_engine, autoflush=False)
    # filter_sources lit le mapping Brain via la fabrique locale du service.
    monkeypatch.setattr(backend_db, 'SessionLocal', Erp)
    yield Erp, Brain
    erp_engine.dispose()
    brain_engine.dispose()


def _add_source(db, identifier, **values):
    row = {'id': identifier, 'project_id': BRAIN, 'source_type': 'document',
           'status': 'resolved', 'original_uri': 'virtuel://' + identifier,
           'sha256': _sha(identifier), 'source_metadata': {'erp_project_id': ERP}}
    row.update(values)
    db.add(Source(**row))


@pytest.fixture
def standard(sessions):
    Erp, Brain = sessions
    with Erp() as db:
        db.add(Project(id=ERP, code='A100', title='Affaire A100', status='active'))
        db.add(ProjectOwnership(project_id=ERP, owner_id=OWNER))
        db.add(BrainLink(project_id=ERP, brain_project_id=BRAIN))
        db.add(Task(project_id=ERP, title='Étude mécanique', status='done',
                    due_date='2026-01-10'))
        db.add(Task(project_id=ERP, title='Fabrication', status='todo',
                    due_date='2026-02-01'))
        db.add(Milestone(project_id=ERP, title='Livraison', contractual_date='2026-03-01',
                         forecast_date='2026-03-05'))
        db.commit()
    with Brain() as db:
        db.add(BrainProject(id=BRAIN, code='BRAIN', name='Brain test'))
        _add_source(
            db, 'source-mail', source_type='email', author='alice@example.test',
            captured_at=datetime(2026, 1, 2, 10, 0, tzinfo=timezone.utc),
            source_metadata={
                'erp_project_id': ERP, 'subject': 'Plan A', 'message_id': '<m1@test>',
                'direction': 'inbound', 'origin_path': 'Boîte/Plan A.eml',
                'attachments': [{'filename': 'a.pdf', 'mime': 'application/pdf'}]})
        db.add(SourceArtifact(source_id='source-mail', kind='body_text',
                              content_text='Corps du message'))
        db.add(SourceArtifact(
            source_id='source-mail', kind='attachment_text',
            content_text='TEXTE DU DOSSIER A',
            content_json={'attachment_sha256': A, 'filename': 'a.pdf',
                          'attachment_index': 0}))
        _add_source(db, 'source-doc', source_metadata={
            'erp_project_id': ERP, 'sha256': C, 'relative_path': 'Import/note.pdf'})
        db.add(SourceArtifact(source_id='source-doc', kind='document_text',
                              content_text='Texte hors dossier'))
        # Origines et états qui ne doivent jamais entrer dans la synthèse.
        _add_source(db, 'source-dossier', source_metadata={
            'erp_project_id': ERP, 'origin_kind': 'project_folder'})
        db.add(SourceArtifact(source_id='source-dossier', kind='body_text',
                              content_text='Déjà dans le manifeste'))
        _add_source(db, 'source-prive', source_metadata={
            'erp_project_id': ERP, 'private': True})
        db.add(SourceArtifact(source_id='source-prive', kind='body_text',
                              content_text='Secret'))
        _add_source(db, 'source-remplace', status='discarded', source_metadata={
            'erp_project_id': ERP, 'superseded': True})
        _add_source(db, 'source-etranger', source_metadata={'erp_project_id': OTHER})
        _add_source(db, 'source-incertain', source_metadata={
            'erp_project_id': ERP, 'attribution': 'incertaine'})
        _add_source(db, 'source-ia', source_metadata={
            'erp_project_id': ERP, 'origin_kind': 'assistant_summary'})
        _add_source(db, 'source-scope', source_metadata={'erp_project_id': ERP})

        db.add(KnowledgeItem(id='k-ok', project_id=BRAIN, kind='fact',
                             subject='Périmètre', value='Périmètre validé',
                             status='validated', validated_by=OWNER, version=2))
        db.add(KnowledgeItem(id='k-remplace', project_id=BRAIN, kind='fact',
                             subject='Ancien', value='Ancien',
                             status='superseded', validated_by=OWNER))
        db.add(KnowledgeItem(id='k-brouillon', project_id=BRAIN, kind='fact',
                             subject='Brouillon', value='Brouillon',
                             status='validated'))
        db.add(KnowledgeItem(id='k-rejete', project_id=BRAIN, kind='fact',
                             subject='Rejeté', value='Rejeté',
                             status='invalidated', validated_by=OWNER))
        db.add(KnowledgeItem(id='k-etranger', project_id=BRAIN, kind='fact',
                             subject='Autre', value='Autre',
                             status='validated', validated_by=OWNER))
        db.add(ProvenanceLink(knowledge_item_id='k-etranger', source_id='source-scope',
                              locator={'erp_project_id': OTHER}))
        db.add(KnowledgeItem(id='k-incertain', project_id=BRAIN, kind='fact',
                             subject='Incertain', value='Incertain',
                             status='validated', validated_by=OWNER))
        db.add(ProvenanceLink(knowledge_item_id='k-incertain',
                              source_id='source-scope',
                              locator={'attribution': 'incertaine'}))
        db.commit()
    return Erp, Brain


MANIFEST = {
    'entries': [
        {'path': 'Dossier/a.pdf', 'sha256': A, 'kind': 'document',
         'status': 'read', 'text': 'TEXTE DU DOSSIER A'},
        {'path': 'Dossier/copie-a.pdf', 'kind': 'duplicate',
         'status': 'read', 'duplicate_of': 'Dossier/a.pdf', 'text': ''},
        {'path': 'Dossier/autre.txt', 'sha256': B, 'kind': 'document',
         'status': 'read', 'text': 'Autre texte'},
    ]
}


def test_rows_composes_complements_without_repeating_folder_text(standard):
    Erp, Brain = standard
    with Brain() as db:
        before = db.query(Source).count()
    result = knowledge.rows(ERP, BRAIN, OWNER, MANIFEST, erp_factory=Erp,
                            brain_factory=Brain)
    with Brain() as db:
        assert db.query(Source).count() == before

    paths = [row['path'] for row in result]
    assert paths == sorted(paths)
    assert {'path', 'kind', 'status', 'text'} == set(result[0])
    assert all(row['kind'] == 'document' and row['status'] == 'read' for row in result)
    by_path = {row['path']: row['text'] for row in result}

    assert 'brain-source://source-mail' in by_path
    mail = by_path['brain-source://source-mail']
    assert 'alice@example.test' in mail
    assert '<m1@test>' in mail
    assert '2026-01-02T10:00:00' in mail
    assert 'Direction : entrant' in mail
    assert 'Boîte/Plan A.eml' in mail
    assert 'Dossier/a.pdf' in mail and 'Dossier/copie-a.pdf' in mail
    assert 'TEXTE DU DOSSIER A' not in mail

    assert 'Texte hors dossier' in by_path['brain-source://source-doc']
    assert 'Déjà dans le manifeste' not in ''.join(by_path.values())
    assert 'Secret' not in ''.join(by_path.values())
    assert 'brain-source://source-prive' not in by_path
    assert 'brain-source://source-remplace' not in by_path
    assert 'brain-source://source-etranger' not in by_path
    assert 'brain-source://source-incertain' not in by_path
    assert 'brain-source://source-ia' not in by_path
    assert 'brain-source://source-dossier' not in by_path

    assert 'Périmètre validé' in by_path['brain-knowledge://k-ok']
    for identifier in ('k-remplace', 'k-brouillon', 'k-rejete', 'k-etranger',
                       'k-incertain'):
        assert 'brain-knowledge://' + identifier not in by_path

    context = by_path['erp-context://affaire-test/suivi']
    assert 'A100 — Affaire A100' in context
    assert 'Étude mécanique' in context
    assert 'Fabrication' in context
    assert 'Livraison' in context
    assert OWNER not in context
    for forbidden in ('hourly', 'margin', 'prix', 'montant', 'budget', 'responsable'):
        assert forbidden not in context.casefold()


def test_rows_refuses_shared_brain_mapping(standard):
    Erp, Brain = standard
    with Erp() as db:
        db.add(Project(id='affaire-bis', code='A200', title='Affaire B'))
        db.add(BrainLink(project_id='affaire-bis', brain_project_id=BRAIN))
        db.commit()
    with pytest.raises(PermissionError):
        knowledge.rows(ERP, BRAIN, OWNER, MANIFEST, erp_factory=Erp, brain_factory=Brain)


def test_rows_refuses_another_owner_and_unknown_mapping(standard):
    Erp, Brain = standard
    with pytest.raises(PermissionError):
        knowledge.rows(ERP, BRAIN, 'autre-proprietaire', MANIFEST, erp_factory=Erp,
                       brain_factory=Brain)
    with Erp() as db:
        db.query(BrainLink).filter_by(project_id=ERP).delete()
        db.commit()
    with pytest.raises(PermissionError):
        knowledge.rows(ERP, BRAIN, OWNER, MANIFEST, erp_factory=Erp, brain_factory=Brain)


def test_worker_uses_the_real_module_and_checks_rights_before_reading(standard, monkeypatch):
    """Intégration réelle du worker : aucun module de connaissance simulé."""
    Erp, Brain = standard
    import app.db as brain_db

    from backend.app.services import project_folder_knowledge as knowledge
    from backend.app.services import project_folder_summary_worker as worker

    monkeypatch.setattr(brain_db, 'SessionLocal', Brain)
    rows, digest = worker._knowledge(ERP, BRAIN, OWNER, MANIFEST)
    paths = [row['path'] for row in rows]
    assert 'erp-context://affaire-test/suivi' in paths
    assert 'brain-source://source-mail' in paths
    assert all(row['kind'] == 'document' and row['status'] == 'read' for row in rows)
    assert isinstance(digest, str) and len(digest) == 64

    def forbidden(*_args, **_kwargs):
        raise AssertionError('lecture Brain avant contrôle des droits')

    monkeypatch.setattr(knowledge, '_brain_sources', forbidden)
    with pytest.raises(PermissionError):
        worker._knowledge(ERP, BRAIN, 'autre-proprietaire', MANIFEST)


def test_rows_ignores_absolute_and_uncertain_manifest_paths(standard):
    Erp, Brain = standard
    manifest = {'entries': [
        {'path': 'C:/secret/a.pdf', 'sha256': A, 'kind': 'document',
         'status': 'read', 'text': 'TEXTE DU DOSSIER A'},
        {'path': 'Dossier/a.pdf', 'sha256': A, 'kind': 'document',
         'status': 'read', 'text': 'TEXTE DU DOSSIER A'},
    ]}
    result = knowledge.rows(ERP, BRAIN, OWNER, manifest, erp_factory=Erp,
                            brain_factory=Brain)
    mail = next(row['text'] for row in result
                if row['path'] == 'brain-source://source-mail')
    assert 'Dossier/a.pdf' in mail
    assert 'C:/secret/a.pdf' not in mail
    assert 'TEXTE DU DOSSIER A' not in mail
