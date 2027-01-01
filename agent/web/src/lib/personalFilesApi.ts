import {agentFetch} from './agentRoutes';
import {beginActivity} from './asyncActivity';
import {invalidateSession, token} from './http';

/**
 * Contrat distant de Mes fichiers, isolé dans cet adaptateur.
 *
 * Le service personnel existant expose déjà ces routes via la passerelle
 * (`/v1` est proxifié) et déduit le propriétaire de l’accès authentifié :
 * - GET    ?folder=<id>&trash=1   {folder,path,items,usage}
 * - POST   /command               {action,...} : folder.create, rename, move,
 *                                 trash, restore, purge, trash.empty
 * - PUT    /content?folder=&name=&replace=&expected=   octets du fichier
 * - GET    /content/<id>?version= téléchargement en pièce jointe
 *
 * Si les noms de champs évoluent, seule cette normalisation est à ajuster :
 * l’écran ne consomme que les types ci-dessous.
 */
const ROOT = '/v1/personal-files';
const COMMAND = `${ROOT}/command`;
const CONTENT = `${ROOT}/content`;

export type PersonalFileKind = 'file' | 'folder';
export type PersonalFileScan = 'clean' | 'pending' | 'blocked' | 'error';
export type PersonalFileEntry = {
  id: string; kind: PersonalFileKind; name: string; sizeBytes: number | null;
  modifiedAt: string | null; scan: PersonalFileScan; trashedAt?: string | null;
  version: string | null; revision: string | null;
};
export type PersonalFilesCrumb = {id: string; name: string};
export type PersonalFilesQuota = {usedBytes: number; limitBytes: number; trashBytes: number};
export type PersonalFilesListing = {
  folder: PersonalFilesCrumb; breadcrumb: PersonalFilesCrumb[];
  items: PersonalFileEntry[]; quota: PersonalFilesQuota; writable: boolean; trash: boolean;
};
export type UploadChoice = {replace?: PersonalFileEntry; keepBoth?: boolean};
export type PersonalUploadResult =
  | {kind: 'uploaded'; item: PersonalFileEntry}
  | {kind: 'duplicate'; name: string; existing: PersonalFileEntry[]};

export class PersonalFilesHttpError extends Error {
  constructor(public status: number, message: string, public payload?: unknown) {
    super(message);
    this.name = 'PersonalFilesHttpError';
  }
}

type Json = Record<string, unknown>;
const record = (value: unknown): Json => value && typeof value === 'object' && !Array.isArray(value) ? value as Json : {};
const text = (value: unknown): string => typeof value === 'string' ? value : '';
const number = (value: unknown): number => typeof value === 'number' && Number.isFinite(value) ? value : 0;
const boolean = (value: unknown, fallback = false): boolean => typeof value === 'boolean' ? value : fallback;
const first = (value: Json, keys: string[]): unknown => {
  for (const key of keys) if (value[key] !== undefined && value[key] !== null) return value[key];
  return undefined;
};
const nullableNumber = (value: unknown): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const parsed = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
};
const nullableText = (value: unknown): string | null => text(value) || null;
const timeText = (value: unknown): string | null => {
  if (typeof value === 'number' && Number.isFinite(value) && value > 0) {
    return new Date(value * 1000).toISOString();
  }
  return nullableText(value);
};

function messageFor(status: number, data: unknown): string {
  const detail = record(data);
  const nested = record(detail.error);
  return text(first(nested, ['message']))
    || text(first(detail, ['detail', 'message', 'error']))
    || (typeof data === 'string' ? data : '')
    || (status === 401 || status === 403 ? 'Votre accès a expiré. Reconnectez-vous.'
      : status === 404 ? 'Ce fichier ou ce dossier n’est plus disponible.'
        : status === 409 ? 'Un fichier ou un dossier porte déjà ce nom.'
          : status === 413 ? 'L’espace disponible est insuffisant pour ce fichier.'
            : status === 422 ? 'Le fichier a été bloqué par le contrôle antivirus.'
              : status === 429 ? 'Trop d’opérations en cours. Réessayez dans un instant.'
                : status >= 500 ? 'Le service des fichiers est momentanément indisponible.'
                  : 'Opération impossible sur ce fichier.');
}

// timeoutMs à null : pas de délai total, seul l’abandon externe interrompt l’envoi.
async function send(path: string, init: RequestInit = {}, timeoutMs: number | null = 60_000, activity?: string): Promise<{status: number; data: unknown}> {
  const finish = activity ? beginActivity(activity) : () => {};
  const controller = new AbortController();
  const external = init.signal;
  const cancel = () => controller.abort(external?.reason);
  if (external?.aborted) cancel(); else external?.addEventListener('abort', cancel, {once: true});
  const timer = timeoutMs === null ? null : window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const headers = new Headers(init.headers);
    if (!(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
    const method = (init.method ?? 'GET').toUpperCase();
    if (!['GET', 'HEAD'].includes(method)) headers.set('X-Agent-Token', await token());
    if (controller.signal.aborted) throw new DOMException('Requête interrompue', 'AbortError');
    const response = await agentFetch(path, {...init, headers, credentials: 'same-origin', signal: controller.signal});
    const type = response.headers.get('content-type') ?? '';
    const data = response.status === 204 ? undefined
      : type.includes('application/json') ? await response.json() : await response.text();
    if (!response.ok) {
      if (response.status === 401 || response.status === 403) invalidateSession();
      throw new PersonalFilesHttpError(response.status, messageFor(response.status, data), data);
    }
    return {status: response.status, data};
  } finally {
    if (timer !== null) window.clearTimeout(timer);
    external?.removeEventListener('abort', cancel);
    finish();
  }
}

const call = async (path: string, init?: RequestInit, timeoutMs?: number, activity?: string): Promise<unknown> =>
  (await send(path, init, timeoutMs, activity)).data;

function scanState(value: unknown, kind: PersonalFileKind): PersonalFileScan {
  if (kind === 'folder' || value === undefined || value === null || value === '') return 'clean';
  const state = text(value).toLowerCase();
  if (['blocked', 'infected', 'threat', 'quarantined', 'rejected'].includes(state)) return 'blocked';
  if (['error', 'failed', 'timeout', 'indeterminate'].includes(state)) return 'error';
  if (['pending', 'scanning', 'running', 'queued'].includes(state)) return 'pending';
  return 'clean';
}

function normalizeEntry(value: unknown): PersonalFileEntry {
  const entry = record(value);
  const kind: PersonalFileKind = ['folder', 'directory', 'dir'].includes(text(first(entry, ['kind', 'type'])).toLowerCase()) ? 'folder' : 'file';
  const scan = first(entry, ['scan', 'scan_state', 'scanState', 'antivirus', 'status']);
  const revision = first(entry, ['revision', 'version']);
  return {
    id: text(first(entry, ['id', 'ref', 'file_id', 'fileId'])),
    kind,
    name: text(first(entry, ['name', 'filename', 'file_name'])),
    sizeBytes: kind === 'folder' ? null : nullableNumber(first(entry, ['size_bytes', 'sizeBytes', 'size'])),
    modifiedAt: timeText(first(entry, ['updated_at', 'updatedAt', 'updated', 'modified_at', 'modifiedAt'])),
    scan: scanState(record(scan)?.state ?? scan, kind),
    trashedAt: timeText(first(entry, ['trashed_at', 'trashedAt', 'trashed', 'deleted_at', 'deletedAt'])),
    version: nullableText(first(entry, ['version', 'version_id', 'versionId'])),
    revision: nullableText(revision),
  };
}

function normalizeEntries(value: unknown): PersonalFileEntry[] {
  if (!Array.isArray(value)) return [];
  return value.map(item => normalizeEntry(item)).filter(item => item.id || item.name);
}

function duplicateEntries(value: unknown): PersonalFileEntry[] {
  if (!Array.isArray(value)) return [];
  return value.map(item => normalizeEntry(item)).filter(item => item.name);
}

function normalizeCrumb(value: unknown, fallback = 'Mes fichiers'): PersonalFilesCrumb {
  if (typeof value === 'string') return {id: value, name: fallback};
  const crumb = record(value);
  return {id: text(first(crumb, ['id', 'folder_id', 'folderId'])), name: text(first(crumb, ['name', 'label', 'filename'])) || fallback};
}

function normalizeListing(value: unknown, trash: boolean): PersonalFilesListing {
  const listing = record(value);
  const rawPath = first(listing, ['path', 'breadcrumb', 'folders']);
  const path = Array.isArray(rawPath) ? rawPath.map(item => normalizeCrumb(item)).filter(item => item.name) : [];
  const folderValue = first(listing, ['folder', 'current', 'current_folder']);
  const folderId = typeof folderValue === 'string' ? folderValue : normalizeCrumb(folderValue, 'Mes fichiers').id;
  const currentName = path.length ? path[path.length - 1].name : 'Mes fichiers';
  const folder = folderId ? (path.find(crumb => crumb.id === folderId) ?? {id: folderId, name: currentName}) : {id: '', name: 'Mes fichiers'};
  const breadcrumb = folderId ? [{id: '', name: 'Mes fichiers'}, ...path] : [folder];
  const quota = record(first(listing, ['usage', 'quota']));
  return {
    folder,
    breadcrumb,
    items: normalizeEntries(first(listing, ['items', 'entries', 'files'])),
    quota: {
      usedBytes: number(first(quota, ['used_bytes', 'usedBytes', 'used'])),
      limitBytes: number(first(quota, ['limit_bytes', 'limitBytes', 'quota', 'limit'])),
      trashBytes: number(first(quota, ['trash_bytes', 'trashBytes'])),
    },
    writable: boolean(first(listing, ['writable', 'can_write', 'canWrite']), true),
    trash,
  };
}

async function listFiles(folderId = '', trash = false, signal?: AbortSignal): Promise<PersonalFilesListing> {
  const params = new URLSearchParams();
  if (folderId) params.set('folder', folderId);
  if (trash) params.set('trash', '1');
  return normalizeListing(await call(`${ROOT}${params.size ? `?${params}` : ''}`, {signal}), trash);
}

function command(body: Json, signal?: AbortSignal, activity?: string) {
  return call(COMMAND, {method: 'POST', signal, body: JSON.stringify(body)}, 60_000, activity);
}

function itemOf(data: unknown): PersonalFileEntry {
  const outer = record(data);
  return normalizeEntry(first(outer, ['item', 'file']) ?? outer);
}

function conflictItem(error: unknown): PersonalFileEntry | undefined {
  if (!(error instanceof PersonalFilesHttpError) || error.status !== 409) return undefined;
  const payload = record(error.payload);
  if (text(first(record(payload.error), ['code'])) !== 'name_conflict') return undefined;
  const item = first(payload, ['item']);
  return item ? normalizeEntry(item) : undefined;
}

function siblingName(name: string): string {
  const stamp = new Date().toISOString().replace(/[-:TZ.]/g, '').slice(8, 14);
  const salt = Math.random().toString(16).slice(2, 6);
  const suffix = ` (copie ${stamp} ${salt})`;
  const dot = name.lastIndexOf('.');
  const base = dot > 0 ? name.slice(0, dot) : name;
  const extension = dot > 0 ? name.slice(dot) : '';
  const room = Math.max(1, 255 - suffix.length - extension.length);
  return `${base.slice(0, room)}${suffix}${extension}`;
}

async function uploadFile(file: File, folderId: string, choice: UploadChoice = {}, signal?: AbortSignal): Promise<PersonalUploadResult> {
  const keepBoth = !!choice.keepBoth;
  const name = keepBoth ? siblingName(file.name) : file.name;
  const params = new URLSearchParams({name});
  if (folderId) params.set('folder', folderId);
  if (choice.replace) {
    params.set('replace', '1');
    if (choice.replace.version) params.set('expected', choice.replace.version);
  }
  try {
    const {data} = await send(`${CONTENT}?${params}`, {
      method: 'PUT', body: file, signal,
      headers: {'Content-Type': file.type || 'application/octet-stream'},
    }, null, 'Transfert et contrôle du fichier…');
    return {kind: 'uploaded', item: itemOf(data)};
  } catch (reason) {
    const existing = conflictItem(reason);
    if (existing) return {kind: 'duplicate', name: file.name, existing: [existing]};
    throw reason;
  }
}

async function downloadFile(entry: PersonalFileEntry, signal?: AbortSignal): Promise<Blob> {
  const finish = beginActivity('Téléchargement du fichier…');
  const controller = new AbortController();
  const cancel = () => controller.abort(signal?.reason);
  if (signal?.aborted) cancel(); else signal?.addEventListener('abort', cancel, {once: true});
  const timer = window.setTimeout(() => controller.abort(), 120_000);
  try {
    const params = entry.version ? `?version=${encodeURIComponent(entry.version)}` : '';
    const response = await agentFetch(`${CONTENT}/${encodeURIComponent(entry.id)}${params}`, {
      credentials: 'same-origin', signal: controller.signal, headers: {Accept: 'application/octet-stream'},
    });
    if (!response.ok) {
      if (response.status === 401 || response.status === 403) invalidateSession();
      throw new PersonalFilesHttpError(response.status, messageFor(response.status, undefined));
    }
    return await response.blob();
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener('abort', cancel);
    finish();
  }
}

export const personalFilesApi = {
  list: listFiles,
  folders: async (signal?: AbortSignal): Promise<PersonalFilesCrumb[]> => {
    const seen = new Set<string>(['']);
    const found: PersonalFilesCrumb[] = [{id: '', name: 'Mes fichiers'}];
    const queue: {id: string; label: string}[] = [{id: '', label: 'Mes fichiers'}];
    while (queue.length && found.length < 200) {
      const parent = queue.shift()!;
      const page = await listFiles(parent.id, false, signal);
      for (const item of page.items) {
        if (item.kind !== 'folder' || !item.id || seen.has(item.id)) continue;
        seen.add(item.id);
        const label = parent.id ? `${parent.label} / ${item.name}` : item.name;
        found.push({id: item.id, name: label});
        queue.push({id: item.id, label});
      }
    }
    return found;
  },
  createFolder: async (name: string, parentId: string, signal?: AbortSignal) => {
    await command({action: 'folder.create', parent: parentId || null, name}, signal, 'Création du dossier…');
  },
  rename: async (id: string, name: string, expected: string | null = null, signal?: AbortSignal) => {
    await command({action: 'rename', id, name, expected}, signal, 'Renommage du fichier…');
  },
  move: async (id: string, targetFolderId: string, expected: string | null = null, signal?: AbortSignal) => {
    await command({action: 'move', id, parent: targetFolderId || null, expected}, signal, 'Déplacement du fichier…');
  },
  upload: uploadFile,
  trash: async (ids: string[], signal?: AbortSignal) => {
    for (const id of ids) await command({action: 'trash', id, expected: null}, signal, 'Mise à la corbeille…');
  },
  restore: async (ids: string[], signal?: AbortSignal) => {
    for (const id of ids) await command({action: 'restore', id}, signal, 'Restauration des fichiers…');
  },
  purge: async (ids: string[], signal?: AbortSignal) => {
    for (const id of ids) await command({action: 'purge', id}, signal, 'Suppression définitive…');
  },
  emptyTrash: async (signal?: AbortSignal) => {
    await command({action: 'trash.empty'}, signal, 'Suppression définitive…');
  },
  download: downloadFile,
};
