/* Local administration: durable server backups and individual device access. */
(()=>{'use strict';
 const node=(tag,text,cls)=>element(tag,text,cls), byId=id=>document.getElementById(id);
 const state={backup:null,maintenance:null,devices:null,configDirty:false,busy:false,loading:false,deviceLoading:false,catalogFingerprint:'',deviceFingerprint:'',preview:null,previewArchive:null,preferRestore:false,lastRestoredJob:''};
 window.fredMaintenanceDirty=()=>state.configDirty;
 const date=value=>value?new Date(typeof value==='number'?value*1000:value).toLocaleString('fr-FR'):'—';
 const size=value=>Number.isFinite(Number(value))?new Intl.NumberFormat('fr-FR',{maximumFractionDigits:2}).format(Number(value)/1048576)+' Mo':'—';
 const kinds={unknown:'Non renseigné',pc:'PC',phone:'Téléphone',tablet:'Tablette'};
 const stateLabels={idle:'En attente',running:'En cours',succeeded:'Terminée',failed:'Échec',preparing:'Préparation',applying:'Restauration',restoring:'Restauration',completed:'Terminée',recovered:'Point de retour restauré'};
 async function api(path,data){
  const options={credentials:'same-origin',headers:{}};
  if(data!==undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
  const response=await fetch(path,options);let value;
  try{value=await response.json();}catch{throw new Error('Réponse du serveur illisible. Actualisez la console.');}
  if(!response.ok){
   const error=new Error(typeof value.error==='string'?value.error:'La commande a échoué.');
   error.status=response.status;
   error.path=path;
   throw error;
  }
  return value;
 }
 function button(text,run,cls='secondary'){const b=node('button',text,'button '+cls);b.type='button';b.onclick=run;return b;}
 function row(...children){const r=node('div',null,'key-row');r.append(...children);return r;}
 function status(target,message,error=false){target.textContent=message;target.classList.toggle('maintenance-error',error);}
 function field(id,label,type='text',value='',help=''){const input=node('input');input.id=id;input.type=type;input.value=value;return labelled(label,input,help);}
 function select(id,label,options,value){const input=node('select');input.id=id;for(const [key,text]of options)input.append(new Option(text,key));if(value!==undefined)input.value=value;return labelled(label,input);}
 function heading(title){return node('h3',title);}
 function setBusy(value){state.busy=value;for(const b of document.querySelectorAll('#backup button,#devices button'))b.disabled=value||b.dataset.unavailable==='true';}
 function maintenanceError(error, fallback) {
  if(error?.userMessage)return error.userMessage;
  console.warn('Kiara · échec de maintenance',error);
  const byAction={
   '/api/backups/configure':'Impossible d’enregistrer la programmation. Vérifiez le dossier de destination et la phrase secrète.',
   '/api/backups/create':'La sauvegarde n’a pas démarré. Vérifiez la phrase secrète et le dossier de destination.',
   '/api/backups/verify':'Impossible de vérifier l’archive. Vérifiez le fichier et la phrase secrète.',
   '/api/backups/restore':'La restauration a échoué. Vérifiez à nouveau l’archive avant de réessayer.',
   '/api/backups/recover':'Impossible de revenir à l’état précédent. Consultez Journaux & diagnostic.',
  };
  return fallback||byAction[error?.path]||'La commande de maintenance a échoué. Réessayez ou ouvrez Journaux & diagnostic.';
 }
 async function run(work){if(state.busy)return;setBusy(true);try{await work();}catch(error){const message=maintenanceError(error);toast(message,true);status(byId('maintenance-feedback'),message,true);if(location.hash==='#devices')status(byId('devices-feedback'),message,true);}finally{setBusy(false);await loadBackups();await loadDevices(true);}}
 function downloadName(response,fallback){const raw=response.headers.get('Content-Disposition')||'';const match=raw.match(/filename="([^"]+)"/i);return (match?match[1]:fallback).replace(/[\\/\x00-\x1f]/g,'_');}
 async function downloadProfile(client){
  const response=await fetch('/api/remote/profile/'+encodeURIComponent(client.id),{credentials:'same-origin',headers:{}});
  if(!response.ok){let failure={};try{failure=await response.json();}catch{}throw new Error(failure.error||'Le profil Android est indisponible.');}
  const blob=await response.blob(),url=URL.createObjectURL(blob),a=node('a');a.href=url;a.download=downloadName(response,'Acces-'+client.id+'.fred-android');a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
  toast('Profil téléchargé. Importez-le uniquement sur cet appareil.');
 }
 Object.assign(topics,{devices:['CLIENTS','Appareils','Un accès distinct par PC, téléphone ou tablette.'],backup:['MAINTENANCE','Sauvegardes et restauration','Conversations, documents, réglages et accès sauvegardés côté serveur.']});
 const deviceTab=node('button','Appareils','tab');deviceTab.id='tab-devices';deviceTab.dataset.tab='devices';deviceTab.setAttribute('role','tab');deviceTab.setAttribute('aria-controls','devices');deviceTab.onclick=()=>{openTopic('devices');loadDevices();};byId('tab-clients').after(deviceTab);
 const devicePanel=node('section',null,'panel');devicePanel.id='devices';document.querySelector('.panel-content').append(devicePanel);
 const backup=byId('backup');backup.replaceChildren();
 const title=node('div',null,'section-title');title.append(node('h2','Sauvegardes du serveur'),button('Actualiser',()=>loadBackups()));backup.append(title);
 backup.append(node('p','Les sauvegardes protègent les données déjà synchronisées sur le serveur. Les appareils peuvent être éteints. Les modèles volumineux et les fichiers locaux des clients sont exclus.','muted'));
 const summary=node('div',null,'maintenance-summary');
 for(const [id,label]of [['backup-last-success','DERNIÈRE RÉUSSITE'],['backup-next-run','PROCHAINE SAUVEGARDE'],['backup-archive-count','ARCHIVES AU CATALOGUE']]){const item=node('div');item.append(node('span',label),Object.assign(node('strong','—'),{id}));summary.append(item);}backup.append(summary);
 const coverage=node('p','Lecture du périmètre de la dernière archive…','muted');coverage.id='backup-latest-coverage';backup.append(coverage);
 const recoveryWindow=node('p','','maintenance-error');recoveryWindow.id='backup-recovery-window';recoveryWindow.hidden=true;recoveryWindow.setAttribute('role','status');backup.append(recoveryWindow);
 const projectBackup=node('p','Lecture de la sauvegarde autonome des Projets…','muted');projectBackup.id='backup-project-status';backup.append(projectBackup);
 const evidence=node('p','Aucune preuve de restauration n’est enregistrée dans le catalogue. Une vérification d’archive ne remplace pas un essai de restauration.','muted');evidence.id='backup-restore-evidence';backup.append(evidence);
 const catalogueWarning=node('p','','maintenance-error');catalogueWarning.id='backup-catalogue-warning';catalogueWarning.hidden=true;catalogueWarning.setAttribute('role','status');backup.append(catalogueWarning);
 const retentionWarning=node('p','','maintenance-error');retentionWarning.id='backup-retention-warning';retentionWarning.hidden=true;retentionWarning.setAttribute('role','status');backup.append(retentionWarning);
 const feedback=node('p','Lecture des sauvegardes…','maintenance-feedback');feedback.id='maintenance-feedback';feedback.setAttribute('role','status');feedback.setAttribute('aria-live','polite');backup.append(feedback);
 const progress=node('div',null,'maintenance-progress');progress.id='backup-progress';progress.hidden=true;progress.setAttribute('role','status');backup.append(progress);
 const config=node('form',null,'topic-card');config.id='backup-config';config.append(heading('Programmation et conservation'));backup.append(config);
 const enabled=node('input');enabled.id='backup-enabled';enabled.type='checkbox';const enabledLabel=node('label',null,'maintenance-check');enabledLabel.append(enabled,document.createTextNode(' Activer les sauvegardes automatiques'));config.append(enabledLabel);
 const schedule=node('div',null,'fields');schedule.append(field('backup-time','Heure du serveur','time','03:00'),select('backup-frequency','Fréquence',[['daily','Tous les jours'],['weekly','Toutes les semaines']],'daily'),select('backup-weekday','Jour de la semaine',[[0,'Lundi'],[1,'Mardi'],[2,'Mercredi'],[3,'Jeudi'],[4,'Vendredi'],[5,'Samedi'],[6,'Dimanche']],0));config.append(schedule);
 const paths=node('div',null,'fields one-column');paths.append(field('backup-destination','Dossier des sauvegardes sur le serveur','text','','Chemin complet sur le serveur, par exemple D:\\Sauvegardes Kiara.'),field('backup-secondary','Copie sur un second disque ou un NAS','text','','Facultatif. Chemin du serveur ou partage réseau accessible au compte qui exécute Kiara.'));config.append(paths);byId('backup-destination').required=true;
 const retention=node('div',null,'fields maintenance-retention');
 for(const [key,label,value]of [['daily','Quotidiennes',7],['weekly','Hebdomadaires',4],['monthly','Mensuelles',6]]){retention.append(field('backup-keep-'+key,label,'number',value));const input=retention.lastChild.querySelector('input');input.min=key==='daily'?1:0;input.max=3650;input.required=true;}config.append(node('p','Nombre d’archives à conserver par période. Les points de retour protégés sont conservés séparément.','muted'),retention);
 config.append(field('backup-secret','Phrase secrète de récupération','password','','Au moins 12 caractères. Laissez vide pour conserver la phrase enregistrée.'));
 const backupSecret=config.querySelector('#backup-secret');backupSecret.minLength=12;backupSecret.autocomplete='new-password';
 const recoverySaved=node('input');recoverySaved.type='checkbox';
 const recoveryConfirmation=node('div');recoveryConfirmation.hidden=true;
 const recoveryLabel=node('label',null,'maintenance-check');
 recoveryLabel.append(recoverySaved,document.createTextNode(' J’ai conservé cette phrase dans un coffre distinct des sauvegardes'));
 recoveryConfirmation.append(recoveryLabel);config.append(recoveryConfirmation);
 function showRecoveryConfirmation(){
  const changing=Boolean(backupSecret.value);
  recoveryConfirmation.hidden=!changing;recoverySaved.required=changing;recoverySaved.checked=false;
 }
 backupSecret.addEventListener('input',showRecoveryConfirmation);
 const secretStatus=node('p',null,'muted');secretStatus.id='backup-secret-status';config.append(secretStatus);
 const saveConfig=node('button','Enregistrer la programmation','button primary');saveConfig.type='submit';config.append(saveConfig,node('p','La console peut être fermée : la programmation est exécutée par le serveur. Le serveur doit être en fonctionnement à l’heure prévue.','muted'));backup.append(config);
 config.addEventListener('input',()=>{state.configDirty=true;frequencyChanged();});
 function frequencyChanged(){byId('backup-weekday').closest('.field').hidden=byId('backup-frequency').value!=='weekly';}
 config.onsubmit=e=>{e.preventDefault();if(!config.reportValidity())return;run(async()=>{
  const payload={enabled:byId('backup-enabled').checked,time:byId('backup-time').value,frequency:byId('backup-frequency').value,weekday:Number(byId('backup-weekday').value),destination:byId('backup-destination').value.trim(),secondary_destination:byId('backup-secondary').value.trim(),retention:{daily:Number(byId('backup-keep-daily').value),weekly:Number(byId('backup-keep-weekly').value),monthly:Number(byId('backup-keep-monthly').value)}};
  if(backupSecret.value)payload.password=backupSecret.value;
  await api('/api/backups/configure',payload);backupSecret.value='';showRecoveryConfirmation();state.configDirty=false;status(feedback,'Programmation enregistrée.');toast('Programmation des sauvegardes enregistrée.');
 });};
 const now=node('div',null,'topic-card');backup.append(now);now.append(heading('Créer une sauvegarde maintenant'),node('p','Le serveur vérifie l’archive chiffrée avant de l’ajouter au catalogue. Le modèle peut continuer à fonctionner.','muted'),field('backup-now-secret','Phrase secrète pour cette sauvegarde','password','','Facultatif si une phrase est déjà enregistrée.'));byId('backup-now-secret').minLength=12;byId('backup-now-secret').autocomplete='new-password';
 const backupNow=button('Sauvegarder maintenant',()=>run(async()=>{if(!byId('backup-now-secret').reportValidity())return;const result=await api('/api/backups/create',{password:byId('backup-now-secret').value});state.preferRestore=false;byId('backup-now-secret').value='';status(feedback,result.message||'Sauvegarde démarrée.');toast(result.message||'Sauvegarde démarrée.');}),'primary');backupNow.id='backup-create-now';now.append(backupNow);backup.append(now);
 const catalogTitle=node('div',null,'section-title');catalogTitle.append(node('h2','Archives au catalogue'));backup.append(catalogTitle,node('p','Le catalogue indique les vérifications enregistrées ; l’accès et l’intégrité actuels des fichiers ne sont pas contrôlés à chaque affichage.','muted'));const catalog=node('div');catalog.id='backup-catalog';backup.append(catalog);
 const agentRestore=node('details',null,'topic-card');agentRestore.append(node('summary','Restaurer les données des Projets'));
 agentRestore.append(node('p','Pour une sauvegarde appairée, utilisez le fichier associé après avoir vérifié la sauvegarde principale.','muted'));
 const agentRestoreForm=node('form');
 agentRestoreForm.append(field('agent-archive-file','Archive des Projets (.kiara-agent)'),
  field('agent-archive-directory','Dossier où préparer les données restaurées'),
  field('agent-archive-password','Phrase de récupération','password','','Facultatif si la phrase de cette archive est déjà enregistrée.'));
 for(const input of agentRestoreForm.querySelectorAll('input[type=text]'))input.required=true;
 const agentRestoreSubmit=node('button','Restaurer dans un nouveau dossier','button secondary');agentRestoreSubmit.type='submit';
 agentRestoreForm.append(agentRestoreSubmit);agentRestore.append(agentRestoreForm);backup.append(agentRestore);
 agentRestoreForm.onsubmit=e=>{e.preventDefault();if(!agentRestoreForm.reportValidity())return;run(async()=>{
  const password=byId('agent-archive-password').value;byId('agent-archive-password').value='';
  status(feedback,'Restauration des données Projets en cours…');
  const restored=await api('/api/backups/agent-restore',{file:byId('agent-archive-file').value.trim(),directory:byId('agent-archive-directory').value.trim(),password});
  status(feedback,'Données Projets restaurées dans '+restored.directory);
 });};
 const inventory=node('details',null,'topic-card');inventory.id='backup-inventory';inventory.append(node('summary','Données du serveur et périmètre de sauvegarde'));const inventoryBody=node('div');inventoryBody.id='backup-inventory-body';inventory.append(inventoryBody);backup.append(inventory);
 inventory.addEventListener('toggle',async()=>{if(!inventory.open)return;try{const value=await api('/api/inventory');inventoryBody.replaceChildren();const counts=value.storage||{};inventoryBody.append(node('p',`${counts.history_count??'—'} conversations · ${counts.projects??'—'} projets · ${counts.documents??'—'} documents · ${size(counts.workspace_bytes)} d’espaces de travail`,'muted'));const list=node('ul',null,'maintenance-list');for(const file of value.files||[])list.append(node('li',file.name+' · '+(file.exists?size(file.size):'Absent')+' · '+(file.included?'Inclus':'Exclu')));inventoryBody.append(list);for(const text of value.decisions||[])inventoryBody.append(node('p',text,'muted'));}catch(error){status(inventoryBody,maintenanceError(error,'Impossible de charger l’inventaire. Réessayez.'),true);}});
 const dialog=node('dialog',null,'maintenance-dialog');dialog.id='backup-preview';dialog.setAttribute('aria-labelledby','backup-preview-title');
 const dialogTitle=node('h2','Vérifier une archive');dialogTitle.id='backup-preview-title';dialog.append(dialogTitle);const archiveLabel=node('p',null,'muted');archiveLabel.id='backup-preview-archive';dialog.append(archiveLabel);
 const verifyForm=node('form');verifyForm.id='backup-verify-form';verifyForm.append(field('backup-verify-secret','Phrase secrète de cette archive','password','','Laissez vide pour utiliser la phrase enregistrée sur ce serveur.'));const verifyInput=verifyForm.querySelector('input');verifyInput.minLength=12;verifyInput.autocomplete='new-password';const verifySubmit=node('button','Vérifier le contenu','button primary');verifySubmit.type='submit';verifyForm.append(verifySubmit);dialog.append(verifyForm);
 const previewContent=node('div');previewContent.id='backup-preview-content';dialog.append(previewContent);const previewStatus=node('p',null,'maintenance-feedback');previewStatus.id='backup-preview-status';previewStatus.setAttribute('role','status');dialog.append(previewStatus);
 const restoreButton=button('Confirmer la restauration',()=>run(async()=>{
  if(!state.preview?.restore_token)throw Object.assign(new Error('Vérifiez le contenu de l’archive avant de restaurer.'),{userMessage:'Vérifiez le contenu de l’archive avant de restaurer.'});
  try{const result=await api('/api/backups/restore',{...archiveReference(),password:verifyInput.value,restore_token:state.preview.restore_token,confirm:true});state.preferRestore=true;verifyInput.value='';state.preview=null;dialog.close();status(feedback,result.message||'Préparation de la restauration.');toast(result.message||'Préparation de la restauration.');}catch(error){state.preview=null;restoreButton.hidden=true;status(previewStatus,maintenanceError(error,'La restauration a échoué.')+' Vérifiez à nouveau cette archive avant de réessayer.',true);throw error;}
 }),'stop');restoreButton.id='backup-confirm-restore';restoreButton.hidden=true;dialog.append(row(button('Fermer',()=>closePreview()),restoreButton));backup.append(dialog);
 const recoveryDialog=node('dialog',null,'maintenance-dialog');recoveryDialog.id='backup-recovery';recoveryDialog.setAttribute('aria-labelledby','backup-recovery-title');const recoveryTitle=node('h2','Retour à l’état précédent');recoveryTitle.id='backup-recovery-title';recoveryDialog.append(recoveryTitle,node('p','Une restauration a été interrompue et le retour n’a pas pu se terminer. Les accès restent bloqués. Corrigez le stockage avant de réessayer : le serveur remettra les données présentes avant cette restauration.','maintenance-effects'));
 const recoveryFeedback=node('p',null,'maintenance-feedback');recoveryFeedback.id='backup-recovery-feedback';recoveryFeedback.setAttribute('role','status');recoveryDialog.append(recoveryFeedback);const recoveryCancel=button('Annuler',()=>recoveryDialog.close());recoveryCancel.dataset.dialogClose='true';const recoveryConfirm=button('Confirmer le retour à l’état précédent',()=>run(async()=>{try{const result=await api('/api/backups/recover',{confirm:true});state.preferRestore=true;recoveryDialog.close();status(feedback,result.message||'Retour à l’état précédent effectué.');toast(result.message||'Retour à l’état précédent effectué.');}catch(error){status(recoveryFeedback,maintenanceError(error,'Impossible de revenir à l’état précédent. Consultez Journaux & diagnostic.'),true);throw error;}}),'stop');recoveryConfirm.dataset.recovery='true';recoveryConfirm.id='backup-confirm-recovery';recoveryDialog.append(row(recoveryCancel,recoveryConfirm));backup.append(recoveryDialog);
 function closePreview(){verifyInput.value='';state.preview=null;state.previewArchive=null;dialog.close();}
 dialog.addEventListener('cancel',()=>{verifyInput.value='';state.preview=null;state.previewArchive=null;});
 verifyInput.addEventListener('input',()=>{state.preview=null;restoreButton.hidden=true;previewContent.replaceChildren();});
 verifyForm.onsubmit=e=>{e.preventDefault();if(!verifyForm.reportValidity())return;run(async()=>{
  state.preview=null;restoreButton.hidden=true;status(previewStatus,'Vérification du chiffrement et du contenu…');previewContent.replaceChildren();
  try{const value=await api('/api/backups/verify',{...archiveReference(),password:verifyInput.value});state.preview=value;status(previewStatus,'Archive vérifiée.');status(feedback,'Archive vérifiée.');toast('Archive vérifiée. Consultez le contenu avant de restaurer.');previewContent.append(heading('Contenu vérifié'));renderSummary(previewContent,value.summary||{});if(value.summary?.sha256)previewContent.append(node('code',value.summary.sha256,'maintenance-hash'));if(value.expires_at)previewContent.append(node('p','Confirmation valable jusqu’au '+date(value.expires_at)+'.','muted'));if(value.restore_token){const effectBox=node('div',null,'maintenance-effects');effectBox.append(heading('Effet de la restauration'));for(const effect of value.effects||['Les données actuelles seront remplacées par celles de cette archive.','Un point de retour est créé avant la restauration et les accès clients sont mis en maintenance.'])effectBox.append(node('p',effect));previewContent.append(effectBox);restoreButton.hidden=false;}}catch(error){status(previewStatus,maintenanceError(error,'Impossible de vérifier l’archive. Vérifiez le fichier et le mot de passe.'),true);throw error;}
 });};
 function archiveReference(){return state.previewArchive.id?{id:state.previewArchive.id}:{file:state.previewArchive.file};}
 function openPreview(archive){state.preview=null;state.previewArchive=archive;verifyInput.value='';restoreButton.hidden=true;previewContent.replaceChildren();previewStatus.textContent='';archiveLabel.textContent=archive.id?date(archive.timestamp||archive.created_at)+' · '+size(archive.size)+' · '+archive.id:archive.file;dialog.showModal();verifyInput.focus();}
 const importArchive=node('details',null,'topic-card');importArchive.append(node('summary','Vérifier une archive extérieure au catalogue'));const importForm=node('form');importForm.id='backup-import-archive';importForm.append(field('backup-import-path','Chemin de l’archive sur le serveur','text','','Copiez l’archive sur le serveur, puis indiquez son chemin complet. Son contenu sera vérifié avant toute restauration.'));const importInput=importForm.querySelector('input');importInput.required=true;const importButton=node('button','Ouvrir et vérifier','button secondary');importButton.type='submit';importForm.append(importButton);importForm.onsubmit=e=>{e.preventDefault();if(importForm.reportValidity())openPreview({file:importInput.value.trim()});};importArchive.append(importForm);inventory.before(importArchive);
 function renderSummary(container,value){
  const counts=value.counts||{};if(Object.keys(counts).length){const list=node('dl',null,'maintenance-counts');const countNames={conversations:'Conversations',history:'Historiques',history_count:'Conversations',client_histories:'Historiques des clients',projects:'Projets',documents:'Documents',document_original_bytes:'Originaux des documents',owners:'Espaces personnels',accounts:'Comptes',devices:'Appareils',profiles:'Profils personnels',policies:'Autorisations',memories:'Mémoires',files:'Fichiers'};for(const [key,count]of Object.entries(counts)){if(key!=='jobs'&&typeof count==='number'){const item=node('div');item.append(node('dt',countNames[key]||key),node('dd',key.endsWith('_bytes')?size(count):String(count)));list.append(item);}}container.append(list);}
  for(const [key,label]of [['included','Inclus'],['excluded','Exclus']])if(value[key]?.length){const details=node('details');details.append(node('summary',label));const list=node('ul',null,'maintenance-list');for(const entry of value[key])list.append(node('li',typeof entry==='string'?entry:entry.name||entry.path||'Fichier'));details.append(list);container.append(details);}
 }
 function renderCatalog(rows){
  const fingerprint=JSON.stringify(rows);if(fingerprint===state.catalogFingerprint)return;state.catalogFingerprint=fingerprint;catalog.replaceChildren();
  if(!rows.length){catalog.append(node('p','Aucune archive enregistrée dans le catalogue. Créez votre première sauvegarde.','network-help'));return;}
  for(const archive of rows){const card=node('article',null,'topic-card backup-archive');card.dataset.archiveId=archive.id;const header=node('div',null,'client-heading');header.append(node('h3',date(archive.timestamp||archive.created_at)),node('span',archive.verified?'Vérifiée':'À vérifier','client-badge'+(archive.verified?'':' warning')));card.append(header,node('p',({manual:'Sauvegarde manuelle',automatic:'Sauvegarde automatique',rollback:'Point de retour',recovered:'Archive retrouvée'}[archive.kind]||archive.kind)+' · '+size(archive.size)+(archive.protected?' · Conservation protégée':''),'muted'));renderSummary(card,archive.summary||{});
   const secondary=archive.secondary||{};if(secondary.status&&secondary.status!=='disabled')card.append(node('p',({copied:'Copie secondaire vérifiée',pending:'Copie secondaire en attente',error:'Échec de la copie secondaire'}[secondary.status]||'État de copie inconnu')+(secondary.error?' · '+secondary.error:''),secondary.status==='error'?'maintenance-error':'muted'));
   const details=node('details',null,'backup-file-detail');details.append(node('summary','Emplacement et empreinte'),node('p',archive.file,'maintenance-path'));if(secondary.file)details.append(node('p','Copie secondaire : '+secondary.file,'maintenance-path'));if(archive.sha256)details.append(node('code',archive.sha256,'maintenance-hash'));
   if(archive.agent){
    details.append(node('p',archive.agent.file,'maintenance-path'),node('code',archive.agent.sha256,'maintenance-hash'));
    details.append(button('Préparer la restauration des Projets',()=>{
     agentRestore.open=true;byId('agent-archive-file').value=archive.agent.file;byId('agent-archive-directory').focus();
    }));
   }
   card.append(details);const verify=button('Vérifier ou restaurer',()=>openPreview(archive));verify.dataset.action='verify';card.append(row(verify));catalog.append(card);
  }
 }
 function renderProgress(){
  const restore=state.maintenance,job=state.backup?.job;const restoreTime=new Date(restore?.job?.started?restore.job.started*1000:0).getTime(),backupTime=new Date(job?.started_at||0).getTime();const recentRestore=state.preferRestore||restoreTime>backupTime;const value=restore?.active?restore:job?.state==='running'?job:recentRestore&&restore?.state&&restore.state!=='idle'?restore:job;
  const canRecover=restore?.retry_allowed===true||(restore?.retry_allowed===undefined&&restore?.phase==='recovery_failed');
  progress.hidden=!value||value.state==='idle';if(!progress.hidden){progress.replaceChildren(node('strong',canRecover?'Retour incomplet — accès bloqués':stateLabels[value.state]||value.state),node('p',value.message||value.phase||'Traitement serveur'));progress.classList.toggle('maintenance-error',value.state==='failed'||canRecover);if(value.job?.result?.message)progress.append(node('p',value.job.result.message));if(canRecover){const retry=button('Réessayer le retour à l’état précédent',()=>{recoveryFeedback.textContent='';recoveryDialog.showModal();},'stop');retry.id='backup-retry-recovery';retry.dataset.recovery='true';progress.append(retry);}}
  const unavailable=state.busy||!!restore?.active||job?.state==='running';for(const b of backup.querySelectorAll('button'))b.disabled=b.dataset.recovery==='true'?state.busy||!canRecover:b.dataset.dialogClose==='true'?state.busy:unavailable||b.dataset.unavailable==='true';for(const b of devicePanel.querySelectorAll('button'))b.disabled=state.busy||!!restore?.active||b.dataset.unavailable==='true';
 }
 function recoveryNotice(label, point, limit, action) {
  if (!point || point.state === 'current') return '';
  if (point.state === 'missing') return 'Aucune '+label+' complète vérifiée. '+action;
  const deadline = point.state === 'overdue' ? 'La limite de '+limit+' h est atteinte.' : 'La limite de '+limit+' h approche.';
  return 'La dernière '+label+' vérifiée contient les données du '+date(point.created_at)+'. '+deadline+' '+action;
 }
 async function loadBackups(){if(state.loading)return;state.loading=true;try{
  const [value,maintenance]=await Promise.all([api('/api/backups'),api('/api/maintenance')]);state.backup=value;state.maintenance=maintenance;
  byId('backup-last-success').textContent=date(value.last_success);byId('backup-next-run').textContent=value.config?.enabled?date(value.next_run):'Désactivée';byId('backup-archive-count').textContent=String((value.catalog||[]).length);
  const latest=(value.catalog||[]).find(archive=>archive.verified);const copy=latest?.secondary?.status;
  coverage.textContent=latest?'Dernière archive vérifiée selon le catalogue : données du serveur'+(latest.agent?' et archive associée des Projets':' ; aucune archive associée des Projets enregistrée')+'. '+({copied:'Copie secondaire vérifiée lors de sa création.',pending:'Copie secondaire en attente.',error:'Copie secondaire en échec.',disabled:'Aucune copie secondaire enregistrée.'}[copy]||'État de la copie secondaire inconnu.'):'Aucune archive vérifiée enregistrée dans le catalogue.';
  const points=value.recovery_window;
  const notices=[
   recoveryNotice('sauvegarde locale',points?.local,points?.limit_hours,'Lancez une sauvegarde.'),
   recoveryNotice('copie de secours',points?.secondary,points?.limit_hours,'Vérifiez la destination de secours.'),
  ].filter(Boolean);
  const recoveryMessage=notices.join(' ');
  if(recoveryWindow.textContent!==recoveryMessage)recoveryWindow.textContent=recoveryMessage;
  recoveryWindow.hidden=!recoveryMessage;
  const proof=value.last_restore_verification;evidence.textContent=!Object.hasOwn(value,'last_restore_verification')?'Le serveur ne fournit pas encore l’état des essais de restauration. Consultez le rapport de recette.':proof?.scope==='paired'&&proof.verified_at?'Dernier essai de restauration isolée du serveur et des Projets : '+date(proof.verified_at)+' · archive créée le '+date(proof.archive_created_at)+'. Les archives peuvent avoir changé depuis cet essai.':'Aucune preuve de restauration n’est enregistrée dans le catalogue. Une vérification d’archive ne remplace pas un essai de restauration.';
  catalogueWarning.textContent=value.reconcile_warning||'';catalogueWarning.hidden=!value.reconcile_warning;
  retentionWarning.textContent=value.retention_warning||'';retentionWarning.hidden=!value.retention_warning;
  const project=value.project_backup;projectBackup.textContent=!project||project.state==='unavailable'?'État de la sauvegarde autonome des Projets indisponible.':project.state==='none'?'Aucune sauvegarde autonome des Projets enregistrée.':'Sauvegarde autonome des Projets : '+date(project.created_at)+' · '+(project.status==='verification_failed'?'dernière vérification en échec':project.verified_at?'vérifiée le '+date(project.verified_at):'vérification non renseignée')+'.';
  if(!state.configDirty){const c=value.config||{};byId('backup-enabled').checked=!!c.enabled;byId('backup-time').value=c.time||'03:00';byId('backup-frequency').value=c.frequency||'daily';byId('backup-weekday').value=c.weekday??0;byId('backup-destination').value=c.destination||'';byId('backup-secondary').value=c.secondary_destination||'';for(const key of ['daily','weekly','monthly'])byId('backup-keep-'+key).value=c.retention?.[key]??({daily:7,weekly:4,monthly:6}[key]);frequencyChanged();}
  const secretStatus=byId('backup-secret-status');
  secretStatus.textContent=value.config?.secret_configured?'Phrase protégée sur ce serveur.':'Renseignez une phrase avant d’activer la programmation.';
  if(value.legacy_recovery_file_present)secretStatus.textContent+=' Un ancien fichier de récupération est présent. Vérifiez une restauration avec la phrase conservée dans votre coffre avant de retirer ce fichier.';
  if(value.last_error)status(feedback,value.last_error,true);else if(feedback.textContent==='Lecture des sauvegardes…')status(feedback,'Catalogue des sauvegardes chargé.');renderCatalog(value.catalog||[]);renderProgress();
  const restoredJob=maintenance.job?.id||maintenance.job?.finished||maintenance.state;
  if(['completed','recovered'].includes(maintenance.state)&&state.lastRestoredJob!==restoredJob){const [latest,defaults]=await Promise.all([api('/api/settings'),api('/api/defaults')]);applySettings(latest);showDefaults(defaults);state.lastRestoredJob=restoredJob;status(feedback,maintenance.message||'Données et réglages rechargés après restauration.');await remoteRefresh(true);}
 }catch(error){coverage.textContent='État de la dernière archive indisponible.';projectBackup.textContent='État de la sauvegarde autonome des Projets indisponible.';evidence.textContent='État de la preuve de restauration indisponible.';status(feedback,maintenanceError(error,'Impossible de lire l’état des sauvegardes. Actualisez la console.'),true);}finally{state.loading=false;}}
 const deviceTitle=node('div',null,'section-title');deviceTitle.append(node('h2','Appareils autorisés'),button('Actualiser',()=>loadDevices()));devicePanel.append(deviceTitle,node('p','Chaque appareil utilise son propre accès HTTPS et WireGuard. La suspension ou la révocation concerne cet appareil ; ses conversations et documents restent sur le serveur.','muted'));
 const deviceMessage=node('p','Lecture des appareils…','maintenance-feedback');deviceMessage.id='devices-feedback';deviceMessage.setAttribute('role','status');devicePanel.append(deviceMessage);
 const create=node('details',null,'console-add-client');create.id='devices-create';create.append(node('summary','＋ Ajouter un appareil'));const createForm=node('form',null,'topic-card');createForm.id='devices-create-form';
 const createFields=node('div',null,'fields');createFields.append(field('device-create-name','Nom de l’appareil','text','','Par exemple : Téléphone de Paul.'),field('device-create-owner','Propriétaire','text','','Nom facultatif pour retrouver les appareils d’une personne.'),select('device-create-platform','Application',[['android','Android · profil à importer'],['windows','Windows · code d’accès'],['windows-enrollment','Windows · code à usage unique']],'android'),select('device-create-kind','Type d’appareil',Object.entries(kinds).filter(([k])=>k!=='unknown'),'phone'));createForm.append(createFields);createFields.querySelectorAll('input').forEach(i=>{i.maxLength=80;});createFields.querySelector('#device-create-name').required=true;
 const createSubmit=node('button','Créer l’accès personnel','button primary');createSubmit.type='submit';createForm.append(createSubmit,node('p','Réservez chaque accès à un seul appareil et remettez-le uniquement à son destinataire.','muted'));create.append(createForm);devicePanel.append(create);
 byId('device-create-platform').onchange=()=>{byId('device-create-kind').value=byId('device-create-platform').value==='android'?'phone':'pc';};
 const activationDialog=node('dialog',null,'maintenance-dialog');
 activationDialog.setAttribute('aria-labelledby','device-enrollment-title');
 const activationTitle=node('h2','Activer le nouvel appareil');
 activationTitle.id='device-enrollment-title';
 const activationHelp=node('p','Remettez ce code au destinataire. Il devra le coller au premier lancement de Kiara. Le code est valable dix minutes et ne fonctionne qu’une fois. L’appareil apparaît après l’activation.','muted');
 const activationField=field('device-enrollment-code','Code à usage unique','text');
 const activationCode=activationField.querySelector('input');
 activationCode.readOnly=true;
 activationCode.autocomplete='off';
 const activationCopy=button('Copier le code',()=>copy(activationCode.value));
 activationDialog.append(activationTitle,activationHelp,activationField,row(activationCopy,button('Fermer',()=>activationDialog.close())));
 let activationTimer;
 activationDialog.addEventListener('close',()=>{clearTimeout(activationTimer);activationCode.value='';});
 devicePanel.append(activationDialog);
 createForm.onsubmit=e=>{
  e.preventDefault();
  if(!createForm.reportValidity())return;
  run(async()=>{
   const platform=byId('device-create-platform').value;
   const name=byId('device-create-name').value.trim(),owner=byId('device-create-owner').value.trim();
   const isEnrollment=platform==='windows-enrollment';
   const result=isEnrollment?await api('/api/remote/enrollment',{name,owner})
     :await api('/api/devices/create',{platform,name,owner,kind:byId('device-create-kind').value});
   byId('device-create-name').value='';byId('device-create-owner').value='';create.open=false;
   status(deviceMessage,result.message||'Appareil ajouté.');
   state.deviceFingerprint='';
   if(isEnrollment){
    activationCode.value=result.code;
    activationDialog.showModal();
    activationCode.focus();
    activationCode.select();
    activationTimer=setTimeout(()=>{
     activationDialog.close();
     status(deviceMessage,'Le code a expiré. Créez un nouveau code. Si l’appareil a déjà été activé, utilisez son code d’accès.');
    },result.expires_in*1000);
   }else toast(result.message||'Accès créé.');
  });
 };
 const filters=node('div',null,'fields device-filters');filters.append(field('device-search','Rechercher','search','','Nom ou propriétaire.'),select('device-filter-state','Autorisations',[['all','Tous'],['active','Autorisés'],['suspended','Suspendus'],['revoked','Révoqués'],['archived','Archivés']],'all'),select('device-filter-kind','Type',[['all','Tous les types'],...Object.entries(kinds)],'all'));devicePanel.append(filters);for(const input of filters.querySelectorAll('input,select'))input.addEventListener('input',()=>{state.deviceFingerprint='';renderDevices();});const deviceList=node('div');deviceList.id='devices-list';devicePanel.append(deviceList);
 function confirmations(client,action,text,runAction){const details=node('details',null,'client-revoke');details.append(node('summary',action),node('p',text,'muted'),button('Confirmer : '+action.toLowerCase(),()=>run(runAction),'stop'));return details;}
 function renderDevices(){
  const query=byId('device-search').value.trim().toLocaleLowerCase('fr-FR'),filter=byId('device-filter-state').value,kind=byId('device-filter-kind').value,all=filter==='archived'?(state.devices?.archived_clients||[]).map(c=>({...c,_archived:true})):(state.devices?.devices||state.devices?.clients||[]);
  const rows=all.filter(c=>(!query||(c.name+' '+(c.device_owner||'')).toLocaleLowerCase('fr-FR').includes(query))&&(kind==='all'||(c.device_kind||'unknown')===kind)&&(filter==='all'||filter==='archived'||filter==='revoked'&&c.revoked||filter==='suspended'&&!c.revoked&&c.suspended||filter==='active'&&!c.revoked&&!c.suspended));
  const fingerprint=JSON.stringify(rows);if(fingerprint===state.deviceFingerprint)return;state.deviceFingerprint=fingerprint;deviceList.replaceChildren();if(!rows.length){deviceList.append(node('p',all.length?'Aucun appareil ne correspond aux filtres.':'Aucun appareil enregistré. Ajoutez votre premier appareil.','network-help'));return;}
  for(const client of rows){const card=node('article',null,'client-card device-card');card.dataset.deviceId=client.id;const header=node('div',null,'client-heading'),expired=client.expires_epoch&&client.expires_epoch*1000<=Date.now(),label=client._archived?'Archivé':client.revoked?'Révoqué':client.suspended?'Suspendu':expired?'Expiré':'Autorisé';header.append(node('h3',client.name),node('span',label,'client-badge'+(label==='Autorisé'?'':' warning')));card.append(header,node('p',(kinds[client.device_kind]||kinds.unknown)+' · '+(client.device_owner||'Propriétaire non renseigné'),'muted'));
   const info=node('dl',null,'maintenance-counts');for(const [term,value]of [['Dernière activité',date(client.last_activity_epoch)],['Transport déclaré',({https:'HTTPS',wireguard:'WireGuard',unknown:'Non renseigné',lan:'Réseau local'}[client.last_transport]||client.last_transport||'Non renseigné')],['Version déclarée par le client',client.reported_version||'Non renseignée'],['Type déclaré par le client',kinds[client.reported_kind]||'Non renseigné'],['Version renseignée par l’administrateur',client.device_version||'Non renseignée'],['Validité',client.expires_epoch?date(client.expires_epoch):'Sans expiration']]){const item=node('div');item.append(node('dt',term),node('dd',value));info.append(item);}card.append(info);if(client.last_activity_epoch)card.append(node('p','La dernière activité indique une requête authentifiée ; elle ne prouve pas que l’appareil est actuellement connecté.','muted'));
   card.append(clientStorageInfo(client.storage));
   if(client._archived){card.append(node('p','Fiche archivée. Les conversations et documents restent conservés sous cet ancien accès.','muted'));deviceList.append(card);continue;}
   const editor=node('details',null,'client-policy');editor.append(node('summary','Nom, propriétaire et type'));const form=node('form',null,'device-edit-form'),fields=node('div',null,'fields');for(const [suffix,text,value]of [['name','Nom',client.name],['owner','Propriétaire',client.device_owner||''],['version','Version renseignée',client.device_version||'']]){fields.append(field('device-'+suffix+'-'+client.id,text,'text',value));fields.lastChild.querySelector('input').maxLength=suffix==='version'?48:80;}fields.append(select('device-kind-'+client.id,'Type',Object.entries(kinds),client.device_kind||'unknown'));fields.querySelector('input').required=true;form.append(fields);const save=node('button','Enregistrer les informations','button secondary');save.type='submit';form.append(save);form.onsubmit=e=>{e.preventDefault();if(!form.reportValidity())return;run(async()=>{await api('/api/devices/configure',{id:client.id,name:byId('device-name-'+client.id).value.trim(),owner:byId('device-owner-'+client.id).value.trim(),version:byId('device-version-'+client.id).value.trim(),kind:byId('device-kind-'+client.id).value});state.deviceFingerprint='';toast('Informations de l’appareil enregistrées.');});};editor.append(form);card.append(editor);
   if(!client.revoked){const actions=node('div',null,'key-row');if(client.has_android_profile){const profile=button(client.suspended?'Profil Android suspendu':'Télécharger le profil Android',()=>run(()=>downloadProfile(client)),'primary');profile.dataset.action='profile';profile.dataset.unavailable=String(!!client.suspended);profile.disabled=!!client.suspended;actions.append(profile);}else if(!client.hermes_pending){card.append(desktopAccessControls(client.id,'devices'));}const suspend=button(client.suspended?'Réactiver':'Suspendre',()=>run(async()=>{await api('/api/remote/policy',{id:client.id,suspended:!client.suspended});state.deviceFingerprint='';toast(client.suspended?(expired?'Suspension levée ; date d’expiration conservée.':'Appareil réactivé.'):'Appareil suspendu.');}));suspend.dataset.action='suspend';actions.append(suspend);card.append(actions);
    const validity=node('details',null,'client-policy');validity.append(node('summary','Date d’expiration'));const validityForm=node('form');validityForm.append(field('device-validity-'+client.id,'Nouvelle validité en jours','number','','0 = sans expiration. La durée commence au moment de l’enregistrement.'));const validityInput=validityForm.querySelector('input');validityInput.min=0;validityInput.max=3650;validityInput.required=true;const validitySave=node('button','Enregistrer la validité','button secondary');validitySave.type='submit';validityForm.append(validitySave);validityForm.onsubmit=e=>{e.preventDefault();if(!validityForm.reportValidity())return;run(async()=>{await api('/api/remote/policy',{id:client.id,suspended:!!client.suspended,days:Number(validityInput.value)});state.deviceFingerprint='';toast('Validité de l’appareil enregistrée.');});};validity.append(validityForm);card.append(validity);
    const replace=node('details',null,'client-policy');replace.append(node('summary','Remplacer l’appareil'));replace.append(node('p','L’ancien accès est révoqué. Un nouvel accès et un espace personnel distinct sont créés ; les données de l’ancien appareil restent sur le serveur.','muted'));const replacementPlatform=select('device-replace-platform-'+client.id,'Nouvelle application',[['android','Android'],['windows','Windows']],client.has_android_profile?'android':'windows');replace.append(replacementPlatform,button('Confirmer le remplacement',()=>run(async()=>{const platform=byId('device-replace-platform-'+client.id).value;const result=await api('/api/devices/replace',{id:client.id,platform,name:client.name,owner:client.device_owner||'',kind:platform==='windows'?'pc':['phone','tablet'].includes(client.device_kind)?client.device_kind:'phone'});state.deviceFingerprint='';toast(result.message||'Appareil remplacé.');}),'stop'));card.append(replace);
    card.append(confirmations(client,'Révoquer définitivement','Cet accès HTTPS et WireGuard ne pourra plus se connecter. Les conversations et documents sont conservés sur le serveur. Les copies déjà enregistrées sur l’appareil restent accessibles hors ligne.',async()=>{await api('/api/remote/revoke',{id:client.id});state.deviceFingerprint='';toast('Accès de l’appareil révoqué.');}));
   }
   card.append(confirmations(client,'Archiver l’appareil','L’accès est révoqué et retiré de la liste des appareils. Ses conversations et documents sont conservés sur le serveur.',async()=>{await api('/api/remote/delete',{id:client.id});state.deviceFingerprint='';toast('Appareil archivé ; données conservées.');}));deviceList.append(card);
  }
 }
 async function loadDevices(force=false){if(state.deviceLoading||(!force&&document.activeElement?.closest('.device-edit-form')))return;state.deviceLoading=true;try{state.devices=await api('/api/devices');if(deviceMessage.textContent==='Lecture des appareils…')status(deviceMessage,'Un accès personnel par appareil.');renderDevices();renderProgress();}catch(error){status(deviceMessage,maintenanceError(error,'Impossible de charger les appareils. Actualisez la console.'),true);}finally{state.deviceLoading=false;}}
 deviceTab.onkeydown=e=>{if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;e.preventDefault();const tabs=[...document.querySelectorAll('.tab')],next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(tabs.indexOf(deviceTab)+(e.key==='ArrowDown'?1:-1)+tabs.length)%tabs.length;openTopic(tabs[next].dataset.tab);tabs[next].focus();};
 document.addEventListener('visibilitychange',()=>{if(!document.hidden){loadBackups();if(location.hash==='#devices')loadDevices();}});window.addEventListener('hashchange',()=>{if(location.hash==='#backup')loadBackups();if(location.hash==='#devices')loadDevices();});
 openTopic(location.hash.slice(1));loadBackups();loadDevices();setInterval(()=>{if(document.hidden)return;if(location.hash==='#backup'||state.backup?.job?.state==='running'||state.maintenance?.active)loadBackups();if(location.hash==='#devices'&&!state.busy)loadDevices();},2500);
})();
