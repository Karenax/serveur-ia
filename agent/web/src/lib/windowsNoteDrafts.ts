import {markdownDraftKey} from './noteMarkdown';
import {NoteHttpError,noteDraftKey} from './projectNotes';

export type WindowsDraftKind='note'|'markdown'|'meeting-note'|'meeting-markdown';
export type WindowsDraftScope={projectId:string;noteId:string;operatorId:string};
export type ProtectedWindowsDraft={text:string;revision:string};
export type RecoveredWindowsDraft=({source:'historical';text:string}|({source:'dpapi'}&ProtectedWindowsDraft));

export function windowsNoteDraftsAvailable():boolean{
  return window.location.protocol==='http:'&&document.body?.dataset.kiaraLocalNoteText==='true';
}

export type WindowsMeetingDraftContext={session_id:string;operator_id:string;project_id:string|null;legacy_owner:boolean;can_edit:boolean};
export function windowsMeetingDraftsAvailable():boolean{
  return window.location.protocol==='http:'&&document.body?.dataset.kiaraLocalMeetingNoteText==='true';
}
export async function readWindowsMeetingDraftContext(sessionId:string,signal?:AbortSignal):Promise<WindowsMeetingDraftContext>{
  const response=await fetch('/client/meeting-note-context?'+new URLSearchParams({session:sessionId}),{
    headers:{'X-Kiara-Meeting-Note-Text':'1'},credentials:'same-origin',cache:'no-store',signal,
  });
  const result=await response.json();
  if(!response.ok)throw new NoteHttpError(response.status,result.detail||'Impossible de vérifier le brouillon de cette séance.');
  if(result.session_id!==sessionId||typeof result.operator_id!=='string'||!result.operator_id||
      !(result.project_id===null||typeof result.project_id==='string')||typeof result.legacy_owner!=='boolean'||typeof result.can_edit!=='boolean')
    throw new Error('Contexte local de la séance invalide.');
  return result;
}

export function historicalWindowsDraftKey(scope:WindowsDraftScope,kind:WindowsDraftKind){
  const {projectId,noteId,operatorId}=scope;
  return kind==='note'?noteDraftKey(projectId,noteId,operatorId):markdownDraftKey(JSON.stringify([projectId,noteId,operatorId]));
}

async function nativeRequest(scope:WindowsDraftScope,kind:WindowsDraftKind,method:'GET'|'PUT',signal?:AbortSignal,body?:string,revision?:string|null){
  const meeting=kind==='meeting-note'||kind==='meeting-markdown';
  if(!(meeting?windowsMeetingDraftsAvailable():windowsNoteDraftsAvailable()))throw new Error('Le stockage protégé des brouillons est indisponible.');
  const params=new URLSearchParams({project:scope.projectId,note:scope.noteId,operator:scope.operatorId,kind});
  const headers=new Headers({[meeting?'X-Kiara-Meeting-Note-Text':'X-Kiara-Note-Text']:'1'});
  if(method==='PUT'){
    headers.set('Content-Type','application/json; charset=utf-8');
    if(revision===null)headers.set('If-None-Match','*');
    else if(revision)headers.set('If-Match','"'+revision+'"');
  }
  const path=meeting?'/client/meeting-note-text':'/client/project-note-text';
  const response=await fetch(`${path}?${params}`,{method,body,headers,cache:'no-store',credentials:'same-origin',signal});
  if(!response.ok&&!(method==='GET'&&response.status===404)){
    const info=await response.json().catch(()=>({}));
    throw new NoteHttpError(response.status,typeof info.detail==='string'?info.detail:'Le stockage protégé des brouillons est indisponible.');
  }
  return response;
}

export async function readProtectedWindowsDraft(scope:WindowsDraftScope,kind:WindowsDraftKind,signal?:AbortSignal):Promise<ProtectedWindowsDraft|null>{
  const response=await nativeRequest(scope,kind,'GET',signal);
  if(response.status===404)return null;
  const revision=/^"([0-9a-f]{32})"$/.exec(response.headers.get('ETag')||'')?.[1];
  if(!revision)throw new Error('Le brouillon protégé n’a pas de version exploitable.');
  return {text:await response.text(),revision};
}

/** Historical entries are returned as-is and can be exported or validated by their editor. */
export async function recoverWindowsDraft(scope:WindowsDraftScope,kind:WindowsDraftKind,signal?:AbortSignal):Promise<RecoveredWindowsDraft|null>{
  const historical=kind==='meeting-note'||kind==='meeting-markdown'?null:localStorage.getItem(historicalWindowsDraftKey(scope,kind));
  if(historical!==null)return {source:'historical',text:historical};
  const recent=await readProtectedWindowsDraft(scope,kind,signal);
  return recent?{source:'dpapi',...recent}:null;
}

export async function saveProtectedWindowsDraft(scope:WindowsDraftScope,kind:WindowsDraftKind,text:string,expectedRevision:string|null,signal?:AbortSignal):Promise<string>{
  const response=await nativeRequest(scope,kind,'PUT',signal,text,expectedRevision);
  const {revision}=await response.json();
  if(typeof revision!=='string'||!/^[0-9a-f]{32}$/.test(revision))throw new Error('La version enregistrée du brouillon protégé est illisible.');
  return revision;
}


type JournalFlags={history?:string;closed?:true};
type CloseWindow=Window&{kiaraPrepareClose?:()=>Promise<void>};
const closeWindow=()=>window as CloseWindow;
const draftBarriers=new Set<()=>Promise<void>>();
let previousClose:(()=>Promise<void>)|undefined;

async function prepareDraftClose(){
  await Promise.all([...draftBarriers].map(barrier=>barrier()));
  if(previousClose)await previousClose();
  else if(!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))
    throw new Error('D’autres modifications sont en cours dans Kiara.');
}

export function registerWindowsDraftBarrier(barrier:()=>Promise<void>){
  if(!draftBarriers.size){
    previousClose=closeWindow().kiaraPrepareClose;
    closeWindow().kiaraPrepareClose=prepareDraftClose;
  }
  draftBarriers.add(barrier);
  return ()=>{
    draftBarriers.delete(barrier);
    if(!draftBarriers.size&&closeWindow().kiaraPrepareClose===prepareDraftClose)
      closeWindow().kiaraPrepareClose=previousClose;
  };
}

async function draftDigest(value:string){
  const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value));
  return Array.from(new Uint8Array(hash),byte=>byte.toString(16).padStart(2,'0')).join('');
}

function flags(text:string|undefined):JournalFlags{
  if(!text)return {};
  const data=JSON.parse(text).kiaraWindowsDraft;
  return {history:typeof data?.history==='string'?data.history:undefined,closed:data?.closed===true?true:undefined};
}

export class WindowsDraftJournal {
  private revision:string|null|undefined;
  private history:string|undefined;
  private metadata:JournalFlags={};
  private last:Promise<void>=Promise.resolve();
  private writing=0;
  private failed=false;

  constructor(readonly scope:WindowsDraftScope,readonly kind:WindowsDraftKind,private legacyKey?:string|null){}

  get volatile(){return this.writing>0||this.failed;}

  async open(signal?:AbortSignal){
    const meeting=this.kind==='meeting-note'||this.kind==='meeting-markdown';
    const key=this.legacyKey===undefined?(meeting?null:historicalWindowsDraftKey(this.scope,this.kind)):this.legacyKey;
    const historical=key===null?null:localStorage.getItem(key);
    const [protectedDraft,digest]=await Promise.all([
      readProtectedWindowsDraft(this.scope,this.kind,signal).then(value=>({ok:true as const,value}),error=>({ok:false as const,error})),
      historical===null?Promise.resolve(undefined):draftDigest(historical),
    ]);
    if(signal?.aborted)throw new DOMException('Lecture annulée','AbortError');
    this.history=digest;
    if(!protectedDraft.ok){
      this.revision=undefined;
      const error=protectedDraft.error;
      if(historical===null||(error instanceof NoteHttpError&&error.status<500))throw error;
      return {text:historical,historical:true,alternative:null,warning:'La version protégée ne peut pas être relue. L’entrée historique est disponible.'};
    }
    const current=protectedDraft.value;
    this.metadata=flags(current?.text);
    this.revision=current?.revision??null;
    const recoverHistorical=historical!==null&&digest!==this.metadata.history;
    const protectedText=this.metadata.closed?null:current?.text??null;
    return {text:recoverHistorical?historical:protectedText,historical:recoverHistorical,
      alternative:recoverHistorical?protectedText:null};
  }

  write(value:object, {closed=false,acknowledgeHistory=false}={}):Promise<void>{
    this.writing++;
    const task=this.last.catch(()=>{}).then(async()=>{
      if(this.revision===undefined)throw new Error('Rouvrez ce brouillon pour vérifier sa version locale.');
      const next:JournalFlags={history:acknowledgeHistory?this.history:this.metadata.history,closed:closed?true:undefined};
      const snapshot=JSON.stringify({...value,kiaraWindowsDraft:next});
      this.revision=await saveProtectedWindowsDraft(this.scope,this.kind,snapshot,this.revision);
      this.metadata=next;
      this.failed=false;
    }).catch(error=>{this.failed=true;throw error;}).finally(()=>{this.writing--;});
    this.last=task;
    return task;
  }

  async flush(){
    // A final local reconciliation may enqueue a follow-up while a writer completes.
    let task:Promise<void>;
    do{task=this.last;await task;}while(task!==this.last);
    if(this.failed)throw new Error('Le brouillon n’est pas encore conservé sur cet appareil.');
  }
}
