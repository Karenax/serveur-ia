import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ProjectDocumentViews } from '../App';
import { api } from '../lib/api';

const link = {
  id: 'link-a', code: 'plans', libelle: 'Plans', chemin: 'C:/Projet témoin/Plans',
  ordre: 0, required: false,
};

function renderLinks(writeText: (path: string) => Promise<void>, path: string | null = link.chemin) {
  vi.spyOn(api, 'networkLinks').mockResolvedValue([{ ...link, chemin: path }]);
  vi.stubGlobal('navigator', Object.create(navigator, { clipboard: { value: { writeText } } }));
  render(
    <ProjectDocumentViews projectId="p1" active view="links" setView={() => {}}
      onSaved={() => {}} onFocusHandled={() => {}} />,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it('conserve le chemin après un refus et copie uniquement sur demande', async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  const open = vi.spyOn(api, 'openPath').mockRejectedValue(new Error('Refus du poste'));
  renderLinks(writeText);

  fireEvent.click(await screen.findByRole('button', { name: 'Ouvrir' }));
  expect(await screen.findByText('Ouverture indisponible sur ce poste. Vous pouvez copier le chemin.')).toBeTruthy();
  expect(open).toHaveBeenCalledWith(link.chemin, 'p1');
  expect(writeText).not.toHaveBeenCalled();
  expect(screen.getByLabelText('Chemin réseau')).toHaveProperty('value', link.chemin);

  fireEvent.click(screen.getByRole('button', { name: 'Copier le chemin' }));
  expect(await screen.findByText('Chemin copié.')).toBeTruthy();
  expect(writeText).toHaveBeenCalledExactlyOnceWith(link.chemin);
});

it('annonce le succès de l’ouverture et une copie refusée', async () => {
  const writeText = vi.fn().mockRejectedValue(new Error('Copie refusée'));
  vi.spyOn(api, 'openPath').mockResolvedValue({ opened: link.chemin });
  renderLinks(writeText);

  fireEvent.click(await screen.findByRole('button', { name: 'Ouvrir' }));
  expect(await screen.findByText('Ouvert sur ce poste.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button', { name: 'Copier le chemin' }));
  expect(await screen.findByText('Copie indisponible. Sélectionnez le chemin pour le copier manuellement.')).toBeTruthy();
  expect(screen.queryByText('Chemin copié.')).toBeNull();
});

it('rend les actions disponibles seulement lorsque le chemin est renseigné', async () => {
  renderLinks(vi.fn(), null);
  const open = await screen.findByRole('button', { name: 'Ouvrir' });
  const copy = screen.getByRole('button', { name: 'Copier le chemin' });
  expect(open).toHaveProperty('disabled', true);
  expect(copy).toHaveProperty('disabled', true);

  fireEvent.change(screen.getByLabelText('Chemin réseau'), { target: { value: link.chemin } });
  expect(open).toHaveProperty('disabled', false);
  expect(copy).toHaveProperty('disabled', false);
});
