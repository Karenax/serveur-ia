"""Reassign a session and its project-owned records in one SQLite commit."""

from fastapi import HTTPException
from sqlalchemy import insert, inspect, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.meeting_session_models import MeetingSession, MeetingSessionCommand, MeetingSessionEvent, NoteEvidenceBinding
from app.models import (AuditLog, KnowledgeItem, MeetingRecording, MemoryProjection, Project as BrainProject,
                        Proposal, ProvenanceLink, Source, SourceArtifact)
from backend.app.models import BrainLink, Meeting, MeetingAction, Project
from backend.app.note_evidence_models import NoteEvidenceOutbox
from backend.app.project_note_models import NoteAttachment, NoteSourceImport, NoteVersion, ProjectNote
from backend.app.services import project_notes
from backend.app.services.project_archive_transaction import SCHEMA, coordinated
from backend.app.services.project_operator import current_operator, require_project_access

from . import meeting_audio, meeting_sessions, native_audio, session_batch_transcription


KIND = 'change-project'
BUSY_CAPTURE = {'recording', 'paused', 'finalizing'}


def _move_note(erp, note_id, origin, destination):
    project_notes.read_note(erp, origin, note_id)  # Verify the canonical head and its attachments.
    connection = erp.connection()
    names = ('trg_project_notes_update_head', 'trg_project_note_versions_update_immutable',
             'trg_project_note_attachments_update_immutable', 'trg_project_note_imports_update_immutable')
    definitions = []
    for name in names:
        definition = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (name,)).scalar_one()
        definitions.append(definition)
        connection.exec_driver_sql(f'DROP TRIGGER {name}')
    # The transaction holds both writers. Only the project binding changes;
    # signed snapshots and their original command digests remain immutable.
    for model in (NoteVersion, NoteAttachment, NoteSourceImport):
        table = model.__table__
        values = {'project_id': destination}
        if model is not NoteAttachment:
            values['execution_blocked'] = True
        erp.execute(update(table).where(table.c.note_id == note_id, table.c.project_id == origin).values(**values))
    erp.execute(update(ProjectNote.__table__).where(ProjectNote.id == note_id).values(project_id=destination))
    for definition in definitions:
        connection.exec_driver_sql(definition)
    if inspect(connection).has_table(NoteEvidenceOutbox.__tablename__):
        erp.execute(update(NoteEvidenceOutbox.__table__).where(NoteEvidenceOutbox.note_id == note_id,
            NoteEvidenceOutbox.project_id == origin).values(project_id=destination))
    erp.expire_all()
    project_notes.read_note(erp, destination, note_id)


def _move_reports(erp, report_ids, origin, destination):
    for report_id in report_ids:
        report = erp.get(Meeting, report_id)
        if not report or report.project_id != origin:
            raise HTTPException(409, 'Le rattachement du compte rendu doit être vérifié avant le déplacement.')
    actions = list(erp.scalars(select(MeetingAction).where(MeetingAction.meeting_id.in_(report_ids))))
    if any(action.project_id != origin or action.task_id for action in actions):
        raise HTTPException(409, 'Des actions du compte rendu sont liées à des tâches. Le déplacement doit préserver ces liens.')
    erp.execute(update(Meeting.__table__).where(Meeting.id.in_(report_ids)).values(project_id=destination))
    erp.execute(update(MeetingAction.__table__).where(MeetingAction.meeting_id.in_(report_ids)).values(project_id=destination))


def _note_location(data, project_id):
    location = {**(data or {}), 'erp_project_id': project_id}
    if 'note_url' in location:
        location['note_url'] = f'/app/projets/{project_id}/documents'
    return location


def _move_evidence(brain, sources, origin, destination, erp_destination):
    source_ids = [source.id for source in sources]
    if not source_ids:
        return [], []
    items = list(brain.scalars(select(KnowledgeItem).where(KnowledgeItem.project_id == origin,
        KnowledgeItem.id.in_(select(ProvenanceLink.knowledge_item_id).where(ProvenanceLink.source_id.in_(source_ids))))))
    item_ids = [item.id for item in items]
    if item_ids and brain.scalar(select(ProvenanceLink.id).where(ProvenanceLink.knowledge_item_id.in_(item_ids),
            ProvenanceLink.source_id.not_in(source_ids)).limit(1)):
        raise HTTPException(409, 'La réunion est citée avec d’autres sources dans le projet actuel.')

    for source in sources:
        metadata = dict(source.source_metadata or {})
        if metadata.get('origin_kind') in {'erp_note', 'published_erp_note'}:
            metadata = _note_location(metadata, erp_destination)
        brain.execute(update(Source.__table__).where(Source.id == source.id)
            .values(project_id=destination, source_metadata=metadata))
    for artifact in brain.scalars(select(SourceArtifact).where(SourceArtifact.source_id.in_(source_ids),
            SourceArtifact.kind.in_(('note_text', 'published_note_text')))):
        brain.execute(update(SourceArtifact.__table__).where(SourceArtifact.id == artifact.id)
            .values(content_json=_note_location(artifact.content_json, erp_destination)))
    for link in brain.scalars(select(ProvenanceLink).where(ProvenanceLink.source_id.in_(source_ids),
            ProvenanceLink.knowledge_item_id.in_(item_ids))):
        if 'erp_project_id' in link.locator:
            brain.execute(update(ProvenanceLink.__table__).where(ProvenanceLink.id == link.id)
                .values(locator=_note_location(link.locator, erp_destination)))
    brain.execute(update(KnowledgeItem.__table__).where(KnowledgeItem.id.in_(item_ids)).values(project_id=destination))
    brain.execute(update(Proposal.__table__).where(Proposal.project_id == origin, Proposal.source_id.in_(source_ids))
        .values(project_id=destination))
    if origin != destination:
        brain.execute(update(MemoryProjection.__table__).where(MemoryProjection.project_id == origin,
            or_(MemoryProjection.source_id.in_(source_ids), MemoryProjection.knowledge_item_id.in_(item_ids)),
            MemoryProjection.status != 'forgotten').values(status='obsolete'))
    return source_ids, [item.id for item in items if item.status == 'validated']


def _reindex(db, brain_id, source_ids, item_ids):
    if not (source_ids or item_ids):
        return
    from .projections import enqueue
    for source_id in source_ids:
        enqueue(db, brain_id, 'evidence', source_id=source_id)
    for item_id in item_ids:
        enqueue(db, brain_id, 'truth', knowledge_id=item_id)


def _target(erp, brain, origin, destination):
    if destination == origin:
        raise HTTPException(409, 'Choisissez un autre projet.')
    project, link = erp.get(Project, destination), erp.get(BrainLink, destination)
    if project is None:
        raise HTTPException(404, 'Projet introuvable.')
    if project.status == 'archived' or link is None or brain.get(BrainProject, link.brain_project_id) is None:
        raise HTTPException(409, 'Choisissez un projet actif relié à la connaissance.')
    return link.brain_project_id


def _check_recording(record):
    if record.job_status == 'running' or record.stage == 'publishing':
        raise HTTPException(409, 'Attendez la fin du traitement ou de la publication du compte rendu.')


def _move_recording(brain, record, project, brain_id):
    brain.execute(update(MeetingRecording.__table__).where(MeetingRecording.id == record.id)
        .values(erp_project_id=project, project_id=brain_id))


def change_project(db, sid, body):
    from backend.app.db import SessionLocal as ERP

    value = body.model_dump(mode='json')
    destination = value['project_id']
    actor = current_operator().id
    meeting_sessions.get_session(db, sid, write=True)
    require_project_access(destination, write=True)
    digest = meeting_sessions._digest(KIND, value)
    try:
        with meeting_sessions._lock, meeting_audio._lock, ERP() as erp_caller:
            with coordinated(erp_caller, db.get_bind()) as (erp, brain):
                row = brain.get(MeetingSession, sid)
                if row is None or not row.project_id or not row.brain_project_id:
                    raise HTTPException(409, 'Rattachez d’abord la réunion à un projet.')
                require_project_access(row.project_id, write=True)
                previous = brain.get(MeetingSessionCommand, value['command_id'])
                if previous is not None:
                    if (previous.session_id, previous.kind, previous.operator_id, previous.digest, previous.status) != (
                            sid, KIND, actor, digest, 'completed'):
                        raise HTTPException(409, 'Clé de commande réutilisée avec un autre contenu.')
                else:
                    origin, old_brain = row.project_id, row.brain_project_id
                    if row.revision != value['expected_revision'] or row.pending_command_id:
                        raise HTTPException(409, 'La réunion a changé. Rechargez la fiche avant de changer de projet.')
                    new_brain = _target(erp, brain, origin, destination)
                    if (row.state in BUSY_CAPTURE or native_audio.has_registered_capture(sid)
                            or session_batch_transcription.session_status(brain, row)['state'] in session_batch_transcription.ACTIVE):
                        raise HTTPException(409, 'Attendez la fin de l’enregistrement ou de la transcription.')
                    record = brain.get(MeetingRecording, row.recording_id) if row.recording_id else None
                    if row.recording_id and (record is None or (record.erp_project_id, record.project_id) != (origin, old_brain)):
                        raise HTTPException(409, 'Vérifiez l’enregistrement de la réunion avant de changer son projet.')
                    source_filter = []
                    if record:
                        _check_recording(record)
                        source_filter.append(Source.id == record.source_id)
                        if brain.scalar(select(MeetingSession.id).where(MeetingSession.recording_id == record.id,
                                MeetingSession.id != sid).limit(1)):
                            raise HTTPException(409, 'Cet enregistrement est partagé par plusieurs réunions.')
                    if row.note_id:
                        if brain.scalar(select(MeetingSession.id).where(MeetingSession.note_id == row.note_id,
                                MeetingSession.id != sid).limit(1)):
                            raise HTTPException(409, 'La note est partagée par plusieurs réunions.')
                        _move_note(erp, row.note_id, origin, destination)
                        brain.execute(update(NoteEvidenceBinding.__table__).where(NoteEvidenceBinding.note_id == row.note_id,
                            NoteEvidenceBinding.erp_project_id == origin, NoteEvidenceBinding.brain_project_id == old_brain)
                            .values(erp_project_id=destination, brain_project_id=new_brain))
                        source_filter.append((Source.source_metadata['note_id'].as_string() == row.note_id)
                            & (Source.source_metadata['erp_project_id'].as_string() == origin)
                            & Source.source_metadata['origin_kind'].as_string().in_(('erp_note', 'published_erp_note')))
                    reports = {command.result.get('meeting_id') for command in brain.scalars(select(MeetingSessionCommand)
                        .where(MeetingSessionCommand.session_id == sid, MeetingSessionCommand.kind == 'publish-notes',
                               MeetingSessionCommand.status == 'completed'))}
                    if record:
                        reports.add(record.published_meeting_id)
                    if reports - {None}:
                        _move_reports(erp, reports - {None}, origin, destination)
                    sources = list(brain.scalars(select(Source).where(Source.project_id == old_brain, or_(*source_filter)))) if source_filter else []
                    if record and not any(source.id == record.source_id for source in sources):
                        raise HTTPException(409, 'La source audio est introuvable dans le projet actuel.')
                    sources_to_index, items_to_index = _move_evidence(brain, sources, old_brain, new_brain, destination)
                    _reindex(brain, new_brain, sources_to_index, items_to_index)
                    if record:
                        _move_recording(brain, record, destination, new_brain)
                    revision = row.revision + 1
                    brain.execute(update(MeetingSession.__table__).where(MeetingSession.id == sid).values(
                        project_id=destination, brain_project_id=new_brain, revision=revision, updated_at=meeting_sessions.now()))
                    detail = {'from_project_id': origin, 'project_id': destination}
                    brain.execute(insert(MeetingSessionEvent.__table__).values(session_id=sid, kind='project.changed',
                        data=detail, revision=revision))
                    brain.execute(insert(AuditLog.__table__).values(event_type='meeting.project.changed.v1',
                        project_id=new_brain, actor=actor, payload={'session_id': sid, **detail}))
                    brain.execute(insert(MeetingSessionCommand.__table__).values(id=value['command_id'], session_id=sid,
                        kind=KIND, operator_id=actor, digest=digest, body=value, status='completed',
                        result={'project_id': destination, 'revision': revision}))
            db.expire_all()
            return meeting_sessions.serialize_session(db, meeting_sessions.get_session(db, sid))
    except IntegrityError as exc:
        raise HTTPException(409, 'Un élément de la réunion est déjà utilisé dans le projet choisi.') from exc


def change_report_project(db, origin, destination, *, meeting_id=None, recording_id=None):
    """Handle reports and audio created before the standalone session feature."""
    from backend.app.db import SessionLocal as ERP

    require_project_access(origin, write=True)
    require_project_access(destination, write=True)
    if not (meeting_id or recording_id):
        raise HTTPException(422, 'Sélectionnez une réunion.')
    source_ids, item_ids = [], []
    with meeting_sessions._lock, meeting_audio._lock, ERP() as erp_caller:
        with coordinated(erp_caller, db.get_bind()) as (erp, brain):
            new_brain = _target(erp, brain, origin, destination)
            record = brain.get(MeetingRecording, recording_id) if recording_id else None
            if recording_id and (record is None or record.erp_project_id not in {origin, destination}):
                raise HTTPException(404, 'Enregistrement introuvable dans ce projet.')
            if record and meeting_id and record.published_meeting_id != meeting_id:
                raise HTTPException(409, 'Cet enregistrement ne correspond pas au compte rendu.')
            report_id = meeting_id or (record.published_meeting_id if record else None)
            report = erp.get(Meeting, report_id) if report_id else None
            if report_id and (report is None or report.project_id not in {origin, destination}):
                raise HTTPException(404, 'Compte rendu introuvable dans ce projet.')
            if report:
                recordings = list(brain.scalars(select(MeetingRecording).where(
                    MeetingRecording.published_meeting_id == report.id).limit(2)))
                if len(recordings) > 1:
                    raise HTTPException(409, 'Plusieurs enregistrements sont liés à ce compte rendu.')
                record = recordings[0] if recordings else record
                if record and record.erp_project_id != report.project_id:
                    raise HTTPException(409, 'Vérifiez le rattachement de l’enregistrement au compte rendu.')
            inspector = inspect(brain.connection())
            session_exists = record and inspector.has_table(MeetingSession.__tablename__, schema=SCHEMA) and brain.scalar(
                select(MeetingSession.id).where(MeetingSession.recording_id == record.id).limit(1))
            note_published = report and inspector.has_table(MeetingSessionCommand.__tablename__, schema=SCHEMA) and brain.scalar(
                select(MeetingSessionCommand.id).where(MeetingSessionCommand.kind == 'publish-notes',
                    MeetingSessionCommand.result['meeting_id'].as_string() == report.id).limit(1))
            if session_exists or note_published:
                raise HTTPException(409, 'Changez le projet depuis la fiche de la séance.')
            assigned = report.project_id if report else record.erp_project_id
            if assigned != destination:
                if report:
                    _move_reports(erp, {report.id}, origin, destination)
                if record:
                    _check_recording(record)
                    link = erp.get(BrainLink, origin)
                    source = brain.get(Source, record.source_id)
                    if not link or source is None or source.project_id != record.project_id or link.brain_project_id != record.project_id:
                        raise HTTPException(409, 'Vérifiez la source audio dans le projet actuel.')
                    source_ids, item_ids = _move_evidence(brain, [source], record.project_id, new_brain, destination)
                    _move_recording(brain, record, destination, new_brain)
                brain.execute(insert(AuditLog.__table__).values(event_type='meeting.project.changed.v1',
                    project_id=new_brain, actor=current_operator().id, payload={'meeting_id': report_id,
                        'recording_id': record.id if record else None, 'from_project_id': origin, 'project_id': destination}))
                _reindex(brain, new_brain, source_ids, item_ids)
    return {'project_id': destination}
