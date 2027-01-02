import {
  useCallback, useEffect, useId, useRef, useState,
  type ClipboardEvent as ReactClipboardEvent, type FormEvent,
  type ChangeEvent as ReactChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent, type MouseEvent as ReactMouseEvent,
} from 'react';
import { Glyph, P } from '../os/icons';
import {
  browserAddress, browserMessage, framePoint, readBrowserFrame, readBrowserState, runBrowserAction,
  type BrowserAction, type BrowserConnection, type BrowserState,
} from '../lib/browserApi';
import { EmptyState, ErrorState, LoadingState } from './Ui';
import { BrowserDetach } from './BrowserDetach';
import './browser-workspace.css';

// L’aperçu suit la main : cadence vive juste après une interaction, détendue au
// repos. Une seule requête part à la fois, et jamais quand la fenêtre est cachée.
export const browserCadence = (idleMs: number): number =>
  idleMs < 1200 ? 150 : idleMs < 5000 ? 220 : 900;

const stateEvery = 4;
const wheelDelay = 140;
const typeDelay = 160;

const forwardable = new Set([
  'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Enter', 'Escape', 'Backspace',
  'Delete', 'Home', 'End', 'PageUp', 'PageDown',
]);

const actionLabel = (action: BrowserAction): string => {
  switch (action.action) {
    case 'text': return 'Saisie du texte';
    case 'key': return 'Touche transmise à la page';
    case 'click': return 'Clic transmis à la page';
    case 'wheel': return 'Défilement de la page';
    case 'navigate': return 'Ouverture de l’adresse';
    case 'open': return 'Ouverture du navigateur';
    case 'close': return 'Arrêt du navigateur';
    case 'share': return action.enabled ? 'Partage de la page' : 'Reprise de la main';
    case 'connection': return 'Changement de connexion Internet';
    case 'switch_tab': return 'Changement d’onglet';
    case 'close_tab': return 'Fermeture de l’onglet';
    case 'new_tab': return 'Ouverture d’un onglet';
    case 'back': return 'Retour à la page précédente';
    case 'forward': return 'Page suivante';
    case 'reload': return 'Actualisation de la page';
  }
};

export function BrowserWorkspace({active = true}: {active?: boolean}) {
  const [state, setState] = useState<BrowserState | null>(null);
  const [frame, setFrame] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [alert, setAlert] = useState('');
  const [imageError, setImageError] = useState('');
  const [busy, setBusy] = useState('');
  const [draft, setDraft] = useState('');
  const [addressError, setAddressError] = useState('');

  const addressId = useId();
  const hintId = useId();
  const connectionId = useId();

  const mounted = useRef(true);
  const aborting = useRef<AbortController | null>(null);
  const stateInFlight = useRef(false);
  const frameInFlight = useRef(false);
  const busyFlag = useRef(false);
  const stateRef = useRef<BrowserState | null>(null);
  const editing = useRef(false);
  const viewport = useRef<HTMLDivElement>(null);
  const wheelAmount = useRef(0);
  const wheelTimer = useRef<number | undefined>(undefined);
  const activity = useRef(0);
  const typedBuffer = useRef('');
  const typedTimer = useRef<number | undefined>(undefined);
  const autoOpen = useRef(true);
  const stopped = useRef(false);
  const queue = useRef<BrowserAction[]>([]);
  const pumping = useRef(false);

  const signal = useCallback(() => {
    const current = aborting.current;
    if (current && !current.signal.aborted) return current.signal;
    if (!mounted.current) {
      const dead = new AbortController();
      dead.abort();
      return dead.signal;
    }
    const next = new AbortController();
    aborting.current = next;
    return next.signal;
  }, []);

  const touch = useCallback(() => { activity.current = Date.now(); }, []);

  useEffect(() => {
    // React StrictMode monte, démonte puis remonte : chaque montage repart d’un
    // contrôleur neuf pour que le chargement suivant ne voie pas un signal avorté.
    mounted.current = true;
    aborting.current = new AbortController();
    stateInFlight.current = false;
    frameInFlight.current = false;
    return () => {
      mounted.current = false;
      aborting.current?.abort();
      aborting.current = null;
      stateInFlight.current = false;
      frameInFlight.current = false;
      if (wheelTimer.current !== undefined) window.clearTimeout(wheelTimer.current);
      if (typedTimer.current !== undefined) window.clearTimeout(typedTimer.current);
      typedTimer.current = undefined;
    };
  }, []);

  const applyState = useCallback((next: BrowserState) => {
    stateRef.current = next;
    setState(next);
  }, []);

  const drawFrame = useCallback(async () => {
    if (frameInFlight.current || !mounted.current) return;
    const request = signal();
    frameInFlight.current = true;
    try {
      const image = await readBrowserFrame(request);
      if (!mounted.current || request.aborted) return;
      if (image) setFrame(image);
      setImageError('');
    } catch (failure) {
      if (request.aborted || !mounted.current) return;
      setImageError(browserMessage(failure));
    } finally {
      frameInFlight.current = false;
    }
  }, [signal]);

  const refresh = useCallback(async (withFrame = true) => {
    if (!mounted.current) return;
    if (!stateInFlight.current) {
      const request = signal();
      stateInFlight.current = true;
      try {
        const next = await readBrowserState(request);
        if (!mounted.current || request.aborted) return;
        applyState(next);
        setError('');
        setLoading(false);
      } catch (failure) {
        if (request.aborted || !mounted.current) return;
        stateRef.current = null;
        setState(null);
        setLoading(false);
        setError(browserMessage(failure));
      } finally {
        stateInFlight.current = false;
      }
    }
    if (withFrame && stateRef.current?.running) await drawFrame();
  }, [applyState, drawFrame, signal]);

  const pump = useCallback(async () => {
    if (pumping.current || !mounted.current) return;
    pumping.current = true;
    busyFlag.current = true;
    try {
      while (queue.current.length && mounted.current) {
        const action = queue.current.shift() as BrowserAction;
        setBusy(actionLabel(action));
        setAlert('');
        try {
          const next = await runBrowserAction(action);
          if (!mounted.current) return;
          // Sans état complet dans la réponse, on relit la source.
          if (next) applyState(next);
          else await refresh(false);
          if (action.action === 'close') setFrame('');
        } catch (failure) {
          if (!mounted.current) return;
          setAlert(browserMessage(failure));
          // Un échec de connexion peut laisser le service dans un autre état que
          // celui affiché : on relit la source réelle, même navigateur arrêté,
          // sans jamais retomber sur « directe ».
          if (action.action === 'connection') await refresh(false);
        }
      }
    } finally {
      pumping.current = false;
      busyFlag.current = false;
      if (mounted.current) {
        setBusy('');
        if (stateRef.current?.running) void drawFrame();
      }
    }
  }, [applyState, drawFrame, refresh]);

  const enqueue = useCallback((action: BrowserAction) => {
    if (!mounted.current) return;
    // « Arrêter » est une décision de l’utilisateur : aucune relance automatique.
    if (action.action === 'close') stopped.current = true;
    touch();
    queue.current.push(action);
    void pump();
  }, [pump, touch]);

  const flushTyped = useCallback(() => {
    if (typedTimer.current !== undefined) {
      window.clearTimeout(typedTimer.current);
      typedTimer.current = undefined;
    }
    const text = typedBuffer.current;
    typedBuffer.current = '';
    if (text) enqueue({action: 'text', text});
  }, [enqueue]);

  const scheduleTyped = useCallback(() => {
    if (typedTimer.current !== undefined) window.clearTimeout(typedTimer.current);
    typedTimer.current = window.setTimeout(() => {
      typedTimer.current = undefined;
      flushTyped();
    }, typeDelay);
  }, [flushTyped]);

  const scroll = useCallback((dy: number) => {
    enqueue({action: 'wheel', dy});
  }, [enqueue]);

  const wheelHandler = useRef<(event: WheelEvent) => void>(() => {});
  wheelHandler.current = (event: WheelEvent) => {
    event.preventDefault();
    touch();
    wheelAmount.current += event.deltaY;
    if (wheelTimer.current !== undefined) return;
    wheelTimer.current = window.setTimeout(() => {
      wheelTimer.current = undefined;
      const dy = Math.round(wheelAmount.current);
      wheelAmount.current = 0;
      if (dy) scroll(dy);
    }, wheelDelay);
  };

  const running = state?.running === true;

  useEffect(() => {
    if (!active) return;
    let alive = true;
    let timer: number | undefined;
    let ticks = 0;
    const schedule = () => {
      if (!alive) return;
      timer = window.setTimeout(() => void step(), browserCadence(Date.now() - activity.current));
    };
    const step = async () => {
      if (!alive || !mounted.current) return;
      if (document.visibilityState === 'visible' && stateRef.current?.running && !busyFlag.current) {
        ticks += 1;
        if (ticks % stateEvery === 0) await refresh();
        else await drawFrame();
      }
      schedule();
    };
    void (async () => {
      await refresh();
      if (!alive || !mounted.current) return;
      const current = stateRef.current;
      // La navigation est utilisable dès l’entrée dans la vue : on ne réclame
      // pas un clic d’ouverture supplémentaire, sauf après un arrêt explicite.
      if (current && !current.running && autoOpen.current && !stopped.current) {
        autoOpen.current = false;
        enqueue({action: 'open'});
      }
      schedule();
    })();
    return () => {
      alive = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [active, drawFrame, enqueue, refresh]);

  useEffect(() => {
    if (!active) return;
    const wake = () => {
      if (document.visibilityState === 'visible' && !busyFlag.current) void refresh();
    };
    document.addEventListener('visibilitychange', wake);
    return () => document.removeEventListener('visibilitychange', wake);
  }, [active, refresh]);

  useEffect(() => {
    if (editing.current) return;
    setDraft(state?.url ?? '');
  }, [state?.url]);

  useEffect(() => {
    const node = viewport.current;
    if (!node || !running) return;
    const listener = (event: WheelEvent) => wheelHandler.current(event);
    node.addEventListener('wheel', listener, {passive: false});
    return () => node.removeEventListener('wheel', listener);
  }, [running]);

  function openAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!running) return;
    const next = browserAddress(draft);
    if ('error' in next) {
      setAddressError(next.error);
      setAlert('');
      return;
    }
    setAddressError('');
    enqueue({action: 'navigate', url: next.url});
  }

  function keyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    if (!running) return;
    if (event.key === 'Tab') return; // La tabulation reste dans Kiara.
    if (event.ctrlKey || event.metaKey || event.altKey) return; // Raccourcis du poste.
    touch();
    if (forwardable.has(event.key)) {
      event.preventDefault();
      // Le texte en attente part d’abord pour conserver l’ordre de frappe.
      flushTyped();
      enqueue({action: 'key', key: event.key});
      return;
    }
    if (event.key.length !== 1) return;
    event.preventDefault();
    typedBuffer.current += event.key;
    scheduleTyped();
  }

  function paste(event: ReactClipboardEvent<HTMLDivElement>) {
    if (!running) return;
    const text = event.clipboardData?.getData('text') ?? '';
    if (!text) return;
    event.preventDefault();
    touch();
    typedBuffer.current += text;
    scheduleTyped();
  }

  function clickFrame(event: ReactMouseEvent<HTMLImageElement>) {
    if (!running) return;
    viewport.current?.focus();
    const image = event.currentTarget;
    const point = framePoint(
      image.getBoundingClientRect(),
      {width: image.naturalWidth, height: image.naturalHeight},
      {x: event.clientX, y: event.clientY},
    );
    if (!point) return;
    enqueue({action: 'click', x: point.x, y: point.y});
  }

  function changeConnection(event: ReactChangeEvent<HTMLSelectElement>) {
    const target = event.currentTarget.value as BrowserConnection;
    const current: BrowserConnection = stateRef.current?.connection ?? 'direct';
    if (target === current) return;
    const label = target === 'wireguard' ? 'WireGuard (serveur Kiara)' : 'Directe (ce PC)';
    const accepted = window.confirm(
      `Passer la connexion Internet en « ${label} » redémarre le navigateur : les onglets ouverts se ferment et le partage en cours s’arrête. `
      + 'Le réseau de ce PC ne change pas automatiquement, seul le navigateur Kiara bascule. Continuer ?',
    );
    if (!accepted) {
      // Refus : on remet le choix affiché sur l’état réel, sans aucune action.
      event.currentTarget.value = current;
      return;
    }
    enqueue({action: 'connection', connection: target});
  }

  if (!state && loading) return <LoadingState label="Ouverture du navigateur"/>;
  if (!state && error) return <ErrorState message={error} retry={() => void refresh()}/>;

  const tabs = state?.tabs ?? [];
  const downloads = state?.downloads ?? [];

  return <section className="kiara-browser" aria-label="Navigateur Kiara" aria-busy={busy ? true : undefined}
    data-browser-sharing={running ? (state?.shared ? 'shared' : 'private') : 'closed'}>
    <div className="kiara-browser-toolbar">
      <div className="kiara-browser-history" role="group" aria-label="Navigation dans l’historique">
        <button type="button" className="workspace-icon-button" title="Précédent" aria-label="Précédent"
          disabled={!running || !!busy} onClick={() => enqueue({action: 'back'})}>
          <Glyph d={P.chevL}/>
        </button>
        <button type="button" className="workspace-icon-button" title="Suivant" aria-label="Suivant"
          disabled={!running || !!busy} onClick={() => enqueue({action: 'forward'})}>
          <Glyph d={P.chevR}/>
        </button>
        <button type="button" className="workspace-icon-button" title="Actualiser" aria-label="Actualiser"
          disabled={!running || !!busy} onClick={() => enqueue({action: 'reload'})}>
          <Glyph d={P.sync}/>
        </button>
        <button type="button" className="workspace-icon-button" title="Nouvel onglet" aria-label="Nouvel onglet"
          disabled={!running || !!busy} onClick={() => enqueue({action: 'new_tab'})}>
          <Glyph d="M12 5v14M5 12h14"/>
        </button>
      </div>
      <form className="kiara-browser-address" onSubmit={openAddress} noValidate>
        <label className="sr-only" htmlFor={addressId}>Adresse de la page</label>
        <input id={addressId} className="input" value={draft} inputMode="url" autoComplete="off" spellCheck={false}
          placeholder="Adresse du site, par exemple exemple.fr" aria-invalid={addressError ? true : undefined}
          aria-describedby={addressError ? `${addressId}-error` : undefined}
          disabled={!running}
          onFocus={() => { editing.current = true; }}
          onBlur={() => { editing.current = false; }}
          onChange={event => { setDraft(event.target.value); setAddressError(''); }}/>
        <button className="button secondary" type="submit" disabled={!running || !!busy}>Ouvrir l’adresse</button>
      </form>
      <div className="kiara-browser-connection">
        <label htmlFor={connectionId}>Connexion Internet</label>
        <select id={connectionId} className="input" value={state?.connection ?? 'direct'}
          disabled={!!busy} onChange={changeConnection}>
          <option value="direct">Directe (ce PC)</option>
          <option value="wireguard">WireGuard (serveur Kiara)</option>
        </select>
      </div>
      {running && <div className="kiara-browser-share" role="group" aria-label="Partage avec Conversations">
        {state?.shared
          ? <button type="button" className="button secondary" disabled={!!busy}
            onClick={() => enqueue({action: 'share', enabled: false})}>Reprendre la main</button>
          : <button type="button" className="button primary" disabled={!!busy}
            onClick={() => enqueue({action: 'share', enabled: true})}>Autoriser Kiara</button>}
        <button type="button" className="button secondary" title="Ferme la navigation distante et révoque le partage"
          disabled={!!busy} onClick={() => enqueue({action: 'close'})}>Arrêter</button>
        <BrowserDetach/>
      </div>}
    </div>
    {addressError && <p className="kiara-browser-alert" id={`${addressId}-error`} role="alert">{addressError}</p>}

    {!running ? <EmptyState title="Le navigateur est fermé"
      detail="Ouvrez le navigateur de Kiara pour afficher une page et la partager avec Conversations."
      action={<button type="button" className="button primary" disabled={!!busy}
        onClick={() => enqueue({action: 'open'})}>Ouvrir le navigateur</button>}/>
      : <>
        <nav className="kiara-browser-tabs" aria-label="Onglets ouverts">
          {tabs.map(tab => <span key={tab.id} className="kiara-browser-tab" data-current={tab.id === state?.tab || undefined}>
            <button type="button" title={tab.url || tab.title}
              aria-current={tab.id === state?.tab ? 'page' : undefined}
              disabled={!!busy}
              onClick={() => enqueue({action: 'switch_tab', id: tab.id})}>
              {tab.title || tab.url || 'Nouvel onglet'}
            </button>
          </span>)}
          <button type="button" className="workspace-icon-button kiara-browser-tab-close" title="Fermer l’onglet actif"
            aria-label="Fermer l’onglet actif" disabled={!!busy}
            onClick={() => enqueue({action: 'close_tab'})}>
            <Glyph d="m6 6 12 12M18 6 6 18" size={14}/>
          </button>
        </nav>

        <div className="kiara-browser-viewport" ref={viewport} tabIndex={0} role="group"
          aria-label="Page affichée par le navigateur" aria-describedby={hintId}
          onKeyDown={keyDown} onPaste={paste} onBlur={() => flushTyped()}>
          {frame
            ? <img className="kiara-browser-frame" src={`data:image/jpeg;base64,${frame}`} draggable={false}
              alt={state?.title ? `Page ${state.title}` : 'Page affichée par le navigateur'} onClick={clickFrame}/>
            : <p className="kiara-browser-placeholder" role="status">{imageError || 'Chargement de la page…'}</p>}
        </div>
        {imageError && frame && <p className="kiara-browser-alert" role="status">{imageError}</p>}
        <p className="kiara-browser-hint" id={hintId}>
          Cliquez dans l’aperçu puis tapez : la page reçoit vos caractères et accents. Tabulation reste dans Kiara.
        </p>

        <details className="kiara-browser-downloads">
          <summary>Téléchargements ({downloads.length})</summary>
          {downloads.length
            ? <ul>{downloads.map((item, index) => <li key={`${item.name}-${index}`}>{item.name}</li>)}</ul>
            : <p>Aucun téléchargement pendant cette session.</p>}
        </details>
      </>}

    <p className="kiara-browser-status" role="status">
      {busy || (running
        ? (state?.shared ? 'Conversations peut piloter cette page.' : 'Page privée : seule votre main agit.')
        : 'Navigateur arrêté.')}
    </p>
    {alert && <p className="kiara-browser-alert" role="alert">{alert}</p>}
  </section>;
}
