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
  ]},revision:'1',preferences:{},parameters:parameters(),jobs:[],imageCalls:[],failCreate:false,legacy:false};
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
      if(body.action==='list')return json(res,state.legacy?{jobs:state.jobs}:{jobs:state.jobs,parameters:state.parameters});
      if(body.action==='image')return json(res,{png:PNG});
      if(body.action==='create'){
        if(state.failCreate){state.failCreate=false;res.writeHead(503,{'Content-Type':'application/json'});return res.end(JSON.stringify({error:{message:'Le service d’images est momentanément indisponible.'}}));}
        const job={id:'job-'+state.jobs.length,prompt:body.prompt,state:'queued',settings:body.settings,seed:body.settings?.seed??123456};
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
    assert.deepEqual(await page.locator('#workspace-view-tabs [data-view-tab]').allTextContents(),['Conversations','Correcteur','Créer une image']);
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
    console.log(JSON.stringify({passed:true,checks:['three persistent tabs','corrector draft kept','parameter validation','settings payload','preview and download','idempotent retry','sidebar keeps images view','legacy backend fallback'],simulation:'local deterministic image transport; no private data'}));
  }finally{await browser.close();server.closeAllConnections?.();await new Promise(resolve=>server.close(resolve));}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
