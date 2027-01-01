import {describe, expect, it} from 'vitest';
import {parseWorkspaceRoute, projectTabs, workspacePath, type ProjectTab} from './workspaceNavigation';

describe('Liens directs vers les projets', () => {
  it('conserve le portefeuille et les signets existants', () => {
    expect(parseWorkspaceRoute('/agent/app/projects')).toEqual({page:'projects'});
    expect(parseWorkspaceRoute('/app/projects/p-1/pilotage')).toEqual({page:'project', projectId:'p-1', tab:'pilotage'});
    expect(parseWorkspaceRoute('/app/projects/p-1/cdc')).toEqual({page:'project', projectId:'p-1', tab:'cdc'});
    expect(parseWorkspaceRoute('/kiara/app/projets/p-1/reunions','?meeting=report-1')).toEqual({page:'project',projectId:'p-1',tab:'reunions',itemId:'report-1'});
  });

  it.each([
    ['synthese', 'pilotage'], ['planning', 'taches'], ['documents', 'documents'], ['echanges', 'reunions'], ['gestion', 'achats'],
    ['vue-ensemble', 'pilotage'], ['pilotage', 'planification'], ['reunions', 'reviews'],
    ['vue-ensemble/equipe','equipe'], ['pilotage/cdc','cdc'], ['pilotage/ecarts','ecarts'], ['pilotage/ventes','ventes'],
    ['documents/connaissance','connaissance'], ['documents/notes','notes'], ['reunions/audio','audio'],
  ])('ouvre %s dans la vue %s', (section, tab) => {
    expect(parseWorkspaceRoute('/agent/app/projets/p%2D1/' + section)).toEqual({page:'project', projectId:'p-1', tab});
  });

  it('ramène un identifiant invalide vers le portefeuille', () => {
    expect(parseWorkspaceRoute('/app/projets/%')).toEqual({page:'projects'});
    expect(parseWorkspaceRoute('/app/projets')).toEqual({page:'projects'});
  });

  it.each(projectTabs)('recharge la rubrique %s avec le même élément', tab => {
    const route = {page:'project',projectId:'p-1',tab,itemId:'element précis / 1'} as const;
    const url = new URL(workspacePath(route), 'http://localhost');
    expect(parseWorkspaceRoute(url.pathname,url.search)).toEqual(route);
  });

  it.each([
    ['taches','planning'], ['planification','planning/diagramme'], ['documents','documents'],
    ['preparation-documents','documents/preparer'], ['notes','echanges/notes'], ['reviews','echanges/revue-de-lancement'],
    ['pointage','gestion/pointage'],
  ] as const)('garde une adresse distincte pour %s', (tab,section) => {
    expect(workspacePath({page:'project',projectId:'p-1',tab:tab as ProjectTab})).toBe('/app/projets/p-1/'+section);
  });

  it('conserve les anciennes adresses d’Atelier et de Tâches', () => {
    expect(parseWorkspaceRoute('/app/projects/p-1/atelier')).toEqual({page:'project', projectId:'p-1', tab:'achats'});
    expect(parseWorkspaceRoute('/app/projets/p-1/pilotage/atelier')).toEqual({page:'project', projectId:'p-1', tab:'achats'});
    expect(parseWorkspaceRoute('/app/projects/p-1/taches')).toEqual({page:'project', projectId:'p-1', tab:'taches'});
    expect(parseWorkspaceRoute('/app/projets/p-1/pilotage/taches')).toEqual({page:'project', projectId:'p-1', tab:'taches'});
  });

  it('ramène les anciennes adresses de jalons vers les tâches, sans élément', () => {
    expect(parseWorkspaceRoute('/app/projets/p-1/planning/jalons','?element=m-1')).toEqual({page:'project', projectId:'p-1', tab:'taches'});
    expect(parseWorkspaceRoute('/app/projets/p-1/jalons','?element=m-1')).toEqual({page:'project', projectId:'p-1', tab:'taches'});
    expect(parseWorkspaceRoute('/app/projets/p-1/pilotage/jalons')).toEqual({page:'project', projectId:'p-1', tab:'taches'});
    expect(workspacePath({page:'project',projectId:'p-1',tab:'taches'})).toBe('/app/projets/p-1/planning');
  });

  it('conserve la note exacte en ouvrant volontairement le carnet', () => {
    const route={page:'notes',projectId:'p-1',tab:'notes',itemId:'note-1'} as const;
    const url = new URL(workspacePath(route),'http://localhost');
    expect(parseWorkspaceRoute(url.pathname,url.search)).toEqual(route);
  });
});
