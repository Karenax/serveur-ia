import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { WorkspaceViewBoundary } from "./components/WorkspaceViewBoundary";
import type { MailPanelProps } from "./components/WorkspaceShell";
import { ErrorState, LoadingState } from "./components/Ui";
import { useDebouncedValue } from "./hooks/useDebouncedValue";
import { useDurableMailTriage } from "./hooks/useDurableMailTriage";
import { api, type PortfolioRow } from "./lib/api";
import { mailProjects } from "./lib/mailProjects";
import type { TriageProgress } from "./lib/mailTriage";
import { retryableLazy } from "./lib/retryableLazy";
import "./styles/app.css";

const MailWorkspace = retryableLazy(
  () => import('./components/MailWorkspace').then(module=>({default:module.MailWorkspace})),
  () => import('./components/MailWorkspace?kiara-retry=1').then(module=>({default:(module as unknown as typeof import('./components/MailWorkspace')).MailWorkspace})));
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
