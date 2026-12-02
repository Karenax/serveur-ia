/* Diagnose and retire the legacy LAN relay independently of model settings. */
(()=>{'use strict';
  let current=null,posting=false,reading=false;
  const button=$('qwen-lan-toggle'),card=$('qwen-lan-card');
  function render(value){
    current=value;
    const busy=posting||value.pending;
    card.setAttribute('aria-busy',String(busy));
    $('qwen-lan-status').textContent=value.message;
    $('qwen-lan-error').textContent=value.error||'';
    $('qwen-lan-error').hidden=!value.error;
    button.textContent=busy?'Modification en cours…':'Couper l’ancien accès local';
    button.hidden=!value.can_disable&&!busy;
    button.disabled=busy||!value.can_disable;
  }
  async function refresh(){
    if(reading)return;reading=true;
    try{render(await request('/api/local-network'));}
    catch(error){
      current=null;button.disabled=true;button.hidden=true;
      $('qwen-lan-status').textContent='Impossible de lire l’accès local. Nouvelle tentative automatique.';
      $('qwen-lan-error').textContent=error.message;$('qwen-lan-error').hidden=false;
      card.setAttribute('aria-busy','false');
    }finally{reading=false;}
  }
  button.onclick=async()=>{
    if(posting||!current?.can_disable||current.pending)return;
    posting=true;render(current);
    try{const result=await request('/api/local-network',{enabled:false});toast(result.message);}
    catch(error){actionFailure(error,'Impossible de modifier l’accès depuis le réseau local. Réessayez.');}
    finally{posting=false;await refresh();}
  };
  refresh();setInterval(refresh,3000);
})();
