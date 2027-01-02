import { useId, useState } from 'react';

type Invoke = (command: string, args?: Record<string, unknown>) => Promise<unknown>;

// La commande native n’existe que sous Windows, dans la fenêtre principale.
// La fenêtre détachée est reconnue à sa route fixe et ne montre pas le bouton.
function invokeDetachement(): Invoke | null {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') return null;
  if (!navigator.userAgent.includes('Windows')) return null;
  if (new URL(window.location.href).searchParams.get('kiara-browser') === 'detached') return null;
  const tauri = (window as Window & {
    __TAURI__?: { core?: { invoke?: Invoke } };
  }).__TAURI__;
  const invoke = tauri?.core?.invoke;
  return typeof invoke === 'function' ? invoke : null;
}

export function BrowserDetach() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const errorId = useId();
  const invoke = invokeDetachement();

  if (!invoke) return null;
  const execute = invoke;

  async function detach() {
    if (pending) return;
    setPending(true);
    setError('');
    try {
      await execute('navigateur_detacher');
    } catch (failure) {
      const detail = typeof failure === 'string' && failure.trim() && failure.length <= 200
        ? failure.trim()
        : '';
      setError(detail || 'Impossible de détacher le navigateur. Réessayez ; si le problème persiste, gardez cette fenêtre ouverte.');
    } finally {
      setPending(false);
    }
  }

  return <>
    <button type="button" className="button secondary" disabled={pending}
      aria-describedby={error ? errorId : undefined} onClick={() => void detach()}>
      {pending ? 'Détachement…' : 'Détacher'}
    </button>
    {error && <p className="kiara-browser-alert" id={errorId} role="alert">{error}</p>}
  </>;
}
