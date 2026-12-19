/* Second passage ciblé : pages encore en erreur + interactions corrigées. */
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');

const ROOT = process.env.KIARA_AUDIT_OUTPUT || path.resolve(__dirname, '..');
const CAP = path.join(ROOT, 'captures');
const PORT = Number(fs.readFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'fixture-port.txt'), 'utf8').trim());
const ORIGIN = 'http://127.0.0.1:' + PORT;
const RES = { '720p': [1280, 720], '1080p': [1920, 1080], '1440p': [2560, 1440] };

const ROUTES = [
  { id: 'home', url: '/app/', hi: true },
  { id: 'projet-vue-ensemble', url: '/app/projets/erp-1/vue-ensemble', hi: true },
  { id: 'projet-pilotage', url: '/app/projets/erp-1/pilotage', hi: true },
  { id: 'projet-cdc', url: '/app/projets/erp-1/pilotage/cdc' },
  { id: 'projet-atelier', url: '/app/projets/erp-1/pilotage/atelier' },
  { id: 'projet-reunions', url: '/app/projets/erp-1/reunions' },
  { id: 'projet-documents', url: '/app/projets/erp-1/documents', hi: true },
  { id: 'projet-connaissance', url: '/app/projets/erp-1/documents/connaissance' },
  { id: 'mail', url: '/app/mail', hi: true },
  { id: 'activite', url: '/app/activite' },
  { id: 'activite-stats', url: '/app/activite?view=stats' },
  { id: 'sources', url: '/app/sources' },
  { id: 'imports', url: '/app/imports' },
  { id: 'settings-documents', url: '/app/settings?settings=documents' },
];

const METRICS_JS = fs.readFileSync(path.join(__dirname, 'metrics.js'), 'utf8').replace(/^module\.exports = /, '').replace(/;\s*$/, '');

(async () => {
  const browser = await chromium.launch(options);
  const report = { origin: ORIGIN, pages: [], interactions: [], consoleErrors: [] };
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const page = await ctx.newPage();
  page.on('pageerror', e => report.consoleErrors.push('pageerror: ' + e.message.slice(0, 160)));
  page.on('console', msg => { if (msg.type() === 'error') report.consoleErrors.push('console: ' + msg.text().slice(0, 160)); });

  await page.goto(ORIGIN + '/app/', { waitUntil: 'domcontentloaded' }).catch(() => {});
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'light'));
  for (const r of ROUTES) {
    const entry = { route: r.id, url: r.url, shots: [] };
    try {
      await page.goto(ORIGIN + r.url, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(2500);
      entry.metrics = await page.evaluate(METRICS_JS);
      await page.screenshot({ path: path.join(CAP, r.id + '-720p-clair.png') });
      if (r.hi) {
        for (const res of ['1080p', '1440p']) {
          await page.setViewportSize({ width: RES[res][0], height: RES[res][1] });
          await page.waitForTimeout(600);
          await page.screenshot({ path: path.join(CAP, `${r.id}-${res}-clair.png`) });
        }
        await page.setViewportSize({ width: 1280, height: 720 });
      }
    } catch (e) { entry.error = String(e).slice(0, 250); }
    report.pages.push(entry);
  }
  // sombre sur les pages hi-fi
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'dark'));
  for (const r of ROUTES.filter(x => x.hi)) {
    try {
      await page.goto(ORIGIN + r.url, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(2200);
      await page.screenshot({ path: path.join(CAP, `${r.id}-720p-sombre.png`) });
    } catch (e) {}
  }
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'light'));

  const inter = report.interactions;
  const step = async (name, fn) => { const r = { name }; try { Object.assign(r, await fn()); } catch (e) { r.error = String(e).slice(0, 250); } inter.push(r); };
  await page.setViewportSize({ width: RES['1080p'][0], height: RES['1080p'][1] });

  await step('recherche: requête avec résultats', async () => {
    await page.goto(ORIGIN + '/app/search', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1500);
    await page.locator('main input[type=\"search\"]').first().fill('cahier des charges');
    await page.keyboard.press('Enter');
    await page.waitForTimeout(1500);
    await page.screenshot({ path: path.join(CAP, 'inter-search-q.png') });
    return { text: (await page.locator('main').innerText()).slice(0, 300) };
  });

  await step('projet: onglets principaux', async () => {
    await page.goto(ORIGIN + '/app/projets/erp-1/vue-ensemble', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3000);
    const tabs = await page.getByRole('tab').allInnerTexts().catch(() => []);
    await page.screenshot({ path: path.join(CAP, 'inter-projet-tabs.png') });
    return { tabs: tabs.slice(0, 12), main: (await page.locator('main').innerText()).slice(0, 200) };
  });

  await step('projet: onglet Planning puis Diagramme Gantt', async () => {
    const planning = page.getByRole('tab', { name: 'Planning' }).first();
    if (await planning.count()) { await planning.click(); await page.waitForTimeout(2500); }
    await page.screenshot({ path: path.join(CAP, 'inter-projet-planning.png') });
    const sub = await page.getByRole('tab').allInnerTexts().catch(() => []);
    const diag = page.getByRole('tab', { name: /diagramme/i }).first();
    if (await diag.count()) { await diag.click(); await page.waitForTimeout(3000); }
    await page.screenshot({ path: path.join(CAP, 'inter-gantt.png') });
    return { url: page.url(), sub, main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('projet: onglet CDC & BE', async () => {
    await page.goto(ORIGIN + '/app/projets/erp-1/pilotage/cdc', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    await page.screenshot({ path: path.join(CAP, 'inter-projet-cdc.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 200) };
  });

  await step('projet: onglet Documents puis sous-onglet Notes', async () => {
    await page.goto(ORIGIN + '/app/projets/erp-1/documents', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    const notesTab = page.getByRole('tab', { name: 'Notes' }).first();
    if (await notesTab.count()) { await notesTab.click(); await page.waitForTimeout(2000); }
    await page.screenshot({ path: path.join(CAP, 'inter-projet-documents-notes.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 200) };
  });

  await step('notes: recherche sans résultat', async () => {
    await page.goto(ORIGIN + '/app/notes', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2000);
    const s = page.getByLabel('Rechercher dans ce carnet').first();
    await s.waitFor({ timeout: 8000 });
    await s.fill('zzzz-introuvable');
    await page.waitForTimeout(1200);
    await page.screenshot({ path: path.join(CAP, 'inter-notes-vide.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('notes: ouvrir la note (éditeur riche)', async () => {
    await page.getByLabel('Rechercher dans ce carnet').first().fill('');
    await page.waitForTimeout(800);
    const noteBtn = page.getByRole('button', { name: /Note personnelle fictive/ }).first();
    if (await noteBtn.count()) { await noteBtn.click(); await page.waitForTimeout(1500); }
    await page.screenshot({ path: path.join(CAP, 'inter-notes-edition.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('mail: page de tri', async () => {
    await page.goto(ORIGIN + '/app/mail', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3000);
    await page.screenshot({ path: path.join(CAP, 'inter-mail.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('accueil: tableau de bord À traiter', async () => {
    await page.goto(ORIGIN + '/app/', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    await page.screenshot({ path: path.join(CAP, 'inter-home.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('palette accès rapide: focus à l’ouverture', async () => {
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Rechercher un projet').waitFor({ timeout: 8000 });
    await page.getByRole('button', { name: 'Accès rapide' }).click();
    await page.waitForTimeout(500);
    const focusIn = await page.evaluate(() => { const a = document.activeElement; return a ? (a.tagName + '|' + (a.getAttribute('aria-label') || a.placeholder || a.textContent || '').trim().slice(0, 60)) : 'null'; });
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    const focusBack = await page.evaluate(() => { const a = document.activeElement; return a ? (a.getAttribute('aria-label') || a.textContent || '').trim().slice(0, 60) : 'null'; });
    return { focusIn, focusBack };
  });

  fs.writeFileSync(path.join(ROOT, 'rapport-technique2.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ pages: report.pages.map(p => p.route + (p.error ? ' [ERR]' : '')), inter: inter.map(i => i.name + (i.error ? ' [ERREUR]' : '')), errors: report.consoleErrors.slice(0, 12) }, null, 2));
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
