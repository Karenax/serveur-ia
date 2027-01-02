import { StrictMode } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { BrowserWorkspace, browserCadence } from './BrowserWorkspace';

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {status, headers: {'content-type': 'application/json'}});
const open = {ok: true, running: true, shared: false, connection: 'direct', url: 'https://exemple.fr/', title: 'Exemple',
  tabs: [{id: 't1', title: 'Exemple', url: 'https://exemple.fr/'}], tab: 't1', downloads: []};
const closed = {ok: true, running: false, shared: false, connection: 'direct', url: '', title: '', tabs: [], tab: '', downloads: []};

type Body = Record<string, unknown>;
let calls: {url: string; method: string; body?: Body}[] = [];

function service(initial: () => Body, onPost?: (body: Body) => Body) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) as Body : undefined;
    calls.push({url, method, body});
    if (url.endsWith('/client/browser/state')) return json(initial());
    // Le service répond {ok, image} : le JPEG en base64, jamais du texte brut.
    if (url.endsWith('/client/browser/frame')) return json({ok: true, image: 'QUJD', title: 'Exemple'});
    if (method === 'POST' && url.endsWith('/client/browser')) return json(onPost?.(body ?? {}) ?? {ok: true});
    return json({ok: false, error: 'Route inconnue.'}, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

const posts = () => calls.filter(call => call.method === 'POST').map(call => call.body);
const viewport = () => screen.getByRole('group', {name: 'Page affichée par le navigateur'});
const rect = {left: 100, top: 40, width: 640, height: 400, right: 740, bottom: 440, x: 100, y: 40, toJSON: () => ({})} as DOMRect;

beforeEach(() => {calls = [];});
afterEach(() => {cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); vi.useRealTimers();});

it('rend la navigation utile dès le premier affichage sans clic d’ouverture', async () => {
  let current: Body = closed;
  service(() => current, body => {
    if (body.action === 'open') current = open;
    return {ok: true};
  });
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  expect(posts()).toEqual([{action: 'open'}]);
  expect(screen.getByRole('button', {name: 'Autoriser Kiara'})).toBeTruthy();
});

it('ne relance pas le navigateur après un arrêt explicite', async () => {
  let current: Body = open;
  service(() => current, body => {
    if (body.action === 'close') current = closed;
    return {ok: true};
  });
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  fireEvent.click(screen.getByRole('button', {name: 'Arrêter'}));
  await screen.findByRole('button', {name: 'Ouvrir le navigateur'});
  await new Promise(resolve => window.setTimeout(resolve, 60));
  expect(posts()).toEqual([{action: 'close'}]);
  expect(screen.queryByRole('img')).toBeNull();
});

it('transmet un clic aux coordonnées de la page, sans déformation', async () => {
  service(() => open);
  render(<BrowserWorkspace/>);
  const image = await screen.findByRole('img', {name: 'Page Exemple'});
  vi.spyOn(HTMLImageElement.prototype, 'getBoundingClientRect').mockReturnValue(rect);
  fireEvent.click(image, {clientX: 420, clientY: 240});
  await waitFor(() => expect(posts()).toContainEqual({action: 'click', x: 640, y: 400}));
});

it('saisit directement au clavier, accents et touches spéciales comprises', async () => {
  service(() => open);
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  const view = viewport();
  for (const key of ['b', 'o', 'n', 'j', 'o', 'u', 'r']) fireEvent.keyDown(view, {key});
  await waitFor(() => expect(posts()).toContainEqual({action: 'text', text: 'bonjour'}));
  expect(posts().filter(call => call?.action === 'text')).toHaveLength(1);

  fireEvent.keyDown(view, {key: 'é'});
  fireEvent.keyDown(view, {key: 'Enter'});
  await waitFor(() => expect(posts()).toContainEqual({action: 'text', text: 'é'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'key', key: 'Enter'}));
  const order = posts().map(call => call?.action);
  expect(order.lastIndexOf('text')).toBeLessThan(order.indexOf('key'));

  fireEvent.keyDown(view, {key: 'Tab'});
  fireEvent.keyDown(view, {key: 'x', ctrlKey: true});
  expect(posts().filter(call => call?.action === 'key')).toHaveLength(1);
});

it('colle le presse-papiers dans la page sans champ en clair', async () => {
  service(() => open);
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  expect(screen.queryByLabelText('Texte à saisir dans la page')).toBeNull();
  fireEvent.paste(viewport(), {clipboardData: {getData: () => 'mot de passe secret'}});
  await waitFor(() => expect(posts()).toContainEqual({action: 'text', text: 'mot de passe secret'}));
});

it('ne perd pas la frappe pendant qu’une requête est en cours', async () => {
  let release: () => void = () => {};
  const gate = new Promise<void>(resolve => { release = resolve; });
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) as Body : undefined;
    calls.push({url, method, body});
    if (url.endsWith('/client/browser/state')) return json(open);
    if (url.endsWith('/client/browser/frame')) return json({ok: true, image: 'QUJD'});
    if (method === 'POST') {
      if (body?.action === 'click') await gate;
      return json({ok: true});
    }
    return json({ok: false}, 404);
  });
  vi.stubGlobal('fetch', fetchMock);
  render(<BrowserWorkspace/>);
  const image = await screen.findByRole('img', {name: 'Page Exemple'});
  vi.spyOn(HTMLImageElement.prototype, 'getBoundingClientRect').mockReturnValue(rect);
  fireEvent.click(image, {clientX: 420, clientY: 240});
  await waitFor(() => expect(posts()).toContainEqual({action: 'click', x: 640, y: 400}));
  fireEvent.keyDown(viewport(), {key: 'a'});
  fireEvent.keyDown(viewport(), {key: 'b'});
  release();
  await waitFor(() => expect(posts()).toContainEqual({action: 'text', text: 'ab'}));
});

it('charge l’aperçu malgré le double montage de React StrictMode', async () => {
  service(() => open);
  render(<StrictMode><BrowserWorkspace/></StrictMode>);
  await screen.findByRole('img', {name: 'Page Exemple'});
});

it('transmet le partage explicite et le changement d’onglet', async () => {
  let current: Body = open;
  service(() => current, body => {
    if (body.action === 'share') current = {...open, shared: body.enabled === true};
    return {ok: true};
  });
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  fireEvent.click(screen.getByRole('button', {name: 'Autoriser Kiara'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'share', enabled: true}));
  fireEvent.click(await screen.findByRole('button', {name: 'Reprendre la main'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'share', enabled: false}));
  expect(screen.getByText('Page privée : seule votre main agit.')).toBeTruthy();
});

it('relit l’état quand l’action ne renvoie pas d’état complet', async () => {
  service(() => open);
  const fetchMock = globalThis.fetch as unknown as ReturnType<typeof vi.fn>;
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  const reads = fetchMock.mock.calls.filter(call => String(call[0]).endsWith('/state')).length;
  fireEvent.click(screen.getByRole('button', {name: 'Actualiser'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'reload'}));
  await waitFor(() => expect(fetchMock.mock.calls.filter(call => String(call[0]).endsWith('/state')).length).toBeGreaterThan(reads));
});

it('ne sollicite pas le service quand la fenêtre reste en arrière-plan', async () => {
  const fetchMock = service(() => open);
  const view = render(<BrowserWorkspace active={false}/>);
  await Promise.resolve();
  expect(fetchMock).not.toHaveBeenCalled();
  view.rerender(<BrowserWorkspace active/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  expect(fetchMock).toHaveBeenCalled();
});

it('présente les téléchargements et les refus du service en français', async () => {
  service(() => ({...open, downloads: [{name: 'devis.pdf'}]}), () => ({ok: false, error: 'La page a été fermée par le site.'}));
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  fireEvent.click(screen.getByText('Téléchargements (1)'));
  expect(screen.getByText('devis.pdf')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name: 'Actualiser'}));
  expect((await screen.findByRole('alert')).textContent).toBe('La page a été fermée par le site.');
});

it('refuse une adresse qui n’est pas une page web', async () => {
  service(() => open);
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  fireEvent.change(screen.getByLabelText('Adresse de la page'), {target: {value: 'javascript:alert(1)'}});
  fireEvent.click(screen.getByRole('button', {name: 'Ouvrir l’adresse'}));
  expect(screen.getByRole('alert').textContent).toBe('Seules les adresses http et https sont autorisées.');
  expect(posts().some(call => call?.action === 'navigate')).toBe(false);
  fireEvent.change(screen.getByLabelText('Adresse de la page'), {target: {value: 'exemple.fr/plan'}});
  fireEvent.click(screen.getByRole('button', {name: 'Ouvrir l’adresse'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'navigate', url: 'https://exemple.fr/plan'}));
});

it('change d’onglet et ferme l’onglet actif', async () => {
  const two = {...open, tabs: [{id: 't1', title: 'Un', url: 'https://un.fr/'}, {id: 't2', title: 'Deux', url: 'https://deux.fr/'}], tab: 't1'};
  service(() => two);
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  fireEvent.click(screen.getByRole('button', {name: 'Deux'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'switch_tab', id: 't2'}));
  fireEvent.click(screen.getByRole('button', {name: 'Fermer l’onglet actif'}));
  await waitFor(() => expect(posts()).toContainEqual({action: 'close_tab'}));
});

it('demande confirmation avant de changer de connexion Internet et annule au refus', async () => {
  let current: Body = open;
  service(() => current, body => {
    if (body.action === 'connection') current = {...open, connection: body.connection};
    return {ok: true};
  });
  const confirm = vi.spyOn(window, 'confirm');
  render(<BrowserWorkspace/>);
  await screen.findByRole('img', {name: 'Page Exemple'});
  const select = () => screen.getByLabelText('Connexion Internet') as HTMLSelectElement;
  expect(select().value).toBe('direct');

  confirm.mockReturnValue(false);
  fireEvent.change(select(), {target: {value: 'wireguard'}});
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(confirm.mock.calls[0][0]).toContain('redémarre le navigateur');
  expect(posts().some(call => call?.action === 'connection')).toBe(false);
  expect(select().value).toBe('direct');

  confirm.mockReturnValue(true);
  fireEvent.change(select(), {target: {value: 'wireguard'}});
  await waitFor(() => expect(posts()).toContainEqual({action: 'connection', connection: 'wireguard'}));
  await waitFor(() => expect(select().value).toBe('wireguard'));
});

it('relit l’état réel après un échec de connexion, même navigateur arrêté', async () => {
  const current: Body = closed;
  service(() => current, body => {
    if (body.action === 'connection') return {ok: false, error: 'Le serveur Kiara ne répond pas.'};
    return {ok: true};
  });
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  render(<BrowserWorkspace/>);
  await screen.findByRole('button', {name: 'Ouvrir le navigateur'});
  await waitFor(() => expect((screen.getByLabelText('Connexion Internet') as HTMLSelectElement).disabled).toBe(false));
  const reads = calls.filter(call => call.method === 'GET' && call.url.endsWith('/state')).length;
  fireEvent.change(screen.getByLabelText('Connexion Internet'), {target: {value: 'wireguard'}});
  expect((await screen.findByRole('alert')).textContent).toBe('Le serveur Kiara ne répond pas.');
  await waitFor(() => expect(calls.filter(call => call.method === 'GET' && call.url.endsWith('/state')).length)
    .toBeGreaterThan(reads));
  // Aucune bascule implicite vers « directe » : le choix affiché suit l’état relu.
  expect((screen.getByLabelText('Connexion Internet') as HTMLSelectElement).value).toBe('direct');
  expect(posts().filter(call => call?.action === 'connection')).toEqual([{action: 'connection', connection: 'wireguard'}]);
});

it('accélère l’aperçu pendant le pilotage et le ralentit au repos', () => {
  expect(browserCadence(0)).toBeGreaterThanOrEqual(120);
  expect(browserCadence(500)).toBeLessThanOrEqual(220);
  expect(browserCadence(2000)).toBeLessThanOrEqual(220);
  expect(browserCadence(60000)).toBeGreaterThan(220);
});
