import { useEffect, useRef, useState } from "react";
import { parseGanttProject, type GanttSchedule } from "../lib/ganttProject";
import { request } from "../lib/http";
import { useAlive } from "./PlanningTasksPanel";

type Proposal = GanttSchedule["milestones"][number] & {
  status: "update" | "new" | "unchanged" | "ambiguous" | "archived";
  target_title: string | null;
  current_date: string;
};
type Preview = {
  revision: number;
  identity_revision: number;
  current_start_date: string;
  current_end_date: string;
  milestones: Proposal[];
};
type ScheduleFile = GanttSchedule & {filename: string};
type Review = {schedule: ScheduleFile; preview: Preview};
const statusLabels: Record<Proposal["status"], string> = {
  update: "Mettre à jour",
  new: "Créer le jalon",
  unchanged: "Date identique",
  ambiguous: "Intitulé ambigu",
  archived: "Jalon archivé",
};
const formatDate = (value: string) => value ? value.split("-").reverse().join("/") : "—";

export function GanttProjectImport({projectId, disabled, onSaved}: {
  projectId: string;
  disabled: boolean;
  onSaved: () => void;
}) {
  const fileInput = useRef<HTMLInputElement>(null);
  const previewHeading = useRef<HTMLHeadingElement>(null);
  const importButton = useRef<HTMLButtonElement>(null);
  const alive = useAlive();
  const [review, setReview] = useState<Review | null>(null);
  const [includeDates, setIncludeDates] = useState(true);
  const [selected, setSelected] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const endpoint = `/api/v1/projects/${encodeURIComponent(projectId)}/planning/ganttproject`;
  useEffect(() => {
    if (review) previewHeading.current?.focus();
  }, [review]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (e) {
      if (alive.current) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function previewSchedule(schedule: ScheduleFile) {
    const preview = await request<Preview>(`${endpoint}/preview`, {method: "POST", body: JSON.stringify(schedule)});
    if (!alive.current) return;
    setReview({schedule, preview});
    setSelected(preview.milestones.flatMap((item, index) => item.status === "update" ? [index] : []));
    setIncludeDates(true);
  }

  function readFile(file: File) {
    setReview(null);
    void run(async () => {
      if (!/\.gan$/i.test(file.name)) throw new Error("Choisissez un fichier GanttProject au format .gan.");
      if (file.size > 5 * 1024 * 1024) throw new Error("Choisissez un fichier .gan de 5 Mo maximum.");
      const schedule = parseGanttProject(await file.text());
      await previewSchedule({...schedule, filename: file.name});
    });
  }

  const datesChanged = !!review && (review.schedule.start_date !== review.preview.current_start_date ||
    review.schedule.planned_end_date !== review.preview.current_end_date);

  function apply() {
    if (!review || busy || disabled) return;
    void run(async () => {
      const result = await request<{project_dates_updated: boolean; milestones_updated: number}>(`${endpoint}/apply`, {
        method: "POST",
        body: JSON.stringify({
          ...review.schedule,
          expected_revision: review.preview.revision,
          expected_identity_revision: review.preview.identity_revision,
          include_project_dates: datesChanged && includeDates,
          selected_milestones: selected,
        }),
      });
      if (!alive.current) return;
      setReview(null);
      const count = result.milestones_updated;
      const milestoneNotice = count === 1 ? "1 date de jalon enregistrée." : `${count} dates de jalons enregistrées.`;
      setNotice([result.project_dates_updated && "Dates du projet mises à jour.", count > 0 && milestoneNotice].filter(Boolean).join(" "));
      onSaved();
    });
  }

  return <section className="planning-gantt-import" aria-label="Import GanttProject" data-workspace-dirty={review ? "true" : undefined}>
    <input type="file" aria-label="Fichier GanttProject" ref={fileInput} accept=".gan" hidden onChange={event => {
      const file = event.currentTarget.files?.[0];
      event.currentTarget.value = "";
      if (file && !busy && !disabled) readFile(file);
    }}/>
    {!review && <button ref={importButton} type="button" className="button secondary sm" disabled={busy || disabled}
      onClick={() => fileInput.current?.click()}>Importer un fichier GanttProject (.gan)</button>}
    {busy && <p role="status">{review ? "Traitement du planning…" : "Lecture du planning…"}</p>}
    {error && <p role="alert" className="planning-error">{error}</p>}
    {notice && <p role="status" className="planning-notice">{notice}</p>}
    {review && <div className="card planning-editor">
      <h4 ref={previewHeading} tabIndex={-1}>{review.schedule.filename}</h4>
      <p>Vérifiez les dates prévisionnelles et choisissez les jalons à importer.</p>
      <label className="identity-checkbox">
        <input type="checkbox" checked={datesChanged && includeDates} disabled={busy || disabled || !datesChanged}
          onChange={event => setIncludeDates(event.target.checked)}/>
        Mettre à jour les dates du projet
      </label>
      <div className="planning-table-scroll">
        <table className="data-table">
          <thead><tr><th scope="col">Date du projet</th><th scope="col">Dans Kiara</th><th scope="col">Dans le planning</th></tr></thead>
          <tbody>
            <tr><th scope="row">Début</th><td>{formatDate(review.preview.current_start_date)}</td><td>{formatDate(review.schedule.start_date)}</td></tr>
            <tr><th scope="row">Fin prévisionnelle</th><td>{formatDate(review.preview.current_end_date)}</td><td>{formatDate(review.schedule.planned_end_date)}</td></tr>
          </tbody>
        </table>
      </div>
      {review.preview.milestones.length > 0 && <div className="planning-table-scroll">
        <table className="data-table">
          <thead><tr><th scope="col">Jalon du fichier</th><th scope="col">Prévision dans Kiara</th><th scope="col">Dans le planning</th><th scope="col">Action</th></tr></thead>
          <tbody>{review.preview.milestones.map((item, index) => <tr key={index}>
            <th scope="row">{item.title}{item.target_title && item.target_title !== item.title && <small> → {item.target_title}</small>}</th>
            <td>{formatDate(item.current_date)}</td><td>{formatDate(item.forecast_date)}</td>
            <td>{item.status === "update" || item.status === "new"
              ? <label className="identity-checkbox"><input type="checkbox" checked={selected.includes(index)}
                  aria-label={`${statusLabels[item.status]} · ${item.title}`} disabled={busy || disabled}
                  onChange={event => setSelected(event.target.checked ? [...selected, index] : selected.filter(i => i !== index))}/>
                  {statusLabels[item.status]}</label>
              : statusLabels[item.status]}</td>
          </tr>)}</tbody>
        </table>
      </div>}
      {!review.preview.milestones.length && <p>Aucun jalon dans ce fichier.</p>}
      <div className="identity-actions">
        <button type="button" className="button primary" disabled={busy || disabled || (!selected.length && !(datesChanged && includeDates))}
          onClick={apply}>Enregistrer les dates sélectionnées</button>
        {error && <button type="button" className="button secondary" disabled={busy || disabled}
          onClick={() => void run(() => previewSchedule(review.schedule))}>Actualiser l’aperçu</button>}
        <button type="button" className="button secondary" disabled={busy} onClick={() => {
          setReview(null);
          setError("");
          requestAnimationFrame(() => importButton.current?.focus());
        }}>Fermer l’aperçu</button>
      </div>
    </div>}
  </section>;
}
