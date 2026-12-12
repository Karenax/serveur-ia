import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {ProjectWindow} from '../App';
import {api,type PortfolioRow,type ProjectDetail} from '../lib/api';

vi.mock('./ProjectNotesPanel',()=>{throw new Error('Premier chargement indisponible');});
vi.mock('./ProjectNotesPanel?kiara-retry=1',()=>({ProjectNotesPanel:()=> <label>Note fictive<input defaultValue=""/></label>}));
vi.mock('./ProjectDocumentsPanel',()=>({ProjectDocumentsPanel:()=> <label>Préparation fictive<input defaultValue=""/></label>}));
vi.mock('./ProjectDeliverablesPanel',()=>({ProjectDeliverablesPanel:()=>null}));
const row={id:'p1',title:'Projet fictif',status:'active'} as PortfolioRow;
const detail={id:'p1',tasks:[],milestones:[],deliverables:[]} as unknown as ProjectDetail;
beforeEach(()=>{
  vi.spyOn(api,'detail').mockResolvedValue(detail);vi.spyOn(api,'cdcItems').mockResolvedValue([]);
  vi.spyOn(api,'cdcSources').mockResolvedValue([]);vi.spyOn(api,'meetings').mockResolvedValue([]);
  vi.spyOn(api,'cdcJobs').mockResolvedValue([]);vi.spyOn(api,'aiStatus').mockResolvedValue({reachable:false,detail:''});
  vi.spyOn(api,'networkLinks').mockResolvedValue([]);
  vi.spyOn(api,'cdcReview').mockRejectedValue(new Error('Pas de CDC fictif'));
});
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it('reprend le chargement des notes sans perdre la préparation ni le brouillon ouvert',async()=>{
  vi.spyOn(console,'error').mockImplementation(()=>{});
  render(<ProjectWindow projectId="p1" row={row} initialTab="preparation-documents" reloadRows={async()=>{}} back={()=>{}}/>);
  fireEvent.change(await screen.findByLabelText('Préparation fictive'),{target:{value:'Préparation conservée'}});
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  fireEvent.click(screen.getByRole('button',{name:'Notes'}));
  expect(await screen.findByText(/Le chargement de cette rubrique a échoué/)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Réessayer'}));
  fireEvent.change(await screen.findByLabelText('Note fictive'),{target:{value:'Note non enregistrée'}});
  fireEvent.click(screen.getByRole('button',{name:'Documents'}));
  fireEvent.click(screen.getByRole('button',{name:'Préparer un document'}));
  expect(screen.getByLabelText('Préparation fictive')).toHaveProperty('value','Préparation conservée');
  fireEvent.click(screen.getByRole('button',{name:'Échanges'}));
  fireEvent.click(screen.getByRole('button',{name:'Notes'}));
  expect(screen.getByLabelText('Note fictive')).toHaveProperty('value','Note non enregistrée');
});
