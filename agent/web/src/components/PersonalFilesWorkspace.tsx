import {Fragment, useCallback, useEffect, useId, useMemo, useRef, useState, type DragEvent, type KeyboardEvent} from 'react';
import {
  PersonalFilesHttpError, personalFilesApi,
  type PersonalFileEntry, type PersonalFilesCrumb, type PersonalFilesListing, type UploadChoice,
} from '../lib/personalFilesApi';
import {PersonalFilesTree, type FolderPage} from './PersonalFilesTree';
import {EmptyState, LoadingState} from './Ui';
import {Glyph, P} from '../os/icons';
import './personal-files.css';

type Conflict = {file: File; existing: PersonalFileEntry[]};
const scanLabels = {clean: 'Disponible', pending: 'Contrôle en cours', blocked: 'Bloqué', error: 'Contrôle à reprendre'} as const;

function sizeLabel(bytes: number | null) {
  if (bytes === null || bytes === undefined) return '—';
  if (bytes < 1024) return `${bytes} o`;
  const units = ['ko', 'Mo', 'Go', 'To'];
  let value = bytes / 1024, index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return `${new Intl.NumberFormat('fr-FR', {maximumFractionDigits: 1}).format(value)} ${units[index]}`;
}

function dateLabel(value: string | null) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  try {
    return new Intl.DateTimeFormat('fr-FR', {dateStyle: 'short', timeStyle: 'short'}).format(date);
  } catch {
    return '—';
  }
}

function errorLabel(error: unknown) {
  if (error instanceof PersonalFilesHttpError) return error.message;
  if (error instanceof DOMException && error.name === 'AbortError') return 'Le service n’a pas répondu à temps. Réessayez.';
  return error instanceof Error && error.message ? error.message : 'Opération impossible. Réessayez.';
}

export function PersonalFilesWorkspace({active}: {active: boolean}) {
  const [loadedListing, setListing] = useState<PersonalFilesListing | null>(null);
  const [folder, setFolder] = useState('');
  const [trash, setTrash] = useState(false);
  const [folderTrail, setFolderTrail] = useState<PersonalFilesCrumb[]>([]);
  const [folderPages, setFolderPages] = useState<ReadonlyMap<string, FolderPage>>(() => new Map());
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [renaming, setRenaming] = useState<{id: string; name: string} | null>(null);
  const [moving, setMoving] = useState<{id: string; target: string} | null>(null);
  const [folderChoices, setFolderChoices] = useState<{id: string; name: string}[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [actionsFor, setActionsFor] = useState<string | null>(null);
  const [newFolder, setNewFolder] = useState('');
  const [busy, setBusy] = useState('');
  const [transfer, setTransfer] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [dragging, setDragging] = useState(false);
  const uploadInput = useRef<HTMLInputElement>(null);
  const uploadButton = useRef<HTMLButtonElement>(null);
  const createButton = useRef<HTMLButtonElement>(null);
  const actionButton = useRef<HTMLButtonElement | null>(null);
  const actionGroup = useId();
  const table = useRef<HTMLTableElement>(null);
  const renameInput = useRef<HTMLInputElement>(null);
  const createInput = useRef<HTMLInputElement>(null);
  const keepBoth = useRef<HTMLButtonElement>(null);

  const listing = loadedListing?.trash === trash && (trash || loadedListing.folder.id === folder) ? loadedListing : null;
  const reload = () => {
    setFolderChoices(null);
    setRefresh(value => value + 1);
  };
  const writable = listing?.writable ?? false;
  const rememberFolder = useCallback((result: PersonalFilesListing, revision: number) => {
    const children = result.items.filter(item => item.kind === 'folder' && item.id)
      .map(({id, name}) => ({id, name}));
    setFolderPages(previous => {
      if ((previous.get(result.folder.id)?.revision ?? -1) > revision) return previous;
      return new Map(previous).set(result.folder.id, {children, revision});
    });
  }, []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    personalFilesApi.list(folder, trash, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      setListing(result);
      if (!trash) {
        rememberFolder(result, refresh);
        setFolderTrail(result.breadcrumb);
      }
    }).catch(reason => {
      if (!controller.signal.aborted) setError(errorLabel(reason));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [active, folder, trash, refresh, rememberFolder]);

  useEffect(() => {
    if (conflict) keepBoth.current?.focus();
  }, [conflict]);

  useEffect(() => {
    if (renaming) renameInput.current?.focus();
  }, [renaming]);

  useEffect(() => {
    if (creating) createInput.current?.focus();
  }, [creating]);

  const filtered = useMemo(() => {
    const term = query.trim().toLocaleLowerCase('fr');
    return (listing?.items ?? []).filter(item => !term || item.name.toLocaleLowerCase('fr').includes(term));
  }, [listing, query]);

  function resetNavigation() {
    setQuery('');
    setActionsFor(null);
    setRenaming(null);
    setMoving(null);
    setConflict(null);
    setCreating(false);
    setNewFolder('');
    setNotice('');
  }

  function openFolder(id: string) {
    if (busy || (id === folder && !trash)) return;
    resetNavigation();
    setTrash(false);
    setFolder(id);
  }

  function openTrash() {
    if (busy || trash) return;
    resetNavigation();
    setTrash(true);
  }

  async function upload(file: File, choice?: UploadChoice) {
    if (busy) return;
    setBusy(file.name);
    setTransfer(file.name);
    setError('');
    try {
      const result = await personalFilesApi.upload(file, folder, choice);
      if (result.kind === 'duplicate') {
        setConflict({file, existing: result.existing});
        return;
      }
      setConflict(null);
      const stored = result.item.name || file.name;
      if (result.item.scan === 'blocked') {
        setError(`« ${stored} » a été bloqué par le contrôle antivirus. Il n’est pas disponible au téléchargement.`);
      } else {
        setNotice(result.item.scan === 'pending'
          ? `« ${stored} » est en cours de contrôle. Il sera disponible une fois l’analyse terminée.`
          : `« ${stored} » est disponible.`);
      }
      reload();
    } catch (reason) {
      setConflict(null);
      setError(errorLabel(reason));
    } finally {
      setBusy('');
      setTransfer('');
    }
  }

  function dropUpload(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    if (!writable || busy || trash || full) return;
    const files = Array.from(event.dataTransfer.files ?? []);
    if (!files.length) return;
    if (files.length > 1) {
      setError('Déposez un fichier à la fois.');
      return;
    }
    void upload(files[0]);
  }

  async function download(entry: PersonalFileEntry) {
    if (entry.scan === 'blocked') {
      setError(`« ${entry.name} » est bloqué par le contrôle antivirus et reste indisponible.`);
      return;
    }
    if (entry.scan !== 'clean') {
      setError(`Le contrôle de « ${entry.name} » n’est pas terminé. Le téléchargement sera possible une fois l’analyse finie.`);
      return;
    }
    setError('');
    try {
      const blob = await personalFilesApi.download(entry);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = entry.name;
      link.rel = 'noopener';
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30_000);
      setNotice(`Téléchargement de « ${entry.name} » préparé.`);
    } catch (reason) {
      setError(errorLabel(reason));
    }
  }

  async function rename() {
    if (!renaming) return;
    const name = renaming.name.trim();
    if (!name) {setError('Le nom ne peut pas être vide.'); return;}
    if (/[\\/]/.test(name)) {setError('Le nom ne doit pas contenir / ni \\, ni chemin de dossier.'); return;}
    setBusy(renaming.id);
    setError('');
    try {
      await personalFilesApi.rename(renaming.id, name,
        listing?.items.find(item => item.id === renaming.id)?.revision ?? null);
      setNotice(`Nouveau nom enregistré : « ${name} ».`);
      setRenaming(null);
      requestAnimationFrame(() => actionButton.current?.focus());
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function openMove(entry: PersonalFileEntry) {
    setRenaming(null);
    setMoving({id: entry.id, target: folder});
    if (folderChoices) return;
    try {
      setFolderChoices(await personalFilesApi.folders());
    } catch (reason) {
      setError(errorLabel(reason));
    }
  }

  async function move() {
    if (!moving) return;
    setBusy(moving.id);
    setError('');
    try {
      await personalFilesApi.move(moving.id, moving.target,
        listing?.items.find(item => item.id === moving.id)?.revision ?? null);
      setNotice('Fichier déplacé.');
      setMoving(null);
      setActionsFor(null);
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function toTrash(entry: PersonalFileEntry) {
    if (!writable || busy) return;
    setBusy(entry.id);
    setError('');
    try {
      await personalFilesApi.trash([entry.id]);
      setNotice(`« ${entry.name} » placé dans la corbeille.`);
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function restore(entry: PersonalFileEntry) {
    setBusy(entry.id);
    setError('');
    try {
      await personalFilesApi.restore([entry.id]);
      setNotice(`« ${entry.name} » restauré.`);
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function purge(entries: PersonalFileEntry[]) {
    if (!entries.length) return;
    const label = entries.length === 1 ? `« ${entries[0].name} »` : `${entries.length} fichiers`;
    if (!window.confirm(`Supprimer définitivement ${label} ? Cette action est irréversible.`)) return;
    setBusy(entries.length === 1 ? entries[0].id : 'purge');
    setError('');
    try {
      await personalFilesApi.purge(entries.map(entry => entry.id));
      setNotice(`${label} supprimé définitivement.`);
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function emptyTrash() {
    if (!window.confirm('Vider la corbeille ? Tous les fichiers supprimés seront perdus définitivement.')) return;
    setBusy('purge');
    setError('');
    try {
      await personalFilesApi.emptyTrash();
      setNotice('Corbeille vidée.');
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  async function createFolder() {
    const name = newFolder.trim();
    if (!name) {setError('Indiquez un nom de dossier.'); return;}
    if (/[\\/]/.test(name)) {setError('Le nom ne doit pas contenir / ni \\, ni chemin de dossier.'); return;}
    setBusy('create');
    setError('');
    try {
      await personalFilesApi.createFolder(name, folder);
      setNotice(`Dossier « ${name} » créé.`);
      setNewFolder('');
      setCreating(false);
      requestAnimationFrame(() => createButton.current?.focus());
      reload();
    } catch (reason) {
      setError(errorLabel(reason));
    } finally {
      setBusy('');
    }
  }

  function cancelConflict() {
    setConflict(null);
    uploadButton.current?.focus();
  }

  function closeActions() {
    setActionsFor(null);
    setMoving(null);
    actionButton.current?.focus();
  }

  function cancelCreate() {
    setCreating(false);
    setNewFolder('');
    createButton.current?.focus();
  }

  function tableKeys(event: KeyboardEvent<HTMLElement>) {
    const target = event.target as HTMLElement;
    const row = target.closest<HTMLElement>('[data-file-row]');
    if (!row) return;
    const rows = Array.from(table.current?.querySelectorAll<HTMLButtonElement>('[data-file-row]') ?? []);
    const index = rows.indexOf(row as HTMLButtonElement);
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const next = event.key === 'ArrowDown' ? Math.min(index + 1, rows.length - 1) : Math.max(index - 1, 0);
      rows[next]?.focus();
    } else if (event.key === 'Home' || event.key === 'End') {
      event.preventDefault();
      rows[event.key === 'Home' ? 0 : rows.length - 1]?.focus();
    } else if (event.key === 'Delete' && !trash && writable) {
      event.preventDefault();
      const entry = listing?.items.find(item => item.id === row.dataset.fileId);
      if (entry) void toTrash(entry);
    }
  }

  const quota = listing?.quota;
  const trail = listing?.breadcrumb ?? [{id: folder, name: folder ? (loading ? 'Chargement…' : 'Dossier') : 'Mes fichiers'}];
  const parent = trail[trail.length - 2];
  const full = !!quota && quota.limitBytes > 0 && quota.usedBytes >= quota.limitBytes;
  const percent = quota && quota.limitBytes > 0 ? Math.min(100, Math.round(quota.usedBytes / quota.limitBytes * 100)) : 0;

  return <section className={`personal-files${dragging ? ' is-dragging' : ''}`} aria-label="Mes fichiers"
    onDragOver={event => {if (writable && !busy && !trash && !full) {event.preventDefault(); setDragging(true);}}}
    onDragLeave={event => {if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);}}
    onDrop={dropUpload}>
    <header className="personal-files-header">
      <h1>Mes fichiers</h1>
      <div className="personal-files-actions">
        {!trash && writable && <>
          <button ref={createButton} type="button" className="button secondary" disabled={!!busy} onClick={() => setCreating(value => !value)} aria-expanded={creating}>
            Nouveau dossier
          </button>
          <button ref={uploadButton} type="button" className="button primary" disabled={!!busy || full}
            onClick={() => uploadInput.current?.click()}>Déposer un fichier</button>
          <input ref={uploadInput} type="file" className="personal-files-file-input" tabIndex={-1}
            disabled={!!busy || full} aria-label="Choisir un fichier à déposer" onChange={event => {
              const files = Array.from(event.target.files ?? []);
              event.target.value = '';
              if (files.length) void upload(files[0]);
            }}/>
        </>}
        {trash && <button type="button" className="button secondary" disabled={!!busy}
          onClick={() => openFolder(folder)}>Retour aux fichiers</button>}
        <button type="button" className="workspace-icon-button personal-files-tool" onClick={reload} disabled={loading}
          aria-label="Actualiser" title="Actualiser"><Glyph d={P.sync} size={17}/></button>
      </div>
    </header>

    <div className="personal-files-toolbar">
      <nav className="personal-files-breadcrumb" aria-label="Dossier courant">
        <button type="button" className="workspace-icon-button personal-files-tool" title="Dossier parent"
          aria-label="Dossier parent" disabled={!!busy || !parent || trash} onClick={() => parent && openFolder(parent.id)}>
          <Glyph d={['M12 19V5m-6 6 6-6 6 6']} size={16}/>
        </button>
        {trash ? <span aria-current="page">Corbeille</span> : trail.map((crumb, index, all) => (
          <span key={crumb.id}>
            {index > 0 && <Glyph d={P.chevR} size={12}/>}
            {index === all.length - 1
              ? <span aria-current="page">{crumb.name}</span>
              : <button type="button" className="personal-files-link" disabled={!!busy} onClick={() => openFolder(crumb.id)}>{crumb.name}</button>}
          </span>
        ))}
      </nav>
      <input className="input" type="search" value={query} aria-label="Filtrer les fichiers"
        placeholder="Filtrer par nom…" onChange={event => {setQuery(event.target.value); setActionsFor(null); setMoving(null);}}/>
    </div>

    <div className="personal-files-explorer">
      <PersonalFilesTree active={active} current={trash ? null : folder} trail={folderTrail} pages={folderPages}
        revision={refresh} remember={rememberFolder} onSelect={openFolder} onTrash={openTrash} locked={!!busy}/>
      <div className="personal-files-content" aria-busy={loading}>
        {quota && quota.limitBytes > 0 && <div className="personal-files-quota">
          <span><strong>{sizeLabel(quota.usedBytes)}</strong> sur {sizeLabel(quota.limitBytes)}
            {quota.trashBytes > 0 && <> · {sizeLabel(quota.trashBytes)} en corbeille</>}</span>
          <progress max={100} value={percent} aria-label="Espace utilisé" />
        </div>}

        {!trash && full && <p className="personal-files-warning" role="status">
          L’espace est saturé. Supprimez des fichiers ou videz la corbeille pour en déposer de nouveaux.
        </p>}
        {!trash && <p className="personal-files-policy">
          Tous formats acceptés. Contrôle antivirus avant téléchargement, sans ouverture automatique.
        </p>}
        {listing && !listing.writable && <p className="personal-files-warning" role="status">
          Votre accès permet la consultation des fichiers, sans modification.
        </p>}

        {creating && !trash && <form className="personal-files-inline" onSubmit={event => {event.preventDefault(); void createFolder();}}>
          <label>Nom du dossier
            <input ref={createInput} className="input" value={newFolder} maxLength={120}
              onChange={event => setNewFolder(event.target.value)}
              onKeyDown={event => {if (event.key === 'Escape') {event.stopPropagation(); cancelCreate();}}}/>
          </label>
          <button type="submit" className="button primary" disabled={busy === 'create'}>Créer le dossier</button>
          <button type="button" className="button secondary" onClick={cancelCreate}>Annuler</button>
        </form>}

        {conflict && <div className="personal-files-conflict" role="alertdialog" aria-labelledby="personal-files-conflict-title">
          <div>
            <strong id="personal-files-conflict-title">Un fichier porte déjà ce nom</strong>
            <p>« {conflict.file.name} » existe déjà{conflict.existing[0]?.modifiedAt ? ` (modifié le ${dateLabel(conflict.existing[0].modifiedAt)})` : ''}.</p>
          </div>
          <div className="personal-files-actions">
            <button type="button" className="button secondary" onClick={() => void upload(conflict.file, {replace: conflict.existing[0]})}>Remplacer</button>
            <button ref={keepBoth} type="button" className="button primary" onClick={() => void upload(conflict.file, {keepBoth: true})}>Garder les deux</button>
            <button type="button" className="workspace-text-button" onClick={cancelConflict}>Annuler</button>
          </div>
        </div>}

        {error && <div className="personal-files-error" role="alert">
          <span>{error}</span>
          <button type="button" className="workspace-text-button" onClick={() => setError('')}>Fermer</button>
          <button type="button" className="workspace-text-button" onClick={reload}>Réessayer</button>
        </div>}
        <div className="personal-files-notice" role="status">{notice}</div>

        {transfer && <section className="personal-files-operations" aria-label="Opérations en cours">
          <h2>Transfert et analyse</h2>
          <p role="status">« {transfer} » : envoi et contrôle antivirus en cours.</p>
        </section>}

        {loading && !listing && <LoadingState label="Chargement des fichiers"/>}

        {listing && <div className="personal-files-list" onKeyDown={tableKeys}>
          <table ref={table} className="personal-files-table">
            <caption className="sr-only">{trash ? 'Fichiers dans la corbeille' : `Contenu de ${listing.folder.name}`}</caption>
            <thead><tr>
              <th scope="col">Nom</th><th scope="col">Taille</th><th scope="col">Modifié</th>
              <th scope="col">Contrôle</th><th scope="col"><span className="sr-only">Actions</span></th>
            </tr></thead>
            <tbody>
              {filtered.map(entry => {
                const editing = renaming?.id === entry.id;
                const destination = moving?.id === entry.id;
                const expanded = actionsFor === entry.id;
                const commandsId = `${actionGroup}-${entry.id}`;
                return <Fragment key={entry.id}><tr>
                  <td className="personal-files-name">
                    {editing ? <form className="personal-files-inline" onSubmit={event => {event.preventDefault(); void rename();}}>
                      <input ref={renameInput} className="input" value={renaming.name} maxLength={120}
                        aria-label={`Nouveau nom pour ${entry.name}`}
                        onChange={event => setRenaming({id: entry.id, name: event.target.value})}
                        onKeyDown={event => {if (event.key === 'Escape') {event.stopPropagation(); setRenaming(null); actionButton.current?.focus();}}}/>
                      <button type="submit" className="button primary" disabled={busy === entry.id}>Valider</button>
                      <button type="button" className="workspace-text-button" onClick={() => {setRenaming(null); actionButton.current?.focus();}}>Annuler</button>
                    </form>
                    : <button type="button" className="personal-files-name-button" data-file-row data-file-id={entry.id} title={entry.name}
                      aria-label={entry.kind === 'folder' ? `Ouvrir le dossier ${entry.name}` : `Télécharger ${entry.name}`}
                      onClick={() => entry.kind === 'folder' ? openFolder(entry.id) : void download(entry)}>
                      <Glyph d={entry.kind === 'folder' ? P.folder : ['M6 3h8l4 4v14H6zM14 3v5h5']} size={15}/>
                      <span>{entry.name}</span>
                    </button>}
                  </td>
                  <td className="personal-files-size">{entry.kind === 'folder' ? '—' : sizeLabel(entry.sizeBytes)}</td>
                  <td className="personal-files-date">{dateLabel(entry.trashedAt ?? entry.modifiedAt)}</td>
                  <td>{entry.kind === 'folder' ? <span className="personal-files-size">—</span>
                    : <span className={`personal-files-state ${entry.scan}`}>{scanLabels[entry.scan]}</span>}</td>
                  <td className="personal-files-row-actions">
                    {!trash && (writable || entry.kind === 'file') && <button type="button"
                      className="personal-files-action-toggle" aria-label={`Actions pour ${entry.name}`}
                      title={`Actions pour ${entry.name}`} aria-expanded={expanded} aria-controls={expanded ? commandsId : undefined}
                      disabled={!!busy} onKeyDown={event => {
                        if (expanded && event.key === 'Escape') {event.stopPropagation(); closeActions();}
                      }} onClick={event => {
                        actionButton.current=event.currentTarget;
                        setMoving(null);
                        setRenaming(null);
                        setActionsFor(expanded ? null : entry.id);
                      }}><Glyph d={['M5 12h.01','M12 12h.01','M19 12h.01']} size={18}/></button>}
                    {trash && writable && <>
                      <button type="button" className="workspace-text-button" disabled={!!busy}
                        onClick={() => void restore(entry)}>Restaurer</button>
                      <button type="button" className="workspace-text-button" disabled={!!busy}
                        onClick={() => void purge([entry])}>Supprimer définitivement</button>
                    </>}
                  </td>
                </tr>
                {expanded && !trash && <tr className="personal-files-command-row">
                  <td colSpan={5}><div id={commandsId} role="group" aria-label={`Actions pour ${entry.name}`}
                    onKeyDown={event => {if (event.key === 'Escape') {event.stopPropagation(); closeActions();}}}>
                    {destination ? <form className="personal-files-inline" onSubmit={event => {event.preventDefault(); void move();}}>
                      <select autoFocus className="input" aria-label={`Dossier de destination pour ${entry.name}`} value={moving.target}
                        onChange={event => setMoving({id: entry.id, target: event.target.value})}>
                        <option value="">Mes fichiers</option>
                        {(folderChoices ?? []).filter(choice => choice.id).map(choice => <option key={choice.id} value={choice.id}>{choice.name}</option>)}
                      </select>
                      <button type="submit" className="button primary" disabled={busy === entry.id}>Déplacer</button>
                      <button type="button" className="workspace-text-button" onClick={closeActions}>Annuler</button>
                    </form> : <>
                      {entry.kind === 'file' && <button type="button" className="workspace-text-button"
                        disabled={entry.scan !== 'clean'} onClick={() => {closeActions(); void download(entry);}}>Télécharger</button>}
                      {writable && <button type="button" className="workspace-text-button"
                        onClick={() => {setActionsFor(null); setRenaming({id: entry.id, name: entry.name});}}>Renommer</button>}
                      {writable && <button type="button" className="workspace-text-button"
                        onClick={() => void openMove(entry)}>Déplacer</button>}
                      {writable && <button type="button" className="workspace-text-button"
                        disabled={!!busy} onClick={() => {closeActions(); void toTrash(entry);}}>Mettre à la corbeille</button>}
                    </>}
                  </div></td>
                </tr>}</Fragment>;
              })}
            </tbody>
          </table>
          {!filtered.length && !loading && (trash && !query
            ? <EmptyState title="La corbeille est vide" detail="Les fichiers mis à la corbeille apparaissent ici avant leur suppression définitive."/>
            : <EmptyState title={query ? 'Aucun fichier ne correspond au filtre' : 'Ce dossier est vide'}
              detail={query ? 'Effacez le filtre pour revoir tous les fichiers.' : writable ? 'Déposez un fichier ici ou créez un dossier.' : 'Les fichiers de ce dossier apparaîtront ici.'}/>) }
          {trash && writable && listing.items.length > 0 && !query && <div className="personal-files-trash-actions">
            <button type="button" className="button secondary" disabled={!!busy}
              onClick={() => void emptyTrash()}>Vider la corbeille</button>
          </div>}
        </div>}
      </div>
    </div>
  </section>;
}
