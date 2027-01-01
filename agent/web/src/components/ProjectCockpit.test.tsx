import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { cockpitApi, type CockpitStructure } from '../lib/projectCockpit';
import { planningApi, type PlanningInfo, type PlanningTask } from '../lib/projectPlanning';
import { identityApi } from '../lib/projectIdentity';
import { deliverableApi, type DeliverableDetail } from '../lib/projectDeliverables';
import { ProjectCockpit } from './ProjectCockpit';
import { projectKnowledgeApi } from '../lib/projectKnowledge';
import { workspaceApi, type WorkspaceMeeting } from '../lib/workspaceApi';

const task:PlanningTask={id:'t1',title:'Étude moteur',status:'todo',due_date:'',parent_id:null,milestone_id:null,responsible_id:null,template_id:null,template_key:null,priority:'normal',start_date:'',end_date:'',planned_hours:5,design:true,manufacturing:false,comment:'',active:true};
const structure:CockpitStructure={project:{id:'p1',title:'Moteur',code:'TEST-0806',status:'active',client_name:'Recette',start_date:'',planned_end_date:''},can_edit:true,
  current_milestone:null,tasks:{total:608,done:101,active:607,open:506,overdue:4,blocked:2},progress:17,
  hours:{initial_hours:800,consumed_hours:210,raf:590,remaining_mode:'budget_balance',overrun_hours:0},
  deliverables_total:32,milestones_total:0,unassigned_tasks:0,unassigned_deliverables:0,items:[],total:0,offset:0,limit:25,revision:7};
const info:PlanningInfo={project_id:'p1',revision:7,can_edit:true,excluded_dates:[],active_template_version_id:null,task_statuses:['todo'],workflow:[]};
const deliverable:DeliverableDetail={id:'d1',project_id:'p1',title:'Plan BE',legacy_status:'todo',active:true,document_status:'draft',responsible_id:null,verifier_id:null,type_version_id:null,
  progress:{completed:0,total:0,percentage:0,state:'not_applicable'},transverse_progress:{completed:0,total:0,percentage:0,state:'not_applicable'},milestone_ids:[],revision:7,comment:'',latest_version_id:null,can_edit:true,can_verify:false,checklist:[],validation_blockers:[]};
const defaults=()=>({projectId:'p1',onSaved:vi.fn(),onOpenDeliverable:vi.fn(),onOpenPlanning:vi.fn(),onOpenCdc:vi.fn(),onOpenTask:vi.fn()});
beforeEach(()=>{
  vi.spyOn(workspaceApi,'meetings').mockResolvedValue({items:[],total:0});
  vi.spyOn(projectKnowledgeApi,'read').mockResolvedValue({enabled:true,status:'waiting_idle',error:null,cursor:0,total_batches:0,next_due:null,retry_after:null,interval_hours:48,stale:false,activity:{active_calls:1,waiting_calls:0,background_active:false},report:{},items:[],total:0,offset:0,limit:20});
  vi.spyOn(cockpitApi,'structure').mockResolvedValue(structure);
  vi.spyOn(cockpitApi,'tasks').mockResolvedValue({items:[task],total:607,offset:0,limit:20,revision:7});
  vi.spyOn(cockpitApi,'documents').mockResolvedValue({items:[{id:'d1',title:'Plan BE',status:'todo',document_status:'draft',milestone_ids:[]}],total:32,offset:0,limit:20,revision:7});
  vi.spyOn(cockpitApi,'alerts').mockResolvedValue({items:[],total:0,offset:0,limit:10,revision:7});
  vi.spyOn(planningApi,'info').mockResolvedValue(info);
  vi.spyOn(planningApi,'task').mockResolvedValue({item:task,revision:7,can_edit:true});
  vi.spyOn(planningApi,'tasks').mockResolvedValue({items:[task],total:1,offset:0,limit:50,revision:7});
  vi.spyOn(identityApi,'people').mockResolvedValue({items:[],total:0,offset:0,limit:50});
  vi.spyOn(deliverableApi,'detail').mockResolvedValue(deliverable);
});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it('présente les faits en premier et ne déplie le travail que sur demande',async()=>{
  render(<ProjectCockpit {...defaults()}/>);
  const summary=await screen.findByRole('region',{name:'Indicateurs du projet'});
  expect(within(summary).getByText('4 en retard')).toBeTruthy();
  expect(within(summary).getByText('2 bloquées')).toBeTruthy();
  expect(within(summary).getByText(/101 \/ 608 terminées · 17 %/)).toBeTruthy();
  expect(within(summary).getByText(/210 h consommées/)).toBeTruthy();
  expect(within(summary).getByText('32 livrables')).toBeTruthy();
  expect(screen.getByRole('region',{name:'Points à traiter'})).toBeTruthy();
  const explorer=screen.getByText('Tâches et livrables',{selector:'summary'});
  expect(explorer.closest('details')?.open).toBe(false);
  fireEvent.click(explorer);
  expect(explorer.closest('details')?.open).toBe(true);
  expect(screen.getByRole('searchbox',{name:'Filtrer les tâches et livrables'})).toBeTruthy();
});

it('affiche les échéances des tâches avec leur état et leur responsable',async()=>{
  vi.mocked(cockpitApi.tasks).mockResolvedValue({items:[{...task,id:'t2',title:'Valider le plan',end_date:'2026-10-20',responsible_name:'Alex Bernard'},{...task,id:'t3',title:'Déjà faite',end_date:'2026-10-01',status:'done'}],total:2,offset:0,limit:50,revision:7});
  render(<ProjectCockpit {...defaults()}/>);
  const summary=await screen.findByRole('region',{name:'Indicateurs du projet'});
  const deadline=await within(summary).findByRole('button',{name:/Ouvrir la tâche Valider le plan/});
  expect(within(summary).queryByText('Déjà faite')).toBeNull();
  fireEvent.click(deadline);
  await screen.findByRole('form',{name:'Édition de la tâche'});
});

it('reprend la saisie d’une tâche après une actualisation puis la sauvegarde sans échéance',async()=>{
  const props=defaults(),patch=vi.spyOn(planningApi,'patchTask').mockResolvedValue({revision:9,task});
  const view=render(<ProjectCockpit {...props} revision={7}/>);
  fireEvent.click(await screen.findByRole('button',{name:'Consulter la tâche Étude moteur'}));
  await screen.findByRole('form',{name:'Édition de la tâche'});
  expect(screen.queryByLabelText('Jalon de rattachement')).toBeNull();
  fireEvent.change(screen.getByLabelText('Intitulé de la tâche'),{target:{value:'Ma saisie'}});
  fireEvent.click(screen.getByText('Options d’affichage'));fireEvent.click(screen.getByRole('button',{name:'Actualiser la vue'}));
  view.rerender(<ProjectCockpit {...props} revision={8} active={false}/>);
  view.rerender(<ProjectCockpit {...props} revision={8} active/>);
  expect((screen.getByLabelText('Intitulé de la tâche') as HTMLInputElement).value).toBe('Ma saisie');
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer la tâche'}));
  await waitFor(()=>expect(patch).toHaveBeenCalledWith('p1','t1',7,{title:'Ma saisie'}));
});

it('crée une tâche depuis le travail en cours sans rattachement',async()=>{
  const props=defaults(),create=vi.spyOn(planningApi,'createTask').mockResolvedValue({revision:8,task});
  render(<ProjectCockpit {...props}/>);
  await screen.findByRole('region',{name:'Indicateurs du projet'});
  fireEvent.click(screen.getByRole('button',{name:'Nouvelle tâche'}));
  await screen.findByRole('form',{name:'Nouvelle tâche'});
  expect(screen.queryByLabelText('Jalon de rattachement')).toBeNull();
  fireEvent.change(screen.getByLabelText('Intitulé de la tâche'),{target:{value:'Essai moteur'}});
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer la tâche'}));
  await waitFor(()=>expect(create).toHaveBeenCalledWith('p1',7,expect.objectContaining({title:'Essai moteur'})));
  expect(vi.mocked(create).mock.calls[0][2]).not.toHaveProperty('milestone_id');
  await waitFor(()=>expect(props.onSaved).toHaveBeenCalledOnce());
});

it('rend le focus après annulation puis ouvre la fiche complète du livrable',async()=>{
  const props=defaults(),view=render(<ProjectCockpit {...props}/>);
  const taskLink=await screen.findByRole('button',{name:'Consulter la tâche Étude moteur'});
  fireEvent.click(taskLink);await screen.findByRole('form',{name:'Édition de la tâche'});
  fireEvent.click(screen.getByRole('button',{name:'Annuler le brouillon'}));
  expect(document.activeElement).toBe(taskLink);
  const documentLink=screen.getByRole('button',{name:'Consulter le livrable Plan BE'});
  fireEvent.click(documentLink);
  expect(props.onOpenDeliverable).toHaveBeenCalledWith(expect.objectContaining({deliverableId:'d1',milestoneId:'',origin:'cockpit'}),documentLink);
  view.rerender(<ProjectCockpit {...props} active={false}/>);
  view.rerender(<ProjectCockpit {...props}/>);
  expect(document.activeElement).toBe(documentLink);
});

it('oriente les points à traiter vers les tâches, livrables, dates et CDC',async()=>{
  vi.mocked(cockpitApi.alerts).mockResolvedValue({items:[
    {kind:'overdue',entity_kind:'task',id:'t1',title:'Étude moteur',severity:'high',due_date:'2026-10-09'},
    {kind:'document_review',entity_kind:'deliverable',id:'d2',title:'Notice',severity:'normal',due_date:''},
    {kind:'date_proposal',entity_kind:'candidate',id:'c1',title:'Date SAT',severity:'normal',due_date:''},
    {kind:'cdc_review',entity_kind:'cdc',id:'c2',title:'Fonction à confirmer',severity:'normal',due_date:''}],total:4,offset:0,limit:10,revision:7});
  const props=defaults();
  render(<ProjectCockpit {...props}/>);
  const alerts=await screen.findByRole('region',{name:'Points à traiter'});
  fireEvent.click(within(alerts).getByRole('button',{name:'Document à revoir · Notice'}));
  expect(props.onOpenDeliverable).toHaveBeenCalledWith(expect.objectContaining({deliverableId:'d2',milestoneId:''}),expect.any(HTMLButtonElement));
  fireEvent.click(within(alerts).getByRole('button',{name:'En retard · Étude moteur'}));
  await screen.findByRole('form',{name:'Édition de la tâche'});
  fireEvent.click(screen.getByRole('button',{name:'Fermer le détail'}));
  fireEvent.click(within(alerts).getByRole('button',{name:'Date à décider · Date SAT'}));
  expect(props.onOpenPlanning).toHaveBeenCalledOnce();
  fireEvent.click(within(alerts).getByRole('button',{name:'CDC à confirmer · Fonction à confirmer'}));
  expect(props.onOpenCdc).toHaveBeenCalledOnce();
});

it('respecte la lecture seule et charge les listes avec la synthèse',async()=>{
  vi.mocked(cockpitApi.structure).mockResolvedValue({...structure,can_edit:false});
  render(<ProjectCockpit {...defaults()}/>);
  await screen.findByRole('region',{name:'Indicateurs du projet'});
  expect(screen.queryByRole('button',{name:'Nouvelle tâche'})).toBeNull();
  expect(await screen.findByRole('button',{name:'Consulter la tâche Étude moteur'})).toBeTruthy();
  expect(within(screen.getByRole('region',{name:'Tâches liées'})).getByText('1–20 sur 607')).toBeTruthy();
});

it('bloque une liste lue à une révision différente et propose une actualisation commune',async()=>{
  vi.mocked(cockpitApi.tasks).mockResolvedValue({items:[task],total:607,offset:0,limit:20,revision:8});
  render(<ProjectCockpit {...defaults()}/>);
  await screen.findByText('Le projet a changé entre le chargement de la synthèse et de cette liste.');
  expect(screen.queryByRole('button',{name:'Consulter la tâche Étude moteur'})).toBeNull();
  expect(screen.getByRole('button',{name:'Consulter le livrable Plan BE'})).toBeTruthy();
  fireEvent.click(within(screen.getByRole('region',{name:'Tâches liées'})).getByRole('button',{name:'Réessayer'}));
  await waitFor(()=>expect(cockpitApi.structure).toHaveBeenCalledTimes(2));
});

it('affiche la décision publiée et limite les réunions liées à la tâche',async()=>{
  const recent:WorkspaceMeeting={id:'r2',meeting_id:'r2',recording_id:null,project_id:'p1',brain_project_id:null,project_code:'TEST-0806',project_title:'Moteur',
    title:'Confirmer les plans',date:'2026-10-12',participants:'',decisions:'Livrer le plan vendredi.',actions:[],stage:'published',status:'published',created_at:'2026-10-12',recording:null};
  const linked={...recent,id:'r1',meeting_id:'r1',title:'Vérification des cotes',actions:[{id:'a1',title:'Étude moteur',owner:'',due_date:'',task_id:'t1'}]};
  vi.mocked(workspaceApi.meetings).mockResolvedValue({items:[recent,linked],total:2});
  const onOpenMeeting=vi.fn(),onOpenTask=vi.fn();
  vi.mocked(planningApi.task).mockResolvedValue({item:task,revision:7,can_edit:true,parent:{id:'t0',title:'Préparer les plans'}});
  render(<ProjectCockpit {...defaults()} onOpenMeeting={onOpenMeeting} onOpenTask={onOpenTask}/>);
  expect(await screen.findByText('Livrer le plan vendredi.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:/Confirmer les plans/}));
  expect(onOpenMeeting).toHaveBeenLastCalledWith('r2',expect.any(HTMLButtonElement));
  fireEvent.click(await screen.findByRole('button',{name:'Consulter la tâche Étude moteur'}));
  const relations=await screen.findByRole('region',{name:'Éléments liés à la tâche'});
  expect(within(relations).queryByRole('button',{name:/Confirmer les plans/})).toBeNull();
  fireEvent.click(within(relations).getByRole('button',{name:/Vérification des cotes/}));
  expect(onOpenMeeting).toHaveBeenLastCalledWith('r1',expect.any(HTMLButtonElement));
  fireEvent.click(within(relations).getByRole('button',{name:/Préparer les plans/}));
  expect(onOpenTask).toHaveBeenLastCalledWith('t0',expect.any(HTMLButtonElement));
});

it('filtre les points par retard et par blocage avec retour au compteur',async()=>{
  const props=defaults();
  render(<ProjectCockpit {...props}/>);
  const summary=await screen.findByRole('region',{name:'Indicateurs du projet'});
  const late=within(summary).getByRole('button',{name:/Afficher les tâches en retard/});
  fireEvent.click(late);
  await waitFor(()=>expect(cockpitApi.alerts).toHaveBeenLastCalledWith('p1',expect.objectContaining({kind:'overdue',offset:0})));
  const reset=await screen.findByRole('button',{name:'Retour à tous les points'});
  fireEvent.click(reset);
  await waitFor(()=>expect(vi.mocked(cockpitApi.alerts).mock.calls[vi.mocked(cockpitApi.alerts).mock.calls.length-1]?.[1]?.kind).toBeUndefined());
  expect(vi.mocked(cockpitApi.alerts).mock.calls[vi.mocked(cockpitApi.alerts).mock.calls.length-1]?.[1]).toEqual(expect.objectContaining({offset:0}));
  await waitFor(()=>expect(document.activeElement).toBe(late));
  fireEvent.click(within(summary).getByRole('button',{name:/Afficher les tâches bloquées/}));
  await waitFor(()=>expect(cockpitApi.alerts).toHaveBeenLastCalledWith('p1',expect.objectContaining({kind:'blocked'})));
});
