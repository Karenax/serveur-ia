/* Headless checks for the embedded browser bridge, on a loopback fixture only. */
'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const net = require('node:net');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { PassThrough } = require('node:stream');
const { chromium } = require('playwright-core');
const {
  createBrowser, isPrivateAddress, launchOptionsFor, readConnectionConfig, safeName
} = require('./kiara_browser.cjs');

if (!process.env.KIARA_CHROMIUM) {
  const installed = path.join(
    process.env.LOCALAPPDATA || '',
    'ms-playwright'
  );
  const candidates = [chromium.executablePath()];
  try {
    for (const entry of fs.readdirSync(installed)) {
      if (/^chromium-\d+$/.test(entry)) {
        candidates.push(path.join(installed, entry, 'chrome-win64', 'chrome.exe'));
      }
    }
  } catch {
    /* The bundled path may be the only one. */
  }
  const found = candidates.find(candidate => candidate && fs.existsSync(candidate));
  if (found) process.env.KIARA_CHROMIUM = found;
}

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function pageHtml() {
  return `<!doctype html><html><head><meta charset="utf-8"><title>Accueil test</title></head>
<body>
<h1>Accueil</h1>
<p>Page de contrôle.</p>
<button id="action" onclick="document.title='Action faite';document.getElementById('result').textContent='action'">Action</button>
<p id="result">rien</p>
<label for="nom">Nom</label><input id="nom" placeholder="Votre nom">
<select id="choix"><option>Un</option><option>Deux</option></select>
<a id="page2" href="/page2">Page deux</a>
<a id="popup" href="/popup" target="_blank">Ouvrir</a>
<a id="download-exe" href="/download/setup.exe">Exe</a>
<a id="download-note1" href="/download/note1">Note un</a>
<a id="download-note2" href="/download/note2">Note deux</a>
<a id="download-slow" href="/download/lent">Lent</a>
<a id="redirection" href="/redirection">Redirection</a>
<a id="piege" href="#" data-kiara-ref="ref-1">Piège</a>
<label for="mdp">Mot de passe</label><input type="password" id="mdp" autocomplete="current-password">
<label for="carte">Numéro de carte</label><input id="carte" autocomplete="cc-number">
<label for="code">Code de vérification</label><input id="code" name="verification-code" autocomplete="one-time-code">
<label for="notes">Notes</label><textarea id="notes">texte-prive-textarea</textarea>
<div id="editeur" contenteditable="true">texte-prive-editeur</div>
<button id="coord" style="position:fixed;left:600px;top:20px;width:110px;height:30px" onclick="document.title='Coordonnées'">Coordonnées</button>
<div style="display:none">texte-cache-prive</div>
<div style="height:3000px"></div>
</body></html>`;
}

function fixtureServer() {
  return http.createServer((request, response) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    if (url.pathname === '/') {
      response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      response.end(pageHtml());
      return;
    }
    if (url.pathname === '/page2') {
      response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      response.end('<!doctype html><html><head><meta charset="utf-8"><title>Page deux</title></head><body><h1>Page deux</h1><button>Retour</button></body></html>');
      return;
    }
    if (url.pathname === '/popup') {
      response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      response.end('<!doctype html><html><head><meta charset="utf-8"><title>Fenêtre</title></head><body><p>Fenêtre ouverte.</p></body></html>');
      return;
    }
    if (url.pathname === '/download/setup.exe') {
      response.writeHead(200, {
        'content-type': 'application/octet-stream',
        'content-disposition': 'attachment; filename="setup.exe"'
      });
      response.end('MZfaux');
      return;
    }
    if (url.pathname === '/download/note1' || url.pathname === '/download/note2') {
      response.writeHead(200, {
        'content-type': 'text/plain',
        'content-disposition': 'attachment; filename="note.txt"'
      });
      response.end('note');
      return;
    }
    if (url.pathname === '/download/lent') {
      response.writeHead(200, {
        'content-type': 'text/plain',
        'content-disposition': 'attachment; filename="lent.txt"'
      });
      response.write('debut');
      setTimeout(() => {
        try {
          response.end('fin');
        } catch {
          /* Client gone. */
        }
      }, 4000);
      return;
    }
    if (url.pathname === '/redirection') {
      response.writeHead(302, { location: 'http://169.254.169.254/latest/meta-data/' });
      response.end('meta-data');
      return;
    }
    response.writeHead(404, { 'content-type': 'text/plain' });
    response.end('absent');
  });
}

async function waitFor(check, label, timeout = 8000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await check();
    if (value) return value;
    await sleep(100);
  }
  throw new Error('Délai dépassé : ' + label);
}

const CONNECTION_ENV = ['KIARA_BROWSER_CONNECTION', 'KIARA_BROWSER_PROXY_PORT', 'KIARA_BROWSER_PROXY_TOKEN'];

function clearConnectionEnv() {
  for (const name of CONNECTION_ENV) delete process.env[name];
}

function listen(server) {
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => resolve(server.address().port));
  });
}

function closeServer(server) {
  return new Promise(resolve => server.close(resolve));
}

function targetServer(hits) {
  return http.createServer((request, response) => {
    hits.push(request.url);
    response.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
    response.end('<!doctype html><html><head><meta charset="utf-8"><title>Page tunnel</title></head>'
      + '<body><h1>Tunnel</h1><p>Page par proxy.</p></body></html>');
  });
}

function fakeProxy({ token, targetHost, targetPort, hits, hosts, authSeen, authFailures }) {
  const expected = 'Basic ' + Buffer.from('kiara:' + token, 'utf8').toString('base64');
  const server = http.createServer((request, response) => {
    if (request.headers['proxy-authorization'] !== expected) {
      authFailures.count += 1;
      response.writeHead(407, { 'proxy-authenticate': 'Basic realm="kiara"' });
      response.end('authentification requise');
      return;
    }
    authSeen.push(request.headers['proxy-authorization']);
    let target;
    try {
      target = new URL(request.url);
    } catch {
      response.writeHead(400, { 'content-type': 'text/plain' });
      response.end('adresse invalide');
      return;
    }
    hosts.push(target.hostname);
    if (target.hostname !== targetHost) {
      response.writeHead(502, { 'content-type': 'text/plain' });
      response.end('hôte inconnu');
      return;
    }
    const upstream = http.request({
      host: '127.0.0.1',
      port: targetPort,
      method: request.method,
      path: target.pathname + target.search,
      headers: { ...request.headers, host: targetHost }
    }, upstreamResponse => {
      response.writeHead(upstreamResponse.statusCode || 502, upstreamResponse.headers);
      upstreamResponse.pipe(response);
    });
    upstream.on('error', () => {
      if (!response.headersSent) response.writeHead(502, { 'content-type': 'text/plain' });
      response.end('cible indisponible');
    });
    request.pipe(upstream);
  });
  server.on('connect', (request, socket) => socket.end('HTTP/1.1 405 Method Not Allowed\r\n\r\n'));
  return server;
}

function element(read, role, name) {
  return read.elements.find(entry => entry.role === role && entry.name === name);
}

(async () => {
  const root = path.join('D:/temp', 'kiara-browser-test-' + process.pid + '-' + Date.now());
  const profile = path.join(root, 'profil');
  const downloads = path.join(root, 'telechargements');
  const server = fixtureServer();
  let browser;
  try {
    fs.mkdirSync(root, { recursive: true });
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(0, '127.0.0.1', resolve);
    });
    const port = server.address().port;
    const origin = 'http://127.0.0.1:' + port;

    assert.equal(isPrivateAddress('127.0.0.1'), true);
    assert.equal(isPrivateAddress('10.0.0.1'), true);
    assert.equal(isPrivateAddress('169.254.169.254'), true);
    assert.equal(isPrivateAddress('192.168.1.10'), true);
    assert.equal(isPrivateAddress('::1'), true);
    assert.equal(isPrivateAddress('fd00::1'), true);
    assert.equal(isPrivateAddress('fe80::1'), true);
    assert.equal(isPrivateAddress('93.184.216.34'), false);
    assert.equal(isPrivateAddress('2606:2800:220:1:248:1893:25c8:1946'), false);
    assert.equal(safeName('setup.exe'), 'setup.exe.download');
    assert.equal(safeName('..\\..\\note.txt'), 'note.txt');

    browser = await createBrowser({
      profileDir: profile,
      downloadDir: downloads,
      isAddressAllowed: address => address === '127.0.0.1'
    });

    const initial = await browser.handle({ action: 'state' });
    assert.equal(initial.ok, true);
    assert.equal(initial.tabs.length, 1);
    assert.equal(initial.tab, initial.tabs[0].id);
    assert.deepEqual(initial.downloads, []);

    const navigated = await browser.handle({ action: 'navigate', url: origin + '/' });
    if (!navigated.ok) console.error(JSON.stringify(navigated));
    assert.equal(navigated.ok, true);
    assert.equal(navigated.url, origin + '/');
    assert.equal(navigated.title, 'Accueil test');

    const frame = await browser.handle({ action: 'frame' });
    assert.equal(frame.ok, true);
    assert.equal(typeof frame.image, 'string');
    assert.equal(Buffer.from(frame.image, 'base64').subarray(0, 2).toString('hex'), 'ffd8');
    assert.equal(frame.title, 'Accueil test');

    let read = await browser.handle({ action: 'read' });
    assert.equal(read.ok, true);
    assert.equal(read.title, 'Accueil test');
    assert(read.text.includes('Accueil'));
    assert.equal(read.text.includes('texte-cache-prive'), false);
    const actionRef = element(read, 'button', 'Action');
    const nameRef = element(read, 'textbox', 'Nom');
    const page2Ref = element(read, 'link', 'Page deux');
    const popupRef = element(read, 'link', 'Ouvrir');
    const exeRef = element(read, 'link', 'Exe');
    const note1Ref = element(read, 'link', 'Note un');
    const note2Ref = element(read, 'link', 'Note deux');
    assert(actionRef && nameRef && page2Ref && popupRef && exeRef && note1Ref && note2Ref);
    assert(read.elements.every(entry => typeof entry.ref === 'string' && entry.ref.includes('-')));

    const reread = await browser.handle({ action: 'read' });
    assert.deepEqual(reread.elements.map(entry => entry.ref), read.elements.map(entry => entry.ref));
    assert.deepEqual(reread.elements.map(entry => entry.name), read.elements.map(entry => entry.name));
    assert.equal(read.elements.some(entry => /mot de passe|carte|code/i.test(entry.name)), false);
    assert.equal(read.text.includes('texte-prive-textarea'), false);
    assert.equal(read.text.includes('texte-prive-editeur'), false);
    const plantedAttributes = await browser.context.pages()[0].evaluate(() =>
      Array.from(document.querySelectorAll('[data-kiara-ref]')).map(node => node.id)
    );
    assert.deepEqual(plantedAttributes, ['piege']);

    const filled = await browser.handle({ action: 'fill', ref: nameRef.ref, text: 'secret-prive' });
    assert.equal(filled.ok, true);
    await browser.handle({ action: 'activate', ref: nameRef.ref });
    await browser.handle({ action: 'text', text: 'ajout' });
    await browser.handle({ action: 'key', key: 'Tab' });
    const privateRead = await browser.handle({ action: 'read' });
    assert.equal(privateRead.ok, true);
    assert.equal(JSON.stringify(privateRead).includes('secret-prive'), false);
    const typed = await browser.context.pages()[0].evaluate(() => document.getElementById('nom').value);
    assert(typed.includes('secret-prive') && typed.includes('ajout'));

    await browser.context.pages()[0].evaluate(() => {
      document.getElementById('notes').value = 'saisie-manuelle-texte';
      document.getElementById('editeur').textContent = 'saisie-manuelle-editeur';
    });
    const manualRead = await browser.handle({ action: 'read' });
    assert.equal(JSON.stringify(manualRead).includes('saisie-manuelle'), false);
    const manualValues = await browser.context.pages()[0].evaluate(() => [
      document.getElementById('notes').value,
      document.getElementById('editeur').textContent
    ]);
    assert.deepEqual(manualValues, ['saisie-manuelle-texte', 'saisie-manuelle-editeur']);

    await browser.context.pages()[0].evaluate(() => document.getElementById('nom').setAttribute('type', 'password'));
    const guarded = await browser.handle({ action: 'fill', ref: nameRef.ref, text: 'x' });
    assert.equal(guarded.ok, false);
    assert.equal(guarded.error, 'Ce champ est protégé.');
    await browser.context.pages()[0].evaluate(() => document.getElementById('nom').removeAttribute('type'));

    const clicked = await browser.handle({ action: 'activate', ref: actionRef.ref });
    assert.equal(clicked.ok, true);
    assert.equal(clicked.title, 'Action faite');

    await browser.handle({ action: 'click', x: 650, y: 35 });
    assert.equal((await browser.handle({ action: 'state' })).title, 'Coordonnées');

    const wheel = await browser.handle({ action: 'wheel', dy: 300 });
    assert.equal(wheel.ok, true);
    const scroll = await browser.handle({ action: 'scroll', dy: 250 });
    assert.equal(scroll.ok, true);
    const scrollY = await browser.context.pages()[0].evaluate(() => window.scrollY);
    assert(scrollY > 0);

    const reloaded = await browser.handle({ action: 'reload' });
    assert.equal(reloaded.ok, true);
    assert.equal(reloaded.title, 'Accueil test');
    read = await browser.handle({ action: 'read' });
    const oldActionRef = element(read, 'button', 'Action').ref;

    const page2 = await browser.handle({ action: 'navigate', url: origin + '/page2' });
    assert.equal(page2.title, 'Page deux');
    const stale = await browser.handle({ action: 'activate', ref: oldActionRef });
    assert.equal(stale.ok, false);
    assert.equal(stale.error, 'Élément introuvable. Lisez de nouveau la page.');

    const back = await browser.handle({ action: 'back' });
    assert.equal(back.ok, true);
    assert.equal(back.title, 'Accueil test');
    const forward = await browser.handle({ action: 'forward' });
    assert.equal(forward.ok, true);
    assert.equal(forward.title, 'Page deux');

    const home = await browser.handle({ action: 'back' });
    assert.equal(home.title, 'Accueil test');

    const newTab = await browser.handle({ action: 'new_tab' });
    assert.equal(newTab.ok, true);
    assert.equal(newTab.tabs.length, 2);
    assert.equal(newTab.url, 'about:blank');
    const newTabId = newTab.tab;
    assert.equal(newTabId, newTab.tabs[1].id);
    await browser.handle({ action: 'navigate', url: origin + '/page2' });
    const otherRead = await browser.handle({ action: 'read' });
    const switched = await browser.handle({ action: 'switch_tab', id: home.tab });
    assert.equal(switched.ok, true);
    assert.equal(switched.url, origin + '/');
    assert.equal(switched.tab, home.tab);
    const homeRead = await browser.handle({ action: 'read' });
    const otherRefs = new Set(otherRead.elements.map(entry => entry.ref));
    assert(otherRead.elements.length > 0);
    assert(homeRead.elements.every(entry => !otherRefs.has(entry.ref)));
    const foreignRef = otherRead.elements[0].ref;
    const foreign = await browser.handle({ action: 'activate', ref: foreignRef });
    assert.equal(foreign.ok, false);
    assert.equal(foreign.error, 'Élément introuvable. Lisez de nouveau la page.');
    const closed = await browser.handle({ action: 'close_tab', id: newTabId });
    assert.equal(closed.ok, true);
    assert.equal(closed.tabs.length, 1);
    assert.equal(closed.url, origin + '/');

    read = await browser.handle({ action: 'read' });
    const openerRef = element(read, 'link', 'Ouvrir').ref;
    const popupStart = await browser.handle({ action: 'activate', ref: openerRef });
    assert.equal(popupStart.ok, true);
    const popupState = await waitFor(async () => {
      const current = await browser.handle({ action: 'state' });
      return current.tabs.length === 2 && current.tabs.some(tab => tab.title === 'Fenêtre') ? current : null;
    }, 'ouverture de la fenêtre');
    assert.equal(popupState.title, 'Fenêtre');
    const popupClosed = await browser.handle({ action: 'close_tab' });
    assert.equal(popupClosed.ok, true);
    assert.equal(popupClosed.tabs.length, 1);
    assert.equal(popupClosed.url, origin + '/');

    read = await browser.handle({ action: 'read' });
    const exe = element(read, 'link', 'Exe');
    const note1 = element(read, 'link', 'Note un');
    const note2 = element(read, 'link', 'Note deux');
    assert(exe && note1 && note2);
    await browser.handle({ action: 'activate', ref: exe.ref });
    await waitFor(async () => (await browser.handle({ action: 'state' })).downloads.length === 1, 'premier téléchargement');
    await browser.handle({ action: 'activate', ref: note1.ref });
    await waitFor(async () => (await browser.handle({ action: 'state' })).downloads.length === 2, 'deuxième téléchargement');
    await browser.handle({ action: 'activate', ref: note2.ref });
    const downloaded = await waitFor(async () => {
      const current = await browser.handle({ action: 'state' });
      return current.downloads.length === 3 ? current : null;
    }, 'troisième téléchargement');
    assert.deepEqual(downloaded.downloads.map(entry => entry.name), ['setup.exe.download', 'note.txt', 'note (1).txt']);
    const savedFiles = fs.readdirSync(downloads).filter(name => !name.startsWith('.'));
    assert.deepEqual(savedFiles.sort(), ['note (1).txt', 'note.txt', 'setup.exe.download']);
    assert.equal(fs.readFileSync(path.join(downloads, 'setup.exe.download'), 'utf8'), 'MZfaux');
    assert(savedFiles.every(name => !/\.exe$/i.test(name)));

    read = await browser.handle({ action: 'read' });
    const slow = element(read, 'link', 'Lent');
    assert(slow);
    await browser.handle({ action: 'activate', ref: slow.ref });
    const started = Date.now();
    const liveState = await browser.handle({ action: 'state' });
    const liveFrame = await browser.handle({ action: 'frame' });
    const liveRead = await browser.handle({ action: 'read' });
    assert.equal(liveState.ok, true);
    assert.equal(liveFrame.ok, true);
    assert.equal(liveRead.ok, true);
    assert(Date.now() - started < 2500, 'état, image et lecture ne doivent pas attendre le téléchargement');
    const slowDone = await waitFor(async () => {
      const current = await browser.handle({ action: 'state' });
      return current.downloads.length === 4 ? current : null;
    }, 'téléchargement lent', 20000);
    assert.equal(slowDone.downloads[3].name, 'lent.txt');
    assert.equal(fs.readFileSync(path.join(downloads, 'lent.txt'), 'utf8'), 'debutfin');

    const redirect = await browser.handle({ action: 'navigate', url: origin + '/redirection' });
    assert.equal(redirect.ok, false);
    assert(/refus/i.test(redirect.error));
    const redirectState = await browser.handle({ action: 'state' });
    assert.equal(/169\.254|meta-data/.test(redirectState.url), false);
    const redirectRead = await browser.handle({ action: 'read' });
    assert.equal(redirectRead.ok, true);
    assert.equal(redirectRead.text.includes('meta-data'), false);

    const beforeRefusals = (await browser.handle({ action: 'state' })).url;
    const refusals = [
      'http://localhost:' + port + '/',
      'http://127.0.0.2:' + port + '/',
      'http://10.0.0.1/',
      'http://169.254.169.254/latest/meta-data/',
      'http://[::1]:' + port + '/',
      'http://metadata.google.internal/',
      'file:///C:/Windows/win.ini',
      'javascript:alert(1)',
      'http://utilisateur:motdepasse@example.com/'
    ];
    for (const url of refusals) {
      const refused = await browser.handle({ action: 'navigate', url });
      assert.equal(refused.ok, false, 'refus attendu pour ' + url);
      assert.equal(typeof refused.error, 'string');
      assert(/refus|autoris|invalide/i.test(refused.error));
    }
    const afterRefusals = await browser.handle({ action: 'state' });
    assert.equal(afterRefusals.url, beforeRefusals);

    const input = new PassThrough();
    const output = new PassThrough();
    output.setEncoding('utf8');
    let text = '';
    output.on('data', chunk => { text += chunk; });
    const served = browser.serve(input, output);
    input.write(JSON.stringify({ action: 'state' }) + '\n');
    input.write('{pas du json}\n');
    input.write(JSON.stringify({ action: 'inconnue' }) + '\n');
    input.write(JSON.stringify({ action: 'state' }) + '\n');
    input.end();
    await served;
    const lines = text.trim().split('\n').map(line => JSON.parse(line));
    assert.equal(lines.length, 4);
    assert.equal(lines[0].ok, true);
    assert.equal(lines[1].ok, false);
    assert.equal(lines[1].error, 'Requête invalide.');
    assert.equal(lines[2].ok, false);
    assert.equal(lines[2].error, 'Action inconnue.');
    assert.equal(lines[3].ok, true);
    assert(lines.every(line => typeof line.ok === 'boolean'));
    browser = null;

    /* --- Mode WireGuard : proxy HTTP factice sur la boucle locale, aucun réseau réel. --- */
    clearConnectionEnv();
    const token = crypto.randomBytes(32).toString('base64url');
    const wrongToken = crypto.randomBytes(32).toString('base64url');
    assert.equal(token.length, 43);

    const cfg = suffix => ({
      profileDir: path.join(root, 'profil-' + suffix),
      downloadDir: path.join(root, 'telechargements-' + suffix)
    });

    clearConnectionEnv();
    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    await assert.rejects(createBrowser(cfg('cfg1')), /Configuration du tunnel incomplète/);
    assert.equal(process.env.KIARA_BROWSER_CONNECTION, undefined);

    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    process.env.KIARA_BROWSER_PROXY_PORT = '3128';
    await assert.rejects(createBrowser(cfg('cfg2')), /incomplète/);

    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    delete process.env.KIARA_BROWSER_PROXY_PORT;
    process.env.KIARA_BROWSER_PROXY_TOKEN = token;
    await assert.rejects(createBrowser(cfg('cfg3')), /incomplète/);

    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    process.env.KIARA_BROWSER_PROXY_PORT = '3128';
    process.env.KIARA_BROWSER_PROXY_TOKEN = 'trop-court';
    await assert.rejects(createBrowser(cfg('cfg4')), /Configuration du tunnel invalide/);
    assert.equal(process.env.KIARA_BROWSER_PROXY_TOKEN, undefined);

    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    process.env.KIARA_BROWSER_PROXY_PORT = 'abc';
    process.env.KIARA_BROWSER_PROXY_TOKEN = token;
    await assert.rejects(createBrowser(cfg('cfg5')), /Configuration du tunnel invalide/);

    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    process.env.KIARA_BROWSER_PROXY_PORT = '70000';
    process.env.KIARA_BROWSER_PROXY_TOKEN = token;
    await assert.rejects(createBrowser(cfg('cfg6')), /Configuration du tunnel invalide/);

    process.env.KIARA_BROWSER_CONNECTION = 'direct';
    process.env.KIARA_BROWSER_PROXY_PORT = '3128';
    await assert.rejects(createBrowser(cfg('cfg7')), /incomplète/);
    assert.equal(process.env.KIARA_BROWSER_PROXY_PORT, undefined);

    process.env.KIARA_BROWSER_CONNECTION = 'autre';
    process.env.KIARA_BROWSER_PROXY_PORT = '3128';
    process.env.KIARA_BROWSER_PROXY_TOKEN = token;
    await assert.rejects(createBrowser(cfg('cfg8')), /Mode de connexion inconnu/);
    assert.equal(process.env.KIARA_BROWSER_PROXY_TOKEN, undefined);

    clearConnectionEnv();
    assert.deepEqual(readConnectionConfig({}), { mode: 'direct' });
    assert.throws(() => readConnectionConfig({ KIARA_BROWSER_CONNECTION: 'direct', KIARA_BROWSER_PROXY_TOKEN: token }));
    assert.throws(() => readConnectionConfig({ KIARA_BROWSER_CONNECTION: 'wireguard', KIARA_BROWSER_PROXY_PORT: '3128' }));
    assert.throws(() => readConnectionConfig({
      KIARA_BROWSER_CONNECTION: 'wireguard',
      KIARA_BROWSER_PROXY_PORT: '3128',
      KIARA_BROWSER_PROXY_TOKEN: crypto.randomBytes(31).toString('base64url')
    }));
    assert.deepEqual(readConnectionConfig({
      KIARA_BROWSER_CONNECTION: 'wireguard',
      KIARA_BROWSER_PROXY_PORT: '3128',
      KIARA_BROWSER_PROXY_TOKEN: token
    }), { mode: 'wireguard', port: 3128, token });

    const wgOptions = launchOptionsFor({ mode: 'wireguard', port: 3128, token }, 0);
    assert.equal(wgOptions.proxy.server, 'http://127.0.0.1:3128');
    assert.equal(wgOptions.proxy.username, 'kiara');
    assert.equal(wgOptions.proxy.password, token);
    assert.equal(wgOptions.proxy.bypass, '<-loopback>');
    const resolverRule = wgOptions.args.find(arg => arg.startsWith('--host-resolver-rules='));
    assert(resolverRule && resolverRule.includes('MAP * ~NOTFOUND') && resolverRule.includes('EXCLUDE 127.0.0.1'));
    assert(wgOptions.args.includes('--disable-quic'));
    assert(wgOptions.args.some(arg => /webrtc-ip-handling-policy=disable_non_proxied_udp/.test(arg)));
    assert.equal(wgOptions.args.some(arg => /direct:\/\/|no-proxy-server/i.test(arg)), false);
    const directOptions = launchOptionsFor({ mode: 'direct' }, 4321);
    assert.equal(directOptions.proxy.server, 'http://127.0.0.1:4321');
    assert.equal(directOptions.proxy.username, undefined);
    assert.deepEqual(directOptions.args, ['--disable-quic']);

    const spare = net.createServer();
    const sparePort = await listen(spare);
    await closeServer(spare);
    process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
    process.env.KIARA_BROWSER_PROXY_PORT = String(sparePort);
    process.env.KIARA_BROWSER_PROXY_TOKEN = token;
    await assert.rejects(createBrowser(cfg('cfg9')), /Tunnel Kiara indisponible/);

    const targetHits = [];
    const target = targetServer(targetHits);
    const targetPort = await listen(target);
    const hosts = [];
    const authSeen = [];
    const authFailures = { count: 0 };
    const proxy = fakeProxy({
      token, targetHost: 'kiara.test', targetPort, hits: targetHits, hosts, authSeen, authFailures
    });
    const proxyPort = await listen(proxy);
    let resolved = 0;
    const resolveHost = async () => {
      resolved += 1;
      throw new Error('résolution locale interdite');
    };
    try {
      process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
      process.env.KIARA_BROWSER_PROXY_PORT = String(proxyPort);
      process.env.KIARA_BROWSER_PROXY_TOKEN = token;
      browser = await createBrowser({ ...cfg('wg'), resolveHost });
      assert.equal(process.env.KIARA_BROWSER_PROXY_TOKEN, undefined);
      assert.equal(process.env.KIARA_BROWSER_CONNECTION, undefined);
      const wgUrl = 'http://kiara.test:' + targetPort + '/';
      const navigatedWg = await browser.handle({ action: 'navigate', url: wgUrl });
      if (!navigatedWg.ok) console.error(JSON.stringify(navigatedWg));
      assert.equal(navigatedWg.ok, true);
      assert.equal(navigatedWg.title, 'Page tunnel');
      const readWg = await browser.handle({ action: 'read' });
      assert.equal(readWg.text.includes('Page par proxy.'), true);
      assert(authSeen.length >= 1);
      assert.equal(authSeen[0], 'Basic ' + Buffer.from('kiara:' + token, 'utf8').toString('base64'));
      assert(hosts.includes('kiara.test'));
      assert(targetHits.length >= 1);
      assert.equal(resolved, 0, 'aucune résolution DNS côté client');
      const refusedWg = await browser.handle({ action: 'navigate', url: 'http://127.0.0.1:' + targetPort + '/' });
      assert.equal(refusedWg.ok, false);
      assert(/refus/i.test(refusedWg.error));
      assert.equal(resolved, 0);
      await browser.close();
      browser = null;

      process.env.KIARA_BROWSER_CONNECTION = 'wireguard';
      process.env.KIARA_BROWSER_PROXY_PORT = String(proxyPort);
      process.env.KIARA_BROWSER_PROXY_TOKEN = wrongToken;
      browser = await createBrowser({ ...cfg('wg-refus'), resolveHost });
      const hitsBefore = targetHits.length;
      const authFailuresBefore = authFailures.count;
      const denied = await browser.handle({ action: 'navigate', url: wgUrl });
      assert.equal(denied.ok, false);
      assert(/tunnel/i.test(denied.error));
      assert(authFailures.count > authFailuresBefore, 'le proxy reçoit une authentification refusée');
      assert.equal(targetHits.length, hitsBefore, 'aucun repli direct vers la cible');
      assert.equal(resolved, 0);
    } finally {
      if (browser) await browser.close().catch(() => {});
      browser = null;
      clearConnectionEnv();
      await closeServer(proxy);
      await closeServer(target);
    }

    clearConnectionEnv();
    const cli = spawn(process.execPath, [
      path.join(__dirname, 'kiara_browser.cjs'),
      path.join(root, 'profil-cli'),
      path.join(root, 'telechargements-cli')
    ], { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
    let cliStdout = '';
    cli.stdout.on('data', chunk => { cliStdout += chunk.toString(); });
    cli.stdin.end(JSON.stringify({ action: 'state' }) + '\n' + JSON.stringify({ action: 'close' }) + '\n');
    const exitCode = await new Promise(resolve => {
      cli.once('exit', resolve);
      cli.once('error', () => resolve(-1));
    });
    assert.equal(exitCode, 0);
    const cliLines = cliStdout.trim().split('\n').map(line => JSON.parse(line));
    assert.equal(cliLines.length, 2);
    assert.equal(cliLines[0].ok, true);
    assert.equal(cliLines[1].ok, true);

    console.log(JSON.stringify({ ok: true, port }));
  } finally {
    if (browser) await browser.close().catch(() => {});
    await new Promise(resolve => server.close(resolve));
    if (root.startsWith(path.resolve('D:/temp'))) fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
