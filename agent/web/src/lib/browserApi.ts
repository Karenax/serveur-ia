import { agentFetch } from './agentRoutes';

// Le navigateur distant est servi par le client Windows natif. Le portail et
// Linux n’exposent pas ces routes : la sonde de capacité répond alors 404.
export const browserFrameWidth = 1280;
export const browserFrameHeight = 800;

export type BrowserTab = {id: string; title: string; url: string};
export type BrowserDownload = {name: string};
/** Sortie Internet du navigateur : directe depuis ce PC ou via le serveur Kiara. */
export type BrowserConnection = 'direct' | 'wireguard';
export type BrowserState = {
  ok: true;
  running: boolean;
  shared: boolean;
  connection: BrowserConnection;
  url: string;
  title: string;
  tabs: BrowserTab[];
  tab: string;
  downloads: BrowserDownload[];
};

export type BrowserAction =
  | {action: 'open'}
  | {action: 'close'}
  | {action: 'back'}
  | {action: 'forward'}
  | {action: 'reload'}
  | {action: 'new_tab'}
  | {action: 'close_tab'}
  | {action: 'share'; enabled: boolean}
  | {action: 'connection'; connection: BrowserConnection}
  | {action: 'navigate'; url: string}
  | {action: 'switch_tab'; id: string}
  | {action: 'click'; x: number; y: number}
  | {action: 'wheel'; dy: number}
  | {action: 'key'; key: string}
  | {action: 'text'; text: string};

export class BrowserError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'BrowserError';
  }
}

const statePath = '/client/browser/state';
const framePath = '/client/browser/frame';
const actionPath = '/client/browser';

const words = (value: unknown, fallback = '') =>
  typeof value === 'string' && value.trim() ? value.trim() : fallback;

function normalize(data: Record<string, unknown>): BrowserState {
  const tabs = Array.isArray(data.tabs) ? data.tabs.flatMap(item => {
    const tab = item as Record<string, unknown> | null;
    const id = words(tab?.id);
    const url = typeof tab?.url === 'string' ? tab.url : '';
    return id ? [{id, title: words(tab?.title, words(url, 'Nouvel onglet')), url}] : [];
  }) : [];
  const downloads = Array.isArray(data.downloads) ? data.downloads.flatMap(item => {
    const name = words((item as Record<string, unknown> | null)?.name);
    return name ? [{name}] : [];
  }) : [];
  return {
    ok: true,
    running: data.running === true,
    shared: data.shared === true,
    connection: data.connection === 'wireguard' ? 'wireguard' : 'direct',
    url: typeof data.url === 'string' ? data.url : '',
    title: words(data.title),
    tabs,
    tab: words(data.tab),
    downloads,
  };
}

async function refusal(response: Response, fallback: string): Promise<BrowserError> {
  let message = '';
  try {
    const data = await response.json() as Record<string, unknown> | null;
    message = words(data?.error);
  } catch {/* Réponse sans corps JSON : on garde le message métier. */}
  return new BrowserError(message || fallback);
}

export async function readBrowserState(signal?: AbortSignal): Promise<BrowserState> {
  const response = await agentFetch(statePath, {
    credentials: 'same-origin', signal, headers: {Accept: 'application/json'},
  });
  if (!response.ok) {
    throw await refusal(response, response.status === 404
      ? 'Le navigateur intégré n’est pas disponible sur cet appareil.'
      : 'Le navigateur de Kiara ne répond pas.');
  }
  const data = await response.json().catch(() => null) as Record<string, unknown> | null;
  if (!data || data.ok !== true) {
    throw new BrowserError(words(data?.error, 'Le navigateur de Kiara ne répond pas.'));
  }
  return normalize(data);
}

/** Retire l’enveloppe image/jpeg;base64 d’une capture, si elle est présente. */
function frameImage(value: string): string {
  const image = value.trim();
  return image.startsWith('data:') ? image.slice(image.indexOf(',') + 1).trim() : image;
}

export async function readBrowserFrame(signal?: AbortSignal): Promise<string> {
  const response = await agentFetch(framePath, {
    credentials: 'same-origin', signal, headers: {Accept: 'application/json'},
  });
  if (!response.ok) throw await refusal(response, 'L’aperçu de la page n’est pas disponible.');
  const body = (await response.text()).trim();
  if (!body) throw new BrowserError('L’aperçu de la page est vide.');
  // Le service répond {ok, image}, avec le JPEG en base64. Un service antérieur
  // renvoyait le base64 seul : on le tolère sans jamais confondre un refus.
  if (body.startsWith('{')) {
    let data: Record<string, unknown> | null = null;
    try { data = JSON.parse(body) as Record<string, unknown>; } catch { data = null; }
    if (data) {
      if (data.ok === false) {
        throw new BrowserError(words(data.error, 'L’aperçu de la page n’est pas disponible.'));
      }
      const image = typeof data.image === 'string' ? frameImage(data.image) : '';
      if (!image) throw new BrowserError('L’aperçu de la page est vide.');
      return image;
    }
  }
  return frameImage(body);
}

/** Une action peut répondre sans état complet : l’appelant relit alors GET state. */
export async function runBrowserAction(action: BrowserAction): Promise<BrowserState | null> {
  const response = await agentFetch(actionPath, {
    method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json', Accept: 'application/json'},
    body: JSON.stringify(action),
  });
  if (!response.ok) {
    throw await refusal(response, 'Cette action n’a pas pu être transmise au navigateur.');
  }
  const data = await response.json().catch(() => null) as Record<string, unknown> | null;
  if (data && data.ok === false) {
    throw new BrowserError(words(data.error, 'Cette action a échoué.'));
  }
  // Un accusé {ok:true} seul n’est pas un état : l’appelant relit alors GET state.
  return data && data.ok === true && typeof data.running === 'boolean' ? normalize(data) : null;
}

/** Le navigateur intégré n’existe que dans le client Windows natif. */
export function browserNativeHost(): boolean {
  return document.body.dataset.kiaraWindows === 'true'
    && document.body.dataset.kiaraDesktop === 'true';
}

/** Sonde de capacité : masque l’application hors client natif et sur toute erreur. */
export async function probeBrowser(signal?: AbortSignal): Promise<boolean> {
  if (!browserNativeHost()) return false;
  try {
    await readBrowserState(signal);
    return true;
  } catch {
    return false;
  }
}

export function browserMessage(error: unknown): string {
  if (error instanceof BrowserError) return error.message;
  if (error instanceof DOMException && error.name === 'AbortError') return '';
  return 'Le navigateur de Kiara ne répond pas.';
}

export type BrowserAddress = {url: string} | {error: string};

/**
 * Valide une adresse saisie localement : seules les pages web passent, et le
 * schéma est ajouté sans jamais ouvrir autre chose que http ou https.
 */
export function browserAddress(value: string): BrowserAddress {
  const input = value.trim();
  if (!input) return {error: 'Saisissez une adresse à ouvrir.'};
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(input)?.[1].toLocaleLowerCase('en');
  if (scheme && scheme !== 'http' && scheme !== 'https') {
    return {error: 'Seules les adresses http et https sont autorisées.'};
  }
  let parsed: URL;
  try {
    parsed = new URL(scheme ? input : `https://${input}`);
  } catch {
    return {error: 'Adresse incomplète : indiquez un site, par exemple exemple.fr.'};
  }
  if (!parsed.hostname) {
    return {error: 'Adresse incomplète : indiquez un site, par exemple exemple.fr.'};
  }
  return {url: parsed.toString()};
}

export type FrameRect = {left: number; top: number; width: number; height: number};
export type FramePoint = {x: number; y: number};

/**
 * Convertit un clic écran en coordonnées de la page distante. L’image est
 * affichée avec object-fit contain : les bandes vides sont ignorées et le clic
 * hors de l’image ne part jamais au navigateur.
 */
export function framePoint(rect: FrameRect, natural: {width: number; height: number}, point: {x: number; y: number}): FramePoint | null {
  const width = natural.width > 0 ? natural.width : browserFrameWidth;
  const height = natural.height > 0 ? natural.height : browserFrameHeight;
  if (!(rect.width > 0 && rect.height > 0) || !(width > 0 && height > 0)) return null;
  const scale = Math.min(rect.width / width, rect.height / height);
  if (!(scale > 0)) return null;
  const left = rect.left + (rect.width - width * scale) / 2;
  const top = rect.top + (rect.height - height * scale) / 2;
  const x = Math.round((point.x - left) / scale);
  const y = Math.round((point.y - top) / scale);
  if (x < 0 || y < 0 || x >= width || y >= height) return null;
  return {x, y};
}
