/* Shared Markdown for the project assistant and Conversations. The renderer
   receives a factory for DOM nodes or React elements and never emits raw HTML. */
globalThis.kiaraProjectMarkdown = function (text, references, onReference, element) {
  const known = new Set(references);
  const listItem = line => /^(\s*)([-*+]|\d+[.)])\s+(.+)$/.exec(line);
  const fence = /^\s*```/;
  const heading = /^#{1,6}\s+/;
  const quote = /^>\s?/;
  const inline = content => {
    const pattern = /\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|\[(?:[VP]\d+)(?:\s*,\s*[VP]\d+)*\]|\[[^\]\n]+\]\([^\)\n]+\)|\*[^*\n]+\*/g;
    const nodes = [];
    let start = 0;
    for (const match of content.matchAll(pattern)) {
      const {index} = match, token = match[0];
      if (index > start) nodes.push(content.slice(start, index));
      const props = {key: index};
      if (token.startsWith('**') || token.startsWith('__')) {
        nodes.push(element('strong', props, ...inline(token.slice(2, -2))));
      } else if (token.startsWith('`')) {
        nodes.push(element('code', props, token.slice(1, -1)));
      } else if (/^\[[VP]\d+/.test(token)) {
        const refs = token.slice(1, -1).split(',').map(ref => ref.trim());
        nodes.push(element('span', {...props, className: 'chat-inline-citations'}, ...refs.map((ref, key) =>
          known.has(ref) && onReference
            ? element('button', {key, type: 'button', className: 'chat-reference ' + (ref.startsWith('V') ? 'validated' : 'proposed'),
              'aria-label': 'Voir la source ' + ref, onClick: () => onReference(ref)}, ref)
            : element('span', {key}, '[' + ref + ']'))));
      } else if (token.startsWith('[')) {
        const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
        nodes.push(/^https?:\/\//i.test(link[2])
          ? element('a', {...props, href: link[2], target: '_blank', rel: 'noopener noreferrer'}, link[1])
          : token);
      } else {
        nodes.push(element('em', props, ...inline(token.slice(1, -1))));
      }
      start = index + token.length;
    }
    if (start < content.length) nodes.push(content.slice(start));
    return nodes;
  };

  const lines = text.replace(/\r\n/g, '\n').split('\n');
  let cursor = 0;
  const list = (indent, ordered) => {
    const items = [], key = cursor;
    while (cursor < lines.length) {
      const match = listItem(lines[cursor]);
      if (!match || match[1].length !== indent || /^\d/.test(match[2]) !== ordered) break;
      const itemKey = cursor++;
      const content = [element('span', {key: 'text'}, ...inline(match[3]))];
      while (cursor < lines.length) {
        const child = listItem(lines[cursor]);
        if (child && child[1].length > indent) {
          content.push(list(child[1].length, /^\d/.test(child[2])));
        } else if (!child && lines[cursor].trim() && lines[cursor].search(/\S/) > indent) {
          const continuationKey = cursor;
          content.push(element('span', {key: continuationKey}, ' ', ...inline(lines[cursor++].trim())));
        } else if (!lines[cursor].trim() && listItem(lines[cursor + 1] || '')) {
          cursor++;
        } else break;
      }
      items.push(element('li', {key: itemKey}, ...content));
    }
    return element(ordered ? 'ol' : 'ul', {key}, ...items);
  };

  const blocks = [];
  while (cursor < lines.length) {
    const key = cursor, line = lines[cursor];
    if (!line.trim()) { cursor++; continue; }
    if (fence.test(line)) {
      const code = [];
      cursor++;
      while (cursor < lines.length && !fence.test(lines[cursor])) code.push(lines[cursor++]);
      if (cursor < lines.length) cursor++;
      blocks.push(element('pre', {key}, element('code', null, code.join('\n'))));
    } else if (heading.test(line)) {
      cursor++;
      blocks.push(element('h4', {key}, ...inline(line.replace(heading, ''))));
    } else if (listItem(line)) {
      const match = listItem(line);
      blocks.push(list(match[1].length, /^\d/.test(match[2])));
    } else if (quote.test(line)) {
      const content = [];
      while (cursor < lines.length && quote.test(lines[cursor])) content.push(lines[cursor++].replace(quote, ''));
      blocks.push(element('blockquote', {key}, ...inline(content.join(' '))));
    } else {
      const paragraph = [];
      while (cursor < lines.length && lines[cursor].trim() && !listItem(lines[cursor]) &&
             !heading.test(lines[cursor]) && !fence.test(lines[cursor]) && !quote.test(lines[cursor])) paragraph.push(lines[cursor++]);
      blocks.push(element('p', {key}, ...inline(paragraph.join(' '))));
    }
  }
  return element('div', {className: 'chat-markdown'}, ...blocks);
};


/* Project context handed over by the Gantt: project id, task key and its label.
   The same shape is accepted from the address bar (query or hash) and from the
   same-origin parent window, so Windows and the private portal behave alike. */
globalThis.kiaraGanttContext = (() => {
  const limit = 512;
  const text = value => typeof value === 'string' && value.trim() ? value.trim().slice(0, limit) : '';
  const first = (...values) => values.map(text).find(Boolean) || '';

  function fromParams(params, project) {
    return {
      projectId: first(project, params.get('projet'), params.get('project')),
      task: first(params.get('kiaraGanttTask'), params.get('ganttTask'), params.get('ganttFocus'), params.get('element'), params.get('tache'), params.get('jalon')),
      label: first(params.get('kiaraGanttLabel'), params.get('ganttLabel'), params.get('libelle'), params.get('label')),
    };
  }

  /** Read the context from a URL: ?…, #projet=…&kiaraGanttTask=… or #projet=<id>. */
  function read(locationLike) {
    const raw = typeof locationLike === 'string' ? locationLike : locationLike?.href || '';
    let url;
    try { url = new URL(raw, 'http://kiara.invalid'); } catch { return {projectId:'',task:'',label:''}; }
    const hash = url.hash.replace(/^#/, '');
    const query = fromParams(url.searchParams, '');
    const fromHash = fromParams(new URLSearchParams(hash), '');
    const legacy = /(?:^|[&?])projet=([^&]+)/.exec(hash);
    let legacyProject = '';
    if (!fromHash.projectId && legacy) {
      try { legacyProject = decodeURIComponent(legacy[1]); } catch { legacyProject = legacy[1]; }
    }
    return {
      projectId: first(fromHash.projectId, legacyProject, query.projectId),
      task: first(fromHash.task, query.task),
      label: first(fromHash.label, query.label),
    };
  }

  /** Read the context carried by a same-origin parent message. */
  function fromMessage(data) {
    if (!data || typeof data !== 'object' || !['kiara:project-conversation','kiara:gantt-context'].includes(data.type)) return null;
    return {
      projectId: first(data.projectId, data.project_id, data.projet),
      task: first(data.kiaraGanttTask, data.ganttTask, data.task),
      label: first(data.kiaraGanttLabel, data.ganttLabel, data.label),
    };
  }

  function mention(label) {
    const clean = text(label);
    if (!clean) return '';
    return 'Au sujet du jalon « ' + clean + ' » :\n';
  }

  /** Back link to the project diagram, focused on the handed-over element. */
  function diagramPath(projectId, task, options = {}) {
    const id = text(projectId);
    if (!id) return '';
    const prefix = typeof options.prefix === 'string' ? options.prefix : '';
    const unified = options.unified !== false;
    const base = unified
      ? '/app/projets/' + encodeURIComponent(id) + '/planning/diagramme'
      : '/app/projects/' + encodeURIComponent(id) + '/planification';
    const key = text(task);
    return prefix + base + (key ? '?ganttFocus=' + encodeURIComponent(key) : '');
  }

  return { read, fromMessage, mention, diagramPath };
})();

/* Canonical source and locator links used by both project chats. */
globalThis.kiaraProjectCitations = (() => {
  const id = '[A-Za-z0-9_-]+';
  const noteVersionUrl = (project, note, version) => `/api/v1/projects/${encodeURIComponent(project)}/notes/${encodeURIComponent(note)}/versions/${encodeURIComponent(version)}`;
  const notePattern = new RegExp(`^/api/v1/projects/(${id})/notes/(${id})/versions/(${id})$`);
  const stagedPattern = new RegExp(`^/api/v1/meeting-sessions/(${id})/note-versions/(${id})$`);
  const isNoteVersionUrl = (url) => !!url && (notePattern.test(url) || stagedPattern.test(url));
  function noteVersionIdentity(url) {
      const match = url ? notePattern.exec(url) : null;
      return match ? { projectId: match[1], noteId: match[2], versionId: match[3] } : null;
  }
  function stagedNoteVersionIdentity(url) {
      const match = url ? stagedPattern.exec(url) : null;
      return match ? { sessionId: match[1], versionId: match[2] } : null;
  }
  function citationSourceUrl(citation) {
      const locator = citation.locator || {};
      const identity = ['erp_project_id', 'note_id', 'note_version_id'].map(key => locator[key]);
      const url = citation.source_url;
      const noteIdentity = identity.every(value => typeof value === 'string' && new RegExp(`^${id}$`).test(value));
      if (url) {
          const note = notePattern.exec(url);
          if (note) {
              if (identity.some((value, index) => value != null && value !== note[index + 1]))
                  return null;
              return url;
          }
          const staging = stagedPattern.exec(url);
          if (staging) {
              if ((locator.session_id != null && locator.session_id !== staging[1]) ||
                  ['staged_note_version_id', 'note_version_id'].some(key => locator[key] != null && locator[key] !== staging[2]))
                  return null;
              return url;
          }
          const source = new RegExp(`^/v1/sources/(${id})(?:/raw)?$`).exec(url);
          if (source) {
              if (citation.source_id && citation.source_id !== source[1])
                  return null;
              return noteIdentity ? noteVersionUrl(...identity) : url;
          }
          const session = new RegExp(`^/api/v1/meeting-sessions/(${id})(?:/segments)?$`).exec(url);
          if (session) {
              if (locator.session_id && locator.session_id !== session[1])
                  return null;
              const staged = locator.staged_note_version_id;
              if (typeof staged === 'string' && new RegExp(`^${id}$`).test(staged) && !url.endsWith('/segments')) {
                  if (locator.note_version_id != null && locator.note_version_id !== staged)
                      return null;
                  return `/api/v1/meeting-sessions/${session[1]}/note-versions/${staged}`;
              }
              return url;
          }
          if (new RegExp(`^/v1/projects/${id}/knowledge$`).test(url))
              return url;
      }
      if (noteIdentity)
          return noteVersionUrl(...identity);
      return citation.source_id ? `/v1/sources/${encodeURIComponent(citation.source_id)}` : null;
  }
  /** Human-readable source viewer; retain exact note versions and other evidence targets. */
  function citationReaderUrl(citation) {
      const url = citationSourceUrl(citation);
      const source = url ? new RegExp(`^/v1/sources/(${id})$`).exec(url) : null;
      return source ? `/app/sources?source=${encodeURIComponent(source[1])}` : url;
  }
  function citationAudioUrl(citation) {
      const url = citation.audio_url;
      if (!url)
          return null;
      const session = new RegExp(`^/api/v1/meeting-sessions/(${id})/audio\\?track=(mic|system)`).exec(url);
      if (session && ((citation.locator?.session_id && citation.locator.session_id !== session[1]) ||
          (citation.locator?.track && citation.locator.track !== session[2])))
          return null;
      return new RegExp(`^/api/v1/(?:meeting-sessions/${id}/audio\\?track=(?:mic|system)|projects/${id}/recordings/${id}/audio)(?:#t=\\d+(?:\\.\\d+)?)?$`).test(url) ? url : null;
  }
  function citationLocatorText(locator, separator = ': ') {
      const names = { page: 'Page', physical_page: 'Page physique', printed_page: 'Page imprimée', document_part: 'Partie du document',
          sheet: 'Feuille', range: 'Plage', start: 'Début', end: 'Fin', start_ms: 'Début (ms)', end_ms: 'Fin (ms)', start_seconds: 'Début (s)', end_seconds: 'Fin (s)',
          block: 'Bloc', block_index: 'Bloc', speaker: 'Intervenant', track: 'Piste', segment_id: 'Segment', segment_revision: 'Révision du segment',
          revision: 'Révision', note_revision: 'Version de note', note_version_id: 'Identifiant de version de note', mode: 'Repérage' };
      return Object.entries(locator).filter(([key, value]) => key in names && value != null).map(([key, value]) => `${names[key]}${separator}${String(['block', 'block_index'].includes(key) && typeof value === 'number' && Number.isInteger(value) && value >= 0 ? value + 1 : value)}`).join(' · ');
  }
  return { noteVersionUrl, isNoteVersionUrl, noteVersionIdentity, stagedNoteVersionIdentity, citationSourceUrl, citationReaderUrl, citationAudioUrl, citationLocatorText };
})();
