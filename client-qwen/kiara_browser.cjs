/* Kiara embedded browser: strict NDJSON bridge over a headless Playwright page. */
'use strict';

const fs = require('node:fs');
const fsp = fs.promises;
const path = require('node:path');
const dns = require('node:dns');
const http = require('node:http');
const net = require('node:net');
const { StringDecoder } = require('node:string_decoder');
const { chromium } = require('playwright-core');

const VIEWPORT = { width: 1280, height: 800 };
const MAX_TEXT = 200000;
const MAX_ELEMENTS = 500;
const ACTION_TIMEOUT = 15000;
const CLOSE_FLUSH_TIMEOUT = 3000;
const DOWNLOAD_EXTENSIONS = new Set([
  '.exe', '.msi', '.msp', '.bat', '.cmd', '.com', '.scr', '.pif', '.ps1', '.psm1',
  '.vbs', '.vbe', '.js', '.jse', '.wsf', '.wsh', '.hta', '.cpl', '.dll', '.jar',
  '.lnk', '.reg', '.application', '.gadget', '.msc', '.sh', '.bash', '.zsh', '.py',
  '.pyw', '.apk', '.appimage', '.deb', '.rpm', '.dmg', '.pkg', '.sys', '.drv',
  '.ocx', '.url', '.scf', '.inf', '.ins', '.isp'
]);
const INTERNAL_SUFFIXES = ['.localhost', '.local', '.internal', '.lan', '.home.arpa'];
const INTERNAL_NAMES = new Set([
  'localhost', 'metadata', 'metadata.google.internal', 'instance-data',
  'instance-data.ec2.internal', 'metadata.azure.internal'
]);

const PROXY_TOKEN_PATTERN = /^[A-Za-z0-9_-]{43}$/;
const TUNNEL_REFUSED = 'Cette adresse interne est refusée.';
const TUNNEL_UNAVAILABLE = 'Tunnel Kiara indisponible : vérifiez le service WireGuard et le port du proxy.';
const TUNNEL_FAILED = 'Le tunnel sécurisé Kiara ne répond pas.';

class BrowserError extends Error {}

function fail(message) {
  throw new BrowserError(message);
}

/* Reads the connection mode once, then removes the proxy secret from the environment. */
function readConnectionConfig(env = process.env) {
  const rawMode = env.KIARA_BROWSER_CONNECTION;
  const rawPort = env.KIARA_BROWSER_PROXY_PORT;
  const rawToken = env.KIARA_BROWSER_PROXY_TOKEN;
  delete env.KIARA_BROWSER_CONNECTION;
  delete env.KIARA_BROWSER_PROXY_PORT;
  delete env.KIARA_BROWSER_PROXY_TOKEN;
  const mode = rawMode === undefined || rawMode === '' ? 'direct' : rawMode;
  if (mode !== 'direct' && mode !== 'wireguard') fail('Mode de connexion inconnu.');
  const hasPort = rawPort !== undefined && rawPort !== '';
  const hasToken = rawToken !== undefined && rawToken !== '';
  if (mode === 'direct') {
    if (hasPort || hasToken) fail('Configuration du tunnel incomplète.');
    return { mode: 'direct' };
  }
  if (!hasPort || !hasToken) fail('Configuration du tunnel incomplète.');
  const port = /^\d+$/.test(String(rawPort)) ? Number(rawPort) : NaN;
  if (!Number.isInteger(port) || port < 1 || port > 65535) fail('Configuration du tunnel invalide.');
  if (typeof rawToken !== 'string' || !PROXY_TOKEN_PATTERN.test(rawToken)) fail('Configuration du tunnel invalide.');
  if (Buffer.from(rawToken, 'base64url').length !== 32) fail('Configuration du tunnel invalide.');
  return { mode: 'wireguard', port, token: rawToken };
}

function launchOptionsFor(connection, guardPort) {
  if (connection.mode === 'wireguard') {
    return {
      proxy: {
        server: 'http://127.0.0.1:' + connection.port,
        username: 'kiara',
        password: connection.token,
        bypass: '<-loopback>'
      },
      args: [
        '--disable-quic',
        '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
        '--force-webrtc-ip-handling-policy=disable_non_proxied_udp',
        '--webrtc-ip-handling-policy=disable_non_proxied_udp'
      ]
    };
  }
  return {
    proxy: {
      server: 'http://127.0.0.1:' + guardPort,
      bypass: '<-loopback>'
    },
    args: ['--disable-quic']
  };
}

function probeProxyPort(port, timeout = 2000) {
  return new Promise(resolve => {
    const socket = net.connect({ host: '127.0.0.1', port });
    let settled = false;
    const done = reachable => {
      if (settled) return;
      settled = true;
      socket.removeAllListeners();
      socket.on('error', () => {});
      socket.destroy();
      resolve(reachable);
    };
    socket.setTimeout(timeout);
    socket.once('connect', () => done(true));
    socket.once('timeout', () => done(false));
    socket.once('error', () => done(false));
  });
}

function delay(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function normalizeHost(hostname) {
  let host = String(hostname || '').toLowerCase();
  if (host.startsWith('[') && host.endsWith(']')) host = host.slice(1, -1);
  return host.replace(/\.$/, '');
}

function ipv4Number(value) {
  const parts = String(value).split('.').map(Number);
  if (parts.length !== 4 || parts.some(part => !Number.isInteger(part) || part < 0 || part > 255)) return null;
  return ((parts[0] << 24) | (parts[1] << 16) | (parts[2] << 8) | parts[3]) >>> 0;
}

function ipv4FromNumber(value) {
  return [24, 16, 8, 0].map(shift => (value >>> shift) & 255).join('.');
}

function isPrivateIPv4(value) {
  const number = ipv4Number(value);
  if (number === null) return true;
  const first = (number >>> 24) & 255;
  const second = (number >>> 16) & 255;
  const third = (number >>> 8) & 255;
  if (first === 0 || first === 10 || first === 127) return true;
  if (first === 169 && second === 254) return true;
  if (first === 172 && second >= 16 && second <= 31) return true;
  if (first === 192 && second === 168) return true;
  if (first === 100 && second >= 64 && second <= 127) return true;
  if (first === 192 && second === 0 && (third === 0 || third === 2)) return true;
  if (first === 198 && (second === 18 || second === 19)) return true;
  if (first === 198 && second === 51 && third === 100) return true;
  if (first === 203 && second === 0 && third === 113) return true;
  if (first === 192 && second === 88 && third === 99) return true;
  if (first >= 224) return true;
  return false;
}

function expandIPv6(value) {
  let address = String(value).toLowerCase();
  if (address.includes('.')) {
    const colon = address.lastIndexOf(':');
    const ipv4 = address.slice(colon + 1);
    const number = ipv4Number(ipv4);
    if (number === null) return null;
    address = address.slice(0, colon + 1) + ((number >>> 16) & 0xffff).toString(16) + ':' + (number & 0xffff).toString(16);
  }
  const halves = address.split('::');
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(':') : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(':') : [];
  const missing = 8 - head.length - tail.length;
  if (missing < 0) return null;
  const groups = [...head, ...Array(missing).fill('0'), ...tail].map(part => parseInt(part, 16));
  if (groups.length !== 8 || groups.some(group => !Number.isInteger(group) || group < 0 || group > 0xffff)) return null;
  return groups;
}

function isPrivateIPv6(value) {
  const groups = expandIPv6(value);
  if (!groups) return true;
  const allZero = groups.every(group => group === 0);
  if (allZero) return true;
  if (groups.slice(0, 7).every(group => group === 0) && groups[7] === 1) return true;
  if ((groups[0] & 0xfe00) === 0xfc00) return true;
  if ((groups[0] & 0xffc0) === 0xfe80) return true;
  if ((groups[0] & 0xff00) === 0xff00) return true;
  if (groups[0] === 0x2001 && groups[1] === 0x0db8) return true;
  if (groups[0] === 0x2001 && groups[1] === 0) return true;
  if (groups[0] === 0x3fff && (groups[1] & 0xf000) === 0) return true;
  if (groups[0] === 0x0064 && groups[1] === 0xff9b && groups[2] === 0x0001) return true;
  if (groups[0] === 0x2002) return isPrivateIPv4(ipv4FromNumber(((groups[1] << 16) | groups[2]) >>> 0));
  if (groups[0] === 0x0064 && groups[1] === 0xff9b && groups.slice(2, 6).every(group => group === 0)) {
    return isPrivateIPv4(ipv4FromNumber(((groups[6] << 16) | groups[7]) >>> 0));
  }
  if (groups.slice(0, 5).every(group => group === 0) && groups[5] === 0xffff) {
    return isPrivateIPv4(ipv4FromNumber(((groups[6] << 16) | groups[7]) >>> 0));
  }
  if (groups.slice(0, 6).every(group => group === 0)) {
    return isPrivateIPv4(ipv4FromNumber(((groups[6] << 16) | groups[7]) >>> 0));
  }
  return false;
}

function isPrivateAddress(value) {
  const address = normalizeHost(value);
  const version = net.isIP(address);
  if (version === 4) return isPrivateIPv4(address);
  if (version === 6) return isPrivateIPv6(address);
  return true;
}

function blockedHostname(host) {
  if (!host || /[%\s]/.test(host)) return true;
  if (INTERNAL_NAMES.has(host)) return true;
  if (INTERNAL_SUFFIXES.some(suffix => host === suffix.slice(1) || host.endsWith(suffix))) return true;
  return false;
}

function parsePublicUrl(raw) {
  if (typeof raw !== 'string' || !raw.trim()) fail('Adresse invalide.');
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    fail('Adresse invalide.');
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    fail('Seules les pages HTTP et HTTPS publiques sont autorisées.');
  }
  if (parsed.username || parsed.password) fail('Les adresses contenant des identifiants sont refusées.');
  const host = normalizeHost(parsed.hostname);
  if (blockedHostname(host)) fail('Cette adresse interne est refusée.');
  return { url: parsed, host };
}

function defaultResolve(host) {
  return new Promise((resolve, reject) => {
    dns.lookup(host, { all: true, verbatim: true }, (error, addresses) => {
      if (error) reject(error);
      else resolve(addresses);
    });
  });
}

function createGuardProxy(validateHost, onBlocked) {
  const sockets = new Set();
  const reject = (response, host) => {
    if (host) onBlocked(host);
    try {
      response.writeHead(403, { 'content-type': 'text/plain; charset=utf-8' });
      response.end('Adresse refusée.');
    } catch {
      /* Client already gone. */
    }
  };
  const server = http.createServer(async (request, response) => {
    let target;
    try {
      target = new URL(request.url);
    } catch {
      reject(response);
      return;
    }
    if (target.protocol !== 'http:') {
      reject(response);
      return;
    }
    let address;
    try {
      address = await validateHost(target.hostname);
    } catch {
      reject(response, target.hostname);
      return;
    }
    const headers = { ...request.headers };
    delete headers['proxy-connection'];
    const upstream = http.request({
      host: address,
      port: Number(target.port || 80),
      method: request.method,
      path: target.pathname + target.search,
      headers
    }, upstreamResponse => {
      try {
        response.writeHead(upstreamResponse.statusCode || 502, upstreamResponse.headers);
        upstreamResponse.pipe(response);
      } catch {
        response.destroy();
      }
    });
    upstream.on('error', () => {
      if (!response.headersSent) response.writeHead(502, { 'content-type': 'text/plain; charset=utf-8' });
      response.end('Passerelle indisponible.');
    });
    request.on('aborted', () => upstream.destroy());
    request.pipe(upstream);
  });
  server.on('connect', async (request, clientSocket, head) => {
    clientSocket.on('error', () => {});
    let target;
    try {
      target = new URL('http://' + request.url);
    } catch {
      clientSocket.end('HTTP/1.1 403 Forbidden\r\n\r\n');
      return;
    }
    let address;
    try {
      address = await validateHost(target.hostname);
    } catch {
      clientSocket.end('HTTP/1.1 403 Forbidden\r\n\r\n');
      onBlocked(target.hostname);
      return;
    }
    const upstream = net.connect(Number(target.port || 443), address, () => {
      clientSocket.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (head && head.length) upstream.write(head);
      upstream.pipe(clientSocket);
      clientSocket.pipe(upstream);
    });
    upstream.on('error', () => clientSocket.destroy());
    clientSocket.on('error', () => upstream.destroy());
    clientSocket.on('close', () => upstream.destroy());
  });
  server.on('upgrade', (request, socket) => {
    socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');
  });
  server.on('connection', socket => {
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
  });
  server.on('clientError', (error, socket) => {
    try {
      socket.end('HTTP/1.1 400 Bad Request\r\n\r\n');
    } catch {
      socket.destroy();
    }
  });
  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      resolve({
        port: server.address().port,
        close: async () => {
          for (const socket of sockets) socket.destroy();
          await new Promise(done => server.close(done));
        }
      });
    });
  });
}

function finiteNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

function buttonNumber(value) {
  if (!finiteNumber(value) || value < 1 || value > 3) fail('Bouton de souris invalide.');
  return value;
}

function safeName(raw) {
  let name = path.basename(String(raw || 'telechargement'));
  name = name.replace(/[\u0000-\u001f<>:"/\\|?*]/g, '_').replace(/\s+/g, ' ').trim().replace(/[. ]+$/, '');
  if (!name || name === '.' || name === '..') name = 'telechargement';
  const extension = path.extname(name).toLowerCase();
  if (DOWNLOAD_EXTENSIONS.has(extension)) name += '.download';
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name)) name = '_' + name;
  if (name.length > 150) {
    const tail = path.extname(name).slice(0, 20);
    name = name.slice(0, 150 - tail.length) + tail;
  }
  return name;
}

function publicError(error) {
  if (error instanceof BrowserError) return error.message;
  if (/ERR_(?:PROXY|TUNNEL|MANDATORY_PROXY)[A-Z_]*|Proxy Authentication Required|HTTP 407/i.test(String(error && error.message))) {
    return TUNNEL_FAILED;
  }
  if (/closed|Target page|browser has been closed/i.test(String(error && error.message))) {
    return 'Le navigateur est fermé.';
  }
  return 'L’action a échoué.';
}

/* Self-contained: serialized into the page to re-check a field before acting on it. */
function elementHint(element) {
  return {
    tag: String(element.tagName || '').toLowerCase(),
    type: element.getAttribute('type') || '',
    autocomplete: element.getAttribute('autocomplete') || '',
    name: element.getAttribute('name') || '',
    id: element.id || '',
    ariaLabel: element.getAttribute('aria-label') || '',
    placeholder: element.getAttribute('placeholder') || '',
    title: element.getAttribute('title') || '',
    inputmode: element.getAttribute('inputmode') || ''
  };
}

const SENSITIVE_TOKENS = new Set([
  'current-password', 'new-password', 'one-time-code', 'cc-name', 'cc-number',
  'cc-csc', 'cc-exp', 'cc-exp-month', 'cc-exp-year'
]);
const SENSITIVE_HINT = new RegExp([
  'password', 'passwd', '\\bpwd\\b', '\\botp\\b', '\\bcvv\\b', '\\bcvc\\b', '\\bcsc\\b',
  'one[\\s_-]?time', 'code[\\s_-]?unique', 'auth(?:entication|enticator)?[\\s_-]?code',
  'verification[\\s_-]?code', 'code[\\s_-]?(?:de[\\s_-]?)?(?:v[ée]rification|s[ée]curit[ée]|unique)',
  'carte[\\s_-]?(?:bancaire|credit|cr[ée]dit)', 'card[\\s_-]?(?:number|no|num)',
  'num[ée]ro[\\s_-]?de[\\s_-]?carte', 'cc-?num', 'iban', 'routing[\\s_-]?number',
  '\\bssn\\b', 'social[\\s_-]?security'
].join('|'), 'i');

function isSensitiveHint(hint) {
  if (!hint) return false;
  const tag = String(hint.tag || '').toLowerCase();
  if (tag !== 'input' && tag !== 'textarea' && tag !== 'select') return false;
  if (String(hint.type || '').toLowerCase() === 'password') return true;
  const tokens = String(hint.autocomplete || '').toLowerCase().split(/\s+/).filter(Boolean);
  if (tokens.some(token => token.startsWith('cc-') || SENSITIVE_TOKENS.has(token))) return true;
  const label = [hint.name, hint.id, hint.ariaLabel, hint.placeholder, hint.title, hint.inputmode]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return SENSITIVE_HINT.test(label);
}

async function createBrowser(options = {}) {
  const profileDir = options.profileDir;
  const downloadDir = options.downloadDir;
  if (typeof profileDir !== 'string' || !profileDir) fail('Répertoire de profil manquant.');
  if (typeof downloadDir !== 'string' || !downloadDir) fail('Répertoire de téléchargements manquant.');
  const connection = readConnectionConfig(process.env);

  const chromiumApi = options.chromium || chromium;
  const resolveHost = options.resolveHost || defaultResolve;
  const addressAllowed = options.isAddressAllowed || (address => !isPrivateAddress(address));
  const executablePath = process.env.KIARA_CHROMIUM || chromiumApi.executablePath();
  const downloadRoot = path.resolve(downloadDir);
  const downloadTemp = path.join(downloadRoot, '.kiara-temporaires');

  await fsp.mkdir(downloadRoot, { recursive: true });
  await fsp.mkdir(downloadTemp, { recursive: true });

  async function validateHost(hostname) {
    const host = normalizeHost(hostname);
    if (blockedHostname(host)) fail(TUNNEL_REFUSED);
    if (connection.mode === 'wireguard') {
      /* The Go proxy pins addresses and resolves names server-side; never resolve here. */
      if (net.isIP(host) && !addressAllowed(host)) fail(TUNNEL_REFUSED);
      return host;
    }
    if (net.isIP(host)) {
      if (!addressAllowed(host)) fail(TUNNEL_REFUSED);
      return host;
    }
    let addresses;
    try {
      addresses = await resolveHost(host);
    } catch {
      fail('Adresse introuvable.');
    }
    if (!Array.isArray(addresses) || addresses.length === 0) fail('Adresse introuvable.');
    let first = null;
    for (const entry of addresses) {
      const address = typeof entry === 'string' ? entry : entry && entry.address;
      if (typeof address !== 'string' || !addressAllowed(address)) fail('Cette adresse interne est refusée.');
      if (!first) first = address;
    }
    return first;
  }

  async function assertPublicUrl(raw) {
    const parsed = parsePublicUrl(raw);
    await validateHost(parsed.host);
    return parsed.url;
  }

  let blockedRequests = 0;
  const pageHosts = new Map();
  const notePageRequest = request => {
    try {
      const host = normalizeHost(new URL(request.url()).hostname);
      if (!host) return;
      const now = Date.now();
      const previous = pageHosts.get(host);
      pageHosts.set(host, {
        at: now,
        navigation: Boolean((previous && previous.navigation) || request.isNavigationRequest())
      });
      if (pageHosts.size > 2048) {
        for (const [key, entry] of pageHosts) {
          if (now - entry.at > 120000) pageHosts.delete(key);
        }
      }
    } catch {
      /* Ignore requests without a usable URL. */
    }
  };
  const proxyBlocked = hostname => {
    const entry = pageHosts.get(normalizeHost(hostname));
    if (entry && entry.navigation && Date.now() - entry.at < 120000) blockedRequests += 1;
  };
  const proxy = connection.mode === 'wireguard' ? null : await createGuardProxy(validateHost, proxyBlocked);
  if (connection.mode === 'wireguard' && !(await probeProxyPort(connection.port))) {
    fail(TUNNEL_UNAVAILABLE);
  }
  const launch = launchOptionsFor(connection, proxy && proxy.port);
  let context;
  try {
    context = await chromiumApi.launchPersistentContext(profileDir, {
      headless: true,
      chromiumSandbox: true,
      viewport: VIEWPORT,
      acceptDownloads: true,
      downloadsPath: downloadTemp,
      serviceWorkers: 'block',
      permissions: [],
      executablePath,
      proxy: launch.proxy,
      args: launch.args
    });
  } catch (error) {
    if (proxy) await proxy.close().catch(() => {});
    throw error;
  }

  context.on('request', notePageRequest);

  const tabIds = new Map();
  const pageRefs = new Map();
  const attached = new WeakSet();
  const downloads = [];
  const pendingDownloads = new Set();
  let tabSequence = 0;
  let refSequence = 0;
  let activePage = null;
  let activePromise = null;
  let closed = false;
  let saveChain = Promise.resolve();

  function idFor(page) {
    if (!tabIds.has(page)) tabIds.set(page, 'tab-' + (++tabSequence));
    return tabIds.get(page);
  }

  function clearRefs(page) {
    const registry = pageRefs.get(page);
    if (!registry) return;
    pageRefs.delete(page);
    for (const entry of registry.values()) {
      try {
        Promise.resolve(entry.handle.dispose()).catch(() => {});
      } catch {
        /* Handle already released. */
      }
    }
  }

  async function refHandle(page, raw) {
    if (typeof raw !== 'string' || !/^ref-\d+$/.test(raw)) fail('Référence invalide.');
    const registry = pageRefs.get(page);
    const entry = registry && registry.get(raw);
    if (!entry) fail('Élément introuvable. Lisez de nouveau la page.');
    let connected = false;
    try {
      connected = await entry.handle.evaluate(element => element.isConnected !== false);
    } catch {
      connected = false;
    }
    if (!connected) {
      registry.delete(raw);
      fail('Élément introuvable. Lisez de nouveau la page.');
    }
    return entry.handle;
  }

  function nextUniquePath(name) {
    const extension = path.extname(name);
    const base = name.slice(0, name.length - extension.length);
    let candidate = path.join(downloadRoot, name);
    let index = 0;
    while (fs.existsSync(candidate)) {
      index += 1;
      candidate = path.join(downloadRoot, base + ' (' + index + ')' + extension);
    }
    const resolved = path.resolve(candidate);
    if (path.dirname(resolved) !== downloadRoot) throw new BrowserError('Téléchargement refusé.');
    return resolved;
  }

  async function saveDownload(download) {
    const name = safeName(download.suggestedFilename());
    const target = nextUniquePath(name);
    await download.saveAs(target);
    const savedName = path.basename(target);
    downloads.push({ name: savedName });
  }

  function queueDownload(download) {
    const job = saveChain.then(() => saveDownload(download));
    saveChain = job.catch(() => {});
    pendingDownloads.add(job);
    job.catch(() => {}).finally(() => pendingDownloads.delete(job));
  }

  async function flushDownloads() {
    if (pendingDownloads.size) await Promise.allSettled([...pendingDownloads]);
  }

  async function ensureActive() {
    if (activePage && !activePage.isClosed()) return activePage;
    if (activePromise) return activePromise;
    activePromise = (async () => {
      const pages = context.pages().filter(page => !page.isClosed());
      activePage = pages.length ? pages[pages.length - 1] : await context.newPage();
      return activePage;
    })();
    try {
      return await activePromise;
    } finally {
      activePromise = null;
    }
  }

  function adopt(page) {
    if (attached.has(page)) return;
    attached.add(page);
    idFor(page);
    page.on('dialog', dialog => {
      dialog.dismiss().catch(() => {});
    });
    page.on('download', download => {
      queueDownload(download);
    });
    page.on('popup', popup => {
      adopt(popup);
      if (page === activePage) activePage = popup;
    });
    page.on('framenavigated', frame => {
      try {
        if (frame === page.mainFrame()) {
          const current = frame.url();
          if (/^(file|data|blob|javascript|view-source|filesystem|chrome|chrome-extension):/i.test(current)) {
            page.goto('about:blank').catch(() => {});
          }
          clearRefs(page);
        }
      } catch {
        /* Ignore pages that close during navigation. */
      }
    });
    page.on('close', () => {
      clearRefs(page);
      tabIds.delete(page);
      if (page === activePage) {
        activePage = context.pages().find(other => other !== page && !other.isClosed()) || null;
        if (!activePage) ensureActive().catch(() => {});
      }
    });
  }

  async function titleOf(page) {
    try {
      return await Promise.race([
        page.title(),
        delay(1000).then(() => '')
      ]);
    } catch {
      return '';
    }
  }

  async function state() {
    const page = await ensureActive();
    const pages = context.pages().filter(other => !other.isClosed());
    const tabs = await Promise.all(pages.map(async other => ({
      id: idFor(other),
      title: await titleOf(other),
      url: other.url()
    })));
    return {
      url: page.url(),
      title: await titleOf(page),
      tabs,
      tab: idFor(page),
      downloads: downloads.map(entry => ({ name: entry.name }))
    };
  }

  async function settle(page) {
    await Promise.race([
      page.waitForLoadState('domcontentloaded', { timeout: 3000 }).catch(() => {}),
      delay(250)
    ]);
    await delay(100);
  }

  async function refuseBlocked(page, before) {
    if (blockedRequests <= before) return;
    await page.goto('about:blank').catch(() => {});
    fail('La navigation vers cette adresse a été refusée.');
  }

  function proxyFailure(page, response) {
    if (connection.mode !== 'wireguard') return false;
    if (response && response.status() === 407) return true;
    const current = page.url();
    return /^chrome-error:/i.test(current) || current === 'about:blank';
  }

  async function finishNavigation(page, response, blockedBefore) {
    await settle(page);
    await refuseBlocked(page, blockedBefore);
    if (proxyFailure(page, response)) {
      await page.goto('about:blank').catch(() => {});
      fail(TUNNEL_FAILED);
    }
  }

  function attachNetworkGuards() {
    return context.route('**/*', async route => {
      try {
        const request = route.request();
        const requestUrl = request.url();
        if (!/^https?:/i.test(requestUrl)) {
          if (request.isNavigationRequest()) blockedRequests += 1;
          await route.abort('blockedbyclient');
          return;
        }
        await assertPublicUrl(requestUrl);
        await route.continue();
      } catch {
        try {
          if (route.request().isNavigationRequest()) blockedRequests += 1;
        } catch {
          /* Request already gone. */
        }
        try {
          await route.abort('blockedbyclient');
        } catch {
          /* Request already gone. */
        }
      }
    });
  }

  const routeReady = attachNetworkGuards();
  const socketsReady = context.routeWebSocket(/.*/, socket => {
    try {
      socket.close();
    } catch {
      /* Ignore a socket that is already closed. */
    }
  }).catch(() => {});

  const existingPages = context.pages();
  for (const page of existingPages) adopt(page);
  if (existingPages.length) activePage = existingPages[existingPages.length - 1];

  context.on('page', page => {
    adopt(page);
    if (!activePage) {
      activePage = page;
      return;
    }
    if (typeof page.opener === 'function') {
      page.opener().then(opener => {
        if (opener && opener === activePage) activePage = page;
      }).catch(() => {});
    }
  });

  await routeReady;
  await socketsReady;
  await ensureActive();

  async function readPage() {
    const page = await ensureActive();
    const previous = pageRefs.get(page) || new Map();
    const inspected = await page.evaluateHandle(({
      maxText, maxElements, previousElements, previousReferences
    }) => {
      const interactiveRoles = new Set([
        'button', 'link', 'textbox', 'searchbox', 'checkbox', 'radio', 'combobox',
        'listbox', 'option', 'menuitem', 'menuitemcheckbox', 'menuitemradio', 'tab',
        'switch', 'slider', 'spinbutton', 'treeitem', 'gridcell'
      ]);
      const visible = element => {
        const style = window.getComputedStyle(element);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        const rect = element.getBoundingClientRect();
        return rect.width >= 1 && rect.height >= 1;
      };
      const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
      const roleOf = element => {
        const explicit = clean(element.getAttribute('role')).toLowerCase().split(' ')[0];
        if (explicit) return explicit === 'none' || explicit === 'presentation' ? null : explicit;
        const tag = element.tagName.toLowerCase();
        if (tag === 'a') return element.hasAttribute('href') ? 'link' : null;
        if (tag === 'button' || tag === 'summary') return 'button';
        if (tag === 'textarea') return 'textbox';
        if (tag === 'select') return 'combobox';
        if (tag === 'input') {
          const type = (element.getAttribute('type') || 'text').toLowerCase();
          if (type === 'hidden') return null;
          if (type === 'checkbox') return 'checkbox';
          if (type === 'radio') return 'radio';
          if (type === 'range') return 'slider';
          if (type === 'number') return 'spinbutton';
          if (type === 'search') return 'searchbox';
          if (['button', 'submit', 'reset', 'image', 'file'].includes(type)) return 'button';
          return 'textbox';
        }
        if (element.isContentEditable) return 'textbox';
        return null;
      };
      const nameOf = element => {
        const labelledBy = clean(element.getAttribute('aria-labelledby'))
          .split(' ')
          .filter(Boolean)
          .map(id => {
            const node = document.getElementById(id);
            return node ? clean(node.innerText) : '';
          })
          .join(' ');
        const labels = element.labels ? Array.from(element.labels).map(label => clean(label.innerText)).join(' ') : '';
        const values = [
          labelledBy,
          clean(element.getAttribute('aria-label')),
          labels,
          clean(element.getAttribute('alt')),
          clean(element.getAttribute('placeholder')),
          clean(element.getAttribute('title'))
        ];
        const tag = element.tagName.toLowerCase();
        const type = (element.getAttribute('type') || '').toLowerCase();
        if (tag === 'a' || tag === 'button' || tag === 'summary' || element.getAttribute('role') === 'button') {
          values.push(clean(element.innerText));
        }
        if (tag === 'input' && ['button', 'submit', 'reset'].includes(type)) values.push(clean(element.value));
        return values.find(value => value) || '';
      };
      const attributesOf = element => ({
        tag: String(element.tagName || '').toLowerCase(),
        type: element.getAttribute('type') || '',
        autocomplete: element.getAttribute('autocomplete') || '',
        name: element.getAttribute('name') || '',
        id: element.id || '',
        ariaLabel: element.getAttribute('aria-label') || '',
        placeholder: element.getAttribute('placeholder') || '',
        title: element.getAttribute('title') || '',
        inputmode: element.getAttribute('inputmode') || ''
      });
      const reuse = new Map();
      previousElements.forEach((element, index) => {
        if (element) reuse.set(element, previousReferences[index]);
      });
      const items = [];
      const meta = [];
      const seen = new Set();
      for (const element of document.querySelectorAll('a[href],button,input,select,textarea,summary,[contenteditable="true"],[role],[tabindex]')) {
        if (seen.has(element)) continue;
        seen.add(element);
        const role = roleOf(element);
        if (!role || !interactiveRoles.has(role) || !visible(element)) continue;
        if (items.length >= maxElements) break;
        items.push(element);
        meta.push({
          role,
          name: nameOf(element).slice(0, 200),
          ref: reuse.get(element) || '',
          hint: attributesOf(element)
        });
      }
      const hiddenTags = new Set(['script', 'style', 'noscript', 'template', 'textarea', 'select', 'iframe', 'noembed', 'noframes', 'canvas', 'svg']);
      const blockTags = new Set([
        'address', 'article', 'aside', 'blockquote', 'dd', 'div', 'dl', 'dt', 'fieldset',
        'figcaption', 'figure', 'footer', 'form', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'header', 'hr', 'li', 'main', 'nav', 'ol', 'p', 'pre', 'section', 'table',
        'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'ul'
      ]);
      const parts = [];
      const visit = node => {
        if (node.nodeType === 3) {
          parts.push(node.nodeValue || '');
          return;
        }
        if (node.nodeType !== 1) return;
        const tag = node.tagName.toLowerCase();
        if (hiddenTags.has(tag) || node.isContentEditable || node.hidden) return;
        const style = window.getComputedStyle(node);
        if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse' || style.opacity === '0') return;
        if (tag === 'br') {
          parts.push('\n');
          return;
        }
        const block = blockTags.has(tag);
        if (block) parts.push('\n');
        for (const child of node.childNodes) visit(child);
        if (block) parts.push('\n');
      };
      if (document.body) visit(document.body);
      const text = parts.join('')
        .replace(/[\t\u00a0 ]+/g, ' ')
        .replace(/ ?\n ?/g, '\n')
        .replace(/\n{3,}/g, '\n\n')
        .trim()
        .slice(0, maxText);
      return { text, items, meta };
    }, {
      maxText: MAX_TEXT,
      maxElements: MAX_ELEMENTS,
      previousElements: [...previous.values()].map(entry => entry.handle),
      previousReferences: [...previous.keys()]
    });

    let meta = [];
    let text = '';
    try {
      const textHandle = await inspected.getProperty('text');
      text = await textHandle.jsonValue();
      await textHandle.dispose().catch(() => {});
      const metaHandle = await inspected.getProperty('meta');
      meta = await metaHandle.jsonValue();
      await metaHandle.dispose().catch(() => {});
      const itemsHandle = await inspected.getProperty('items');
      const properties = await itemsHandle.getProperties();
      const registry = new Map();
      const elements = [];
      for (let index = 0; index < meta.length; index += 1) {
        const entry = meta[index];
        const property = properties.get(String(index));
        const element = property && property.asElement ? property.asElement() : null;
        if (!element || isSensitiveHint(entry.hint)) {
          if (element) await element.dispose().catch(() => {});
          continue;
        }
        let ref = entry.ref;
        if (!ref || !previous.has(ref) || registry.has(ref)) {
          ref = 'ref-' + (++refSequence);
        }
        if (previous.has(ref) && !registry.has(ref)) {
          registry.set(ref, { handle: previous.get(ref).handle });
          await element.dispose().catch(() => {});
        } else {
          registry.set(ref, { handle: element });
        }
        elements.push({ ref, role: entry.role, name: entry.name });
      }
      await itemsHandle.dispose().catch(() => {});
      for (const [ref, entry] of previous) {
        if (!registry.has(ref)) {
          try {
            await entry.handle.dispose().catch(() => {});
          } catch {
            /* Handle already released. */
          }
        }
      }
      pageRefs.set(page, registry);
      return {
        ok: true,
        url: page.url(),
        title: await titleOf(page),
        text,
        elements
      };
    } finally {
      await inspected.dispose().catch(() => {});
    }
  }

  async function runAction(action) {
    if (closed) fail('Le navigateur est fermé.');
    const name = action && action.action;
    if (typeof name !== 'string') fail('Action invalide.');

    switch (name) {
      case 'state':
        return { ok: true, ...(await state()) };

      case 'frame': {
        const page = await ensureActive();
        const current = await state();
        const image = await page.screenshot({ type: 'jpeg', quality: 72, timeout: ACTION_TIMEOUT });
        return { ok: true, ...current, image: image.toString('base64') };
      }

      case 'navigate': {
        const page = await ensureActive();
        const target = await assertPublicUrl(action.url);
        clearRefs(page);
        const blockedBefore = blockedRequests;
        let response = null;
        try {
          response = await page.goto(target.href, { waitUntil: 'domcontentloaded', timeout: ACTION_TIMEOUT });
        } catch (error) {
          await refuseBlocked(page, blockedBefore);
          throw error;
        }
        await finishNavigation(page, response, blockedBefore);
        return { ok: true, ...(await state()) };
      }

      case 'back': {
        const page = await ensureActive();
        clearRefs(page);
        const blockedBefore = blockedRequests;
        const response = await page.goBack({ waitUntil: 'domcontentloaded', timeout: ACTION_TIMEOUT });
        await finishNavigation(page, response, blockedBefore);
        return { ok: true, ...(await state()) };
      }

      case 'forward': {
        const page = await ensureActive();
        clearRefs(page);
        const blockedBefore = blockedRequests;
        const response = await page.goForward({ waitUntil: 'domcontentloaded', timeout: ACTION_TIMEOUT });
        await finishNavigation(page, response, blockedBefore);
        return { ok: true, ...(await state()) };
      }

      case 'reload': {
        const page = await ensureActive();
        clearRefs(page);
        const blockedBefore = blockedRequests;
        const response = await page.reload({ waitUntil: 'domcontentloaded', timeout: ACTION_TIMEOUT });
        await finishNavigation(page, response, blockedBefore);
        return { ok: true, ...(await state()) };
      }

      case 'new_tab': {
        const page = await context.newPage();
        adopt(page);
        activePage = page;
        return { ok: true, ...(await state()) };
      }

      case 'switch_tab': {
        if (typeof action.id !== 'string') fail('Onglet invalide.');
        const pages = context.pages().filter(page => !page.isClosed());
        const page = pages.find(other => idFor(other) === action.id);
        if (!page) fail('Onglet introuvable.');
        activePage = page;
        await page.bringToFront().catch(() => {});
        return { ok: true, ...(await state()) };
      }

      case 'close_tab': {
        let page = await ensureActive();
        if (action.id !== undefined) {
          if (typeof action.id !== 'string') fail('Onglet invalide.');
          page = context.pages().find(other => idFor(other) === action.id && !other.isClosed());
          if (!page) fail('Onglet introuvable.');
        }
        const remaining = context.pages().filter(other => other !== page && !other.isClosed());
        if (page === activePage) {
          if (remaining.length === 0) {
            activePage = await context.newPage();
            adopt(activePage);
          } else {
            const opener = typeof page.opener === 'function' ? await page.opener() : null;
            activePage = opener && !opener.isClosed() && opener !== page ? opener : remaining[remaining.length - 1];
          }
        }
        await page.close().catch(() => {});
        return { ok: true, ...(await state()) };
      }

      case 'click': {
        if (!finiteNumber(action.x) || !finiteNumber(action.y)) fail('Coordonnées invalides.');
        const page = await ensureActive();
        const blockedBefore = blockedRequests;
        await page.mouse.click(action.x, action.y, {
          button: ['left', 'middle', 'right'][buttonNumber(action.button || 1) - 1]
        });
        await settle(page);
        await refuseBlocked(page, blockedBefore);
        return { ok: true };
      }

      case 'wheel': {
        if (!finiteNumber(action.dy)) fail('Défilement invalide.');
        const page = await ensureActive();
        await page.mouse.wheel(0, action.dy);
        await delay(100);
        return { ok: true };
      }

      case 'key': {
        if (typeof action.key !== 'string' || !action.key || action.key.length > 50) fail('Touche invalide.');
        const page = await ensureActive();
        const blockedBefore = blockedRequests;
        await page.keyboard.press(action.key);
        await settle(page);
        await refuseBlocked(page, blockedBefore);
        return { ok: true };
      }

      case 'text': {
        if (typeof action.text !== 'string') fail('Texte invalide.');
        const page = await ensureActive();
        await page.keyboard.type(action.text);
        return { ok: true };
      }

      case 'read':
        return readPage();

      case 'activate': {
        const page = await ensureActive();
        const handle = await refHandle(page, action.ref);
        let hint = null;
        try {
          hint = await handle.evaluate(elementHint);
        } catch {
          fail('Élément introuvable. Lisez de nouveau la page.');
        }
        if (isSensitiveHint(hint)) fail('Ce champ est protégé.');
        const blockedBefore = blockedRequests;
        try {
          await handle.click({ timeout: ACTION_TIMEOUT });
        } catch {
          fail('Élément introuvable. Lisez de nouveau la page.');
        }
        await settle(page);
        await refuseBlocked(page, blockedBefore);
        return { ok: true, ...(await state()) };
      }

      case 'fill': {
        const page = await ensureActive();
        const handle = await refHandle(page, action.ref);
        if (typeof action.text !== 'string') fail('Texte invalide.');
        let hint = null;
        try {
          hint = await handle.evaluate(elementHint);
        } catch {
          fail('Élément introuvable. Lisez de nouveau la page.');
        }
        if (isSensitiveHint(hint)) fail('Ce champ est protégé.');
        try {
          await handle.fill(action.text, { timeout: ACTION_TIMEOUT });
        } catch {
          fail('Ce champ ne peut pas être rempli.');
        }
        return { ok: true };
      }

      case 'scroll': {
        if (!finiteNumber(action.dy)) fail('Défilement invalide.');
        const page = await ensureActive();
        await page.evaluate(dy => window.scrollBy(0, dy), action.dy);
        await delay(100);
        return { ok: true };
      }

      case 'close':
        await close();
        return { ok: true };

      default:
        fail('Action inconnue.');
    }
  }

  async function handle(action) {
    try {
      return await runAction(action);
    } catch (error) {
      return { ok: false, error: publicError(error) };
    }
  }

  async function close() {
    if (closed) return;
    closed = true;
    try {
      await Promise.race([flushDownloads(), delay(CLOSE_FLUSH_TIMEOUT)]);
    } catch {
      /* Downloads still running are abandoned. */
    }
    try {
      await context.close();
    } catch {
      /* Already closed. */
    }
    if (proxy) await proxy.close().catch(() => {});
    try {
      await fsp.rm(downloadTemp, { recursive: true, force: true, maxRetries: 3 });
    } catch {
      /* Temporary files may still be locked. */
    }
  }

  async function serve(input = process.stdin, output = process.stdout) {
    let buffer = '';
    let chain = Promise.resolve();
    let ended = false;
    const decoder = new StringDecoder('utf8');
    const write = value => {
      try {
        output.write(JSON.stringify(value) + '\n');
      } catch {
        /* Output closed. */
      }
    };
    const drain = line => {
      if (!line.trim()) return;
      chain = chain.then(async () => {
        let response;
        try {
          let message;
          try {
            message = JSON.parse(line);
          } catch {
            write({ ok: false, error: 'Requête invalide.' });
            return;
          }
          if (!message || typeof message !== 'object' || Array.isArray(message)) {
            write({ ok: false, error: 'Requête invalide.' });
            return;
          }
          response = await handle(message);
        } catch {
          response = { ok: false, error: 'Requête invalide.' };
        }
        write(response);
      });
    };
    const finish = () => {
      if (ended) return;
      ended = true;
      buffer += decoder.end();
      if (buffer.trim()) {
        drain(buffer);
        buffer = '';
      }
      chain = chain.then(() => close()).catch(() => {});
    };
    input.on('data', chunk => {
      buffer += typeof chunk === 'string' ? chunk : decoder.write(chunk);
      let index;
      while ((index = buffer.indexOf('\n')) >= 0) {
        const line = buffer.slice(0, index).replace(/\r$/, '');
        buffer = buffer.slice(index + 1);
        drain(line);
      }
    });
    input.on('end', finish);
    input.on('close', finish);
    input.on('error', finish);
    if (input.readableEnded) finish();
    await new Promise(resolve => {
      const check = () => {
        if (ended) chain.then(resolve, resolve);
      };
      input.on('end', check);
      input.on('close', check);
      input.on('error', check);
      if (ended) check();
    });
  }

  return { handle, serve, close, context, state };
}

module.exports = {
  createBrowser,
  isPrivateAddress,
  launchOptionsFor,
  parsePublicUrl,
  readConnectionConfig,
  safeName
};

if (require.main === module) {
  (async () => {
    const browser = await createBrowser({
      profileDir: process.argv[2],
      downloadDir: process.argv[3]
    });
    await browser.serve(process.stdin, process.stdout);
  })().catch(error => {
    try {
      process.stdout.write(JSON.stringify({ ok: false, error: publicError(error) }) + '\n');
    } catch {
      /* Nothing else can be reported. */
    }
    process.exitCode = 1;
  });
}
