import { useEffect, useState } from "react";
import { EmptyState, ErrorState } from "./components/Ui";
import { api, type SageStatus } from "./lib/api";
import "./styles/app.css";

/* Import Sage : configuration du partage + lancement + statut par source */
export function SagePanel() {
  const [root, setRoot] = useState("");
  const [status, setStatus] = useState<SageStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [operation, setOperation] = useState<"save" | "import" | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [statusError, setStatusError] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const [config, current] = await Promise.all([api.sageConfig(), api.sageStatus()]);
      setRoot(config.root_path);
      setStatus(current);
      setStatusError("");
    } catch (failure) {
      setStatusError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { void load(); }, []);

  const save = async () => {
    setOperation("save");
    setNotice("");
    setError("");
    try {
      await api.saveSageConfig(root.trim());
      setNotice("Dossier enregistré.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setOperation(null);
    }
  };

  const importSage = async () => {
    setOperation("import");
    setNotice("");
    setError("");
    setStatusError("");
    try {
      const result = await api.sageRun();
      setNotice(`${result.total_rows} ligne(s) importée(s).`);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      try {
        setStatus(await api.sageStatus());
      } catch (failure) {
        setStatusError(failure instanceof Error ? failure.message : String(failure));
      } finally {
        setOperation(null);
      }
    }
  };

  const importError = error || status?.batch?.error_message;
  const locked = loading || operation !== null;

  return (
    <div>
      <div className="card">
        <b>Exports Sage (CSV `;` — dossiers Achats, Pointages)</b>
        <div className="inline-form">
          <input
            className="input"
            aria-label="Racine des exports Sage"
            placeholder="Chemin réseau — ex : \\serveur\Sage\Exports"
            value={root}
            disabled={locked}
            onChange={(event) => setRoot(event.target.value)}
            style={{ flex: 1, minWidth: 300 }}
          />
          <button type="button" className="button secondary" disabled={locked || !root.trim()} onClick={save}>
            Enregistrer
          </button>
          <button type="button" className="button primary" disabled={locked} onClick={importSage}>
            {operation === "import" ? "Import en cours…" : "Lancer l’import"}
          </button>
        </div>
        {notice && <p role="status">{notice}</p>}
        {importError && <p role="alert">{importError}</p>}
        {statusError && <ErrorState message={statusError} retry={load} />}
      </div>
      {status?.sources.length ? (
        <table className="data-table compact">
          <thead><tr><th>Source</th><th>Fichier</th><th>Lignes</th></tr></thead>
          <tbody>
            {status.sources.map((source) => (
              <tr key={source.source}><td>{source.folder}</td><td>{source.file_name}</td><td>{source.rows}</td></tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {status && !status.batch && <EmptyState title="Jamais importé" detail="Enregistrez le dossier des exports, puis lancez l’import." />}
    </div>
  );
}
