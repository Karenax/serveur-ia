import { agentFetch, agentFetchOnce, canWaitForPublication, waitForPublication } from './agentRoutes';
import { PublicationWaitTimeout, getPublicationWaitSnapshot, isPublicationWait } from './publicationWait';
import { beginActivity, automaticRequestActivity } from './asyncActivity';
import { HttpError } from './httpError';

export type RequestOptions = RequestInit & { activity?: string | false };
let session: Promise<string> | undefined;
export function invalidateSession() { session=undefined; }

export async function token(): Promise<string> {
  session ??= agentFetch("/api/v1/session", { credentials: "same-origin" })
    .then(async response => {
      if (!response.ok) throw new Error("Session locale indisponible");
      const {token} = await response.json();
      return typeof token === 'string' ? token : '';
    }).catch(error => { session = undefined; throw error; });
  return session;
}

export async function request<T>(url: string, init: RequestOptions = {}, timeoutMs = 0): Promise<T> {
  const { activity, ...fetchInit } = init;
  const method = (init.method ?? 'GET').toUpperCase();
  const label=activity??automaticRequestActivity(url,method);
  const finish = label === false ? () => {} : beginActivity(label);
  try {
    const headers = new Headers(init.headers);
    if (!headers.has("Content-Type") && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
    const localStop = method === 'POST' && document.body.dataset.kiaraCapture === 'true'
      && /^\/api\/v1\/meeting-sessions\/[0-9a-f-]{36}\/native-capture\/stop$/.test(url);
    if (!localStop && !["GET", "HEAD"].includes(method)) headers.set("X-Agent-Token", await token());
    const canResume = canWaitForPublication(url, fetchInit);
    const wait = async () => {
      try { await waitForPublication(init.signal); }
      catch (error) {
        if (error instanceof PublicationWaitTimeout) throw new HttpError(503, error.message);
        throw error;
      }
    };
    if (canResume && getPublicationWaitSnapshot()) await wait();
    let resumed = false;
    for (;;) {
      const controller = new AbortController();
      const externalSignal = init.signal;
      const externalAbort = () => controller.abort(externalSignal?.reason);
      if (externalSignal?.aborted) externalAbort();
      else externalSignal?.addEventListener("abort", externalAbort, { once: true });
      let timeout = timeoutMs > 0 ? window.setTimeout(() => controller.abort(), timeoutMs) : undefined;
      try {
        const response = await agentFetchOnce(url, { ...fetchInit, headers, signal: controller.signal });
        if (!resumed && canResume && isPublicationWait(response)) {
          if (timeout !== undefined) { window.clearTimeout(timeout); timeout = undefined; }
          resumed = true;
          await wait();
          continue;
        }
        const data = await response.json().catch(error => {
          if (response.status === 413 && error instanceof SyntaxError) {
            throw new HttpError(413, "La limite d’envoi est dépassée.");
          }
          throw error;
        });
        if (!response.ok) {
          if (response.status === 403) session = undefined;
          const detail = data.detail;
          throw new HttpError(response.status,typeof detail === "string" ? detail : detail?.message ?? JSON.stringify(detail ?? data),detail);
        }
        return data as T;
      } finally {
        if (timeout !== undefined) window.clearTimeout(timeout);
        externalSignal?.removeEventListener("abort", externalAbort);
      }
    }
  } finally { finish(); }
}
