import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ProjectNotesPanel } from './ProjectNotesPanel';
import { NoteContentView, readNoteRuns } from './NoteRichEditor';
import { blankNote, boundVersionContent, NoteHttpError, noteDraftKey, notesApi, readNoteDraft, validNoteContent, writeNoteDraft,
  type NoteContent, type NoteDetail, type NoteDraft, type NoteResult, type NoteVersion } from '../lib/projectNotes';

const id='11111111-1111-4111-8111-111111111111',imageId='22222222-2222-4222-8222-222222222222';
const run=(text:string)=>({text,marks:[] as [],href:null,color:null});
const content:NoteContent={version:1,blocks:[{type:'paragraph',align:'left',runs:[run('Compte rendu initial')]}]};
const head:NoteDetail={id,project_id:'p1',title:'Réunion LED',revision:2,version_id:'v2',updated_at:'2026-10-07T10:00:00Z',actor_id:'local',content,attachment_ids:[],read_only:false,source_kind:null};
const result=(note:NoteDetail,command:string):NoteResult=>({note,command_id:command,command_revision:note.revision,replayed:false});
const draft=(values:Partial<NoteDraft>={}):NoteDraft=>({format:1,project_id:'p1',note_id:id,operator_id:'local',title:'Brouillon retrouvé',content:blankNote(),attachment_ids:[],expected_revision:2,pending:null,updated_at:'2026-10-07T11:00:00Z',...values});
beforeEach(()=>{
  localStorage.clear();
  vi.spyOn(notesApi,'list').mockResolvedValue({available:true,can_edit:true,operator_id:'local',items:[{...head,excerpt:'Compte rendu initial'}],total:1,offset:0,limit:30});
  vi.spyOn(notesApi,'read').mockResolvedValue(structuredClone(head));
  vi.spyOn(notesApi,'attachments').mockResolvedValue({items:[]});
  vi.spyOn(notesApi,'history').mockResolvedValue({items:[{id:'v1',revision:1,title:'Initiale',actor_id:null,created_at:head.updated_at,operation:'create'}],total:1,offset:0,limit:20});
  vi.spyOn(notesApi,'execute').mockImplementation(async(_,__,pending)=>result({...head,revision:3,
    ...(pending.kind!=='restore'?pending.payload:{title:'Restaurée',content:blankNote()})},pending.payload.command_id));
});
afterEach(()=>{cleanup();vi.restoreAllMocks();localStorage.clear();});
async function open(){fireEvent.click(await screen.findByRole('button',{name:/Réunion LED/}));return screen.findByLabelText('Titre de la note') as Promise<HTMLInputElement>;}
it('enregistre la couleur de fond et garde le même éditeur pendant la sauvegarde',async()=>{
  render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  fireEvent.click(screen.getByRole('button',{name:'Fond rose'}));
  title.focus();
  const editor=screen.getByRole('textbox',{name:'Texte du bloc 1'});
  await screen.findByText('Enregistrée · version 3',{}, {timeout:3000});
  expect(screen.getByLabelText('Titre de la note')).toBe(title);
  expect(screen.getByRole('textbox',{name:'Texte du bloc 1'})).toBe(editor);
  expect(document.activeElement).toBe(title);
  expect(vi.mocked(notesApi.list)).toHaveBeenCalledTimes(1);
  expect(screen.getByRole('button',{name:/Ouvrir la note Réunion LED/}).dataset.noteBackground).toBe('pink');
});

it('confirme la suppression avant de retirer la note sélectionnée',async()=>{
  const confirmation=vi.spyOn(window,'confirm').mockReturnValueOnce(false).mockReturnValue(true);
  const remove=vi.spyOn(notesApi,'remove').mockResolvedValue({deleted:true});
  render(<ProjectNotesPanel projectId="p1"/>);await open();
  const button=screen.getByRole('button',{name:'Supprimer la note'});
  fireEvent.click(button);expect(remove).not.toHaveBeenCalled();
  vi.mocked(notesApi.list).mockResolvedValue({available:true,can_edit:true,operator_id:'local',items:[],total:0,offset:0,limit:30});
  fireEvent.click(button);
  await waitFor(()=>expect(screen.queryByRole('button',{name:/Ouvrir la note Réunion LED/})).toBeNull());
  expect(remove).toHaveBeenCalledWith('p1',id,expect.objectContaining({expected_revision:2}),expect.any(AbortSignal));
  expect(confirmation).toHaveBeenCalledTimes(2);
});
it('bloque sauvegarde manuelle et automatique jusqu’à conversion Markdown valide',async()=>{
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();
  fireEvent.click(screen.getByRole('button',{name:'Éditer en Markdown'}));
  fireEvent.change(screen.getByLabelText('Texte Markdown'),{target:{value:'**Réserve non fermée'}});
  fireEvent.change(title,{target:{value:'Revue provisoire'}});
  expect(screen.getByRole('button',{name:'Enregistrer maintenant'})).toHaveProperty('disabled',true);
  // Wait past the real autosave debounce: the valid previous note must not be saved instead of the pending Markdown.
  await act(async()=>{await new Promise(resolve=>setTimeout(resolve,1350));});
  expect(notesApi.execute).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Texte Markdown'),{target:{value:'Ne pas approuver : **12 Nm** provisoires.'}});
  fireEvent.click(screen.getByRole('button',{name:'Valider et revenir à l’éditeur riche'}));
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));
  await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(1));
  expect(notesApi.execute).toHaveBeenCalledWith('p1',id,expect.objectContaining({kind:'save',payload:expect.objectContaining({
    title:'Revue provisoire',content:{version:1,blocks:[{type:'paragraph',align:'left',runs:[run('Ne pas approuver : '),
      {...run('12 Nm'),marks:['bold']},run(' provisoires.')]}]},
  })}),expect.any(AbortSignal));
});
it('crée une note avec une commande conservée avant l’envoi, puis actualise la liste',async()=>{
  vi.mocked(notesApi.execute).mockImplementation(async(_,__,pending)=>{
    expect(readNoteDraft('p1','new','local').draft?.pending).toEqual(pending);
    return result({...head,revision:1,title:'Nouvelle réunion'},pending.payload.command_id);
  });
  render(<ProjectNotesPanel projectId="p1"/>);fireEvent.click(await screen.findByRole('button',{name:'Nouvelle note'}));
  fireEvent.change(await screen.findByLabelText('Titre de la note'),{target:{value:'Nouvelle réunion'}});
  fireEvent.click(screen.getByRole('button',{name:'Créer la note'}));await screen.findByText('Enregistrée · version 2');
  expect(notesApi.execute).toHaveBeenCalledWith('p1','new',expect.objectContaining({kind:'create'}),expect.any(AbortSignal));
  await waitFor(()=>expect(notesApi.list).toHaveBeenCalledTimes(2));expect(localStorage.getItem(noteDraftKey('p1','new','local'))).toBeNull();
});
it('enregistre automatiquement après la pause et annonce la version confirmée',async()=>{
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'Décisions LED'}});
  expect(readNoteDraft('p1',id,'local').draft?.title).toBe('Décisions LED');
  await screen.findByText('Enregistrée · version 3',{}, {timeout:3000});
  expect(notesApi.execute).toHaveBeenCalledWith('p1',id,expect.objectContaining({kind:'save',payload:expect.objectContaining({title:'Décisions LED',expected_revision:2})}),expect.any(AbortSignal));
});
it('rattache une création rejouée à la note actuelle sans perdre la saisie devenue ancienne',async()=>{
  vi.mocked(notesApi.execute).mockImplementation(async(_,__,pending)=>({...result({...head,title:'Création modifiée ailleurs',revision:5},pending.payload.command_id),command_revision:1,replayed:true}));
  render(<ProjectNotesPanel projectId="p1"/>);fireEvent.click(await screen.findByRole('button',{name:'Nouvelle note'}));
  fireEvent.change(await screen.findByLabelText('Titre de la note'),{target:{value:'Ma création'}});fireEvent.click(screen.getByRole('button',{name:'Créer la note'}));
  await screen.findByText('Brouillon retrouvé sur cet appareil');expect(readNoteDraft('p1',id,'local').draft).toMatchObject({title:'Ma création',expected_revision:1,pending:null});
  expect(localStorage.getItem(noteDraftKey('p1','new','local'))).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Reprendre ce brouillon'}));
  expect(screen.getByRole('button',{name:'Enregistrer maintenant'}).matches(':disabled')).toBe(true);expect(notesApi.execute).toHaveBeenCalledTimes(1);
});
it('garde le même identifiant de création si la sauvegarde locale échoue après la réponse',async()=>{
  const original=Storage.prototype.setItem;let fail=false;
  vi.spyOn(Storage.prototype,'setItem').mockImplementation(function(this:Storage,key,value){if(fail&&key===noteDraftKey('p1',id,'local'))throw new DOMException('Quota','QuotaExceededError');original.call(this,key,value);});
  vi.mocked(notesApi.execute).mockImplementation(async(_,__,pending)=>{fail=true;return result({...head,revision:1,title:'Création'},pending.payload.command_id);});
  render(<ProjectNotesPanel projectId="p1"/>);fireEvent.click(await screen.findByRole('button',{name:'Nouvelle note'}));
  fireEvent.change(await screen.findByLabelText('Titre de la note'),{target:{value:'Création'}});fireEvent.click(screen.getByRole('button',{name:'Créer la note'}));
  await screen.findByText(/Brouillon non conservé/);const first=vi.mocked(notesApi.execute).mock.calls[0][2];
  expect(readNoteDraft('p1','new','local').draft?.pending).toEqual(first);fail=false;
  vi.mocked(notesApi.execute).mockImplementation(async(_,__,pending)=>result({...head,revision:1,title:'Création'},pending.payload.command_id));
  fireEvent.click(screen.getByRole('button',{name:'Reprendre l’enregistrement'}));await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(2));
  expect(vi.mocked(notesApi.execute).mock.calls[1][2]).toEqual(first);
});
it('conserve les nouvelles frappes pendant l’envoi puis les enregistre sur la révision confirmée',async()=>{
  let finish!:(value:NoteResult)=>void;
  vi.mocked(notesApi.execute).mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'Première saisie'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(1));
  fireEvent.change(title,{target:{value:'Saisie plus récente'}});const pending=vi.mocked(notesApi.execute).mock.calls[0][2];
  await act(async()=>{finish(result({...head,title:'Première saisie',revision:3},pending.payload.command_id));});
  expect(title.value).toBe('Saisie plus récente');expect(readNoteDraft('p1',id,'local').draft?.expected_revision).toBe(3);
  await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(2),{timeout:3000});
  expect(vi.mocked(notesApi.execute).mock.calls[1][2]).toMatchObject({payload:{title:'Saisie plus récente',expected_revision:3}});
});
it('reprend exactement la commande après une réponse perdue, y compris après rechargement',async()=>{
  vi.mocked(notesApi.execute).mockRejectedValueOnce(new TypeError('Connexion interrompue'));
  const view=render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'À conserver'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await screen.findByText('Connexion interrompue');
  const first=vi.mocked(notesApi.execute).mock.calls[0][2];view.unmount();render(<ProjectNotesPanel projectId="p1"/>);await open();
  fireEvent.click(screen.getByRole('button',{name:'Reprendre ce brouillon'}));fireEvent.click(screen.getByRole('button',{name:'Reprendre l’enregistrement'}));
  await screen.findByText('Enregistrée · version 3');expect(vi.mocked(notesApi.execute).mock.calls[1][2]).toEqual(first);
});
it('garde la saisie en conflit, compare sans l’écraser puis exige une reprise explicite',async()=>{
  vi.mocked(notesApi.execute).mockRejectedValueOnce(new NoteHttpError(409,'La note a changé'));
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'Version locale'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await screen.findByText('La note a changé');
  vi.mocked(notesApi.read).mockResolvedValue({...head,title:'Version collègue',revision:6});
  fireEvent.click(screen.getByRole('button',{name:'Comparer avec la version enregistrée'}));await screen.findByRole('region',{name:'Version enregistrée à comparer'});
  expect(title.value).toBe('Version locale');expect(notesApi.execute).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button',{name:'Reprendre ma saisie sur cette version'}));
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(2));
  expect(vi.mocked(notesApi.execute).mock.calls[1][2]).toMatchObject({payload:{title:'Version locale',expected_revision:6}});
});
it('ne confond pas un rejeu confirmé avec une version modifiée ensuite par un autre opérateur',async()=>{
  vi.mocked(notesApi.execute).mockImplementation(async(_,__,pending)=>({...result({...head,title:'Autre modification',revision:5},pending.payload.command_id),command_revision:3,replayed:true}));
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'Ma saisie'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await screen.findByText(/puis la note a été modifiée ailleurs/);
  expect(title.value).toBe('Ma saisie');expect(screen.getByRole('button',{name:'Enregistrer maintenant'}).matches(':disabled')).toBe(true);
  expect(readNoteDraft('p1',id,'local').draft?.title).toBe('Ma saisie');
});
it('ne lance aucune écriture lors de la découverte d’un brouillon ancien',async()=>{
  writeNoteDraft(draft({expected_revision:1}));render(<ProjectNotesPanel projectId="p1"/>);await open();
  expect(screen.getByText('Brouillon retrouvé sur cet appareil')).toBeTruthy();expect(notesApi.execute).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Reprendre ce brouillon'}));
  expect((screen.getByLabelText('Titre de la note') as HTMLInputElement).value).toBe('Brouillon retrouvé');
  expect(screen.getByRole('button',{name:'Enregistrer maintenant'}).matches(':disabled')).toBe(true);
});
it('refuse un brouillon altéré sans modifier les octets conservés',async()=>{
  const key=noteDraftKey('p1',id,'local');localStorage.setItem(key,'<script>ancien brouillon</script>');
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();await screen.findByText(/Le brouillon local ne peut pas être lu/);
  expect(title.readOnly).toBe(true);expect(localStorage.getItem(key)).toBe('<script>ancien brouillon</script>');expect(notesApi.execute).not.toHaveBeenCalled();
});
it('signale le quota local et ne transmet pas une commande non conservée',async()=>{
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new DOMException('Quota','QuotaExceededError');});
  fireEvent.change(title,{target:{value:'Texte à exporter'}});await screen.findByText(/Brouillon non conservé/);
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));expect(notesApi.execute).not.toHaveBeenCalled();expect(title.value).toBe('Texte à exporter');
});
it('conserve le brouillon quand la vue est masquée, sans enregistrement automatique en arrière-plan',async()=>{
  const view=render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'En cours'}});
  view.rerender(<ProjectNotesPanel projectId="p1" active={false}/>);
  await new Promise(resolve=>setTimeout(resolve,1400));expect(notesApi.execute).not.toHaveBeenCalled();expect(readNoteDraft('p1',id,'local').draft?.title).toBe('En cours');
});
it('ignore la réponse tardive du projet précédent et conserve ses commandes pour une reprise',async()=>{
  let finish!:(value:NoteResult)=>void;vi.mocked(notesApi.execute).mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  const view=render(<ProjectNotesPanel projectId="p1"/>);const title=await open();fireEvent.change(title,{target:{value:'Projet 1'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(1));
  const call=vi.mocked(notesApi.execute).mock.calls[0];vi.mocked(notesApi.list).mockResolvedValue({available:true,can_edit:true,operator_id:'local',items:[],total:0,limit:30,offset:0});
  view.rerender(<ProjectNotesPanel projectId="p2"/>);expect(call[3]?.aborted).toBe(true);
  await act(async()=>finish(result({...head,title:'Projet 1',revision:3},call[2].payload.command_id)));
  expect(screen.queryByLabelText('Titre de la note')).toBeNull();expect(readNoteDraft('p1',id,'local').draft?.pending).toEqual(call[2]);expect(readNoteDraft('p2',id,'local').draft).toBeNull();
});
it('réserve les modifications aux éditeurs et garde l’historique accessible aux lecteurs',async()=>{
  vi.mocked(notesApi.list).mockResolvedValue({available:true,can_edit:false,operator_id:'reader',items:[{...head,excerpt:''}],total:1,offset:0,limit:30});
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();expect(title.readOnly).toBe(true);expect(screen.queryByRole('button',{name:'Nouvelle note'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Enregistrer maintenant'})).toBeNull();fireEvent.click(screen.getByRole('button',{name:'Historique de la note'}));
  await screen.findByText('Version 1 · Initiale');expect(notesApi.execute).not.toHaveBeenCalled();
});
it('ne rend pas un Office importé modifiable',async()=>{
  vi.mocked(notesApi.read).mockResolvedValue({...head,read_only:true,source_kind:'external_office'});
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();expect(title.readOnly).toBe(true);expect(screen.queryByRole('button',{name:'Enregistrer maintenant'})).toBeNull();
  expect(screen.getByText(/Document Office en consultation/)).toBeTruthy();
});
it('consulte une version avec ses images remappées et restaure avec une nouvelle commande',async()=>{
  const oldId='33333333-3333-4333-8333-333333333333';
  const version:NoteVersion={id:'v1',revision:1,title:'Historique',actor_id:null,created_at:head.updated_at,operation:'create',project_id:'p1',note_id:id,
    value:{title:'Historique',content:{version:1,blocks:[{type:'image',attachment_id:oldId,caption:'Image historique'}]}},attachment_bindings:{[oldId]:imageId}};
  vi.spyOn(notesApi,'version').mockResolvedValue(version);
  render(<ProjectNotesPanel projectId="p1"/>);await open();fireEvent.click(screen.getByRole('button',{name:'Historique de la note'}));
  fireEvent.click(await screen.findByRole('button',{name:'Consulter la version 1'}));const preview=await screen.findByRole('region',{name:'Aperçu de la version historique'});
  expect(within(preview).getByRole('img',{name:'Image historique'}).getAttribute('src')).toContain(imageId);
  fireEvent.click(within(preview).getByRole('button',{name:'Restaurer cette version'}));await screen.findByText('Enregistrée · version 3');
  expect(notesApi.execute).toHaveBeenCalledWith('p1',id,expect.objectContaining({kind:'restore',payload:expect.objectContaining({version_id:'v1',expected_revision:2})}),expect.any(AbortSignal));
  expect(version.value.content.blocks[0]).toMatchObject({attachment_id:oldId});
});
it('garde listes, cases et cellules éditables sans convertir le contenu en texte brut',async()=>{
  vi.mocked(notesApi.read).mockResolvedValue({...head,content:{version:1,blocks:[
    {type:'list',kind:'checklist',items:[{runs:[run('Action')],checked:false,indent:2}]},
    {type:'table',header:true,rows:[[[run('Jalon')],[run('Date')]],[[run('Revue')],[run('Demain')]]]},
  ]}});
  render(<ProjectNotesPanel projectId="p1"/>);await open();fireEvent.click(screen.getByLabelText('Case 1 du bloc 1'));
  const cell=screen.getByRole('textbox',{name:'Ligne 2, colonne 2 du bloc 2'});cell.textContent='Vendredi';fireEvent.input(cell);
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer maintenant'}));await screen.findByText('Enregistrée · version 3');
  expect(vi.mocked(notesApi.execute).mock.calls[0][2]).toMatchObject({payload:{content:{blocks:[
    {type:'list',items:[{checked:true,indent:2}]},{type:'table',header:true,rows:[expect.anything(),[expect.anything(),[{text:'Vendredi'}]]]},
  ]}}});
});
it('ne rend pas les liens exécutables et ignore script/image lors de la lecture du DOM',()=>{
  const element=document.createElement('div');element.innerHTML='<strong>Test</strong><script>code</script><a href="javascript:alert(1)">Lien</a><img src="https://remote.test/pixel">';
  const runs=readNoteRuns(element);expect(runs.map(r=>r.text).join('')).toBe('TestLien');expect(runs[0].marks).toEqual(['bold']);expect(runs[1].href).toBeNull();
  render(<NoteContentView content={{version:1,blocks:[{type:'paragraph',align:'left',runs:[{...run('Lien'),href:'javascript:alert(1)'}]}]}} projectId="p1" noteId={id}/>);
  expect(screen.queryByRole('link')).toBeNull();
});
it('valide les brouillons fermés et isole projets et opérateurs sans effacer les captures invalides',()=>{
  writeNoteDraft(draft());expect(readNoteDraft('p1',id,'reader').draft).toBeNull();expect(readNoteDraft('p2',id,'local').draft).toBeNull();
  expect(validNoteContent({version:true,blocks:[]})).toBe(false);
  expect(validNoteContent({version:1,blocks:[{type:'html',html:'<script>'}]})).toBe(false);
  const invalid={...draft(),pending:{kind:'save',payload:{command_id:crypto.randomUUID(),expected_revision:true,title:'Texte',content:blankNote(),attachment_ids:[]}}};
  const key=noteDraftKey('p1',id,'local');localStorage.setItem(key,JSON.stringify(invalid));expect(readNoteDraft('p1',id,'local').error).toBeTruthy();expect(localStorage.getItem(key)).toBe(JSON.stringify(invalid));
  expect(()=>boundVersionContent({value:{content:{version:1,blocks:[{type:'image',attachment_id:imageId,caption:''}]}},attachment_bindings:{}} as NoteVersion)).toThrow('liaison');
});


type NativeRecord={text:string;revision:string};
function nativeDraftFixture(){
  document.body.dataset.kiaraLocalNoteText='true';
  const documents=new Map<string,NativeRecord>();
  let next=0;
  let delay:Promise<void>|undefined;
  let fail=false,failRead=false;
  const attempts:{kind:string;value:Record<string,unknown>}[]=[];
  vi.stubGlobal('fetch',vi.fn(async (input:RequestInfo|URL,init:RequestInit={})=>{
    const route=new URL(String(input),'http://127.0.0.1:49130');
    expect(route.pathname).toBe('/client/project-note-text');
    const kind=route.searchParams.get('kind')||'';
    const target=String(route.searchParams.get('note'))+':'+kind;
    const current=documents.get(target);
    if(init.method==='GET'){
      if(failRead)return Response.json({detail:'Protection indisponible pour la recette.'},{status:503});
      return current?new Response(current.text,{headers:{ETag:'"'+current.revision+'"'}}):new Response('{}',{status:404});
    }
    const value=JSON.parse(String(init.body));
    attempts.push({kind,value});
    if(delay)await delay;
    if(fail)return Response.json({detail:'Protection indisponible pour la recette.'},{status:503});
    const headers=new Headers(init.headers);
    if((current?headers.get('If-Match'):headers.get('If-None-Match'))!==(current?'"'+current.revision+'"':'*'))
      return Response.json({detail:'Brouillon modifié, resynchronisez la version locale.'},{status:409});
    const revision=(++next).toString(16).padStart(32,'0');
    documents.set(target,{text:String(init.body),revision});
    return Response.json({revision});
  }));
  return {documents,attempts,delay(value?:Promise<void>){delay=value;},fail(value:boolean){fail=value;},failRead(value:boolean){failRead=value;}};
}
afterEach(()=>{delete document.body.dataset.kiaraLocalNoteText;vi.unstubAllGlobals();});

it('attend la commande DPAPI et la frappe en file avant de transmettre ou fermer',async()=>{
  const native=nativeDraftFixture();
  let unlock!:()=>void;
  native.delay(new Promise(resolve=>{unlock=resolve;}));
  let finish!:(value:NoteResult)=>void;
  vi.mocked(notesApi.execute).mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  fireEvent.change(title,{target:{value:'Texte local protégé'}});
  const saveButton=screen.getByRole('button',{name:'Enregistrer maintenant'});
  await waitFor(()=>expect(saveButton).toHaveProperty('disabled',false));
  fireEvent.click(saveButton);
  await waitFor(()=>expect(native.attempts).toHaveLength(1));
  expect(vi.mocked(notesApi.execute)).toHaveBeenCalledTimes(0);
  let closed=false;
  const prepare=(window as Window&{kiaraPrepareClose?:()=>Promise<void>}).kiaraPrepareClose;
  expect(prepare).toBeDefined();
  const close=prepare!().then(()=>{closed=true;});
  expect(closed).toBe(false);
  await act(async()=>{unlock();await close;});
  await waitFor(()=>expect(notesApi.execute).toHaveBeenCalledTimes(1));
  const command=vi.mocked(notesApi.execute).mock.calls[0][2];
  expect(vi.mocked(notesApi.execute).mock.calls[0][4]).toBe('local');
  expect(JSON.parse(native.documents.get(id+':note')!.text).pending).toEqual(command);
  expect(localStorage.getItem(noteDraftKey('p1',id,'local'))).toBeNull();
  await act(async()=>finish(result({...head,title:'Texte local protégé',revision:3},command.payload.command_id)));
});

it('signale une panne DPAPI, conserve la frappe et permet de réessayer la sauvegarde locale',async()=>{
  const native=nativeDraftFixture();
  native.fail(true);
  render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  fireEvent.change(title,{target:{value:'Saisie à conserver'}});
  await screen.findByText(/Protection indisponible/);
  expect(title.value).toBe('Saisie à conserver');
  expect(notesApi.execute).not.toHaveBeenCalled();
  const errorClose=(window as Window&{kiaraPrepareClose?:()=>Promise<void>}).kiaraPrepareClose;
  await expect(errorClose!()).rejects.toThrow('Protection indisponible');
  native.fail(false);
  fireEvent.click(screen.getByRole('button',{name:'Réessayer la sauvegarde locale'}));
  await waitFor(()=>expect(native.documents.has(id+':note')).toBe(true));
  expect(title.value).toBe('Saisie à conserver');
  expect(localStorage.getItem(noteDraftKey('p1',id,'local'))).toBeNull();
});

it('attend les écritures Markdown et riche et conserve la version appliquée sous DPAPI',async()=>{
  const native=nativeDraftFixture();
  let unlock!:()=>void;
  native.delay(new Promise(resolve=>{unlock=resolve;}));
  render(<ProjectNotesPanel projectId="p1"/>);await open();
  const markdownButton=screen.getByRole('button',{name:'Éditer en Markdown'});
  await waitFor(()=>expect(markdownButton).toHaveProperty('disabled',false));
  fireEvent.click(markdownButton);
  const field=await screen.findByLabelText('Texte Markdown');
  fireEvent.change(field,{target:{value:'Décision **locale**.'}});
  fireEvent.click(screen.getByRole('button',{name:'Valider et revenir à l’éditeur riche'}));
  expect(screen.getByLabelText('Texte Markdown')).toBe(field);
  expect(notesApi.execute).not.toHaveBeenCalled();
  await act(async()=>unlock());
  await waitFor(()=>expect(screen.queryByLabelText('Texte Markdown')).toBeNull());
  const note=JSON.parse(native.documents.get(id+':note')!.text);
  const markdown=JSON.parse(native.documents.get(id+':markdown')!.text);
  expect(note.content.blocks[0].runs.map((part:{text:string})=>part.text).join('')).toBe('Décision locale.');
  expect(markdown.text).toBe('Décision **locale**.');
  expect(markdown.kiaraWindowsDraft.closed).toBe(true);
});

it('repart de la version historique, permet de reprendre la copie protégée et ne purge pas le navigateur',async()=>{
  const native=nativeDraftFixture();
  const scope={format:1,project_id:'p1',note_id:id,operator_id:'local',content:blankNote(),attachment_ids:[],
    expected_revision:2,pending:null,updated_at:head.updated_at};
  const key=noteDraftKey('p1',id,'local');
  const historic=JSON.stringify({...scope,title:'Historique prioritaire'});
  localStorage.setItem(key,historic);
  native.documents.set(id+':note',{text:JSON.stringify({...scope,title:'Brouillon protégé distinct'}),revision:'a'.repeat(32)});
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();
  await screen.findByText('Historique prioritaire',{exact:false});
  fireEvent.click(screen.getByRole('button',{name:'Reprendre le brouillon protégé'}));
  await waitFor(()=>expect(title.value).toBe('Brouillon protégé distinct'));
  await waitFor(()=>expect(JSON.parse(native.documents.get(id+':note')!.text).kiaraWindowsDraft.history).toMatch(/^[a-f0-9]{64}$/));
  expect(localStorage.getItem(key)).toBe(historic);
});


it('reprend la même commande Windows après une réponse réseau perdue',async()=>{
  const native=nativeDraftFixture();
  vi.mocked(notesApi.execute).mockRejectedValueOnce(new TypeError('Connexion interrompue'));
  const view=render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  fireEvent.change(title,{target:{value:'Commande après coupure'}});
  const saveButton=screen.getByRole('button',{name:'Enregistrer maintenant'});
  await waitFor(()=>expect(saveButton).toHaveProperty('disabled',false));
  fireEvent.click(saveButton);
  await screen.findByText('Connexion interrompue');
  const first=vi.mocked(notesApi.execute).mock.calls[0][2];
  expect(JSON.parse(native.documents.get(id+':note')!.text).pending).toEqual(first);
  view.unmount();
  render(<ProjectNotesPanel projectId="p1"/>);await open();
  fireEvent.click(await screen.findByRole('button',{name:'Reprendre ce brouillon'}));
  fireEvent.click(screen.getByRole('button',{name:'Reprendre l’enregistrement'}));
  await waitFor(()=>expect(vi.mocked(notesApi.execute).mock.calls[1][2]).toEqual(first));
});

it('relit un brouillon Windows en lecture seule et conserve le texte sans l’écrire',async()=>{
  const native=nativeDraftFixture();
  vi.mocked(notesApi.list).mockImplementation(async()=>({available:true,can_edit:false,operator_id:'local',items:[{...head,excerpt:'Compte rendu initial'}],total:1,offset:0,limit:30}));
  const recovery={format:1,project_id:'p1',note_id:id,operator_id:'local',title:'Brouillon en lecture',
    content:blankNote(),attachment_ids:[],expected_revision:2,pending:null,updated_at:head.updated_at};
  native.documents.set(id+':note',{text:JSON.stringify(recovery),revision:'a'.repeat(32)});
  render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  fireEvent.click(await screen.findByRole('button',{name:'Reprendre ce brouillon'}));
  expect(title.value).toBe(recovery.title);
  expect(title.readOnly).toBe(true);
  expect(native.attempts).toHaveLength(0);
  expect(notesApi.execute).not.toHaveBeenCalled();
});

it('garde la frappe et le fichier de l’autre fenêtre après un conflit de révision locale',async()=>{
  const native=nativeDraftFixture();
  render(<ProjectNotesPanel projectId="p1"/>);
  const title=await open();
  const newer='{"title":"Copie d’une autre fenêtre"}';
  native.documents.set(id+':note',{text:newer,revision:'a'.repeat(32)});
  fireEvent.change(title,{target:{value:'Mon texte reste visible'}});
  await screen.findByText(/resynchronisez la version locale/);
  expect(title.value).toBe('Mon texte reste visible');
  expect(native.documents.get(id+':note')!.text).toBe(newer);
  expect(notesApi.execute).not.toHaveBeenCalled();
});


it('relit l’entrée historique quand le lecteur DPAPI signale une panne technique',async()=>{
  const native=nativeDraftFixture();
  native.failRead(true);
  const scope={format:1,project_id:'p1',note_id:id,operator_id:'local',content:blankNote(),attachment_ids:[],
    expected_revision:2,pending:null,updated_at:head.updated_at};
  const key=noteDraftKey('p1',id,'local');
  const historic=JSON.stringify({...scope,title:'Brouillon historique récupérable'});
  localStorage.setItem(key,historic);
  render(<ProjectNotesPanel projectId="p1"/>);const title=await open();
  expect(await screen.findByText(/entrée historique est disponible/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Reprendre ce brouillon'}));
  expect(title.value).toBe('Brouillon historique récupérable');
  expect(localStorage.getItem(key)).toBe(historic);
});
