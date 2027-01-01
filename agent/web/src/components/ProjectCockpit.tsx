import { useCallback, useEffect, useRef, useState } from 'react';
import { cockpitApi, displayHours, pointageCaption, type CockpitAlert, type CockpitDocument, type CockpitStructure } from '../lib/projectCockpit';
import { planningApi, taskStatusLabels, type ItemDetail, type ItemPage, type PlanningTask } from '../lib/projectPlanning';
import { documentLabels, type DeliverableFocus } from '../lib/projectDeliverables';
import { workspaceApi, type WorkspaceMeeting } from '../lib/workspaceApi';
import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { TaskEditor, focusPlanning, message } from './PlanningTasksPanel';
import { Pagination } from './IdentityPickers';
import { ErrorState, LoadingState } from './Ui';
import { Icon } from '../os/icons';
import './project-cockpit.css';
import { ProjectKnowledgePanel } from './ProjectKnowledgePanel';
import { ProjectProgressPanel } from './ProjectProgressPanel';

type Props={projectId:string;active?:boolean;revision?:number;onSaved:()=>void;followupOptions?:number;
  onOpenDeliverable:(focus:Omit<DeliverableFocus,'requestId'>,trigger?:HTMLButtonElement)=>void;onOpenPlanning:()=>void;onOpenCdc:()=>void;
  responsibleName?:string|null;onOpenIdentity?:()=>void;
  onOpenMeeting?:(id:string,trigger?:HTMLButtonElement)=>void;onOpenTask?:(id:string,trigger?:HTMLButtonElement)=>void;
  /** Révèle une tâche dans le diagramme, avec le retour contextuel existant. */
  onOpenDiagram?:(cle:string,trigger?:HTMLElement)=>void;conversationHref?:string|null};
type Inspection={kind:'task';data:ItemDetail<PlanningTask>};
type Target={kind:'task'|'create';id:string;title:string};
type AlertFilter='all'|'overdue'|'blocked';
const alertFilterLabels:Record<Exclude<AlertFilter,'all'>,string>={overdue:'en retard',blocked:'bloquées'};
const localDate=new Intl.DateTimeFormat('fr-FR',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
function dateLabel(value?:string) {
  if(!value)return 'À renseigner';
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return value;
  const date=new Date(value+'T00:00:00Z');
  return Number.isNaN(date.getTime())?value:localDate.format(date);
}
const alertLabels:Record<string,string>={overdue:'En retard',blocked:'Bloqué',document_review:'Document à revoir',date_proposal:'Date à décider',cdc_review:'CDC à confirmer',open_point:'Point ouvert'};
function today() {return new Date().toISOString().slice(0,10);}

function useRead<T>(active:boolean,load:(signal:AbortSignal)=>Promise<T>) {
  const [loaded,setLoaded]=useState<{load:typeof load;data:T}|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false),[tick,setTick]=useState(0);
  useEffect(()=>{if(!active)return;const controller=new AbortController();setLoading(true);setError('');
    void load(controller.signal).then(value=>{if(!controller.signal.aborted)setLoaded({load,data:value});}).catch(e=>{if(!controller.signal.aborted)setError(message(e));})
      .finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return()=>controller.abort();
  },[active,load,tick]);
  return {data:loaded?.load===load?loaded.data:null,error,loading:active&&loading,retry:()=>setTick(value=>value+1)};
}

export function ProjectCockpit(props:Props) {return <Cockpit key={props.projectId} {...props}/>;}
function Cockpit({projectId,active=true,revision,onSaved,followupOptions,onOpenDeliverable,onOpenPlanning,onOpenCdc,responsibleName,onOpenIdentity,onOpenMeeting,onOpenTask,onOpenDiagram}:Props) {
  const [search,setSearch]=useState(''),[layer,setLayer]=useState<'all'|'tasks'|'documents'>('all');
  const [tick,setTick]=useState(0),[inspection,setInspection]=useState<Inspection|null>(null);
  const [target,setTarget]=useState<Target|null>(null);
  const [alertFilter,setAlertFilter]=useState<AlertFilter>('all'),[alertOffset,setAlertOffset]=useState(0),[alertIndex,setAlertIndex]=useState<number|null>(null);
  const root=useRef<HTMLElement>(null),inspector=useRef<HTMLElement>(null),alertsSection=useRef<HTMLElement>(null),origin=useRef<HTMLButtonElement|null>(null);
  const pendingAlert=useRef<number|null>(null),returnToOrigin=useRef(false);
  const filtered=useDebouncedValue(search);
  const alertOrigin=useRef<HTMLButtonElement|null>(null),alertReturnOffset=useRef(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.structure(projectId,{signal}),[projectId,tick,revision]);
  const graph=useRead(active,load);
  const loadAlerts=useCallback((signal:AbortSignal)=>cockpitApi.alerts(projectId,{offset:alertOffset,limit:10,kind:alertFilter==='all'?undefined:alertFilter,signal}),[projectId,alertOffset,alertFilter,tick,revision]);
  const alerts=useRead(active,loadAlerts);
  const alertPage=alerts.data;
  const loadMeetings=useCallback((signal:AbortSignal)=>workspaceApi.meetings({project_id:projectId,limit:50},signal,true),[projectId]);
  const meetings=useRead(active&&!!onOpenMeeting,loadMeetings);
  const reports=meetings.data?.items.filter(row=>row.project_id===projectId&&row.status==='published'&&row.meeting_id)??[];
  const recentDecision=reports.find(row=>row.decisions?.trim());
  const loadDeadlines=useCallback((signal:AbortSignal)=>cockpitApi.tasks(projectId,{limit:50,signal}),[projectId,tick,revision]);
  // L’API cockpit fournit déjà les prochaines échéances de tout le projet.
  // La lecture des tâches ne reste qu’en compatibilité des serveurs antérieurs.
  const serverDeadlines=graph.data?.deadlines;
  const legacyDeadlines=!!graph.data&&!Array.isArray(serverDeadlines);
  const taskPage=useRead(active&&legacyDeadlines,loadDeadlines);
  const relatedActive=active&&!!graph.data;
  const loadInspector=useCallback(async(signal:AbortSignal):Promise<Inspection>=>{
    if(!target)throw new Error('Choisir un élément à consulter.');
    if(target.kind==='task')return {kind:'task',data:await planningApi.task(projectId,target.id,signal)};
    const info=await planningApi.info(projectId,signal);
    const item:PlanningTask={id:'',title:'',status:'todo',due_date:'',parent_id:null,milestone_id:null,
      responsible_id:null,template_id:null,template_key:null,priority:'normal',start_date:'',end_date:'',planned_hours:0,design:false,manufacturing:false,comment:'',active:true};
    return {kind:'task',data:{item,revision:info.revision,can_edit:info.can_edit}};
  },[projectId,target]);
  const detail=useRead(active&&!!target&&!inspection,loadInspector);
  useEffect(()=>{if(target&&detail.data&&!inspection)setInspection(detail.data);},[target,detail.data,inspection]);
  useEffect(()=>{if(target&&!inspection&&active)focusPlanning(inspector.current);},[target,inspection,active]);
  useEffect(()=>{
    if(!active||!returnToOrigin.current)return;
    returnToOrigin.current=false;
    const container=root.current,pressed=origin.current;
    if(!container)return;
    if(!pressed){container.focus({preventScroll:true});return;}
    const key=pressed.dataset.cockpitFocus;
    const restore=()=>{
      const current=pressed.isConnected?pressed:Array.from(container.querySelectorAll<HTMLButtonElement>('[data-cockpit-focus]'))
        .find(button=>button.dataset.cockpitFocus===key);
      if(!current||current.disabled)return false;
      if(document.activeElement!==current)current.focus();
      return document.activeElement===current;
    };
    if(!restore())container.focus({preventScroll:true});
    if(!key)return;
    // The destination may refresh a shared list and replace its trigger before the return.
    const observer=new MutationObserver(()=>{
      if(document.activeElement===document.body||document.activeElement===container)restore();
      else if(document.activeElement!==pressed)observer.disconnect();
    });
    observer.observe(container,{childList:true,subtree:true});
    const frame=requestAnimationFrame(()=>{
      if(document.activeElement===document.body||document.activeElement===container)restore();
    });
    const timeout=setTimeout(()=>observer.disconnect(),2000);
    return()=>{observer.disconnect();cancelAnimationFrame(frame);clearTimeout(timeout);};
  },[active,target]);
  const locked=!!target;
  /** Réutilise la garde commune des formulaires : toute saisie modifiée demande confirmation. */
  function canLeaveInspector() {
    return !inspector.current?.querySelector('[data-workspace-dirty="true"]')
      || window.confirm('Fermer sans enregistrer la saisie en cours ?');
  }
  function select(kind:Target['kind'],id:string,title:string,trigger:HTMLButtonElement|null,switchTarget=false) {
    if(locked&&!switchTarget)return;
    returnToOrigin.current=false;
    origin.current=trigger;
    if(!switchTarget)setAlertIndex(null);
    if(target?.kind!==kind||target.id!==id)setInspection(null);
    setTarget({kind,id,title});
  }
  function close() {returnToOrigin.current=true;setTarget(null);setInspection(null);}
  function saved() {close();setTick(value=>value+1);onSaved();}
  function refresh() {setTick(value=>value+1);}
  function navigateFrom(trigger:HTMLButtonElement|null,open:()=>void) {
    origin.current=trigger;
    returnToOrigin.current=true;
    open();
  }
  function openDocument(id:string,trigger:HTMLButtonElement|null) {
    navigateFrom(trigger,()=>onOpenDeliverable({deliverableId:id,checkId:'',milestoneId:'',milestoneTitle:'la synthèse',version:null,origin:'cockpit'},trigger??undefined));
  }
  function openMeeting(report:WorkspaceMeeting,trigger:HTMLButtonElement|null) {
    const id=report.meeting_id;
    if(id&&onOpenMeeting)navigateFrom(trigger,()=>onOpenMeeting(id,trigger??undefined));
  }
  function applyAlert(row:CockpitAlert,index:number|null,trigger:HTMLButtonElement|null,force=false) {
    if(!trigger)trigger=Array.from(alertsSection.current?.querySelectorAll<HTMLButtonElement>('[data-cockpit-focus]')??[])
      .find(button=>button.dataset.cockpitFocus===`alert:${row.kind}:${row.id}`)??null;
    if(row.entity_kind==='task')select('task',row.id,row.title,trigger,force);
    else if(row.entity_kind==='deliverable')openDocument(row.id,trigger);
    else if(row.entity_kind==='milestone'||row.entity_kind==='candidate')onOpenPlanning();
    else onOpenCdc();
    setAlertIndex(index);
  }
  function inspectAlert(row:CockpitAlert,trigger:HTMLButtonElement,index:number) {
    if(locked)return;
    applyAlert(row,index,trigger);
  }
  function showAlertFilter(kind:AlertFilter,trigger:HTMLButtonElement|null=null) {
    if(!canLeaveInspector())return;
    if(alertFilter==='all')alertReturnOffset.current=alertOffset;
    setTarget(null);setInspection(null);
    if(locked)returnToOrigin.current=false;
    alertOrigin.current=trigger;
    setAlertFilter(kind);setAlertOffset(0);setAlertIndex(null);pendingAlert.current=null;
    requestAnimationFrame(()=>alertsSection.current?.scrollIntoView?.({block:'start'}));
  }
  function resetAlertFilter() {
    if(!canLeaveInspector())return;
    const trigger=alertOrigin.current,offset=alertReturnOffset.current;
    alertOrigin.current=null;alertReturnOffset.current=0;
    setTarget(null);setInspection(null);
    setAlertFilter('all');setAlertOffset(offset);setAlertIndex(null);pendingAlert.current=null;
    // Retour au compteur ou au lien d'origine, à sa position initiale.
    requestAnimationFrame(()=>{if(trigger?.isConnected)trigger.focus();});
  }
  const alertRows=alertPage?.items??[];
  const alertTotal=alertPage?.total??0;
  const alertPosition=alertIndex!==null&&alertRows[alertIndex]?alertOffset+alertIndex+1:null;
  const canStep=!locked||!!inspection;
  function stepAlert(delta:number) {
    if(!canStep||alertIndex===null||!alertPage)return;
    if(!canLeaveInspector())return;
    const next=alertIndex+delta;
    if(next>=0&&next<alertRows.length){applyAlert(alertRows[next],next,null,true);return;}
    if(next<0&&alertOffset>0){
      const previousOffset=Math.max(0,alertOffset-10);
      pendingAlert.current=Math.min(10,alertTotal-previousOffset)-1;
      setAlertOffset(previousOffset);
      return;
    }
    if(next>=alertRows.length&&alertOffset+alertRows.length<alertTotal){
      pendingAlert.current=0;
      setAlertOffset(alertOffset+10);
    }
  }
  useEffect(()=>{
    if(!alertPage||pendingAlert.current===null)return;
    const index=pendingAlert.current;pendingAlert.current=null;
    const row=alertPage.items[index];
    if(row)applyAlert(row,index,null,true);
    // applyAlert dépend de la page courante ; seule l’arrivée d’une page change la cible.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[alertPage]);
  const asOf=graph.data?.dashboard?.as_of_date||today();
  const fallbackDeadlines=(taskPage.data?.items??[])
    .filter(row=>row.end_date&&row.status!=='done')
    .sort((a,b)=>a.end_date.localeCompare(b.end_date));
  // Le serveur récent nomme le responsable `responsible` ; les listes de tâches `responsible_name`.
  const deadlineRows=(Array.isArray(serverDeadlines)?serverDeadlines:fallbackDeadlines) as (PlanningTask&{responsible?:string|null})[];
  const deadlines:PlanningTask[]=deadlineRows.slice(0,3).map(row=>({...row,responsible_name:row.responsible_name||row.responsible||undefined}));
  const deadlinesLoading=legacyDeadlines&&taskPage.loading&&!taskPage.data;
  const deadlinesError=legacyDeadlines?taskPage.error:'';
  return <section ref={root} tabIndex={-1} className="project-cockpit" aria-label="Vue d’ensemble du projet">
    <h2 className="sr-only">Vue d’ensemble du projet</h2>
    {graph.error&&<ErrorState message={graph.error} retry={graph.retry}/>}
    {graph.loading&&!graph.data&&<LoadingState label="Chargement des indicateurs"/>}
    {graph.data&&<CockpitSummary data={graph.data} responsibleName={responsibleName} onOpenIdentity={onOpenIdentity}
      asOf={asOf} deadlines={deadlines} deadlinesLoading={deadlinesLoading} deadlinesError={deadlinesError}
      onRetryDeadlines={taskPage.retry}
      onOpenTask={!locked&&onOpenTask?(id,title,trigger)=>select('task',id,title,trigger):undefined}
      onShowAlerts={(kind,trigger)=>showAlertFilter(kind,trigger??null)}/>}

    <div className={`cockpit-workbench${locked?' with-inspector':''}`}>
      <section ref={alertsSection} className="cockpit-alerts-region">
        {alertFilter!=='all'&&<div className="cockpit-alert-context">
          <p><strong>Points {alertFilterLabels[alertFilter]}</strong>{alertPage?` · ${alertPage.total}`:''}</p>
          <button type="button" className="cockpit-link" onClick={resetAlertFilter}>Retour à tous les points</button>
        </div>}
        <CockpitAlerts page={alertPage} error={alerts.error} loading={alerts.loading} offset={alertOffset} limit={10}
          graphRevision={graph.data?.revision} target={target} onSelect={inspectAlert} onPage={value=>{setAlertOffset(value);setAlertIndex(null);pendingAlert.current=null;}}
          onRefresh={refresh} onRetry={alerts.retry}/>
      </section>
      {target?<aside ref={inspector} className="cockpit-inspector" tabIndex={-1} aria-label={target.kind==='create'?'Nouvelle tâche':`Détail · ${target.title}`}>
        <div className="cockpit-inspector-nav">
          {alertPosition!==null&&<div className="cockpit-inspector-position" role="status">Point {alertPosition} sur {alertTotal}</div>}
          {alertIndex!==null&&<div className="cockpit-inspector-steps">
            <button type="button" className="button secondary sm" disabled={!canStep||(alertOffset===0&&alertIndex===0)} onClick={()=>stepAlert(-1)}>Précédent</button>
            <button type="button" className="button secondary sm" disabled={!canStep||(alertOffset+alertIndex+1>=alertTotal)} onClick={()=>stepAlert(1)}>Suivant</button>
          </div>}
          <button type="button" className="cockpit-link" onClick={()=>{if(canLeaveInspector())close();}}>Fermer le détail</button>
        </div>
        {!inspection&&<>
          {detail.error?<ErrorState message={detail.error} retry={detail.retry}/>:<LoadingState label="Chargement du détail"/>}
        </>}
        {inspection?.kind==='task'&&<>
          <TaskEditor initial={inspection.data} projectId={projectId} onSaved={saved} onCancel={close}/>
          {!!inspection.data.item.id&&<TaskRelations detail={inspection.data} reports={reports} onOpenMeeting={openMeeting}
            onOpenTask={onOpenTask?(id,trigger)=>navigateFrom(trigger,()=>onOpenTask(id,trigger)):undefined}
            onOpenDiagram={onOpenDiagram}/>}
        </>}
      </aside>:onOpenMeeting&&<section className="cockpit-recent-decision" aria-label="Décision récente">
        <h3>Décision récente</h3>
        {recentDecision?<><p>{recentDecision.decisions.trim()}</p>
          <button type="button" className="cockpit-link" data-cockpit-focus={`decision:${recentDecision.id}`} onClick={e=>openMeeting(recentDecision,e.currentTarget)}>{recentDecision.title}{recentDecision.date&&` · ${dateLabel(recentDecision.date)}`}</button>
        </>:meetings.error?<button type="button" className="cockpit-link" onClick={meetings.retry}>Réessayer le chargement des comptes rendus</button>
          :meetings.loading?<p role="status">Chargement des comptes rendus…</p>:<p>Aucune décision dans les comptes rendus récents.</p>}
      </section>}
    </div>

    <div className="cockpit-tools">
    <details className="cockpit-explorer">
      <summary>Tâches et livrables</summary>
    <div className="cockpit-controls">
      <label className="cockpit-search">Filtrer les tâches et livrables<input type="search" className="input" value={search} maxLength={200} placeholder="Nom ou mot-clé…" onChange={e=>setSearch(e.target.value)}/></label>
      <details className="discrete-icon-menu icon-menu-details"><summary className="discrete-icon-summary icon-menu-summary" aria-label="Options d’affichage" title="Options d’affichage"><Icon name="sliders" size={16} /><span className="sr-only">Options d’affichage</span></summary><div className="cockpit-filter-menu icon-menu-popover">
        <label>Afficher<select className="input" value={layer} onChange={e=>setLayer(e.target.value as typeof layer)}><option value="all">Tâches et livrables</option><option value="tasks">Tâches</option><option value="documents">Livrables</option></select></label>
        <button type="button" className="button secondary sm" disabled={!active} onClick={refresh}>Actualiser la vue</button>
        <button type="button" className="button secondary sm" disabled={locked} onClick={()=>{setSearch('');setLayer('all');root.current?.focus({preventScroll:true});}}>Réinitialiser l’affichage</button>
      </div></details>
    </div>

    <div className="cockpit-secondary">
      {graph.data&&<section className="cockpit-relationships" aria-label="Éléments liés"><div className="cockpit-heading"><h3>{filtered?`Résultats pour « ${filtered} »`:'Travail en cours'}</h3>
        <div className="cockpit-actions">
          {graph.data.can_edit&&<button type="button" className="button secondary sm" data-cockpit-focus="create:all" disabled={locked||graph.loading} onClick={e=>select('create','','Nouvelle tâche',e.currentTarget)}>Nouvelle tâche</button>}
        </div></div>
        <div className="cockpit-layers">{layer!=='documents'&&<RelatedTasks key={`t-${filtered}`} projectId={projectId} active={relatedActive} search={filtered} tick={tick} revision={revision} graphRevision={graph.data?.revision} locked={locked} onSelect={(id,title,trigger)=>select('task',id,title,trigger)} onRefresh={refresh}/>}
          {layer!=='tasks'&&<RelatedDocuments key={`d-${filtered}`} projectId={projectId} active={relatedActive} search={filtered} tick={tick} revision={revision} graphRevision={graph.data?.revision} locked={locked} onSelect={(id,trigger)=>openDocument(id,trigger)} onRefresh={refresh}/>}</div></section>}
    </div>
    </details>
    <ProjectKnowledgePanel projectId={projectId} active={active}/>
    <ProjectProgressPanel projectId={projectId} active={active} openOptions={followupOptions}/>
    </div>
  </section>;
}

type RelationLink=(id:string,trigger:HTMLButtonElement)=>void;
function TaskRelations({detail,reports,onOpenMeeting,onOpenTask,onOpenDiagram}:{
  detail:ItemDetail<PlanningTask>;reports:WorkspaceMeeting[];
  onOpenMeeting:(report:WorkspaceMeeting,trigger:HTMLButtonElement)=>void;onOpenTask?:RelationLink;
  onOpenDiagram?:(cle:string,trigger?:HTMLElement)=>void;
}) {
  const {item,parent}=detail;
  const linkedReports=reports.filter(report=>report.actions.some(action=>action.task_id===item.id));
  if(!parent&&!linkedReports.length)return null;
  return <section className="cockpit-task-relations cockpit-layer" aria-label="Éléments liés à la tâche">
    <div className="cockpit-heading"><h4>Éléments liés à la tâche</h4>
      {onOpenDiagram&&<button type="button" className="button secondary sm" onClick={e=>onOpenDiagram(item.id,e.currentTarget)}>Voir dans le diagramme</button>}
    </div>
    <ul className="cockpit-item-list">
      {parent&&<li>{onOpenTask?<button type="button" data-cockpit-focus={`parent:${parent.id}`} aria-label={`Tâche parente · ${parent.title}`} onClick={e=>onOpenTask(parent.id,e.currentTarget)}><strong>{parent.title}</strong><span>Tâche parente</span></button>:<span>Tâche parente · {parent.title}</span>}</li>}
      {linkedReports.map(report=><li key={report.id}><button type="button" data-cockpit-focus={`linked-report:${report.id}`} aria-label={`Compte rendu · ${report.title}`} onClick={e=>onOpenMeeting(report,e.currentTarget)}><strong>{report.title}</strong><span>Compte rendu{report.date&&` · ${dateLabel(report.date)}`}</span></button></li>)}
    </ul>
  </section>;
}

function CockpitSummary({data,responsibleName,onOpenIdentity,asOf,deadlines,deadlinesLoading,deadlinesError,onRetryDeadlines,onOpenTask,onShowAlerts}:{
  data:CockpitStructure;responsibleName?:string|null;onOpenIdentity?:()=>void;asOf:string;
  deadlines:PlanningTask[];deadlinesLoading:boolean;deadlinesError?:string;onRetryDeadlines:()=>void;
  onOpenTask?:(id:string,title:string,trigger:HTMLButtonElement)=>void;
  onShowAlerts:(kind:'overdue'|'blocked',trigger?:HTMLButtonElement)=>void;
}) {
  const {tasks,dashboard}=data;
  const facts=tasks;
  const progress=dashboard?.progress??(data.tasks.total>0?data.progress:null);
  const done=dashboard?.tasks.done??tasks.done;
  const total=dashboard?.tasks.total??tasks.total;
  const rich=dashboard?.hours;
  const responsible=responsibleName??(responsibleName===undefined&&onOpenIdentity?'Chargement…':'À renseigner');
  return <section className="cockpit-summary" aria-label="Indicateurs du projet">
    <dl className="cockpit-facts">
      <div className="cockpit-fact-tasks"><dt>Tâches</dt><dd>
        <button type="button" className={`cockpit-counter${facts.overdue?' cockpit-urgent':''}`} aria-label={`Afficher les tâches en retard (${facts.overdue})`} onClick={e=>onShowAlerts('overdue',e.currentTarget)}>{facts.overdue} en retard</button>
        <span aria-hidden="true"> · </span>
        <button type="button" className={`cockpit-counter${facts.blocked?' cockpit-urgent':''}`} aria-label={`Afficher les tâches bloquées (${facts.blocked})`} onClick={e=>onShowAlerts('blocked',e.currentTarget)}>{facts.blocked} bloquée{facts.blocked===1?'':'s'}</button>
        <span className="cockpit-fact-detail">{done} / {total} terminées{progress!==null?` · ${progress} %`:''}</span>
        {progress!==null&&<progress max={100} value={progress} aria-label="Avancement des tâches"/>}
      </dd></div>
      <div><dt>Échéances des tâches</dt><dd>
        {deadlinesLoading?<span className="cockpit-fact-detail">Chargement des échéances…</span>
          :deadlinesError?<span className="cockpit-fact-detail" role="status">Échéances indisponibles. <button type="button" className="cockpit-link" onClick={onRetryDeadlines}>Réessayer</button></span>
          :deadlines.length?<ol className="cockpit-deadlines">{deadlines.map(row=><li key={row.id}>
            {onOpenTask?<button type="button" className="cockpit-link" data-cockpit-focus={`deadline:${row.id}`} aria-label={`Ouvrir la tâche ${row.title} · échéance ${dateLabel(row.end_date)}`} onClick={e=>onOpenTask(row.id,row.title,e.currentTarget)}><strong>{dateLabel(row.end_date)}</strong><span>{row.title}</span></button>
              :<><strong>{dateLabel(row.end_date)}</strong><span>{row.title}</span></>}
            <small>{taskStatusLabels[row.status]}{row.responsible_name?` · ${row.responsible_name}`:''}</small></li>)}</ol>
          :<span className="cockpit-fact-detail">Aucune échéance de tâche à venir.</span>}
      </dd></div>
      <div><dt>Charge</dt><dd>
        {rich?<>
          <strong>{rich.consumed===null?'Consommation inconnue':`${displayHours(rich.consumed)} consommées`}</strong>
          {rich.provisional!==null&&rich.provisional>0&&` · dont ${displayHours(rich.provisional)} provisoires`}
          <span className="cockpit-fact-detail">{rich.remaining===null?'Reste à faire non estimé':`Reste à faire : ${displayHours(rich.remaining)}`}
            {rich.budget!==null&&` · ${displayHours(rich.budget)} prévues`}
            {rich.balance!==null&&` · solde ${displayHours(rich.balance)}`}
            {rich.overrun!==null&&rich.overrun>0&&` · dépassement ${displayHours(rich.overrun)}`}</span>
          <small>{pointageCaption(rich.source_health,dateLabel)}</small>
        </>:<>
          <strong>{`${data.hours.consumed_hours} h consommées`}</strong>
          <span className="cockpit-fact-detail">{data.hours.remaining_mode==='reestimated'?`${data.hours.raf} h restantes réestimées`:`${data.hours.raf} h restantes`}
            {` · ${data.hours.initial_hours} h prévues`}
            {data.hours.overrun_hours>0&&` · ${data.hours.overrun_hours} h dépassées`}</span>
        </>}
      </dd></div>
      <div><dt>Suivi</dt><dd>
        <span className="cockpit-meta">
          <span>{data.deliverables_total} {data.deliverables_total===1?'livrable':'livrables'}</span>
          <span className="cockpit-responsible">{onOpenIdentity?<button type="button" className="cockpit-link" onClick={onOpenIdentity}
            aria-label={`Responsable : ${responsible}`}><strong>{responsible}</strong></button>:<strong>{responsible}</strong>}
            <small> · situation au {dateLabel(asOf)}</small></span>
        </span>
      </dd></div>
    </dl>
  </section>;
}
type LayerProps={projectId:string;active:boolean;search:string;tick:number;revision?:number;graphRevision?:number;locked:boolean;onRefresh:()=>void};
function RevisionState({page,revision,onRefresh}:{page:{revision:number}|null;revision?:number;onRefresh:()=>void}) {return page&&revision!==undefined&&page.revision!==revision?<ErrorState message="Le projet a changé entre le chargement de la synthèse et de cette liste." retry={onRefresh}/>:null;}
function RelatedTasks(props:LayerProps&{onSelect:(id:string,title:string,trigger:HTMLButtonElement)=>void}) {
  const [offset,setOffset]=useState(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.tasks(props.projectId,{search:props.search,offset,limit:20,signal}),[props.projectId,props.search,offset,props.tick,props.revision]);
  const state=useRead(props.active,load),page=state.data,stale=page&&props.graphRevision!==undefined&&page.revision!==props.graphRevision;
  return <section className="cockpit-layer" aria-label="Tâches liées"><h4>Tâches{page&&!stale?` · ${page.total}`:''}</h4>{state.loading&&!page&&<LoadingState label="Chargement des tâches"/>}{state.error&&<ErrorState message={state.error} retry={state.retry}/>}
    <RevisionState page={page} revision={props.graphRevision} onRefresh={props.onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucune tâche dans cette sélection.</p>}<ul className="cockpit-item-list">{page.items.map(row=><li key={row.id}><button type="button" data-cockpit-focus={`task:${row.id}`} aria-label={`Consulter la tâche ${row.title}`} disabled={props.locked} onClick={e=>props.onSelect(row.id,row.title,e.currentTarget)}><strong>{row.title}</strong><span>{taskStatusLabels[row.status]} · {row.planned_hours} h{row.end_date?` · ${dateLabel(row.end_date)}`:''}{row.responsible_name?` · ${row.responsible_name}`:''}</span>{row.parent_title&&<small>Groupe : {row.parent_title}</small>}</button></li>)}</ul>
      <Pagination offset={offset} total={page.total} limit={20} disabled={props.locked} onChange={setOffset}/></>}
  </section>;
}
function RelatedDocuments(props:LayerProps&{title?:string;onSelect:(id:string,trigger:HTMLButtonElement)=>void}) {
  const [offset,setOffset]=useState(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.documents(props.projectId,{search:props.search,offset,limit:20,signal}),[props.projectId,props.search,offset,props.tick,props.revision]);
  const state=useRead<ItemPage<CockpitDocument>>(props.active,load),page=state.data,stale=page&&props.graphRevision!==undefined&&page.revision!==props.graphRevision;
  return <section className="cockpit-layer" aria-label={props.title||'Livrables liés'}><h4>{props.title||'Livrables'}{page&&!stale?` · ${page.total}`:''}</h4>{state.loading&&!page&&<LoadingState label="Chargement des livrables"/>}{state.error&&<ErrorState message={state.error} retry={state.retry}/>}
    <RevisionState page={page} revision={props.graphRevision} onRefresh={props.onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucun livrable dans cette sélection.</p>}<ul className="cockpit-item-list">{page.items.map(row=><li key={row.id}><button type="button" data-cockpit-focus={`document:${row.id}`} aria-label={`Consulter le livrable ${row.title}`} disabled={props.locked} onClick={e=>props.onSelect(row.id,e.currentTarget)}><strong>{row.title}</strong><span>{documentLabels[row.document_status]} · {row.latest_version_id?'fichier disponible':'aucun fichier'}</span></button></li>)}</ul>
      <Pagination offset={offset} total={page.total} limit={20} disabled={props.locked} onChange={setOffset}/></>}
  </section>;
}
function CockpitAlerts({page,error,loading,offset,limit,graphRevision,target,onSelect,onPage,onRefresh,onRetry}:{
  page:ItemPage<CockpitAlert>|null;error:string;loading:boolean;offset:number;limit:number;graphRevision?:number;target:Target|null;
  onSelect:(row:CockpitAlert,trigger:HTMLButtonElement,index:number)=>void;onPage:(offset:number)=>void;onRefresh:()=>void;onRetry:()=>void;
}) {
  const stale=page&&graphRevision!==undefined&&page.revision!==graphRevision;
  return <section className="cockpit-alerts" aria-label="Points à traiter"><h3>Points à traiter{page&&!stale?` · ${page.total}`:''}</h3>
    {loading&&!page&&<LoadingState label="Chargement des alertes"/>}{error&&<ErrorState message={error} retry={onRetry}/>}
    <RevisionState page={page} revision={graphRevision} onRefresh={onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucun point à traiter.</p>}<ul className="cockpit-alert-list">{page.items.map((row,index)=>{
        const label=row.kind==='blocked'&&row.entity_kind==='task'?'Bloquée':alertLabels[row.kind]??'À vérifier';
        const selected=target?.kind==='task'&&target?.id===row.id;
        return <li key={`${row.kind}-${row.id}`}><button type="button" data-cockpit-focus={`alert:${row.kind}:${row.id}`} aria-label={`${label} · ${row.title}`} aria-current={selected||undefined} disabled={!!target} onClick={e=>onSelect(row,e.currentTarget,index)}>
          <span className="cockpit-alert-text"><strong>{row.title}</strong>{row.due_date&&<small>{dateLabel(row.due_date)}</small>}</span>
          <span className="cockpit-alert-status" data-status={row.kind} data-severity={row.severity}>{label}</span><span className="cockpit-alert-arrow" aria-hidden="true">›</span>
        </button></li>;
      })}</ul>
      <Pagination offset={offset} total={page.total} limit={limit} disabled={!!target} onChange={onPage}/></>}
  </section>;
}
