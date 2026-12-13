'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, options } = require('../../../client-qwen/browser_test_support.cjs');

const base = 'http://127.0.0.1:19871';
const web = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(web, 'index.html'), 'utf8')
  .replace(/<script src="(?!\/app\.js")[^"]+" defer><\/script>/g, '');
const originalToken = 'a'.repeat(43);
const currentToken = 'b'.repeat(43);

async function checkStop(browser, scenario) {
  const context = await browser.newContext({ viewport: scenario.viewport });
  const posts = [];
  const errors = [];
  let running = true;
  let pageLoads = 0;
  try {
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== base) return route.abort();

      switch (url.pathname) {
        case '/':
          return route.fulfill({ contentType: 'text/html', body: html.replace('__TOKEN__', pageLoads++ ? currentToken : originalToken) });
        case '/app.js':
          return route.fulfill({ path: path.join(web, 'app.js'), contentType: 'application/javascript' });
        case '/api/state':
          return route.fulfill({ json: {
            running, status: running ? 'pret' : 'arrete', managed: running,
            ram: { available_gib: 64, total_gib: 128, percent: 50 }, disks: [],
            active: { context: 8192, workers: 15, host: '127.0.0.1', port: 8080 },
          } });
        case '/api/stop': {
          assert.equal(request.method(), 'POST');
          assert.deepEqual(request.postDataJSON(), {});
          const token = request.headers()['x-launcher-token'];
          posts.push(token);
          if (token !== currentToken || scenario.refuseFreshToken) {
            return route.fulfill({ status: 403, json: { error: scenario.refusal } });
          }
          running = false;
          return route.fulfill({ json: { status: 'arrete' } });
        }
        case '/api/remote':
          return route.fulfill({ json: { clients: [], connection: {} } });
        case '/api/settings':
        case '/api/defaults':
          return route.fulfill({ json: { context: 8192, workers: 15, gpus: '0,1' } });
        default:
          return url.pathname.endsWith('.css')
            ? route.fulfill({ path: path.join(web, path.basename(url.pathname)), contentType: 'text/css' })
            : route.fulfill({ json: {} });
      }
    });
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base + '/#overview');
    await page.waitForFunction(() => document.getElementById('server-state').textContent === 'Prêt');
    await page.getByRole('button', { name: 'Arrêter le modèle', exact: true }).press('Enter');
    await page.waitForFunction(() => document.getElementById('toast').classList.contains('show'));
    await page.waitForFunction(stopped => document.getElementById('stop').disabled === stopped, scenario.stopped);

    assert.equal(running, !scenario.stopped);
    assert.deepEqual(posts, scenario.retried ? [originalToken, currentToken] : [originalToken]);
    assert.equal(pageLoads, scenario.retried ? 2 : 1);
    const toast = page.locator('#toast');
    if (scenario.stopped) {
      assert.equal(await toast.textContent(), 'Modèle Kiara arrêté.');
      assert.equal(await page.locator('#server-state').textContent(), 'Arrêté');
    } else {
      assert.match(await toast.getAttribute('class'), /\berror\b/);
      if (scenario.retried) assert.match(await toast.textContent(), /Rechargez la console/);
    }
    assert.deepEqual(errors, []);
  } finally {
    await context.close();
  }
}

(async () => {
  const browser = await chromium.launch(options);
  try {
    const stale = 'Rechargez la page du lanceur.';
    await checkStop(browser, { viewport: { width: 1280, height: 720 }, refusal: stale, retried: true, stopped: true });
    await checkStop(browser, { viewport: { width: 1920, height: 1080 }, refusal: stale, retried: true, stopped: false, refuseFreshToken: true });
    await checkStop(browser, { viewport: { width: 2560, height: 1440 }, refusal: 'Commande refusée depuis une autre page.', retried: false, stopped: false });
    console.log('Arrêt clavier, renouvellement du jeton et traitement des refus vérifiés.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
