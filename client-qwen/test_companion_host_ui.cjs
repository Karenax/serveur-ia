/* Targeted checks for the small companion host embedded by the Bureau:
   authenticated portal prefix on every request, no native bridge, real
   collapsed/open sizes and a genuine reduction of the host to the icon. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {chromium, options} = require('./browser_test_support.cjs');

const css = fs.readFileSync(path.join(__dirname, 'project-reply.css'), 'utf8');
const companion = fs.readFileSync(path.join(__dirname, 'project-companion.js'), 'utf8');
const python = fs.readFileSync(
  path.join(__dirname, '..', 'shared', 'kiara_shared', 'companion_host.py'), 'utf8');
const helper = /HELPER = r"""([\s\S]*?)"""/.exec(python)[1];

// Le style d'hôte est lu dans companion_host.py : largeur de panneau fixe,
// bordure comprise, pour que la mesure reste indépendante du cadre courant.
const hostCss = /<style nonce="\{nonce\}">\n([\s\S]*?)<\/style>\n<style nonce/.exec(python)[1]
  .replace(/\{\{/g, '{').replace(/\}\}/g, '}');
assert(hostCss.includes('box-sizing:border-box'), 'hôte en border-box');
assert(!hostCss.includes('100vw'), 'largeur du panneau fixe, indépendante du cadre');

const host = `<!doctype html><html lang="fr"><head><meta charset="utf-8">
<style>html,body{margin:0;height:100%;background:transparent}${hostCss}${css}</style>
</head><body data-kiara-companion-host="true">
<script>
window.__urls = [];
window.fetch = async input => {
  const url = String(input);
  window.__urls.push(url);
  if (url.endsWith('/project-catalogue')) {
    return new Response('[]', {status:200, headers:{'Content-Type':'application/json'}});
  }
  return new Response(JSON.stringify({items:[{
    project_id:'p1', project_title:'Projet Alpha', level:'balanced', unread:1,
    solicitation:{id:'b1', level:'balanced', read_at:null,
      questions:[{key:'q1', revision:1, active:true,
        question:'Quelle est la prochaine étape ?', why:'', input:'text'}],
      alerts:[]}
  }], unread:1}), {status:200, headers:{'Content-Type':'application/json'}});
};
</script>
<script>const config={storage:'account-a',key:'',platform:'web',web_prefix:'/kiara'};
const platformCapabilities=Object.freeze({platform:'web'});</script>
<script>${helper}</script>
<script>${companion}</script>
</body></html>`;

const parent = `<!doctype html><html lang="fr"><head><meta charset="utf-8">
<style>html,body{margin:0;height:100%}iframe{position:fixed;right:0;bottom:0;border:0;width:0;height:0}</style>
</head><body><main>Bureau</main>
<iframe id="companion" src="/host" title="Suivi des projets"></iframe>
<script>
window.__messages = [];
const frame = document.getElementById('companion');
window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
  if (event.data?.type !== 'kiara:companion-bounds') return;
  window.__messages.push(event.data);
  // Same contract as WorkspaceShell: the parent bounds to its real window.
  frame.style.width = Math.min(Math.max(Math.round(event.data.width), 48), 520) + 'px';
  frame.style.height = Math.min(Math.max(Math.round(event.data.height), 48), window.innerHeight) + 'px';
});
</script></body></html>`;

async function waitForHostFrame(view) {
  for (let attempt = 0; attempt < 200; attempt += 1) {
    const frame = view.frames().find(candidate => candidate.url().endsWith('/host'));
    if (frame) return frame;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  throw new Error('Hôte du compagnon non chargé.');
}

async function withPage(browser, work) {
  const server = http.createServer((request, response) => {
    response.writeHead(200, {'Content-Type':'text/html; charset=utf-8'});
    response.end(request.url.startsWith('/host') ? host : parent);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const context = await browser.newContext({viewport:{width:1280, height:720}});
  const view = await context.newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  try {
    await view.goto(origin + '/');
    const frame = await waitForHostFrame(view);
    await work(view, frame);
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
    await new Promise(resolve => server.close(resolve));
  }
}

(async () => {
  const browser = await chromium.launch(options);
  try {
    await withPage(browser, async (view, frame) => {
      await frame.waitForFunction(() => window.__urls.some(
        url => url.startsWith('/kiara/api/v1/autonomy/solicitations')));
      assert.deepEqual(await frame.evaluate(() => window.__urls.filter(
        url => !url.startsWith('/kiara/'))), [],
      'toutes les requêtes du portail gardent le préfixe authentifié');
      assert.equal(await frame.evaluate(() => typeof window.kiaraCompanionNotify), 'undefined',
        'aucun pont natif de notification');
      assert.equal(await frame.evaluate(() => typeof window.kiaraCompanion), 'undefined',
        'aucune API de fenêtre native');

      await view.waitForFunction(() => window.__messages.some(message => message.state === 'collapsed'));
      const collapsed = await view.evaluate(() => ({
        width: document.getElementById('companion').getBoundingClientRect().width,
        height: document.getElementById('companion').getBoundingClientRect().height}));
      assert(collapsed.height < 300 && collapsed.width < 260,
        `vue repliée compacte (${collapsed.width}x${collapsed.height})`);

      await frame.locator('.pc-launcher').click();
      await view.waitForFunction(() => window.__messages.some(
        message => message.state === 'open' && message.open === true));
      const opened = await view.evaluate(() => document.getElementById('companion').getBoundingClientRect().height);
      assert(opened > 190, `panneau ouvert réel (${opened}px)`);
      const panel = await frame.evaluate(() => {
        const node = document.querySelector('.pc-panel');
        const rect = node.getBoundingClientRect();
        return {hidden:node.hidden, top:rect.top, bottom:rect.bottom,
                height:rect.height, viewport:window.innerHeight};
      });
      assert(!panel.hidden && panel.height > 150,
        `contenu du chat visible (${panel.height}px)`);
      assert(panel.top >= -1 && panel.bottom <= panel.viewport + 1,
        `panneau entier dans l'hôte (${panel.top}/${panel.bottom}/${panel.viewport})`);

      await frame.locator('.pc-head').focus();
      await frame.locator('.pc-head').press('Enter');
      await frame.waitForFunction(() => document.querySelector('.pc-panel').classList.contains('is-expanded'));
      const expanded = await frame.evaluate(() => {
        const rect = document.querySelector('.pc-panel').getBoundingClientRect();
        return {height:rect.height, bottom:rect.bottom, viewport:window.innerHeight};
      });
      assert(expanded.height >= panel.height - 1 && expanded.height > 190,
        `panneau déplié stable (${panel.height}px → ${expanded.height}px)`);
      assert(expanded.bottom <= expanded.viewport + 1,
        `panneau déplié contenu par l'hôte (${expanded.bottom}/${expanded.viewport})`);

      // Réduction réelle de l'hôte : l'icône devient seule visible et le
      // Bureau ajuste l'iframe à sa taille, sans fenêtre native.
      await frame.locator('.pc-minimize').click();
      await frame.waitForFunction(() => document.querySelector('.pc-panel').hidden &&
        !document.querySelector('.pc-mini-icon').hidden);
      await view.waitForFunction(() => {
        const box = document.getElementById('companion').getBoundingClientRect();
        return box.width <= 90 && box.height <= 90;
      }, null, {timeout:3000});
      const reduced = await view.evaluate(() => {
        const box = document.getElementById('companion').getBoundingClientRect();
        return {width:Math.round(box.width), height:Math.round(box.height)};
      });
      assert(reduced.width <= 90 && reduced.height <= 90,
        `hôte réduit à l'icône (${reduced.width}x${reduced.height})`);

      // La réouverture rend le panneau et son hôte réels.
      await frame.locator('.pc-mini-icon').click();
      await view.waitForFunction(() => {
        const box = document.getElementById('companion').getBoundingClientRect();
        return box.height > 190;
      }, null, {timeout:3000});
      assert.equal(await frame.evaluate(() => document.querySelector('.pc-panel').hidden), false);
    });
  } finally {
    await browser.close();
  }
  console.log('companion host UI checks passed');
})().catch(error => { console.error(error); process.exit(1); });
