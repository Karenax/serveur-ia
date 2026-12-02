// The HTTPS portal keeps new text drafts for the lifetime of the tab.
export const noteDraftExpiresWithTab = () => window.location.protocol === "https:";

export function readNoteDraftText(key: string): string | null {
  if (noteDraftExpiresWithTab()) {
    const active = sessionStorage.getItem(key);
    if (active !== null) return active;
  }
  return localStorage.getItem(key);
}

export function writeNoteDraftText(key: string, value: string): void {
  const storage = noteDraftExpiresWithTab() ? sessionStorage : localStorage;
  storage.setItem(key, value);
}

export function removeNoteDraftText(key: string): void {
  if (noteDraftExpiresWithTab()) sessionStorage.removeItem(key);
  localStorage.removeItem(key);
}
