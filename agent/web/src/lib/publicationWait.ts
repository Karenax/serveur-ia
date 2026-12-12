const PUBLICATION_WAIT_LIMIT_MS = 240_000;
const PUBLICATION_POLL_INTERVAL_MS = 2_000;
const PUBLICATION_STATUS_TIMEOUT_MS = 10_000;

export class PublicationWaitTimeout extends Error {
  constructor() {
    super('La mise à jour de Kiara prend plus de temps que prévu. Réessayez dans quelques instants.');
    this.name = 'PublicationWaitTimeout';
  }
}

type SharedPublicationWait = {
  promise: Promise<void>;
  controller: AbortController;
  consumers: Set<symbol>;
};

let sharedPublicationWait: SharedPublicationWait | null = null;
let publicationWaiting = false;
const publicationWaitListeners = new Set<() => void>();

function setPublicationWaiting(value: boolean) {
  if (publicationWaiting === value) return;
  publicationWaiting = value;
  publicationWaitListeners.forEach(listener => listener());
}

/** The indicator follows the real shared wait; it never starts one itself. */
export function subscribePublicationWait(listener: () => void) {
  publicationWaitListeners.add(listener);
  return () => { publicationWaitListeners.delete(listener); };
}

export function getPublicationWaitSnapshot(): boolean { return publicationWaiting; }

function abortedReason(signal: AbortSignal): unknown {
  return signal.reason ?? new DOMException('Attente interrompue', 'AbortError');
}

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(abortedReason(signal)); return; }
    const abort = () => {
      window.clearTimeout(timer);
      reject(abortedReason(signal));
    };
    const timer = window.setTimeout(() => {
      signal.removeEventListener('abort', abort);
      resolve();
    }, ms);
    signal.addEventListener('abort', abort, { once: true });
  });
}

/** Only a 204 reopens writes; ordinary failures keep the request waiting. */
async function pollPublicationStatus(url: string, signal: AbortSignal): Promise<void> {
  const deadline = Date.now() + PUBLICATION_WAIT_LIMIT_MS;
  while (!signal.aborted) {
    const remaining = deadline - Date.now();
    if (remaining <= 0) break;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), Math.min(remaining, PUBLICATION_STATUS_TIMEOUT_MS));
    const relay = () => controller.abort(signal.reason);
    signal.addEventListener('abort', relay, { once: true });
    let open = false;
    try {
      const response = await fetch(url, {
        method: 'GET', cache: 'no-store', credentials: 'same-origin', signal: controller.signal,
      });
      open = response.status === 204;
    } catch {
      // A 502, a network failure or a status timeout never admits an earlier write.
    } finally {
      window.clearTimeout(timer);
      signal.removeEventListener('abort', relay);
    }
    if (open) return;
    const delay = Math.min(PUBLICATION_POLL_INTERVAL_MS, deadline - Date.now());
    if (delay > 0) await pause(delay, signal);
  }
  if (signal.aborted) throw abortedReason(signal);
  throw new PublicationWaitTimeout();
}

function startSharedPublicationWait(url: string): SharedPublicationWait {
  if (sharedPublicationWait) return sharedPublicationWait;
  const controller = new AbortController();
  const entry: SharedPublicationWait = { promise: Promise.resolve(), controller, consumers: new Set() };
  entry.promise = pollPublicationStatus(url, controller.signal).finally(() => {
    if (sharedPublicationWait !== entry) return;
    sharedPublicationWait = null;
    setPublicationWaiting(false);
  });
  entry.promise.catch(() => {});
  sharedPublicationWait = entry;
  setPublicationWaiting(true);
  return entry;
}

/** Waits once per tab for the current publication to open. */
export async function waitForPublicationOpen(url: string, signal?: AbortSignal | null): Promise<void> {
  if (signal?.aborted) throw abortedReason(signal);
  const entry = startSharedPublicationWait(url);
  const id = Symbol('publication-wait');
  entry.consumers.add(id);
  try {
    await new Promise<void>((resolve, reject) => {
      let settled = false;
      const finish = (failure?: unknown) => {
        if (settled) return;
        settled = true;
        signal?.removeEventListener('abort', abort);
        if (failure === undefined) resolve();
        else reject(failure);
      };
      const abort = () => finish(abortedReason(signal!));
      signal?.addEventListener('abort', abort, { once: true });
      entry.promise.then(() => finish(), failure => finish(failure));
    });
  } finally {
    entry.consumers.delete(id);
    if (entry.consumers.size === 0 && sharedPublicationWait === entry) {
      entry.controller.abort();
      sharedPublicationWait = null;
      setPublicationWaiting(false);
    }
  }
}

/** JSON, FormData, Blob and other buffers can be sent again; streams cannot. */
export function reusableRequestBody(body: BodyInit | null | undefined): boolean {
  if (body == null || typeof body === 'string') return true;
  if (typeof ReadableStream !== 'undefined' && body instanceof ReadableStream) return false;
  if (typeof (body as { getReader?: unknown }).getReader === 'function') return false;
  if (typeof FormData !== 'undefined' && body instanceof FormData) return true;
  if (typeof Blob !== 'undefined' && body instanceof Blob) return true;
  if (typeof URLSearchParams !== 'undefined' && body instanceof URLSearchParams) return true;
  if (typeof ArrayBuffer !== 'undefined' && (body instanceof ArrayBuffer || ArrayBuffer.isView(body))) return true;
  return false;
}
export function isPublicationWait(response: Response): boolean {
  return response.status === 503 && response.headers.get('X-Kiara-Publication') === 'waiting';
}
