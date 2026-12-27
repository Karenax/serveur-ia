/* Navigation par onglets et vue Images : contrat JSON, repli ancien backend, brouillons. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),zlib=require('node:zlib'),{execFileSync}=require('node:child_process');
const {chromium,options}=require('./browser_test_support.cjs');
const root=__dirname,read=name=>fs.readFileSync(path.join(root,name),'utf8');
const script=name=>'<script nonce="qa">'+read(name).replaceAll('</script','<\\/script')+'</script>';
const windows=read('chat.html').replace('__UI_CSS__',read('ui.css')).replace('</head>',()=>script('vendor/markdown-it.min.js')+script('markdown.js')+'</head>').replace('</body>',()=>read('workspace.html')+['ui.js','attachments.js','corrector.js','selection.js','thinking.js','voice.js','conversation.js','project-conversation.js'].map(script).join('')+'</body>');
const python=process.env.PYTHON_EXE||path.join(root,'../toolchain/eg2-python/Scripts/python.exe');
const modern=execFileSync(python,['-B','-c',
  "import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from kiara_shared.conversation_shell import modern_chat; root=Path(sys.argv[2]); print(modern_chat(sys.stdin.read(), (root / 'kiara-shell.html').read_text(encoding='utf-8')),end='')",
  path.join(root,'../shared'),root],{input:windows,encoding:'utf8',maxBuffer:6e6,env:{...process.env,PYTHONIOENCODING:'utf-8'}});
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function crc32(buffer){let value=0xffffffff;for(const byte of buffer){value^=byte;for(let bit=0;bit<8;bit++)value=(value>>>1)^(0xedb88320&-(value&1));}return (value^0xffffffff)>>>0;}
function pngChunk(type,data){const length=Buffer.alloc(4);length.writeUInt32BE(data.length,0);const name=Buffer.from(type);const crc=Buffer.alloc(4);crc.writeUInt32BE(crc32(Buffer.concat([name,data])),0);return Buffer.concat([length,name,data,crc]);}
function tallPng(width,height){const header=Buffer.alloc(13);header.writeUInt32BE(width,0);header.writeUInt32BE(height,4);header[8]=8;header[9]=2;const row=Buffer.alloc(1+width*3);for(let x=0;x<width;x++){row[1+x*3]=46;row[2+x*3]=122;row[3+x*3]=82;}const raw=Buffer.concat(Array.from({length:height},()=>row));return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),pngChunk('IHDR',header),pngChunk('IDAT',zlib.deflateSync(raw)),pngChunk('IEND',Buffer.alloc(0))]).toString('base64');}
const PNG=tallPng(360,640);
const chatA='11111111-1111-4111-8111-111111111111',chatB='22222222-2222-4222-8222-222222222222';

function parameters(){
  return {
    model:'Qwen Image 2.1',
    defaults:{negative_prompt:'',width:512,height:512,steps:25,cfg:1,sampler_name:'euler',scheduler:'simple',denoise:1,seed:null,cache_device:'auto',cache_dtype:'default'},
    samplers:['euler','dpmpp_2m'],
    schedulers:['simple','karras'],
    cache_devices:['auto','gpu','cpu','off'],
    cache_dtypes:['default','int8','int4']
  };
}

async function main(){
  const config={key:'image-workspace-test',model:'Kiara-test',version:'test',storage:'image-workspace-test',platform:'windows'};
  const state={history:{currentId:chatA,conversations:[
    {id:chatA,title:'Atelier visuel',messages:[{role:'user',content:'Une question.'},{role:'assistant',content:'Une réponse.'}]},
    {id:chatB,title:'Autre discussion',messages:[{role:'user',content:'Deuxième question.'},{role:'assistant',content:'Deuxième réponse.'}]}
  ]},revision:'1',preferences:{},parameters:parameters(),jobs:[],imageCalls:[],failCreate:false,legacy:false,listDelay:0};
  const json=(res,value)=>{res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'});res.end(JSON.stringify(value));};
  const server=http.createServer(async(req,res)=>{
    let raw='';for await(const chunk of req)raw+=chunk;const body=raw?JSON.parse(raw):{};
    if(req.url==='/'){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});return res.end(modern.replace('__CONFIG__',JSON.stringify(config)).replaceAll('__NONCE__','qa'));}
    if(req.headers.authorization!=='Bearer '+config.key){res.writeHead(401);res.end();return;}
    if(req.url==='/client/state')return json(res,{version:config.version,profile_required:false,profile:{name:'Test'},preferences:state.preferences,update:{available:false,busy:false,phase:'current',message:'À jour'},endpoint:'https://example.test',internet_endpoint:'example.test:51820',local_api:'http://127.0.0.1/v1',key:config.key,history:{message:'Enregistré',needs_merge:false},connection:{connected:true,connection_required:false,model:config.model,transport:'https',endpoint:'https://example.test',checked_at:Date.now()/1000}});
    if(req.url==='/client/history'&&req.method==='GET')return json(res,{history:state.history,revision:state.revision});
    if(req.url==='/client/history/sync')return json(res,{history:state.history,revision:state.revision,message:'Synchronisé'});
    if(req.url==='/client/history')return json(res,{saved:true,revision:state.revision});
    if(req.url==='/client/history/flush')return json(res,{saved:true});
    if(req.url==='/client/preferences'){state.preferences=body;return json(res,{saved:true});}
    if(req.url==='/client/draft')return json(res,{draft:null});
    if(req.url==='/client/integrations')return json(res,{apps:[]});
    if(req.url==='/client/voice'||req.url==='/client/conversation')return json(res,{phase:'idle',installed:false});
    if(req.url==='/v1/models')return json(res,{source:'test',default_model:config.model,data:[{id:config.model,name:'Modèle de test',provider:'Test',available:true,capabilities:{thinking:false,context_length:4096}}]});
    if(req.url==='/v1/status')return json(res,{protocol:4,agent_protocol:4,command_nonce_version:1,server_time_ms:Date.now(),conversation_images:true});
    if(req.url==='/v1/workspace')return json(res,{projects:[],jobs:[]});
    if(req.url==='/v1/notifications')return json(res,{items:[],unread:0});
    if(req.url==='/v1/context')return json(res,{tokens:15,capacity:4096});
    if(req.url==='/v1/agent/action')return json(res,{request_id:body.request_id,conversation_id:body.conversation_id,status:'unknown'});
    if(req.url==='/v1/conversation-images'){
      state.imageCalls.push(body);
      if(body.action==='list'&&state.listDelay)await new Promise(resolve=>setTimeout(resolve,state.listDelay));
      if(body.action==='list')return json(res,state.legacy?{jobs:state.jobs}:{jobs:state.jobs,parameters:state.parameters});
      if(body.action==='image')return json(res,{png:PNG});
      if(body.action==='create'){
        if(state.failCreate){state.failCreate=false;res.writeHead(503,{'Content-Type':'application/json'});return res.end(JSON.stringify({error:{message:'Le service d’images est momentanément indisponible.'}}));}
        const job={id:'job-'+state.jobs.length,prompt:body.prompt,state:'queued',settings:body.settings,seed:body.settings?.seed??123456,mode:body.source?'edit':'create'};
        state.jobs=[job,...state.jobs];
        return json(res,state.legacy?{jobs:state.jobs}:{jobs:state.jobs,parameters:state.parameters});
      }
    }
    return json(res,{});
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const browser=await chromium.launch(options);
  try{
    const page=await browser.newPage({viewport:{width:1280,height:720}}),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    const ready=()=>page.waitForFunction(()=>connected&&historyReady&&!historySyncPending&&!busy);
    const openImages=async()=>{
      const tab=page.locator('#workspace-view-tabs [data-view-tab="images"]');
      await page.waitForFunction(()=>!document.querySelector('#workspace-view-tabs [data-view-tab="images"]')?.disabled);
      await tab.click();
      await page.waitForFunction(()=>historyView==='images');
      assert.equal(await page.isVisible('[data-view="images"]'),true);
    };
    await page.goto('http://127.0.0.1:'+server.address().port+'/');
    await page.waitForSelector('#send:not([disabled])');await ready();
    assert.equal(await page.isVisible('#workspace-view-tabs'),true,'Les trois vues sont proposées dans la barre du haut');
    assert.deepEqual(await page.locator('#workspace-view-tabs [data-view-tab]').allTextContents(),['Conversations','Correcteur','Créer une image','Modifier une image']);
    assert.equal(await page.locator('#create-image').count(),0,'L’ancien bouton du composeur est retiré');
    assert.equal(await page.locator('#image-creator').count(),0,'Le dialogue image est remplacé par une vue');

    await page.getByRole('button',{name:'Correcteur',exact:true}).click();
    assert.equal(await page.isVisible('[data-view="corrector"]'),true);
    assert.equal(await page.locator('.conversation-toolbar').getByRole('button',{name:'Correcteur',exact:true}).count(),0,'Correcteur ne figure plus dans la seconde barre');
    await page.fill('#corrector-text','Brouillon de correction à conserver.');
    await openImages();
    const layout=await page.evaluate(()=>{
      const pane=document.querySelector('[data-view="images"]'),workspace=document.querySelector('.workspace'),app=document.querySelector('.app'),box=pane.getBoundingClientRect();
      return {inWorkspace:workspace.contains(pane),inApp:app.contains(pane),width:box.width,height:box.height,left:box.left,top:box.top,right:box.right,bottom:box.bottom,viewportWidth:innerWidth,viewportHeight:innerHeight};
    });
    assert.equal(layout.inWorkspace,true,'La vue Images est dans l’espace de travail');
    assert.equal(layout.inApp,true,'La vue Images reste dans l’application');
    assert(layout.width>0&&layout.height>0,'La vue Images occupe une zone visible');
    assert(layout.left>=0&&layout.top>=0&&layout.right<=layout.viewportWidth&&layout.bottom<=layout.viewportHeight,'La vue Images reste dans la fenêtre visible');
    await page.waitForFunction(()=>!document.getElementById('image-settings').hidden);
    assert.equal(await page.isVisible('#image-settings'),true,'Les réglages avancés suivent le contrat du serveur');
    assert.match(await page.textContent('#image-advanced .image-help'),/pendant la génération/,'Le texte du cache décrit son effet réel');
    await page.getByRole('button',{name:'Correcteur',exact:true}).click();
    assert.equal(await page.inputValue('#corrector-text'),'Brouillon de correction à conserver.','Le brouillon du correcteur survit au changement de vue');
    await openImages();

    const creates=()=>state.imageCalls.filter(call=>call.action==='create');
    await page.fill('#image-description','Une image de contrôle.');
    await page.fill('#image-width','500');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('largeur'));
    assert.equal(creates().length,0,'Une dimension hors pas de 32 ne part pas au serveur');
    await page.fill('#image-width','1024');await page.fill('#image-height','768');
    await page.fill('#image-negative','flou, texte');
    await page.fill('#image-steps','30');await page.fill('#image-cfg','7');await page.fill('#image-denoise','0.9');
    await page.uncheck('#image-seed-random');await page.fill('#image-seed','42');
    await page.selectOption('#image-sampler','dpmpp_2m');await page.selectOption('#image-scheduler','karras');
    await page.click('#image-advanced summary');
    await page.selectOption('#image-cache-device','gpu');await page.selectOption('#image-cache-dtype','int4');
    await page.fill('#image-description','Un bureau lumineux au lever du soleil.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('envoyée'));
    const first=creates().at(-1);
    assert.equal(first.conversation,chatA,'L’image reste liée à la conversation personnelle');
    assert.match(first.request,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    assert.deepEqual(first.settings,{negative_prompt:'flou, texte',width:1024,height:768,steps:30,cfg:7,sampler_name:'dpmpp_2m',scheduler:'karras',denoise:0.9,seed:42,cache_device:'gpu',cache_dtype:'int4'});
    assert(Buffer.byteLength(JSON.stringify(first),'utf8')<=8192,'La demande reste sous la limite du serveur');

    state.jobs=state.jobs.map(job=>({...job,state:'ready'}));
    await page.click('#image-refresh');
    await page.waitForFunction(()=>document.getElementById('image-preview-result')?.src.startsWith('data:image/png;base64,'));
    assert((await page.getAttribute('#image-download','href')).startsWith('data:image/png;base64,'));
    assert((await page.textContent('#image-preview-settings')).includes('1024 × 768'));

    /* Une relance à contenu identique ne réécrit ni l’aperçu, ni ses réglages,
       ni le libellé de progression (aucune annonce répétée). */
    await page.evaluate(()=>{
      window.__previewMutations={settings:0,label:0,caption:0,src:0,hidden:0};
      const watch=(selector,key,options)=>{const element=document.getElementById(selector);if(element)new MutationObserver(rows=>{window.__previewMutations[key]+=rows.length;}).observe(element,options);};
      watch('image-preview-settings','settings',{childList:true,subtree:true,characterData:true});
      watch('image-preview-progress-label','label',{childList:true,subtree:true,characterData:true});
      watch('image-preview-caption','caption',{childList:true,subtree:true,characterData:true});
      watch('image-preview-result','src',{attributes:true,attributeFilter:['src']});
      watch('image-preview-progress','hidden',{attributes:true,attributeFilter:['hidden']});
    });
    const captionNode=await page.evaluate(()=>{window.__captionNode=document.getElementById('image-preview-caption').firstChild;return true;});
    assert(captionNode,'La légende de l’aperçu est présente');
    await page.click('#image-refresh');
    await page.waitForTimeout(400);
    assert.deepEqual(await page.evaluate(()=>window.__previewMutations),{settings:0,label:0,caption:0,src:0,hidden:0},'Une relance identique ne modifie pas le DOM de l’aperçu');
    assert.equal(await page.evaluate(()=>document.getElementById('image-preview-caption').firstChild===window.__captionNode),true,'La légende conserve le même nœud de texte');

    /* Enregistrement du PNG affiché : commande native, double clic, annulation,
       erreur réelle, ancien client Tauri et repli web. */
    const downloads=[];
    page.on('download',item=>downloads.push(item));
    const restored=()=>page.waitForFunction(()=>document.getElementById('image-download').textContent==='Télécharger le PNG');
    await page.evaluate(()=>{
      window.__nativeCalls=[];
      window.__TAURI__={core:{invoke:async(name,args)=>{window.__nativeCalls.push({name,args});return true;}}};
    });
    await page.click('#image-download');
    await page.waitForFunction(()=>window.__nativeCalls.length===1);
    const native=await page.evaluate(()=>window.__nativeCalls[0]);
    assert.equal(native.name,'image_enregistrer_png','Le clic appelle la commande native du Bureau');
    assert.deepEqual(Object.keys(native.args).sort(),['contenu','nom'],'La commande ne reçoit ni chemin ni autre champ');
    assert.equal(native.args.nom,'image-kiara.png');
    assert.equal(native.args.contenu,PNG,'Le contenu transmis est le base64 exact du PNG affiché');
    await restored();
    assert.match(await page.textContent('#image-preview-status'),/enregistrée/);
    assert.equal(downloads.length,0,'Le client natif n’ouvre pas de téléchargement web');
    assert(/\/$/.test(page.url()),'Le clic ne quitte pas la vue');

    await page.evaluate(()=>{
      window.__nativeCalls=[];
      window.__slowNative=new Promise(resolve=>{window.__resolveNative=resolve;});
      window.__TAURI__={core:{invoke:async(name,args)=>{window.__nativeCalls.push({name,args});return window.__slowNative;}}};
    });
    await page.evaluate(()=>document.getElementById('image-download').click());
    await page.evaluate(()=>document.getElementById('image-download').click());
    await page.waitForTimeout(150);
    assert.equal(await page.evaluate(()=>window.__nativeCalls.length),1,'Un double clic n’enregistre qu’une fois');
    await page.evaluate(()=>window.__resolveNative(false));
    await restored();
    assert.equal(await page.textContent('#image-preview-status'),'','Une annulation d’enregistrement reste silencieuse');

    await page.evaluate(()=>{window.__TAURI__={core:{invoke:async()=>{throw new Error('Impossible d’écrire l’image dans ce dossier.');}}};});
    await page.click('#image-download');
    await page.waitForFunction(()=>document.getElementById('image-preview-status').textContent.includes('Impossible d’écrire'));
    await restored();
    assert.equal(downloads.length,0,'Un échec natif n’est pas masqué par un téléchargement web');

    await page.evaluate(()=>{
      window.showSaveFilePicker=undefined;
      window.__TAURI__={core:{invoke:async()=>{throw new Error('Command image_enregistrer_png not found');}}};
    });
    const legacyDownload=page.waitForEvent('download');
    await page.click('#image-download');
    const legacy=await legacyDownload;
    assert.equal(legacy.suggestedFilename(),'image-kiara.png','L’ancien client Tauri propose le même nom de fichier');
    assert.equal(fs.readFileSync(await legacy.path()).toString('base64'),PNG,'Le repli télécharge les octets du PNG affiché');
    await restored();
    assert.match(await page.textContent('#image-preview-status'),/Téléchargement lancé/,'Le repli annonce un téléchargement, pas une écriture prouvée');

    await page.evaluate(()=>{
      delete window.__TAURI__;
      window.__savedPicker=null;
      window.showSaveFilePicker=async options=>{
        window.__pickerOptions=options;
        return {createWritable:async()=>({write:async blob=>{window.__savedPicker={type:blob.type,bytes:Array.from(new Uint8Array(await blob.arrayBuffer()))};},close:async()=>{}})};
      };
    });
    await page.click('#image-download');
    await page.waitForFunction(()=>window.__savedPicker);
    const picker=await page.evaluate(()=>({options:window.__pickerOptions,saved:window.__savedPicker}));
    assert.equal(picker.options.suggestedName,'image-kiara.png');
    assert.deepEqual(picker.options.types,[{description:'Image PNG',accept:{'image/png':['.png']}}]);
    assert.equal(picker.saved.type,'image/png');
    const pickerBytes=Buffer.from(picker.saved.bytes);
    assert.equal(pickerBytes.readUInt32BE(16),360,'Le portail écrit les dimensions réelles du PNG');
    assert.equal(pickerBytes.readUInt32BE(20),640);
    assert.equal(pickerBytes.toString('base64'),PNG);
    await restored();
    assert.match(await page.textContent('#image-preview-status'),/enregistrée/);

    /* Une erreur d’écriture après ouverture du picker reste explicite : pas de
       second téléchargement qui masquerait l’échec. */
    await page.evaluate(()=>{
      window.__aborted=false;
      window.showSaveFilePicker=async()=>({createWritable:async()=>({write:async()=>{const error=new Error('Le disque est plein.');error.name='QuotaExceededError';throw error;},close:async()=>{},abort:async()=>{window.__aborted=true;}})});
    });
    const downloadsBeforeWriteFailure=downloads.length;
    await page.click('#image-download');
    await page.waitForFunction(()=>document.getElementById('image-preview-status').textContent.includes('disque est plein'));
    await restored();
    assert.equal(downloads.length,downloadsBeforeWriteFailure,'Une erreur d’écriture du picker ne déclenche pas de repli téléchargement');
    assert.equal(await page.evaluate(()=>window.__aborted),true,'Le fichier partiel est abandonné après l’échec d’écriture');
    assert.doesNotMatch(await page.textContent('#image-preview-status'),/Téléchargement lancé/);

    await page.evaluate(()=>{window.showSaveFilePicker=async()=>{const error=new Error('dialogue annulé');error.name='AbortError';throw error;};});
    await page.click('#image-download');
    await restored();
    assert.equal(await page.textContent('#image-preview-status'),'','Annuler le dialogue système ne produit pas d’erreur');
    await page.evaluate(()=>{delete window.showSaveFilePicker;});

    /* Iframe « Conversations » de même origine : le pont du cadre existe mais
       ne répond jamais ; le pont de la fenêtre principale doit recevoir le PNG
       exact et l’interface du cadre revenir à son état normal. */
    await page.evaluate(()=>{
      window.__parentCalls=[];
      window.__TAURI__={core:{invoke:async(name,args)=>{window.__parentCalls.push({name,args});return true;}}};
      const frame=document.createElement('iframe');
      frame.id='conversations-frame';frame.title='Conversations';frame.src='/';
      frame.style.cssText='position:fixed;inset:0;width:1280px;height:720px;border:0;z-index:9999;background:#fff';
      document.body.append(frame);
    });
    const frame=page.frameLocator('#conversations-frame');
    await frame.locator('#workspace-view-tabs [data-view-tab="images"]').click({timeout:20000});
    await frame.locator('[data-view="images"]').waitFor({state:'visible'});
    await frame.locator('#image-refresh').click();
    await page.waitForFunction(()=>document.getElementById('conversations-frame')?.contentWindow?.document.getElementById('image-preview-result')?.getAttribute('src')?.startsWith('data:image/png;base64,'),{timeout:15000});
    await page.evaluate(()=>{
      const win=document.getElementById('conversations-frame').contentWindow;
      win.__childCalls=0;
      win.__TAURI__={core:{invoke:()=>{win.__childCalls+=1;return new Promise(()=>{});}}};
    });
    await frame.locator('#image-download').click();
    await page.waitForFunction(()=>window.__parentCalls.length>0,{timeout:5000});
    const parentCall=await page.evaluate(()=>window.__parentCalls[0]);
    assert.equal(parentCall.name,'image_enregistrer_png','Le pont de la fenêtre principale reçoit la commande');
    assert.equal(parentCall.args.nom,'image-kiara.png');
    assert.equal(parentCall.args.contenu,PNG,'Le parent reçoit le base64 exact du PNG affiché dans l’iframe');
    await page.waitForFunction(()=>document.getElementById('conversations-frame').contentWindow.document.getElementById('image-download').textContent==='Télécharger le PNG',{timeout:5000});
    assert.equal(await page.evaluate(()=>document.getElementById('conversations-frame').contentWindow.__childCalls),0,'Un pont de cadre qui ne répond pas n’est pas utilisé');
    assert.match(await frame.locator('#image-preview-status').textContent(),/enregistrée/);
    await page.evaluate(()=>{document.getElementById('conversations-frame').remove();delete window.__TAURI__;});

    for(const [viewportWidth,viewportHeight] of [[1280,720],[1920,1080],[2560,1440]]){
      await page.setViewportSize({width:viewportWidth,height:viewportHeight});
      await page.waitForTimeout(120);
      const geometry=await page.evaluate(()=>{
        const figure=document.getElementById('image-preview-figure').getBoundingClientRect();
        const historySection=document.querySelector('.image-history-section').getBoundingClientRect();
        const paneElement=document.querySelector('.image-preview-pane'),pane=paneElement.getBoundingClientRect();
        return {figureBottom:figure.bottom,figureTop:figure.top,historyTop:historySection.top,paneTop:pane.top,paneBottom:pane.bottom,paneOverflow:getComputedStyle(paneElement).overflowY};
      });
      assert(geometry.figureTop>=geometry.paneTop-1,'L’aperçu reste dans le panneau');
      assert(geometry.figureBottom<=geometry.historyTop+1,'L’aperçu ne recouvre pas l’historique en '+viewportWidth+'×'+viewportHeight);
      assert.equal(geometry.paneOverflow,'auto','Le panneau droit conserve son défilement en '+viewportWidth+'×'+viewportHeight);
    }
    await page.setViewportSize({width:1280,height:720});

    await page.fill('#image-description','Une seconde image automatique.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('envoyée'));
    await page.waitForFunction(()=>!document.getElementById('image-refresh').disabled);
    await page.click('#image-refresh');
    await page.waitForFunction(()=>/attente|Création en cours/.test(document.getElementById('image-preview-status').textContent));
    assert.equal(await page.isVisible('#image-preview-figure'),false,'Une génération en cours n’affiche pas l’ancienne image');
    state.jobs=state.jobs.map(job=>({...job,state:'ready'}));
    await page.waitForFunction(()=>document.getElementById('image-preview-caption').textContent==='Une seconde image automatique.',{timeout:6000});
    assert((await page.getAttribute('#image-preview-result','src')).startsWith('data:image/png;base64,'),'La nouvelle image prête est affichée automatiquement');

    /* Régression : la progression reste stable et indéterminée pendant les relances,
       sans reconstruire les listes ni déplacer la saisie. */
    state.listDelay=250;
    await page.fill('#image-description','Une image patiente.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>!document.getElementById('image-preview-progress').hidden);
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('envoyée'));
    const progress=await page.evaluate(()=>{
      const el=document.getElementById('image-preview-progress');
      return {role:el.getAttribute('role'),labelledBy:el.getAttribute('aria-labelledby'),valueNow:el.getAttribute('aria-valuenow'),text:document.getElementById('image-preview-progress-label').textContent};
    });
    assert.equal(progress.role,'progressbar','La progression expose un rôle accessible');
    assert.equal(progress.labelledBy,'image-preview-progress-label');
    assert.equal(progress.valueNow,null,'La progression reste indéterminée');
    assert(progress.text.length>0,'La progression porte un libellé lisible');
    assert.equal(await page.isHidden('#image-preview-loading'),true,'Le chargement initial ne revient pas pendant les relances');
    const geometryBefore=await page.evaluate(()=>({stage:document.getElementById('image-preview-stage').getBoundingClientRect().height,historyTop:document.querySelector('.image-history-section').getBoundingClientRect().top}));
    await page.focus('#image-description');
    await page.selectOption('#image-sampler','dpmpp_2m');
    await page.evaluate(()=>document.getElementById('image-refresh').click());
    await page.waitForTimeout(400);
    assert.equal(await page.evaluate(()=>document.activeElement.id),'image-description','Le focus reste dans la description après une relance');
    assert.equal(await page.inputValue('#image-sampler'),'dpmpp_2m','La sélection reste intacte après une relance');
    state.jobs=state.jobs.map(job=>({...job,state:'running'}));
    await page.evaluate(()=>document.getElementById('image-refresh').click());
    await page.waitForTimeout(400);
    assert.equal(await page.isVisible('#image-preview-progress'),true,'La progression reste visible pendant que le rendu tourne');
    assert.equal(await page.isHidden('#image-preview-figure'),true,'Aucune image antérieure ne s’affiche pendant le rendu');
    const geometryAfter=await page.evaluate(()=>({stage:document.getElementById('image-preview-stage').getBoundingClientRect().height,historyTop:document.querySelector('.image-history-section').getBoundingClientRect().top}));
    assert(Math.abs(geometryAfter.stage-geometryBefore.stage)<=1,'La place de l’aperçu reste stable pendant les relances');
    assert(Math.abs(geometryAfter.historyTop-geometryBefore.historyTop)<=1,'L’historique ne se déplace pas pendant les relances');
    state.jobs=state.jobs.map(job=>({...job,state:'ready'}));
    await page.evaluate(()=>document.getElementById('image-refresh').click());
    await page.waitForFunction(()=>document.getElementById('image-preview-progress').hidden,{timeout:6000});
    await page.waitForFunction(()=>document.getElementById('image-preview-caption').textContent==='Une image patiente.',{timeout:6000});
    assert.equal(await page.isVisible('#image-preview-figure'),true,'Le résultat remplace la progression');
    state.listDelay=0;

    /* Une réponse native tardive ne doit pas écrire dans la conversation suivante. */
    await page.evaluate(()=>{
      window.__nativeCalls=[];
      window.__pendingNative=new Promise(resolve=>{window.__resolveNative=resolve;});
      window.__TAURI__={core:{invoke:async(name,args)=>{window.__nativeCalls.push({name,args});return window.__pendingNative;}}};
    });
    await page.click('#image-download');
    await page.waitForFunction(()=>window.__nativeCalls.length===1);
    await page.getByRole('button',{name:'Autre discussion',exact:true}).click();
    await page.evaluate(()=>window.__resolveNative(true));
    await page.waitForFunction(()=>document.getElementById('image-download').textContent==='Télécharger le PNG');
    assert((await page.textContent('#image-conversation')).includes('Autre discussion'));
    assert.equal(await page.textContent('#image-preview-status'),'','La réponse native tardive ne s’affiche pas dans la conversation suivante');
    await page.getByRole('button',{name:'Atelier visuel',exact:true}).click();
    await page.waitForFunction(()=>document.getElementById('image-preview-caption').textContent==='Une image patiente.',{timeout:6000});
    assert((await page.textContent('#image-conversation')).includes('Atelier visuel'));

    /* Le retour sur une conversation déjà affichée reconstitue sa liste même si
       ses jobs n’ont pas changé (signature en cache), sans répéter le rendu. */
    const historyCount=await page.locator('#image-history .image-history-item').count();
    assert(historyCount>0,'L’historique de la conversation courante est affiché');
    await page.getByRole('button',{name:'Autre discussion',exact:true}).click();
    await page.waitForFunction(()=>document.getElementById('image-conversation').textContent.includes('Autre discussion'));
    await page.getByRole('button',{name:'Atelier visuel',exact:true}).click();
    await page.waitForFunction(()=>document.getElementById('image-conversation').textContent.includes('Atelier visuel'));
    assert.equal(await page.locator('#image-history .image-history-item').count(),historyCount,'Le retour affiche immédiatement la liste de la conversation');

    state.failCreate=true;
    await page.fill('#image-description','Une seconde image à réessayer.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('conservés'));
    const failed=creates().at(-1);
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('envoyée'));
    assert.equal(creates().at(-1).request,failed.request,'Une nouvelle tentative réutilise la même demande');

    await openImages();
    await page.getByRole('button',{name:'Autre discussion',exact:true}).click();
    assert.equal(await page.isVisible('[data-view="images"]'),true,'Choisir une conversation conserve la vue Images');
    assert((await page.textContent('#image-conversation')).includes('Autre discussion'));
    assert.equal(state.imageCalls.at(-1).conversation,chatB,'La liste se recharge pour la conversation choisie');

    /* Modification d’image : onglet distinct, source prise dans la conversation
       ou fichier PNG redimensionné en JPEG, brouillons séparés par mode. */
    await page.getByRole('button',{name:'Atelier visuel',exact:true}).click();
    await page.waitForFunction(()=>document.getElementById('image-conversation').textContent.includes('Atelier visuel'));
    await page.locator('#workspace-view-tabs [data-view-tab="images-edit"]').click();
    await page.waitForFunction(()=>historyView==='images-edit');
    assert.equal(await page.isVisible('#image-source'),true,'Le sélecteur de source apparaît en mode édition');
    assert.equal(await page.textContent('#image-view-title'),'Modifier une image');
    assert.equal(await page.textContent('#image-description-label'),'Consigne de modification');
    assert.equal(await page.inputValue('#image-description'),'','Chaque mode garde son propre brouillon');
    await page.waitForFunction(()=>document.querySelectorAll('#image-history .image-history-item').length>0);
    const sourceJob=state.jobs.find(job=>job.state==='ready');
    await page.locator('#image-history .image-history-item').filter({hasText:sourceJob.prompt}).getByRole('button',{name:'Modifier',exact:true}).click();
    await page.waitForFunction(()=>document.getElementById('image-source-thumb').getAttribute('src')?.startsWith('data:image/png'));
    await page.evaluate(()=>{document.getElementById('image-form-status').textContent='';});
    await page.fill('#image-description','Rendez la scène plus lumineuse.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('modification envoyée'));
    assert.deepEqual(creates().at(-1).source,{id:sourceJob.id},'Un résultat de la conversation sert de source par son identifiant');

    await page.setInputFiles('#image-source-file',{name:'source.png',mimeType:'image/png',buffer:Buffer.from(PNG,'base64')});
    await page.waitForFunction(()=>document.getElementById('image-source-thumb').getAttribute('src')?.startsWith('data:image/jpeg'));
    const thumbSize=await page.evaluate(()=>{const image=document.getElementById('image-source-thumb');return {width:image.naturalWidth,height:image.naturalHeight};});
    assert(thumbSize.width<=1536&&thumbSize.height<=1536,'Le fichier est redimensionné à 1 536 pixels au plus');
    await page.fill('#image-description','Brouillon de modification conservé.');
    await page.getByRole('button',{name:'Créer une image',exact:true}).click();
    await page.waitForFunction(()=>historyView==='images');
    assert.equal(await page.isVisible('#image-source'),false,'Le sélecteur de source est masqué en création');
    assert.equal(await page.inputValue('#image-description'),'');
    await page.getByRole('button',{name:'Modifier une image',exact:true}).click();
    await page.waitForFunction(()=>historyView==='images-edit');
    assert.equal(await page.inputValue('#image-description'),'Brouillon de modification conservé.','Le brouillon d’édition revient au changement d’onglet');
    await page.evaluate(()=>{document.getElementById('image-form-status').textContent='';});
    await page.fill('#image-description','Ajoutez un lac au premier plan.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('modification envoyée'));
    const uploaded=creates().at(-1).source;
    assert.deepEqual(Object.keys(uploaded),['jpeg'],'Le fichier part comme JPEG encodé');
    const uploadedBytes=Buffer.from(uploaded.jpeg,'base64');
    assert.equal(uploadedBytes[0],0xff);assert.equal(uploadedBytes[1],0xd8);
    assert(uploadedBytes.length<=2*1024*1024,'Le JPEG envoyé fait 2 Mio au plus');
    assert(Buffer.byteLength(JSON.stringify(creates().at(-1)),'utf8')<=3*1024*1024,'La demande reste sous la limite de 3 Mio');

    state.legacy=true;state.jobs=[];state.imageCalls=[];
    await page.reload();await page.waitForSelector('#send:not([disabled])');await ready();
    await openImages();
    await page.waitForFunction(()=>document.getElementById('image-settings').hidden);
    assert.equal(await page.isVisible('#image-settings-note'),true,'Sans paramètres serveur, les réglages avancés sont masqués');
    await page.fill('#image-description','Une image avec l’ancien serveur.');
    await page.click('#image-submit');
    await page.waitForFunction(()=>document.getElementById('image-form-status').textContent.includes('envoyée'));
    assert.deepEqual(Object.keys(creates().at(-1)).sort(),['action','conversation','prompt','request'],'L’ancien backend ne reçoit que prompt et request');
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({passed:true,checks:['four persistent tabs','corrector draft kept','parameter validation','settings payload','preview and download','native save dialog with exact png','cancelled and failed save','parent bridge used from same-origin iframe','web picker and legacy download','stable indeterminate progress','idempotent retry','sidebar keeps images view','edit source from result and resized jpeg upload','separate drafts per mode','legacy backend fallback'],simulation:'local deterministic image transport; no private data'}));
  }finally{await browser.close();server.closeAllConnections?.();await new Promise(resolve=>server.close(resolve));}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
