import {afterEach, expect, it, vi} from 'vitest';

async function openAccount(account: string) {
  vi.resetModules();
  const {bindMeetingAccount, meetingStorageKey} = await import('./meetingStorageAccount');
  expect(bindMeetingAccount(account)).toBe(true);
  const {meetingDraftKey} = await import('../hooks/useMeetingSessionSnapshot');
  return {meetingStorageKey, meetingDraftKey};
}

afterEach(() => localStorage.clear());

it('sépare deux connexions au même Studio et conserve les données non attribuées', async () => {
  const old = 'agent.meeting-note.v1.seance';
  localStorage.setItem(old, 'Ancien brouillon à vérifier');
  const first = await openAccount('premier');
  const firstAudio = first.meetingStorageKey('audio');
  expect(localStorage.getItem(first.meetingDraftKey('seance'))).toBeNull();
  localStorage.setItem(first.meetingDraftKey('seance'), 'Brouillon du premier');
  const second = await openAccount('second');
  expect(localStorage.getItem(second.meetingDraftKey('seance'))).toBeNull();
  expect(second.meetingStorageKey('audio')).not.toBe(firstAudio);
  localStorage.setItem(second.meetingDraftKey('seance'), 'Brouillon du second');
  const reopened = await openAccount('premier');
  expect(localStorage.getItem(reopened.meetingDraftKey('seance'))).toBe('Brouillon du premier');
  expect(localStorage.getItem(old)).toBe('Ancien brouillon à vérifier');
});
