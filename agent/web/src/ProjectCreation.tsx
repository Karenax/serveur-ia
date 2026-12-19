import { useEffect, useRef, useState } from "react";
import { api, type FolderAnalysis } from "./lib/api";
import type { ProjectCreateProps } from "./components/WorkspaceShell";
import "./progressive-options.css";

type SelectedProjectFolder = {
  name: string;
  files: {kind: 'tdao' | 'tdsp' | 'offer'; file: File; relative: string}[];
};

function selectedProjectFolder(files: FileList): SelectedProjectFolder | null {
  const name = files[0]?.webkitRelativePath.split('/')[0];
  if (!name) return null;
  const candidates = Array.from(files).flatMap(file => {
    const [root, ...parts] = file.webkitRelativePath.split('/');
    return root === name && parts.length > 0 && parts.length <= 4
      && !parts.some(part => part.startsWith('.') || part.startsWith('~'))
      ? [{file, relative:parts.join('/'), depth:parts.length}] : [];
  }).sort((a,b) => a.depth - b.depth || b.file.lastModified - a.file.lastModified
    || a.relative.localeCompare(b.relative, 'fr'));
  const selected: SelectedProjectFolder['files'] = [];
  for (const kind of ['tdao','tdsp','offer'] as const) {
    const match = candidates.find(({file}) => kind === 'offer'
      ? /\b(?:offre|devis)\b/i.test(file.name.replace(/_/g, ' ')) && /\.(pdf|docx|xls[xm]?)$/i.test(file.name)
      : file.name.toLowerCase().includes(kind) && /\.xls[xm]?$/i.test(file.name));
    if (match) selected.push({kind,file:match.file,relative:match.relative});
  }
  return {name,files:selected};
}

function projectFolderAnalysisForm(selection: SelectedProjectFolder, reference: string) {
  const body = new FormData();
  body.set('folder_name', selection.name);
  body.set('folder_reference', reference);
  for (const {kind,file,relative} of selection.files) {
    body.set(kind+'_path', relative);
    if (kind !== 'offer' && /\.xls[xm]$/i.test(file.name)) body.set(kind,file,relative);
  }
  return body;
}

const projectFolderLinkNames: Record<string,string> = {offre:'Offre', dernier_tdao:'TDAO', dernier_tdsp:'TDSP'};

/* Création de projet depuis un dossier ou par saisie manuelle. */
export function ScanImport({ reload, close, onCreated, canImport = true }: ProjectCreateProps) {
  const windows = document.body.dataset.kiaraWindows === 'true';
  const [mode, setMode] = useState<"manual" | "folder">(canImport ? "folder" : "manual");
  const [code, setCode] = useState("");
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState("");
  const [roots, setRoots] = useState<string[]>();
  const [selection, setSelection] = useState<SelectedProjectFolder|null>(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [created, setCreated] = useState<{id:string; folder:string; client_name?:string; offer_number?:string}|null>(null);
  const [analysis, setAnalysis] = useState<FolderAnalysis|null>(null);
  const creatingRef = useRef(false);
  const directoryInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!windows || !canImport || mode !== "folder") return;
    const request = new AbortController();
    void api.projectImportRoots(request.signal).then(result => {
      if (!request.signal.aborted) setRoots(result.roots);
    }).catch(() => {
      if (!request.signal.aborted) setRoots(undefined);
    });
    return () => request.abort();
  }, [canImport, mode, windows]);

  useEffect(() => {
    if (!choosing) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const state = await api.projectFolderDialog('status', controller.signal);
        if (controller.signal.aborted) return;
        if (state.choosing) {
          timer = setTimeout(poll, 350);
          return;
        }
        if (state.folder) setFolder(state.folder);
        setError(state.error || "");
        setChoosing(false);
      } catch (failure) {
        if (controller.signal.aborted) return;
        setError(failure instanceof Error ? failure.message : "Le choix du dossier a échoué.");
        setChoosing(false);
      }
    };
    void poll();
    return () => {controller.abort(); clearTimeout(timer);};
  }, [choosing]);

  useEffect(() => {
    if (!windows || !created || analysis?.status !== 'pending') return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const result = await api.projectFolderAnalysisStatus(created.id, controller.signal);
        if (controller.signal.aborted) return;
        setAnalysis(result);
        if (result.status === 'pending') timer = setTimeout(poll, 900);
      } catch {
        if (!controller.signal.aborted) timer = setTimeout(poll, 2500);
      }
    };
    void poll();
    return () => {controller.abort(); clearTimeout(timer);};
  }, [analysis?.status, created, windows]);

  const chooseFolder = async () => {
    if (!windows) {
      directoryInput.current?.click();
      return;
    }
    setError("");
    try {
      const state = await api.projectFolderDialog('choose');
      if (!state.choosing && state.folder) setFolder(state.folder);
      setChoosing(state.choosing);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Le sélecteur de dossier est indisponible.");
    }
  };

  const openProject = async (id: string) => {
    if (onCreated) await onCreated(id);
    else {await reload(); close();}
  };

  const analyze = async (project: {id:string;folder:string}) => {
    setAnalysis(windows ? null : {status:'pending'});
    try {
      if (windows) {
        setAnalysis(await api.startProjectFolderAnalysis(project.id, project.folder));
      } else if (selection) {
        const result = await api.applyProjectFolderAnalysis(project.id, projectFolderAnalysisForm(selection, project.folder));
        setAnalysis({status:'done', ...result});
      }
    } catch (failure) {
      setAnalysis({status:'error', message:failure instanceof Error ? failure.message : "L’analyse du dossier a échoué."});
    }
  };

  const createProject = async () => {
    if (creatingRef.current || created) return;
    const fromFolder = mode === 'folder' && canImport;
    if (fromFolder ? (windows ? !folder.trim() : !selection) : !title.trim()) return;
    creatingRef.current = true;
    setCreating(true);
    setError("");
    try {
      if (!fromFolder) {
        const project = await api.createProject(code.trim(), title.trim());
        await openProject(project.id);
        return;
      }
      const reference = windows ? (await api.validateProjectFolder(folder.trim())).folder : folder.trim();
      const name = windows ? reference.split(/[\\/]/).filter(Boolean).pop()! : selection!.name;
      const project = await api.createProject(code.trim(), title.trim(), {folder_name:name, folder_reference:reference});
      const result = {...project,folder:reference};
      setCreated(result);
      await analyze(result);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "La création du projet a échoué.");
    } finally {
      creatingRef.current = false;
      setCreating(false);
    }
  };

  const clientName = analysis?.client_name || created?.client_name;
  const offerNumber = analysis?.offer_number || created?.offer_number;
  if (created) return (
    <div className="card">
      <h3>Projet créé</h3>
      {(clientName || offerNumber) && <p>{[clientName, offerNumber && 'Offre '+offerNumber].filter(Boolean).join(' · ')}</p>}
      <p role={analysis?.status === 'error' ? "alert" : "status"}>{analysis?.message || (analysis?.status === 'done'
        ? (analysis.links?.length ? 'Liens enregistrés · '+analysis.links.map(link=>projectFolderLinkNames[link] || link).join(', ')
          : "Analyse terminée. Aucun nouveau lien à enregistrer.")
        : analysis?.status === 'idle' ? "Le suivi de l’analyse n’est plus disponible." : "Recherche des fichiers du projet…")}</p>
      {analysis?.warnings?.map(warning=><p key={warning} role="alert">{warning}</p>)}
      {error && <p role="alert">{error}</p>}
      <div className="inline-form">
        <button type="button" className="button primary"
          onClick={()=>void openProject(created.id).catch(failure=>setError(String(failure.message || failure)))}>Ouvrir le projet</button>
        {windows && created.folder && <button type="button" className="button secondary"
          onClick={()=>void api.openPath(created.folder, created.id).catch(failure=>setError(String(failure.message || failure)))}>
          Ouvrir le dossier réseau
        </button>}
        {(analysis?.status === 'error' || analysis?.status === 'idle') &&
          <button type="button" className="button secondary" onClick={()=>void analyze(created)}>Relancer l’analyse</button>}
      </div>
    </div>
  );

  const fromFolder = mode === 'folder' && canImport;
  return (
    <div className="card">
      {canImport && <div className="mp-subtabs">
        <button type="button" disabled={choosing || creating} aria-pressed={fromFolder}
          className={fromFolder ? "active" : ""} onClick={() => setMode("folder")}>Depuis un dossier réseau</button>
        <button type="button" disabled={choosing || creating} aria-pressed={!fromFolder}
          className={!fromFolder ? "active" : ""} onClick={() => setMode("manual")}>Création manuelle</button>
      </div>}
      {error && <p role="alert">{error}</p>}
      <form onSubmit={event => {event.preventDefault(); void createProject();}}>
        {fromFolder && <>
          <div className="inline-form" style={{alignItems:'flex-end'}}>
            <label className="ux-field" style={{flex:1,minWidth:240}}>{windows ? "Dossier réseau du projet" : "Chemin réseau (facultatif)"}
              <input className="input" placeholder="V:\Affaires\Code - Description" value={folder}
                ref={folderInput}
                disabled={choosing || creating} onChange={event=>{setFolder(event.target.value); setError("");}} />
            </label>
            <button type="button" className="button secondary" disabled={choosing || creating}
              onClick={()=>void chooseFolder()}>{choosing ? "Sélecteur ouvert…" : "Choisir un dossier réseau"}</button>
          </div>
          {!!roots?.length && <details className="progressive-options">
            <summary>Dossiers de départ autorisés</summary>
            <ul>{roots.map(root => <li key={root}>
              <button type="button" className="workspace-text-button" style={{overflowWrap:'anywhere',textAlign:'left'}}
                aria-label={"Utiliser " + root} disabled={choosing || creating} onClick={() => {
                  setFolder(root);
                  setError("");
                  folderInput.current?.focus();
                }}>{root}</button>
            </li>)}</ul>
          </details>}
          {!windows && <>
            <input ref={directoryInput} type="file" {...{webkitdirectory:''}} multiple hidden
              aria-label="Choisir le dossier réseau du projet" onChange={event => {
                const files = event.currentTarget.files;
                if (!files?.length) return;
                const selected = selectedProjectFolder(files);
                event.currentTarget.value = '';
                setSelection(selected);
                setError(selected ? "" : "Impossible de lire la sélection. Choisissez à nouveau le dossier.");
              }} />
            {selection && <p role="status">Dossier sélectionné — {selection.name}</p>}
          </>}
          <p>Le code et le titre sont repris du nom du dossier si les champs restent vides.</p>
        </>}
        <div className="inline-form" style={{alignItems:'flex-end'}}>
          <label className="ux-field">{fromFolder ? "Code du projet (facultatif)" : "Code du projet"}
            <input className="input" placeholder={fromFolder ? "Ex. AIRB26LTI743372-A" : "Code (ex : AIRB25LTH0806-A)"} value={code}
              disabled={creating} onChange={event=>setCode(event.target.value)} />
          </label>
          <label className="ux-field" style={{minWidth:240}}>{fromFolder ? "Titre du projet (facultatif)" : "Titre du projet"}
            <input className="input" placeholder="Titre du projet" value={title}
              disabled={creating} onChange={event=>setTitle(event.target.value)} />
          </label>
          <button type="submit" className="button primary"
            disabled={choosing || creating || (fromFolder ? (windows ? !folder.trim() : !selection) : !title.trim())}>
            {creating ? "Création…" : "Créer le projet"}
          </button>
        </div>
      </form>
    </div>
  );
}
