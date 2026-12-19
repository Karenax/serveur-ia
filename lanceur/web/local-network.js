/* Close the previous direct Qwen network access from the console. */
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
    button.hidden=!value.can_disable&&!busy;
    button.disabled=busy||!value.can_disable;
    button.textContent=busy?'Coupure en cours…':'Couper l’accès direct';
    button.className='button stop';
  }
  async function refresh(){
    if(reading)return;reading=true;
    try{render(await request('/api/local-network'));}
    catch(error){
      render({message:'État de l’accès direct indisponible. Nouvelle tentative automatique.',error:error.message});
    }finally{reading=false;}
  }
  button.onclick=async()=>{
    if(posting||!current?.can_disable||current.pending)return;
    posting=true;render(current);
    try{const result=await request('/api/local-network',{enabled:false});toast(result.message);}
    catch(error){actionFailure(error,'Impossible de couper l’accès direct. Réessayez.');}
    finally{posting=false;await refresh();}
  };
  refresh();setInterval(refresh,3000);
})();
