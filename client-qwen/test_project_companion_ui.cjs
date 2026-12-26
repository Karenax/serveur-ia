/* Targeted checks for the embedded project companion: immediate removal of a
   resolved question with coherent counters, duplicate and stale GET handling,
   slow reply and clarification, input-error retry, internal notice, compact
   icon reduction and geometry. No native window, no browser or OS notice. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const {chromium, options} = require('./browser_test_support.cjs');

const css = fs.readFileSync(path.join(__dirname, 'project-reply.css'), 'utf8');
const companion = fs.readFileSync(path.join(__dirname, 'project-companion.js'), 'utf8');

const page = (storage, empty) => `<!doctype html><html lang="fr"><head><meta charset="utf-8">
<style>${css}</style></head><body>
<div class="app"><aside class="sidebar">Navigation</aside><main class="workspace">Bureau</main></div>
<script>
const platformCapabilities = Object.freeze({platform:'windows'});
const config = Object.freeze({storage:${JSON.stringify(storage)}, platform:'windows', key:'synthetic'});
window.__clock = Date.now();
Date.now = () => window.__clock;
window.__chatPayloads = [];
window.__reads = [];
window.__replyCalls = 0;
window.__replyMode = {};
window.__canControl = true;
window.__personal = {currentId:'personal-thread', draft:'Mon brouillon', saves:0};
window.__items = [];
window.__batch = () => ({
  id:'b1', at:'2026-12-18T10:00:00Z', level:'balanced', read_at:null,
  questions:[
    {key:'q1', revision:1, active:true, question:'Quelle est la prochaine étape ?', why:'Le jalon est proche.', input:'text'},
    {key:'q2', revision:1, active:true, question:'Qui valide le budget ?', why:'', input:'text'}
  ], alerts:[]
});
window.__items = [{
  project_id:'p1', brain_project_id:'brain-a', project_title:'Projet Alpha', level:'balanced',
  at:'2026-12-18T10:00:00Z', unread:2, batches:1, solicitation:window.__batch()
}];
${empty ? 'window.__items = [];' : ''}
window.__catalogue = [{id:'p1', brain_project_id:'brain-a'}];
const sse = answer => {
  const body = [
    'data: ' + JSON.stringify({choices:[{index:0, delta:{content:answer}}]}), '',
    'data: ' + JSON.stringify({choices:[{index:0, delta:{}, finish_reason:'stop'}]}), '',
    'data: [DONE]', '', ''
  ].join('\\n');
  return new Response(body, {status:200, headers:{'Content-Type':'text/event-stream'}});
};
window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : input.url;
  const body = init.body ? JSON.parse(init.body) : {};
  if (url.startsWith('/api/v1/autonomy/solicitations')) {
    const unread = window.__items.reduce((sum, item) => sum + Number(item.unread || 0), 0);
    return new Response(JSON.stringify({items:window.__items, unread, partial:false,
      truncated:false, can_control:window.__canControl}), {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url === '/api/v1/project-catalogue') {
    return new Response(JSON.stringify(window.__catalogue), {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url.endsWith('/read')) {
    const parts = /^\\/api\\/v1\\/projects\\/([^/]+)\\/autonomy\\/dialog\\/solicitations\\/([^/]+)\\/read$/.exec(url);
    if (parts) window.__reads.push([decodeURIComponent(parts[1]), decodeURIComponent(parts[2])]);
    return new Response('{"read_at":"2026-12-18T12:00:00Z"}', {status:200});
  }
  const project = /^\\/api\\/v1\\/projects\\/([^/]+)\\/autonomy\\/dialog\\/solicitations/.exec(url);
  if (project) {
    const id = decodeURIComponent(project[1]);
    return new Response(JSON.stringify(id === 'p1' ? {enabled:true, items:[window.__batch()]}
      : {enabled:true, items:[]}), {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url.endsWith('/dialog/reply')) {
    window.__replyCalls += 1;
    const mode = window.__replyMode || {};
    if (mode.hold) await new Promise(resolve => { window.__releaseReply = resolve; });
    if (mode.status && mode.status !== 200) {
      return new Response(JSON.stringify({detail:'La question a changé.'}), {status:mode.status,
        headers:{'Content-Type':'application/json'}});
    }
    const asked = (body.questions || [])[0] || {};
    if (mode.raw !== undefined) {
      return new Response(mode.raw, {status:200, headers:{'Content-Type':'application/json'}});
    }
    return new Response(JSON.stringify(mode.body !== undefined ? mode.body
      : {project_id:body.project_id, items:[{key:asked.key, revision:Number(asked.revision)+1,
        value:{id:'audit-phase-unknown', status:'resolved'}}]}),
    {status:200, headers:{'Content-Type':'application/json'}});
  }
  if (url === '/v1/chat/completions') {
    window.__chatPayloads.push(body);
    return sse('Réponse du projet.');
  }
  return new Response('{}', {status:200, headers:{'Content-Type':'application/json'}});
};
</script>
<script>${companion}</script>
</body></html>`;

async function withPage(browser, storage, work, empty = false) {
  const server = http.createServer((request, response) => {
    response.writeHead(200, {'Content-Type':'text/html; charset=utf-8'});
    response.end(page(storage, empty));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const context = await browser.newContext({viewport:{width:1280, height:720}});
  const view = await context.newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  try {
    await view.goto(origin + '/chat');
    await work(view, origin);
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
    await new Promise(resolve => server.close(resolve));
  }
}

const openPanel = async view => {
  await view.locator('.pc-launcher').click();
  await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden);
};

// Une seule zone de saisie est visible : sélectionner une question remplace
// le composeur actif sans créer un second champ.
const pickQuestion = async (view, key) => {
  await view.locator(`.pc-question[data-key="${key}"] .pc-question-pick`).click();
};

// Le repli unique mène à l'icône ; le dépliage reste au clavier depuis
// l'en-tête, sans commande concurrente.
const expandPanel = async view => {
  await view.locator('.pc-head').focus();
  await view.keyboard.press('Enter');
  await view.waitForFunction(() => document.querySelector('.pc-panel').classList.contains('is-expanded'));
};

const collapsePanel = async view => {
  await view.locator('.pc-head').focus();
  await view.keyboard.press('ArrowDown');
  await view.waitForFunction(() => !document.querySelector('.pc-panel').classList.contains('is-expanded'));
};

(async () => {
  const browser = await chromium.launch(options);
  try {
    // Deux questions : la réponse validée disparaît immédiatement, l'autre
    // reste, le compteur suit, et un GET périmé ne la fait pas revenir.
    await withPage(browser, 'account-immediate', async view => {
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '2');
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      assert.equal(await view.locator('.pc-question').count(), 2);
      // Le contexte métier reste replié par défaut et s'ouvre sur demande.
      assert.equal(await view.locator('.pc-question .pc-impact').first().isVisible(), false,
        'aucun paragraphe « pourquoi » par défaut');
      await view.locator('.pc-question').first().locator('summary').click();
      assert.equal(await view.locator('.pc-question .pc-impact').first().isVisible(), true,
        'contexte accessible sur demande');
      await view.locator('#pc-answer-q1').fill('24 h sur le jalon');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.match(await view.locator('.pc-question-text').textContent(), /Qui valide le budget/);
      assert.equal(await view.locator('.pc-receipt').count(), 0, 'aucun reçu dans la liste des questions');
      assert.equal(await view.locator('.pc-answer-text').count(), 0);
      assert.match(await view.locator('.pc-status').textContent(), /Réponse enregistrée/);
      assert.equal(await view.locator('.pc-badge').textContent(), '1', 'compteur cohérent');

      // GET encore périmé : la question résolue reste masquée et non comptée.
      await view.evaluate(() => window.dispatchEvent(new Event('online')));
      await view.waitForTimeout(300);
      assert.equal(await view.locator('#pc-answer-q1').count(), 0, 'aucune remontée après un GET périmé');
      assert.equal(await view.locator('.pc-badge').textContent(), '1');

      // Même après rechargement, la clé résolue reste retirée.
      await view.reload();
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '1');
      assert.equal(await view.locator('#pc-answer-q1').count(), 0);
      assert.equal(await view.locator('#pc-answer-q2').count(), 1);
    });

    // Réseau lent : la question n'est retirée qu'après la validation serveur.
    await withPage(browser, 'account-slow', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.evaluate(() => { window.__replyMode = {hold:true}; });
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => document.querySelector('.pc-question .pc-send')?.textContent === 'Envoi…');
      assert.equal(await view.locator('#pc-answer-q1').count(), 1, 'la question reste pendant l’envoi');
      await view.evaluate(() => window.__releaseReply());
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.evaluate(() => window.__replyCalls), 1);
    });

    // Annulation : referme le composeur sans perdre le brouillon ni la
    // question ; la sélection manuelle le rouvre, seul.
    await withPage(browser, 'account-cancel', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.getByRole('button', {name:'Annuler'}).click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('.pc-question').count(), 2);
      assert.equal(await view.locator('.pc-question.is-selected').count(), 0);
      await pickQuestion(view, 'q1');
      assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h');
      assert.equal(await view.locator('.pc-answer-input:visible').count(), 1);
    });

    // Clarification : la question et le brouillon restent, puis la réponse
    // complétée retire la question.
    await withPage(browser, 'account-clarification', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:1, clarification:{message:'Précisez la date du jalon.'}}]}}; });
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => /Précisez la date du jalon/.test(document.querySelector('.pc-question .pc-note')?.textContent || ''));
      assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h', 'le brouillon est conservé');
      assert.equal(await view.locator('.pc-receipt').count(), 0);
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:2, value:{id:'audit-phase-unknown', status:'resolved'}}]}}; });
      await view.locator('#pc-answer-q1').fill('24 h, le 22 décembre');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('#pc-answer-q2').count(), 1);
    });

    // Conflit : la saisie reste, l'erreur est visible, aucun retrait ; le
    // renvoi réussi retire ensuite la question.
    await withPage(browser, 'account-error', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.evaluate(() => { window.__replyMode = {status:409}; });
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => /La question a changé/.test(document.querySelector('.pc-error')?.textContent || ''));
      assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h');
      assert.equal(await view.locator('#pc-answer-q1').count(), 1, 'conflit : rien n’est retiré');
      assert.equal(await view.evaluate(() => window.__replyCalls), 1);
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:2, value:{id:'audit-phase-unknown', status:'resolved'}}]}}; });
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
    });

    // Report, attente et réponse incertaine : la sollicitation est retirée dès
    // l'enregistrement, le suivi métier reste actif, et une vraie relance avec
    // une révision supérieure revient dans la liste.
    await withPage(browser, 'account-open-status', async view => {
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '2');
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.locator('#pc-answer-q1').fill('Reprendre après la réunion');
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:2, value:{status:'deferred'}}]}}; });
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('.pc-badge').textContent(), '1');
      assert.match(await view.locator('.pc-status').textContent(), /reste suivi dans le projet/);
      await view.evaluate(() => window.dispatchEvent(new Event('online')));
      await view.waitForTimeout(300);
      assert.equal(await view.locator('#pc-answer-q1').count(), 0, 'GET périmé : rien ne remonte');
      assert.equal(await view.locator('.pc-badge').textContent(), '1');

      // Réponse incertaine : même retrait immédiat.
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q2', revision:2, value:{status:'unconfirmed'}}]}}; });
      await view.locator('#pc-answer-q2').fill('Peut-être');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q2'));
      assert.equal(await view.locator('.pc-badge').isHidden(), true);

      // Vraie relance : révision supérieure, la question redevient à traiter.
      await view.evaluate(() => {
        window.__items[0].solicitation = {...window.__batch(), id:'b5',
          questions:[{key:'q1', revision:3, active:true, question:'Quelle est la prochaine étape ?', why:'', input:'text'}]};
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForFunction(() => document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('.pc-badge').textContent(), '1');
    });

    // Contrat du POST : un 200 vide, sans affaire, sans statut ou sur une
    // autre clé/révision ne confirme rien. La question, la saisie et le
    // compteur restent intacts et l'envoi peut être réessayé.
    await withPage(browser, 'account-ack', async view => {
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '2');
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.locator('#pc-answer-q1').fill('24 h');
      const invalid = [
        ['corps vide', {raw:''}],
        ['sans affaire', {body:{items:[{key:'q1', revision:2, value:{id:'x', status:'resolved'}}]}}],
        ['révision inchangée', {body:{project_id:'p1', items:[{key:'q1', revision:1, value:{id:'x', status:'resolved'}}]}}],
        ['autre révision', {body:{project_id:'p1', items:[{key:'q1', revision:3, value:{id:'x', status:'resolved'}}]}}],
        ['autre clé', {body:{project_id:'p1', items:[{key:'q2', revision:2, value:{id:'x', status:'resolved'}}]}}],
        ['sans statut', {body:{project_id:'p1', items:[{key:'q1', revision:2, value:{id:'x'}}]}}],
      ];
      for (const [label, mode] of invalid) {
        await view.evaluate(value => { window.__replyMode = value; }, mode);
        await view.locator('.pc-question').first().locator('.pc-send').click();
        await view.waitForFunction(() => /pas été confirmée/.test(document.querySelector('.pc-error')?.textContent || ''));
        assert.equal(await view.locator('#pc-answer-q1').count(), 1, label + ' : la question reste');
        assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h', label + ' : le brouillon reste');
        assert.equal(await view.locator('.pc-badge').textContent(), '2', label + ' : le compteur ne bouge pas');
      }
      assert.equal(await view.evaluate(() => window.__replyCalls), invalid.length);
      await view.evaluate(() => { window.__replyMode = {body:{project_id:'p1',
        items:[{key:'q1', revision:2, value:{id:'x', status:'resolved'}}]}}; });
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('.pc-badge').textContent(), '1');
    });

    // Deux questions puis zéro : retrait et compteur immédiats, sans perte du
    // brouillon de l'autre question, confirmation courte hors de la liste.
    await withPage(browser, 'account-zero', async view => {
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '2');
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await pickQuestion(view, 'q2');
      await view.locator('#pc-answer-q2').fill('La direction');
      await pickQuestion(view, 'q1');
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '1');
      assert.equal(await view.locator('.pc-question').count(), 1);
      assert.equal(await view.locator('#pc-answer-q2').inputValue(), 'La direction', 'le brouillon de l’autre question reste');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => document.querySelector('.pc-badge').hidden);
      assert.equal(await view.locator('.pc-question').count(), 0);
      assert.equal(await view.locator('.pc-empty').count(), 0, 'aucun panneau vide superflu');
      assert.match(await view.locator('.pc-status').textContent(), /Réponse enregistrée/);
      assert.equal(await view.locator('.pc-body .pc-question').count(), 0, 'confirmation hors de la liste');
      // Sans question restante, le composeur du projet s'affiche d'emblée et
      // aucun bouton de mode ne le double.
      assert.equal(await view.locator('.pc-chat-input').isVisible(), true, 'composeur projet affiché');
      assert.equal(await view.locator('.pc-chat-toggle').isHidden(), true, 'aucun bouton de mode redondant');
      // Sans nouvelle question, le fil et son brouillon restent pour le projet
      // consulté : le GET ne les efface pas et ne referme pas la saisie.
      await view.locator('.pc-chat-input').fill('Suite de l’échange');
      await view.evaluate(() => { window.__items = []; window.dispatchEvent(new Event('online')); });
      await view.waitForTimeout(300);
      assert.equal(await view.locator('.pc-chat-input').inputValue(), 'Suite de l’échange', 'brouillon conservé');
      assert.equal(await view.locator('.pc-chat').count(), 1, 'fil conservé');
      assert.equal(await view.locator('.pc-empty').count(), 0);
      assert.equal(await view.locator('.pc-chat-input').isVisible(), true, 'composeur toujours ouvert');
      assert.equal(await view.locator('.pc-project').inputValue(), 'p1', 'projet consulté conservé');
      // Un clic puis un sondage ne referment pas la zone de saisie.
      await view.locator('.pc-chat-input').focus();
      await view.evaluate(() => window.dispatchEvent(new Event('online')));
      await view.waitForTimeout(300);
      assert.equal(await view.locator('.pc-chat-input').isVisible(), true, 'sondage sans fermeture');
      assert.equal(await view.evaluate(() => document.activeElement?.id), 'pc-chat-input', 'frappe non interrompue');
      // Un autre projet seul dans le GET ne remplace pas ce fil.
      await view.evaluate(() => {
        window.__items = [{project_id:'p2', brain_project_id:'brain-b', project_title:'Projet Bêta',
          level:'balanced', at:'2026-12-18T11:00:00Z', unread:1, batches:1,
          solicitation:{id:'b9', at:'2026-12-18T11:00:00Z', level:'balanced', read_at:null,
            questions:[{key:'q9', revision:1, active:true, question:'Question privée Bêta', why:'', input:'text'}],
            alerts:[]}}];
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForTimeout(300);
      assert.equal(await view.locator('.pc-project').inputValue(), 'p1');
      assert.equal(await view.locator('.pc-chat-input').inputValue(), 'Suite de l’échange', 'aucun autre projet exposé');
      assert.equal(await view.locator('.pc-question').count(), 0);
      // Autorisation retirée : le fil privé disparaît.
      await view.evaluate(() => { window.__items = []; window.__canControl = false;
        window.dispatchEvent(new Event('online')); });
      await view.waitForTimeout(300);
      assert.equal(await view.locator('.pc-chat').count(), 0, 'aucun contenu privé sans droits');
      await view.evaluate(() => { window.__canControl = true; });
      await view.evaluate(() => window.dispatchEvent(new Event('online')));
      await view.waitForTimeout(300);
      assert.equal(await view.locator('.pc-badge').isHidden(), true, 'aucune remontée après un GET périmé');
      assert.equal(await view.locator('.pc-question').count(), 0);
    });

    // Même question dans un autre lot : elle reste masquée pour cette affaire
    // et cette révision. L'homonyme d'une autre affaire reste visible, et une
    // réouverture plus récente redevient une question à traiter.
    await withPage(browser, 'account-identity', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.locator('.pc-question').first().locator('.pc-send').click();
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      await view.evaluate(() => {
        window.__items[0].solicitation = {...window.__batch(), id:'b2'};
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForTimeout(300);
      assert.equal(await view.locator('#pc-answer-q1').count(), 0, 'même question dans un autre lot : masquée');
      assert.equal(await view.locator('.pc-badge').textContent(), '1');

      await view.evaluate(() => {
        window.__items.push({project_id:'p2', brain_project_id:'brain-b', project_title:'Projet Bêta',
          level:'balanced', at:'2026-12-18T11:00:00Z', unread:1, batches:1,
          solicitation:{id:'b9', at:'2026-12-18T11:00:00Z', level:'balanced', read_at:null,
            questions:[{key:'q1', revision:1, active:true, question:'Quelle est la prochaine étape ?', why:'', input:'text'}],
            alerts:[]}});
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForFunction(() => document.querySelector('.pc-badge')?.textContent === '2');
      await view.selectOption('#pc-project', 'p2');
      await view.waitForFunction(() => document.querySelector('#pc-answer-q1'));
      assert.match(await view.locator('.pc-question-text').textContent(), /prochaine étape/);

      await view.selectOption('#pc-project', 'p1');
      await view.evaluate(() => {
        window.__items[0].solicitation = {...window.__batch(), id:'b3',
          questions:[{key:'q1', revision:2, active:true, question:'Quelle est la prochaine étape ?', why:'', input:'text'}]};
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForFunction(() => document.querySelector('#pc-answer-q1'));
      assert.equal(await view.locator('.pc-badge').textContent(), '2', 'réouverture comptée');
    });

    // Double clic et publication à cheval sur le POST : un seul envoi, aucun
    // retrait avant confirmation, puis un seul retrait.
    await withPage(browser, 'account-overlap', async view => {
      await openPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.evaluate(() => { window.__replyMode = {hold:true}; });
      await view.locator('#pc-answer-q1').fill('24 h');
      await view.evaluate(() => {
        const send = document.querySelector('.pc-question .pc-send');
        send.dispatchEvent(new MouseEvent('click', {bubbles:true}));
        send.dispatchEvent(new MouseEvent('click', {bubbles:true}));
      });
      await view.waitForFunction(() => document.querySelector('.pc-question .pc-send')?.disabled === true);
      await view.evaluate(() => {
        window.__items[0].solicitation = {...window.__batch(), id:'b7',
          questions:[...window.__batch().questions,
            {key:'q3', revision:1, active:true, question:'Quel budget retenir ?', why:'', input:'text'}]};
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForTimeout(250);
      assert.equal(await view.locator('#pc-answer-q1').count(), 1, 'rien n’est retiré avant confirmation');
      await view.evaluate(() => window.__releaseReply());
      await view.waitForFunction(() => !document.querySelector('#pc-answer-q1'));
      assert.equal(await view.evaluate(() => window.__replyCalls), 1, 'un seul envoi malgré le double clic');
      assert.equal(await view.locator('#pc-answer-q2').count(), 1);
      assert.equal(await view.locator('#pc-answer-q3').count(), 0, 'un seul composeur visible');
      assert.equal(await view.locator('.pc-question').count(), 2);
      assert.equal(await view.locator('.pc-badge').textContent(), '2');
    });

    // Notice interne : elle n'apparaît que dans le Bureau visible, puis ouvre
    // le projet annoncé.
    await withPage(browser, 'account-notice', async view => {
      await view.waitForFunction(() => document.querySelector('.pc-launcher'));
      assert.doesNotMatch(companion, /new Notification|kiaraCompanionNotify|kiaraCompanion/,
        'aucune notification navigateur ni pont natif dans le compagnon');
      await view.evaluate(() => {
        window.__items.push({project_id:'p1', brain_project_id:'brain-a', project_title:'Projet Alpha',
          level:'balanced', at:'2026-12-18T10:00:00Z', unread:2, batches:1, solicitation:window.__batch()});
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForFunction(() => !document.querySelector('.pc-toast').hidden);
      assert.match(await view.locator('.pc-toast span').textContent(), /prochaine étape/);
      await view.locator('.pc-toast').click();
      await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden &&
        document.querySelector('.pc-panel').classList.contains('is-expanded'));
      assert.equal(await view.locator('.pc-project').inputValue(), 'p1');
    }, true);

    // Réduction en icône interne : le panneau disparaît, l'icône reste, le
    // Bureau n'est pas rouvert par une actualisation, et le brouillon revient
    // au clavier et au geste.
    await withPage(browser, 'account-icon', async view => {
      await openPanel(view);
      await expandPanel(view);
      await view.locator('#pc-answer-q1').waitFor();
      await view.locator('#pc-answer-q1').fill('24 h');
      const commands = await view.evaluate(() => document.querySelectorAll('.pc-head .pc-minimize').length);
      assert.equal(commands, 1, 'une seule commande de repli dans l’en-tête');
      assert.equal(await view.locator('.pc-head .pc-open-project').count(), 1, 'accès au projet dans l’en-tête');
      assert.equal(await view.locator('.pc-tools .pc-open-project').count(), 0, 'pas de pied pour ouvrir le projet');
      await view.locator('.pc-minimize').click();
      await view.waitForFunction(() => document.querySelector('.pc-panel').hidden &&
        !document.querySelector('.pc-mini-icon').hidden);
      assert.equal(await view.evaluate(() => document.body.classList.contains('kiara-companion-icon')), true);
      assert.equal(await view.evaluate(() => document.querySelector('.pc-panel').inert), true, 'panneau masqué hors du focus');
      assert.equal(await view.evaluate(() => document.activeElement?.classList.contains('pc-mini-icon')), true, 'focus sur l’icône');
      assert.equal(await view.locator('.pc-mini-icon').getAttribute('aria-label'), 'Rouvrir le suivi · Projet Alpha');
      await view.keyboard.press('Tab');
      assert.equal(await view.evaluate(() => !document.activeElement?.closest?.('.pc-panel')), true, 'aucun piège de focus');

      await view.evaluate(() => window.dispatchEvent(new Event('online')));
      await view.waitForTimeout(250);
      assert.equal(await view.evaluate(() => document.querySelector('.pc-panel').hidden), true, 'aucune réouverture automatique');

      await view.locator('.pc-mini-icon').focus();
      await view.keyboard.press('Enter');
      await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden &&
        document.querySelector('.pc-panel').classList.contains('is-expanded'));
      assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h', 'le brouillon est intact');
      assert.equal(await view.evaluate(() => document.activeElement?.id), 'pc-answer-q1', 'focus rendu au champ');
      assert.equal(await view.evaluate(() => document.body.classList.contains('kiara-companion-icon')), false);

      // Échap depuis un champ replie comme la commande de l'en-tête : le focus
      // revient à l'icône 48 px, le grand lanceur de 98 px reste masqué.
      await view.locator('#pc-answer-q1').focus();
      await view.keyboard.press('Escape');
      await view.waitForFunction(() => document.querySelector('.pc-panel').hidden &&
        !document.querySelector('.pc-mini-icon').hidden);
      assert.equal(await view.evaluate(() => document.body.classList.contains('kiara-companion-icon')), true);
      assert.equal(await view.evaluate(() => document.activeElement?.classList.contains('pc-mini-icon')), true,
        'focus sur l’icône après Échap dans un champ');
      assert.equal(await view.evaluate(() => document.querySelector('.pc-launcher').hidden), true,
        'pas de grand lanceur après Échap');
      const iconBox = await view.locator('.pc-mini-icon').boundingBox();
      assert.equal(Math.round(iconBox.width), 48, 'icône 48 px');
      // Depuis l'icône, Échap ne rouvre pas ; si le menu natif est ouvert, il ferme.
      await view.keyboard.press('Escape');
      await view.waitForTimeout(150);
      assert.equal(await view.evaluate(() => document.querySelector('.pc-panel').hidden), true,
        'Échap depuis l’icône ne rouvre pas');
      await view.keyboard.press('Enter');
      await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden);
      assert.equal(await view.locator('#pc-answer-q1').inputValue(), '24 h', 'le brouillon revient après Échap');
      assert.equal(await view.evaluate(() => document.activeElement?.id), 'pc-answer-q1',
        'focus rendu au champ après Échap');
      await view.locator('.pc-minimize').click();
      await view.waitForFunction(() => document.querySelector('.pc-panel').hidden);
      const icon = await view.locator('.pc-mini-icon').boundingBox();
      await view.mouse.move(icon.x + icon.width / 2, icon.y + icon.height / 2);
      await view.mouse.down();
      await view.mouse.move(icon.x + icon.width / 2, Math.max(2, icon.y - 90), {steps: 8});
      await view.mouse.up();
      await view.waitForFunction(() => !document.querySelector('.pc-panel').hidden);
    });

    const anchored = (box, width, height, label) => {
      assert(box, label + ' : panneau visible');
      assert(box.x >= 0 && box.y >= 0, label + ' : panneau dans la fenêtre');
      assert(Math.abs(box.x + box.width - (width - 18)) <= 1, label + ' : ancrage à droite');
      assert(Math.abs(box.y + box.height - (height - 62)) <= 1, label + ' : ancrage en bas');
    };

    await withPage(browser, 'account-geometry', async view => {
      await openPanel(view);
      await expandPanel(view);
      await collapsePanel(view);
      // Texte long et titre long : la largeur reste bornée, rien ne déborde.
      await view.evaluate(() => {
        const long = 'Décision très détaillée ' + 'sans-espace-'.repeat(30) + 'fin';
        window.__items[0].project_title = 'Projet ' + 'au-nom-très-long-'.repeat(8);
        window.__items[0].solicitation.questions[0].question = long;
        window.dispatchEvent(new Event('online'));
      });
      await view.waitForTimeout(250);
      const geometry = [];
      const measure = async (width, height, label) => {
        const data = await view.evaluate(() => {
          const visible = node => Boolean(node) && !node.hidden && node.getClientRects().length > 0;
          const panel = document.querySelector('.pc-panel');
          const rect = panel.getBoundingClientRect();
          const inputs = [...document.querySelectorAll('.pc-answer-input, .pc-chat-input')].filter(visible);
          const targets = [...document.querySelectorAll('.pc-icon, .pc-link, .pc-project, .pc-question-pick')]
            .filter(visible).map(node => node.getBoundingClientRect().height);
          return {
            width: rect.width, height: rect.height,
            header: document.querySelector('.pc-head').getBoundingClientRect().height,
            inputs: inputs.length,
            minTarget: targets.length ? Math.min(...targets) : 0,
            overflow: panel.scrollWidth - panel.clientWidth,
          };
        });
        assert(data.width >= 310 && data.width <= 330, `${label} : largeur compacte (${data.width})`);
        assert(data.header >= 31 && data.header <= 34, `${label} : entête ~32 px (${data.header})`);
        assert(data.inputs <= 1, `${label} : une seule zone de saisie (${data.inputs})`);
        assert(data.minTarget >= 24, `${label} : cibles ≥ 24 px (${data.minTarget})`);
        assert(data.overflow <= 1, `${label} : aucun débordement horizontal (${data.overflow})`);
        geometry.push({label, width:Math.round(data.width), height:Math.round(data.height),
          header:Math.round(data.header), minTarget:Math.round(data.minTarget)});
      };
      for (const [width, height] of [[1280, 720], [1920, 1080], [2560, 1440]]) {
        await view.setViewportSize({width, height});
        await view.waitForTimeout(60);
        anchored(await view.locator('.pc-panel').boundingBox(), width, height, `${width}×${height} replié`);
        await measure(width, height, `${width}×${height} replié`);
      }
      await expandPanel(view);
      for (const [width, height] of [[1280, 720], [1920, 1080], [2560, 1440]]) {
        await view.setViewportSize({width, height});
        await view.waitForTimeout(60);
        const box = await view.locator('.pc-panel').boundingBox();
        anchored(box, width, height, `${width}×${height} déplié`);
        assert(box.height <= height - 96 + 1, `${width}×${height} : hauteur contenue`);
        await measure(width, height, `${width}×${height} déplié`);
      }
      console.log('compagnon ' + JSON.stringify(geometry));
    });

    // Le chat du panneau reste isolé de la conversation personnelle.
    await withPage(browser, 'account-chat', async view => {
      await openPanel(view);
      await expandPanel(view);
      await view.locator('.pc-chat-toggle').click();
      await view.locator('.pc-chat-input').waitFor();
      assert.equal(await view.locator('.pc-answer-input:visible').count(), 0, 'le fil libre remplace le composeur de question');
      const question = 'Question technique. '.repeat(450) + 'Consigne finale : différer la commande.';
      await view.locator('.pc-chat-input').fill(question);
      await view.locator('.pc-chat-input').press('Enter');
      await view.waitForFunction(() => document.querySelectorAll('.pc-chat-message').length === 2);
      assert.match(await view.locator('.pc-chat-message.is-assistant').textContent(), /Réponse du projet/);
      const payload = await view.evaluate(() => window.__chatPayloads[0]);
      assert.equal(payload.messages.at(-1).content, question);
      assert.equal(payload.project_id, 'p1');
      assert.notEqual(payload.conversation_id, 'personal-thread');
      assert.match(payload.conversation_id, /^pc-[a-f0-9]{32}$/);
      assert.deepEqual(await view.evaluate(() => window.__personal),
        {currentId:'personal-thread', draft:'Mon brouillon', saves:0});
    });
  } finally {
    await browser.close();
  }
  console.log('project companion UI checks passed');
})().catch(error => { console.error(error); process.exitCode = 1; });
