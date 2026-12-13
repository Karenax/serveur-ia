import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { api, type SageSource, type SageStatus } from "../lib/api";
import { HttpError } from "../lib/httpError";
import { LoadingState } from "./Ui";

const MAX_TOTAL_BYTES = 50 * 1024 * 1024;
const FOLDERS = ["achats", "pointages"] as const;

type Folder = typeof FOLDERS[number];
type Exports = Partial<Record<Folder, File>>;

const folderLabels: Record<Folder, string> = { achats: "Achats", pointages: "Pointages" };
const batchLabels: Record<string, string> = { success: "Terminé", failed: "Échec", running: "En cours", confirmation_required: "Import non appliqué", interrupted: "Interrompu" };

type EmptyReplacement = {confirmation: string; message?: string; sources: (SageSource & {previous_rows: number})[]};

function basename(value: string) {
  return value.split(/[\\/]/).pop() || value;
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} Mio`;
}

function formatDate(value: number) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "date inconnue" : date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

function formatBatchDate(value: string | undefined) {
  if (!value) return "date inconnue";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}

function newestExports(files: FileList | File[]): Exports {
  const newest: Exports = {};
  for (const file of Array.from(files)) {
    const parts = file.webkitRelativePath.split("/");
    if (parts.length !== 3 || !file.name.toLowerCase().endsWith(".csv")) continue;
    const folder = FOLDERS.find(key => key === parts[1].toLowerCase());
    if (!folder) continue;
    const current = newest[folder];
    const newer = !current
      || file.lastModified > current.lastModified
      || (file.lastModified === current.lastModified && file.name > current.name);
    if (newer) newest[folder] = file;
  }
  return newest;
}

function runErrorMessage(cause: unknown) {
  if (cause instanceof HttpError && cause.status === 401) {
    return "Vérifiez votre connexion à Kiara, puis réessayez l’import.";
  }
  if (cause instanceof HttpError && cause.status === 403) {
    return "Seul l’administrateur du portefeuille peut lancer l’import Sage.";
  }
  if (cause instanceof HttpError && cause.status === 413) {
    return "L’import dépasse la taille maximale de 50 Mio.";
  }
  if (cause instanceof TypeError) {
    return "Envoi interrompu. Vérifiez que le dossier est accessible et que Kiara est connecté.";
  }
  return cause instanceof Error ? cause.message : String(cause);
}

function SourceTable({ sources }: { sources: SageSource[] }) {
  if (!sources.length) return <p>Aucun détail de fichiers pour ce lot.</p>;
  return <div className="workspace-table-wrap">
    <table className="data-table compact" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
      <thead><tr><th>Export</th><th>Fichier</th><th>Lignes avant</th><th>Lignes du CSV</th></tr></thead>
      <tbody>{sources.map(source => <tr key={source.source}>
        <td>{source.folder || source.source}</td>
        <td>{source.file_name}</td>
        <td className="numeric">{source.previous_rows ?? '—'}</td>
        <td className="numeric">{source.rows}</td>
      </tr>)}</tbody>
    </table>
  </div>;
}

export function SagePanel({showConfiguredPath = true, fallback = false}: {showConfiguredPath?: boolean; fallback?: boolean}) {
  const title = fallback ? "Import Sage de secours" : "Import Sage";
  const directoryInput = useRef<HTMLInputElement>(null);
  const [status, setStatus] = useState<SageStatus | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [statusError, setStatusError] = useState("");
  const [legacyPath, setLegacyPath] = useState("");
  const [selected, setSelected] = useState<Exports>({});
  const [selectionError, setSelectionError] = useState("");
  const [runError, setRunError] = useState("");
  const [replacement, setReplacement] = useState<EmptyReplacement | null>(null);
  const [notice, setNotice] = useState("");
  const [running, setRunning] = useState(false);

  useEffect(() => {
    const input = directoryInput.current;
    if (!input) return;
    // WebKit/WebView2 ouvre le sélecteur de dossier Windows, dont la barre
    // d’adresse accepte un chemin UNC collé.
    const directoryInputWithWebkit = input as HTMLInputElement & { webkitdirectory?: boolean };
    directoryInputWithWebkit.webkitdirectory = true;
    input.setAttribute("webkitdirectory", "");
  }, []);

  async function readStatus() {
    setStatusLoading(true);
    setStatusError("");
    try {
      const value = await api.sageStatus();
      setStatus(value);
    } catch (cause) {
      setStatusError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setStatusLoading(false);
    }
  }

  useEffect(() => {
    void readStatus();
  }, []);

  useEffect(() => {
    setLegacyPath("");
    if (!showConfiguredPath) return;
    let live = true;
    void (async () => {
      try {
        const value = await api.sageConfig();
        if (live) setLegacyPath(value.root_path?.trim() || "");
      } catch {
        // L’ancien chemin est une aide au repérage, jamais un prérequis.
      }
    })();
    return () => { live = false; };
  }, [showConfiguredPath]);

  const totalBytes = (selected.achats?.size ?? 0) + (selected.pointages?.size ?? 0);
  const tooLarge = totalBytes > MAX_TOTAL_BYTES;
  const complete = !!selected.achats && !!selected.pointages;
  const canRun = complete && !tooLarge && !running && status?.can_import !== false;
  const failed = status?.batch?.status === "failed";

  function chooseDirectory(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const picked = newestExports(input.files ?? []);
    setSelected(picked);
    setReplacement(null);
    setRunError("");
    setNotice("");
    const missing = FOLDERS.filter(folder => !picked[folder]).map(folder => folderLabels[folder]);
    const total = (picked.achats?.size ?? 0) + (picked.pointages?.size ?? 0);
    setSelectionError(missing.length
      ? `CSV manquant dans ${missing.join(" et ")}. Choisissez le dossier qui contient Achats et Pointages.`
      : total > MAX_TOTAL_BYTES
        ? "Les deux CSV dépassent la taille maximale de 50 Mio."
        : "");
    input.value = "";
  }

  async function launch(confirmation?: string) {
    if (!canRun || !selected.achats || !selected.pointages) return;
    setRunning(true);
    setRunError("");
    setNotice("");
    try {
      const result = confirmation
        ? await api.sageRun(selected.achats, selected.pointages, confirmation)
        : await api.sageRun(selected.achats, selected.pointages);
      setReplacement(null);
      setNotice(result.unchanged ? "Aucune modification : ces exports sont déjà importés." :
        `Import terminé. ${result.total_rows} ligne${result.total_rows > 1 ? "s" : ""} enregistrée${result.total_rows > 1 ? "s" : ""}.`);
    } catch (cause) {
      const detail = cause instanceof HttpError && cause.status === 409 ? cause.detail as Partial<EmptyReplacement> | undefined : undefined;
      if (typeof detail?.confirmation === "string" && Array.isArray(detail.sources)) {
        setReplacement({confirmation: detail.confirmation, message: detail.message, sources: detail.sources});
      } else {
        setReplacement(null);
        setRunError(runErrorMessage(cause));
      }
    } finally {
      await readStatus();
      setRunning(false);
    }
  }

  if (status?.can_import === false) return <section className="card" aria-label={title}>
    <h2>{title}</h2><p>Seul l’administrateur du portefeuille peut importer les exports Sage.</p>
  </section>;

  return <section className="card" aria-label={title} style={{ display: "grid", gridTemplateColumns: "minmax(0, 1fr)", gap: 8 }}>
    <header>
      <h2 style={{ margin: 0 }}>{title}</h2>
      <p style={{ margin: "6px 0 0" }}>
        {fallback
          ? <>L’import XProji est indisponible. Kiara peut importer uniquement <strong>Achats</strong> et <strong>Pointages</strong>.</>
          : <>Choisissez le dossier des exports Sage. Kiara prend le CSV le plus récent de <strong>Achats</strong> et de <strong>Pointages</strong>.</>}
      </p>
    </header>

    <div className="inline-form">
      <button type="button" className="button secondary" disabled={running} onClick={() => directoryInput.current?.click()}>
        Choisir le dossier des exports
      </button>
      <input ref={directoryInput} type="file" hidden aria-label="Dossier des exports Sage" onChange={chooseDirectory} />
      <button type="button" className="button primary" disabled={!canRun || !!replacement} onClick={() => void launch()}>
        {running ? "Import en cours…" : runError ? "Réessayer l’import" : "Lancer l’import"}
      </button>
    </div>
    <p style={{ margin: 0 }}>Dans le sélecteur Windows, collez le chemin du partage dans la barre d’adresse.</p>
    {legacyPath && <p style={{ margin: 0 }}>
      Dossier précédemment utilisé <code style={{ overflowWrap: "anywhere" }}>{legacyPath}</code>
    </p>}

    {(selected.achats || selected.pointages) && <section aria-label="Fichiers sélectionnés">
      <h3 style={{ margin: "0 0 6px" }}>Fichiers à importer</h3>
      <div className="workspace-table-wrap">
        <table className="data-table compact" style={{ minWidth: 0, overflowWrap: "anywhere" }}>
          <thead><tr><th>Export</th><th>Fichier</th><th>Taille</th><th>Modifié</th></tr></thead>
          <tbody>{FOLDERS.map(folder => {
            const file = selected[folder];
            return <tr key={folder}>
              <td>{folderLabels[folder]}</td>
              <td>{file ? basename(file.name) : "Aucun CSV trouvé directement dans ce dossier"}</td>
              <td className="numeric">{file ? formatBytes(file.size) : "—"}</td>
              <td>{file ? formatDate(file.lastModified) : "—"}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
    </section>}
    {selectionError && <p className="form-error" role="alert">{selectionError}</p>}
    {replacement && <section aria-label="Confirmer le remplacement">
      <p role="alert"><strong>{replacement.message || "Ce lot remplacera les données Sage actuelles pour tout le portefeuille."}</strong></p>
      <ul>{replacement.sources.map(source => <li key={source.source}>
        {source.folder} · {source.previous_rows} → {source.rows} lignes
        {source.missing_projects ? ` · ${source.missing_projects} affaire(s) absente(s)` : ""}
        {source.loses_source_date ? " · Date de source inconnue" : ""}
      </li>)}</ul>
      <div className="inline-form">
        <button type="button" className="button secondary" disabled={running} onClick={() => {setReplacement(null);setNotice("Import annulé. Les données sont conservées.");}}>Annuler</button>
        <button type="button" className="button primary" disabled={running} onClick={() => void launch(replacement.confirmation)}>Confirmer le remplacement</button>
      </div>
    </section>}
    {running && <span role="status">Import Sage en cours…</span>}
    {runError && <div className="form-error" role="alert"><strong>{runError}</strong></div>}
    {notice && <p className="form-notice" role="status">{notice}</p>}

    <section aria-label="Dernier import Sage">
      <div className="inline-form">
        <h3 style={{ margin: "0 0 6px" }}>Dernier import</h3>
        <button type="button" className="button secondary sm" disabled={running || statusLoading} onClick={() => void readStatus()}>Actualiser</button>
      </div>
      {statusLoading && !status && <LoadingState label="Chargement du dernier import Sage" />}
      {statusError && <div className="form-error" role="alert">
        <strong>{statusError}</strong>
        <div style={{ marginTop: 8 }}><button type="button" className="button secondary" onClick={() => void readStatus()}>Réessayer</button></div>
      </div>}
      {status?.batch && <div style={{ display: "grid", gap: 8 }}>
        <p style={{ margin: 0 }}>
          <strong>{batchLabels[status.batch.status] ?? "État indisponible"}</strong>
          {" · "}{formatBatchDate(status.batch.finished_at || status.batch.started_at)}
          {typeof status.batch.total_rows === "number" ? ` · ${status.batch.total_rows} ligne${status.batch.total_rows > 1 ? "s" : ""}` : ""}
        </p>
        {status.batch.error_message && <p className="form-error" role="alert">{status.batch.error_message}</p>}
        {failed && <p>Les données du dernier import réussi restent disponibles. Corrigez les exports puis relancez l’import.</p>}
        <SourceTable sources={status.sources} />
      </div>}
      {status && !status.batch && <p>Aucun import exécuté pour le moment.</p>}
    </section>
  </section>;
}
