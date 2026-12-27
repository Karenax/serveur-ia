
import { PurchasesPanel, TrackingPanel, BomPanel } from "./components/WorkshopPanels";
import { XprojiFinancePanel, XprojiSalesPanel } from "./components/ProjectXprojiPanels";
import { XprojiPurchases, XprojiTime } from "./components/ProjectXprojiWorkshop";
import { ProjectXprojiReference } from "./components/ProjectXprojiReference";
import { MemoryRetryButton } from "./components/MemoryRetryButton";

import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {retryableLazy} from './lib/retryableLazy';
import {api, type BrainAction, type BrainKnowledge, type BrainLinkState, type CdcItem, type CdcReview, type CdcSource, type ProjectDetail, type CdcJob, type NetworkLink, type PortfolioRow} from "./lib/api";
import { type TriageProgress } from "./lib/mailTriage";
import { useDurableMailTriage } from "./hooks/useDurableMailTriage";
import { useDebouncedValue } from "./hooks/useDebouncedValue";
import { useCdcJobs } from "./hooks/useCdcJobs";
import { useProjectData } from "./hooks/useProjectData";
import { CdcJobsPanel } from "./components/CdcJobsPanel";
import { CdcSourceUpload } from "./components/CdcSourceUpload";
import {SourceInspector} from "./components/SourceInspector";
import type {WorkspaceCitation} from "./lib/workspaceApi";
import {kindLabel} from "./lib/businessLabels";
import { TransferPanel } from "./components/TransferPanel";
import { MeetingAudioPanel } from "./components/MeetingAudioPanel";
import { ProjectReviewsPanel } from "./components/ProjectReviewsPanel";
import { PlanningTasksPanel } from "./components/PlanningTasksPanel";
import { PlanningMilestonesPanel } from "./components/PlanningMilestonesPanel";
import { PlanningBaselinesPanel } from "./components/PlanningBaselinesPanel";
import { PlanningTemplatesPanel } from "./components/PlanningTemplatesPanel";
import { PlanningHistoryPanel } from "./components/PlanningHistoryPanel";
import type { DeliverableFocus } from "./lib/projectDeliverables";
import { projectConversationHref } from "./lib/agentRoutes";
import { ProjectIdentityPanel } from "./components/ProjectIdentityPanel";
import { ProjectCockpit } from "./components/ProjectCockpit";
import { displayHours, pointageCaption, GANTT_FOCUS_PARAM, readGanttFocus, type GanttFocusRequest, type ProjectDashboard } from "./lib/projectCockpit";
import { ProjectTabs } from "./components/ProjectTabs";
import { ProjectMailPanel } from "./components/ProjectMailPanel";
import { ProjectManualMinutesActions, ProjectManualMinutesForm } from "./components/ProjectManualMinutes";
import { identityApi } from "./lib/projectIdentity";
import { planningDate, taskStatusLabels, type TaskStatus } from "./lib/projectPlanning";
import { Icon } from "./os/icons";
import "./styles/app.css";
import "./project-gantt.css";

import type {MailPanelProps} from "./components/WorkspaceShell";
import { mailProjects } from "./lib/mailProjects";
import { projectPanel, projectTabs, projectTabLabels, resolveProjectTab, type ProjectPanel, type ProjectTab } from "./lib/workspaceNavigation";
import { Badge, EmptyState, ErrorState, LoadingState } from "./components/Ui";
import {WorkspaceViewBoundary} from './components/WorkspaceViewBoundary';
import { withActivity } from "./lib/asyncActivity";
export {App} from './AppEntry';

const MailWorkspace = retryableLazy(
  () => import('./components/MailWorkspace').then(module=>({default:module.MailWorkspace})),
  () => import('./components/MailWorkspace?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/MailWorkspace')).MailWorkspace})));
export const CdcReviewPanel = retryableLazy(
  () => import('./components/CdcReviewPanel').then(module=>({default:module.CdcReviewPanel})),
  () => import('./components/CdcReviewPanel?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/CdcReviewPanel')).CdcReviewPanel})));
const ProjectDocumentsPanel = retryableLazy(
  () => import('./components/ProjectDocumentsPanel').then(module=>({default:module.ProjectDocumentsPanel})),
  () => import('./components/ProjectDocumentsPanel?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/ProjectDocumentsPanel')).ProjectDocumentsPanel})));
const ProjectNotesPanel = retryableLazy(
  () => import('./components/ProjectNotesPanel').then(module=>({default:module.ProjectNotesPanel})),
  () => import('./components/ProjectNotesPanel?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/ProjectNotesPanel')).ProjectNotesPanel})));
const ProjectDeliverablesPanel = retryableLazy(
  () => import('./components/ProjectDeliverablesPanel').then(module=>({default:module.ProjectDeliverablesPanel})),
  () => import('./components/ProjectDeliverablesPanel?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/ProjectDeliverablesPanel')).ProjectDeliverablesPanel})));
const GanttWorkspace = retryableLazy(
  () => import('./components/gantt/GanttWorkspace').then(module=>({default:module.GanttWorkspace})),
  () => import('./components/gantt/GanttWorkspace?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/gantt/GanttWorkspace')).GanttWorkspace})));
const ProjectMeetings = retryableLazy(
  () => import('./components/WorkspaceViews').then(module=>({default:module.GlobalMeetingsView})),
  () => import('./components/WorkspaceViews?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/WorkspaceViews')).GlobalMeetingsView})));

const KINDS = ["function", "constraint", "requirement", "data", "interface", "open_point"];

type TabId = ProjectTab;
type ShopView = "purchases" | "time" | "sales" | "bom";
type ProjectLocation = {tab:ProjectTab; itemId?:string};
type ProjectReturn = {
  source:ProjectLocation; destination:ProjectTab; trigger:HTMLElement|null; previous?:ProjectReturn;
  scroll:{element:HTMLElement;top:number;left:number}[];
};

/* ── Détail projet (corps de la fenêtre projet) ─────────────────────── */

const cdcStatusLabels:Record<string,string>={indexed:'Indexé',ready:'Prête',"prête":'Prête',completed:'Indexé',extracted:'Texte extrait',pending:'En attente',queued:'En attente',running:'Indexation en cours',failed:'Échec',not_indexed:'Non indexé',"à vérifier":'À vérifier'};
const cdcStatusLabel=(value:string)=>cdcStatusLabels[value.trim().toLowerCase()]||'À vérifier';

export function Detail(props: {
  active?: boolean;
  current: PortfolioRow;
  detail: ProjectDetail | null;
  items: CdcItem[];
  sources: CdcSource[];
  tab: ProjectTab;
  itemId?: string;
  setTab: (t: TabId, itemId?:string, replaceItem?:boolean) => boolean | void;
  projectSearch?: ReactNode;
  projectActions?: ReactNode;
  projectRows?: PortfolioRow[];
  onOpenProject?: (id:string, tab:ProjectTab, itemId?:string)=>boolean|void;
  onOpenNotes?: (noteId?:string)=>void;
  cdcTab: "sources" | "revue" | "synthese" | "controles" | "transfert";
  setCdcTab: (t: "sources" | "revue" | "synthese" | "controles" | "transfert") => void;
  analyze: (sourceId: string) => void;
  analyzing: boolean;
  analyzeMsg: string;
  aiStatus: { reachable: boolean; detail: string } | null;
  jobs: CdcJob[]; jobsError: string; cancelJob: (id: string) => void; retryJob: (id: string) => void;
  editing: boolean;
  setEditing: (v: boolean) => void;
  back: () => void;
  refresh: () => Promise<boolean | void> | boolean | void;
}) {
  const { current, detail, items, sources, tab: routeTab, itemId, setTab } = props;
  const tab = projectPanel(routeTab);
  const [kind, setKind] = useState("function");
  const [itemTitle, setItemTitle] = useState("");
  const [projectExport, setProjectExport] = useState<"idle" | "pending" | "failed">("idle");
  const [quote, setQuote] = useState("");
  const [page, setPage] = useState(1);
  const [followupOptions,setFollowupOptions]=useState(0);
  const lastPlanningView = useRef<'taches'|'planification'>('taches');
  if (routeTab === 'taches' || routeTab === 'planification') lastPlanningView.current = routeTab;
  const identity = routeTab === 'equipe';
  const financial = routeTab === 'finances';
  const [financeVisited, setFinanceVisited] = useState(financial);
  const [financeRevision, setFinanceRevision] = useState(0);
  useEffect(() => { if (financial) setFinanceVisited(true); }, [financial]);
  const [identityVisited, setIdentityVisited] = useState(identity);
  useEffect(() => { if (identity) setIdentityVisited(true); }, [identity]);
  const openIdentity = () => {
    setTab('equipe');
  };
  const documentView: ProjectDocumentView = routeTab === 'livrables' ? 'deliverables' : routeTab === 'preparation-documents' ? 'prepare' : 'links';
  const [noteId,setNoteId] = useState<string>();
  const [responsibleName, setResponsibleName] = useState<string|null>();
  const [canEditProject,setCanEditProject] = useState(false);
  useEffect(() => {
    if (props.active === false || !['pilotage','reunions','documents'].includes(routeTab)) return;
    const controller = new AbortController();
    void identityApi.read(current.id,controller.signal).then(project => {
      if (controller.signal.aborted) return;
      const person = project.responsible;
      setResponsibleName(person ? [person.first_name, person.last_name].filter(Boolean).join(' ') : null);
      setCanEditProject(project.can_edit);
    }).catch(() => {if(!controller.signal.aborted){setResponsibleName('Indisponible');setCanEditProject(false);}});
    return () => controller.abort();
  }, [current.id, routeTab, props.active]);

  const [backLink,setBackLink] = useState<ProjectReturn>();
  const returning = useRef<ProjectReturn|undefined>(undefined);
  const heading = useRef<HTMLHeadingElement>(null);
  const [deliverableFocus,setDeliverableFocus]=useState<DeliverableFocus|null>(null);
  const deliverableFocusSequence=useRef(0);
  const lastRequestedDeliverable = useRef<string|undefined>(undefined);
  function followProjectLink(destination:ProjectTab,id?:string,trigger?:HTMLElement) {
    const activeElement = document.activeElement;
    const origin = trigger ?? (activeElement instanceof HTMLElement ? activeElement : null);
    const scroll:ProjectReturn['scroll'] = [];
    for (let element = origin?.parentElement; element; element = element.parentElement) {
      if (element.scrollTop || element.scrollLeft || element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth) {
        scroll.push({element,top:element.scrollTop,left:element.scrollLeft});
      }
    }
    if (setTab(destination,id) === false) return false;
    setBackLink({source:{tab:routeTab,itemId},destination,previous:backLink,trigger:origin,scroll});
    return true;
  }
  function openGateDeliverable(focus:Omit<DeliverableFocus,'requestId'>,trigger?:HTMLElement) {
    if (!followProjectLink('livrables',focus.deliverableId,trigger)) return;
    lastRequestedDeliverable.current = focus.deliverableId;
    setDeliverableFocus({...focus,requestId:++deliverableFocusSequence.current});
  }
  useLayoutEffect(() => {
    const link = returning.current;
    if (!link || link.source.tab !== routeTab || link.source.itemId !== itemId) return;
    const frame = requestAnimationFrame(() => {
      returning.current = undefined;
      for (const {element,top,left} of link.scroll) {
        if (element.isConnected) {element.scrollTop=top;element.scrollLeft=left;}
      }
      if (link.trigger?.isConnected && !link.trigger.closest('[hidden]')) {
        link.trigger.focus({preventScroll:true});
        link.trigger.scrollIntoView?.({block:'nearest'});
      } else if (document.activeElement === document.body) {
        heading.current?.focus({preventScroll:true});
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [routeTab,itemId]);
  const requestedDeliverable = routeTab === 'livrables' ? itemId : undefined;
  useEffect(() => {
    if (routeTab !== 'livrables') return;
    const previous = lastRequestedDeliverable.current;
    lastRequestedDeliverable.current = requestedDeliverable;
    if (!requestedDeliverable || requestedDeliverable === previous) return;
    setDeliverableFocus(current => current?.deliverableId === requestedDeliverable ? current : {
      requestId:++deliverableFocusSequence.current, deliverableId:requestedDeliverable, checkId:'', milestoneId:'', milestoneTitle:'', version:null, origin:'direct',
    });
  }, [routeTab, requestedDeliverable]);
  const consumeDeliverableFocus=useCallback(()=>setDeliverableFocus(null),[]);
  const shopTab: ShopView = routeTab === 'pointage' ? 'time' : routeTab === 'ventes' ? 'sales' : routeTab === 'nomenclature' ? 'bom' : 'purchases';
  const [review, setReview] = useState<CdcReview | null>(null);
  const [reviewKind, setReviewKind] = useState("all");
  const [reviewStatus, setReviewStatus] = useState("pending");
  const [reviewQuery, setReviewQuery] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [visitedTabs, setVisitedTabs] = useState<Set<ProjectPanel>>(() => new Set([tab]));
  useEffect(() => { setVisitedTabs(previous => new Set([...previous, tab])); }, [tab]);
  const [visitedViews, setVisitedViews] = useState<Set<ProjectTab>>(() => new Set([routeTab]));
  useEffect(() => { setVisitedViews(previous => new Set([...previous, routeTab])); }, [routeTab]);
  const visitedTargets = useRef<Partial<Record<ProjectTab,string|undefined>>>({});
  useEffect(() => { visitedTargets.current[routeTab] = itemId; }, [routeTab,itemId]);

  const loadReview = async () => {
    try {
      setReview(await api.cdcReview(current.id));
    } catch {
      setReview(null);
    }
  };
  useEffect(() => {
    loadReview();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current.id, items.length]);

  const unconfirmed = items.filter((i) => !["confirmed", "rejected", "superseded"].includes(i.knowledge_status || "candidate"));
  const pointsOuverts = items.filter((i) => i.kind === "open_point" && !["rejected", "superseded"].includes(i.knowledge_status || "candidate"));
  const pointsATraiter = [...unconfirmed,...pointsOuverts.filter(point=>!unconfirmed.some(item=>item.id===point.id))];

  const saveProject = async () => {
    if (projectExport === "pending") return;
    setProjectExport("pending");
    try {
      await withActivity("Préparation de la sauvegarde du projet…", async () => {
        const archive = await api.exportProject(current.id);
        const blob = new Blob([JSON.stringify(archive, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        try {
          const link = document.createElement("a");
          link.href = url;
          link.download = `Kiara-Projet-${current.code || current.id}.json`;
          link.click();
        } finally {
          URL.revokeObjectURL(url);
        }
      });
      setProjectExport("idle");
    } catch {
      setProjectExport("failed");
    }
  };

  const projectActive = props.active !== false;
  const workshopActive = projectActive && tab === "atelier";
  const activeView = (view:ProjectTab) => projectActive && routeTab === view;
  const openedView = (view:ProjectTab) => routeTab === view || visitedViews.has(view);
  const target = (view:ProjectTab) => routeTab === view ? itemId : undefined;
  const changeTarget = (view:ProjectTab, id?:string) => setTab(view,id,!id);
  const openProject = (id:string, view:string, targetId?:string) => {
    const destination = resolveProjectTab(view) ?? 'pilotage';
    if (id !== current.id) return props.onOpenProject?.(id,destination,targetId);
    return setTab(destination,targetId);
  };
  const projectRows = props.projectRows ?? [current];

  // Retour depuis la conversation du projet : ganttFocus=<cle> révèle l'élément du diagramme.
  const [ganttFocus,setGanttFocus]=useState<GanttFocusRequest|null>(null);
  const ganttFocusSequence=useRef(0);
  const openDiagram=useCallback((cle:string,trigger?:HTMLElement)=>{
    if(!cle)return;
    if(routeTab!=='planification'&&followProjectLink('planification',undefined,trigger)===false)return;
    // La navigation reconstruit l'URL : poser la clé ensuite, avant le rendu du diagramme.
    const url=new URL(window.location.href);
    url.searchParams.set('tache',cle);
    window.history.replaceState(window.history.state,'',url.pathname+url.search+url.hash);
    setGanttFocus({cle,requestId:++ganttFocusSequence.current});
  },[routeTab,setTab]);
  useLayoutEffect(()=>{
    const cle=readGanttFocus(window.location.search);
    if(!cle)return;
    setGanttFocus({cle,requestId:++ganttFocusSequence.current});
    setTab('planification',undefined,true);
    const url=new URL(window.location.href);
    url.searchParams.delete(GANTT_FOCUS_PARAM);
    url.searchParams.set('tache',cle);
    window.history.replaceState(window.history.state,'',url.pathname+url.search+url.hash);
    // La demande vient de l'URL du diagramme ; elle n'est traitée qu'au montage.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[]);

  const diagrammeActif = routeTab === 'planification';
  return (
    <div className={`mp-detail${diagrammeActif ? " mp-detail--gantt" : ""}`}>
      <div className="mp-breadcrumb compact">
        <button type="button" className="kiara-project-back" onClick={props.back}>← Tous les projets</button>
        <div className="kiara-project-title">
          <h1 ref={heading} tabIndex={-1}>{current.title}</h1>
          <p>{current.code}{current.client_name && ` · ${current.client_name}`}
            <span className={current.status === "active" ? "kiara-project-active" : ""}>{current.status === "active" ? "En cours" : "Archivé"}</span>
          </p>
        </div>
        <div className="kiara-project-heading-actions">
        {props.projectActions}
        {props.projectSearch}
        <details className="project-options discrete-icon-menu icon-menu-details" onClick={event=>{if((event.target as HTMLElement).closest('button'))event.currentTarget.open=false;}}><summary className="discrete-icon-summary icon-menu-summary" aria-label="Options du projet" title="Options du projet"><Icon name="more" size={16} /><span className="sr-only">Options du projet</span></summary><div className="project-options-menu icon-menu-popover">
        <button
          className="button secondary sm"
          title="Exporter le projet en JSON (sauvegarde manuelle)"
          disabled={projectExport === "pending"}
          onClick={saveProject}
        >
          Sauvegarder le projet
        </button>
        <button className="button secondary sm" onClick={() => props.setEditing(!props.editing)} title="Modifier le projet">
          Modifier le projet
        </button>
        <button type="button" className="button secondary sm" onClick={()=>{
          if(routeTab!=='pilotage'&&setTab('pilotage')===false)return;
          setFollowupOptions(value=>value+1);
        }}>Réglages du suivi Kiara</button>
        </div></details>
        </div>
      </div>

      {projectExport === "failed" && (
        <div className="state-panel error">
          <p role="alert">La sauvegarde du projet a échoué.</p>
          <button type="button" className="button secondary" onClick={saveProject}>
            Réessayer la sauvegarde
          </button>
        </div>
      )}

      {props.editing && (
        <EditProject current={current} detail={detail} refresh={props.refresh} close={() => props.setEditing(false)} />
      )}

      <div className="kiara-project-navigation">
        <ProjectTabs active={routeTab} planningView={lastPlanningView.current} onSelect={next => {
          if (next === routeTab) return true;
          if (setTab(next,visitedTargets.current[next]) === false) return false;
          setBackLink(undefined);
          return true;
        }}/>
      </div>

      {backLink?.destination === routeTab && <div className="project-context-navigation">
        <button type="button" className="button secondary sm project-context-return" onClick={()=>{
          if (setTab(backLink.source.tab,backLink.source.itemId) === false) return;
          returning.current = backLink;
          setBackLink(backLink.previous);
        }}>← Retour · {projectTabLabels[backLink.source.tab]}</button>
      </div>}

      {(tab === "pilotage" || visitedTabs.has("pilotage")) && <div hidden={tab !== "pilotage"}>
        <div hidden={identity} className="kiara-project-cockpit"><ProjectCockpit projectId={current.id} active={activeView('pilotage')} revision={detail?.planning_revision} onSaved={props.refresh} followupOptions={followupOptions}
          onOpenDeliverable={openGateDeliverable}
          responsibleName={responsibleName} onOpenIdentity={openIdentity} onOpenMilestones={(id?:string,trigger?:HTMLElement)=>followProjectLink('jalons',id,trigger)}
          onOpenMeeting={(id:string,trigger?:HTMLElement)=>followProjectLink('reunions',id,trigger)} onOpenTask={(id:string,trigger?:HTMLElement)=>followProjectLink('taches',id,trigger)}
          onOpenDiagram={openDiagram} conversationHref={projectConversationHref(current.id)}
          onOpenPlanning={()=>setTab('jalons')} onOpenDateProposal={(id,trigger)=>followProjectLink('jalons',`proposition:${id}`,trigger)}
          onOpenCdc={()=>{if(setTab('cdc')===false)return;props.setCdcTab('revue');}}/></div>
        {(identity||identityVisited)&&<div hidden={!identity}><ProjectIdentityPanel projectId={current.id} onSaved={props.refresh}/></div>}
      </div>}

      {(tab === "documents" || visitedTabs.has("documents")) && <div hidden={tab !== "documents"}>{current && (
        <ProjectDocumentViews projectId={current.id} active={projectActive && tab==='documents'} view={documentView} onSaved={props.refresh} focus={deliverableFocus}
          onFocusHandled={consumeDeliverableFocus} onDeliverableChange={id=>changeTarget('livrables',id)} canEditLinks={canEditProject}/>
      )}</div>}

      {(tab === 'planification' || visitedTabs.has('planification')) && <div hidden={tab !== 'planification'}>
        {openedView('taches') && <div hidden={routeTab !== 'taches'}><PlanningTasksPanel projectId={current.id} active={activeView('taches')} onSaved={props.refresh}
          initialItemId={target('taches')} onItemChange={id=>changeTarget('taches',id)}/></div>}
        {openedView('charge') && <div hidden={routeTab !== 'charge'}><PlanningTab projectId={current.id} active={activeView('charge')}
          onOpen={(kind,id,trigger)=>followProjectLink(kind==='milestone'?'jalons':'taches',id,trigger)}/></div>}
        {openedView('jalons') && <div hidden={routeTab !== 'jalons'}><PlanningMilestonesPanel projectId={current.id} onSaved={props.refresh} active={activeView('jalons')}
          initialItemId={target('jalons')} onItemChange={id=>changeTarget('jalons',id)} onOpenDeliverable={openGateDeliverable}/></div>}
        {openedView('planification') && <div hidden={routeTab !== 'planification'}>
          <WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement du diagramme"/>}>
            <GanttWorkspace key={current.id} projectId={current.id} nomProjet={current.title} active={activeView('planification')} revision={detail?.planning_revision} onSaved={props.refresh}
              focusElement={ganttFocus??undefined}
              onOpenBaselines={()=>setTab('ecarts')} onOpenHistory={()=>setTab('historique')} onOpenMilestone={id=>followProjectLink('jalons',id)}/>
          </Suspense></WorkspaceViewBoundary>
        </div>}
        {openedView('ecarts') && <div hidden={routeTab !== 'ecarts'}><PlanningBaselinesPanel projectId={current.id} onSaved={props.refresh} active={activeView('ecarts')}/></div>}
        {openedView('historique') && <div hidden={routeTab !== 'historique'}><PlanningHistoryPanel projectId={current.id} active={activeView('historique')}/></div>}
        {openedView('modeles') && <div hidden={routeTab !== 'modeles'}><PlanningTemplatesPanel projectId={current.id} onSaved={props.refresh} active={activeView('modeles')}/></div>}
      </div>}

      {(tab === "cdc" || visitedTabs.has("cdc")) && <div hidden={tab !== "cdc"}>{(
        <div className="cdc-matrix">
          <div className="mp-subtabs">
            {(
              [
                ["sources", `Documents client ${sources.length}`],
                ["revue", `À vérifier ${review ? `${review.reviewed}/${review.total}` : items.length}`],
                ["synthese", `Exigences ${items.length}`],
                ["controles", `Points à traiter ${pointsATraiter.length}`],
                ["transfert", "Transfert BE"],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={props.cdcTab === id ? "active" : ""}
                onClick={() => props.setCdcTab(id)}
              >
                {label}
              </button>
            ))}
            <span className="mp-spacer" />
            <button className="button primary" onClick={() => props.setCdcTab("transfert")}>
              Générer le transfert BE
            </button>
          </div>

          <div hidden={props.cdcTab !== "sources"}>{(
            <div>
              <div className="mp-doc-head">
                <span>{sources.length} document(s)</span>
                <span className="mp-spacer" />
                <CdcSourceUpload projectId={current.id} sources={sources} onRefresh={props.refresh} />
              </div>
              <table className="data-table compact">
                <thead><tr><th>RÉF.</th><th>DOCUMENT</th><th>RÉVISION</th><th>ÉTAT</th><th>PAGES</th><th>TAILLE</th><th></th></tr></thead>
                <tbody>
                  {sources.map((s) => (
                    <tr key={s.id}>
                      <td>{s.ref}</td>
                      <td><b>{s.filename}</b></td>
                      <td>{s.revision}</td>
                      <td><Badge value={cdcStatusLabel(s.status)} tone={s.status === "PRÊTE" ? "info" : "warning"} /></td>
                      <td>{s.pages}</td>
                      <td>{s.size}</td>
                      <td>
                        <button
                          className="button primary"
                          disabled={s.analyzable === false || props.analyzing}
                          title={
                            s.analyzable === false
                              ? s.hint || "Ré-importe le CDC"
                              : "Extraire fonctions et contraintes (IA)"
                          }
                          onClick={() => props.analyze(s.id)}
                        >
                          {props.analyzing ? "Analyse…" : "Analyser"}
                        </button>
                        {s.hint && <div><small>{s.hint}</small></div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <CdcJobsPanel jobs={props.jobs} error={props.jobsError} onCancel={props.cancelJob} onRetry={props.retryJob} />
              {props.aiStatus && !props.aiStatus.reachable && (
                <p><small>Aucun serveur IA joignable ({props.aiStatus.detail}) — configure l'IA dans Réglages.</small></p>
              )}
            </div>
          )}</div>

          <div hidden={props.cdcTab !== "revue"}>{(
            <WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement de la revue CDC"/>}>
            <CdcReviewPanel
              projectId={current.id}
              items={items}
              review={review}
              reviewKind={reviewKind}
              setReviewKind={setReviewKind}
              reviewStatus={reviewStatus}
              setReviewStatus={setReviewStatus}
              reviewQuery={reviewQuery}
              setReviewQuery={setReviewQuery}
              selected={selected}
              setSelected={setSelected}
              refresh={props.refresh}
              reloadReview={loadReview}
            />
            </Suspense></WorkspaceViewBoundary>
          )}</div>

          <div hidden={props.cdcTab !== "synthese"}>{(
            <div>
              <div className="inline-form">
                <div className="xp-select" aria-label="Type d'élément">
                  {KINDS.map((k) => (
                    <button key={k} type="button" aria-selected={k === kind} className={k === kind ? "selected" : ""} onClick={() => setKind(k)}>
                      {kindLabel(k)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="inline-form">
                <label className="ux-field">Titre de l’exigence<input className="input" placeholder="Titre" value={itemTitle} onChange={(e) => setItemTitle(e.target.value)} style={{ width: 200 }} /></label>
                <label className="ux-field">Citation du CDC<input className="input" placeholder="Citation exacte du CDC" value={quote} onChange={(e) => setQuote(e.target.value)} style={{ width: 280 }} /></label>
                <label className="ux-field">Page<input className="input" type="number" aria-label="Page du CDC" min={1} value={page} onChange={(e) => setPage(parseInt(e.target.value || "1"))} style={{ width: 70 }} /></label>
                <button
                  className="button primary"
                  onClick={async () => {
                    if (!itemTitle.trim() || !quote.trim()) {
                      alert("Titre + citation exacte requis (règle XPilot)");
                      return;
                    }
                    try {
                      await api.addCdcItem(current.id, { kind, title: itemTitle.trim(), source_quote: quote.trim(), physical_page: page });
                      setItemTitle("");
                      setQuote("");
                      props.refresh();
                    } catch (err: any) {
                      alert(String(err.message || err));
                    }
                  }}
                >
                  + Élément
                </button>
              </div>
              <table className="data-table compact">
                <thead><tr><th>Type</th><th>Titre</th><th>Citation</th><th>Page</th></tr></thead>
                <tbody>
                  {items.map((i) => (
                    <tr key={i.id}>
                      <td><Badge value={i.kind} tone={i.kind === "constraint" ? "warning" : i.kind === "function" ? "info" : "neutral"} /></td>
                      <td>{i.title}</td><td>{i.source_quote}</td><td>{i.physical_page}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}</div>

          <div hidden={props.cdcTab !== "controles"}><CdcActionList items={pointsATraiter} onOpen={item=>{setReviewKind('all');setReviewStatus('all');setReviewQuery(item.id);props.setCdcTab('revue');}}/></div>

          <div hidden={props.cdcTab !== "transfert"}><TransferPanel key={current.id} projectId={current.id} /></div>

        </div>
      )}</div>}

      {(tab === 'echanges' || visitedTabs.has('echanges')) && <div hidden={tab !== 'echanges'}>
        {openedView('reunions') && <div hidden={routeTab !== 'reunions'}>
          <WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des réunions"/>}>
            <ProjectMeetings rows={projectRows} onOpenProject={openProject} active={activeView('reunions')} embedded initialProjectId={current.id}
              initialItemId={target('reunions')} onItemChange={id=>changeTarget('reunions',id)}
              meetingControls={canEditProject && <ProjectManualMinutesForm projectId={current.id} onCreated={id=>{void props.refresh();setTab('reunions',id,true);}}/>}
              renderManualActions={(meeting,onChanged)=><ProjectManualMinutesActions key={meeting.id} projectId={current.id} meeting={meeting} canEdit={canEditProject}
                onChanged={()=>{void props.refresh();onChanged();}} onOpenTask={id=>followProjectLink('taches',id)}/>}/>
          </Suspense></WorkspaceViewBoundary>
        </div>}
        {openedView('reviews') && <div hidden={routeTab !== 'reviews'}><ProjectReviewsPanel projectId={current.id} active={activeView('reviews')} onSaved={props.refresh}
          onOpenAudio={()=>setTab('audio')} onOpenDocument={(id,title)=>openGateDeliverable({deliverableId:id,checkId:'',milestoneId:'',milestoneTitle:`Revue · ${title}`,version:null,origin:'review'})}/></div>}
        {openedView('audio') && <div hidden={routeTab !== 'audio'}><MeetingAudioPanel projectId={current.id} onPublished={props.refresh} viewActive={activeView('audio')}
          initialRecordingId={target('audio')}/></div>}
        {openedView('notes') && <div hidden={routeTab !== 'notes'}>
          {props.onOpenNotes && <button type="button" className="button secondary sm" onClick={()=>props.onOpenNotes?.(target('notes') ?? noteId)}>Ouvrir dans Notes</button>}
          <WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des notes"/>}>
            <ProjectNotesPanel projectId={current.id} active={activeView('notes')} initialNote={target('notes')} onSelected={note=>{
              setNoteId(note?.id);setTab('notes',note?.id,true);
            }}/>
          </Suspense></WorkspaceViewBoundary>
        </div>}
        {openedView('mails') && <div hidden={routeTab !== 'mails'}><ProjectMailPanel projectId={current.brain_project_id} active={activeView('mails')}
          itemId={target('mails')} onSelect={id=>changeTarget('mails',id)}/></div>}
      </div>}

      {(financial || financeVisited) && <div hidden={!financial}>
        <ProjectXprojiReference projectId={current.id} active={projectActive && financial} onSaved={() => {
          setFinanceRevision(previous => previous + 1);
          void props.refresh();
        }}/>
        <XprojiFinancePanel key={financeRevision} projectId={current.id} active={projectActive && financial}/>
      </div>}

      {(tab === "atelier" || visitedTabs.has("atelier")) && <div hidden={tab !== "atelier"}>{current && (
        <div>
          <div hidden={shopTab !== "purchases"}><XprojiPurchases projectId={current.id} active={workshopActive && shopTab === "purchases"}
            fallback={<PurchasesPanel projectId={current.id} active={workshopActive && shopTab === "purchases"}/>}/></div>
          <div hidden={shopTab !== "time"}><XprojiTime projectId={current.id} active={workshopActive && shopTab === "time"}
            onSaved={props.refresh} fallback={<TrackingPanel projectId={current.id} active={workshopActive && shopTab === "time"}/>}/></div>
          <div hidden={shopTab !== "sales"}><XprojiSalesPanel projectId={current.id} active={workshopActive && shopTab === "sales"}/></div>
          <div hidden={shopTab !== "bom"}><BomPanel key={current.id} projectId={current.id} /></div>
        </div>
      )}</div>}

      {(tab === "connaissance" || visitedTabs.has("connaissance")) && <div hidden={tab !== "connaissance"}>{current && (
        <BrainPanel key={current.id} projectId={current.id} />
      )}</div>}

    </div>
  );
}

function EditProject(props: { current: PortfolioRow; detail: ProjectDetail | null; refresh: () => void; close: () => void }) {
  const [code, setCode] = useState(props.current.code);
  const [title, setTitle] = useState(props.current.title);
  const [remaining, setRemaining] = useState(props.detail?.remaining_hours == null ? "" : String(props.detail.remaining_hours));
  return (
    <div className="card mp-create">
      <input className="input" aria-label="Code" value={code} onChange={(e) => setCode(e.target.value)} style={{ width: 200 }} />
      <input className="input" aria-label="Titre" value={title} onChange={(e) => setTitle(e.target.value)} style={{ width: 280 }} />
      <label>Reste à faire réestimé (h)<input className="input" aria-label="Reste à faire réestimé" type="number" min={0} step="0.1" value={remaining} onChange={e => setRemaining(e.target.value)} placeholder="Solde calculé" /></label>
      <button
        className="button primary"
        onClick={async () => {
          await api.patchProject(props.current.id, { code, title, remaining_hours: remaining === "" ? null : Number(remaining) });
          props.close();
          props.refresh();
        }}
      >
        Enregistrer
      </button>
    </div>
  );
}

type TriageEntry = {
  proposal_id: string;
  source_id: string;
  sender: string;
  subject: string;
  received_at: string | null;
  excerpt: string;
  target_project_id: string | null;
  target_code: string | null;
  target_name: string | null;
  confidence: number;
  reason: string;
};

export function MailApp({rows, active = true, reloadProjects}: MailPanelProps = {}) {
  const [queueOffset, setQueueOffset] = useState(0);
  const [queueHasNext, setQueueHasNext] = useState(false);
  const [queueTotal, setQueueTotal] = useState(0);
  const [sort, setSort] = useState("newest");
  const loadGeneration = useRef(0);
  const [stats, setStats] = useState<{ pending_sources: number; queued: number;
    divers_project_id: string; divers_count: number } | null>(null);
  const [queue, setQueue] = useState<TriageEntry[]>([]);
  const [projects, setProjects] = useState<{ id: string; code: string; name: string }[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [portfolioNotice,setPortfolioNotice]=useState("");
  const [mailAccess,setMailAccess]=useState<{scoped:boolean;readOnly:boolean}>({scoped:false,readOnly:false});
  const [mailAccessReady,setMailAccessReady]=useState(false);
  const [msg, setMsg] = useState("");
  const [triaging, setTriaging] = useState(false);
  const [triageProgress, setTriageProgress] = useState<TriageProgress | null>(null);
  const [busy, setBusy] = useState("");
  const [query, setQuery] = useState("");
  const searchQuery = useDebouncedValue(query);
  const [portfolio, setPortfolio] = useState<PortfolioRow[]>([]);
  const [thumbLinks, setThumbLinks] = useState<Record<string, { brainId: string | null; brainCode: string | null; linked: boolean }>>({});
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [dragOver, setDragOver] = useState<string | null>(null);
  const [dropping, setDropping] = useState(false);
  const [autoInfo, setAutoInfo] = useState("");
  const classificationLock = useRef(false);
  const decidedSources = useRef(new Set<string>());
  const hasLoaded = useRef(false);
  const load = useCallback(async () => {
    if (!active || document.hidden) return;
    const generation = ++loadGeneration.current;
    try {
      setError("");setPortfolioNotice("");
      const session=await api.session();
      if (generation !== loadGeneration.current) return;
      const scoped=Array.isArray(session.operator.project_ids);
      const readOnly=session.operator.role==='reader';
      const [st, q, pr, pf, au] = await Promise.all([
        scoped?Promise.resolve(null):api.brainTriageStats(), scoped&&readOnly?Promise.resolve({rows:[],total:0,has_next:false,offset:0,limit:200}):api.pendingMailPage(queueOffset, searchQuery, sort), api.brainProjects(),
        api.portfolio().catch((cause:unknown)=>{if(generation===loadGeneration.current)setPortfolioNotice(`Actualisation impossible pour le portefeuille : ${cause instanceof Error?cause.message:'Réessayez ultérieurement'}. Les mails restent disponibles avec les projets déjà connus.`);return rows||[];}), scoped?Promise.resolve(null):api.brainAutoStatus().catch(() => null),
      ]);
      if (generation !== loadGeneration.current) return;
      setMailAccess({scoped,readOnly});
      setMailAccessReady(true);
      if (!q.rows.length && queueOffset > 0) {
        setQueueOffset(q.total ? Math.floor((q.total-1)/200)*200 : 0);
        return;
      }
      setStats(st);
      const visible = q.rows.filter(entry=>!decidedSources.current.has(entry.source_id));
      setQueue(visible); setQueueHasNext(q.has_next); setQueueTotal(Math.max(0,q.total-(q.rows.length-visible.length)));
      setProjects(pr);
      setPortfolio(pf);
      if (au) {
        const when = au.last_run_at ? ` — dernier passage ${String(au.last_run_at).slice(0, 16).replace("T", " ")}` : " — pas encore passé";
        const what = au.last_result
          ? ` (${au.last_result.triage?.triaged ?? 0} classé(s))` : "";
        setAutoInfo(au.source==="thunderbird"?"Source Thunderbird · synchronisation via la liaison locale.":au.enabled
          ? `Scan auto toutes les ${au.interval_minutes} min : actif${when}${what}.`
          : "Scan auto coupé (Réglages → E-mails).");
      }
      // Résout chaque projet ouvert vers son projet Brain (lien ou même code).
      const byCode: Record<string, string[]> = {};
      for (const b of pr as { id: string; code: string }[]) {
        const code=(b.code || "").trim().toUpperCase();
        (byCode[code] ||= []).push(b.id);
      }
      const entries = (pf as PortfolioRow[]).map(r => {
        const matches = r.code.trim() ? byCode[r.code.trim().toUpperCase()] || [] : [];
        const match = matches.length===1 ? matches[0] : undefined;
        return [r.id, {brainId: r.brain_project_id || match || null,
          brainCode: r.brain_code || (match ? r.code : null), linked: !!r.brain_project_id}];
      });
      setThumbLinks(Object.fromEntries(entries));
      hasLoaded.current = true;
    } catch (e: any) {
      if (generation === loadGeneration.current) setError(String(e.message || e));
    } finally {
      if (generation === loadGeneration.current) setLoading(false);
    }
  }, [queueOffset, searchQuery, sort, rows, active]);
  useEffect(() => {
    if (!active) return;
    const visibility = () => {
      if (document.hidden) loadGeneration.current++;
      else void load();
    };
    document.addEventListener('visibilitychange', visibility);
    if (!document.hidden) void load();
    return () => {document.removeEventListener('visibilitychange', visibility);loadGeneration.current++;};
  }, [load, active]);

  const resolveTarget = async (target: string) => {
    const miniId = target.startsWith("erp:") ? target.slice(4)
      : portfolio.find(p=>thumbLinks[p.id]?.brainId===target && !thumbLinks[p.id].linked)?.id;
    if (!miniId) return target;
    const link = await api.ensureBrainLink(miniId);
    if (!link.brain_project_id) throw new Error("Le projet cible n’a pas pu être relié.");
    setThumbLinks(previous=>({...previous,[miniId]:{brainId:link.brain_project_id!,brainCode:link.brain_code || null,linked:true}}));
    setPortfolio(previous=>previous.map(project=>project.id===miniId?{...project,brain_project_id:link.brain_project_id!,brain_code:link.brain_code || null}:project));
    return link.brain_project_id;
  };
  const createMailProject = async (code:string,title:string) => {
    const created = await api.createProject(code,title) as {id:string;code:string;title:string;status:string};
    loadGeneration.current++;
    setPortfolio(previous=>[{...created,brain_project_id:null,brain_code:null,client_name:"",raf:0,avancement:0} as PortfolioRow,...previous.filter(p=>p.id!==created.id)]);
    await load();
    if(reloadProjects)await reloadProjects().catch(error=>setError(String(error.message || error)));
    return `erp:${created.id}`;
  };
  const removeDecided = (entries: TriageEntry[]) => {
    const ids = new Set(entries.map(entry=>entry.source_id));
    const newlyDecided = [...ids].filter(id=>!decidedSources.current.has(id));
    newlyDecided.forEach(id=>decidedSources.current.add(id));
    loadGeneration.current++;
    setQueue(previous=>previous.filter(entry=>!ids.has(entry.source_id)));
    setQueueTotal(previous=>Math.max(0,previous-newlyDecided.length));
    setStats(previous=>previous ? {...previous,pending_sources:Math.max(0,previous.pending_sources-newlyDecided.length),queued:Math.max(0,previous.queued-newlyDecided.length)} : previous);
    setSelected(previous=>new Set([...previous].filter(id=>!entries.some(entry=>entry.proposal_id===id))));
  };

  const durableTriage = useDurableMailTriage({enabled:mailAccessReady&&!mailAccess.scoped&&!mailAccess.readOnly,active,onProgress: setTriageProgress,
    onRunning: setTriaging, onMessage: setMsg, onSettled: load});
  const runTriage = async (force: boolean) => {
    if (force && !window.confirm(
      "Ré-analyser TOUS les mails à classer, y compris ceux ayant déjà une proposition ? Les propositions de classement en attente seront remplacées.")) return;
    await durableTriage.start(force);
  };

  const decide = async (entry: TriageEntry, projectId: string | null) => {
    if(classificationLock.current) return;
    classificationLock.current = true;
    setBusy(entry.proposal_id);
    try {
      if (projectId) {
        await api.brainTriageAssign(entry.proposal_id, await resolveTarget(projectId));
      } else {
        await api.brainTriageAccept(entry.proposal_id);
      }
      removeDecided([entry]);
      setMsg("1 mail classé.");
    } catch (e: any) {
      setMsg(String(e.message || e));
    } finally {
      classificationLock.current = false;
      setBusy("");
      void load();
    }
  };

  const reject = async (entry: TriageEntry) => {
    await api.brainTriageReject(entry.proposal_id);
    removeDecided([entry]);
  };

  const filtered = queue;

  const toggleSelect = (proposalId: string) => {
    setSelected((s) => {
      const n = new Set(s);
      if (n.has(proposalId)) n.delete(proposalId);
      else n.add(proposalId);
      return n;
    });
  };
  const selectAllFiltered = () => {
    setSelected((s) => {
      const all = filtered.every((e) => s.has(e.proposal_id));
      if (all) return new Set();
      return new Set(filtered.map((e) => e.proposal_id));
    });
  };

  const lastDrag = useRef<string[]>([]);

  const onDragStart = (e: React.DragEvent, entry: TriageEntry) => {
    // Glisser une ligne non cochée = ne déplacer qu'elle (comportement standard).
    const ids = selected.has(entry.proposal_id) && selected.size > 0
      ? Array.from(selected)
      : [entry.proposal_id];
    if (!selected.has(entry.proposal_id)) setSelected(new Set(ids));
    lastDrag.current = ids;
    try {
      e.dataTransfer.setData("application/x-triage-mails", JSON.stringify(ids));
    } catch {
      /* certains navigateurs restreignent setData : lastDrag prend le relais */
    }
    e.dataTransfer.effectAllowed = "move";
  };

  const onDropOnProject = (e: React.DragEvent, miniId: string | "DIVERS", brainId: string | null) => {
    e.preventDefault();
    let ids: string[] = [];
    try {
      const raw = e.dataTransfer.getData("application/x-triage-mails");
      if (raw) ids = JSON.parse(raw);
    } catch {
      /* repli ci-dessous */
    }
    if (!ids.length) ids = lastDrag.current;
    void dropOnProject(miniId, brainId, ids);
  };

  const dropOnProject = async (miniId: string | "DIVERS", brainId: string | null, ids: string[]) => {
    if (!ids.length || classificationLock.current) return;
    classificationLock.current = true;
    setDropping(true);
    setDragOver(null);
    try {
      const brainOnly = !!brainId && projects.some(project=>project.id===brainId)
        && !portfolio.some(project=>project.id===miniId);
      const targetBrainId = miniId === "DIVERS" ? brainId
        : await resolveTarget(brainId && (thumbLinks[miniId]?.linked || brainOnly) ? brainId : `erp:${miniId}`);
      if (!targetBrainId) {
        setMsg("Projet non relié au Brain : relie-le d'abord dans Connaissance.");
        return;
      }
      let ok = 0;
      const errs: string[] = [];
      const entries = queue.filter(entry=>ids.includes(entry.proposal_id));
      const completed = new Set<string>();
      for (let i = 0; i < ids.length; i++) {
        setMsg(`Classement ${i + 1}/${ids.length}…`);
        try {
          const entry = entries.find(entry=>entry.proposal_id===ids[i]);
          if (!entry || completed.has(entry.source_id)) continue;
          await api.brainTriageAssign(ids[i], targetBrainId);
          completed.add(entry.source_id);
          removeDecided(entries.filter(row=>row.source_id===entry.source_id));
          ok++;
        } catch (err: any) {
          errs.push(String(err.message || err));
        }
      }
      setMsg(errs.length
        ? `${ok}/${ids.length} classé(s). Erreurs : ${errs[0]}`
        : `${ok} mail(s) classé(s).`);
    } catch (e: any) {
      setMsg(String(e.message || e));
    } finally {
      classificationLock.current = false;
      setDropping(false);
      lastDrag.current = [];
      void load();
    }
  };

  if (loading) return <LoadingState label="Chargement du tri des mails" />;
  if (error && !hasLoaded.current) return <ErrorState message={error} retry={load} />;

  return (
    <>{portfolioNotice&&<p role="status" className="workspace-notice">{portfolioNotice}</p>}<WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des mails"/>}><MailWorkspace key={`${mailAccess.scoped}-${mailAccess.readOnly}`} active={active} scoped={mailAccess.scoped} readOnly={mailAccess.readOnly} queue={queue} projects={mailAccess.scoped ? projects : mailProjects(portfolio,projects)} portfolio={mailAccess.scoped ? portfolio.filter(project=>thumbLinks[project.id]?.linked) : portfolio} links={thumbLinks} stats={stats}
      query={query} onQuery={value => {setQuery(value); setQueueOffset(0); setSelected(new Set());}}
      sort={sort} onSort={value => {setSort(value); setQueueOffset(0); setSelected(new Set());}} queueTotal={queueTotal} selected={selected} onToggle={toggleSelect}
      onSelectAll={selectAllFiltered} onClearSelected={() => setSelected(new Set())}
      offset={queueOffset} onPage={setQueueOffset} pageHasNext={queueHasNext}
      onReload={load} onRunTriage={(force) => { void runTriage(force); }}
      onCancelTriage={() => { void durableTriage.cancel(); }} triaging={triaging} triageProgress={triageProgress} busy={busy}
      dropping={dropping} autoInfo={autoInfo} message={[msg,error && `Actualisation impossible : ${error}`].filter(Boolean).join(" ")} onDecide={decide} onReject={reject}
      onResolveTarget={resolveTarget}
      onCreateProject={mailAccess.scoped ? undefined : createMailProject}
      onDragStart={onDragStart} onDrop={onDropOnProject} dragOver={dragOver} onDragOver={setDragOver} /></Suspense></WorkspaceViewBoundary></>
  );
}

function BrainPanel({ projectId }: { projectId: string }) {
  const [proof,setProof]=useState<WorkspaceCitation|null>(null);
  const [link, setLink] = useState<BrainLinkState | null>(null);
  const [knowledge, setKnowledge] = useState<BrainKnowledge[]>([]);
  const [demotedKnowledge,setDemotedKnowledge]=useState(false);
  const knowledgeExceptions = useRef<HTMLDetailsElement>(null);
  const [knowledgeOffset,setKnowledgeOffset]=useState(0);
  const [changingKnowledge,setChangingKnowledge]=useState('');
  const [actions, setActions] = useState<BrainAction[]>([]);
  const [risks, setRisks] = useState<BrainAction[]>([]);
  const [status, setStatus] = useState<{ reachable: boolean; url: string; detail?: string } | null>(null);
  const [overview, setOverview] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pick, setPick] = useState("");
  const [scanMsg, setScanMsg] = useState("");

  // Connaissance canonique, utilisable par défaut et déclassable dans le projet.
  const load = async () => {
    try {
      setLoading(true);
      setError("");
      const [st, lk, ov] = await Promise.all([
        api.brainStatus(), api.brainLink(projectId), api.brainOverview(),
      ]);
      setStatus(st);
      setLink(lk);
      setOverview(ov);
      if (lk.linked) {
        const [k, a, r] = await Promise.all([
          api.brainKnowledge(projectId,demotedKnowledge?'invalidated':'validated',knowledgeOffset,50),
          api.brainActions(projectId),
          api.brainRisks(projectId),
        ]);
        setKnowledge(k);
        setActions(a);
        setRisks(r);
        setPick(lk.brain_project_id || "");
      } else if (lk.suggested) {
        setPick(lk.suggested.id);
      }
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => {
    load();
  }, [projectId,demotedKnowledge,knowledgeOffset]);

  const save = async () => {
    if (!pick) return;
    try {
      setError("");
      await api.saveBrainLink(projectId, pick);
      await load();
    } catch (e: any) {
      setError(String(e.message || e));
    }
  };

  const unlink = async () => {
    try {
      setError("");
      await api.unlinkBrain(projectId);
      await load();
    } catch (e: any) {
      setError(String(e.message || e));
    }
  };

  const scan = async () => {
    try {
      setScanMsg("Scan en cours…");
      const r: any = link?.linked ? await api.brainScan(projectId) : await api.brainScanGlobal();
      setScanMsg(`Scan : ${r.scanned} mail(s), ${r.imported} importé(s), ${r.duplicates} doublon(s).`);
      await load();
    } catch (e: any) {
      setScanMsg(String(e.message || e));
    }
  };

  function selectKnowledgeHistory(show: boolean) {
    setLoading(true);
    setDemotedKnowledge(show);
    setKnowledgeOffset(0);
    if (!show && knowledgeExceptions.current) {
      knowledgeExceptions.current.open = false;
      knowledgeExceptions.current.querySelector("summary")?.focus();
    }
  }

  if (loading && (!link || !status?.reachable)) return <LoadingState label="Chargement des informations du projet" />;
  if (error) return <ErrorState message={error} retry={load} />;
  if (!status?.reachable)
    return (
      <div className="state-panel error">
        <div>
          <strong role="alert">Les informations du projet sont temporairement indisponibles.</strong>
          {status?.detail && <details><summary>Détails de connexion</summary><p>{status.detail}</p></details>}
        </div>
        <button type="button" className="button secondary" onClick={()=>void load()}>Réessayer</button>
      </div>
    );

  const brainUi = `${status.url}/ui`;
  return (
    <div>
      {overview && (
        <details className="card mp-create"><summary>Import des mails et état de l’analyse</summary>
          <p>
            <strong>Analyse des informations</strong> — IA {overview.ai.provider}/{overview.ai.model}{" "}
            ({overview.ai.enabled ? "activée" : "coupée"}) · dossier{" "}
            <small>{overview.mail.folder}</small> ({overview.mail.eml_count ?? "?"} mails) ·{" "}
            {overview.pending_count} en attente projet, {overview.proposals_count} information(s) à examiner.
          </p>
          <button className="button" onClick={scan}>Scanner les mails</button>{" "}
          <a href={brainUi} target="_blank" rel="noreferrer">Examiner les exceptions</a>{" "}
          <small>Configuration disponible dans Réglages.</small>
          {scanMsg && <p><small>{scanMsg}</small></p>}
        </details>
      )}
      {!link?.linked ? (
        <div className="card mp-create">
          <p>
            <strong>Associer les informations à ce projet.</strong>
            {link?.suggested
              ? ` Suggestion par code : ${link.suggested.code} — ${link.suggested.name}.`
              : " Choisissez le projet correspondant."}
          </p>
          <select className="input" aria-label="Projet correspondant" value={pick} onChange={(e) => setPick(e.target.value)}>
            <option value="">— Choisir —</option>
            {(link?.brain_projects || []).map((b) => (
              <option key={b.id} value={b.id}>{b.code} — {b.name}</option>
            ))}
          </select>{" "}
          <button className="button primary" onClick={save} disabled={!pick}>Relier</button>
          {link?.brain_error && <p><small>{link.brain_error}</small></p>}
        </div>
      ) : (
        <div>
          <details><summary>Association du projet et état de l’analyse</summary><p>
            Associé à <b>{link.brain_code}</b> · {link.memory?.truth_items ?? link.memory?.truth_projections ?? "?"} information(s) retenue(s),{" "}
            {link.memory?.evidence_projections ?? "?"} justificatif(s).{" "}
            <button className="button" onClick={unlink}>Dissocier</button>
          </p>
          {link.memory && <p><small>Moteur : {link.memory.health?.engine} — {link.memory.health?.status} ·
            {link.memory.pending || 0} en attente, {link.memory.failed || 0} en échec, {link.memory.obsolete || 0} à purger.</small>{" "}
            <MemoryRetryButton key={projectId} projectId={projectId} onComplete={async () => setLink(await api.brainLink(projectId))} />
          </p>}</details>
          {link.memory_error && <p role="alert">Analyse des informations : {link.memory_error}</p>}
          <h4>{demotedKnowledge ? "Informations écartées" : "Informations du projet"}{!loading && knowledge.length > 0 && ` (${knowledgeOffset+1}–${knowledgeOffset+knowledge.length})`}</h4>
          <details ref={knowledgeExceptions}><summary>Exceptions et historique</summary>
            <button type="button" className="button secondary sm" aria-pressed={demotedKnowledge} disabled={loading||!!changingKnowledge}
              onClick={()=>{if(!demotedKnowledge)selectKnowledgeHistory(true);}}>Informations écartées</button>
          </details>
          {demotedKnowledge && <button type="button" className="button secondary sm" disabled={loading||!!changingKnowledge} onClick={()=>selectKnowledgeHistory(false)}>Retour aux informations</button>}
          {loading ? <LoadingState label="Chargement des informations du projet" /> : knowledge.length === 0 ? (
            <EmptyState title={demotedKnowledge ? "Aucune information écartée" : "Aucune information dans ce projet"}
              detail={demotedKnowledge ? "Les informations écartées restent consultables ici." : "Les sources liées au projet alimentent cette liste."} />
          ) : (
            <table className="data-table compact">
              <thead><tr><th>Type</th><th>Sujet</th><th>Valeur</th><th>Action</th></tr></thead>
              <tbody>
                {knowledge.map((k) => (
                  <tr key={k.id}><td><Badge value={k.kind} /></td><td>{k.subject}</td><td>{k.value}<div className="knowledge-provenance">{k.validated_at&&<small>{new Date(k.validated_at).toLocaleDateString('fr-FR')} · Version {k.version ?? 1}</small>}{(k.citations||[]).map((citation,index)=><button type="button" className="button secondary sm" key={`${citation.source_id}:${index}`} onClick={()=>setProof(citation)}>Consulter la source{(k.citations?.length||0)>1?` ${index+1}`:''}</button>)}{!k.citations?.length&&<small>Aucune preuve accessible associée</small>}</div></td><td><button type="button" className="button secondary sm" disabled={!!changingKnowledge} onClick={()=>void(async()=>{setChangingKnowledge(k.id);setError('');try{await api.changeBrainKnowledge(projectId,k.id,demotedKnowledge?'restore':'invalidate');await load();}catch(e){setError(String(e instanceof Error?e.message:e));}finally{setChangingKnowledge('');}})()}>{changingKnowledge===k.id?'Enregistrement…':demotedKnowledge?'Rétablir':'Écarter'}</button></td></tr>
                ))}
              </tbody>
            </table>
          )}
          {!loading&&(knowledgeOffset>0||knowledge.length===50)&&<nav aria-label="Pages des informations du projet"><button type="button" disabled={loading||knowledgeOffset===0} onClick={()=>setKnowledgeOffset(Math.max(0,knowledgeOffset-50))}>Précédentes</button>{' '}<button type="button" disabled={loading||knowledge.length<50} onClick={()=>setKnowledgeOffset(knowledgeOffset+50)}>Suivantes</button></nav>}
          {proof&&<SourceInspector sourceId={proof.source_id} title={proof.title} evidence={[proof]} onClose={()=>setProof(null)}/>}
          <details><summary>Actions ouvertes ({actions.length})</summary>
          <ul>{actions.map((a) => <li key={a.id}><b>{a.subject}</b> — {a.value}</li>)}</ul></details>
          <details><summary>Risques ({risks.length})</summary>
          <ul>{risks.map((r) => <li key={r.id}><b>{r.subject}</b> — {r.value}</li>)}</ul></details>
        </div>
      )}
    </div>
  );
}

/* ── Revue élément par élément (équivalent XPilot ProjectCdcAnalysisPanel) ── */

type ProjectDocumentView='deliverables'|'prepare'|'links';
function ProjectDocumentViews({projectId,active,view,onSaved,focus,onFocusHandled,onDeliverableChange,canEditLinks=false}:{projectId:string;active:boolean;view:ProjectDocumentView;onSaved:()=>void;focus?:DeliverableFocus|null;onFocusHandled:()=>void;onDeliverableChange?:(id?:string)=>boolean|void;canEditLinks?:boolean}) {
  const [visited,setVisited]=useState<Set<ProjectDocumentView>>(()=>new Set([view]));
  useEffect(()=>setVisited(previous=>new Set([...previous,view])),[view]);
  return <>
    {(view==='deliverables'||visited.has('deliverables'))&&<div hidden={view!=='deliverables'}><WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement des livrables"/>}><ProjectDeliverablesPanel projectId={projectId} active={active&&view==='deliverables'} onSaved={onSaved} focus={focus} onFocusHandled={onFocusHandled} onItemChange={onDeliverableChange}/></Suspense></WorkspaceViewBoundary></div>}
    {(view==='prepare'||visited.has('prepare'))&&<div hidden={view!=='prepare'}><WorkspaceViewBoundary><Suspense fallback={<LoadingState label="Chargement de la préparation documentaire"/>}><ProjectDocumentsPanel projectId={projectId} active={active&&view==='prepare'}/></Suspense></WorkspaceViewBoundary></div>}
    {(view==='links'||visited.has('links'))&&<div hidden={view!=='links'}><LinksPanel projectId={projectId} active={active&&view==='links'} canEdit={canEditLinks}/></div>}
  </>;
}

function LinksPanel({projectId,active,canEdit}: {projectId:string;active:boolean;canEdit:boolean}) {
  const [links,setLinks] = useState<NetworkLink[]|null>(null);
  const [draft,setDraft] = useState<NetworkLink[]|null>(null);
  const [loading,setLoading] = useState(true);
  const [error,setError] = useState('');
  const [saving,setSaving] = useState(false);
  const [formError,setFormError] = useState('');
  const [newCode,setNewCode] = useState('');
  const [newLabel,setNewLabel] = useState('');
  const [notice,setNotice] = useState('');
  const [attempt,setAttempt] = useState(0);

  useEffect(()=>{
    if(!active)return;
    let current=true;
    setLoading(true);
    setError('');
    void api.networkLinks(projectId).then(result=>{if(current)setLinks(result);})
      .catch(()=>{if(current)setError('Impossible de charger les fichiers et dossiers du projet.');})
      .finally(()=>{if(current)setLoading(false);});
    return ()=>{current=false;};
  },[projectId,active,attempt]);

  async function openPath(link:NetworkLink) {
    const path = link.chemin?.trim();
    if (!path) return;
    try {
      await api.openPath(path,projectId);
      setNotice(`${link.libelle} ouvert dans l’Explorateur.`);
    } catch {
      try {
        await navigator.clipboard.writeText(path);
        setNotice('Ouverture impossible. Le chemin a été copié.');
      } catch {
        setNotice('Ouverture impossible. Vous pouvez sélectionner et copier le chemin affiché.');
      }
    }
  }

  async function save() {
    if (!canEdit || !draft || saving) return;
    if (draft.some(link=>!link.code.trim() || !link.libelle.trim())) {
      setFormError('Renseignez le code et le libellé de chaque lien.');
      return;
    }
    setSaving(true);
    setFormError('');
    try {
      const updated = await api.saveNetworkLinks(projectId,draft.map(link=>({code:link.code,libelle:link.libelle,chemin:link.chemin})));
      setLinks(updated);
      setDraft(null);
      setNotice('Liens enregistrés.');
    } catch (problem) {
      setFormError(problem instanceof Error ? problem.message : 'Impossible d’enregistrer les liens.');
    } finally {setSaving(false);}
  }

  function updateLink(index:number, field:'code'|'libelle'|'chemin', value:string) {
    setDraft(current=>current?.map((row,position)=>position===index?{...row,[field]:value}:row) ?? null);
  }

  return <section className="links-panel" aria-label="Fichiers et dossiers du projet">
    <header className="links-toolbar">
      <h2>Fichiers et dossiers</h2>
      {canEdit && links && !draft && <button type="button" className="button secondary sm" onClick={()=>{setDraft(links);setNotice('');}}>Modifier les liens</button>}
    </header>
    {notice && <p role="status">{notice}</p>}
    {error && <ErrorState message={error} retry={()=>setAttempt(value=>value+1)}/>}
    {loading && <LoadingState label="Chargement des fichiers et dossiers"/>}
    {links && !draft && (links.length ? <ul className="project-file-list">
      {links.map((link,index)=><li key={link.id || link.code || index}>
        <div><strong>{link.libelle}</strong><small>{link.chemin || 'Aucun chemin renseigné'}</small></div>
        {link.chemin && <button type="button" className="button secondary sm" onClick={()=>void openPath(link)} aria-label={`Ouvrir · ${link.libelle}`}>Ouvrir</button>}
      </li>)}
    </ul> : <p>Aucun fichier ni dossier lié à ce projet.</p>)}
    {draft && <div data-workspace-dirty={draft!==links || newCode || newLabel ? 'true' : undefined}>
      {formError && <p role="alert">{formError}</p>}
      <fieldset disabled={saving || !canEdit} className="project-minutes-form">
        {draft.map((link,index)=><div className="link-edit" key={link.id || index}>
          <label>Code du lien<input className="input" value={link.code} readOnly={link.required} onChange={event=>updateLink(index,'code',event.target.value)}/></label>
          <label>Libellé<input className="input" value={link.libelle} readOnly={link.required} onChange={event=>updateLink(index,'libelle',event.target.value)}/></label>
          <label>Chemin du fichier ou du dossier<input className="input" value={link.chemin || ''} onChange={event=>updateLink(index,'chemin',event.target.value)}/></label>
          {!link.required && <button type="button" className="button secondary sm" aria-label={`Supprimer · ${link.libelle}`}
            onClick={()=>setDraft(items=>items?.filter((_,position)=>position!==index) ?? null)}>Supprimer</button>}
        </div>)}
        <div className="inline-form">
          <label>Nouveau code<input className="input" value={newCode} onChange={event=>setNewCode(event.target.value)}/></label>
          <label>Nouveau libellé<input className="input" value={newLabel} onChange={event=>setNewLabel(event.target.value)}/></label>
          <button type="button" className="button secondary sm" disabled={!newCode.trim() || !newLabel.trim()} onClick={()=>{
            setDraft([...draft,{id:`new-${Date.now()}`,code:newCode.trim(),libelle:newLabel.trim(),chemin:null,ordre:draft.length,required:false}]);
            setNewCode('');setNewLabel('');
          }}>Ajouter un lien</button>
        </div>
        <div className="inline-form">
          <button type="button" className="button primary" disabled={draft===links} onClick={()=>void save()}>Enregistrer les liens</button>
          <button type="button" className="button secondary" onClick={()=>{setDraft(null);setFormError('');setNewCode('');setNewLabel('');}}>Annuler</button>
        </div>
      </fieldset>
    </div>}
  </section>;
}

export {ScanImport} from './ProjectCreation';

/* Planning : échéancier + charge restante */

function PlanningTab({projectId,active = true,onOpen}: {projectId:string;active?:boolean;onOpen:(kind:string,id:string,trigger:HTMLElement)=>void}) {
  const [data, setData] = useState<any>(null);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (!active) return;
    let alive = true;
    setData(null);
    api.planning(projectId).then(value => { if (alive) setData(value); }).catch(() => { if (alive) setData({ error: true }); });
    return () => { alive = false; };
  }, [projectId, active, reload]);
  if (!data) return <LoadingState label="Chargement du planning" />;
  if (data.error) return <ErrorState message="Planning inaccessible" retry={() => setReload(value => value + 1)} />;
  const dashboard:ProjectDashboard|undefined=data.dashboard;
  return (
    <section className="planning-panel" aria-label="Vue d’ensemble du planning">
      <div className="planning-heading"><h3>Vue d’ensemble du planning</h3><button type="button" className="button secondary sm" onClick={() => setReload(value => value + 1)}>Recharger le planning</button></div>
      <div className="planning-table-scroll">
      <table className="data-table compact">
        <tbody>
          <tr><td>Éléments en retard</td><td><b>{data.overdue_count}</b></td></tr>
          <tr><td>Sans échéance</td><td><b>{data.undated_count}</b></td></tr>
          {dashboard?<><tr><td>Heures prévues</td><td><b>{dashboard.hours.budget===null?'Charge prévue inconnue':displayHours(dashboard.hours.budget)}</b></td></tr>
            <tr><td>Heures consommées</td><td><b>{dashboard.hours.consumed===null?'Consommation inconnue':displayHours(dashboard.hours.consumed)}</b>
              <small> · {pointageCaption(dashboard.hours.source_health,planningDate)}</small></td></tr>
            <tr><td>Reste à faire</td><td><b>{dashboard.hours.remaining===null?'Non estimé':displayHours(dashboard.hours.remaining)}</b></td></tr>
            <tr><td>Solde sur le budget</td><td>{dashboard.hours.balance===null?'Indisponible':displayHours(dashboard.hours.balance)}</td></tr>
          </>:<>
            <tr><td>Reste à faire</td><td><b>{data.remaining_mode==='reestimated'?`${data.remaining_hours} h`:'Non estimé'}</b></td></tr>
            <tr><td>Heures prévues</td><td><b>{data.budget_hours?`${data.budget_hours} h`:'Charge prévue inconnue'}</b>{data.consumed_pct != null && ` · ${data.consumed_pct}% consommé`}</td></tr>
          </>}
        </tbody>
      </table>
      </div>
      <div className="planning-table-scroll">
      <table className="data-table compact planning-overview-table">
        <thead><tr><th>Type</th><th>Titre</th><th>Échéance</th><th>État</th></tr></thead>
        <tbody>
          {data.entries.map((e: any, i: number) => (
            <tr key={`${e.type}-${e.id}-${i}`} className={e.overdue ? "mp-late" : ""}>
              <td><Badge value={e.type === "milestone" ? "jalon" : "tâche"} tone="neutral" /></td>
              <td><button type="button" className="workspace-text-button" onClick={event=>onOpen(e.type,e.id,event.currentTarget)}>{e.title}</button></td>
              <td>{planningDate(e.due_date)}</td>
              <td>{e.overdue ? <Badge value="En retard" tone="warning" /> : e.type==='milestone' ? (e.status==='done'?'Réalisé':'À venir') : taskStatusLabels[e.status as TaskStatus] || 'À préciser'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      </div>
    </section>
  );
}

export function ProjectWindow(props: {
  active?: boolean;
  projectId: string;
  initialTab: TabId;
  initialItemId?: string;
  projectRows?: PortfolioRow[];
  projectSearch?: ReactNode;
  projectActions?: ReactNode;
  onOpenProject?: (id:string, tab:ProjectTab, itemId?:string)=>boolean|void;
  onOpenNotes?: (noteId?:string)=>void;
  row?: PortfolioRow;
  reloadRows: () => Promise<void>;
  back: () => void;
  onTabChange?: (tab: TabId, itemId?:string, replaceItem?:boolean) => boolean | void;
  registerCache?: (id: string, canRelease: () => boolean) => () => void;
}) {
  const cacheRoot = useRef<HTMLDivElement>(null);
  const detailMounted = useRef(false);
  const retained = useRef(props.initialTab !== 'pilotage');
  if (props.initialTab !== 'pilotage') retained.current = true;
  const retainOnInteraction = useCallback((event:React.SyntheticEvent) => {
    const target = event.target;
    const back = target instanceof Element && target.closest('.kiara-project-back');
    if (back && ['click','pointerdown','mousedown','touchstart'].includes(event.type)) return;
    if (back && event.type === 'keydown' && ['Enter',' '].includes((event as React.KeyboardEvent).key)) return;
    retained.current = true;
  }, []);
  const canRelease = useCallback(() => {
    const root = cacheRoot.current;
    if (retained.current) return false;
    // A view that has never rendered Detail has no project-local form or capture.
    if (!root) return !detailMounted.current;
    if (root.querySelector('[data-workspace-dirty="true"],[data-workspace-busy="true"],[data-mic-recording="true"],[aria-busy="true"],[contenteditable="true"],details[open],dialog[open]')) return false;
    for (const field of root.querySelectorAll<HTMLInputElement|HTMLTextAreaElement>('input,textarea')) {
      if (field instanceof HTMLInputElement && field.type === 'file') {if(field.files?.length)return false;}
      else if (field instanceof HTMLInputElement && ['checkbox','radio'].includes(field.type)) {if(field.checked!==field.defaultChecked)return false;}
      else if (field.value!==field.defaultValue) return false;
    }
    for (const select of root.querySelectorAll<HTMLSelectElement>('select')) {
      const options = Array.from(select.options), declared = options.filter(option=>option.defaultSelected);
      const defaults = declared.length ? declared : select.multiple ? [] : options.filter(option=>!option.disabled).slice(0,1);
      if (options.some(option=>option.selected!==defaults.includes(option))) return false;
    }
    if (Array.from(root.querySelectorAll<HTMLMediaElement>('audio,video')).some(media=>!media.paused || !!media.srcObject)) return false;
    return true;
  }, []);
  useLayoutEffect(() => props.registerCache?.(props.projectId,canRelease), [props.projectId,props.registerCache,canRelease]);
  const row = props.row?.id === props.projectId ? props.row : undefined;
  const lastRow = useRef<PortfolioRow | undefined>(row);
  if (row) lastRow.current = row;
  else if (lastRow.current?.id !== props.projectId) lastRow.current = undefined;
  const available = !!row;
  const { detail, items, sources, error, refresh } = useProjectData(props.projectId, props.reloadRows);
  const previousView = useRef({projectId: props.projectId, active: props.active !== false && available});
  useEffect(() => {
    const active = props.active !== false && available;
    const previous = previousView.current;
    previousView.current = {projectId: props.projectId, active};
    // A cached project may have changed elsewhere while its view was hidden.
    // Keep Detail mounted so unsaved forms and ongoing captures remain intact.
    if (active && !previous.active && previous.projectId === props.projectId) void refresh();
    // refresh is specific to this render; only a visibility transition triggers it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.active, props.projectId, available]);
  const initialTab = !projectTabs.includes(props.initialTab) ? 'pilotage' : props.initialTab;
  const [{tab,itemId}, setLocation] = useState<ProjectLocation>({tab:initialTab,itemId:props.initialItemId});
  const [cdcTab, setCdcTab] = useState<"sources" | "revue" | "synthese" | "controles" | "transfert">("sources");
  const [editing, setEditing] = useState(false);
  const [aiStatus, setAiStatus] = useState<{ reachable: boolean; detail: string } | null>(null);
  useEffect(() => {
    setLocation({tab:initialTab,itemId:props.initialItemId});
  }, [initialTab,props.initialItemId]);
  useEffect(() => {
    api.aiStatus().then((s: any) => setAiStatus({ reachable: !!s.reachable, detail: s.detail || "" }))
      .catch(() => setAiStatus(null));
  }, []);
  const analysis = useCdcJobs(props.projectId, refresh, props.active !== false && available);
  if (detail && lastRow.current) detailMounted.current = true;
  if (!lastRow.current) return <EmptyState title="Projet introuvable" detail="Il a peut-être été filtré ou supprimé." />;
  if (!available && !detail) return <EmptyState title="Projet introuvable" detail="Il a peut-être été filtré ou supprimé." />;
  if (error && !detail) return <ErrorState message={error} retry={refresh} />;
  if (!detail) return <LoadingState label="Chargement du projet" />;
  return (
    <>{!available && <EmptyState title="Projet introuvable" detail="Il a peut-être été filtré ou supprimé. Les saisies ouvertes restent conservées pendant cette session." />}
    {available && error && <ErrorState message={error} retry={refresh} />}
    <div ref={cacheRoot} hidden={!available} inert={!available}
      onClickCapture={retainOnInteraction} onPointerDownCapture={retainOnInteraction} onMouseDownCapture={retainOnInteraction}
      onTouchStartCapture={retainOnInteraction} onKeyDownCapture={retainOnInteraction} onInputCapture={retainOnInteraction}
      onChangeCapture={retainOnInteraction} onSubmitCapture={retainOnInteraction} onPasteCapture={retainOnInteraction}
      onDropCapture={retainOnInteraction} onWheelCapture={retainOnInteraction}><Detail
      active={props.active !== false && available}
      current={lastRow.current}
      detail={detail}
      items={items}
      sources={sources}
      tab={tab}
      itemId={itemId}
      projectSearch={props.projectSearch}
      projectActions={props.projectActions}
      projectRows={props.projectRows}
      onOpenProject={props.onOpenProject}
      onOpenNotes={props.onOpenNotes}
      setTab={(tab,itemId,replaceItem) => props.onTabChange ? props.onTabChange(tab,itemId,replaceItem) : setLocation({tab,itemId})}
      cdcTab={cdcTab}
      setCdcTab={setCdcTab}
      analyze={analysis.enqueue}
      analyzing={analysis.running}
      analyzeMsg=""
      jobs={analysis.jobs} jobsError={analysis.error} cancelJob={analysis.cancel} retryJob={analysis.retry}
      aiStatus={aiStatus}
      editing={editing}
      setEditing={setEditing}
      back={props.back}
      refresh={refresh}
    /></div></>
  );
}

function CdcActionList({items,onOpen}:{items:CdcItem[];onOpen:(item:CdcItem)=>void}) {
  const [query,setQuery]=useState(''),[kind,setKind]=useState('all'),[offset,setOffset]=useState(0);
  const filtered=items.filter(item=>(kind==='all'||item.kind===kind)&&`${item.id} ${item.title} ${item.source_quote}`.toLocaleLowerCase('fr-FR').includes(query.toLocaleLowerCase('fr-FR')));
  const pageOffset=Math.min(offset,Math.max(0,Math.ceil(filtered.length/20)-1)*20);
  const rows=filtered.slice(pageOffset,pageOffset+20);
  return <section aria-label="Points CDC à traiter"><div className="workspace-toolbar"><label className="ux-field">Rechercher un point<input className="input" type="search" value={query} onChange={e=>{setQuery(e.target.value);setOffset(0);}}/></label><label className="ux-field">Type<select className="input" value={kind} onChange={e=>{setKind(e.target.value);setOffset(0);}}><option value="all">Tous les types</option>{KINDS.map(k=><option key={k} value={k}>{kindLabel(k)}</option>)}</select></label></div>
    {!filtered.length?<p>Aucun point à traiter pour ces critères.</p>:<div className="workspace-table-wrap"><table className="data-table"><thead><tr><th>Type</th><th>Point</th><th>Action</th></tr></thead><tbody>{rows.map(item=><tr key={item.id}><td>{kindLabel(item.kind)}</td><td>{item.title}</td><td><button type="button" className="button secondary" onClick={()=>onOpen(item)}>Examiner et consulter la preuve</button></td></tr>)}</tbody></table></div>}
    {filtered.length>20&&<nav className="workspace-pagination" aria-label="Pages des points CDC"><button type="button" disabled={!pageOffset} onClick={()=>setOffset(Math.max(0,pageOffset-20))}>Précédent</button><span role="status">{pageOffset+1}–{Math.min(pageOffset+20,filtered.length)} sur {filtered.length}</span><button type="button" disabled={pageOffset+20>=filtered.length} onClick={()=>setOffset(pageOffset+20)}>Suivant</button></nav>}
  </section>;
}
