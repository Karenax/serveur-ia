/* Exact provider reasoning controls, including the compact Windows composer. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),http=require('node:http'),{execFileSync}=require('node:child_process');
const root=__dirname,read=name=>fs.readFileSync(path.join(root,name),'utf8'),sleep=ms=>new Promise(r=>setTimeout(r,ms));
const script=name=>'<script nonce="qa">'+read(name).replaceAll('</script','<\\/script')+'</script>';
const python=process.env.PYTHON_EXE||path.join(root,'../toolchain/eg2-python/Scripts/python.exe');
const modern=execFileSync(python,['-B','-c',
  "import sys; from pathlib import Path; root=Path(sys.argv[1]); sys.path.insert(0,str(root.parent/'shared')); from kiara_shared.conversation_shell import chat_contextual_help, modern_chat; read=lambda name:(root/name).read_text(encoding='utf-8'); chat=modern_chat(read('chat.html'),read('kiara-shell.html'),native_settings=True); print(chat_contextual_help(chat.replace('<body ','<body data-kiara-conversation-window ',1),read),end='')",
  root],{encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}});
const windows=chat=>chat.replace('__UI_CSS__',read('ui.css')).replace('</head>',()=>script('vendor/markdown-it.min.js')+script('markdown.js')+'</head>').replace('</body>',()=>read('workspace.html')+['ui.js','attachments.js','corrector.js','selection.js','thinking.js','voice.js','conversation.js'].map(script).join('')+'</body>');
const prepare=path.join(root,'../client-android/scripts/Prepare-Assets.py');
const android=execFileSync(python,['-c',"import importlib.util,sys; from pathlib import Path; s=importlib.util.spec_from_file_location('assets',sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); print(m.prepare(Path(sys.argv[2])),end='')",prepare,root],{encoding:'utf8',maxBuffer:5*1024*1024,env:{...process.env,PYTHONUTF8:'1',PYTHONIOENCODING:'utf-8'}});
const all=['none','minimal','low','medium','high','xhigh','max','ultra'];
async function until(work){for(let i=0;i<240;i++){if(work())return;await sleep(25);}throw Error('Fixture timeout');}

async function check(browser,platform){
  const config={key:'reasoning-fixture-key',model:'reason-effort',version:platform+'-test',storage:'reason-'+platform,...(platform==='android'?{platform:'android'}:{})};
  const compact=platform==='windows-compact';
  const html=(platform==='android'?android:windows(compact?modern:read('chat.html'))).replace('__CONFIG__',JSON.stringify(config)).replaceAll('__NONCE__','qa');
  const entry=(id,name,mode,efforts)=>({id,name,provider:'Catalogue de test',available:true,capabilities:{vision:false,thinking:true,reasoning_mode:mode,reasoning_efforts:efforts}});
  const rows=[entry('reason-effort','Huit niveaux annoncés','effort',all),entry('reason-nemotron','Nemotron Ultra · niveaux synthétiques','effort',['none','medium','high']),entry('reason-toggle','Réflexion activable','toggle',['none','on']),entry('reason-auto','Réflexion automatique','none',[]),entry('reason-forced','Réflexion imposée','effort',['xhigh']),entry('reason-forced-on','Réflexion toujours activée','toggle',['on'])];
  const state={catalogue:{source:'hermes',default_model:'reason-effort',data:rows},preferences:{thinking_effort:'max',thinking:true,thinking_by_model:{'reason-effort':'max','reason-forced':'xhigh'}},history:null,revision:'1',calls:[],holdModels:true,pendingModels:null,holdHistory:false,pendingHistory:null};
  const json=(res,value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json; charset=utf-8'});res.end(JSON.stringify(value));};
  const event=(res,value)=>res.write('data: '+JSON.stringify(value)+'\n\n');
  const server=http.createServer(async(req,res)=>{
    let raw='';for await(const chunk of req)raw+=chunk;const body=JSON.parse(raw||'{}');
    if(req.url==='/'){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});return res.end(html);}
    if(req.headers.authorization!=='Bearer '+config.key)return json(res,{error:{message:'Unauthorized'}},401);
    state.calls.push({path:req.url,body});
    if(req.url==='/client/state')return json(res,{version:config.version,preferences:state.preferences,update:{available:false,busy:false,message:'À jour'},endpoint:'https://fixture.invalid',internet_endpoint:'fixture.invalid:51820',local_api:'http://127.0.0.1/v1',key:config.key,connection:{connected:true,model:'reason-effort',transport:'https',endpoint:'https://fixture.invalid',checked_at:Date.now()/1000}});
    if(req.url==='/client/history'&&req.method==='GET')return json(res,{history:state.history,revision:state.revision});
    if(req.url==='/client/history/sync'){state.history=state.history||body.initial;return json(res,{history:state.history,revision:state.revision,message:'Synchronisé'});}
    if(req.url==='/client/history'){
      for(const row of body.history.conversations)for(const message of row.messages){
        assert.equal(Object.hasOwn(message,'phase'),false,'La phase d’affichage doit rester hors de l’historique');
      }
      const finish=()=>{state.history=body.history;state.revision=String(Number(state.revision)+1);json(res,{saved:true,revision:state.revision});};if(state.holdHistory){state.pendingHistory=finish;return;}return finish();}
    if(req.url==='/client/preferences'){state.preferences={...state.preferences,...body};return json(res,{saved:true});}
    if(req.url==='/client/draft')return json(res,{draft:null});
    if(req.url==='/client/integrations')return json(res,{apps:[]});
    if(req.url==='/client/voice'||req.url==='/client/conversation')return json(res,{phase:'idle',installed:false});
    if(req.url==='/v1/models'){if(state.holdModels){state.pendingModels=()=>json(res,state.catalogue);return;}return json(res,state.catalogue);}
    if(req.url==='/v1/status')return json(res,{protocol:3,agent_protocol:4,version:'test'});
    if(req.url==='/v1/workspace')return json(res,{projects:[],jobs:[]});
    if(req.url==='/v1/notifications')return json(res,{items:[],unread:0});
    if(req.url==='/v1/voice/status')return json(res,{enabled:false,ready:false});
    if(req.url==='/v1/agent/action')return json(res,{status:'unknown'});
    if(req.url==='/v1/context')return json(res,{tokens:12,capacity:null,estimated:true});
    if(req.url==='/v1/chat/completions'){
      if(body.messages?.at(-1)?.content==='Réponse lente'){
        res.writeHead(200,{'Content-Type':'text/event-stream; charset=utf-8'});
        event(res,{workspace_sources:[{title:'Notice'}]});
        event(res,{choices:[{delta:{reasoning_content:'Analyse en cours. '.repeat(60)}}]});
        await new Promise(resolve=>{state.releaseReply=resolve;});
        event(res,{choices:[{delta:{content:'Terminé.'},finish_reason:'stop'}]});
        return res.end('data: [DONE]\n\n');
      }
      if(body.text_transform){assert.equal(body.reasoning_effort,undefined);assert.equal(body.model,undefined);}
      else{const selected=rows.find(row=>row.id===body.model);assert(selected);assert(selected.capabilities.reasoning_efforts.length?selected.capabilities.reasoning_efforts.includes(body.reasoning_effort):!Object.hasOwn(body,'reasoning_effort'),'Only an announced effort can reach inference');}
      res.writeHead(200,{'Content-Type':'text/event-stream; charset=utf-8'});event(res,{choices:[{delta:{content:'Réponse du catalogue de test.'},finish_reason:'stop'}]});return res.end('data: [DONE]\n\n');
    }
    return json(res,{});
  });
  await new Promise(r=>server.listen(0,'127.0.0.1',r));const errors=[];
  const newPage=async()=>{const p=await browser.newPage({viewport:platform==='android'?{width:412,height:915}:{width:1440,height:1000},hasTouch:platform==='android',isMobile:platform==='android'});p.on('pageerror',e=>errors.push(e.message));if(platform==='android')await p.addInitScript(()=>{window.AndroidClient={notificationReady(){},copyText(){return '{"ok":true}';},openSettings(){},exportFile(){return '{"ok":true}';},installUpdate(){}};});return p;};
  let page=await newPage();
  const ready=()=>page.waitForFunction(()=>connected&&!busy&&!modelsPending&&!historySyncPending&&!historySaving&&!agentRecoveryPending&&!uiPreferencesPending);
  const visibleModes=()=>page.locator('.thinking-segment:not([hidden]) input').evaluateAll(inputs=>inputs.map(input=>input.value));
  const summary=()=>page.locator('.compact-thinking > summary');
  const openThinking=async()=>{if(compact&&(await page.locator('.compact-thinking').getAttribute('open'))===null)await summary().click();};
  const choose=async effort=>{await openThinking();await page.locator('.thinking-segment:has(#thinking-'+effort+')').click({timeout:3000});await ready();assert.equal(await page.evaluate(()=>thinkingEffort()),effort);};
  const model=async id=>{await page.selectOption('#conversation-model',id);await page.focus('#prompt');await ready();};
  const context=async expected=>{if(compact)return;const before=state.calls.filter(c=>c.path==='/v1/context').length;await page.evaluate(()=>{contextSignature='';return contextCount();});await until(()=>state.calls.filter(c=>c.path==='/v1/context').length>before);const body=state.calls.filter(c=>c.path==='/v1/context').at(-1).body;assert.equal(body.model,await page.evaluate(()=>conversationModel()));assert.equal(Object.hasOwn(body,'reasoning_effort'),expected!==null);if(expected!==null)assert.equal(body.reasoning_effort,expected);};
  const send=async expected=>{await page.fill('#prompt','Niveau de test '+String(expected));await page.click('#send');await ready();const body=state.calls.filter(c=>c.path==='/v1/chat/completions').at(-1).body;assert.equal(Object.hasOwn(body,'reasoning_effort'),expected!==null);if(expected!==null)assert.equal(body.reasoning_effort,expected);};
  try{
    await page.goto('http://127.0.0.1:'+server.address().port);await until(()=>state.pendingModels);assert.equal(state.calls.filter(c=>c.path==='/client/preferences').length,0,'An empty catalogue must not overwrite restored preferences');assert.equal(await page.evaluate(()=>uiThinkingByModel['reason-effort']),'max');state.holdModels=false;state.pendingModels();state.pendingModels=null;await ready();assert.deepEqual(await visibleModes(),all);assert.equal(await page.evaluate(()=>thinkingEffort()),'max');assert.equal(state.preferences.thinking_by_model['reason-effort'],'max');
    await openThinking();const geometry=await page.locator('#thinking').boundingBox();assert(geometry.x>=0&&geometry.x+geometry.width<=(platform==='android'?412:1440),'All supported levels fit the viewport');assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Reasoning controls must not overflow the viewport');const proof=require('./test_artifacts.cjs').directory('reasoning');fs.mkdirSync(proof,{recursive:true});await page.screenshot({path:path.join(proof,'reasoning-'+platform+'.png'),fullPage:true});
    if(compact){
      await page.fill('#prompt','Réponse lente');
      await page.click('#send');await until(()=>state.releaseReply);
      try{
        await page.locator('#messages .reasoning').last().waitFor();
        await page.fill('#prompt','Brouillon suivant',{timeout:3000});
        await page.press('#prompt','Enter');
        await page.waitForTimeout(500);
        assert.equal(state.calls.filter(c=>c.path==='/v1/chat/completions').length,1);
        for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
          await page.setViewportSize({width,height});
          await page.waitForTimeout(250);
          const box=await page.locator('#composer').boundingBox();
          assert(box.height<=150 && box.y+box.height<=height+1,JSON.stringify(box));
          await page.screenshot({path:path.join(proof,'draft-'+height+'.png')});
        }
      }finally{state.releaseReply();}
      await ready();
      assert.equal(await page.inputValue('#prompt'),'Brouillon suivant');
      assert.equal(await page.locator('#messages .assistant .content').last().innerText().then(s=>s.trim()),'Terminé.');
      const revisions=await page.evaluate(()=>{
        const saved=[window.kiaraPlatform,historyRevision,requestId];
        try{
          requestId='active';
          const check=(platform,changes={})=>{
            window.kiaraPlatform={platform};
            historyRevision=10;
            agentKeepResult({status:'completed',conversation_id:currentId,request_id:requestId,
              history_revision:11,...changes},{turn_id:requestId});
            return historyRevision;
          };
          return [check('web'),check('windows'),check('web',{history_revision:12}),
            check('web',{request_id:'other'}),check('web',{conversation_id:'other'}),check('web',{status:'failed'})];
        }finally{[window.kiaraPlatform,historyRevision,requestId]=saved;}
      });
      assert.deepEqual(revisions,[11,10,10,10,10,10],'Only accept the next portal revision for this turn');
      for(const [width,height,effort] of [[1280,720,'none'],[1920,1080,'low'],[2560,1440,'high']]){
        await page.setViewportSize({width,height});await choose(effort);
        assert(await page.locator('#thinking-'+effort).isChecked());
        assert((await summary().textContent()).includes(await page.locator('#thinking-'+effort+' + span').textContent()));
        await page.screenshot({path:path.join(proof,'reasoning-windows-'+height+'p.png')});
        await send(effort);
      }
      await summary().press('Enter');await page.keyboard.press('Tab');
      assert.equal(await page.evaluate(()=>document.activeElement.id),'thinking-high');
      await page.keyboard.press('ArrowRight');await ready();
      assert(await page.locator('#thinking-xhigh').isChecked());
      await page.keyboard.press('Escape');
      assert.equal(await page.locator('.compact-thinking').getAttribute('open'),null);
      assert(await summary().evaluate(node=>node===document.activeElement));
      await send('xhigh');
    }
    for(const effort of all){await choose(effort);assert.equal(state.preferences.thinking_by_model['reason-effort'],effort);await context(effort);await send(effort);}await choose('max');
    if(platform==='windows'){
      await page.evaluate(()=>error({code:'thinking_without_answer',message:'Erreur de test'}));
      await page.getByRole('button',{name:'Réessayer sans réflexion'}).click({trial:true});
      await page.keyboard.press('Escape');
      await page.evaluate(()=>error(''));
    }
    await model('reason-nemotron');assert.deepEqual(await visibleModes(),['none','medium','high']);assert.equal(await page.evaluate(()=>thinkingEffort()),'none');await choose('high');await context('high');await send('high');await model('reason-effort');assert.equal(await page.evaluate(()=>thinkingEffort()),'max','Returning to a model must restore its own choice');assert.equal(state.preferences.thinking_by_model['reason-nemotron'],'high');
    state.holdHistory=true;await page.fill('#prompt','Conserver le niveau pendant une sauvegarde lente.');await page.click('#send');await until(()=>state.pendingHistory);await page.evaluate(()=>thinkingCapabilities({reasoning_mode:'none',reasoning_efforts:[]}));assert.equal(await page.evaluate(()=>thinkingEffort()),'max','An in-flight response must keep its reasoning selection');state.holdHistory=false;state.pendingHistory();state.pendingHistory=null;await ready();assert.equal(state.calls.filter(c=>c.path==='/v1/chat/completions').at(-1).body.reasoning_effort,'max');
    await model('reason-toggle');assert.deepEqual(await visibleModes(),['none','on']);await choose('on');assert.equal(state.preferences.thinking,true);await context('on');await send('on');
    await model('reason-auto');assert.deepEqual(await visibleModes(),[]);assert(await page.isHidden('#thinking-bar'));assert(await (compact?page.isHidden('.compact-thinking'):page.isVisible('#thinking-note')));assert((await page.textContent('#thinking-note')).includes('automatique'));assert.equal(await page.evaluate(()=>thinkingEffort()),null);assert.equal(state.preferences.thinking_effort,'on','Automatic mode must not erase the last explicit global preference');assert.equal(Object.hasOwn(state.preferences.thinking_by_model,'reason-auto'),false);await context(null);await send(null);await page.evaluate(()=>uiPersistPreferences());assert.equal(state.preferences.thinking_effort,'on');
    await model('reason-forced');assert.deepEqual(await visibleModes(),['xhigh']);assert.equal(await page.evaluate(()=>thinkingEffort()),'xhigh');assert(!(await page.textContent('#thinking-note')).includes('aucune réflexion'));assert.equal(await page.evaluate(()=>thinkingCanDisable()),false);await context('xhigh');await send('xhigh');await page.evaluate(()=>error({code:'thinking_without_answer',message:'Erreur de test'}));assert(await page.isHidden('#retry-without-thinking'));await page.evaluate(()=>error(''));
    await model('reason-forced-on');assert.deepEqual(await visibleModes(),['on']);assert.equal(await page.evaluate(()=>thinkingEffort()),'on');assert((await page.textContent('#thinking-note')).includes('activée'));assert(!(await page.textContent('#thinking-note')).includes('désactiver'));assert.equal(await page.evaluate(()=>thinkingCanDisable()),false);await context('on');await send('on');
    await model('reason-effort');assert.equal(await page.evaluate(()=>thinkingEffort()),'max');rows[0].capabilities.reasoning_efforts=['none','high'];await page.evaluate(()=>models());await ready();assert.deepEqual(await visibleModes(),['none','high']);assert.equal(await page.evaluate(()=>thinkingEffort()),'none');assert.equal(state.preferences.thinking_by_model['reason-effort'],'none','A withdrawn level must not remain persisted as the active choice');const retained=JSON.parse(JSON.stringify(state.preferences));rows[0].available=false;await page.evaluate(()=>models());await ready();assert(await page.isDisabled('#send'));assert.deepEqual(state.preferences,retained,'An unavailable model must preserve saved reasoning choices');rows[0].available=true;await page.evaluate(()=>models());await ready();
    const chatBeforeCorrection=await page.evaluate(()=>currentId);
    await page.evaluate(()=>showView('corrector'));await page.fill('#corrector-text','Texte du correcteur direct.');await page.click('#corrector-correct');await page.waitForFunction(()=>correctorAnswer.content==='Réponse du catalogue de test.');await ready();assert.equal(state.calls.filter(c=>c.path==='/v1/chat/completions').at(-1).body.reasoning_effort,undefined);assert.equal(state.preferences.thinking_by_model['reason-forced'],'xhigh');
    await page.getByRole('button',{name:'Retour à la conversation'}).click();
    assert.equal(await page.evaluate(()=>currentId),chatBeforeCorrection);
    await page.evaluate(()=>showView('corrector'));
    await page.locator('#corrector-result').getByText('Réponse du catalogue de test.',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Retour à la conversation'}).click();
    await page.close();await sleep(75);state.preferences={thinking_effort:'high',thinking:true};page=await newPage();await page.goto('http://127.0.0.1:'+server.address().port);await ready();assert.equal(await page.evaluate(()=>thinkingEffort()),'high','Legacy global preferences apply when a model has no saved choice');assert.equal(state.preferences.thinking_by_model['reason-effort'],'high');await page.evaluate(()=>{library.find(c=>c.id===currentId).model='retired-model';return flushHistory();});await page.close();await sleep(75);state.preferences={thinking_effort:'max',thinking:true,thinking_by_model:{'reason-effort':'max','retired-model':'max'}};const prefsCalls=state.calls.filter(c=>c.path==='/client/preferences').length;page=await newPage();await page.goto('http://127.0.0.1:'+server.address().port);await ready();assert(await page.isDisabled('#send'));assert.equal(await page.evaluate(()=>thinkingEffort()),null);assert.equal(state.calls.filter(c=>c.path==='/client/preferences').length,prefsCalls,'A restored unavailable model must not normalize saved levels without metadata');assert.equal(state.preferences.thinking_effort,'max');assert.equal(state.preferences.thinking_by_model['retired-model'],'max');assert.deepEqual(errors,[]);
    return {platform,passed:true,all_eight_efforts_exact_in_chat:true,...(compact?{compact_pointer_and_keyboard:true}:{all_eight_efforts_exact_in_chat_and_context:true}),model_specific_controls:true,nemotron_maximum_is_announced_high:true,per_model_choice_restored:true,toggle_on_exact:true,automatic_override_omitted:true,forced_level_preserved:true,forced_on_preserved:true,late_metadata_during_turn_keeps_snapshot:true,withdrawn_level_normalized_and_persisted:true,unavailable_model_keeps_preferences:true,restored_unknown_model_keeps_preferences:true,legacy_preferences_supported:true,corrector_direct_unchanged:true,controls_fit_viewport:true};
  }catch(error){console.error(JSON.stringify({platform,errors,ui:await page.evaluate(()=>({model:conversationModel(),effort:thinkingEffort(),modes:uiThinkingModes,preferences:uiThinkingByModel,connected,busy}))},null,2));throw error;}
  finally{await page.close();server.closeAllConnections?.();await new Promise(r=>server.close(r));}
}
async function main(){const {chromium,options}=require('./browser_test_support.cjs');const browser=await chromium.launch(options);try{const checks=[];for(const platform of ['windows-compact','windows','android'])checks.push(await check(browser,platform));console.log(JSON.stringify({passed:true,checks,simulation:'Local catalogue, preferences and SSE fixtures; no private provider, server model or credential'},null,2));}finally{await browser.close();}}
main().catch(error=>{console.error(error);process.exitCode=1;});
