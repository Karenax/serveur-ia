'use strict';
const fredMarkdown = markdownit({html:false, linkify:false, breaks:false, typographer:false});
// Only explicit HTTPS links are clickable. Images never trigger remote requests.
fredMarkdown.validateLink = url => /^https:\/\//i.test(url);
fredMarkdown.renderer.rules.image = (tokens, index) => fredMarkdown.utils.escapeHtml('[Image : '+(tokens[index].content||'image')+']');
const fredLink = fredMarkdown.renderer.rules.link_open || ((tokens,index,options,env,self)=>self.renderToken(tokens,index,options));
fredMarkdown.renderer.rules.link_open = (tokens,index,options,env,self) => {
  tokens[index].attrSet('target','_blank');
  tokens[index].attrSet('rel','noopener noreferrer');
  return fredLink(tokens,index,options,env,self);
};
fredMarkdown.renderer.rules.table_open=()=>'<div class="markdown-table"><table>\n';
fredMarkdown.renderer.rules.table_close=()=>'</table></div>\n';
const markdownFrames=new WeakMap();
const kiaraDiagramCache=new Map();
function kiaraPlainAnswer(text){
  return text.replace(/\n{0,2}~~~kiara-diagram\n[a-f0-9]{32}\n~~~(?=\n|$)/g,'');
}
function kiaraDiagramFigure(id){
  const figure=document.createElement('figure');
  figure.className='answer-diagram';
  const notice=document.createElement('p');
  notice.setAttribute('role','status');
  notice.textContent='Chargement du schéma…';
  figure.append(notice);
  const load=async()=>{
    try{
      if(!window.kiaraReadDiagram)throw new Error('Schéma indisponible.');
      if(!kiaraDiagramCache.has(id)){
        if(kiaraDiagramCache.size>=24)kiaraDiagramCache.delete(kiaraDiagramCache.keys().next().value);
        const pending=window.kiaraReadDiagram(id);
        kiaraDiagramCache.set(id,pending);
        pending.catch(()=>{if(kiaraDiagramCache.get(id)===pending)kiaraDiagramCache.delete(id);});
      }
      const diagram=await kiaraDiagramCache.get(id);
      if(!figure.isConnected)return;
      const title=document.createElement('figcaption');
      title.textContent=diagram.title;
      const image=document.createElement('img');
      image.alt=diagram.alt;
      image.addEventListener('error',()=>{notice.textContent='Le schéma est indisponible.';figure.replaceChildren(notice);});
      image.src='data:image/svg+xml;base64,'+diagram.svg;
      figure.replaceChildren(title,image);
    }catch(error){
      notice.textContent=error.status===404?'Ce schéma est indisponible.':'Le schéma n’a pas pu être chargé.';
      if(error.status!==404){
        const retry=document.createElement('button');
        retry.className='secondary';
        retry.type='button';
        retry.textContent='Réessayer';
        retry.onclick=()=>{notice.textContent='Chargement du schéma…';figure.replaceChildren(notice);void load();};
        figure.append(retry);
      }
    }
  };
  void load();
  return figure;
}
function queueMarkdown(element,text){
  let frame=markdownFrames.get(element);
  if(frame){frame.text=text;return;}
  frame={text};markdownFrames.set(element,frame);
  setTimeout(()=>{markdownFrames.delete(element);if(element.isConnected)renderMarkdown(element,frame.text);},100);
}
function renderMarkdown(element, text) {
  // HTML is disabled in the parser, code and raw tags are escaped, URLs are validated.
  element.innerHTML=fredMarkdown.render(text||'');
  element.classList.add('markdown');
  for (const pre of element.querySelectorAll('pre')) {
    const code=pre.querySelector('code');
    const diagramId=code?.classList.contains('language-kiara-diagram')&&code.textContent.trim();
    if(diagramId&&/^[a-f0-9]{32}$/.test(diagramId)){
      pre.replaceWith(kiaraDiagramFigure(diagramId));
      continue;
    }
    const toolbar=document.createElement('div');
    toolbar.className='code-toolbar';
    const language=document.createElement('span');
    language.textContent=[...code.classList].find(c=>c.startsWith('language-'))?.slice(9)||'Code';
    const copy=document.createElement('button');copy.type='button';copy.textContent='Copier';
    copy.setAttribute('aria-label','Copier le bloc de code');
    copy.onclick=async()=>{try{await copyText(code.textContent);copy.textContent='Copié';setTimeout(()=>copy.textContent='Copier',1500);}catch{copy.textContent='Sélectionnez le code';}};
    toolbar.append(language,copy);pre.prepend(toolbar);
  }
}
