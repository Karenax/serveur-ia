import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {ProjectWindow} from '../App';
import {api,type PortfolioRow,type ProjectDetail} from '../lib/api';
import {identityApi,type ProjectIdentity} from '../lib/projectIdentity';
import {reviewApi} from '../lib/projectReviews';
import {meetingSessions} from '../lib/meetingSessions';
import {parseWorkspaceRoute} from '../lib/workspaceNavigation';
import {workspaceApi,type WorkspaceMeeting} from '../lib/workspaceApi';

vi.mock('./ProjectFolder',()=>({ProjectFolder:()=>null}));
vi.mock('./MeetingAudioPanel',()=>({MeetingAudioPanel:()=> <p>Enregistrement du projet</p>}));
const row={id:'p1',code:'QA-01',title:'Projet de recette',status:'active',client_name:'Fictif'} as PortfolioRow;
const detail={id:'p1',tasks:[],milestones:[],deliverables:[],planning_revision:1} as unknown as ProjectDetail;
const meeting={id:'published-report',meeting_id:'published-report',recording_id:null,session_id:null,project_id:'p1',project_code:'QA-01',project_title:row.title,
  title:'Compte rendu publié',date:'2026-10-11',participants:'Paul',decisions:'Synthèse exacte du compte rendu ciblé',stage:'published',status:'published',
  actions:[{id:'action',title:'Vérifier le matériel',owner:'Paul',due_date:'2026-10-16',task_id:null}]} as WorkspaceMeeting;
const props={projectId:'p1',row,reloadRows:vi.fn(async()=>{}),back:vi.fn()};

beforeEach(()=>{
  vi.spyOn(api,'detail').mockResolvedValue(detail);vi.spyOn(api,'cdcItems').mockResolvedValue([]);
  vi.spyOn(api,'cdcSources').mockResolvedValue([]);vi.spyOn(api,'meetings').mockResolvedValue([]);
  vi.spyOn(api,'cdcJobs').mockResolvedValue([]);vi.spyOn(api,'aiStatus').mockResolvedValue({reachable:false,detail:'Test'});
  vi.spyOn(identityApi,'read').mockResolvedValue({can_edit:true,project_id:'p1'} as ProjectIdentity);
  vi.spyOn(reviewApi,'list').mockResolvedValue({items:[],total:0,offset:0,limit:20,revision:1,can_edit:true});
  vi.spyOn(meetingSessions,'capabilities').mockRejectedValue(new Error('Studio indisponible sur ce profil fictif'));
  vi.spyOn(workspaceApi,'meetings').mockImplementation(async filters=>({items:filters?.item_id===meeting.id?[meeting]:[],total:filters?.item_id===meeting.id?1:0}));
});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it('ouvre directement le compte rendu du projet et ses actions sans boîte de dialogue',async()=>{
  const route=parseWorkspaceRoute('/kiara/app/projets/p1/reunions','?meeting=published-report');
  render(<ProjectWindow {...props} initialTab={route.tab!} initialItemId={route.itemId}/>);
  expect(await screen.findByText('Synthèse exacte du compte rendu ciblé')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Réunions'}).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('Vérifier le matériel')).toBeTruthy();
  expect(screen.getByText('Paul · 16/10/2026')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Créer une tâche · Vérifier le matériel'})).toBeTruthy();
  expect(screen.getByRole('link',{name:'Exporter en Markdown'})).toBeTruthy();
  expect(workspaceApi.meetings).toHaveBeenCalledWith(expect.objectContaining({project_id:'p1',item_id:meeting.id}),expect.any(AbortSignal),true);
});

it('renvoie la revue vers le véritable panneau audio dans Projet',async()=>{
  render(<ProjectWindow {...props} initialTab="reviews"/>);
  const link=await screen.findByRole('link',{name:'Comptes rendus et audio'});
  expect(link.getAttribute('href')).toBe('/app/projets/p1/echanges/audio');
  fireEvent.click(link);
  expect(screen.getByText('Enregistrement du projet')).toBeTruthy();
  expect(screen.getByRole('button',{name:'Comptes rendus et audio'}).getAttribute('aria-current')).toBe('page');
  expect(screen.queryByRole('region',{name:'Revues de lancement'})).toBeNull();
});

it('limite la lecture directe au projet affiché',async()=>{
  vi.mocked(workspaceApi.meetings).mockResolvedValue({items:[{...meeting,project_id:'autre-projet'}],total:1});
  render(<ProjectWindow {...props} initialTab="reunions" initialItemId={meeting.id}/>);
  expect(await screen.findByText('Ce compte rendu est indisponible dans ce projet.')).toBeTruthy();
  expect(screen.queryByText(meeting.decisions)).toBeNull();
  const region=screen.getByRole('navigation',{name:'Vues · Échanges'});
  expect(within(region).getByRole('button',{name:'Revue de lancement'}).getAttribute('aria-current')).toBeNull();
});
