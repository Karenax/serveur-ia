import {useMemo,useState} from 'react';
import './message-content.css';

type Options={inlineImages?:Record<string,string>;showRemote?:boolean};
const hasHtml=(text:string)=>/<(?:!doctype|html|head|body|div|p|br|table|tbody|tr|td|span|a|h[1-6]|ul|ol|li|img|font)\b[^>]*>/i.test(text);
const tags=new Set('div p br table tbody thead tfoot tr td th col colgroup caption span a h1 h2 h3 h4 h5 h6 ul ol li dl dt dd strong b em i u s strike sub sup blockquote hr pre code img font center address section article header footer'.split(' '));
const attributes=new Set('style class id title lang dir align valign width height bgcolor color face size border cellpadding cellspacing colspan rowspan nowrap alt href src'.split(' '));
const visualProperties=new Set([
  'background-color','border','border-color','border-style','border-width','border-collapse','border-spacing',
  'border-top','border-right','border-bottom','border-left','border-radius','color','font-family','font-size',
  'font-style','font-weight','height','letter-spacing','line-height','margin','margin-top','margin-right',
  'margin-bottom','margin-left','max-height','max-width','min-width','padding','padding-top','padding-right',
  'padding-bottom','padding-left','text-align','text-decoration','text-indent','text-transform','vertical-align',
  'white-space','width','word-break','word-spacing',
]);
const remoteImage=/^https:\/\//i;
const embeddedImage=/^data:image\/(png|jpeg|gif|webp);base64,/i;
const remoteAttribute=/<img\b[^>]*\bsrc\s*=\s*["']?https:\/\//i;

function cleanDeclaration(raw:string):string {
  const style=document.createElement('span').style;
  style.cssText=raw;
  const background=style.backgroundColor;
  for(let index=style.length-1;index>=0;index--){
    const property=style.item(index);
    const value=style.getPropertyValue(property);
    if(!visualProperties.has(property)||/[<>{}\\@]|url\s*\(/i.test(value))style.removeProperty(property);
  }
  if(background&&!/[<>{}\\@]|url\s*\(/i.test(background))style.backgroundColor=background;
  return style.cssText;
}

function cleanStyleSheet(raw:string):string {
  const simpleRules=raw.replace(/\/\*[\s\S]*?\*\//g,'').matchAll(/([^{}]+)\{([^{}]*)\}/g);
  const blocks:string[]=[];
  for(const [,selector,body] of simpleRules){
    const target=selector.trim();
    if(!target||!/^[a-z0-9._:#* +>~,\s-]+$/i.test(target))continue;
    const declaration=cleanDeclaration(body);
    if(declaration)blocks.push(target+'{'+declaration+'}');
  }
  return blocks.join('\n');
}

function cleanAttributes(node:Element):void {
  for(const attr of Array.from(node.attributes))if(!attributes.has(attr.name))node.removeAttribute(attr.name);
  const declaration=cleanDeclaration(node.getAttribute('style')||'');
  if(declaration)node.setAttribute('style',declaration);
  else node.removeAttribute('style');
}

export function messageDocument(text:string,{inlineImages={},showRemote=false}:Options={}):string|null{
  if(!hasHtml(text))return null;
  // Template content has no browsing context. Images cannot load during sanitization.
  const template=document.createElement('template');
  template.innerHTML=text;
  const parsed=template.content;
  parsed.querySelectorAll('script,iframe,object,embed,form,input,button,link,meta,base,svg,math,video,audio,source').forEach(node=>node.remove());
  const styles=Array.from(parsed.querySelectorAll('style')).map(node=>cleanStyleSheet(node.textContent||'')).join('\n');
  parsed.querySelectorAll('style').forEach(node=>node.remove());
  for(const node of Array.from(parsed.querySelectorAll('*')).reverse()){
    if(!tags.has(node.localName)){node.replaceWith(...Array.from(node.childNodes));continue;}
    cleanAttributes(node);
    if(node.localName==='img'){
      const src=node.getAttribute('src')||'';
      const embedded=/^cid:/i.test(src)?inlineImages[src.slice(4).replace(/^<|>$/g,'')]:undefined;
      node.removeAttribute('src');
      if(embedded&&embeddedImage.test(embedded))node.setAttribute('src',embedded);
      else if(embeddedImage.test(src))node.setAttribute('src',src);
      else if(showRemote&&remoteImage.test(src))node.setAttribute('src',src);
      else {
        const placeholder=document.createElement('span');
        placeholder.className='agent-blocked-image';
        placeholder.textContent=remoteImage.test(src)?'Image distante masquée':'Image indisponible';
        placeholder.setAttribute('role','img');
        placeholder.setAttribute('aria-label',placeholder.textContent);
        node.replaceWith(placeholder);
      }
    }else node.removeAttribute('src');
    if(node.localName==='a'){
      if(!/^(https?:|mailto:|tel:)/i.test(node.getAttribute('href')||''))node.removeAttribute('href');
      node.setAttribute('target','_blank');node.setAttribute('rel','noopener noreferrer');
    }else node.removeAttribute('href');
  }
  const bodyTemplate=document.createElement('template');
  const bodyTag=/<body\b((?:[^>"']|"[^"]*"|'[^']*')*)>/i.exec(text)?.[1]||'';
  bodyTemplate.innerHTML='<div'+bodyTag+'></div>';
  const body=bodyTemplate.content.firstElementChild;
  if(body)cleanAttributes(body);
  const bodyAttrs=Array.from(body?.attributes||[])
    .filter(attr=>attr.name!=='src'&&attr.name!=='href')
    .map(attr=>` ${attr.name}="${attr.value.replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;')}"`).join('');
  const imagePolicy=showRemote?'data: https:':'data:';
  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src ${imagePolicy}; base-uri 'none'; form-action 'none'"><style>html{color-scheme:light}body{margin:8px;background:#fff;color:#111;font:16px/normal Arial,sans-serif;overflow-wrap:break-word}img{max-width:100%}.agent-blocked-image{display:inline-block;padding:8px 12px;margin:4px;border:1px solid #c9d2d9;background:#f4f6f8;color:#465562;font:13px/1.4 Arial,sans-serif;max-width:100%;box-sizing:border-box}pre{white-space:pre-wrap}table{max-width:100%}</style><style>${styles}</style></head><body${bodyAttrs}>${template.innerHTML}</body></html>`;
}

export function MessageContent({text,inlineImages={}}:{text:string;inlineImages?:Record<string,string>}){
  const [remoteFor,setRemoteFor]=useState<string|null>(null);
  const showRemote=remoteFor===text;
  const content=useMemo(()=>messageDocument(text,{inlineImages,showRemote}),[text,inlineImages,showRemote]);
  if(content)return <div className="message-content-original">{remoteAttribute.test(text)&&!showRemote&&<button type="button" className="message-content-images" onClick={()=>setRemoteFor(text)}>Afficher les images distantes</button>}<iframe className="message-content-frame" title="Contenu du message" sandbox="allow-popups" referrerPolicy="no-referrer" srcDoc={content}/></div>;
  const lines=text.replace(/\r\n/g,'\n').split('\n'),quoted=lines.findIndex(line=>/^\s*>/.test(line));
  return <div className="message-content-text"><div>{quoted>0?lines.slice(0,quoted).join('\n').trim():text}</div>{quoted>0&&<details><summary>Afficher l’historique des échanges</summary><div>{lines.slice(quoted).join('\n')}</div></details>}</div>;
}
