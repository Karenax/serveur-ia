import {installPublicationLocksForTest} from '../test/publicationLocks';
import {afterEach, beforeEach, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {MeetingStudio} from './MeetingStudio';
import type {PortfolioRow} from '../lib/api';
import {meetingSessions, type MeetingSession, type SessionCapabilities} from '../lib/meetingSessions';
import type {NoteContent} from '../lib/projectNotes';

vi.mock('./NoteRichEditor',()=>({
  NoteRichEditor:({content,onChange}:{content:NoteContent;onChange:(content:NoteContent)=>void|boolean})=>
    <textarea aria-label="Texte des notes" value={content.blocks[0]?.type==='paragraph'?content.blocks[0].runs.map(run=>run.text).join(''):''}
      onChange={event=>onChange(note(event.target.value))}/>,
  NoteContentView:({content}:{content:NoteContent})=><p>{content.blocks[0]?.type==='paragraph'?content.blocks[0].runs.map(run=>run.text).join(''):''}</p>,
}));
vi.mock('./MeetingAudioPanel',()=>({MeetingAudioPanel:()=> <section aria-label="Parcours audio existant"/>}));

const note=(text:string):NoteContent=>({version:1,blocks:[{type:'paragraph',align:'left',runs:[{text,marks:[],href:null,color:null}]}]});
const row:MeetingSession={id:'sid',title:'Revue mécanique',kind:'note',project_id:'erp',brain_project_id:'brain',can_change_project:true,
  state:'created',revision:3,date:'2026-10-11',recording_id:null,note_id:'note',note_revision:4,note_version_id:'note-version',
  note:{id:'note',project_id:'erp',title:'Notes mécaniques',content:note('Réserve : 55 mm à confirmer'),revision:4,version_id:'note-version',
    attachment_ids:[],read_only:false,source_kind:null,updated_at:'2026-10-11',actor_id:'local'},
  tracks:[],total_bytes:0,duration_seconds:0,issues:[],created_at:'2026-10-11',updated_at:'2026-10-11'};
const capabilities:SessionCapabilities={enabled:true,capture:{durable:true,max_upload_mb:50,max_duration_minutes:120,tracks:['mic','system'],browser_permission_required:true},
  transcription:{batch_ready:false,live_ready:false,detail:''},notes:{staging:true,erp_projection:true}};
const project=(id:string,code:string,status='active'):PortfolioRow=>({id,code,title:`Projet ${code}`,status,client_name:'',
  jalon_en_cours:'—',jalon_echeance:'',avancement:0,raf:0,taches:'',en_retard:0,corrections:0,correction_label:'',
  initial_hours:0,consumed_hours:0,remaining_mode:'budget_balance',overrun_hours:0,unconfirmed:0,open_points:0,
  brain_project_id:'brain-'+id,brain_code:code});
const rows=[project('erp','ERP'),project('p2','P2'),project('old','OLD','archived')];

beforeEach(()=>{installPublicationLocksForTest();localStorage.clear();
  vi.spyOn(meetingSessions,'watchEvents').mockResolvedValue(undefined);
  vi.spyOn(meetingSessions,'get').mockResolvedValue(row);
  vi.spyOn(meetingSessions,'enhancements').mockResolvedValue({items:[]});});
afterEach(()=>{cleanup();vi.restoreAllMocks();});
function setup(value=row){vi.mocked(meetingSessions.get).mockResolvedValue(value);
  return render(<MeetingStudio sessionId="sid" rows={rows} capabilities={capabilities} onClose={vi.fn()} onOpenProject={vi.fn()}/>);}

it('change le projet depuis l’en-tête et exclut le projet courant et les archivés',async()=>{
  const changed={...row,project_id:'p2',revision:4,note:{...row.note!,project_id:'p2'}};
  const change=vi.spyOn(meetingSessions,'changeProject').mockResolvedValue(changed);
  setup();
  const trigger=await screen.findByRole('button',{name:'Changer de projet'});
  fireEvent.click(trigger);
  const select=screen.getByLabelText('Nouveau projet de la séance') as HTMLSelectElement;
  await waitFor(()=>expect(document.activeElement).toBe(select));
  expect(Array.from(select.options).map(option=>option.textContent)).toEqual(['À choisir','P2 — Projet P2']);
  fireEvent.change(select,{target:{value:'p2'}});
  fireEvent.click(screen.getByRole('button',{name:'Confirmer le changement'}));
  await waitFor(()=>expect(change).toHaveBeenCalledTimes(1));
  expect(change.mock.calls[0][1]).toMatchObject({project_id:'p2',expected_revision:3});
  await screen.findByText('Projet de la séance modifié.');
  await waitFor(()=>expect(document.activeElement).toBe(trigger));
});

it('conserve le choix et la saisie si le changement échoue',async()=>{
  vi.spyOn(meetingSessions,'changeProject').mockRejectedValue(new Error('Ce projet n’accepte plus de séance.'));
  setup();
  fireEvent.click(await screen.findByRole('button',{name:'Changer de projet'}));
  const select=screen.getByLabelText('Nouveau projet de la séance') as HTMLSelectElement;
  fireEvent.change(select,{target:{value:'p2'}});
  fireEvent.click(screen.getByRole('button',{name:'Confirmer le changement'}));
  await screen.findByText('Ce projet n’accepte plus de séance.');
  expect(select.value).toBe('p2');
});

it('masque le changement quand le serveur l’interdit en lecture seule',async()=>{
  setup({...row,can_change_project:false});
  await screen.findByLabelText('Texte des notes');
  expect(screen.queryByRole('button',{name:'Changer de projet'})).toBeNull();
  expect(screen.queryByLabelText('Nouveau projet de la séance')).toBeNull();
});

it('désactive le changement pendant la finalisation ou avec une note non enregistrée',async()=>{
  setup({...row,state:'finalizing'});
  const trigger=await screen.findByRole('button',{name:'Changer de projet'});
  expect((trigger as HTMLButtonElement).disabled).toBe(true);
  cleanup();
  setup();
  fireEvent.change(await screen.findByLabelText('Texte des notes'),{target:{value:'Correction non enregistrée'}});
  await waitFor(()=>expect((screen.getByRole('button',{name:'Changer de projet'}) as HTMLButtonElement).disabled).toBe(true));
});
