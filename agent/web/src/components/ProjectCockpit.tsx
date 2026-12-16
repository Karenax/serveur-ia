import { useCallback, useEffect, useRef, useState } from 'react';
import { cockpitApi, deadlineKindLabels, displayHours, pointageCaption, type CockpitAlert, type CockpitDocument, type CockpitStructure, type DashboardMilestone } from '../lib/projectCockpit';
import { planningApi, taskStatusLabels, workflowLabels, type ItemDetail, type ItemPage, type PlanningMilestone, type PlanningTask } from '../lib/projectPlanning';
import { documentLabels, type DeliverableFocus } from '../lib/projectDeliverables';
import { workspaceApi, type WorkspaceMeeting } from '../lib/workspaceApi';
import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { TaskEditor, focusPlanning, message } from './PlanningTasksPanel';
import { MilestoneEditor } from './PlanningMilestonesPanel';
import { Pagination } from './IdentityPickers';
import { ErrorState, LoadingState } from './Ui';
import { Icon } from '../os/icons';
import './project-cockpit.css';
import { ProjectKnowledgePanel } from './ProjectKnowledgePanel';
import { ProjectProgressPanel } from './ProjectProgressPanel';

type Props={projectId:string;active?:boolean;revision?:number;onSaved:()=>void;followupOptions?:number;
  onOpenDeliverable:(focus:Omit<DeliverableFocus,'requestId'>,trigger?:HTMLButtonElement)=>void;onOpenPlanning:()=>void;onOpenCdc:()=>void;onOpenDateProposal?:(id:string,trigger:HTMLButtonElement)=>void;
  responsibleName?:string|null;onOpenIdentity?:()=>void;onOpenMilestones?:(milestoneId?:string,trigger?:HTMLButtonElement)=>void;
  onOpenMeeting?:(id:string,trigger?:HTMLButtonElement)=>void;onOpenTask?:(id:string,trigger?:HTMLButtonElement)=>void};
type Context={id:string;title:string;past?:boolean}|null;
type Inspection={kind:'task';data:ItemDetail<PlanningTask>}|{kind:'milestone';data:ItemDetail<PlanningMilestone>;workflow:{code:string;title:string}[]};
type Target={kind:'task'|'milestone'|'create';id:string;title:string;milestone:Context};
const localDate=new Intl.DateTimeFormat('fr-FR',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});
function dateLabel(value?:string) {
  if(!value)return 'À renseigner';
  if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return value;
  const date=new Date(value+'T00:00:00Z');
  return Number.isNaN(date.getTime())?value:localDate.format(date);
}
const alertLabels:Record<string,string>={overdue:'En retard',blocked:'Bloqué',document_review:'Document à revoir',date_proposal:'Date à décider',cdc_review:'CDC à confirmer',open_point:'Point ouvert'};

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
function Cockpit({projectId,active=true,revision,onSaved,followupOptions,onOpenDeliverable,onOpenPlanning,onOpenCdc,responsibleName,onOpenIdentity,onOpenMilestones,onOpenMeeting,onOpenTask,onOpenDateProposal}:Props) {
  const [search,setSearch]=useState(''),[past,setPast]=useState(true),[offset,setOffset]=useState(0),[layer,setLayer]=useState<'all'|'tasks'|'documents'>('all');
  const [compact,setCompact]=useState(true);
  const [selectedContext,setContext]=useState<Context|undefined>(undefined),[tick,setTick]=useState(0),[inspection,setInspection]=useState<Inspection|null>(null);
  const [target,setTarget]=useState<Target|null>(null);
  const root=useRef<HTMLElement>(null),inspector=useRef<HTMLElement>(null),origin=useRef<HTMLButtonElement|null>(null);
  const returnToOrigin=useRef(false),filtered=useDebouncedValue(search);
  useEffect(()=>setOffset(0),[filtered]);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.structure(projectId,{search:filtered,show_past:past,offset,limit:25,signal}),[projectId,filtered,past,offset,tick,revision]);
  const graph=useRead(active,load);
  const loadMeetings=useCallback((signal:AbortSignal)=>workspaceApi.meetings({project_id:projectId,limit:50},signal,true),[projectId]);
  const meetings=useRead(active&&!!onOpenMeeting,loadMeetings);
  const reports=meetings.data?.items.filter(row=>row.project_id===projectId&&row.status==='published'&&row.meeting_id)??[];
  const recentDecision=reports.find(row=>row.decisions?.trim());
  const milestones=graph.data?.items;
  const defaultMilestone=milestones?.find(row=>row.id===graph.data?.current_milestone?.id)
    ?? milestones?.find(row=>row.workflow_status==='open') ?? milestones?.[0];
  const context=selectedContext===undefined ? (defaultMilestone||null) : selectedContext;
  const selectedMilestone=milestones?.find(row=>row.id===context?.id);
  function showPast(checked:boolean) {
    setPast(checked);
    setOffset(0);
    if(!checked&&selectedContext&&(selectedMilestone?.past??selectedContext.past))setContext(undefined);
  }
  const relatedActive=active&&!!graph.data;
  const loadInspector=useCallback(async(signal:AbortSignal):Promise<Inspection>=>{
    if(!target)throw new Error('Choisir un élément à consulter.');
    if(target.kind==='task')return {kind:'task',data:await planningApi.task(projectId,target.id,signal)};
    const info=await planningApi.info(projectId,signal);
    if(target.kind==='milestone'){
      const data=await planningApi.milestone(projectId,target.id,signal);
      if(data.revision!==info.revision)throw new Error('Le projet a changé. Relancer le chargement de cet élément.');
      return {kind:'milestone',data,workflow:info.workflow};
    }
    const item:PlanningTask={id:'',title:'',status:'todo',due_date:'',parent_id:null,milestone_id:target.milestone?.id??null,
      responsible_id:null,template_id:null,template_key:null,priority:'normal',start_date:'',end_date:'',planned_hours:0,design:false,manufacturing:false,comment:'',active:true};
    return {kind:'task',data:{item,revision:info.revision,can_edit:info.can_edit,milestone:target.milestone}};
  },[projectId,target]);
  const detail=useRead(active&&!!target&&!inspection,loadInspector);
  useEffect(()=>{if(target&&detail.data&&!inspection)setInspection(detail.data);},[target,detail.data,inspection]);
  useEffect(()=>{if(target&&!inspection&&active)focusPlanning(inspector.current);},[target,inspection,active]);
  useEffect(()=>{
    if(!active||!returnToOrigin.current)return;
    returnToOrigin.current=false;
    const container=root.current,pressed=origin.current;
    if(!container||!pressed)return;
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
  function select(kind:Target['kind'],id:string,title:string,trigger:HTMLButtonElement) {
    if(locked)return;
    returnToOrigin.current=false;
    origin.current=trigger;
    setTarget({kind,id,title,milestone:kind==='create'&&context?.id!=='unassigned'?context:null});
  }
  function close() {returnToOrigin.current=true;setTarget(null);setInspection(null);}
  function saved() {close();setTick(value=>value+1);onSaved();}
  function refresh() {setTick(value=>value+1);}
  function navigateFrom(trigger:HTMLButtonElement,open:()=>void) {
    origin.current=trigger;
    returnToOrigin.current=true;
    open();
  }
  function openDocument(id:string,trigger:HTMLButtonElement,milestone:Context=null) {
    navigateFrom(trigger,()=>onOpenDeliverable({deliverableId:id,checkId:'',milestoneId:milestone?.id??'',milestoneTitle:milestone?.title??'la synthèse',version:null,origin:'cockpit'},trigger));
  }
  function openMeeting(report:WorkspaceMeeting,trigger:HTMLButtonElement) {
    const id=report.meeting_id;
    if(id&&onOpenMeeting)navigateFrom(trigger,()=>onOpenMeeting(id,trigger));
  }
  function inspectAlert(row:CockpitAlert,trigger:HTMLButtonElement) {
    if(row.entity_kind==='task'||row.entity_kind==='milestone')select(row.entity_kind,row.id,row.title,trigger);
    else if(row.entity_kind==='deliverable')openDocument(row.id,trigger);
    else if(row.entity_kind==='candidate') {
      if(onOpenDateProposal)navigateFrom(trigger,()=>onOpenDateProposal(row.id,trigger));
      else onOpenPlanning();
    }
    else onOpenCdc();
  }
  const currentMilestone=graph.data?.current_milestone;
  return <section ref={root} tabIndex={-1} className={`project-cockpit${compact?' compact':''}`} aria-label="Vue d’ensemble du projet">
    {graph.error&&<ErrorState message={graph.error} retry={graph.retry}/>}
    {graph.loading&&!graph.data&&<LoadingState label="Chargement des indicateurs et des jalons"/>}
    {graph.data&&<CockpitSummary data={graph.data} responsibleName={responsibleName} onOpenIdentity={onOpenIdentity}
      onOpenMilestone={!locked&&onOpenMilestones?(id,trigger)=>navigateFrom(trigger,()=>onOpenMilestones(id,trigger)):undefined}/>}

    <div className={`cockpit-workbench${locked?' with-inspector':''}`}>
      <CockpitAlerts projectId={projectId} active={active} tick={tick} revision={revision} graphRevision={graph.data?.revision}
        target={target} onSelect={inspectAlert} onRefresh={refresh}/>
      {target?<aside ref={inspector} className="cockpit-inspector" tabIndex={-1} aria-label={target.kind==='create'?'Nouvelle tâche':`Détail · ${target.title}`}>
        {!inspection&&<>
          {detail.error?<ErrorState message={detail.error} retry={detail.retry}/>:<LoadingState label="Chargement du détail"/>}
          <button type="button" className="button secondary" onClick={close}>Fermer le détail</button>
        </>}
        {inspection?.kind==='task'&&<>
          <TaskEditor initial={inspection.data} projectId={projectId} onSaved={saved} onCancel={close}/>
          {!!inspection.data.item.id&&<TaskRelations detail={inspection.data} projectId={projectId} active={active} tick={tick} revision={revision}
            reports={reports} onOpenMeeting={openMeeting} onOpenDocument={openDocument} onRefresh={refresh}
            onOpenTask={onOpenTask?(id,trigger)=>navigateFrom(trigger,()=>onOpenTask(id,trigger)):undefined}
            onOpenMilestone={onOpenMilestones?(id,trigger)=>navigateFrom(trigger,()=>onOpenMilestones(id,trigger)):undefined}/>}
        </>}
        {inspection?.kind==='milestone'&&<MilestoneEditor initial={inspection.data} workflow={inspection.workflow} projectId={projectId} active={active} onSaved={saved} onCancel={close} onOpenDeliverable={onOpenDeliverable}/>}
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
      <summary>Jalons, tâches et livrables</summary>
    <div className="cockpit-controls">
      <label className="cockpit-search">Filtrer les jalons, tâches et livrables<input type="search" className="input" value={search} maxLength={200} placeholder="Nom ou mot-clé…" onChange={e=>setSearch(e.target.value)}/></label>
      <details className="discrete-icon-menu icon-menu-details"><summary className="discrete-icon-summary icon-menu-summary" aria-label="Options d’affichage" title="Options d’affichage"><Icon name="sliders" size={16} /><span className="sr-only">Options d’affichage</span></summary><div className="cockpit-filter-menu icon-menu-popover">
        <label>Afficher<select className="input" value={layer} onChange={e=>setLayer(e.target.value as typeof layer)}><option value="all">Tâches et livrables</option><option value="tasks">Tâches</option><option value="documents">Livrables</option></select></label>
        <label className="identity-checkbox"><input type="checkbox" checked={past} onChange={e=>showPast(e.target.checked)}/>Inclure les jalons passés</label>
        <label className="identity-checkbox"><input type="checkbox" checked={compact} onChange={e=>setCompact(e.target.checked)}/>Vue compacte</label>
        <button type="button" className="button secondary sm" disabled={!active} onClick={refresh}>Actualiser la vue</button>
        <button type="button" className="button secondary sm" disabled={locked} onClick={()=>{setSearch('');setPast(true);setCompact(true);setLayer('all');setContext(undefined);setOffset(0);root.current?.focus({preventScroll:true});}}>Réinitialiser l’affichage</button>
      </div></details>
      {!past&&!filtered&&graph.data&&graph.data.milestones_total>0&&graph.data.total===graph.data.milestones_total&&<p className="cockpit-filter-feedback" role="status">Aucun jalon passé à masquer.</p>}
    </div>

    <div className="cockpit-secondary">
      {graph.data&&<section className="cockpit-milestones" aria-label="Parcours des jalons"><div className="cockpit-heading">
        <h3>Jalons</h3>
        <div className="cockpit-contexts"><button type="button" className={`button ${!context?'primary':'secondary'} sm`} aria-pressed={!context} disabled={locked} onClick={()=>setContext(null)}>Tout le projet</button>
          <button type="button" className={`button ${context?.id==='unassigned'?'primary':'secondary'} sm`} aria-pressed={context?.id==='unassigned'} disabled={locked} onClick={()=>setContext({id:'unassigned',title:'Sans jalon'})}>Sans jalon · {graph.data.unassigned_tasks} {graph.data.unassigned_tasks===1?'tâche':'tâches'} · {graph.data.unassigned_deliverables} {graph.data.unassigned_deliverables===1?'livrable':'livrables'}</button>
        </div></div>
        {!graph.data.items.length&&<p className="cockpit-empty">{filtered?'Aucun jalon lié à cette recherche. Les éléments sans jalon restent accessibles ci-dessous.'
          :!past&&graph.data.milestones_total?'Aucun jalon avec ce filtre.':'Aucun jalon dans ce projet.'}</p>}
        <ol className="cockpit-spine">{graph.data.items.map(row=><li key={row.id} className={`cockpit-phase ${row.workflow_status}${context?.id===row.id?' selected':''}`}>
          <button type="button" className="cockpit-node" aria-label={`Sélectionner le jalon ${row.title}`} aria-pressed={context?.id===row.id} disabled={locked} onClick={()=>setContext({id:row.id,title:row.title,past:row.past})}>
            <strong>{row.title}</strong><span>{workflowLabels[row.workflow_status]}{currentMilestone?.id===row.id&&row.workflow_status!=='open'?' · Jalon courant':''}</span></button></li>)}</ol>
        <Pagination offset={offset} total={graph.data.total} limit={25} disabled={locked} onChange={setOffset}/></section>}
      {graph.data&&<section className="cockpit-relationships" aria-label="Éléments liés"><div className="cockpit-heading"><h3>{context?.title||'Éléments de tout le projet'}</h3>
        <div className="cockpit-actions">
          {selectedMilestone&&<button type="button" className="button secondary sm" data-cockpit-focus={`milestone:${selectedMilestone.id}`} disabled={locked} onClick={e=>select('milestone',selectedMilestone.id,selectedMilestone.title,e.currentTarget)}>Dates et détail</button>}
          {graph.data.can_edit&&<button type="button" className="button primary sm" data-cockpit-focus={`create:${context?.id??'all'}`} disabled={locked||graph.loading} onClick={e=>select('create','',context?.title||'Tout le projet',e.currentTarget)}>Créer une tâche{context&&context.id!=='unassigned'?' sur ce jalon':''}</button>}
        </div></div>
        {selectedMilestone&&<MilestoneDates row={selectedMilestone}/>}
        <div className="cockpit-layers">{layer!=='documents'&&<RelatedTasks key={`t-${context?.id||'all'}-${filtered}`} projectId={projectId} active={relatedActive} context={context} search={filtered} tick={tick} revision={revision} graphRevision={graph.data?.revision} locked={locked} onSelect={(id,title,trigger)=>select('task',id,title,trigger)} onRefresh={refresh}/>}
          {layer!=='tasks'&&<RelatedDocuments key={`d-${context?.id||'all'}-${filtered}`} projectId={projectId} active={relatedActive} context={context} search={filtered} tick={tick} revision={revision} graphRevision={graph.data?.revision} locked={locked} onSelect={(id,milestoneIds,trigger)=>openDocument(id,trigger,context&&milestoneIds.includes(context.id)?context:null)} onRefresh={refresh}/>}</div></section>}
    </div>
    </details>
    <ProjectKnowledgePanel key={projectId} projectId={projectId} active={active}/>
    <ProjectProgressPanel key={projectId} projectId={projectId} active={active} openOptions={followupOptions}/>
    </div>
  </section>;
}

type RelationLink=(id:string,trigger:HTMLButtonElement)=>void;
function TaskRelations({detail,projectId,active,tick,revision,reports,onOpenMeeting,onOpenTask,onOpenMilestone,onOpenDocument,onRefresh}:{
  detail:ItemDetail<PlanningTask>;projectId:string;active:boolean;tick:number;revision?:number;reports:WorkspaceMeeting[];
  onOpenMeeting:(report:WorkspaceMeeting,trigger:HTMLButtonElement)=>void;onOpenTask?:RelationLink;onOpenMilestone?:RelationLink;
  onOpenDocument:(id:string,trigger:HTMLButtonElement,milestone:Context)=>void;onRefresh:()=>void;
}) {
  const {item,parent,milestone}=detail;
  const linkedReports=reports.filter(report=>report.actions.some(action=>action.task_id===item.id));
  if(!parent&&!milestone&&!linkedReports.length)return null;
  return <section className="cockpit-task-relations cockpit-layer" aria-label="Éléments liés à la tâche">
    <h4>Éléments liés à la tâche</h4>
    <ul className="cockpit-item-list">
      {parent&&<li>{onOpenTask?<button type="button" data-cockpit-focus={`parent:${parent.id}`} aria-label={`Tâche parente · ${parent.title}`} onClick={e=>onOpenTask(parent.id,e.currentTarget)}><strong>{parent.title}</strong><span>Tâche parente</span></button>:<span>Tâche parente · {parent.title}</span>}</li>}
      {milestone&&<li>{onOpenMilestone?<button type="button" data-cockpit-focus={`attached-milestone:${milestone.id}`} aria-label={`Jalon de rattachement · ${milestone.title}`} onClick={e=>onOpenMilestone(milestone.id,e.currentTarget)}><strong>{milestone.title}</strong><span>Jalon de rattachement</span></button>:<span>Jalon de rattachement · {milestone.title}</span>}</li>}
      {linkedReports.map(report=><li key={report.id}><button type="button" data-cockpit-focus={`linked-report:${report.id}`} aria-label={`Compte rendu · ${report.title}`} onClick={e=>onOpenMeeting(report,e.currentTarget)}><strong>{report.title}</strong><span>Compte rendu{report.date&&` · ${dateLabel(report.date)}`}</span></button></li>)}
    </ul>
    {milestone&&<RelatedDocuments projectId={projectId} active={active} tick={tick} revision={revision} graphRevision={revision} context={milestone} search="" locked={false}
      title="Livrables du jalon" onSelect={(id,milestoneIds,trigger)=>onOpenDocument(id,trigger,milestoneIds.includes(milestone.id)?milestone:null)} onRefresh={onRefresh}/>}
  </section>;
}

function MilestoneDates({row}:{row:Partial<Pick<DashboardMilestone,"contractual_date"|"forecast_date"|"actual_date">>}) {
  return <dl className="cockpit-dates"><div><dt>Contractuel</dt><dd>{dateLabel(row.contractual_date)}</dd></div><div><dt>Prévisionnel</dt><dd>{dateLabel(row.forecast_date)}</dd></div><div><dt>Réel</dt><dd>{dateLabel(row.actual_date)}</dd></div></dl>;
}

function CockpitSummary({data,responsibleName,onOpenIdentity,onOpenMilestone}:{data:CockpitStructure;responsibleName?:string|null;onOpenIdentity?:()=>void;onOpenMilestone?:(id:string,trigger:HTMLButtonElement)=>void}) {
  const {current_milestone:milestone,tasks,hours,dashboard}=data;
  const responsible=responsibleName??(responsibleName===undefined&&onOpenIdentity?'Chargement…':'À renseigner');
  if (dashboard) {
    const {tasks, progress, hours, current_milestone:current, next_deadline:next}=dashboard;
    const milestoneLink=(entry:DashboardMilestone, name:string, detail?:string) =>
      onOpenMilestone?<button type="button" className="cockpit-link" data-cockpit-focus={`${name}:${entry.id}`}
        aria-label={`Ouvrir le jalon ${entry.title}${detail?` · ${detail}`:''}`} onClick={event=>onOpenMilestone(entry.id,event.currentTarget)}><strong>{entry.title}</strong></button>
        :<strong>{entry.title}</strong>;
    return <section className="cockpit-summary" aria-label="Indicateurs du projet">
      <dl className="cockpit-priorities">
        <div><dt>Tâches en retard</dt><dd className={tasks.overdue?'cockpit-urgent':undefined}><strong>{tasks.overdue}</strong></dd>
          <dt>Tâches bloquées</dt><dd className={tasks.blocked?'cockpit-urgent':undefined}><strong>{tasks.blocked}</strong></dd></div>
        <div><dt>Jalon en cours</dt><dd>{current ? milestoneLink(current,'current-milestone') : 'Aucun jalon ouvert'}</dd>
          {current&&<dd><details className="cockpit-date-detail"><summary>Dates du jalon</summary><MilestoneDates row={current}/></details></dd>}</div>
        <div><dt>Prochaine échéance</dt><dd>{next ? <>
          {milestoneLink(next,'next-deadline',dateLabel(next.due_date))}
          <span>{dateLabel(next.due_date)} · {deadlineKindLabels[next.date_kind]}</span>
        </> : 'Aucune échéance renseignée à venir'}</dd></div>
        <div><dt>Responsable</dt><dd>{onOpenIdentity?<button type="button" className="cockpit-link" onClick={onOpenIdentity}
          aria-label={`Fiche et équipe · Responsable : ${responsible}`}><strong>{responsible}</strong></button>:<strong>{responsible}</strong>}</dd>
          <dt>Situation du planning</dt><dd><span>Au {dateLabel(dashboard.as_of_date)}</span></dd></div>
      </dl>
      <div className="cockpit-metrics">
        <div className="cockpit-progress"><strong>{progress===null ? 'Aucune tâche à compter' : `${progress} %`}</strong>
          {progress!==null&&<><span>{tasks.done} / {tasks.total} tâches terminées</span>
            <progress max={100} value={progress} aria-label="Avancement des tâches"/></>}</div>
        <div><strong>{hours.consumed===null ? 'Consommation inconnue' : `${displayHours(hours.consumed)} consommées`}</strong>
          {hours.provisional!==null&&hours.provisional>0&&` · dont ${displayHours(hours.provisional)} provisoires`}<br/>
          <small>{pointageCaption(hours.source_health,dateLabel)}</small></div>
        <div>{hours.budget===null ? 'Charge prévue inconnue' : `${displayHours(hours.budget)} prévues${hours.budget_origin==='cdc'?' (estimation du CDC)':hours.budget_origin==='tdao'?' (TDAO)':''}`}
          <br/><strong>{hours.remaining===null ? 'Reste à faire non estimé' : `Reste à faire : ${displayHours(hours.remaining)}`}</strong>
          {hours.balance!==null&&` · solde ${displayHours(hours.balance)}`}
          {hours.overrun!==null&&hours.overrun>0&&` · dépassement ${displayHours(hours.overrun)}`}
          {hours.balance_reason==='incomplete_hours'&&<small> · solde indisponible sur pointages incomplets</small>}</div>
        <span>{data.deliverables_total} {data.deliverables_total===1?'livrable':'livrables'}</span>
      </div>
    </section>;
  }
  const due=milestone&&(milestone.forecast_date||milestone.due_date||milestone.contractual_date);
  const planned=hours.initial_hours?`${hours.initial_hours} h prévues`:'Charge prévue non renseignée';
  const remaining=hours.initial_hours||hours.consumed_hours||hours.remaining_mode==='reestimated'?`${hours.raf} h restantes`:'Reste à estimer';
  return <section className="cockpit-summary" aria-label="Indicateurs du projet">
    <dl className="cockpit-priorities">
      <div><dt>{tasks.overdue===1?'Tâche en retard':'Tâches en retard'}</dt><dd className={tasks.overdue?'cockpit-urgent':undefined}><strong>{tasks.overdue}</strong></dd></div>
      <div><dt>{tasks.blocked===1?'Tâche bloquée':'Tâches bloquées'}</dt><dd className={tasks.blocked?'cockpit-urgent':undefined}><strong>{tasks.blocked}</strong></dd></div>
      <div><dt>Échéance du jalon</dt><dd>
        {onOpenMilestone&&milestone?<button type="button" className="cockpit-link" data-cockpit-focus={`current-milestone:${milestone.id}`} aria-label={`${dateLabel(due||undefined)} · ${milestone.title} · Ouvrir le jalon`} onClick={e=>onOpenMilestone(milestone.id,e.currentTarget)}><strong>{dateLabel(due||undefined)}</strong><span>{milestone.title}</span></button>
          :milestone?<><strong>{dateLabel(due||undefined)}</strong><span>{milestone.title}</span></>:<strong>Aucun jalon en cours</strong>}
      </dd></div>
      <div><dt>Responsable</dt><dd>
        {onOpenIdentity?<button type="button" className="cockpit-link" onClick={onOpenIdentity} aria-label={`Fiche et équipe · Responsable : ${responsible}`}><strong>{responsible}</strong></button>:<strong>{responsible}</strong>}
      </dd></div>
    </dl>
    <div className="cockpit-metrics">
      <div className="cockpit-progress"><strong>{tasks.total?`${data.progress} %`:'Aucun planning'}</strong>
        <span>{tasks.done} / {tasks.total} {tasks.total===1?'tâche terminée':'tâches terminées'}</span>
        {tasks.total>0&&<progress max={100} value={data.progress} aria-label="Avancement des tâches"/>}</div>
      <div><strong>{remaining}</strong> · {planned} · {hours.consumed_hours} h consommées
        {hours.remaining_mode==='reestimated'?' · Réestimé':''}{hours.overrun_hours>0?` · ${hours.overrun_hours} h dépassées`:''}</div>
      <span>{data.deliverables_total} {data.deliverables_total===1?'livrable':'livrables'}</span>
    </div>
  </section>;
}
type LayerProps={projectId:string;active:boolean;context:Context;search:string;tick:number;revision?:number;graphRevision?:number;locked:boolean;onRefresh:()=>void};
const contextOptions=(context:Context)=>({milestone_id:context&&context.id!=='unassigned'?context.id:null,unassigned:context?.id==='unassigned'});
function RevisionState({page,revision,onRefresh}:{page:{revision:number}|null;revision?:number;onRefresh:()=>void}) {return page&&revision!==undefined&&page.revision!==revision?<ErrorState message="Le projet a changé entre le chargement des jalons et de cette liste." retry={onRefresh}/>:null;}
function RelatedTasks(props:LayerProps&{onSelect:(id:string,title:string,trigger:HTMLButtonElement)=>void}) {
  const [offset,setOffset]=useState(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.tasks(props.projectId,{...contextOptions(props.context),search:props.search,offset,limit:20,signal}),[props.projectId,props.context,props.search,offset,props.tick,props.revision]);
  const state=useRead(props.active,load),page=state.data,stale=page&&props.graphRevision!==undefined&&page.revision!==props.graphRevision;
  return <section className="cockpit-layer" aria-label="Tâches liées"><h4>Tâches{page&&!stale?` · ${page.total}`:''}</h4>{state.loading&&!page&&<LoadingState label="Chargement des tâches"/>}{state.error&&<ErrorState message={state.error} retry={state.retry}/>}
    <RevisionState page={page} revision={props.graphRevision} onRefresh={props.onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucune tâche dans cette sélection.</p>}<ul className="cockpit-item-list">{page.items.map(row=><li key={row.id}><button type="button" data-cockpit-focus={`task:${row.id}`} aria-label={`Consulter la tâche ${row.title}`} disabled={props.locked} onClick={e=>props.onSelect(row.id,row.title,e.currentTarget)}><strong>{row.title}</strong><span>{taskStatusLabels[row.status]} · {row.planned_hours} h{row.end_date?` · ${dateLabel(row.end_date)}`:''}{row.responsible_name?` · ${row.responsible_name}`:''}</span>{row.parent_title&&<small>Groupe : {row.parent_title}</small>}</button></li>)}</ul>
      <Pagination offset={offset} total={page.total} limit={20} disabled={props.locked} onChange={setOffset}/></>}
  </section>;
}
function RelatedDocuments(props:LayerProps&{title?:string;onSelect:(id:string,milestoneIds:string[],trigger:HTMLButtonElement)=>void}) {
  const [offset,setOffset]=useState(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.documents(props.projectId,{...contextOptions(props.context),search:props.search,offset,limit:20,signal}),[props.projectId,props.context,props.search,offset,props.tick,props.revision]);
  const state=useRead<ItemPage<CockpitDocument>>(props.active,load),page=state.data,stale=page&&props.graphRevision!==undefined&&page.revision!==props.graphRevision;
  return <section className="cockpit-layer" aria-label={props.title||'Livrables liés'}><h4>{props.title||'Livrables'}{page&&!stale?` · ${page.total}`:''}</h4>{state.loading&&!page&&<LoadingState label="Chargement des livrables"/>}{state.error&&<ErrorState message={state.error} retry={state.retry}/>}
    <RevisionState page={page} revision={props.graphRevision} onRefresh={props.onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucun livrable dans cette sélection.</p>}<ul className="cockpit-item-list">{page.items.map(row=><li key={row.id}><button type="button" data-cockpit-focus={`${props.title?'attached-document':'document'}:${row.id}`} aria-label={`Consulter le livrable ${row.title}`} disabled={props.locked} onClick={e=>props.onSelect(row.id,row.milestone_ids,e.currentTarget)}><strong>{row.title}</strong><span>{documentLabels[row.document_status]} · {row.milestone_ids.length} {row.milestone_ids.length===1?'jalon lié':'jalons liés'}</span></button></li>)}</ul>
      <Pagination offset={offset} total={page.total} limit={20} disabled={props.locked} onChange={setOffset}/></>}
  </section>;
}
function CockpitAlerts({projectId,active,tick,revision,graphRevision,target,onSelect,onRefresh}:{projectId:string;active:boolean;tick:number;revision?:number;graphRevision?:number;target:Target|null;onSelect:(row:CockpitAlert,trigger:HTMLButtonElement)=>void;onRefresh:()=>void}) {
  const [offset,setOffset]=useState(0);
  const load=useCallback((signal:AbortSignal)=>cockpitApi.alerts(projectId,{offset,limit:10,signal}),[projectId,offset,tick,revision]);
  const state=useRead(active,load),page=state.data,stale=page&&graphRevision!==undefined&&page.revision!==graphRevision;
  return <section className="cockpit-alerts" aria-label="Points à traiter"><h3>Points à traiter{page&&!stale?` · ${page.total}`:''}</h3>
    {state.loading&&!page&&<LoadingState label="Chargement des alertes"/>}{state.error&&<ErrorState message={state.error} retry={state.retry}/>}
    <RevisionState page={page} revision={graphRevision} onRefresh={onRefresh}/>
    {page&&!stale&&<>{!page.items.length&&<p>Aucun point à traiter.</p>}<ul className="cockpit-alert-list">{page.items.map(row=>{
        const label=row.kind==='blocked'&&row.entity_kind==='task'?'Bloquée':alertLabels[row.kind]??'À vérifier';
        const selected=target?.kind===row.entity_kind&&target?.id===row.id;
        return <li key={`${row.kind}-${row.id}`}><button type="button" data-cockpit-focus={`alert:${row.kind}:${row.id}`} aria-label={`${label} · ${row.title}`} aria-current={selected||undefined} disabled={!!target} onClick={e=>onSelect(row,e.currentTarget)}>
          <span className="cockpit-alert-text"><strong>{row.title}</strong>{row.due_date&&<small>{dateLabel(row.due_date)}</small>}</span>
          <span className="cockpit-alert-status" data-status={row.kind} data-severity={row.severity}>{label}</span><span className="cockpit-alert-arrow" aria-hidden="true">›</span>
        </button></li>;
      })}</ul>
      <Pagination offset={offset} total={page.total} limit={10} disabled={!!target} onChange={setOffset}/></>}
  </section>;
}
