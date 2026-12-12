'use strict';

const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium, options } = require('../../client-qwen/browser_test_support.cjs');

const root = path.resolve(__dirname, '../../agent/web');
const sizes = [[1280, 720], [1920, 1080], [2560, 1440]];

async function recette(browser, origin, [width, height], sombre) {
  const page = await browser.newPage({ viewport: { width, height }, locale: 'fr-FR', serviceWorkers: 'block' });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === origin ? route.continue() : route.abort();
  });
  const bouton = (name, contexte = page) => contexte.getByRole('button', { name, exact: true });
  const cellule = name => page.getByRole('gridcell', { name: new RegExp(name) });
  const mesurer = () => page.evaluate(() => {
    const table = document.querySelector('.gantt-task-table tbody tr');
    const calendrier = document.querySelector('.gantt-timeline-ligne');
    return [table.getBoundingClientRect().top, calendrier.getBoundingClientRect().top];
  });
  try {
    await page.goto(`${origin}/recette-e13.html?planning=jalons-metier&theme=${sombre ? 'sombre' : 'clair'}`);
    const lignes = page.getByRole('treegrid').locator('tbody tr');
    await cellule('^PDR$').waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      'La barre de commandes déborde de la fenêtre');
    assert.equal(await lignes.count(), 14);
    assert.match(await lignes.first().innerText(), /^Réception\b/);
    assert.match(await lignes.last().innerText(), /^Clôture\b/);
    const [ligne, chronologie] = await mesurer();
    assert(Math.abs(ligne - chronologie) <= 1, 'En-têtes du tableau et du calendrier désalignés');
    await cellule('^PDR$').click();
    await bouton('Relier').click();
    assert.deepEqual(await mesurer(), [ligne, chronologie]);
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    const apercu = page.getByRole('region', { name: 'Aperçu du planning' });
    await apercu.getByText(/Relier PDR → CDR/).waitFor();
    await apercu.getByText(/PDR reste à dater/).waitFor();
    await bouton('Appliquer', apercu).click();
    await page.waitForFunction(() => document.querySelector('.gantt-workspace').dataset.revision === '2');
    await cellule('CDR').dblclick();
    const proprietes = page.getByRole('dialog');
    await bouton('Liens (1)', proprietes).click();
    await proprietes.getByText('PDR → CDR', { exact: true }).waitFor();
    await bouton('Délier', proprietes).click();
    await bouton('Appliquer', apercu).click();
    await page.waitForFunction(() => document.querySelector('.gantt-workspace').dataset.revision === '3');
    assert.equal(await page.locator('.gantt-timeline-jalon .gantt-barre').count(), 0);
    assert.deepEqual(errors, []);
    console.log(`Gantt ${width} × ${height} · ${sombre ? 'sombre' : 'clair'} · réussi`);
  } finally {
    await page.close();
  }
}

async function executer() {
  const { createServer } = await import(pathToFileURL(path.join(root, 'node_modules/vite/dist/node/index.js')));
  const server = await createServer({ root, server: { host: '127.0.0.1', port: 0 } });
  let browser;
  try {
    await server.listen();
    const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
    browser = await chromium.launch(options);
    for (const sombre of [false, true]) {
      for (const size of sizes) await recette(browser, origin, size, sombre);
    }
  } finally {
    await browser?.close();
    await server.close();
  }
}

executer().catch(error => { console.error(error.message); process.exitCode = 1; });
