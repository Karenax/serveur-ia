/* Audit visuel du client Windows Kiara 4 (client-qwen/chat.html) avec données fictives.
 * Rend chat.html comme le fait client.py, mocke les endpoints /client/* et /v1/*,
 * puis capture chaque vue à 1280x720 / 1920x1080 / 2560x1440, clair et sombre.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const http = require('http');
const assert = require('node:assert/strict');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');

const QWEN = path.resolve(__dirname, '../../../client-qwen');
const ROOT = process.env.KIARA_AUDIT_OUTPUT || path.resolve(__dirname, '..');
const CAP = path.join(ROOT, 'captures-client');
fs.mkdirSync(CAP, { recursive: true });
const read = n => fs.readFileSync(path.join(QWEN, n), 'utf8');
const config = { key: 'audit-fictif', model: 'Kiara-test', version: '4.0.32-test', storage: 'audit-fictif' };
const script = name => '<script nonce="qa">' + read(name).replaceAll('</script', '<\\/script') + '</script>';

const html = read('chat.html')
  .replace('__UI_CSS__', read('ui.css'))
  .replace('__CONFIG__', JSON.stringify(config))
  .replaceAll('__NONCE__', 'qa')
  .replace('</head>', () => script('vendor/markdown-it.min.js') + script('markdown.js') + '</head>')
  .replace('</body>', () => read('workspace.html') + ['ui.js', 'attachments.js', 'corrector.js', 'selection.js', 'thinking.js', 'voice.js', 'conversation.js'].map(script).join('') + '</body>');

const now = new Date().toISOString();
const conv = (id, title, msgs) => ({ id, title, messages: msgs, updated_at: now });
const history = {
  conversations: [
    conv('c1', 'Lancement du projet fictif', [
      { role: 'user', content: 'Prépare le lancement du projet fictif Orion.' },
      { role: 'assistant', content: 'Voici une première proposition :\n\n- **Jalon 1** : revue de conception le 15 décembre\n- **Jalon 2** : livraison le 30 janvier\n\nSource citée : [CDC fictif v3](#).' },
    ]),
    conv('c2', 'Point hebdomadaire fictif', [{ role: 'user', content: 'Où en est la revue de conception ?' }]),
  ],
  currentId: 'c1',
};

const handlers = [];
const on = (method, re, fn) => handlers.push({ method, re, fn });
on('GET', /^\/$/, () => ({ html: true }));
on('GET', /^\/client\/state$/, () => ({ version: config.version, preferences: { theme: 'light', appearance_colors: {} }, update: { message: 'À jour', available: false, busy: false }, endpoint: 'https://serveur-fictif.test', internet_endpoint: 'serveur-fictif.test:51820', local_api: 'http://127.0.0.1:8765/v1', key: config.key, history: { message: 'Copie locale enregistrée', needs_merge: false }, connection: { connected: true, model: 'Kiara-test', transport: 'https', endpoint: 'https://serveur-fictif.test', checked_at: Date.now() / 1000 } }));
on('GET', /^\/client\/history$/, () => ({ history, revision: '7' }));
on('POST', /^\/client\/history\/sync$/, () => ({ history, revision: '7', message: 'Synchronisé' }));
on('POST', /^\/client\/history/, () => ({ saved: true, revision: '8' }));
on('GET', /^\/client\/preferences$/, () => ({}));
on('POST', /^\/client\/preferences$/, () => ({ saved: true }));
on('GET', /^\/v1\/models$/, () => ({ default_model: 'kiara-test', data: [{ id: 'kiara-test', name: 'Kiara test' }, { id: 'kiara-test-rapide', name: 'Kiara test rapide' }] }));
on('GET', /^\/client\/project-session$/, () => ({ project: null, projects: [{ id: 'erp-1', code: 'PRJ-1', title: 'Projet fictif 1' }], active: false }));
on('GET', /^\/client\/device-session$/, () => ({ session: { id: 'dev-1', device: 'PC fictif' } }));
on('GET', /^\/client\/integrations$/, () => ({ integrations: [] }));
on('POST', /^\/client\/update\/check$/, () => ({ message: 'À jour', available: false, busy: false }));
on('GET', /^\/client\/endpoint$/, () => ({ endpoint: 'https://serveur-fictif.test', mode: 'https' }));
on('GET', /^\/client\/voice$/, () => ({ phase: 'idle', installed: true }));
on('GET', /^\/v1\/workspace/, () => ({ projects: [{ id: 'erp-1', code: 'PRJ-1', title: 'Projet fictif 1' }], notifications: [] }));
on('GET', /^\/v1\/notifications/, () => ({ items: [{ id: 'n1', title: 'Sauvegarde fictive terminée', read: false, at: now }], unread: 1 }));
on('GET', /^\/planning-local\/?$/, () => ({ html: 'planning' }));
on('GET', /^\/client\/gantt\/local\/liste/, () => ({ liste: [
  { nom: 'planning-fictif.gan', chemin: 'D:/Fictif/planning-fictif.gan', taches: 5, modifie_le: now },
  { nom: 'chantier-fictif.gan', chemin: 'D:/Fictif/chantier-fictif.gan', taches: 12, modifie_le: now },
], liste_tronquee: false }));
on('GET', /^\/client\/gantt\/local\/atelier\/?/, () => ({ ok: true, etat: { revision: 1, taches: [] } }));
on('GET', /^\/(client|v1)\//, (m, url) => { fs.appendFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'client-unknown.log'), url + '\n'); return {}; });
on('POST', /^\/(client|v1)\//, (m, url) => { fs.appendFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'client-unknown.log'), 'POST ' + url + '\n'); return { saved: true, ok: true }; });

const planningHtml = read('planning_local.html')
  .replace('__STYLE__', read('planning_local.css'))
  .replace('__SCRIPT__', read('planning_local.js').replaceAll('</script', '<\\/script'))
  .replace('__BOOT__', "document.addEventListener('DOMContentLoaded', function () { window.kiaraPlanningLocal.monter({ document: document }); });")
  .replace('__CONFIG__', JSON.stringify(config))
  .replaceAll('__NONCE__', 'qa');

const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://localhost');
  for (const h of handlers) {
    if (h.method !== req.method) continue;
    const m = h.re.exec(u.pathname);
    if (m) {
      const v = h.fn(m, u.pathname + u.search);
      if (v && v.html === 'planning') { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); return res.end(planningHtml); }
      if (v && v.html) { res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); return res.end(html); }
      res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(JSON.stringify(v ?? {}));
    }
  }
  res.writeHead(404, { 'Content-Type': 'application/json' }); res.end('{}');
});

const RES = { '720p': [1280, 720], '1080p': [1920, 1080], '1440p': [2560, 1440] };
const VIEWS = ['chat', 'projects', 'notes', 'mail', 'meetings', 'activity', 'corrector', 'voice', 'notifications', 'assistant', 'settings', 'access', 'connection', 'updates', 'api', 'appearance'];

const METRICS_JS = `(() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = el => (el.getAttribute('aria-label') || (el.labels && el.labels.length ? [...el.labels].map(l => l.textContent).join(' ') : '') || (el.closest('label')?.textContent || '') || el.textContent || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim().replace(/\\s+/g, ' ');
  const out = { overflowX: document.documentElement.scrollWidth > innerWidth, h: [...document.querySelectorAll('h1,h2')].map(x => x.textContent.trim()).slice(0, 8), buttons: [], inputs: [], links: [], contrast: [] };
  for (const b of document.querySelectorAll('button,summary')) { if (!vis(b)) continue; const n = name(b); const r = b.getBoundingClientRect(); if (!n) out.buttons.push({ t: 'sans-nom', html: b.outerHTML.slice(0, 100) }); else if (r.width < 24 || r.height < 24) out.buttons.push({ t: 'petit', n: n.slice(0, 40), w: Math.round(r.width), h: Math.round(r.height) }); }
  for (const i of document.querySelectorAll('input,select,textarea')) { if (!vis(i) || i.type === 'hidden') continue; if (!name(i)) out.inputs.push({ t: i.tagName + ':' + (i.type || ''), ph: (i.placeholder || '').slice(0, 40) }); }
  for (const a of document.querySelectorAll('a')) { if (!vis(a)) continue; if (!name(a)) out.links.push(a.outerHTML.slice(0, 100)); }
  const parse = c => { const m = c.match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(',').map(Number); return p.length === 3 ? p : (p[3] < 1 ? null : p.slice(0, 3)); };
  const lum = ([r, g, b]) => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const bgOf = el => { let e = el; while (e) { const c = parse(getComputedStyle(e).backgroundColor); if (c) return c; e = e.parentElement; } return [255, 255, 255]; };
  const seen = new Set();
  for (const el of document.querySelectorAll('h1,h2,h3,p,span,button,a,td,th,li,label,summary,strong,small')) {
    if (!vis(el)) continue;
    const txt = (el.childElementCount === 0 ? el.textContent : '').trim();
    if (!txt || txt.length > 80) continue;
    const key = txt.slice(0, 40) + getComputedStyle(el).color;
    if (seen.has(key)) continue; seen.add(key);
    const fg = parse(getComputedStyle(el).color); if (!fg) continue;
    const ratio = (Math.max(lum(fg), lum(bgOf(el))) + 0.05) / (Math.min(lum(fg), lum(bgOf(el))) + 0.05);
    const size = parseFloat(getComputedStyle(el).fontSize); const bold = +getComputedStyle(el).fontWeight >= 700;
    const need = (size >= 24 || (size >= 18.66 && bold)) ? 3 : 4.5;
    if (ratio < need && out.contrast.length < 30) out.contrast.push({ txt: txt.slice(0, 45), ratio: +ratio.toFixed(2), need, fg: getComputedStyle(el).color });
  }
  return out;
})()`;

(async () => {
  fs.writeFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'client-unknown.log'), '');
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch(options);
  const report = { origin, views: [], errors: [] };
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await ctx.newPage();
  page.on('pageerror', e => report.errors.push('pageerror: ' + e.message.slice(0, 160)));

  if (process.argv.includes('--corrections')) {
    await page.goto(origin);
    await page.waitForFunction(()=>connected&&historyReady&&!modelsPending&&!historySyncPending);
    const banner = page.locator('#error');
    const results=[];
    for(const theme of ['light','dark']) for(const [resolution,[width,height]] of Object.entries(RES)) {
      await page.setViewportSize({width,height});
      await page.evaluate(t=>{
        uiSetTheme(t);
        const dialog=document.querySelector('#connection-choice');
        if(dialog.open)dialog.close();
        showView('chat');
        error(new TypeError('Cannot read properties of undefined'));
      },theme);
      assert.match(await banner.textContent(), /Kiara n’a pas pu terminer cette action/);
      const message = page.getByRole('button',{name:'Enregistrer comme document'}).first();
      await message.waitFor({state:'visible'});
      const menu = page.locator('#ui-composer-options-menu');
      await menu.locator(':scope > summary').click();
      const responseOptions = menu.getByText('Options de réponse',{exact:true});
      await responseOptions.waitFor({state:'visible'});
      const boxes = await Promise.all([message.boundingBox(),responseOptions.boundingBox()]);
      assert.ok(boxes.every(box=>box && box.width>=24 && box.height>=24),JSON.stringify(boxes));
      await page.screenshot({path:path.join(CAP,'composeur-'+resolution+'-'+theme+'.png')});
      await page.evaluate(()=>{error('Enregistrement impossible. Le brouillon est conservé.');});
      assert.equal(await banner.textContent(),'Enregistrement impossible. Le brouillon est conservé.');
      await menu.locator(':scope > summary').click();
      await page.evaluate(()=>error(''));
      results.push({resolution,theme,documentSize:boxes[0].height,optionsSize:boxes[1].height,businessErrorPreserved:true});
    }
    fs.writeFileSync(path.join(ROOT,'verifications-client.json'),JSON.stringify(results,null,2));
    console.log(JSON.stringify(results));
    await browser.close();
    server.close();
    return;
  }
  for (const theme of ['light', 'dark']) {
    await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    // fermer la modale de choix de connexion si elle s'ouvre
    await page.evaluate(() => { const d = document.getElementById('connection-choice'); if (d && d.open) { const b = document.getElementById('choose-https'); if (b) b.click(); d.close(); } });
    await page.waitForTimeout(500);
    await page.evaluate(t => { document.documentElement.dataset.theme = t; localStorage.setItem('kiara-theme', t); }, theme);
    await page.waitForTimeout(400);
    for (const view of VIEWS) {
      const entry = { view, theme };
      try {
        const btn = page.locator(`[data-view-button="${view}"]`);
        if (await btn.count()) { await btn.click({ timeout: 5000 }); await page.waitForTimeout(1200); }
        else { await page.evaluate(v => { for (const p of document.querySelectorAll('[data-view]')) p.hidden = p.dataset.view !== v; }, view); await page.waitForTimeout(600); }
        entry.metrics = await page.evaluate(METRICS_JS);
        for (const res of ['720p', '1080p', '1440p']) {
          await page.setViewportSize({ width: RES[res][0], height: RES[res][1] });
          await page.waitForTimeout(500);
          await page.screenshot({ path: path.join(CAP, `${view}-${res}-${theme}.png`) });
        }
        await page.setViewportSize({ width: 1280, height: 720 });
      } catch (e) { entry.error = String(e).slice(0, 200); }
      report.views.push(entry);
    }
  }

  // Interactions clavier sur la vue chat
  await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2000);
  await page.evaluate(() => { const d = document.getElementById('connection-choice'); if (d && d.open) { document.getElementById('choose-https')?.click(); d.close(); } });
  const seq = [];
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press('Tab');
    seq.push(await page.evaluate(() => { const a = document.activeElement; return (a.tagName + '|' + (a.getAttribute('aria-label') || a.textContent || '').trim().replace(/\s+/g, ' ')).slice(0, 60); }));
  }
  report.tabOrder = seq;
  await page.screenshot({ path: path.join(CAP, 'chat-1080p-clair.png') });

  // Page planning hors ligne
  for (const theme of ['light', 'dark']) {
    await page.goto(origin + '/planning-local', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2000);
    await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
    await page.waitForTimeout(400);
    report.views.push({ view: 'planning-local', theme, metrics: await page.evaluate(METRICS_JS) });
    for (const res of ['720p', '1080p', '1440p']) {
      await page.setViewportSize({ width: RES[res][0], height: RES[res][1] });
      await page.waitForTimeout(500);
      await page.screenshot({ path: path.join(CAP, `planning-local-${res}-${theme}.png`) });
    }
  }

  fs.writeFileSync(path.join(ROOT, 'rapport-client.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ views: report.views.map(v => v.view + '/' + v.theme + (v.error ? ' [ERR]' : '')), tabOrder: seq, errors: report.errors.slice(0, 10) }, null, 2));
  await browser.close();
  server.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
