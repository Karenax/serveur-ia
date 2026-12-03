import {NOTE_ATTACHMENT_BUDGET, NoteHttpError, noteDraftKey, notesApi, type NotePaste} from './projectNotes';

export type PendingNoteImage={payload:NotePaste;file:File};
export type NoteImageScope={projectId:string;noteId:string;operatorId:string;native?:boolean};
type EncryptedImage={format:1;commandId:string;iv:Uint8Array<ArrayBuffer>;ciphertext:ArrayBuffer};
type StoredImage=PendingNoteImage|EncryptedImage;
const headerBudget=2_100_000;

const imageExtensions:Record<string,string>={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'};

export function prepareClipboardImage(file:File){
  const extension=imageExtensions[file.type];
  if(!extension)throw new Error('Collez une image PNG, JPEG ou WebP.');
  if(!file.size)throw new Error('L’image est vide.');
  if(file.size>NOTE_ATTACHMENT_BUDGET)throw new Error('Cette image dépasse le quota total de la note (25 Mio).');
  return new File([file],`Image collée.${extension}`,{type:file.type});
}

async function openStore(){
  return new Promise<IDBDatabase>((resolve,reject)=>{
    const request=indexedDB.open('kiara-note-images',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('pending');
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
    request.onblocked=()=>reject(new Error('Le stockage local des images est occupé.'));
  });
}

async function access<T>(mode:IDBTransactionMode,operation:(store:IDBObjectStore)=>IDBRequest<T>){
  const db=await openStore();
  try{
    return await new Promise<T>((resolve,reject)=>{
      const transaction=db.transaction('pending',mode);
      const request=operation(transaction.objectStore('pending'));
      transaction.oncomplete=()=>resolve(request.result);
      transaction.onabort=()=>reject(transaction.error||request.error);
    });
  }finally{db.close();}
}

function checkScope(id:string,scope?:NoteImageScope){
  if(scope&&id!==noteDraftKey(scope.projectId,scope.noteId,scope.operatorId))
    throw new Error('L’image en attente ne correspond pas à cette note.');
}

async function storageKey(scope:NoteImageScope,signal?:AbortSignal){
  const {key}=await notesApi.draftStorageKey(scope.projectId,scope.operatorId,signal);
  if(!/^[a-f0-9]{64}$/.test(key))throw new Error('Protection locale des images en attente indisponible.');
  const raw=Uint8Array.from(key.match(/../g)!,part=>Number.parseInt(part,16));
  return crypto.subtle.importKey('raw',raw,'AES-GCM',false,['encrypt','decrypt']);
}

function context(storageId:string,commandId:string){
  return new TextEncoder().encode(JSON.stringify(['kiara-pending-note-image-v1',storageId,commandId]));
}

function serializeImage(record:PendingNoteImage){
  const {file,payload}=record;
  const header=new TextEncoder().encode(JSON.stringify({payload,name:file.name,type:file.type,lastModified:file.lastModified}));
  if(header.byteLength>headerBudget||file.size>NOTE_ATTACHMENT_BUDGET)throw new Error('Image en attente trop volumineuse.');
  const length=new Uint8Array(4);
  new DataView(length.buffer).setUint32(0,header.byteLength);
  return new Blob([length,header,file]);
}

async function nativeRequest(scope:NoteImageScope,method:'GET'|'POST'|'DELETE',signal?:AbortSignal,body?:Blob,command?:string){
  const params=new URLSearchParams({project:scope.projectId,note:scope.noteId,operator:scope.operatorId});
  if(command)params.set('command',command);
  const headers=new Headers({'X-Kiara-Note-Images':'1'});
  if(body)headers.set('Content-Type','application/octet-stream');
  const response=await fetch(`/client/project-note-image?${params}`,{method,body,headers,cache:'no-store',credentials:'same-origin',signal});
  if(!response.ok&&!(method==='GET'&&response.status===404)){
    const data=await response.json().catch(()=>({}));
    throw new NoteHttpError(response.status,typeof data.detail==='string'?data.detail:'Le stockage des images est indisponible.');
  }
  return response;
}

async function protectImage(storageId:string,record:PendingNoteImage,key:CryptoKey):Promise<EncryptedImage>{
  const bytes=await serializeImage(record).arrayBuffer();
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const commandId=record.payload.command_id;
  const ciphertext=await crypto.subtle.encrypt({name:'AES-GCM',iv,additionalData:context(storageId,commandId)},key,bytes);
  return {format:1,commandId,iv,ciphertext};
}

async function unprotectImage(storageId:string,record:EncryptedImage,key:CryptoKey):Promise<PendingNoteImage>{
  const invalid='Impossible de relire l’image en attente. Elle reste conservée sur cet appareil.';
  if(record.ciphertext.byteLength>4+headerBudget+NOTE_ATTACHMENT_BUDGET+16)throw new Error(invalid);
  const bytes=await crypto.subtle.decrypt({name:'AES-GCM',iv:record.iv,additionalData:context(storageId,record.commandId)},key,record.ciphertext);
  return parseImage(bytes,record.commandId);
}

function parseImage(bytes:ArrayBuffer,commandId?:string):PendingNoteImage{
  const invalid='Impossible de relire l’image en attente. Elle reste conservée sur cet appareil.';
  if(bytes.byteLength<4)throw new Error(invalid);
  const end=4+new DataView(bytes).getUint32(0);
  if(end>4+headerBudget||end>=bytes.byteLength||bytes.byteLength-end>NOTE_ATTACHMENT_BUDGET)throw new Error(invalid);
  const {payload,name,type,lastModified}=JSON.parse(new TextDecoder().decode(new Uint8Array(bytes,4,end-4)));
  if(typeof payload?.command_id!=='string'||(commandId&&payload.command_id!==commandId)||typeof name!=='string'||!imageExtensions[type])throw new Error(invalid);
  return {payload,file:new File([bytes.slice(end)],name,{type,lastModified})};
}

export async function readPendingImage(id:string,scope?:NoteImageScope,signal?:AbortSignal):Promise<PendingNoteImage|undefined>{
  checkScope(id,scope);
  if(scope?.native){
    const protectedImage=await nativeRequest(scope,'GET',signal);
    if(protectedImage.ok)return parseImage(await protectedImage.arrayBuffer());
  }
  let record:StoredImage|undefined=typeof indexedDB==='undefined'?undefined:await access('readonly',store=>store.get(id));
  if(!record)return undefined;
  if(scope?.native){
    const historical='format' in record?await unprotectImage(id,record,await storageKey(scope,signal)):record;
    try{
      await nativeRequest(scope,'POST',signal,serializeImage(historical));
    }catch(error){
      if(!(error instanceof NoteHttpError)||error.status!==409)throw error;
      const current=await nativeRequest(scope,'GET',signal);
      if(!current.ok)throw error;
      return parseImage(await current.arrayBuffer());
    }
    try{await removeBrowserImage(id,historical.payload.command_id,signal);}
    catch(error){if(signal?.aborted)throw error;}
    return historical;
  }
  if(!scope){
    if('format' in record)throw new Error('Ouvrez le portail Kiara pour reprendre cette image.');
    return record;
  }
  const key=await storageKey(scope,signal);
  while(record){
    if(signal?.aborted)throw new DOMException('Lecture interrompue','AbortError');
    if('format' in record)return unprotectImage(id,record,key);
    const legacy=record;
    const sealed=await protectImage(id,legacy,key);
    if(signal?.aborted)throw new DOMException('Lecture interrompue','AbortError');
    try{
      record=await access<StoredImage|undefined>('readwrite',store=>{
        const request=store.get(id);
        request.onsuccess=()=>{
          const current:StoredImage|undefined=request.result;
          if(current&&!('format' in current)&&current.payload.command_id===legacy.payload.command_id&&!signal?.aborted)store.put(sealed,id);
        };
        return request;
      });
    }catch{
      // The original record survives a failed write and its owner can still publish it.
      return legacy;
    }
    if(record&&!('format' in record)&&record.payload.command_id===legacy.payload.command_id)return record;
  }
}

export async function rememberPendingImage(id:string,value:PendingNoteImage,scope?:NoteImageScope,signal?:AbortSignal){
  checkScope(id,scope);
  if(scope?.native){
    await nativeRequest(scope,'POST',signal,serializeImage(value));
    return;
  }
  const stored=scope?await protectImage(id,value,await storageKey(scope,signal)):value;
  if(signal?.aborted)throw new DOMException('Enregistrement interrompu','AbortError');
  return access('readwrite',store=>store.add(stored,id));
}

export async function clearPendingImage(id:string,commandId:string,scope?:NoteImageScope,signal?:AbortSignal){
  checkScope(id,scope);
  if(scope?.native)await nativeRequest(scope,'DELETE',signal,undefined,commandId);
  else if(scope)await storageKey(scope,signal);
  await removeBrowserImage(id,commandId,signal);
}

async function removeBrowserImage(id:string,commandId:string,signal?:AbortSignal){
  if(signal?.aborted)throw new DOMException('Suppression interrompue','AbortError');
  if(typeof indexedDB==='undefined')return;
  await access('readwrite',store=>{
    const request=store.get(id);
    request.onsuccess=()=>{
      const record:StoredImage|undefined=request.result;
      if(record&&('format' in record?record.commandId:record.payload.command_id)===commandId)store.delete(id);
    };
    return request;
  });
}
