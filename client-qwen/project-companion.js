/* Suivi global des projets : pastille discrète et panneau ancré en bas à droite,
   intégrés au Bureau (Windows, Linux et portail). Aucune fenêtre ni notification du
   système : le panneau peut seulement se réduire en une icône compacte interne,
   et une notice interne s'affiche lorsque le Bureau est visible.
   Le panneau ne mélange jamais deux projets : le projet affiché est épinglé. */
(() => {
  const capabilities = typeof platformCapabilities === 'undefined' ? null : platformCapabilities;
  if (!capabilities || !['windows', 'web', 'linux'].includes(capabilities.platform)) return;
  if (typeof document === 'undefined' || !document.body) return;
  if (document.getElementById('kiara-project-companion')) return;

  const settings = typeof config === 'undefined' ? {} : config;
  const storageName = 'kiara-project-companion:v4:' + (settings.storage || 'local');
  const POLL_VISIBLE = 60000;
  const POLL_HIDDEN = 180000;
  const NOTIFY_GAP = 5 * 60 * 1000;
  const DISMISS_MS = 12 * 60 * 60 * 1000;
  const MAX_DELAY = 5 * 60 * 1000;
  const state = load();
  let payload = null;
  let timer = 0;
  let failureDelay = 0;
  let busy = false;
  let lastFetch = 0;
  let requestId = 0;
  let controller = null;
  let toastTimer = 0;
  let lastNotify = 0;
  let renderSignature = '';
  let lockedItem = null;
  let toastProject = '';
  let confirmation = '';
  // Dernier projet réellement autorisé et consulté : il garde son fil et son
  // brouillon quand la dernière question disparaît d'une lecture GET. Il n'est
  // jamais réutilisé pour un autre projet ni après une perte d'autorisation.
  let chatContext = null;
  let lastPanelFocus = '';
  // Questions résolues par une réponse validée : retirées immédiatement du
  // panneau et des compteurs, même si une lecture GET encore périmée les renvoie.
  const resolved = new Set(state.resolved || []);
  const clarifications = new Map();
  const reading = new Set();
  const replying = new Set();
  const drafts = new Map();
  const answerErrors = new Map();
  const chatDrafts = new Map();
  const chats = new Map();
  // Chaque affaire écrit dans son propre fil, distinct de la conversation
  // personnelle ouverte dans le Bureau.
  const chatThreads = new Map();
  let rise = null;
  let suppressClick = false;
  let chatBusy = '';
  // Une seule zone de saisie est visible : la question sélectionnée détient le
  // composeur, ou le fil libre le remplace. `undefined` laisse choisir la
  // première question, `null` traduit une fermeture volontaire.
  let activeReply;
  let cancelledReply = '';
  let chatOpen = false;

  function accountKey() {
    return String(settings.storage || 'local');
  }

  function validId(value) {
    return typeof value === 'string' && /^[A-Za-z0-9_.:-]{1,64}$/.test(value);
  }

  // Synchronisation avec Conversations > suivi projet, dans les deux sens.
  // Le signal ne transporte que le compte, le projet, la clé et la révision :
  // aucun texte de réponse, aucun libellé. Il ne déclenche aucune écriture
  // serveur ; seul l'état local du panneau est mis à jour.
  const SYNC_KEY = 'kiara:project-question-resolved:v1';
  const SYNC_MAX_AGE = 10 * 60 * 1000;

  function peerSignal(raw) {
    if (typeof raw !== 'string' || !raw) return null;
    let data;
    try { data = JSON.parse(raw); } catch { return null; }
    if (!data || typeof data !== 'object' || data.account !== accountKey()) return null;
    if (!validId(data.project_id) || !/^[A-Za-z0-9_.:-]{1,200}$/.test(String(data.key || ''))) return null;
    const revision = Number(data.revision);
    if (!Number.isInteger(revision) || revision < 0 || revision > 999999) return null;
    const at = Number(data.at);
    const now = Date.now();
    if (!Number.isFinite(at) || at > now + 60000 || now - at > SYNC_MAX_AGE) return null;
    return {projectId: data.project_id, key: String(data.key), revision};
  }

  function broadcastResolution(projectId, key, revision) {
    try {
      localStorage.setItem(SYNC_KEY, JSON.stringify({account: accountKey(),
        project_id: projectId, key, revision, at: Date.now()}));
    } catch { /* Sans mémoire locale, le panneau reste cohérent pour lui-même. */ }
  }

  function receiveResolution(signal) {
    if (!signal) return;
    const identity = dismissKey(signal.projectId, signal.key, signal.revision);
    if (resolved.has(identity)) return;
    resolved.add(identity);
    state.resolved = [...resolved];
    save();
    forceRender();
  }

  function receiptKey(projectId, batchId) {
    return accountKey() + '|' + projectId + '|' + batchId;
  }

  // Une question se désigne par son affaire, sa clé et sa révision : un même
  // point publié dans un autre lot reste le même, tandis qu'une réouverture
  // plus récente (révision supérieure) redevient une question à traiter.
  function dismissKey(projectId, key, revision) {
    return accountKey() + '|' + projectId + '|' + key + '|' + String(revision);
  }

  function knownAckKey(key) {
    return typeof key === 'string' && key.split('|').length === 4;
  }

  function load() {
    const fallback = {open: false, pinned: '', expanded: false, reduced: false,
      receipts: {}, dismissed: {}, resolved: []};
    try {
      const saved = JSON.parse(localStorage.getItem(storageName) || '{}');
      return {
        ...fallback,
        ...saved,
        pinned: typeof saved.pinned === 'string' ? saved.pinned : '',
        reduced: saved.reduced === true,
        receipts: saved.receipts && typeof saved.receipts === 'object' ? saved.receipts : {},
        dismissed: saved.dismissed && typeof saved.dismissed === 'object' ? saved.dismissed : {},
        resolved: Array.isArray(saved.resolved) ? saved.resolved.filter(knownAckKey) : [],
      };
    } catch { return fallback; }
  }

  function save() {
    try {
      localStorage.setItem(storageName, JSON.stringify({open: state.open, pinned: state.pinned,
        expanded: state.expanded, reduced: state.reduced, receipts: state.receipts,
        dismissed: state.dismissed, resolved: [...resolved]}));
    } catch { /* Le panneau reste utilisable sans mémoire locale. */ }
  }

  function prune(map, limit) {
    const entries = Object.entries(map).sort((a, b) => b[1] - a[1]).slice(0, limit);
    return Object.fromEntries(entries);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // Les textes du projet sont affichés en entier : seule la mise en forme
  // (espaces de bord) est normalisée, jamais le contenu métier.
  function clean(value) {
    return typeof value === 'string' ? value.trim() : '';
  }

  function active(items) {
    return (items || []).filter(item => item && item.active !== false);
  }

  function knownTitle(projectId) {
    const fromPayload = (payload?.items || []).find(item => item.project_id === projectId);
    if (fromPayload?.project_title) return fromPayload.project_title;
    try {
      const fromWorkspace = ws.data?.projects?.find(project => project.id === projectId)?.title;
      if (fromWorkspace) return fromWorkspace;
    } catch { /* le contexte workspace peut être absent */ }
    // Projet sorti du GET après la dernière question : le fil conservé, s'il
    // porte le même projet autorisé, garde son vrai nom au lieu du libellé générique.
    const kept = retainedChat();
    return kept && kept.project_id === projectId ? kept.project_title || '' : '';
  }

  async function request(path, options = {}) {
    const headers = new Headers(options.headers);
    headers.set('Accept', 'application/json');
    if (options.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    if (capabilities.platform === 'android') headers.set('Authorization', 'Bearer ' + settings.key);
    let response;
    try {
      response = await fetch(path, {credentials: 'same-origin', ...options, headers});
    } catch {
      throw Object.assign(new Error('Le service Projets ne répond pas. Vérifiez la connexion, puis réessayez.'), {status: 0});
    }
    if (!response.ok) {
      const info = await response.json().catch(() => ({}));
      const detail = typeof info.detail === 'string' ? info.detail : info.error?.message;
      throw Object.assign(new Error(detail || 'Le suivi des projets est indisponible.'), {status: response.status});
    }
    return response;
  }

  const brainLinks = new Map();
  let brainLinksAt = 0;
  let brainLinksPending = null;

  function listedBrain(projectId) {
    const item = (payload?.items || []).find(entry => entry.project_id === projectId);
    return validId(item?.brain_project_id) ? item.brain_project_id : '';
  }

  async function ensureBrainLinks() {
    if (!brainLinksPending) {
      brainLinksPending = request('/api/v1/project-catalogue').then(response => response.json())
        .then(items => {
          for (const item of items || []) {
            if (!item?.id) continue;
            brainLinks.set(item.id, validId(item.brain_project_id) ? item.brain_project_id : '');
          }
          brainLinksAt = Date.now();
        })
        .finally(() => { brainLinksPending = null; });
    }
    return brainLinksPending;
  }

  async function brainFor(projectId) {
    const listed = listedBrain(projectId);
    if (listed) return listed;
    if (Date.now() - brainLinksAt < 60000 && validId(brainLinks.get(projectId))) return brainLinks.get(projectId);
    await ensureBrainLinks();
    return validId(brainLinks.get(projectId)) ? brainLinks.get(projectId) : '';
  }

  function hexId() {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID().replaceAll('-', '');
    }
    return Array.from({length: 32}, () => Math.floor(Math.random() * 16).toString(16)).join('');
  }

  function chatThread(projectId) {
    let id = chatThreads.get(projectId);
    if (!id) {
      id = 'pc-' + hexId();
      chatThreads.set(projectId, id);
    }
    return id;
  }

  const root = el('div', 'pc-root');
  root.id = 'kiara-project-companion';
  const launcher = el('button', 'pc-launcher');
  launcher.type = 'button';
  launcher.setAttribute('aria-label', 'Ouvrir le suivi des projets');
  launcher.setAttribute('aria-expanded', 'false');
  const launcherIcon = el('span', 'pc-launcher-icon', '●');
  launcherIcon.setAttribute('aria-hidden', 'true');
  const launcherText = el('span', 'pc-launcher-text', 'Suivi');
  const badge = el('span', 'pc-badge');
  badge.hidden = true;
  launcher.append(launcherIcon, launcherText, badge);

  const panel = el('aside', 'pc-panel');
  panel.hidden = true;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'Suivi des projets');
  // En-tête compact : le projet tient sur une seule ligne et sert lui-même de
  // sélecteur lorsque plusieurs projets sont suivis. Le seul repli mène à
  // l'icône interne, sans commande concurrente.
  const head = el('header', 'pc-head');
  head.tabIndex = 0;
  head.setAttribute('aria-label', 'Projet suivi ; Entrée pour agrandir');
  const projectWrap = el('div', 'pc-project-wrap');
  const projectSelect = el('select', 'pc-project');
  projectSelect.id = 'pc-project';
  projectSelect.setAttribute('aria-label', 'Projet affiché');
  projectWrap.append(projectSelect);
  const minimize = el('button', 'pc-icon pc-minimize', '—');
  minimize.type = 'button';
  minimize.setAttribute('aria-label', 'Réduire le suivi en icône');
  minimize.title = 'Réduire en icône';
  // L'accès au projet reste dans l'en-tête, en icône discrète : il ne forme
  // pas un pied permanent sous les questions.
  const openProject = el('button', 'pc-icon pc-open-project', '↗');
  openProject.type = 'button';
  openProject.setAttribute('aria-label', 'Ouvrir le projet');
  openProject.title = 'Ouvrir le projet';
  openProject.hidden = true;
  head.append(projectWrap, openProject, minimize);

  // Icône compacte interne : seul élément visible une fois le panneau réduit.
  // Le Bureau ajuste la taille de l'hôte à cette icône, sans fenêtre native.
  const iconButton = el('button', 'pc-mini-icon');
  iconButton.type = 'button';
  iconButton.hidden = true;
  iconButton.title = 'Rouvrir le suivi des projets';
  iconButton.setAttribute('aria-label', 'Rouvrir le suivi des projets');
  iconButton.setAttribute('aria-haspopup', 'dialog');
  const iconMark = el('span', 'pc-mini-icon-mark', 'K');
  iconMark.setAttribute('aria-hidden', 'true');
  iconButton.append(iconMark);

  const body = el('div', 'pc-body');
  body.setAttribute('aria-live', 'polite');
  const status = el('p', 'pc-status');
  status.setAttribute('role', 'status');
  // Pas de pied permanent : le statut et la relance n'apparaissent que
  // lorsqu'ils portent une information, et les outils tiennent sur une ligne.
  const retry = el('button', 'pc-link', 'Réessayer');
  retry.type = 'button';
  retry.hidden = true;
  const chatToggle = el('button', 'pc-link pc-chat-toggle', 'Discuter librement');
  chatToggle.type = 'button';
  chatToggle.setAttribute('aria-expanded', 'false');
  const tools = el('div', 'pc-tools');
  tools.append(chatToggle, retry);

  panel.append(head, body);

  const toast = el('div', 'pc-toast');
  toast.hidden = true;
  toast.setAttribute('role', 'status');
  const toastTitle = el('strong');
  const toastText = el('span');
  toast.append(toastTitle, toastText);

  root.append(toast, panel, iconButton, launcher);
  document.body.append(root);

  function currentProject() {
    if (lockedItem) return lockedItem;
    const items = payload?.items || [];
    if (state.pinned) return items.find(item => item.project_id === state.pinned) || null;
    return items[0] || null;
  }

  // Fil conservé seulement pour le projet encore épinglé et autorisé. Un autre
  // projet ou un accès retiré donne null : le corps est vidé normalement.
  function retainedChat() {
    if (!chatContext || payload?.can_control === false) return null;
    if (state.pinned !== chatContext.project_id) return null;
    return chatContext;
  }

  // Questions distinctes encore actionnables : dédoublonnées par affaire, clé
  // et révision, sans celles déjà confirmées ni reportées sur cet appareil.
  // Le badge ne reprend pas le total « non lues » du serveur (lire n'est pas
  // répondre) et ne compte ni alertes ni propositions en attente de validation.
  function pendingQuestions(item) {
    const batch = item?.solicitation;
    if (!batch) return [];
    const seen = new Set();
    const result = [];
    for (const question of active(batch.questions)) {
      const identity = dismissKey(item.project_id, question.key, question.revision);
      if (resolved.has(identity) || seen.has(identity) || isDismissed(identity)) continue;
      seen.add(identity);
      result.push(question);
    }
    return result;
  }

  function remainingQuestions(item) {
    return pendingQuestions(item).length;
  }

  function pendingTotal() {
    let total = 0;
    for (const item of payload?.items || []) total += pendingQuestions(item).length;
    return total;
  }

  function announceCount() {
    const count = pendingTotal();
    badge.textContent = count > 99 ? '99+' : String(count);
    badge.hidden = !count;
    launcher.classList.toggle('has-unread', count > 0);
    iconButton.classList.toggle('has-unread', count > 0);
    launcher.setAttribute('aria-label', count ? `Ouvrir le suivi des projets, ${count} question${count > 1 ? 's' : ''} en attente` : 'Ouvrir le suivi des projets');
  }

  function showPanel(open) {
    state.open = Boolean(open);
    panel.hidden = !state.open;
    launcher.setAttribute('aria-expanded', String(state.open));
    launcher.classList.toggle('is-open', state.open);
    launcher.hidden = state.open;
    iconButton.hidden = true;
    if (state.open) {
      // La notice occupe la même zone ancrée que le panneau : dès l'ouverture
      // — lanceur, glissement, notice elle-même ou retour depuis l'icône — elle
      // est retirée et sa minuterie annulée. Un texte long ne peut donc plus
      // recouvrir le champ de réponse pendant les douze secondes restantes.
      dismissToast();
      const item = currentProject();
      if (item?.solicitation) markRead(item.project_id, item.solicitation);
      // Dessiner tout de suite le contenu déjà reçu : l'hôte mesure une hauteur
      // réelle dès l'ouverture, sans passer par un panneau vide transitoire.
      forceRender();
      schedule(0);
      panel.querySelector('button:not([disabled]), select:not([disabled]), input:not([disabled]), textarea:not([disabled])')
        ?.focus?.({preventScroll: true});
    } else {
      launcher.focus?.({preventScroll: true});
    }
    save();
  }

  function chooseProject(projectId) {
    if (lockedItem) return;
    state.pinned = projectId || '';
    activeReply = undefined;
    cancelledReply = '';
    chatOpen = false;
    chatToggle.setAttribute('aria-expanded', 'false');
    save();
    render();
    const chosen = currentProject();
    if (chosen?.solicitation) markRead(chosen.project_id, chosen.solicitation);
  }

  function captureFocus() {
    const focused = document.activeElement;
    if (!focused || !panel.contains(focused)) return null;
    if (focused.id) lastPanelFocus = focused.id;
    return {id: focused.id || '', start: focused.selectionStart, end: focused.selectionEnd};
  }

  function restoreFocus(memory) {
    if (!memory?.id) return;
    const node = document.getElementById(memory.id);
    if (!node) return;
    node.focus?.({preventScroll: true});
    if (typeof memory.start === 'number' && typeof node.setSelectionRange === 'function') {
      try { node.setSelectionRange(memory.start, memory.end); } catch { /* champ sans sélection */ }
    }
  }

  // Base discrète : un statut seulement lorsqu'il dit quelque chose. Le projet
  // reste accessible depuis l'en-tête et le bouton de mode ne sert que
  // lorsqu'une question peut lui disputer la saisie.
  function drawBase(projectId, chat = {}) {
    if (payload?.partial) {
      body.append(el('p', 'pc-note', 'Certains projets n’ont pas pu être lus. Les autres restent disponibles.'));
    }
    if (payload?.truncated) body.append(el('p', 'pc-note', 'Seuls les projets les plus récents sont affichés.'));
    if (!chat.chatReady) chatOpen = false;
    chatToggle.hidden = !chat.chatToggle;
    chatToggle.setAttribute('aria-expanded', String(Boolean(chat.chatShown)));
    drawChatSection(projectId, chat);
    status.textContent = confirmation;
    openProject.hidden = !projectId;
    if (chat.chatToggle || !retry.hidden) body.append(status, tools);
    else body.append(status);
  }

  function render() {
    announceCount();
    if (state.reduced) { renderReduced(); return; }
    panel.hidden = !state.open;
    panel.inert = false;
    minimize.hidden = false;
    iconButton.hidden = true;
    panel.classList.toggle('is-expanded', state.expanded);
    const items = payload?.items || [];
    if (!state.pinned && items[0] && !lockedItem) state.pinned = items[0].project_id;
    const item = currentProject();
    if (!item) {
      launcher.hidden = state.open;
      const choices = items.slice();
      if (state.pinned && !choices.some(entry => entry.project_id === state.pinned)) {
        choices.unshift({project_id: state.pinned, project_title: knownTitle(state.pinned) || 'Projet épinglé', unread: 0});
      }
      projectSelect.replaceChildren(...(choices.length ? choices.map(entry => new Option(
        `${entry.project_title || 'Projet'}${remainingQuestions(entry) ? ' · ' + remainingQuestions(entry) : ''}`, entry.project_id))
        : [new Option('Aucun projet à préciser', '')]));
      projectSelect.value = state.pinned || '';
      projectSelect.disabled = choices.length < 2 || Boolean(lockedItem);
      if (!state.open) return;
      // Dernière question disparue du GET : le projet consulté et autorisé
      // garde son fil, son brouillon et son composeur. Aucun autre projet n'est
      // exposé, et une perte de droits referme la saisie. Un clic ou un sondage
      // ne doit donc jamais fermer la zone de saisie ni interrompre une frappe.
      const kept = retainedChat();
      const ready = Boolean(kept) && payload?.can_control !== false;
      const focus = captureFocus();
      body.replaceChildren();
      drawBase(kept?.project_id || '', {chatShown: ready, chatReady: ready, chatToggle: false});
      restoreFocus(focus);
      return;
    }
    launcher.hidden = state.open;
    chatContext = payload?.can_control === false ? null
      : {project_id: item.project_id, project_title: item.project_title || knownTitle(item.project_id)};
    if (item.project_title) state.pinned = state.pinned || item.project_id;
    const selectedId = state.pinned && (items.some(entry => entry.project_id === state.pinned) ||
      state.pinned === item.project_id) ? state.pinned : item.project_id;
    const choices = items.slice();
    if (!choices.some(entry => entry.project_id === selectedId)) {
      choices.unshift({project_id: selectedId, project_title: knownTitle(selectedId) || 'Projet épinglé', unread: 0});
    }
    projectSelect.replaceChildren(...choices.map(entry => new Option(
      `${entry.project_title || 'Projet'}${remainingQuestions(entry) ? ' · ' + remainingQuestions(entry) : ''}`, entry.project_id)));
    projectSelect.value = selectedId;
    projectSelect.disabled = choices.length < 2 || Boolean(lockedItem);
    if (!state.open) return;
    const questions = pendingQuestions(item);
    const ready = Boolean(chatContext) && payload?.can_control !== false;
    // Sans question restante, le composeur du projet s'affiche d'emblée et
    // aucun bouton de mode ne le double. Sinon la question sélectionnée détient
    // la saisie, sauf choix explicite de discuter librement.
    const autoChat = ready && !questions.length;
    const chatShown = ready && (chatOpen || autoChat);
    const signature = JSON.stringify([item.project_id, item.solicitation?.id, item.solicitation,
      payload?.partial, payload?.truncated, state.expanded, chats.get(item.project_id)?.length || 0,
      lockedItem?.project_id || '', [...resolved].sort().join(','), Object.keys(state.dismissed).length,
      activeReply === undefined ? 'auto' : activeReply, chatOpen, chatShown, questions.length,
      drafts.size, confirmation, payload?.can_control, retry.hidden]);
    if (signature === renderSignature) return;
    renderSignature = signature;
    const focus = captureFocus();
    body.replaceChildren();
    drawBatch(item, item.solicitation, chatShown);
    drawBase(item.project_id, {chatShown, chatReady: ready, chatToggle: ready && questions.length > 0});
    restoreFocus(focus);
  }

  function renderReduced() {
    launcher.hidden = true;
    toast.hidden = true;
    panel.hidden = true;
    panel.inert = true;
    iconButton.hidden = false;
    updateIcon(currentProject()?.project_id || state.pinned || '');
  }

  function drawBatch(item, batch, chatShown) {
    const alerts = batch ? active(batch.alerts) : [];
    const seen = new Set();
    const questions = (batch ? active(batch.questions) : []).filter(question => {
      const identity = dismissKey(item.project_id, question.key, question.revision);
      if (resolved.has(identity) || seen.has(identity)) return false;
      seen.add(identity);
      // Une question reportée n'encombre plus la liste : elle n'est ni comptée
      // ni actionnable avant sa prochaine révision.
      return !isDismissed(identity);
    });
    const identities = questions.map(question =>
      dismissKey(item.project_id, question.key, question.revision));
    // Sélection automatique de la première question, sauf fermeture explicite
    // tant que cette question reste la même. Une nouvelle révision rouvre la
    // saisie sans jamais forcer deux composeurs à l'écran.
    if (activeReply === undefined ||
        (activeReply && !identities.includes(activeReply)) ||
        (activeReply === null && cancelledReply && !identities.includes(cancelledReply))) {
      activeReply = identities[0] || undefined;
    }
    if (!questions.length && !alerts.length) return;
    const list = el('div', 'pc-questions');
    for (const alert of alerts) list.append(renderAlert(alert));
    for (const question of questions) {
      const dismiss = dismissKey(item.project_id, question.key, question.revision);
      list.append(renderQuestion(item, question, batch.id,
        !chatShown && activeReply === dismiss));
    }
    body.append(list);
  }

  function isDismissed(key) {
    const at = state.dismissed[key];
    if (!at) return false;
    if (Date.now() - at < DISMISS_MS) return true;
    delete state.dismissed[key];
    save();
    return false;
  }

  function renderAlert(alert) {
    const card = el('article', 'pc-alert');
    card.setAttribute('role', 'note');
    card.append(el('strong', undefined, 'Point de vigilance'),
      el('p', undefined, clean(alert.why) || 'Un point demande votre attention.'));
    return card;
  }

  function settled(dismiss) {
    return replying.has(dismiss);
  }

  function renderQuestion(item, question, batchId, selected) {
    const card = el('article', 'pc-question' + (selected ? ' is-selected' : ''));
    card.dataset.key = question.key || '';
    const label = clean(question.question) || clean(question.why) || 'Information à préciser';
    const dismiss = dismissKey(item.project_id, question.key, question.revision);
    const pick = el('button', 'pc-question-pick');
    pick.type = 'button';
    pick.id = 'pc-pick-' + String(question.key || '').slice(0, 12);
    const headingNode = el('span', 'pc-question-text', label);
    headingNode.id = 'pc-question-' + String(question.key || '').slice(0, 12);
    pick.append(headingNode);
    const draft = drafts.get(dismiss) ?? '';
    if (draft.trim()) {
      const mark = el('span', 'pc-draft', 'Brouillon');
      pick.append(mark);
    }
    pick.setAttribute('aria-expanded', String(Boolean(selected)));
    pick.setAttribute('aria-controls', 'pc-answer-' + String(question.key || '').slice(0, 12));
    pick.setAttribute('aria-label', label + (draft.trim() ? ' ; brouillon conservé' : ''));
    pick.addEventListener('click', () => {
      if (selected) return;
      activeReply = dismiss;
      cancelledReply = '';
      chatOpen = false;
      chatToggle.setAttribute('aria-expanded', 'false');
      forceRender();
      document.getElementById('pc-answer-' + String(question.key || '').slice(0, 12))?.focus?.({preventScroll: true});
    });
    card.append(pick);
    // Le contexte métier n'est pas déversé par défaut : une seule précision
    // utile, disponible sur demande, et jamais la question répétée.
    const detail = clean(question.impact) ||
      (question.why && question.why !== label ? clean(question.why) : '');
    if (detail) {
      const more = el('details', 'pc-context');
      more.append(el('summary', 'pc-context-toggle', 'Contexte'), el('p', 'pc-impact', detail));
      card.append(more);
    }
    if (!selected) return card;

    const clarification = clarifications.get(dismiss);
    if (clarification) {
      const note = el('p', 'pc-note', clarification);
      note.setAttribute('role', 'status');
      card.append(note);
    }
    const failure = answerErrors.get(dismiss);
    if (failure) {
      const note = el('p', 'pc-error', failure);
      note.setAttribute('role', 'alert');
      card.append(note);
    }
    const context = el('p', 'pc-reply-context');
    context.append(el('span', undefined, 'Réponse à'), el('strong', undefined, label));
    card.append(context);
    const actions = el('div', 'pc-actions');
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 2000;
    input.autocomplete = 'off';
    input.className = 'pc-answer-input';
    input.id = 'pc-answer-' + String(question.key || '').slice(0, 12);
    input.placeholder = ({hours: 'Reste à faire, par exemple 24 h', phase: 'Phase actuelle du projet',
      person: 'Nom du responsable', date: 'Date et ce qu’elle représente'})[question.input] || 'Votre réponse';
    input.setAttribute('aria-labelledby', headingNode.id);
    input.value = draft;
    const send = el('button', 'pc-send', 'Répondre');
    send.type = 'button';
    send.disabled = !input.value.trim() || settled(dismiss) || payload?.can_control === false;
    input.addEventListener('input', () => {
      drafts.set(dismiss, input.value);
      answerErrors.delete(dismiss);
      send.disabled = !input.value.trim() || settled(dismiss);
      const mark = pick.querySelector('.pc-draft');
      if (!mark && input.value.trim()) pick.append(el('span', 'pc-draft', 'Brouillon'));
      if (mark && !input.value.trim()) mark.remove();
    });
    if (payload?.can_control === false) {
      input.disabled = true;
      input.placeholder = 'Votre accès ne permet pas de répondre.';
      card.append(el('p', 'pc-note', 'Un responsable habilité doit répondre à cette question.'));
    }
    const later = el('button', 'pc-link', 'Plus tard');
    later.type = 'button';
    later.addEventListener('click', () => {
      if (settled(dismiss)) return;
      state.dismissed[dismiss] = Date.now();
      state.dismissed = prune(state.dismissed, 120);
      activeReply = undefined;
      save();
      forceRender();
    });
    const cancel = el('button', 'pc-link', 'Annuler');
    cancel.type = 'button';
    cancel.addEventListener('click', () => {
      activeReply = null;
      cancelledReply = dismiss;
      forceRender();
      document.getElementById(pick.id)?.focus?.({preventScroll: true});
    });
    send.addEventListener('click', () => answer(item, question, batchId, input, send, dismiss, label));
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        if (!send.disabled) send.click();
      }
    });
    const secondary = el('div', 'pc-actions-secondary');
    secondary.append(later, cancel);
    actions.append(input, send);
    card.append(actions, secondary);
    return card;
  }

  function forceRender() {
    renderSignature = '';
    render();
  }

  // Statuts réellement enregistrés par le POST. Toute réponse enregistrée
  // retire la sollicitation ; le suivi métier reste actif côté serveur pour un
  // report, une attente ou une réponse incertaine. Une relance ultérieure
  // arrive avec une révision supérieure, donc une autre identité.
  const SETTLED_STATUSES = new Set(['resolved', 'pending_validation', 'dismissed']);
  const OPEN_STATUSES = new Set(['open', 'unconfirmed', 'deferred', 'waiting']);

  // Contrat réel du POST : même affaire, même clé et la révision atteinte par
  // la question. Une précision ne modifie rien et renvoie la révision envoyée ;
  // une réponse enregistrée a fait avancer la question d'exactement une
  // révision, que le serveur renvoie après l'avoir écrite. Une réponse 200
  // vide, partielle, sans statut reconnu, sans mutation ou sur une révision
  // étrangère ne vaut jamais validation.
  function acknowledgement(result, item, question) {
    if (!result || typeof result !== 'object') return null;
    if (result.project_id !== item.project_id) return null;
    const sent = Number(question.revision);
    if (!Number.isInteger(sent) || sent < 0) return null;
    const matches = (Array.isArray(result.items) ? result.items : [])
      .filter(entry => entry && entry.key === question.key);
    if (matches.length !== 1) return null;
    const outcome = matches[0];
    const revision = Number(outcome.revision);
    if (!Number.isInteger(revision) || revision < 0) return null;
    const message = clean(outcome.clarification?.message);
    if (message) return revision === sent ? {clarification: message} : null;
    if (revision !== sent + 1) return null;
    const status = outcome.value?.status;
    if (!SETTLED_STATUSES.has(status) && !OPEN_STATUSES.has(status)) return null;
    return {status, settled: SETTLED_STATUSES.has(status),
      proposal: Boolean(outcome.proposal_id) || status === 'pending_validation'};
  }

  // Retire immédiatement la question validée et ses doublons du panneau et du
  // compteur. Une lecture GET périmée ou une publication simultanée ne peut
  // pas la faire réapparaître tant que la clé et la révision sont les mêmes.
  async function answer(item, question, batchId, input, send, dismiss, label) {
    const text = input.value.trim();
    if (!text || replying.has(dismiss)) return;
    confirmation = '';
    lockedItem = {...item, solicitation: item.solicitation};
    replying.add(dismiss);
    answerErrors.delete(dismiss);
    clarifications.delete(dismiss);
    send.disabled = true;
    send.textContent = 'Envoi…';
    try {
      const response = await request('/api/v1/projects/' + encodeURIComponent(item.project_id) + '/autonomy/dialog/reply', {
        method: 'POST',
        body: JSON.stringify({project_id: item.project_id,
          questions: [{key: question.key, revision: question.revision}], text}),
      });
      const result = await response.json().catch(() => null);
      const outcome = acknowledgement(result, item, question);
      if (!outcome) {
        // Aucune confirmation exploitable : la question, la saisie et la
        // possibilité de réessayer restent en place.
        answerErrors.set(dismiss, 'La réponse n’a pas été confirmée par le suivi du projet. Vérifiez la question puis réessayez.');
        drafts.set(dismiss, text);
        status.textContent = 'La réponse n’a pas été confirmée.';
        forceRender();
        return;
      }
      if (outcome.clarification) {
        // Une précision est demandée : la question, le brouillon et le focus
        // restent en place pour permettre une réponse complétée.
        clarifications.set(dismiss, outcome.clarification);
        drafts.set(dismiss, text);
        status.textContent = 'Une précision est demandée pour enregistrer votre réponse.';
        forceRender();
        return;
      }
      // Toute réponse réellement enregistrée — résolue, reportée, en attente ou
      // incertaine — retire aussitôt la révision soumise des listes et diffuse
      // la résolution aux autres vues. Le suivi métier reste actif côté serveur
      // et une relance ultérieure reviendra avec une révision supérieure.
      resolved.add(dismiss);
      drafts.delete(dismiss);
      delete state.dismissed[dismiss];
      if (activeReply === dismiss) activeReply = undefined;
      input.value = '';
      answerErrors.delete(dismiss);
      save();
      broadcastResolution(item.project_id, question.key, question.revision);
      confirmation = outcome.proposal
        ? 'Réponse enregistrée. Une proposition attend votre validation dans le projet.'
        : outcome.settled
          ? 'Réponse enregistrée dans le suivi du projet.'
          : 'Réponse enregistrée. Ce point reste suivi dans le projet.';
      status.textContent = confirmation;
      forceRender();
      // Recharger plus tard, sans jamais rafficher la question résolue.
      setTimeout(() => refresh(true), 700);
    } catch (cause) {
      answerErrors.set(dismiss, cause.status === 409
        ? 'La question a changé. Votre réponse est conservée ; vérifiez la nouvelle version avant de renvoyer.'
        : cause.status === 403
          ? 'Votre accès ne permet pas de répondre à cette question.'
          : (cause.message || 'La réponse n’a pas pu être enregistrée. Réessayez.'));
      if (cause.status === 409 || cause.status === 404) setTimeout(() => refresh(true), 600);
      forceRender();
    } finally {
      replying.delete(dismiss);
      send.textContent = 'Répondre';
      if (!replying.size) lockedItem = null;
      forceRender();
    }
  }

  function chatLog(projectId) {
    let log = chats.get(projectId);
    if (!log) { log = []; chats.set(projectId, log); }
    return log;
  }

  function drawChatSection(projectId, options = {}) {
    const history = projectId ? (chats.get(projectId) || []) : [];
    if (!options.chatReady || (!options.chatShown && !history.length)) return;
    const section = el('section', 'pc-chat');
    section.setAttribute('aria-label', 'Échange libre avec le suivi du projet');
    const log = el('div', 'pc-chat-log');
    log.id = 'pc-chat-log';
    log.setAttribute('role', 'log');
    log.setAttribute('aria-live', 'polite');
    const form = el('form', 'pc-chat-form');
    form.hidden = !options.chatShown;
    const input = el('textarea', 'pc-chat-input');
    input.id = 'pc-chat-input';
    input.rows = 1;
    input.setAttribute('aria-label', 'Question libre sur ce projet');
    input.placeholder = 'Question libre sur ce projet…';
    input.value = projectId ? (chatDrafts.get(projectId) || '') : '';
    const send = el('button', 'pc-send', 'Envoyer');
    send.type = 'submit';
    send.disabled = !input.value.trim() || chatBusy === projectId;
    input.addEventListener('input', () => {
      if (!projectId) return;
      chatDrafts.set(projectId, input.value);
      send.disabled = !input.value.trim() || chatBusy === projectId;
    });
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        if (!send.disabled) form.requestSubmit();
      }
    });
    form.addEventListener('submit', event => {
      event.preventDefault();
      const text = input.value.trim();
      if (!text || chatBusy || !projectId) return;
      chatDrafts.set(projectId, '');
      input.value = '';
      send.disabled = true;
      void chat(projectId, text);
    });
    form.append(input, send);
    // Le retour vers les questions n'a de sens que si une question peut
    // reprendre la saisie ; sinon le composeur reste seul, sans bouton de mode.
    if (options.chatToggle) {
      const cancel = el('button', 'pc-link', 'Annuler');
      cancel.type = 'button';
      cancel.addEventListener('click', () => {
        chatOpen = false;
        chatToggle.setAttribute('aria-expanded', 'false');
        forceRender();
        chatToggle.focus?.({preventScroll: true});
      });
      form.append(cancel);
    }
    section.append(log, form);
    body.append(section);
    drawChat(projectId, log);
  }

  function drawChat(projectId, node) {
    const log = node || document.getElementById('pc-chat-log');
    if (!log) return;
    const history = chats.get(projectId) || [];
    log.replaceChildren(...history.map(message => {
      const item = el('p', 'pc-chat-message is-' + message.role);
      item.append(el('strong', undefined, message.role === 'user' ? 'Vous' : 'Suivi'));
      item.append(el('span', undefined, message.text || (message.pending ? 'Réponse en cours…' : '')));
      if (message.error) item.append(el('small', 'pc-error', message.error));
      return item;
    }));
    log.scrollTop = log.scrollHeight;
  }

  async function chat(projectId, text) {
    if (!projectId || chatBusy) return;
    const log = chatLog(projectId);
    const entry = {role: 'assistant', text: '', pending: true, error: ''};
    log.push({role: 'user', text});
    log.push(entry);
    const history = log.slice(0, -1).filter(item => item.text && !item.pending && !item.error)
      .map(item => ({role: item.role, content: item.text}));
    chatBusy = projectId;
    lockedItem = lockedItem || currentProject() || {project_id: projectId};
    drawChat(projectId);
    syncChatControls(projectId);
    try {
      const brainId = await brainFor(projectId);
      if (!brainId) {
        throw new Error('Ce projet n’est pas relié à son cœur de connaissance. Reliez-le depuis sa fiche pour interroger sa mémoire.');
      }
      const turn = hexId();
      const headers = {'Content-Type': 'application/json', 'X-Qwen-Request': turn};
      if (settings.key) headers.Authorization = 'Bearer ' + settings.key;
      const response = await request('/v1/chat/completions', {
        method: 'POST',
        headers,
        body: JSON.stringify({project_id: projectId, document_id: null,
          conversation_id: chatThread(projectId), turn_id: turn,
          messages: history, stream: true}),
      });
      if (!response.body) throw new Error('Le flux de réponse est indisponible.');
      if (!response.headers.get('content-type')?.includes('text/event-stream')) {
        const value = await response.json();
        const message = value?.choices?.[0]?.message;
        if (value?.error || !message) throw new Error(value?.error?.message || 'Réponse du serveur invalide.');
        if (!['stop', 'end_turn'].includes(value.choices[0].finish_reason)) {
          throw new Error('Le moteur n’a pas confirmé la fin de la réponse. Réessayez.');
        }
        entry.pending = false;
        entry.text = message.content || '';
        drawChat(projectId);
        if (!entry.text) throw new Error('La réponse est vide. Réessayez.');
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '', answer = '', finished = false;
      const apply = value => {
        if (value?.error) throw new Error(value.error.message || 'Réponse interrompue.');
        if (value?.hermes_answer) {
          const final = value.hermes_answer;
          if (typeof final.text === 'string' && final.final === true) {
            answer = final.text;
            entry.pending = false;
            entry.text = answer;
            finished = true;
            drawChat(projectId);
          }
          return;
        }
        const choice = (value?.choices || [])[0] || {};
        const delta = choice.delta || {};
        if (typeof delta.content === 'string' && delta.content) {
          answer += delta.content;
          entry.pending = false;
          entry.text = answer;
          drawChat(projectId);
        }
        if (choice.finish_reason) {
          if (!['stop', 'end_turn'].includes(choice.finish_reason)) throw new Error('La réponse a été interrompue.');
          finished = true;
        }
      };
      try {
        for (;;) {
          const {value, done} = await reader.read();
          buffer += done ? decoder.decode() : decoder.decode(value, {stream: true});
          let boundary;
          while ((boundary = buffer.match(/\r?\n\r?\n/))) {
            const frame = buffer.slice(0, boundary.index);
            buffer = buffer.slice(boundary.index + boundary[0].length);
            const data = frame.split(/\r?\n/)
              .filter(line => line.startsWith('data:'))
              .map(line => line.slice(5).trimStart());
            if (!data.length) continue;
            if (data.join('\n').trim() === '[DONE]') continue;
            let parsed;
            try { parsed = JSON.parse(data.join('\n')); } catch { throw new Error('Un fragment de réponse est illisible. Réessayez.'); }
            apply(parsed);
          }
          if (done) break;
        }
        if (buffer.trim().startsWith('data:')) {
          const tail = buffer.trim().slice(5).trim();
          if (tail !== '[DONE]') apply(JSON.parse(tail));
        }
        if (!finished) throw new Error('La réponse a été interrompue.');
        if (!answer.trim()) throw new Error('La réponse est vide. Réessayez.');
      } finally {
        await reader.cancel().catch(() => {});
      }
    } catch (cause) {
      entry.pending = false;
      entry.error = cause.message || 'La réponse est indisponible. Réessayez.';
      drawChat(projectId);
    } finally {
      chatBusy = '';
      lockedItem = null;
      syncChatControls(projectId);
      forceRender();
    }
  }

  function syncChatControls(projectId) {
    const form = body.querySelector('.pc-chat-form');
    const input = body.querySelector('.pc-chat-input');
    const send = form?.querySelector('.pc-send');
    if (!form || !input || !send) return;
    if (chatDrafts.has(projectId) && document.activeElement !== input) input.value = chatDrafts.get(projectId) || '';
    send.disabled = !input.value.trim() || chatBusy === projectId;
  }

  async function markRead(projectId, batch) {
    if (!batch || batch.read_at) return;
    const key = projectId + '|' + batch.id;
    if (reading.has(key)) return;
    reading.add(key);
    try {
      await request('/api/v1/projects/' + encodeURIComponent(projectId) +
        '/autonomy/dialog/solicitations/' + encodeURIComponent(batch.id) + '/read', {method: 'PUT', body: '{}'});
      batch.read_at = new Date().toISOString();
    } catch {
      reading.delete(key);
    }
  }

  function schedule(delay = POLL_VISIBLE) {
    clearTimeout(timer);
    timer = setTimeout(() => refresh(false), Math.max(0, delay));
  }

  // Retire les repères résolus que le serveur ne renvoie plus : le compteur
  // reste exact, sans retirer une question encore présente dans un GET périmé.
  function pruneResolved(value) {
    if (!value || value.partial || !resolved.size) return;
    const present = new Set();
    for (const item of value.items || []) {
      const batch = item?.solicitation;
      if (!batch) continue;
      for (const question of batch.questions || []) {
        present.add(dismissKey(item.project_id, question.key, question.revision));
      }
    }
    for (const key of [...resolved]) if (!present.has(key)) resolved.delete(key);
    const keys = [...resolved];
    if (keys.length !== state.resolved.length) { state.resolved = keys; save(); }
  }

  async function refresh(force = false) {
    if (busy) return;
    if (!force && document.visibilityState === 'hidden' && Date.now() - lastFetch < POLL_HIDDEN) {
      schedule(POLL_HIDDEN);
      return;
    }
    busy = true;
    const current = ++requestId;
    controller?.abort();
    controller = new AbortController();
    try {
      const response = await request('/api/v1/autonomy/solicitations?limit=20', {signal: controller.signal});
      const value = await response.json();
      if (current !== requestId) return;
      payload = value;
      pruneResolved(value);
      lastFetch = Date.now();
      failureDelay = 0;
      retry.hidden = true;
      body.querySelector(':scope > .pc-error')?.remove();
      render();
      notifyNew();
    } catch (cause) {
      if (cause.name === 'AbortError') return;
      if (cause.status === 401 || cause.status === 403) {
        // Autorisation perdue : aucun contenu de projet n'est conservé.
        chatContext = null;
        body.querySelector('.pc-chat')?.remove();
      }
      failureDelay = Math.min(MAX_DELAY, failureDelay ? failureDelay * 2 : 30000);
      status.textContent = cause.status === 403
        ? 'Le suivi global n’est pas autorisé pour ce compte.'
        : cause.message || 'Actualisation indisponible.';
      retry.hidden = false;
      if (state.open) {
        if (!tools.isConnected) body.append(tools);
        body.querySelector('.pc-error')?.remove();
        const note = el('p', 'pc-error', status.textContent);
        note.setAttribute('role', 'alert');
        body.prepend(note);
      }
    } finally {
      busy = false;
      schedule(failureDelay || (document.visibilityState === 'hidden' ? POLL_HIDDEN : POLL_VISIBLE));
    }
  }

  function bestCandidate() {
    let candidate = null;
    for (const item of payload?.items || []) {
      const batch = item.solicitation;
      if (!batch || batch.read_at) continue;
      const questions = active(batch.questions);
      const alerts = active(batch.alerts);
      if (!questions.length && !alerts.length) continue;
      if (questions.length && !pendingQuestions(item).length) continue;
      const key = receiptKey(item.project_id, batch.id);
      if (state.receipts[key]) continue;
      if (!candidate || String(item.at) > String(candidate.at)) {
        candidate = {projectId: item.project_id, batchId: batch.id, item, batch, key, at: item.at};
      }
    }
    return candidate;
  }

  function notificationText(item, batch) {
    const source = batch || item?.solicitation;
    const question = pendingQuestions(item)[0];
    const label = clean(question?.question || question?.why || '');
    if (label) return label;
    const caution = clean(active(source?.alerts)[0]?.why || '');
    return caution;
  }

  // Notice strictement interne : elle ne s'affiche que lorsque le Bureau est
  // visible, jamais comme notification du système ni depuis un onglet caché.
  function notifyNew() {
    if (!payload || state.open || document.visibilityState !== 'visible') return;
    if (Date.now() - lastNotify < NOTIFY_GAP) return;
    const candidate = bestCandidate();
    if (!candidate) return;
    state.receipts[candidate.key] = Date.now();
    state.receipts = prune(state.receipts, 160);
    save();
    lastNotify = Date.now();
    showToast(candidate.item.project_title || 'Projet',
      notificationText(candidate.item, candidate.batch), candidate.projectId);
  }

  // Retrait immédiat de la notice : elle disparaît, sa minuterie est annulée et
  // le projet qu'elle proposait n'est plus retenu comme destination d'ouverture.
  function dismissToast() {
    clearTimeout(toastTimer);
    toastTimer = 0;
    toast.hidden = true;
    toastProject = '';
  }

  function showToast(projectTitle, message, projectId) {
    toastProject = projectId || '';
    toastTitle.textContent = projectTitle;
    toastText.textContent = message;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(dismissToast, 12000);
  }

  function openNotice() {
    // Le clic sur la notice doit conserver le projet à épingler avant le retrait.
    const projectId = toastProject;
    dismissToast();
    if (projectId) state.pinned = projectId;
    state.open = true;
    state.expanded = true;
    save();
    forceRender();
    showPanel(true);
    refresh(true);
  }

  function setExpanded(value) {
    const expanded = Boolean(value);
    state.expanded = expanded;
    save();
    panel.classList.toggle('is-expanded', expanded);
    renderSignature = '';
    render();
  }

  function reduceCompanion() {
    state.reduced = true;
    save();
    renderSignature = '';
    document.body.classList.add('kiara-companion-icon');
    document.documentElement.classList.add('kiara-companion-icon');
    render();
    // Le focus passe au seul contrôle encore visible : aucun piège dans le
    // panneau masqué.
    iconButton.focus?.({preventScroll: true});
  }

  // Rouvre le panneau et son brouillon, dans l'état d'où venait le repli.
  function restoreCompanion() {
    if (!state.reduced) return;
    state.reduced = false;
    save();
    renderSignature = '';
    document.body.classList.remove('kiara-companion-icon');
    document.documentElement.classList.remove('kiara-companion-icon');
    render();
    if (!state.open) showPanel(true);
    const remembered = lastPanelFocus ? document.getElementById(lastPanelFocus) : null;
    const visible = node => Boolean(node) && !node.hidden && node.getClientRects().length > 0;
    const preferred = [...body.querySelectorAll('.pc-answer-input, .pc-chat-input')].find(visible);
    const target = remembered && panel.contains(remembered) && visible(remembered)
      ? remembered
      : (preferred || panel.querySelector('button:not([disabled]), select:not([disabled]), input:not([disabled]), textarea:not([disabled])'));
    target?.focus?.({preventScroll: true});
  }

  function updateIcon(projectId) {
    const name = knownTitle(projectId) || '';
    const label = name ? 'Rouvrir le suivi · ' + name : 'Rouvrir le suivi des projets';
    iconButton.title = label;
    iconButton.setAttribute('aria-label', label);
  }

  // Glissement vers le haut : ouvre et déplie. Un clic ou le clavier restent
  // fonctionnels ; le clic synthétique qui suit le geste est neutralisé.
  function tookDrag() {
    if (!suppressClick) return false;
    suppressClick = false;
    return true;
  }

  function finishRise() {
    if (!rise) return;
    const {node, pointerId, moved} = rise;
    rise = null;
    node.classList.remove('is-rising');
    try { node.releasePointerCapture?.(pointerId); } catch { /* capture déjà relâchée */ }
    if (moved) {
      suppressClick = true;
      setTimeout(() => { suppressClick = false; }, 450);
    }
  }

  function startRise(event, node, onRise, allowed) {
    if (rise || (event.pointerType === 'mouse' && event.button !== 0)) return;
    if (allowed && !allowed(event)) return;
    rise = {node, pointerId: event.pointerId, x: event.clientX, y: event.clientY,
      moved: false, onRise};
    node.classList.add('is-rising');
    try { node.setPointerCapture?.(event.pointerId); } catch { /* sans capture */ }
    const selection = window.getSelection?.();
    if (selection && !selection.isCollapsed) selection.removeAllRanges();
  }

  function moveRise(event) {
    if (!rise || event.pointerId !== rise.pointerId) return;
    const dy = rise.y - event.clientY;
    if (!rise.moved && dy >= 12) rise.moved = true;
    if (dy >= 36 && dy > Math.abs(event.clientX - rise.x)) {
      const act = rise.onRise;
      finishRise();
      act();
    }
  }

  function endRise(event) {
    if (!rise || (event && event.pointerId !== rise.pointerId)) return;
    finishRise();
  }

  function watchRise(node, onRise, allowed) {
    node.addEventListener('pointerdown', event => startRise(event, node, onRise, allowed));
    node.addEventListener('pointermove', moveRise);
    node.addEventListener('pointerup', endRise);
    node.addEventListener('pointercancel', endRise);
    node.addEventListener('lostpointercapture', endRise);
  }

  launcher.addEventListener('click', () => {
    if (tookDrag()) return;
    showPanel(!state.open);
    if (state.open) refresh(true);
  });
  minimize.addEventListener('click', () => reduceCompanion());
  // Le fil libre prend la seule place de saisie ; la question sélectionnée
  // garde son brouillon et revient dès la fermeture.
  chatToggle.addEventListener('click', () => {
    chatOpen = !chatOpen;
    chatToggle.setAttribute('aria-expanded', String(chatOpen));
    forceRender();
    if (chatOpen) {
      document.getElementById('pc-chat-input')?.focus?.({preventScroll: true});
    } else {
      const input = body.querySelector('.pc-answer-input:not([disabled])');
      (input || chatToggle).focus?.({preventScroll: true});
    }
  });
  iconButton.addEventListener('click', () => {
    if (tookDrag()) return;
    restoreCompanion();
  });
  projectSelect.addEventListener('change', () => chooseProject(projectSelect.value));
  retry.addEventListener('click', () => refresh(true));
  openProject.addEventListener('click', () => {
    // Le projet reste accessible même quand sa dernière question a disparu et
    // que l'échange consulté est conservé sans affaire en cours.
    const projectId = (currentProject() || retainedChat())?.project_id;
    if (!projectId) return;
    const target = typeof wsProjectPage === 'function'
      ? wsProjectPage(projectId)
      : '/app/projects/' + encodeURIComponent(projectId);
    if (typeof uiOpenProjectWorkspace === 'function') uiOpenProjectWorkspace(target);
  });
  toast.addEventListener('click', () => {
    if (tookDrag()) return;
    openNotice();
  });
  toast.tabIndex = 0;
  toast.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); toast.click(); }
  });

  watchRise(launcher, () => {
    if (!state.open) showPanel(true);
    setExpanded(true);
    refresh(true);
  });
  watchRise(toast, () => openNotice());
  watchRise(iconButton, () => restoreCompanion());
  watchRise(head, () => {
    if (!state.open) showPanel(true);
    setExpanded(true);
  }, event => !event.target.closest('button, select'));
  head.addEventListener('keydown', event => {
    if (event.target !== head) return;
    if ((event.key === 'Enter' || event.key === ' ') && !state.expanded) {
      event.preventDefault();
      setExpanded(true);
    } else if (event.key === 'ArrowUp' && !state.expanded) {
      event.preventDefault();
      setExpanded(true);
    } else if (event.key === 'ArrowDown' && state.expanded) {
      event.preventDefault();
      setExpanded(false);
    }
  });
  panel.addEventListener('focusin', event => {
    if (event.target?.id) lastPanelFocus = event.target.id;
  });
  panel.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    // Liste déroulante ouverte : le premier Échap la referme côté navigateur.
    if (event.target.closest?.('select')) return;
    event.preventDefault();
    if (state.reduced) { restoreCompanion(); return; }
    // Échap n'importe où dans le panneau le repose comme la commande de l'en-tête :
    // le focus revient à l'icône 48 px, jamais au grand lanceur de 98 px.
    reduceCompanion();
  });
  // Depuis l'icône, Échap ne rouvre pas : seule Entrée ou un clic restaure.

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && Date.now() - lastFetch > 20000) refresh();
    else if (document.visibilityState === 'hidden') schedule(POLL_HIDDEN);
  });
  window.addEventListener('focus', () => { if (Date.now() - lastFetch > 20000) refresh(); });
  window.addEventListener('online', () => refresh(true));
  window.addEventListener('storage', event => {
    if (event.key !== SYNC_KEY || !event.newValue) return;
    receiveResolution(peerSignal(event.newValue));
  });

  if (state.reduced) {
    document.body.classList.add('kiara-companion-icon');
    document.documentElement.classList.add('kiara-companion-icon');
  }
  render();
  refresh(true);
})();
