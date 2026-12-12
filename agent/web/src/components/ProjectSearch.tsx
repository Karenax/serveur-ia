import {useEffect, useRef, useState, type FormEvent} from 'react';
import {Glyph, P} from '../os/icons';
import {api, type PortfolioRow} from '../lib/api';
import {notesApi} from '../lib/projectNotes';
import {searchEvidence} from '../lib/searchApi';
import {workspaceApi} from '../lib/workspaceApi';
import type {ProjectTab} from '../lib/workspaceNavigation';

type ProjectMatch = {id:string; title:string; kind:string; tab:ProjectTab; excerpt?:string; sourceId?:string};
type Result = {matches:ProjectMatch[]; partial:boolean; truncated:boolean};
const fold = (value:string) => value.toLocaleLowerCase('fr').normalize('NFD').replace(/\p{Diacritic}/gu,'');

async function findInProject(projectId:string,brainId:string|null|undefined,query:string,signal:AbortSignal,
  onResults:(result:Result)=>void) {
  const terms=fold(query).split(/\s+/);
  const matchesTitle=(item:{title:string})=>terms.every(term=>fold(item.title).includes(term));
  const lookups:Promise<ProjectMatch[]>[]=[
    api.detail(projectId).then(project=>[
      ...project.tasks.filter(matchesTitle).map(item=>({...item,kind:'Tâche',tab:'taches' as const})),
      ...project.milestones.filter(matchesTitle).map(item=>({...item,kind:'Jalon',tab:'jalons' as const})),
      ...project.deliverables.filter(matchesTitle).map(item=>({...item,kind:'Livrable',tab:'livrables' as const})),
    ]),
    notesApi.list(projectId,query,0,signal).then(page=>page.items.map(item=>({...item,kind:'Note',tab:'notes' as const}))),
    workspaceApi.meetings({project_id:projectId,q:query,limit:10},signal,true).then(page=>page.items.map(item=>({
      id:item.id,title:item.title,kind:'Compte rendu',tab:'reunions' as const,
    }))),
    brainId?searchEvidence({q:query,project_id:brainId,erp_project_id:projectId,source_type:'all',after:'',before:'',offset:0},signal).then(page=>
      page.items.filter(item=>item.project_id===brainId).map(item=>({
        id:item.id,title:item.title,kind:item.kind==='knowledge'?'Information':item.source_type==='email'?'Mail':'Source',
        tab:'connaissance' as const,excerpt:item.excerpt,sourceId:item.source_id??undefined,
      })),
    ):Promise.resolve([]),
  ];
  const matched:ProjectMatch[][]=lookups.map(()=>[]);
  let failures=0;
  const publish=()=>{
    if(signal.aborted)return;
    const matches=matched.flat();
    onResults({matches:matches.slice(0,40),partial:failures>0,truncated:matches.length>40});
  };
  await Promise.all(lookups.map(async (lookup,index)=>{
    try {matched[index]=await lookup;}
    catch {failures++;}
    if(matched.some(items=>items.length>0))publish();
  }));
  if(failures===lookups.length)throw new Error('Recherche indisponible');
  publish();
}

export function ProjectSearch({rows,projectId,onOpenProject,onOpenSource,onSearchAll}:{
  rows:PortfolioRow[];projectId:string;
  onOpenProject:(projectId:string,tab:ProjectTab,itemId?:string)=>boolean;
  onOpenSource:(sourceId:string,title:string)=>void;
  onSearchAll:(query:string)=>boolean;
}) {
  const project=rows.find(row=>row.id===projectId);
  const [query,setQuery]=useState('');
  const [result,setResult]=useState<Result|null>(null);
  const [searched,setSearched]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState(false);
  const details=useRef<HTMLDetailsElement>(null);
  const input=useRef<HTMLInputElement>(null);
  const request=useRef<AbortController|null>(null);
  useEffect(()=>()=>request.current?.abort(),[]);

  async function submit(event:FormEvent){
    event.preventDefault();
    const text=query.trim();
    if(text.length<2)return;
    request.current?.abort();
    const controller=new AbortController();
    request.current=controller;
    setBusy(true);setError(false);setResult(null);setSearched(text);
    try {
      await findInProject(projectId,project?.brain_project_id,text,controller.signal,setResult);
    } catch {
      if(!controller.signal.aborted)setError(true);
    } finally {
      if(request.current===controller)setBusy(false);
    }
  }
  function close(restoreFocus=false){
    if(!details.current)return;
    details.current.open=false;
    if(restoreFocus)details.current.querySelector('summary')?.focus();
  }
  return <details className="kiara-project-search" ref={details} data-project-search data-dismiss-outside
    onToggle={event=>{if(event.currentTarget.open)input.current?.focus();}}
    onKeyDown={event=>{
      if(event.key!=='Escape'||!event.currentTarget.open)return;
      event.preventDefault();event.stopPropagation();close(true);
    }}>
    <summary className="button secondary"><Glyph d={P.search}/>Rechercher dans ce projet</summary>
    <section className="kiara-project-search-panel" aria-label="Recherche dans ce projet">
      <form onSubmit={submit}>
        <label>Rechercher dans {project?.code||'ce projet'}
          <input ref={input} className="input" type="search" minLength={2} maxLength={255} required
            value={query} onChange={event=>setQuery(event.target.value)} />
        </label>
        <div className="kiara-project-search-actions">
          <button type="submit" className="button primary" disabled={busy||query.trim().length<2}>Rechercher</button>
          <button type="button" className="workspace-text-button" onClick={()=>{if(onSearchAll(query.trim()))close();}}>Tous mes projets</button>
        </div>
      </form>
      {busy&&<p role="status">Recherche en cours…</p>}
      {error&&<p role="alert">La recherche a échoué. Réessayez.</p>}
      {result&&<div className="kiara-project-search-results">
        <p role="status">{result.matches.length
          ? `${result.matches.length} ${result.matches.length===1?'résultat':'résultats'} pour « ${searched} »`
          : `Aucun résultat pour « ${searched} »`}{result.truncated&&' · Affichage limité'}</p>
        {result.partial&&<p role="status">Certaines informations sont indisponibles. Vous pouvez relancer la recherche.</p>}
        <ul>{result.matches.map(item=><li key={`${item.tab}:${item.kind}:${item.id}`}>
          <button type="button" onClick={()=>{
            if(item.sourceId){close(true);onOpenSource(item.sourceId,item.title);return;}
            if(onOpenProject(projectId,item.tab,item.tab==='connaissance'?undefined:item.id))close(true);
          }}><small>{item.kind}</small><strong>{item.title}</strong>{item.excerpt&&<span>{item.excerpt}</span>}</button>
        </li>)}</ul>
      </div>}
    </section>
  </details>;
}
