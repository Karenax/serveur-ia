import {afterEach, expect, it, vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {ProjectProgressPanel} from './ProjectProgressPanel';
import {projectAutonomyApi,type AutonomyNote,type ProjectAutonomy} from '../lib/projectAutonomy';
import {workspaceApi} from '../lib/workspaceApi';

const note:AutonomyNote={
  revision:2,created_at:'2026-12-12T09:00:00Z',observation_at:'2026-12-12T08:30:00Z',
  coverage:{total:5,processed:4,limited:true,failed:1},
  metrics:{task_total:9,task_done:2,blocked:0,overdue:2,current_milestone:null,next_deadline:null,
    consumed_hours:30,budget_hours:null,remaining_hours:null},
  sections:[{kind:'facts',items:[
    {id:'cited',text:'FAT reportée au 16 décembre.',proofs:[{source_id:'s1',title:'Compte rendu principal',excerpt:'FAT reportée au 16 décembre.',locator:{page:2}}]},
    {id:'unsupported',text:'Affirmation sans preuve.',proofs:[]},
  ]}],
  questions:[{id:'review',target:'jalons',text:'Le nouveau créneau est-il confirmé ?'}],
};
const off:ProjectAutonomy={status:'disabled',enabled:false,mode:'off',paused:false,available:true,stale:false,
  reason:null,observation_at:null,revision:7,note:null,review:{date_candidates:null},can_control:true};
afterEach(()=>{cleanup();vi.restoreAllMocks();});

it('n’active rien à l’ouverture et envoie un mode seulement après enregistrement explicite',async()=>{
  const read=vi.spyOn(projectAutonomyApi,'read').mockResolvedValue(off);
  const updated={...off,revision:8,mode:'observe' as const,enabled:true,status:'queued'};
  const change=vi.spyOn(projectAutonomyApi,'change').mockImplementation(async()=>{read.mockResolvedValue(updated);return updated;});
  render(<ProjectProgressPanel projectId="p1" active/>);
  await screen.findByText('Autonomie désactivée');
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('Autonomie de ce projet',{selector:'summary'}));
  fireEvent.change(screen.getByLabelText('Mode'),{target:{value:'observe'}});
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer le mode'}));
  await waitFor(()=>expect(change).toHaveBeenCalledWith('p1',{action:'policy',mode:'observe',revision:7},expect.any(AbortSignal)));
  expect(await screen.findByText('Analyse prévue')).toBeTruthy();
});

it('montre une note distincte, ses preuves et la revue utile sans contrôle pour le lecteur',async()=>{
  const read=vi.spyOn(projectAutonomyApi,'read').mockResolvedValue({...off,enabled:true,mode:'propose',status:'partial',note,
    review:{date_candidates:1},can_control:false});
  const history=vi.spyOn(projectAutonomyApi,'history').mockResolvedValue({items:[]});
  vi.spyOn(workspaceApi,'source').mockResolvedValue({id:'s1',type:'email',status:'resolved',project_id:'brain',author:'Recette',
    metadata:{subject:'Source complète de recette'},artifacts:[]});
  const open=vi.fn();
  render(<ProjectProgressPanel projectId="p1" active onOpenArea={open}/>);
  expect(await screen.findByText('Analyse partielle : 4 / 5 éléments examinés.')).toBeTruthy();
  expect(screen.queryByText('Affirmation sans preuve.')).toBeNull();
  expect(screen.queryByText('Autonomie de ce projet')).toBeNull();
  expect(history).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Voir la date de jalon proposée'}));
  expect(open).toHaveBeenCalledWith('jalons',expect.any(HTMLElement));
  fireEvent.click(screen.getByRole('button',{name:'Compte rendu principal'}));
  expect(await screen.findByText('Source complète de recette')).toBeTruthy();
  expect(read).toHaveBeenCalledWith('p1',expect.any(AbortSignal));
});
