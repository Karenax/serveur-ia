import { useEffect, useState } from "react";
import { api, type Actions } from "../lib/api";
import { userError } from "../lib/userErrors";

export function ActionDashboard({projectId, onOpen, revision}: {projectId?: string; onOpen?: (id: string, tab?: string, itemId?:string) => void; revision?: unknown}) {
  const [data, setData] = useState<Actions | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [expanded, setExpanded] = useState(false);
  useEffect(()=>setExpanded(false),[projectId]);
  useEffect(() => {let disposed = false; api.actions(projectId).then(result => {if (!disposed) {setData(result); setError("");}})
    .catch(e => {if (!disposed) setError(userError(e,'Les actions à traiter ne sont pas disponibles. Réessayez.'));}); return () => {disposed = true;};}, [projectId, revision, attempt]);
  // Routine knowledge review remains in Informations; milestone decisions still belong here.
  const actions = (data?.actions ?? []).filter(action => action.kind !== "knowledge" || action.tab !== "connaissance");
  return <div className="action-dashboard">
    {error && <p role="alert">{error} <button onClick={() => setAttempt(n => n + 1)}>Réessayer</button></p>}
    {data && <>
      {!projectId && <p>{data.pending_mails} mail(s) à classer · échéances des {data.horizon_days} prochains jours</p>}
      {!actions.length && <p>Aucune action prioritaire sur les projets actifs.</p>}
      <ul>{(expanded?actions:actions.slice(0,5)).map((a, i) => <li key={`${a.project_id}-${a.kind}-${i}`}>
        {onOpen ? <button className="button secondary" aria-label={`Ouvrir ${a.title} · ${a.project_code}`} onClick={() => onOpen(a.project_id, a.tab, a.item_id)}>{a.project_code}</button> : <b>{a.project_code}</b>}
        {" "}{a.title}{a.count > 1 && ` (${a.count})`}{a.due_date && ` · ${a.due_date}`}
      </li>)}</ul>
      {actions.length>5&&<button type="button" className="action-dashboard-more" aria-expanded={expanded} onClick={()=>setExpanded(v=>!v)}>{expanded?"Réduire la liste":`Toutes les priorités (${actions.length})`}</button>}
    </>}
  </div>;
}
