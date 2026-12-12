import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { PublicationWait } from '../components/PublicationWait';
import { agentFetch, waitForPublication } from './agentRoutes';
import { invalidateSession, request } from './http';

type FetchCall = { url: string; init?: RequestInit };
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const writeCalls = (calls: FetchCall[], url = '/api/v1/projects') =>
  calls.filter(call => call.url === url && (call.init?.method ?? 'GET').toUpperCase() !== 'GET');
const statusCalls = (calls: FetchCall[]) => calls.filter(call => call.url === '/api/v1/publication-status');

beforeEach(() => { invalidateSession(); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it('rejoue une écriture jamais admise après le 204 de publication', async () => {
  vi.useFakeTimers();
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    if (url === '/api/v1/publication-status') return new Response(null, { status: 204 });
    return writeCalls(calls).length === 1
      ? new Response(JSON.stringify({ detail: 'Mise à jour' }), { status: 503, headers: { 'X-Kiara-Publication': 'waiting' } })
      : json({ ok: true });
  }));

  await expect(request('/api/v1/projects', {
    method: 'POST', body: JSON.stringify({ title: 'Projet' }), activity: false,
  }, 30_000)).resolves.toEqual({ ok: true });

  const writes = writeCalls(calls);
  expect(writes).toHaveLength(2);
  expect(writes[1].init?.body).toBe(JSON.stringify({ title: 'Projet' }));
  expect(statusCalls(calls)).toHaveLength(1);
  expect((statusCalls(calls)[0].init?.method ?? 'GET').toUpperCase()).toBe('GET');
  expect(new Headers(writes[1].init?.headers).get('X-Agent-Token')).toBe('jeton');
  expect(vi.getTimerCount()).toBe(0);
});

it('suspend le délai ordinaire pendant une mise à jour confirmée', async () => {
  vi.useFakeTimers();
  const started = Date.now();
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    if (url === '/api/v1/publication-status') {
      return Date.now() - started >= 60_000
        ? new Response(null, { status: 204 })
        : new Response(null, { status: 502 });
    }
    return writeCalls(calls).length === 1
      ? new Response(null, { status: 503, headers: { 'X-Kiara-Publication': 'waiting' } })
      : json({ ok: true });
  }));

  const pending = request('/api/v1/projects', { method: 'POST', body: '{}', activity: false }, 30_000);
  const resolved = expect(pending).resolves.toEqual({ ok: true });
  await vi.advanceTimersByTimeAsync(60_000);
  await resolved;
  expect(writeCalls(calls)).toHaveLength(2);
  expect(vi.getTimerCount()).toBe(0);
});

it('ne rejoue pas une réponse ordinaire même en 503', async () => {
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    return new Response(JSON.stringify({ detail: 'Service indisponible' }), { status: 503 });
  }));

  await expect(request('/api/v1/projects', { method: 'POST', body: '{}', activity: false }))
    .rejects.toMatchObject({ name: 'HttpError', status: 503 });
  expect(writeCalls(calls)).toHaveLength(1);
  expect(statusCalls(calls)).toHaveLength(0);
});

it('ne rejoue pas une panne réseau ambiguë', async () => {
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    throw new TypeError('Connexion interrompue');
  }));

  await expect(request('/api/v1/projects', { method: 'POST', body: '{}', activity: false }))
    .rejects.toBeInstanceOf(TypeError);
  expect(writeCalls(calls)).toHaveLength(1);
  expect(statusCalls(calls)).toHaveLength(0);
});

it('respecte l’annulation pendant l’attente sans rejouer', async () => {
  vi.useFakeTimers();
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    if (url === '/api/v1/publication-status') return new Response(null, { status: 502 });
    return new Response(null, { status: 503, headers: { 'X-Kiara-Publication': 'waiting' } });
  }));

  const controller = new AbortController();
  const reason = new DOMException('Écran fermé', 'AbortError');
  const pending = request('/api/v1/projects', { method: 'POST', body: '{}', activity: false, signal: controller.signal });
  const rejected = expect(pending).rejects.toBe(reason);
  await vi.advanceTimersByTimeAsync(0);
  expect(statusCalls(calls)).toHaveLength(1);
  controller.abort(reason);
  await rejected;
  await vi.advanceTimersByTimeAsync(10_000);
  expect(writeCalls(calls)).toHaveLength(1);
  expect(vi.getTimerCount()).toBe(0);
});

it('borne l’attente confirmée à quatre minutes puis rend le 503 sans rejeu', async () => {
  vi.useFakeTimers();
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    if (url === '/api/v1/publication-status') return new Response(null, { status: 502 });
    return new Response(null, { status: 503, headers: { 'X-Kiara-Publication': 'waiting' } });
  }));

  const pending = request('/api/v1/projects', { method: 'POST', body: '{}', activity: false });
  const rejected = expect(pending).rejects.toMatchObject({ name: 'HttpError', status: 503 });
  await vi.advanceTimersByTimeAsync(239_999);
  expect(writeCalls(calls)).toHaveLength(1);
  await vi.advanceTimersByTimeAsync(1);
  await rejected;
  expect(writeCalls(calls)).toHaveLength(1);
  expect(vi.getTimerCount()).toBe(0);
});

it('refuse de rejouer un corps en flux non réutilisable', async () => {
  const calls: FetchCall[] = [];
  vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    if (url === '/api/v1/session') return json({ token: 'jeton' });
    return new Response(JSON.stringify({ detail: 'Mise à jour' }), { status: 503, headers: { 'X-Kiara-Publication': 'waiting' } });
  }));

  await expect(request('/api/v1/projects', { method: 'POST', body: new ReadableStream(), activity: false }))
    .rejects.toMatchObject({ name: 'HttpError', status: 503 });
  expect(writeCalls(calls)).toHaveLength(1);
  expect(statusCalls(calls)).toHaveLength(0);
});

it('affiche un état discret seulement pendant l’attente réelle', async () => {
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 502 })));
  render(<PublicationWait />);
  const status = screen.getByRole('status');
  expect(status.textContent).toBe('');

  const controller = new AbortController();
  let waiting!: Promise<void>;
  act(() => { waiting = waitForPublication(controller.signal); });
  await act(async () => { await vi.advanceTimersByTimeAsync(0); });
  expect(status.textContent).toContain('Mise à jour de Kiara. Reprise automatique.');

  await act(async () => { controller.abort(); await waiting.catch(() => {}); });
  expect(status.textContent).toBe('');
  expect(vi.getTimerCount()).toBe(0);
});

it('reprend une lecture directe par le même circuit que les écritures', async () => {
  const fetcher = vi.fn()
    .mockResolvedValueOnce(new Response(null, {status:503, headers:{'X-Kiara-Publication':'waiting'}}))
    .mockResolvedValueOnce(new Response(null, {status:204}))
    .mockResolvedValueOnce(new Response('document'));
  vi.stubGlobal('fetch', fetcher);
  const response = await agentFetch('/api/v1/projects/document');
  expect(await response.text()).toBe('document');
  expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
    '/api/v1/projects/document', '/api/v1/publication-status', '/api/v1/projects/document',
  ]);
});
