import { afterEach, expect, it, vi } from 'vitest';
import {
  browserAddress, browserMessage, browserNativeHost, framePoint, probeBrowser, readBrowserFrame,
  readBrowserState, runBrowserAction, BrowserError,
} from './browserApi';

afterEach(() => {vi.unstubAllGlobals(); vi.restoreAllMocks(); delete document.body.dataset.kiaraWindows; delete document.body.dataset.kiaraDesktop;});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), {status, headers: {'content-type': 'application/json'}});
const native = () => {document.body.dataset.kiaraWindows = 'true'; document.body.dataset.kiaraDesktop = 'true';};

const state = {
  ok: true, running: true, shared: false, url: 'https://exemple.fr/', title: 'Exemple',
  tabs: [{id: 't1', title: 'Exemple', url: 'https://exemple.fr/'}], tab: 't1', downloads: [{name: 'devis.pdf'}],
};

it('lit l’état du navigateur et normalise les onglets et téléchargements', async () => {
  const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => json({...state, tabs: [...state.tabs, {title: 'Sans identifiant'}], downloads: [{}, {name: 'plan.pdf'}]}));
  vi.stubGlobal('fetch', fetchMock);
  const current = await readBrowserState();
  expect(current.running).toBe(true);
  expect(current.tabs).toEqual([{id: 't1', title: 'Exemple', url: 'https://exemple.fr/'}]);
  expect(current.downloads).toEqual([{name: 'plan.pdf'}]);
  expect(String(fetchMock.mock.calls[0][0])).toBe('/client/browser/state');
});

it('normalise la connexion Internet, « directe » par défaut', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({...state, connection: 'wireguard'})));
  expect((await readBrowserState()).connection).toBe('wireguard');
  vi.stubGlobal('fetch', vi.fn(async () => json(state)));
  expect((await readBrowserState()).connection).toBe('direct');
  vi.stubGlobal('fetch', vi.fn(async () => json({...state, connection: 'autre'})));
  expect((await readBrowserState()).connection).toBe('direct');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, running: true, connection: 'wireguard'})));
  expect((await runBrowserAction({action: 'connection', connection: 'wireguard'}))?.connection).toBe('wireguard');
});

it('remonte le message métier du service et la panne réseau en français', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: false, error: 'La page ne répond pas.'})));
  await expect(readBrowserState()).rejects.toThrow('La page ne répond pas.');
  vi.stubGlobal('fetch', vi.fn(async () => json({detail: 'x'}, 500)));
  const error = await readBrowserState().catch(failure => failure);
  expect(error).toBeInstanceOf(BrowserError);
  expect(browserMessage(error)).toBe('Le navigateur de Kiara ne répond pas.');
});

it('lit l’image jpeg de la réponse JSON et traite un refus explicite', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, image: ' QUJD ', url: 'https://exemple.fr/'})));
  expect(await readBrowserFrame()).toBe('QUJD');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, image: 'data:image/jpeg;base64,QUJD'})));
  expect(await readBrowserFrame()).toBe('QUJD');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: false, error: 'La capture est indisponible.'})));
  await expect(readBrowserFrame()).rejects.toThrow('La capture est indisponible.');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: false, error: ''})));
  await expect(readBrowserFrame()).rejects.toThrow('L’aperçu de la page n’est pas disponible.');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, image: ''})));
  await expect(readBrowserFrame()).rejects.toThrow('L’aperçu de la page est vide.');
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: false, error: 'Capture refusée.'}, 503)));
  await expect(readBrowserFrame()).rejects.toThrow('Capture refusée.');
});

it('ne rend un état que si running est présent et relit l’état ensuite', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true})));
  expect(await runBrowserAction({action: 'reload'})).toBeNull();
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, running: true})));
  expect((await runBrowserAction({action: 'reload'}))?.running).toBe(true);
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: true, running: false, tabs: []})));
  expect((await runBrowserAction({action: 'open'}))?.running).toBe(false);
  vi.stubGlobal('fetch', vi.fn(async () => json(state)));
  expect((await runBrowserAction({action: 'open'}))?.running).toBe(true);
  vi.stubGlobal('fetch', vi.fn(async () => json({ok: false, error: 'Page introuvable.'})));
  await expect(runBrowserAction({action: 'navigate', url: 'https://vide.fr'})).rejects.toThrow('Page introuvable.');
});

it('ne sonde le service que dans le client Windows natif et gère le 404', async () => {
  const fetchMock = vi.fn(async () => json(state));
  vi.stubGlobal('fetch', fetchMock);
  expect(browserNativeHost()).toBe(false);
  expect(await probeBrowser()).toBe(false);
  expect(fetchMock).not.toHaveBeenCalled();
  native();
  expect(browserNativeHost()).toBe(true);
  expect(await probeBrowser()).toBe(true);
  vi.stubGlobal('fetch', vi.fn(async () => json({detail: 'introuvable'}, 404)));
  expect(await probeBrowser()).toBe(false);
});

it('valide une adresse sans jamais accepter un autre schéma', () => {
  expect(browserAddress('exemple.fr')).toEqual({url: 'https://exemple.fr/'});
  expect(browserAddress('  http://intranet/plan  ')).toEqual({url: 'http://intranet/plan'});
  expect(browserAddress('javascript:alert(1)')).toEqual({error: 'Seules les adresses http et https sont autorisées.'});
  expect(browserAddress('file:///C:/secret.txt')).toEqual({error: 'Seules les adresses http et https sont autorisées.'});
  expect(browserAddress('   ')).toEqual({error: 'Saisissez une adresse à ouvrir.'});
  expect('error' in browserAddress('https://')).toBe(true);
});

it('convertit un clic en coordonnées de page sans déformation ni bande vide', () => {
  const rect = {left: 100, top: 40, width: 640, height: 400};
  expect(framePoint(rect, {width: 1280, height: 800}, {x: 420, y: 240})).toEqual({x: 640, y: 400});
  // Image 1280x800 dans une boîte 640x500 : 50 px de bande en haut et en bas.
  const letterboxed = {left: 0, top: 0, width: 640, height: 500};
  expect(framePoint(letterboxed, {width: 1280, height: 800}, {x: 320, y: 10})).toBeNull();
  expect(framePoint(letterboxed, {width: 1280, height: 800}, {x: 320, y: 250})).toEqual({x: 640, y: 400});
  expect(framePoint({left: 0, top: 0, width: 0, height: 0}, {width: 0, height: 0}, {x: 1, y: 1})).toBeNull();
});
