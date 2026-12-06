import { agentLocation, agentPath } from './agentRoutes';
export const coreProjectTabs = ["pilotage", "cdc", "planification", "reviews", "documents", "connaissance"] as const;
const pilotProjectTabs = ["equipe", "jalons", "ecarts", "livrables", "notes", "achats", "pointage", "nomenclature", "ventes", "finances"] as const;
export const projectTabs = [...coreProjectTabs, ...pilotProjectTabs] as const;
export type ProjectTab = typeof projectTabs[number];
type CoreProjectTab = typeof coreProjectTabs[number];
export type ProjectPanel = CoreProjectTab | "atelier";
const pilotPanel: Record<typeof pilotProjectTabs[number], ProjectPanel> = {
  equipe: "pilotage", jalons: "planification", ecarts: "planification",
  livrables: "documents", notes: "documents", achats: "atelier", pointage: "atelier", nomenclature: "atelier",
  ventes: "atelier", finances: "pilotage",
};
export function projectPanel(tab: ProjectTab): ProjectPanel {
  return pilotPanel[tab as keyof typeof pilotPanel] ?? tab as CoreProjectTab;
}
const retiredProjectTab = (tab: string): ProjectTab | undefined =>
  tab === "atelier" ? "achats" : tab === "taches" ? "planification" : undefined;
export const projectTabLabels: Record<ProjectTab, string> = {
  pilotage: "Vue d’ensemble", cdc: "CDC & BE", planification: "Planning",
  reviews: "Réunions & revues", documents: "Documents", connaissance: "Informations",
  equipe: "Fiche et équipe", jalons: "Jalons", ecarts: "Écarts", livrables: "Livrables",
  notes: "Notes", achats: "Achats", pointage: "Pointage", nomenclature: "Nomenclature",
  ventes: "Ventes", finances: "Synthèse financière",
};
export const workspacePages = ["home", "projects", "notes", "files", "mail", "meetings", "activity", "sources", "stats", "preparation", "knowledge", "search", "jobs", "imports", "settings", "create", "conversations"] as const;
export const projectSections = [
  {slug:"vue-ensemble", tab:"pilotage", label:"Vue d’ensemble"},
  {slug:"pilotage", tab:"planification", label:"Pilotage"},
  {slug:"documents", tab:"documents", label:"Documents"},
  {slug:"reunions", tab:"reviews", label:"Réunions"},
] as const;

export function projectSection(tab: ProjectTab) {
  const panel = projectPanel(tab);
  if (panel === "cdc" || panel === "atelier") return "planification";
  return panel === "connaissance" ? "documents" : panel;
}

export type WorkspacePage = typeof workspacePages[number];
export type WorkspaceRoute = {page: WorkspacePage | "project"; projectId?: string; tab?: ProjectTab; setting?: string; activity?: "analyses" | "stats"};

export function parseWorkspaceRoute(path: string, search = ''): WorkspaceRoute {
  const parts = agentLocation(path).replace(/^\/app\/?/, "").split("/").filter(Boolean);
  const projectList = parts[0] === "projects" || parts[0] === "projets";
  if (projectList && parts[1]) {
    let id: string;
    try { id = decodeURIComponent(parts[1]); } catch { return {page:"projects"}; }
    if (!/^[A-Za-z0-9_-]+$/.test(id)) return {page:"projects"};
    const retired = (parts[0] === "projets" ? parts[3] : parts[2]);
    const retiredTab = retired ? retiredProjectTab(retired) : undefined;
    const tab = parts[0] === "projets"
      ? ((projectTabs.includes(parts[3] as ProjectTab) && projectSections.find(section => section.slug === parts[2])?.tab === projectSection(parts[3] as ProjectTab))
        ? parts[3] as ProjectTab : retiredTab ?? projectSections.find(section => section.slug === parts[2])?.tab ?? "pilotage")
      : (projectTabs.includes(parts[2] as ProjectTab) ? parts[2] as ProjectTab : retiredTab ?? "pilotage");
    return {page:"project", projectId:id, tab};
  }
  if (projectList) return {page:"projects"};
  const alias = parts[0] === "mails" ? "mail" : parts[0] === "reunions" ? "meetings" : parts[0] === "activite" ? "activity" : parts[0] === "fichiers" ? "files" : undefined;
  const page = alias ?? (workspacePages.includes(parts[0] as WorkspacePage) ? parts[0] as WorkspacePage : "home");
  const params = new URLSearchParams(search);
  const projectId = page==="meetings"||page==="notes" ? params.get("project") : null;
  const view = params.get("view");
  if (page==="preparation") return {page:"settings",setting:"preparation"};
  if (page==="settings") {
    const setting = params.get("settings") ?? "ai";
    return setting==="imports" ? {page:"imports"} : {page,setting};
  }
  if (page==="jobs") return {page:"activity",activity:"analyses"};
  if (page==="activity" && (view==="analyses"||view==="stats")) return {page,activity:view};
  const from = params.get("from") as ProjectTab | null;
  return {page,...(projectId?{projectId}:{}),
    ...(page==="notes" && from && projectTabs.includes(from)?{tab:from}:{})};
}

export function workspacePath(route: WorkspaceRoute) {
  if (route.page === "preparation") return workspacePath({page:"settings",setting:"preparation"});
  if (route.page === "project" && route.projectId) {
    const tab = route.tab || "pilotage";
    const section = projectSections.find(item => item.tab === projectSection(tab))!;
    const subview = section.tab === tab ? "" : `/${tab}`;
    return agentPath(`/app/projets/${encodeURIComponent(route.projectId)}/${section.slug}${subview}`);
  }
  const params = new URLSearchParams();
  if ((route.page==="meetings"||route.page==="notes") && route.projectId) params.set("project",route.projectId);
  if (route.page==="notes" && route.projectId && route.tab) params.set("from",route.tab);
  if (route.page==="activity" && route.activity) params.set("view",route.activity);
  if (route.page==="settings" && route.setting && route.setting!=="ai") params.set("settings",route.setting);
  const slug = route.page==="home"?"":route.page==="projects"?"projets":route.page==="activity"?"activite":route.page==="files"?"fichiers":route.page;
  return agentPath("/app/"+slug+(params.size?"?"+params:""));
}

export function routeKey(route: WorkspaceRoute) {
  if (route.page === "settings" || route.page === "stats" || route.page === "preparation") return "settings";
  return route.page === "project" ? `project:${route.projectId}` : route.page;
}
