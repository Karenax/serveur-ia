import {installPublicationLocksForTest} from '../test/publicationLocks';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {act,cleanup,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {MeetingStudio} from './MeetingStudio';
import {meetingSessions,type MeetingSession,type SessionCapabilities} from '../lib/meetingSessions';
import {markdownDraftKey} from '../lib/noteMarkdown';
import type {NoteContent} from '../lib/projectNotes';

vi.mock('./MeetingAudioPanel',()=>({MeetingAudioPanel:()=>null}));
const note=(text:string):NoteContent=>({version:1,blocks:[{type:'paragraph',align:'left',runs:[{text,marks:[],href:null,color:null}]}]});
const a:MeetingSession={id:'markdown-a',title:'Séance A',kind:'note',project_id:'erp',brain_project_id:'brain',state:'created',revision:3,
  date:'2026-10-11',recording_id:null,note_id:'note-a',note_revision:4,note_version_id:'v4',
  note:{id:'note-a',project_id:'erp',title:'Note A',content:note('Puissance non validée.'),revision:4,version_id:'v4',attachment_ids:[],
    read_only:false,source_kind:null,updated_at:'2026-10-11',actor_id:'local'},tracks:[],total_bytes:0,duration_seconds:0,issues:[],created_at:'2026-10-11',updated_at:'2026-10-11'};
const b:MeetingSession={...a,id:'markdown-b',title:'Séance B',note_id:'note-b',note:{...a.note!,id:'note-b',title:'Note B',content:note('Cote B à confirmer.')}};
const capabilities:SessionCapabilities={enabled:true,capture:{durable:true,max_upload_mb:50,max_duration_minutes:120,tracks:['mic','system'],browser_permission_required:true},
  transcription:{batch_ready:false,live_ready:false,detail:'Essai fictif sans audio'},notes:{staging:true,erp_projection:true},assistant:{ready:true}};
beforeEach(()=>{installPublicationLocksForTest();localStorage.clear();vi.spyOn(meetingSessions,'watchEvents').mockResolvedValue(undefined);vi.spyOn(meetingSessions,'get').mockImplementation(async id=>id===a.id?a:b);
  vi.spyOn(meetingSessions,'askHistory').mockResolvedValue({items:[]});vi.spyOn(meetingSessions,'enhancements').mockResolvedValue({items:[]});vi.spyOn(meetingSessions,'liveAnswers').mockResolvedValue({items:[]});});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

Object.defineProperty(HTMLDialogElement.prototype,'showModal',{configurable:true,writable:true,value:function(this:HTMLDialogElement){
  this.setAttribute('open','');
}});
Object.defineProperty(HTMLDialogElement.prototype,'close',{configurable:true,writable:true,value:function(this:HTMLDialogElement){
  this.removeAttribute('open');
}});

it('conserve le vrai brouillon Markdown invalide par séance puis convertit explicitement avant sauvegarde canonique',async()=>{
  const converted=note('Puissance 250 W non validée.');
  const save=vi.spyOn(meetingSessions,'saveNote').mockResolvedValue({...a,revision:4,note_revision:5,note_version_id:'v5',note:{...a.note!,revision:5,version_id:'v5',content:converted}});
  const props={rows:[],capabilities,onClose:vi.fn(),onOpenProject:vi.fn()};
  const view=render(<MeetingStudio key={a.id} sessionId={a.id} {...props}/>);
  await screen.findByRole('textbox',{name:'Texte du bloc 1'});fireEvent.click(screen.getByRole('button',{name:'Éditer en Markdown'}));
  fireEvent.change(screen.getByLabelText('Texte Markdown'),{target:{value:'**Puissance 250 W non validée.'}});
  await screen.findByText('Brouillon Markdown invalide : corrigez-le et appliquez-le avant d’enregistrer, d’améliorer ou de publier la note.');
  expect(screen.getByRole('button',{name:'Valider et revenir à l’éditeur riche'})).toHaveProperty('disabled',true);
  expect(screen.getByRole('button',{name:'Enregistrer la note'})).toHaveProperty('disabled',true);
  fireEvent.click(screen.getByRole('button',{name:'Notes enrichies'}));
  expect(screen.getByRole('button',{name:'Améliorer les notes'})).toHaveProperty('disabled',true);
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer la note'}));expect(save).not.toHaveBeenCalled();
  view.rerender(<MeetingStudio key={b.id} sessionId={b.id} {...props}/>);await screen.findByRole('textbox',{name:'Texte du bloc 1'});
  expect(screen.getByRole('textbox',{name:'Texte du bloc 1'}).textContent).toBe('Cote B à confirmer.');
  view.rerender(<MeetingStudio key={a.id} sessionId={a.id} {...props}/>);
  await screen.findByDisplayValue('**Puissance 250 W non validée.');
  expect(JSON.parse(localStorage.getItem(markdownDraftKey(a.id))!).text).toBe('**Puissance 250 W non validée.');
  fireEvent.change(screen.getByLabelText('Texte Markdown'),{target:{value:'Puissance 250 W non validée.'}});
  expect(screen.getByRole('button',{name:'Enregistrer la note'})).toHaveProperty('disabled',true);
  fireEvent.click(screen.getByRole('button',{name:'Valider et revenir à l’éditeur riche'}));
  expect(screen.getByRole('textbox',{name:'Texte du bloc 1'}).textContent).toBe('Puissance 250 W non validée.');
  expect(localStorage.getItem(markdownDraftKey(a.id))).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer la note'}));
  await waitFor(()=>expect(save).toHaveBeenCalledWith(a.id,expect.objectContaining({content:converted,expected_note_revision:4,expected_note_version_id:'v4'})));
  await screen.findByText('Note enregistrée · version 5');
  expect(localStorage.getItem('agent.meeting-note.v1.'+a.id)).toBeNull();
});


function nativeMeetingFixture(legacyOwner:boolean){
  document.body.dataset.kiaraLocalMeetingNoteText='true';
  const stored=new Map<string,{text:string;revision:string}>();
  let version=0,delay:Promise<void>|undefined;
  const attempts:string[]=[];
  vi.stubGlobal('fetch',vi.fn(async (input:RequestInfo|URL,init:RequestInit={})=>{
    const route=new URL(String(input),'http://127.0.0.1:49130');
    if(route.pathname==='/client/meeting-note-context'){
      return Response.json({session_id:route.searchParams.get('session'),project_id:'erp',
        operator_id:'operator-atteste',legacy_owner:legacyOwner,can_edit:true});
    }
    if(route.pathname!=='/client/meeting-note-text')return new Response('{}',{status:404});
    expect(route.searchParams.get('operator')).toBe('operator-atteste');
    expect(route.searchParams.get('project')).toBe('personal');
    const kind=route.searchParams.get('kind')||'';
    const current=stored.get(kind);
    if(init.method==='GET'){
      return current?new Response(current.text,{headers:{ETag:'"'+current.revision+'"'}}):new Response('{}',{status:404});
    }
    attempts.push(kind);
    if(delay)await delay;
    const revision=(++version).toString(16).padStart(32,'0');
    stored.set(kind,{text:String(init.body),revision});
    return Response.json({revision});
  }));
  return {stored,attempts,delay(value?:Promise<void>){delay=value;}};
}
afterEach(()=>{delete document.body.dataset.kiaraLocalMeetingNoteText;vi.unstubAllGlobals();});

it('attend la confirmation DPAPI avant de transmettre les révisions de séance et de note',async()=>{
  const native=nativeMeetingFixture(false);
  const old=JSON.stringify({session_id:a.id,title:'Historique non attesté',content:note('Historique'),revision:3});
  localStorage.setItem('agent.meeting-note.v1.'+a.id,old);
  localStorage.setItem(markdownDraftKey(a.id),JSON.stringify({format:1,text:'Markdown non attesté',base:a.note!.content}));
  let release!:()=>void;
  native.delay(new Promise(resolve=>{release=resolve;}));
  const save=vi.spyOn(meetingSessions,'saveNote').mockResolvedValue({...a,revision:4,note_revision:5,note_version_id:'v5',
    note:{...a.note!,title:'Note locale de recette',revision:5,version_id:'v5'}});
  render(<MeetingStudio sessionId={a.id} rows={[]} capabilities={capabilities} onClose={vi.fn()} onOpenProject={vi.fn()}/>);
  await screen.findByRole('textbox',{name:'Texte du bloc 1'});
  expect(screen.queryByRole('button',{name:/historique du profil/})).toBeNull();
  const title=screen.getByRole('textbox',{name:'Titre de la note'});
  expect(title).toHaveProperty('value','Note A');
  fireEvent.change(title,{target:{value:'Note locale de recette'}});
  const button=screen.getByRole('button',{name:'Enregistrer la note'});
  await waitFor(()=>expect(button).toHaveProperty('disabled',false));
  fireEvent.click(button);
  await waitFor(()=>expect(native.attempts).toHaveLength(1));
  expect(save).not.toHaveBeenCalled();
  await act(async()=>release());
  await waitFor(()=>expect(save).toHaveBeenCalledWith(a.id,expect.objectContaining({expected_revision:3,
    expected_note_revision:4,expected_note_version_id:'v4'}),undefined,'operator-atteste'));
  await screen.findByText('Note enregistrée · version 5');
  expect(JSON.parse(native.stored.get('meeting-note')!.text)).toMatchObject({revision:4,note_version_id:'v5',
    command:null,kiaraWindowsDraft:{closed:true}});
  expect(localStorage.getItem('agent.meeting-note.v1.'+a.id)).toBe(old);
});

it('reprend le Markdown ancien après choix du propriétaire et conserve ses octets en parallèle de la note',async()=>{
  const native=nativeMeetingFixture(true);
  const key=markdownDraftKey(a.id);
  const old=JSON.stringify({format:1,text:'Puissance confirmée après relecture.',base:a.note!.content});
  localStorage.setItem(key,old);
  render(<MeetingStudio sessionId={a.id} rows={[]} capabilities={capabilities} onClose={vi.fn()} onOpenProject={vi.fn()}/>);
  await screen.findByRole('textbox',{name:'Texte du bloc 1'});
  expect(screen.queryByLabelText('Texte Markdown')).toBeNull();
  fireEvent.click(await screen.findByRole('button',{name:'Reprendre le Markdown historique du profil'}));
  const confirmation=await screen.findByRole('dialog',{name:'Reprendre le brouillon'});
  fireEvent.click(within(confirmation).getByRole('button',{name:'Reprendre'}));
  expect(await screen.findByLabelText('Texte Markdown')).toHaveProperty('value','Puissance confirmée après relecture.');
  fireEvent.click(screen.getByRole('button',{name:'Valider et revenir à l’éditeur riche'}));
  await waitFor(()=>expect(screen.queryByLabelText('Texte Markdown')).toBeNull());
  expect(screen.getByRole('textbox',{name:'Texte du bloc 1'}).textContent).toBe('Puissance confirmée après relecture.');
  expect(native.stored.has('meeting-note')).toBe(true);
  expect(JSON.parse(native.stored.get('meeting-markdown')!.text).kiaraWindowsDraft.closed).toBe(true);
  expect(localStorage.getItem(key)).toBe(old);
});


it.each([
  ['note','Reprendre le brouillon historique du profil'],
  ['Markdown','Reprendre le Markdown historique du profil'],
])('attend la décision explicite avant de reprendre le brouillon historique de %s',async(kind,label)=>{
  const native=nativeMeetingFixture(true);
  const oldTitle='Titre historique de recette';
  const oldText='Texte historique de recette.';
  const noteKey='agent.meeting-note.v1.'+a.id;
  const markdownKey=markdownDraftKey(a.id);
  const oldNote=JSON.stringify({session_id:a.id,title:oldTitle,content:note(oldText),revision:3,note_version_id:'v4',command:null});
  const oldMarkdown=JSON.stringify({format:1,text:oldText,base:a.note!.content});
  localStorage.setItem(noteKey,oldNote);
  localStorage.setItem(markdownKey,oldMarkdown);
  const nativeConfirm=vi.spyOn(window,'confirm').mockImplementation(()=>
    Promise.resolve(true) as unknown as boolean);
  render(<MeetingStudio sessionId={a.id} rows={[]} capabilities={capabilities} onClose={vi.fn()} onOpenProject={vi.fn()}/>);
  const button=await screen.findByRole('button',{name:label});
  const title=screen.getByRole('textbox',{name:'Titre de la note'});
  const expectUnchanged=()=>{
    expect(title).toHaveProperty('value','Note A');
    expect(screen.queryByLabelText('Texte Markdown')).toBeNull();
    expect(native.attempts).toEqual([]);
  };

  fireEvent.click(button);
  let confirmation=await screen.findByRole('dialog',{name:'Reprendre le brouillon'});
  expect(confirmation.textContent).toContain('ne contient pas d’identité d’auteur');
  expectUnchanged();
  fireEvent.click(within(confirmation).getByRole('button',{name:'Annuler'}));
  await waitFor(()=>expect(screen.queryByRole('dialog')).toBeNull());
  expectUnchanged();

  fireEvent.click(button);
  confirmation=await screen.findByRole('dialog',{name:'Reprendre le brouillon'});
  fireEvent.click(within(confirmation).getByRole('button',{name:'Reprendre'}));
  if(kind==='note')await waitFor(()=>expect(title).toHaveProperty('value',oldTitle));
  else expect(await screen.findByLabelText('Texte Markdown')).toHaveProperty('value',oldText);
  expect(nativeConfirm).not.toHaveBeenCalled();
  expect(localStorage.getItem(noteKey)).toBe(oldNote);
  expect(localStorage.getItem(markdownKey)).toBe(oldMarkdown);
});
