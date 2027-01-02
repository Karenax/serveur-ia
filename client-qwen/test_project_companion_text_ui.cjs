/* Vérifie que les textes du projet s'affichent en entier : la question, le
   motif, l'impact, l'alerte et le message de clarification dépassent largement
   les anciennes limites d'affichage et doivent rester complets. Un champ vide
   garde un libellé de repli accessible, sans troncature. Données synthétiques,
   aucun réseau, aucune fenêtre native. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {chromium, options} = require('./browser_test_support.cjs');

const css = fs.readFileSync(path.join(__dirname, 'project-reply.css'), 'utf8');
const companion = fs.readFileSync(path.join(__dirname, 'project-companion.js'), 'utf8');

const page = `<!doctype html><html lang="fr"><head><meta charset="utf-8">
<style>${css}</style></head><body>
<div class="app"><aside class="sidebar">Navigation</aside><main class="workspace">Bureau</main></div>
<script>
const platformCapabilities = Object.freeze({platform:'windows'});
const config = Object.freeze({storage:'account-text-complet', platform:'windows', key:'synthetic'});
window.__clock = Date.now();
Date.now = () => window.__clock;
const long = (label, count) => label + ' : ' + Array.from({length:count},
  (_, index) => label + '·' + (index + 1)).join(' ');
window.__text = {
  question: long('Étape suivante du jalon', 60),
  why: long('Motif du contrôle qualité', 40),
  impact: long('Impact sur la livraison', 40),
  alert: long('Alerte planning fournisseur', 40),
  message: long('Précision attendue sur la date', 40)
};
window.__replyMode = {};
window.__items = [{
  project_id:'p1', brain_project_id:'brain-a', project_title:'Projet Alpha', level:'balanced',
  at:'2026-12-18T10:00:00Z', unread:2, batches:1,
  solicitation:{id:'b-long', at:'2026-12-18T10:00:00Z', level:'balanced', read_at:null,
    questions:[
      {key:'q1', revision:1, active:true, question:window.__text.question, why:window.__text.why,
        impact:window.__text.impact, input:'text'},
      {key:'q2', revision:1, active:true, question:'', why:'', impact:'', input:'text'}
    ],
    alerts:[{active:true, why:window.__text.alert}, {active:true, why:''}]}
}];
window.__catalogue = [{id:'p1', brain_project_id:'brain-a'}];
window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : input.url;
  const body = init.body ? JSON.parse(init.body) : {};
  if (url.startsWith('/api/v1/autonomy/solicitations')) {
    return new Response(JSON.stringify({items:window.__items, unread:2, partial:false,
      truncated:false, can_control:true}), {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url === '/api/v1/project-catalogue') {
    return new Response(JSON.stringify(window.__catalogue), {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url.endsWith('/read')) {
    return new Response('{"read_at":"2026-12-18T12:00:00Z"}', {status:200});
  }
  if (/^\\/api\\/v1\\/projects\\/[^/]+\\/autonomy\\/dialog\\/solicitations/.test(url)) {
    return new Response(JSON.stringify({enabled:true, items:[window.__items[0].solicitation]}),
      {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url.endsWith('/dialog/reply')) {
    const asked = (body.questions || [])[0] || {};
    const mode = window.__replyMode || {};
    return new Response(JSON.stringify(mode.body !== undefined ? mode.body
      : {project_id:body.project_id, items:[{key:asked.key, revision:Number(asked.revision)+1,
        value:{id:'audit-phase-unknown', status:'resolved'}}]}),
    {status:200, headers:{'Content-Type':'application/json'}});
  }
  return new Response('{}', {status:200, headers:{'Content-Type':'application/json'}});
};
</script>
<script>${companion}</script>
</body></html>`;

(async () => {
  const server = http.createServer((request, response) => {
    response.writeHead(200, {'Content-Type':'text/html; charset=utf-8'});
    response.end(page);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch(options);
  const context = await browser.newContext({viewport:{width:1280, height:720}});
  const view = await context.newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  try {
    await view.goto(origin + '/chat');
    const text = name => view.evaluate(key => window.__text[key], name);

    // La notice interne reprend la question entière, sans coupure.
    await view.waitForFunction(() => document.querySelector('.pc-toast span')?.textContent.length > 240);
    assert.equal(await view.locator('.pc-toast span').textContent(), await text('question'));

    await view.locator('.pc-launcher').click();
    await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden);
    // La notice est retirée dès l'ouverture : sa minuterie de 12 s est annulée
    // et elle ne recouvre jamais le champ de réponse, même avec un texte long.
    assert.equal(await view.locator('.pc-toast').isHidden(), true);
    assert.equal(await view.locator('.pc-toast').evaluate(node => node.hidden), true);
    const q1 = view.locator('.pc-question[data-key="q1"]');
    await q1.waitFor();

    // Question, motif et impact : contenu complet dans le panneau.
    assert.equal(await q1.locator('.pc-question-text').textContent(), await text('question'));
    assert.equal(await q1.locator('.pc-question-pick').getAttribute('aria-label'), await text('question'));
    assert.equal(await q1.locator('.pc-impact').textContent(), await text('impact'));
    assert.equal(await view.locator('.pc-reply-context strong').textContent(), await text('question'));

    // Alertes : texte complet ; une alerte vide garde un repli accessible.
    const alerts = view.locator('.pc-alert p');
    assert.equal(await alerts.nth(0).textContent(), await text('alert'));
    assert.equal(await alerts.nth(1).textContent(), 'Un point demande votre attention.');

    // Question sans texte : libellé de repli accessible, sans troncature.
    assert.equal(await view.locator('.pc-question[data-key="q2"] .pc-question-text').textContent(),
      'Information à préciser');
    assert.equal(await view.locator('.pc-question[data-key="q2"] .pc-question-pick')
      .getAttribute('aria-label'), 'Information à préciser');

    // Message de clarification : affiché en entier au-delà de 320 caractères.
    await view.evaluate(() => {
      window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:1, clarification:{message:window.__text.message}}]}};
    });
    await view.locator('#pc-answer-q1').fill('24 h sur le jalon');
    await q1.locator('.pc-send').click();
    await view.waitForFunction(() => document.querySelector('.pc-note')?.textContent.length > 320);
    assert.equal(await q1.locator('.pc-note').textContent(), await text('message'));

    assert.deepEqual(errors, []);
  } finally {
    await context.close();
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
  console.log('Textes du projet affichés en entier.');
})().catch(error => { console.error(error); process.exit(1); });
