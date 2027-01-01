import type { CdcJob } from "../lib/api";

const labels: Record<CdcJob["status"], string> = {queued: "En attente", running: "En cours", completed: "Terminée",
  failed: "À reprendre", cancelled: "Annulée", interrupted: "Interrompue"};
export function CdcJobsPanel({ jobs, error, onCancel, onRetry }: { jobs: CdcJob[]; error: string;
  onCancel: (id: string) => void; onRetry: (id: string) => void }) {
  // Rien à signaler : on n’ajoute pas de bandeau inutile à l’écran CDC.
  if (!jobs.length && !error) return null;
  return <section className="cdc-jobs" aria-label="Analyses CDC">
    {error && <p role="alert">{error}</p>}
    {jobs.map(job => <div key={job.id} className={`cdc-job${job.status === "failed" || job.status === "interrupted" ? " failed" : ""}`}>
      <span className="cdc-job-state">{labels[job.status]} · {job.completed_batches}/{job.total_batches || "?"} lots</span>
      <progress aria-label={`Progression ${job.id}`} value={job.progress} max={100} />
      {job.error && <small>{job.error}</small>}
      {job.status === "completed" && <small>{job.result?.created || 0} élément(s) enregistré(s)</small>}
      {["queued", "running"].includes(job.status) && <button type="button" className="button secondary sm" disabled={job.cancel_requested}
        onClick={() => onCancel(job.id)}>{job.cancel_requested ? "Annulation demandée…" : "Annuler"}</button>}
      {["failed", "cancelled", "interrupted"].includes(job.status) && <button type="button" className="button secondary sm"
        onClick={() => onRetry(job.id)}>Reprendre</button>}
    </div>)}
    <small className="cdc-jobs-hint">L’analyse continue si tu quittes cette vue. Une annulation prend effet à la fin du lot en cours.</small>
  </section>;
}
