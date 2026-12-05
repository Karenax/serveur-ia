'use strict';
const fs=require('node:fs/promises');
const path=require('node:path');

async function main(){
  const [executablePath, modules]=process.argv.slice(2);
  const {chromium}=require(path.join(modules,'playwright'));
  const mermaid=path.join(modules,'mermaid','dist','mermaid.min.js');
  const chunks=[];
  for await(const chunk of process.stdin)chunks.push(chunk);
  const {source,temp}=JSON.parse(Buffer.concat(chunks).toString('utf8'));
  const tempRoot=await fs.realpath(temp);
  const profile=await fs.realpath(await fs.mkdtemp(path.join(tempRoot,'mermaid-')));
  if(path.dirname(profile)!==tempRoot)throw new Error('Dossier Chromium inattendu.');
  let context;
  try{
    context=await chromium.launchPersistentContext(profile,{
      executablePath,headless:true,chromiumSandbox:true,offline:true,timeout:10000,
      args:['--disable-gpu','--disable-background-networking'],
      env:{...process.env,TEMP:temp,TMP:temp,TMPDIR:temp}
    });
    await context.route('**/*',route=>route.abort());
    const page=context.pages()[0];
    await page.addScriptTag({path:mermaid});
    const svg=await page.evaluate(async graph=>{
      window.mermaid.initialize({startOnLoad:false,securityLevel:'strict',htmlLabels:false,
        fontFamily:'Segoe UI, sans-serif',flowchart:{useMaxWidth:false}});
      const image=(await window.mermaid.render('kiara-svg',graph)).svg;
      const doc=new DOMParser().parseFromString(image,'image/svg+xml');
      if(doc.documentElement.localName!=='svg'||doc.querySelector('script,foreignObject,image,a,iframe,object,embed'))
        throw new Error('Unsupported SVG content');
      for(const node of doc.querySelectorAll('*')){
        for(const attribute of node.attributes){
          if(/^on/i.test(attribute.name)||attribute.localName==='href'&&!attribute.value.startsWith('#'))
            throw new Error('Unsupported SVG attribute');
        }
      }
      return new XMLSerializer().serializeToString(doc.documentElement);
    },source);
    process.stdout.write(svg);
  }finally{
    await context?.close();
    await fs.rm(profile,{recursive:true,force:true,maxRetries:3});
  }
}
main().catch(error=>{console.error(error.message);process.exitCode=1;});
