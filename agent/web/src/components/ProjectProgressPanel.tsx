import { useEffect, useRef, useState } from 'react';
import { displayHours, pointageCaption } from '../lib/projectCockpit';
import { projectAutonomyApi, type AutonomyMode, type AutonomyNote, type AutonomyProof, type AutonomyTarget, type ProjectAutonomy } from '../lib/projectAutonomy';
import { SourceInspector } from './SourceInspector';
import { dateLabel, errorMessage } from './workspaceViewUtils';

const labels:Record<string,string> = {
  queued:'Analyse prévue',waiting_idle:'Attend que le modèle soit libre',waiting_model:'Modèle indisponible',
  running:'Analyse en cours',paused:'En pause',ready:'Bilan disponible',partial:'Bilan partiel',waiting_budget:'Reprise prévue dans le budget de calcul',failed:'Analyse interrompue',
  cancelled:'Analyse annulée',off:'Autonomie désactivée',disabled:'Autonomie indisponible',
};
const sectionLabels:Record<AutonomyNote["sections"][number]["kind"],string> = {
  facts:'Faits nouveaux',decisions:'Décisions relevées',actions:'Actions signalées',risks:'Risques et blocages',
};
const targets:Record<AutonomyTarget,string> = {
  jalons:'Jalons',pilotage:'Synthèse',temps:'Pointages',documents:'Documents',
};
const formatTime=(value:string)=>{const date=new Date(value);return Number.isNaN(date.getTime())?'date non disponible':date.toLocaleString('fr-FR');};

function NoteView({note,openProof,onOpenArea,historical}:{note:AutonomyNote;openProof:(proof:AutonomyProof)=>void;
  onOpenArea?:(where:AutonomyTarget,trigger:HTMLButtonElement)=>void;historical?:boolean}) {
  const {metrics,coverage}=note;
  return <section className="cockpit-layer" aria-label={historical?'Ancienne note d’avancement':'Note d’avancement automatique'}>
    <p>{historical?'Version archivée · ':''}Observation du {formatTime(note.observation_at)}. Cette note ne remplace pas vos notes d’affaire.</p>
    {historical&&<p>{metrics.task_done} / {metrics.task_total} tâches terminées · {metrics.blocked} bloquées · {metrics.overdue} en retard.
      {' '}{metrics.consumed_hours===null?'Consommation inconnue':`${displayHours(metrics.consumed_hours)} consommées`}
      {metrics.source_health&&` · ${pointageCaption(metrics.source_health,dateLabel)}`}</p>}
    {(coverage.limited||coverage.failed>0)&&<p role="status">Analyse partielle : {coverage.processed} / {coverage.total} éléments examinés.</p>}
    {note.sections.map(section=>{
      const items=section.items.filter(item=>item.proofs.some(proof=>proof.source_id));
      return items.length>0&&<div key={section.kind}>
        <h4>{sectionLabels[section.kind]}</h4>
        <ul className="cockpit-item-list">{items.map(item=><li key={item.id}>
          <div>{item.text}</div>
          <div className="workspace-citations">{item.proofs.filter(proof=>proof.source_id).map((proof,index)=><button type="button"
            key={`${proof.source_id}:${proof.artifact_id??''}:${index}`} onClick={()=>openProof(proof)}>{proof.title||`Source ${index+1}`}</button>)}</div>
        </li>)}</ul>
      </div>;
    })}
    {note.questions.length>0&&<div><h4>Questions utiles</h4>
      <ul className="cockpit-item-list">{note.questions.map(item=><li key={item.id}>
        <span>{item.text}</span>{onOpenArea&&targets[item.target]&&<button type="button" className="cockpit-link"
          onClick={event=>onOpenArea(item.target,event.currentTarget)}>{targets[item.target]}</button>}
      </li>)}</ul>
    </div>}
  </section>;
}

export function ProjectProgressPanel({projectId,active,onOpenArea}:{projectId:string;active:boolean;
  onOpenArea?:(where:AutonomyTarget,trigger:HTMLButtonElement)=>void}) {
  const [data,setData]=useState<ProjectAutonomy|null>(null),[readError,setReadError]=useState(''),[actionError,setActionError]=useState('');
  const [busy,setBusy]=useState(false),[reload,setReload]=useState(0),[choice,setChoice]=useState<AutonomyMode|null>(null);
  const [historyOpen,setHistoryOpen]=useState(false),[history,setHistory]=useState<AutonomyNote[]|null>(null);
  const [historyError,setHistoryError]=useState(''),[selected,setSelected]=useState<AutonomyNote|null>(null);
  const [proof,setProof]=useState<AutonomyProof|null>(null);
  const readController=useRef<AbortController|null>(null),commandController=useRef<AbortController|null>(null);
  useEffect(()=>{
    if(!active||busy)return;
    let live=true,timer:number|undefined;
    const stop=()=>{window.clearTimeout(timer);readController.current?.abort();readController.current=null;};
    const read=async()=>{
      if(!live||document.hidden||readController.current)return;
      const controller=new AbortController();readController.current=controller;
      try{
        const result=await projectAutonomyApi.read(projectId,controller.signal);
        if(live&&!controller.signal.aborted){setData(result);setReadError('');}
      }
      catch(cause){
        if(live&&!controller.signal.aborted){
          // Do not display older evidence when it cannot be reauthorized.
          setData(null);setHistory(null);setSelected(null);setProof(null);setReadError(errorMessage(cause));
        }
      }
      finally{
        if(readController.current===controller){
          readController.current=null;
          if(live&&!document.hidden)timer=window.setTimeout(()=>void read(),20000);
        }
      }
    };
    const visibility=()=>{stop();if(!document.hidden)void read();};
    document.addEventListener('visibilitychange',visibility);
    void read();
    return()=>{live=false;stop();document.removeEventListener('visibilitychange',visibility);};
  },[projectId,active,busy,reload]);
  useEffect(()=>()=>{commandController.current?.abort();},[projectId]);
  useEffect(()=>{
    if(!active||!historyOpen||!data||readError)return;
    const controller=new AbortController();
    setHistory(null);setSelected(null);setProof(null);setHistoryError('');
    void projectAutonomyApi.history(projectId,controller.signal)
      .then(result=>{if(!controller.signal.aborted)setHistory(result.items);})
      .catch(cause=>{if(!controller.signal.aborted)setHistoryError(errorMessage(cause));});
    return()=>controller.abort();
  },[active,historyOpen,projectId,data?.note?.revision,data?.available,readError,reload]);
  useEffect(()=>{setProof(null);},[data?.available,data?.note?.revision]);
  async function act(action:'policy'|'pause'|'resume'|'refresh') {
    if(!active||commandController.current||!data?.can_control)return;
    if(action==='policy'&&(!choice||choice===data.mode))return;
    const controller=new AbortController();commandController.current=controller;
    readController.current?.abort();readController.current=null;
    setBusy(true);setActionError('');
    const revision=data.revision;
    try{
      const updated=await projectAutonomyApi.change(projectId,
        action==='policy' ? {action,revision,mode:choice!} : {action,revision},controller.signal);
      if(!controller.signal.aborted){setData(updated);if(action==='policy')setChoice(null);}
    }
    catch(cause){if(!controller.signal.aborted)setActionError(errorMessage(cause));}
    finally{if(commandController.current===controller){commandController.current=null;if(!controller.signal.aborted)setBusy(false);}}
  }
  return <section className="cockpit-layer" aria-label="Point d’avancement">
    <div className="cockpit-heading"><h3>Point d’avancement</h3>
      <span role="status">{!data ? (readError?'Indisponible':'Chargement du bilan…')
        : data.paused?'En pause':data.mode==='off'?'Autonomie désactivée':labels[data.status]??'Bilan indisponible'}</span>
    </div>
    {readError&&<p role="alert">{readError} <button type="button" className="button secondary sm" onClick={()=>setReload(value=>value+1)}>Réessayer</button></p>}
    {actionError&&<p role="alert">{actionError}</p>}
    {data?.stale&&<p className="planning-note">Le dernier bilan ne reflète pas encore toutes les modifications.</p>}
    {data?.note&&<NoteView note={data.note} openProof={setProof} onOpenArea={onOpenArea}/>}
    {data&&!data.note&&<p>{!data.available?'L’analyse automatique est indisponible sur ce serveur.':data.mode==='off'?'Vous pouvez activer l’observation pour préparer un bilan sans modifier le planning.':'Aucune note d’avancement consultable pour le moment.'}</p>}
    {data&&typeof data.review?.date_candidates==='number'&&data.review.date_candidates>0&&<div className="cockpit-heading">
      <strong>À décider</strong>
      {onOpenArea&&<button type="button" className="button secondary sm" onClick={event=>onOpenArea('jalons',event.currentTarget)}>
        {data.review.date_candidates===1?'Voir la date de jalon proposée':`Voir les dates proposées (${data.review.date_candidates})`}
      </button>}
    </div>}
    {data&&<details onToggle={event=>setHistoryOpen(event.currentTarget.open)}>
      <summary>Historique des notes automatiques</summary>
      {historyOpen&&<>
        {historyError?<p role="alert">{historyError}</p>:!history?<p role="status">Chargement de l’historique…</p>
          :!history.length?<p>Aucune version antérieure consultable.</p>
          :<ul className="cockpit-item-list">{history.map(note=><li key={note.revision}><button type="button" className="cockpit-link"
            onClick={()=>{setSelected(note);setProof(null);}}>Bilan du {formatTime(note.observation_at)}</button></li>)}</ul>}
        {selected&&<NoteView historical note={selected} openProof={setProof} onOpenArea={onOpenArea}/>}
      </>}
    </details>}
    {data?.can_control&&<details>
      <summary>Autonomie de ce projet</summary>
      <div className="planning-toolbar">
        <label>Mode <select value={choice??data.mode} className="input" disabled={busy}
          onChange={event=>setChoice(event.target.value as AutonomyMode)}>
          <option value="off">Désactivée</option><option value="observe">Observation</option><option value="propose">Observation et propositions de dates</option>
        </select></label>
        <button type="button" className="button secondary sm" disabled={busy||!choice||choice===data.mode} onClick={()=>void act('policy')}>Enregistrer le mode</button>
        {data.mode!=='off'&&<>
          <button type="button" className="button secondary sm" disabled={busy} onClick={()=>void act(data.paused?'resume':'pause')}>{data.paused?'Reprendre':'Mettre en pause'}</button>
          <button type="button" className="button secondary sm" disabled={busy||data.paused||!data.available} onClick={()=>void act('refresh')}>Demander une analyse</button>
        </>}
      </div>
    </details>}
    {proof&&<SourceInspector sourceId={proof.source_id} evidence={[{source_id:proof.source_id,title:proof.title,excerpt:proof.excerpt,locator:proof.locator}]} onClose={()=>setProof(null)}/>}
  </section>;
}
