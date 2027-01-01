/* The project assistant uses the Conversations composer and the existing thread API. */
(() => {
  if (!['windows','web','linux'].includes(platformCapabilities.platform)) return;
  const composer=$('composer'), prompt=$('prompt'), transcript=$('messages');
  const workspace=document.querySelector('[data-view="chat"]');
  if(!composer||!prompt||!transcript||!workspace)return;
  const shellToolbar=workspace.querySelector('.conversation-toolbar');
  const personalPlaceholder=prompt.placeholder;
  const select=wsElement('select');select.id='conversation-project';select.setAttribute('aria-label','Projet');
  if(shellToolbar){
    const scopeLabel=wsElement('label','Projet ', 'conversation-project-scope');
    scopeLabel.append(select);shellToolbar.insertBefore(scopeLabel,shellToolbar.querySelector('.model-choice'));
  }
  const json=(method,value,signal)=>({method,signal,headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
  async function request(path, options = {}) {
    const response=await fetch(path,{credentials:'same-origin',...options});
    if(!response.ok){
      const errorBody=await response.json().catch(()=>({}));
      const failure=new Error(typeof errorBody.detail==='string'?errorBody.detail:'Le suivi du projet est indisponible.');
      failure.status=response.status;throw failure;
    }
    return response;
  }
  function element(tag, attributes, ...children) {
    const node=wsElement(tag);
    for(const [key,val] of Object.entries(attributes||{})){
      if(key==='onClick')node.addEventListener('click',val);
      else if(key==='className')node.className=val;
      else node.setAttribute(key,val);
    }
    node.append(...children);return node;
  }
  function openSource(source) {
    const id=source?.source_id;
    if(!/^[A-Za-z0-9_-]{1,128}$/.test(id || ''))return;
    const full=()=>uiOpenProjectWorkspace('/app/sources?source='+encodeURIComponent(id));
    if(typeof window.kiaraReadBeside!=='function'){full();return;}
    const title=source.label||source.title||'Source du projet';
    const lines=[source.quote||source.excerpt||''].filter(Boolean);
    window.kiaraReadBeside({title:'Source · '+title,lines,
      action:{label:'Ouvrir la source complète',run:full}});
    const body=$('ws-side-text'),initial=body?.firstChild;
    return fetch('/v1/sources/'+encodeURIComponent(id),{credentials:'same-origin'})
      .then(response=>response.ok?response.json():null)
      .then(data=>{
        if(!data||$('ws-side')?.hidden||!initial||initial.parentNode!==body)return;
        const extracts=(data.artifacts||[]).filter(item=>typeof item.text==='string'&&item.text.trim()).map(item=>item.text.slice(0,4000));
        const name=data.metadata?.subject||data.metadata?.filename||title;
        window.kiaraReadBeside({title:'Source · '+name,lines:[...(source.quote||source.excerpt?[source.quote||source.excerpt]:[]),...extracts],
          action:{label:'Ouvrir la source complète',run:full}});
      })
      .catch(()=>{});
  }
  const followup=createFollowup();
  transcript.append(followup.feed);
  window.kiaraProjectConversation={get active(){return false;},openWindowsSource(id,excerpt){return openSource({source_id:id,excerpt});}};
  window.kiaraProjectFollowup={
    get active(){return followup.replyActive();},
    leave(){followup.leaveReply();},
  };

  // Synchronisation avec le panneau de suivi, dans les deux sens. Le signal
  // ne contient que compte, projet, clé et révision : jamais de réponse ni de
  // texte privé, et il ne provoque aucune écriture serveur.
  const SYNC_KEY='kiara:project-question-resolved:v1';
  const SYNC_MAX_AGE=10*60*1000;
  const syncAccount=typeof config==='undefined'?'local':String(config.storage||'local');
  function peerSignal(raw){
    if(typeof raw!=='string'||!raw)return null;
    let data;
    try{data=JSON.parse(raw);}catch{return null;}
    if(!data||typeof data!=='object'||data.account!==syncAccount)return null;
    if(!/^[A-Za-z0-9_.:-]{1,200}$/.test(String(data.project_id||''))
      ||!/^[A-Za-z0-9_.:-]{1,200}$/.test(String(data.key||'')))return null;
    const revision=Number(data.revision);
    if(!Number.isInteger(revision)||revision<0||revision>999999)return null;
    const at=Number(data.at),now=Date.now();
    if(!Number.isFinite(at)||at>now+60000||now-at>SYNC_MAX_AGE)return null;
    return {projectId:data.project_id,key:String(data.key),revision};
  }
  function broadcastResolution(projectId,key,revision){
    try{
      localStorage.setItem(SYNC_KEY,JSON.stringify({account:syncAccount,
        project_id:projectId,key,revision,at:Date.now()}));
    }catch{/* Sans mémoire locale, chaque liste reste cohérente pour elle-même. */}
  }
  window.addEventListener('storage',event=>{
    if(event.key!==SYNC_KEY||!event.newValue)return;
    const signal=peerSignal(event.newValue);
    if(signal)followup.resolveFromPeer(signal);
  });
  let requested,requestedContext=null,requestBusy=false,signature='';
  function readLinkedProject(){
    const context=globalThis.kiaraGanttContext?.read(location);
    if(!context?.projectId)return;
    requested=context.projectId;
    requestedContext=context.task||context.label?context:null;
  }
  function clearProjectLocation(){
    const url=new URL(location.href);
    let changed=false;
    for(const key of ['projet','project','kiaraGanttTask','kiaraGanttLabel','ganttTask','ganttLabel']){
      if(url.searchParams.has(key)){url.searchParams.delete(key);changed=true;}
    }
    if(/^#(?:projet=|kiaraGantt|gantt)/.test(url.hash)||/^#/.test(url.hash)&&/[?&](?:projet|project|kiaraGanttTask|kiaraGanttLabel)=/.test(url.hash)){
      url.hash='';changed=true;
    }
    if(changed)history.replaceState(history.state,'',url.pathname+url.search+url.hash);
  }
  function openRequestedProject(){
    if(requested===undefined||requestBusy||conversationLocked()||!ws.data?.projects)return;
    const projectId=requested;
    const project=ws.data.projects.find(item=>item.id===projectId);
    if(projectId&&(!project||!wsIsAgentProject(projectId))){
      if(ws.data.project_catalogue?.state==='ready'){requested=undefined;error('Ce projet est indisponible.');}
      return;
    }
    requested=undefined;
    if((wsCurrent()?.project_id||'')!==projectId){
      const saved=library.find(item=>(item.project_id||'')===projectId&&!item.archived&&!isCorrection(item));
      if(saved)openHistoryRecord(saved);
      else{
        const previous=currentId;
        $('new').click();
        if(currentId===previous){select.value=wsCurrent()?.project_id||'';return;}
        wsCurrent().project_id=projectId||null;
        save();wsChatSelections();drawLibrary();
      }
    }
    select.value=projectId;
    if(location.hash.startsWith('#projet=')||/^#(?:kiaraGantt|gantt)/.test(location.hash)||/^(?:projet|project|kiaraGanttTask|kiaraGanttLabel)=/.test(location.hash.slice(1))||/[?&](?:projet|project|kiaraGanttTask|kiaraGanttLabel)=/.test(location.search))clearProjectLocation();
    followup.scope();
    followup.applyGantt(requestedContext,projectId);
    requestedContext=null;
    showView('chat');
    prompt.focus();
  }
  function sync(){
    const projects=(ws.data?.projects||[]).filter(project=>(!project.archived||project.id===wsCurrent()?.project_id)
      &&wsIsAgentProject(project.id));
    const key=JSON.stringify(projects.map(project=>[project.id,project.title]));
    if(key!==signature){
      signature=key;select.replaceChildren(new Option('Conversation personnelle',''),
        ...projects.map(project=>new Option(project.title,project.id)));
    }
    select.value=wsCurrent()?.project_id||'';
    select.disabled=conversationLocked()||requestBusy;
    followup.feed.hidden=workspace.hidden;
    followup.scope();
    openRequestedProject();
  }
  select.addEventListener('change',()=>{
    requested=select.value;
    openRequestedProject();
  });
  readLinkedProject();
  window.addEventListener('hashchange',()=>{readLinkedProject();openRequestedProject();});
  window.addEventListener('message',event=>{
    if(event.origin!==location.origin||event.source!==window.parent||window.parent===window)return;
    const context=globalThis.kiaraGanttContext?.fromMessage(event.data);
    if(['kiara:project-conversation','kiara:gantt-context'].includes(event.data?.type)){
      const projectId=typeof event.data.projectId==='string'?event.data.projectId:context?.projectId;
      if(projectId)requested=projectId;
      if(context&&(context.task||context.label))requestedContext={...context,projectId:context.projectId||projectId};
      openRequestedProject();
    }
  });
  document.addEventListener('kiara:gantt-context',event=>{
    const context=event.detail;
    if(!context?.projectId)return;
    requested=context.projectId;
    requestedContext=context.task||context.label?context:null;
    openRequestedProject();
  });
  const baseButtons=buttons;
  buttons=function(){baseButtons();sync();updateSend();};
  function updateSend(){
    if(conversationLocked()||requestBusy){$('send').disabled=true;return;}
    const proactive=!chatAttachments.length&&Boolean(followup.intent(prompt.value.trim()));
    $('send').disabled=!proactive&&(!connected||!conversationModelAvailable());
  }
  prompt.addEventListener('input',updateSend);
  $('retry-without-thinking')?.addEventListener('click',()=>setProjectThinking(false),true);
  const baseRender=render;
  render=function(){baseRender();transcript.append(followup.feed);sync();followup.onRender();};
  const baseDrawProjects=wsDrawProjects;
  wsDrawProjects=function(){baseDrawProjects();sync();};
  composer.addEventListener('submit',async event=>{
    if(requestBusy){event.preventDefault();event.stopImmediatePropagation();return;}
    if(followup.target()&&chatAttachments.length){
      event.preventDefault();event.stopImmediatePropagation();error('Retire les pièces jointes pour répondre à la question ou annule la réponse.');return;
    }
    if(conversationLocked()||!wsIsAgentProject(wsCurrent()?.project_id)||chatAttachments.length)return;
    const query=prompt.value.trim(),intent=followup.intent(query);
    if(!intent)return;
    event.preventDefault();event.stopImmediatePropagation();
    const conversation=wsCurrent(),target=followup.target();
    requestBusy=true;buttons();error('');
    try{
      const response=await followup.submit(query,intent);
      if(wsCurrent()!==conversation)return;
      if(!messages.length&&/^Conversation|^Nouvelle conversation/.test(conversation.title))conversation.title=query.slice(0,70);
      messages.push({role:'user',content:target?target+'\n'+query:query});
      if(response)messages.push({role:'assistant',content:response});
      if(prompt.value.trim()===query){prompt.value='';prompt.style.height='';prompt.dispatchEvent(new Event('input',{bubbles:true}));}
      render();save();drawLibrary();chatScrollLatest();
    }catch(failure){if(wsCurrent()===conversation)error(failure);}
    finally{
      requestBusy=false;buttons();
      if(wsCurrent()===conversation)prompt.focus();
    }
  },true);
  sync();
  void clientReady.then(()=>{
    if(!ws.data&&(platformCapabilities.platform==='windows'||platformCapabilities.managed_desktop===true)&&!connected)return wsRefresh();
  }).catch(cause=>error(cause,'Impossible de charger les projets. Réessayez.'));

  function createFollowup() {
    const feed = wsElement('div', undefined, 'project-followup-chat');
    let id = '', conversationId, channel, snapshot, notices = [], proposals = [], timer;
    let selected, draftProposal, replyTarget, clarification, confirmation = false, info = '', failure = '', auditRequestId, requestedAudit;
    let refreshId=0,sendingFollowup = false, autoResume = '';
    let ordinaryDraft='', replyKey='', gantt=null;
    const replyDrafts=new Map();

    const replyBar=wsElement('section',undefined,'followup-reply-bar');
    replyBar.id='followup-reply-bar';replyBar.hidden=true;replyBar.setAttribute('aria-label','Réponse ciblée');
    const replyBarLabel=wsElement('span',undefined,'followup-reply-label');
    replyBarLabel.id='followup-reply-label';
    const replyBarBack=element('button',{type:'button',className:'secondary chat-text-button',
      onClick:()=>leaveQuestion()},'Revenir au fil');
    replyBar.append(replyBarLabel,replyBarBack);
    const ganttBar=wsElement('section',undefined,'followup-gantt-bar');
    ganttBar.id='followup-gantt-bar';ganttBar.hidden=true;ganttBar.setAttribute('aria-label','Contexte du planning');
    const ganttText=wsElement('span',undefined,'followup-gantt-label');
    const ganttRead=element('button',{type:'button',className:'secondary chat-text-button',
      onClick:async()=>{
        const context=gantt;
        if(!context?.task)return;
        const title='Tâche · '+(context.label||'Planning');
        window.kiaraReadBeside?.({title,lines:['Chargement de la tâche…']});
        const side=$('ws-side');
        const loading=$('ws-side-text')?.firstChild;
        const update=lines=>{
          if(gantt===context&&side&&!side.hidden&&loading&&loading.parentNode===$('ws-side-text'))window.kiaraReadBeside?.({title,lines});
        };
        try{
          const response=await request('/api/v1/projects/'+encodeURIComponent(context.projectId)+'/planning/items/tasks/'+encodeURIComponent(context.task));
          const {item,parent,responsible}=await response.json();
          const lines=[];
          for(const [label,amount] of [['Statut',taskStatus[item.status]||item.status],
            ['Début',item.start_date],['Fin',item.end_date],['Échéance',!item.end_date&&item.due_date],
            ['Charge prévue',item.planned_hours?value(item.planned_hours,'hours'):''],
            ['Responsable',[responsible?.first_name,responsible?.last_name].filter(Boolean).join(' ')],
            ['Tâche parente',parent?.title]]){
            if(amount)lines.push(label+' · '+String(amount).replace(/^(\d{4})-(\d{2})-(\d{2})$/,'$3/$2/$1'));
          }
          if(item.comment)lines.push(item.comment);
          update(lines.length?lines:['Aucune date ni note renseignée.']);
        }catch{update(['Impossible de charger la tâche. Vous pouvez réessayer ou la consulter dans le Gantt.']);}
      }},'Lire la tâche');
    const ganttInsert=element('button',{type:'button',className:'secondary chat-text-button',
      onClick:()=>insertGanttMention()},'Ajouter la mention');
    const ganttBack=element('button',{type:'button',className:'secondary chat-text-button',
      onClick:()=>{
        const project=gantt?.projectId||id,key=gantt?.task||'';
        const target=typeof wsProjectDiagramPage==='function'?wsProjectDiagramPage(project,key):
          globalThis.kiaraGanttContext?.diagramPath(project,key,
            {unified:typeof wsUsesUnifiedProjectPage!=='function'||wsUsesUnifiedProjectPage()});
        if(!target)return;
        if(typeof wsTry==='function')return wsTry(()=>uiOpenProjectWorkspace(target));
        return uiOpenProjectWorkspace(target);
      }},'Voir dans le Gantt');
    ganttBar.append(ganttText,ganttRead,ganttInsert,ganttBack);
    composer.before(ganttBar);
    composer.before(replyBar);
    function replyTargetKey(){
      if(!replyTarget)return '';
      if(replyTarget.kind==='question')return 'question:'+(replyTarget.question?.key||'');
      return replyTarget.kind+':'+(replyTarget.proposal?.id||'');
    }
    function hideReplyBar(){replyBar.hidden=true;replyBarLabel.textContent='';replyKey='';}
    function showReplyBar(text){replyBarLabel.textContent=text;replyBar.hidden=false;}
    function beginReply(target,placeholder,label){
      if(!replyTarget)ordinaryDraft=prompt.value;
      if(replyKey)replyDrafts.set(replyKey,prompt.value);
      replyTarget=target;replyKey=replyTargetKey();
      prompt.value=replyDrafts.get(replyKey)||'';
      prompt.placeholder=placeholder;
      prompt.setAttribute('aria-describedby',target.kind==='question'?'followup-target':'followup-reply-label');
      showReplyBar(label||'Réponse ciblée de suivi');
      prompt.style.height='';prompt.dispatchEvent(new Event('input',{bubbles:true}));prompt.focus();
    }
    function leaveReply(){
      if(!replyTarget)return;
      if(replyKey)replyDrafts.set(replyKey,prompt.value);
      replyTarget=null;clarification=null;info='';
      // Le texte saisi reste dans le composeur : quitter la réponse ne doit
      // jamais effacer un brouillon. Sans texte ciblé, le brouillon ordinaire
      // reprend sa place.
      if(!prompt.value.trim())prompt.value=ordinaryDraft;
      ordinaryDraft='';
      prompt.placeholder=personalPlaceholder;prompt.removeAttribute('aria-describedby');
      prompt.dispatchEvent(new Event('input',{bubbles:true}));
      hideReplyBar();prompt.focus();
    }
    function insertGanttMention(){
      if(!gantt)return;
      const mention=globalThis.kiaraGanttContext?.mention(gantt.label,gantt.task)||'';
      if(!mention||prompt.value.includes(mention.trim()))return;
      prompt.value=(prompt.value.trim()?prompt.value.replace(/\s*$/,'')+'\n\n':'')+mention;
      prompt.dispatchEvent(new Event('input',{bubbles:true}));
      prompt.focus();prompt.setSelectionRange(prompt.value.length,prompt.value.length);
      ganttInsert.hidden=true;
    }
    function applyGantt(context,projectId){
      if(!context||!context.projectId||context.projectId!==projectId)return;
      gantt=context;
      const label=context.label||'Tâche';
      ganttText.textContent='Planning · '+label;
      ganttRead.hidden=!context.task;
      ganttInsert.hidden=!prompt.value.trim()||!context.label;
      ganttBar.hidden=false;
      const mention=globalThis.kiaraGanttContext?.mention(context.label,context.task)||'';
      if(!prompt.value.trim()&&mention){
        prompt.value=mention;prompt.dispatchEvent(new Event('input',{bubbles:true}));
        prompt.focus();prompt.setSelectionRange(prompt.value.length,prompt.value.length);
      }
    }
    function hideGantt(){gantt=null;ganttBar.hidden=true;ganttText.textContent='';}

    const projectId = () => wsCurrent()?.project_id && wsIsAgentProject(wsCurrent().project_id) ? wsCurrent().project_id : '';
    const path = suffix => '/api/v1/projects/'+encodeURIComponent(id)+'/autonomy'+suffix;
    const call = async (suffix, options = {}) => {
      const current=channel;
      const response=await request(path(suffix),{...options,signal:current.signal});
      const result=await response.json();
      current.signal.throwIfAborted();
      return result;
    };
    const action = (suffix, method, data) => call(suffix,json(method,data));
    const dateTime = value => new Date(value).toLocaleString('fr-FR',{dateStyle:'short',timeStyle:'short'});
    const progress = new Set(['queued','running','waiting_idle','waiting_model','waiting_budget']);
    const open = question => (question.detected!==false || !question.phase)
      && !['resolved','dismissed','pending_validation'].includes(question.status);
    // Contrat réel du POST : même affaire, même clé, puis la révision atteinte.
    // Une précision ne modifie rien et renvoie la révision envoyée ; une
    // réponse enregistrée l'a avancée d'exactement une révision et renvoie un
    // statut reconnu. Toute autre forme, y compris un 200 vide ou sans statut,
    // ne confirme rien.
    const SETTLED_STATUSES=new Set(['resolved','pending_validation','dismissed']);
    const OPEN_STATUSES=new Set(['open','unconfirmed','deferred','waiting']);
    function acknowledged(result,question) {
      if(!result||typeof result!=='object'||result.project_id!==id)return null;
      const sent=Number(question?.revision);
      if(!Number.isInteger(sent)||sent<0)return null;
      const matches=(Array.isArray(result.items)?result.items:[])
        .filter(entry=>entry&&String(entry.key)===String(question.key));
      if(matches.length!==1)return null;
      const entry=matches[0];
      const revision=Number(entry.revision);
      if(!Number.isInteger(revision)||revision<0)return null;
      if(entry.clarification)return revision===sent?entry:null;
      if(revision!==sent+1)return null;
      const status=entry.value?.status;
      return SETTLED_STATUSES.has(status)||OPEN_STATUSES.has(status)?entry:null;
    }
    // Une réponse enregistrée retire immédiatement la question et ses doublons,
    // y compris pour un report, une attente ou une réponse incertaine. Le suivi
    // métier reste actif côté serveur et une vraie relance revient avec une
    // révision supérieure, donc une identité différente.
    const resolvedQuestions=new Map();
    const unresolved = question => Boolean(question) && question.active!==false
      && !(resolvedQuestions.get(String(question.key||'')) >= Number(question.revision||0));
    function dedupeNotices(rows) {
      const seen=new Set();
      return (rows||[]).filter(row=>{
        if(!row||seen.has(row.id))return false;
        seen.add(row.id);
        const keys=new Set();
        row.questions=(row.questions||[]).filter(question=>{
          const key=String(question?.key||'');
          if(!key||keys.has(key))return false;
          keys.add(key);return true;
        });
        return true;
      });
    }
    function clearResolved(question) {
      const key=String(question?.key||'');
      const revision=Number(question?.revision);
      if(!key||!Number.isInteger(revision)||revision<0)return;
      const previous=resolvedQuestions.get(key);
      resolvedQuestions.set(key,Math.max(Number.isFinite(previous)?previous:-1,revision));
      // Seules la clé et la révision effectivement traitées sont masquées : une
      // relance plus récente garde sa place dans les listes déjà ouvertes.
      const stale=item=>String(item.key||'')===key&&Number(item.revision||0)<=revision;
      notices=notices.map(row=>({...row,
        questions:(row.questions||[]).filter(item=>!stale(item)),
        alerts:(row.alerts||[]).filter(item=>!stale(item))}));
    }
    const field = {
      remaining_hours:'Reste à faire',contractual_date:'Date contractuelle',
      forecast_date:'Date prévisionnelle',actual_date:'Date réelle',
    };
    const taskStatus={todo:'À faire',assigned:'Affectée',in_progress:'En cours',blocked:'Bloquée',
      done:'Terminée',cancelled:'Annulée'};
    const value = (item,unit) => item==null||item===''?'Non renseigné':unit==='hours'?item+' h':String(item);
    const readableDate = item => item?String(item).split('-').reverse().join('/'):'Sans date';
    const unread = () => notices.find(row=>!row.read_at&&(row.alerts.some(item=>item.active)||row.questions.some(unresolved)));
    const control = (label, run) => element('button',{type:'button',className:'secondary chat-text-button',
      onClick:event=>void invoke(run,event.currentTarget)},label);

    function bubble(text) {
      const body=wsElement('div',undefined,'content');
      if(text)body.append(wsElement('p',text));
      feed.append(element('article',{className:'message assistant'},
        wsElement('div','Kiara','label'),body));
      return body;
    }

    function statusText() {
      const audit=snapshot?.audit;
      if(!audit)return '';
      if(audit.status==='partial')return 'Analyse partielle. '+(audit.reason || 'Certaines sources restent à examiner.');
      if(audit.status==='completed')return 'Bilan du '+dateTime(audit.finished_at || audit.requested_at)+'.';
      if(audit.status==='failed')return 'L’analyse n’a pas abouti. Tu peux la reprendre.';
      if(audit.status==='waiting_model')return 'L’analyse reprendra quand le modèle sera disponible.';
      if(audit.status==='waiting_idle')return 'L’analyse reprendra quand Kiara sera disponible.';
      if(audit.status==='waiting_budget')return 'L’analyse reprendra au prochain créneau.';
      return progress.has(audit.status)?'Analyse en cours.':'';
    }

    function readingProgress() {
      const raw=snapshot?.audit?.reading_progress ?? snapshot?.reading_progress;
      if(!raw||typeof raw!=='object')return null;
      const amount=item=>Number.isFinite(Number(item))?Math.max(0,Math.trunc(Number(item))):0;
      const processed=amount(raw.processed),failed=amount(raw.failed),total=amount(raw.total);
      const remaining=raw.remaining==null?Math.max(0,(total||processed+failed)-processed):amount(raw.remaining);
      if(!processed&&!total&&!remaining&&!failed)return null;
      return {processed,total:total||processed+remaining,failed,remaining};
    }

    function progressText(reading) {
      const examined=reading.total?reading.processed+' sur '+reading.total+' éléments examinés'
        :reading.processed+' éléments examinés';
      const rest=reading.remaining?(reading.remaining===1?'1 reste à examiner':reading.remaining+' restent à examiner'):'';
      const errors=reading.failed?(reading.failed===1?'1 en échec':reading.failed+' en échec'):'';
      return [examined,rest,errors].filter(Boolean).join(' · ')+'.';
    }

    function resumable() {
      const audit=snapshot?.audit;
      return Boolean(audit&&['partial','failed'].includes(audit.status)&&snapshot?.available
        &&snapshot.can_control&&!snapshot.paused);
    }

    function decisionCard(proposal) {
      const impact=proposal.impact;
      const body=bubble('Proposition à examiner');
      if(proposal.reason)body.append(wsElement('p',proposal.reason));
      if(!impact){body.append(wsElement('p','L’aperçu ou les sources ont changé.'));return;}
      if(proposal.change.kind==='gantt'){
        for(const row of impact.taches?.lignes || [])body.append(wsElement('p',
          (row.nom || 'Tâche')+' · '+readableDate(row.avant?.debut)+' – '+readableDate(row.avant?.fin)
          +' → '+readableDate(row.apres?.debut)+' – '+readableDate(row.apres?.fin)));
        for(const row of impact.marges?.lignes || [])body.append(wsElement('p',
          row.nom+' · marge '+value(row.avant?.marge_totale)+' → '+value(row.apres?.marge_totale)+' j'));
        const names=impact.noms_taches || {};
        for(const [changes,verb] of [[impact.liens?.ajoutees || [],'Lien ajouté'],[impact.liens?.retirees || [],'Lien retiré']]){
          for(const row of changes)body.append(wsElement('p',verb+' · '+(names[row.predecesseur] || 'Tâche')+
            ' → '+(names[row.successeur] || 'Tâche')+' · '+row.type+(row.decalage?' · '+row.decalage+' j':'')));
        }
        for(const [changes,verb] of [[impact.affectations?.ajoutees || [],'Affectation ajoutée'],
          [impact.affectations?.retirees || [],'Affectation retirée'],[impact.affectations?.modifiees || [],'Affectation modifiée']]){
          for(const row of changes)body.append(wsElement('p',verb+' · '+(names[row.tache] || 'Tâche')+
            ' · '+(row.ressource_nom || 'Ressource')+' · '+value(row.avant?.charge ?? row.charge)+
            (row.apres?' → '+value(row.apres.charge):'')));
        }
        for(const row of impact.structure?.lignes || []){
          const describe=item=>item?[item.nom,item.parent?'regroupée':'',item.duree!=null?item.duree+' j':'',
            item.avancement!=null?item.avancement+' %':'',item.priorite].filter(Boolean).join(' · '):'Absente';
          body.append(wsElement('p',describe(row.avant)+' → '+describe(row.apres)));
        }
        for(const issue of [...(impact.alertes || []),...(impact.diagnostics || [])]){
          if(issue.message)body.append(wsElement('p',issue.message));
        }
      }else{
        if(impact.title)body.append(wsElement('strong',impact.title));
        body.append(wsElement('p',(field[impact.field] || 'Valeur')+' · '+value(impact.before,impact.unit)
          +' → '+value(impact.after,impact.unit)));
        if(impact.at_completion_after!=null)body.append(wsElement('p','Prévision à terminaison · '+
          value(impact.at_completion_after,'hours')+(impact.over_budget_after?' · dépassement de '+impact.over_budget_after+' h':'')));
      }
      for(const source of proposal.sources || []){
        if(source.source_id)body.append(control(source.label || source.quote || 'Examiner la source',
          ()=>openSource({...source,excerpt:source.quote || source.excerpt})));
      }
      if(!proposal.can_validate){
        const labels={accepted:'Modification appliquée.',rejected:'Proposition refusée.',stale:'Les données ont changé depuis cet aperçu.'};
        if(labels[proposal.status])body.append(wsElement('p',labels[proposal.status]));
        if(proposal.status==='stale'&&proposal.reason&&snapshot?.can_control){
          body.append(proposal.from_scenario?control('Relancer la comparaison',compareScenarios):
            control('Recalculer l’aperçu',()=>correct(proposal)));
        }
        return;
      }
      if(proposal.until)body.append(wsElement('p','Reprise prévue le '+dateTime(proposal.until)+'.'));
      if(confirmation){
        body.append(wsElement('p','Confirme l’application de la modification affichée.'));
        body.append(control('Confirmer et appliquer',()=>decide(proposal,'accept')),
          control('Annuler',()=>{confirmation=false;}));
      }else{
        body.append(control('Valider la proposition',()=>{confirmation=true;}),
          control('Refuser',()=>beginReply({kind:'reject',proposal},'Explique le refus…','Réponse à la proposition · refus')),
          control('Reporter',()=>beginReply({kind:'defer',proposal},'Indique une date de reprise…','Réponse à la proposition · report')),
          ...(proposal.change.kind==='remaining_hours'?[
            control('Corriger',()=>beginReply({kind:'correct',proposal},
              'Indique le nouveau reste à faire en heures…','Réponse à la proposition · correction'))]:[]));
        if(replyTarget?.kind==='defer'&&replyTarget.proposal.id===proposal.id)
          body.append(dateInput('Date et heure de reprise',instant=>decide(proposal,'defer',{until:instant})));
      }
    }

    function dateInput(label, apply) {
      const input=element('input',{type:'datetime-local','aria-label':label});
      return element('div',{className:'chat-reply-actions'},input,control('Enregistrer',()=>{
        const date=new Date(input.value);
        if(!input.value||!Number.isFinite(date.getTime())||date.getTime()<=Date.now())throw new Error('Choisis une date future.');
        return apply(date.toISOString());
      }));
    }

    function comparisonMessage() {
      const {comparison,automatic}=selected;
      const base=comparison.baseline;
      const body=bubble('Comparaison des scénarios');
      if(base)body.append(wsElement('p',base.task+' · fin actuelle '+readableDate(base.task_end)+
        ' · marge '+base.margin_days+' j ouvrés'+(base.due_date?' · échéance '+readableDate(base.due_date):'')+'.'));
      for(const option of comparison.options){
        body.append(wsElement('strong',option.label));
        if(!option.available){body.append(wsElement('p',option.reason));continue;}
        body.append(wsElement('p','Fin de tâche '+readableDate(option.task_end)+' · fin du projet '+
          readableDate(option.project_end)+' · marge '+option.margin_days+' j ouvrés.'));
        body.append(wsElement('p','Charge '+option.load+' j-ressource · surcharge '+option.overload+
          ' contre '+base.overload+' aujourd’hui. '+option.assumption));
        if(option.responsible)body.append(wsElement('p','Affectation envisagée · '+option.responsible.name+
          ' à '+option.responsible.share_pct+' %.'));
        if(option.avoided)body.append(wsElement('p','Option à proposer en dernier selon tes préférences.'));
        if(snapshot?.can_control){
          const review=control('Examiner ce scénario',()=>chooseScenario(option,automatic));
          review.setAttribute('aria-label','Examiner le scénario · '+option.label);
          body.append(review);
        }
      }
    }

    function anticipationMessage() {
      const {view}=selected;
      const result=view.result;
      if(view.closure){
        const body=bubble('Bilan de clôture');
        for(const finding of view.closure.findings)body.append(wsElement('p',finding));
        const count=view.closure.decisions;
        body.append(wsElement('p',(count.accepted||0)+' scénarios appliqués · '+(count.rejected||0)+' refusés.'));
        for(const watch of view.closure.watchpoints)body.append(wsElement('p','À retenir · '+watch));
        return;
      }
      const body=bubble('Risques à venir');
      if(!result)body.append(wsElement('p','Lance une analyse pour commencer à suivre les évolutions.'));
      else if(!result.risks.length)body.append(wsElement('p',result.weeks>=4?
        'Aucune dérive continue n’a été détectée dans les données comparables.':
        'Il faut quatre semaines comparables pour établir une tendance.'));
      for(const risk of result?.risks || []){
        body.append(wsElement('strong',risk.label),wsElement('p',risk.detail));
        if(risk.horizon_weeks!=null)body.append(wsElement('p','Horizon estimé · '+risk.horizon_weeks+' semaine(s).'));
        if(risk.points?.length)body.append(wsElement('p',risk.points.map(point=>
          readableDate(point.week)+' · '+point.value).join(' → ')));
      }
      for(const limit of result?.limits || [])body.append(wsElement('p',limit));
      body.append(control('Comparer les scénarios',compareScenarios));
      if(result?.automatic_comparison?.options.some(option=>option.available)){
        body.append(control('Voir les scénarios préparés',()=>{
          selected={kind:'comparison',comparison:result.automatic_comparison,automatic:true};
        }));
      }
      if(snapshot?.can_control)body.append(control('Réglages des scénarios',()=>{selected={kind:'scenario-settings',view};}));
    }

    function scenarioSettingsMessage() {
      const current=selected.view.settings;
      const body=bubble('Réglages des scénarios');
      body.append(wsElement('p',current.automatic?'Préparation automatique autorisée pour ce projet.':
        'La préparation automatique est désactivée pour ce projet.'));
      body.append(wsElement('p','Chaque application exige ta confirmation.'));
      if(current.actor&&current.changed_at)body.append(wsElement('p','Modifié par '+current.actor+' le '+dateTime(current.changed_at*1000)+'.'));
      body.append(control(current.automatic?'Retirer l’autorisation':'Autoriser la préparation automatique',
        ()=>updateScenarioSettings(!current.automatic,current.avoid)));
      const labels={delay:'report',reinforce:'renfort',reassign:'réaffectation'};
      for(const [kind,label] of Object.entries(labels)){
        const active=current.avoid.includes(kind);
        const advice=current.suggested_avoid.includes(kind)&&!active?' · déjà refusé plusieurs fois':'';
        body.append(control((active?'Reproposer en priorité le choix de ':'Proposer en dernier le choix de ')+label+advice,
          ()=>updateScenarioSettings(current.automatic,active?current.avoid.filter(item=>item!==kind):[...current.avoid,kind])));
      }
    }

    const taskGroup = item => item.id==='audit-critical-owner'?'Responsables des tâches':
      item.id==='audit-gantt-delay'?'Délais des tâches':
      item.id?.startsWith('audit-gantt-prerequisite-')?'Prérequis des tâches':'';
    const priority = {critical:0,important:1,watch:2,information:3};
    const later = item => ['waiting','deferred'].includes(item.status)&&
      !(item.remind_at&&Date.parse(item.remind_at)<=Date.now());
    function leaveQuestion(){
      leaveReply();
      selected=null;info='';
    }
    // Une confirmation reçue du panneau embarqué retire la même question des
    // listes déjà ouvertes ici, sans attendre le prochain polling. Le brouillon
    // et le texte du composeur restent intacts.
    function resolveFromPeer(signal){
      if(!id||!signal||signal.projectId!==id)return;
      const same=item=>String(item?.key||'')===signal.key
        &&Number(item?.revision||0)===signal.revision;
      const local=[];
      if(replyTarget?.question)local.push(replyTarget.question);
      if(clarification?.question)local.push(clarification.question);
      if(selected?.kind==='questions')local.push(...selected.items);
      for(const row of notices)local.push(...(row.questions||[]));
      const match=local.find(same);
      if(!match)return;
      const replyStale=Boolean(replyTarget?.question&&same(replyTarget.question));
      clearResolved(match);
      if(clarification&&same(clarification.question))clarification=null;
      if(selected?.kind==='questions'){
        selected.items=selected.items.filter(item=>!same(item));
        if(selected.items.length)selected.index=Math.min(selected.index,selected.items.length-1);
        else selected=null;
      }
      // Quitter la réponse sans effacer le brouillon : il reste disponible si
      // la question revient avec une révision plus récente.
      if(replyStale)leaveReply();
      if(replyStale||!selected||selected.kind==='questions')
        info='Question traitée dans le suivi du projet. Ton brouillon est conservé.';
      drawFeed();
    }
    function questionPanel(){
      const {items,index=0,mode}=selected;
      const question=items[index];
      const box=element('section',{className:'followup-question','aria-label':'Questions du projet'});
      feed.append(box);
      const close=control(replyTarget?'Annuler la réponse':'Fermer',leaveQuestion);
      if(!question){box.append(wsElement('span','Aucune question à traiter.'),close);return;}
      const headline=element('div',{className:'followup-actions'});
      const title=taskGroup(question)||(later(question)?'En attente':'Question du projet');
      headline.append(wsElement('strong',title),close);
      box.append(headline);
      if(items.length>1&&!replyTarget){
        const list=element('select',{'aria-label':'Choisir une question'});
        const groups=new Map();
        items.forEach((item,i)=>{
          const label=later(item)?'En attente':taskGroup(item)||'Projet';
          if(!groups.has(label)){
            const group=element('optgroup',{label});
            groups.set(label,group);list.append(group);
          }
          groups.get(label).append(new Option((i+1)+' · '+item.prompt.question,String(i)));
        });
        const label=new Option('Changer de question · '+(index+1)+' sur '+items.length,'');
        label.disabled=true;list.prepend(label);list.value='';
        list.addEventListener('change',()=>{
          selected.index=Number(list.value);selected.mode='';selected.date='';selected.reason='';failure='';drawFeed();
          feed.querySelector('select')?.focus();
        });
        headline.insertBefore(list,close);
      }
      const text=question.prompt.question;
      box.append(element('p',{id:'followup-target'},text));
      if(question.prompt.why&&question.prompt.why!==text)box.append(wsElement('p',question.prompt.why,'followup-muted'));
      if(question.answer)box.append(wsElement('p','Réponse précédente · '+question.answer));
      if(question.remind_at)box.append(wsElement('p','Rappel le '+dateTime(question.remind_at)));
      if(!snapshot?.can_control||!open(question))return;
      if(replyTarget){
        if(question.prompt.input==='phase'){
          const phases=element('select',{'aria-label':'Phase du projet'});
          phases.append(new Option('Choisir la phase…',''));
          for(const label of ['Lancement','Études','Approvisionnement','Fabrication','Essais','Installation','Réception','Clôture']){
            phases.append(new Option(label,label));
          }
          phases.addEventListener('change',()=>{
            if(!phases.value)return;
            if(prompt.value.trim()&&!Array.from(phases.options).some(option=>option.value===prompt.value)){
              phases.value='';prompt.focus();return;
            }
            prompt.value=phases.value;prompt.dispatchEvent(new Event('input',{bubbles:true}));prompt.focus();
          });
          box.append(phases);
        }
        if(question.prompt.impact&&['person','phase'].includes(question.prompt.input))box.append(wsElement('small',question.prompt.impact));
        return;
      }
      const actions=element('div',{className:'followup-actions'});
      const reply=control('Répondre',()=>choose(question));
      reply.classList.add('followup-primary');
      actions.append(reply,control('Me le rappeler',()=>{selected.mode='remind';}),
        control('Sans objet',()=>{selected.mode='dismiss';}));
      box.append(actions);
      if(mode==='remind'){
        const reminder=dateInput('Date et heure du rappel',remind_at=>
          changeQuestion(question,{status:'deferred',remind_at},'Rappel prévu le '+dateTime(remind_at)+'.'));
        const date=reminder.querySelector('input');
        date.value=selected.date||'';
        date.addEventListener('input',()=>{selected.date=date.value;});
        box.append(reminder);
      }
      if(mode==='dismiss'){
        const reason=element('input',{type:'text','aria-label':'Motif du classement',placeholder:'Pourquoi ce point est-il sans objet ?'});
        reason.value=selected.reason||'';
        reason.addEventListener('input',()=>{selected.reason=reason.value;});
        box.append(element('div',{className:'followup-actions'},reason,control('Confirmer le classement',()=>{
          if(!reason.value.trim())throw new Error('Indique le motif du classement.');
          return changeQuestion(question,{status:'dismissed',reason:reason.value.trim()},'Question classée sans objet.');
        })));
      }
    }
    async function changeQuestion(question,change,message){
      await action('/questions/'+encodeURIComponent(question.key),'PUT',{revision:question.revision,...change});
      leaveQuestion();info=message;
      await refresh();
    }
    function overview(){
      const notice=unread();
      const questions=(notice?.questions||[]).filter(unresolved);
      const alerts=(notice?.alerts||[]).filter(item=>item.active&&(item.group||!questions.some(q=>q.key===item.key)));
      const bar=element('section',{className:'followup-overview','aria-label':'Suivi du projet'});
      const status=statusText();
      const brief=!snapshot.stale&&snapshot.note?.brief;
      const justFinished=requestedAudit&&requestedAudit===snapshot.audit?.id&&['completed','partial'].includes(snapshot.audit.status);
      const showBrief=brief&&(justFinished||(!requestedAudit&&snapshot.enabled&&!snapshot.paused&&snapshot.proactivity?.level!=='silent'&&!messages.length));
      if(showBrief)bubble(brief);
      if(justFinished&&!brief)bar.append(wsElement('p','Je n’ai pas pu interpréter ce bilan. Les données restent disponibles.'));
      if(status&&(!brief||snapshot.stale||snapshot.audit?.status!=='completed'))bar.append(wsElement('span',status,'followup-muted'));
      const reading=readingProgress();
      if(reading&&(reading.remaining||progress.has(snapshot.audit?.status)))
        bar.append(wsElement('span',progressText(reading),'followup-muted'));
      if(snapshot.stale)bar.append(wsElement('span',snapshot.reason||'Le bilan est à actualiser.'));
      const taskAlerts=alerts.filter(item=>item.group==='owner');
      const otherAlerts=alerts.filter(item=>item.group!=='owner');
      if(otherAlerts.length){
        const messages=[...new Set(otherAlerts.map(item=>item.why))];
        bar.append(wsElement('strong',messages[0]));
        if(messages.length>1)bar.append(element('details',{},element('summary',{},'Autres alertes · '+(messages.length-1)),
          ...messages.slice(1).map(text=>wsElement('p',text))));
      }
      const actions=element('div',{className:'followup-actions'});
      if(snapshot.note)actions.append(control('Voir le bilan',showAudit));
      if(resumable())actions.append(control('Reprendre l’analyse',launch));
      if(proposals.length)actions.append(control('Propositions · '+proposals.length,()=>showProposal(proposals[0])));
      const tools=element('details',{className:'followup-tools'},element('summary',{},taskAlerts.length?'Suivi du projet · affectations à vérifier':'Suivi du projet'));
      for(const alert of taskAlerts)tools.append(wsElement('p',alert.why));
      const label=questions.length?questions.length+(questions.length===1?' question':' questions')+' à traiter':'Questions du projet';
      tools.append(control(label,()=>showQuestions(questions)));
      if(snapshot.available&&snapshot.can_control&&!snapshot.paused&&!progress.has(snapshot.audit?.status)&&!resumable())tools.append(control('Lancer une analyse',launch));
      tools.append(control('Bilan de clôture',()=>showAnticipation(true)));
      tools.append(control(snapshot.anticipation_count?'Risques · '+snapshot.anticipation_count:'Risques et scénarios',showAnticipation));
      if(notice)tools.append(control('Marquer comme lu',()=>readNotice(notice)));
      actions.append(tools);
      bar.append(actions);feed.append(bar);
    }
    function drawFeed() {
      feed.removeAttribute('aria-busy');feed.replaceChildren();
      if(!id)return;
      if(failure){
        const body=bubble(failure);body.setAttribute('role','alert');body.append(control('Actualiser',async()=>{await refresh();if(selected?.kind==='questions'&&!replyTarget)await showQuestions();}));
      }
      if(info)bubble(info).setAttribute('role','status');
      if(clarification){
        const {question,answer}=clarification;
        const body=bubble(answer.message);body.setAttribute('role','status');
        for(const source of answer.sources || [])body.append(control(source.quote,()=>openSource({...source,excerpt:source.quote})));
        for(const meeting of answer.meetings || [])body.append(control(meeting.title+' · '+meeting.date,async()=>{
          await action('/questions/'+encodeURIComponent(question.key),'PUT',{revision:question.revision,status:'waiting',meeting_id:meeting.id});
          leaveQuestion();info='Relance enregistrée après la réunion.';await refresh();
        }));
      }
      if(selected?.kind==='questions'){
        questionPanel();updateSend();return;
      }
      if(!selected&&snapshot)overview();
      if(selected&&!replyTarget)feed.append(control('Fermer',()=>{selected=null;info='';confirmation=false;}));
      if(selected?.kind==='audit'&&(selected.note||snapshot?.note)){
        const note=selected.note||snapshot.note;
        const main=bubble(!selected.note&&snapshot.stale?'Ce bilan est à actualiser.':
          note.brief||'Je n’ai pas encore pu analyser ces éléments.');
        const body=element('details',{},element('summary',{},'Données et sources du '+dateTime(note.observation_at)));
        if(!note.brief)body.open=true;
        main.append(body);
        const business=note.business_audit;
        if(business?.phase){
          const phase=business.phase;
          const basis=phase.basis==='declaration'?' · d’après la phase indiquée':
            phase.basis==='active_tag'?' · d’après les tâches en cours':'';
          body.append(wsElement('p',phase.id==='unknown'?'Phase à confirmer':phase.label+
            basis));
          const hours=business.hours;
          if(hours?.forecast!=null)body.append(wsElement('p','Prévision à terminaison · '+value(hours.forecast,'hours')+
            (hours.overrun?' · dépassement de '+value(hours.overrun,'hours'):'')));
          if(hours?.source_date)body.append(wsElement('p','Dernier pointage · '+readableDate(hours.source_date)));
          const findings=business.checks||[];
          const grouped=new Map();
          for(const finding of findings){
            const name=taskGroup(finding);
            if(name){
              if(!grouped.has(name))grouped.set(name,[]);
              grouped.get(name).push(finding);continue;
            }
            body.append(wsElement('p',finding.text));
            if(finding.draft)body.append(wsElement('p','Brouillon de relance · '+finding.draft));
          }
          for(const [name,rows] of grouped){
            const details=element('details',{},element('summary',{},name+' · '+rows.length));
            for(const row of rows)details.append(wsElement('p',row.question||row.text));
            body.append(details);
          }
          const review=selected.review;
          if(review)body.append(wsElement('p','Revue hebdomadaire · '+review.counts.new+' nouveaux points, '+
            review.counts.aggravated+' aggravés, '+review.counts.no_longer_detected+' écarts disparus.'));
          if(business.limited)body.append(wsElement('p','Le bilan affiche les constats prioritaires.'));
          if(selected.finance){
            const labels={purchase_actual:'Achats engagés',actual_hours_cost:'Pointages valorisés',
              projected_total_cost:'Coût à terminaison',final_margin:'Marge prévisionnelle'};
            const money=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR'});
            const finance=selected.finance.values;
            body.append(wsElement('strong','Valorisation dans l’ERP'));
            for(const [key,label] of Object.entries(labels)){
              body.append(wsElement('p',label+' · '+(finance[key] == null?'Données insuffisantes':money.format(finance[key]))));
            }
          }
          if(selected.financeUnavailable)body.append(wsElement('p','La valorisation ERP est indisponible.'));
        }
        body.append(wsElement('p',note.metrics.task_done+' tâches terminées sur '+note.metrics.task_total
          +' · '+note.metrics.blocked+' bloquées · '+note.metrics.overdue+' en retard.'));
        if(note.coverage.limited||note.coverage.failed||note.coverage.processed<note.coverage.total){
          body.append(wsElement('p','Analyse partielle · '+note.coverage.processed+' sur '+note.coverage.total+' éléments examinés.'));
        }
        const excerpts=(note.sections||[]).flatMap(section=>section.items);
        const excerptsBody=excerpts.length>8 ? element('details',{},element('summary',{},'Extraits du dossier')) : body;
        if(excerptsBody!==body)body.append(excerptsBody);
        for(const row of excerpts){
          excerptsBody.append(wsElement('p',row.text));
          for(const source of row.proofs || [])excerptsBody.append(control(source.title || 'Examiner la source',()=>openSource(source)));
        }
        const omitted=note.coverage.omitted_excerpts;
        if(omitted)body.append(wsElement('p',omitted===1?'Un autre extrait a été écarté du bilan.':omitted+' autres extraits ont été écartés du bilan.'));
      }
      if(selected?.kind==='history'){
        const body=bubble('Dernières analyses du projet');
        for(const audit of selected.items)body.append(control(dateTime(audit.requested_at),async()=>{
          const entry=await call('/audits/'+encodeURIComponent(audit.id));
          if(!entry.note){info='Cette analyse ne dispose pas encore de bilan.';return;}
          selected={kind:'audit',note:entry.note,review:entry.summary?.weekly_review};info='';
        }));
      }
      if(selected?.kind==='anticipation')anticipationMessage();
      else if(selected?.kind==='comparison')comparisonMessage();
      else if(selected?.kind==='scenario-settings')scenarioSettingsMessage();
      if(selected?.kind==='proposal'&&draftProposal)decisionCard(draftProposal);
      if(selected?.kind==='proposal'&&proposals.length>1){
        const index=proposals.findIndex(item=>item.id===draftProposal?.id);
        feed.append(control('Autre proposition',()=>showProposal(proposals[(index+1)%proposals.length])));
      }
      updateSend();
      maybeResume();
    }

    function maybeResume() {
      const audit=snapshot?.audit,reading=readingProgress();
      if(!id||selected||replyTarget||!messages.length||messages.at(-1)?.role!=='assistant'
        ||audit?.status!=='waiting_idle'||(reading&&!reading.remaining)
        ||!snapshot?.available||!snapshot.can_control||snapshot.paused
        ||busy||requestBusy||sendingFollowup||feed.querySelector('details[open]')
        ||autoResume===audit.id)return;
      autoResume=audit.id;
      void resumeAfterConversation();
    }

    function choose(question) {
      if(chatAttachments.length)throw new Error('Retire les pièces jointes avant de répondre.');
      info='';
      beginReply({kind:'question',question},({hours:'Reste à faire, par exemple 24 h',phase:'Indique la phase du projet…',
        person:'Nom du responsable…',date:'Indique la date et ce qu’elle représente…'})[question.prompt.input]||'Ta réponse…',
        'Réponse à une question de suivi · '+question.prompt.question);
    }

    async function refresh() {
      const current=channel;
      if(!id)return;
      const request=++refreshId;
      const [state,inbox,items]=await Promise.all([call(''),call('/dialog/solicitations?limit=5'),call('/proposals?limit=20')]);
      if(channel!==current||refreshId!==request)return;
      snapshot=state;notices=inbox.enabled?dedupeNotices(inbox.items):[];
      proposals=items.items.filter(item=>item.requires_validation&&item.change?.kind!=='milestone_date'
        &&(!item.until||new Date(item.until)<=new Date()));
    }

    async function invoke(work,trigger) {
      const current=channel;
      if(!id||sendingFollowup||busy||requestBusy)return;
      sendingFollowup=true;failure='';feed.setAttribute('aria-busy','true');trigger.setAttribute('aria-disabled','true');
      try{await work();}
      catch(cause){if(cause.name!=='AbortError'&&channel===current)failure=cause.message;}
      finally{
        if(channel===current){
          const restoreFocus=document.activeElement===trigger;
          sendingFollowup=false;drawFeed();
          if(restoreFocus){
            const label=confirmation?'Confirmer et appliquer':trigger.textContent;
            const next=[...feed.querySelectorAll('button')].find(button=>button.textContent===label);
            const field=feed.querySelector('.followup-question input');
            (field||next||feed.querySelector('.followup-question select')||prompt).focus();
          }
          chatScrollLatest();
        }
      }
    }

    function scope() {
      const next=projectId();
      if(next===id&&currentId===conversationId)return;
      const conversationChanged=conversationId!==undefined&&conversationId!==currentId;
      if(typeof setProjectThinking==='function')setProjectThinking(Boolean(next));
      conversationId=currentId;
      prompt.placeholder=personalPlaceholder;prompt.removeAttribute('aria-describedby');
      channel?.abort();clearInterval(timer);
      id=next;channel=new AbortController();
      resolvedQuestions.clear();
      snapshot=null;notices=[];proposals=[];timer=null;selected=null;draftProposal=null;
      replyTarget=null;clarification=null;confirmation=false;info='';failure='';auditRequestId=null;requestedAudit=null;sendingFollowup=false;autoResume='';
      ordinaryDraft='';replyKey='';replyDrafts.clear();hideReplyBar();hideGantt();
      if(conversationChanged){prompt.value=uiComposerDrafts[currentId]||'';uiComposerId=currentId;}
      drawFeed();
      if(!id)return;
      const current=channel;
      const poll=async()=>{
        if(channel!==current||document.hidden||workspace.hidden||sendingFollowup||requestBusy||selected||replyTarget||feed.querySelector('details[open]'))return;
        const previous=JSON.stringify([snapshot,notices,proposals]);
        await refresh().then(()=>{
          if(channel===current&&!selected&&!replyTarget&&!feed.contains(document.activeElement)&&previous!==JSON.stringify([snapshot,notices,proposals]))drawFeed();
        }).catch(cause=>{
          if(!snapshot&&channel===current){failure=cause.message;drawFeed();}
        });
      };
      void poll();
      timer=setInterval(poll,15000);
    }

    async function launch() {
      snapshot=await call('');
      if(!snapshot.available||!snapshot.can_control)throw new Error('Tu ne peux pas lancer une analyse pour ce projet.');
      if(snapshot.paused)throw new Error('Le suivi est en pause. Reprends-le depuis les réglages du projet.');
      auditRequestId??=crypto.randomUUID();
      snapshot=await action('/refresh','POST',{revision:snapshot.revision,request_id:auditRequestId});
      auditRequestId=null;
      requestedAudit=snapshot.audit?.id;info='';
      selected=null;
    }
    async function resumeAfterConversation() {
      const current=channel;
      sendingFollowup=true;failure='';feed.setAttribute('aria-busy','true');
      try{await launch();}
      catch(cause){if(cause.name!=='AbortError'&&channel===current)failure=cause.message;}
      finally{
        if(channel===current){sendingFollowup=false;drawFeed();chatScrollLatest();}
      }
    }
    async function showAudit() {
      snapshot=await call('');
      info=snapshot.note?'':'Il n’y a pas encore de bilan pour ce projet.';
      selected=snapshot.note?{kind:'audit'}:null;
      if(selected&&snapshot.can_read_audit_finance){
        const view=selected;
        try{view.finance=await call('/business-finance');}
        catch(error){if(error.name!=='AbortError')view.financeUnavailable=true;}
      }
    }
    async function showAnticipation(closureOnly=false) {
      const current=channel, view=await call('/anticipation');
      if(channel!==current)return;
      if(closureOnly){
        view.closure ||= view.previous_closure;
        if(!view.closure){selected=null;info='Aucun bilan de clôture enregistré pour ce projet.';return;}
      }
      selected={kind:'anticipation',view};info='';
    }
    async function compareScenarios() {
      const current=channel, comparison=await call('/anticipation/scenarios');
      if(channel===current){selected={kind:'comparison',comparison,automatic:false};info='';}
    }
    async function chooseScenario(option,automatic) {
      const current=channel;
      const proposal=await action('/anticipation/scenarios','POST',{option:option.id,sha256:option.sha256,automatic});
      if(channel!==current)return;
      draftProposal=proposal;selected={kind:'proposal'};replyTarget=null;confirmation=false;info='';
      await refresh();
    }
    async function updateScenarioSettings(automatic,avoid) {
      const current=channel, view=selected.view;
      const settings=await action('/anticipation/settings','PUT',{revision:view.settings.revision,automatic,avoid});
      if(channel===current){view.settings=settings;info='Réglages enregistrés pour ce projet.';}
    }
    async function showQuestions(preferred=[]){
      const items=[];
      const seen=new Set();
      let after='';
      do{
        const result=await call('/questions?limit=100'+(after?'&after='+encodeURIComponent(after):''));
        for(const item of result.items.filter(open)){
          if(!unresolved(item)||seen.has(String(item.key||'')))continue;
          seen.add(String(item.key||''));
          items.push(item);
        }
        after=result.next;
      }while(after);
      if(!items.length){selected=null;info='Aucune question à traiter pour ce projet.';return;}
      const rank=item=>preferred.some(q=>q.key===item.key)?0:later(item)?4:taskGroup(item)?3:1;
      items.sort((a,b)=>rank(a)-rank(b)||(priority[a.priority]??4)-(priority[b.priority]??4)||
        (a.due_date||'9999').localeCompare(b.due_date||'9999')||a.prompt.question.localeCompare(b.prompt.question,'fr'));
      selected={kind:'questions',items,index:0};info='';
    }
    async function readNotice(notice) {
      const receipt=await action('/dialog/solicitations/'+notice.id+'/read','PUT',{});
      notices=notices.map(item=>item.id===notice.id?{...item,...receipt}:item);
    }
    async function showProposal(item) {
      draftProposal=await call('/proposals/'+encodeURIComponent(item.id));
      selected={kind:'proposal'};confirmation=false;replyTarget=null;info='';
    }
    async function decide(proposal,decision,extra={}) {
      draftProposal=await action('/proposals/'+proposal.id+'/decision','POST',{
        revision:proposal.revision,preview_sha256:proposal.preview_sha256,action:decision,...extra,
      });
      selected={kind:'proposal'};confirmation=false;replyTarget=null;prompt.placeholder=personalPlaceholder;
      info=({accept:'Modification appliquée.',reject:'Proposition refusée.',defer:'Proposition reportée.'})[decision];
      await refresh();
    }
    async function correct(proposal,change=proposal.change,reason=proposal.reason) {
      draftProposal=await action('/proposals/'+proposal.id+'/correction','POST',{
        revision:proposal.revision,preview_sha256:proposal.preview_sha256,change,reason,
      });
      selected={kind:'proposal'};confirmation=false;replyTarget=null;prompt.placeholder=personalPlaceholder;
      info='Voici le nouvel aperçu. Tu peux le valider après l’avoir relu.';
      await refresh();
    }

    function intent(query) {
      if(!query||!id||id!==projectId())return '';
      if(replyTarget)return replyTarget.kind;
      if(/^(?:kiara[, ]+)?(?:(?:compare(?:r|-moi)?|propose(?:-moi)?|simule(?:-moi)?|montre(?:-moi)?) )?(?:(?:les|des) )?scénarios(?: du projet)?[.?!]?$/i.test(query))return 'scenarios';
      if(/^réglages des scénarios[.?!]?$/i.test(query))return 'scenario-settings';
      if(/^(?:kiara[, ]+)?(?:lance(?:r)?|démarre(?:r)?) (?:une |un |l['’])?(?:analyse|audit)(?: du projet)?[.!]?$/i.test(query))return 'audit';
      if(/^(?:montre(?:-moi)? |affiche |quelles sont )?(?:les )?propositions(?: à valider)?[.?!]?$/i.test(query))return 'proposals';
      if(/^(?:montre(?:-moi)? |affiche )?(?:l['’])?historique des analyses[.?!]?$/i.test(query))return 'history';
      return '';
    }

    async function submit(query,kind) {
      if(kind==='audit')await launch();
      if(kind==='scenarios')await compareScenarios();
      if(kind==='scenario-settings'&&snapshot?.can_control){
        selected={kind:'scenario-settings',view:await call('/anticipation')};info='';
      }
      if(kind==='history'){
        const result=await call('/audits?limit=5');
        selected={kind:'history',items:result.items};
        info=result.items.length?'':'Il n’y a pas encore d’analyse pour ce projet.';
      }

      if(kind==='proposals'){
        await refresh();
        if(proposals.length)await showProposal(proposals[0]);
        else {selected=null;info='Aucune proposition à valider pour ce projet.';}
      }
      if(kind==='question'){
        clarification=null;
        const question=replyTarget.question;
        const response=await action('/dialog/reply','POST',{
          project_id:id,questions:[{key:question.key,revision:question.revision}],text:query,
        }).catch(async cause=>{
          if(cause.status!==409)throw cause;
          const current=await call('/questions/'+encodeURIComponent(question.key));
          if(!open(current)){
            clearResolved(question);
            leaveQuestion();await refresh();drawFeed();
            throw new Error('Cette question a déjà été traitée. Ton brouillon est conservé.');
          }
          replyTarget.question=current;
          selected.items[selected.index]=current;
          drawFeed();
          throw new Error('La question a changé. Vérifie la nouvelle version avant de renvoyer ta réponse.');
        });
        const answer=acknowledged(response,question);
        if(!answer)throw new Error('La réponse n’a pas été confirmée par le suivi du projet. Vérifie la question puis réessaie.');
        if(answer.clarification){
          clarification={question,answer:answer.clarification};info='';
          drawFeed();
          return '';
        }
        clearResolved(question);
        if(Number.isInteger(Number(question.revision)))
          broadcastResolution(id,question.key,Number(question.revision));
        if(selected?.kind==='questions')selected.items=selected.items.filter(item=>String(item.key||'')!==String(question.key||''));
        leaveQuestion();
        info=answer.value?.remind_at?'Relance prévue le '+dateTime(answer.value.remind_at)+'.':
          answer.value?.meeting_id?'Relance prévue après la réunion.':'Réponse enregistrée dans le projet.';
        // Retrait immédiat, avant toute lecture ou tout aperçu plus lent.
        drawFeed();
        if(answer.proposal_id){
          await showProposal({id:answer.proposal_id}).then(()=>{
            info='Réponse enregistrée. La proposition est prête à être relue.';
          }).catch(cause=>{if(cause.name==='AbortError')throw cause;info='Réponse enregistrée. La proposition est disponible dans le suivi.';});
        }
        await refresh().catch(cause=>{if(cause.name==='AbortError')throw cause;failure='Réponse enregistrée. Actualise le suivi pour voir les changements.';});
      }
      if(kind==='reject')await decide(replyTarget.proposal,'reject',{reason:query});
      if(kind==='defer'){
        const date=new Date(query);
        if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(query)||!Number.isFinite(date.getTime())||date.getTime()<=Date.now()){
          throw new Error('Choisis la date de reprise dans le champ du message ou saisis AAAA-MM-JJTHH:MM.');
        }
        await decide(replyTarget.proposal,'defer',{until:date.toISOString()});
      }
      if(kind==='correct'){
        const proposal=replyTarget.proposal;
        const change={...proposal.change};
        if(change.kind!=='remaining_hours')throw new Error('Cette correction n’est pas disponible.');
        const hours=query.match(/^(\d+(?:[,.]\d+)?)\s*(?:h|heures?)?$/i);
        if(!hours)throw new Error('Indique le reste à faire en heures.');
        change.hours=Number(hours[1].replace(',','.'));
        await correct(proposal,change,'Correction demandée dans la conversation.');
      }
      const response=info;
      info='';
      drawFeed();
      return response;
    }
    prompt.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&replyTarget&&!requestBusy&&!sendingFollowup){
        event.preventDefault();leaveQuestion();drawFeed();
      }
    });
    prompt.addEventListener('input',()=>{
      if(replyKey)replyDrafts.set(replyKey,prompt.value);
      const mention=gantt&&globalThis.kiaraGanttContext?.mention(gantt.label);
      ganttInsert.hidden=!!replyTarget||!mention||!prompt.value.trim()||prompt.value.includes(mention.trim());
    });
    function target(){return replyTarget?.question?.prompt.question;}
    function onRender(){
      if(id&&messages.length&&!replyTarget){
        if(messages.at(-1)?.role==='user'){
          if(selected?.kind==='audit')selected=null;
          if(!progress.has(snapshot?.audit?.status))requestedAudit=null;
        }
        if(!selected)drawFeed();
      }
    }
    return {feed,scope,intent,submit,target,onRender,applyGantt,replyActive:()=>Boolean(replyTarget),leaveReply,resolveFromPeer};
  }
})();
