/* Targeted checks for the immediate two-way sync of project questions between
   the embedded companion panel and Conversations > suivi projet. Synthetic data
   only: no reply text is ever carried by the signal and no server write is made
   from a received signal. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http');
const {execFileSync}=require('node:child_process');
const {chromium,options}=require('./browser_test_support.cjs');
const read=name=>fs.readFileSync(path.join(__dirname,name==='project-reply.js'?'../shared/web/project-reply.js':name),'utf8');
const script=name=>'<script nonce="sync">'+read(name).replaceAll('</script','<\\/script')+'</script>';
const config={key:'synthetic-sync',storage:'sync-recette',model:'model-sync',version:'fixture'};
const managed={id:'11111111-2222-3333-4444-555555555555',title:'Projet Agent fictif',code:'ERP-42',
  instructions:'',can_edit:true,documents:[],memories:[],conversations:[]};
const html=read('chat.html')
  .replace('__UI_CSS__',read('ui.css')+'\n'+read('project-reply.css'))
  .replace('</head>',()=>script('vendor/markdown-it.min.js')+script('markdown.js')+'</head>')
  .replace('</body>',()=>read('workspace.html')+
    ['ui.js','attachments.js','corrector.js','selection.js','thinking.js','voice.js','conversation.js',
     'project-reply.js','project-followup.js'].map(script).join('')+'</body>');
const plain=html.replace('__CONFIG__',JSON.stringify(config)).replaceAll('__NONCE__','sync');
const python=process.env.PYTHON_EXE||path.join(__dirname,'../toolchain/eg2-python/Scripts/python.exe');
const pageHtml=execFileSync(python,['-B','-c',
  "import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from kiara_shared.conversation_shell import modern_chat; root=Path(sys.argv[2]); print(modern_chat(sys.stdin.read(), (root / 'kiara-shell.html').read_text(encoding='utf-8')),end='')",
  path.join(__dirname,'../shared'),__dirname],
  {input:plain,encoding:'utf8',maxBuffer:6e6,env:{...process.env,PYTHONIOENCODING:'utf-8'}});
const keyboard={key:'0',revision:2,active:true,question:'Quelle est la phase actuelle du projet ?',
  why:'Le planning ne permet pas de déterminer la phase.',input:'phase'};
// Le suivi projet lit les tâches : aucun jalon n’est lu, affiché ni proposé.
const followupSource=read('project-followup.js'), replySource=read('project-reply.js');
assert.doesNotMatch(followupSource,/items\/milestones|impact\.jalons|'Jalon|jalons en cours/);
assert.match(followupSource,/items\/tasks\//);
assert.doesNotMatch(replySource,/du jalon|get\('jalon'\)/);
assert.match(replySource,/Au sujet de la tâche/);

function serverPage(){
  return async(req,res)=>{
    const json=value=>{res.writeHead(200,{'Content-Type':'application/json; charset=utf-8'});res.end(JSON.stringify(value));};
    if(req.url==='/chat'){
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});
      return res.end(pageHtml);
    }
    if(req.url==='/blank'){
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});
      return res.end('<!doctype html><meta charset="utf-8"><title>Signal</title>');
    }
    if(req.url==='/companion-host'){
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});
      return res.end('<!doctype html><html lang="fr"><head><meta charset="utf-8"><style>'+read('project-reply.css')
        +'</style></head><body><script>const config='+JSON.stringify({storage:config.storage,key:'',
          platform:'windows',web_prefix:''})+';const platformCapabilities=Object.freeze({platform:"windows"});</script>'
        +script('project-companion.js')+'</body></html>');
    }
    if(req.url==='/client/state')return json({version:'fixture',preferences:{},profile_required:false,
      profile:{name:'Accès fictif'},update:{message:'À jour'},endpoint:'https://example.test',
      internet_endpoint:'example.test',local_api:'http://127.0.0.1/v1',key:config.key,
      connection:{connected:true,transport:'https',model:config.model,endpoint:'https://example.test'}});
    if(req.url==='/client/history'&&req.method==='GET')return json({history:{conversations:[
      {id:'personal-thread',title:'Conversation personnelle',messages:[]}],currentId:'personal-thread'},revision:'1'});
    if(req.url==='/client/history/sync')return json({history:{conversations:[
      {id:'personal-thread',title:'Conversation personnelle',messages:[]}],currentId:'personal-thread'},
      revision:'1',message:'Synchronisé'});
    if(req.url==='/client/history')return json({saved:true,revision:'1'});
    if(req.url==='/client/preferences')return json({saved:true});
    if(req.url==='/client/draft')return json({draft:null});
    if(req.url==='/client/project-session')return json({error:{message:'Le service Projets est indisponible.'}},503);
    if(req.url==='/client/integrations')return json({apps:[]});
    if(req.url==='/client/voice'||req.url==='/client/conversation')return json({installed:false,phase:'idle'});
    if(req.url==='/v1/models')return json({data:[{id:config.model,name:'Modèle fictif',available:true,
      capabilities:{thinking:false,context_length:4096}}]});
    if(req.url==='/v1/status')return json({protocol:4,agent_protocol:4,command_nonce_version:2,server_time_ms:Date.now()});
    if(req.url==='/v1/context')return json({tokens:5,capacity:4096,estimated:true});
    if(req.url==='/v1/workspace')return json({projects:[managed],jobs:[],
      project_catalogue:{provider:'agent',state:'ready',can_create:true,interface:'projects-v1',navigation:'kiara-v1'}});
    if(req.url==='/v1/notifications'||req.url==='/v1/notifications/action')return json({items:[],cursor:1,
      generation:'fixture',agent_scope:'empty',retained_ids:[],preferences:{types:{}},subscription:{enabled:true}});
    if(req.url==='/v1/workspace/action')return json({});
    if(req.url==='/v1/sources/source-recette')return json({metadata:{filename:'Notice'},artifacts:[]});
    return json({});
  };
}

async function openCompanion(context,base,revision){
  const page=await context.newPage();
  page.setDefaultTimeout(8000);
  const batch={id:'b1',at:'2026-12-18T10:00:00Z',level:'balanced',read_at:null,
    questions:[{...keyboard,revision}],alerts:[]};
  await page.route('**/api/v1/**',async route=>{
    const url=route.request().url();
    if(url.includes('/dialog/reply'))return route.fulfill({json:{project_id:managed.id,
      items:[{key:keyboard.key,revision:Number(revision)+1,value:{status:'resolved'}}]}});
    if(url.includes('/project-catalogue'))return route.fulfill({json:[{id:managed.id,brain_project_id:'brain-recette'}]});
    if(url.includes('/read'))return route.fulfill({json:{read_at:'2026-12-18T12:00:00Z'}});
    if(url.includes('/autonomy/solicitations'))return route.fulfill({json:{items:[{
      project_id:managed.id,brain_project_id:'brain-recette',project_title:managed.title,
      level:'balanced',unread:1,solicitation:batch}],unread:1,partial:false,truncated:false,can_control:true}});
    return route.fulfill({json:{}});
  });
  await page.goto(base+'/companion-host');
  if(!await page.locator('.pc-panel').isVisible())
    await page.getByRole('button',{name:/Ouvrir le suivi des projets/}).click();
  await page.locator('.pc-question').waitFor();
  return page;
}

async function signal(page){
  return JSON.parse(await page.evaluate(()=>localStorage.getItem('kiara:project-question-resolved:v1')));
}

async function ready(page){
  await page.waitForFunction(()=>connected&&historyReady&&serverHistoryReady
    &&!historySyncPending&&!historySaving&&!uiPreferencesPending);
}

(async()=>{
  const server=http.createServer(serverPage());
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const base='http://127.0.0.1:'+server.address().port;
  const browser=await chromium.launch(options);
  const context=await browser.newContext({viewport:{width:1280,height:720}});
  const errors=[];
  try{
    const page=await context.newPage();
    page.setDefaultTimeout(8000);
    page.on('pageerror',error=>errors.push(error.message));
    let sent=null,replyCalls=0;
    await page.route('**/autonomy**',async route=>{
      const req=route.request(),suffix=req.url().split('/autonomy')[1];
      let json;
      if(!suffix)json={enabled:true,available:true,can_control:true,paused:false,revision:0,audit:null};
      else if(suffix==='/refresh')json={enabled:true,available:true,can_control:true,paused:false,revision:0,audit:null};
      else if(suffix.startsWith('/dialog/solicitations'))json={enabled:true,items:[{id:'one',
        alerts:[],questions:[{...keyboard}]}]};
      else if(suffix.startsWith('/proposals'))json={items:[]};
      else if(suffix==='/questions?limit=100')json={items:[{key:keyboard.key,revision:keyboard.revision,
        status:'open',priority:'important',prompt:keyboard}]};
      else if(suffix==='/dialog/reply'){
        replyCalls+=1;
        if(!req.postDataJSON().questions?.[0]?.revision)throw new Error('Révision absente');
        sent=req.postDataJSON();
        const asked=sent.questions[0];
        json={project_id:managed.id,items:[{key:asked.key,revision:Number(asked.revision)+1,
          value:{status:'resolved'}}]};
      }else throw Error(suffix);
      await route.fulfill({json});
    });
    const feed=page.locator('.project-followup-chat');
    const button=name=>feed.getByRole('button',{name,exact:true});
    const tools=async()=>{
      const menu=feed.locator('.followup-tools');
      await menu.waitFor();
      if(!await menu.evaluate(node=>node.open))await menu.locator('summary').click();
    };
    const openFollowup=async()=>{
      await page.goto(base+'/chat');
      await ready(page);
      await page.locator('#conversation-project').selectOption(managed.id);
      await tools();await button('1 question à traiter').waitFor();
    };

    // Sens Conversations -> panneau : une réponse confirmée retire la même
    // question du panneau, sans attendre son polling, et le signal ne porte
    // que compte, projet, clé et révision.
    await openFollowup();
    await button('1 question à traiter').click();
    await button('Répondre').click();
    await page.locator('#prompt').fill('Fabrication');
    const toPanel=await openCompanion(context,base,2);
    await page.bringToFront();
    await page.locator('#prompt').press('Enter');
    await tools();await button('Questions du projet').waitFor();
    assert.deepEqual(sent.questions,[{key:'0',revision:2}]);
    assert.equal(sent.text,'Fabrication');
    await toPanel.waitForFunction(()=>!document.querySelector('.pc-question'),null,{polling:100});
    const toPanelSignal=await signal(toPanel);
    assert.deepEqual(Object.keys(toPanelSignal).sort(),['account','at','key','project_id','revision']);
    assert.equal(toPanelSignal.account,config.storage);
    assert.equal(toPanelSignal.project_id,managed.id);
    assert.equal(toPanelSignal.key,'0');
    assert.equal(toPanelSignal.revision,2);
    assert.equal(JSON.stringify(toPanelSignal).includes('Fabrication'),false);
    await toPanel.close();

    // Sens panneau -> Conversations : seuls les signaux conformes (compte,
    // projet, clé et révision) sont retenus ; la question ouverte disparaît
    // immédiatement, sans envoi de la part de Conversations.
    await openFollowup();
    await button('1 question à traiter').click();
    await button('Répondre').click();
    await page.locator('#prompt').fill('Brouillon encore en cours');
    const writer=await context.newPage();
    await writer.goto(base+'/blank');
    // Repartir d'un panneau vierge : la question déjà résolue au premier sens
    // ne doit pas masquer celle du second.
    await writer.evaluate(storage=>localStorage.removeItem('kiara-project-companion:v4:'+storage),
      config.storage);
    const wrong=[
      {account:'autre-compte',project_id:managed.id,key:'0',revision:2,at:Date.now()},
      {account:config.storage,project_id:'autre-projet',key:'0',revision:2,at:Date.now()},
      {account:config.storage,project_id:managed.id,key:'autre-cle',revision:2,at:Date.now()},
      {account:config.storage,project_id:managed.id,key:'0',revision:9,at:Date.now()},
    ];
    for(const value of wrong){
      await writer.evaluate(item=>localStorage.setItem('kiara:project-question-resolved:v1',
        JSON.stringify(item)),value);
      await page.waitForTimeout(250);
      assert.equal(await feed.getByText(keyboard.question,{exact:true}).count(),1);
    }
    const fromPanel=await openCompanion(context,base,2);
    await fromPanel.locator('.pc-question input').fill('Réponse depuis le panneau');
    await fromPanel.getByRole('button',{name:'Répondre',exact:true}).click();
    await fromPanel.waitForFunction(()=>!document.querySelector('.pc-question'),null,{polling:100});
    const fromPanelSignal=await signal(fromPanel);
    assert.deepEqual(Object.keys(fromPanelSignal).sort(),['account','at','key','project_id','revision']);
    assert.equal(fromPanelSignal.account,config.storage);
    assert.equal(fromPanelSignal.project_id,managed.id);
    assert.equal(fromPanelSignal.key,'0');
    assert.equal(fromPanelSignal.revision,2);
    assert.equal(JSON.stringify(fromPanelSignal).includes('panneau'),false);
    await page.bringToFront();
    await tools();await button('Questions du projet').waitFor();
    assert.equal(await feed.getByText(keyboard.question,{exact:true}).count(),0);
    assert(await page.locator('#followup-reply-bar').isHidden());
    assert.equal(await page.locator('#prompt').inputValue(),'Brouillon encore en cours');
    assert(await feed.getByText(/Ton brouillon est conservé/).isVisible());
    assert.equal(replyCalls,1);
    await fromPanel.close();await writer.close();
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({passed:true,checks:['conversations-to-panel','panel-to-conversations',
      'signal-filtering','draft-preserved','no-server-write']}));
  }finally{
    await context.close();
    await browser.close();
    await new Promise(resolve=>server.close(resolve));
  }
})().catch(error=>{console.error(error);process.exit(1);});
