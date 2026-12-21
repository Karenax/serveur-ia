'use strict';
let chatAttachments=[],attachmentLoading=false,chatCapabilities={images:false,files:[]};
const personalFileRef=/^[0-9a-f]{32}(?:-[0-9a-f]{32})?$/;
let personalFilesOpen=false,personalFilesFolder='',personalFilesListing=null,personalFilesSelected=new Map(),personalFilesRequest=0,personalFilesLoading=false;
let personalAttachmentsFolder='',personalAttachmentsOwner='';
const personalAttachmentsName='Pièces jointes des conversations';
function attachmentAndroid(){return typeof platformCapabilities==='object'&&platformCapabilities.platform==='android';}
const attachmentRow=document.createElement('div');attachmentRow.id='chat-attachments';attachmentRow.className='chat-attachments';
const attachmentTools=document.createElement('div');attachmentTools.className='attachment-tools';
attachmentTools.innerHTML='<button id="attach-file" type="button" aria-label="Joindre un document">+</button><button id="attach-personal" type="button" class="secondary" aria-label="Joindre depuis Mes fichiers">Mes fichiers</button><span id="attachment-help" class="sr-only" role="status"></span><input id="chat-file-input" type="file" multiple hidden>';
document.querySelector('.send-row').prepend(attachmentTools);
document.querySelector('.input-box').before(attachmentRow);
const personalDialog=document.createElement('dialog');personalDialog.id='personal-files-picker';personalDialog.className='personal-picker';
personalDialog.setAttribute('aria-labelledby','personal-picker-title');
personalDialog.innerHTML='<div class="personal-picker-body"><header class="personal-picker-head"><div><h2 id="personal-picker-title">Joindre depuis Mes fichiers</h2><p class="muted">Vos fichiers personnels. Formats arbitraires : les fichiers non lisibles restent joignables et téléchargeables.</p></div><button id="personal-picker-close" type="button" class="secondary" aria-label="Fermer Mes fichiers">Fermer</button></header><nav id="personal-breadcrumb" class="personal-breadcrumb" aria-label="Dossier courant"></nav><p id="personal-picker-status" class="personal-picker-status" role="status"></p><div id="personal-list" class="personal-list" role="list"></div><footer class="personal-picker-foot"><span id="personal-count"></span><button id="personal-picker-add" type="button" class="secondary primary" disabled>Joindre</button></footer></div>';
document.body.append(personalDialog);
function attachmentNameValid(item){
  const limit=item&&item.kind==='personal'?255:180;
  return Boolean(item)&&typeof item.name==='string'&&item.name.length>0&&item.name.length<=limit;
}
function attachmentValid(m){
  if(m.attachments===undefined)return true;
  return m.role==='user'&&Array.isArray(m.attachments)&&m.attachments.length<=4&&m.attachments.every(a=>attachmentNameValid(a)&&(a.kind==='file'?typeof a.text==='string'&&a.text.length>0&&a.text.length<=50000:a.kind==='image'?typeof a.url==='string'&&a.url.length<=2800000&&/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/]+=*$/.test(a.url):a.kind==='personal'&&personalFileRef.test(a.ref||'')&&(a.item===undefined||personalFileRef.test(a.item))&&Object.keys(a).every(key=>['name','kind','ref','item'].includes(key))));
}
function chatRequestContent(m){
  const personal=(m.attachments||[]).filter(a=>a.kind==='personal');
  const files=(m.attachments||[]).filter(a=>a.kind==='file');
  const text=m.content+files.map(a=>'\n\n--- Fichier joint : '+a.name+' ---\n'+a.text+'\n--- Fin du fichier ---').join('')+personal.map(a=>'\n\n[[kiara-personal:'+a.ref+']]').join('');
  const images=(m.attachments||[]).filter(a=>a.kind==='image');
  return images.length?[{type:'text',text:text||'Analyse les images jointes.'},...images.map(a=>({type:'image_url',image_url:{url:a.url}}))]:text;
}
function attachmentDraw(container,items){
  const group=document.createElement('div');group.className='chat-attachments';
  for(const item of items){const chip=document.createElement('div');chip.className='attachment-chip';
    if(item.kind==='image'&&attachmentValid({role:'user',attachments:[item]})){const img=document.createElement('img');img.src=item.url;img.alt=item.name;chip.append(img);}
    if(item.kind==='personal'){const badge=document.createElement('span');badge.className='attachment-source';badge.textContent='Mes fichiers';badge.title='Lecture locale depuis Mes fichiers';chip.append(badge);}
    const label=document.createElement('span');label.textContent=item.name;chip.append(label);
    if(item.kind==='personal'&&(item.item||item.ref)){const download=document.createElement('button');download.type='button';download.className='attachment-download';download.textContent='Télécharger';download.setAttribute('aria-label','Télécharger '+item.name);download.onclick=event=>{event.preventDefault();personalDownload(item);};chip.append(download);}
    group.append(chip);
  }container.append(group);return group;
}
function attachmentRender(){
  attachmentRow.replaceChildren();const group=attachmentDraw(attachmentRow,chatAttachments);
  [...group.children].forEach((chip,index)=>{const b=document.createElement('button');b.type='button';b.textContent='×';b.setAttribute('aria-label','Retirer '+chatAttachments[index].name);b.disabled=attachmentLoading||busy;b.onclick=()=>{chatAttachments.splice(index,1);attachmentRender();};chip.append(b);});attachmentButtons();
}
function attachmentCapabilities(value){chatCapabilities={images:value.images===true,files:Array.isArray(value.files)?value.files.filter(x=>['txt','md','pdf','docx'].includes(x)):[]};if(attachmentAndroid())$('chat-file-input').accept=[...chatCapabilities.files.map(x=>'.'+x),...(chatCapabilities.images?['image/png','image/jpeg','image/webp']:[])].join(',');else $('chat-file-input').removeAttribute('accept');attachmentButtons();}
function personalPickerAllowed(){
  try{return typeof window.kiaraPersonalFilesAllowed==='function'?window.kiaraPersonalFilesAllowed()!==false:true;}
  catch{return false;}
}
function attachmentButtons(){
  const locked=busy||attachmentLoading||conversationLocked()||!connected||!conversationModelAvailable(),android=attachmentAndroid();
  $('attach-file').disabled=locked||(android&&!chatCapabilities.files.length&&!chatCapabilities.images);
  $('attach-file').setAttribute('aria-label',chatCapabilities.images?'Joindre un document ou une image':'Joindre un document');
  $('attach-file').title=android?'Joindre un document'+(chatCapabilities.images?' ou une image':'')+' · '+chatCapabilities.files.join(', ').toUpperCase()+' · 2 Mo par fichier':'Joindre un fichier'+(chatCapabilities.images?' ou une image':'')+' · tout format accepté';
  const personalButton=$('attach-personal');
  if(personalButton){
    personalButton.hidden=android;
    personalButton.disabled=android||locked||!personalPickerAllowed();
    personalButton.title=personalPickerAllowed()?'Choisir un fichier de votre compte dans Mes fichiers':'Dans une conversation de projet, partagez explicitement un fichier depuis Mes fichiers.';
  }
  $('attachment-help').textContent=attachmentLoading?(android?'Lecture du fichier…':'Enregistrement du fichier…'):!connected?'Connectez-vous pour joindre des fichiers.':android?(chatCapabilities.images?'Fichiers et images · 2 Mo chacun · 4 pièces maximum':'TXT, Markdown, PDF texte, Word · 2 Mo · Images indisponibles sur ce modèle'):'Tout format accepté · 4 pièces maximum · les fichiers non lisibles restent téléchargeables dans Mes fichiers';
  if(attachmentLoading)$('send').disabled=true;
}
function readAttachment(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('Lecture du fichier impossible.'));reader.readAsDataURL(file);});}
function attachmentDirectKind(file){
  const name=String(file.name||''),type=String(file.type||'').toLowerCase();
  const image=type.startsWith('image/')||/\.(png|jpe?g|webp)$/i.test(name);
  if(image)return chatCapabilities.images&&file.size>0&&file.size<=2*1024*1024&&['image/png','image/jpeg','image/webp'].includes(type)?'image':'';
  const suffix=name.includes('.')?name.split('.').pop().toLowerCase():'';
  return file.size>0&&file.size<=2*1024*1024&&chatCapabilities.files.includes(suffix)?'file':'';
}
async function attachmentExtract(file,kind){
  const data=await readAttachment(file);
  if(kind==='image')return {kind:'image',name:file.name,url:data};
  const result=await api('/v1/workspace/action',{action:'attachment_extract',title:file.name,data:data.split(',')[1]});
  if(!result||typeof result.text!=='string'||!result.text||result.text.length>50000)throw new Error('Extraction directe impossible.');
  return {kind:'file',name:file.name,text:result.text};
}
function attachmentStoredName(value){
  let name=String(value||'fichier').replace(/[<>:"/\\|?*\u0000-\u001f\u007f]/g,'_').replace(/[ .]+$/,'').trim();
  if(!name||name==='.'||name==='..')name='fichier';
  if(/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name))name='_'+name;
  return name.length>255?name.slice(0,255):name;
}
function attachmentUniqueName(name,count){
  const suffix=' ('+count+')',dot=name.lastIndexOf('.');
  if(dot>0){
    const stem=name.slice(0,dot),extension=name.slice(dot);
    const result=stem.slice(0,Math.max(1,255-suffix.length-extension.length))+suffix+extension;
    return result.length>255?stem.slice(0,1)+suffix+extension.slice(0,255-suffix.length-1):result;
  }
  return name.slice(0,Math.max(1,255-suffix.length))+suffix;
}
async function personalAttachmentsFolderId(){
  if(personalAttachmentsFolder&&personalAttachmentsOwner===config.key)return personalAttachmentsFolder;
  const listing=personalListing(await personalApi('/v1/personal-files',{method:'GET'}));
  const existing=listing.items.find(item=>item.kind==='folder'&&item.name.toLocaleLowerCase()===personalAttachmentsName.toLocaleLowerCase());
  if(existing&&existing.id){personalAttachmentsFolder=existing.id;personalAttachmentsOwner=config.key;return existing.id;}
  try{
    const value=await personalApi('/v1/personal-files/command',{method:'POST',body:JSON.stringify({action:'folder.create',parent:null,name:personalAttachmentsName})});
    const entry=personalEntry(value?.item||value);
    if(entry.kind!=='folder'||!entry.id)throw new Error('Dossier de pièces jointes indisponible.');
    personalAttachmentsFolder=entry.id;personalAttachmentsOwner=config.key;return entry.id;
  }catch(e){
    if(e.status!==409)throw e;
    const conflict=personalEntry(e.item||{});
    if(conflict.kind==='folder'&&conflict.id){personalAttachmentsFolder=conflict.id;personalAttachmentsOwner=config.key;return conflict.id;}
    throw new Error('Un élément nommé « '+personalAttachmentsName+' » empêche le classement des pièces jointes.');
  }
}
async function attachmentDeposit(file){
  const visible=String(file.name||'fichier').slice(0,255),stored=attachmentStoredName(visible);
  let attempt=1,folderRefreshed=false;
  while(attempt<=20){
    try{
      const folder=await personalAttachmentsFolderId();
      const name=attempt===1?stored:attachmentUniqueName(stored,attempt);
      const query='?folder='+encodeURIComponent(folder)+'&name='+encodeURIComponent(name);
      const value=await personalApi('/v1/personal-files/content'+query,{method:'PUT',body:file,raw:true,timeout:false,headers:{'Content-Type':'application/octet-stream'}});
      const entry=personalEntry(value?.item||value);
      if(!/^[0-9a-f]{32}-[0-9a-f]{32}$/.test(entry.ref||'')||!entry.item)throw new Error('Le fichier n’a pas pu être enregistré dans Mes fichiers.');
      if(entry.scan!=='clean')throw new Error('Le contrôle antivirus de « '+visible+' » n’est pas terminé. Réessayez après validation.');
      return {kind:'personal',name:visible,ref:entry.ref,item:entry.item};
    }catch(e){
      if(e.status===404&&!folderRefreshed){folderRefreshed=true;personalAttachmentsFolder='';personalAttachmentsOwner='';continue;}
      if(e.status===409&&e.code==='name_conflict'){attempt++;continue;}
      throw e;
    }
  }
  throw new Error('Impossible de trouver un nom disponible pour « '+visible+' » dans Mes fichiers.');
}
async function attachmentPrepare(file){
  const kind=attachmentDirectKind(file);
  if(kind&&String(file.name||'').length<=180){
    try{return await attachmentExtract(file,kind);}
    catch{}
  }
  if(!personalPickerAllowed())throw new Error('Dans une conversation de projet, partagez explicitement un fichier depuis Mes fichiers.');
  return attachmentDeposit(file);
}
async function attachmentSelectLegacy(input){
  if(attachmentLoading||busy)return;
  const files=[...input.files];input.value='';if(!files.length)return;
  attachmentLoading=true;window.chatAttachmentLoading=true;buttons();drawLibrary();attachmentButtons();
  try{
    if(chatAttachments.length+files.length>4)throw new Error('Maximum quatre pièces jointes par message.');
    const incoming=[];
    for(const file of files){
      const images=file.type.startsWith('image/')||/\.(png|jpe?g|webp)$/i.test(file.name);
      if(!file.size||file.size>2*1024*1024)throw new Error(file.name+' : fichier vide ou supérieur à 2 Mo.');
      if(file.name.length>180)throw new Error('Nom de fichier trop long.');
      if(images&&!chatCapabilities.images)throw new Error('Le modèle chargé ne prend pas en charge les images.');
      if(images&&!['image/png','image/jpeg','image/webp'].includes(file.type))throw new Error('Image PNG, JPEG ou WebP attendue.');
      if(!images&&!chatCapabilities.files.includes(file.name.split('.').pop().toLowerCase()))throw new Error('Formats acceptés : '+chatCapabilities.files.join(', '));
      const data=await readAttachment(file);
      if(images)incoming.push({kind:'image',name:file.name,url:data});
      else{const result=await api('/v1/workspace/action',{action:'attachment_extract',title:file.name,data:data.split(',')[1]});incoming.push({kind:'file',name:file.name,text:result.text});}
    }
    if(new TextEncoder().encode(JSON.stringify([...chatAttachments,...incoming])).length>6*1024*1024)throw new Error('Pièces jointes trop volumineuses : maximum 6 Mo encodés par message.');
    chatAttachments.push(...incoming);error('');
  }catch(e){error(e);}finally{attachmentLoading=false;window.chatAttachmentLoading=false;attachmentRender();buttons();drawLibrary();}
}
function attachmentPayloadFits(items){return new TextEncoder().encode(JSON.stringify(items)).length<=6*1024*1024;}
async function attachmentSelect(input){
  if(attachmentAndroid())return attachmentSelectLegacy(input);
  if(attachmentLoading||busy)return;
  const files=[...input.files];input.value='';if(!files.length)return;
  attachmentLoading=true;window.chatAttachmentLoading=true;buttons();drawLibrary();attachmentButtons();
  const failures=[];
  try{
    if(chatAttachments.length+files.length>4)throw new Error('Maximum quatre pièces jointes par message.');
    for(const file of files){
      try{
        let item=await attachmentPrepare(file);
        if(chatAttachments.length>=4)throw new Error('Maximum quatre pièces jointes par message.');
        if(!attachmentPayloadFits([...chatAttachments,item])){
          if(item.kind==='personal'||!personalPickerAllowed())throw new Error('Pièces jointes trop volumineuses : maximum 6 Mo encodés par message.');
          item=await attachmentDeposit(file);
          if(!attachmentPayloadFits([...chatAttachments,item]))throw new Error('Pièces jointes trop volumineuses : maximum 6 Mo encodés par message.');
        }
        chatAttachments.push(item);
      }catch(e){failures.push(e);}
    }
    if(failures.length===1)error(failures[0]);
    else if(failures.length)error(new Error(failures[0].message+' '+(failures.length-1)+' autre'+(failures.length>2?'s':'')+' pièce'+(failures.length>2?'s':'')+' non jointe'+(failures.length>2?'s':'')+'.'));
    else error('');
  }catch(e){error(e);}finally{attachmentLoading=false;window.chatAttachmentLoading=false;attachmentRender();buttons();drawLibrary();}
}
async function personalApi(path,options={}){
  const {raw=false,timeout=30000,...request}=options;
  const headers={Authorization:'Bearer '+config.key,...(request.body&&!raw?{'Content-Type':'application/json'}:{}),...(request.headers||{})};
  let response;
  try{response=await fetch(path,{...request,headers,...(timeout?{signal:AbortSignal.timeout(timeout)}:{})});}
  catch(reason){const failure=new Error(reason?.name==='TimeoutError'?'Mes fichiers ne répond pas. Réessayez.':'Mes fichiers est indisponible. Vérifiez la connexion.');failure.code='connection_error';throw failure;}
  const type=response.headers.get('content-type')||'';
  let value=null;try{value=type.includes('application/json')?await response.json():await response.text();}catch{}
  if(!response.ok){
    const message=(value&&typeof value==='object'&&(value.error?.message||value.detail||value.message))
      ||(response.status===403?'Mes fichiers est réservé à votre compte.':response.status===404?'Ce fichier ou ce dossier n’est plus disponible.':response.status>=500?'Le service Mes fichiers est momentanément indisponible.':'Impossible d’ouvrir Mes fichiers.');
    const failure=new Error(message);failure.status=response.status;failure.code=value?.error?.code;failure.item=value?.item;throw failure;
  }
  return value;
}
function personalKind(value){return ['folder','directory','dir'].includes(String(value?.kind||value?.type||'').toLowerCase())?'folder':'file';}
function personalEntry(value){
  const entry=value&&typeof value==='object'?value:{};
  const kind=personalKind(entry);
  const id=typeof entry.id==='string'&&/^[0-9a-f]{32}$/.test(entry.id)?entry.id:'';
  const version=typeof entry.version==='string'&&/^[0-9a-f]{32}$/.test(entry.version)?entry.version:'';
  const ref=id&&version?id+'-'+version:id;
  const scanValue=entry.scan&&typeof entry.scan==='object'?entry.scan.state:entry.scan||entry.scan_state||entry.status;
  const scan=String(scanValue||'').toLowerCase();
  return {id,ref,item:id,name:String(entry.name||entry.filename||entry.file_name||''),kind,
    size:Number.isFinite(entry.size)?entry.size:Number.isFinite(entry.size_bytes)?entry.size_bytes:null,
    scan:['blocked','infected','threat','quarantined','rejected'].includes(scan)?'blocked':['error','failed','timeout','indeterminate'].includes(scan)?'error':scan&&!['clean','available','done','ready','safe'].includes(scan)?'pending':'clean'};
}
function personalListing(value){
  const outer=value&&typeof value==='object'?value:{};
  const listing=outer.listing&&typeof outer.listing==='object'?outer.listing:outer.data&&typeof outer.data==='object'?outer.data:outer;
  const rawFolder=listing.folder;
  const folder=rawFolder&&typeof rawFolder==='object'?rawFolder:{id:typeof rawFolder==='string'?rawFolder:'',name:'Mes fichiers'};
  const raw=Array.isArray(listing.items)?listing.items:Array.isArray(listing.entries)?listing.entries:Array.isArray(listing.files)?listing.files:[];
  const rawBreadcrumb=listing.breadcrumb||listing.path;
  const breadcrumb=Array.isArray(rawBreadcrumb)&&rawBreadcrumb.length?rawBreadcrumb:[folder];
  return {folder:{id:typeof folder.id==='string'?folder.id:'',name:String(folder.name||'Mes fichiers')},
    breadcrumb:breadcrumb.map(item=>({id:typeof item.id==='string'?item.id:'',name:String(item.name||item.label||'Mes fichiers')})),
    items:raw.map(personalEntry).filter(item=>item.name&&(item.kind==='folder'||item.ref)),trash:listing.trash===true||listing.is_trash===true};
}
function personalSetStatus(text,tone){const status=$('personal-picker-status');status.textContent=text;status.dataset.tone=tone||'';}
function personalSelectionKey(entry){return entry.ref||entry.id;}
function personalSelectedCount(){return personalFilesSelected.size;}
function personalUpdateFoot(){
  const remaining=Math.max(0,4-chatAttachments.length),selected=personalSelectedCount();
  $('personal-count').textContent=selected?selected+' sélectionné'+(selected>1?'s':'')+' · '+remaining+' place'+(remaining>1?'s':'')+' restante'+(remaining>1?'s':''):'Quatre pièces jointes au maximum, dont '+chatAttachments.length+' déjà jointe'+(chatAttachments.length>1?'s':'')+'.';
  $('personal-picker-add').disabled=!selected||personalFilesLoading;
  $('personal-picker-add').textContent=selected?'Joindre ('+selected+')':'Joindre';
}
async function personalLoad(folder){
  const request=++personalFilesRequest;personalFilesLoading=true;personalFilesFolder=folder||'';personalSetStatus('Chargement de vos fichiers…');personalUpdateFoot();
  try{
    const query=folder?'?folder='+encodeURIComponent(folder):'';
    const value=await personalApi('/v1/personal-files'+query,{method:'GET'});
    if(request!==personalFilesRequest)return;
    personalFilesListing=personalListing(value);
    personalFilesFolder=personalFilesListing.folder.id;
    personalSetStatus('');
  }catch(e){
    if(request!==personalFilesRequest)return;
    personalFilesListing=null;personalSetStatus(e.message,'error');
  }finally{if(request===personalFilesRequest){personalFilesLoading=false;personalDraw();personalUpdateFoot();}}
}
function personalDraw(){
  const list=$('personal-list'),breadcrumb=$('personal-breadcrumb');
  list.replaceChildren();breadcrumb.replaceChildren();
  const trail=personalFilesListing?.breadcrumb||[{id:'',name:'Mes fichiers'}];
  trail.forEach((crumb,index)=>{if(index){const separator=document.createElement('span');separator.textContent='›';separator.setAttribute('aria-hidden','true');breadcrumb.append(separator);}
    const button=document.createElement('button');button.type='button';button.className='personal-crumb';button.textContent=crumb.name;button.disabled=index===trail.length-1;button.onclick=()=>personalLoad(crumb.id);breadcrumb.append(button);});
  if(!personalFilesListing){
    const empty=document.createElement('p');empty.className='personal-empty';empty.textContent=personalFilesLoading?'Chargement…':'Mes fichiers est indisponible pour le moment.';list.append(empty);return;
  }
  if(!personalFilesListing.items.length){
    const empty=document.createElement('p');empty.className='personal-empty';empty.textContent='Ce dossier est vide.';list.append(empty);return;
  }
  for(const entry of personalFilesListing.items){
    const row=document.createElement('button');row.type='button';row.className='personal-file';row.setAttribute('role','listitem');
    const name=document.createElement('span');name.className='personal-file-name';name.textContent=(entry.kind==='folder'?'Dossier · ':'')+entry.name;
    const meta=document.createElement('span');meta.className='personal-file-meta';
    if(entry.kind==='folder')meta.textContent='Dossier';
    else{
      meta.textContent=[entry.size===null?'':personalSize(entry.size),entry.scan==='blocked'?'Bloqué par l’antivirus':entry.scan==='error'?'Contrôle à refaire':entry.scan==='pending'?'Contrôle en cours':''].filter(Boolean).join(' · ')||'Format non lisible possible';
      const key=personalSelectionKey(entry),blocked=entry.scan==='blocked'||entry.scan==='pending'||entry.scan==='error';
      row.disabled=blocked||(!personalFilesSelected.has(key)&&chatAttachments.length+personalFilesSelected.size>=4);
      row.setAttribute('aria-pressed',String(personalFilesSelected.has(key)));
      row.title=entry.scan==='blocked'?'Ce fichier a été bloqué et ne peut pas être joint.':entry.scan==='pending'?'Attendez la fin du contrôle antivirus.':entry.scan==='error'?'Le contrôle antivirus doit être relancé.':'';
      row.onclick=()=>{if(personalFilesSelected.has(key))personalFilesSelected.delete(key);else personalFilesSelected.set(key,entry);personalDraw();personalUpdateFoot();};
    }
    row.append(name,meta);list.append(row);
    if(entry.kind==='folder'){row.onclick=()=>personalLoad(entry.id);}
  }
  if(!personalFilesSelected.size){
    const empty=document.createElement('p');empty.className='personal-empty personal-hint';empty.textContent='Choisissez un ou plusieurs fichiers à joindre. Vous pouvez les retirer avant l’envoi.';
    list.append(empty);
  }
}
function personalSize(value){if(!Number.isFinite(value)||value<0)return '';if(value<1024)return value+' o';if(value<1024*1024)return (value/1024).toFixed(1).replace('.0','')+' Ko';return (value/1024/1024).toFixed(1).replace('.0','')+' Mo';}
function personalPickerOpen(){
  if(attachmentLoading||busy)return;
  if(!personalPickerAllowed()){error('Dans une conversation de projet, partagez explicitement un fichier depuis Mes fichiers.');return;}
  if(chatAttachments.length>=4){error('Maximum quatre pièces jointes par message.');return;}
  personalFilesOpen=true;personalFilesSelected.clear();personalFilesListing=null;personalFilesFolder='';
  personalDialog.showModal();$('personal-picker-close').focus();personalLoad('');
}
function personalPickerClose(){personalFilesOpen=false;personalFilesSelected.clear();personalFilesRequest++;personalFilesLoading=false;if(personalDialog.open)personalDialog.close();}
function personalPickerAdd(){
  if(!personalFilesSelected.size)return;
  const remaining=4-chatAttachments.length;
  const eligible=[...personalFilesSelected.values()].filter(entry=>/^[0-9a-f]{32}-[0-9a-f]{32}$/.test(String(entry.ref||''))&&(entry.item||entry.id)&&(entry.scan||'clean')==='clean');
  if(!eligible.length){error('Ce fichier ne peut pas être joint : sa version ou son contrôle antivirus n’est pas confirmé.');return;}
  const incoming=eligible.slice(0,remaining).map(entry=>({kind:'personal',name:entry.name,ref:entry.ref,item:entry.item||undefined}));
  for(const item of incoming){if(item.item===undefined)delete item.item;chatAttachments.push(item);}
  personalPickerClose();error('');attachmentRender();buttons();drawLibrary();
}
async function personalDownload(entry){
  const item=entry.item||entry.id,parts=String(entry.ref||'').split('-'),version=parts.length===2?parts[1]:'';
  if(!item){error('Ce fichier ne peut pas être téléchargé depuis cette conversation.');return;}
  const help=$('attachment-help');help.className='';help.textContent='Téléchargement de '+(entry.name||'votre fichier')+'…';
  try{
    const query=version?'?version='+encodeURIComponent(version):'';
    const response=await fetch('/v1/personal-files/content/'+encodeURIComponent(item)+query,{headers:{Authorization:'Bearer '+config.key},signal:AbortSignal.timeout(120000)});
    if(!response.ok)throw new Error(response.status===404?'Ce fichier n’est plus disponible.':'Téléchargement impossible depuis Mes fichiers.');
    const blob=await response.blob(),link=document.createElement('a'),url=URL.createObjectURL(blob);
    link.href=url;link.download=entry.name||'fichier';link.rel='noopener';document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }catch(e){error(e);}
  finally{help.className='sr-only';attachmentButtons();}
}
if($('attach-personal'))$('attach-personal').onclick=personalPickerOpen;
$('personal-picker-close').onclick=personalPickerClose;
$('personal-picker-add').onclick=personalPickerAdd;
personalDialog.addEventListener('close',()=>{personalFilesOpen=false;personalFilesSelected.clear();personalFilesRequest++;personalFilesLoading=false;});
personalDialog.addEventListener('cancel',event=>{event.preventDefault();personalPickerClose();});
$('attach-file').onclick=()=>$('chat-file-input').click();
$('chat-file-input').onchange=()=>attachmentSelect($('chat-file-input'));
$('connection-choice').addEventListener('cancel',event=>event.preventDefault());
async function chooseConnection(endpoint){
  $('choose-https').disabled=$('choose-wireguard').disabled=true;
  try{await api('/client/endpoint',{endpoint});$('connection-choice').close();endpointDirty=false;await clientState();await models();}
  catch(e){$('connection-choice-error').textContent=e.message;}
  finally{$('choose-https').disabled=$('choose-wireguard').disabled=false;}
}
$('choose-https').onclick=()=>chooseConnection('https://ia.karenax.net');$('choose-wireguard').onclick=()=>chooseConnection(null);
attachmentRender();
