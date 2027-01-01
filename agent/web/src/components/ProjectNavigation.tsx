import {useEffect, useRef} from 'react';
import {projectSections, projectSection, projectTabLabels, type ProjectSection, type ProjectTab} from '../lib/workspaceNavigation';
import './project-navigation.css';

const planningTools: readonly ProjectTab[] = ['charge', 'modeles', 'historique'];

/**
 * Navigation du projet : les cinq rubriques, puis les sous-vues de la rubrique
 * courante. Elle tient sur une seule ligne quand la place le permet et se
 * replie au plus sur deux lignes à 1280 × 720, sans réserver de hauteur.
 */
export function ProjectNavigation({active = 'pilotage', planningView = 'taches', onSelect}: {
  active?: ProjectTab;
  planningView?: 'taches'|'planification';
  onSelect: (tab: ProjectTab) => boolean;
}) {
  const section = projectSection(active);
  const current = projectSections.find(group => group.slug === section)!;
  const menu = useRef<HTMLDetailsElement>(null);
  const more = useRef<HTMLElement>(null);
  const recentViews = useRef<Partial<Record<ProjectSection, ProjectTab>>>({});
  useEffect(() => { recentViews.current[section] = active; }, [section, active]);
  const activeTool = planningTools.includes(active) ? projectTabLabels[active] : undefined;

  function viewButton(tab: ProjectTab, className?: string) {
    return <button key={tab} type="button" className={className} data-project-tab={tab}
      aria-current={active === tab ? 'page' : undefined} onClick={() => {
        if (onSelect(tab) && menu.current?.open) {
          menu.current.open = false;
          more.current?.focus();
        }
      }}>{projectTabLabels[tab]}</button>;
  }

  return <div className="project-navigation" data-section={section}>
    <nav className="kiara-project-tabs project-groups project-navigation-sections" aria-label="Rubriques du projet">
      {projectSections.map(group => <button key={group.slug} type="button" className="kiara-project-tab project-navigation-section"
        aria-current={section === group.slug ? 'true' : undefined} onClick={() => {
          if (group.slug !== section) onSelect(recentViews.current[group.slug] ?? (group.slug === 'planning' ? planningView : group.tabs[0]));
        }}>{group.label}</button>)}
    </nav>
    <nav className="project-views project-navigation-views" aria-label={`Vues · ${current.label}`}>
      {current.tabs.filter(tab => tab !== 'preparation-documents' && !planningTools.includes(tab)).map(tab => viewButton(tab, 'project-view-link'))}
      {section === 'planning' && <details ref={menu} className="project-options pilot-project-more" data-dismiss-outside onKeyDown={event => {
        if (event.key !== 'Escape' || !event.currentTarget.open) return;
        event.preventDefault();
        event.stopPropagation();
        event.currentTarget.open = false;
        more.current?.focus();
      }}>
        <summary ref={more} className="kiara-project-more-trigger project-view-link" aria-label={activeTool ? `${activeTool} · Plus de vues de planning` : 'Plus de vues de planning'}
          data-active={activeTool ? true : undefined}>{activeTool ?? 'Plus'}</summary>
        <div className="project-options-menu">{planningTools.map(tab => viewButton(tab))}</div>
      </details>}
      {section === 'documents' && viewButton('preparation-documents', 'project-view-link project-prepare')}
    </nav>
  </div>;
}
