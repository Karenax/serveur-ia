'use strict';

const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');

function element(name){
  return {tagName:name,className:'',id:'',textContent:'',innerHTML:'',dataset:{},children:[],
    disabled:false,hidden:false,title:'',open:false,
    append(...nodes){this.children.push(...nodes);},prepend(...nodes){this.children.unshift(...nodes);},
    before(){},replaceChildren(...nodes){this.children=nodes;},setAttribute(){},removeAttribute(){},
    addEventListener(){},remove(){},focus(){},click(){this.clicked=true;if(typeof this.onclick==='function')this.onclick();},
    showModal(){this.open=true;},close(){this.open=false;},querySelector(){return null;}};
}

async function load(){
  const registry=new Map();
  const state={folder:'e'.repeat(32),folderExists:false,commands:0,uploads:[],conflictOnce:'',
    quotaOnce:'',count:0,lastUpload:null,upload404Once:false,noVersionOnce:'',scanOnce:{}};
  const json=(status,value)=>({ok:status>=200&&status<300,status,headers:{get:()=> 'application/json'},
    json:async()=>value,text:async()=>JSON.stringify(value),blob:async()=>new Blob()});
  const listing=()=>({folder:'',path:[{id:'',name:'Mes fichiers'}],usage:{used:0,quota:1},
    items:[{id:'c'.repeat(32),version:'b'.repeat(32),name:'devis.pdf',size:2048},
      {id:'d'.repeat(32),kind:'folder',name:'Archives'},
      ...(state.folderExists?[{id:state.folder,kind:'folder',name:'Pièces jointes des conversations'}]:[])]});
  const context={console,setTimeout,clearTimeout,Map,Set,URL:{createObjectURL:()=>'blob:fictif',revokeObjectURL(){}},
    Blob:class{},File,TextEncoder,Buffer,AbortSignal:{timeout:()=>undefined},
    FileReader:class{readAsDataURL(file){this.result=file&&String(file.type||'').startsWith('image/')
      ?'data:image/png;base64,'+'A'.repeat(Math.ceil((file.size||1)/3)*4)
      :'data:text/plain;base64,'+Buffer.from('Bonjour').toString('base64');this.onload();}},
    fetch:async(url,options={})=>{
      if(url==='/v1/personal-files'||url.startsWith('/v1/personal-files?'))return json(200,listing());
      if(url==='/v1/personal-files/command'){
        const body=JSON.parse(options.body);
        assert.equal(body.action,'folder.create');
        assert.equal(body.parent,null);
        assert.equal(body.name,'Pièces jointes des conversations');
        state.commands++;
        state.folderExists=true;
        return json(201,{item:{id:state.folder,kind:'folder',name:body.name}});
      }
      if(url.startsWith('/v1/personal-files/content')){
        const target=new URL('http://fixture'+url),name=target.searchParams.get('name');
        const upload={url,name,folder:target.searchParams.get('folder'),body:options.body,
          headers:options.headers||{},signal:options.signal};
        state.uploads.push(upload);
        if(state.upload404Once){state.upload404Once=false;return json(404,
          {error:{code:'not_found',message:'Ce fichier ou ce dossier n’est plus disponible.'}});}
        if(state.noVersionOnce===name){state.noVersionOnce='';return json(201,
          {item:{id:'a'.repeat(32),name,kind:'file',size:options.body.size}});}
        if(state.scanOnce[name]){const scan=state.scanOnce[name];delete state.scanOnce[name];return json(201,
          {item:{id:'a'.repeat(32),version:'9'.repeat(32),name,kind:'file',size:options.body.size,scan:{state:scan}}});}
        if(state.conflictOnce===name){state.conflictOnce='';return json(409,
          {error:{code:'name_conflict',message:'Un fichier ou un dossier porte déjà ce nom.'},
            item:{id:'a'.repeat(32),version:'9'.repeat(32),name,kind:'file'}});}
        if(state.quotaOnce===name){state.quotaOnce='';return json(413,
          {error:{code:'quota_exceeded',message:'Le quota de Mes fichiers est atteint.'}});}
        state.count++;
        const id=state.count.toString(16).padStart(32,'0');
        const version=(state.count+15).toString(16).padStart(32,'f');
        state.lastUpload={id,version,name};
        return json(201,{item:{id,version,name,kind:'file',size:options.body.size}});
      }
      if(url==='/v1/workspace/action'){
        const body=JSON.parse(options.body);
        return json(200,{text:'Contenu extrait de '+body.title});
      }
      throw new Error('Route de test inconnue : '+url);
    }};
  context.window=context;context.globalThis=context;
  context.document={createElement:element,body:element('body'),
    querySelector:()=>element('section'),getElementById:()=>null};
  context.$=id=>{if(!registry.has(id)){const item=element('#'+id);item.id=id;registry.set(id,item);}return registry.get(id);};
  context.busy=false;context.connected=true;context.config={key:'fixture'};
  context.conversationLocked=()=>false;context.conversationModelAvailable=()=>true;
  context.buttons=()=>{};context.drawLibrary=()=>{};context.error=message=>{context.lastError=message;};
  context.api=async(path,body)=>({text:'Contenu extrait de '+body.title});
  const source=fs.readFileSync(path.join(__dirname,'attachments.js'),'utf8')
    +'\n;globalThis.__test={attachmentValid,attachmentNameValid,chatRequestContent,personalEntry,personalListing,personalLoad,personalPickerAdd,personalDownload,attachmentCapabilities,attachmentSelect,attachmentButtons,attachmentDraw,attachmentUniqueName,personalSelected:personalFilesSelected,attachments:()=>chatAttachments};';
  vm.runInContext(source,vm.createContext(context),{filename:'attachments.js'});
  return {test:context.__test,context,registry,state};
}

function file(name,size,type=''){
  return new File([new Uint8Array(size)],name,{type});
}

(async()=>{
  const {test,context,state}=await load();

  // Opaque version references only: never a path, never the file content.
  const ref='a'.repeat(32),version='b'.repeat(32),item='c'.repeat(32);
  const combined=item+'-'+version;
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'devis.pdf',ref:combined,item}]}),true);
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'devis.pdf',ref:'../secret'}]}),false);
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'devis.pdf',ref:combined,text:'contenu'}]}),false);
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'devis.pdf',ref:combined,item:'../../x'}]}),false);
  const content=test.chatRequestContent({role:'user',content:'Lis ce fichier',attachments:[{kind:'personal',name:'devis.pdf',ref:combined,item}]});
  assert.equal(content,'Lis ce fichier\n\n[[kiara-personal:'+combined+']]');
  assert.equal(content.includes('Privé'),false);

  // A personal display name may reach 255 characters; direct pieces stay at 180.
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'a'.repeat(255),ref:combined,item}]}),true);
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'a'.repeat(256),ref:combined,item}]}),false);
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'file',name:'a'.repeat(181),text:'x'}]}),false);

  // Unknown formats stay attachable; the server reports the reading limit.
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'archive.zip',ref:combined,item}]}),true);

  // Listing keeps the opaque version separate from the download item.
  const parsed=test.personalListing({folder:'dossier-1',path:[{id:'',name:'Mes fichiers'},{id:'dossier-1',name:'Archives'}],
    items:[{id:item,version,name:'devis.pdf',size:2048},{id:'d'.repeat(32),kind:'folder',name:'2025'}]});
  assert.equal(parsed.items[0].ref,combined);
  assert.equal(parsed.items[0].item,item);
  assert.equal(parsed.items[0].scan,'clean');
  assert.equal(parsed.items[1].kind,'folder');

  // Loading uses the account's personal API and adds only opaque references.
  await test.personalLoad('');
  test.personalSelected.set(combined,{kind:'file',ref:combined,item,name:'devis.pdf'});
  test.personalPickerAdd();
  assert.equal(test.attachments().length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(test.attachments()[0])),{kind:'personal',name:'devis.pdf',ref:combined,item});
  assert.equal(JSON.stringify(test.attachments()).includes('Blob'),false);

  // Removing before sending is the existing chip action.
  test.attachments().splice(0,1);
  assert.equal(test.attachments().length,0);

  // Windows and web keep no accept filter and offer every file.
  test.attachmentCapabilities({images:false,files:[]});
  assert.equal(Boolean(context.$('chat-file-input').accept),false);
  assert.equal(context.$('attach-file').disabled,false);
  test.attachmentCapabilities({images:true,files:['txt','md','pdf','docx']});
  assert.equal(Boolean(context.$('chat-file-input').accept),false);

  // Small TXT keeps the historic direct extraction path.
  let input={files:[file('note.txt',7,'text/plain')],value:'chargé'};
  await test.attachmentSelect(input);
  assert.equal(input.value,'');
  assert.equal(test.attachments().length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(test.attachments()[0])),{kind:'file',name:'note.txt',text:'Contenu extrait de note.txt'});
  assert.equal(state.uploads.length,0);

  // Every other file is deposited as a raw stream, never as base64.
  test.attachments().splice(0);
  state.uploads.length=0;
  input={files:[file('gros.txt',2*1024*1024+1,'text/plain')]};
  await test.attachmentSelect(input);
  assert.equal(state.uploads.length,1);
  const streamed=state.uploads[0];
  assert.equal(streamed.folder,state.folder);
  assert.equal(streamed.name,'gros.txt');
  assert.equal(streamed.body instanceof File,true);
  assert.equal(streamed.body.size,2*1024*1024+1);
  assert.equal(streamed.headers['Content-Type'],'application/octet-stream');
  assert.equal(streamed.signal,undefined);
  const deposited=test.attachments()[0];
  assert.equal(deposited.kind,'personal');
  assert.equal(deposited.name,'gros.txt');
  assert.equal(deposited.ref,state.lastUpload.id+'-'+state.lastUpload.version);
  assert.equal(deposited.item,state.lastUpload.id);
  assert.equal(test.attachmentValid({role:'user',attachments:[deposited]}),true);
  assert.equal(state.commands,1);

  // The + button opens the unfiltered input and its change handler deposits.
  test.attachments().splice(0);
  state.uploads.length=0;
  const picker=context.$('chat-file-input');
  picker.files=[file('bouton.xlsx',64,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')];
  picker.value='chargé';
  context.$('attach-file').click();
  assert.equal(picker.clicked,true);
  await picker.onchange();
  assert.equal(picker.value,'');
  assert.equal(test.attachments().length,1);
  assert.equal(test.attachments()[0].name,'bouton.xlsx');

  // A spreadsheet and an arbitrary format follow the same deposit route.
  test.attachments().splice(0);
  state.uploads.length=0;
  await test.attachmentSelect({files:[file('budget.xlsx',64,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')]});
  await test.attachmentSelect({files:[file('archive.dat',64)]});
  assert.equal(state.uploads.length,2);
  assert.equal(state.commands,1);
  assert.deepEqual([...test.attachments()].map(a=>a.kind),['personal','personal']);
  assert.equal(test.attachments().every(a=>test.attachmentValid({role:'user',attachments:[a]})),true);
  assert.equal(test.attachments().some(a=>a.name.includes(' (2)')),false);

  // A name conflict gets a unique suffix; the visible name stays the original.
  test.attachments().splice(0);
  state.uploads.length=0;
  state.conflictOnce='rapport.xlsx';
  await test.attachmentSelect({files:[file('rapport.xlsx',64)]});
  assert.deepEqual(state.uploads.map(u=>u.name),['rapport.xlsx','rapport (2).xlsx']);
  assert.equal(state.uploads.some(u=>u.url.includes('replace')),false);
  assert.equal(test.attachments().length,1);
  assert.equal(test.attachments()[0].name,'rapport.xlsx');
  assert.equal(test.attachments()[0].ref,state.lastUpload.id+'-'+state.lastUpload.version);

  // Quota refusal is reported exactly and nothing is attached before success.
  test.attachments().splice(0);
  state.quotaOnce='quota.xlsx';
  context.lastError='';
  await test.attachmentSelect({files:[file('quota.xlsx',64)]});
  assert.equal(test.attachments().length,0);
  assert.match(context.lastError.message,/Le quota de Mes fichiers est atteint\./);

  // A partially failed batch keeps the pieces already attached.
  test.attachments().splice(0);
  state.quotaOnce='refus.xlsx';
  context.lastError='';
  await test.attachmentSelect({files:[file('ok.xlsx',64),file('refus.xlsx',64)]});
  assert.equal(test.attachments().length,1);
  assert.equal(test.attachments()[0].name,'ok.xlsx');
  assert.match(context.lastError.message,/Le quota de Mes fichiers est atteint\./);

  // Four pieces maximum, before any transfer.
  test.attachments().splice(0);
  context.lastError='';
  await test.attachmentSelect({files:[file('a.dat',4),file('b.dat',4),file('c.dat',4),file('d.dat',4),file('e.dat',4)]});
  assert.equal(test.attachments().length,0);
  assert.match(context.lastError.message,/Maximum quatre pièces jointes/);

  // Android keeps its historic filter and direct reading path.
  context.platformCapabilities={platform:'android'};
  test.attachmentCapabilities({images:true,files:['txt','md','pdf','docx']});
  assert.equal(context.$('chat-file-input').accept,'.txt,.md,.pdf,.docx,image/png,image/jpeg,image/webp');
  test.attachments().splice(0);
  state.uploads.length=0;
  context.lastError='';
  await test.attachmentSelect({files:[file('gros.txt',2*1024*1024+1,'text/plain')]});
  assert.equal(test.attachments().length,0);
  assert.equal(state.uploads.length,0);
  assert.match(context.lastError.message,/2 Mo/);
  context.lastError='';
  await test.attachmentSelect({files:[file('budget.xlsx',64)]});
  assert.equal(test.attachments().length,0);
  assert.equal(state.uploads.length,0);
  assert.match(context.lastError.message,/Formats acceptés/);
  context.platformCapabilities={platform:'windows'};
  test.attachmentCapabilities({images:true,files:['txt','md','pdf','docx']});

  // An inline image that would breach the 6 MiB JSON cap is deposited, never refused.
  test.attachments().splice(0);
  state.uploads.length=0;
  await test.attachmentSelect({files:[file('vue1.png',2*1024*1024,'image/png'),file('vue2.png',2*1024*1024,'image/png')]});
  assert.deepEqual([...test.attachments()].map(a=>a.kind),['image','image']);
  assert.equal(state.uploads.length,0);
  assert.equal(new TextEncoder().encode(JSON.stringify([...test.attachments()])).length<=6*1024*1024,true);
  context.lastError='';
  await test.attachmentSelect({files:[file('vue3.png',2*1024*1024,'image/png')]});
  assert.equal(test.attachments().length,3);
  assert.equal(test.attachments()[2].kind,'personal');
  assert.equal(state.uploads.length,1);
  assert.equal(state.uploads[0].body instanceof File,true);
  assert.equal(new TextEncoder().encode(JSON.stringify([...test.attachments()])).length<=6*1024*1024,true);

  // In a project conversation the personal fallback is never automatic.
  test.attachments().splice(2,1);
  state.uploads.length=0;
  context.kiaraPersonalFilesAllowed=()=>false;
  context.lastError='';
  await test.attachmentSelect({files:[file('vue4.png',2*1024*1024,'image/png')]});
  assert.equal(state.uploads.length,0);
  assert.equal(test.attachments().length,2);
  assert.match(context.lastError.message,/6 Mo/);
  context.lastError='';
  await test.attachmentSelect({files:[file('projet.dat',64)]});
  assert.equal(state.uploads.length,0);
  assert.match(context.lastError.message,/partagez explicitement/);
  context.kiaraPersonalFilesAllowed=()=>true;

  // A deposit is attached only with a confirmed item+version and a clean scan.
  test.attachments().splice(0);
  state.uploads.length=0;
  state.noVersionOnce='sans-version.dat';
  context.lastError='';
  await test.attachmentSelect({files:[file('sans-version.dat',64)]});
  assert.equal(test.attachments().length,0);
  assert.match(context.lastError.message,/enregistré/);
  state.scanOnce={'en-controle.dat':'pending'};
  context.lastError='';
  await test.attachmentSelect({files:[file('en-controle.dat',64)]});
  assert.equal(test.attachments().length,0);
  assert.match(context.lastError.message,/antivirus/);

  // A vanished attachment folder is refreshed at root and recreated without losing the file.
  test.attachments().splice(0);
  state.uploads.length=0;
  state.folderExists=false;
  state.upload404Once=true;
  const commandsBefore=state.commands;
  await test.attachmentSelect({files:[file('retrouve.dat',64)]});
  assert.equal(test.attachments().length,1);
  assert.equal(test.attachments()[0].kind,'personal');
  assert.equal(state.commands,commandsBefore+1);
  assert.equal(state.folderExists,true);
  assert.equal(state.uploads.length,2);
  assert.equal(state.uploads[1].body instanceof File,true);

  // A unique name never exceeds 255 characters, even with an extreme extension.
  assert.equal(test.attachmentUniqueName('a.'+'b'.repeat(253),2).length<=255,true);
  assert.equal(test.attachmentUniqueName('rapport.xlsx',2),'rapport (2).xlsx');

  // The picker joins only complete versioned references with a clean scan.
  test.attachments().splice(0);
  test.personalSelected.set(item,{kind:'personal',name:'sans-version.pdf',ref:item,item,scan:'clean'});
  context.lastError='';
  test.personalPickerAdd();
  assert.equal(test.attachments().length,0);
  assert.equal(Boolean(context.lastError),true);
  test.personalSelected.clear();
  test.personalSelected.set(combined,{kind:'personal',name:'en-controle.pdf',ref:combined,item,scan:'pending'});
  test.personalPickerAdd();
  assert.equal(test.attachments().length,0);
  test.personalSelected.clear();

  // Download stays inert and uses the authenticated relay.
  context.lastError='';
  let downloaded=null;
  context.fetch=async (url,options)=>{downloaded={url,options};return {ok:true,status:200,headers:{get:()=> 'application/octet-stream'},blob:async()=>new Blob()};};
  await test.personalDownload({kind:'personal',name:'devis.pdf',ref:combined,item});
  assert.equal(Boolean(context.lastError),false);
  assert.equal(downloaded.url,'/v1/personal-files/content/'+item+'?version='+version);
  assert.equal(downloaded.options.headers.Authorization,'Bearer fixture');

  // Downloading shows a visible status with the name, then returns to sr-only.
  context.lastError='';
  const help=context.$('attachment-help');
  help.className='sr-only';
  let visible=null;
  context.fetch=async (url,options)=>{visible={className:help.className,text:help.textContent};
    return {ok:true,status:200,headers:{get:()=> 'application/octet-stream'},blob:async()=>new Blob()};};
  await test.personalDownload({kind:'personal',name:'contrat.pdf',ref:combined,item});
  assert.equal(visible.className,'');
  assert.match(visible.text,/contrat\.pdf/);
  assert.equal(help.className,'sr-only');

  // The personal chip announces a local reading of Mes fichiers.
  const personalChip=test.attachmentDraw(element('div'),[{kind:'personal',name:'devis.pdf',ref:combined,item}]).children[0];
  assert.equal(personalChip.children[0].textContent,'Mes fichiers');
  assert.match(personalChip.children[0].title,/locale/);

  // A project conversation cannot open the personal picker.
  context.kiaraPersonalFilesAllowed=()=>false;
  test.attachmentButtons();
  assert.equal(context.$('attach-personal').disabled,true);
  context.kiaraPersonalFilesAllowed=()=>true;
  test.attachmentButtons();
  assert.equal(context.$('attach-personal').disabled,false);

  console.log('Mes fichiers UI: dépôt brut, conflit, refus, limite et références opaques vérifiés.');
})().catch(error=>{console.error(error);process.exit(1);});
