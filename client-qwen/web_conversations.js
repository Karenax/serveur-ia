/* Browser transport for the shared Conversations view. The session cookie
   authenticates server requests. Browser preferences are scoped to the account. */
window.kiaraPlatform = Object.freeze({
  platform:'web', local_api:false, settings:['access'], send_with_modifier:false
});
const browserFetch = window.fetch.bind(window);
let browserHistoryMarker;
let browserHistoryPages = false;
let browserHistoryBase = new Map();
let browserHistoryHashes = new Map();
function browserReply(value) {
  return new Response(JSON.stringify(value), {headers:{'Content-Type':'application/json'}});
}
const fetch = async (path, options = {}) => {
  const prefix = config.web_prefix;
  const method = options.method || 'GET';
  const values = () => JSON.parse(options.body || '{}');
  const key = 'kiara-web-'+config.storage;
  const preferences = () => JSON.parse(localStorage.getItem(key+'-preferences') || '{}');
  const request = (url, opts = options) => {
    const headers = new Headers(opts.headers);
    headers.delete('Authorization');
    return browserFetch(prefix+url,{...opts,headers});
  };
  const pages = value => request('/v1/history/pages', {method:'POST',signal:options.signal,
    headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
  function rememberHistory(value) {
    browserHistoryBase = new Map(value.conversations.map(row => [row.id, JSON.stringify(row)]));
  }
  async function savePages(value) {
    const history = value.history;
    const rows = history.conversations;
    const changed = Object.fromEntries(rows.filter(row => JSON.stringify(row) !== browserHistoryBase.get(row.id))
      .map(row => [row.id,row]));
    const marker = {revision:value.revision,...browserHistoryMarker};
    const manifest = {...marker,currentId:history.currentId,order:rows.map(row => row.id)};
    const serialized = JSON.stringify(changed);
    let response;
    if (new TextEncoder().encode(serialized).length <= 256 * 1024) {
      response = await pages({...manifest,action:'save',changed});
    } else {
      const fragments = [];
      for (let from = 0; from < serialized.length;) {
        let to = Math.min(from + 128 * 1024,serialized.length);
        const last = serialized.charCodeAt(to - 1);
        if (to < serialized.length && last >= 0xD800 && last <= 0xDBFF) to--;
        fragments.push(serialized.slice(from,to));
        from = to;
      }
      const begin = await pages({...manifest,action:'begin',parts:fragments.length});
      if (!begin.ok) return begin;
      const {upload} = await begin.json();
      for (const [position,fragment] of fragments.entries()) {
        const part = await pages({...marker,action:'part',upload,position,fragment});
        if (!part.ok) return part;
      }
      response = await pages({...marker,action:'commit',upload});
    }
    if (response.ok) {
      for (const id of Object.keys(changed)) browserHistoryHashes.delete(id);
      rememberHistory(history);
    }
    return response;
  }
  async function pagedHistory() {
    const response = await pages({action:'index'});
    if (response.status === 404 || response.status === 405) {
      browserHistoryPages = false;
      return null;
    }
    if (!response.ok) return response;
    browserHistoryPages = true;
    const value = await response.json();
    browserHistoryMarker = {reset_id:value.reset_id,generation:value.generation};
    const rows = [];
    for (const entry of value.conversations) {
      const {id} = entry.details;
      const cached = JSON.parse(browserHistoryBase.get(id) || 'null');
      if (cached && browserHistoryHashes.get(id) === entry.hash) {
        rows.push(cached);
        continue;
      }
      const messages = [];
      for (let offset = entry.count ? 0 : null; offset !== null;) {
        const page = await pages({action:'page',id,offset,revision:value.revision,generation:value.generation});
        if (!page.ok) return page;
        const payload = await page.json();
        messages.push(...payload.messages);
        offset = payload.next;
      }
      rows.push({...entry.details,messages});
    }
    browserHistoryHashes = new Map(value.conversations.map(entry => [entry.details.id,entry.hash]));
    const history = rows.length ? {conversations:rows,currentId:value.currentId} : {conversations:library,currentId};
    rememberHistory({conversations:rows});
    if (!rows.length) {
      const result = await savePages({history,revision:value.revision});
      if (!result.ok) return result;
      value.revision = (await result.json()).revision;
    }
    return browserReply({...value,history,server_synced:true,pending:false,message:'Historique du serveur'});
  }
  async function history() {
    let result = await pagedHistory();
    if (result?.status === 409) result = await pagedHistory();
    if (result) return result;
    const response = await request('/v1/history',{signal:options.signal});
    if (!response.ok) return response;
    const value = await response.json();
    browserHistoryMarker = {reset_id:value.reset_id,generation:value.generation};
    if (!value.history) {
      const emptyHistory = {conversations:library,currentId};
      const saved = await request('/v1/history',{method:'POST',signal:options.signal,
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({history:emptyHistory,revision:value.revision,...browserHistoryMarker})});
      if (saved.status === 409) {
        const latest = await request('/v1/history',{signal:options.signal});
        if (!latest.ok) return latest;
        const replacement = await latest.json();
        if (!replacement.history) return saved;
        browserHistoryMarker = {reset_id:replacement.reset_id,generation:replacement.generation};
        return browserReply({...replacement,message:'Historique du serveur'});
      }
      if (!saved.ok) return saved;
      value.revision = (await saved.json()).revision;
      value.history = emptyHistory;
    }
    return browserReply({...value,history:value.history,server_synced:true,pending:false,message:'Historique du serveur'});
  }
  if (path === '/client/state') return browserReply({preferences:preferences()});
  if (path === '/client/preferences') {
    const current = preferences(), changes = values();
    const drafts = {...current.conversation_drafts};
    for (const [id,text] of Object.entries(changes.conversation_drafts || {})) {
      if (text) drafts[id] = text; else delete drafts[id];
    }
    localStorage.setItem(key+'-preferences',JSON.stringify({...current,...changes,conversation_drafts:drafts}));
    return browserReply({saved:true});
  }
  if (path === '/client/draft') {
    if (method === 'POST') localStorage.setItem(key+'-document',JSON.stringify(values().draft));
    return browserReply({draft:JSON.parse(localStorage.getItem(key+'-document') || 'null')});
  }
  if (path === '/client/history' && method === 'POST') {
    if (!browserHistoryMarker) return new Response('{}',{status:409});
    if (browserHistoryPages) {
      const response = await savePages(values());
      if (response.status !== 404 && response.status !== 405) {
        if (!response.ok) return response;
        return browserReply({...await response.json(),message:'Historique enregistré sur le serveur'});
      }
      browserHistoryPages = false;
    }
    const response = await request('/v1/history',{...options,body:JSON.stringify({...values(),...browserHistoryMarker})});
    if (!response.ok) return response;
    return browserReply({...await response.json(),message:'Historique enregistré sur le serveur'});
  }
  if (path === '/client/history' || path === '/client/history/sync') return history();
  if (path === '/client/history/flush') return browserReply({saved:true});
  if (path.startsWith('/client/')) return new Response('{}',{status:404});
  return request(path);
};

/* Gantt → Conversations on the private portal. The chat reads the same
   project/task/label from the address bar; this bridge only makes the handoff
   explicit for other portal surfaces and keeps the return path consistent. */
window.kiaraOpenProjectDiagram = (projectId, task = '') => {
  const id = typeof projectId === 'string' ? projectId.trim() : '';
  if (!id) return false;
  const base = config.web_prefix + '/app/projets/' + encodeURIComponent(id) + '/planning/diagramme';
  window.location.assign(base + (task ? '?ganttFocus=' + encodeURIComponent(task) : ''));
  return true;
};
window.addEventListener('DOMContentLoaded', () => {
  const context = globalThis.kiaraGanttContext?.read(location);
  if (!context?.projectId || (!context.task && !context.label)) return;
  document.dispatchEvent(new CustomEvent('kiara:gantt-context', {detail: context}));
});
