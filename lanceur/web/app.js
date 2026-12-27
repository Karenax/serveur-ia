'use strict';
const $ = id => document.getElementById(id);
const launcherToken = document.querySelector('meta[name="launcher-token"]');
let settings = {}, liveState = {}, dirty = false, polling = false, actionBusy = false;
let remoteBusy = false;
let remoteDirty = false;
const definitions = {
  'compute-fields': [
    ['context','Contexte maximal','number','Jusqu’à 524 288 tokens pour la demande et la réponse. YaRN s’active au-delà de 262 144.',512,524288],
    ['workers','Travailleurs CPU','number','15 travailleurs + le thread principal = 16 cœurs. Au-delà de 15, le gain SMT reste à mesurer.',1,31],
    ['prefill','Bloc de traitement du prompt','select','Des blocs plus grands demandent davantage de VRAM.',[['auto','Automatique'],[256,'256 tokens'],[512,'512 tokens'],[1024,'1 024 tokens'],[2048,'2 048 tokens'],[4096,'4 096 tokens'],[8192,'8 192 tokens']]],
    ['vram_reserve','Réserve VRAM par GPU','number','En Mo. Préserve de la place pour les buffers ; réduit le nombre d’experts en VRAM.',512,8192],
  ],
  'history-fields': [
    ['history_enabled','Réutiliser l’historique','toggle','Évite de relire les parties identiques d’une conversation.'],
    ['history_slots','Points de sauvegarde','number','Nombre d’états intermédiaires conservés en mémoire.',1,24],
    ['history_every','Sauvegarde tous les… tokens','number','0 désactive les points intermédiaires.',0,262144],
    ['mtp_enabled','Activer le pack MTP','toggle','Utilise le pack MTP indiqué dans Fichiers du modèle.'],
    ['spec','Fenêtre de spéculation','number','De 2 à 8 tokens proposés à la fois.',2,8],
    ['spec_min_p','Seuil des propositions','number','Valeur entre 0 et 1. Réglage actuel : 0,5.',0,1,.05],
  ],
  'advanced-fields': [
    ['layer_split','Première couche du GPU 2','number','Avec deux GPU : 24 répartit les couches en deux moitiés. Sans effet avec trois GPU.',1,47],
    ['expert_cache','Cache d’experts GPU','text','auto adapte le cache à la VRAM disponible. Une valeur numérique fixe le cache du GPU principal.'],
    ['short_read','Lecture courte via la génération','number','0 utilise toujours le traitement par blocs. Sinon, seuil de nouveaux tokens.',0,256],
    ['min_free_ram_gib','Marge RAM pendant le chargement','number','Le lanceur arrête un nouveau chargement si la RAM disponible reste sous ce seuil pendant 8 secondes.',2,32,.5],
    ['gpus','GPU visibles, dans leur ordre','text','Deux ou trois indices ou UUID NVIDIA séparés par une virgule. Avec trois GPU : couches denses sur le premier, experts sur les deux suivants.'],
  ],
  'network-fields': [
    ['host','Adresse d’écoute','text','127.0.0.1 : ce PC. 0.0.0.0 : toutes les interfaces IPv4.'],
    ['port','Port du serveur LLM','number','8080 par défaut. Le lanceur local utilise le port 8765.',1,65535],
    ['api_key','Clé API','password','Obligatoire pour une écoute réseau. Stockée dans les fichiers de configuration locaux.'],
    ['model_name','Nom du modèle dans l’API','text','À indiquer dans votre application cliente.'],
  ],
  'origin-fields': [
    ['cors_origins','Origines autorisées pour les clients web','textarea','Une origine par ligne, par exemple http://192.168.1.20:3000. Vide : aucun accès web entre origines.'],
    ['trusted_origins','Origines de confiance pour le chat','textarea','Pour le chat derrière un proxy : origines autorisées à utiliser les réglages et les outils Strata.'],
  ],
  'file-fields': [
    ['pack','Pack Strata','text','Dossier du pack préparé pour ce modèle.'],
    ['native','Premier GGUF du modèle complet','text','Les autres shards restent dans le même dossier.'],
    ['tokenizer','Dossier du tokenizer','text','Doit contenir vocab.json.'],
    ['expert_profile','Profil des experts','text','Profil de fréquence utilisé pour remplir la VRAM.'],
    ['mtp_path','Pack MTP','text','Utilisé lorsque l’accélération MTP est activée.'],
    ['exe','Moteur Strata','text','Binaire CUDA compatible avec les cartes sélectionnées.'],
  ],
};
const flat = Object.values(definitions).flat();
function drawFields(){
  for(const [group, fields] of Object.entries(definitions)){
    for(const [name,label,type,help,min,max,step] of fields){
      const wrap=document.createElement('div');wrap.className='field'+(type==='toggle'?' toggle':'');
      const content=document.createElement('div');
      const lab=document.createElement('label');lab.htmlFor=name;lab.textContent=label;content.append(lab);
      const hint=document.createElement('small');hint.id=name+'-help';hint.textContent=help;
      let input;
      if(type==='toggle'){
        content.append(hint);wrap.append(content);
        const box=document.createElement('div');box.className='switch';
        input=document.createElement('input');input.type='checkbox';box.append(input,document.createElement('span'));wrap.append(box);
      }else{
        input=document.createElement(type==='select'?'select':type==='textarea'?'textarea':'input');
        if(type==='select')for(const [value,text]of min){const option=document.createElement('option');option.value=value;option.textContent=text;input.append(option);}
        else if(type!=='textarea'){input.type=type;if(type==='number'){input.min=min;input.max=max;input.step=step||1;}}
        content.append(input,hint);wrap.append(content);
      }
      input.id=name;input.setAttribute('aria-describedby',hint.id);input.autocomplete='off';
      input.addEventListener('input',()=>{dirty=true;$('save-state').textContent='Modifications à enregistrer';updatePreview();});
      $(group).append(wrap);
    }
  }
}
function applySettings(value){settings=value;for(const [name,,type]of flat){if(type==='toggle')$(name).checked=!!value[name];else $(name).value=value[name]??'';}dirty=false;updatePreview();$('save-state').textContent='Réglages enregistrés pour le prochain lancement';}
function form(){const data={...settings};for(const [name,,type]of flat)data[name]=type==='toggle'?$(name).checked:type==='number'?Number($(name).value):$(name).value;return data;}
function number(value){return Number(value).toLocaleString('fr-FR');}
function gigabytes(mib){return Number(mib/1024).toLocaleString('fr-FR',{minimumFractionDigits:1,maximumFractionDigits:1});}
function plural(n,s,p=s+'s'){return n+' '+(n>1?p:s);}
function showDefaults(value){$('default-profile').textContent=`${value.workers+1} threads · ${number(value.context)} tokens\n${value.mtp_enabled?'MTP activé':'DFlash2 / base'} · ${value.history_enabled?'historique réutilisé':'historique relu'}`;}
function updatePreview(){
  const s=form(),draft=liveState.active?.draft||'DFlash2';$('context-value').replaceChildren(document.createTextNode(number(s.context)+' '));const unit=document.createElement('em');unit.textContent='tokens';$('context-value').append(unit);
  $('profile-detail').textContent=`${s.workers+1} threads de calcul · ${s.mtp_enabled?'MTP actif':draft+' actif'} · ${s.history_enabled?'historique réutilisé':'historique relu'}`;
  $('history_slots').disabled=!s.history_enabled;$('history_every').disabled=!s.history_enabled;$('spec').disabled=!s.mtp_enabled;$('spec_min_p').disabled=!s.mtp_enabled;
  $('layer_split').disabled=s.gpus.split(',').filter(part=>part.trim()).length===3;
  const host=s.host==='0.0.0.0'?(liveState.lan_ips?.[0]||'ADRESSE_DU_PC'):s.host;
  $('api-address').value=`http://${host}:${s.port}/v1`;$('model-alias').textContent=liveState.health?.model||s.model_name;
  $('network-addresses').textContent=s.host==='0.0.0.0'?(liveState.lan_ips||[]).map(ip=>`http://${ip}:${s.port}/v1`).join('\n'):'Accès limité à ce PC.';
  if($('model-profile').value==='basalt'){
    const notice=$('notice');
    const failed=liveState.status==='erreur'&&liveState.error;
    notice.textContent=failed||'M5nano utilise son profil Basalt. Les réglages ci-dessous concernent Qwen.';
    notice.classList.toggle('warning',!!failed);
  }else if(liveState.running && liveState.active){
    const a=liveState.active;const pending=a.context!==s.context||a.workers!==s.workers||a.history!==(s.history_enabled?s.history_slots:0)||a.mtp!==s.mtp_enabled||a.host!==s.host||a.port!==s.port;
    $('notice').textContent=pending?'Des réglages diffèrent du serveur actif. Ils seront appliqués au prochain lancement.':'Le serveur fonctionne. Enregistrer un réglage ne le redémarre pas.';
    $('notice').classList.toggle('warning',pending);
  }else if(!liveState.running){
    $('notice').textContent=liveState.error||'Le serveur est arrêté. Le lancement utilisera les réglages affichés.';
    $('notice').classList.toggle('warning',!!liveState.error);
  }
}
async function request(path,data){
  const headers={'X-Launcher-Token':launcherToken.content};
  const options=data===undefined?{headers}:{method:'POST',headers:{...headers,'Content-Type':'application/json'},body:JSON.stringify(data)};
  const response=await fetch(path,options);const result=await response.json();if(!response.ok){const error=new Error(result.error||'La commande a échoué.');error.status=response.status;throw error;}return result;
}
async function renewPageToken(){
  const response=await fetch('/',{cache:'no-store',credentials:'same-origin',redirect:'error'});
  if(!response.ok)throw new Error('Impossible de relire la console.');
  const page=new DOMParser().parseFromString(await response.text(),'text/html');
  const token=page.querySelector('meta[name="launcher-token"]')?.content;
  if(!/^[A-Za-z0-9_-]{43}$/.test(token))throw new Error('Jeton de la console absent ou invalide.');
  launcherToken.content=token;
}
async function requestStop(){
  const expired=error=>error.status===403&&error.message==='Rechargez la page du lanceur.';
  try{return await request('/api/stop',{});}
  catch(error){
    if(!expired(error))throw error;
  }
  try{
    await renewPageToken();
    return await request('/api/stop',{});
  }catch(error){
    if(!error.status||expired(error))error.userMessage='Impossible d’arrêter le modèle. Rechargez la console, puis réessayez.';
    throw error;
  }
}
let toastTimer;function toast(message,error=false){const text=$('toast-text')||$('toast');text.textContent=message;$('toast').className='toast show'+(error?' error':'');clearTimeout(toastTimer);toastTimer=setTimeout(()=>{$('toast').className='toast';},error?10000:4500);}const toastClose=$('toast-close');if(toastClose)toastClose.onclick=()=>{clearTimeout(toastTimer);$('toast').className='toast';};
function actionFailure(error, message='La commande a échoué. Réessayez ou ouvrez Journaux & diagnostic.') {
  console.warn('Kiara · commande du lanceur',error);
  toast(error?.userMessage||message,true);
}
async function action(work, failureMessage){if(actionBusy)return;actionBusy=true;updateButtons();try{await work();}catch(error){actionFailure(error,failureMessage);}finally{actionBusy=false;await refresh();}}
function switchingModel(){return ['loading','restoring'].includes(liveState.model_profiles?.phase);}
let syncingProfile=false;
function updateButtons(){
  const busy=actionBusy||switchingModel()||syncingProfile;
  $('start').disabled=busy||!!liveState.running;
  $('stop').disabled=busy||!liveState.running;
  for(const id of ['save','set-default','restore-defaults','local-only','local-network','generate-key'])$(id).disabled=busy;
  for(const id of Object.keys(definitions))$(id).inert=busy;
  const select=$('model-profile');
  select.disabled=busy;
  const basalt=liveState.model_profiles?.current==='basalt';
  $('load-model-profile').disabled=busy||!select.value||['chargement','validation_cuda'].includes(liveState.status)||
    (liveState.running&&(basalt||select.value==='basalt'))||
    (liveState.running&&select.value===liveState.model_profiles?.current);
}
let displayedProfiles='', lastProfileResult='';
function renderModelProfiles(data){
  if(!data)return;
  const profiles=data.profiles.map(({id,label})=>({id,label:id==='qwen4'?'Qwen4 35B':label}));
  $('model-profiles').hidden=!profiles.length;
  const select=$('model-profile'), signature=JSON.stringify([profiles,data.current]);
  if(signature!==displayedProfiles){
    displayedProfiles=signature;
    select.replaceChildren(...profiles.map(({id,label})=>new Option(label,id)));
    if(data.current)select.value=data.current;
  }
  const label=profiles.find(model=>model.id===data.target)?.label;
  const current=profiles.find(model=>model.id===data.current)?.label;
  let message=current&&liveState.status==='pret'?`${current} est le modèle actif.`:'Choisissez le modèle à charger.';
  if(liveState.running&&data.current==='basalt')message=liveState.status==='pret'?'M5nano est actif. Arrêtez-le avant de changer de modèle.':'Chargement de M5nano…';
  if(liveState.running&&data.current!=='basalt'&&select.value==='basalt')message='Arrêtez le moteur actif avant de charger M5nano.';
  if(data.phase==='loading')message=`Chargement de ${label}… Les réponses sont suspendues.`;
  if(data.phase==='restoring')message='Échec du chargement. Relance du modèle précédent…';
  if(data.phase==='error')message=data.restored?'Échec du chargement. Le modèle précédent répond à nouveau.':'Échec du chargement. Consultez Journaux & diagnostic.';
  if($('model-profile-status').textContent!==message)$('model-profile-status').textContent=message;
  const result=`${data.phase}:${data.target}:${data.current}`;
  if(['ready','error'].includes(data.phase)&&result!==lastProfileResult){
    if(data.current)select.value=data.current;
    syncingProfile=true;
    Promise.all([request('/api/settings'),request('/api/defaults')])
      .then(([value,defaults])=>{if(!dirty)applySettings(value);showDefaults(defaults);})
      .catch(error=>actionFailure(error,'Impossible de relire les réglages. Rechargez la console.'))
      .finally(()=>{syncingProfile=false;updateButtons();});
  }
  lastProfileResult=result;
}
function modelLoadProgress(s){
  const visible=['chargement','validation_cuda','erreur'].includes(s.status);
  const elapsed=Number.isFinite(s.elapsed_seconds)?Math.max(0,s.elapsed_seconds):null;
  const result={visible,step:0,phase:'Lecture des fichiers du modèle',percent:null,detail:'Préparation des poids et de l’encodeur visuel.',elapsed,status:s.status};
  let totalGiB=null;
  const format=n=>Number(n).toLocaleString('fr-FR',{maximumFractionDigits:2});
  for(const line of (s.logs||'').split(/\r?\n/)){
    let match;
    if(/engine started:|weights loaded|native projection matrices|mapping the experts/.test(line)){
      Object.assign(result,{step:0,phase:'Lecture des fichiers du modèle',percent:null,detail:'Chargement des poids depuis le disque.'});
    }
    if(/expert cache auto:|filling the GPU|pre-filled \d+ of|layer split:.*expert cache/.test(line)){
      Object.assign(result,{step:1,phase:'Préparation des cartes graphiques',percent:null,detail:'Chargement du cache des experts sur les GPU.'});
    }
    if((match=line.match(/allocating ([\d.]+) GiB .*resident cache complement/))){
      totalGiB=Number(match[1]);
      Object.assign(result,{step:2,phase:'Copie des experts en RAM',percent:0,detail:`0 / ${format(totalGiB)} Go copiés depuis le disque.`});
    }
    if((match=line.match(/copied cache complement through layer (\d+)\/(\d+) \(([\d.]+) GiB,/))){
      const layer=Number(match[1]),layers=Number(match[2]),copied=Number(match[3]);
      const percent=totalGiB>0?copied/totalGiB*100:layers>0?layer/layers*100:null;
      Object.assign(result,{step:2,phase:'Copie des experts en RAM',percent:percent===null?null:Math.min(100,Math.max(0,percent)),
        detail:`${format(copied)}${totalGiB>0?' / '+format(totalGiB):''} Go copiés · couche ${layer} / ${layers}.`});
    }
    if(/resident cache complement ready:|resident RAM mode:|capturing the .*window|listening|model ready/.test(line)){
      Object.assign(result,{step:3,phase:'Finalisation du chargement',percent:null,detail:'Initialisation du moteur et préparation de la validation.'});
    }
  }
  if(s.status==='validation_cuda')Object.assign(result,{step:3,phase:'Validation du modèle',percent:null,detail:'Le modèle est chargé. Vérification du calcul sur les GPU.'});
  if(s.status==='pret')Object.assign(result,{step:4,phase:'Modèle prêt',percent:100,detail:'Chargement terminé. Le serveur peut répondre aux demandes.'});
  if(s.status==='erreur')Object.assign(result,{phase:'Chargement interrompu',detail:s.error||'Consultez les journaux pour connaître la cause.'});
  return result;
}
function renderModelLoadProgress(s){
  const view=modelLoadProgress(s),box=$('model-load-progress');box.hidden=!view.visible;
  if(!view.visible)return;
  const failed=view.status==='erreur',ready=view.status==='pret',bar=$('model-load-meter');
  box.classList.toggle('is-error',failed);box.classList.toggle('is-ready',ready);
  $('model-load-title').textContent=view.phase;
  $('model-load-percent').textContent=view.percent===null?'':Math.floor(view.percent)+' %';
  $('model-load-detail').textContent=view.detail;
  $('model-load-time').textContent=view.elapsed===null?'':`${ready?'Chargé en':'Temps écoulé :'} ${Math.floor(view.elapsed/60)} min ${Math.floor(view.elapsed%60)} s`;
  $('model-load-hint').textContent=failed?'':view.step===2?'Progression mesurée, actualisée à chaque bloc chargé.':ready?'':'Le moteur ne fournit pas de pourcentage pour cette étape.';
  bar.classList.toggle('indeterminate',view.percent===null&&!failed);
  bar.setAttribute('aria-label',view.phase);
  if(view.percent===null)bar.removeAttribute('aria-valuenow');else bar.setAttribute('aria-valuenow',String(Math.floor(view.percent)));
  bar.setAttribute('aria-valuetext',view.phase+(view.percent===null?'':` : ${Math.floor(view.percent)} %`));
  bar.querySelector('i').style.width=view.percent===null?'':view.percent+'%';
  box.querySelectorAll('[data-load-step]').forEach(node=>{
    const step=Number(node.dataset.loadStep);node.classList.toggle('complete',step<view.step);
    node.classList.toggle('current',step===view.step&&!failed);
    if(step===view.step&&!failed)node.setAttribute('aria-current','step');else node.removeAttribute('aria-current');
  });
}
function renderState(s){
  // The Windows venv launcher can outlive the supervisor handoff.
  // Prefer confirmed readiness over a stale Basalt launch phase.
  if(s.status==='pret'&&s.health?.loaded===true&&s.health.model==='Mistral-5-Nano-Uncensored-Basalt'&&
      s.model_profiles?.target==='basalt'&&s.model_profiles.phase==='loading'){
    s={...s,model_profiles:{...s.model_profiles,phase:'idle',target:null}};
  }
  renderModelLoadProgress(s);
  liveState=s;$('queue-status').textContent=`Demandes : ${s.queue?.active||0} active · ${s.queue?.waiting||0} en attente · ${s.queue?.completed||0} terminées · ${s.queue?.tokens_per_second??"—"} tokens/s`;$('ops-status').textContent=`Version ${s.operations?.version||'—'} · ${s.operations?.error||'Surveillance disponible'}`;const names={pret:'Prêt',chargement:'Chargement',validation_cuda:'Validation CUDA',arrete:'Arrêté',erreur:'Erreur'};const name=names[s.status]||s.status;
  renderModelProfiles(s.model_profiles);
  $('server-state').textContent=name;$('status-badge').className='badge'+(s.status==='pret'?'':s.status==='erreur'?' error':s.running?' loading':' off');$('status-badge').querySelector('span').textContent=name;
  const duration=s.elapsed_seconds==null?'':`${Math.floor(s.elapsed_seconds/60)} min ${Math.floor(s.elapsed_seconds%60)} s`;
  $('server-description').textContent=s.error||(s.status==='pret'?(s.managed?'Modèle chargé et validation terminée.':'Serveur déjà actif, reconnu par le lanceur.'):s.running?`Chargement du modèle en cours. ${duration}`:'Le modèle est déchargé. Vos réglages sont conservés.');
  $('ram-value').textContent=`${number(s.ram.available_gib)} Go`;$('ram-detail').textContent=`${number(s.ram.total_gib)} Go au total · ${s.ram.percent}% utilisés`;$('ram-meter').style.width=s.ram.percent+'%';$('ram-meter').style.background=s.ram.available_gib<6?'#f2a477':'var(--green)';
  const gpu=s.gpus??[];
  const knownGpu=gpu.filter(g=>Number.isFinite(g.used_mib)&&Number.isFinite(g.total_mib)&&g.total_mib>0);
  $('gpu-value').textContent=knownGpu.length
    ? (knownGpu.length<gpu.length?`${knownGpu.length}/${gpu.length} GPU · `:'')+gigabytes(knownGpu.reduce((sum,g)=>sum+g.used_mib,0))+' / '+gigabytes(knownGpu.reduce((sum,g)=>sum+g.total_mib,0))+' Go'
    : '—';
  $('gpu-lines').replaceChildren(...gpu.map(g=>{const span=document.createElement('span');const temperature=Number.isFinite(g.temperature)?g.temperature+' °C':'—';span.textContent=`${g.name.replace('NVIDIA ', '').replace('Tesla ', '')} · ${Number.isFinite(g.utilization)?g.utilization+' %':'—'} · ${temperature} · ${Number.isFinite(g.used_mib)?gigabytes(g.used_mib)+' Go':'—'}`;return span;}));
  $('active-details').replaceChildren();if(s.running){for(const [label,value]of [['Contexte',number(s.active.context)+' tokens'],['Calcul CPU',`${s.active.workers+1} threads`],['Accélération',s.active.draft||(s.active.mtp?'Activée':'Désactivée')],['Historique',s.active.history?plural(s.active.history,'sauvegarde'):'Désactivé'],['Écoute',`${s.active.host}:${s.active.port}`]]){const row=document.createElement('div');const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=value;row.append(dt,dd);$('active-details').append(row);}}
  $('disk-stats').replaceChildren(...s.disks.map(d=>{const row=document.createElement('div');const title=document.createElement('span'),data=document.createElement('span');title.textContent=d.name;data.textContent=`↓ ${d.read_mib_s} · ↑ ${d.write_mib_s} Mo/s`;row.append(title,data);return row;}));
  $('open-chat').disabled=s.status!=='pret';const log=$('engine-log'),nearEnd=log.scrollTop+log.clientHeight>=log.scrollHeight-50;log.textContent=s.logs||'Aucun journal disponible.';if(nearEnd)log.scrollTop=log.scrollHeight;
  updatePreview();updateButtons();
}
async function refresh(){if(polling)return;polling=true;try{renderState(await request('/api/state'));}catch(error){$('status-badge').className='badge error';$('status-badge').querySelector('span').textContent='Lanceur indisponible';$('start').disabled=true;$('stop').disabled=true;}finally{polling=false;}}
async function copy(value){try{await navigator.clipboard.writeText(value);toast('Copié dans le presse-papiers.');}catch{toast('Copie indisponible : sélectionnez le texte manuellement.',true);}}
drawFields();
const topics={notifications:['MAINTENANCE','Notifications','Alertes du serveur, lecture et préférences.'],overview:['PILOTAGE','Vue d’ensemble','État du modèle, ressources et demandes en cours.'],launch:['PILOTAGE','Modèle et calcul','Réglez les performances du prochain chargement.'],files:['PILOTAGE','Fichiers du modèle','Choisissez les packs et les fichiers utilisés par le moteur.'],clients:['CLIENTS','Clients','Téléchargez Kiara et gérez les accès.'],internet:['CLIENTS','Connexion distante','Adresse publique, tunnel WireGuard et pare-feu.'],network:['CLIENTS','API et réseau','Connexion des applications sur ce PC et sur le réseau local.'],updates:['CLIENTS','Mises à jour','Téléchargez la version Windows disponible.'],backup:['MAINTENANCE','Sauvegardes','Protégez et restaurez les réglages, accès et clés du serveur.'],exploitation:['MAINTENANCE','Démarrage','Démarrage Windows, chargement automatique et reprise après une panne.'],logs:['MAINTENANCE','Journaux','Consultez le moteur ou exportez un diagnostic.']};
function openTopic(id){
  if(!topics[id])id='overview';
  document.querySelectorAll('.tab').forEach(t=>{const selected=t.dataset.tab===id;t.classList.toggle('active',selected);t.setAttribute('aria-selected',String(selected));t.tabIndex=selected?0:-1;});
  document.querySelectorAll('.panel').forEach(p=>{const selected=p.id===id;p.classList.toggle('active',selected);p.hidden=!selected;p.setAttribute('role','tabpanel');p.setAttribute('aria-labelledby','tab-'+p.id);});
  const [category,title,description]=topics[id];$('page-category').textContent=category;$('page-title').textContent=title;$('page-description').textContent=description;
  $('launch-actions').hidden=!['overview','launch','files','network'].includes(id);
  for(const name of ['save','set-default','save-state'])$(name).hidden=id==='overview';
  if(location.hash!=='#'+id)history.replaceState(null,'','#'+id);
}
document.querySelectorAll('.tab').forEach(tab=>{tab.onclick=()=>openTopic(tab.dataset.tab);});
document.querySelector('.tabs').addEventListener('keydown',e=>{const tab=e.target.closest('.tab');if(!tab||!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;e.preventDefault();e.stopPropagation();const tabs=[...document.querySelectorAll('.tab')];const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(tabs.indexOf(tab)+(e.key==='ArrowDown'?1:-1)+tabs.length)%tabs.length;openTopic(tabs[next].dataset.tab,true);tabs[next].focus();},true);
document.querySelectorAll('[data-open]').forEach(button=>button.onclick=()=>openTopic(button.dataset.open));
window.addEventListener('hashchange',()=>openTopic(location.hash.slice(1)));if(!['spaces','tools','knowledge','devices','notifications'].includes(location.hash.slice(1)))openTopic(location.hash.slice(1));
let clientsFingerprint='';
let hermesModelsState=null, hermesModelsBusy=false;
function element(tag,text,className){const node=document.createElement(tag);if(text)node.textContent=text;if(className)node.className=className;return node;}
function labelled(label,input,help){const field=element('div',null,'field'),lab=element('label',label);lab.htmlFor=input.id;field.append(lab,input);if(help){const hint=element('small',help);if(input.id){hint.id=input.id+'-help';input.setAttribute('aria-describedby',hint.id);}field.append(hint);}return field;}
function desktopAccessControls(identity, section){
  const controls=element('div');
  const actions=element('div',null,'key-row');
  const reveal=element('button','Afficher le code d’accès','button secondary');
  const copy=element('button','Copier le code d’accès','button secondary');
  reveal.type=copy.type='button';
  const code=element('textarea');
  code.id=section+'-access-code-'+identity;
  code.readOnly=true;
  code.rows=3;
  code.spellcheck=false;
  const field=element('div');
  field.hidden=true;
  field.id=code.id+'-field';
  field.append(labelled('Code d’accès Kiara',code));
  reveal.setAttribute('aria-controls',field.id);
  reveal.setAttribute('aria-expanded','false');
  reveal.onclick=async()=>{
    if(!field.hidden){
      field.hidden=true;
      code.value='';
      reveal.textContent='Afficher le code d’accès';
      reveal.setAttribute('aria-expanded','false');
      return;
    }
    reveal.disabled=true;
    try{
      const result=await request('/api/remote/access-code',{id:identity});
      code.value=result.code;
      field.hidden=false;
      reveal.textContent='Masquer le code d’accès';
      reveal.setAttribute('aria-expanded','true');
    }catch(error){actionFailure(error,"Impossible d’afficher le code d’accès. Réessayez.");}
    finally{reveal.disabled=false;}
  };
  copy.onclick=async()=>{
    copy.disabled=true;
    try{
      const result=await request('/api/remote/access-code',{id:identity});
      await navigator.clipboard.writeText(result.code);
      toast('Code copié. Collez-le dans Kiara au premier lancement.');
    }catch(error){actionFailure(error,"Impossible de copier le code d’accès. Réessayez.");}
    finally{copy.disabled=false;}
  };
  actions.append(reveal,copy);
  controls.append(actions,field);
  return controls;
}
function clientStorageInfo(storage){const box=element('div',null,'client-storage');if(!storage)return box;box.append(element('strong','Dossier des données sur le serveur'),element('code',storage.path,'client-storage-path'));const copy=element('button','Copier le chemin','button secondary');copy.type='button';copy.onclick=()=>action(async()=>{await navigator.clipboard.writeText(storage.path);toast('Chemin copié.');});box.append(copy);box.append(element('p',storage.error||(storage.status==='ready'?plural(storage.conversations,'conversation')+' · dossier mis à jour le '+new Date(storage.updated*1000).toLocaleString():'Création du dossier en attente…'),'muted'));return box;}
function renderClients(value,force=false){
  const active=value.clients.filter(c=>!c.revoked),allowed=active.filter(c=>!c.suspended).length;
  $('accounts-summary').textContent=plural(active.length,'accès personnel','accès personnels')+' · '+allowed+' '+(allowed>1?'autorisés':'autorisé');
  $('account-alert').textContent='('+active.length+')';
  $('client-create-help').textContent=$('remote-create').disabled?'Enregistrez le réseau dans Connexion distante avant d’ajouter un accès.':'Créez un accès différent pour chaque appareil utilisé simultanément.';
  const fingerprint=JSON.stringify(value.clients);if(!force&&fingerprint===clientsFingerprint)return;clientsFingerprint=fingerprint;
  $('remote-clients').replaceChildren(...value.clients.map(client=>{
    const card=element('article',null,'client-card'),header=element('div',null,'client-heading');
    const title=element('h3',client.name);
    const state=client.revoked?'Accès révoqué':client.suspended?'Accès suspendu':client.hermes_pending?'Création à reprendre':'Accès autorisé';
    header.append(title,element('span',state,'client-badge'+(client.suspended||client.revoked?' warning':'')));card.append(header);
    card.append(clientStorageInfo(client.storage));
    if(client.hermes){
      const ready=client.hermes.ready&&!client.hermes_pending;
      card.append(element('p',ready?'Assistant Hermes prêt · projets et conversations associés':client.hermes.error||'Assistant Hermes à préparer','muted'));
      if(!ready&&!client.revoked&&!client.suspended){const retry=element('button','Reprendre la création Hermes','button secondary');retry.onclick=()=>remoteAction('/api/remote/hermes-retry',{id:client.id});card.append(retry);}
      if(hermesModelsState?.enabled&&!client.revoked){
        const shared=element('input');shared.type='checkbox';shared.id='models-'+client.id;
        shared.checked=hermesModelsState.share_all||hermesModelsState.shared_accounts.includes(client.id);
        shared.disabled=hermesModelsState.share_all||hermesModelsBusy||client.suspended||client.hermes_pending;
        shared.onchange=()=>{
          const accounts=new Set(hermesModelsState.shared_accounts);
          if(shared.checked)accounts.add(client.id);else accounts.delete(client.id);
          saveHermesModels({shared_accounts:[...accounts]});
        };
        card.append(labelled('Accès aux modèles du Hermes du serveur',shared,hermesModelsState.share_all?'Partage activé pour tous les comptes.':'Ces modèles utilisent les abonnements ou clés du serveur et leurs quotas.'));
      }
    }
    const management=element('div',null,'key-row'),rename=element('button','Renommer','button secondary'),remove=element('button','Supprimer','button stop');
    const editor=element('form',null,'client-name-editor'),name=element('input');editor.hidden=true;name.id='name-'+client.id;name.value=client.name;name.maxLength=80;name.required=true;
    editor.append(labelled('Nom du client',name,'Ce nom identifie l’accès dans la liste.'));
    const editActions=element('div',null,'key-row'),saveName=element('button','Enregistrer le nom','button primary'),cancelName=element('button','Annuler','button secondary');saveName.type='submit';cancelName.type='button';cancelName.onclick=()=>{editor.hidden=true;};editActions.append(saveName,cancelName);editor.append(editActions);
    rename.onclick=()=>{editor.hidden=!editor.hidden;if(!editor.hidden){name.value=client.name;name.focus();name.select();}};
    editor.onsubmit=async event=>{event.preventDefault();if(editor.reportValidity())await remoteAction('/api/remote/rename',{id:client.id,name:name.value});};
    const deletion=element('div',null,'client-delete');deletion.hidden=true;
    deletion.append(element('p','Supprimer « '+client.name+' » désactivera son accès et retirera ce client de la liste. Ses conversations et fichiers resteront sur le serveur.','muted'));
    const deleteActions=element('div',null,'key-row'),confirmDelete=element('button','Confirmer la suppression','button stop'),cancelDelete=element('button','Annuler','button secondary');confirmDelete.onclick=()=>remoteAction('/api/remote/delete',{id:client.id});cancelDelete.onclick=()=>{deletion.hidden=true;};deleteActions.append(confirmDelete,cancelDelete);deletion.append(deleteActions);
    remove.onclick=()=>{deletion.hidden=!deletion.hidden;editor.hidden=true;};management.append(rename,remove);card.append(management,editor,deletion);
    card.append(element('p',(client.address?'Adresse privée : '+client.address.replace('/32','')+' · ':'')+(client.expires_epoch?'Expire le '+new Date(client.expires_epoch*1000).toLocaleString():'Accès sans expiration'),'muted'));
    if(client.revoked){card.append(element('p','Cet accès ne peut plus se connecter. Ajoutez un nouveau client pour créer un nouvel accès.','muted'));return card;}
    if(client.hermes_pending)return card;
    card.append(desktopAccessControls(client.id,'clients'));
    const policy=element('details',null,'client-policy');policy.append(element('summary','Limites et suspension de l’accès'));
    const policyFields=element('div',null,'fields'),duration=element('input');duration.id='duration-'+client.id;duration.type='number';duration.min=0;duration.max=3650;duration.placeholder='Ne pas changer';
    policyFields.append(labelled('Nouvelle durée de validité (jours)',duration,'Laissez vide pour conserver la date actuelle. 0 = illimité.'));policy.append(policyFields);
    const buttons=element('div',null,'key-row'),save=element('button','Appliquer les limites','button secondary');save.onclick=()=>{if(!duration.checkValidity()){duration.reportValidity();return;}remoteAction('/api/remote/policy',{id:client.id,suspended:!!client.suspended,...(duration.value!==''?{days:Number(duration.value)}:{})});};
    const suspend=element('button',client.suspended?'Réactiver l’accès':'Suspendre l’accès','button secondary');suspend.onclick=()=>remoteAction('/api/remote/policy',{id:client.id,suspended:!client.suspended});
    buttons.append(save,suspend);policy.append(buttons);card.append(policy);
    const revokeDetails=element('details',null,'client-revoke');revokeDetails.append(element('summary','Révocation définitive'));
    revokeDetails.append(element('p','Révoquer cet accès coupe la connexion. Pour la rétablir, créez un nouvel accès.','muted'));
    const revoke=element('button','Révoquer cet accès','button stop');revoke.onclick=()=>remoteAction('/api/remote/revoke',{id:client.id});revokeDetails.append(revoke);card.append(revokeDetails);return card;
  }));
  if(!value.clients.length)$('remote-clients').append(element('div','Aucun client enregistré. Ajoutez votre premier client ci-dessus.','network-help'));
}
async function remoteRefresh(force=false){
  if(remoteBusy)return;
  try{
    const value=await request('/api/remote');
    $('remote-status').classList.remove('maintenance-error');
    $('remote-status').textContent=(value.enabled?'Accès clients activé. ':'Accès clients désactivé. ')+value.connection.message+(value.hermes?' · Hermes '+(value.hermes.available?'disponible':'indisponible'):'');
    $('remote-save').disabled=false;
    if(!remoteDirty){$('remote-host').value=value.connection.public_host;$('remote-port').value=value.connection.listen_port;}
    $('remote-url').value=value.connection.public_host?value.connection.public_host+':'+value.connection.listen_port+' / UDP':'';
    $('remote-copy-connection').disabled=remoteDirty||!value.connection.public_host;
    $('remote-route').textContent='Box : rediriger UDP '+value.connection.listen_port+' vers '+(liveState.lan_ips?.[0]||'l’adresse locale du PC serveur')+', port UDP '+value.connection.listen_port+'.';
    $('remote-firewall-state').textContent=value.connection.firewall?.message||'Autorisation Windows : utiliser « Autoriser dans Windows ».';
    $('remote-activate').disabled=remoteDirty||!value.connection.public_host||!value.connection.compiled||!value.gateway_available;
    $('remote-firewall').disabled=remoteDirty||!value.connection.public_host||!value.connection.compiled||(value.connection.firewall?.state==='ready'&&value.connection.firewall?.port===value.connection.listen_port);
    $('remote-disable').disabled=!value.enabled;
    $('remote-create').disabled=remoteDirty||!value.connection.public_host;
    if(force||!document.activeElement?.closest('#remote-clients'))renderClients(value,force);
  }catch(error){$('remote-status').classList.add('maintenance-error');$('remote-status').textContent=error.message;}
}
async function remoteAction(path,data={}){
  if(remoteBusy)return;remoteBusy=true;
  const buttons=[...document.querySelectorAll('#internet button,#clients button')].map(button=>[button,button.disabled]);buttons.forEach(([button])=>button.disabled=true);
  try{const result=await request(path,data);toast(result.message||'Commande terminée.');if(path==='/api/remote/create-client'||result.download){$('remote-client-name').value='';clientsFingerprint='';openTopic('clients');}return true;}
  catch(error){actionFailure(error,"Impossible d’appliquer la commande d’accès distant. Réessayez.");return false;}
  finally{remoteBusy=false;buttons.forEach(([button,disabled])=>button.disabled=disabled);await remoteRefresh(true);}
}
for(const name of ['firewall','activate'])$('remote-'+name).onclick=()=>remoteAction('/api/remote/'+name);
$('remote-save').onclick=async()=>{if(await remoteAction('/api/remote/configure',{public_host:$('remote-host').value.trim(),listen_port:Number($('remote-port').value)})){remoteDirty=false;await remoteRefresh();}};
for(const id of ['remote-host','remote-port'])$(id).addEventListener('input',()=>{remoteDirty=true;$('remote-activate').disabled=true;$('remote-firewall').disabled=true;$('remote-create').disabled=true;});
$('remote-disable').onclick=()=>remoteAction('/api/remote/deactivate');
$('remote-create').onclick=()=>remoteAction('/api/remote/create-client',{name:$('remote-client-name').value});
remoteRefresh();setInterval(remoteRefresh,15000);
async function refreshHermesModels(force=false){
  const container=$('hermes-model-sharing');if(!container)return;
  try{
    const value=await request('/api/hermes/models'+(force?'?refresh=1':''));
    const changed=JSON.stringify(value)!==JSON.stringify(hermesModelsState);hermesModelsState=value;
    container.replaceChildren();container.hidden=!value.enabled;
    if(!value.enabled)return;
    container.append(element('h3','Modèles disponibles dans Hermes'));
    const native=value.hermes_context;
    if(native?.profile)container.append(element('p','Profil Hermes : '+native.profile+(native.main_model?' · Modèle courant : '+native.main_model:''),'muted'));
    if(value.error)container.append(element('p',value.error,'muted'));
    const providers=value.providers.filter(p=>p.configured!==false);
    container.append(element('p',providers.length?providers.map(p=>p.label+' · '+(p.available_model_count??p.model_count)+' modèle(s) utilisable(s)'+(p.available===false?' · connexion indisponible':'')).join(' / '):'Aucun fournisseur externe connecté dans Hermes sur le serveur.','muted'));
    container.append(element('p','Qwen local reste proposé aux clients. Les modèles indisponibles sont masqués.','muted'));
    container.append(element('p','Le partage donne accès aux modèles configurés sur ce PC. Les comptes utilisent alors les mêmes abonnements, crédits et quotas ; leurs conversations restent séparées.','muted'));
    const all=element('input');all.type='checkbox';all.id='hermes-share-all';all.checked=value.share_all;all.disabled=hermesModelsBusy;
    all.onchange=()=>saveHermesModels({share_all:all.checked});
    container.append(labelled('Partager les modèles avec tous les comptes Kiara',all,'Sinon, autorisez chaque compte sur sa fiche ci-dessous. Les nouveaux comptes héritent seulement du partage global.'));
    const models=(value.models||[]).filter(model=>model.available!==false);
    const automatic=value.exposed_models==null;
    const auto=element('input');auto.type='checkbox';auto.id='hermes-models-auto';auto.checked=automatic;auto.disabled=hermesModelsBusy;
    auto.onchange=()=>saveHermesModels({exposed_models:auto.checked?null:models.map(model=>model.id)});
    container.append(labelled('Proposer tous les modèles utilisables de Hermes',auto,'Désactivez cette option pour choisir les modèles affichés dans les clients.'));
    const providerHeading=element('div',null,'hermes-provider-heading');
    providerHeading.append(element('h4','Fournisseurs proposés aux clients'));
    const clear=element('button','Tout désélectionner','button secondary');clear.type='button';clear.id='hermes-models-clear';clear.disabled=hermesModelsBusy||(!automatic&&!value.exposed_models.length);
    clear.onclick=()=>saveHermesModels({exposed_models:[]});providerHeading.append(clear);container.append(providerHeading);
    container.append(element('p','Cochez ou décochez un fournisseur pour sélectionner ou retirer tous ses modèles. Ces actions passent en sélection manuelle ; Qwen local reste disponible.','muted'));
    if(models.length){
      const groups=new Map();for(const model of models){const provider=model.provider||'Fournisseur Hermes';if(!groups.has(provider))groups.set(provider,[]);groups.get(provider).push(model);}
      const providerList=element('div',null,'hermes-provider-list');providerList.id='hermes-provider-list';
      for(const [provider,group] of [...groups].sort(([a],[b])=>a.localeCompare(b,'fr'))){
        const row=element('label',null,'hermes-provider-row'),choice=element('input'),text=element('span');
        const selectedCount=group.filter(model=>automatic||model.exposed!==false).length;
        choice.type='checkbox';choice.dataset.provider=provider;choice.checked=selectedCount===group.length;choice.indeterminate=selectedCount>0&&selectedCount<group.length;choice.disabled=hermesModelsBusy;
        choice.onchange=()=>{
          const selected=new Set(hermesModelsState.exposed_models??models.map(item=>item.id));
          for(const model of group){if(choice.checked)selected.add(model.id);else selected.delete(model.id);}
          saveHermesModels({exposed_models:[...selected]});
        };
        text.append(element('strong',provider),element('small',selectedCount+' / '+group.length+' modèles sélectionnés'));row.append(choice,text);providerList.append(row);
      }
      container.append(providerList);
      const search=element('input');search.type='search';search.id='hermes-model-search';search.placeholder='Rechercher un modèle ou un fournisseur';search.disabled=hermesModelsBusy;
      container.append(labelled('Modèles proposés aux clients',search));
      const list=element('div',null,'hermes-model-list');list.id='hermes-model-list';
      for(const model of models){
        const row=element('label',null,'hermes-model-row'),choice=element('input'),text=element('span');
        choice.type='checkbox';choice.dataset.model=model.id;choice.checked=automatic||model.exposed!==false;choice.disabled=hermesModelsBusy||automatic;
        choice.onchange=()=>{
          const selected=new Set(hermesModelsState.exposed_models||models.map(item=>item.id));
          if(choice.checked)selected.add(model.id);else selected.delete(model.id);
          saveHermesModels({exposed_models:[...selected]});
        };
        text.append(element('strong',model.name),element('small',model.provider));row.append(choice,text);list.append(row);
      }
      search.oninput=()=>{const query=search.value.trim().toLocaleLowerCase('fr');for(const row of list.children)row.hidden=!row.textContent.toLocaleLowerCase('fr').includes(query);};
      container.append(list);
    }else container.append(element('p','Aucun modèle externe utilisable détecté dans Hermes. Vérifiez sa connexion fournisseur, puis actualisez cette liste.','muted'));
    const refresh=element('button','Actualiser les modèles','button secondary');refresh.type='button';refresh.disabled=hermesModelsBusy;refresh.onclick=()=>refreshHermesModels(true);container.append(refresh);
    if(changed)await remoteRefresh(true);
  }catch(error){container.replaceChildren(element('p',error.message,'muted'));}
}
async function saveHermesModels(values){
  if(hermesModelsBusy)return;hermesModelsBusy=true;
  document.querySelectorAll('#hermes-model-sharing input,#hermes-model-sharing button,#remote-clients input[id^="models-"]').forEach(n=>n.disabled=true);
  try{await request('/api/hermes/models/configure',values);toast('Réglages des modèles enregistrés.');}
  catch(error){actionFailure(error,"Impossible d’enregistrer le catalogue Hermes. Réessayez.");}
  finally{hermesModelsBusy=false;await refreshHermesModels();await remoteRefresh(true);}
}
refreshHermesModels();
$('save').onclick=()=>action(async()=>{applySettings(await request('/api/save',form()));toast('Réglages enregistrés. Le serveur actif conserve sa configuration.');}, 'Impossible d’enregistrer les réglages. Vos modifications restent affichées.');
$('set-default').onclick=()=>action(async()=>{const value=await request('/api/set-default',form());applySettings(value);showDefaults(value);toast('Ces réglages sont votre nouveau profil par défaut.');});
$('restore-defaults').onclick=()=>action(async()=>{applySettings(await request('/api/defaults'));dirty=true;$('save-state').textContent='Valeurs par défaut restaurées · à enregistrer';toast('Valeurs par défaut restaurées dans le formulaire.');});
$('start').onclick=()=>{
  if($('model-profile').value==='basalt')return $('load-model-profile').click();
  return action(async()=>{await request('/api/start',form());dirty=false;toast('Chargement démarré. Vous pouvez fermer cette page.');});
};
$('model-profile').onchange=()=>{renderModelProfiles(liveState.model_profiles);updatePreview();updateButtons();};
$('load-model-profile').onclick=()=>action(async()=>{
  if(dirty){toast('Enregistrez vos modifications avant de changer de modèle.',true);return;}
  try{
    liveState.model_profiles=await request('/api/model-profile',{id:$('model-profile').value});
    renderModelProfiles(liveState.model_profiles);
  }catch(error){error.userMessage=error.message;throw error;}
},'Impossible de charger ce modèle. Réessayez.');
$('stop').onclick=()=>action(async()=>{await requestStop();toast('Modèle Kiara arrêté.');}, 'Impossible d’arrêter le modèle. Réessayez ou ouvrez Journaux & diagnostic.');
$('open-chat').onclick=()=>{if(liveState.chat_url)window.open(liveState.chat_url,'_blank','noopener');};
$('local-only').onclick=()=>{$('host').value='127.0.0.1';dirty=true;$('save-state').textContent='Modifications à enregistrer';updatePreview();};
$('local-network').onclick=()=>{$('host').value='0.0.0.0';dirty=true;$('save-state').textContent='Modifications à enregistrer';updatePreview();};
$('generate-key').onclick=()=>action(async()=>{const result=await request('/api/key',{});$('api_key').value=result.api_key;dirty=true;$('save-state').textContent='Nouvelle clé · à enregistrer';toast('Clé générée ; enregistrez-la pour le prochain lancement.');});
$('show-key').onclick=()=>{const show=$('api_key').type==='password';$('api_key').type=show?'text':'password';$('show-key').textContent=show?'Masquer la clé':'Afficher la clé';};
$('copy-key').onclick=()=>{$('api_key').value?copy($('api_key').value):toast('Générez d’abord une clé API.',true);};
$('copy-api').onclick=()=>copy($('api-address').value);$('copy-log').onclick=()=>copy($('engine-log').textContent);
request('/api/settings').then(applySettings).then(refresh).catch(error=>actionFailure(error,'Impossible de charger les réglages. Rechargez la console.'));setInterval(refresh,5000);
request('/api/defaults').then(showDefaults).catch(error=>actionFailure(error,'Impossible de charger les valeurs par défaut.'));

request('/api/operations').then(o=>{for(const k of ['startup','autoload','restart'])$('ops-'+k).checked=o[k];});
$('ops-save').onclick=()=>action(async()=>{await request('/api/operations',{autoload:$('ops-autoload').checked,restart:$('ops-restart').checked});await request('/api/startup',{enabled:$('ops-startup').checked});toast('Options d’exploitation enregistrées.');});
$('performance-profile').onchange=()=>{const profiles={fast:{context:8192,history_slots:2},long:{context:524288,history_slots:6},shared:{context:32768,history_slots:6}};const p=profiles[$('performance-profile').value];if(p){applySettings({...form(),...p,history_enabled:true});dirty=true;$('save-state').textContent='Profil à enregistrer pour le prochain lancement';}};
$('ops-backup').onclick=()=>action(async()=>{const r=await request('/api/backup',{password:$('backup-password').value});$('backup-password').value='';$('backup-result').textContent=r.file;toast(r.message);}, 'La sauvegarde a échoué. Vérifiez le dossier et le mot de passe, puis réessayez.');
$('ops-restore').onclick=()=>action(async()=>{const r=await request('/api/restore',{file:$('backup-file').value,password:$('backup-password').value});$('backup-password').value='';applySettings(await request('/api/settings'));$('backup-result').textContent=r.message;toast(r.message);}, 'La restauration a échoué. Vérifiez le fichier et le mot de passe, puis réessayez.');
$('ops-diagnostic').onclick=()=>action(async()=>{const d=await request('/api/diagnostic');const url=URL.createObjectURL(new Blob([JSON.stringify(d,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='diagnostic-qwen.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});

request('/api/releases').then(r=>{$('release-status').textContent=r.desktop_version?'Version Windows disponible · Kiara '+r.desktop_version:'Installateur Windows indisponible.';});
$('remote-copy-connection').onclick=()=>action(async()=>{
  if(remoteDirty)throw Object.assign(new Error('Copie impossible avant enregistrement.'),{userMessage:'Enregistrez les paramètres d’accès distant avant de les copier.'});
  const endpoint=$('remote-url').value.replace(/\s*\/\s*UDP\s*$/i,'').trim();
  if(!endpoint)throw new Error('Enregistrez une adresse publique et un port UDP.');
  const settings=JSON.stringify({format:'acces-serveur-fred-connection',version:1,protocol:'UDP',endpoint},null,2);
  try{await navigator.clipboard.writeText(settings);$('remote-copy-status').textContent='Paramètres copiés. Dans le client : Réglages → Connexion → Coller les paramètres.';}
  catch{$('remote-url').focus();$('remote-url').select();$('remote-copy-status').textContent='Adresse sélectionnée. Copiez avec Ctrl+C et collez-la dans le client distant.';}
});
