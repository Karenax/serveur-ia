type CloseWindow = Window & {kiaraPrepareClose?: () => Promise<void>};

// The conversations iframe owns its in-memory drafts and must save them itself.
export function installDesktopCloseGuard(host: Window): () => void {
  const target=host as CloseWindow;
  const previous=target.kiaraPrepareClose;
  const prepare=async()=>{
    const frames=host.document.querySelectorAll<HTMLIFrameElement>('iframe.kiara-conversations-frame');
    for(const frame of frames){
      const child=frame.contentWindow as CloseWindow|null;
      if(!child || typeof child.kiaraPrepareClose!=='function')
        throw new Error('Impossible de vérifier les conversations ouvertes. Réessayez.');
      await child.kiaraPrepareClose();
    }
    if(!host.dispatchEvent(new Event('beforeunload',{cancelable:true})))
      throw new Error('Enregistrez les modifications en cours avant de continuer.');
  };
  target.kiaraPrepareClose=prepare;
  return ()=>{
    if(target.kiaraPrepareClose===prepare){
      if(previous)target.kiaraPrepareClose=previous;
      else delete target.kiaraPrepareClose;
    }
  };
}
