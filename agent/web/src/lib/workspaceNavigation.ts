import { agentLocation, agentPath } from './agentRoutes';

export const projectSections = [
  {slug: 'synthese', label: 'Synthèse', tabs: ['pilotage', 'equipe']},
  {slug: 'planning', label: 'Planning', tabs: ['taches', 'planification', 'ecarts', 'charge', 'modeles', 'historique']},
  {slug: 'documents', label: 'Documents', tabs: ['documents', 'livrables', 'cdc', 'connaissance', 'preparation-documents']},
  {slug: 'echanges', label: 'Échanges', tabs: ['reunions', 'notes', 'mails', 'reviews', 'audio']},
  {slug: 'gestion', label: 'Gestion', tabs: ['achats', 'pointage', 'nomenclature', 'ventes', 'finances']},
] as const;
export type ProjectSection = typeof projectSections[number]['slug'];
export type ProjectTab = typeof projectSections[number]['tabs'][number];
export const projectTabs: ProjectTab[] = projectSections.flatMap(section => [...section.tabs]);
export const projectTabLabels: Record<ProjectTab, string> = {
  pilotage: 'Vue d’ensemble', equipe: 'Fiche et équipe',
  taches: 'Liste des tâches', planification: 'Diagramme', ecarts: 'Écarts', charge: 'Charge',
  modeles: 'Modèles', historique: 'Historique du planning',
  documents: 'Fichiers et dossiers', livrables: 'Livrables', cdc: 'Cahier des charges et bureau d’études',
  connaissance: 'Informations', 'preparation-documents': 'Préparer un document',
  reunions: 'Réunions', notes: 'Notes', mails: 'Mails liés', reviews: 'Revue de lancement', audio: 'Comptes rendus et audio',
  achats: 'Achats', pointage: 'Pointage', nomenclature: 'Nomenclature', ventes: 'Ventes', finances: 'Synthèse financière',
};

export type ProjectPanel = 'pilotage' | 'planification' | 'documents' | 'echanges' | 'atelier' | 'finances' | 'cdc' | 'connaissance';
export function projectPanel(tab: ProjectTab): ProjectPanel {
  if (tab === 'cdc' || tab === 'connaissance' || tab === 'finances') return tab;
  switch (projectSection(tab)) {
    case 'synthese': return 'pilotage';
    case 'planning': return 'planification';
    case 'documents': return 'documents';
    case 'echanges': return 'echanges';
    case 'gestion': return 'atelier';
  }
}

export function projectSection(tab: ProjectTab): ProjectSection {
  return projectSections.find(section => (section.tabs as readonly ProjectTab[]).includes(tab))!.slug;
}

const legacySections: Record<string, ProjectTab> = { 'vue-ensemble': 'pilotage', pilotage: 'planification', reunions: 'reviews', atelier: 'achats' };
// Les anciennes adresses « jalons » ouvrent la liste des tâches, qui porte désormais les échéances.
const projectViewSlugs: Partial<Record<ProjectTab, string>> = { planification: 'diagramme', reviews: 'revue-de-lancement', equipe: 'fiche-et-equipe', 'preparation-documents': 'preparer' };
const legacyTabs: Record<string, ProjectTab> = { jalons: 'taches' };
export function resolveProjectTab(tab: string | undefined): ProjectTab | undefined {
  if (!tab) return undefined;
  if (tab === 'atelier') return 'achats';
  if (legacyTabs[tab]) return legacyTabs[tab];
  return projectTabs.find(view => view === tab || projectViewSlugs[view] === tab);
}

export const workspacePages = ["home", "projects", "notes", "files", "mail", "meetings", "activity", "sources", "stats", "preparation", "knowledge", "search", "jobs", "imports", "settings", "create", "conversations", "browser"] as const;
export type WorkspacePage = typeof workspacePages[number];
export type WorkspaceRoute = {page: WorkspacePage | 'project'; projectId?: string; tab?: ProjectTab; itemId?: string; setting?: string; activity?: 'analyses' | 'stats'};

export function parseWorkspaceRoute(path: string, search = ''): WorkspaceRoute {
  const parts = agentLocation(path).replace(/^\/app\/?/, '').split('/').filter(Boolean);
  const projectList = parts[0] === 'projects' || parts[0] === 'projets';
  const params = new URLSearchParams(search);
  // Les adresses héritées « jalons » ouvrent les tâches sans tenter de retrouver
  // un jalon qui n’existe plus dans la navigation.
  const legacyJalons = parts[2] === 'jalons' || parts[3] === 'jalons';
  const target = legacyJalons ? undefined : params.get('element') || undefined;
  if (projectList && parts[1]) {
    let id: string;
    try { id = decodeURIComponent(parts[1]); } catch { return {page:'projects'}; }
    if (!/^[A-Za-z0-9_-]+$/.test(id)) return {page:'projects'};
    const group = projectSections.find(section => section.slug === parts[2]);
    const section = parts[2];
    const oldSection = Object.prototype.hasOwnProperty.call(legacySections,section) ? legacySections[section] : undefined;
    const subview = resolveProjectTab(parts[3]);
    // Older French URLs grouped some views under Pilotage or Documents.
    const tab = parts[0] === 'projects'
      ? resolveProjectTab(section) ?? 'pilotage'
      : (group || oldSection)
        ? subview ?? group?.tabs[0] ?? oldSection ?? 'pilotage'
        : resolveProjectTab(section) ?? 'pilotage';
    const legacyMeeting = tab === 'reviews' ? params.get('meeting') : null;
    return {page:'project', projectId:id, tab:legacyMeeting?'reunions':tab,
      ...(target||legacyMeeting?{itemId:(target||legacyMeeting)!}:{})};
  }
  if (projectList) return {page:'projects'};
  const alias = parts[0] === 'mails' ? 'mail' : parts[0] === 'reunions' ? 'meetings' : parts[0] === 'activite' ? 'activity' : parts[0] === 'fichiers' ? 'files' : parts[0] === 'navigateur' ? 'browser' : undefined;
  const page = alias ?? (workspacePages.includes(parts[0] as WorkspacePage) ? parts[0] as WorkspacePage : 'home');
  const projectId = page==='meetings'||page==='notes'||page==='conversations' ? params.get('project') : null;
  const view = params.get('view');
  if (page==='preparation') return {page:'settings',setting:'preparation'};
  if (page==='settings') {
    const setting = params.get('settings') ?? 'ai';
    return setting==='imports' ? {page:'imports'} : {page,setting};
  }
  if (page==='jobs') return {page:'activity',activity:'analyses'};
  if (page==='activity' && (view==='analyses'||view==='stats')) return {page,activity:view};
  const from = resolveProjectTab(params.get('from') ?? undefined);
  return {page,...(projectId?{projectId}:{}),
    ...(page==='notes' && from?{tab:from}:{}),
    ...((page==='notes'||page==='meetings') && target?{itemId:target}:{})};
}

export function workspacePath(route: WorkspaceRoute) {
  if (route.page === 'preparation') return workspacePath({page:'settings',setting:'preparation'});
  const params = new URLSearchParams();
  if (route.page === 'project' && route.projectId) {
    const tab = route.tab || 'pilotage';
    const section = projectSections.find(item => item.slug === projectSection(tab))!;
    const subview = section.tabs[0] === tab ? '' : `/${projectViewSlugs[tab] ?? tab}`;
    if (route.itemId) params.set('element',route.itemId);
    return agentPath(`/app/projets/${encodeURIComponent(route.projectId)}/${section.slug}${subview}${params.size?'?'+params:''}`);
  }
  if ((route.page==='meetings'||route.page==='notes'||route.page==='conversations') && route.projectId) params.set('project',route.projectId);
  if ((route.page==='meetings'||route.page==='notes') && route.itemId) params.set('element',route.itemId);
  if (route.page==='notes' && route.projectId && route.tab) params.set('from',route.tab);
  if (route.page==='activity' && route.activity) params.set('view',route.activity);
  if (route.page==='settings' && route.setting && route.setting!=='ai') params.set('settings',route.setting);
  const slug = route.page==='home'?'':route.page==='projects'?'projets':route.page==='activity'?'activite':route.page==='files'?'fichiers':route.page==='browser'?'navigateur':route.page;
  return agentPath('/app/'+slug+(params.size?'?'+params:''));
}

export function routeKey(route: WorkspaceRoute) {
  if (route.page === 'settings' || route.page === 'stats' || route.page === 'preparation') return 'settings';
  return route.page === 'project' ? `project:${route.projectId}` : route.page;
}
