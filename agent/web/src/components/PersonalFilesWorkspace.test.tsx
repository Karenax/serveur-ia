import {afterEach, expect, it, vi} from 'vitest';
import {cleanup, fireEvent, render, screen, waitFor, within} from '@testing-library/react';
import {PersonalFilesWorkspace} from './PersonalFilesWorkspace';
import {
  PersonalFilesHttpError, personalFilesApi,
  type PersonalFileEntry, type PersonalFilesListing,
} from '../lib/personalFilesApi';

const root = {id: '', name: 'Mes fichiers'};
const files: PersonalFileEntry[] = [
  {id: 'folder-1', kind: 'folder', name: 'Contrats', sizeBytes: null, modifiedAt: '2026-12-01T10:00:00.000Z', scan: 'clean', version: '1', revision: '1'},
  {id: 'file-1', kind: 'file', name: 'devis.pdf', sizeBytes: 2048, modifiedAt: '2026-12-02T09:30:00.000Z', scan: 'clean', version: 'v1', revision: 'v1'},
  {id: 'file-2', kind: 'file', name: 'archive.zip', sizeBytes: 51_200, modifiedAt: '2026-12-02T09:31:00.000Z', scan: 'blocked', version: 'v2', revision: 'v2'},
];

function listing(overrides: Partial<PersonalFilesListing> = {}): PersonalFilesListing {
  return {
    folder: root,
    breadcrumb: [root],
    items: files.map(file => ({...file})),
    quota: {usedBytes: 5_000_000, limitBytes: 10_000_000, trashBytes: 120_000},
    writable: true,
    trash: false,
    ...overrides,
  };
}

async function open(view = listing()) {
  vi.spyOn(personalFilesApi, 'list').mockResolvedValue(view);
  render(<PersonalFilesWorkspace active/>);
  await screen.findByText('devis.pdf');
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it('affiche le dossier courant, le quota, la politique de formats et les états de contrôle', async () => {
  const folder = {id: 'folder-1', name: 'Contrats'};
  vi.spyOn(personalFilesApi, 'list').mockImplementation(async id => id === folder.id
    ? listing({folder, breadcrumb: [root, folder], items: files.slice(1)}) : listing());
  render(<PersonalFilesWorkspace active/>);
  fireEvent.click(await screen.findByRole('button', {name: 'Ouvrir le dossier Contrats'}));
  await screen.findByText('devis.pdf');
  expect(screen.getByRole('heading', {name: 'Mes fichiers'})).toBeTruthy();
  const breadcrumb = screen.getByRole('navigation', {name: 'Dossier courant'});
  expect(within(breadcrumb).getByRole('button', {name: 'Mes fichiers'})).toBeTruthy();
  expect(within(breadcrumb).getByText('Contrats').getAttribute('aria-current')).toBe('page');
  expect(screen.getByRole('progressbar', {name: 'Espace utilisé'})).toBeTruthy();
  expect(screen.getByText(/Tous formats acceptés/).textContent).toContain('sans ouverture automatique');
  expect(screen.getByText(/en corbeille/)).toBeTruthy();
  const blocked = screen.getByRole('button', {name: 'Télécharger archive.zip'}).closest('tr')!;
  fireEvent.click(within(blocked).getByRole('button', {name: 'Actions pour archive.zip'}));
  const actions = screen.getByRole('group', {name: 'Actions pour archive.zip'});
  expect((within(actions).getByRole('button', {name: 'Télécharger'}) as HTMLButtonElement).disabled).toBe(true);
  expect(within(blocked).getByText('Bloqué')).toBeTruthy();
});

it('demande de remplacer ou de garder les deux en cas de doublon', async () => {
  await open();
  const upload = vi.spyOn(personalFilesApi, 'upload');
  upload.mockResolvedValueOnce({kind: 'duplicate', name: 'devis.pdf', existing: [files[1]]});
  upload.mockResolvedValueOnce({kind: 'uploaded', item: {...files[1], scan: 'pending'}});
  const input = screen.getByLabelText('Choisir un fichier à déposer');
  fireEvent.change(input, {target: {files: [new File(['devis'], 'devis.pdf', {type: 'application/pdf'})]}});
  const dialog = await screen.findByRole('alertdialog');
  expect(dialog.textContent).toContain('Un fichier porte déjà ce nom');
  fireEvent.click(within(dialog).getByRole('button', {name: 'Remplacer'}));
  await waitFor(() => expect(upload).toHaveBeenLastCalledWith(expect.any(File), '',
    {replace: expect.objectContaining({id: 'file-1', version: 'v1'})}));

  upload.mockResolvedValueOnce({kind: 'duplicate', name: 'devis.pdf', existing: [files[1]]});
  upload.mockResolvedValueOnce({kind: 'uploaded', item: {...files[1], scan: 'clean'}});
  fireEvent.change(input, {target: {files: [new File(['devis'], 'devis.pdf')]}});
  fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', {name: 'Garder les deux'}));
  await waitFor(() => expect(upload).toHaveBeenLastCalledWith(expect.any(File), '', {keepBoth: true}));
});

it('déplie les dossiers à la demande et garde le chemin, la liste et la corbeille synchronisés', async () => {
  const contracts = {id: 'folder-1', name: 'Contrats'};
  const year = {id: 'folder-2', name: '2026'};
  const list = vi.spyOn(personalFilesApi, 'list').mockImplementation(async (id, trash) => {
    if (trash) return listing({trash: true, items: []});
    if (id === contracts.id) return listing({folder: contracts, breadcrumb: [root, contracts], items: [{...files[0], ...year}]});
    if (id === year.id) return listing({folder: year, breadcrumb: [root, contracts, year], items: [{...files[1], name: 'Contrat.pdf'}]});
    return listing();
  });
  render(<PersonalFilesWorkspace active/>);
  const tree = screen.getByRole('navigation', {name: 'Dossiers'});
  fireEvent.click(await within(tree).findByRole('button', {name: 'Développer Contrats'}));
  const yearLink = await within(tree).findByRole('button', {name: '2026'});
  expect(list.mock.calls.map(([id]) => id)).toEqual(['', contracts.id]);
  expect(screen.getByText('devis.pdf')).toBeTruthy();
  fireEvent.click(yearLink);
  expect(await screen.findByText('Contrat.pdf')).toBeTruthy();
  expect(yearLink.getAttribute('aria-current')).toBe('location');
  fireEvent.click(screen.getByRole('button', {name: 'Dossier parent'}));
  expect(await screen.findByRole('button', {name: 'Ouvrir le dossier 2026'})).toBeTruthy();
  expect(within(tree).getByRole('button', {name: 'Contrats'}).getAttribute('aria-current')).toBe('location');
  fireEvent.click(within(tree).getByRole('button', {name: 'Ouvrir la corbeille'}));
  expect(await screen.findByText('La corbeille est vide')).toBeTruthy();
  fireEvent.click(within(tree).getByRole('button', {name: 'Mes fichiers'}));
  expect(await screen.findByText('devis.pdf')).toBeTruthy();
});

it('permet de relancer une branche sans interrompre la consultation du dossier courant', async () => {
  const contracts = {id: 'folder-1', name: 'Contrats'};
  const list = vi.spyOn(personalFilesApi, 'list').mockImplementation(async id => {
    if (id === contracts.id) throw new Error('Dossiers momentanément indisponibles');
    return listing();
  });
  render(<PersonalFilesWorkspace active/>);
  const tree = screen.getByRole('navigation', {name: 'Dossiers'});
  fireEvent.click(await within(tree).findByRole('button', {name: 'Développer Contrats'}));
  const retry = await within(tree).findByRole('button', {name: 'Réessayer de charger Contrats'});
  expect(screen.getByText('devis.pdf')).toBeTruthy();
  list.mockResolvedValueOnce(listing({folder: contracts, items: []}));
  fireEvent.click(retry);
  expect(await within(tree).findByText('Aucun sous-dossier')).toBeTruthy();
});

it('actualise l’arborescence et le contenu après la création d’un dossier', async () => {
  const contracts = {id: 'folder-1', name: 'Contrats'};
  const items: PersonalFileEntry[] = [];
  vi.spyOn(personalFilesApi, 'list').mockImplementation(async id => id === contracts.id
    ? listing({folder: contracts, breadcrumb: [root, contracts], items}) : listing());
  const create = vi.spyOn(personalFilesApi, 'createFolder').mockImplementation(async name => {
    items.push({...files[0], id: 'folder-2', name});
  });
  render(<PersonalFilesWorkspace active/>);
  const tree = screen.getByRole('navigation', {name: 'Dossiers'});
  fireEvent.click(await within(tree).findByRole('button', {name: 'Contrats'}));
  expect(await screen.findByText('Ce dossier est vide')).toBeTruthy();
  fireEvent.click(within(tree).getByRole('button', {name: 'Développer Contrats'}));
  fireEvent.click(screen.getByRole('button', {name: 'Nouveau dossier'}));
  fireEvent.change(screen.getByLabelText('Nom du dossier'), {target: {value: 'Signés'}});
  fireEvent.click(screen.getByRole('button', {name: 'Créer le dossier'}));
  expect(await within(tree).findByRole('button', {name: 'Signés'})).toBeTruthy();
  expect(screen.getByRole('button', {name: 'Ouvrir le dossier Signés'})).toBeTruthy();
  expect(create).toHaveBeenCalledWith('Signés', contracts.id);
});

it('met à la corbeille, restaure et purge avec confirmation', async () => {
  const trashed = listing({trash: true, items: [
    {...files[1], id: 'trash-1', name: 'ancien.txt', trashedAt: '2026-12-05T08:00:00.000Z'},
  ]});
  vi.spyOn(personalFilesApi, 'list').mockImplementation(async (_folder, isTrash) => isTrash ? trashed : listing());
  const trash = vi.spyOn(personalFilesApi, 'trash').mockResolvedValue(undefined);
  const restore = vi.spyOn(personalFilesApi, 'restore').mockResolvedValue(undefined);
  const purge = vi.spyOn(personalFilesApi, 'purge').mockResolvedValue(undefined);
  const empty = vi.spyOn(personalFilesApi, 'emptyTrash').mockResolvedValue(undefined);
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  render(<PersonalFilesWorkspace active/>);
  await screen.findByText('devis.pdf');
  const row = screen.getByRole('button', {name: 'Télécharger devis.pdf'}).closest('tr')!;
  fireEvent.click(within(row).getByRole('button', {name: 'Actions pour devis.pdf'}));
  fireEvent.click(screen.getByRole('button', {name: 'Mettre à la corbeille'}));
  await waitFor(() => expect(trash).toHaveBeenCalledWith(['file-1']));

  fireEvent.click(screen.getByRole('button', {name: 'Ouvrir la corbeille'}));
  const old = await screen.findByText('ancien.txt');
  fireEvent.click(within(old.closest('tr')!).getByRole('button', {name: 'Restaurer'}));
  await waitFor(() => expect(restore).toHaveBeenCalledWith(['trash-1']));

  const restoredRow = (await screen.findByText('ancien.txt')).closest('tr')!;
  fireEvent.click(within(restoredRow).getByRole('button', {name: 'Supprimer définitivement'}));
  expect(window.confirm).toHaveBeenCalled();
  await waitFor(() => expect(purge).toHaveBeenCalledWith(['trash-1']));
  fireEvent.click(screen.getByRole('button', {name: 'Vider la corbeille'}));
  await waitFor(() => expect(empty).toHaveBeenCalled());
});

it('garde les erreurs et le délai de chargement visibles avec une relance', async () => {
  const list = vi.spyOn(personalFilesApi, 'list').mockRejectedValueOnce(new PersonalFilesHttpError(503, 'Le service des fichiers est momentanément indisponible.'));
  render(<PersonalFilesWorkspace active/>);
  const alert = await screen.findByRole('alert');
  expect(alert.textContent).toContain('momentanément indisponible');
  list.mockResolvedValue(listing());
  fireEvent.click(within(alert).getByRole('button', {name: 'Réessayer'}));
  expect(await screen.findByText('devis.pdf')).toBeTruthy();
});

it('navigue au clavier dans les lignes et met à la corbeille avec Suppr', async () => {
  await open();
  const trash = vi.spyOn(personalFilesApi, 'trash').mockResolvedValue(undefined);
  const first = screen.getByRole('button', {name: 'Ouvrir le dossier Contrats'});
  const second = screen.getByRole('button', {name: 'Télécharger devis.pdf'});
  first.focus();
  fireEvent.keyDown(first, {key: 'ArrowDown'});
  expect(document.activeElement).toBe(second);
  fireEvent.keyDown(second, {key: 'Delete'});
  await waitFor(() => expect(trash).toHaveBeenCalledWith(['file-1']));
});

it('bloque le dépôt quand le quota est atteint', async () => {
  await open(listing({quota: {usedBytes: 10_000_000, limitBytes: 10_000_000, trashBytes: 0}}));
  expect((screen.getByRole('button', {name: 'Déposer un fichier'}) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/L’espace est saturé/)).toBeTruthy();
});

it('ramène le clavier au fichier après la fermeture des actions et au bouton de création après annulation', async () => {
  await open();
  const commands = screen.getByRole('button', {name: 'Actions pour devis.pdf'});
  fireEvent.click(commands);
  const rename = screen.getByRole('button', {name: 'Renommer'});
  rename.focus();
  fireEvent.keyDown(rename, {key:'Escape'});
  expect(document.activeElement).toBe(commands);
  expect(commands.getAttribute('aria-expanded')).toBe('false');
  const create = screen.getByRole('button', {name:'Nouveau dossier'});
  fireEvent.click(create);
  fireEvent.keyDown(screen.getByLabelText('Nom du dossier'), {key:'Escape'});
  expect(document.activeElement).toBe(create);
});

it('différencie une corbeille vide et un filtre sans résultat, et interdit le dépôt dans la corbeille', async () => {
  const upload = vi.spyOn(personalFilesApi, 'upload');
  vi.spyOn(personalFilesApi, 'list').mockImplementation(async (_folder,trash) => listing({trash}));
  render(<PersonalFilesWorkspace active/>);
  await screen.findByText('devis.pdf');
  fireEvent.click(screen.getByRole('button', {name:'Ouvrir la corbeille'}));
  await screen.findByRole('button', {name:'Vider la corbeille'});
  fireEvent.change(screen.getByRole('searchbox', {name:'Filtrer les fichiers'}), {target:{value:'introuvable'}});
  expect(screen.getByText('Aucun fichier ne correspond au filtre')).toBeTruthy();
  expect(screen.queryByText('La corbeille est vide')).toBeNull();
  expect(screen.queryByRole('button', {name:'Vider la corbeille'})).toBeNull();
  fireEvent.drop(screen.getByRole('region', {name:'Mes fichiers'}), {dataTransfer:{files:[new File(['test'],'test.txt')]}});
  expect(upload).not.toHaveBeenCalled();
});

it('signale un fichier bloqué par le contrôle antivirus', async () => {
  await open();
  vi.spyOn(personalFilesApi, 'upload').mockResolvedValue({kind: 'uploaded',
    item: {id: 'file-3', kind: 'file', name: 'test.exe', sizeBytes: 10, modifiedAt: null, scan: 'blocked', version: 'v3', revision: 'v3'}});
  fireEvent.change(screen.getByLabelText('Choisir un fichier à déposer'), {
    target: {files: [new File(['x'], 'test.exe')]},
  });
  const alert = await screen.findByRole('alert');
  expect(alert.textContent).toContain('bloqué par le contrôle antivirus');
});

it('télécharge les octets contrôlés sans ouvrir le fichier dans la page', async () => {
  await open();
  const download = vi.spyOn(personalFilesApi, 'download').mockResolvedValue(new Blob(['contenu'], {type: 'application/pdf'}));
  Object.defineProperty(URL, 'createObjectURL', {configurable: true, value: vi.fn(() => 'blob:test')});
  Object.defineProperty(URL, 'revokeObjectURL', {configurable: true, value: vi.fn()});
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  const openWindow = vi.spyOn(window, 'open').mockImplementation(() => null);
  fireEvent.click(screen.getByRole('button', {name: 'Télécharger devis.pdf'}));
  await waitFor(() => expect(download).toHaveBeenCalledWith(expect.objectContaining({id: 'file-1'})));
  expect(click).toHaveBeenCalled();
  expect(openWindow).not.toHaveBeenCalled();
});
