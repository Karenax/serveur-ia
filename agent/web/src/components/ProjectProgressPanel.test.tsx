import {afterEach, expect, it, vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {ProjectProgressPanel} from './ProjectProgressPanel';
import {projectAutonomyApi,type ProjectAutonomy} from '../lib/projectAutonomy';

const off:ProjectAutonomy={status:'disabled',enabled:false,mode:'off',paused:false,available:true,stale:false,
  reason:null,observation_at:null,revision:7,note:null,review:{date_candidates:null},can_control:true,
  proactivity:{level:'balanced',revision:4},
};
afterEach(()=>{cleanup();vi.restoreAllMocks();delete document.body.dataset.kiaraWebConversations;});

it('n’active le suivi et ne change le niveau qu’après enregistrement explicite',async()=>{
  vi.spyOn(projectAutonomyApi,'read').mockResolvedValue(off);
  const updated={...off,revision:8,mode:'observe' as const,enabled:true,status:'queued'};
  const change=vi.spyOn(projectAutonomyApi,'change').mockResolvedValue(updated);
  const level=vi.spyOn(projectAutonomyApi,'setLevel').mockResolvedValue({level:'sustained',revision:5});
  render(<ProjectProgressPanel projectId="p1" active openOptions={1}/>);
  await screen.findByText('Suivi automatique désactivé');
  const mode=screen.getByLabelText('Mode de suivi');
  fireEvent.change(mode,{target:{value:'observe'}});
  expect(change).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer le mode'}));
  await waitFor(()=>expect(change).toHaveBeenCalledWith('p1',{action:'policy',mode:'observe',revision:7},expect.any(AbortSignal)));
  await screen.findByText('Observation',{selector:'summary span'});
  fireEvent.change(screen.getByLabelText('Niveau de proactivité'),{target:{value:'sustained'}});
  expect(level).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'Enregistrer le niveau'}));
  expect(await screen.findByText('Niveau enregistré.')).toBeTruthy();
  expect(level).toHaveBeenCalledWith('p1',{level:'sustained',revision:4},expect.any(AbortSignal));
});

it('garde la fiche en lecture seule sans commandes de conversation',async()=>{
  document.body.dataset.kiaraWebConversations='true';
  vi.spyOn(projectAutonomyApi,'read').mockResolvedValue({...off,can_control:false});
  const history=vi.spyOn(projectAutonomyApi,'history');
  render(<ProjectProgressPanel projectId="p1" active openOptions={1}/>);
  expect(screen.queryByRole('link',{name:'Ouvrir la conversation'})).toBeNull();
  expect((await screen.findByLabelText('Niveau de proactivité') as HTMLSelectElement).disabled).toBe(true);
  expect(screen.queryByRole('button',{name:'Lancer une analyse'})).toBeNull();
  expect(screen.queryByText('Décisions')).toBeNull();
  expect(history).not.toHaveBeenCalled();
});
