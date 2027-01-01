import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ProjectWindow } from '../App';
import { api, type CdcReview, type PortfolioRow, type ProjectDetail } from '../lib/api';
import { deliverableApi, type DeliverablePage, type DeliverableRow } from '../lib/projectDeliverables';
import { identityApi, type ProjectIdentity } from '../lib/projectIdentity';
import { meetingAudio } from '../lib/meetingAudio';
import {ProjectAudioDrafts} from '../lib/projectAudioDrafts';
import { reviewApi } from '../lib/projectReviews';
import { ProjectNavigation } from './ProjectNavigation';

vi.mock('./ProjectFolder',()=>({ProjectFolder:()=>null}));
vi.mock('./ProjectCockpit',()=>({ProjectCockpit:({onOpenDeliverable,revision}:{onOpenDeliverable:(value:unknown,trigger?:HTMLElement)=>void;revision?:number})=><section aria-label="Résumé de test"><output aria-label="Révision">{revision}</output><input aria-label="Recherche fictive" defaultValue=""/><select aria-label="Filtre fictif" defaultValue="all"><option value="all">Tout</option><option value="tasks">Tâches</option></select><button onClick={event=>onOpenDeliverable({deliverableId:'d1',checkId:'',milestoneId:'m1',milestoneTitle:'FAT',version:null,origin:'cockpit'},event.currentTarget)}>Ouvrir le document du résumé</button></section>}));
vi.mock('./ProjectIdentityPanel',()=>({ProjectIdentityPanel:()=> <p>Fiche et équipe chargée</p>}));
vi.mock('./ProjectNotesPanel',()=>({ProjectNotesPanel:()=> <p>Notes du projet</p>}));
vi.mock('./PlanningTasksPanel',async importOriginal=>({...await importOriginal<object>(),PlanningTasksPanel:()=> <p>Tâches du projet</p>}));
vi.mock('./PlanningBaselinesPanel',()=>({PlanningBaselinesPanel:()=> <p>Comparaison du planning</p>}));
vi.mock('./PlanningTemplatesPanel',()=>({PlanningTemplatesPanel:()=> <p>Modèles du planning</p>}));
vi.mock('./PlanningHistoryPanel',()=>({PlanningHistoryPanel:()=> <p>Historique du planning</p>}));

const row={id:'p1',code:'AFF-01',title:'Affaire de test',status:'active',client_name:'Client test'} as PortfolioRow;
const project={id:'p1',tasks:[],milestones:[],deliverables:[],planning_revision:7} as unknown as ProjectDetail;
const document:DeliverableRow={id:'d1',project_id:'p1',title:'Notice',legacy_status:'todo',active:true,document_status:'draft',responsible_id:null,verifier_id:null,type_version_id:null,category:'custom',type:null,
  progress:{completed:0,total:0,percentage:0,state:'not_applicable'},transverse_progress:{completed:0,total:0,percentage:0,state:'not_applicable'},latest_version:null,milestone_ids:[]};
const page:DeliverablePage={items:[document],total:1,offset:0,limit:25,revision:7,can_edit:true};
const props={projectId:'p1',row,reloadRows:vi.fn(async()=>{}),back:vi.fn()};

beforeEach(()=>{
  vi.spyOn(api,'detail').mockResolvedValue(project);vi.spyOn(api,'cdcItems').mockResolvedValue([]);vi.spyOn(api,'cdcSources').mockResolvedValue([]);vi.spyOn(api,'meetings').mockResolvedValue([]);vi.spyOn(api,'cdcJobs').mockResolvedValue([]);vi.spyOn(api,'aiStatus').mockResolvedValue({reachable:false,detail:'Test'});
  vi.spyOn(api,'networkLinks').mockResolvedValue([]);
  vi.spyOn(identityApi,'read').mockResolvedValue({project_id:'p1',can_edit:true,responsible:null} as ProjectIdentity);
  vi.spyOn(api,'cdcReview').mockResolvedValue({reviewed:0,total:0} as CdcReview);
  vi.spyOn(deliverableApi,'list').mockResolvedValue(page);
  vi.spyOn(deliverableApi,'detail').mockResolvedValue({...document,revision:7,comment:'',latest_version_id:null,can_edit:true,can_verify:false,checklist:[],validation_blockers:[]});
  vi.spyOn(deliverableApi,'checklist').mockResolvedValue({items:[],total:0,offset:0,limit:25,revision:7});
  vi.spyOn(identityApi,'people').mockResolvedValue({items:[],total:0,offset:0,limit:50});
});
afterEach(()=>{cleanup();vi.restoreAllMocks();vi.unstubAllGlobals();});

it('ne déclare libérable que la vue d’ensemble sans interaction',async()=>{
  let check!:()=>boolean;
  const register=vi.fn((_id:string,probe:()=>boolean)=>{check=probe;return()=>{};});
  render(<ProjectWindow {...props} initialTab="pilotage" registerCache={register}/>);
  await screen.findByRole('region',{name:'Résumé de test'});
  expect(register).toHaveBeenCalledOnce();expect(check()).toBe(true);
  fireEvent.click(screen.getByRole('button',{name:'← Tous les projets'}));
  expect(check()).toBe(true);
  fireEvent.click(screen.getByText('Options du projet'));
  expect(check()).toBe(false);
});

it('refuse la libération si un navigateur a modifié un champ sans événement',async()=>{
  let check!:()=>boolean;
  const register=vi.fn((_id:string,probe:()=>boolean)=>{check=probe;return()=>{};});
  const {container}=render(<ProjectWindow {...props} initialTab="pilotage" registerCache={register}/>);
  await screen.findByRole('region',{name:'Résumé de test'});expect(check()).toBe(true);
  const input=container.querySelector<HTMLInputElement>('input[aria-label="Recherche fictive"]')!;
  input.value='Saisie automatique';expect(check()).toBe(false);input.value='';expect(check()).toBe(true);
  const select=container.querySelector<HTMLSelectElement>('select[aria-label="Filtre fictif"]')!;
  select.value='tasks';expect(check()).toBe(false);
});

it('autorise la libération pendant le premier chargement sans formulaire',()=>{
  vi.mocked(api.detail).mockReturnValueOnce(new Promise(()=>{}));
  let check!:()=>boolean;
  const register=vi.fn((_id:string,probe:()=>boolean)=>{check=probe;return()=>{};});
  render(<ProjectWindow {...props} initialTab="pilotage" registerCache={register}/>);
  expect(screen.getByText('Chargement du projet…')).toBeTruthy();expect(check()).toBe(true);
});

it('protège une fiche ouverte directement sur les réunions',async()=>{
  let check!:()=>boolean;
  const register=vi.fn((_id:string,probe:()=>boolean)=>{check=probe;return()=>{};});
  render(<ProjectWindow {...props} initialTab="reviews" registerCache={register}/>);
  await screen.findByRole('navigation',{name:'Vues · Échanges'});
  expect(check()).toBe(false);
});

it('garde une fiche protégée après avoir quitté une rubrique métier',async()=>{
  let check!:()=>boolean;
  const register=vi.fn((_id:string,probe:()=>boolean)=>{check=probe;return()=>{};});
  const view=render(<ProjectWindow {...props} initialTab="pilotage" registerCache={register}/>);
  await screen.findByRole('region',{name:'Résumé de test'});expect(check()).toBe(true);
  view.rerender(<ProjectWindow {...props} initialTab="reviews" registerCache={register}/>);
  await screen.findByRole('navigation',{name:'Vues · Échanges'});expect(check()).toBe(false);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" registerCache={register}/>);
  expect(check()).toBe(false);
});

it('conserve le formulaire si le projet disparaît temporairement du portefeuille',async()=>{
  const view=render(<ProjectWindow {...props} initialTab="pilotage" active/>);
  fireEvent.click(await screen.findByText('Options du projet'));
  fireEvent.click(screen.getByRole('button',{name:'Modifier le projet'}));
  const title=screen.getByRole('textbox',{name:'Titre'}) as HTMLInputElement;
  fireEvent.change(title,{target:{value:'Modification à conserver'}});
  view.rerender(<ProjectWindow {...props} row={undefined} initialTab="pilotage" active/>);
  expect(screen.getByText('Projet introuvable')).toBeTruthy();
  expect(screen.queryByRole('textbox',{name:'Titre'})).toBeNull();
  expect(title.closest('[inert]')?.hasAttribute('hidden')).toBe(true);
  expect(title.isConnected).toBe(true);expect(title.value).toBe('Modification à conserver');
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active/>);
  expect(screen.getByRole('textbox',{name:'Titre'})).toBe(title);
  expect(title.value).toBe('Modification à conserver');
  await waitFor(()=>expect(api.detail).toHaveBeenCalledTimes(2));
});

it.each(['absente','autre projet','tâches invalides','tâche incomplète','liste CDC invalide','réunion invalide'])('préserve le brouillon si la réponse est %s',async failure=>{
  const view=render(<ProjectWindow {...props} initialTab="pilotage" active/>);
  fireEvent.click(await screen.findByText('Options du projet'));
  fireEvent.click(screen.getByRole('button',{name:'Modifier le projet'}));
  const title=screen.getByRole('textbox',{name:'Titre'}) as HTMLInputElement;
  fireEvent.change(title,{target:{value:'Texte intact'}});
  if(failure==='absente')vi.mocked(api.detail).mockResolvedValueOnce(null as unknown as ProjectDetail);
  if(failure==='autre projet')vi.mocked(api.detail).mockResolvedValueOnce({...project,id:'autre'});
  if(failure==='tâches invalides')vi.mocked(api.detail).mockResolvedValueOnce({...project,tasks:null} as unknown as ProjectDetail);
  if(failure==='tâche incomplète')vi.mocked(api.detail).mockResolvedValueOnce({...project,tasks:[{id:'t',title:'Tâche',status:'todo',due_date:123}]} as unknown as ProjectDetail);
  if(failure==='liste CDC invalide')vi.mocked(api.cdcItems).mockResolvedValueOnce(null as unknown as Awaited<ReturnType<typeof api.cdcItems>>);
  if(failure==='réunion invalide')vi.mocked(api.meetings).mockResolvedValueOnce([null] as unknown as Awaited<ReturnType<typeof api.meetings>>);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active={false}/>);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active/>);
  expect(await screen.findByText('Réponse du projet invalide. Les données et saisies affichées sont conservées.')).toBeTruthy();
  expect(screen.getByRole('textbox',{name:'Titre'})).toBe(title);expect(title.value).toBe('Texte intact');
  fireEvent.click(screen.getByRole('button',{name:'Réessayer'}));
  await waitFor(()=>expect(screen.queryByText('Réponse du projet invalide. Les données et saisies affichées sont conservées.')).toBeNull());
  expect(title.value).toBe('Texte intact');
});

it('ne coupe pas le microphone si le projet disparaît temporairement du portefeuille',async()=>{
  const {webcrypto} = await vi.importActual<{webcrypto:Crypto}>('node:crypto');
  vi.stubGlobal('crypto',webcrypto);
  vi.spyOn(identityApi,'session').mockResolvedValue({operator:{id:'user1',role:'owner',can_edit:true,can_administer:true,project_ids:null}});
  vi.spyOn(ProjectAudioDrafts.prototype,'ready').mockResolvedValue();
  vi.spyOn(ProjectAudioDrafts.prototype,'list').mockResolvedValue([]);
  vi.spyOn(ProjectAudioDrafts.prototype,'create').mockReturnValue('capture-test');
  vi.spyOn(reviewApi,'list').mockResolvedValue({items:[],total:0,offset:0,limit:20,revision:1,can_edit:true});
  vi.spyOn(meetingAudio,'list').mockResolvedValue([]);
  vi.spyOn(meetingAudio,'status').mockResolvedValue({ready:true,model:'fictif',device:'cpu',detail:'Simulation',max_upload_mb:50,max_duration_minutes:120});
  const stop=vi.fn(),release=vi.fn();
  class FakeRecorder {
    state='inactive';mimeType='audio/webm';onstop:(()=>void)|null=null;ondataavailable:((event:{data:Blob})=>void)|null=null;onerror:(()=>void)|null=null;
    start(){this.state='recording';}
    stop(){this.state='inactive';stop();this.onstop?.();}
  }
  const fakeNavigator=Object.create(navigator);
  Object.defineProperty(fakeNavigator,'userAgent',{value:'Mozilla/5.0 Windows Chrome'});
  Object.defineProperty(fakeNavigator,'mediaDevices',{value:{getUserMedia:vi.fn().mockResolvedValue({getTracks:()=>[{stop:release}]})}});
  vi.stubGlobal('navigator',fakeNavigator);vi.stubGlobal('MediaRecorder',FakeRecorder);
  const view=render(<ProjectWindow {...props} initialTab="reviews" active/>);
  fireEvent.click(await screen.findByRole('button',{name:'Comptes rendus et audio'}));
  fireEvent.click(await screen.findByRole('button',{name:'Enregistrer au microphone'}));
  await screen.findByRole('button',{name:'Arrêter l’enregistrement'});
  view.rerender(<ProjectWindow {...props} row={undefined} initialTab="reviews" active/>);
  expect(screen.getByText('Projet introuvable')).toBeTruthy();expect(stop).not.toHaveBeenCalled();expect(release).not.toHaveBeenCalled();
  view.rerender(<ProjectWindow {...props} initialTab="reviews" active/>);
  expect(screen.getByRole('button',{name:'Arrêter l’enregistrement'})).toBeTruthy();
  expect(stop).not.toHaveBeenCalled();expect(release).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Arrêter l’enregistrement'}));
  expect(stop).toHaveBeenCalledOnce();expect(release).toHaveBeenCalledOnce();
});

it('actualise la fiche au retour sans effacer une modification non enregistrée',async()=>{
  const view=render(<ProjectWindow {...props} initialTab="pilotage" active/>);
  fireEvent.click(await screen.findByText('Options du projet'));
  fireEvent.click(screen.getByRole('button',{name:'Modifier le projet'}));
  fireEvent.change(screen.getByRole('textbox',{name:'Titre'}),{target:{value:'Brouillon à conserver'}});
  expect(api.detail).toHaveBeenCalledTimes(1);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active={false}/>);
  vi.mocked(api.detail).mockResolvedValue({...project,planning_revision:8,tasks:[{id:'t2',title:'Tâche ajoutée ailleurs',status:'todo'}]} as ProjectDetail);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active/>);
  await waitFor(()=>expect(screen.getByLabelText('Révision').textContent).toBe('8'));
  expect((screen.getByRole('textbox',{name:'Titre'}) as HTMLInputElement).value).toBe('Brouillon à conserver');
  expect(api.detail).toHaveBeenCalledTimes(2);
});

it('ne remplace pas la dernière actualisation par une réponse tardive après deux retours',async()=>{
  const view=render(<ProjectWindow {...props} initialTab="pilotage" active/>);
  await screen.findByRole('region',{name:'Résumé de test'});
  let resolveOld!:(value:ProjectDetail)=>void;
  vi.mocked(api.detail).mockImplementationOnce(()=>new Promise(done=>{resolveOld=done;}))
    .mockResolvedValueOnce({...project,planning_revision:8,tasks:[{id:'new',title:'Tâche actuelle',status:'todo'}]} as ProjectDetail);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active={false}/>);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active/>);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active={false}/>);
  view.rerender(<ProjectWindow {...props} initialTab="pilotage" active/>);
  await waitFor(()=>expect(screen.getByLabelText('Révision').textContent).toBe('8'));
  await act(async()=>resolveOld({...project,planning_revision:9,tasks:[{id:'old',title:'Tâche périmée',status:'todo'}]} as ProjectDetail));
  expect(screen.getByLabelText('Révision').textContent).toBe('8');
});

it('signale l’échec de la sauvegarde du projet et permet de réessayer', async () => {
  const exportProject = vi.spyOn(api, 'exportProject')
    .mockRejectedValueOnce(new Error('Service indisponible'))
    .mockResolvedValueOnce({ project: { code: row.code } });
  const createObjectURL = vi.fn(() => 'blob:archive');
  const revokeObjectURL = vi.fn();
  const BrowserURL = URL;
  vi.stubGlobal('URL', class extends BrowserURL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = revokeObjectURL;
  });
  const downloads: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push(this.download);
  });
  try {
    render(<ProjectWindow {...props} initialTab="pilotage" />);
    fireEvent.click(await screen.findByText('Options du projet'));
    fireEvent.click(screen.getByRole('button', { name: 'Sauvegarder le projet' }));
    expect((await screen.findByRole('alert')).textContent).toBe('La sauvegarde du projet a échoué.');
    expect(downloads).toEqual([]);

    fireEvent.click(screen.getByRole('button', { name: 'Réessayer la sauvegarde' }));
    await waitFor(() => expect(downloads).toEqual(['Kiara-Projet-AFF-01.json']));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(exportProject.mock.calls).toEqual([['p1'], ['p1']]);
    expect(createObjectURL).toHaveBeenCalledOnce();
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:archive');
  } finally {
    vi.unstubAllGlobals();
  }
});

it('affiche les cinq rubriques et les vues du groupe courant', async () => {
  render(<ProjectWindow {...props} initialTab="documents"/>);
  const navigation = await screen.findByRole('navigation', { name: 'Rubriques du projet' });
  expect(within(navigation).getAllByRole('button').map(button => button.textContent))
    .toEqual(['Synthèse','Planning','Documents','Échanges','Gestion']);
  const views = screen.getByRole('navigation',{name:'Vues · Documents'});
  expect(within(views).getByRole('button',{name:'Fichiers et dossiers'}).getAttribute('aria-current')).toBe('page');
  expect(within(views).getByRole('button',{name:'Préparer un document'})).toBeTruthy();
  expect(within(views).queryByRole('button',{name:'Notes'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Jalons'})).toBeNull();
});
it('conserve une création de document entre Notes et Livrables pendant le rechargement',async()=>{
  render(<ProjectWindow {...props} initialTab="documents"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Livrables'}));
  fireEvent.click(await screen.findByRole('button',{name:'Nouveau livrable'},{timeout:4000}));
  fireEvent.change(screen.getByLabelText('Intitulé du livrable'),{target:{value:'Notice à conserver'}});
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  fireEvent.click(screen.getByRole('button',{name:'Notes'}));await screen.findByText('Notes du projet');
  let resolve!:(value:DeliverablePage)=>void;vi.mocked(deliverableApi.list).mockReturnValueOnce(new Promise(done=>{resolve=done;}));
  fireEvent.click(screen.getByRole('button',{name:'Documents'}));
  fireEvent.click(screen.getByRole('button',{name:'Livrables'}));
  await waitFor(()=>expect(deliverableApi.list).toHaveBeenCalledTimes(2));
  expect((screen.getByLabelText('Intitulé du livrable') as HTMLInputElement).value).toBe('Notice à conserver');
  expect(screen.getAllByRole('region',{name:'Livrables du projet'})).toHaveLength(1);
  resolve({...page,revision:8});await waitFor(()=>expect(screen.queryByText('Chargement des livrables')).toBeNull());
  expect((screen.getByLabelText('Intitulé du livrable') as HTMLInputElement).value).toBe('Notice à conserver');
},10000);

it('garde la rubrique active lorsque le changement de navigation est refusé',async()=>{
  const change=vi.fn(()=>false);render(<ProjectWindow {...props} initialTab="livrables" onTabChange={change}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Nouveau livrable'}));
  fireEvent.change(screen.getByLabelText('Intitulé du livrable'),{target:{value:'Brouillon conservé'}});
  fireEvent.click(within(screen.getByRole('navigation',{name:'Rubriques du projet'})).getByRole('button',{name:'Planning'}));
  expect(change).toHaveBeenCalledWith('taches',undefined,undefined);
  expect(screen.getByRole('button',{name:'Livrables'}).getAttribute('aria-current')).toBe('page');
  expect((screen.getByLabelText('Intitulé du livrable') as HTMLInputElement).value).toBe('Brouillon conservé');
  expect(screen.queryByRole('region',{name:'Échéances de test'})).toBeNull();
});

it('conserve les choix du catalogue en revenant de Notes pendant une lecture en cours',async()=>{
  vi.spyOn(identityApi,'read').mockResolvedValue({project_id:'p1',typology_id:null,references:{}} as ProjectIdentity);
  vi.spyOn(deliverableApi,'types').mockResolvedValue({items:[],total:0,offset:0,limit:25,can_manage:true});
  render(<ProjectWindow {...props} initialTab="documents"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Livrables'}));
  fireEvent.click(await screen.findByRole('button',{name:'Ajouter depuis les modèles'}));
  const form=await screen.findByRole('form',{name:'Sélection des livrables'});
  const label='Désélectionner les types absents de mes choix, en conservant leurs données';
  fireEvent.click(screen.getByLabelText(label));
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  fireEvent.click(screen.getByRole('button',{name:'Notes'}));
  let resolve!:(value:DeliverablePage)=>void;vi.mocked(deliverableApi.list).mockReturnValueOnce(new Promise(done=>{resolve=done;}));
  fireEvent.click(screen.getByRole('button',{name:'Documents'}));
  fireEvent.click(screen.getByRole('button',{name:'Livrables'}));
  await waitFor(()=>expect(deliverableApi.list).toHaveBeenCalledTimes(2));
  expect(screen.getByRole('form',{name:'Sélection des livrables'})).toBe(form);
  expect((screen.getByLabelText(label) as HTMLInputElement).checked).toBe(true);
  resolve(page);
});

it('ne prépare pas une ouverture ciblée lorsque la navigation vers Livrables est refusée',async()=>{
  const change=vi.fn(()=>false),view=render(<ProjectWindow {...props} initialTab="pilotage" onTabChange={change}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Ouvrir le document du résumé'}));
  expect(change).toHaveBeenCalledWith('livrables','d1',undefined);expect(deliverableApi.detail).not.toHaveBeenCalled();
  view.rerender(<ProjectWindow {...props} initialTab="livrables" onTabChange={change}/>);
  await screen.findByRole('button',{name:'Consulter · Notice'});
  expect(screen.queryByRole('region',{name:'Livrable ouvert depuis Synthèse'})).toBeNull();
  expect(deliverableApi.detail).not.toHaveBeenCalled();
});

it('ouvre le même panneau Documents depuis le résumé et revient au point de départ',async()=>{
  render(<ProjectWindow {...props} initialTab="pilotage"/>);
  fireEvent.click(await screen.findByRole('button',{name:'Ouvrir le document du résumé'}));
  await screen.findByRole('region',{name:'Livrable ouvert depuis Synthèse'});
  expect(screen.getByRole('button',{name:'Livrables'}).getAttribute('aria-current')).toBe('page');
  fireEvent.click(screen.getByRole('button',{name:'← Retour · Vue d’ensemble'}));
  const origin=await screen.findByRole('button',{name:'Ouvrir le document du résumé'});
  await waitFor(()=>expect(window.document.activeElement).toBe(origin));
});

it('garde Liste et Diagramme accessibles et conserve le dernier choix de travail',async()=>{
  render(<ProjectWindow {...props} initialTab="taches"/>);
  const views=await screen.findByRole('navigation',{name:'Vues · Planning'});
  expect(Array.from(views.querySelectorAll('.project-view-link'),button=>button.textContent)).toEqual(['Liste des tâches','Diagramme','Écarts','Plus']);
  fireEvent.click(within(views).getByRole('button',{name:'Diagramme'}));
  fireEvent.click(screen.getByRole('button',{name:'Synthèse'}));
  fireEvent.click(screen.getByRole('button',{name:'Planning'}));
  expect(screen.getByRole('button',{name:'Diagramme'}).getAttribute('aria-current')).toBe('page');
});

it('affiche dès l’ouverture les résultats déjà confirmés par l’analyse automatique',async()=>{
  vi.mocked(api.cdcItems).mockResolvedValue([{
    id:'auto-1', title:'Charge statique', human_id:'EXI-001', kind:'requirement',
    source_quote:'Charge statique de 200 kg', physical_page:1, modality:'mandatory',
    priority:'unclassified', confidence:1, estimated_hours:0, knowledge_status:'confirmed', evidence:[],
  }]);
  render(<ProjectWindow {...props} initialTab="cdc"/>);
  expect(await screen.findByRole('row',{name:/Charge statique/})).toBeTruthy();
});

it('présente le CDC sur un écran unique et réveille le suivi après un dépôt',async()=>{
  vi.spyOn(api,'uploadCdc').mockResolvedValue({source_id:'s1',message:'CDC enregistré'});
  const jobs=vi.spyOn(api,'cdcJobs').mockResolvedValue([]);
  render(<ProjectWindow {...props} initialTab="cdc"/>);
  const screenRegion=await screen.findByRole('region',{name:'Cahier des charges'});
  expect(screenRegion.querySelector('.cdc-workspace-state')?.textContent).toContain('exigence');
  // Plus d’étapes ni de transfert obligatoire : les résultats sont sur le même écran.
  expect(within(screenRegion).queryByRole('button',{name:/Documents client/})).toBeNull();
  expect(within(screenRegion).queryByRole('button',{name:'Générer le transfert BE'})).toBeNull();
  const advanced=within(screenRegion).getByText('Autres actions du CDC',{selector:'summary'});
  expect(advanced.closest('details')?.open).toBe(false);
  const before=jobs.mock.calls.length;
  fireEvent.change(within(screenRegion).getByLabelText('Sélectionner un CDC'),
    {target:{files:[new File(['CDC'],'Client.pdf',{type:'application/pdf'})]}});
  expect((await within(screenRegion).findByRole('alert')).textContent).toContain('sans réimporter');
  await waitFor(()=>expect(jobs.mock.calls.length).toBeGreaterThan(before));
});

it('ferme le menu Plus avec Échap et rend le focus à la commande',()=>{
  const select=vi.fn(()=>true);
  render(<ProjectNavigation active="planification" onSelect={select}/>);
  const views=screen.getByRole('navigation',{name:'Vues · Planning'});
  const more=within(views).getByText('Plus');
  fireEvent.click(more);
  const models=within(views).getByRole('button',{name:'Modèles'});
  models.focus();fireEvent.keyDown(models,{key:'Escape'});
  expect(views.ownerDocument.activeElement).toBe(more);
  expect(more.closest('details')?.open).toBe(false);
  fireEvent.click(more);
  fireEvent.click(within(views).getByRole('button',{name:'Modèles'}));
  expect(select).toHaveBeenCalledWith('modeles');
  expect(more.closest('details')?.open).toBe(false);
});

it('garde la vue courante et retrouve la dernière vue de chaque rubrique',()=>{
  const select=vi.fn(()=>true);
  const view=render(<ProjectNavigation active="notes" onSelect={select}/>);
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  expect(select).not.toHaveBeenCalled();
  view.rerender(<ProjectNavigation active="modeles" onSelect={select}/>);
  expect(screen.getByLabelText('Modèles · Plus de vues de planning').textContent).toBe('Modèles');
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  expect(select).toHaveBeenLastCalledWith('notes');
});

it('permet de recharger les informations du projet après une indisponibilité',async()=>{
  const status=vi.spyOn(api,'brainStatus').mockResolvedValueOnce({reachable:false,detail:'Connexion interrompue'})
    .mockResolvedValueOnce({reachable:true,url:'/connaissance'});
  vi.spyOn(api,'brainLink').mockResolvedValue({linked:false,minipilot_code:'AFF-01',brain_projects:[]});
  vi.spyOn(api,'brainOverview').mockResolvedValue(null);
  render(<ProjectWindow {...props} initialTab="connaissance"/>);
  expect((await screen.findByRole('alert')).textContent).toContain('temporairement indisponibles');
  fireEvent.click(screen.getByRole('button',{name:'Réessayer'}));
  await screen.findByRole('combobox',{name:'Projet correspondant'});
  expect(status).toHaveBeenCalledTimes(2);
});
it('affiche les informations du projet et rend l’historique accessible sans statut à trier',async()=>{
  vi.spyOn(api,'brainStatus').mockResolvedValue({reachable:true,url:'/connaissance'});
  vi.spyOn(api,'brainLink').mockResolvedValue({linked:true,minipilot_code:'AFF-01',brain_project_id:'mem-99'});
  vi.spyOn(api,'brainOverview').mockResolvedValue(null);
  vi.spyOn(api,'brainActions').mockResolvedValue([]);
  vi.spyOn(api,'brainRisks').mockResolvedValue([]);
  const load=vi.spyOn(api,'brainKnowledge').mockImplementation(async(_id,status)=>status==='invalidated'
    ? [{id:'retiree',kind:'Fait',subject:'Valeur retirée',value:'48 mm'}]
    : [{id:'courante',kind:'Fait',subject:'Valeur du projet',value:'50 mm',validation_mode:'default'}]);
  const change=vi.spyOn(api,'changeBrainKnowledge').mockResolvedValue({id:'retiree',status:'validated'});
  render(<ProjectWindow {...props} initialTab="connaissance"/>);
  await screen.findByText('Valeur du projet');
  expect(screen.queryByRole('columnheader',{name:'Statut'})).toBeNull();
  const exceptions=screen.getByText('Exceptions et historique',{selector:'summary'});
  expect(exceptions.closest('details')?.open).toBe(false);
  expect(load.mock.calls.every(([,status])=>status==='validated')).toBe(true);
  fireEvent.click(exceptions);
  fireEvent.click(screen.getByRole('button',{name:'Informations écartées'}));
  await screen.findByText('Valeur retirée');
  expect(screen.queryByText('Valeur du projet')).toBeNull();
  expect(load).toHaveBeenLastCalledWith('p1','invalidated',0,50);
  fireEvent.click(screen.getByRole('button',{name:'Rétablir'}));
  await waitFor(()=>expect(change).toHaveBeenCalledWith('p1','retiree','restore'));
  await waitFor(()=>expect(screen.getByRole('button',{name:'Retour aux informations'})).toHaveProperty('disabled',false));
  fireEvent.click(screen.getByRole('button',{name:'Retour aux informations'}));
  await screen.findByText('Valeur du projet');
  expect(exceptions.closest('details')?.open).toBe(false);
});

it('affiche dans Charge un solde sans le confondre avec l’estimation de reste à faire',async()=>{
  vi.spyOn(api,'planning').mockResolvedValue({entries:[],overdue_count:0,undated_count:0,remaining_hours:20,budget_hours:100,
    dashboard:{hours:{budget:100,consumed:80,remaining:null,balance:20,source_health:{source:'xproji',status:'current',source_date:'2026-10-10'}}}});
  render(<ProjectWindow {...props} initialTab="charge"/>);
  const charge=await screen.findByRole('region',{name:'Vue d’ensemble du planning'});
  expect(within(charge).getByRole('row',{name:'Reste à faire Non estimé'})).toBeTruthy();
  expect(within(charge).getByRole('row',{name:'Solde sur le budget 20 h'})).toBeTruthy();
});

it('charge les mails avec le rattachement Brain et filtre le détail sur ce rattachement',async()=>{
  const list=vi.spyOn(api,'classifiedMailPage').mockResolvedValue({rows:[
    {source_id:'mail-test',author:'Camille',project_id:'mem-99',metadata:{subject:'Devis Convoyeur'}},
    {source_id:'wrong',author:'Alex',project_id:'p1',metadata:{subject:'Hors projet'}},
  ],total:1,limit:100,offset:0,has_next:false});
  const detail=vi.spyOn(api,'brainSourceDetail').mockResolvedValue({id:'mail-test',type:'email',status:'resolved',
    project_id:'p1',artifacts:[{kind:'body_text',text:'Texte hors projet'}]});
  const view=render(<ProjectWindow {...props} row={{...row,brain_project_id:'mem-99'}} initialTab="mails" initialItemId="mail-test"/>);
  expect(await screen.findByText('Devis Convoyeur')).toBeTruthy();
  expect(await screen.findByText('Ce mail n’est plus rattaché à ce projet.')).toBeTruthy();
  expect(screen.queryByText('Hors projet')).toBeNull();
  expect(screen.queryByText('Texte hors projet')).toBeNull();
  expect(list).toHaveBeenCalledWith(0,'','newest','mem-99',expect.any(AbortSignal));
  expect(detail).toHaveBeenCalledWith('mail-test',expect.any(AbortSignal));
  view.unmount();list.mockClear();
  render(<ProjectWindow {...props} row={{...row,brain_project_id:null}} initialTab="mails"/>);
  expect(await screen.findByText('Aucun mail lié')).toBeTruthy();
  expect(list).not.toHaveBeenCalled();
});
