/* Windows shared UI: server-agent events, voice output, decisions and corrector. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),vm=require('node:vm');
const root=__dirname,read=name=>fs.readFileSync(path.join(root,name),'utf8');
const config={key:'windows-hermes-test-key',model:'Kiara-test',version:'Windows-test',storage:'hermes-ui-test'};
const script=name=>'<script nonce="test">'+read(name).replaceAll('</script','<\\/script')+'</script>';
const html=read('chat.html').replace('__UI_CSS__',read('ui.css')).replace('__CONFIG__',JSON.stringify(config)).replaceAll('__NONCE__','test')
  .replace('</head>',()=>script('vendor/markdown-it.min.js')+script('markdown.js')+'</head>')
  .replace('</body>',()=>read('workspace.html')+['ui.js','attachments.js','corrector.js','selection.js','thinking.js','voice.js','conversation.js'].map(script).join('')+'</body>');
[...html.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)].forEach((match,index)=>new vm.Script(match[1],{filename:'windows-inline-'+index+'.js'}));

async function main(){
  const {chromium,options}=require('./browser_test_support.cjs');
  const browser=await chromium.launch(options);
  const state={history:null,revision:'1',preferences:{},requests:[],pending:null,approval:false,disconnectApproval:false,historyFull:false,runs:new Map(),interrupt:null,streamRes:null,lengthHold:null};
  const json=(res,value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(value));};
  const server=http.createServer(async(req,res)=>{
    let raw='';for await(const chunk of req)raw+=chunk;const body=JSON.parse(raw||'{}');
    if(req.url==='/'){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(html);return;}
    state.requests.push({path:req.url,body,requestId:req.headers['x-qwen-request']});
    if(req.headers.authorization!=='Bearer '+config.key)return json(res,{error:{message:'Unauthorized'}},401);
    if(req.url==='/client/state')return json(res,{version:'test',preferences:state.preferences,update:{message:'À jour',available:false,busy:false},endpoint:'https://example.test',internet_endpoint:'example.test:51820',local_api:'http://127.0.0.1/v1',key:config.key,connection:{connected:true,model:'Kiara-test',transport:'https',endpoint:'https://example.test',checked_at:Date.now()/1000}});
    if(req.url==='/client/history'&&req.method==='GET')return json(res,{history:state.history,revision:state.revision});
    if(req.url==='/client/history/sync'){state.history=state.history||body.initial;return json(res,{history:state.history,revision:state.revision,message:'Synchronisé'});}
    if(req.url==='/client/history'){state.history=body.history;state.revision=String(Number(state.revision)+1);return json(res,{saved:true,revision:state.revision});}
    if(req.url==='/client/preferences'){state.preferences=body;return json(res,{saved:true});}
    if(req.url==='/client/integrations')return json(res,{apps:[]});
    if(req.url==='/client/draft')return json(res,{draft:null});
    if(req.url==='/client/voice'||req.url==='/client/conversation')return json(res,{phase:'idle',installed:false});
    if(req.url==='/v1/models')return json(res,{source:'hermes',default_model:'Kiara-test',data:[{id:'Kiara-test',capabilities:{images:false,thinking:true,reasoning_efforts:['none','low','medium','high']}}]});
    if(req.url==='/v1/status')return json(res,{protocol:4,version:'test'});
    if(req.url==='/v1/workspace')return json(res,{projects:[],jobs:[]});
    if(req.url==='/v1/notifications')return json(res,{items:[],unread:0});
    if(req.url==='/v1/context')return json(res,{tokens:15,capacity:4096,estimated:true});
    if(req.url==='/v1/agent/action'&&body.action==='approval'){
      const pending=state.pending;assert(['once','deny'].includes(body.decision));assert.equal(body.request_id,pending.approval.request_id);assert.notEqual(body.request_id,pending.turn_id);assert.equal(req.headers['x-qwen-request'],pending.turn_id);assert.equal(body.conversation_id,pending.conversation_id);state.runs.set(pending.turn_id,{request_id:pending.turn_id,conversation_id:pending.conversation_id,status:'running',text:''});json(res,{accepted:true});const text=body.decision==='once'?'Action autorisée et résultat vérifié.':'Action refusée, aucun fichier modifié.';if(state.disconnectApproval)setTimeout(()=>pending.finish(text),1800);else pending.finish(text);return;
    }
    if(req.url==='/v1/cancel'){try{state.streamRes?.end();}catch{}state.streamRes=null;return json(res,{cancelled:true});}
    if(req.url==='/v1/chat/completions'){
      if(body.text_transform){assert.deepEqual(body,{text_transform:{mode:'correct',text:'Je veut un texte correct.'},stream:true});res.writeHead(200,{'Content-Type':'text/event-stream; charset=utf-8'});res.end('data: '+JSON.stringify({choices:[{delta:{content:'Voici uniquement la réponse finale.'},finish_reason:'stop'}]})+'\n\ndata: [DONE]\n\n');return;}
      assert.equal(body.turn_id,req.headers['x-qwen-request']);assert(body.conversation_id);assert.equal(typeof body.history_revision,'string');
      res.writeHead(200,{'Content-Type':'text/event-stream; charset=utf-8'});
      const event=value=>res.write('data: '+JSON.stringify(value)+'\n\n');
      event({hermes_status:{phase:'tool',message:'Recherche dans vos documents'}});
      event({hermes_answer:{text:'',reasoning_content:''}});
      state.streamRes=null;
      if(state.interrupt==='stream'){event({choices:[{delta:{content:'Fragment déjà reçu'},finish_reason:null}]});setTimeout(()=>res.end(),30);return;}
      if(state.interrupt==='stop'){event({choices:[{delta:{content:'Fragment déjà reçu'},finish_reason:null}]});state.streamRes=res;return;}
      if(state.interrupt==='length-recover'||state.interrupt==='length-new'){
        if(state.interrupt==='length-recover'){state.runs.set(body.turn_id,{request_id:body.turn_id,conversation_id:body.conversation_id,status:'completed',text:'Texte complet récupéré.',reasoning_content:'',sources:[]});state.lengthHold=body.turn_id;}
        event({choices:[{delta:{content:'Fragment long'},finish_reason:'length'}]});res.end('data: [DONE]\n\n');return;
      }
      const finish=text=>{state.runs.set(body.turn_id,{request_id:body.turn_id,conversation_id:body.conversation_id,status:'completed',text,reasoning_content:'',sources:[],...(state.historyFull?{history_error:'Historique plein.'}:{})});if(res.destroyed||res.writableEnded)return;event({hermes_answer:{text,reasoning_content:'',final:true}});event({choices:[{delta:{},finish_reason:'stop'}]});event({hermes_run:{request_id:body.turn_id,conversation_id:body.conversation_id,status:'completed',...(state.historyFull?{history_error:'Historique plein.'}:{})}});res.end('data: [DONE]\n\n');};
      if(state.approval){const approval={request_id:'receipt_'+body.turn_id,description:'Modifier le document <script>alert(1)</script>',expires_epoch:Date.now()/1000+60};state.pending={...body,approval,finish};state.runs.set(body.turn_id,{request_id:body.turn_id,conversation_id:body.conversation_id,status:'waiting_for_approval',text:'',approval});event({hermes_approval:approval});setTimeout(()=>{if(res.destroyed)return;event({hermes_status:{phase:'approval',message:'Votre accord est toujours attendu.'}});if(state.disconnectApproval)res.end();},50);return;}
      setTimeout(()=>finish('Voici uniquement la réponse finale.'),50);return;
    }
    if(req.url==='/v1/agent/action'&&body.action==='reconcile'){if(state.lengthHold&&state.lengthHold===body.request_id)return json(res,{request_id:body.request_id,conversation_id:body.conversation_id,status:'unknown',text:''});return json(res,state.runs.get(body.request_id)||{request_id:body.request_id,conversation_id:body.conversation_id,status:'unknown',text:''});}
    return json(res,{});
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  try{
    const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto('http://127.0.0.1:'+server.address().port);await page.waitForSelector('#send:not([disabled])');
    await page.evaluate(()=>{window.__spoken=[];window.conversationDelta=text=>window.__spoken.push(text);});
    await page.fill('#prompt','Une question simple.');await page.click('#send');await page.waitForSelector('#send:not([disabled])');
    assert.equal((await page.textContent('.message.assistant .content')).trim(),'Voici uniquement la réponse finale.');
    assert.deepEqual(await page.evaluate(()=>window.__spoken),['Voici uniquement la réponse finale.'],'Voice must receive final text once and no tool progress');
    const chat=state.requests.find(request=>request.path==='/v1/chat/completions');assert.equal(state.history.conversations[0].messages[0].turn_id,chat.body.turn_id);
    await page.fill('#prompt','Brouillon');
    for(let cycle=0;cycle<3;cycle++){
      let release;
      const pending=new Promise(resolve=>{release=resolve;});
      const hold=async route=>{await pending;await route.continue();};
      await page.route('**/v1/agent/action',hold);
      try{
        await Promise.all([
          page.waitForRequest(req=>req.url().endsWith('/v1/agent/action')&&req.postDataJSON()?.action==='reconcile',{timeout:5000}),
          page.evaluate(()=>{void models();})
        ]);
        assert(await page.isEnabled('#send'));assert(await page.isEnabled('#new'));
        assert(await page.locator('#prompt').evaluate(el=>el===document.activeElement&&!el.readOnly));
        await page.keyboard.type('.');
      }finally{release();await page.waitForFunction(()=>!modelsPending&&!agentRecoveryPending);await page.unroute('**/v1/agent/action',hold);}
    }
    assert.equal(await page.inputValue('#prompt'),'Brouillon...');
    state.approval=true;await page.click('#new');await page.fill('#prompt','Modifie le document.');await page.click('#send');await page.waitForSelector('#agent-approval:not([hidden])');
    await page.waitForFunction(()=>document.getElementById('queue-state').textContent.includes('toujours'));assert(await page.isVisible('#agent-approval'),'An approval heartbeat must preserve the opaque receipt');
    assert.equal(await page.locator('#agent-approval script').count(),0);assert((await page.textContent('#agent-approval')).includes('<script>alert(1)</script>'));await page.click('#agent-deny');await page.waitForSelector('#send:not([disabled])');
    assert.equal((await page.textContent('.message.assistant .content')).trim(),'Action refusée, aucun fichier modifié.');
    await page.click('#new');await page.fill('#prompt','Autorise cette action une fois.');await page.click('#send');await page.waitForFunction(()=>document.getElementById('queue-state').textContent.includes('toujours'));assert(await page.isVisible('#agent-approval'));await page.click('#agent-approve');await page.waitForSelector('#send:not([disabled])');assert((await page.textContent('.message.assistant .content')).includes('résultat vérifié'));
    state.disconnectApproval=true;await page.click('#new');await page.fill('#prompt','Une action à reprendre après fermeture.');await page.click('#send');await page.waitForFunction(()=>replyProgress.agentStatus==='waiting_for_approval');await page.evaluate(()=>{messages.at(-1).content='Une réponse encore incomplète';return flushHistory();});const pendingTurn=state.pending.turn_id,pendingConversation=state.pending.conversation_id,chatCount=state.requests.filter(request=>request.path==='/v1/chat/completions').length;
    await page.reload();await page.waitForSelector('#agent-approval:not([hidden])');assert.equal(await page.evaluate(()=>requestId),pendingTurn);assert.equal(await page.evaluate(()=>currentId),pendingConversation);assert.equal(state.requests.filter(request=>request.path==='/v1/chat/completions').length,chatCount,'Reload must follow the original run without starting another chat');
    await page.click('#agent-approve');await page.waitForSelector('#send:not([disabled])');assert.equal(await page.locator('.message.assistant').count(),1);assert((await page.textContent('.message.assistant .content')).includes('résultat vérifié'));state.disconnectApproval=false;
    state.approval=false;await page.evaluate(()=>showView('corrector'));await page.fill('#corrector-text','Je veut un texte correct.');await page.click('#corrector-correct');await page.waitForFunction(()=>document.getElementById('corrector-status').textContent.includes('terminé'));await page.waitForFunction(()=>!busy&&!historySyncPending);
    const correction=state.requests.filter(request=>request.path==='/v1/chat/completions').at(-1);const row=state.history.conversations.find(c=>c.id===state.history.currentId);
    assert.deepEqual(correction.body.text_transform,{mode:'correct',text:'Je veut un texte correct.'});assert.equal(row.messages[0].content,'Corriger :\n\nJe veut un texte correct.');assert.equal(row.messages[1].turn_id,undefined);assert.deepEqual(errors,[]);
    await page.evaluate(()=>showView('chat'));await page.click('#new');state.historyFull=true;
    await page.fill('#prompt','Une réponse à exporter.');await page.click('#send');await page.waitForSelector('#send:not([disabled])');
    await page.waitForSelector('#agent-history-recovery:not([hidden])');
    assert((await page.textContent('#agent-history-recovery')).includes('30 jours'));
    assert.equal(state.history.conversations.find(c=>c.id===state.history.currentId).messages.length,1,'The valid saved history must retain the user and keep the overflowing answer separately');
    const download=page.waitForEvent('download');await page.click('#agent-history-recovery button');
    const exported=await download;assert(exported.suggestedFilename().startsWith('reponse-kiara-'));assert.equal(fs.readFileSync(await exported.path(),'utf8'),'Voici uniquement la réponse finale.');
    await page.reload();await page.waitForSelector('#agent-history-recovery:not([hidden])');assert.equal(await page.locator('.message.assistant').count(),0);assert.deepEqual(errors,[]);
    const chats=()=>state.requests.filter(request=>request.path==='/v1/chat/completions'&&!request.body.text_transform);
    const send=async text=>{await page.evaluate(()=>showView('chat'));await page.click('#new');await page.fill('#prompt',text);await page.click('#send');};
    state.historyFull=false;state.approval=false;state.disconnectApproval=false;
    state.interrupt='stream';await send('Demande initiale à ne pas rejouer.');
    await page.waitForSelector('.message-resume');
    assert((await page.textContent('.message-interrupted')).includes('Connexion interrompue'),'A broken stream must explain the interruption');
    const streamTurn=await page.evaluate(()=>messages.at(-1).turn_id);assert.equal(chats().filter(request=>request.body.turn_id===streamTurn).length,1);
    state.interrupt=null;await page.click('.message-resume');
    await page.waitForFunction(()=>!busy&&messages.at(-1).role==='assistant'&&!messages.at(-1).interrupted&&messages.at(-1).content.includes('finale'));
    const streamResume=chats().at(-1);assert.notEqual(streamResume.body.turn_id,streamTurn,'A resume must use a new turn');
    assert.equal(streamResume.body.resume_of,streamTurn,'The new turn must identify the previous request to the server');
    assert(streamResume.body.messages.at(-1).content.includes('Dernier passage reçu')&&streamResume.body.messages.at(-1).content.includes('Fragment déjà reçu'),'The continuation must carry the received fragment and last brief');
    assert.equal(chats().filter(request=>request.body.turn_id===streamTurn).length,1,'The interrupted request must never be replayed');
    state.interrupt='stop';await send('Réponse à arrêter volontairement.');
    await page.waitForFunction(()=>messages.at(-1).content.includes('Fragment déjà reçu')&&busy);await page.click('#cancel');
    await page.waitForSelector('.message-resume');
    assert((await page.textContent('.message-interrupted')).includes('Réponse arrêtée'),'A voluntary stop must remain respected');
    assert((await page.textContent('.message.assistant .label')).includes('réponse arrêtée'));
    const stopTurn=await page.evaluate(()=>messages.at(-1).turn_id);state.interrupt=null;await page.click('.message-resume');
    await page.waitForFunction(()=>!busy&&messages.at(-1).content.includes('finale'));
    assert.equal(chats().filter(request=>request.body.turn_id===stopTurn).length,1,'A voluntary stop must not be replayed by the resume');
    assert(chats().at(-1).body.messages.at(-1).content.includes('Fragment déjà reçu'));
    state.interrupt='stream';await send('Conversation rouverte après redémarrage.');
    await page.waitForSelector('.message-resume');const reopenTurn=await page.evaluate(()=>messages.at(-1).turn_id);state.interrupt=null;
    const beforeReload=chats().length;await page.reload();await page.waitForSelector('.message-resume');await page.waitForSelector('#send:not([disabled])');assert.equal(chats().length,beforeReload,'Reopening history must not resend the original request');
    await page.click('.message-resume');await page.waitForFunction(()=>!busy&&messages.at(-1).content.includes('finale'));
    assert.equal(chats().filter(request=>request.body.turn_id===reopenTurn).length,1);
    await page.reload();await page.waitForSelector('#send:not([disabled])');assert.equal(await page.evaluate(()=>[...document.querySelectorAll('.message.user .label')].at(-1)?.textContent),'Poursuite','A reopened continuation keeps its label');
    state.interrupt='length-recover';await send('Demande longue récupérable.');
    await page.waitForSelector('.message-resume');assert((await page.textContent('.message-interrupted')).includes('limite du modèle'));
    const lengthTurn=await page.evaluate(()=>messages.at(-1).turn_id),beforeLength=chats().length;state.interrupt=null;state.lengthHold=null;
    await page.click('.message-resume');await page.waitForFunction(()=>!busy&&messages.at(-1).content==='Texte complet récupéré.');
    assert.equal(chats().length,beforeLength,'A recoverable length stop must be reconciled without a new turn');
    assert.equal(chats().filter(request=>request.body.turn_id===lengthTurn).length,1);
    assert.equal(await page.locator('.message-resume').count(),0,'A recovered answer must no longer offer resume');
    assert.deepEqual(errors,[]);
    // Shared conversation pagination: latest page first, accessible reveal of older messages,
    // scroll anchoring, untouched encrypted history/export and resume on a windowed subset.
    const longTotal=45;
    await page.evaluate(total=>{
      const list=[];
      for(let i=0;i<total;i++){const turn='long-'+i;list.push(i%2?{role:'assistant',content:'Réponse ancienne '+i,turn_id:turn}:{role:'user',content:'Question ancienne '+i,turn_id:turn});}
      library=[{id:'long-conversation',title:'Conversation longue',messages:list}];
      currentId='long-conversation';messages=list;messageWindowStart=0;messageWindowConversation='';renderedConversation='';renderedMessagesSignature='';render();
    },longTotal);
    assert.equal(await page.locator('#messages > .message').count(),40,'Only the latest page is displayed first');
    assert.equal(await page.locator('.messages-earlier').count(),1,'The previous-messages control must be present');
    assert.equal((await page.textContent('.messages-earlier')).trim(),'Afficher les messages précédents');
    assert((await page.textContent('#messages > .message:first-of-type .content')).includes('Réponse ancienne 5'),'The first page starts at the latest messages');
    assert.equal(await page.locator('#messages > .message[data-message-index="44"]').count(),1,'Visible messages keep their absolute history index');
    await page.evaluate(()=>document.querySelector('.messages-earlier').scrollIntoView({block:'center'}));
    const anchorBefore=await page.evaluate(()=>{
      window.paginationAnchor=document.querySelector('[data-message-index="5"]');
      return window.paginationAnchor.getBoundingClientRect().top;
    });
    await page.click('.messages-earlier');
    const pageAfter=await page.evaluate(()=>({anchorTop:window.paginationAnchor.getBoundingClientRect().top,
      sameNode:window.paginationAnchor===document.querySelector('[data-message-index="5"]'),count:messages.length}));
    assert.equal(await page.locator('#messages > .message').count(),45,'The previous page must keep the whole conversation displayable');
    assert.equal(await page.locator('.messages-earlier').count(),0,'The control disappears once every message is shown');
    assert((await page.textContent('#messages > .message:first-of-type .content')).includes('Question ancienne 0'),'The oldest message becomes displayable');
    assert(Math.abs(pageAfter.anchorTop-anchorBefore)<=2,'Revealing earlier messages must preserve the scroll anchor');
    assert(pageAfter.sameNode,'Revealing earlier messages must not replace the live answer nodes');
    assert.equal(pageAfter.count,45,'Pagination must never truncate the stored history');
    const longExport=page.waitForEvent('download');await page.evaluate(()=>document.getElementById('export-conversations').click());
    const exportedLong=JSON.parse(fs.readFileSync(await (await longExport).path(),'utf8'));
    assert.equal(exportedLong.conversations[0].messages.length,45,'Export must keep the complete conversation');
    await page.evaluate(()=>flushHistory());
    assert.equal(state.history.conversations[0].messages.length,45,'The encrypted history must keep every message');
    await page.evaluate(()=>{
      const list=[];for(let i=0;i<44;i++){const turn='hidden-'+i;list.push(i%2?{role:'assistant',content:'Réponse masquée '+i,turn_id:turn}:{role:'user',content:'Question masquée '+i,turn_id:turn});}
      list.push({role:'assistant',content:'Fragment déjà reçu',turn_id:'windowed-turn',interrupted:true});
      library=[{id:'windowed-conversation',title:'Conversation reprise',messages:list}];
      currentId='windowed-conversation';messages=list;messageWindowStart=0;messageWindowConversation='';renderedConversation='';renderedMessagesSignature='';render();
    });
    assert.equal(await page.locator('#messages > .message').count(),40,'The reopened conversation starts on its latest page');
    await page.waitForSelector('#messages > .message[data-message-index="44"] .message-resume');
    await page.click('#messages > .message[data-message-index="44"] .message-resume');
    await page.waitForFunction(()=>!busy&&messages.at(-1).content.includes('finale'));
    assert.equal(chats().at(-1).body.resume_of,'windowed-turn','Resume must still target the hidden-by-index turn');
    assert.equal(chats().filter(request=>request.body.turn_id==='windowed-turn').length,0,'A windowed resume must never replay the stored turn');
    assert.deepEqual(errors,[]);
    console.log('Windows Hermes UI verified: final-only voice, stable turns, opaque approvals across heartbeat/disconnect/reload, once/refusal, corrector, shared scripts and explicit resume without replay after interruption, voluntary stop, reopened history and length reconciliation.');
    await page.close();
  }finally{await browser.close();await new Promise(resolve=>server.close(resolve));}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
