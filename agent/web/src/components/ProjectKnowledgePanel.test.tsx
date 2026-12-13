import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { ProjectKnowledgePanel } from './ProjectKnowledgePanel';
import { projectKnowledgeApi, type KnowledgeAnalysis } from '../lib/projectKnowledge';

const result:KnowledgeAnalysis={enabled:true,status:'waiting_idle',error:null,cursor:2,total_batches:10,next_due:null,retry_after:null,interval_hours:48,stale:false,
  activity:{active_calls:1,waiting_calls:0,background_active:false},report:{},items:[],total:0,offset:0,limit:20};
const originalHidden=Object.getOwnPropertyDescriptor(document,'hidden');
beforeEach(()=>vi.spyOn(projectKnowledgeApi,'read').mockResolvedValue(result));
afterEach(()=>{cleanup();vi.useRealTimers();vi.restoreAllMocks();if(originalHidden)Object.defineProperty(document,'hidden',originalHidden);else Reflect.deleteProperty(document,'hidden');});

it('affiche immédiatement l’attente du modèle et la progression',async()=>{
  render(<ProjectKnowledgePanel projectId="p1"/>);
  expect(await screen.findByText('En attente de disponibilité du modèle',{selector:'summary span'})).toBeTruthy();
  expect(screen.getByText('Analyse du cahier des charges').closest('details')?.open).toBe(false);
  fireEvent.click(screen.getByText('Analyse du cahier des charges'));
  expect(screen.getByText(/2\/10 lots traités/)).toBeTruthy();
  expect(screen.getByText(/toutes les 48 h/)).toBeTruthy();
});

it('distingue le bilan périmé, les propositions et les preuves accessibles',async()=>{
  vi.mocked(projectKnowledgeApi.read).mockResolvedValue({...result,status:'completed',stale:true,total:21,report:{completed_at:'2026-10-10T12:00:00Z',knowledge_count:45,counts:{satisfied:1,unknown:20}},
    items:[{id:'c1',human_id:'FC-01',kind:'constraint',title:'Tenue thermique',state:'satisfied',reason:'PV thermique disponible',proofs:[{knowledge_id:'k1',quote:'Essai conforme à 50 °C.',sources:['s1']}]}]});
  render(<ProjectKnowledgePanel projectId="p1"/>);
  fireEvent.click(screen.getByText('Analyse du cahier des charges'));
  expect(await screen.findByText(/Une nouvelle analyse est nécessaire/)).toBeTruthy();
  expect(screen.getByText(/Ce bilan ne modifie ni les dates du planning ni les validations du cahier des charges/)).toBeTruthy();
  expect(screen.getByText('Essai conforme à 50 °C.')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Suivant'}));
  await waitFor(()=>expect(projectKnowledgeApi.read).toHaveBeenLastCalledWith('p1',20,expect.any(AbortSignal)));
});

it('ne transforme pas un bilan masqué ou sans preuve en « aucune exigence »',async()=>{
  vi.mocked(projectKnowledgeApi.read).mockResolvedValue({...result,status:'completed',stale:true,
    coverage:{state:'no_attributed_proof',message:'Preuves attribuées uniquement'}});
  render(<ProjectKnowledgePanel projectId="p1"/>);
  expect(await screen.findByText('Bilan à actualiser')).toBeTruthy();
  fireEvent.click(screen.getByText('Analyse du cahier des charges'));
  expect(screen.getByText(/Le bilan précédent n’est plus affiché/)).toBeTruthy();
  expect(screen.getByText('Aucun justificatif actuel n’est rattaché à cette affaire.')).toBeTruthy();
  expect(screen.queryByText(/Aucune fonction, contrainte ou exigence/)).toBeNull();
});

it('n’interroge pas un panneau inactif et annule ses lectures au changement de projet',async()=>{
  const view=render(<ProjectKnowledgePanel projectId="p1" active={false}/>);
  expect(projectKnowledgeApi.read).not.toHaveBeenCalled();
  view.rerender(<ProjectKnowledgePanel projectId="p1" active/>);
  await waitFor(()=>expect(projectKnowledgeApi.read).toHaveBeenCalledTimes(1));
  const signal=vi.mocked(projectKnowledgeApi.read).mock.calls[0][2]!;
  view.rerender(<ProjectKnowledgePanel projectId="p2" active/>);
  await waitFor(()=>expect(projectKnowledgeApi.read).toHaveBeenLastCalledWith('p2',0,expect.any(AbortSignal)));
  expect(signal.aborted).toBe(true);
});

it('suspend le suivi et annule une lecture lorsque la fenêtre est masquée, puis reprend sans appliquer une réponse tardive',async()=>{
  vi.useFakeTimers();
  Object.defineProperty(document,'hidden',{configurable:true,value:true});
  let finishOld!:(value:KnowledgeAnalysis)=>void;
  vi.mocked(projectKnowledgeApi.read).mockReturnValueOnce(new Promise(resolve=>{finishOld=resolve;})).mockResolvedValue({...result,cursor:7});
  render(<ProjectKnowledgePanel projectId="p1"/>);
  await act(async()=>{});
  expect(projectKnowledgeApi.read).not.toHaveBeenCalled();
  Object.defineProperty(document,'hidden',{configurable:true,value:false});
  await act(async()=>{document.dispatchEvent(new Event('visibilitychange'));});
  expect(projectKnowledgeApi.read).toHaveBeenCalledTimes(1);
  const first=vi.mocked(projectKnowledgeApi.read).mock.calls[0][2]!;
  Object.defineProperty(document,'hidden',{configurable:true,value:true});
  await act(async()=>{document.dispatchEvent(new Event('visibilitychange'));});
  expect(first.aborted).toBe(true);
  await act(async()=>{await vi.advanceTimersByTimeAsync(45000);});
  expect(projectKnowledgeApi.read).toHaveBeenCalledTimes(1);
  Object.defineProperty(document,'hidden',{configurable:true,value:false});
  await act(async()=>{document.dispatchEvent(new Event('visibilitychange'));});
  expect(projectKnowledgeApi.read).toHaveBeenCalledTimes(2);
  fireEvent.click(screen.getByText('Analyse du cahier des charges'));
  expect(screen.getByText(/7\/10 lots traités/)).toBeTruthy();
  await act(async()=>{finishOld({...result,cursor:1});});
  expect(screen.getByText(/7\/10 lots traités/)).toBeTruthy();
});
