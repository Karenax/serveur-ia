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
  const etatChronologie = () => page.evaluate(() => {
    const scroller = document.querySelector('.gantt-timeline-scroll');
    const contenu = document.querySelector('.gantt-timeline-contenu');
    return {
      echelle: contenu.getBoundingClientRect().width,
      scrollLeft: scroller.scrollLeft,
      scrollTop: scroller.scrollTop,
    };
  });
  try {
    const theme = sombre ? 'sombre' : 'clair';
    await page.goto(`${origin}/recette-e13.html?planning=grand&n=100&theme=${theme}`);
    await cellule('Tâche 1$').waitFor();

    // Volet des tâches : largeur de repos, colonnes de dates masquées par défaut.
    const largeurVolet = (await page.locator('.gantt-volet-gauche').boundingBox()).width;
    assert.ok(Math.abs(largeurVolet - 260) <= 20,
      `Largeur du volet gauche inattendue (${width} × ${height}, ${largeurVolet}px)`);
    const enteteDebut = page.getByRole('columnheader', { name: /Début/ });
    const enteteFin = page.getByRole('columnheader', { name: /Fin/ });
    assert.equal(await enteteDebut.count(), 0, 'La colonne Début est affichée par défaut');
    assert.equal(await enteteFin.count(), 0, 'La colonne Fin est affichée par défaut');

    // Le menu Colonnes coche les dates, puis les masque de nouveau.
    const menuColonnes = page.locator('.gantt-columns');
    await menuColonnes.locator('summary').click();
    const caseDebut = menuColonnes.getByRole('checkbox', { name: 'Début', exact: true });
    const caseFin = menuColonnes.getByRole('checkbox', { name: 'Fin', exact: true });
    assert.equal(await caseDebut.isChecked(), false, 'La case Début devrait être décochée');
    assert.equal(await caseFin.isChecked(), false, 'La case Fin devrait être décochée');
    await caseDebut.click();
    await enteteDebut.waitFor();
    await caseFin.click();
    await enteteFin.waitFor();
    await caseDebut.click();
    await enteteDebut.waitFor({ state: 'detached' });
    await caseFin.click();
    await enteteFin.waitFor({ state: 'detached' });
    await menuColonnes.locator('summary').click();

    // Le séparateur de la colonne des tâches se règle au clavier et se rétablit.
    const separateur = page.getByRole('separator', { name: 'Largeur de la liste des tâches' });
    const largeurListe = Number(await separateur.getAttribute('aria-valuenow'));
    await separateur.focus();
    await page.keyboard.press('ArrowRight');
    assert.equal(Number(await separateur.getAttribute('aria-valuenow')), largeurListe + 20,
      'La flèche droite n’élargit pas la liste des tâches');
    await page.keyboard.press('ArrowLeft');
    assert.equal(Number(await separateur.getAttribute('aria-valuenow')), largeurListe,
      'La flèche gauche ne rétablit pas la largeur de la liste des tâches');

    await bouton('Jour').click();
    assert.equal(await bouton('Zoomer').getAttribute('aria-disabled'), 'true');
    const [premiereTache, premiereBarre] = await mesurer();
    assert.ok(Math.abs(premiereTache - premiereBarre) <= 1, 'Les lignes sont désalignées au zoom Jour');
    const barre = await page.evaluate(() => {
      const scroller = document.querySelector('.gantt-timeline-scroll');
      const table = document.querySelector('.gantt-table-scroll--split');
      scroller.scrollLeft = 2200;
      scroller.focus();
      return {
        focus: document.activeElement === scroller,
        hauteur: scroller.offsetHeight - scroller.clientHeight,
        visible: scroller.getBoundingClientRect().bottom <= innerHeight,
        alignement: table.getBoundingClientRect().bottom - scroller.getBoundingClientRect().bottom,
      };
    });
    assert.ok(barre.focus, 'Le calendrier n’est pas accessible au clavier');
    assert.ok(barre.visible && barre.hauteur >= 12,
      `La barre horizontale doit rester visible et saisissable (${width} × ${height}, ${barre.hauteur}px)`);
    assert.ok(Math.abs(barre.alignement) <= 1, 'Les deux volets n’utilisent pas la même hauteur');
    const avantClavier = await etatChronologie();
    await page.keyboard.press('ArrowRight');
    const apresClavier = await etatChronologie();
    assert.ok(apresClavier.scrollLeft > avantClavier.scrollLeft, 'La flèche droite ne déplace pas la chronologie');
    assert.equal(apresClavier.scrollTop, avantClavier.scrollTop,
      'Le défilement horizontal déplace aussi la vue verticale');
    await bouton('Dézoomer').click();
    assert.equal(await bouton('Semaine').getAttribute('aria-pressed'), 'true');
    const semaine = await etatChronologie();
    assert(semaine.echelle < avantClavier.echelle, 'Dézoomer ne réduit pas l’échelle');
    assert(semaine.scrollLeft > 0, 'Dézoomer renvoie au début de la période');
    await bouton('Zoomer').click();
    assert.equal(await bouton('Jour').getAttribute('aria-pressed'), 'true');
    assert.equal((await etatChronologie()).echelle, avantClavier.echelle);
    await bouton('Ajuster l’échelle').click();
    assert.equal((await etatChronologie()).scrollLeft, 0);

    await page.goto(`${origin}/recette-e13.html?planning=jalons-metier&theme=${theme}`);
    const lignes = page.getByRole('treegrid').locator('tbody tr');
    await cellule('^PDR$').waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      'La barre de commandes déborde de la fenêtre');
    assert.equal(await lignes.count(), 14);
    assert.match(await lignes.first().innerText(), /^Réception\b/);
    assert.match(await lignes.last().innerText(), /^Clôture\b/);
    const [ligne, chronologie] = await mesurer();
    assert(Math.abs(ligne - chronologie) <= 1,
      `En-têtes du tableau et du calendrier désalignés (${width} × ${height}, ${ligne} / ${chronologie})`);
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
    browser = await chromium.launch({ ...options, ignoreDefaultArgs: ['--hide-scrollbars'] });
    for (const sombre of [false, true]) {
      for (const size of sizes) await recette(browser, origin, size, sombre);
    }
  } finally {
    await browser?.close();
    await server.close();
  }
}

executer().catch(error => { console.error(error.stack); process.exitCode = 1; });
