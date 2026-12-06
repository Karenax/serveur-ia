import {useLayoutEffect, useRef, useState} from 'react';
import {projectTabLabels, type ProjectTab} from '../lib/workspaceNavigation';

const tabOrder: readonly ProjectTab[] = [
  'pilotage', 'planification', 'jalons', 'documents', 'cdc',
  'equipe', 'ecarts', 'livrables', 'notes', 'reviews', 'achats', 'pointage', 'ventes', 'nomenclature', 'connaissance', 'finances',
];
const initialTabs = tabOrder.slice(0, 7);

function fitTabs(available: number, widths: number[], moreWidth: number, gap: number, active?: ProjectTab) {
  if (widths.reduce((sum, width) => sum + width, gap * (tabOrder.length - 1)) <= available) return tabOrder;

  let room = available - moreWidth;
  const visible = new Set<ProjectTab>();
  const priority = active ? [active, ...tabOrder.filter(tab => tab !== active)] : tabOrder;
  for (const tab of priority) {
    const needed = widths[tabOrder.indexOf(tab)] + gap;
    if (needed <= room) {
      visible.add(tab);
      room -= needed;
    }
  }
  return tabOrder.filter(tab => visible.has(tab));
}

export function ProjectTabs({active, onSelect}: {active?: ProjectTab; onSelect: (tab: ProjectTab) => boolean}) {
  const nav = useRef<HTMLElement>(null);
  const measure = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDetailsElement>(null);
  const more = useRef<HTMLElement>(null);
  const [visible, setVisible] = useState<readonly ProjectTab[]>(initialTabs);
  const measured = useRef(visible);
  const nextFocus = useRef<ProjectTab | null>(null);

  useLayoutEffect(() => {
    const bar = nav.current;
    const ruler = measure.current;
    if (!bar || !ruler) return;

    const update = () => {
      const available = bar.getBoundingClientRect().width;
      if (!available) return;
      const widths = Array.from(ruler.children, child => child.getBoundingClientRect().width);
      const moreWidth = widths.pop() ?? 0;
      const gap = Number.parseFloat(window.getComputedStyle(bar).columnGap) || 0;
      const next = fitTabs(available, widths, moreWidth, gap, active);
      if (next.length === measured.current.length && next.every((tab, index) => tab === measured.current[index])) return;

      const focused = document.activeElement;
      const tab = focused instanceof HTMLElement && bar.contains(focused) ? focused.dataset.projectTab as ProjectTab | undefined : undefined;
      if (tab && next.includes(tab) !== measured.current.includes(tab)) nextFocus.current = tab;
      if (more.current && focused === more.current && next.length === tabOrder.length) nextFocus.current = active ?? tabOrder[0];
      measured.current = next;
      setVisible(next);
    };

    update();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(update);
    observer.observe(bar);
    observer.observe(ruler);
    return () => observer.disconnect();
  }, [active]);

  useLayoutEffect(() => {
    const tab = nextFocus.current;
    if (!tab) return;
    nextFocus.current = null;
    const target = visible.includes(tab) ? nav.current?.querySelector<HTMLElement>(`[data-project-tab="${tab}"]`) : more.current;
    target?.focus({preventScroll: true});
  }, [visible]);

  const overflow = tabOrder.filter(tab => !visible.includes(tab));
  const selectedInMenu = active && overflow.includes(active);

  function button(tab: ProjectTab, inMenu: boolean) {
    return <button key={tab} type="button" className={inMenu ? undefined : 'kiara-project-tab'} data-project-tab={tab}
      aria-current={active === tab ? 'page' : undefined} onClick={() => {
        if (onSelect(tab) && inMenu && menu.current) {
          menu.current.open = false;
          more.current?.focus();
        }
      }}>{projectTabLabels[tab]}</button>;
  }

  return <nav ref={nav} className="kiara-project-tabs" aria-label="Rubriques du projet">
    {visible.map(tab => button(tab, false))}
    {overflow.length > 0 && <details ref={menu} className="project-options pilot-project-more" data-dismiss-outside onKeyDown={event => {
      if (event.key !== 'Escape' || !event.currentTarget.open) return;
      event.preventDefault();
      event.stopPropagation();
      event.currentTarget.open = false;
      more.current?.focus();
    }}>
      <summary ref={more} className="kiara-project-more-trigger" data-active={selectedInMenu || undefined}
        aria-label={selectedInMenu ? `Plus de rubriques du projet · ${projectTabLabels[active]} active` : 'Plus de rubriques du projet'}>Plus</summary>
      <div className="project-options-menu">{overflow.map(tab => button(tab, true))}</div>
    </details>}
    <div className="kiara-project-tab-measure" aria-hidden="true"><div ref={measure} className="kiara-project-tab-ruler">
      {tabOrder.map(tab => <span key={tab} className="kiara-project-tab" data-current={active === tab || undefined} data-label={projectTabLabels[tab]}/>)}
      <span className="kiara-project-more-trigger" data-label="Plus"/>
    </div></div>
  </nav>;
}
