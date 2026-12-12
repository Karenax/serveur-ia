import {useState} from 'react';
import {api} from '../lib/api';
import {agentPath} from '../lib/agentRoutes';
import {planningDate} from '../lib/projectPlanning';
import type {WorkspaceMeeting} from '../lib/workspaceApi';
import {AsyncDownloadLink} from './AsyncDownloadLink';
import '../progressive-options.css';

const today = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
};

export function ProjectManualMinutesForm({projectId,onCreated}: {projectId:string;onCreated:(id:string)=>void}) {
  const [date,setDate] = useState(today);
  const [title,setTitle] = useState('');
  const [participants,setParticipants] = useState('');
  const [decisions,setDecisions] = useState('');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');

  async function create() {
    if (!title.trim() || busy) return;
    setBusy(true);
    setError('');
    try {
      const created = await api.createMeeting(projectId,{date,title:title.trim(),participants:participants.trim(),decisions:decisions.trim()}) as {id:string};
      setTitle('');
      setParticipants('');
      setDecisions('');
      onCreated(created.id);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'Le compte rendu n’a pas pu être enregistré.');
    } finally {setBusy(false);}
  }

  return <details className="card progressive-options">
    <summary>Saisir un compte rendu</summary>
    <form onSubmit={event=>{event.preventDefault();void create();}} aria-label="Saisir un compte rendu" data-workspace-dirty={title.trim() || decisions.trim() || participants.trim() ? 'true' : undefined}>
      <fieldset disabled={busy} className="project-minutes-form">
        <label>Titre<input className="input" required value={title} onChange={event=>setTitle(event.target.value)}/></label>
        <label>Date<input className="input" type="date" value={date} onChange={event=>setDate(event.target.value)}/></label>
        <label>Participants<input className="input" value={participants} onChange={event=>setParticipants(event.target.value)}/></label>
        <label>Décisions<textarea className="input" rows={3} value={decisions} onChange={event=>setDecisions(event.target.value)}/></label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" className="button primary" disabled={!title.trim()}>{busy?'Enregistrement…':'Enregistrer le compte rendu'}</button>
      </fieldset>
    </form>
  </details>;
}

export function ProjectManualMinutesActions({projectId,meeting,canEdit,onChanged,onOpenTask}: {
  projectId:string;meeting:WorkspaceMeeting;canEdit:boolean;onChanged:()=>void;onOpenTask:(id:string)=>void;
}) {
  const [title,setTitle] = useState('');
  const [owner,setOwner] = useState('');
  const [dueDate,setDueDate] = useState('');
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const meetingId = meeting.meeting_id;
  if (!meetingId || meeting.project_id !== projectId) return null;

  async function save(change:()=>Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {await change();onChanged();}
    catch (problem) {setError(problem instanceof Error ? problem.message : 'L’action n’a pas pu être enregistrée.');}
    finally {setBusy(false);}
  }

  return <div className="project-minutes-actions">
    <h3>Actions</h3>
    {meeting.actions.length ? <ul className="workspace-detail-list">{meeting.actions.map(action=><li key={action.id}>
      <strong>{action.title}</strong>
      <span>{action.owner || 'Responsable à préciser'} · {planningDate(action.due_date,'Échéance à préciser')}</span>
      {action.task_id ? <button type="button" className="button secondary sm" onClick={()=>onOpenTask(action.task_id!)} aria-label={`Voir la tâche · ${action.title}`}>Voir la tâche</button>
        : canEdit && <button type="button" className="button secondary sm" disabled={busy} aria-label={`Créer une tâche · ${action.title}`}
          onClick={()=>void save(()=>api.actionToTask(projectId,meetingId,action.id))}>Créer une tâche</button>}
    </li>)}</ul> : <p>Aucune action enregistrée.</p>}
    {canEdit && <form className="inline-form" aria-label="Ajouter une action au compte rendu"
      data-workspace-dirty={title.trim() || owner.trim() || dueDate ? 'true' : undefined} onSubmit={event=>{
        event.preventDefault();
        if (title.trim()) void save(async()=>{
          await api.addAction(projectId,meetingId,{title:title.trim(),owner:owner.trim(),due_date:dueDate});
          setTitle('');setOwner('');setDueDate('');
        });
      }}>
      <label>Nouvelle action<input className="input" required value={title} onChange={event=>setTitle(event.target.value)}/></label>
      <label>Responsable<input className="input" value={owner} onChange={event=>setOwner(event.target.value)}/></label>
      <label>Échéance<input className="input" type="date" value={dueDate} onChange={event=>setDueDate(event.target.value)}/></label>
      <button type="submit" className="button secondary" disabled={busy || !title.trim()}>Ajouter l’action</button>
    </form>}
    {error && <p role="alert">{error}</p>}
    <AsyncDownloadLink className="button secondary sm" download href={agentPath(`/api/v1/projects/${encodeURIComponent(projectId)}/meetings/${encodeURIComponent(meetingId)}/markdown`)}
      activityLabel="Préparation du compte rendu…">Exporter en Markdown</AsyncDownloadLink>
  </div>;
}
