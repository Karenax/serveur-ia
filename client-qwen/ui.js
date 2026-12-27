/* Presentation layer: progressive disclosure around the existing, authenticated actions. */
'use strict';
const uiCompactChat=document.body.dataset.kiaraUnifiedNavigation==='true' && document.body.dataset.kiaraSettingsPanel!=='true';
const uiDesktopWindow=config.desktop_window===true&&window.parent!==window;
if(uiDesktopWindow)document.addEventListener('pointerdown',()=>{
  window.parent.postMessage({type:'kiara:window-focus'},window.location.origin);
});
/* Trois vues persistantes dans la barre du haut, pour la conversation personnelle. */
const uiViewTabs=$('workspace-view-tabs');
const uiTabsEnabled=platformCapabilities.platform!=='android'&&document.body.dataset.kiaraSettingsPanel!=='true'&&uiCompactChat;
let uiImagesServerAvailable=window.kiaraConversationImagesAvailable===true;
function uiCurrentConversationRecord(){
  try{return typeof library!=='undefined'&&typeof currentId!=='undefined'?library.find(c=>c.id===currentId)||null:null}catch{return null}
}
function uiImagesBlocked(){
  const current=uiCurrentConversationRecord();
  return document.body.dataset.projectConversation==='true'||Boolean(current?.project_id)||Boolean(current?.document_id);
}
function uiSyncWorkspaceTabs(name=typeof historyView==='string'?historyView:'chat'){
  if(!uiTabsEnabled||!uiViewTabs)return;
  const personal=['chat','corrector','images','images-edit'].includes(name);
  uiViewTabs.hidden=!personal;
  document.body.classList.toggle('workspace-tabs-visible',personal);
  if(!personal)return;
  for(const imageTab of uiViewTabs.querySelectorAll('[data-view-tab="images"],[data-view-tab="images-edit"]')){
    const blocked=uiImagesBlocked();
    imageTab.disabled=!uiImagesServerAvailable||blocked;
    imageTab.title=!uiImagesServerAvailable?'La création d’images n’est pas proposée par ce serveur.':blocked?'Choisissez une conversation personnelle pour modifier une image.':'';
    if(!imageTab.disabled)imageTab.removeAttribute('aria-disabled');else imageTab.setAttribute('aria-disabled','true');
  }
  for(const button of uiViewTabs.querySelectorAll('[data-view-tab]')){
    const selected=button.dataset.viewTab===name;
    button.classList.toggle('active',selected);
    button.removeAttribute('aria-selected');
    if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');
  }
}
if(uiTabsEnabled&&uiViewTabs){
  document.body.classList.add('workspace-tabs-enabled');
  uiViewTabs.hidden=false;
  for(const button of uiViewTabs.querySelectorAll('[data-view-tab]'))button.onclick=()=>{if(['images','images-edit'].includes(button.dataset.viewTab)&&uiImagesBlocked())return;showView(button.dataset.viewTab);};
  onViewChange({after(name){uiSyncWorkspaceTabs(name);}});
  document.addEventListener('kiara:images-availability',event=>{uiImagesServerAvailable=event.detail?.available===true;uiSyncWorkspaceTabs();});
  new MutationObserver(()=>uiSyncWorkspaceTabs()).observe(document.body,{attributes:true,attributeFilter:['data-project-conversation']});
  uiSyncWorkspaceTabs();
}
function uiLoadedModel(name,code=''){
  const label=$('loaded-model');
  const text=name?'Modèle : '+name:['model_unloaded','no_models'].includes(code)?'Aucun modèle disponible':'Modèle : connexion requise';if(label.textContent!==text)label.textContent=text;
  label.title=label.textContent;
}
// Les tracés sont partagés avec WorkspaceShell.tsx (Glyph, stroke-width 1.7, 18px).
const uiPaths={notifications:'M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4',chat:'M3 4h18v12H8l-5 4V4',projects:'M3 6V4h7l2 3h9v13H3z',settings:'M4 6h16M4 12h16M4 18h16|<circle cx="8" cy="6" r="2" fill="currentColor"/>|<circle cx="16" cy="12" r="2" fill="currentColor"/>|<circle cx="10" cy="18" r="2" fill="currentColor"/>',new:'M15 4l5 5M4 20l4-1L21 6l-3-3L5 16l-1 4',sidebar:'M3 4h18v16H3V4m5 0v16',project:'M3 6V4h7l2 3h9v13H3z',writing:'M4 20l4-1L21 6l-3-3L5 16l-1 4',code:'M8 6l-6 6 6 6m8-12 6 6-6 6m-3-14-2 16',analysis:'M4 20h16M7 16v-5m5 5V4m5 12V8',research:'M15 15l6 6M17 9a8 8 0 1 1-16 0 8 8 0 0 1 16 0',general:'M12 3v18M3 12h18M5.6 5.6l12.8 12.8m0-12.8L5.6 18.4',appearance:'M12 3a9 9 0 1 0 9 9c0-1.1-.9-2-2-2h-1.5a2.5 2.5 0 0 1-2.5-2.5v-1A3 3 0 0 0 12 3z|<circle cx="7.8" cy="10.4" r="1.2" fill="currentColor" stroke="none"/>|<circle cx="12" cy="7.5" r="1.2" fill="currentColor" stroke="none"/>|<circle cx="16.2" cy="10.4" r="1.2" fill="currentColor" stroke="none"/>'};
function uiIcon(name){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');svg.setAttribute('aria-hidden','true');svg.classList.add('icon');for(const shape of (uiPaths[name]||uiPaths.general).split('|')){if(shape.startsWith('<')){svg.insertAdjacentHTML('beforeend',shape);continue;}const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',shape);svg.append(path);}return svg;}
const uiNavTitles={notifications:'Notifications',chat:'Conversations',projects:'Projets',settings:'Réglages',appearance:'Apparence'};
const uiNavigationLabels=new WeakMap();
uiNavTitles.assistant='Mémoire et rappels';uiPaths.assistant='M4 4h7v16H4V4m9 0h7v16h-7V4M7 8h1m8 0h1M7 12h1m8 0h1';
async function uiOpenProjectWorkspace(path){
  if(busy)throw new Error('Attendez la fin de la réponse.');
  if(ws.projectDirty)throw new Error('Enregistrez les consignes du projet avant de continuer.');
  window.uiCheckPendingEdits?.();
  await wsFlush();save();await flushHistory();
  if(platformCapabilities.platform==='windows'||platformCapabilities.platform==='web')await uiPersistPreferences();
  if(platformCapabilities.platform==='web'){
    await window.voiceFinishForClose?.();
    window.location.assign(config.web_prefix+(path||'/app'));
    return;
  }
  let result;
  try{result=await api('/client/project-session',{});}
  catch(failure){failure.projectSessionUnavailable=true;throw failure;}
  await window.voiceFinishForClose?.();
  if(uiDesktopWindow){
    window.parent.postMessage({type:'kiara:workspace-open',path:path||result.url},window.location.origin);
    return;
  }
  window.location.assign(path||result.url);
}
const uiNativeSettings=document.body.dataset.kiaraNativeSettings==='true';
function uiNeedsDeviceRecovery(){
  return !historyReady||historyBlocked||uiLastConnection.connection_required||(!connected&&!!uiLastConnection.checked_at);
}
async function uiOpenDeviceRecovery(section='connexion',prepared=false){
  if(!prepared){
    if(busy)throw new Error('Attendez la fin de la réponse.');
    if(ws.projectDirty)throw new Error('Enregistrez les consignes du projet avant de continuer.');
    window.uiCheckPendingEdits?.();
    if(ws.dirty)await wsKeepDraft();
    uiComposerSync();
    if(uiDraftDirty||uiPreferencesPending||typeof correctorDirty!=='undefined'&&correctorDirty)await uiPersistPreferences();
    if(historyReady&&!historyBlocked){save();await flushHistory();}
  }
  const session=await api('/client/device-session',{});
  await window.voiceFinishForClose?.();
  // Le Bureau Linux sert le panneau local complet ; la rubrique est un fragment.
  const destination=session.url==='/device-settings'
    ? session.url+'#reglages-'+encodeURIComponent(section)
    : session.url+'?section='+encodeURIComponent(section);
  window.location.assign(destination);
}
function uiOpenWorkspaceSetting(event, setting) {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
      document.body.dataset.kiaraUnifiedNavigation !== 'true') return;
  event.preventDefault();
  return wsTry(async()=>{
    const local=uiNativeSettings&&['vocal','dictee','connexion','mises-a-jour','api-locale'].includes(setting);
    if(local&&uiNeedsDeviceRecovery()){await uiOpenDeviceRecovery(setting);return;}
    try{await uiOpenProjectWorkspace('/app/settings?settings='+encodeURIComponent(setting));}
    catch(failure){
      if(!local||!failure.projectSessionUnavailable)throw failure;
      await uiOpenDeviceRecovery(setting,true);
    }
  });
}
if(platformCapabilities.platform!=='android'){
  const openPortfolio=$('ws-open-portfolio');
  openPortfolio.onclick=()=>wsTry(()=>uiOpenProjectWorkspace());
  const projectButton=document.querySelector('[data-view-button="projects"]');
  const unifiedNavigation = document.body.dataset.kiaraUnifiedNavigation === 'true';
  const settingsButton = document.querySelector('[data-view-button="settings"]');
  const openLocalSettings = settingsButton.onclick;
  settingsButton.onclick = () => unifiedNavigation ? wsTry(async()=>{
    if(uiNativeSettings&&uiNeedsDeviceRecovery()){
      await uiOpenDeviceRecovery();
      return;
    }
    try { await uiOpenProjectWorkspace('/app/settings'); }
    catch (failure) {
      if(uiNativeSettings){
        if(!failure.projectSessionUnavailable)throw failure;
        await uiOpenDeviceRecovery('connexion',true);
        return;
      }
      if(platformCapabilities.platform!=='windows')throw failure;
      openLocalSettings();
      error(failure);
    }
  }) : openLocalSettings();
  const openLocalProjects = projectButton.onclick;
  projectButton.onclick = () => {
    if(unifiedNavigation || (ws.data?.project_catalogue?.interface==='projects-v1' && ws.data.project_catalogue.state==='ready')) {
      return wsTry(()=>uiOpenProjectWorkspace('/app/projets'));
    }
    return openLocalProjects();
  };
  const destinations={
    home:['/app/','M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z'],
    notes:['/app/notes','M6 3h12v18H6zM9 8h6M9 12h6M9 16h4'],
    mail:['/app/mail','M3 5h18v14H3zM3 5l9 7 9-7'],
    meetings:['/app/meetings','M4 10v4M8 5v14M12 8v8M16 3v18M20 9v6'],
    activity:['/app/activite','M3 12h4l3-6 4 12 3-6h4'],
  };
  for(const button of document.querySelectorAll('[data-workspace-link]')){
    const name=button.dataset.workspaceLink,[path,icon]=destinations[name];
    uiPaths[name]=icon;
    const label=button.textContent;
    button.title=label;
    button.replaceChildren(uiIcon(name),wsElement('span',label,'nav-text'));
    button.onclick=()=>wsTry(()=>uiOpenProjectWorkspace(path));
  }
  const history=document.querySelector('.conversation-history-menu');
  if(history){
    const summary=history.querySelector('summary');
    history.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&history.open){event.preventDefault();event.stopPropagation();history.open=false;summary.focus();}
    });
    history.addEventListener('click',event=>{
      if(event.target.closest('.conversation-item')){history.open=false;summary.focus();}
    });
  }
  const drawProjects=wsDrawProjects;
  wsDrawProjects=function(){
    drawProjects();
    const catalogue=ws.data?.project_catalogue;
    openPortfolio.hidden=catalogue?.interface==='projects-v1'&&catalogue.state==='ready';
  };
}
if (platformCapabilities.platform !== 'windows' && location.hash === '#notifications') {
  void clientReady.then(() => showView('notifications'));
}
if (platformCapabilities.platform === 'windows' || platformCapabilities.platform === 'web') {
  const openChatDestination = () => {
    if (location.hash === '#notifications') {
      showView('notifications');
      return;
    }

  };
  window.addEventListener('hashchange', openChatDestination);
  void clientReady.then(openChatDestination);
}
function uiDecorateNavigation(){for(const button of document.querySelectorAll('[data-view-button]')){button.removeAttribute('aria-selected');if(button.classList.contains('active'))button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');}for(const b of document.querySelectorAll('.nav-button')){const name=b.dataset.viewButton;if(!uiNavTitles[name])continue;const unchangedSignature=JSON.stringify([name,uiNavTitles[name],b.dataset.unreadCount||0,b.dataset.unread==='true'||b.textContent.includes('résultats disponibles')]);if(uiNavigationLabels.get(b)===unchangedSignature&&b.querySelector('.nav-text'))continue;uiNavigationLabels.set(b,unchangedSignature);if(name==='notifications'){const count=Number(b.dataset.unreadCount||0);b.replaceChildren(uiIcon(name),wsElement('span',uiNavTitles[name],'nav-text'));if(count)b.append(wsElement('span',String(count),'fred-nav-count'));b.title='Notifications'+(count?' · '+count+' non lues':'');continue;}b.replaceChildren(uiIcon(name),wsElement('span',uiNavTitles[name],'nav-text'));b.title=uiNavTitles[name];}}
$('new').prepend(uiIcon('new'));$('ui-sidebar-toggle').append(uiIcon('sidebar'));
const settingsFooter=document.querySelector('.sidebar-settings');
const settingsToggle=document.querySelector('[data-view-button="settings"]');
if(!settingsFooter.contains(settingsToggle))settingsFooter.append(settingsToggle);
$('workspace-heading').after($('undo-delete'));
const historyTools=document.querySelector('.sidebar .sidebar-tools');
if(historyTools)document.querySelector('[data-view="access"] .settings-card:last-child').append(historyTools);
wsSettingsNav.classList.add('settings-subnav');
const uiSidebar=document.querySelector('.sidebar'),uiMain=document.querySelector('.workspace');
uiMain.id='fred-main';uiMain.setAttribute('role','main');uiMain.setAttribute('aria-labelledby','workspace-heading');uiMain.tabIndex=-1;$('messages').setAttribute('role','region');
const uiSkip=wsElement('a','Aller au contenu','skip-link');uiSkip.href='#fred-main';document.body.prepend(uiSkip);uiSkip.onclick=()=>{uiCloseSidebar(false);uiMain.focus();};
const uiSidebarClose=wsElement('button','Fermer la navigation','sidebar-close secondary');uiSidebarClose.type='button';uiSidebarClose.id='ui-sidebar-close';uiSidebar.prepend(uiSidebarClose);
function uiSidebarModal(){return matchMedia('(max-width:850px)').matches&&document.body.classList.contains('sidebar-open');}
function uiSyncSidebar(){const mobile=matchMedia('(max-width:850px)').matches,open=uiSidebarModal();uiSidebar.inert=mobile&&!open;uiMain.inert=open;uiSidebar.setAttribute('aria-modal',String(open));if(open)uiSidebar.setAttribute('role','dialog');else{uiSidebar.removeAttribute('role');uiSidebar.removeAttribute('aria-modal');}$('ui-sidebar-toggle').setAttribute('aria-expanded',String(mobile?open:!document.body.classList.contains('sidebar-collapsed')));}
function uiCloseSidebar(restoreFocus=true){const wasOpen=uiSidebarModal();document.body.classList.remove('sidebar-open');uiSyncSidebar();if(wasOpen&&restoreFocus)$('ui-sidebar-toggle').focus();}
function uiPersistSidebarState(){try{localStorage.setItem('fred-sidebar-collapsed',String(document.body.classList.contains('sidebar-collapsed')));}catch{}}
try{if(localStorage.getItem('fred-sidebar-collapsed')==='true')document.body.classList.add('sidebar-collapsed');}catch{}
function uiToggleSidebar(){if(uiDesktopWindow&&!matchMedia('(max-width:850px)').matches)return;if(uiSidebarModal()){uiCloseSidebar();return;}document.body.classList.toggle(matchMedia('(max-width:850px)').matches?'sidebar-open':'sidebar-collapsed');uiPersistSidebarState();uiSyncSidebar();if(uiSidebarModal())uiSidebarClose.focus();}
uiSidebar.addEventListener('keydown',e=>{if(e.key!=='Tab'||!uiSidebarModal())return;const items=[...uiSidebar.querySelectorAll('button,input,select,summary,a[href],[tabindex="0"]')].filter(n=>!n.disabled&&n.getClientRects().length),first=items[0],last=items.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}});
uiSidebarClose.onclick=()=>uiCloseSidebar();$('ui-sidebar-toggle').onclick=uiToggleSidebar;document.querySelector('.sidebar-backdrop').onclick=()=>uiCloseSidebar();matchMedia('(max-width:850px)').addEventListener('change',()=>{const hiddenFocus=uiSidebar.contains(document.activeElement);document.body.classList.remove('sidebar-open');uiSyncSidebar();if(hiddenFocus&&uiSidebar.inert)$('ui-sidebar-toggle').focus();});uiSyncSidebar();
const uiAppearancePane=platformCapabilities.platform==='android'?null:document.querySelector('[data-view="appearance"]');
if(platformCapabilities.platform==='android')document.querySelector('[data-view-button="appearance"]')?.remove();
const uiThemeCard=wsElement('div',undefined,'settings-card appearance-card');
if(uiAppearancePane)uiAppearancePane.append(uiThemeCard);else document.querySelector('[data-view="access"]').prepend(uiThemeCard);
if(platformCapabilities.platform==='android')uiThemeCard.append(wsElement('h3','Apparence'));
const uiControlsGrid=wsElement('div',undefined,'appearance-controls');uiThemeCard.append(uiControlsGrid);
const uiThemeRow=wsElement('div',undefined,'theme-row');const uiThemeLabel=wsElement('label','Thème de l’interface');uiThemeLabel.htmlFor='ui-theme';const uiThemeSelect=wsElement('select');uiThemeSelect.id='ui-theme';uiThemeSelect.append(new Option('Clair','light'),new Option('Sombre','dark'),new Option('Comme Windows','system'));uiThemeRow.append(uiThemeLabel,uiThemeSelect);uiControlsGrid.append(uiThemeRow);
if(platformCapabilities.platform==='web') uiThemeSelect.options[2].textContent='Comme le système';
function uiStoredPreference(key){try{return localStorage.getItem(key);}catch{return null;}}
const uiLocalTheme=uiStoredPreference('fred-theme')||uiStoredPreference('agent-ui-theme');
let uiTheme=['light','dark','system'].includes(uiLocalTheme)?uiLocalTheme:'light';
function uiSetTheme(value){if(!['light','dark','system'].includes(value))return;uiTheme=value;uiThemeSelect.value=value;document.documentElement.dataset.theme=value==='system'?(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light'):value;try{localStorage.setItem('fred-theme',value);}catch{}uiRefreshAppearance();}

const uiFonts={system:{label:'Moderne · Segoe UI',css:"'Segoe UI',system-ui,sans-serif"},humanist:{label:'Classique · Arial',css:'Arial,Helvetica,sans-serif'},serif:{label:'Lecture · Georgia',css:'Georgia,Cambria,serif'},mono:{label:'Technique · Consolas',css:"Consolas,'Cascadia Code',monospace"}};
const uiReadingSizes={compact:{label:'Compact · 14 px',css:'14px'},standard:{label:'Standard · 15 px',css:'15px'},large:{label:'Grand · 17 px',css:'17px'},extra:{label:'Très grand · 19 px',css:'19px'}};
/* Couleurs et police passent par des variables CSS posées sur :root par type
   d’élément (rôle), jamais par sélecteur : un réglage s’applique à toute une
   catégorie. On écrit dans un <style> nonce ; un style inline serait refusé
   par la CSP. */
function uiCustomStyleElement(){let el=document.getElementById('kiara-custom-vars');if(!el){el=document.createElement('style');el.id='kiara-custom-vars';el.nonce=document.querySelector('script[nonce]')?.nonce||'';document.head.append(el);}return el;}
const uiReadingState={font:'system',size:'standard'};
let uiAppearancePalettes={light:{},dark:{}};
let uiAppearanceColors={};
function uiRenderCustomVars(){
  const font=uiFonts[uiReadingState.font].css,size=uiReadingSizes[uiReadingState.size].css;
  const pairs=[...Object.entries(uiAppearanceColors).map(([k,v])=>k+':'+v),'--app-font:'+font,'--app-size:'+size,'--reading-font:'+font,'--reading-size:'+size];
  for(const [role,variable] of [['--green','--chat-accent'],['--raised','--project-reply-card']]){
    if(uiAppearanceColors[role])pairs.push(variable+':'+uiAppearanceColors[role]);
  }
  uiCustomStyleElement().textContent=`:root:root{${pairs.join(';')}}\n.appearance-wheel{background-image:conic-gradient(from -90deg,${uiColorStops})}`;
}
const uiColorRoles=[
  {group:'Fonds',items:[['--bg','Fond de l’application'],['--sidebar','Menu latéral'],['--panel','Panneaux et cartes'],['--raised','Éléments surélevés'],['--hover','Survol dans le menu']]},
  {group:'Textes',items:[['--text','Texte principal'],['--muted','Texte secondaire']]},
  {group:'Accent',items:[['--green','Boutons, liens et focus'],['--green-tint','Fond des éléments actifs'],['--selection','Texte sélectionné']]},
  {group:'Bordures et états',items:[['--line','Bordures et séparateurs'],['--danger','Erreurs et actions dangereuses'],['--gold','Avertissements'],['--scrollbar','Barres de défilement']]}
];
const uiColorKeys=uiColorRoles.flatMap(group=>group.items.map(([key])=>key));
const uiColorStops=uiColorKeys.flatMap((key,index)=>{
  const start=index*360/uiColorKeys.length,end=(index+1)*360/uiColorKeys.length;
  return [`var(${key}) ${start}deg ${end-.6}deg`,`var(--line) ${end-.6}deg ${end}deg`];
}).join(',');
const uiAppearanceStorageKey='kiara-appearance-colors';
const uiColorInputs={};
const uiAppearanceStatus=wsElement('small');uiAppearanceStatus.id='ui-appearance-status';uiAppearanceStatus.setAttribute('role','status');
function uiColorToHex(value){
  value=value.trim().toLowerCase();
  if(/^#[0-9a-f]{3,4}$/.test(value))return '#'+[...value.slice(1,4)].map(c=>c+c).join('');
  if(/^#[0-9a-f]{6}([0-9a-f]{2})?$/.test(value))return value.slice(0,7);
  const rgb=/^rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)/.exec(value);
  return rgb?'#'+rgb.slice(1,4).map(n=>Number(n).toString(16).padStart(2,'0')).join(''):null;
}
function uiCleanColors(colors){
  return Object.fromEntries(uiColorKeys.flatMap(key=>{
    const value=colors?.[key];
    return typeof value==='string'&&/^#[0-9a-f]{6}$/i.test(value)?[[key,value.toLowerCase()]]:[];
  }));
}
function uiActivePalette(){return document.documentElement.dataset.theme==='dark'?'dark':'light';}
function uiPaletteLabel(){return uiActivePalette()==='dark'?'sombre':'clair';}
function uiLoadAppearancePalettes(value,mode=uiActivePalette()){
  uiAppearancePalettes={light:{},dark:{}};
  if(value && (Object.hasOwn(value,'light') || Object.hasOwn(value,'dark'))){
    uiAppearancePalettes={light:uiCleanColors(value.light),dark:uiCleanColors(value.dark)};
  }else{
    uiAppearancePalettes[mode]=uiCleanColors(value);
  }
  uiRefreshAppearance();
}
function uiStoreAppearance(){
  try{localStorage.setItem(uiAppearanceStorageKey,JSON.stringify(uiAppearancePalettes));}catch{}
}
function uiRefreshAppearance(){
  uiAppearanceColors=uiAppearancePalettes[uiActivePalette()];
  uiRenderCustomVars();
  uiPaletteMode.textContent='Couleurs du mode '+uiPaletteLabel();
  for(const key of uiColorKeys){
    const input=uiColorInputs[key];
    if(input)input.value=uiAppearanceColors[key]||uiColorToHex(getComputedStyle(document.documentElement).getPropertyValue(key))||'#888888';
  }
}
function uiSetColor(key,value){
  if(!uiColorKeys.includes(key)||!/^#[0-9a-f]{6}$/i.test(value))return;
  const mode=uiActivePalette();
  uiAppearancePalettes={...uiAppearancePalettes,[mode]:{...uiAppearancePalettes[mode],[key]:value.toLowerCase()}};
  uiRefreshAppearance();
  uiStoreAppearance();
  uiAppearanceStatus.textContent='Couleur appliquée au mode '+uiPaletteLabel()+'.';
  uiPersistPreferences().catch(e=>{uiAppearanceStatus.textContent='Enregistrement à réessayer.';error(e);});
}
const uiPaletteMode=wsElement('h3');
const uiColorReset=wsElement('button','Rétablir les couleurs par défaut','secondary');
uiColorReset.type='button';uiColorReset.id='ui-color-reset';
uiColorReset.onclick=()=>{
  const mode=uiActivePalette();
  uiAppearancePalettes={...uiAppearancePalettes,[mode]:{}};
  uiRefreshAppearance();
  uiStoreAppearance();
  uiAppearanceStatus.textContent='Couleurs par défaut rétablies pour le mode '+uiPaletteLabel()+'.';
  uiPersistPreferences().catch(e=>{uiAppearanceStatus.textContent='Enregistrement à réessayer.';error(e);});
};
const uiColorActions=wsElement('div',undefined,'appearance-palette-actions');
uiColorActions.append(uiPaletteMode,uiColorReset,uiAppearanceStatus);
const uiAppearanceLayout=wsElement('div',undefined,'appearance-layout');
const uiAppearanceVisual=wsElement('div',undefined,'appearance-visual');
const uiWheel=wsElement('div',undefined,'appearance-wheel');uiWheel.id='ui-appearance-wheel';
uiWheel.setAttribute('aria-hidden','true');uiWheel.append(wsElement('span','Aa','appearance-wheel-center'));
const uiPreview=wsElement('div',undefined,'appearance-preview');uiPreview.setAttribute('aria-hidden','true');
const uiPreviewMenu=wsElement('div',undefined,'appearance-preview-menu');
const uiPreviewBody=wsElement('div',undefined,'appearance-preview-body');
uiPreviewMenu.append(wsElement('span','Projets','appearance-preview-item active'),
  wsElement('span','Réglages','appearance-preview-item'));
const uiPreviewSurface=wsElement('div',undefined,'appearance-preview-surface');
uiPreviewSurface.append(wsElement('span','Réunion d’équipe'),wsElement('small','Jeudi, 14 h'));
uiPreviewBody.append(wsElement('p','Projet en cours','appearance-preview-title'),
  uiPreviewSurface,
  wsElement('span','Ouvrir','appearance-preview-button'));
uiPreview.append(uiPreviewMenu,uiPreviewBody);
uiAppearanceVisual.append(uiWheel,uiPreview);
const uiColorGroups=wsElement('div',undefined,'appearance-color-groups');
const uiPaletteDetails=wsElement('details',undefined,'appearance-palette-details');
uiPaletteDetails.append(wsElement('summary','Personnaliser les couleurs'),uiColorActions,uiColorGroups);
uiAppearanceLayout.append(uiAppearanceVisual,uiPaletteDetails);
uiThemeCard.append(uiAppearanceLayout);
function uiReadingSetting(id,label,options){const row=wsElement('div',undefined,'theme-row'),l=wsElement('label',label),select=wsElement('select');l.htmlFor=id;select.id=id;for(const [key,value] of Object.entries(options))select.append(new Option(value.label,key));row.append(l,select);uiControlsGrid.append(row);return select;}
const uiFontSelect=uiReadingSetting('ui-font','Police de l’application',uiFonts),uiSizeSelect=uiReadingSetting('ui-text-size','Taille du texte',uiReadingSizes);
const uiReadingStatus=wsElement('small');uiReadingStatus.id='ui-reading-status';uiReadingStatus.setAttribute('role','status');uiControlsGrid.append(uiReadingStatus);
for(const group of uiColorRoles){
  const block=wsElement('div',undefined,'color-group');block.append(wsElement('h4',group.group));
  const grid=wsElement('div',undefined,'color-grid');
  for(const [key,label] of group.items){
    const row=wsElement('label',undefined,'color-row');
    const input=document.createElement('input');input.type='color';input.id='ui-color-'+key.slice(2);input.setAttribute('aria-label',label);
    input.addEventListener('input',()=>uiSetColor(key,input.value));
    row.append(input,wsElement('span',label));grid.append(row);uiColorInputs[key]=input;
  }
  block.append(grid);uiColorGroups.append(block);
}
function uiSetReading(font,size){font=Object.hasOwn(uiFonts,font)?font:'system';size=Object.hasOwn(uiReadingSizes,size)?size:'standard';uiReadingState.font=font;uiReadingState.size=size;uiFontSelect.value=font;uiSizeSelect.value=size;uiRenderCustomVars();try{localStorage.setItem('fred-reading-font',font);localStorage.setItem('fred-reading-size',size);}catch{}}
const uiSavedFont=uiStoredPreference('fred-reading-font'),uiSavedSize=uiStoredPreference('fred-reading-size');
uiSetReading(uiSavedFont||'system',uiSavedSize||'standard');
uiSetTheme(uiTheme);
const uiSavedPalette=uiStoredPreference(uiAppearanceStorageKey);
if(uiSavedPalette!==null){
  try{uiLoadAppearancePalettes(JSON.parse(uiSavedPalette));uiStoreAppearance();}catch{}
}
matchMedia('(prefers-color-scheme:dark)').addEventListener('change',()=>{
  if(uiTheme==='system'){uiSetTheme('system');uiAppearanceStatus.textContent='';}
});
window.addEventListener('storage', event => {
  if (event.key === uiAppearanceStorageKey || event.key === null) {
    try{uiLoadAppearancePalettes(JSON.parse(uiStoredPreference(uiAppearanceStorageKey)||'{}'));}catch{}
  }
  if (event.key === 'fred-theme' && ['light','dark','system'].includes(event.newValue)) {
    uiSetTheme(event.newValue);uiAppearanceStatus.textContent='';
  }
  if (event.key === 'fred-reading-font' || event.key === 'fred-reading-size') {
    uiSetReading(uiStoredPreference('fred-reading-font') || 'system', uiStoredPreference('fred-reading-size') || 'standard');
  }
});
for(const control of [uiFontSelect,uiSizeSelect]){
  control.addEventListener('input',()=>uiSetReading(uiFontSelect.value,uiSizeSelect.value));
  control.addEventListener('change',()=>{
    uiSetReading(uiFontSelect.value,uiSizeSelect.value);
    const font=uiFontSelect.value,size=uiSizeSelect.value;
    uiReadingStatus.textContent='Enregistrement…';
    uiPersistPreferences().then(()=>{if(uiFontSelect.value===font&&uiSizeSelect.value===size)uiReadingStatus.textContent='Réglage enregistré.';}).catch(e=>{uiReadingStatus.textContent='Appliqué sur ce poste. Réessayez l’enregistrement.';error(e);});
  });
}

let uiPreferencesPending=0,uiPreferencesWrites=Promise.resolve(),uiPreferencesLoaded=false;
let uiComposerId=currentId,uiComposerDrafts=Object.create(null),uiDraftsLoaded=false,uiCorrectorDraftExists=false,uiDraftDirty=false,uiDraftVersion=0,uiDraftTimer=null,uiDraftNoticeTimer=null;
window.kiaraComposerDraftsReady=()=>uiDraftsLoaded;
window.kiaraCorrectorDraftExists=()=>uiCorrectorDraftExists;
buttons();
const uiDraftChanges=new Map();
function uiRemoveComposerDraft(id){uiComposerSync();const text=uiComposerDrafts[id]||'';if(uiComposerId===id)$('prompt').value='';uiComposerRemember(id,'');return text;}
function uiRestoreComposerDraft(id,text){if(text)uiComposerRemember(id,text);}
window.uiCheckPendingEdits=()=>{if(uiMemoryEditsPending())throw new Error('Enregistrez les mémoires modifiées avant de fermer.');};
window.kiaraPrepareClose=async()=>{
  window.uiCheckPendingEdits();
  if(inlineDeviceSettings){
    await uiPreferencesWrites;
    await window.voiceFinishForClose?.();
    if(!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))throw new Error('Enregistrez les modifications en cours avant de continuer.');
    await api('/client/history/flush',{});
    return;
  }
  if(ws.projectDirty)throw new Error('Enregistrez les consignes du projet avant de fermer.');
  await window.voiceFinishForClose?.();
  if(busy&&controller){
    const active=controller,turn=requestId,cancelBody=window.generationCancelBody?.()||{};
    await api('/v1/cancel',cancelBody,{'X-Qwen-Request':turn});
    active.abort();
  }
  const deadline=Date.now()+75000;
  while(busy||historySyncPending){
    if(Date.now()>=deadline)throw new Error('La conversation se termine encore. Réessayez dans un instant.');
    await new Promise(resolve=>setTimeout(resolve,50));
  }
  await wsFlush();
  await uiPersistPreferences();
  await flushHistory();
  await api('/client/history/flush',{});
};
const uiDraftStatus=wsElement('span','Chargement des brouillons…','draft-status');uiDraftStatus.id='ui-draft-status';uiDraftStatus.setAttribute('role','status');document.querySelector(platformCapabilities.platform==='android'?'.composer':'.conversation-recovery').append(uiDraftStatus);
const uiDraftRetry=wsElement('button','Réessayer l’enregistrement','secondary draft-retry');uiDraftRetry.id='ui-draft-retry';uiDraftRetry.type='button';uiDraftRetry.hidden=true;uiDraftStatus.after(uiDraftRetry);
uiDraftRetry.onclick=async()=>{uiDraftRetry.disabled=true;try{await uiPersistPreferences();}catch(e){error(e);}finally{uiDraftRetry.disabled=false;}};
function uiComposerRemember(id,text){
  if(!id||(uiComposerDrafts[id]||'')===text)return;
  if(text)uiComposerDrafts[id]=text;else delete uiComposerDrafts[id];uiDraftChanges.set(id,text);
  uiDraftDirty=true;uiDraftVersion++;uiDraftStatus.hidden=!text;uiDraftStatus.textContent='Brouillon à enregistrer sur cet appareil';
  clearTimeout(uiDraftTimer);if(uiDraftsLoaded)uiDraftTimer=setTimeout(()=>uiPersistPreferences().catch(e=>{uiDraftStatus.hidden=false;uiDraftStatus.textContent='Brouillon non enregistré · réessayez avant de fermer';error(e);}),350);
}
function uiComposerSync(){
  if(window.kiaraProjectConversation?.active)return;
  if(window.kiaraProjectFollowup?.active)return;
  uiComposerRemember(uiComposerId,$('prompt').value);
  if(uiComposerId!==currentId){uiComposerId=currentId;$('prompt').value=uiComposerDrafts[currentId]||'';$('prompt').dispatchEvent(new Event('input',{bubbles:true}));uiDraftStatus.hidden=!$('prompt').value;uiDraftStatus.textContent=uiDraftDirty?'Brouillon à enregistrer sur cet appareil':'Brouillon conservé sur cet appareil';}
}
function uiLoadComposerDrafts(values){
  if(uiDraftsLoaded)return;
  const drafts=values?.conversation_drafts===undefined?{}:values.conversation_drafts;
  if(!values||typeof values!=='object'||Array.isArray(values)||!drafts||typeof drafts!=='object'||Array.isArray(drafts)
      ||Object.values(drafts).some(text=>typeof text!=='string')
      ||('corrector_text' in values&&typeof values.corrector_text!=='string')){
    throw new Error('Brouillons locaux invalides. Les données restent conservées ; vérifiez-les avant de continuer.');
  }
  uiCorrectorDraftExists=Object.prototype.hasOwnProperty.call(values,'corrector_text');
  if(typeof values.corrector_text==='string'&&$('corrector-text')&&!correctorDirty)$('corrector-text').value=values.corrector_text;
  uiDraftsLoaded=true;
  uiComposerDrafts=Object.assign(Object.create(null),drafts);for(const [id,text] of uiDraftChanges){if(text)uiComposerDrafts[id]=text;else delete uiComposerDrafts[id];}
  uiDraftStatus.hidden=true;
  if(!$('prompt').value&&uiComposerDrafts[currentId]){$('prompt').value=uiComposerDrafts[currentId];uiDraftStatus.hidden=false;uiDraftStatus.textContent='Brouillon récupéré sur cet appareil';}
  buttons();
  window.historyBootstrapView?.();
}
$('prompt').addEventListener('input',()=>{if(!window.kiaraProjectConversation?.active&&!window.kiaraProjectFollowup?.active)uiComposerRemember(uiComposerId,$('prompt').value);});
async function uiPersistPreferences(){
  if(!uiDraftsLoaded){const state=await api('/client/state');uiLoadComposerDrafts(state.preferences);}
  uiComposerSync();clearTimeout(uiDraftTimer);const draftVersion=uiDraftVersion;
  uiPreferencesLoaded=true;
  const values={theme:uiTheme,font:uiFontSelect.value,text_size:uiSizeSelect.value,appearance_colors:uiAppearancePalettes,...uiThinkingPreferences(),...window.conversationPreferences?.(),sidebar_collapsed:document.body.classList.contains('sidebar-collapsed'),corrector_text:$('corrector-text')?.value||'',conversation_drafts:Object.fromEntries(uiDraftChanges)};
  uiPreferencesPending++;
  uiPreferencesWrites=uiPreferencesWrites.catch(()=>{}).then(()=>api('/client/preferences',values)).then(result=>{if(typeof correctorDirty!=='undefined'&&$('corrector-text')?.value===values.corrector_text)correctorDirty=false;for(const [id,text] of Object.entries(values.conversation_drafts)){if(uiDraftChanges.get(id)===text)uiDraftChanges.delete(id);}uiDraftDirty=uiDraftChanges.size>0;if(uiDraftVersion===draftVersion){uiDraftStatus.textContent=uiCompactChat?'Brouillon enregistré':'Brouillon enregistré sur cet appareil';if(uiCompactChat){clearTimeout(uiDraftNoticeTimer);uiDraftNoticeTimer=setTimeout(()=>{if(!uiDraftDirty&&uiDraftStatus.textContent==='Brouillon enregistré')uiDraftStatus.hidden=true;},2600);}}if(!uiDraftDirty)uiDraftRetry.hidden=true;return result;}).catch(e=>{if(uiDraftDirty){uiDraftStatus.hidden=false;uiDraftStatus.textContent='Brouillon non enregistré sur cet appareil';uiDraftRetry.hidden=false;}throw e;}).finally(()=>uiPreferencesPending--);
  return uiPreferencesWrites;
}
function uiApplyPreferences(values){
  if(!uiDraftsLoaded)uiLoadComposerDrafts(values);
  if(uiPreferencesLoaded||uiPreferencesPending||!values)return;
  uiPreferencesLoaded=true;
  window.conversationApplyPreferences?.(values);
  if(values.theme&&!uiLocalTheme)uiSetTheme(values.theme);
  if(values.appearance_colors&&!uiStoredPreference(uiAppearanceStorageKey)){
    uiLoadAppearancePalettes(values.appearance_colors);uiStoreAppearance();
  }
  uiSetReading(uiSavedFont||values.font||uiFontSelect.value,uiSavedSize||values.text_size||uiSizeSelect.value);
  if(!busy){uiThinkingLoad(values);}
  if(typeof values.corrector_text==='string'&&$('corrector-text')&&!correctorDirty&&document.activeElement!==$('corrector-text'))$('corrector-text').value=values.corrector_text;
  if(typeof values.sidebar_collapsed==='boolean'){
    // The portal and Conversations share this local choice. A stale server
    // preference must not undo a change made in the portal between pages.
    let localChoice=null;try{localChoice=localStorage.getItem('fred-sidebar-collapsed');}catch{}
    const collapsed=localChoice==='true'?true:localChoice==='false'?false:values.sidebar_collapsed;
    document.body.classList.toggle('sidebar-collapsed',collapsed);uiPersistSidebarState();uiSyncSidebar();
  }
}
uiThemeSelect.addEventListener('change',()=>{
  uiSetTheme(uiThemeSelect.value);
  uiAppearanceStatus.textContent='';
  uiPersistPreferences().catch(e=>error(e));
});
$('ui-sidebar-toggle').addEventListener('click',()=>uiPersistPreferences().catch(e=>error(e)));

const uiComposerMenu=$('composerOptionsMenu')||document.querySelector('.composer-options-body');
const uiDocumentControls=wsElement('div',undefined,'ws-pickers');uiDocumentControls.id='ui-document-controls';uiDocumentControls.hidden=true;
uiDocumentControls.append($('ws-chat-document').parentElement,$('ws-publish'),$('ws-panel'));
if(uiCompactChat){
  const toolbar=document.querySelector('.conversation-toolbar');
  const modelChoice=document.querySelector('.model-choice');
  modelChoice.querySelector('label').textContent='Modèle';
  $('conversation-model').setAttribute('aria-label','Modèle de cette conversation');
  $('model').classList.add('sr-only');
  toolbar.append(modelChoice);
  const legacyDocumentControls=wsElement('div');
  legacyDocumentControls.hidden=true;
  legacyDocumentControls.append(pickers,uiDocumentControls);
  uiComposerMenu.prepend(legacyDocumentControls);
  $('ui-composer-options-menu').querySelector('summary').setAttribute('aria-label','Options du message');

  const historyStatus=$('history-status');
  const showHistoryStatus=()=>{
    const routine=/^(Synchronisé|Historique du serveur|Historique (?:enregistré )?sur le serveur(?: · copie locale chiffrée)?)[.!]?$/;
    historyStatus.classList.toggle('compact-history-quiet',routine.test(historyStatus.textContent.trim()));
  };
  new MutationObserver(showHistoryStatus).observe(historyStatus,{childList:true,characterData:true,subtree:true});
  showHistoryStatus();
}else{
  uiComposerMenu.prepend(pickers);
  document.querySelector('.composer').insertBefore(uiDocumentControls,document.querySelector('.composer-bottom'));
}
const uiChatSelections=wsChatSelections;wsChatSelections=function(){
  uiChatSelections();
  uiDocumentControls.hidden=!wsCurrent()?.project_id;
  window.kiaraProjectConversation?.syncChatScope?.();
};wsChatSelections();
const uiSourceButton=wsElement('button','Sources','context-details');uiSourceButton.type='button';uiSourceButton.hidden=true;document.querySelector('.composer-bottom').append(uiSourceButton);const uiOriginalSources=workspaceShowSources;workspaceShowSources=function(sources){ws.lastSources=sources;uiSourceButton.hidden=!sources.length;uiSourceButton.textContent='Sources · '+sources.length;};uiSourceButton.onclick=()=>{if(document.activeElement instanceof HTMLElement)window.kiaraReadReturn=document.activeElement;uiOriginalSources(ws.lastSources||[]);};
let uiConversation=null;
function uiUpdateConversationTitle(){
  const view=document.querySelector('.chat-view');
  view.classList.toggle('is-empty',!messages.length);
  if(uiCompactChat){
    const title=library.find(item=>item.id===currentId)?.title;
    view.classList.toggle('is-untitled',!messages.length&&(!title||['Conversation','Nouvelle conversation'].includes(title))&&$('undo-delete').hidden);
  }
}
const uiRender=render;render=function(){uiComposerSync();uiRender();uiUpdateConversationTitle();if(uiConversation!==currentId){uiSourceButton.hidden=true;$('ws-side').hidden=true;uiConversation=currentId;}uiDecorateNavigation();};
const uiDrawLibrary=drawLibrary;drawLibrary=function(){uiComposerSync();uiDrawLibrary();uiUpdateConversationTitle();uiHistoryRender();};
onViewChange({before(){return {moveFocus:uiSidebarModal()||uiSidebar.contains(document.activeElement)};},after(name,{moveFocus}){uiDecorateNavigation();uiCloseSidebar(false);if(moveFocus){$('workspace-heading').tabIndex=-1;$('workspace-heading').focus();}/* kiara-slot:platform-expression-25 */if(name==='api')uiRefreshIntegrations();/* /kiara-slot:platform-expression-25 */}});
$('prompt').addEventListener('input',()=>{
  const field=$('prompt');
  field.style.height=uiCompactChat?'0px':'auto';
  field.style.height=Math.min(180,Math.max(uiCompactChat?0:74,field.scrollHeight+2))+'px';
});
$('conversation-title').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();$('rename-conversation').click();e.target.blur();}});$('conversation-title').addEventListener('change',()=>$('rename-conversation').click());
document.addEventListener('click',event=>{
  if(!event.isTrusted)return;
  const path=event.composedPath();
  for(const menu of document.querySelectorAll('details[open]:is(.menu,.composer-options,.conversation-history-menu)')){
    if(!path.includes(menu))menu.open=false;
  }
  const panel=$('connection-panel');
  if(!panel.hidden&&!path.includes(panel)&&!path.includes($('connection')))uiCloseConnectionPanel(false);
},true);
document.addEventListener('click',event=>{
  const action=event.target.closest?.('.menu-body button');
  const menu=action?.closest('details.menu');
  if(menu)menu.open=false;
});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){const menu=document.activeElement?.closest('.compact-composer-menu[open]');for(const d of document.querySelectorAll('.menu[open],.composer-options[open]'))d.open=false;menu?.querySelector('summary').focus();if(!$('connection-panel').hidden){$('connection-close').click();return;}uiCloseSidebar();$('ws-side').hidden=true;}if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='b'&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)){e.preventDefault();uiToggleSidebar();}});

function uiProjectTab(name){for(const pane of document.querySelectorAll('[data-project-pane]'))pane.hidden=pane.dataset.projectPane!==name;for(const b of document.querySelectorAll('[data-project-tab]')){const selected=b.dataset.projectTab===name;b.classList.toggle('active',selected);b.removeAttribute('aria-selected');if(selected)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');}}
document.querySelector('.project-tabs').after($('ws-project-status'));
for(const b of document.querySelectorAll('[data-project-tab]'))b.onclick=()=>uiProjectTab(b.dataset.projectTab);
$('ui-project-create').onclick=()=>{$('ws-create-project').hidden=!$('ws-create-project').hidden;if(!$('ws-create-project').hidden)$('ws-project-name').focus();};
const uiFillProject=wsFillProject;wsFillProject=function(){uiFillProject();const p=ws.data?.projects.find(p=>p.id===ws.project);$('ui-project-title').textContent=p?.title||'Votre projet';$('ui-document-empty').hidden=!!ws.document;for(const b of $('ws-documents').querySelectorAll('button'))b.classList.toggle('selected',b.textContent===ws.document?.title);};
const uiSelectProject=wsSelectProject;wsSelectProject=async function(id){await uiSelectProject(id);$('ws-create-project').hidden=true;uiProjectTab(wsIsAgentProject(id)?'conversations':'documents');$('ui-document-empty').hidden=false;};
const uiOpenDocument=wsOpenDocument;wsOpenDocument=async function(id){await uiOpenDocument(id);$('ui-document-empty').hidden=true;uiProjectTab('documents');for(const b of $('ws-documents').querySelectorAll('button'))b.classList.toggle('selected',b.textContent===$('ws-document-title').value);};
$('ui-upload-label').onkeydown=e=>{if(['Enter',' '].includes(e.key)){e.preventDefault();$('ws-upload').click();}};

const uiRefresh=wsRefresh;wsRefresh=async function(){await uiRefresh();uiDecorateNavigation();};
uiDecorateNavigation();render();uiProjectTab('documents');
window.addEventListener('beforeunload',e=>{if(uiDraftDirty||uiPreferencesPending||ws.projectDirty||ws.dirty||uiMemoryEditsPending()||typeof correctorDirty!=='undefined'&&correctorDirty){e.preventDefault();e.returnValue='';}});

/* kiara-slot:desktop-integration-logic-26 */let uiLastConnection={},uiIntegrations=null,uiIntegrationsLoading=false,uiIntegrationPending=false;
function uiIntegrationButtons(){
  const model=connected&&conversationModelAvailable()?conversationModel():'';
  $('integration-model').textContent=model?'Modèle à ajouter : '+conversationModelLabel():'Connectez le client au serveur et chargez un modèle pour l’ajouter.';
  for(const name of ['opencode','hermes','codex']){
    const app=uiIntegrations?.[name],button=$('integration-'+name);
    button.disabled=uiIntegrationPending||uiIntegrationsLoading||!app?.installed||!model||(name==='codex'&&(model!=='fred-qwen'||app?.supported===false));
    $('integration-'+name+'-state').textContent=uiIntegrationsLoading?'Détection en cours…':app?(app.installed?'Détecté sur ce PC':'Non détecté sur ce PC'):'Détection indisponible';
    if(name==='codex'&&app&& !uiIntegrationsLoading){
      if(app.supported===false)$('integration-codex-state').textContent='Ajout automatique disponible sous Windows';
      else if(app.installed&&model&&model!=='fred-qwen')$('integration-codex-state').textContent='Sélectionnez Qwen local pour l’ajouter';
    }
  }
}
async function uiRefreshIntegrations(){
  if(uiIntegrationsLoading||uiIntegrationPending)return;
  uiIntegrationsLoading=true;uiIntegrationButtons();
  try{uiIntegrations=(await api('/client/integrations')).apps;}
  catch(e){uiIntegrations=null;$('integration-result').textContent=e.message;}
  finally{uiIntegrationsLoading=false;uiIntegrationButtons();}
}
for(const name of ['opencode','hermes','codex'])$('integration-'+name).onclick=async()=>{
  if(uiIntegrationPending)return;
  uiIntegrationPending=true;uiIntegrationButtons();$('integration-backup').hidden=true;$('integration-result').textContent='Ajout du modèle en cours…';
  if(name==='codex')$('integration-result').textContent='Téléchargement et configuration de Codex…';
  try{
    const result=await api('/client/integrations/apply',{app:name,model:conversationModel()});
    $('integration-result').textContent=result.message;
    const backups=result.backups||(result.backup?[result.backup]:[]);
    if(backups.length){$('integration-backup-path').textContent=backups.join(' ; ');$('integration-backup').hidden=false;}
  }catch(e){$('integration-result').textContent=e.message;if(name==='codex')$('integration-codex-guide').open=true;}
  finally{uiIntegrationPending=false;uiIntegrationButtons();}
};
/* /kiara-slot:desktop-integration-logic-26 */const uiConnectionPhases={requesting:'Envoi de la demande',queued:'En attente du moteur',waiting_model:'Calcul en cours',thinking:'Réflexion en cours',answering:'Rédaction de la réponse',working:'Préparation de la réponse',tool:'Utilisation des outils',approval:'Accord nécessaire',stopping:'Arrêt en cours',complete:'Réponse terminée',interrupted:'Réponse interrompue'};
const uiConnectionEvents={endpoint_selected:'Adresse sélectionnée',wireguard_started:'Nouveau tunnel WireGuard',connection_probe:'Vérification de connexion',connection_failed:'Échec de connexion',server_response:'Réponse du serveur',generation_complete:'Génération terminée',generation_interrupted:'Flux interrompu'};
const uiQueueLive=wsElement('span',undefined,'sr-only');uiQueueLive.id='ui-queue-live';uiQueueLive.setAttribute('role','status');$('queue-state').removeAttribute('role');$('queue-state').setAttribute('aria-hidden','true');$('queue-state').after(uiQueueLive);
let uiLastQueueAnnouncement='';
if(uiCompactChat){
  const footer=document.querySelector('.conversation-recovery');
  footer.prepend($('queue-state'),uiSourceButton);
}
function uiConnectionStatus(state=uiLastConnection){
  uiLastConnection=state;const phase=busy?(replyProgress.phase||state.stream?.phase||'requesting'):null;
  /* kiara-slot:platform-expression-31 */uiIntegrationButtons();/* /kiara-slot:platform-expression-31 */
  uiLoadedModel(connected?conversationModelLabel():'',state.code);
  const https=state.transport==='https',checking=state.checking&&!connected;
  const baseLabel=phase?(uiConnectionPhases[phase]||'Préparation de la réponse'):state.reconnecting?'Connexion instable · nouvelle vérification':checking?(https?'Vérification HTTPS':'Vérification WireGuard'):connected?'Connecté au serveur IA':'Connexion indisponible';
  const elapsed=busy?Math.max(0,Math.round((Date.now()-(replyProgress.started||Date.now()))/1000)):0;
  const silence=busy?Math.max(0,Math.round((Date.now()-(replyProgress.lastEvent||Date.now()))/1000)):0;
  const label=busy&&silence>=45?'Flux silencieux · '+silence+' s':busy?baseLabel+' · '+elapsed+' s':baseLabel;
  const announced=busy?(silence>=45?'Flux silencieux':baseLabel):'';if(announced!==uiLastQueueAnnouncement){uiLastQueueAnnouncement=announced;uiQueueLive.textContent=announced;}
  const text='● '+label+' ⌄';if($('connection').textContent!==text)$('connection').textContent=text;$('connection').classList.toggle('online',connected&&silence<45);
  $('connection').setAttribute('aria-label',label+' · Afficher le diagnostic de connexion');
  $('connection-summary').textContent=busy&&silence>=45?'Aucun nouveau texte reçu. Le moteur peut encore calculer ; les compteurs ci-dessous permettent de vérifier le tunnel.':state.checking?'Le client vérifie le serveur et essaie les adresses disponibles.':state.connection_warning||state.error||label;
  const lines=['Adresse active : '+(state.endpoint||'en cours'), 'Mode : '+(state.automatic?'automatique':'adresse manuelle'), 'Handshakes : '+(state.handshake?'un échange authentifié a été reçu':'aucun reçu'), 'Dernier handshake : '+(state.last_handshake_time_sec?new Date(state.last_handshake_time_sec*1000).toLocaleString():'aucun'), 'Reçu / envoyé : '+(state.rx_bytes||0)+' / '+(state.tx_bytes||0)+' octets', 'Dernière réponse HTTP : '+(state.last_contact?new Date(state.last_contact*1000).toLocaleTimeString():'aucune'), 'Tunnels démarrés : '+(state.bridge_starts||0)+' · vérifications : '+(state.attempts||0), 'État : '+(state.code||'connexion')];
  if(state.stream?.started)lines.push('Dernière génération : '+(uiConnectionPhases[state.stream.phase]||state.stream.phase),'Réflexion / réponse : '+(state.stream.reasoning_chars||0)+' / '+(state.stream.answer_chars||0)+' caractères reçus');
  lines.push('','Événements récents :');for(const e of (state.events||[]).slice(-6))lines.push(new Date(e.time*1000).toLocaleTimeString()+' · '+(uiConnectionEvents[e.event]||e.event)+(e.route?' · '+e.route:'')+(e.code?' · '+e.code:'')+(e.status?' · HTTP '+e.status:''));
  if(https){lines.splice(2,3);lines[1]='Mode : HTTPS Cloudflare';const i=lines.findIndex(line=>line.startsWith('Tunnels démarrés'));lines[i]='Vérifications HTTPS : '+(state.attempts||0);}
  $('connection-panel-text').textContent=lines.join('\n');$('connection-retry').disabled=busy||!!modelsPending;
  if(busy&&!agentApproval)$('queue-state').textContent=label;
}
$('connection').onclick=()=>{const panel=$('connection-panel');panel.hidden=!panel.hidden;$('connection').setAttribute('aria-expanded',String(!panel.hidden));uiConnectionStatus();if(!panel.hidden)$('connection-close').focus();};
function uiCloseConnectionPanel(restoreFocus=true){
  const panel=$('connection-panel'),trigger=$('connection');
  const restore=restoreFocus&&panel.contains(document.activeElement);
  panel.hidden=true;
  trigger.setAttribute('aria-expanded','false');
  if(restore)trigger.focus();
}
$('connection-close').onclick=()=>uiCloseConnectionPanel();
$('connection-retry').onclick=()=>{$('reconnect').click();};
if(uiNativeSettings){
  const recovery=wsElement('button','Réglages de connexion','secondary');
  recovery.type='button';
  recovery.onclick=()=>wsTry(()=>uiOpenDeviceRecovery());
  $('connection-retry').after(recovery);
}
/* kiara-slot:desktop-connection-transfer-controls-32 */let uiWireGuardEndpoint='';
function uiSetConnectionMode(https){
  $('connection-mode').value=https?'https':'wireguard';
  $('endpoint').readOnly=https;
  $('automatic').disabled=busy||https;
}
$('connection-mode').onchange=()=>{
  if(busy)return;
  const https=$('connection-mode').value==='https';
  $('endpoint').value=https?'https://ia.karenax.net':uiWireGuardEndpoint;
  endpointDirty=true;uiSetConnectionMode(https);
  $('connection-transfer-status').textContent='Cliquez Appliquer la connexion pour utiliser ce mode.';
};
function uiConnectionSettings(state){
  uiWireGuardEndpoint=state.internet_endpoint||uiWireGuardEndpoint;
  if(!endpointDirty)uiSetConnectionMode(state.connection?.transport==='https');
  $('connection-mode').disabled=busy;
  for(const id of ['connection-copy','connection-paste','connection-use-parameters'])$(id).disabled=busy;
}
function uiReadConnectionParameters(text){
  if(typeof text!=='string'||text.length>2048)throw new Error('Paramètres de connexion limités à 2 048 caractères.');
  let value=text.trim();
  if(value.startsWith('{')){
    let settings;try{settings=JSON.parse(value);}catch{throw new Error('Paramètres de connexion JSON illisibles.');}
    if(!settings||Object.keys(settings).sort().join(',')!=='endpoint,format,protocol,version'||settings.format!=='acces-serveur-fred-connection'||settings.version!==1||!['UDP','HTTPS'].includes(settings.protocol)||typeof settings.endpoint!=='string')throw new Error('Paramètres de connexion incompatibles.');
    value=settings.endpoint.trim();
    if((/^https:\/\//i.test(value)?'HTTPS':'UDP')!==settings.protocol)throw new Error('Le protocole ne correspond pas à l’adresse.');
  }else value=value.replace(/\s*\/\s*UDP\s*$/i,'').trim();
  if(!value||value.length>300)throw new Error('Adresse attendue : IP-ou-DNS:port.');
  if(/^https:\/\//i.test(value)){
    if(value.toLowerCase().replace(/\/+$/,'')!=='https://ia.karenax.net')throw new Error('L’accès HTTPS autorisé est https://ia.karenax.net.');
    return 'https://ia.karenax.net';
  }
  return value;
}
function uiUseConnectionParameters(text){
  if(busy)throw new Error('Attendez la fin de la réponse avant de changer la connexion.');
  $('endpoint').value=uiReadConnectionParameters(text);endpointDirty=true;
  uiSetConnectionMode($('endpoint').value==='https://ia.karenax.net');
  $('connection-transfer-status').textContent='Adresse prête. Cliquez Appliquer la connexion pour vous connecter.';
}
$('connection-copy').onclick=()=>wsTry(async()=>{
  const state=await api('/client/state');uiConnectionSettings(state);
  const endpoint=uiReadConnectionParameters(endpointDirty?$('endpoint').value:state.connection?.automatic?state.internet_endpoint:state.endpoint);
  const text=JSON.stringify({format:'acces-serveur-fred-connection',version:1,protocol:endpoint.startsWith('https://')?'HTTPS':'UDP',endpoint},null,2);
  $('connection-parameters').value=text;
  try{await copyText(text);$('connection-transfer-status').textContent='Paramètres copiés. Collez-les dans le client distant.';}
  catch{$('connection-parameters').focus();$('connection-parameters').select();$('connection-transfer-status').textContent='Paramètres sélectionnés. Appuyez sur Ctrl+C pour les copier.';}
});
$('connection-paste').onclick=()=>wsTry(async()=>{
  try{const text=await navigator.clipboard.readText();$('connection-parameters').value=text;uiUseConnectionParameters(text);}
  catch(e){if(e.name!=='NotAllowedError')throw e;$('connection-parameters').focus();$('connection-transfer-status').textContent='Collez avec Ctrl+V dans la zone ci-dessus, puis cliquez Utiliser ces paramètres.';}
});
$('connection-use-parameters').onclick=()=>wsTry(()=>uiUseConnectionParameters($('connection-parameters').value));
$('endpoint').addEventListener('paste',e=>{const text=e.clipboardData?.getData('text/plain');if(!text)return;try{const endpoint=uiReadConnectionParameters(text);e.preventDefault();uiUseConnectionParameters(endpoint);}catch(err){e.preventDefault();error(err);}});
/* /kiara-slot:desktop-connection-transfer-controls-32 */setInterval(()=>{if(busy)uiConnectionStatus();},1000);

// Follow streamed output only while the reader remains at the bottom.
const chatScrollPane=$('messages'),chatLatestButton=wsElement('button','↓ Revenir à la réponse','chat-latest');
chatLatestButton.type='button';chatLatestButton.hidden=true;
chatLatestButton.setAttribute('aria-label','Revenir à la réponse en cours');
document.querySelector('.chat-view').append(chatLatestButton);
chatScrollPane.tabIndex=0;
let chatFollowing=true,chatReadingTop=chatScrollPane.scrollTop,chatScrollFrame=0,chatScrollConversation=currentId;
function chatScrollChanged(){
 if(chatScrollFrame)return;
 chatScrollFrame=requestAnimationFrame(()=>{
  chatScrollFrame=0;
  if(chatFollowing)chatScrollPane.scrollTop=chatScrollPane.scrollHeight;
  else chatScrollPane.scrollTop=chatReadingTop;
  chatReadingTop=chatScrollPane.scrollTop;
  chatLatestButton.hidden=chatFollowing||chatScrollPane.scrollHeight-chatScrollPane.scrollTop-chatScrollPane.clientHeight<=2;
  chatLatestButton.style.bottom=(document.querySelector('.composer').offsetHeight+12)+'px';
 });
}
function chatScrollLatest(){chatFollowing=true;chatScrollChanged();}
function chatPauseFollowing(){chatFollowing=false;chatReadingTop=chatScrollPane.scrollTop;chatScrollChanged();}
chatLatestButton.onclick=chatScrollLatest;
chatScrollPane.addEventListener('scroll',()=>{
 chatReadingTop=chatScrollPane.scrollTop;
 chatFollowing=chatScrollPane.scrollHeight-chatReadingTop-chatScrollPane.clientHeight<=2;
 chatLatestButton.hidden=chatFollowing;
},{passive:true});
chatScrollPane.addEventListener('wheel',event=>{if(event.deltaY<0)chatPauseFollowing();},{passive:true});
chatScrollPane.addEventListener('keydown',event=>{if(['ArrowUp','PageUp','Home'].includes(event.key)||(event.key===' '&&event.shiftKey))chatPauseFollowing();});
let chatTouchY=null;
chatScrollPane.addEventListener('touchstart',event=>{chatTouchY=event.touches[0]?.clientY??null;},{passive:true});
chatScrollPane.addEventListener('touchmove',event=>{const y=event.touches[0]?.clientY;if(chatTouchY!==null&&y>chatTouchY)chatPauseFollowing();chatTouchY=y??null;},{passive:true});
chatScrollPane.addEventListener('pointerdown',event=>{const box=chatScrollPane.getBoundingClientRect();if(event.clientX>=box.left+chatScrollPane.clientWidth)chatPauseFollowing();});
new MutationObserver(chatScrollChanged).observe(chatScrollPane,{childList:true,subtree:true,characterData:true,attributes:true});
const chatScrollResize=new ResizeObserver(chatScrollChanged);chatScrollResize.observe(chatScrollPane);chatScrollResize.observe(document.querySelector('.composer'));
chatScrollPane.addEventListener('load',chatScrollChanged,true);
const chatScrollRender=render;render=function(){
 const sameConversation=chatScrollConversation===currentId,top=chatScrollPane.scrollTop,following=chatFollowing;
 chatScrollRender();chatScrollConversation=currentId;
 chatFollowing=sameConversation?following:true;chatReadingTop=sameConversation?top:0;
 if(sameConversation&&!following)chatScrollPane.scrollTop=top;
 chatScrollChanged();
};
chatScrollChanged();

function uiConversationImages(){
  const pane=document.querySelector('[data-view="images"]');
  if(!pane)return;
  const cacheHelp=pane.querySelector('#image-advanced .image-help');
  if(cacheHelp)cacheHelp.textContent='Le cache accélère le calcul pendant la génération, pas les rendus suivants. « Auto » convient à la plupart des configurations.';
  const form=$('image-form'),description=$('image-description'),negative=$('image-negative');
  const width=$('image-width'),height=$('image-height'),steps=$('image-steps'),cfg=$('image-cfg');
  const sampler=$('image-sampler'),scheduler=$('image-scheduler'),denoise=$('image-denoise');
  const seedRandom=$('image-seed-random'),seed=$('image-seed');
  const cacheDevice=$('image-cache-device'),cacheDtype=$('image-cache-dtype');
  const submit=$('image-submit'),reset=$('image-reset'),refreshButton=$('image-refresh');
  const formStatus=$('image-form-status'),availability=$('image-availability');
  const descriptionCount=$('image-description-count'),settingsBox=$('image-settings'),settingsNote=$('image-settings-note');
  const previewEmpty=$('image-preview-empty'),previewLoading=$('image-preview-loading'),previewFigure=$('image-preview-figure');
  const previewProgress=$('image-preview-progress'),previewProgressLabel=$('image-preview-progress-label');
  const previewImage=$('image-preview-result'),download=$('image-download'),previewCaption=$('image-preview-caption');
  const previewSettings=$('image-preview-settings'),previewStatus=$('image-preview-status');
  const history=$('image-history'),historyEmpty=$('image-history-empty'),conversationLabel=$('image-conversation');
  const sourceBox=$('image-source'),sourceFile=$('image-source-file'),sourceChoose=$('image-source-choose');
  const sourceClear=$('image-source-clear'),sourcePreview=$('image-source-preview');
  const sourceThumb=$('image-source-thumb'),sourceCaption=$('image-source-caption');
  const descriptionLabel=$('image-description-label'),paneTitle=$('image-view-title');
  const paneDescription=$('image-view-description'),descriptionHelp=$('image-description-help');
  const previewEmptyTitle=previewEmpty.querySelector('strong'),previewEmptyText=previewEmpty.querySelector('p');
  const route='/v1/conversation-images';
  const imageViews=['images','images-edit'];
  const labels={queued:'En attente',running:'Création en cours',ready:'Image disponible',failed:'La création a échoué'};
  const editLabels={queued:'En attente',running:'Modification en cours',ready:'Image disponible',failed:'La modification a échoué'};
  const defaultSettings={negative_prompt:'',width:512,height:512,steps:25,cfg:1,sampler_name:'euler',scheduler:'simple',denoise:1,seed:null,cache_device:'auto',cache_dtype:'default'};
  const states=new Map();
  let view=null,timer=0,imagesConversationId=null,previewCache=null,historyRenderedState=null,previewSettingsSignature='',pendingEditSource=null;
  const active=()=>Boolean(view)&&historyView===view.name&&!pane.hidden;
  const request=(conversation,action,values={})=>api(route,{action,conversation,...values});
  function settingsCopy(value){
    const result={...defaultSettings};
    if(value&&typeof value==='object')for(const key of Object.keys(defaultSettings))if(value[key]!==undefined)result[key]=value[key];
    return result;
  }
  function stateFor(name,id){
    const key=name+'/'+id;
    let state=states.get(key);
    if(!state){state={name,mode:name==='images-edit'?'edit':'create',conversation:id,draft:'',settings:{...defaultSettings},parameters:null,parametersSignature:'',touched:false,jobs:[],signature:'',requestSequence:0,previewSequence:0,sourceSequence:0,previewed:false,pending:null,loading:false,loaded:false,submitting:false,routeMissing:false,source:null};states.set(key,state);}
    return state;
  }
  function available(state){return uiImagesServerAvailable&&!state?.routeMissing;}
  function updateAvailability(state){
    const ready=Boolean(state)&&available(state);
    availability.textContent=ready?'':'La création d’images n’est pas proposée par ce serveur.';
    availability.dataset.tone=ready?'':'error';
    submit.disabled=!ready||state.submitting;
    refreshButton.disabled=Boolean(state?.submitting);
    if(!ready){
      settingsBox.hidden=true;
      settingsNote.hidden=false;
    }
  }
  function fillSelect(select,values,fallback){
    const rows=(Array.isArray(values)?values:[]).filter(value=>typeof value==='string'&&value.trim());
    if(!rows.length)rows=[fallback];
    /* Ne reconstruire les options que lorsque le serveur change la liste :
       cela préserve la sélection et le focus pendant les relances. */
    const signature=JSON.stringify(rows);
    if(select.dataset.optionsSignature===signature)return;
    select.dataset.optionsSignature=signature;
    const current=select.value;
    select.replaceChildren(...rows.map(value=>new Option(value,value)));
    select.value=rows.includes(current)?current:rows[0];
  }
  function applyParameters(state,parameters){
    if(!parameters||typeof parameters!=='object'){
      state.parameters=null;
      state.parametersSignature='';
      return false;
    }
    const signature=JSON.stringify(parameters);
    if(signature===state.parametersSignature)return false;
    state.parametersSignature=signature;
    const defaults=parameters.defaults&&typeof parameters.defaults==='object'?parameters.defaults:{};
    state.parameters={
      model:typeof parameters.model==='string'&&parameters.model?parameters.model:'Qwen Image 2.1',
      defaults:settingsCopy(defaults),
      samplers:Array.isArray(parameters.samplers)?parameters.samplers:[],
      schedulers:Array.isArray(parameters.schedulers)?parameters.schedulers:[],
      cache_devices:Array.isArray(parameters.cache_devices)?parameters.cache_devices:[],
      cache_dtypes:Array.isArray(parameters.cache_dtypes)?parameters.cache_dtypes:[]
    };
    fillSelect(sampler,state.parameters.samplers,state.parameters.defaults.sampler_name||'euler');
    fillSelect(scheduler,state.parameters.schedulers,state.parameters.defaults.scheduler||'simple');
    fillSelect(cacheDevice,state.parameters.cache_devices,state.parameters.defaults.cache_device||'auto');
    fillSelect(cacheDtype,state.parameters.cache_dtypes,state.parameters.defaults.cache_dtype||'default');
    if(!state.touched)state.settings={...state.parameters.defaults};
    return true;
  }
  function updateDescriptionCount(){
    descriptionCount.textContent=String(description.value.length);
  }
  function syncMode(state){
    const edit=state.mode==='edit';
    sourceBox.hidden=!edit;
    paneTitle.textContent=edit?'Modifier une image':'Créer une image';
    if(paneDescription)paneDescription.textContent=edit?'Choisissez l’image à modifier, décrivez la retouche souhaitée, puis suivez le résultat à droite.':'Décrivez l’image, ajustez le format si besoin, puis suivez le rendu à droite.';
    if(descriptionHelp)descriptionHelp.textContent=edit?'Décrivez la retouche souhaitée : lumière, couleurs, cadrage ou détails.':'Décrivez le sujet, le style et la lumière.';
    descriptionLabel.textContent=edit?'Consigne de modification':'Description positive';
    description.placeholder=edit?'Ex. : rendez la lumière plus douce et le ciel plus bleu…':'Ex. : un bureau lumineux au lever du soleil, lumière douce, photographie réaliste…';
    submit.textContent=edit?'Modifier l’image':'Créer l’image';
    previewEmptyTitle.textContent=edit?'Aucune modification pour l’instant':'Aucune image pour l’instant';
    previewEmptyText.textContent=edit?'Choisissez une image source, décrivez la modification, puis cliquez sur « Modifier l’image ». Le résultat apparaîtra ici.':'Décrivez votre image à gauche, puis cliquez sur « Créer l’image ». Le rendu et son historique apparaîtront ici.';
    renderSource(state);
  }
  function renderSource(state){
    const source=state.source;
    sourceClear.hidden=!source;
    if(!source){
      sourcePreview.hidden=true;
      sourceThumb.removeAttribute('src');
      sourceCaption.textContent='';
      return;
    }
    sourcePreview.hidden=false;
    sourceCaption.textContent=source.url?(source.label||source.name||'Image source'):(source.label||source.name||'Image source')+' · chargement…';
    if(source.url)sourceThumb.src=source.url;else sourceThumb.removeAttribute('src');
    sourceThumb.alt=source.label||'Image source';
  }
  function syncForm(state){
    description.value=state.draft||'';
    updateDescriptionCount();
    syncMode(state);
    if(!state.parameters){
      settingsBox.hidden=true;
      settingsNote.hidden=false;
      return;
    }
    settingsBox.hidden=false;
    settingsNote.hidden=true;
    const values=state.settings||state.parameters.defaults;
    const numeric=(value,fallback)=>Number.isFinite(Number(value))?Number(value):fallback;
    negative.value=String(values.negative_prompt??'');
    width.value=String(numeric(values.width,512));
    height.value=String(numeric(values.height,512));
    steps.value=String(numeric(values.steps,25));
    cfg.value=String(numeric(values.cfg,1));
    denoise.value=String(numeric(values.denoise,1));
    const seedValue=values.seed;
    seedRandom.checked=seedValue===null||seedValue===undefined;
    seed.disabled=seedRandom.checked;
    seed.value=String(Number.isFinite(Number(seedValue))?Number(seedValue):0);
    const samplerValue=String(values.sampler_name||'euler');
    const schedulerValue=String(values.scheduler||'simple');
    const deviceValue=String(values.cache_device||'auto');
    const dtypeValue=String(values.cache_dtype||'default');
    if(![...sampler.options].some(option=>option.value===samplerValue))sampler.append(new Option(samplerValue,samplerValue));
    if(![...scheduler.options].some(option=>option.value===schedulerValue))scheduler.append(new Option(schedulerValue,schedulerValue));
    if(![...cacheDevice.options].some(option=>option.value===deviceValue))cacheDevice.append(new Option(deviceValue,deviceValue));
    if(![...cacheDtype.options].some(option=>option.value===dtypeValue))cacheDtype.append(new Option(dtypeValue,dtypeValue));
    sampler.value=samplerValue;
    scheduler.value=schedulerValue;
    cacheDevice.value=deviceValue;
    cacheDtype.value=dtypeValue;
    syncPresets();
  }
  function syncPresets(){
    const size=String(width.value)+'x'+String(height.value);
    for(const button of pane.querySelectorAll('[data-image-preset]'))button.classList.toggle('active',button.dataset.imagePreset===size);
  }
  function rememberForm(state){
    if(!state)return;
    state.draft=description.value;
    if(state.parameters)state.settings=readSettings(state);
  }
  function readSettings(state){
    if(!state?.parameters)return null;
    return {
      negative_prompt:negative.value.slice(0,1200),
      width:Number(width.value),
      height:Number(height.value),
      steps:Number(steps.value),
      cfg:Number(cfg.value),
      sampler_name:sampler.value,
      scheduler:scheduler.value,
      denoise:Number(denoise.value),
      seed:seedRandom.checked?null:Number(seed.value),
      cache_device:cacheDevice.value||'auto',
      cache_dtype:cacheDtype.value||'default'
    };
  }
  function validInteger(value,min,max,multiple){
    return Number.isInteger(value)&&value>=min&&value<=max&&(!multiple||value%multiple===0);
  }
  function validateSettings(settings){
    if(!validInteger(settings.width,256,2048,32))return {message:'La largeur doit être comprise entre 256 et 2048 pixels, par pas de 32.',field:width};
    if(!validInteger(settings.height,256,2048,32))return {message:'La hauteur doit être comprise entre 256 et 2048 pixels, par pas de 32.',field:height};
    if(!validInteger(settings.steps,1,100))return {message:'Le nombre d’étapes doit être compris entre 1 et 100.',field:steps};
    if(!Number.isFinite(settings.cfg)||settings.cfg<1||settings.cfg>20)return {message:'La CFG doit être comprise entre 1 et 20.',field:cfg};
    if(!Number.isFinite(settings.denoise)||settings.denoise<0.05||settings.denoise>1)return {message:'Le débruitage doit être compris entre 0,05 et 1.',field:denoise};
    if(settings.seed!==null&&!validInteger(settings.seed,0,4294967295))return {message:'La graine doit être comprise entre 0 et 4 294 967 295, ou rester aléatoire.',field:seed};
    if(!settings.sampler_name)return {message:'Choisissez un échantillonneur.',field:sampler};
    if(!settings.scheduler)return {message:'Choisissez un ordonnanceur.',field:scheduler};
    if(settings.negative_prompt.length>1200)return {message:'Le prompt négatif dépasse 1 200 caractères.',field:negative};
    return null;
  }
  function describeSettings(settings){
    if(!settings||typeof settings!=='object')return 'Réglages par défaut du serveur';
    const parts=[];
    if(Number.isFinite(settings.width)&&Number.isFinite(settings.height))parts.push(settings.width+' × '+settings.height);
    if(Number.isFinite(settings.steps))parts.push(settings.steps+' étapes');
    if(Number.isFinite(settings.cfg))parts.push('CFG '+settings.cfg);
    if(settings.sampler_name)parts.push(settings.sampler_name+(settings.scheduler?'/'+settings.scheduler:''));
    if(Number.isFinite(settings.denoise))parts.push('débruitage '+settings.denoise);
    return parts.join(' · ')||'Réglages par défaut du serveur';
  }
  function previewRows(settings,effectiveSeed){
    const rows=[];
    const add=(label,value)=>{if(value!==undefined&&value!==null&&value!=='')rows.push([label,String(value)]);};
    if(settings&&typeof settings==='object'){
      if(Number.isFinite(settings.width)&&Number.isFinite(settings.height))add('Format',settings.width+' × '+settings.height+' px');
      add('Étapes',settings.steps);
      add('CFG',settings.cfg);
      add('Échantillonneur',settings.sampler_name);
      add('Ordonnanceur',settings.scheduler);
      add('Débruitage',settings.denoise);
      add('Cache',[settings.cache_device,settings.cache_dtype].filter(Boolean).join(' · '));
    }
    add('Graine',Number.isFinite(effectiveSeed)?effectiveSeed:(Number.isFinite(settings?.seed)?settings.seed:null));
    return rows;
  }
  function renderPreviewSettings(settings,effectiveSeed){
    const rows=previewRows(settings,effectiveSeed);
    const signature=JSON.stringify(rows);
    if(signature===previewSettingsSignature)return;
    previewSettingsSignature=signature;
    previewSettings.replaceChildren(...rows.flatMap(([term,value])=>{
      const dt=document.createElement('dt');dt.textContent=term;
      const dd=document.createElement('dd');dd.textContent=value;
      return [dt,dd];
    }));
  }
  function showCachedPreview(state){
    if(!previewCache||previewCache.conversation!==state.conversation)return false;
    const job=state.jobs.find(row=>row.id===previewCache.jobId);
    if(!job||job.state!=='ready')return false;
    previewCache.visible=true;
    if(previewImage.getAttribute('src')!==previewCache.url)previewImage.src=previewCache.url;
    if(previewImage.alt!==job.prompt)previewImage.alt=job.prompt;
    if(download.getAttribute('href')!==previewCache.url)download.href=previewCache.url;
    if(previewCaption.textContent!==job.prompt)previewCaption.textContent=job.prompt;
    renderPreviewSettings(job.settings,job.seed);
    if(previewFigure.hidden)previewFigure.hidden=false;
    if(!previewEmpty.hidden)previewEmpty.hidden=true;
    if(!previewLoading.hidden)previewLoading.hidden=true;
    return true;
  }
  function clearPreview(clearCache=false){
    if(previewCache)previewCache.visible=false;
    previewFigure.hidden=true;
    previewImage.removeAttribute('src');
    download.removeAttribute('href');
    previewCaption.textContent='';
    previewSettings.replaceChildren();
    previewSettingsSignature='';
    if(clearCache)previewCache=null;
  }
  async function showImage(state,job){
    const sequence=++state.previewSequence;
    previewStatus.textContent='Chargement de l’image…';
    try{
      const data=await request(state.conversation,'image',{id:job.id});
      if(!active()||view!==state||sequence!==state.previewSequence)return;
      previewCache={conversation:state.conversation,jobId:job.id,url:'data:image/png;base64,'+data.png,png:String(data.png),visible:true};
      previewImage.src=previewCache.url;
      previewImage.alt=job.prompt;
      download.href=previewCache.url;
      previewCaption.textContent=job.prompt;
      renderPreviewSettings(job.settings,job.seed);
      previewFigure.hidden=false;
      previewEmpty.hidden=true;
      previewLoading.hidden=true;
      previewStatus.textContent='';
    }catch(error){
      if(active()&&view===state&&sequence===state.previewSequence){
        state.previewed=false;
        previewStatus.textContent=error.message;
      }
    }
  }
  const sourceMaxSide=1536,sourceMaxBytes=2*1024*1024;
  function applyJobSource(state,job){
    state.source={kind:'id',id:job.id,url:null,label:'Résultat de la conversation'};
    state.pending=null;
    renderSource(state);
    const sequence=++state.sourceSequence;
    request(state.conversation,'image',{id:job.id}).then(data=>{
      if(view!==state||state.source?.id!==job.id||sequence!==state.sourceSequence)return;
      state.source.url='data:image/png;base64,'+data.png;
      renderSource(state);
    }).catch(failure=>{
      if(view===state&&sequence===state.sourceSequence)formStatus.textContent=failure.message;
    });
  }
  function editFromJob(state,job){
    if(!active()||view!==state)return;
    if(state.mode!=='edit'){
      pendingEditSource={conversation:state.conversation,job};
      showView('images-edit');
    }else applyJobSource(state,job);
  }
  async function loadImageFile(file){
    if(!file)return;
    sourceFile.value='';
    const state=view;
    if(!state||state.mode!=='edit'||state.submitting)return;
    if(!['image/jpeg','image/png'].includes(file.type)){formStatus.textContent='Choisissez une image PNG ou JPEG.';return;}
    if(file.size>16*1024*1024){formStatus.textContent='L’image choisie est trop volumineuse (16 Mio au plus).';return;}
    const sequence=++state.sourceSequence;
    formStatus.textContent='Préparation de l’image…';
    try{
      const bitmap=await createImageBitmap(file);
      const scale=Math.min(1,sourceMaxSide/Math.max(bitmap.width,bitmap.height));
      const width=Math.max(1,Math.round(bitmap.width*scale)),height=Math.max(1,Math.round(bitmap.height*scale));
      const canvas=document.createElement('canvas');
      canvas.width=width;canvas.height=height;
      const context=canvas.getContext('2d');
      if(!context)throw new Error('Le redimensionnement de l’image est indisponible.');
      context.drawImage(bitmap,0,0,width,height);
      bitmap.close?.();
      let quality=0.92,dataUrl=canvas.toDataURL('image/jpeg',quality);
      while(dataUrl.length>Math.ceil(sourceMaxBytes*4/3)+1024&&quality>0.4){
        quality-=0.08;
        dataUrl=canvas.toDataURL('image/jpeg',quality);
      }
      const jpeg=dataUrl.slice(dataUrl.indexOf(',')+1);
      if(jpeg.length>Math.ceil(sourceMaxBytes*4/3))throw new Error('L’image reste trop lourde après compression.');
      if(view!==state||sequence!==state.sourceSequence||!active())return;
      state.source={kind:'file',jpeg,url:dataUrl,name:file.name,label:file.name,width,height};
      state.pending=null;
      renderSource(state);
      formStatus.textContent='Image source prête.';
    }catch(failure){
      if(view!==state||sequence!==state.sourceSequence||!active())return;
      state.source=null;
      renderSource(state);
      formStatus.textContent='Cette image n’a pas pu être préparée. '+String(failure?.message??failure??'').trim();
    }
  }
  function reuseJob(state,job){
    description.value=job.prompt||state.draft||'';
    state.draft=description.value;
    updateDescriptionCount();
    if(job.settings&&typeof job.settings==='object'){
      state.settings={...state.settings,...job.settings};
      if(Number.isFinite(job.seed)){state.settings.seed=job.seed;}
      state.touched=true;
      syncForm(state);
      description.value=job.prompt||'';
      updateDescriptionCount();
    }
    state.pending=null;
    formStatus.textContent='Réglages repris. Vérifiez la description puis créez l’image.';
    description.focus();
  }
  function renderHistory(state){
    const signature=JSON.stringify([state.jobs,Boolean(state.parameters),previewCache?.jobId||'']);
    if(signature===state.signature&&historyRenderedState===state)return;
    state.signature=signature;
    historyRenderedState=state;
    const focused=history.contains(document.activeElement)?document.activeElement.dataset.imageJob:null;
    history.replaceChildren(...state.jobs.map(job=>{
      const row=document.createElement('li');
      row.className='image-history-item';
      const body=document.createElement('div');
      body.className='image-history-text';
      const title=document.createElement('p');
      title.textContent=job.prompt||'Image sans description';
      const meta=document.createElement('span');
      meta.className='image-job-state';
      meta.dataset.state=job.state||'';
      meta.textContent=(job.mode==='edit'?editLabels:labels)[job.state]||String(job.state||'');
      const settingsLine=document.createElement('span');
      settingsLine.className='image-job-settings';
      const seedText=Number.isFinite(job.seed)?' · graine '+job.seed:'';
      settingsLine.textContent=describeSettings(job.settings)+seedText;
      body.append(title,meta,settingsLine);
      row.append(body);
      if(job.state==='ready'||job.state==='failed'){
        const actions=document.createElement('div');
        actions.className='image-history-actions';
        if(job.state==='ready'){
          const show=wsElement('button','Afficher','secondary');
          show.type='button';show.dataset.imageJob=job.id;
          show.onclick=()=>void showImage(state,job);
          actions.append(show);
          const modify=wsElement('button','Modifier','secondary');
          modify.type='button';modify.dataset.imageJob=job.id;
          modify.onclick=()=>editFromJob(state,job);
          actions.append(modify);
        }
        const reuse=wsElement('button',job.state==='ready'?'Réutiliser':'Réessayer','secondary');
        reuse.type='button';reuse.dataset.imageJob=job.id;
        reuse.onclick=()=>reuseJob(state,job);
        actions.append(reuse);
        row.append(actions);
      }
      return row;
    }));
    historyEmpty.hidden=state.jobs.length>0;
    if(focused)history.querySelector('[data-image-job="'+CSS.escape(focused)+'"]')?.focus();
  }
  function schedule(state,delay=1500){
    clearTimeout(timer);
    timer=setTimeout(()=>{if(view===state&&historyView===state.name)void refresh(state);},delay);
  }
  /* Indicateur indéterminé : le serveur n’expose ni pourcentage ni étape
     fiable. Il reste affiché de l’envoi au résultat ou à l’erreur, sans
     osciller à chaque relance. */
  function syncProgress(state){
    if(!state||view!==state||!active()){
      if(!previewProgress.hidden)previewProgress.hidden=true;
      return;
    }
    const waiting=state.jobs.filter(job=>job.state==='queued').length;
    const generating=state.jobs.some(job=>job.state==='running');
    const visible=Boolean(state.submitting||generating||waiting);
    const edit=state.mode==='edit';
    const label=state.submitting&&!generating&&!waiting?'Envoi de la demande…':generating?(edit?'Modification de l’image en cours':'Création de l’image en cours')+(waiting?' · '+waiting+' en attente.':'.'):waiting?(edit?(waiting===1?'Une modification en attente…':waiting+' modifications en attente…'):(waiting===1?'Une image en attente…':waiting+' images en attente…')):(edit?'Modification de l’image…':'Création de l’image…');
    if(previewProgress.hidden===!visible&&previewProgressLabel.textContent===label)return;
    if(previewProgress.hidden!==!visible)previewProgress.hidden=!visible;
    if(previewProgressLabel.textContent!==label)previewProgressLabel.textContent=label;
  }
  function consume(state,data){
    if(!active()||view!==state)return;
    const hadParameters=Boolean(state.parameters);
    const parametersChanged=applyParameters(state,data?.parameters);
    if(state.parameters&&!hadParameters&&parametersChanged)syncForm(state);
    state.jobs=Array.isArray(data?.jobs)?data.jobs:[];
    state.loading=false;
    state.loaded=true;
    previewLoading.hidden=true;
    updateAvailability(state);
    renderHistory(state);
    const cached=Boolean(previewCache&&previewCache.conversation===state.conversation);
    if(!cached&&!state.jobs.some(job=>job.state==='ready'))clearPreview(false);
    const latest=state.jobs[0];
    const running=state.jobs.some(job=>job.state==='queued'||job.state==='running');
    const waiting=state.jobs.filter(job=>job.state==='queued').length;
    const generating=state.jobs.some(job=>job.state==='running');
    previewStatus.textContent=generating
      ? (state.mode==='edit'?'Modification en cours':'Création en cours')+(waiting?' · '+waiting+' en attente':'')+'.'
      : waiting
        ? (state.mode==='edit'?(waiting===1?'Une modification en attente.':waiting+' modifications en attente.'):(waiting===1?'Une image en attente.':waiting+' images en attente.'))
        : '';
    if(!state.previewed){
      if(latest?.state==='ready'){state.previewed=true;void showImage(state,latest);}
      else if(latest?.state==='failed'){
        const ready=state.jobs.find(job=>job.state==='ready');
        if(ready){state.previewed=true;void showImage(state,ready);}
      }
    }else if(state.previewed&&!previewFigure.hidden&&!showCachedPreview(state)){
      if(latest?.state==='ready')void showImage(state,latest);
    }
    if(running)schedule(state,1500);
    else clearTimeout(timer);
    if(!state.jobs.length){clearPreview(false);previewEmpty.hidden=false;}
    syncProgress(state);
  }
  async function refresh(state){
    const sequence=++state.requestSequence;
    state.loading=true;
    /* Le chargement animé ne sert qu’à la première ouverture : les relances
       suivantes gardent la place de l’aperçu et n’alternent plus les états. */
    const firstLoad=!state.loaded&&!state.jobs.length;
    if(firstLoad&&active()&&view===state&&previewFigure.hidden){previewLoading.hidden=false;previewEmpty.hidden=true;}
    try{
      const data=await request(state.conversation,'list');
      if(sequence!==state.requestSequence||view!==state)return;
      state.routeMissing=false;
      consume(state,data);
    }catch(error){
      if(sequence!==state.requestSequence||view!==state)return;
      state.loading=false;
      state.loaded=true;
      previewLoading.hidden=true;
      if(!state.jobs.length)previewEmpty.hidden=false;
      if(error.status===404||/route/i.test(error.message))state.routeMissing=true;
      updateAvailability(state);
      previewStatus.textContent=error.message;
      formStatus.textContent=error.message;
      syncProgress(state);
      if(!state.routeMissing)schedule(state,4000);
    }
  }
  function enterConversation(id,name=historyView){
    if(!personalConversationRecord(id))return;
    if(!imageViews.includes(name))name='images';
    const state=stateFor(name,id);
    if(view&&view!==state)rememberForm(view);
    const samePreview=Boolean(previewCache&&previewCache.conversation===id);
    if(!samePreview)clearPreview(true);
    view=state;
    imagesConversationId=id;
    const record=library.find(conversation=>conversation.id===id);
    conversationLabel.textContent=record?'Conversation : '+record.title:'';
    syncForm(state);
    previewStatus.textContent='';
    formStatus.textContent='';
    state.previewed=false;
    if(!samePreview)clearPreview();
    previewLoading.hidden=state.loaded;
    previewEmpty.hidden=!state.loaded||state.jobs.length>0;
    renderHistory(state);
    updateAvailability(state);
    if(pendingEditSource&&pendingEditSource.conversation===id){
      const job=pendingEditSource.job;
      pendingEditSource=null;
      applyJobSource(state,job);
      formStatus.textContent='Image source choisie. Décrivez la modification puis modifiez l’image.';
    }
    syncProgress(state);
    uiSyncWorkspaceTabs(name);
    void refresh(state);
  }
  function personalConversationRecord(id){
    const record=library.find(conversation=>conversation.id===id);
    return record&&!isCorrection(record)&&!record.project_id&&!record.document_id?record:null;
  }
  function personalConversation(){
    const eligible=conversation=>!isCorrection(conversation)&&!conversation.project_id&&!conversation.document_id;
    const current=library.find(conversation=>conversation.id===currentId);
    if(current&&eligible(current))return current.id;
    const remembered=library.find(conversation=>conversation.id===imagesConversationId&&eligible(conversation));
    if(remembered)return remembered.id;
    if(typeof correctorChatId!=='undefined'){
      const corrected=library.find(conversation=>conversation.id===correctorChatId&&eligible(conversation));
      if(corrected)return corrected.id;
    }
    const personal=library.find(conversation=>eligible(conversation)&&!conversation.archived)||library.find(eligible);
    return personal?.id||null;
  }
  window.kiaraImagesSelectConversation=function(id){
    if(!personalConversationRecord(id)){if(imageViews.includes(historyView))showView('chat');return;}
    imagesConversationId=id;
    if(imageViews.includes(historyView))enterConversation(id,historyView);
  };
  onViewChange({
    before(name){
      if(imageViews.includes(name)&&uiImagesBlocked())return false;
      if(imageViews.includes(historyView)&&name!==historyView){
        rememberForm(view);
        clearTimeout(timer);
        view=null;
      }
    },
    after(name){
      if(imageViews.includes(name)){const conversation=personalConversation();if(conversation)enterConversation(conversation,name);}
    }
  });
  sourceChoose.addEventListener('click',()=>sourceFile.click());
  sourceFile.addEventListener('change',()=>{void loadImageFile(sourceFile.files?.[0]||null);});
  sourceClear.addEventListener('click',()=>{
    if(!view||view.mode!=='edit')return;
    ++view.sourceSequence;
    view.source=null;view.pending=null;
    renderSource(view);
    formStatus.textContent='';
    sourceFile.value='';
  });
  description.addEventListener('input',()=>{
    if(view)view.draft=description.value;
    updateDescriptionCount();
    if(view)view.pending=null;
  });
  for(const field of [negative,width,height,steps,cfg,denoise,seed,sampler,scheduler,cacheDevice,cacheDtype])field.addEventListener('input',()=>{
    if(view){view.touched=true;view.pending=null;view.settings=readSettings(view)||view.settings;syncPresets();}
  });
  seedRandom.addEventListener('change',()=>{
    seed.disabled=seedRandom.checked;
    if(view){view.touched=true;view.pending=null;}
    if(!seedRandom.checked)seed.focus();
  });
  for(const button of pane.querySelectorAll('[data-image-preset]')){
    button.addEventListener('click',()=>{
      const [presetWidth,presetHeight]=button.dataset.imagePreset.split('x');
      width.value=presetWidth;height.value=presetHeight;
      if(view){view.touched=true;view.pending=null;view.settings=readSettings(view)||view.settings;}
      syncPresets();
    });
  }
  reset.addEventListener('click',()=>{
    if(!view?.parameters){formStatus.textContent='Les réglages avancés ne sont pas proposés par ce serveur.';return;}
    view.touched=true;view.pending=null;view.settings={...view.parameters.defaults};
    syncForm(view);
    formStatus.textContent='Réglages par défaut restaurés.';
  });
  refreshButton.addEventListener('click',()=>{if(view)void refresh(view);});
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    const state=view;
    if(!state||state.submitting)return;
    if(!available(state)){formStatus.textContent='La création d’images n’est pas disponible sur ce serveur.';return;}
    if(!connected){formStatus.textContent='Connectez-vous au serveur pour continuer.';return;}
    const edit=state.mode==='edit';
    const prompt=description.value.trim();
    if(!prompt){formStatus.textContent=edit?'Décrivez la modification à appliquer.':'Décrivez l’image à créer.';description.focus();return;}
    if(prompt.length>1200){formStatus.textContent='La description dépasse 1 200 caractères.';description.focus();return;}
    if(edit&&!state.source){formStatus.textContent='Choisissez l’image à modifier.';sourceChoose.focus();return;}
    const settings=readSettings(state);
    if(settings){
      const invalid=validateSettings(settings);
      if(invalid){formStatus.textContent=invalid.message;invalid.field.focus();return;}
    }
    rememberForm(state);
    const source=edit?(state.source.kind==='id'?{id:state.source.id}:{jpeg:state.source.jpeg}):null;
    const signature=JSON.stringify({prompt,settings:settings||null,mode:state.mode,source:source?(source.id||source.jpeg.length):null});
    if(!state.pending||state.pending.signature!==signature)state.pending={signature,request:crypto.randomUUID()};
    const body={action:'create',conversation:state.conversation,request:state.pending.request,prompt};
    if(settings)body.settings=settings;
    if(source)body.source=source;
    const bytes=new TextEncoder().encode(JSON.stringify(body)).length;
    if(bytes>3*1024*1024){formStatus.textContent='La demande est trop volumineuse. Choisissez une image plus légère ou raccourcissez la description.';return;}
    save();
    state.submitting=true;
    state.previewed=false;
    clearPreview(true);
    previewEmpty.hidden=true;
    submit.disabled=true;
    refreshButton.disabled=true;
    formStatus.textContent='Envoi de la demande…';
    previewStatus.textContent='Envoi de la demande…';
    clearTimeout(timer);
    ++state.requestSequence;
    syncProgress(state);
    try{
      const data=await request(state.conversation,'create',{request:state.pending.request,prompt,...(settings?{settings}:{}),...(source?{source}:{})});
      if(view!==state)return;
      if(state.pending?.request===body.request)state.pending=null;
      if(description.value.trim()===prompt){description.value='';state.draft='';updateDescriptionCount();}
      formStatus.textContent=edit?'Demande de modification envoyée. Le résultat apparaîtra ici.':'Demande envoyée. Le rendu apparaîtra ici.';
      consume(state,data);
    }catch(error){
      if(view!==state)return;
      if(error.status===404||/route/i.test(error.message))state.routeMissing=true;
      formStatus.textContent=(edit?'La modification n’a pas pu être envoyée.':'La création n’a pas pu être envoyée.')+' Votre description et vos réglages sont conservés. '+error.message;
      previewStatus.textContent=error.message;
    }finally{
      state.submitting=false;
      if(view===state){updateAvailability(state);syncProgress(state);}
    }
  });
  /* Enregistrement du PNG réellement affiché : commande native du Bureau,
     dialogue d’enregistrement sur le portail, téléchargement sinon. */
  const downloadName='image-kiara.png';
  let savingImage=false;
  function displayedPreview(){
    if(!active()||!view||previewFigure.hidden||!previewCache)return null;
    if(previewCache.conversation!==view.conversation||!previewCache.visible)return null;
    if(!previewCache.png||previewImage.getAttribute('src')!==previewCache.url)return null;
    return {state:view,jobId:previewCache.jobId,png:previewCache.png};
  }
  function nativeInvoke(){
    /* Le pont du parent d'abord : la fenêtre principale du Bureau porte le
       vrai gestionnaire IPC. Dans l'iframe Conversations, le pont injecté
       dans le cadre peut exister mais ne jamais répondre. */
    let frame=null;
    try{frame=window.parent!==window?window.parent:null;}catch{frame=null;}
    if(frame){
      try{
        const parentInvoke=frame.__TAURI__?.core?.invoke;
        if(typeof parentInvoke==='function')return (name,payload)=>parentInvoke.call(frame.__TAURI__.core,name,payload);
      }catch{
        /* Parent inaccessible : le pont du cadre reste le repli. */
      }
    }
    try{
      const own=window.__TAURI__?.core?.invoke;
      if(typeof own==='function')return (name,payload)=>own.call(window.__TAURI__.core,name,payload);
    }catch{
      /* Origine différente ou interface sans pont natif : repli web. */
    }
    return null;
  }
  function pngBytes(base64){
    const binary=atob(base64);
    const bytes=new Uint8Array(binary.length);
    for(let index=0;index<binary.length;index++)bytes[index]=binary.charCodeAt(index);
    return bytes;
  }
  function pngBlob(base64){return new Blob([pngBytes(base64)],{type:'image/png'});}
  function blobDownload(snapshot){
    const url=URL.createObjectURL(pngBlob(snapshot.png));
    try{
      const link=document.createElement('a');
      link.href=url;link.download=downloadName;link.rel='noopener';
      document.body.append(link);link.click();link.remove();
    }finally{
      setTimeout(()=>URL.revokeObjectURL(url),4000);
    }
  }
  async function webSave(snapshot){
    /* Le dialogue doit être ouvert pendant le geste de clic : aucun await
       ne précède cet appel sur le portail. */
    if(window.isSecureContext&&typeof window.showSaveFilePicker==='function'){
      let handle;
      try{
        handle=await window.showSaveFilePicker({suggestedName:downloadName,types:[{description:'Image PNG',accept:{'image/png':['.png']}}]});
      }catch(failure){
        if(failure?.name==='AbortError')return false;
        if(!['SecurityError','NotAllowedError','TypeError'].includes(failure?.name))throw failure;
      }
      if(handle){
        /* Picker ouvert : une erreur d’écriture est explicite, jamais masquée
           par un second téléchargement. */
        const writable=await handle.createWritable();
        try{
          await writable.write(pngBlob(snapshot.png));
          await writable.close();
        }catch(failure){
          try{await writable.abort();}catch{}
          throw failure;
        }
        return 'saved';
      }
    }
    blobDownload(snapshot);
    return 'download';
  }
  function downloadMessage(snapshot,text){
    if(view!==snapshot.state||!previewCache)return;
    if(previewCache.conversation!==view.conversation||previewCache.jobId!==snapshot.jobId)return;
    previewStatus.textContent=text;
  }
  async function saveImagePng(){
    if(savingImage)return;
    const snapshot=displayedPreview();
    if(!snapshot)return;
    const invoke=nativeInvoke(),label=download.textContent;
    savingImage=true;
    download.setAttribute('aria-disabled','true');
    download.setAttribute('aria-busy','true');
    download.textContent='Enregistrement…';
    previewStatus.textContent='';
    let saved=null;
    try{
      if(invoke){
        try{
          if(await invoke('image_enregistrer_png',{nom:downloadName,contenu:snapshot.png}))saved='saved';
        }catch(failure){
          const message=String(failure?.message??failure??'');
          /* Seul un client Tauri antérieur à la commande bascule sur le web. */
          if(!/not found|unknown command|inconnue/i.test(message))throw failure;
          saved=await webSave(snapshot);
        }
      }else{
        saved=await webSave(snapshot);
      }
      if(saved==='download')downloadMessage(snapshot,'Téléchargement lancé.');
      else if(saved==='saved')downloadMessage(snapshot,'Image enregistrée.');
    }catch(failure){
      const detail=String(failure?.message??failure??'').trim()||'Réessayez.';
      downloadMessage(snapshot,'L’image n’a pas pu être enregistrée. '+detail);
    }finally{
      savingImage=false;
      download.removeAttribute('aria-disabled');
      download.removeAttribute('aria-busy');
      download.textContent=label;
    }
  }
  download.addEventListener('click',event=>{
    event.preventDefault();
    void saveImagePng();
  });
  updateDescriptionCount();
  updateAvailability(null);
}

/* Historique permanent : Général puis projets, partagé par la fenêtre Windows et le web privé. */
var uiHistorySidebar=false,uiHistoryProject=null,uiHistorySignature='',uiHistoryGeneralId=null,uiHistoryChatScope='';
function uiHistorySafe(run){
  try{
    const result=run();
    if(result&&typeof result.catch==='function')result.catch(failure=>{if(typeof error==='function')error(failure);});
  }catch(failure){if(typeof error==='function')error(failure);}
}
function uiHistoryState(){
  const contract=window.kiaraProjectConversation;
  if(!contract||typeof contract.historyState!=='function')return null;
  try{const state=contract.historyState();return state&&typeof state==='object'?state:null;}
  catch{return null;}
}
function uiHistoryMatches(c,query,filter){
  if(isCorrection(c))return false;
  if(filter!=='all'&&Boolean(c.archived)!==(filter==='archived'))return false;
  if(!query)return true;
  const text=[c.title||'',...((c.messages||[]).map(m=>m.content||''))].join(' ').toLowerCase();
  return text.includes(query);
}
function uiHistoryProjectRows(project){
  const assigned=library.filter(c=>c.project_id===project.id);
  const known=new Set(assigned.map(c=>c.id.replaceAll('-','')));
  return [
    ...assigned.filter(c=>!isCorrection(c)).map(c=>({c,published:false})),
    ...(project.conversations||[]).filter(c=>!known.has(c.id.replaceAll('-',''))&&!isCorrection(c)).map(c=>({c,published:true}))
  ];
}
function uiHistorySubLabel(text){return wsElement('h3',text,'kiara-history-sublabel');}
async function uiHistorySelectProject(project){
  if(conversationLocked()||uiHistoryState()?.locked)return;
  const contract=window.kiaraProjectConversation;
  if(wsIsAgentProject(project?.id)){
    if(await contract?.selectHistoryProject(project.id))uiHistoryProject=project.id;
  }else{
    if(uiHistoryState()?.active&&!(await contract.selectHistoryProject(null)))return;
    uiHistoryProject=project?.id??null;
    if(!project){
      const personal=library.filter(c=>!c.project_id&&!c.archived&&!isCorrection(c));
      const record=personal.find(c=>c.id===uiHistoryGeneralId)||personal[0];
      if(record&&record.id!==currentId){uiCloseSidebar(false);openHistoryRecord(record);}
      if(!record&&wsCurrent()?.project_id)$('new').click();
    }
  }
  if(historyView!=='chat'&&historyView!=='corrector')showView('chat');
  uiHistorySignature='';uiHistoryRender(true);
}
function uiHistoryAssistant(panel,project,state,query,filter){
  if(!state?.active||state.projectId!==project.id||filter==='archived')return;
  panel.append(uiHistorySubLabel('Assistant'));
  if(state.loading){
    const loading=wsElement('p','Chargement des échanges…','muted kiara-history-empty');
    loading.setAttribute('role','status');panel.append(loading);return;
  }
  if(state.failed){
    panel.append(wsElement('p','Les échanges de l’assistant ne sont pas disponibles.','muted kiara-history-empty'));
    const retry=wsElement('button','Réessayer','secondary kiara-history-retry');retry.type='button';
    retry.onclick=()=>uiHistorySafe(()=>window.kiaraProjectConversation.retryHistoryThreads());
    panel.append(retry);return;
  }
  const threads=(state.threads||[]).filter(thread=>!query||String(thread.title||'').toLowerCase().includes(query));
  if(!threads.length){
    panel.append(wsElement('p','Aucun échange avec l’assistant.','muted kiara-history-empty'));return;
  }
  const list=wsElement('div',undefined,'kiara-history-thread-list');
  for(const thread of threads){
    const button=wsElement('button',undefined,'conversation-item kiara-history-assistant-item');
    button.type='button';button.dataset.historyThread=thread.id;
    button.disabled=Boolean(state.locked)||conversationLocked();
    button.append(wsElement('span',thread.title||'Échange sans titre'));
    if(thread.selected){button.classList.add('selected');button.setAttribute('aria-current','true');}
    button.onclick=()=>{if(!button.disabled&&window.kiaraProjectConversation.openHistoryThread(thread.id))uiCloseSidebar(false);};
    const row=wsElement('div',undefined,'kiara-history-thread');row.append(button);list.append(row);
  }
  panel.append(list);
}
function uiHistoryRender(force=false){
  if(!uiHistorySidebar)return;
  const nav=document.querySelector('.kiara-history .history-navigation');
  const list=$('conversation-list');
  const grid=$('kiara-history-projects');
  if(!nav||!list||!grid)return;
  const corrector=typeof historyView!=='undefined'&&historyView==='corrector';
  nav.classList.toggle('is-corrector',corrector);
  if(corrector){nav.classList.remove('has-unlisted-assistant');list.hidden=false;uiHistorySignature='';return;}
  const state=uiHistoryState();
  if(state?.active)uiHistoryProject=state.projectId;
  const current=wsCurrent();
  const scope=JSON.stringify([current?.id,current?.project_id]);
  if(state?.active)uiHistoryChatScope='';
  else if(current&&scope!==uiHistoryChatScope&&(!current.project_id||ws.data)){
    uiHistoryChatScope=scope;
    uiHistoryProject=current.project_id||null;
  }
  if(current&&!current.project_id&&!isCorrection(current))uiHistoryGeneralId=current.id;
  const query=($('search-conversations')?.value||'').toLowerCase().trim();
  const filter=$('conversation-filter')?.value||'active';
  const projects=(ws.data?.projects||[]).filter(project=>!project.archived);
  if(uiHistoryProject&&!projects.some(project=>project.id===uiHistoryProject))uiHistoryProject=null;
  nav.classList.toggle('has-unlisted-assistant',Boolean(state?.active&&!uiHistoryProject));
  const general=$('kiara-history-general-title');
  const personalScope=!uiHistoryProject&&!state?.active&&!current?.project_id;
  general.setAttribute('aria-pressed',String(personalScope));
  general.disabled=Boolean(conversationLocked()||state?.locked);
  list.hidden=!personalScope;
  const signature=JSON.stringify([
    query,filter,currentId,Boolean(conversationLocked()),uiHistoryProject,
    library.map(c=>[c.id,c.title,Boolean(c.archived),c.project_id||'',(c.messages||[]).length]),
    projects.map(p=>[p.id,p.title,p.code||'',p.project_kind||'',(p.conversations||[]).map(c=>[c.id,c.title,Boolean(c.archived)])]),
    state
  ]);
  if(!force&&signature===uiHistorySignature)return;
  const active=document.activeElement;
  const focusedThread=active?.closest?.('[data-conversation-id]')?.dataset.conversationId;
  const focusedProject=active?.closest?.('[data-history-project]')?.dataset.historyProject;
  const focusedAssistant=active?.closest?.('[data-history-thread]')?.dataset.historyThread;

  grid.replaceChildren();
  for(const [index,project] of projects.entries()){
    const selected=project.id===uiHistoryProject;
    const panelId='kiara-history-project-panel-'+index;
    const item=wsElement('div',undefined,'kiara-history-project'+(selected?' selected':''));
    item.dataset.projectDrop=project.id;item.setAttribute('role','listitem');
    const card=wsElement('button',undefined,'kiara-history-project-card');card.type='button';
    card.dataset.historyProject=project.id;
    card.disabled=general.disabled;
    card.setAttribute('aria-expanded',String(selected));if(selected)card.setAttribute('aria-controls',panelId);
    card.title='Afficher l’historique de '+project.title;
    card.append(wsElement('span',project.title,'kiara-history-project-title'));
    if(project.code)card.append(wsElement('span',project.code,'kiara-history-project-code'));
    card.onclick=()=>uiHistorySafe(()=>uiHistorySelectProject(project));
    item.append(card);grid.append(item);
    if(!selected)continue;
    const panel=wsElement('div',undefined,'kiara-history-project-panel');
    panel.id=panelId;panel.setAttribute('role','region');
    panel.setAttribute('aria-label','Historique de '+project.title);
    panel.dataset.projectDrop=project.id;
    const rows=uiHistoryProjectRows(project).filter(({c})=>uiHistoryMatches(c,query,filter));
    panel.append(uiHistorySubLabel('Discussions'));
    if(rows.length){
      const threads=wsElement('div',undefined,'kiara-history-thread-list');
      for(const {c,published} of rows){
        const button=wsConversationButton(c,published);
        const open=button.onclick;
        button.onclick=()=>uiHistorySafe(async()=>{
          const contract=window.kiaraProjectConversation;
          if(contract?.active&&!(await contract.selectHistoryProject(null)))return;
          uiCloseSidebar(false);
          return open.call(button);
        });
        const row=wsElement('div',undefined,'kiara-history-thread');row.append(button);threads.append(row);
      }
      panel.append(threads);
    }else{
      panel.append(wsElement('p',query?'Aucune discussion trouvée.':'Aucune discussion enregistrée pour ce projet.','muted kiara-history-empty'));
    }
    uiHistoryAssistant(panel,project,state,query,filter);
    panel.append(wsButton('Ouvrir le projet',async()=>{
      if(wsUsesUnifiedProjectPage()&&wsIsAgentProject(project.id))return uiOpenProjectWorkspace(wsProjectPage(project.id));
      await wsSelectProject(project.id);showView('projects');
    }));
    grid.append(panel);
  }
  if(!projects.length){
    const catalogue=ws.data?.project_catalogue?.state;
    const text=!ws.data?'Chargement des projets…':catalogue==='unavailable'?'Projets indisponibles.':catalogue==='forbidden'?'Aucun projet accessible.':'Aucun projet actif.';
    grid.append(wsElement('p',text,'muted kiara-history-empty'));
  }
  uiHistorySignature=signature;

  const restore=(selector,data,value)=>value?[...nav.querySelectorAll(selector)].find(node=>node.dataset[data]===value):null;
  const target=(focusedThread&&restore('[data-conversation-id]','conversationId',focusedThread))
    ||(focusedAssistant&&restore('[data-history-thread]','historyThread',focusedAssistant))
    ||(focusedProject&&restore('[data-history-project]','historyProject',focusedProject));
  if(target&&target!==document.activeElement)target.focus({preventScroll:true});
  const selectedEntry=nav.querySelector('.conversation-item.selected,[data-history-project].kiara-history-project-card[aria-expanded="true"]');
  (target||selectedEntry)?.scrollIntoView({block:'nearest',inline:'nearest'});
}
(function uiHistoryMount(){
  if(!uiCompactChat||platformCapabilities.platform==='android')return;
  const menu=document.querySelector('.conversation-history-menu');
  const nav=menu?.querySelector('.history-navigation');
  const sidebar=document.querySelector('.sidebar');
  const list=$('conversation-list');
  if(!menu||!nav||!sidebar||!list)return;
  const region=wsElement('div',undefined,'kiara-history');region.id='kiara-history';
  region.setAttribute('role','region');region.setAttribute('aria-label','Historique des conversations');
  const before=sidebar.querySelector('.sidebar-settings')||sidebar.querySelector('.sidebar-bottom');
  sidebar.insertBefore(region,before||null);
  region.append(nav);
  document.body.dataset.kiaraHistorySidebar='true';
  menu.hidden=true;menu.setAttribute('aria-hidden','true');
  nav.classList.add('kiara-history-navigation');
  const search=nav.querySelector('.history-search');
  const general=wsElement('section',undefined,'kiara-history-section kiara-history-general');
  general.setAttribute('aria-labelledby','kiara-history-general-title');
  const generalTitle=wsElement('button','Général','kiara-history-general-button');generalTitle.id='kiara-history-general-title';
  generalTitle.type='button';generalTitle.setAttribute('aria-controls','conversation-list');
  generalTitle.onclick=()=>uiHistorySafe(()=>uiHistorySelectProject(null));
  general.append(generalTitle);list.remove();general.append(list);
  const unassigned=wsElement('div','Sans projet','conversation-drop-none');unassigned.dataset.projectDrop='none';general.append(unassigned);
  const projects=wsElement('section',undefined,'kiara-history-section kiara-history-projects-section');
  projects.setAttribute('aria-labelledby','kiara-history-projects-title');
  const projectsTitle=wsElement('h2','Projets','section-label');projectsTitle.id='kiara-history-projects-title';
  const grid=wsElement('div',undefined,'kiara-history-projects');grid.id='kiara-history-projects';grid.setAttribute('role','list');
  projects.append(projectsTitle,grid);
  if(search){nav.insertBefore(general,search.nextSibling);nav.insertBefore(projects,general.nextSibling);}
  else{nav.prepend(projects);nav.prepend(general);}
  $('ws-sidebar-projects')?.setAttribute('hidden','');
  $('ui-sidebar-toggle')?.setAttribute('aria-controls','kiara-history');
  uiHistorySidebar=true;
  const legacyDraw=typeof wsDrawSidebarProjects==='function'?wsDrawSidebarProjects:null;
  if(legacyDraw)wsDrawSidebarProjects=function(){if(uiHistorySidebar){uiHistoryRender();return;}legacyDraw();};
  document.addEventListener('kiara:project-history-change',()=>{uiHistorySignature='';uiHistoryRender(true);});
  $('search-conversations').addEventListener('input',()=>uiHistoryRender());
  $('conversation-filter').addEventListener('change',()=>uiHistoryRender());
  drawLibrary();
})();
/* Lecture à côté de la conversation : source ou jalon, sans élargir le texte. */
function uiReadBeside(view={}){
  const side=$('ws-side');
  if(!side||!window.wsElement)return false;
  if(side.hidden&&document.activeElement instanceof HTMLElement&&!side.contains(document.activeElement))window.kiaraReadReturn=document.activeElement;
  const title=$('ws-side-title'),body=$('ws-side-text');
  if(title)title.textContent=view.title||'Lecture';
  if(body){
    body.replaceChildren();
    for(const line of (view.lines||[]).filter(line=>typeof line==='string'&&line.trim()))body.append(wsElement('p',line));
    if(view.key)body.append(wsElement('p','Repère · '+view.key,'muted'));
    if(view.href){
      const link=wsElement('a','Ouvrir dans le projet');link.href=view.href;
      if(view.target)link.target=view.target;
      body.append(link);
    }
    if(view.action&&typeof view.action.run==='function'){
      const action=wsElement('button',view.action.label||'Ouvrir','secondary');action.type='button';
      action.onclick=()=>{try{const result=view.action.run();if(result&&typeof result.catch==='function')result.catch(failure=>error(failure));}catch(failure){error(failure);}};
      body.append(action);
    }
  }
  side.hidden=false;side.scrollTop=0;
  return true;
}
window.kiaraReadBeside=uiReadBeside;

/* Recherche dans l'échange : tous les messages, y compris ceux hors de la
   fenêtre paginée. L'historique reste affiché ; la fermeture restitue la vue. */
(function uiConversationSearch(){
  const menu=$('ui-conversation-menu'),openButton=$('find-in-conversation');
  const panel=$('conversation-search'),field=$('conversation-search-query');
  const count=$('conversation-search-count'),prev=$('conversation-search-prev'),next=$('conversation-search-next'),close=$('conversation-search-close');
  if(!menu||!openButton||!panel||!field||!count||!prev||!next||!close)return;
  let matches=[],position=-1,origin=null,conversation=null,expanded=0;
  const normalize=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('fr');
  function currentArticle(index){
    const box=$('messages');
    return [...box.querySelectorAll(':scope > .message[data-message-index]')]
      .find(article=>article.dataset.messageIndex===String(index))||null;
  }
  function clearMarks(){
    for(const node of $('messages').querySelectorAll('.chat-search-current'))node.classList.remove('chat-search-current');
  }
  function build(){
    const query=normalize(field.value.trim());
    matches=query?messages.map((message,index)=>({index,text:normalize(message.content)})).filter(item=>item.text.includes(query)):[];
    position=matches.length?-1:0;
    count.textContent=!query?'':matches.length?(matches.length===1?'1 résultat':matches.length+' résultats'):'Aucun résultat';
    prev.disabled=next.disabled=!matches.length;
    return matches.length;
  }
  function reveal(delta){
    if(!matches.length)return;
    position=position<0?(delta<0?matches.length-1:0):(position+delta+matches.length)%matches.length;
    const target=matches[position];
    if(target.index<messageWindowStart&&typeof drawMessages==='function'){
      messageWindowStart=target.index;expanded++;
      $('messages').scrollTop=0;drawMessages();
    }
    const article=currentArticle(target.index);
    if(!article)return;
    clearMarks();article.classList.add('chat-search-current');article.tabIndex=-1;
    article.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
    article.focus({preventScroll:true});
    count.textContent=(position+1)+' sur '+matches.length;
  }
  function reset(){
    clearMarks();field.value='';field.removeAttribute('aria-invalid');count.textContent='';prev.disabled=next.disabled=true;
    if(origin&&conversation===currentId){
      if(expanded){messageWindowStart=origin.start;drawMessages();}
      $('messages').scrollTop=origin.top;
    }
    origin=null;expanded=0;matches=[];position=-1;conversation=null;
    panel.hidden=true;
  }
  function open(){
    if(document.body.dataset.projectConversation==='true')return;
    if(!panel.hidden)reset();
    origin={start:messageWindowStart,top:$('messages').scrollTop};
    conversation=currentId;panel.hidden=false;menu.open=false;
    field.value='';count.textContent='';prev.disabled=next.disabled=true;
    field.focus();
  }
  openButton.addEventListener('click',open);
  field.addEventListener('input',()=>{if(currentId!==conversation){reset();return;}build();});
  field.addEventListener('keydown',event=>{
    if(event.key==='Enter'){event.preventDefault();if(!matches.length&&!build())return;reveal(event.shiftKey?-1:1);}
  });
  prev.addEventListener('click',()=>reveal(-1));
  next.addEventListener('click',()=>reveal(1));
  function closeSearch(){reset();menu.querySelector('summary')?.focus({preventScroll:true});}
  close.addEventListener('click',closeSearch);
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!panel.hidden&&(panel.contains(document.activeElement)||document.activeElement?.classList.contains('chat-search-current'))){event.preventDefault();closeSearch();}
  });
  const renderSearch=render;
  render=function(){
    if(!panel.hidden&&conversation!==currentId){origin=null;expanded=0;reset();}
    renderSearch();
  };
})();

uiConversationImages();
