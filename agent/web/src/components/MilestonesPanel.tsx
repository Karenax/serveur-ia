import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { milestoneApi, type DateField, type Milestone, type MilestoneCandidate, type MilestoneChange,
  type MilestoneEvidence, type MilestoneReview, type WorkstationFolder } from "../lib/milestones";
import { SourceInspector } from "./SourceInspector";
import { MilestoneApprovals } from "./MilestoneApprovals";
import { Glyph, P } from "../os/icons";
import "../milestones.css";
import { userError } from "../lib/userErrors";

const fields: DateField[] = ["contractual_date", "forecast_date", "actual_date"];
const labels = {contractual_date: "Contractuelle", forecast_date: "Prévisionnelle", actual_date: "Réelle"};
const format = (value: string) => value ? value.split("-").reverse().join("/") : "À renseigner";
const errorMessage = (error: unknown) => userError(error, "L’action sur les jalons n’a pas abouti. Réessayez.");
const emptyReview = (): MilestoneReview => ({candidates: [], pending_total: 0, job: null});
const scanStatus: Record<string, string> = {queued: "Recherche en attente", running: "Analyse des sources",
  waiting_client: "En attente du poste Windows",
  failed: "Recherche à reprendre", awaiting_approval: "Accord nécessaire", review_required: "Passages à vérifier"};

export function MilestonesPanel({projectId, rows, refresh, active = true,reviewOnly=false,canEdit=true,expectedRevision,renderTarget,focusCandidateId}: {
  projectId: string; rows: Milestone[]; refresh: () => void; active?: boolean;reviewOnly?:boolean;canEdit?:boolean;expectedRevision?:number;
  renderTarget?:(candidate:MilestoneCandidate,value:string,onChange:(id:string)=>void)=>ReactNode;
  focusCandidateId?:string;
}) {
  const [review, setReview] = useState<MilestoneReview>(emptyReview);
  const [reviewLoaded,setReviewLoaded]=useState(false);
  const candidateSection=useRef<HTMLElement>(null),focused=useRef<string|null>(null);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [source, setSource] = useState<MilestoneEvidence | null>(null);
  const [history, setHistory] = useState<{title: string; rows: MilestoneChange[]} | null>(null);
  const [targets, setTargets] = useState<Record<string, string>>({});
  const [workstation, setWorkstation] = useState<WorkstationFolder|null>(null);
  const [workstationError, setWorkstationError] = useState("");
  const [workstationBusy, setWorkstationBusy] = useState(false);
  const windows = document.body.dataset.kiaraWindows === 'true';
  const revision = useRef(0);
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;
  useEffect(() => {
    revision.current += 1;
    setReview(emptyReview());setReviewLoaded(false);focused.current=null; setError(""); setTitle(""); setHistory(null); setSource(null); setTargets({}); setBusy("");
    setWorkstation(null);setWorkstationError("");setWorkstationBusy(false);
  }, [projectId]);
  useEffect(() => {
    if (!active || !windows || !canEdit) return;
    const controller = new AbortController();
    const refresh = () => {
      if (document.hidden) return;
      void milestoneApi.workstation(projectId, 'status', controller.signal)
        .then(value => {if (!controller.signal.aborted) setWorkstation(value);})
        .catch(() => undefined);
    };
    refresh();
    const timer = window.setInterval(refresh, 4000);
    return () => {controller.abort(); window.clearInterval(timer);};
  }, [active, windows, canEdit, projectId]);
  async function configureWorkstation(action: 'choose' | 'forget') {
    if (workstationBusy) return;
    const current = revision.current;
    setWorkstationBusy(true);setWorkstationError("");
    try {
      const state = await milestoneApi.workstation(projectId, action);
      if (current === revision.current) setWorkstation(state);
    } catch (cause) {
      if (current === revision.current) setWorkstationError(errorMessage(cause));
    } finally {
      if (current === revision.current) setWorkstationBusy(false);
    }
  }
  useEffect(() => {
    if (!active) return;
    let live = true, loading=false, timer: ReturnType<typeof setTimeout>|undefined, previousJob = "",previousPlanningRevision:number|undefined;
    let controller:AbortController|null=null;
    const stop=()=>{clearTimeout(timer);timer=undefined;controller?.abort();controller=null;loading=false;};
    const load = async (quiet=false) => {
      if(!live||document.hidden||loading)return;
      controller?.abort();const current=new AbortController();controller=current;loading=true;
      try {
        const value = await (quiet?milestoneApi.review(projectId,current.signal,true):milestoneApi.review(projectId,current.signal));
        if (!live||current.signal.aborted) return;
        setReview(value);setReviewLoaded(true);
        const currentJob = JSON.stringify([value.job?.id, value.job?.status, value.job?.processed]);
        if (previousJob && previousJob !== currentJob) refreshRef.current();
        previousJob = currentJob;
        if(previousPlanningRevision!==undefined&&previousPlanningRevision!==value.planning_revision)refreshRef.current();
        previousPlanningRevision=value.planning_revision;
      } catch (cause) {if (live&&!current.signal.aborted) setError(errorMessage(cause));}
      finally {if(controller===current){loading=false;if(live&&!document.hidden)timer=setTimeout(()=>void load(true),4000);}}
    };
    const visibility=()=>{if(document.hidden){stop();return;}clearTimeout(timer);timer=undefined;void load(true);};
    document.addEventListener('visibilitychange',visibility);
    if(!document.hidden)void load();
    return () => {live=false;document.removeEventListener('visibilitychange',visibility);stop();};
  }, [projectId, active]);
  const run = async (key: string, action: () => Promise<unknown>) => {
    if (busy) return;
    const currentRevision = revision.current;
    setBusy(key); setError("");
    try {
      await action();
      if (currentRevision !== revision.current) return;
      refreshRef.current();
      const value = await milestoneApi.review(projectId);
      if (currentRevision === revision.current) setReview(value);
    } catch (cause) {if (currentRevision === revision.current) setError(errorMessage(cause));}
    finally {if (currentRevision === revision.current) setBusy("");}
  };
  const openEvidence = (evidence: MilestoneEvidence) => {
    if (evidence.source_id) setSource(evidence);
    else if (evidence.kind === "network" && evidence.path) void run("open", () => api.openPath(evidence.path!, projectId));
  };
  const editDate = (milestone: Milestone, field: DateField, input: HTMLInputElement) => {
    const previous = milestone[field] || "", value = input.value;
    if (value === previous) return;
    void run(milestone.id, async () => {
      try {await api.patchMilestone(projectId, milestone.id, {[field]: value});}
      catch (cause) {input.value = previous; throw cause;}
    });
  };
  const dateEvidence = (evidence?: MilestoneEvidence) => evidence && <details className="milestone-proof">
    <summary>{evidence.kind === "manual" ? "Saisie manuelle" : "Source de la date"}</summary>
    <span>{evidence.label}</span>{evidence.quote && <blockquote>{evidence.quote}</blockquote>}
    {(evidence.source_id || evidence.kind === "network") && <button className="button secondary" type="button" onClick={() => openEvidence(evidence)}>Consulter la source</button>}
  </details>;
  const strictReady=(candidate:MilestoneCandidate)=>Number.isInteger(review.planning_revision)&&Boolean(candidate.group_revision&&candidate.milestone_id)
    &&(expectedRevision===undefined||expectedRevision===review.planning_revision);
  const decide = (candidate: MilestoneCandidate, decision: "accept" | "reject") => {
    if(!canEdit)return;
    const strict=candidate.origin==="progress";
    if(strict&&!strictReady(candidate)){setError("La proposition ou le planning a changé. Rechargez la liste avant de décider.");return;}
    const targetId = (strict ? candidate.milestone_id : targets[candidate.id] ?? candidate.milestone_id) ?? "";
    const current = targetId===candidate.milestone_id ? candidate.current_value : targetId ? rows.find(m => m.id === targetId)?.[candidate.date_type] || "" : "";
    void run(candidate.id, () => milestoneApi.decide(projectId, candidate.id, {
      decision, expected_value: current, milestone_id: targetId || null,
      ...(strict ? {expected_revision:review.planning_revision,expected_group:candidate.group_revision}
        : expectedRevision===undefined?{}:{expected_revision:expectedRevision}),
    }));
  };
  const grouped=new Map<string,MilestoneCandidate[]>();
  const legacy:MilestoneCandidate[]=[];
  for(const candidate of review.candidates){
    if(candidate.origin!=="progress"){legacy.push(candidate);continue;}
    const key=candidate.group_revision??candidate.id;
    grouped.set(key,[...(grouped.get(key)??[]),candidate]);
  }
  useEffect(()=>{
    if(!active||!focusCandidateId){focused.current=null;return;}
    if(focused.current===focusCandidateId)return;
    const section=candidateSection.current;
    const target=Array.from(section?.querySelectorAll<HTMLElement>('[data-date-proposal]')??[])
      .find(node=>node.dataset.dateProposal===focusCandidateId);
    if(target){(target.closest('article')??target).focus();focused.current=focusCandidateId;}
    else if(reviewLoaded&&section)section.focus();
  },[active,focusCandidateId,review.candidates,reviewLoaded]);
  const job = review.job;
  const scanning = !!job && ["queued", "running", "waiting_client"].includes(job.status);
  return <section className="milestones-panel" aria-label="Jalons du projet">
    <header className="milestones-heading"><div><h3>Jalons du projet</h3>
      <p>Engagement contractuel, dernière prévision et réalisation constatée. Chaque date garde sa source et son historique.</p></div>
      {canEdit&&<button className="button primary" disabled={!!busy || scanning} onClick={() => void run("scan", () => milestoneApi.scan(projectId))}>
        <Glyph d={P.sync} />{scanning ? "Recherche en cours…" : "Rechercher les dates"}</button>}
    </header>
    <p className="milestones-note">Kiara reprend l’analyse du dossier réseau quand le poste Windows sélectionné est disponible. Les dates proposées attendent votre validation.</p>
    {windows&&canEdit&&<div className="inline-form">
      <button type="button" className="button secondary" disabled={workstationBusy||workstation?.choosing}
        onClick={()=>void configureWorkstation('choose')}>{workstation?.folder?"Changer le dossier d’analyse sur ce poste":"Choisir le dossier à analyser sur ce poste"}</button>
      {workstation?.folder&&<><span>{workstation.folder}</span><button type="button" className="button secondary"
        disabled={workstationBusy||workstation.choosing} onClick={()=>void configureWorkstation('forget')}>Retirer ce dossier du poste</button></>}
      {workstationError&&<span role="alert">{workstationError}</span>}
      {workstation?.error&&<span role="status">{workstation.error}</span>}
      {workstation?.startup_error&&<span role="status">Ouvrez Kiara après vous être connecté à Windows pour reprendre les analyses.</span>}
    </div>}
    {error && <div role="alert" className="milestones-error">{error}</div>}
    {job && <div className="milestones-scan" role="status"><strong>{scanStatus[job.status] || "Dernière recherche terminée"}</strong>
      <span>{job.processed} / {job.total} passages traités · {job.proposed} proposition(s)</span>
      {job.status === "running" && <progress aria-label="Avancement de la recherche des jalons" value={job.total ? job.processed : undefined} max={job.total || 1} />}
      {job.error && <p>{job.error}</p>}
      {!!job.warnings.length && <details><summary>{job.warnings.length} point(s) à vérifier dans les sources</summary><ul>{job.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></details>}
    </div>}
    <MilestoneApprovals key={projectId} items={review.approvals || []} canEdit={canEdit}
      onDecided={id => setReview(current => ({...current, approvals: current.approvals?.filter(item => item.id !== id)}))}/>
    {!reviewOnly&&<><div className="milestone-table-scroll"><table className="data-table milestone-dates"><caption>Écart = date réelle, ou prévisionnelle, moins date contractuelle ; un écart positif indique un retard.</caption>
      <thead><tr><th>Jalon</th>{fields.map(field => <th key={field}>{labels[field]}</th>)}<th>Écart</th><th>État / historique</th></tr></thead>
      <tbody>{rows.map(m => <tr key={m.id}>
        <td><input className="input milestone-title" aria-label={`Nom du jalon ${m.title}`} defaultValue={m.title} key={m.title}
          disabled={!!busy||!canEdit} onBlur={e => {const value = e.currentTarget.value.trim(); if (value && value !== m.title) void run(m.id, () => api.patchMilestone(projectId, m.id, {title: value}));}} /></td>
        {fields.map(field => <td key={field}><input className="input" type="date" aria-label={`${labels[field]} · ${m.title}`} key={`${m.id}-${field}-${m[field]}`}
          defaultValue={m[field] || ""} disabled={!!busy||!canEdit} onBlur={e => editDate(m, field, e.currentTarget)} />
          {dateEvidence(m.date_sources?.[field])}</td>)}
        <td><span className={(m.variance_days ?? 0) > 0 ? "milestone-delay" : "milestone-ahead"}>{m.variance_days == null ? "—" : `${m.variance_days > 0 ? "+" : ""}${m.variance_days} j`}</span></td>
        <td><span className={`badge ${m.state === "overdue" ? "danger" : m.actual_date ? "ok" : "neutral"}`}>{m.actual_date ? "Réalisé" : m.state === "overdue" ? "En retard" : m.due_date ? "Planifié" : "À renseigner"}</span>
          <button className="milestone-history-button" type="button" disabled={!!busy} onClick={() => {const current = revision.current; void run("history", async () => {const changes = await milestoneApi.history(projectId, m.id); if (current === revision.current) setHistory({title: m.title, rows: changes});});}}>Historique</button></td>
      </tr>)}</tbody>
    </table></div>
    {canEdit&&<form className="inline-form" onSubmit={e => {e.preventDefault(); if (title.trim()) void run("add", async () => {await api.addMilestone(projectId, title.trim(), ""); setTitle("");});}}>
      <input className="input" placeholder="Ajouter un jalon spécifique" aria-label="Nouveau jalon" value={title} onChange={e => setTitle(e.target.value)} />
      <button className="button secondary" disabled={!title.trim() || !!busy}>Ajouter un jalon</button>
    </form>}</>}
    {history && <section className="milestone-history" aria-label={`Historique · ${history.title}`}><header><h4>Historique · {history.title}</h4><button className="button secondary" type="button" onClick={() => setHistory(null)}>Fermer</button></header>
      {!history.rows.length ? <p>Aucune modification enregistrée depuis l’activation du suivi.</p> : history.rows.map(change => <div key={change.id}>
        <strong>{labels[change.field as DateField] || "Nom"} : {change.previous || "Non renseigné"} → {change.value || "Non renseigné"}</strong>
        <small>{new Date(change.created_at).toLocaleString("fr-FR")} · {change.evidence.label}</small>{change.evidence.quote && <blockquote>{change.evidence.quote}</blockquote>}
      </div>)}
    </section>}
    <section ref={candidateSection} className="milestone-candidates" aria-label="Dates proposées" tabIndex={-1}>
      <h4>Dates proposées <span className="badge neutral">{grouped.size+legacy.length}</span></h4>
      {focusCandidateId&&reviewLoaded&&!review.candidates.some(item=>item.id===focusCandidateId)&&<p role="status">Cette proposition n’est plus disponible.</p>}
      {!review.pending_total && <p>Aucune date à valider. L’agent conserve les champs vides lorsqu’il ne trouve pas de preuve suffisamment explicite.</p>}
      {review.pending_total > review.candidates.length && <p>Seules les {review.candidates.length} premières propositions sont affichées.</p>}
      {[...grouped].map(([key,options])=>{
        const subject=options[0];
        const alternatives=new Set(options.flatMap(candidate=>[candidate.date,...(candidate.competing_dates??[])]));
        return <article key={key} tabIndex={-1} className={alternatives.size>1 ? "milestone-candidate conflict" : "milestone-candidate"}
          aria-label={`${subject.title} · ${labels[subject.date_type]}`}>
          <header><strong>{subject.title} · {labels[subject.date_type]}</strong></header>
          {alternatives.size>1&&<p className="milestone-delay">Les sources proposent plusieurs dates : {[...alternatives].sort().map(format).join(' ou ')}. Une seule peut être retenue.</p>}
          <p>Date enregistrée : {format(subject.current_value)}.</p>
          {options.map(candidate=><div key={candidate.id} data-date-proposal={candidate.id}>
            <strong>Date proposée : {format(candidate.date)}</strong>
            <details className="milestone-proof"><summary>Consulter les preuves de cette date</summary>
              {(candidate.evidences??[{quote:candidate.quote,evidence:candidate.evidence}]).map(({quote,evidence},index)=>
                <div key={`${evidence.source_id??''}:${evidence.artifact_id??''}:${index}`}>
                  <span>{evidence.label}</span>{quote&&<blockquote>{quote}</blockquote>}
                  {evidence.source_id&&<button type="button" className="button secondary sm" onClick={()=>openEvidence({...evidence,quote})}>Consulter la source</button>}
                </div>)}
            </details>
            {canEdit&&<div className="milestone-candidate-actions">
              <button type="button" className="button primary" disabled={!!busy||!strictReady(candidate)} onClick={()=>decide(candidate,"accept")}>Retenir le {format(candidate.date)}</button>
              <button type="button" className="button secondary" disabled={!!busy||!strictReady(candidate)} onClick={()=>decide(candidate,"reject")}>Écarter le {format(candidate.date)}</button>
            </div>}
          </div>)}
          {canEdit&&!strictReady(subject)&&<p role="status">Planning ou proposition en cours d’actualisation. Rechargez la liste si ce message persiste.</p>}
        </article>;
      })}
      {legacy.map(candidate => {
        const targetId = targets[candidate.id] ?? candidate.milestone_id ?? "";
        const current = targetId===candidate.milestone_id ? candidate.current_value : rows.find(m => m.id === targetId)?.[candidate.date_type] || "";
        const conflict = !!current && current !== candidate.date;
        return <article key={candidate.id} tabIndex={-1} data-date-proposal={candidate.id} className={conflict ? "milestone-candidate conflict" : "milestone-candidate"}>
          <header><strong>{candidate.title} · {labels[candidate.date_type]} : {format(candidate.date)}</strong><span className="badge neutral">À valider</span></header>
          <p>{candidate.evidence.label}{candidate.confidence!==null&&` · confiance ${Math.round(candidate.confidence * 100)} %`}</p>
          <blockquote>{candidate.quote}</blockquote>
          {conflict && <p className="milestone-delay">La date enregistrée est {format(current)}. Valider remplacera cette date et conservera son historique.</p>}
          <div className="milestone-candidate-actions">{renderTarget?renderTarget(candidate,targetId,id=>setTargets(value=>({...value,[candidate.id]:id}))):<label>Jalon cible <select className="input" aria-label={`Jalon cible · ${candidate.id}`} value={targetId} disabled={!canEdit} onChange={e => setTargets(value => ({...value, [candidate.id]: e.target.value}))}>
            <option value="">Créer « {candidate.title} »</option>{rows.map(m => <option key={m.id} value={m.id}>{m.title}</option>)}</select></label>}
            {canEdit&&<>
            <button className="button primary" type="button" disabled={!!busy} onClick={() => decide(candidate, "accept")}>{conflict ? "Valider le remplacement" : "Valider la date"}</button>
            <button className="button secondary" type="button" disabled={!!busy} onClick={() => decide(candidate, "reject")}>Écarter</button></>}
            {(candidate.evidence.source_id || candidate.evidence.kind === "network") && <button className="button secondary" type="button" onClick={() => openEvidence({...candidate.evidence, quote: candidate.quote})}>Consulter la source</button>}
          </div>
        </article>;
      })}
    </section>
    {source?.source_id && <SourceInspector sourceId={source.source_id} evidence={[{source_id:source.source_id,title:source.label,excerpt:source.quote||"",locator:source.locator}]} onClose={() => setSource(null)} />}
  </section>;
}
