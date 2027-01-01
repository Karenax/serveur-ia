import { useEffect, useRef, useState } from "react";
import { api, type CdcJob } from "../lib/api";

const activeStatuses = ["queued", "running"];
const running = (status: string) => activeStatuses.includes(status);

export function useCdcJobs(projectId: string, onUpdated: () => void, active = true) {
  const [jobs, setJobs] = useState<CdcJob[]>([]);
  const [error, setError] = useState("");
  const update = useRef(onUpdated);
  update.current = onUpdated;
  // Travaux déjà signalés : un travail terminé avant le premier relevé doit
  // tout de même actualiser la revue et le projet, une seule fois.
  const announced = useRef(new Set<string>());
  // Les travaux terminés présents au premier relevé de la fiche sont de
  // l’historique : ils ne déclenchent pas de rafraîchissement supplémentaire.
  const seeded = useRef(false);
  const wake = useRef<() => void>(() => {});
  // Une action (dépôt, annulation, reprise) peut se résoudre après un
  // changement de fiche ou un démontage : sa réponse ne doit plus rien modifier.
  const mounted = useRef(true);
  const current = useRef(projectId);
  current.current = projectId;
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    announced.current.clear();
    seeded.current = false;
    setJobs([]); setError("");
  }, [projectId]);
  useEffect(() => {
    if (!active) return;
    let disposed = false;
    let loading = false;
    let refreshRequested = false;
    let timer: number | undefined;
    const schedule = (delay: number) => {
      window.clearTimeout(timer);
      if (!disposed && !document.hidden) timer = window.setTimeout(() => void load(true), delay);
    };
    const load = async (quiet = false) => {
      if (loading || document.hidden || disposed) return;
      loading = true;
      try {
        const rows = await (quiet ? api.cdcJobs(projectId, true) : api.cdcJobs(projectId));
        if (disposed || document.hidden) return;
        // À l’ouverture, les travaux déjà terminés appartiennent à l’historique
        // affiché : ils ne déclenchent pas d’actualisation supplémentaire.
        if (!seeded.current) {
          rows.forEach(job => { if (!running(job.status)) announced.current.add(job.id); });
          seeded.current = true;
        }
        let changed = false;
        for (const job of rows) {
          if (!running(job.status) && !announced.current.has(job.id)) {
            announced.current.add(job.id);
            changed = true;
          }
        }
        setJobs(rows); setError("");
        if (changed) update.current();
        schedule(rows.some(j => running(j.status)) ? 2000 : 30000);
      } catch (e) {
        if (!disposed) { setError(e instanceof Error ? e.message : String(e)); schedule(30000); }
      } finally {
        loading = false;
        if (refreshRequested && !disposed && !document.hidden) {
          refreshRequested = false;
          schedule(0);
        }
      }
    };
    const visibility = () => {
      window.clearTimeout(timer);
      if (!document.hidden) { if (loading) refreshRequested = true; else void load(true); }
    };
    // Réveil immédiat après un dépôt : le serveur planifie l’analyse lui-même.
    wake.current = () => { if (loading) refreshRequested = true; else schedule(0); };
    document.addEventListener("visibilitychange", visibility);
    void load();
    return () => { disposed = true; wake.current = () => {}; window.clearTimeout(timer); document.removeEventListener("visibilitychange", visibility); };
  }, [projectId, active]);
  const action = async (run: () => Promise<CdcJob>, replay = false) => {
    const origin = projectId;
    try {
      const job = await run();
      if (!mounted.current || current.current !== origin) return;
      // Une reprise peut conserver l’identifiant du travail en échec : il cesse
      // d’être considéré comme déjà signalé pour que son achèvement actualise
      // la revue, même s’il est terminé dès le premier relevé suivant.
      if (replay) announced.current.delete(job.id);
      setJobs(rows => [job, ...rows.filter(j => j.id !== job.id)]); setError(""); wake.current();
    } catch (e) {
      if (!mounted.current || current.current !== origin) return;
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  return { jobs, error, running: jobs.some(j => running(j.status)),
    wake: () => wake.current(),
    enqueue: (source: string) => action(() => api.analyzeCdc(projectId, source)),
    cancel: (job: string) => action(() => api.cancelCdcJob(projectId, job)),
    retry: (job: string) => action(() => api.retryCdcJob(projectId, job), true) };
}
