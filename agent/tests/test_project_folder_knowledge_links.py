"""Tests synthétiques des liens du dossier vers les sources Brain (aucune donnée réelle).

Les bases ERP et Brain sont des SQLite temporaires. Le manifeste est fabriqué à
la main : aucun dossier, aucun accès réseau et aucune écriture réelle.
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
from backend.app.models import (BrainLink, Deliverable, Milestone, Project, ProjectOwnership,
                                Task)
from backend.app.services import project_folder_knowledge as knowledge

ERP = 'affaire-liens'
BRAIN = 'brain-liens'
OWNER = 'owner-liens'
OTHER = 'autre-affaire'

A = 'a' * 64
B = 'b' * 64
C = 'c' * 64
D = 'd' * 64


def _sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _attachment_text(name, body):
    """Texte tel que l'extraction le stocke : en-tête injecté pour chaque page."""
    return '\n\nPièce jointe : ' + name + '\n' + body


@pytest.fixture
def sessions(tmp_path, monkeypatch):
    erp_engine = create_engine('sqlite:///' + (tmp_path / 'erp.db').as_posix())
    ErpBase.metadata.create_all(erp_engine, tables=[
        Project.__table__, ProjectOwnership.__table__, BrainLink.__table__,
        Task.__table__, Milestone.__table__, Deliverable.__table__])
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


def _add_knowledge(db, identifier, **values):
    row = {'id': identifier, 'project_id': BRAIN, 'kind': 'fact', 'status': 'validated',
           'validated_by': OWNER, 'subject': identifier, 'value': 'Valeur ' + identifier}
    row.update(values)
    db.add(KnowledgeItem(**row))


@pytest.fixture
def corpus(sessions):
    Erp, Brain = sessions
    with Erp() as db:
        db.add(Project(id=ERP, code='A100', title='Affaire A100', status='active'))
        db.add(ProjectOwnership(project_id=ERP, owner_id=OWNER))
        db.add(BrainLink(project_id=ERP, brain_project_id=BRAIN))
        db.add(Task(project_id=ERP, title='Fabrication', status='todo', due_date='2026-02-01'))
        db.add(Milestone(project_id=ERP, title='Livraison', contractual_date='2026-03-01'))
        db.add(Deliverable(project_id=ERP, title='Plan de fabrication', status='done'))
        db.add(Deliverable(project_id=ERP, title='Notice technique', status='todo'))
        db.commit()
    with Brain() as db:
        db.add(BrainProject(id=BRAIN, code='BRAIN', name='Brain test'))
        _add_source(
            db, 'source-mail', source_type='email', author='alice@example.test',
            captured_at=datetime(2026, 1, 2, 10, 0, tzinfo=timezone.utc),
            source_metadata={'erp_project_id': ERP, 'subject': 'Plans', 'direction': 'inbound'})
        db.add(SourceArtifact(source_id='source-mail', kind='body_text',
                              content_text='Corps du message'))
        # Trois pages de la même occurrence de pièce jointe.
        for page in (1, 2, 3):
            db.add(SourceArtifact(
                source_id='source-mail', kind='attachment_text',
                content_text=_attachment_text('a.pdf', f'PAGE {page} DE A'),
                content_json={'attachment_sha256': A, 'filename': 'a.pdf',
                              'attachment_index': 0, 'ordinal': page - 1,
                              'extraction_status': 'extracted',
                              'physical_page': page}))
        # Pièce jointe sans texte : seul l'état d'extraction existe.
        db.add(SourceArtifact(
            source_id='source-mail', kind='attachment_status', content_text='',
            content_json={'attachment_sha256': D, 'filename': 'scan.pdf',
                          'attachment_index': 1, 'extraction_status': 'ocr_required'}))
        _add_source(db, 'source-doc', source_metadata={
            'erp_project_id': ERP, 'sha256': C, 'relative_path': 'Import/note.pdf'})
        db.add(SourceArtifact(source_id='source-doc', kind='document_text',
                              content_text='Texte conservé de la source'))
        _add_source(db, 'source-partiel', source_metadata={
            'erp_project_id': ERP, 'reconciliation_status': 'conflict'})
        _add_source(db, 'source-sans-decision', source_metadata={
            'erp_project_id': ERP, 'reconciliation_status': 'no_decision'})
        _add_source(db, 'source-sans-ref', source_metadata={
            'erp_project_id': ERP, 'reconciliation_status': 'no_explicit_ref'})
        _add_source(db, 'source-valide', source_metadata={
            'erp_project_id': ERP, 'reconciliation_status': 'conflict',
            'attribution_status': 'validated'})
        _add_source(db, 'source-remplace', status='discarded', source_metadata={
            'erp_project_id': ERP, 'superseded': True})
        _add_source(db, 'source-prive', source_metadata={
            'erp_project_id': ERP, 'private': True})
        _add_source(db, 'source-etranger', source_metadata={'erp_project_id': OTHER})

        _add_knowledge(db, 'k-courante')
        db.add(ProvenanceLink(knowledge_item_id='k-courante', source_id='source-mail',
                              locator={}))
        _add_knowledge(db, 'k-expiree', valid_to=datetime(2020, 1, 1))
        db.add(ProvenanceLink(knowledge_item_id='k-expiree', source_id='source-mail',
                              locator={}))
        _add_knowledge(db, 'k-future', valid_from=datetime(2099, 1, 1))
        db.add(ProvenanceLink(knowledge_item_id='k-future', source_id='source-mail',
                              locator={}))
        _add_knowledge(db, 'k-source-remplacee')
        db.add(ProvenanceLink(knowledge_item_id='k-source-remplacee',
                              source_id='source-remplace', locator={}))
        _add_knowledge(db, 'k-source-privee')
        db.add(ProvenanceLink(knowledge_item_id='k-source-privee',
                              source_id='source-prive', locator={}))
        _add_knowledge(db, 'k-source-etrangere')
        db.add(ProvenanceLink(knowledge_item_id='k-source-etrangere',
                              source_id='source-etranger', locator={}))
        db.commit()
    return Erp, Brain


MANIFEST = {'entries': [
    # Même empreinte que les pages de a.pdf, mais lecture partielle seulement.
    {'path': 'Dossier/a.pdf', 'sha256': A, 'kind': 'document', 'status': 'partial',
     'text': 'Fragment partiel de A'},
    # Copie de a.pdf : même empreinte, chemin conservé, jamais relue.
    {'path': 'Dossier/copie-a.pdf', 'sha256': A, 'kind': 'duplicate',
     'status': 'partial', 'duplicate_of': 'Dossier/a.pdf', 'text': ''},
    # Empreinte de la note, réellement lue.
    {'path': 'Dossier/note.pdf', 'sha256': C, 'kind': 'document', 'status': 'read',
     'text': 'Texte du dossier pour la note'},
]}


def _run(corpus, manifest=MANIFEST):
    Erp, Brain = corpus
    result = knowledge.rows(ERP, BRAIN, OWNER, manifest, erp_factory=Erp, brain_factory=Brain)
    return {row['path']: row['text'] for row in result}


def test_manifest_separates_all_occurrences_from_read_ones():
    by_sha, read, texts = knowledge._manifest_index(MANIFEST['entries'])
    assert by_sha[A] == ['Dossier/a.pdf', 'Dossier/copie-a.pdf']
    assert A not in read and A not in texts
    assert by_sha[C] == ['Dossier/note.pdf']
    assert read == {C} and texts[C] == 'Texte du dossier pour la note'

    unread = knowledge._manifest_index([
        {'path': 'x.pdf', 'sha256': B, 'status': 'read', 'text': 'x'},
        {'path': 'y.pdf', 'sha256': B, 'status': 'cad', 'text': ''},
        {'path': 'z.pdf', 'sha256': B, 'status': 'error', 'text': 'fragment'},
        {'path': 'w.pdf', 'sha256': B, 'status': 'empty', 'text': ''},
        {'path': 'v.pdf', 'sha256': B, 'status': 'unsupported', 'text': ''},
    ])
    assert unread[0][B] == ['v.pdf', 'w.pdf', 'x.pdf', 'y.pdf', 'z.pdf']
    assert unread[1] == {B} and unread[2] == {B: 'x'}


def test_partial_folder_copy_keeps_attachment_text_and_link(corpus):
    mail = _run(corpus)['brain-source://source-mail']
    start = mail.index('Pièce jointe : a.pdf')
    block = mail[start:]
    assert 'PAGE 1 DE A' in block and 'PAGE 3 DE A' in block
    assert 'Fragment partiel de A' not in mail
    assert 'Fichier(s) du dossier de même contenu : Dossier/a.pdf, Dossier/copie-a.pdf' in block
    assert 'Texte déjà lu dans le dossier' not in block


def test_attachment_pages_are_grouped_once_with_provenance(corpus):
    mail = _run(corpus)['brain-source://source-mail']
    assert mail.count('Pièce jointe : a.pdf') == 1
    assert mail.count('Dossier/a.pdf') == 1
    assert 'attachment_sha256 : ' + A in mail
    assert 'Provenance : page 1, page 2, page 3' in mail
    for page in (1, 2, 3):
        assert mail.count(f'PAGE {page} DE A') == 1


def test_attachment_status_without_text_is_linked_and_limited(corpus):
    mail = _run(corpus)['brain-source://source-mail']
    assert 'Pièce jointe : scan.pdf' in mail
    assert 'attachment_sha256 : ' + D in mail
    assert 'Aucun fichier du dossier de même contenu.' in mail
    assert 'Texte non extrait (état : ocr_required)' in mail


def test_read_folder_copy_suppresses_only_the_repeated_text(corpus):
    by_path = _run(corpus)
    note = by_path['brain-source://source-doc']
    assert 'Dossier/note.pdf' in note
    assert 'Texte déjà lu dans le dossier, non répété ici.' in note
    assert 'Texte conservé de la source' not in note
    assert 'Texte du dossier pour la note' not in note


def test_reconciliation_status_requires_validated_attribution(corpus):
    by_path = _run(corpus)
    for identifier in ('source-partiel', 'source-sans-decision', 'source-sans-ref'):
        assert 'brain-source://' + identifier not in by_path
    assert 'brain-source://source-valide' in by_path


def test_knowledge_uses_validity_window_and_authorized_sources(corpus):
    by_path = _run(corpus)
    assert 'Valeur k-courante' in by_path['brain-knowledge://k-courante']
    for identifier in ('k-expiree', 'k-future', 'k-source-remplacee', 'k-source-privee',
                       'k-source-etrangere'):
        assert 'brain-knowledge://' + identifier not in by_path


def test_erp_deliverables_and_status_are_in_context(corpus):
    context = _run(corpus)['erp-context://' + ERP + '/suivi']
    assert 'Livrables :' in context
    assert '- Plan de fabrication [done]' in context
    assert '- Notice technique [todo]' in context
