import { agentLocation, agentPath, conversationsContentHref, conversationsHref, isManagedDesktop, projectConversationHref } from '../lib/agentRoutes';
import {DeviceSettingsPanel} from './DeviceSettingsPanel';
import {installDesktopCloseGuard} from '../lib/desktopClose';
import {MeetingPreferences} from './MeetingPreferences';
import {useWorkspaceAppearance} from '../hooks/useWorkspaceAppearance';
import {useQueryState} from '../hooks/useQueryState';
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type ComponentType, type ReactNode } from "react";
import {retryableLazy} from '../lib/retryableLazy';
import { api, type PortfolioRow } from "../lib/api";
import { deadlineKindLabels, displayHours, pointageCaption } from "../lib/projectCockpit";
import { parseWorkspaceRoute, projectTabs, routeKey, workspacePath, type ProjectTab, type WorkspaceRoute } from "../lib/workspaceNavigation";
import { Glyph, P } from "../os/icons";
import { ThunderbirdPanel } from "./ThunderbirdPanel";
import { ActionDashboard } from "./ActionDashboard";
import type {MeetingCreationRequest} from "./WorkspaceViews";
import { EmptyState, ErrorState, LoadingState } from "./Ui";
import { ProjectFolder } from "./ProjectFolder";
import { WorkspaceViewBoundary } from "./WorkspaceViewBoundary";
import { DesktopAppDirectory, DesktopDock, DesktopFrame, DesktopOverlay, DesktopProjectPicker, DesktopSplitPicker, isDockPosition,
  type DesktopApp, type DesktopGeometry, type DesktopSplitPair, type DockPosition } from './KiaraDesktop';
import { openHelp } from '../../../../client-qwen/help.mjs';
import '../../../../client-qwen/help.css';
import { useWorkspaceWheel } from "../hooks/useWorkspaceWheel";
import { ConnectionStatus } from "./ConnectionStatus";
import { MILESTONE_APPROVAL_CHANGED, MilestoneApprovals } from "./MilestoneApprovals";
import { milestoneApi, type MilestoneApproval } from "../lib/milestones";
import { ProjectSearch } from "./ProjectSearch";
import {dateLabel} from "./workspaceViewUtils";
import { MeetingCaptureBar } from "./MeetingCaptureBar";

import { NativeCaptureBar } from "./NativeMeetingCapture";
import type {WorkspaceCitation} from "../lib/workspaceApi";
import { withActivity } from "../lib/asyncActivity";
import { HttpError } from "../lib/httpError";
import "../project-kiara-preview.css";
import {MEETING_WORKSPACE_EVENT} from '../lib/meetingWorkspace';
const personalFilesEnabled = import.meta.env.VITE_KIARA_PILOT_FEATURES !== 'false';
const SearchView = retryableLazy(
  () => import('./SearchView').then(module => ({default:module.SearchView})),
  () => import('./SearchView?kiara-retry=1').then(module => ({default:(module as unknown as typeof import('./SearchView')).SearchView})));
const SourceInspector = retryableLazy(
  () => import('./SourceInspector').then(module => ({default:module.SourceInspector})),
  () => import('./SourceInspector?kiara-retry=1').then(module => ({default:(module as unknown as typeof import('./SourceInspector')).SourceInspector})));
const NotesWorkspace = retryableLazy(
  () => import('./NotesWorkspace').then(module=>({default:module.NotesWorkspace})),
  () => import('./NotesWorkspace?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./NotesWorkspace')).NotesWorkspace})));
const XprojiPanel = retryableLazy(
  () => import('./XprojiPanel').then(module => ({ default: module.XprojiPanel })),
  () => import('./XprojiPanel?kiara-retry=1').then(module => ({ default: (module as unknown as typeof import('./XprojiPanel')).XprojiPanel })));
const SagePanel = retryableLazy(
  () => import('./SagePanel').then(module => ({ default: module.SagePanel })),
  () => import('./SagePanel?kiara-retry=1').then(module => ({ default: (module as unknown as typeof import('./SagePanel')).SagePanel })));
const PersonalFilesWorkspace = retryableLazy(
  () => import('./PersonalFilesWorkspace').then(module=>({default:module.PersonalFilesWorkspace})),
  () => import('./PersonalFilesWorkspace?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./PersonalFilesWorkspace')).PersonalFilesWorkspace})));
const SourcesLibrary = retryableLazy(
  () => import('./SourcesLibrary').then(module=>({default:module.SourcesLibrary})),
  () => import('./SourcesLibrary?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./SourcesLibrary')).SourcesLibrary})));

// These views share one module; reuse the recovered address in later views.
let recoveredWorkspaceViews = false;
const loadWorkspaceViews = ():Promise<typeof import('./WorkspaceViews')> => recoveredWorkspaceViews
  ? import('./WorkspaceViews?kiara-retry=1') as unknown as Promise<typeof import('./WorkspaceViews')>
  : import('./WorkspaceViews');
const retryWorkspaceViews = async ():Promise<typeof import('./WorkspaceViews')> => {
  const module = await import('./WorkspaceViews?kiara-retry=1') as unknown as typeof import('./WorkspaceViews');
  recoveredWorkspaceViews = true;
  return module;
};
const GlobalMeetingsView = retryableLazy(() => loadWorkspaceViews().then(module=>({default:module.GlobalMeetingsView})), () => retryWorkspaceViews().then(module=>({default:module.GlobalMeetingsView})));
const GlobalKnowledgeView = retryableLazy(() => loadWorkspaceViews().then(module=>({default:module.GlobalKnowledgeView})), () => retryWorkspaceViews().then(module=>({default:module.GlobalKnowledgeView})));
const GlobalJobsView = retryableLazy(() => loadWorkspaceViews().then(module=>({default:module.GlobalJobsView})), () => retryWorkspaceViews().then(module=>({default:module.GlobalJobsView})));

const ProjectReferenceSettings = retryableLazy(
  () => import('./ProjectReferenceSettings').then(module=>({default:module.ProjectReferenceSettings})),
  () => import('./ProjectReferenceSettings?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./ProjectReferenceSettings')).ProjectReferenceSettings})));
const DeliverableSettings = retryableLazy(
  () => import('./DeliverableSettings').then(module=>({default:module.DeliverableSettings})),
  () => import('./DeliverableSettings?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./DeliverableSettings')).DeliverableSettings})));
const DocumentSettings = retryableLazy(
  () => import('./DocumentSettings').then(module=>({default:module.DocumentSettings})),
  () => import('./DocumentSettings?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./DocumentSettings')).DocumentSettings})));
let recoveredFusionInsights = false;
const loadFusionInsights = ():Promise<typeof import('./FusionInsights')> => recoveredFusionInsights
  ? import('./FusionInsights?kiara-retry=1') as unknown as Promise<typeof import('./FusionInsights')>
  : import('./FusionInsights');
const retryFusionInsights = async ():Promise<typeof import('./FusionInsights')> => {
  const module = await import('./FusionInsights?kiara-retry=1') as unknown as typeof import('./FusionInsights');
  recoveredFusionInsights = true;
  return module;
};
const FusionInsights = retryableLazy(() => loadFusionInsights().then(module=>({default:module.FusionInsights})), () => retryFusionInsights().then(module=>({default:module.FusionInsights})));

let recoveredSettings = false;
const loadSettings = ():Promise<typeof import('./SettingsForms')> => recoveredSettings
  ? import('./SettingsForms?kiara-retry=1') as unknown as Promise<typeof import('./SettingsForms')>
  : import('./SettingsForms');
const retrySettings = async ():Promise<typeof import('./SettingsForms')> => {
  const module = await import('./SettingsForms?kiara-retry=1') as unknown as typeof import('./SettingsForms');
  recoveredSettings = true;
  return module;
};
const AiSettingsForm = retryableLazy(() => loadSettings().then(module=>({default:module.AiSettingsForm})), () => retrySettings().then(module=>({default:module.AiSettingsForm})));
const MailSettingsForm = retryableLazy(() => loadSettings().then(module=>({default:module.MailSettingsForm})), () => retrySettings().then(module=>({default:module.MailSettingsForm})));
const MemorySettingsForm = retryableLazy(() => loadSettings().then(module=>({default:module.MemorySettingsForm})), () => retrySettings().then(module=>({default:module.MemorySettingsForm})));
const OperationsPanel = retryableLazy(
  () => import('./OperationsPanel').then(module=>({default:module.OperationsPanel})),
  () => import('./OperationsPanel?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./OperationsPanel')).OperationsPanel})));
function DeferredSetting({children}:{children:ReactNode}) {
  return <WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des réglages"/>}>{children}</Suspense></WorkspaceViewBoundary>;
}

export type ProjectWorkspaceProps = {
  active?:boolean; projectId:string; initialTab:ProjectTab; initialItemId?:string; row?:PortfolioRow;
  reloadRows:()=>Promise<void>; back:()=>void;
  onTabChange?:(tab:ProjectTab,itemId?:string,replaceItem?:boolean)=>boolean|void;
  registerCache?:(id:string,canRelease:()=>boolean)=>()=>void; projectSearch?:ReactNode; projectActions?:ReactNode;
  projectRows?:PortfolioRow[]; onOpenProject?:(id:string,tab:ProjectTab,itemId?:string)=>boolean|void;
  onOpenNotes?:(noteId?:string)=>void;
};
export type ProjectCreateProps = {reload:()=>Promise<void> | void;close:()=>void;onCreated?:(id:string)=>Promise<void>;canImport?:boolean};
export type MailPanelProps = {rows?:PortfolioRow[]; active?:boolean; reloadProjects?:()=>Promise<void>};
export type ProjectCreationStatus = 'checking' | 'allowed' | 'unavailable';
type Props = {projectCreationStatus?:ProjectCreationStatus; retryProjectCreationAccess?:()=>void; canImportProject?:boolean; readOnly?:boolean; canManageSharedSettings?:boolean; portfolioLoading?:boolean; portfolioUnavailable?:boolean; rows:PortfolioRow[]; reload:()=>Promise<void>; error?:string; ProjectPanel:ComponentType<ProjectWorkspaceProps>; MailPanel:ComponentType<MailPanelProps>; CreatePanel:ComponentType<ProjectCreateProps>};
const navigation = [
  {page:"home", label:"Accueil", icon:P.grid}, {page:"projects", label:"Projets", icon:P.folder},
  {page:"notes", label:"Notes", icon:P.note},
  {page:"files", label:"Mes fichiers", icon:["M3 6V4h7l2 3h9v13H3zM8 12h8M8 16h5"]},
  {page:"mail", label:"Mails", icon:["M3 5h18v14H3zM3 5l9 7 9-7"]},
  {page:"meetings", label:"Réunions", icon:["M4 10v4M8 5v14M12 8v8M16 3v18M20 9v6"]},
  {page:"activity", label:"Activité", icon:["M3 12h4l3-6 4 12 3-6h4"]},
  {page:"sources", label:"Sources", icon:["M4 3h12l4 4v14H4zM15 3v5h5M8 12h8M8 16h8"]},
  {page:"knowledge", label:"Informations", icon:["M12 5v16M3 3h5l4 2 4-2h5v16h-5l-4 2-4-2H3z"]},
  {page:"jobs", label:"Suivi des analyses", icon:["M9 6h12M9 12h12M9 18h12M3 6h.01M3 12h.01M3 18h.01"]},
] satisfies {page: WorkspaceRoute['page']; label: string; icon: string[]}[];
const pageLabels:Record<string,string> = {...Object.fromEntries(navigation.map(n=>[n.page,n.label])), search:"Recherche", imports:"Connexions et imports",stats:"Statistiques",preparation:"Réunions et transcription",settings:"Réglages",create:"Nouveau projet",project:"Projet",conversations:"Conversations"};
const settingsAreaPages:WorkspaceRoute['page'][] = ["settings","stats","preparation","imports"];
function desktopWindowId(route:WorkspaceRoute) {
  if(route.page==='home')return undefined;
  if(['project','projects','create'].includes(route.page))return 'project';
  return settingsAreaPages.includes(route.page)?'settings':route.page;
}
function settingsRoute(id:string): WorkspaceRoute {
  return id==="imports" ? {page:"imports"} : {page:"settings",setting:id};
}
const nativeSettingsGroups = [
  {label:"Voix et dictée", items:[["vocal","Conversation vocale"],["dictee","Dictée"]]},
  {label:"Cet appareil", items:[["mises-a-jour","Mises à jour"],["connexion","Connexion au serveur"],["api-locale","API locale et intégrations"]]},
];
const nativeSettings = nativeSettingsGroups.flatMap(group=>group.items);
const settingsGroups = [
  {label:"Mes préférences", items:[["appearance","Apparence"],["notification-settings","Notifications"],["access","Mon accès"]]},
  ...nativeSettingsGroups,
  {label:"Réglages de l’espace", items:[["ai","Assistant IA"],["mail","Mails et Thunderbird"],["preparation","Réunions et transcription"],["memory","Recherche documentaire"],["imports","Connexions et imports"]]},
  {label:"Administration des projets", items:[["references","Clients et équipe"],["deliverables","Modèles de livrables"],["documents","Modèles de documents"],["operations","Sauvegarde du service Projets"]]},
];
const localSettingHashes:Record<string,string> = {
  access:"#reglages", "notification-settings":"#reglages-notifications",
  vocal:"#reglages-vocal", dictee:"#reglages-dictee", "mises-a-jour":"#reglages-mises-a-jour",
  connexion:"#reglages-connexion", "api-locale":"#reglages-api-locale",
};
const sparkle = ["m12 3 3 6 6 3-6 3-3 6-3-6-6-3 6-3z"];
const bell = ["M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"];
const helpIcon = ['<circle cx="12" cy="12" r="9"/>', 'M9.1 9a3 3 0 0 1 5.8 1c0 1.5-1.5 2.2-2.2 2.8-.5.4-.7.8-.7 1.2M12 17h.01'];
const settingsIcon = ["M4 6h16M4 12h16M4 18h16",'<circle cx="8" cy="6" r="2" fill="currentColor"/>','<circle cx="16" cy="12" r="2" fill="currentColor"/>','<circle cx="10" cy="18" r="2" fill="currentColor"/>'];
const MAX_CACHED_PROJECTS = 6;
const projectSearchText = (value:string) => value.toLocaleLowerCase('fr').normalize('NFD').replace(/\p{Diacritic}/gu,'');
function preference(key:string, fallback:string) { try {return localStorage.getItem(key) || fallback;} catch {return fallback;} }
function savePreference(key:string,value:string) { try {localStorage.setItem(key,value);} catch {/* preference stays in this session */} }
function readWorkspaceRoute():WorkspaceRoute {
  const route = parseWorkspaceRoute(window.location.pathname,window.location.search);
  return !personalFilesEnabled && route.page === 'files' ? {page:'home'} : route;
}
function currentWorkspaceUrl() {
  const {pathname,search,hash}=window.location;
  return pathname+search+hash;
}
function readInterfaceHistory():string[] {
  const history=window.history.state?.kiaraInterfaceHistory;
  return Array.isArray(history)?history:[];
}

export function WorkspaceShell({rows,reload,error,projectCreationStatus='allowed',retryProjectCreationAccess,canImportProject=true,readOnly=false,canManageSharedSettings=!readOnly,portfolioLoading=false,portfolioUnavailable=false,ProjectPanel,MailPanel,CreatePanel}:Props) {
  useEffect(()=>installDesktopCloseGuard(window),[]);
  useEffect(()=>{
    const dropdown = 'details[open]:is(.icon-menu-details,[data-dismiss-outside])';
    function dismissMenus(event:MouseEvent){
      if(!event.isTrusted)return;
      const path=event.composedPath();
      // Only dropdown disclosures opt in. Inline forms and expandable sections stay open.
      for(const menu of document.querySelectorAll<HTMLDetailsElement>(dropdown)){
        if(!path.includes(menu))menu.open=false;
      }
    }
    function dismissFocusedMenu(event:KeyboardEvent){
      if(event.key!=='Escape'||event.defaultPrevented||!(event.target instanceof Element))return;
      const menu=event.target.closest<HTMLDetailsElement>(dropdown);
      if(!menu)return;
      event.preventDefault();
      menu.open=false;
      menu.querySelector<HTMLElement>(':scope > summary')?.focus();
    }
    document.addEventListener('click',dismissMenus,true);
    document.addEventListener('keydown',dismissFocusedMenu);
    return()=>{
      document.removeEventListener('click',dismissMenus,true);
      document.removeEventListener('keydown',dismissFocusedMenu);
    };
  },[]);
  const windows = document.body.dataset.kiaraWindows === "true";
  const nativeDesktop = isManagedDesktop();
  const [route,setRoute] = useState(readWorkspaceRoute);
  const [canGoBack,setCanGoBack] = useState(()=>readInterfaceHistory().length>0);
  const [correctorOpen,setCorrectorOpen] = useState(false);
  const [hiddenApps,setHiddenApps] = useState<string[]>(()=>{
    try {
      const value = JSON.parse(preference('kiara-desktop-hidden-apps','[]'));
      return Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string') : [];
    } catch {
      return [];
    }
  });
  const desktopHome = route.page === 'home';
  const launcherButton = useRef<HTMLButtonElement>(null);
  const [desktopOverlay,setDesktopOverlay] = useState<'launcher'|'windows'|'split'|null>(null);
  const pendingDesktopFocus = useRef<WorkspaceRoute|null>(null);
  const [dockPosition,setDockPosition] = useState<DockPosition>(()=>{
    const saved=preference('kiara-desktop-dock','top');
    return isDockPosition(saved)?saved:'top';
  });
  const [desktopWindows,setDesktopWindows] = useState<WorkspaceRoute[]>(()=>desktopWindowId(route)?[route]:[]);
  const [desktopMinimized,setDesktopMinimized] = useState<Set<string>>(()=>new Set());
  const [desktopGeometry,setDesktopGeometry] = useState<Record<string,DesktopGeometry>>({});
  const [desktopSplit,setDesktopSplit] = useState<DesktopSplitPair|null>(null);
  const activeDesktopId=desktopWindowId(route);
  const conversationsFrame=useRef<HTMLIFrameElement>(null);
  const companionFrame=useRef<HTMLIFrameElement>(null);
  const [companionBounds,setCompanionBounds]=useState({width:0,height:0});
  const conversationsInitialHash=useRef(route.page==='conversations'?window.location.hash:'');
  const showProjectPresentation = route.page === "projects" || route.page === "project";
  const [visited,setVisited] = useState<WorkspaceRoute[]>(()=>[route]);
  const routeRef = useRef(route);
  const cacheChecks = useRef(new Map<string,()=>boolean>());
  const cacheOrder = useRef(new Map<string,number>(route.page==='project'&&route.projectId?[[route.projectId,1]]:[]));
  const cacheClock = useRef(1);
  const [cacheGeneration,setCacheGeneration] = useState(0);
  const registerCache = useCallback((id:string,canRelease:()=>boolean)=>{
    cacheChecks.current.set(id,canRelease);setCacheGeneration(value=>value+1);
    return()=>{if(cacheChecks.current.get(id)===canRelease)cacheChecks.current.delete(id);};
  },[]);
  useEffect(()=>{
    if(visited.filter(view=>view.page==='project').length<=MAX_CACHED_PROJECTS)return;
    setVisited(previous=>{
      let excess=previous.filter(view=>view.page==='project').length-MAX_CACHED_PROJECTS;
      if(excess<=0)return previous;
      const candidates=previous.filter(view=>view.page==='project'&&view.projectId&&routeKey(view)!==routeKey(routeRef.current))
        .sort((a,b)=>(cacheOrder.current.get(a.projectId!)||0)-(cacheOrder.current.get(b.projectId!)||0));
      const remove=new Set<string>();
      for(const view of candidates){
        if(excess<=0)break;
        const id=view.projectId!,check=cacheChecks.current.get(id);
        // Unknown views stay mounted. A project opts in only while it can be recreated without losing local state.
        let releasable=false;
        try {releasable=check?.()===true;} catch {/* An uncertain view must remain mounted. */}
        if(releasable){remove.add(routeKey(view));excess--;}
      }
      return remove.size?previous.filter(view=>!remove.has(routeKey(view))):previous;
    });
  },[visited,route,cacheGeneration]);
  useEffect(()=>{
    const retained=new Set(visited.filter(view=>view.page==='project').map(view=>view.projectId));
    if(routeRef.current.page==='project')retained.add(routeRef.current.projectId);
    for(const id of cacheOrder.current.keys())if(!retained.has(id))cacheOrder.current.delete(id);
  },[visited]);
  const fusionWorkspace = route.page==='sources'||route.page==='meetings';
  const {theme, style: appearanceStyle} = useWorkspaceAppearance();
  const [density,setDensity] = useState(()=>preference("agent-ui-density","comfortable"));
  const mainRef = useRef<HTMLElement>(null);
  const shellRef = useRef<HTMLDivElement>(null);
  const portfolioTrigger = useRef<HTMLButtonElement|null>(null);
  const previousProjectRoute = useRef(route);
  const [favorites,setFavorites] = useState<string[]>(()=>{try{return JSON.parse(preference("agent-project-favorites",preference("mp-desk-pins","[]")));}catch{return[];}});
  const [lastProjectId,setLastProjectId] = useState(()=>preference('kiara-desktop-last-project',''));
  const [showRecentProjects,setShowRecentProjects] = useState(()=>preference('kiara-desktop-recent-projects','true')==='true');
  const [source,setSource] = useState<{sourceId:string;title?:string;evidence?:WorkspaceCitation[]} | null>(()=>{
    const sourceId=new URLSearchParams(window.location.search).get('source');
    return agentLocation(window.location.pathname)==='/app/sources'&&sourceId&&/^[A-Za-z0-9_-]+$/.test(sourceId)?{sourceId}:null;
  });
  const [notice,setNotice] = useState("");
  const [studioOpen,setStudioOpen]=useState(false);
  const [requestedCreation,setRequestedCreation] = useState<MeetingCreationRequest|null>(null);
  const [allProjectsSearch,setAllProjectsSearch] = useState<{query:string}|undefined>();
  const [importing,setImporting] = useState(false);
  const importFile = useRef<HTMLInputElement>(null);
  const current = route.page === "project" ? rows.find(r=>r.id===route.projectId) : undefined;
  const [projectQuery,setProjectQuery] = useQueryState<string>("q","",workspacePath({page:"projects"}));
  const [projectFilter,setProjectFilter] = useQueryState<string>("status","active",workspacePath({page:"projects"}));
  const canImportXproji = canManageSharedSettings;
  const defaultIntegrationsTab = canImportXproji ? 'xproji' : 'thunderbird';
  const connections = [...(canImportXproji ? [['xproji','Import XProji']] : []),
                       ['thunderbird','Thunderbird'], ['network','Dossiers réseau'], ['archives','Archives de projet']];
  const [integration,setIntegrationsTab] = useQueryState<string>("connection","",agentPath("/app/imports"));
  const integrationsTab = connections.some(([id]) => id === integration) ? integration : defaultIntegrationsTab;
  const settingsWindow=desktopWindows.find(view=>desktopWindowId(view)==='settings')??route;
  const settingsTab = settingsWindow.page==="stats"?"stats":settingsWindow.page==="preparation"?"preparation":settingsWindow.page==="imports"?"imports":settingsWindow.setting??"ai";
  const lastSetting = useRef(settingsTab);
  useEffect(()=>{
    if(settingsAreaPages.includes(settingsWindow.page))lastSetting.current=settingsTab;
  },[settingsWindow.page,settingsTab]);
  const [settingsStarted,setSettingsStarted] = useState<Set<string>>(()=>new Set());
  const [referencesStarted,setReferencesStarted] = useState(false);
  const [deliverablesStarted,setDeliverablesStarted] = useState(false);
  const [deliverablesBusy,setDeliverablesBusy] = useState(false);
  const [documentsStarted,setDocumentsStarted] = useState(false);
  const [documentsBusy,setDocumentsBusy] = useState(false);
  const [sharedDocumentsBusy,setSharedDocumentsBusy] = useState(false);
  const [meetingPreferencesBusy,setMeetingPreferencesBusy] = useState(false);
  const [meetingAdministration,setMeetingAdministration] = useState(false);
  const [documentDefaults,setDocumentDefaults] = useState(false);
  useEffect(()=>{if(settingsTab==="documents")setDocumentsStarted(true);},[settingsTab]);
  useEffect(()=>{setSettingsStarted(previous=>{
    if(previous.has(settingsTab))return previous;
    return new Set(previous).add(settingsTab);
  });},[settingsTab]);
  useEffect(()=>{if(settingsTab==="references")setReferencesStarted(true);},[settingsTab]);
  useEffect(()=>{if(settingsTab==="deliverables")setDeliverablesStarted(true);},[settingsTab]);
  const [microphones,setMicrophones] = useState<string[]>([]);
  useWorkspaceWheel(shellRef, !source);
  useEffect(()=>{
    const update=(event:Event)=>{const {projectId,recording}=(event as CustomEvent).detail;
      setMicrophones(previous=>recording?Array.from(new Set([...previous,projectId])):previous.filter(id=>id!==projectId));};
    window.addEventListener("agent-microphone",update);return()=>window.removeEventListener("agent-microphone",update);
  },[]);

  const projectListQuery = useRef(route.page === 'projects' ? window.location.search : '');
  const showDesktopWindow = useCallback((next:WorkspaceRoute)=>{
    const windowId=desktopWindowId(next);
    if(windowId){
      setDesktopWindows(previous=>[...previous.filter(view=>desktopWindowId(view)!==windowId),next]);
      setDesktopMinimized(previous=>{
        if(!previous.has(windowId))return previous;
        const next=new Set(previous);next.delete(windowId);return next;
      });
    }
    if(next.page==='project'&&next.projectId)cacheOrder.current.set(next.projectId,++cacheClock.current);
    setVisited(previous=>{
      const existing=previous.findIndex(r=>routeKey(r)===routeKey(next));
      return existing<0?[...previous,next]:previous.map((r,i)=>i===existing?next:r);
    });
  },[]);
  const applyRoute = useCallback((next:WorkspaceRoute)=>{
    const windowId=desktopWindowId(next);
    setDesktopSplit(previous=>windowId&&previous?.includes(windowId)?previous:null);
    routeRef.current=next;
    showDesktopWindow(next);
    setRoute(next);
    setNotice("");
  },[showDesktopWindow]);
  const canLeaveCurrentView = useCallback((preserveDraft=false)=>{
    if(meetingPreferencesBusy){setNotice("Enregistrement des réglages de réunion en cours.");return false;}
    if(documentsBusy||sharedDocumentsBusy){setNotice("Réglages documentaires en cours. Attendre le résultat avant de changer de rubrique.");return false;}
    if(deliverablesBusy){setNotice("Opération sur les livrables en cours. Attendre son résultat avant de changer de rubrique.");return false;}
    const volatileNote=Array.from(document.querySelectorAll('[data-note-volatile="true"]')).some(node=>!node.closest('[hidden]'));
    if(volatileNote){setNotice("Attendez la fin de l’enregistrement ou réessayez de conserver le brouillon de la note.");return false;}
    const editing=Array.from(document.querySelectorAll('[data-workspace-dirty="true"]')).some(node=>!node.closest('[hidden]'));
    if (editing && !preserveDraft && !window.confirm("Une modification est en cours. Changer de rubrique en conservant ce brouillon ?")) return false;
    return true;
  },[deliverablesBusy,documentsBusy,sharedDocumentsBusy,meetingPreferencesBusy]);
  const goBack = useCallback(()=>{
    if(!canLeaveCurrentView())return;
    if(routeRef.current.page==='conversations'&&correctorOpen){
      conversationsFrame.current?.contentWindow?.postMessage({type:'kiara:corrector-back'},window.location.origin);
      return;
    }
    const history=readInterfaceHistory();
    const target=history[history.length-1];
    if(!target)return;
    if(routeRef.current.page==='projects')projectListQuery.current=window.location.search;
    const remaining=history.slice(0,-1);
    window.history.pushState({...window.history.state,kiaraInterfaceHistory:remaining},"",target);
    setCanGoBack(remaining.length>0);
    applyRoute(readWorkspaceRoute());
    window.dispatchEvent(new Event('agent:querychange'));
  },[applyRoute,canLeaveCurrentView,correctorOpen]);
  const navigate = useCallback((next:WorkspaceRoute, restoreWindow=false, replace=false)=>{
    const previous=routeRef.current;
    const internalProjectTab=next.page==='project'&&previous.page==='project'&&previous.projectId===next.projectId&&previous.tab!==next.tab;
    if(!restoreWindow&&!canLeaveCurrentView(internalProjectTab))return false;
    if (window.location.pathname === workspacePath({page:'projects'})) projectListQuery.current = window.location.search;
    const target = workspacePath(next);
    const listQuery = next.page === 'projects' ? projectListQuery.current : '';
    if(target + listQuery !== window.location.pathname + window.location.search) {
      const history=readInterfaceHistory();
      const interfaces=desktopWindowId(previous)===desktopWindowId(next)?history:[...history,currentWorkspaceUrl()];
      const nextState = {...window.history.state,kiaraInterfaceHistory:interfaces};
      if(replace)window.history.replaceState(nextState,"",target + listQuery);
      else window.history.pushState(nextState,"",target + listQuery);
      setCanGoBack(interfaces.length>0);
    }
    applyRoute(next);
    window.dispatchEvent(new Event('agent:querychange'));
    return true;
  },[applyRoute,canLeaveCurrentView]);
  const guardConversationLink = (event: React.MouseEvent<HTMLAnchorElement>)=>{
    if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    if(document.querySelector('[data-workspace-dirty="true"]')){
      setNotice("Enregistrez ou fermez la modification en cours avant de revenir à Conversations.");
      event.preventDefault();
    }else if(!canLeaveCurrentView())event.preventDefault();
  };
  const openProject = useCallback((id:string,tab:string="pilotage",itemId?:string)=>{
    const alias:Record<string,string> = {deliverables:"livrables",tasks:"taches",milestones:"jalons",planning:"planification"};
    tab=alias[tab]??tab;
    return navigate({page:"project",projectId:id,tab:projectTabs.includes(tab as ProjectTab)?tab as ProjectTab:"pilotage",itemId});
  },[navigate]);
  useLayoutEffect(()=>{
    const previous=previousProjectRoute.current;
    previousProjectRoute.current=route;
    if(route.page==='project'&&(previous.page!=='project'||previous.projectId!==route.projectId)){
      const main=mainRef.current;
      const view=main?.querySelector<HTMLElement>('.workspace-cached-view:not([hidden])');
      if(!main||!view)return;
      function focusHeading(){
        const heading=view?.querySelector<HTMLElement>('h1');
        if(!heading)return false;
        heading.tabIndex=-1;heading.focus({preventScroll:true});
        return true;
      }
      if(focusHeading())return;
      main.focus({preventScroll:true});
      const observer=new MutationObserver(()=>{
        if(document.activeElement!==main||focusHeading())observer.disconnect();
      });
      observer.observe(view,{childList:true,subtree:true});
      return()=>observer.disconnect();
    }
    if(route.page==='projects'&&(previous.page==='project'||previous.page==='create')){
      const trigger=portfolioTrigger.current;
      if(trigger?.isConnected)trigger.focus({preventScroll:true});
      else mainRef.current?.querySelector<HTMLElement>('[aria-label="Rechercher un projet"]')?.focus({preventScroll:true});
    }
  },[route]);
  useEffect(()=>{
    if(route.page!=='project'||!route.projectId)return;
    setLastProjectId(route.projectId);
    savePreference('kiara-desktop-last-project',route.projectId);
  },[route.page,route.projectId]);
  const openSettingsTab=(id:string)=>{
    if(navigate(settingsRoute(id))&&window.scrollY>0)window.scrollTo({top:0,behavior:"instant"});
  };
  const createMeeting=useCallback((projectId?:string)=>{
    if(!navigate({page:'meetings'}))return false;
    setRequestedCreation(previous=>({key:(previous?.key??0)+1,projectId:rows.some(row=>row.id===projectId)?projectId:undefined}));
    return true;
  },[navigate,rows]);
  useEffect(()=>{
    const open=(event:Event)=>{
      const projectId=(event as CustomEvent<{projectId?:unknown}>).detail?.projectId;
      if(typeof projectId!=='string'||!rows.some(row=>row.id===projectId))return;
      // Handle the link even when the existing navigation guard refuses it.
      event.preventDefault();
      navigate({page:'meetings',projectId});
    };
    window.addEventListener(MEETING_WORKSPACE_EVENT,open);
    return()=>window.removeEventListener(MEETING_WORKSPACE_EVENT,open);
  },[navigate,rows]);
  useEffect(()=>{
    const normalize = (current:WorkspaceRoute) => {
      const path = agentLocation(window.location.pathname);
      const target = new URL(workspacePath(current), window.location.origin);
      if (!path.startsWith("/app")) {
        window.history.replaceState(window.history.state,"",target.pathname + target.search);
      } else if (target.pathname !== window.location.pathname &&
          (current.page==="projects" || /^\/app\/(projects|reunions|mails|preparation)(?:\/|$)/.test(path))) {
        const params = new URLSearchParams(window.location.search);
        if(path==="/app/preparation" || path==="/app/preparation/")params.set("settings","preparation");
        const query=params.toString();
        window.history.replaceState(window.history.state,"",target.pathname+(query?"?"+query:"")+window.location.hash);
        window.dispatchEvent(new Event('agent:querychange'));
      }
    };
    normalize(routeRef.current);
    const pop=()=>{
      const current=readWorkspaceRoute();
      setCanGoBack(readInterfaceHistory().length>0);
      normalize(current);
      applyRoute(current);
    };
    window.addEventListener("popstate",pop);return()=>window.removeEventListener("popstate",pop);
  },[applyRoute]);
  useEffect(()=>{
    const shortcuts=(event:KeyboardEvent)=>{
      if(event.defaultPrevented||event.repeat)return;
      if(event.code==='Space'&&(event.ctrlKey||event.metaKey)){
        event.preventDefault();
        setDesktopOverlay(value=>value==='launcher'?null:'launcher');
      }
      if(event.key==='F3'){
        event.preventDefault();
        setDesktopOverlay(value=>value==='windows'?null:'windows');
      }
    };
    window.addEventListener('keydown',shortcuts);
    return()=>window.removeEventListener('keydown',shortcuts);
  },[]);
  useEffect(()=>{
    const previousTheme=document.body.dataset.theme;
    document.body.removeAttribute("data-theme");document.body.classList.add("agent-workspace-body");
    return()=>{document.body.classList.remove("agent-workspace-body");if(previousTheme)document.body.dataset.theme=previousTheme;};
  },[]);
  useEffect(()=>{savePreference("agent-ui-density",density);},[density]);
  useEffect(()=>{savePreference("agent-project-favorites",JSON.stringify(favorites));},[favorites]);
  useEffect(()=>{
    const keyboard=(e:KeyboardEvent)=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){
        e.preventDefault();
        const search=routeRef.current.page==='project'&&mainRef.current?.querySelector<HTMLDetailsElement>('.workspace-cached-view:not([hidden]) [data-project-search]');
        if(search){search.open=true;search.querySelector('input')?.focus();}
        else navigate({page:"search"});
      }
    };
    window.addEventListener("keydown",keyboard);return()=>window.removeEventListener("keydown",keyboard);
  },[navigate]);
  useEffect(() => {
    const brand = "Kiara";
    document.title = `${desktopHome?'Bureau':current?.code || pageLabels[route.page]} · ${brand}`;
  }, [route.page, current?.code, desktopHome]);
  const favorite=(id:string)=>setFavorites(ids=>ids.includes(id)?ids.filter(v=>v!==id):[...ids,id]);
  const conversationsPath = conversationsHref();
  const directDeviceSettings = nativeDesktop && document.body.dataset.kiaraDeviceSettings === 'true';
  const shownSettings = settingsGroups
    .filter(group => group.label !== "Cet appareil" || nativeDesktop)
    .map(group => ({...group, items:group.items.filter(([id]) =>
      !["access","notification-settings"].includes(id) || Boolean(conversationsPath))}));
  const selectedSetting = shownSettings.flatMap(group=>group.items).find(([id])=>id===settingsTab);
  const settingsTitle = selectedSetting?.[1] ?? "Assistant IA";
  const currentSetting = selectedSetting?.[0] ?? (settingsTab==="stats"?"stats":"ai");
  function localSettingPath(id:string) {
    if (!conversationsPath || !localSettingHashes[id]) return null;
    if (["vocal","dictee","mises-a-jour","connexion","api-locale"].includes(id)) {
      if (!nativeDesktop) return null;
      if (!directDeviceSettings) return id==="mises-a-jour" ? conversationsPath+"#reglages" : null;
    }
    return conversationsPath+localSettingHashes[id];
  }
  const localHash = localSettingHashes[currentSetting];
  const preferencePath = localSettingPath(currentSetting);
  const devicePanelPath = nativeDesktop
    ? (document.body.dataset.kiaraInlineSettings==="true"?"/device-settings":null)
    : (document.body.dataset.kiaraWebConversations==="true"?agentPath("/app/device-settings"):null);
  const deviceSection = localHash&&preferencePath&&devicePanelPath&&currentSetting!=="appearance"
    ? (currentSetting==="access"?"acces":localHash.slice("#reglages-".length))
    : undefined;
  const notificationSection = deviceSection === "notifications" && document.body.dataset.kiaraNotificationSettings==="true"
    ? deviceSection : undefined;
  const standaloneSection = windows && document.body.dataset.kiaraNativeSettings==="true" &&
    nativeSettings.some(([id])=>id===deviceSection) ? deviceSection : undefined;
  const nativeDeviceSection = notificationSection || standaloneSection ? undefined : deviceSection;
  const [devicePanelStarted,setDevicePanelStarted] = useState(false);
  const [notificationPanelStarted,setNotificationPanelStarted] = useState(false);
  const [standaloneStarted,setStandaloneStarted] = useState<string[]>([]);
  useEffect(()=>{if(nativeDeviceSection)setDevicePanelStarted(true);},[nativeDeviceSection]);
  useEffect(()=>{if(notificationSection)setNotificationPanelStarted(true);},[notificationSection]);
  useEffect(()=>{
    if(standaloneSection)setStandaloneStarted(previous=>previous.includes(standaloneSection)?previous:[...previous,standaloneSection]);
  },[standaloneSection]);
  const [notesAssistantContexts,setNotesAssistantContexts] = useState<Record<string,string|undefined>>({});
  const notesHere = route.page === "notes";
  const notesAssistantProjectId = notesHere ? notesAssistantContexts[route.projectId ?? ""] : undefined;
  const updateNotesAssistantContext = useCallback((workspaceProjectId:string|undefined,assistantProjectId:string|undefined)=>{
    const key = workspaceProjectId ?? "";
    setNotesAssistantContexts(previous=>previous[key]===assistantProjectId?previous:{...previous,[key]:assistantProjectId});
  },[]);
  const notesAssistantProject = notesHere ? rows.find(row=>row.id===notesAssistantProjectId) : undefined;
  const assistantProject = current ?? notesAssistantProject;
  const projectAssistantPath = assistantProject ? projectConversationHref(assistantProject.id) : null;
  const importArchive=async(file:File)=>{
    if(importing)return;setImporting(true);setNotice("");
    try{await withActivity("Importation d’une archive de projet…",async()=>{const data=JSON.parse(await file.text());const result:any=await api.importJson(data);await reload();setNotice("Archive importée. Les projets existants sont conservés.");if(result.project_id || result.id)openProject(result.project_id || result.id);});}
    catch(e){
      const message = e instanceof HttpError && e.status === 413
        ? "L’archive dépasse la limite d’envoi du portail."
        : "Import impossible : "+String((e as Error).message);
      setNotice(message);
    }finally{setImporting(false);if(importFile.current)importFile.current.value="";}
  };
  const queryTerms=projectSearchText(projectQuery).trim().split(/\s+/).filter(Boolean);
  const filtered=rows.filter(r=>queryTerms.every(term=>projectSearchText(`${r.code} ${r.title} ${r.client_name||""}`).includes(term))&&
    (projectFilter==="all"||projectFilter==="active"&&r.status==="active"||projectFilter==="closed"&&r.status!=="active"||projectFilter==="late"&&(r.dashboard?.tasks.overdue??r.en_retard)>0||projectFilter==="review"&&(r.corrections>0||r.unconfirmed>0)));
  const portfolio = () => <div className="workspace-table-wrap"><table className="workspace-portfolio">
    <thead><tr><th>Projet / client</th><th>État</th><th>Tâches terminées</th><th>Jalons et échéances</th><th>Charge</th><th><span className="sr-only">Favori</span></th></tr></thead>
    <tbody>{filtered.map(row => {
      const active = row.status === "active";
      const isFavorite = favorites.includes(row.id);
      const dashboard = row.dashboard;
      const progress = dashboard ? dashboard.progress : row.taches && !/^0\s*\/\s*0$/.test(row.taches) && Number.isFinite(row.avancement)
        ? Math.round(row.avancement) : null;
      const late = dashboard?.tasks.overdue ?? row.en_retard;
      return <tr key={row.id}>
        <td><button type="button" className="workspace-project-link" aria-label={`${row.code} · ${row.title}`} onClick={event=>{
          portfolioTrigger.current=event.currentTarget;openProject(row.id);
        }}>
          <span>{row.title}</span></button><small>{row.code} · {row.client_name||"Client à renseigner"}</small></td>
        <td><span className={active?"kiara-project-active":"workspace-muted"}>{active?"En cours":"Archivé"}</span></td>
        <td>{progress === null ? "Aucune tâche à compter" : <><span className="kiara-portfolio-progress numeric">
          <progress aria-hidden="true" max={100} value={progress}/>{progress} %
        </span>{dashboard&&<small>{dashboard.tasks.done} / {dashboard.tasks.total} tâches</small>}</>}</td>
        <td>{dashboard ? <>
          {dashboard.current_milestone ? `En cours : ${dashboard.current_milestone.title}` : "Aucun jalon ouvert"}
          <small>{dashboard.next_deadline
            ? `Échéance : ${dashboard.next_deadline.title} · ${dateLabel(dashboard.next_deadline.due_date)} (${deadlineKindLabels[dashboard.next_deadline.date_kind].toLocaleLowerCase("fr")})`
            : "Aucune échéance renseignée à venir"}</small>
          <small>Planning au {dateLabel(dashboard.as_of_date)}</small>
        </> : <>{row.jalon_en_cours||"Jalon à définir"}<small>{row.jalon_echeance?dateLabel(row.jalon_echeance):"Échéance à préciser"}</small></>}
          {late>0&&<small className="kiara-portfolio-late">{late} {late===1?'tâche en retard':'tâches en retard'}</small>}</td>
        <td>{dashboard ? <>
          {dashboard.hours.consumed===null ? "Consommation inconnue" : `${displayHours(dashboard.hours.consumed)} consommées`}
          <small>{dashboard.hours.remaining===null ? "Reste à faire non estimé" : `Reste à faire : ${displayHours(dashboard.hours.remaining)}`}</small>
          <small>{pointageCaption(dashboard.hours.source_health,dateLabel)}</small>
        </> : "Indisponible"}</td>
        <td><button type="button" className="workspace-icon-button" aria-label={`${isFavorite?"Retirer":"Ajouter"} ${row.code} ${isFavorite?"des":"aux"} favoris`}
          aria-pressed={isFavorite} onClick={()=>favorite(row.id)}><Glyph d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3l-5.6 2.9 1.1-6.2L3 9.6l6.2-.9z"/></button></td>
      </tr>;
    })}</tbody></table>
    {!filtered.length&&<EmptyState title="Aucun projet dans cette vue"
      detail={projectCreationStatus==='allowed'?"Changez le filtre ou créez un projet.":"Changez le filtre pour élargir la recherche."}/>}
  </div>;
  const projectCreated = async (id:string) => {
    await reload();
    openProject(id);
  };

  const [milestoneApprovals, setMilestoneApprovals] = useState<MilestoneApproval[]>([]);
  useEffect(() => {
    let request: AbortController | undefined;
    const refresh = () => {
      if (document.hidden) return;
      request?.abort();
      const current = new AbortController();
      request = current;
      void milestoneApi.alerts(current.signal).then(result => {
        if (!current.signal.aborted && Array.isArray(result?.items)) setMilestoneApprovals(result.items);
      }).catch(() => {});
    };
    const timer = window.setInterval(refresh, 15000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener(MILESTONE_APPROVAL_CHANGED, refresh);
    refresh();
    return () => {
      window.clearInterval(timer);
      request?.abort();
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener(MILESTONE_APPROVAL_CHANGED, refresh);
    };
  }, []);
  const studioHere=route.page==='meetings'&&studioOpen;
  const helpTopic = (() => {
    switch (route.page) {
      case 'home': return 'accueil';
      case 'project': return `project-${route.tab ?? 'pilotage'}`;
      case 'meetings': return studioHere ? 'meeting-studio' : 'meetings';
      case 'activity': return route.activity === 'analyses' ? 'jobs' : route.activity ?? 'activity';
      case 'settings': return currentSetting === 'stats' ? 'stats' : `settings-${currentSetting}`;
      case 'preparation': return 'settings-preparation';
      case 'imports': return connections.some(([id]) => id === integrationsTab) ? `imports-${integrationsTab}` : 'imports';
      default: return route.page;
    }
  })();
  const activateDesktopRoute=(target:WorkspaceRoute,restoreWindow=false)=>{
    if(!navigate(target,restoreWindow))return false;
    pendingDesktopFocus.current=target;
    setDesktopOverlay(null);
    requestAnimationFrame(()=>{
      if(pendingDesktopFocus.current!==target)return;
      pendingDesktopFocus.current=null;
      if(target.page==='home')launcherButton.current?.focus({preventScroll:true});
      else if(target.page!=='project'&&target.page!=='projects')mainRef.current?.focus({preventScroll:true});
    });
    return true;
  };
  const desktopAppRoute=(id:string,target:WorkspaceRoute)=>desktopWindows.find(view=>desktopWindowId(view)===id)??target;
  const conversationsContentPath=conversationsContentHref();
  const embeddedConversations=Boolean(conversationsContentPath);
  const companionHostPath=nativeDesktop
    ? '/chat?companion=1'
    : (document.body.dataset.kiaraWebConversations==='true'?agentPath('/app/compagnon'):null);
  const conversationProject=route.page==='conversations'?route.projectId:undefined;
  const sendConversationProject=useCallback(()=>{
    if(!conversationProject)return;
    // The Gantt hands its project, task key and label to the conversation. They
    // travel with the existing opening message, never as an automatic send.
    const params=new URLSearchParams(window.location.search);
    const hashParams=new URLSearchParams(window.location.hash.replace(/^#/,''));
    const task=params.get('kiaraGanttTask')||params.get('ganttTask')||hashParams.get('kiaraGanttTask')||hashParams.get('ganttTask')||'';
    const label=params.get('kiaraGanttLabel')||params.get('ganttLabel')||hashParams.get('kiaraGanttLabel')||hashParams.get('ganttLabel')||'';
    conversationsFrame.current?.contentWindow?.postMessage(
      {type:'kiara:project-conversation',projectId:conversationProject,
       ...(task?{kiaraGanttTask:task}:{}),...(label?{kiaraGanttLabel:label}:{})},
      window.location.origin);
  },[conversationProject]);
  useEffect(sendConversationProject,[sendConversationProject]);
  const openProjectConversation = (event:React.MouseEvent<HTMLAnchorElement>)=>{
    guardConversationLink(event);
    if(!embeddedConversations||event.defaultPrevented||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    event.preventDefault();
    navigate({page:'conversations',projectId:assistantProject?.id});
  };
  useEffect(()=>{
    if(!embeddedConversations)return;
    const open=(event:MessageEvent)=>{
      if(event.origin!==window.location.origin||event.source!==conversationsFrame.current?.contentWindow)return;
      if(event.data?.type==='kiara:corrector-view')setCorrectorOpen(event.data.active===true);
      if(event.data?.type==='kiara:window-focus'&&routeRef.current.page!=='conversations'){
        navigate({page:'conversations'},true);
      }
      if(event.data?.type!=='kiara:workspace-open'||typeof event.data.path!=='string')return;
      try{
        const target=new URL(event.data.path,window.location.origin);
        if(target.origin===window.location.origin&&(target.pathname==='/app'||target.pathname.startsWith('/app/'))){
          // A Gantt hand-back keeps its focus key in the address bar so the
          // diagram can reveal the element that opened the conversation.
          if(target.searchParams.has('ganttFocus')){window.location.assign(target.href);return;}
          const next=parseWorkspaceRoute(target.pathname,target.search);
          const existing=desktopWindows.find(view=>desktopWindowId(view)===desktopWindowId(next));
          navigate(next,!existing||workspacePath(existing)===workspacePath(next));
        }
      }catch{/* Ignore invalid destinations from the embedded view. */}
    };
    window.addEventListener('message',open);
    return()=>window.removeEventListener('message',open);
  },[desktopWindows,embeddedConversations,navigate]);
  useEffect(()=>{
    const resize=(event:MessageEvent)=>{
      if(event.origin!==window.location.origin||event.source!==companionFrame.current?.contentWindow)return;
      if(event.data?.type!=='kiara:companion-bounds')return;
      const width=Math.round(Number(event.data.width)),height=Math.round(Number(event.data.height));
      if(!Number.isFinite(width)||!Number.isFinite(height))return;
      setCompanionBounds(previous=>{
        const next={width:Math.min(Math.max(width,48),Math.min(520,window.innerWidth)),
          height:Math.min(Math.max(height,48),window.innerHeight)};
        return previous.width===next.width&&previous.height===next.height?previous:next;
      });
    };
    window.addEventListener('message',resize);
    return()=>window.removeEventListener('message',resize);
  },[]);
  const desktopTargets: (Omit<DesktopApp,'open'> & {target:WorkspaceRoute})[] = [
    {id:'project', label:'Projet', icon:P.folder, target:{page:'projects'}},
    ...(embeddedConversations?[{id:'conversations',label:'Conversations',icon:'M3 4h18v12H8l-5 4V4',target:{page:'conversations'} as const}]:[]),
    ...navigation.filter(item=>['notes',...(personalFilesEnabled?['files']:[]),'mail','meetings','activity','sources','knowledge'].includes(item.page))
      .map(item=>({...item,id:item.page,target:{page:item.page}})),
    {id:'search',label:'Recherche', icon:P.search, target:{page:'search'}},
    {id:'settings',label:'Réglages', icon:settingsIcon, target:settingsRoute(lastSetting.current)},
  ];
  const desktopApps: DesktopApp[] = desktopTargets.map(({id,label,icon,target})=>({id,label,icon,
    open:()=>activateDesktopRoute(desktopAppRoute(id,target),true)}));
  const appDirectory = <DesktopAppDirectory apps={desktopApps} conversationsLink={
    conversationsPath && !embeddedConversations && <a href={conversationsPath} onClick={guardConversationLink}>
      <Glyph d="M3 4h18v12H8l-5 4V4" size={20}/>Conversations</a>
  }/>;
  const recentSplitApps=desktopWindows.map(desktopWindowId).reverse().filter(id=>desktopTargets.some(app=>app.id===id));
  const initialSplit: DesktopSplitPair=desktopSplit??[recentSplitApps[0]??'',recentSplitApps[1]??''];
  const applyDesktopSplit=(pair:DesktopSplitPair)=>{
    const [left,right]=pair.map(id=>desktopTargets.find(app=>app.id===id));
    if(!left||!right||left===right)return;
    if(activeDesktopId&&!pair.includes(activeDesktopId)&&!canLeaveCurrentView())return;
    showDesktopWindow(desktopAppRoute(right.id,right.target));
    activateDesktopRoute(desktopAppRoute(left.id,left.target),true);
    setDesktopSplit(pair);
  };
  const hideDockApp=(id:string)=>{
    setHiddenApps(previous=>{
      if(previous.includes(id))return previous;
      const next=[...previous,id];
      savePreference('kiara-desktop-hidden-apps',JSON.stringify(next));
      return next;
    });
  };
  const restoreDockApps=()=>{
    setHiddenApps([]);
    savePreference('kiara-desktop-hidden-apps','[]');
  };
  const dockApps=desktopApps.filter(app=>['project','conversations','notes','files','mail','meetings','settings'].includes(app.id)||app.id===activeDesktopId);
  const visibleDockApps=dockApps.filter(app=>!hiddenApps.includes(app.id));
  const hiddenDockCount=dockApps.length-visibleDockApps.length;
  const runningDesktopIds=new Set(desktopWindows.flatMap(view=>desktopWindowId(view)??[]));
  const recentProjects=rows.filter(row=>row.id===lastProjectId||favorites.includes(row.id))
    .sort((left,right)=>Number(right.id===lastProjectId)-Number(left.id===lastProjectId)).slice(0,5);
  const newProjectButton=<button className={projectCreationStatus==='allowed'?'button primary':'button secondary'}
    type="button" onClick={()=>activateDesktopRoute({page:'create'})}>Nouveau projet</button>;
  const goToDesktop=()=>{
    if(activateDesktopRoute({page:'home'}))setDesktopMinimized(new Set(runningDesktopIds));
  };
  const hideDesktopWindow=(id:string,close:boolean)=>{
    const remaining=desktopWindows.filter(view=>{const key=desktopWindowId(view);return key&&key!==id&&!desktopMinimized.has(key);});
    if(activeDesktopId===id&&!activateDesktopRoute(remaining[remaining.length-1]??{page:'home'}))return;
    if(desktopSplit?.includes(id))setDesktopSplit(null);
    if(close){
      if(id==='conversations')setCorrectorOpen(false);
      setDesktopWindows(previous=>previous.filter(view=>desktopWindowId(view)!==id));
    }
    else setDesktopMinimized(previous=>new Set([...previous,id]));
  };
  const statusArea = <>      {notice&&<div className="workspace-notice" role="status">{notice}</div>}
      {route.page !== "activity" && milestoneApprovals.length > 0 && <div className="workspace-notice" role="status">
        Une recherche de jalons attend une autorisation.{" "}
        <button className="workspace-text-button" type="button" onClick={() => navigate({page:"activity"})}>Voir les demandes</button>
      </div>}
      <MeetingCaptureBar onOpen={sessionId=>navigate({page:"meetings",itemId:`session-${sessionId}`})}/>
      <NativeCaptureBar onOpen={sessionId=>navigate({page:"meetings",itemId:`session-${sessionId}`})}/>
      {microphones.map(id=><div className="workspace-notice" role="status" key={id}>● Microphone actif · {rows.find(r=>r.id===id)?.code || "Réunion"} <button type="button" className="workspace-text-button" onClick={()=>{if(openProject(id,"audio"))window.dispatchEvent(new CustomEvent("agent-show-recording",{detail:{projectId:id}}));}}>Revenir à l’enregistrement</button> <button type="button" className="button secondary" onClick={()=>window.dispatchEvent(new CustomEvent("agent-stop-recording",{detail:{projectId:id}}))}>Arrêter l’enregistrement</button></div>)}
  </>;
  const portfolioNotice = error && <p className="kiara-portfolio-status" role="status">
    <span>{error}</span>
    <button className="workspace-text-button" type="button" onClick={()=>void reload()}>Réessayer</button>
  </p>;
  const renderView=(view:WorkspaceRoute,owner?:WorkspaceRoute)=>{
        const key=routeKey(view), visible=!!owner&&key===routeKey(owner);
        if (view.page==='projects'&&(portfolioLoading||portfolioUnavailable)) return <div key={key} hidden={!visible} className="workspace-cached-view">
          <div className="workspace-page-header"><h1>Projets</h1>{newProjectButton}</div>
          {portfolioLoading?<LoadingState label="Chargement des projets"/>:portfolioNotice}
        </div>;
        return <div key={key} hidden={!visible} className="workspace-cached-view" data-workspace-view={key}>
          <WorkspaceViewBoundary>
          {view.page==="projects"&&<><div className="workspace-page-header"><h1>Projets</h1>{newProjectButton}</div>{portfolioNotice}{!!favorites.length&&<details data-dismiss-outside className="workspace-favorites"><summary>Projets favoris</summary>{favorites.filter(id=>rows.some(r=>r.id===id)).slice(0,8).map(id=>{const r=rows.find(p=>p.id===id)!;return <button key={id} type="button" aria-label={`Ouvrir le projet ${r.code} — ${r.title}`} onClick={event=>{portfolioTrigger.current=event.currentTarget;openProject(id);}}><ProjectFolder code={r.code}/><span>{r.code}<small>{r.title}</small></span></button>;})}</details>}<div className="workspace-toolbar"><input className="input" type="search" aria-label="Rechercher un projet" placeholder="Code, titre ou client…" value={projectQuery} onChange={e=>setProjectQuery(e.target.value)}/><select className="input" aria-label="État des projets" value={projectFilter} onChange={e=>setProjectFilter(e.target.value)}><option value="active">Actifs</option><option value="all">Tous</option><option value="closed">Archivés</option><option value="late">En retard</option><option value="review">À examiner</option></select></div>{portfolio()}{filtered.length>0&&<p className="kiara-project-count" role="status">{filtered.length} {filtered.length===1?"projet":"projets"}</p>}</>}
          {view.page==="notes"&&<WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des notes"/>}><NotesWorkspace active={visible} initialProjectId={view.projectId} initialNoteId={view.itemId}
            onProjectContextChange={updateNotesAssistantContext}
            onReturn={(projectId,noteId)=>openProject(projectId,"notes",noteId)}/></Suspense></WorkspaceViewBoundary>}
          {view.page==="files"&&<WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des fichiers"/>}>
            <PersonalFilesWorkspace active={visible}/>
          </Suspense></WorkspaceViewBoundary>}
          {view.page==="project"&&<ProjectPanel active={visible} projectId={view.projectId!} initialTab={view.tab||"pilotage"}
            initialItemId={view.itemId} row={rows.find(r=>r.id===view.projectId)} reloadRows={reload} registerCache={registerCache}
            back={()=>navigate({page:"projects"})} onTabChange={(tab,itemId,replaceItem)=>{
              const currentRoute=routeRef.current;
              if(replaceItem&&currentRoute.page==='project'&&currentRoute.projectId===view.projectId&&currentRoute.tab===tab){
                return navigate({...currentRoute,itemId},true,true);
              }
              return openProject(view.projectId!,tab,itemId);
            }}
            projectRows={rows} onOpenProject={openProject}
            projectSearch={<ProjectSearch rows={rows} projectId={view.projectId!} onOpenProject={openProject}
              onOpenSource={(sourceId,title)=>setSource({sourceId,title})} onSearchAll={query=>{
                if(!navigate({page:"search"}))return false;
                setAllProjectsSearch({query});return true;
              }}/>}
            projectActions={<div className="kiara-desktop-project-actions">
              <DesktopProjectPicker rows={rows} current={rows.find(r=>r.id===view.projectId)} onSelect={id=>id===view.projectId||openProject(id,view.tab)}/>
              {newProjectButton}
            </div>}
            onOpenNotes={noteId=>navigate({page:"notes",projectId:view.projectId,tab:"notes",itemId:noteId})}/>}
          {view.page==="conversations"&&embeddedConversations&&<iframe ref={conversationsFrame}
            src={conversationsContentPath+conversationsInitialHash.current} onLoad={sendConversationProject} title="Conversations Kiara" className="kiara-conversations-frame"/>}
          {view.page==="mail"&&<><div className="workspace-page-header"><h1>Mails</h1></div><MailPanel rows={rows} active={visible} reloadProjects={reload}/></>}
          {view.page==="meetings"&&<Suspense fallback={<LoadingState label="Chargement des réunions"/>}><GlobalMeetingsView rows={rows} onOpenProject={openProject} active={visible} initialProjectId={view.projectId} initialItemId={view.itemId} creationRequest={requestedCreation} onStudioOpenChange={setStudioOpen} studioNavigation={<nav className="meeting-studio-navigation" aria-label="Navigation du studio">
            <a href={workspacePath({page:"home"})} onClick={event=>{
              if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
              event.preventDefault();
              goToDesktop();
            }}>Bureau</a><Glyph d={P.chevR} size={12}/><span>Réunions</span>
          </nav>}/></Suspense>}
          {view.page==="sources"&&<Suspense fallback={<LoadingState label="Chargement des sources"/>}><SourcesLibrary rows={rows} active={visible} onOpenSource={(sourceId,title,evidence)=>setSource({sourceId,title,evidence})} onOpenProject={openProject} onCreateMeeting={createMeeting}/></Suspense>}


          {view.page==="knowledge"&&<Suspense fallback={<LoadingState label="Chargement des informations"/>}><GlobalKnowledgeView rows={rows} onOpenProject={openProject} active={visible}/></Suspense>}
          {view.page==="search"&&<><Suspense fallback={<LoadingState/>}><SearchView rows={rows} onOpenProject={openProject} active={visible} allProjectsSearch={allProjectsSearch}/></Suspense><nav className="workspace-related-links" aria-label="Explorer les ressources"><button type="button" className="workspace-text-button" onClick={()=>navigate({page:"sources"})}>Toutes les sources</button><button type="button" className="workspace-text-button" onClick={()=>navigate({page:"knowledge"})}>Toutes les informations</button></nav></>}
          {view.page==="activity"&&<>
            <div className="workspace-page-header"><h1>Activité</h1>
              {!windows&&document.body.dataset.kiaraDesktop==='true'&&<a className="button secondary" href="/chat#notifications">Notifications</a>}
            </div>
            <nav className="workspace-tabs" aria-label="Vues d’activité">
              <button type="button" aria-pressed={!view.activity} onClick={()=>navigate({page:"activity"})}>À traiter</button>
              <button type="button" aria-pressed={view.activity==="analyses"} onClick={()=>navigate({page:"activity",activity:"analyses"})}>Analyses</button>
              <button type="button" aria-pressed={view.activity==="stats"} onClick={()=>navigate({page:"activity",activity:"stats"})}>Statistiques</button>
            </nav>
            {visible && <MilestoneApprovals items={milestoneApprovals} showProject
              onDecided={id => setMilestoneApprovals(current => current.filter(item => item.id !== id))}/>}
            {!view.activity&&<section className="workspace-section">
              <div className="workspace-section-heading"><h2>À traiter</h2></div>
              {visible&&<ActionDashboard onOpen={openProject}/>}
            </section>}
            {view.activity==="analyses"&&<WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des traitements"/>}>
              <GlobalJobsView rows={rows} onOpenProject={openProject} active={visible} embedded/>
            </Suspense></WorkspaceViewBoundary>}
            {view.activity==="stats"&&<DeferredSetting><FusionInsights rows={rows} active={visible} initialTab="stats"/></DeferredSetting>}
          </>}
          {view.page==="create"&&<>
            <div className="workspace-page-header">
              <h1>Nouveau projet</h1>
              <button className="button secondary" type="button" onClick={()=>activateDesktopRoute({page:"projects"})}>Tous les projets</button>
            </div>
            {projectCreationStatus==='checking'&&<LoadingState label="Vérification de votre connexion"/>}
            {projectCreationStatus==='unavailable'&&<ErrorState message="Impossible de vérifier votre connexion à Kiara." retry={retryProjectCreationAccess}/>}
            {projectCreationStatus==='allowed'&&<CreatePanel reload={reload} close={()=>navigate({page:"projects"})} onCreated={projectCreated} canImport={canImportProject}/>}
          </>}
          {view.page==="imports"&&<>
            <h2>Connexions et imports</h2>
            <nav className="workspace-tabs" aria-label="Connexions">{connections.map(([id,label])=><button type="button" key={id} aria-pressed={integrationsTab===id} onClick={()=>setIntegrationsTab(id)}>{label}</button>)}</nav>
            <section hidden={integrationsTab!=="archives"} className="card"><h2>Reprendre une archive de projet</h2><p>Importer une sauvegarde JSON dans le portefeuille.</p><button type="button" className="button secondary" disabled={importing} onClick={()=>importFile.current?.click()}><Glyph d={P.download}/>Importer une archive JSON</button><input ref={importFile} type="file" accept="application/json,.json" hidden aria-label="Importer une archive JSON" onChange={e=>{const f=e.target.files?.[0];if(f)void importArchive(f);}}/></section>
            {canImportXproji&&<div hidden={integrationsTab!=='xproji'}><WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement de l’import XProji"/>}><XprojiPanel fallback={windows ? <SagePanel showConfiguredPath={canManageSharedSettings} fallback/> : null}/></Suspense></WorkspaceViewBoundary></div>}
            <div hidden={integrationsTab!=="thunderbird"}><button type="button" className="button secondary" onClick={()=>openSettingsTab("mail")}>Ouvrir les réglages Thunderbird</button></div>
            <div hidden={integrationsTab!=="network"}><EmptyState title="Les dossiers sont associés à chaque projet" detail="Choisissez explicitement un projet pour ouvrir ses Documents et gérer ses liens réseau."/>{rows.map(r=><button className="button secondary" key={r.id} type="button" onClick={()=>openProject(r.id,"documents")}>{r.code} · Documents</button>)}</div>
          </>}
          {["settings","stats","preparation"].includes(view.page)&&<>
            {readOnly&&!localHash&&!["appearance","stats","preparation","documents"].includes(currentSetting)&&<p role="status" className="workspace-notice">Ces réglages sont en lecture seule pour votre accès.</p>}
            <fieldset className="settings-fields" disabled={readOnly&&!localHash&&!["appearance","stats","preparation","documents"].includes(currentSetting)}>
            <div hidden={settingsTab!=="stats"}>{settingsStarted.has("stats")&&<DeferredSetting><FusionInsights rows={rows} active={visible&&settingsTab==="stats"} initialTab="stats"/></DeferredSetting>}</div><div hidden={settingsTab!=="preparation"}>{settingsStarted.has("preparation")&&<>
              <MeetingPreferences active={visible&&settingsTab==="preparation"} onBusy={setMeetingPreferencesBusy}/>
              {canManageSharedSettings&&<details className="progressive-options" onToggle={event=>{if(event.currentTarget.open)setMeetingAdministration(true);}}>
                <summary>Réglages du service de réunion</summary>
                {meetingAdministration&&<DeferredSetting><FusionInsights rows={rows} active={visible&&settingsTab==="preparation"} initialTab="preparation"/></DeferredSetting>}
              </details>}
            </>}</div><div hidden={currentSetting!=="ai"}><h2>Assistant IA</h2>{(settingsStarted.has("ai")||currentSetting==="ai")&&<DeferredSetting><AiSettingsForm/></DeferredSetting>}</div><div hidden={settingsTab!=="mail"}>{settingsStarted.has("mail")&&<DeferredSetting><><h2>Mails et Thunderbird</h2><MailSettingsForm active={visible&&settingsTab==="mail"}/>
              {visible&&settingsTab==="mail"&&<details className="progressive-options"><summary>Installer ou mettre à jour la liaison Thunderbird</summary>
                <ThunderbirdPanel extensionOnly /></details>}</></DeferredSetting>}</div><div hidden={settingsTab!=="memory"}>{settingsStarted.has("memory")&&<DeferredSetting><><h2>Recherche documentaire</h2><MemorySettingsForm active={visible&&settingsTab==="memory"}/></></DeferredSetting>}</div><div hidden={settingsTab!=="references"}>{referencesStarted&&<DeferredSetting><ProjectReferenceSettings/></DeferredSetting>}</div><div hidden={settingsTab!=="deliverables"}>{deliverablesStarted&&<DeferredSetting><DeliverableSettings active={visible&&settingsTab==="deliverables"} onBusy={setDeliverablesBusy}/></DeferredSetting>}</div><div hidden={settingsTab!=="documents"}>{documentsStarted&&<DeferredSetting>
              <DocumentSettings active={visible&&settingsTab==="documents"} onBusy={setDocumentsBusy}/>
              {canManageSharedSettings&&<details className="progressive-options" onToggle={event=>{if(event.currentTarget.open)setDocumentDefaults(true);}}>
                <summary>Critères par défaut de l’espace de travail</summary>
                {documentDefaults&&<DocumentSettings shared active={visible&&settingsTab==="documents"} onBusy={setSharedDocumentsBusy}/>}
              </details>}
            </DeferredSetting>}</div><div hidden={settingsTab!=="operations"}>{settingsStarted.has("operations")&&<DeferredSetting><OperationsPanel/></DeferredSetting>}</div>{currentSetting==="appearance"&&<section className="workspace-appearance" aria-label="Apparence">
              {devicePanelPath
                ? <DeviceSettingsPanel path={devicePanelPath} section={visible?"apparence":undefined} title="Palette et thème"/>
                : conversationsPath && <a className="button secondary" href={conversationsPath+"#reglages-apparence"} onClick={guardConversationLink}>Ouvrir les réglages d’apparence</a>}
              <div className="card workspace-appearance-density">
                <label htmlFor="workspace-appearance-density">Densité de l’espace de travail</label>
                <select id="workspace-appearance-density" className="input" value={density} onChange={event=>setDensity(event.target.value)}>
                  <option value="comfortable">Confortable</option><option value="compact">Compacte</option>
                </select>
              </div>
            </section>}
            {devicePanelPath&&(devicePanelStarted||nativeDeviceSection)&&
              <DeviceSettingsPanel path={devicePanelPath} section={visible?nativeDeviceSection:undefined} title={nativeDeviceSection?settingsTitle:"Réglages de Kiara"}/>}
            {devicePanelPath&&(notificationPanelStarted||notificationSection)&&
              <DeviceSettingsPanel path={devicePanelPath+"?section=notifications"} section={visible?notificationSection:undefined} title="Notifications"/>}
            {devicePanelPath&&nativeSettings.filter(([id])=>standaloneStarted.includes(id)||id===standaloneSection).map(([id,title])=>
              <DeviceSettingsPanel key={id} path={devicePanelPath+"?section="+encodeURIComponent(id)}
                section={visible&&standaloneSection===id?id:undefined} title={title}/>)}
            {localHash&&currentSetting!=="appearance"&&!deviceSection&&<section className="card">
              <h2>{settingsTitle}</h2>
              {currentSetting==="notification-settings"&&<p>Choisissez les événements à recevoir et la discrétion des alertes pour votre compte.</p>}
              {preferencePath
                ? <a className="button secondary" href={preferencePath} onClick={guardConversationLink}>Ouvrir {settingsTitle.toLocaleLowerCase("fr")}</a>
                : <p>Ouvrez l’application Kiara pour régler cette fonction sur votre appareil.</p>}
            </section>}
            </fieldset></>}
          </WorkspaceViewBoundary>
        </div>;
  };

  const groups = new Map<string,WorkspaceRoute[]>();
  for(const view of visited){
    const id=desktopWindowId(view)??'home';
    const family=groups.get(id)??[];
    groups.set(id,[...family,view]);
  }
  const renderFrame=(id:string,views:WorkspaceRoute[],placement:number)=>{
    const stack=desktopWindows.findIndex(view=>desktopWindowId(view)===id);
    const owner=desktopWindows[stack];
    const active=id===(activeDesktopId??'home');
    const splitSide=desktopSplit?.[0]===id?'left':desktopSplit?.[1]===id?'right':undefined;
    const hidden=desktopHome||stack<0||desktopMinimized.has(id)||!!desktopSplit&&!splitSide;
    const title=desktopApps.find(app=>app.id===id)?.label??pageLabels[owner?.page??views[0].page];
    return <DesktopFrame key={id} hidden={hidden} active={active} stack={stack} placement={placement}
      title={title} scrollKey={owner?workspacePath(owner):id}
      geometry={desktopGeometry[id]??{}} splitSide={splitSide}
      onGeometry={geometry=>{if(splitSide)setDesktopSplit(null);setDesktopGeometry(previous=>({...previous,[id]:geometry}));}}
      onActivate={()=>{if(owner&&!pendingDesktopFocus.current&&routeRef.current!==owner)navigate(owner,true);}}
      onMinimize={()=>hideDesktopWindow(id,false)} onClose={()=>hideDesktopWindow(id,true)}>
      <main id={active?'workspace-main':undefined} ref={active?mainRef:undefined} tabIndex={-1}
        data-window-project={id==='project'||undefined}
        className={`workspace-main${owner&&settingsAreaPages.includes(owner.page)?" workspace-settings-layout":""}${owner?.tab==="planification"?" workspace-main-planning":""}${id==="conversations"?" workspace-main-conversations":""}`}>
      {owner&&settingsAreaPages.includes(owner.page)&&<>
        <div className="workspace-page-header"><h1>Réglages</h1></div>
        <nav className="workspace-settings-navigation" aria-label="Réglages">
          {shownSettings.map(group=><div className="workspace-settings-group" key={group.label} role="group" aria-label={group.label}>
            <h2>{group.label}</h2>
            <div className="workspace-tabs">
              {group.items.map(([id,label])=><button type="button" key={id}
                aria-pressed={currentSetting===id}
                disabled={deliverablesBusy||documentsBusy||sharedDocumentsBusy||meetingPreferencesBusy}
                onClick={()=>openSettingsTab(id)}>{label}</button>)}
            </div>
          </div>)}
        </nav>
      </>}

        {views.map(view=>renderView(view,owner))}
      </main>
    </DesktopFrame>;
  };
  const dock=<DesktopDock apps={visibleDockApps} selected={activeDesktopId} running={runningDesktopIds} position={dockPosition}
    onPosition={position=>{setDockPosition(position);savePreference('kiara-desktop-dock',position);}}
    onDesktop={goToDesktop} onWindows={()=>setDesktopOverlay('windows')}
    splitActive={!!desktopSplit} onSplit={()=>setDesktopOverlay('split')}
    canGoBack={canGoBack||(route.page==='conversations'&&correctorOpen)} onBack={goBack}
    onHideApp={hideDockApp} hiddenCount={hiddenDockCount} onRestoreApps={restoreDockApps}/>;
  return <div ref={shellRef} className={`workspace-shell kiara-desktop-shell ${density==="compact"?"workspace-compact":""}`} style={appearanceStyle} data-workspace-theme={theme} data-kiara-navigation="true" data-desktop-home={desktopHome||undefined} data-project-presentation={showProjectPresentation ? "kiara" : undefined} data-fusion-workspace={fusionWorkspace?route.page:undefined} data-meeting-studio={studioHere?'true':undefined}>
    <a className="workspace-skip" href="#workspace-main">Aller au contenu</a>
    <div className="workspace-body" data-dock-position={dockPosition}><header className="workspace-topbar">
      <button type="button" ref={launcherButton} className="workspace-icon-button kiara-launcher-button"
        aria-label="Ouvrir le lanceur d’applications" title="Applications Kiara · Ctrl Espace" aria-haspopup="dialog"
        onClick={()=>setDesktopOverlay('launcher')}><Glyph d={P.grid}/><span>Applications</span></button>
      <button type="button" className="workspace-search-trigger" aria-label="Recherche documentaire dans Kiara" title="Rechercher dans les documents · Ctrl K" onClick={()=>navigate({page:"search"})}><Glyph d={P.search}/><span>Recherche documentaire</span><kbd aria-hidden="true">Ctrl K</kbd></button>
      {dockPosition==='top'&&dock}
      <ConnectionStatus onOpenJobs={()=>navigate({page:"activity",activity:"analyses"})}/>
      {conversationsPath && (nativeDesktop || document.body.dataset.kiaraWebConversations==="true") && <a className="workspace-icon-button" href={conversationsPath+"#notifications"} onClick={guardConversationLink} aria-label="Notifications" title="Notifications"><Glyph d={bell}/></a>}
      <button type="button" className="workspace-icon-button" aria-label="Aide" title="Aide sur cette page" aria-haspopup="dialog"
        onClick={event=>void openHelp(event.currentTarget, helpTopic, () => import('../../../../client-qwen/help.html?raw').then(module => module.default))}>
        <Glyph d={helpIcon}/>
      </button>
      {projectAssistantPath && <a className="button secondary workspace-assistant-toggle" aria-label="Conversation du projet" title="Conversation du projet" href={projectAssistantPath} onClick={openProjectConversation}><Glyph d={sparkle}/><span>Conversation du projet</span></a>}
    </header>
    {dockPosition!=='top'&&dock}
    <div className="kiara-desktop-stage">
      {desktopHome ? <main id="workspace-main" tabIndex={-1} className="kiara-desktop-home">
        <div className="kiara-home-content">
          <div className="kiara-home-notices">{statusArea}</div>
          <h1>Bureau Kiara</h1>
          <section aria-label="Applications" className="kiara-home-apps">
            <h2>Applications</h2>{appDirectory}
          </section>
          {recentProjects.length>0&&<section className="kiara-desktop-recent" aria-label="Reprendre un projet">
            <h2><button type="button" aria-expanded={showRecentProjects} aria-controls="kiara-recent-list" onClick={()=>{
              setShowRecentProjects(!showRecentProjects);savePreference('kiara-desktop-recent-projects',String(!showRecentProjects));
            }}>Reprendre un projet<Glyph d="m6 9 6 6 6-6" size={16}/></button></h2>
            <ul id="kiara-recent-list" hidden={!showRecentProjects}>{recentProjects.map(row=><li key={row.id}><button type="button"
              onClick={()=>openProject(row.id,visited.find(view=>view.page==='project'&&view.projectId===row.id)?.tab)}>
              <span className="kiara-recent-icon"><Glyph d={P.folder}/></span><span>{row.title}<small>{row.code} · {row.id===lastProjectId?'Dernier projet':'Favori'}</small></span>
            </button></li>)}</ul>
          </section>}
        </div>
      </main> : <div className="kiara-desktop-notices">{statusArea}</div>}
      {[...groups].map(([id,family],index)=>id==='home'?null:renderFrame(id,family,index))}
    </div>
    </div>
      <DesktopOverlay title="Applications Kiara" open={desktopOverlay==='launcher'} onClose={()=>setDesktopOverlay(null)}>
        {desktopOverlay==='launcher'&&appDirectory}
      </DesktopOverlay>
      <DesktopOverlay title="Fenêtres ouvertes" open={desktopOverlay==='windows'} onClose={()=>setDesktopOverlay(null)}>
        {desktopWindows.length?<div className="kiara-open-windows">
          {desktopWindows.map(view=>{
            const id=desktopWindowId(view);
            const app=desktopApps.find(candidate=>candidate.id===id);
            const project=view.page==='project'?rows.find(row=>row.id===view.projectId):undefined;
            return <button type="button" key={id} onClick={()=>activateDesktopRoute(view.page==='project'&&!project?{page:'projects'}:view,true)}>
              <Glyph d={app?.icon??P.grid}/><span><strong>{app?.label??pageLabels[view.page]}</strong>
                {project&&<small>{project.code} · {project.title}</small>}</span>
            </button>;
          })}
        </div>:<p>Aucune fenêtre ouverte.</p>}
      </DesktopOverlay>
      <DesktopOverlay title="Côte à côte" open={desktopOverlay==='split'} onClose={()=>setDesktopOverlay(null)}>
        {desktopOverlay==='split'&&<DesktopSplitPicker apps={desktopApps} initialPair={initialSplit} onApply={applyDesktopSplit}
          onRestore={desktopSplit?()=>{setDesktopSplit(null);setDesktopOverlay(null);}:undefined}/>}
      </DesktopOverlay>
    {/* Seul accès au compagnon : l'hôte reste dans l'ordre de tabulation, y
        compris réduit à son icône, pour que le clavier puisse l'atteindre. */}
    {companionHostPath&&<iframe ref={companionFrame} src={companionHostPath}
      title="Suivi des projets" className="kiara-companion-host" tabIndex={0}
      style={{width:companionBounds.width||0,height:companionBounds.height||0}}/>}
    {source&&<WorkspaceViewBoundary><Suspense fallback={<LoadingState/>}><SourceInspector sourceId={source.sourceId} title={source.title} evidence={source.evidence} onClose={()=>setSource(null)}/></Suspense></WorkspaceViewBoundary>}
  </div>;
}
