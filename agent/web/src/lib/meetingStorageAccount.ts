import {useSyncExternalStore} from 'react';

let account: string | null = null;
const listeners = new Set<() => void>();
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => {listeners.delete(notify);};
};

/** Call only with the operator returned by the authenticated session endpoint. */
export function bindMeetingAccount(id: unknown): boolean {
  if (typeof id !== 'string' || !id || id.length > 128) return false;
  if (account && account !== id) return false;
  if (account === null) {
    account = id;
    listeners.forEach(notify => notify());
  }
  return true;
}

export function useMeetingAccount() {
  return useSyncExternalStore(subscribe, () => account);
}

export function meetingStorageKey(key: string) {
  if (!account) throw new Error('Reconnectez votre compte pour ouvrir les brouillons de réunion.');
  return 'kiara.studio.' + encodeURIComponent(account) + '/' + key;
}
