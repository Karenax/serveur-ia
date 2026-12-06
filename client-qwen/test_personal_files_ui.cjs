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
    addEventListener(){},remove(){},focus(){},click(){this.clicked=true;},
    showModal(){this.open=true;},close(){this.open=false;},querySelector(){return null;}};
}

async function load(){
  const registry=new Map();
  const clicks=[];
  const context={console,setTimeout,clearTimeout,Map,URL:{createObjectURL:()=>'blob:fictif',revokeObjectURL(){}},
    Blob:class{},TextEncoder,AbortSignal:{timeout:()=>undefined},
    fetch:async(url,options)=>({ok:true,status:200,headers:{get:()=> 'application/json'},
      json:async()=>({folder:'',path:[{id:'',name:'Mes fichiers'}],usage:{used:0,quota:1},
        items:[{id:'c'.repeat(32),version:'b'.repeat(32),name:'devis.pdf',size:2048},{id:'d'.repeat(32),kind:'folder',name:'Archives'}]}),
      text:async()=>'',blob:async()=>new Blob()})};
  context.window=context;context.globalThis=context;
  context.document={createElement:element,body:element('body'),
    querySelector:()=>element('section'),getElementById:()=>null};
  context.$=id=>{if(!registry.has(id)){const item=element('#'+id);item.id=id;registry.set(id,item);}return registry.get(id);};
  context.busy=false;context.connected=true;context.config={key:'fixture'};
  context.conversationLocked=()=>false;context.conversationModelAvailable=()=>true;
  context.buttons=()=>{};context.drawLibrary=()=>{};context.error=message=>{context.lastError=message;};
  context.api=async()=>({text:'fichier local'});
  const source=fs.readFileSync(path.join(__dirname,'attachments.js'),'utf8')
    +'\n;globalThis.__test={attachmentValid,chatRequestContent,personalEntry,personalListing,personalLoad,personalPickerAdd,personalDownload,personalSelected:personalFilesSelected,attachments:()=>chatAttachments,attachmentButtons};';
  vm.runInContext(source,vm.createContext(context),{filename:'attachments.js'});
  return {test:context.__test,context,registry,clicks};
}

(async()=>{
  const {test,context}=await load();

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

  // Unknown formats stay attachable; the server reports the reading limit.
  assert.equal(test.attachmentValid({role:'user',attachments:[{kind:'personal',name:'archive.zip',ref:combined,item}]}),true);

  // Listing keeps the opaque version separate from the download item.
  const listing=test.personalListing({folder:'dossier-1',path:[{id:'',name:'Mes fichiers'},{id:'dossier-1',name:'Archives'}],
    items:[{id:item,version,name:'devis.pdf',size:2048},{id:'d'.repeat(32),kind:'folder',name:'2025'}]});
  assert.equal(listing.items[0].ref,combined);
  assert.equal(listing.items[0].item,item);
  assert.equal(listing.items[0].scan,'clean');
  assert.equal(listing.items[1].kind,'folder');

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

  // Download stays inert and uses the authenticated relay.
  let downloaded=null;
  context.fetch=async (url,options)=>{downloaded={url,options};return {ok:true,status:200,headers:{get:()=> 'application/octet-stream'},blob:async()=>new Blob()};};
  await test.personalDownload({kind:'personal',name:'devis.pdf',ref:combined,item});
  assert.equal(Boolean(context.lastError),false);
  assert.equal(downloaded.url,'/v1/personal-files/content/'+item+'?version='+version);
  assert.equal(downloaded.options.headers.Authorization,'Bearer fixture');

  // A project conversation cannot open the personal picker.
  context.kiaraPersonalFilesAllowed=()=>false;
  test.attachmentButtons();
  assert.equal(context.$('attach-personal').disabled,true);
  context.kiaraPersonalFilesAllowed=()=>true;
  test.attachmentButtons();
  assert.equal(context.$('attach-personal').disabled,false);

  console.log('Mes fichiers UI: références opaques, formats arbitraires, retrait et compte personnel vérifiés.');
})().catch(error=>{console.error(error);process.exit(1);});
