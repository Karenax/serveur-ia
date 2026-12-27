import {afterEach,expect,it,vi} from 'vitest';
import {installDesktopCloseGuard} from './desktopClose';
type CloseWindow=Window & {kiaraPrepareClose?:()=>Promise<void>};
afterEach(()=>{document.body.innerHTML='';});
it('prépare la conversation réelle avant de vérifier les éditeurs du Bureau',async()=>{
  const frame=document.createElement('iframe');frame.className='kiara-conversations-frame';document.body.append(frame);
  const calls:string[]=[];
  (frame.contentWindow as CloseWindow).kiaraPrepareClose=async()=>{calls.push('conversation');};
  const guard=()=>{calls.push('bureau');};window.addEventListener('beforeunload',guard);
  const remove=installDesktopCloseGuard(window);
  try{await (window as CloseWindow).kiaraPrepareClose!();expect(calls).toEqual(['conversation','bureau']);}
  finally{remove();window.removeEventListener('beforeunload',guard);}
});
it('refuse si une conversation ne peut être enregistrée ou si un éditeur bloque',async()=>{
  const frame=document.createElement('iframe');frame.className='kiara-conversations-frame';document.body.append(frame);
  const prepare=vi.fn().mockRejectedValue(new Error('Historique bloqué'));
  (frame.contentWindow as CloseWindow).kiaraPrepareClose=prepare;
  const remove=installDesktopCloseGuard(window);
  const veto=(event:Event)=>event.preventDefault();
  try{
    await expect((window as CloseWindow).kiaraPrepareClose!()).rejects.toThrow('Historique bloqué');
    prepare.mockResolvedValue(undefined);window.addEventListener('beforeunload',veto);
    await expect((window as CloseWindow).kiaraPrepareClose!()).rejects.toThrow('Enregistrez les modifications');
  }finally{remove();window.removeEventListener('beforeunload',veto);}
});
it('refuse une iframe Conversations encore indisponible',async()=>{
  const frame=document.createElement('iframe');frame.className='kiara-conversations-frame';document.body.append(frame);
  const remove=installDesktopCloseGuard(window);
  try{await expect((window as CloseWindow).kiaraPrepareClose!()).rejects.toThrow('Impossible de vérifier les conversations');}
  finally{remove();}
});
