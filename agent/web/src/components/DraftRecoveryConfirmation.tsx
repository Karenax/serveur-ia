import {useEffect,useId,useRef,useState} from 'react';
import {createPortal} from 'react-dom';

export function useDraftRecoveryConfirmation(){
  const [message,setMessage]=useState<string|null>(null);
  const pending=useRef<((accepted:boolean)=>void)|null>(null);
  useEffect(()=>()=>{pending.current?.(false);pending.current=null;},[]);

  function ask(message:string){
    if(pending.current)return Promise.resolve(false);
    return new Promise<boolean>(resolve=>{
      pending.current=resolve;
      setMessage(message);
    });
  }
  function decide(accepted:boolean){
    const resolve=pending.current;
    pending.current=null;
    setMessage(null);
    resolve?.(accepted);
  }
  return {ask,dialog:message&&<DraftRecoveryConfirmation key={message} message={message} decide={decide}/>};
}

function DraftRecoveryConfirmation({message,decide}:{message:string;decide:(accepted:boolean)=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const titleId=useId(),messageId=useId();
  useEffect(()=>{
    const previous=document.activeElement instanceof HTMLElement?document.activeElement:null;
    const element=dialog.current;
    element?.showModal?.();
    return()=>{element?.close?.();if(previous?.isConnected)previous.focus();};
  },[]);
  return createPortal(<dialog ref={dialog} className="workspace-command" aria-labelledby={titleId} aria-describedby={messageId}
    onCancel={event=>{event.preventDefault();decide(false);}}>
    <div className="workspace-section-heading"><h2 id={titleId}>Reprendre le brouillon</h2></div>
    <p id={messageId}>{message}</p>
    <div className="workspace-offline-actions">
      <button type="button" className="button secondary" autoFocus onClick={()=>decide(false)}>Annuler</button>
      <button type="button" className="button primary" onClick={()=>decide(true)}>Reprendre</button>
    </div>
  </dialog>,document.querySelector('.workspace-shell')||document.body);
}
