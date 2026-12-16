import { useEffect, useRef, useState } from 'react';
import { projectAutonomyApi, type AutonomyMode, type ProactivityLevel, type ProjectAutonomy } from '../lib/projectAutonomy';
import { errorMessage } from './workspaceViewUtils';
import './project-followup.css';

const levels:Record<ProactivityLevel,{label:string;help:string}> = {
  silent:{label:'Silencieux',help:'Les questions restent consultables sur demande dans la conversation.'},
  discreet:{label:'Discret',help:'Une question prioritaire par point quotidien.'},
  balanced:{label:'Équilibré',help:'Jusqu’à trois questions par point quotidien.'},
  sustained:{label:'Soutenu',help:'Jusqu’à cinq questions par point, deux fois par jour si nécessaire.'},
};

export function ProjectProgressPanel({projectId,active,openOptions}:{projectId:string;active:boolean;openOptions?:number}) {
  const [data,setData]=useState<ProjectAutonomy|null>(null);
  const [mode,setMode]=useState<AutonomyMode|null>(null);
  const [level,setLevel]=useState<ProactivityLevel|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [notice,setNotice]=useState('');
  const [reload,setReload]=useState(0);
  const options=useRef<HTMLDetailsElement>(null);
  const handledOptions=useRef(0);
  const command=useRef<AbortController|null>(null);
  const chosenLevel=level??data?.proactivity?.level;
  useEffect(()=>{
    if(!active)return;
    const request=new AbortController();
    void projectAutonomyApi.read(projectId,request.signal)
      .then(value=>{if(!request.signal.aborted)setData(value);})
      .catch(cause=>{if(!request.signal.aborted){setData(null);setError(errorMessage(cause));}});
    return()=>request.abort();
  },[active,projectId,reload]);
  useEffect(()=>()=>{command.current?.abort();},[]);
  useEffect(()=>{
    if(!active||!options.current||!openOptions||handledOptions.current===openOptions)return;
    handledOptions.current=openOptions;
    options.current.open=true;
    options.current.querySelector('summary')?.focus();
  },[active,openOptions]);

  async function save(change:'level'|'mode'|'pause') {
    if(!data?.can_control||command.current)return;
    const controller=new AbortController();
    command.current=controller;setBusy(true);setError('');setNotice('');
    try {
      if(change==='level'&&data.proactivity&&level){
        const updated=await projectAutonomyApi.setLevel(projectId,{level,revision:data.proactivity.revision},controller.signal);
        if(!controller.signal.aborted){setData({...data,proactivity:updated});setLevel(null);setNotice('Niveau enregistré.');}
      }else if(change!=='level'){
        const action=change==='mode'&&mode?{action:'policy' as const,mode,revision:data.revision}:
          {action:data.paused?'resume' as const:'pause' as const,revision:data.revision};
        const updated=await projectAutonomyApi.change(projectId,action,controller.signal);
        if(!controller.signal.aborted){setData(updated);setMode(null);setNotice('Réglage enregistré.');}
      }
    }catch(cause){if(!controller.signal.aborted){setError(errorMessage(cause));setReload(value=>value+1);}}
    finally{if(command.current===controller)command.current=null;if(!controller.signal.aborted)setBusy(false);}
  }

  return <section className="cockpit-layer project-followup" aria-label="Suivi du projet avec Kiara">
    {error&&<p role="alert">{error} <button type="button" className="button secondary sm" onClick={()=>{setError('');setReload(value=>value+1);}}>Réessayer</button></p>}
    <details ref={options} className="project-followup-options">
      <summary><strong>Réglages de Kiara</strong>
        <span>{!data?(error?'Suivi indisponible':'Chargement…'):data.paused?'En pause':data.mode==='off'?'Suivi automatique désactivé':
          !data.available?'Suivi indisponible':data.mode==='propose'?'Observation et propositions':'Observation'}</span>
      </summary>
      {notice&&<p role="status">{notice}</p>}
      {!data&&!error&&<p role="status">Chargement des réglages…</p>}
      {data&&<div className="planning-toolbar">
        <label>Mode de suivi<select className="input" value={mode??data.mode} disabled={busy||!data.can_control}
          onChange={event=>setMode(event.target.value as AutonomyMode)}>
          <option value="off">Désactivé</option><option value="observe">Observation</option><option value="propose">Observation et propositions</option>
        </select></label>
        {data.can_control&&<button type="button" className="button secondary sm" disabled={busy||!mode||mode===data.mode}
          onClick={()=>void save('mode')}>Enregistrer le mode</button>}
        {data.can_control&&(data.mode!=='off'||data.paused)&&<button type="button" className="button secondary sm" disabled={busy}
          onClick={()=>void save('pause')}>{data.paused?'Reprendre le suivi':'Mettre le suivi en pause'}</button>}
      </div>}
      {data&&chosenLevel&&<div className="planning-toolbar">
        <label>Niveau de proactivité<select className="input" value={chosenLevel} disabled={busy||!data.can_control}
          onChange={event=>setLevel(event.target.value as ProactivityLevel)}>
          {Object.entries(levels).map(([key,value])=><option key={key} value={key}>{value.label}</option>)}
        </select></label>
        {data.can_control&&<button type="button" className="button secondary sm" disabled={busy||!level||level===data.proactivity?.level}
          onClick={()=>void save('level')}>Enregistrer le niveau</button>}
        <small>{levels[chosenLevel].help}</small>
      </div>}
    </details>
  </section>;
}
