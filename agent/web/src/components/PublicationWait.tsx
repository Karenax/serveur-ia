import { useSyncExternalStore } from 'react';
import { getPublicationWaitSnapshot, subscribePublicationWait } from '../lib/publicationWait';
import './publication-wait.css';

export function PublicationWait() {
  const waiting = useSyncExternalStore(subscribePublicationWait, getPublicationWaitSnapshot, () => false);
  return <div className="publication-wait-live" role="status" aria-live="polite" aria-atomic="true">
    {waiting && <div className="publication-wait-indicator">
      <span className="publication-wait-dot" aria-hidden="true" />
      <span>Mise à jour de Kiara. Reprise automatique.</span>
    </div>}
  </div>;
}
