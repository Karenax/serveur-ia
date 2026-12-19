'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');
const PORT = Number(fs.readFileSync(path.join(process.env.KIARA_AUDIT_STATE || __dirname, 'fixture-port.txt'), 'utf8').trim());
const ORIGIN = 'http://127.0.0.1:' + PORT;
const PAGES = ['/app/', '/app/settings?settings=appearance', '/app/projets/erp-1/vue-ensemble', '/app/mail', '/app/sources', '/app/activite?view=stats', '/app/projets/erp-1/pilotage/cdc', '/app/imports', '/app/settings?settings=documents'];
(async () => {
  const browser = await chromium.launch(options);
  const page = await (await browser.newContext({ viewport: { width: 1920, height: 1080 } })).newPage();
  for (const p of PAGES) {
    const errs = [];
    const onErr = e => errs.push(e.message);
    const onCon = m => { if (m.type() === 'error') errs.push(m.text()); };
    page.on('pageerror', onErr); page.on('console', onCon);
    await page.goto(ORIGIN + p, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(3500);
    const main = (await page.locator('main').innerText().catch(() => '')).slice(0, 150).replace(/\n/g, ' | ');
    console.log('\n=== ' + p + '\n  main: ' + main + '\n  errs: ' + [...new Set(errs)].slice(0, 4).join(' ## ').slice(0, 600));
    page.off('pageerror', onErr); page.off('console', onCon);
  }
  await browser.close();
})().catch(e => { console.error('FATAL', e); process.exit(1); });
