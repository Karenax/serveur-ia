/* Pilote d'audit complet du portail Kiara.
 * Parcourt les routes, capture à 1280x720 / 1920x1080 / 2560x1440, thèmes clair/sombre,
 * collecte métriques d'accessibilité et joue les interactions principales.
 * Données 100 % fictives (fixture-server.cjs). Aucune écriture réelle.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');

const ROOT = process.env.KIARA_AUDIT_OUTPUT || path.resolve(__dirname, '..');
const CAP = path.join(ROOT, 'captures');
const PORT = Number(fs.readFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'fixture-port.txt'), 'utf8').trim());
const ORIGIN = 'http://127.0.0.1:' + PORT;

const RES = { '720p': [1280, 720], '1080p': [1920, 1080], '1440p': [2560, 1440] };

/* route -> résolutions à capturer (toutes en 720p ; sous-ensemble en 1080p/1440p) */
const ROUTES = [
  { id: 'home', url: '/app/', hi: true },
  { id: 'projets', url: '/app/projets', hi: true },
  { id: 'projet-vue-ensemble', url: '/app/projets/erp-1/vue-ensemble', hi: true },
  { id: 'projet-pilotage', url: '/app/projets/erp-1/pilotage', hi: true },
  { id: 'projet-cdc', url: '/app/projets/erp-1/pilotage/cdc' },
  { id: 'projet-atelier', url: '/app/projets/erp-1/pilotage/atelier' },
  { id: 'projet-reunions', url: '/app/projets/erp-1/reunions' },
  { id: 'projet-documents', url: '/app/projets/erp-1/documents', hi: true },
  { id: 'projet-connaissance', url: '/app/projets/erp-1/documents/connaissance' },
  { id: 'notes', url: '/app/notes', hi: true },
  { id: 'notes-projet', url: '/app/notes?project=erp-1&from=documents' },
  { id: 'mail', url: '/app/mail', hi: true },
  { id: 'reunions', url: '/app/reunions', hi: true },
  { id: 'activite', url: '/app/activite' },
  { id: 'activite-analyses', url: '/app/activite?view=analyses' },
  { id: 'activite-stats', url: '/app/activite?view=stats' },
  { id: 'sources', url: '/app/sources' },
  { id: 'knowledge', url: '/app/knowledge', hi: true },
  { id: 'search', url: '/app/search' },
  { id: 'create', url: '/app/create' },
  { id: 'imports', url: '/app/imports' },
  { id: 'settings-ai', url: '/app/settings?settings=ai', hi: true },
  { id: 'settings-appearance', url: '/app/settings?settings=appearance', hi: true },
  { id: 'settings-notifications', url: '/app/settings?settings=notification-settings' },
  { id: 'settings-access', url: '/app/settings?settings=access' },
  { id: 'settings-mail', url: '/app/settings?settings=mail' },
  { id: 'settings-preparation', url: '/app/settings?settings=preparation' },
  { id: 'settings-memory', url: '/app/settings?settings=memory' },
  { id: 'settings-references', url: '/app/settings?settings=references' },
  { id: 'settings-deliverables', url: '/app/settings?settings=deliverables' },
  { id: 'settings-documents', url: '/app/settings?settings=documents' },
  { id: 'settings-operations', url: '/app/settings?settings=operations' },
];

const METRICS_JS = `(() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const name = el => (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') && (el.getAttribute('aria-labelledby').split(/\\s+/).map(id => document.getElementById(id)?.textContent || '').join(' ')) || (el.labels && el.labels.length ? [...el.labels].map(l => l.textContent).join(' ') : '') || (el.closest('label')?.textContent || '') || el.textContent || el.getAttribute('title') || el.getAttribute('placeholder') || '').trim().replace(/\\s+/g, ' ');
  const out = { overflowX: document.documentElement.scrollWidth > innerWidth, h1: [...document.querySelectorAll('h1')].map(h => h.textContent.trim()), buttons: [], inputs: [], links: [], imgs: [], contrast: [], title: document.title };
  for (const b of document.querySelectorAll('button')) { if (!vis(b)) continue; const n = name(b); const r = b.getBoundingClientRect(); if (!n) out.buttons.push({ t: 'sans-nom', html: b.outerHTML.slice(0, 120) }); else if (r.width < 24 || r.height < 24) out.buttons.push({ t: 'petit', n, w: Math.round(r.width), h: Math.round(r.height) }); }
  for (const i of document.querySelectorAll('input,select,textarea')) { if (!vis(i) || i.type === 'hidden') continue; if (!name(i)) out.inputs.push({ t: i.tagName + ':' + (i.type || ''), ph: i.placeholder || '' }); }
  for (const a of document.querySelectorAll('a')) { if (!vis(a)) continue; if (!name(a)) out.links.push(a.outerHTML.slice(0, 120)); }
  for (const im of document.querySelectorAll('img')) { if (!vis(im)) continue; if (!im.getAttribute('alt')) out.imgs.push(im.src.slice(-60)); }
  // contraste : échantillon de textes visibles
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
    const bg = bgOf(el);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(getComputedStyle(el).fontSize); const bold = +getComputedStyle(el).fontWeight >= 700;
    const large = size >= 24 || (size >= 18.66 && bold);
    const need = large ? 3 : 4.5;
    if (ratio < need && out.contrast.length < 40) out.contrast.push({ txt: txt.slice(0, 50), ratio: +ratio.toFixed(2), need, fg: getComputedStyle(el).color, bg: 'rgb(' + bg.join(',') + ')' });
  }
  return out;
})()`;

const TABORDER_JS = `(() => {
  const seq = [];
  for (let i = 0; i < 14; i++) {
    const ev = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true });
    document.activeElement.dispatchEvent(ev);
    // simulation naïve : on laisse le navigateur gérer via focus suivant
    break;
  }
  return seq;
})()`;

async function collect(page, routeId, resName, theme) {
  const m = await page.evaluate(METRICS_JS);
  return { route: routeId, res: resName, theme, ...m };
}

async function shoot(page, route, resName, theme) {
  const file = path.join(CAP, `${route.id}-${resName}-${theme}.png`);
  await page.screenshot({ path: file });
  return file;
}

(async () => {
  const browser = await chromium.launch(options);
  const report = { origin: ORIGIN, fixture: 'données fictives, build dist/ du ' + fs.statSync('D:/Serveur IA/agent/web/dist/index.html').mtime.toISOString(), pages: [], interactions: [], consoleErrors: [] };

  const ctx = await browser.newContext({ viewport: { width: RES['720p'][0], height: RES['720p'][1] } });
  const page = await ctx.newPage();
  page.on('pageerror', e => report.consoleErrors.push('pageerror: ' + e.message));
  page.on('console', msg => { if (msg.type() === 'error') report.consoleErrors.push('console: ' + msg.text().slice(0, 200)); });

  // ---------- Balayage 720p clair ----------
  await page.goto(ORIGIN + '/app/', { waitUntil: 'networkidle' }).catch(() => {});
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'light'));
  for (const r of ROUTES) {
    const entry = { route: r.id, url: r.url, shots: [] };
    try {
      await page.goto(ORIGIN + r.url, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(1800);
      await page.setViewportSize({ width: RES['720p'][0], height: RES['720p'][1] });
      await page.waitForTimeout(400);
      entry.metrics = await collect(page, r.id, '720p', 'clair');
      entry.shots.push(await shoot(page, r, '720p', 'clair'));
      if (r.hi) {
        for (const resName of ['1080p', '1440p']) {
          await page.setViewportSize({ width: RES[resName][0], height: RES[resName][1] });
          await page.waitForTimeout(600);
          entry.shots.push(await shoot(page, r, resName, 'clair'));
        }
        await page.setViewportSize({ width: RES['720p'][0], height: RES['720p'][1] });
      }
    } catch (e) { entry.error = String(e).slice(0, 300); }
    report.pages.push(entry);
  }

  // ---------- Thème sombre (sous-ensemble) ----------
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'dark'));
  for (const r of ROUTES.filter(x => x.hi)) {
    const entry = { route: r.id + ' (sombre)', url: r.url, shots: [] };
    try {
      await page.goto(ORIGIN + r.url, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(1800);
      entry.metrics = await collect(page, r.id, '720p', 'sombre');
      entry.shots.push(await shoot(page, r, '720p', 'sombre'));
    } catch (e) { entry.error = String(e).slice(0, 300); }
    report.pages.push(entry);
  }
  await page.evaluate(() => localStorage.setItem('agent-ui-theme', 'light'));

  // ---------- Interactions ----------
  const inter = report.interactions;
  const step = async (name, fn) => { const r = { name }; try { Object.assign(r, await fn()); } catch (e) { r.error = String(e).slice(0, 300); } inter.push(r); };

  await page.setViewportSize({ width: RES['1080p'][0], height: RES['1080p'][1] });

  await step('projets: filtre recherche sans résultat (état vide)', async () => {
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Rechercher un projet').waitFor({ timeout: 8000 });
    await page.getByLabel('Rechercher un projet').fill('introuvable-xyz');
    await page.waitForTimeout(500);
    await page.screenshot({ path: path.join(CAP, 'inter-projets-filtre-vide.png') });
    return { mainText: (await page.locator('main').innerText()).slice(0, 300) };
  });

  await step('projets: filtres de statut', async () => {
    await page.getByLabel('Rechercher un projet').fill('');
    for (const v of ['all', 'closed', 'late', 'review']) { await page.getByLabel('État des projets').selectOption(v); await page.waitForTimeout(300); }
    await page.screenshot({ path: path.join(CAP, 'inter-projets-filtre-review.png') });
    return { count: await page.locator('.workspace-portfolio tbody tr').count() };
  });

  await step('projets: Ctrl+K ouvre la recherche', async () => {
    await page.keyboard.press('Control+k');
    await page.waitForTimeout(900);
    return { url: page.url(), shot: (await page.screenshot({ path: path.join(CAP, 'inter-ctrlk.png') }), true) };
  });

  await step('recherche: saisir une requête', async () => {
    await page.goto(ORIGIN + '/app/search', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1500);
    const input = page.getByLabel('Rechercher dans Kiara');
    await input.waitFor({ timeout: 8000 });
    await input.fill('cahier des charges');
    await page.waitForTimeout(1500);
    await page.screenshot({ path: path.join(CAP, 'inter-search-q.png') });
    return { text: (await page.locator('main').innerText()).slice(0, 300) };
  });

  await step('accès rapide (palette de commandes)', async () => {
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: 'Accès rapide' }).waitFor({ timeout: 8000 });
    await page.getByRole('button', { name: 'Accès rapide' }).click();
    await page.waitForTimeout(400);
    const dlg = page.getByRole('dialog', { name: 'Accès rapide' });
    const open = await dlg.count();
    await page.screenshot({ path: path.join(CAP, 'inter-palette.png') });
    const focusIn = await page.evaluate(() => document.activeElement && (document.activeElement.getAttribute('aria-label') || document.activeElement.textContent || '').slice(0, 60));
    await page.keyboard.press('Escape');
    await page.waitForTimeout(300);
    const focusBack = await page.evaluate(() => document.activeElement && (document.activeElement.getAttribute('aria-label') || document.activeElement.textContent || '').slice(0, 60));
    return { open, focusIn, focusBack };
  });

  await step('clavier: 12 Tab depuis le début de la page Projets', async () => {
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Rechercher un projet').waitFor({ timeout: 8000 });
    await page.evaluate(() => { document.body.focus(); });
    const seq = [];
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press('Tab');
      seq.push(await page.evaluate(() => { const a = document.activeElement; return (a.tagName + '|' + (a.getAttribute('aria-label') || a.textContent || '').trim().replace(/\s+/g, ' ')).slice(0, 70); }));
    }
    return { seq };
  });

  await step('projet: onglets principaux + sous-onglet Planning', async () => {
    await page.goto(ORIGIN + '/app/projets/erp-1/vue-ensemble', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2500);
    const tabs = await page.getByRole('tab').allInnerTexts().catch(() => []);
    await page.screenshot({ path: path.join(CAP, 'inter-projet-tabs.png') });
    const planning = page.getByRole('tab', { name: 'Planning' }).first();
    if (await planning.count()) {
      await planning.click(); await page.waitForTimeout(2000);
      await page.screenshot({ path: path.join(CAP, 'inter-projet-planning.png') });
      const sub = await page.getByRole('tab').allInnerTexts().catch(() => []);
      return { url: page.url(), tabs: tabs.slice(0, 12), sub };
    }
    return { tabs: tabs.slice(0, 12), main: (await page.locator('main').innerText()).slice(0, 200) };
  });

  await step('projet planning: ouvrir la grille Gantt (diagramme)', async () => {
    const diag = page.getByRole('tab', { name: /diagramme/i }).first();
    if (await diag.count()) { await diag.click(); await page.waitForTimeout(2500); }
    await page.screenshot({ path: path.join(CAP, 'inter-gantt.png') });
    return { url: page.url(), main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('notes: ouvrir une note (éditeur)', async () => {
    await page.goto(ORIGIN + '/app/notes', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2000);
    const noteBtn = page.getByRole('button', { name: /Note personnelle fictive/ }).first();
    const n = await page.locator('main button').count();
    if (await noteBtn.count()) { await noteBtn.click(); await page.waitForTimeout(1500); }
    await page.screenshot({ path: path.join(CAP, 'inter-notes-edition.png') });
    return { buttons: n, main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('état erreur portefeuille + réessayer', async () => {
    fs.writeFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'mode.txt'), 'error');
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(2000);
    await page.screenshot({ path: path.join(CAP, 'inter-projets-erreur.png') });
    const txt = await page.locator('main').innerText();
    const retry = page.getByRole('button', { name: 'Réessayer' });
    let recovered = false;
    if (await retry.count()) { fs.writeFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'mode.txt'), 'normal'); await retry.click(); await page.waitForTimeout(2000); recovered = (await page.getByLabel('Rechercher un projet').count()) > 0; }
    fs.writeFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'mode.txt'), 'normal');
    return { errorText: txt.slice(0, 200), recovered };
  });

  await step('état vide notes (recherche sans résultat)', async () => {
    await page.goto(ORIGIN + '/app/notes', { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1500);
    const search = page.locator('main input[type="search"], main input[placeholder], main input').first();
    if (await search.count()) { await search.fill('zzzz-introuvable'); await page.waitForTimeout(900); }
    await page.screenshot({ path: path.join(CAP, 'inter-notes-vide.png') });
    return { main: (await page.locator('main').innerText()).slice(0, 250) };
  });

  await step('sidebar repliée à 720p (bouton menu)', async () => {
    await page.setViewportSize({ width: RES['720p'][0], height: RES['720p'][1] });
    await page.goto(ORIGIN + '/app/projets', { waitUntil: 'domcontentloaded' });
    await page.getByLabel('Rechercher un projet').waitFor({ timeout: 8000 });
    const toggle = page.getByRole('button', { name: /navigation|menu/i }).first();
    if (await toggle.count()) { await toggle.click(); await page.waitForTimeout(400); await page.screenshot({ path: path.join(CAP, 'inter-sidebar-repliee.png') }); }
    // nom accessible des liens en replié
    const linkNames = await page.evaluate(() => [...document.querySelectorAll('.workspace-sidebar a')].map(a => a.getAttribute('aria-label') || a.textContent.trim()).slice(0, 12));
    return { linkNames };
  });

  await step('réglages: parcours des rubriques principales', async () => {
    await page.setViewportSize({ width: RES['1080p'][0], height: RES['1080p'][1] });
    const rubrics = ['ai', 'appearance', 'mail', 'preparation', 'memory', 'references', 'deliverables', 'documents', 'operations', 'notification-settings', 'access'];
    const out = [];
    for (const s of rubrics) {
      await page.goto(ORIGIN + '/app/settings?settings=' + s, { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(1200);
      out.push({ s, h: (await page.locator('main').innerText().catch(() => '')).slice(0, 120).replace(/\n/g, ' | ') });
    }
    return { out };
  });

  fs.writeFileSync(path.join(ROOT, 'rapport-technique.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ pages: report.pages.length, interactions: inter.map(i => i.name + (i.error ? ' [ERREUR]' : '')), consoleErrors: report.consoleErrors.slice(0, 20) }, null, 2));
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
