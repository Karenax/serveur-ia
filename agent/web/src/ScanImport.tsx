import { useRef, useState } from "react";
import type { ProjectCreateProps } from "./components/WorkspaceShell";
import { ErrorState } from "./components/Ui";
import { api } from "./lib/api";
import "./styles/app.css";

/* Création de projet : manuel ou depuis un dossier réseau (scan TDAO/TDSP) */
export function ScanImport({ reload, close, onCreated }: ProjectCreateProps) {
  const [mode, setMode] = useState<"manual" | "folder">("folder");
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const creatingRef = useRef(false);

  const scan = async () => {
    if (!folder.trim()) return;
    try {
      setScanning(true);
      setError("");
      setPreview(null);
      const p: any = await api.scanFolder(folder.trim());
      setPreview(p);
      setCode(p.code || "");
      setTitle(p.title || "");
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {
      setScanning(false);
    }
  };

  const createManual = async () => {
    if (!title.trim() || creatingRef.current) return;
    creatingRef.current=true;setCreating(true);setError("");
    try {
      const result=await api.createProject(code.trim(), title.trim());
      if(onCreated)await onCreated(result.id);else{await reload();close();}
      setCode("");setTitle("");setPreview(null);
    } catch (e: any) {setError(String(e.message || e));}
    finally {creatingRef.current=false;setCreating(false);}
  };

  const doImport = async () => {
    if(creatingRef.current)return;
    creatingRef.current=true;setCreating(true);
    try {
      setError("");
      const result:any=await api.importFolder(folder.trim(), code.trim() || undefined, title.trim() || undefined);
      if(onCreated)await onCreated(result.project_id || result.id);else{await reload();close();}
      setCode("");setTitle("");setFolder("");setPreview(null);
    } catch (e: any) {
      setError(String(e.message || e));
    } finally {creatingRef.current=false;setCreating(false);}
  };

  return (
    <div className="card">
      <div className="mp-subtabs">
        <button type="button" disabled={creating} className={mode === "folder" ? "active" : ""} onClick={() => setMode("folder")}>
          Depuis dossier réseau
        </button>
        <button type="button" disabled={creating} className={mode === "manual" ? "active" : ""} onClick={() => setMode("manual")}>
          Manuel
        </button>
      </div>

      {error && <ErrorState message={error}/>}

      {mode === "manual" ? (
        <div className="inline-form">
          <label className="ux-field">Code du projet<input className="input" placeholder="Code (ex : AIRB25LTH0806-A)" value={code} onChange={(e) => setCode(e.target.value)} style={{ width: 220 }} /></label>
          <label className="ux-field">Titre du projet<input className="input" placeholder="Titre du projet" value={title} onChange={(e) => setTitle(e.target.value)} style={{ width: 320 }} /></label>
          <button className="button primary" disabled={creating || !title.trim()} onClick={createManual}>{creating ? "Création…" : "Créer"}</button>
        </div>
      ) : (
        <div>
          <div className="inline-form">
            <label className="ux-field" style={{flex:1}}>Dossier réseau du projet<input
              className="input"
              aria-label="Dossier réseau du projet"
              placeholder="Chemin réseau — ex : V:\00 - AIRB26LTx0000-A - Description"
              value={folder}
              onChange={(e) => setFolder(e.target.value)}
              style={{ flex: 1, minWidth: 320 }}
            /></label>
            <button className="button secondary" onClick={scan} disabled={scanning || creating}>
              {scanning ? "Scan…" : "🔍 Scanner"}
            </button>
          </div>
          {preview && (
            <div className="card">
              {(preview.warnings || []).map((warning:string,index:number)=><p key={index} role="alert">{warning}</p>)}
              <table className="data-table compact">
                <tbody>
                  <tr><td>Code détecté</td><td><b>{preview.code}</b></td></tr>
                  <tr><td>Titre</td><td><b>{preview.title}</b></td></tr>
                  <tr><td>Client</td><td>{preview.client_name || "—"} {preview.offer_number && `(offre ${preview.offer_number})`}</td></tr>
                  <tr><td>TDAO</td><td>{preview.tdao_file || "non trouvé"}</td></tr>
                  <tr><td>TDSP</td><td>{preview.tdsp_file || "non trouvé"}</td></tr>
                  <tr><td>Heures TDAO</td><td><b>{preview.budget_h} h</b></td></tr>
                </tbody>
              </table>
              <div className="inline-form">
                <input className="input" aria-label="Code" value={code} onChange={(e) => setCode(e.target.value)} style={{ width: 200 }} />
                <input className="input" aria-label="Titre" value={title} onChange={(e) => setTitle(e.target.value)} style={{ width: 300 }} />
                <button className="button primary" disabled={creating} onClick={doImport}>{creating ? "Import…" : "Importer le projet"}</button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* Comptes rendus de réunion (onglet Revues) : décisions + actions → tâches */
