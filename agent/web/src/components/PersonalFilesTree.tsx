import {useEffect, useState} from 'react';
import {personalFilesApi, type PersonalFilesCrumb, type PersonalFilesListing} from '../lib/personalFilesApi';
import {Glyph, P} from '../os/icons';

export type FolderPage = {children: PersonalFilesCrumb[]; revision: number};

type TreeProps = {
  active: boolean;
  current: string | null;
  trail: PersonalFilesCrumb[];
  pages: ReadonlyMap<string, FolderPage>;
  revision: number;
  remember: (listing: PersonalFilesListing, revision: number) => void;
  onSelect: (id: string) => void;
  onTrash: () => void;
  locked: boolean;
};

type BranchState = TreeProps & {
  expanded: ReadonlySet<string>;
  onToggle: (id: string) => void;
};

const root = {id: '', name: 'Mes fichiers'};

function FolderBranch({node, tree}: {node: PersonalFilesCrumb; tree: BranchState}) {
  const {active, current, expanded, pages, revision, remember, onSelect, onToggle, locked} = tree;
  const {id, name} = node;
  const open = expanded.has(id);
  const selected = id === current;
  const page = pages.get(id);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    setFailed(false);
    if (!active || !open || selected || page?.revision === revision) return;
    const request = new AbortController();
    personalFilesApi.list(id, false, request.signal).then(result => {
      if (!request.signal.aborted) remember(result, revision);
    }).catch(() => {
      if (!request.signal.aborted) setFailed(true);
    });
    return () => request.abort();
  }, [active, open, selected, id, page?.revision, remember, retry, revision]);

  return <li>
    <div className="personal-files-tree-row" data-current={selected || undefined}>
      <button type="button" className="personal-files-tree-toggle"
        aria-label={`${open ? 'Replier' : 'Développer'} ${name}`} aria-expanded={open} onClick={() => onToggle(id)}>
        <Glyph d={P.chevR} size={13}/>
      </button>
      <button type="button" className="personal-files-tree-link" title={name} disabled={locked && !selected}
        aria-current={selected ? 'location' : undefined} onClick={() => onSelect(id)}>
        <Glyph d={P.folder} size={16}/><span>{name}</span>
      </button>
    </div>
    {open && <>
      {page && (page.children.length ? <ul>{page.children.map(child => <FolderBranch key={child.id} node={child} tree={tree}/>)}</ul>
        : <span className="personal-files-tree-status">Aucun sous-dossier</span>)}
      {failed ? <button type="button" className="workspace-text-button personal-files-tree-status"
        aria-label={`Réessayer de charger ${name}`} onClick={() => setRetry(value => value + 1)}>Réessayer</button>
        : !page && !selected && <span className="personal-files-tree-status" role="status">Chargement…</span>}
    </>}
  </li>;
}

export function PersonalFilesTree(props: TreeProps) {
  const [expanded, setExpanded] = useState<ReadonlySet<string>>(() => new Set(['']));
  const {trail, current, locked, onTrash} = props;

  useEffect(() => {
    setExpanded(previous => new Set([...previous, ...trail.slice(0, -1).map(folder => folder.id)]));
  }, [trail]);

  function toggle(id: string) {
    setExpanded(previous => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return <nav className="personal-files-tree" aria-label="Dossiers">
    <h2>Dossiers</h2>
    <ul><FolderBranch node={root} tree={{...props, expanded, onToggle: toggle}}/></ul>
    <button type="button" className="personal-files-tree-trash personal-files-tree-link" disabled={locked}
      aria-label="Ouvrir la corbeille" aria-current={current === null ? 'location' : undefined} onClick={onTrash}>
      <Glyph d={P.trash} size={16}/><span>Corbeille</span>
    </button>
  </nav>;
}
