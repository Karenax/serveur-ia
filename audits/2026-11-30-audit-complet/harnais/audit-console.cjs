/* Audit visuel de la console du lanceur (lanceur/web) avec données fictives. */
'use strict';
const fs = require('fs');
const path = require('path');
const http = require('http');
const assert = require('node:assert/strict');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');

const WEB = path.resolve(__dirname, '../../../lanceur/web');
const ROOT = process.env.KIARA_AUDIT_OUTPUT || path.resolve(__dirname, '..');
const CAP = path.join(ROOT, 'captures-console');
fs.mkdirSync(CAP, { recursive: true });
const METRICS_JS = fs.readFileSync(path.join(__dirname, 'metrics.js'), 'utf8').replace(/^module\.exports = /, '').replace(/;\s*$/, '');

const now = new Date().toISOString();
const state = {
  status: 'pret', error: '', running: true, managed: true,
  health: { loaded: true, model: 'strata-fictif' },
  elapsed_seconds: 3600,
  ram: { total_gib: 64, available_gib: 40, percent: 37 },
  gpus: [{ name: 'RTX 4080 fictive', total_mib: 16384, used_mib: 8192, utilization: 50, temperature: 55 }],
  disks: [{ name: 'C:', read_mib_s: 12.5, write_mib_s: 3.1 }, { name: 'D:', read_mib_s: 40, write_mib_s: 22 }],
  lan_ips: ['192.168.1.42'],
  chat_url: 'http://127.0.0.1:8080/', api_url: 'http://127.0.0.1:8080/v1',
  active: { context: 393216, workers: 15, history: 8192, mtp: true, draft: 'DFlash2', host: '127.0.0.1', port: 8080 },
  logs: '12:00:01 modèle chargé\n12:00:02 15 workers actifs\n12:00:03 santé OK',
  queue: { pending: 1, running: 0, done_today: 12 },
  operations: { backups: { last_success: now, next: now, archives: 5 } },
  diagnostics: { workspace: { requests: 120, errors: 0 }, recent: [] },
};

const handlers = [];
const on = (re, fn) => handlers.push({ re, fn });
on(/^\/api\/state$/, () => state);
const settings = {gpus:'0',context:393216,workers:15,host:'127.0.0.1',port:8080,model_name:'strata-fictif',history_enabled:true,history_slots:8192,mtp_enabled:true};
on(/^\/api\/settings$/, () => settings);
on(/^\/api\/defaults$/, () => settings);
on(/^\/api\/remote$/, () => ({ enabled: true, public_ip: '203.0.113.10', connection: {public_host:'serveur-fictif.example',listen_port:51820,compiled:true}, gateway_available:true, clients: [] }));
on(/^\/api\/devices$/, () => ({ clients: [
  { id: 'a1b2c3d4e5f60001', label: 'PC de Fred fictif', kind: 'windows', created_at: now, last_seen: now, storage_mb: 120, projects: 3, role: 'owner', revoked: false },
  { id: 'a1b2c3d4e5f60002', label: 'Téléphone fictif', kind: 'android', created_at: now, last_seen: now, storage_mb: 40, projects: 1, role: 'reader', revoked: false },
], devices: [] }));
on(/^\/api\/backups$/, () => ({ config: { hour: 3, frequency: 'daily', directory: 'D:/Sauvegardes', retention: {daily:14,weekly:4,monthly:6}, destination:'D:/Sauvegardes', time:'03:00', enabled:true }, catalog: [
  { id:'audit-1', file:'D:/Fictif/kiara-2026-11-29-fictif.zip', kind:'manual', created_at:now, size:2_500_000_000, verified:true },
  { id:'audit-2', file:'D:/Fictif/kiara-2026-11-28-fictif.zip', kind:'automatic', created_at:now, size:2_400_000_000, verified:true },
], last_success: now, next: now, status: 'ok' }));
on(/^\/api\/maintenance$/, () => ({ restorations: [], in_progress: false }));
on(/^\/api\/inventory$/, () => ({ models: [{ name: 'strata-fictif.gguf', bytes: 8_000_000_000 }], packs: [] }));
on(/^\/api\/clients\/activity/, () => ({ period: '28j', points: [{ day: '2026-11-29', connections: 12, minutes: 340 }], total_connections: 120 }));
on(/^\/api\/voice$/, () => ({ enabled: true, voice: 'Tiphaine', status: 'actif' }));
on(/^\/api\/operations$/, () => state.operations);
on(/^\/api\/project-service/, () => ({ running: true, port: 8090, projects: 11 }));
on(/^\/api\/notifications/, () => ({ items: [{ id: 'n1', kind: 'backup', message: 'Sauvegarde fictive terminée', read: false, at: now }], unread: 1 }));
on(/^\/api\/knowledge$/, () => ({engine:{status:'pret',enabled:true},index:{indexed:2,entries:2,personal:1,project:1}}));
on(/^\/api\/workspace/, () => ({ usage: { used_mb: 512, quota_mb: 2048 }, clients: [] }));
on(/^\/api\//, () => ({}));

const server = http.createServer((req, res) => {
  const u = new URL(req.url, 'http://localhost');
  for (const h of handlers) {
    const m = h.re.exec(u.pathname);
    if (m && req.method === 'GET') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(JSON.stringify(h.fn(m))); }
  }
  if (req.method === 'POST') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end('{"ok":true}'); }
  let f = u.pathname === '/' ? 'index.html' : u.pathname.slice(1);
  const fp = path.join(WEB, f);
  if (!fs.existsSync(fp) || fs.statSync(fp).isDirectory()) { res.writeHead(404); return res.end(); }
  let data = fs.readFileSync(fp);
  if (f === 'index.html') data = Buffer.from(data.toString('utf8').replace('__TOKEN__', 'jeton-fictif').replace('__PROJECT_SERVICE_ENDPOINT__', '/api/project-service'));
  const ext = path.extname(fp);
  res.writeHead(200, { 'Content-Type': ext === '.html' ? 'text/html; charset=utf-8' : ext === '.css' ? 'text/css' : 'application/javascript' });
  res.end(data);
});

const RES = { '720p': [1280, 720], '1080p': [1920, 1080], '1440p': [2560, 1440] };

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch(options);
  const report = { origin, tabs: [], errors: [] };
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
  page.on('pageerror', e => report.errors.push(e.message.slice(0, 160)));
  await page.goto(origin + '/', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  if (process.argv.includes('--corrections')) {
    report.corrections = [];
    let missingVram = false;
    let backupFails = true;
    await page.route('**/api/state', route => route.fulfill({json: missingVram ? {...state,gpus:[{name:'GPU fictif sans mesure'}]} : state}));
    await page.route('**/api/backups/create', route => backupFails
      ? route.fulfill({status:400,json:{error:'Cannot read properties of undefined'}})
      : route.fulfill({json:{message:'Sauvegarde fictive démarrée.'}}));
    for(const theme of ['light','dark']) for(const [resolution,[width,height]] of Object.entries(RES)) {
      await page.setViewportSize({width,height});
      await page.getByRole('combobox',{name:'Thème de la console'}).selectOption(theme);
      await page.locator('[data-tab="overview"]').click();
      missingVram = true;
      await page.evaluate(()=>refresh());
      await page.waitForFunction(()=>document.querySelector('#gpu-value').textContent==='—');
      assert.doesNotMatch(await page.locator('#gpu-lines').textContent(),/NaN|undefined/);
      await page.locator('#toast.show').waitFor({state:'hidden'});
      await page.screenshot({path:path.join(CAP,'vram-absente-'+resolution+'-'+theme+'.png')});
      missingVram = false;
      await page.evaluate(()=>refresh());
      await page.waitForFunction(()=>document.querySelector('#gpu-value').textContent==='8 / 16 Go');
      await page.locator('[data-tab="backup"]').click();
      const input = page.locator('#backup-now-secret');
      const save = page.locator('#backup-create-now');
      backupFails = true;
      await input.fill('phrase de recette fictive');
      await save.click();
      await page.waitForFunction(()=>document.querySelector('#toast').textContent.includes('La sauvegarde n’a pas démarré'));
      assert.equal(await input.inputValue(), 'phrase de recette fictive');
      await page.screenshot({path:path.join(CAP,'erreur-sauvegarde-'+resolution+'-'+theme+'.png')});
      backupFails = false;
      await save.click();
      await page.waitForFunction(()=>document.querySelector('#toast').textContent==='Sauvegarde fictive démarrée.');
      assert.equal(await input.inputValue(), '');
      report.corrections.push({resolution,theme,vramFallback:true,backupRetry:true});
    }
    fs.writeFileSync(path.join(ROOT,'verifications-console.json'),JSON.stringify(report.corrections,null,2));
    console.log(JSON.stringify(report.corrections));
    await browser.close();
    server.close();
    return;
  }
  const tabs = await page.locator('[data-tab]').allInnerTexts();
  for (const theme of ['light', 'dark']) {
    await page.evaluate(t => { document.documentElement.dataset.theme = t; }, theme);
    for (const tab of tabs) {
      const name = tab.trim().replace(/\s+/g, '-').toLowerCase().slice(0, 24);
      const entry = { tab, theme };
      try {
        await page.locator('[data-tab]', { hasText: tab }).first().click();
        await page.waitForTimeout(1200);
        entry.metrics = await page.evaluate(METRICS_JS);
        await page.setViewportSize({ width: 1280, height: 720 });
        await page.waitForTimeout(300);
        await page.screenshot({ path: path.join(CAP, `console-${name}-${theme}-720p.png`) });
        await page.setViewportSize({ width: RES['1080p'][0], height: RES['1080p'][1] });
        await page.waitForTimeout(400);
        await page.screenshot({ path: path.join(CAP, `console-${name}-${theme}-1080p.png`) });
        await page.setViewportSize({ width: RES['1440p'][0], height: RES['1440p'][1] });
        await page.waitForTimeout(400);
        await page.screenshot({ path: path.join(CAP, `console-${name}-${theme}-1440p.png`) });
      } catch (e) { entry.error = String(e).slice(0, 150); }
      report.tabs.push(entry);
    }
  }
  fs.writeFileSync(path.join(ROOT, 'rapport-console.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ tabs: report.tabs.map(t => t.tab + '/' + t.theme + (t.error ? ' [ERR]' : '')), errors: report.errors.slice(0, 8) }, null, 2));
  await browser.close();
  server.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
