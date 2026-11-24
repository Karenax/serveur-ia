/* Harnais visuel avant/apres : sert chat.html avec le CSS choisi, capture 1080p clair + sombre. */
'use strict';
const fs=require('fs'),path=require('path'),http=require('http');
const {chromium}=require('D:/Serveur IA/client-qwen/node_modules/playwright');
const qwen='D:/Serveur IA/client-qwen';
const cssFile=process.argv[2]; const outDir=process.argv[3];
const html=fs.readFileSync(path.join(qwen,'chat.html'),'utf8')
  .replace('__UI_CSS__',fs.readFileSync(cssFile,'utf8'))
  .replace('__CONFIG__','{}').replaceAll('__NONCE__','x');
fs.mkdirSync(outDir,{recursive:true});
const server=http.createServer((req,res)=>{res.setHeader('Content-Type','text/html; charset=utf-8');res.end(html);});
(async()=>{
  await new Promise(r=>server.listen(8736,'127.0.0.1',r));
  const browser=await chromium.launch({headless:true,channel:'chrome'});
  const page=await browser.newPage({viewport:{width:1920,height:1080}});
  await page.goto('http://127.0.0.1:8736/');
  await page.waitForTimeout(1200);
  await page.screenshot({path:path.join(outDir,'harnais-clair-1080p.png')});
  await page.evaluate(()=>document.documentElement.dataset.theme='dark');
  await page.waitForTimeout(400);
  await page.screenshot({path:path.join(outDir,'harnais-sombre-1080p.png')});
  await browser.close(); server.close();
  console.log('harnais ok:',outDir);
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
