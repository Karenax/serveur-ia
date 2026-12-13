import { useEffect, useRef, useState, type ReactNode } from "react";
import { request } from "../lib/http";
import { HttpError } from "../lib/httpError";
import { Badge, EmptyState, ErrorState, LoadingState } from "./Ui";

const BASE = "/api/v1/xproji";

export type XprojiProject = { id: string; code: string; title: string; status?: string };
export type XprojiSelection = { project_id: string; affair_code: string };
export type XprojiPreview = {
  source_date: string | null;
  source_dates?: Record<string, string>;
  automatic_selections: XprojiSelection[];
};
export type XprojiRun = {
  status: string;
  finished_at: string | null;
  source_date: string | null;
  source_dates?: Record<string, string>;
  source_counts?: Record<string, number>;
  purchases: number;
  entries: number;
  message: string;
};
export type XprojiState = {
  enabled: boolean;
  automatic: boolean;
  schedule: string;
  revision: number;
  root_path: string;
  default_root: string;
  excluded_project_ids: string[];
  automatic_eligible?: XprojiSelection[];
  automatic_candidates: XprojiSelection[];
  automatic_selections: XprojiSelection[];
  projects: XprojiProject[];
  selections: XprojiSelection[];
  last_run: XprojiRun | null;
};

type ImportMode = "automatic" | "manual" | "excluded" | "none";

const runStatuses: Record<string, string> = {
  success: "Terminé", failed: "Échec", busy: "En cours", empty: "Aucun projet sélectionné", cancelled: "Annulé",
};

function runStatusLabel(status: string) {
  return runStatuses[status] ?? "État indisponible";
}

function formatDate(value: string | null) {
  if (!value) return "date inconnue";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

const sourceStreams: { key: string; label: string }[] = [
  { key: "achats", label: "Achats" },
  { key: "pointages", label: "Pointages" },
  { key: "affaire", label: "Affaire" },
  { key: "affaire_detail", label: "Affaire (détail)" },
  { key: "affaire_a_terminaison", label: "Affaire à terminaison" },
  { key: "budget", label: "Budget" },
  { key: "offre", label: "Offre" },
  { key: "ventes", label: "Ventes" },
];

function formatSourceDate(value: string | undefined) {
  if (!value) return "date inconnue";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value;
}

function lineCount(value: number) {
  return `${value} ligne${value > 1 ? "s" : ""}`;
}

function hasEntries(value: Record<string, unknown> | undefined) {
  return !!value && Object.keys(value).length > 0;
}

function SourceSummary({ label, dates, counts }: {
  label: string;
  dates?: Record<string, string>;
  counts?: Record<string, number>;
}) {
  const rows = sourceStreams.filter(stream => dates?.[stream.key] !== undefined || counts?.[stream.key] !== undefined);
  if (!rows.length) return null;
  return <details style={{ marginTop: 8 }}>
    <summary style={{ cursor: "pointer", width: "fit-content" }}>{label}</summary>
    <ul style={{ margin: "6px 0 0", paddingLeft: 18, display: "grid", gap: 2 }}>
      {rows.map(stream => {
        const count = counts?.[stream.key];
        return <li key={stream.key}>
          {stream.label} : {formatSourceDate(dates?.[stream.key])}
          {typeof count === "number" ? ` · ${lineCount(count)}` : ""}
        </li>;
      })}
    </ul>
  </details>;
}

function normalized(selections: XprojiSelection[]) {
  return selections
    .map(selection => ({ project_id: selection.project_id, affair_code: selection.affair_code.trim() }))
    .sort((left, right) => left.project_id.localeCompare(right.project_id));
}

function sortedIds(ids: string[]) {
  return [...new Set(ids)].sort((left, right) => left.localeCompare(right));
}

function commandError(cause: unknown, action: "enregistrer" | "lancer" | "vérifier") {
  if (cause instanceof HttpError && cause.status === 403) {
    if (action === "enregistrer") return "Accès refusé : la modification de la configuration XProji est réservée à un administrateur.";
    if (action === "vérifier") return "Accès refusé : la vérification du dossier XProji est réservée à un administrateur.";
    return "Accès refusé : le lancement manuel de l’import XProji est réservé à un administrateur.";
  }
  if (cause instanceof HttpError && cause.status === 409) {
    return "La configuration a changé. Rechargez-la avant d’enregistrer.";
  }
  return cause instanceof Error ? cause.message : String(cause);
}

export function XprojiPanel({ fallback }: { fallback?: ReactNode }) {
  const [state, setState] = useState<XprojiState | null>(null);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [excluded, setExcluded] = useState<string[]>([]);
  const [root, setRoot] = useState("");
  const [preview, setPreview] = useState<XprojiPreview | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const alive = useRef(true);

  const apply = (value: XprojiState) => {
    const validSelections = (items: XprojiSelection[]) => Array.isArray(items) && items.every(item =>
      typeof item?.project_id === "string" && typeof item.affair_code === "string");
    if (!value || typeof value.enabled !== "boolean" || typeof value.root_path !== "string"
      || !Array.isArray(value.projects) || !value.projects.every(item => typeof item?.id === "string" && typeof item.code === "string" && typeof item.title === "string")
      || !Array.isArray(value.excluded_project_ids) || !value.excluded_project_ids.every(id => typeof id === "string")
      || !validSelections(value.selections)
      || ![value.automatic_candidates, value.automatic_selections, value.automatic_eligible].every(items => items == null || validSelections(items))) {
      throw new Error("Impossible de lire la configuration de l’import XProji. Rechargez-la pour réessayer.");
    }
    setState(value);
    setDraft(Object.fromEntries(value.selections.map(selection => [selection.project_id, selection.affair_code])));
    setExcluded(value.excluded_project_ids);
    setRoot(value.root_path);
    setPreview(null);
    setPreviewError("");
  };

  const load = async () => {
    setLoading(true);
    setLoadError("");
    try {
      const value = await request<XprojiState>(BASE);
      if (alive.current) { apply(value); setError(""); }
    } catch (cause) {
      if (alive.current) setLoadError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      if (alive.current) setLoading(false);
    }
  };

  useEffect(() => {
    alive.current = true;
    void load();
    return () => { alive.current = false; };
  }, []);

  const projects = state?.projects ?? [];
  const draftSelections: XprojiSelection[] = projects
    .filter(project => draft[project.id] !== undefined)
    .map(project => ({ project_id: project.id, affair_code: draft[project.id].trim() }));
  const excludedIds = sortedIds(excluded);
  const defaultRoot = state?.default_root?.trim() || "H:\\XPL\\XPL";
  const candidateCodes = new Map((state?.automatic_candidates ?? []).map(candidate => [candidate.project_id, candidate.affair_code]));
  const eligibleCodes = new Map((state?.automatic_eligible ?? state?.automatic_candidates ?? []).map(candidate => [candidate.project_id, candidate.affair_code]));
  const selectedCodes = new Map((state?.automatic_selections ?? []).map(selection => [selection.project_id, selection.affair_code]));
  const draftCodes = normalized(draftSelections).map(selection => selection.affair_code.toLocaleLowerCase("fr"));
  const duplicateCode = new Set(draftCodes).size !== draftCodes.length;
  const invalid = draftSelections.some(selection => !selection.affair_code) || duplicateCode;
  const rootChanged = !!state && root.trim() !== state.root_path;
  const dirty = !!state && (
    rootChanged
    || JSON.stringify(normalized(draftSelections)) !== JSON.stringify(normalized(state.selections))
    || JSON.stringify(excludedIds) !== JSON.stringify(sortedIds(state.excluded_project_ids))
  );
  const enabled = !!state?.enabled;
  const locked = loading || saving || running || previewing;
  const available = draftSelections.length > 0 || candidateCodes.size > 0 || selectedCodes.size > 0;

  function modeOf(project: XprojiProject): ImportMode {
    if (excludedIds.includes(project.id)) return "excluded";
    if (draft[project.id] !== undefined) return "manual";
    if (eligibleCodes.has(project.id)) return "automatic";
    return "none";
  }

  function chooseMode(project: XprojiProject, mode: ImportMode) {
    setNotice("");
    setPreview(null);
    if (mode === "excluded") {
      setDraft(previous => {
        const next = { ...previous };
        delete next[project.id];
        return next;
      });
      setExcluded(previous => previous.includes(project.id) ? previous : [...previous, project.id]);
      return;
    }
    setExcluded(previous => previous.filter(id => id !== project.id));
    if (mode === "manual") {
      setDraft(previous => ({
        ...previous,
        [project.id]: previous[project.id] ?? eligibleCodes.get(project.id) ?? project.code,
      }));
      return;
    }
    setDraft(previous => {
      const next = { ...previous };
      delete next[project.id];
      return next;
    });
  }

  async function verify() {
    if (!state || !enabled || locked || !root.trim()) return;
    setPreviewing(true);
    setPreviewError("");
    setPreview(null);
    setNotice("");
    try {
      const result = await request<XprojiPreview>(`${BASE}/preview`, {
        method: "POST",
        body: JSON.stringify({ root_path: root.trim() }),
      });
      if (alive.current) setPreview(result);
    } catch (cause) {
      if (alive.current) setPreviewError(commandError(cause, "vérifier"));
    } finally {
      if (alive.current) setPreviewing(false);
    }
  }

  async function save() {
    if (!state || !enabled || locked || !dirty || invalid || !root.trim()) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const updated = await request<XprojiState>(BASE, {
        method: "PUT",
        body: JSON.stringify({
          revision: state.revision,
          selections: draftSelections,
          root_path: root.trim(),
          excluded_project_ids: excludedIds,
        }),
      });
      if (alive.current) { apply(updated); setNotice("Réglages enregistrés."); }
    } catch (cause) {
      if (alive.current) setError(commandError(cause, "enregistrer"));
    } finally {
      if (alive.current) setSaving(false);
    }
  }

  async function run() {
    if (!state || locked || !enabled || dirty || invalid || !available) return;
    setRunning(true);
    setError("");
    setNotice("");
    try {
      const result = await request<XprojiRun>(`${BASE}/run`, { method: "POST", body: "{}" });
      const updated = await request<XprojiState>(BASE);
      if (alive.current) {
        apply(updated);
        if (result.status === 'success') setNotice('Import terminé.');
        else setError(result.message || runStatusLabel(result.status));
      }
    } catch (cause) {
      if (alive.current) setError(commandError(cause, "lancer"));
    } finally {
      if (alive.current) setRunning(false);
    }
  }

  if (loading && !state) return <LoadingState label="Chargement de l’import XProji" />;
  if (loadError && !state) return <ErrorState message={loadError} retry={() => void load()} />;

  if (state && !state.enabled) return <section className="card" aria-label="Import XProji" style={{ padding: 18, display: "grid", gap: 12 }}>
    <header><h2 style={{ margin: 0 }}>Import XProji</h2></header>
    <p role="status" style={{ margin: 0 }}>L’import XProji est désactivé sur le serveur.</p>
    {fallback && <div style={{ display: "grid", gap: 8 }}>
      <p style={{ margin: 0 }}>Utilisez l’import Sage de secours pour Achats et Pointages tant que l’import XProji est indisponible.</p>
      {fallback}
    </div>}
  </section>;

  const lastRun = state?.last_run ?? null;
  const schedule = state?.schedule?.trim() ?? "";
  const previewNames = (preview?.automatic_selections ?? []).map(selection => {
    const project = projects.find(item => item.id === selection.project_id);
    return project ? `${project.title} (${selection.affair_code})` : selection.affair_code;
  });
  const recognized = preview ? new Set(preview.automatic_selections.map(row => row.project_id))
    : new Set(rootChanged ? [] : selectedCodes.keys());

  return <section className="card" aria-label="Import XProji" data-workspace-dirty={dirty ? "true" : undefined}
    style={{ padding: 18, display: "grid", gap: 16 }}>
    <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
      <div>
        <h2 style={{ margin: 0 }}>Import XProji</h2>
      </div>
      {state && <Badge value={enabled ? "Import actif" : "Import désactivé"} tone={enabled ? "active" : "archived"} />}
    </header>

    {loadError && <div className="form-error" role="alert"><strong>{loadError}</strong>
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}><button type="button" className="button secondary" onClick={() => void load()}>Recharger la configuration</button></div></div>}
    {error && <div className="form-error" role="alert"><strong>{error}</strong>
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}><button type="button" className="button secondary" disabled={locked} onClick={() => void load()}>Recharger et abandonner le brouillon</button></div></div>}
    {notice && <p className="form-notice" role="status">{notice}</p>}

    <p style={{ margin: 0 }}>{state?.automatic && schedule
      ? `Import chaque nuit à ${schedule}.`
      : "Import nocturne désactivé sur le serveur."}</p>

    <fieldset disabled={locked || !enabled} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <legend style={{ fontWeight: 600, marginBottom: 8 }}>Dossier des exports XProji</legend>
      <p style={{ margin: "0 0 8px", color: "var(--text-muted, #64748b)" }}>
        Indiquez le dossier serveur qui contient Achats, Affaire, Budget, Offre, Pointages et Ventes.
      </p>
      <div className="inline-form" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <input className="input" aria-label="Dossier des exports XProji" value={root}
          placeholder="Chemin serveur — ex. H:\XPL\XPL" spellCheck={false}
          style={{ flex: 1, minWidth: 300 }}
          onChange={event => { setRoot(event.target.value); setPreview(null); setPreviewError(""); }} />
        <button type="button" className="button secondary" disabled={locked || root.trim() === defaultRoot}
          onClick={() => { setRoot(defaultRoot); setPreview(null); setPreviewError(""); }}>
          Rétablir {defaultRoot}
        </button>
        <button type="button" className="button secondary" disabled={locked || !root.trim()} onClick={() => void verify()}>
          {previewing ? "Vérification…" : "Vérifier le dossier"}
        </button>
      </div>
      {previewError && <p role="alert" style={{ margin: "8px 0 0" }}>{previewError}</p>}
      {preview && <div role="status" style={{ marginTop: 8, display: "grid", gap: 4 }}>
        {hasEntries(preview.source_dates)
          ? <SourceSummary label="Détail des exports vérifiés" dates={preview.source_dates} />
          : <p style={{ margin: 0 }}>Exports du {preview.source_date || "date inconnue"}.</p>}
        {previewNames.length
          ? <p style={{ margin: 0 }}>Projets reconnus automatiquement : {previewNames.join(", ")}.</p>
          : <p style={{ margin: 0 }}>Aucun projet reconnu dans ces exports.</p>}
      </div>}
    </fieldset>

    {!projects.length ? <EmptyState title="Aucun projet à sélectionner" detail="Créez ou restaurez un projet dans Kiara pour l’associer à une affaire XProji." /> : <>
      <p style={{ margin: 0 }}>
        Le projet actif dont le code d’affaire est reconnu dans les exports est inclus automatiquement.
        Choisissez <strong>Manuel</strong> pour saisir un code, ou <strong>Exclu</strong> pour écarter durablement un projet.
      </p>
      <fieldset disabled={locked || !enabled} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <legend style={{ fontWeight: 600, marginBottom: 8 }}>Projets à importer</legend>
        <div style={{ display: "grid", gap: 10 }}>
          {projects.map(project => {
            const mode = modeOf(project);
            const candidateCode = eligibleCodes.get(project.id);
            const group = `xproji-mode-${project.id}`;
            const radio = (value: ImportMode, label: string, ariaLabel: string, disabled = false) =>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontWeight: 400 }}>
                <input type="radio" name={group} value={value} checked={mode === value} disabled={disabled}
                  aria-label={ariaLabel} onChange={() => chooseMode(project, value)} />
                <span>{label}</span>
              </label>;
            return <div key={project.id} style={{ border: "1px solid var(--border, #e2e8f0)", borderRadius: 10, padding: "12px 14px", display: "grid", gap: 8 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <strong>{project.title}</strong>
                <span style={{ color: "var(--text-muted, #64748b)" }}>{project.code}</span>
              </div>
              <div role="radiogroup" aria-label={`Mode d’import du projet ${project.title}`}
                style={{ display: "flex", gap: 18, flexWrap: "wrap" }}>
                {radio("automatic", "Automatique", `Mode automatique du projet ${project.title}`, !candidateCode)}
                {radio("manual", "Manuel", `Mode manuel du projet ${project.title}`)}
                {radio("excluded", "Exclu", `Exclure le projet ${project.title}`)}
              </div>
              {mode === "automatic" && <p style={{ margin: 0, color: "var(--text-muted, #64748b)" }}>
                {recognized.has(project.id) ? "Code d’affaire reconnu dans les exports." : "Correspondance vérifiée à chaque import."}
              </p>}
              {mode === "manual" && <label style={{ display: "grid", gap: 6, maxWidth: 340 }}>
                Code d’affaire
                <input className="input" maxLength={128} value={draft[project.id]}
                  aria-label={`Code d’affaire du projet ${project.title}`}
                  onChange={event => setDraft(previous => ({ ...previous, [project.id]: event.target.value }))} />
              </label>}
              {mode === "excluded" && <p style={{ margin: 0, color: "var(--text-muted, #64748b)" }}>
                Exclu des imports automatiques et manuels.
              </p>}
              {mode === "none" && <p style={{ margin: 0, color: "var(--text-muted, #64748b)" }}>
                Projet sans correspondance automatique. Utilisez le mode Manuel pour saisir un code d’affaire.
              </p>}
            </div>;
          })}
        </div>
      </fieldset>
    </>}
      {invalid && <p role="alert">Renseignez un code d’affaire distinct pour chaque projet saisi manuellement.</p>}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="button primary" disabled={locked || !enabled || !dirty || invalid || !root.trim()} onClick={() => void save()}>
          {saving ? "Enregistrement…" : "Enregistrer les réglages"}
        </button>
        <button type="button" className="button secondary" disabled={locked || !enabled || dirty || invalid || !available} onClick={() => void run()}>
          {running ? "Import en cours…" : "Lancer l’import maintenant"}
        </button>
        {dirty && <span style={{ color: "var(--text-muted, #64748b)" }}>Modifications non enregistrées : enregistrez les réglages avant de lancer un import.</span>}
        {!dirty && enabled && !available && <span style={{ color: "var(--text-muted, #64748b)" }}>Aucun projet reconnu ou sélectionné : vérifiez le dossier ou saisissez un code manuel.</span>}
      </div>

    <section aria-label="Dernière exécution">
      <div className="inline-form">
        <h3 style={{ margin: "0 0 6px" }}>Dernière exécution</h3>
        <button type="button" className="button secondary sm" disabled={locked || dirty} onClick={() => void load()}>Actualiser</button>
      </div>
      {!lastRun
        ? <p style={{ margin: 0 }}>Aucun import exécuté pour le moment.</p>
        : <div style={{ display: "grid", gap: 4 }}>
          <p style={{ margin: 0 }}><strong>{runStatusLabel(lastRun.status)}</strong> · {formatDate(lastRun.finished_at)}</p>
          {(hasEntries(lastRun.source_dates) || hasEntries(lastRun.source_counts))
            ? <SourceSummary label="Détail de l’import" dates={lastRun.source_dates} counts={lastRun.source_counts} />
            : lastRun.source_date && <p style={{ margin: 0 }}>Date des données : {lastRun.source_date} · Achats : {lastRun.purchases} · Pointages : {lastRun.entries}</p>}
          {lastRun.message && <p style={{ margin: 0 }}>{lastRun.message}</p>}
        </div>}
    </section>
  </section>;
}
