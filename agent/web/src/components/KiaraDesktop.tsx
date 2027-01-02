import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import type { PortfolioRow } from '../lib/api';
import { Glyph, P } from '../os/icons';
import './kiara-desktop.css';

export type DesktopApp = { id: string; label: string; icon: string | string[]; open: () => boolean };
export type DockPosition = 'top' | 'left' | 'right' | 'bottom';
export type DesktopBounds = { x: number; y: number; width: number; height: number };
export type DesktopGeometry = { bounds?: DesktopBounds; maximized?: boolean };
export type DesktopSplitPair = readonly [left: string, right: string];

const dockPositions = { top: 'En haut', left: 'À gauche', right: 'À droite', bottom: 'En bas' } as const;
export const isDockPosition = (value: string): value is DockPosition => Object.prototype.hasOwnProperty.call(dockPositions, value);

const appGroups = [
  {label:'Suivi du travail', ids:['project','notes','files','activity']},
  {label:'Communication', ids:['conversations','browser','mail','meetings']},
  {label:'Ressources et outils', ids:['search','sources','knowledge','settings']},
];

export function DesktopAppDirectory({apps, conversationsLink}: {apps:DesktopApp[]; conversationsLink?:ReactNode}) {
  const byId = new Map(apps.map(app=>[app.id, app]));
  return <div className="kiara-app-directory">
    {appGroups.map(group=><section key={group.label}>
      <h3>{group.label}</h3>
      <ul>{group.ids.map(id=>{
        const app = byId.get(id);
        if (!app) return id==='conversations' && conversationsLink ? <li key={id}>{conversationsLink}</li> : null;
        return <li key={id}><button type="button" onClick={app.open}>
          <Glyph d={app.icon} size={20}/>{app.label}
        </button></li>;
      })}</ul>
    </section>)}
  </div>;
}

export function DesktopOverlay({ title, open, onClose, children }: {
  title: string; open: boolean; onClose: () => void; children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) node.showModal();
    if (!open && node.open) node.close();
  }, [open]);
  return <dialog className="kiara-desktop-dialog" ref={dialog} aria-labelledby={heading}
    onKeyDown={event => {
      if (event.key !== 'Tab' || event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey) return;
      const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(
        'button, a[href], input, select, textarea, [tabindex]',
      )).filter(control => control.tabIndex >= 0 && !control.matches(':disabled') && !control.closest('[inert]') &&
        control.getClientRects().length > 0 && getComputedStyle(control).visibility === 'visible');
      const first = controls[0], last = controls[controls.length - 1];
      if (first && document.activeElement === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    }}
    onCancel={event => {event.preventDefault();onClose();}}
    onClick={event => {if (event.target === event.currentTarget) onClose();}}>
    <div className="kiara-desktop-dialog-panel">
      <header><h2 id={heading}>{title}</h2><button className="workspace-icon-button" type="button"
        aria-label={`Fermer ${title.toLocaleLowerCase('fr')}`} onClick={onClose}><Glyph d="m6 6 12 12M18 6 6 18"/></button></header>
      {children}
    </div>
  </dialog>;
}

export function DesktopDock({ apps, selected, running, position, onPosition, onDesktop, onWindows, splitActive, onSplit,
  canGoBack, onBack, onHideApp, hiddenCount, onRestoreApps }: {
  apps: DesktopApp[]; selected?: string; running: Set<string>; position: DockPosition;
  onPosition: (position: DockPosition) => void; onDesktop: () => void; onWindows: () => void;
  splitActive: boolean; onSplit: () => void;
  canGoBack: boolean; onBack: () => void; onHideApp: (id: string) => void;
  hiddenCount: number; onRestoreApps: () => void;
}) {
  const start = useRef<{x: number; y: number} | null>(null);
  const nav = useRef<HTMLElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuTrigger = useRef<HTMLElement | null>(null);
  const [actions, setActions] = useState<{app: DesktopApp; x: number; y: number} | null>(null);

  useEffect(() => {
    if (!actions) return;
    const close = () => setActions(null);
    const onPointer = (event: PointerEvent) => {
      if (menu.current?.contains(event.target as Node)) return;
      close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      setActions(null);
      menuTrigger.current?.focus();
    };
    document.addEventListener('pointerdown', onPointer, true);
    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', close);
    window.addEventListener('scroll', close, true);
    requestAnimationFrame(() => menu.current?.querySelector<HTMLButtonElement>('button')?.focus());
    return () => {
      document.removeEventListener('pointerdown', onPointer, true);
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', close);
      window.removeEventListener('scroll', close, true);
    };
  }, [actions]);

  function openActions(app: DesktopApp, trigger: HTMLElement, x: number, y: number) {
    menuTrigger.current = trigger;
    const width = 210, height = hiddenCount ? 94 : 46;
    setActions({app, x: Math.max(4, Math.min(x, window.innerWidth - width - 4)), y: Math.max(4, Math.min(y, window.innerHeight - height - 4))});
  }

  return <nav ref={nav} tabIndex={-1} className="kiara-desktop-dock" aria-label="Barre d’applications">
    <button type="button" className="workspace-icon-button" title="Retour au bureau" aria-label="Retour au bureau"
      aria-current={selected ? undefined : 'page'} onClick={onDesktop}><Glyph d="M3 4h18v13H3zM8 21h8m-4-4v4"/></button>
    <button type="button" className="workspace-icon-button" title="Retour" aria-label="Retour"
      disabled={!canGoBack} onClick={onBack}><Glyph d={P.chevL}/></button>
    <button type="button" className="workspace-icon-button" title="Fenêtres ouvertes" aria-label="Fenêtres ouvertes"
      onClick={onWindows}><Glyph d="M3 6h13v13H3zM8 3h13v13"/></button>
    <button type="button" className="workspace-icon-button" title="Côte à côte" aria-label="Côte à côte"
      aria-haspopup="dialog" data-split-active={splitActive||undefined} onClick={onSplit}>
      <Glyph d="M3 5h18v14H3zM12 5v14"/>
    </button>
    <span className="kiara-dock-divider" aria-hidden="true"/>
    {apps.map(app => <button key={app.id} type="button" className="workspace-icon-button" title={app.label}
      aria-label={app.label} aria-current={selected === app.id ? 'page' : undefined}
      data-running={running.has(app.id)||undefined} onClick={app.open}
      onContextMenu={event => {event.preventDefault(); openActions(app, event.currentTarget, event.clientX, event.clientY);}}
      onKeyDown={event => {
        if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return;
        event.preventDefault();
        const rect = event.currentTarget.getBoundingClientRect();
        openActions(app, event.currentTarget, rect.left, rect.bottom);
      }}><Glyph d={app.icon}/>
      <span className="kiara-dock-label" aria-hidden="true">{app.label}</span>
    </button>)}
    <details className="kiara-dock-position" data-dismiss-outside>
      <summary title="Options de la barre" aria-label="Options de la barre"
        onPointerDown={event => {
          if (event.button !== 0) return;
          start.current = {x:event.clientX,y:event.clientY};
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerCancel={() => {start.current=null;}}
        onPointerUp={event => {
          const origin = start.current;
          start.current = null;
          if (!origin || Math.hypot(event.clientX-origin.x,event.clientY-origin.y)<24) return;
          event.preventDefault();
          const distances = [event.clientY, event.clientX, window.innerWidth-event.clientX, window.innerHeight-event.clientY];
          const index = distances.indexOf(Math.min(...distances));
          onPosition((['top','left','right','bottom'] as const)[index]);
          const details = event.currentTarget.closest('details');
          if (details) requestAnimationFrame(() => {details.open=false;});
        }}><Glyph d="M9 5h.01M15 5h.01M9 12h.01M15 12h.01M9 19h.01M15 19h.01"/></summary>
      <div className="kiara-dock-menu" role="group" aria-label="Options de la barre">
        {(Object.keys(dockPositions) as DockPosition[]).map(side=><button key={side} type="button"
          aria-pressed={side===position} onClick={event=>{
            onPosition(side);
            const details = event.currentTarget.closest('details');
            if (details) {details.open=false;details.querySelector('summary')?.focus();}
          }}>{dockPositions[side]}</button>)}
        {hiddenCount > 0 && <>
          <span className="kiara-dock-menu-separator" aria-hidden="true"/>
          <button type="button" onClick={event=>{
            onRestoreApps();
            const details = event.currentTarget.closest('details');
            if (details) {details.open=false;details.querySelector('summary')?.focus();}
          }}>Rétablir les applications masquées ({hiddenCount})</button>
        </>}
      </div>
    </details>
    {actions && <div ref={menu} className="kiara-dock-context" role="menu" aria-label={`Actions pour ${actions.app.label}`}
      style={{left: actions.x, top: actions.y}} onContextMenu={event => event.preventDefault()}>
      <button type="button" role="menuitem" onClick={() => {
        onHideApp(actions.app.id);
        setActions(null);
        requestAnimationFrame(() => nav.current?.querySelector<HTMLButtonElement>('button')?.focus());
      }}>Masquer {actions.app.label}</button>
      {hiddenCount > 0 && <>
        <span className="kiara-dock-context-separator" aria-hidden="true"/>
        <button type="button" role="menuitem" onClick={() => {
          onRestoreApps();
          setActions(null);
          requestAnimationFrame(() => nav.current?.querySelector<HTMLButtonElement>('button')?.focus());
        }}>Rétablir les applications masquées ({hiddenCount})</button>
      </>}
    </div>}
  </nav>;
}

export function DesktopSplitPicker({ apps, initialPair, onApply, onRestore }: {
  apps: Pick<DesktopApp,'id'|'label'>[]; initialPair: DesktopSplitPair;
  onApply: (pair: DesktopSplitPair) => void; onRestore?: () => void;
}) {
  const [pair, setPair] = useState(initialPair);
  const ready = pair[0] !== pair[1] && pair.every(id => apps.some(app => app.id === id));

  function choose(side: 0 | 1, id: string) {
    setPair(([left,right]) => {
      if (id && id === (side === 0 ? right : left)) return [right,left];
      return side === 0 ? [id,right] : [left,id];
    });
  }

  return <form onSubmit={event => {event.preventDefault(); if (ready) onApply(pair);}}>
    <div className="kiara-split-picker">
      {(['À gauche','À droite'] as const).map((label,index) => <label key={label}>
        {label}
        <select className="input" value={pair[index]} onChange={event => choose(index === 0 ? 0 : 1,event.target.value)}>
          <option value="">Choisir une application</option>
          {apps.map(app => <option key={app.id} value={app.id}>{app.label}</option>)}
        </select>
      </label>)}
    </div>
    <footer>
      {onRestore&&<button type="button" className="button secondary" onClick={onRestore}>Rétablir les fenêtres</button>}
      <button type="submit" className="button primary" disabled={!ready}>Afficher côte à côte</button>
    </footer>
  </form>;
}

function bounded(value: DesktopBounds, width: number, height: number): DesktopBounds {
  const w = Math.min(width, Math.max(Math.min(520,width),value.width));
  const h = Math.min(height, Math.max(Math.min(320,height),value.height));
  return {x:Math.min(Math.max(0,value.x),width-w),y:Math.min(Math.max(0,value.y),height-h),width:w,height:h};
}

export function DesktopFrame({ hidden, active, stack, placement, title, scrollKey, geometry, splitSide, frameActions, onGeometry, onActivate, onMinimize, onClose, children }: {
  hidden: boolean; active: boolean; stack: number; placement: number; title: string; scrollKey: string; geometry: DesktopGeometry;
  splitSide?: 'left'|'right'; frameActions?: ReactNode;
  onGeometry: (geometry: DesktopGeometry) => void; onActivate: () => void; onMinimize: () => void; onClose: () => void; children: ReactNode;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const scrollPositions = useRef(new Map<string, number>());
  const drag = useRef<{startX: number; startY: number; bounds: DesktopBounds; mode: 'move' | 'resize'} | null>(null);
  useLayoutEffect(() => {
    if (content.current) content.current.scrollTop = scrollPositions.current.get(scrollKey) ?? 0;
  }, [scrollKey]);
  function currentBounds() {
    const node = frame.current;
    if (!node || !node.parentElement) return null;
    const area = node.parentElement.getBoundingClientRect();
    const rect = node.getBoundingClientRect();
    return {area,bounds:{x:rect.left-area.left,y:rect.top-area.top,width:rect.width,height:rect.height}};
  }
  function adjust(bounds: DesktopBounds, mode: 'move' | 'resize', dx: number, dy: number) {
    const current = currentBounds();
    if (!current) return;
    const next = mode==='move' ? {...bounds,x:bounds.x+dx,y:bounds.y+dy}
      : {...bounds,width:bounds.width+dx,height:bounds.height+dy};
    onGeometry({bounds:bounded(next,current.area.width,current.area.height),maximized:false});
  }
  function handle(mode: 'move' | 'resize') {
    return {
      onPointerDown(event: ReactPointerEvent<HTMLButtonElement>) {
        const current=currentBounds();
        if (event.button!==0 || !current || geometry.maximized) return;
        drag.current={startX:event.clientX,startY:event.clientY,bounds:current.bounds,mode};
        event.currentTarget.setPointerCapture(event.pointerId);
      },
      onPointerMove(event: ReactPointerEvent<HTMLButtonElement>) {
        const active=drag.current;
        if (active?.mode===mode) adjust(active.bounds,mode,event.clientX-active.startX,event.clientY-active.startY);
      },
      onLostPointerCapture() {drag.current=null;},
      onKeyDown(event: React.KeyboardEvent<HTMLButtonElement>) {
        const delta:Record<string,[number,number]>={ArrowLeft:[-24,0],ArrowRight:[24,0],ArrowUp:[0,-24],ArrowDown:[0,24]};
        const step=delta[event.key];
        const current=currentBounds();
        if (!step || !current || geometry.maximized) return;
        event.preventDefault();
        adjust(current.bounds,mode,...step);
      },
    };
  }
  const bounds = geometry.bounds;
  const offset = (placement % 6) * 23;
  const style = {zIndex:stack+1,'--window-x':bounds?`${bounds.x}px`:`calc(4% + ${offset}px)`,
    '--window-y':bounds?`${bounds.y}px`:`calc(3% + ${offset}px)`,
    '--window-width':bounds?`${bounds.width}px`:'83%',
    '--window-height':bounds?`${bounds.height}px`:'85%'} as CSSProperties;
  const maximized = !splitSide&&geometry.maximized;
  const toggleSize = () => onGeometry({...geometry,maximized:!maximized});
  return <div ref={frame} hidden={hidden} className="kiara-desktop-frame"
    data-maximized={maximized||undefined} data-active-window={active||undefined} data-split-side={splitSide}
    onPointerDown={!active?onActivate:undefined} onFocus={!active?onActivate:undefined}
    role="region" aria-label={`Fenêtre ${title}`} style={style}>
    <header className="kiara-window-header">
      {splitSide ? <span className="kiara-window-title">{title}</span> : <button className="kiara-window-move" type="button"
        aria-label={`Déplacer ${title}`} title="Déplacer la fenêtre · flèches au clavier" onDoubleClick={toggleSize} {...handle('move')}>{title}</button>}
      {frameActions}
      <button className="workspace-icon-button" type="button" title="Réduire" aria-label={`Réduire ${title}`} onClick={onMinimize}><Glyph d="M5 12h14"/></button>
      <button className="workspace-icon-button" type="button" title={maximized?'Restaurer la taille':'Agrandir'}
        aria-label={`${maximized?'Restaurer la taille de':'Agrandir'} ${title}`} onClick={toggleSize}><Glyph d={maximized?'M4 8h12v12H4zM8 4h12v12':'M5 5h14v14H5z'}/></button>
      <button className="workspace-icon-button" type="button" title="Fermer" aria-label={`Fermer ${title}`} onClick={onClose}><Glyph d="m6 6 12 12M18 6 6 18"/></button>
    </header>
    <div ref={content} className="kiara-window-content"
      onScroll={event=>scrollPositions.current.set(scrollKey,event.currentTarget.scrollTop)}>{children}</div>
    {!maximized&&!splitSide&&<button type="button" className="kiara-window-resize"
      aria-label={`Redimensionner ${title}`} title="Redimensionner · flèches au clavier" {...handle('resize')}><Glyph d="m5 19 14-14m-7 14 7-7" size={15}/></button>}
  </div>;
}

function searchable(text: string) {
  return text.toLocaleLowerCase('fr').normalize('NFD').replace(/\p{Diacritic}/gu, '');
}

export function DesktopProjectPicker({ rows, current, onSelect }: {
  rows: PortfolioRow[];
  current?: PortfolioRow;
  onSelect: (id: string) => boolean;
}) {
  const [query, setQuery] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const summary = useRef<HTMLElement>(null);
  const resultsId = useId();
  const terms = searchable(query).trim().split(/\s+/).filter(Boolean);
  const matches = rows.filter(row => {
    const text = searchable(`${row.code} ${row.title} ${row.client_name ?? ''}`);
    return terms.every(term => text.includes(term));
  });
  return <details className="kiara-desktop-project-picker" data-dismiss-outside
    onToggle={event => {
      if (event.currentTarget.open) input.current?.focus();
      else setQuery('');
    }}
    onKeyDown={event => {
      if (event.key !== 'Escape' || !event.currentTarget.open) return;
      event.stopPropagation();
      event.currentTarget.open = false;
      summary.current?.focus();
    }}>
    <summary ref={summary}>
      <Glyph d={P.folder}/><span>Changer de projet</span>
      <Glyph d="m6 9 6 6 6-6" size={14}/>
    </summary>
    <div className="kiara-desktop-project-menu">
      <label>Rechercher un projet<input className="input" ref={input} value={query} aria-controls={resultsId}
        placeholder="Code, titre ou client" onChange={event => setQuery(event.target.value)}/></label>
      <div id={resultsId} className="kiara-desktop-project-results">
        {matches.map(row => <button key={row.id} type="button" aria-current={row.id === current?.id ? 'true' : undefined}
          onClick={event => {
            if (!onSelect(row.id)) return;
            const picker = event.currentTarget.closest('details');
            if (picker) picker.open = false;
            summary.current?.focus();
          }}>
          <strong>{row.code} · {row.title}</strong>
          {(row.client_name || row.status !== 'active') && <small>{row.client_name}{row.client_name && row.status !== 'active' ? ' · ' : ''}{row.status !== 'active' ? 'Archivé' : ''}</small>}
        </button>)}
        {!matches.length && <p role="status">Aucun projet trouvé.</p>}
      </div>
    </div>
  </details>;
}
