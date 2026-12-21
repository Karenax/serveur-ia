import {useState, type ComponentType} from 'react';
import {cleanup, fireEvent, render, screen, waitFor} from '@testing-library/react';
import {afterEach, expect, it, vi} from 'vitest';
import {api} from './lib/api';
import {WorkspaceViewBoundary} from './components/WorkspaceViewBoundary';
import {App} from './AppEntry';

vi.mock('./App', () => {throw new Error('Module initial indisponible');});
vi.mock('./App?kiara-retry=1', () => ({
  ProjectWindow: () => <p>Projet retrouvé</p>,
  MailApp: () => <p>Mails retrouvés</p>,
  ScanImport: () => null,
}));
vi.mock('./components/WorkspaceShell', () => ({
  WorkspaceShell: ({ProjectPanel, MailPanel, canImportProject, projectCreationStatus}: {ProjectPanel:ComponentType<any>; MailPanel:ComponentType<any>; canImportProject?:boolean; projectCreationStatus?:string}) => {
    const [mail, setMail] = useState(false);
    return <>
      <p data-testid="import-scope">{canImportProject ? "Import disponible" : "Création manuelle uniquement"}</p>
      <p data-testid="creation-status">{projectCreationStatus}</p>
      <button onClick={() => setMail(true)}>Ouvrir les mails</button>
      <label>Brouillon voisin<input defaultValue="Texte conservé" /></label>
      <div hidden={mail}><WorkspaceViewBoundary><ProjectPanel projectId="p1" /></WorkspaceViewBoundary></div>
      {mail && <WorkspaceViewBoundary><MailPanel /></WorkspaceViewBoundary>}
    </>;
  },
}));

afterEach(() => {cleanup(); vi.restoreAllMocks();});

it('réutilise le module rétabli pour une autre vue sans toucher au brouillon voisin', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.spyOn(api, 'session').mockResolvedValue({operator:{role:'owner',project_ids:null}} as never);
  vi.spyOn(api, 'portfolio').mockResolvedValue([]);
  render(<App />);
  expect(await screen.findByText(/Le chargement de cette rubrique a échoué/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText('Brouillon voisin'), {target:{value:'À conserver'}});
  fireEvent.click(screen.getByRole('button', {name:'Réessayer'}));
  expect(await screen.findByText('Projet retrouvé')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', {name:'Ouvrir les mails'}));
  expect(await screen.findByText('Mails retrouvés')).toBeTruthy();
  expect((screen.getByLabelText('Brouillon voisin') as HTMLInputElement).value).toBe('À conserver');
});

it('autorise les imports pour un compte à portée globale', async () => {
  vi.spyOn(api, 'session').mockResolvedValue({operator:{id:'operateur-test',role:'owner',project_ids:null}} as never);
  vi.spyOn(api, 'portfolio').mockResolvedValue([]);
  render(<App />);
  await waitFor(() => expect(screen.getByTestId('creation-status').textContent).toBe('allowed'));
  expect(await screen.findByText('Import disponible')).toBeTruthy();
  expect(screen.getByTestId('creation-status').textContent).toBe('allowed');
});

it('garde la création manuelle sans import pour un propriétaire restreint', async () => {
  vi.spyOn(api, 'session').mockResolvedValue({operator:{id:'operateur-test',role:'owner',project_ids:['p1']}} as never);
  vi.spyOn(api, 'portfolio').mockResolvedValue([]);
  render(<App />);
  await waitFor(() => expect(screen.getByTestId('creation-status').textContent).toBe('allowed'));
  expect(await screen.findByText('Création manuelle uniquement')).toBeTruthy();
  expect(screen.getByTestId('creation-status').textContent).toBe('allowed');
});

it('garde un état conservateur sans session', async () => {
  vi.spyOn(api, 'session').mockRejectedValue(new Error('Session indisponible'));
  vi.spyOn(api, 'portfolio').mockResolvedValue([]);
  render(<App />);
  await waitFor(() => expect(screen.getByTestId('creation-status').textContent).toBe('unavailable'));
  expect(await screen.findByText('Création manuelle uniquement')).toBeTruthy();
});
