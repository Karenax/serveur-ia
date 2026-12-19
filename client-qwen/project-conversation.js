/* The project assistant uses the Conversations composer and the existing thread API. */
(() => {
  const threadPath = '/api/v1/workspace/assistant-threads';
  const composer = $('composer'), prompt = $('prompt');
  const transcript = $('messages');
  const personalPlaceholder = prompt.placeholder;
  const workspace = document.querySelector('[data-view="chat"]');
  const controls = wsElement('div', undefined, 'project-conversation-controls');
  controls.id = 'project-conversation-controls';
  const shellToolbar = workspace.querySelector('.conversation-toolbar');
  const region = wsElement('section', undefined, 'project-conversation-messages');
  region.setAttribute('aria-label', 'Conversation de projet');
  region.setAttribute('aria-live', 'polite');
  const toggle = shellToolbar ? null : wsElement('button', 'Assistant de projet', 'secondary');
  toggle?.setAttribute('aria-controls', controls.id);
  const project = wsElement('select'), saved = wsElement('select');
  const temporary = wsElement('input'); temporary.type = 'checkbox'; temporary.checked = true;
  const includeEvidence = wsElement('input'); includeEvidence.type = 'checkbox'; includeEvidence.checked = true;
  const status = wsElement('span'); status.setAttribute('role', 'status');
  const newThread = wsElement('button', 'Nouvel échange', 'secondary');
  const retrySave = wsElement('button', 'Réessayer l’enregistrement', 'secondary');
  const saveCopy = wsElement('button', 'Enregistrer une copie', 'secondary');
  const reopenSaved = wsElement('button', 'Relire la version enregistrée', 'secondary');
  const prepareProject = wsElement('button', 'Relier les sources du projet', 'secondary');
  for (const button of [newThread, retrySave, saveCopy, reopenSaved, prepareProject]) button.type = 'button';
  function label(text, input) {
    const element = wsElement('label', text); element.append(input); return element;
  }
  const options = wsElement('details', undefined, 'menu project-conversation-options');
  const optionsSummary = wsElement('summary', '···');
  optionsSummary.setAttribute('aria-label', "Options de l'assistant de projet");
  optionsSummary.title = "Options de l'assistant de projet";
  const optionsBody = wsElement('div', undefined, 'menu-body');
  options.append(optionsSummary, optionsBody);
  const evidenceLabel = label('Inclure les sources à confirmer ', includeEvidence);
  const recovery = wsElement('div', undefined, 'project-conversation-recovery');
  recovery.append(prepareProject, retrySave, saveCopy, reopenSaved);
  const projectLabel = label('Projet ', project), temporaryLabel = label('Éphémère ', temporary);
  const savedLabel = label('Conversations enregistrées ', saved);
  const historyMenu = shellToolbar?.querySelector('.conversation-history-menu');
  const historyNavigation = historyMenu?.querySelector('.history-navigation') || document.querySelector('.history-navigation');
  project.id = 'conversation-project';
  if (shellToolbar) {
    project.add(new Option('Conversation personnelle', 'personal'));
    const scope = wsElement('div', undefined, 'conversation-project-scope');
    temporaryLabel.title = 'Ne pas enregistrer les échanges de projet';
    scope.append(projectLabel, temporaryLabel);
    shellToolbar.insertBefore(scope, shellToolbar.querySelector('.model-choice'));
    (historyNavigation || historyMenu || controls).append(savedLabel);
    savedLabel.classList.add('project-history-choice');
    $('composerOptionsMenu').append(evidenceLabel);
    shellToolbar.after(controls);
  } else {
    const toolbar = wsElement('div', undefined, 'project-conversation-switch');
    toggle.type = 'button';
    toolbar.append(toggle);
    workspace.prepend(toolbar, controls);
    controls.append(projectLabel, temporaryLabel, newThread, savedLabel, options);
    optionsBody.append(evidenceLabel);
  }
  controls.append(status, recovery);
  transcript.append(region);
  let active = false, opening = false, pending = false, controller = null, thread = null;
  let targets = null, loadingProjects = null, workspaceProjects = '';
  let personalScroll = null, historyThreads = [], historyThreadsScope = null;
  let historyLoading = false, historyFailed = false, historySignature = '';
  const fresh = ephemeral => ({ephemeral, id:null, revision:0, project:project.value, messages:[], draft:'', unsaved:false});
  const drafts = new Map();
  window.kiaraProjectConversation = {
    get active(){return active;},
    syncChatScope,
    historyState,
    selectHistoryProject,
    openHistoryThread,
    retryHistoryThreads,
    async openWindowsSource(sourceId, excerpt) {
      await api('/client/project-session', {});
      return openSource({source_id:sourceId,excerpt});
    }
  };
  function draftKey(value) {
    return value.id ? 'project-thread:'+value.id : 'project-draft:'+value.project;
  }
  function rememberDraft() {
    if (!active || !thread) return;
    thread.draft = prompt.value;
    if (thread.ephemeral) drafts.set(thread.project, thread.draft);
    else uiComposerRemember(draftKey(thread), thread.draft);
  }
  prompt.addEventListener('input', rememberDraft);

  async function request(path, options = {}) {
    const headers = new Headers(options.headers);
    if (platformCapabilities.platform === 'android') headers.set('Authorization', 'Bearer '+config.key);
    const response = await fetch(path, {credentials:'same-origin', ...options, headers});
    if (!response.ok) {
      const info = await response.json().catch(() => ({}));
      const detail = typeof info.detail === 'string' ? info.detail : info.error?.message;
      throw Object.assign(new Error(detail || 'Le service de projets ne répond pas.'), {status:response.status});
    }
    return response;
  }
  function validSourceId(id) {
    return typeof id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(id);
  }
  let sourceRequest;
  wsSourceDialog.addEventListener('close', () => {
    if (!wsSourceDialog.open) sourceRequest?.abort();
  });
  async function openSource(citation) {
    const heading = citation.reference ? 'Source '+citation.reference : 'Source du projet';
    const title = wsElement('h2', heading); title.id = 'fred-source-title';
    const content = wsElement('div');
    const close = wsButton('Fermer', () => wsSourceDialog.close());
    close.autofocus = true;
    const header = wsElement('div', undefined, 'project-source-header');
    header.append(title, close);
    if (citation.excerpt) content.append(wsElement('blockquote', citation.excerpt, 'fred-source-passage'));
    const hasLink = sourceLinks(content, citation, true);
    sourceRequest?.abort();
    const controller = new AbortController();
    sourceRequest = controller;
    wsSourceDialog.replaceChildren(header, content);
    if (!wsSourceDialog.open) wsSourceDialog.showModal();
    wsSourceDialog.scrollTop = 0;
    if (!validSourceId(citation.source_id)) {
      if (!hasLink) content.append(wsElement('p', 'La source complète est indisponible.', 'muted'));
      return;
    }
    const state = wsElement('p', 'Chargement de la source…', 'muted');
    state.setAttribute('role', 'status'); content.append(state);
    try {
      const source = await (await request('/v1/sources/'+encodeURIComponent(citation.source_id), {
        signal:controller.signal
      })).json();
      if (controller.signal.aborted) return;
      const sourceTitle = source.metadata?.subject || source.metadata?.filename;
      if (sourceTitle) title.textContent = citation.reference ? heading+' · '+sourceTitle : sourceTitle;
      const extracts = (source.artifacts || []).filter(item => typeof item.text === 'string' && item.text.trim());
      state.textContent = extracts.length ? '' : 'Aucun texte extrait supplémentaire.';
      for (const extract of extracts) content.append(wsElement('pre', extract.text, 'fred-source-passage'));
      const sourceId = encodeURIComponent(citation.source_id);
      const originalPath = source.metadata?.note_version_id
        ? '/api/v1/workspace/sources/'+sourceId+'/original'
        : '/v1/sources/'+sourceId+'/raw';
      const filename = String(source.metadata?.filename || '').split(/[\\/]/).pop().replace(/[\x00-\x1f\x7f<>:"|?*\u202a-\u202e\u2066-\u2069]/g,'_')
          .trim().replace(/[. ]+$/,'').replace(/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?=\.|$)/i,'_$1') || 'source-'+citation.source_id;
      const download = platformCapabilities.platform === 'android'
        ? wsButton('Télécharger l’original', () => androidRequireBridge().downloadProjectOriginal(originalPath, filename))
        : wsElement('a', 'Télécharger l’original');
      if (download instanceof HTMLAnchorElement) {
        download.href = (config.web_prefix || '')+originalPath;
        download.download = filename;
      }
      content.append(download);
    } catch (failure) {
      if (!controller.signal.aborted) state.textContent = failure.message;
    }
  }
  const json = (method, value, signal) => ({method, signal, headers:{'Content-Type':'application/json'}, body:JSON.stringify(value)});
  let threadListVersion = 0;
  async function refreshThreads() {
    const version = ++threadListVersion;
    const projectId = project.value;
    const scope = projectId ? '&project_id='+encodeURIComponent(projectId) : '';
    historyLoading = true; historyFailed = false;
    historyThreadsScope = projectId;
    historyThreads = [];
    saved.replaceChildren(new Option('Chargement…', ''));
    update();
    try {
      const {items} = projectId.startsWith('erp:') ? {items:[]} :
        await (await request(threadPath+'?limit=100'+scope)).json();
      if (version !== threadListVersion) return;
      historyThreads = items.map(item => ({id:item.id, title:item.title}));
      saved.replaceChildren(new Option(items.length ? 'Rouvrir une conversation…' : 'Aucune conversation enregistrée', ''));
      saved.options[0].disabled = true;
      for (const item of items) saved.add(new Option(item.title, item.id));
      selectThreadInHistory();
    } catch (failure) {
      if (version !== threadListVersion) return;
      historyThreads = []; historyFailed = true;
      saved.replaceChildren(new Option('Conversations indisponibles', ''));
      throw failure;
    } finally {
      if (version === threadListVersion) { historyLoading = false; update(); }
    }
  }
  function historyState() {
    return {
      active,
      projectId: project.selectedOptions[0]?.dataset.erpId || null,
      target: project.value,
      loading: active && historyLoading && historyThreadsScope === project.value,
      failed: active && historyFailed && historyThreadsScope === project.value,
      locked: historyLockedState(),
      threads: active && historyThreadsScope === project.value
        ? historyThreads.map(item => ({id:item.id, title:item.title, selected:item.id === thread?.id})) : []
    };
  }
  function emitHistoryChange() {
    if (!window.kiaraProjectConversation) return;
    const state = historyState(), signature = JSON.stringify(state);
    if (signature === historySignature) return;
    historySignature = signature;
    document.dispatchEvent(new CustomEvent('kiara:project-history-change', {detail:state}));
  }
  async function selectHistoryProject(erpId) {
    if (historyLockedState()) return false;
    if (erpId == null) {
      return leave(false);
    }
    if (!projectAssistantAvailable()) return false;
    await ensureProjects();
    if (historyLockedState()) return false;
    const option = [...project.options].find(item => item.dataset.erpId === erpId);
    if (!option) throw new Error('Ce projet est indisponible. Vérifiez votre accès au projet.');
    if (active && option.value === thread.project) return true;
    if (!active) return open(erpId, undefined, false);
    return applyProjectSelection(option.value);
  }
  function openHistoryThread(id) {
    if (!active || !id || historyLockedState() || historyLoading || historyThreadsScope !== project.value) return false;
    if (thread?.id === id || !historyThreads.some(item => item.id === id)) return false;
    if (historyMenu) historyMenu.open = false;
    void loadThread(id);
    return true;
  }
  function retryHistoryThreads() {
    if (!active || historyLoading || historyLockedState()) return false;
    void refreshThreads().catch(error);
    return true;
  }
  function selectThreadInHistory() {
    saved.value = [...saved.options].some(option => option.value === thread.id) ? thread.id : '';
  }
  function element(tag, props, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props || {})) {
      if (name === 'onClick') node.addEventListener('click', value);
      else if (name !== 'key') node.setAttribute(name === 'className' ? 'class' : name, value);
    }
    node.append(...children);
    return node;
  }
  function glyph(size, ...paths) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    for (const [name, value] of Object.entries({width:size, height:size, viewBox:'0 0 24 24', fill:'none',
      stroke:'currentColor', 'stroke-width':1.7, 'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true'})) {
      svg.setAttribute(name, value);
    }
    for (const d of paths) {
      const path = document.createElementNS(ns, 'path');
      path.setAttribute('d', d); svg.append(path);
    }
    return svg;
  }
  function sourceActions(card, citation) {
    const {citationSourceUrl, isNoteVersionUrl} = globalThis.kiaraProjectCitations;
    sourceLinks(card, citation, false);
    if (validSourceId(citation.source_id)) {
      card.append(element('button', {type:'button', className:'chat-text-button',
        onClick: () => void openSource(citation).catch(error)}, 'Examiner la preuve'));
      if (!isNoteVersionUrl(citationSourceUrl(citation))) {
        const download = element('a', {className:'chat-source-download',
          href:(config.web_prefix || '')+'/v1/sources/'+encodeURIComponent(citation.source_id)+'/raw', download:''},
          glyph(13, 'M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4'), 'Télécharger la source originale');
        card.append(download);
      }
    }
  }
  function sourceLinks(container, citation, inDialog) {
    const links = globalThis.kiaraProjectCitations;
    if (!links) return false;
    const {citationSourceUrl, citationReaderUrl, citationAudioUrl, citationLocatorText, isNoteVersionUrl} = links;
    const url = citationSourceUrl(citation), reader = citationReaderUrl(citation);
    const prefix = config.web_prefix || '';
    const locator = citation.locator && citationLocatorText(citation.locator);
    if (locator) container.append(wsElement('p', locator));
    const openInDialog = reader !== url && platformCapabilities.platform !== 'web' && validSourceId(citation.source_id);
    if (reader && !(inDialog && openInDialog)) {
      const link = element('a', {className:inDialog ? '' : 'chat-source-download', href:prefix+reader, target:'_blank', rel:'noreferrer'},
        isNoteVersionUrl(url) ? 'Ouvrir la version citée' : 'Consulter la source citée');
      if (openInDialog) {
        link.addEventListener('click', event => {
          if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
          event.preventDefault(); void openSource(citation).catch(error);
        });
      }
      container.append(link);
    }
    const audio = citationAudioUrl(citation);
    if (audio) container.append(element('audio', {src:prefix+audio, 'aria-label':'Audio de la citation', controls:'', preload:'metadata'}));
    return Boolean(reader || audio);
  }
  function projectMessage(message) {
    const article = element('article', {className:'project-reply chat-msg '+message.role});
    const bubble = wsElement('div', undefined, 'chat-bubble');
    if (message.role === 'user') {
      article.append(wsElement('div', message.project || project.selectedOptions[0]?.dataset.code || '', 'chat-message-label'), bubble);
      bubble.textContent = message.text;
      return article;
    }
    article.append(element('div', {className:'chat-message-label'}, glyph(13, 'm12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z'), ' Assistant'), bubble);
    const actions = wsElement('div', undefined, 'chat-reply-actions');
    const citations = message.citations || [];
    const sources = wsElement('div', undefined, 'chat-sources');
    const chevron = element('span', {className:'chat-chevron'}, glyph(12, 'm9 5 7 7-7 7'));
    const toggleSources = element('button', {type:'button', className:'chat-text-button', 'aria-expanded':'false'},
      glyph(14, 'M3 6V4h7l2 3h9v13H3z'), citations.length + (citations.length > 1 ? ' sources' : ' source'), chevron);
    const citationsByReference = new Map(citations.map(citation => [citation.reference, citation]));
    function showSources(open) {
      toggleSources.setAttribute('aria-expanded', String(open));
      chevron.classList.toggle('open', open);
      sources.hidden = !open;
    }
    function selectSource(reference) {
      const citation = citationsByReference.get(reference);
      if (citation) void openSource(citation).catch(error);
    }
    bubble.append(globalThis.kiaraProjectMarkdown(message.text, [...citationsByReference.keys()], selectSource, element));
    let copyTimer;
    const copyLabel = document.createTextNode('Copier');
    const copy = element('button', {type:'button', className:'chat-text-button chat-copy', 'aria-label':'Copier la réponse',
      onClick: async () => {
        try { await copyText(message.text); copyLabel.textContent = 'Copié'; }
        catch { copyLabel.textContent = 'Copie indisponible'; }
        clearTimeout(copyTimer);
        copyTimer = setTimeout(() => { copyLabel.textContent = 'Copier'; }, 2000);
      }}, glyph(13, 'M8 8h12v12H8z', 'M16 8V4H4v12h4'), copyLabel);
    if (citations.length) {
      actions.append(toggleSources);
      toggleSources.addEventListener('click', () => {
        showSources(sources.hidden);
        for (const card of sources.children) card.open = false;
      });
    }
    actions.append(copy); article.append(actions);
    citations.forEach((citation, i) => {
      const validated = citation.level === 'validated';
      const label = validated ? (citation.validation_mode === 'default' ? 'Retenue par défaut'
        : citation.validation_mode === 'human' ? 'Confirmation humaine' : 'Information retenue') : 'Source à confirmer';
      const card = wsElement('details');
      card.append(element('summary', null,
        wsElement('span', citation.reference || i+1, 'chat-reference '+(validated ? 'validated' : 'proposed')),
        element('span', null, label, wsElement('small', citation.project_code))),
        wsElement('p', citation.excerpt));
      sourceActions(card, citation);
      sources.append(card);
    });
    if (citations.length) { showSources(false); article.append(sources); }
    return article;
  }
  function render() {
    region.replaceChildren();
    region.classList.toggle('is-empty', !thread.messages.length && !thread.partial && !thread.warnings?.length);
    if (region.classList.contains('is-empty')) {
      const empty = wsElement('div', undefined, 'empty');
      empty.append(wsElement('h2', 'Posez une question sur le projet'));
      region.append(empty);
    }
    for (const message of thread.messages) {
      if (globalThis.kiaraProjectMarkdown) {
        region.append(projectMessage(message));
        continue;
      }
      const {article} = draw({role:message.role,content:message.text},region);
      if (message.citations?.length) {
        const evidence = wsElement('details');
        evidence.append(wsElement('summary', 'Sources'));
        for (const source of message.citations) {
          const item = wsElement('p', source.excerpt || source.project_code || 'Source du projet');
          if (validSourceId(source.source_id)) {
            if (['android','windows'].includes(platformCapabilities.platform)) {
              item.append(' ', wsButton('Voir la source', () => openSource(source)));
            } else {
              const link = wsElement('a', 'Voir la source');
              link.href = (config.web_prefix || '') + '/app/sources?source='+encodeURIComponent(source.source_id);
              link.target = '_blank'; link.rel = 'noopener';
              item.append(' ', link);
            }
          }
          evidence.append(item);
        }
        article.append(evidence);
      }
    }
    if (thread.warnings?.length) {
      const notice = wsElement('details', undefined, 'muted');
      notice.append(wsElement('summary', 'Recherche de sources partielle'));
      const list = wsElement('ul');
      for (const warning of thread.warnings) list.append(wsElement('li', warning));
      notice.append(list); region.append(notice);
    }
    if (thread.interruptedQuery) {
      draw({role:'user',content:thread.interruptedQuery},region);
    }
    if (thread.partial) {
      const interrupted = globalThis.kiaraProjectMarkdown
        ? projectMessage({role:'assistant',text:thread.partial})
        : draw({role:'assistant',content:thread.partial,interrupted:true},region).article;
      interrupted.setAttribute('aria-label', 'Réponse interrompue');
      if (!interrupted.parentElement) region.append(interrupted);
    }
  }
  function composerPending() {
    return window.kiaraComposerDraftsReady?.() === false || !historyReady || historyBlocked;
  }
  function historyLockedState() {
    return composerPending() || opening || pending || conversationLocked() || (active && !!thread?.unsaved);
  }
  // A saved chat can belong to a project without running the project assistant.
  // Its workspace ID is not a target for the separate assistant-threads API.
  function syncChatScope() {
    if (!shellToolbar || active || opening) return;
    const id = wsCurrent()?.project_id;
    let linked = project.querySelector('option[data-linked-chat]');
    if (!id) {
      linked?.remove();
      project.value = 'personal';
      return;
    }
    if (!linked) {
      linked = new Option('', 'linked-chat');
      linked.disabled = true;
      project.add(linked);
    }
    linked.dataset.linkedChat = id;
    linked.textContent = ws.data?.projects.find(p => p.id === id)?.title || 'Projet de la discussion';
    project.value = linked.value;
    project.disabled = historyLockedState();
  }
  function update() {
    controls.hidden = region.hidden = !active;
    const draftsPending = composerPending();
    const locked = historyLockedState();
    if (toggle) {
      toggle.setAttribute('aria-pressed', String(active));
      toggle.title = active ? 'Quitter l’assistant de projet' : '';
      toggle.disabled = (!active && !projectAssistantAvailable()) || locked;
    } else {
      project.disabled = (!active && !projectAssistantAvailable()) || locked;
      if (targets) project.title = '';
      temporary.disabled = !active || locked;
      temporary.checked = active && thread.ephemeral;
      savedLabel.hidden = evidenceLabel.hidden = !active;
    }
    if (!active) { syncChatScope(); emitHistoryChange(); return; }
    if (shellToolbar) $('new').disabled = locked;
    project.disabled = temporary.disabled = includeEvidence.disabled = newThread.disabled = locked;
    saved.disabled = pending || thread.unsaved || saved.options.length < 2;
    retrySave.hidden = !thread.unsaved;
    retrySave.disabled = pending;
    saveCopy.hidden = !thread.conflict; saveCopy.disabled = pending;
    reopenSaved.hidden = !thread.conflict || !thread.id; reopenSaved.disabled = pending;
    $('send').hidden = pending;
    prepareProject.hidden = !project.value.startsWith('erp:');
    prepareProject.disabled = pending || thread.unsaved;
    recovery.hidden = prepareProject.hidden && retrySave.hidden && saveCopy.hidden && reopenSaved.hidden;
    $('send').disabled = draftsPending || pending || thread.unsaved || project.selectedIndex < 0 || !prepareProject.hidden;
    $('cancel').hidden = !controller;
    $('cancel').disabled = !controller;
    prompt.readOnly = draftsPending || (pending && !controller);
    emitHistoryChange();
  }
  const originalButtons = buttons;
  buttons = function() { originalButtons(); update(); };
  function setThread(value) {
    project.querySelector('option[data-linked-chat]')?.remove();
    thread = value; project.value = thread.project; temporary.checked = thread.ephemeral;
    selectThreadInHistory();
    document.body.dataset.projectEphemeral = String(thread.ephemeral);
    prompt.value = thread.draft || (thread.ephemeral ? drafts.get(thread.project) : uiComposerDrafts[draftKey(thread)]) || '';
    status.textContent = thread.project.startsWith('erp:') ? 'Reliez les sources pour interroger ce projet.' :
      thread.ephemeral ? 'Cet échange ne sera pas enregistré.' :
      thread.id ? 'Conversation enregistrée.' : 'La conversation sera enregistrée après la première réponse.';
    render(); update(); chatScrollLatest();
  }
  async function loadProjects() {
    if (!['android','web'].includes(platformCapabilities.platform)) await api('/client/project-session', {});
    const [catalogue, knowledge] = await Promise.all([
      request('/api/v1/project-catalogue').then(response => response.json()),
      request('/api/v1/brain/projects').then(response => response.json()).catch(failure => {
        if (failure.status === 404) return [];
        throw failure;
      })
    ]);
    targets = new Map(catalogue.map(item => [item.id, item.brain_project_id || 'erp:'+item.id]));
    const represented = new Set(targets.values());
    const selection = active ? thread.project : 'personal';
    project.replaceChildren();
    if (shellToolbar) project.add(new Option('Conversation personnelle', 'personal'));
    project.add(new Option('Tous mes projets', ''));
    for (const item of catalogue) {
      const option = new Option(item.title, targets.get(item.id));
      if (item.code) option.dataset.code = item.code;
      option.dataset.erpId = item.id;
      project.add(option);
    }
    for (const item of knowledge) if (!represented.has(item.id)) project.add(new Option(item.name, item.id));
    if (shellToolbar) project.value = selection;
    update();
  }
  function ensureProjects() {
    if (targets) return Promise.resolve();
    if (!loadingProjects) loadingProjects = loadProjects().finally(() => { loadingProjects = null; });
    return loadingProjects;
  }
  async function open(erpId, selected, focus = true) {
    if (active || busy || opening || conversationLocked()) return;
    const enteredFromAnotherView = workspace.hidden;
    opening = true; update();
    try {
      await uiPersistPreferences();
      await (shellToolbar ? ensureProjects() : loadProjects());
      const target = erpId ? targets.get(erpId) : selected;
      if (erpId && !target) throw new Error('Ce projet est indisponible. Vérifiez votre accès au projet.');
      if (!enteredFromAnotherView && workspace.hidden) return false;
      if (target !== undefined) project.value = target;
      personalScroll = {id:currentId, top:transcript.scrollTop, following:chatFollowing};
      active = true; document.body.dataset.projectConversation = 'true';
      prompt.placeholder = 'Votre question…';
      setThread(thread && (target === undefined || thread.project === target) ? thread : fresh(thread?.ephemeral ?? true));
      if (workspace.hidden) showView('chat');
      if (focus) prompt.focus();
      void refreshThreads().catch(error);
    } catch (failure) { error(failure); }
    finally { if (shellToolbar && !active) project.value = 'personal'; opening = false; update(); }
    return active;
  }
  function leave(focus = true) {
    if (!active) return true;
    if (pending || thread.unsaved) return false;
    rememberDraft(); active = false; delete document.body.dataset.projectConversation;
    if (shellToolbar) project.value = 'personal';
    delete document.body.dataset.projectEphemeral;
    threadListVersion++;
    historyThreads = [];
    historyThreadsScope = null;
    historyLoading = historyFailed = false;
    if (historyMenu) historyMenu.open = false;
    prompt.placeholder = personalPlaceholder;
    prompt.value = uiComposerDrafts[currentId] || '';
    uiComposerId = currentId;
    error(''); buttons();
    if (personalScroll.id === currentId) {
      chatFollowing = personalScroll.following;
      transcript.scrollTop = chatReadingTop = personalScroll.top;
      chatScrollChanged();
    } else chatScrollLatest();
    if (focus) prompt.focus();
    return true;
  }
  if (toggle) toggle.onclick = () => {
    if (active) return leave();
    const linkedProject = projectFromHash();
    if (linkedProject !== undefined) void openLinkedProject(linkedProject);
    else void open();
  };
  const projectChat = $('ws-project-chat');
  const openProjectChat = projectChat.onclick;
  projectChat.onclick = event => {
    if (wsIsAgentProject(ws.project) && projectAssistantAvailable()) {
      return wsTry(async () => { await wsFlush(); await open(ws.project); });
    }
    return openProjectChat.call(projectChat,event);
  };
  let projectBeforeCorrection;
  onViewChange({
    before(name) {
      if(name==='chat')return;
      const previousProject=active?thread.project:undefined;
      if(!leave())return false;
      if(name==='corrector'&&previousProject)projectBeforeCorrection=previousProject;
    },
    after(name) {
      if(name==='corrector')return;
      const previousProject=projectBeforeCorrection;
      projectBeforeCorrection=undefined;
      if(name==='chat'&&previousProject)void open(undefined,previousProject,false);
    }
  });
  for (const selector of ['#new', '#conversation-list', '#conversations', '#client-navigation', '.sidebar-settings']) {
    document.querySelector(selector)?.addEventListener('click', event => {
      if (shellToolbar && active && selector === '#new') {
        event.preventDefault(); event.stopImmediatePropagation();
        if (!newThread.disabled) newThread.click();
        return;
      }
      if (!leave()) { event.preventDefault(); event.stopImmediatePropagation(); }
    }, true);
  }
  function applyProjectSelection(id) {
    if (shellToolbar && id === 'personal') {
      if (!leave()) return false;
      if (wsCurrent()?.project_id) void uiHistorySelectProject(null).finally(syncChatScope);
      return true;
    }
    if (!active) {
      project.value = 'personal';
      const linkedProject = projectFromHash();
      if (linkedProject !== undefined && targets?.get(linkedProject) === id) void openLinkedProject(linkedProject);
      else void open(undefined, id);
      return true;
    }
    rememberDraft(); setThread({...fresh(thread.ephemeral), project:id});
    void refreshThreads().catch(error);
    return true;
  }
  project.onchange = () => {
    if (!applyProjectSelection(project.value)) project.value = thread?.project || 'personal';
  };
  prepareProject.onclick = async () => {
    const id = project.value.slice(4), option = project.selectedOptions[0];
    pending = true; update(); error('');
    try {
      const link = await (await request('/api/v1/projects/'+encodeURIComponent(id)+'/brain/ensure', json('POST', {}))).json();
      if (!link.linked || !link.brain_project_id) throw new Error('Impossible de relier les sources du projet.');
      const previous = draftKey(thread), projectId = link.brain_project_id, text = prompt.value;
      if (thread.ephemeral) drafts.delete(thread.project);
      else uiComposerRemember(previous, '');
      const duplicate = [...project.options].find(item => item.value === projectId);
      if (duplicate) duplicate.remove();
      option.value = projectId;
      setThread({...fresh(thread.ephemeral), project:projectId, draft:text});
      rememberDraft();
      await refreshThreads();
    } catch (failure) { error(failure); }
    finally { pending = false; update(); prompt.focus(); }
  };
  temporary.onchange = () => { rememberDraft(); setThread(fresh(temporary.checked)); };
  newThread.onclick = () => { rememberDraft(); setThread(fresh(thread.ephemeral)); saved.value = ''; prompt.focus(); };
  async function loadThread(id) {
    rememberDraft(); pending = true; update(); error('');
    const projectId = project.value;
    try {
      const record = await (await request(threadPath+'/'+encodeURIComponent(id))).json();
      setThread({...fresh(false), id:record.id, project:record.project_id || '', revision:record.revision, messages:record.messages});
      if (project.value !== projectId) await refreshThreads();
    } catch (failure) { selectThreadInHistory(); error(failure); }
    finally { pending = false; update(); if (historyMenu) prompt.focus(); }
  }
  saved.onchange = () => {
    if (!saved.value) return;
    if (historyMenu) historyMenu.open = false;
    void loadThread(saved.value);
  };
  reopenSaved.onclick = () => {
    if (thread.id && confirm('Relire la version enregistrée et abandonner les réponses en attente d’enregistrement ?')) {
      void loadThread(thread.id);
    }
  };

  async function persist() {
    if (thread.ephemeral) return;
    const previous = draftKey(thread);
    const payload = {title:(thread.messages.find(item => item.role === 'user')?.text || 'Conversation').slice(0,100),
      messages:thread.messages};
    const response = thread.id
      ? await request(threadPath+'/'+encodeURIComponent(thread.id), json('PUT', {...payload, expected_revision:thread.revision}))
      : await request(threadPath, json('POST', {...payload, project_id:thread.project || null}));
    const record = await response.json();
    thread.id = record.id; thread.revision = record.revision; thread.unsaved = false; thread.conflict = false;
    status.textContent = 'Conversation enregistrée.';
    if (previous !== draftKey(thread)) uiComposerRemember(previous, '');
    rememberDraft();
    void refreshThreads().catch(error);
  }
  async function retryPersistence(copy = false) {
    pending = true; update(); error('');
    const original = thread.id;
    if (copy) thread.id = null;
    try { await persist(); }
    catch (failure) { thread.id = original; thread.conflict ||= failure.status === 409; error(failure); }
    finally { pending = false; update(); }
  }
  retrySave.onclick = () => retryPersistence();
  saveCopy.onclick = () => retryPersistence(true);

  async function answer(query, past, signal, updateReply) {
    const history = past.filter(item => item.text).slice(-24)
      .map(item => ({role:item.role,content:item.text.slice(0,8000)}));
    while (history.reduce((sum,item) => sum+item.content.length,0)>120000) history.shift();
    const response = await request('/v1/projects/chat/stream', json('POST', {
      query, project_id:thread.project || null, include_evidence:includeEvidence.checked, history
    },signal));
    if (!response.body) throw new Error('Le flux de réponse est indisponible.');
    const reader = response.body.getReader(), decoder = new TextDecoder();
    let buffer = '', text = '', citations = [], warnings = [], finished = false;
    try {
      for (;;) {
        const {value, done} = await reader.read();
        buffer += done ? decoder.decode() : decoder.decode(value,{stream:true});
        let boundary;
        while ((boundary = buffer.match(/\r?\n\r?\n/))) {
          const lines = buffer.slice(0,boundary.index).split(/\r?\n/);
          buffer = buffer.slice(boundary.index+boundary[0].length);
          const payload = lines.filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart());
          if (!payload.length) continue;
          const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim();
          const value = JSON.parse(payload.join('\n'));
          if (event === 'error') throw new Error(value.message || 'Réponse interrompue.');
          if (event === 'delta') text += value.text || '';
          if (event === 'metadata' || event === 'done') {
            citations = value.citations || citations;
            if (Array.isArray(value.warnings)) warnings = value.warnings.filter(item => typeof item === 'string' && item);
          }
          if (event === 'done') { finished = true; text = value.answer; }
          updateReply({role:'assistant',text,citations});
        }
        if (done) break;
      }
      if (!finished) throw new Error('La réponse a été interrompue.');
      return warnings;
    } finally { await reader.cancel().catch(() => {}); reader.releaseLock(); }
  }
  composer.addEventListener('submit', async event => {
    if (!active) {
      const linkedId = wsCurrent()?.project_id;
      if (shellToolbar && (opening || (linkedId ? project.selectedOptions[0]?.dataset.linkedChat !== linkedId : project.value !== 'personal'))) {
        event.preventDefault(); event.stopImmediatePropagation();
        syncChatScope();
        error('Le projet de la discussion a changé. Vérifiez le projet avant de renvoyer le message.');
      }
      return;
    }
    event.preventDefault(); event.stopImmediatePropagation();
    const query = prompt.value.trim();
    if (project.selectedIndex < 0 || project.value.startsWith('erp:') || query.length < 2 || pending || thread.unsaved) return;
    const past = thread.messages;
    thread.partial = '';
    thread.interruptedQuery = '';
    pending = true; controller = new AbortController(); error(''); update();
    const sent = prompt.value;
    prompt.value = ''; rememberDraft();
    prompt.style.height = '';
    chatScrollLatest();
    try {
      thread.warnings = await answer(query,past,controller.signal,reply => {
        thread.messages = [...past,{role:'user',text:query},reply]; render();
      });
      render();
      if (thread.ephemeral) status.textContent = 'Cet échange ne sera pas enregistré.';
      else { thread.unsaved = true; await persist(); }
    } catch (failure) {
      if (!thread.unsaved) {
        if (prompt.value) {
          thread.interruptedQuery = sent;
        } else {
          prompt.value = sent;
          prompt.dispatchEvent(new Event('input',{bubbles:true}));
        }
        thread.partial = thread.messages.length > past.length ? thread.messages.at(-1)?.text : '';
        thread.messages = past; render();
      }
      if (thread.unsaved && failure.status === 409) thread.conflict = true;
      if (failure.name === 'AbortError') status.textContent = 'Réponse arrêtée. Vous pouvez renvoyer la question.';
      else error(failure);
    } finally { pending = false; controller = null; update(); prompt.focus(); }
  }, true);
  composer.addEventListener('paste', event => {
    if (active && [...event.clipboardData?.files || []].length) {
      event.preventDefault(); event.stopImmediatePropagation();
      error('Utilisez les documents du projet comme sources.');
    }
  },true);
  $('cancel').addEventListener('click', event => {
    if (!active) return;
    event.preventDefault(); event.stopImmediatePropagation(); controller?.abort();
  },true);
  const checkPendingEdits = window.uiCheckPendingEdits;
  window.uiCheckPendingEdits = () => {
    checkPendingEdits?.();
    if (pending) throw new Error('Attendez la fin de l’échange de projet.');
    if (thread?.unsaved) throw new Error('Enregistrez l’échange de projet avant de fermer.');
  };
  window.addEventListener('beforeunload', event => {
    if (!pending && !thread?.unsaved && !(active && thread?.ephemeral && prompt.value) && ![...drafts.values()].some(Boolean)) return;
    event.preventDefault(); event.returnValue = '';
  });
  function projectFromHash() {
    const match = /^#projet=(.*)$/.exec(location.hash);
    if (!match) return undefined;
    try { return decodeURIComponent(match[1]); }
    catch { return undefined; }
  }
  let requestedProject = projectFromHash();
  window.addEventListener('hashchange', () => {
    requestedProject = projectFromHash();
    openRequestedProject();
  });
  if (toggle) toggle.hidden = true;
  function projectAssistantAvailable() {
    return ws.data?.project_catalogue?.state === 'ready';
  }
  const previousDraw = wsDrawProjects;
  wsDrawProjects = function() {
    previousDraw();
    if (toggle) toggle.hidden = !projectAssistantAvailable();
    else {
      const list = JSON.stringify((ws.data?.projects || []).map(({id,title,archived}) => [id,title,archived]));
      if (list !== workspaceProjects) {
        workspaceProjects = list;
        targets = null;
      }
      if (projectAssistantAvailable() && requestedProject === undefined) void ensureProjects().catch(() => {
        project.title = 'Projets indisponibles. Sélectionnez de nouveau le champ pour réessayer.';
      });
    }
    update();
    openRequestedProject();
  };
  function openRequestedProject() {
    if (requestedProject !== undefined && !active && !opening && projectAssistantAvailable() && !conversationLocked()) {
      const id = requestedProject;
      requestedProject = undefined;
      void openLinkedProject(id);
    }
  }
  async function openLinkedProject(id) {
    const hash = location.hash;
    if (await open(id) && location.hash === hash) {
      history.replaceState(history.state, '', location.pathname + location.search);
    }
  }
  if (shellToolbar) project.addEventListener('focus', () => {
    if (projectAssistantAvailable()) void ensureProjects().catch(error);
  });
  // Restoring the last thread is not an explicit project selection on this device.
  let interacted = false;
  const markInteraction = event => { if (event.isTrusted) interacted = true; };
  for (const type of ['pointerdown','keydown','input']) document.addEventListener(type, markInteraction, true);
  void clientReady.then(() => {
    for (const type of ['pointerdown','keydown','input']) document.removeEventListener(type, markInteraction, true);
    if (shellToolbar && !interacted && !active && !opening && requestedProject === undefined &&
        wsCurrent()?.project_id && !isCorrection(wsCurrent()) && !conversationLocked()) {
      void uiHistorySelectProject(null);
    }
    openRequestedProject();
  });
  update();
})();
