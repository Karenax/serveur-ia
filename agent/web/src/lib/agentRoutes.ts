import { getPublicationWaitSnapshot, isPublicationWait, reusableRequestBody, waitForPublicationOpen } from './publicationWait';

const portalPrefix = (path: string): string => /^\/(kiara|agent)(?=\/)/.exec(path)?.[0] ?? '';

export function agentPath(path: string): string {
  return /^\/(?:app|api\/v1|v1|assets)(?:[/?#]|$)/.test(path)
    ? portalPrefix(window.location.pathname) + path : path;
}

export function agentLocation(path: string): string {
  return path.slice(portalPrefix(path).length);
}

export function agentFetchOnce(path: string, init?: RequestInit): Promise<Response> {
  return fetch(agentPath(path), init);
}

export function waitForPublication(signal?: AbortSignal | null): Promise<void> {
  return waitForPublicationOpen(agentPath('/api/v1/publication-status'), signal);
}

export function canWaitForPublication(path: string, init?: RequestInit): boolean {
  return /^\/(?:api\/v1|v1)\//.test(path)
    && !/(?:\/native-capture(?:\/|$)|\/kiara\/linux-system-audio$)/.test(path)
    && reusableRequestBody(init?.body);
}

export async function agentFetch(path: string, init?: RequestInit): Promise<Response> {
  const canWait = canWaitForPublication(path, init);
  if (canWait && getPublicationWaitSnapshot()) await waitForPublication(init?.signal);
  const response = await agentFetchOnce(path, init);
  if (!canWait || !isPublicationWait(response)) return response;
  await waitForPublication(init?.signal);
  return agentFetchOnce(path, init);
}

export function isManagedDesktop(): boolean {
  return document.body.dataset.kiaraManagedDesktop === 'true'
    || (document.body.dataset.kiaraWindows === 'true' && document.body.dataset.kiaraDesktop === 'true');
}

export function conversationsHref(): string | null {
  if (document.body.dataset.kiaraWebConversations === 'true') return agentPath('/app/conversations');
  if (document.body.dataset.kiaraDesktop === 'true' || isManagedDesktop()) return '/chat';
  return null;
}

export function conversationsContentHref(): string | null {
  if (isManagedDesktop()) {
    return '/chat?window=desktop';
  }
  if (document.body.dataset.kiaraWebConversations === 'true') return agentPath('/app/conversations/content');
  return null;
}

export function projectConversationHref(projectId = ''): string | null {
  if (isManagedDesktop()) {
    return agentPath('/app/conversations' + (projectId ? '?project=' + encodeURIComponent(projectId) : ''));
  }
  if (document.body.dataset.kiaraWebConversations !== 'true'
      && document.body.dataset.kiaraProjectConversation !== 'true') return null;
  const path = conversationsHref();
  return path ? path + '#projet=' + encodeURIComponent(projectId) : null;
}
