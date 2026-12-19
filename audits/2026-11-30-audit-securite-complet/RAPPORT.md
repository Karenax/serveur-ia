# Audit de sécurité complet de Kiara — 30 novembre 2026

Audit statique en lecture seule, brique par brique et page par page, mené sur le
dépôt `D:\Serveur IA` au commit `29c4956` (Kiara 4.0.32 publiée). Six auditeurs
parallèles ont couvert le lanceur, le backend agent, le portail web, les clients
lourds, le transport/déploiement et l'ensemble des pages ; les constats les plus
graves ont été revérifiés à la main. **Aucun fichier du dépôt n'a été modifié.**
Aucun serveur n'a été lancé, aucun test d'intrusion exécuté.

## 0. Avis d'ensemble

Le socle de sécurité de Kiara est **solide et cohérent** : binds loopback
systématiques, authentification forte et comparée en temps constant partout,
signatures Ed25519 épinglées pour les mises à jour, sauvegardes chiffrées
(PBKDF2 600 000 itérations + Fernet), secrets jamais commités, parsing de
fichiers non fiables enfermé dans des workers bornés, et une CSP stricte côté
portail. **Aucun constat CRITIQUE n'a été démontré.**

Les risques résiduels se concentrent sur **quatre frontières** :

1. **Le poste Windows lui-même comme frontière** : la console du lanceur embarque
   son token admin en clair dans le DOM sans CSP ; la chaîne « lien réseau →
   ouverture de fichier » peut ouvrir n'importe quel chemin local (extension
   `.docx`/`.pptx` comprise, donc macros) ; les EXE clients contiennent leurs
   credentials en clair.
2. **La confiance accordée à un opérateur authentifié** : la configuration IA
   (`base_url`, `embedding_endpoint`) peut exfiltrer prompts et embeddings vers
   une URL externe ; le chemin scanné à la création de projet n'est pas borné
   côté client.
3. **Le réseau exposé** : API d'inférence ouverte en clair sur le LAN (opt-in),
   NAS publié via le tunnel Cloudflare sans Cloudflare Access, règle pare-feu
   WireGuard ouverte à toute source.
4. **Les points d'exécution de la chaîne de distribution** : l'installeur Tauri
   est lancé sur seul hash SHA-256 reçu du relais, les archives Linux ne sont
   signées asymétriquement qu'en amont du canal, la phrase de récupération des
   sauvegardes est écrite en clair à côté des archives.

Le détail suit : schémas complets (§2), couverture brique par brique (§3),
registre des constats avec preuves (§4), protections observées (§5), puis les
pistes d'amélioration priorisées (§6). Le détail page par page est en
[Annexe A](ANNEXE-PAGES.md).

## 1. Périmètre, méthode et limites

**Périmètre couvert** : `lanceur/` (267 fichiers code), `agent/app` + `agent/backend`
+ `agent/scripts` + `agent/extensions` (1 021 fichiers), `agent/web/src` (401
fichiers), `client-tauri/`, `client-android/`, `client-qwen/` (2 191 fichiers),
`client-voice/`, `client-linux/`, `shared/kiara_shared/`, `maintenance/`, la
configuration de déploiement (Cloudflare, NAS, OVH, WireGuard), les manifestes
d'installeurs, et les 7 754 fichiers suivis par git pour le balayage de secrets.

**Méthode** : lecture intégrale des points d'entrée sensibles (auth, upload,
téléchargement, réseau, signature, sauvegarde) ; grep systématiques (SQL brut,
`subprocess`/`shell`, `eval`/`exec`, `innerHTML`/`dangerouslySetInnerHTML`,
`localStorage`, `postMessage`, `open()` sur paramètres, md5/sha1, `random`,
CORS, ports d'écoute, secrets en dur) sur tout le périmètre ; vérification des
ACL des dossiers sensibles et de la non-indexation git des chemins privés ;
lecture des audits antérieurs (`audits/2026-10-25-global/RAPPORT.md`,
`audits/2026-11-30-architecture-serveur/bricks/`) pour distinguer l'état
courant des générations précédentes.

**Limites explicites** : audit 100 % statique (aucune exécution dynamique, aucun
PoC) ; pas de test d'intrusion réseau, pas de test de charge/concurrence ; les
binaires natifs précompilés (`client-qwen/wireguard-bridge.exe`, `kiara-relay`,
`kiara-agent-capture`, `libfredwireguard.so` — sources Go/C++ hors dépôt) n'ont
pas été audités ; `toolchain/` (gitignoré, contient les environnements Python et
le keystore Android en ACL restreinte) exclu ; les skills Hermes
(`lanceur/hermes-fred/skills/`) non revues en profondeur ; aucune validation sur
appareil Android physique ; la configuration Cloudflare réelle n'a pas été
vérifiée en ligne. **L'absence de constat CRITIQUE ne garantit pas l'absence de
vulnérabilité hors du périmètre testé.**

## 2. Schéma complet de l'ensemble

### 2.1 Architecture globale et frontières de confiance

```mermaid
flowchart TB
  subgraph INTERNET["Frontière Internet"]
    CF["Cloudflare : ia.karenax.net (HTTPS, TLS terminé chez CF)<br/>tunnel → HTTP 127.0.0.1:8766 · nas.karenax.net → 192.168.1.75:5001 (DSM, sans Access)"]
    WG["WireGuard UDP 51820 (règle FW ouverte à toute source)<br/>pont wireguard-bridge.exe → 10.77.0.1:8766"]
  end
  subgraph HOST["Poste Windows (frontière compte utilisateur / DPAPI)"]
    GW["Passerelle remote.py 127.0.0.1:8766<br/>auth Bearer, tokens hachés sha256, révocations fail-closed"]
    POR["Portail agent_web.py 127.0.0.1:8767<br/>cookie __Host- Secure/HttpOnly/SameSite=Strict + CSP nonce"]
    API["FastAPI agent 127.0.0.1 (uvicorn, --no-access-log)<br/>HMAC X-Kiara-Agent-Context (fenêtre 60 s, nonce anti-rejeu) ou session locale"]
    CONSOLE["Console lanceur app.py 127.0.0.1:8765<br/>Host strict + contrôle PID même compte + X-Launcher-Token (POST seulement)"]
    STRATA["Strata 127.0.0.1:8080 (clé API ≥ 24 cars si non-loopback)<br/>opt-in LAN : portproxy 192.168.1.41:8080, règle FW /24, SANS auth"]
    EG2["EG2 embeddings 127.0.0.1 (P2200)"]
    HERMES["Hermes privé 127.0.0.1 (runtime verrouillé)"]
    subgraph DATA["Données au repos (ACL restreintes)"]
      DB[(ERP + Brain SQLite)]
      WS[(Workspace SQLite schéma 2)]
      VAULT["wireguard-prive/ : vault WG + graine Ed25519 (DPAPI)"]
      BACK["sauvegardes/ : archives Fernet PBKDF2-600k + phrase-recuperation.txt EN CLAIR"]
      PROFILS["profils clients .dpapi / EXE embarquant token+clés WG en clair"]
    end
  end
  subgraph CLIENTS["Clients"]
    TAURI["Client Windows Tauri 4.0.32<br/>relais pywebview loopback, 2 commandes IPC fichiers (withGlobalTauri, remote 127.0.0.1:*)"]
    QWEN["Client historique client-qwen 3.5.63<br/>pywebview loopback, bearer embarqué, profil DPAPI, update Ed25519 épinglée"]
    ANDROID["Android 1.0.26 : WebView durcie, loopback 127.0.0.1, clé embarquée dans /chat, APK signé (cert == installé)"]
    LINUX["Linux 3.5.62 : archive + .sha256 (pas de signature vérifiée par le code)"]
  end
  CF --> GW
  WG --> GW
  GW --> POR
  GW --> API
  CONSOLE --> GW
  POR --> API
  API --> DB
  API --> WS
  GW --> STRATA
  GW --> EG2
  GW --> HERMES
  API --> VAULT
  CONSOLE --> BACK
  TAURI --> POR
  TAURI --> GW
  QWEN --> GW
  ANDROID --> GW
  LINUX --> GW
```

### 2.2 Exposition réseau (ports et binds constatés)

| Service | Bind | Authentification | Exposition |
|---|---|---|---|
| Passerelle `remote.py` | `127.0.0.1:8766` + `wireguard://10.77.0.1:8766` | Bearer `qwen_…` (hash sha256 au repos, `compare_digest`, révocation ré-vérifiée en streaming) | Internet via Cloudflare (`ia.karenax.net`, TLS terminé chez CF) et WireGuard (UDP 51820) |
| Portail `agent_web.py` | `127.0.0.1:8767` | Cookie `__Host-` Secure/HttpOnly/SameSite=Strict, sessions hashées, Host/Origin stricts | via tunnel `/kiara/` |
| FastAPI agent | `127.0.0.1` (port géré, `--no-access-log`) | HMAC signé Kiara (60 s + nonce) ou cookie session + `X-Agent-Token` ≥ 32 cars | loopback + proxy interne signé |
| Console `app.py` | `127.0.0.1:8765` | Host strict, peer même compte Windows (PID), `X-Launcher-Token` **sur les POST seulement** | aucune (loopback) |
| Strata | `127.0.0.1:8080` par défaut | clé API ≥ 24 cars obligatoire si écoute non-loopback | opt-in LAN : `192.168.1.41:8080` **sans auth** pour tout `192.168.1.0/24` |
| EG2 / Hermes | `127.0.0.1` | interne | aucune |
| Vite dev | `127.0.0.1:5174` | aucune CSP servie en dev | aucune |
| NAS DSM | `192.168.1.75:5001` derrière tunnel | login DSM uniquement, **Cloudflare Access non configuré** | Internet (`nas.karenax.net`) |

### 2.3 Flux d'authentification par brique

```mermaid
sequenceDiagram
  participant C as Client (Tauri/qwen/Android)
  participant G as Passerelle 8766 (remote.py)
  participant P as Portail 8767 (agent_web.py)
  participant A as FastAPI agent (security.py)
  C->>G: Authorization: Bearer qwen_<id>_<urlsafe32>
  G->>G: sha256(token) → compare_digest vs registre + révocation/suspension/expiration (re-vérifié en streaming)
  G->>A: X-Kiara-Agent-Context = HMAC-SHA256(clé liaison, method+target+query+operator+time+nonce)
  A->>A: Verifier : fenêtre 60 s, nonce anti-rejeu (capacité 100 000), rôle + project_ids → authorize() fail-closed
  P->>A: cookie kiara_project_session (httponly, samesite=strict) en GET ; X-Agent-Token sur tout non-GET ; Origin contrôlée
  Note over A: En mode local : AGENT_LOCAL_TOKEN ≥ 32 cars, compare_digest, Host loopback
```

Points clés vérifiés : identité opérateur **jamais lue du client** (transmise
uniquement dans le contexte HMAC signé) ; jetons de commandes `v2_` avec date +
nonce et refus du rejeu après expiration (`command_journal.py`, rétention 5 000
reçus / 30 jours) ; pont Thunderbird restreint à l'origine `moz-extension://` +
token d'appairage DPAPI comparé en constant-time.

### 2.4 Chaîne de confiance des mises à jour

```mermaid
flowchart LR
  SEED["Graine Ed25519 locale<br/>chiffrée DPAPI (wireguard-prive/signature.dpapi)"]
  MAN["Manifeste signé : version, protocol, sha256, bytes<br/>+ clé publique épinglée dans le profil client"]
  RELAY["releases.py : refuse de servir un binaire non vérifié"]
  DL["Téléchargement HTTPS + re-hash du binaire"]
  VERIFY["Client : kiara_shared.releases.verify (Ed25519 épinglée)<br/>+ anti-downgrade + smoke test + rollback"]
  EXEC["Exécution : Windows qwen updater / Tauri spawn / Android cert==installé"]
  SEED --> MAN --> RELAY --> DL --> VERIFY --> EXEC
  EXEC -. "point faible : Tauri spawn sur seul sha256 du pipe<br/>Linux : hash .sha256 du même canal, pas de signature" .-> DL
```

### 2.5 Données au repos : chiffrement et clés

| Donnée | Protection au repos | Clé | Risque résiduel |
|---|---|---|---|
| Vault WireGuard (clé privée serveur, PSK) + graine Ed25519 | blob DPAPI, dossier ACL `inheritance:r` restreint | compte Windows (DPAPI) | tout processus du compte/SYSTEM déchiffre |
| Sauvegardes `.qwenbackup` (ERP+Brain+dossiers clients+vault+graine) | Fernet (AES-128-CBC+HMAC), PBKDF2-HMAC-SHA256 600 000 it., sel 16 o. | phrase de récupération **écrite en clair** (`sauvegardes/phrase-recuperation.txt`) ou secret DPAPI | le fichier en clair suffit à déchiffrer toutes les archives |
| Profils clients Windows | DPAPI (`*.dpapi`) ; EXE distribués embarquent token+clés WG **en clair** (footer `QWENPROFILE1`) | compte Windows / possession de l'EXE | copie de l'EXE = credential ; révocation serveur seul recours |
| Historique client | chiffré, écriture atomique, concurrence optimiste | profil | — |
| Android | AES-GCM via AndroidKeyStore, IV aléatoire, AAD, `getNoBackupFilesDir` | KeyStore | — |
| Secrets serveur (API fournisseurs, tokens) | env (`PB_API_KEY`, `AGENT_KIARA_KEY`, `AGENT_LOCAL_TOKEN`) ou DPAPI ; jamais en base ni commités | — | aucun secret en dur trouvé sur 7 754 fichiers suivis |

## 3. Couverture brique par brique

| Brique | Fichiers examinés | Auditeur | Constats principaux |
|---|---|---|---|
| Lanceur `lanceur/` (auth, passerelle, sauvegardes, WireGuard, console) | 36 modules + 11 fichiers web + configs | serveur-core | LAN 8080 sans auth ; phrase récupération en clair ; GET console sans token ; token admin dans le DOM sans CSP ; rate limit absent sur connexion portail |
| Backend `agent/` (21+33 routers, ~260 services, scripts) | 377 Python, ~70 lus en détail | agent-backend | `open-path` hors racines via NetworkLink ; `base_url`/`embedding_endpoint` non validés ; XML non defused (MSPDI/WebDAV) ; erreurs système renvoyées ; pas de rate limit |
| Portail `agent/web/src` | 401 fichiers (~32 500 l.) | web-portail | aucun XSS trouvé ; sandbox iframe mail trop permissif ; cookie sans `Secure` ; brouillons en clair en localStorage ; 1 POST sans jeton |
| Clients (Tauri, Android, qwen, voice, linux, shared) | ~230 fichiers | clients-lourds | `withGlobalTauri` + capability `127.0.0.1:*` ; update Tauri sur hash seul ; Linux sans signature ; Android clé embarquée dans `/chat`, `http://` autorisé |
| Transport, déploiement, secrets, distribution | ~60 fichiers + 7 754 suivis | transport-deploiement | aucun secret commité ; NAS sans Cloudflare Access ; TLS terminé chez Cloudflare ; EXE = credentials ; pas de CI |
| Pages/écrans (portail, console, client-qwen, Tauri) | ~90 fichiers UI + routes | pages-ecrans | tableau page par page en [Annexe A](ANNEXE-PAGES.md) : « Dissocier » sans confirmation ; noms de téléchargement non assainis (6 sites) ; chemins/ports divulgués |

## 4. Registre des constats (preuves `fichier:ligne`)

Échelle : CRITIQUE (incident immédiat) / HAUTE / MOYENNE / FAIBLE / INFO.
Aucun CRITIQUE démontré. Les preuves citées ont été relues à la main.

### 4.1 Haute (selon le modèle de menace multi-opérateurs / poste partagé)

| # | Constat | Preuve | Pourquoi | Correctif |
|---|---|---|---|---|
| H1 | **Ouverture de n'importe quel fichier local via la chaîne « lien réseau → open-path »** | `agent/backend/app/routers/network_links.py:40-69` : `roots` inclut **chaque** `NetworkLink.chemin` de la base ; `PUT …/network-links` (l. 106) accepte tout chemin ≤ 1024 cars sans contrainte de racine ; `os.startfile(p)` l. 65 avec extensions whitelistées incluant `.docx/.pptx/.dwg` | Un éditeur de projet déclare un lien vers n'importe quel dossier (ex. `Downloads`), puis `open-path` l'autorise : ouverture d'un `.docx` piégé = macros exécutées dans l'application associée. En mono-opérateur le risque vient d'une injection de prompt pilotant l'UI | Restreindre `open-path` aux seules racines `AGENT_OPEN_ROOTS` (comme `document_file_access.py:87-99`) ; ne jamais ajouter les liens utilisateur aux racines ; exclure les dossiers hors racines |

### 4.2 Moyennes

| # | Constat | Preuve | Correctif |
|---|---|---|---|
| M1 | API d'inférence exposée en clair **sans auth** sur tout le LAN (opt-in) | `lanceur/local_network.py:14-16,108-121` (`authentication: False`, portproxy `192.168.1.41:8080`, règle FW `/24`) ; `Configurer-Qwen-LAN.ps1` | Clé API obligatoire, ou proxy authentifiant, ou `RemoteAddress` restreint + avertissement explicite |
| M2 | NAS DSM publié sur Internet via le tunnel **sans Cloudflare Access** | `Configuration-Cloudflare-karenax-20261006.md` (« Cloudflare Access n'est pas configuré ») | Activer Cloudflare Access (mTLS/SSO) sur `nas.karenax.net` |
| M3 | Phrase de récupération des sauvegardes **en clair** à côté des archives | `lanceur/backups.py:467-485` ; fichier présent `lanceur/sauvegardes/phrase-recuperation.txt` | Ne pas persister la phrase en clair (s'appuyer sur le secret DPAPI) ou la chiffrer DPAPI + alerter |
| M4 | Token admin de la console en clair dans le DOM, console **sans CSP** | `lanceur/app.py:476` (`replace(b'__TOKEN__', token)`), `lanceur/app.py:309-316` (aucune CSP), `lanceur/web/index.html:6` + `app.js:3` | CSP `default-src 'self'` sur la console ; token en cookie HttpOnly (comme le portail) |
| M5 | Tauri : `withGlobalTauri: true` + capability distante `http://127.0.0.1:*/*` expose les commandes fichiers à tout script de la page | `client-tauri/tauri.conf.json:8` ; `capabilities/gantt-files.json:5-7` ; `src/gantt_commands.rs:54-86` (lecture ≤ 8 Mio du fichier choisi, écriture de contenu fourni par la page) | `withGlobalTauri: false`, restreindre l'URL exacte du relais (capability ajoutée par code, comme `kiara-zoom`), ou retirer le scope `remote` |
| M6 | Exfiltration possible via la config IA/embeddings : `base_url` sans validateur, `embedding_endpoint` avec **IP privée externe en dur par défaut** | `agent/app/routers/settings.py:27` (aucun validateur), `:60` (`default="http://192.9.110.115:1234"`) ; prompts/embeddings envoyés vers ces URL | Même validation loopback que `fallback_base_url` (ou consentement explicite) ; supprimer la valeur par défaut |
| M7 | Mise à jour Tauri : exécution de l'installeur sur **seul hash SHA-256** reçu sur le même pipe que le chemin | `client-tauri/src/main.rs:309,325-381` (`verified_installer` = chemin canonique + hash ; `Command::new(&installer).spawn()` sans vérification de signature) | Vérifier la signature Authenticode/Ed25519 au moment du spawn (atténué : Ed25519 vérifiée côté relais, staging confiné) |
| M8 | Mise à jour Linux : intégrité = HTTPS + `.sha256` **du même canal**, aucune signature asymétrique vérifiée par le code | `client-linux/dist/*.tar.gz.sha256` ; `client-linux/linux_launch.py:41-70` (ne vérifie que le manifeste interne du paquet extrait) | Signer les archives Ed25519 (schéma `kiara_shared/releases.py`) et vérifier avant installation |
| M9 | « Dissocier » le brain d'un projet : action irréversible **sans confirmation** | `agent/web/src/App.tsx:958` → `DELETE /projects/{id}/brain` (`lib/api.ts:192`) | `confirm()` + vérification du rôle côté client |
| M10 | Chemin de dossier arbitraire envoyé au serveur depuis la création de projet | `agent/web/src/App.tsx:1191-1231` (`api.scanFolder(folder)` / `importFolder`) | Valider côté serveur une racine configurée + liste blanche de partages (à rapprocher de H1) |

### 4.3 Faibles

| # | Constat | Preuve |
|---|---|---|
| F1 | Routes GET de la console sans token (`/api/state` inclut la tail des logs moteur, `/api/settings`, `/api/remote`, `/api/remote/client/{id}` → 303 installeur) — atténué par bind 127.0.0.1 + `own_host()` + contrôle PID même compte | `lanceur/app.py:301-311,339-479` ; `lanceur/local_access.py:60-72` |
| F2 | Pas de rate limit sur `POST …/connexion` du portail (vs 5 tentatives/5 min sur `accounts.py:57-60`) | `lanceur/agent_web.py:147-165` |
| F3 | Filtre anti-traversal du proxy agent sur un seul niveau d'`unquote` (double encodage `%252e%252e` non détecté ici) | `lanceur/agent_gateway.py:126-130` |
| F4 | Empreintes de tokens clients = sha256 **non salé** | `lanceur/remote.py:155` ; `acces-distants.json` |
| F5 | Cookie de session sans flag `Secure` | `agent/app/security.py:148` |
| F6 | Un POST exempté de `X-Agent-Token` (`native-capture/stop`) — CSRF couvert par `SameSite=strict` | `agent/web/src/lib/http.ts:27-29` |
| F7 | Rendu mail : sanitizer maison (pas DOMPurify), `style`/`<style>` conservés (phishing visuel), iframe `sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"` | `agent/web/src/components/MessageContent.tsx:7-11,36,43,57` |
| F8 | Brouillons/notes/images en clair en stockage navigateur (localStorage/IndexedDB) | `NoteRichEditor.tsx:89`, `ProjectNotesPanel.tsx:121`, `MeetingStudio.tsx:250`, `lib/notePasteStore.ts` |
| F9 | Noms de fichiers de téléchargement non assainis hors `AsyncDownloadLink` (6 sites) | `App.tsx:151,1392`, `gantt-local.tsx:130`, `components/gantt/GanExportDialog.tsx:76`, `ProjectDocumentsPanel.tsx:181`, `lib/gantt/api.ts:321` |
| F10 | XML non « defused » sur MSPDI uploadé et réponse WebDAV PROPFIND (DoS par expansion d'entités, résiduel avec expat ≥ 2.5) | `agent/backend/app/services/gantt/exchange/msproject/mspdi.py:109`, `exchange/remote_files.py:126` (contrasté avec `gan/xml_input.py:30-31` qui refuse DOCTYPE/ENTITY) |
| F11 | Messages d'erreurs système renvoyés au client (`str(exc)` : chemins internes, détails stockage) sur ~18 sites | ex. `agent/backend/app/routers/operations.py:112`, `network_links.py:82` |
| F12 | CSP `img-src 'self' data: blob: https: http:` — images de n'importe quelle origine (tracking, canal d'exfil si XSS) | `agent/app/http_protection.py:75` |
| F13 | Aucun rate limiting côté serveur agent (hors budgets de corps par route) | grep négatif sur tout `agent/` ; budgets : `http_protection.py:10-14` (`/import-json` = 220 Mio) |
| F14 | Android : serveur loopback joignable par toute app locale ; la page `GET /chat/<bootstrap>` embarque la clé API | `LoopbackServer.java:56,94`, `ClientBackend.java:58` |
| F15 | Android : ouverture de liens `http://` dans le navigateur externe | `MainActivity.java:143` (`openExternal`) |
| F16 | client-qwen : ouverture de pièces jointes hors bac à sable (`os.startfile`) — mitigé par allowlist racines + extensions + `resolve(strict=True)` | `client-qwen/client.py:401-424,766-768` |
| F17 | client-qwen : `ALLOW_DOWNLOADS=True` + `target="_blank"` — comportement d'ouverture externe dépendant de WebView2 | `client-qwen/client.py:1987`, `markdown.js:8-9` |
| F18 | Champ clé API sans `autoComplete="off"` | `agent/web/src/SettingsForms.tsx:98` |
| F19 | Divulgation de chemins/ports internes dans l'UI (`data_dir`, `index_path`, « port 8001 », chemins locaux Gantt) | `SettingsForms.tsx` (~l. 285-295), `App.tsx:915`, `LocalProjectTransfer.tsx:119`, `SharedFileActions.tsx:103` |
| F20 | Tauri : jetons (`launch`, récupération) exposés à tout script de la page (URL / `window.__kiaraRecoveryToken`) | `client-tauri/src/main.rs:133-141`, `src/recovery_init.js:47` |
| F21 | URL de lancement avec jeton imprimée sur stdout en mode autonome | `client-qwen/client.py:1840` |
| F22 | Coquille SPA servie sans auth (`/`, `/app`, `/assets/`) — normal, mais toute route GET de données oubliée serait publique via `/kiara` | `agent/app/security.py:128-130` |

### 4.4 Informations (décisions de conception à documenter/garder à l'œil)

- EXE clients = credentials (token bearer + clés WG en clair, footer `QWENPROFILE1`) — `lanceur/releases.py:36-44`, `shared/kiara_shared/profiles.py:33` ; révocation append-only fail-closed (`devices.py`).
- TLS terminé chez Cloudflare pour `ia.karenax.net` : Cloudflare peut techniquement lire prompts et jetons (documenté comme accepté).
- Installateur Windows non signé Authenticode ; l'intégrité repose sur Ed25519 + TLS — `lanceur/agent_web.py:243`, `client-tauri/Build-Installer.ps1:27-37` (signature supportée mais optionnelle).
- Règle pare-feu WireGuard ouverte à toute source UDP 51820 — `lanceur/Autoriser-WireGuard.ps1` (inhérent à un serveur WG).
- `wireguard-bridge.exe` non auditable depuis le dépôt (sources Go gitignorées) — `lanceur/wireguard_access.py:21`.
- Graines privées au repos protégées uniquement par DPAPI (limite inhérente à une machine personnelle).
- `GET /health` public divulgue l'état des bases — `agent/app/main.py:232-249` (loopback).
- Clé Bearer du client qwen embarquée dans `chat.html` (`__CONFIG__`), atténuée par la CSP à nonce — `client-qwen/chat.html:62`.
- Pas de workflow CI commité ; pas de scan de secrets/dépendances automatisé.
- Code mort `cheminRefuse()` côté web (`agent/web/src/lib/gantt/files.ts:41-57`) ; 3 fichiers `.tmp` résiduels à la racine de `lanceur/` (contenu non sensible vérifié).

## 5. Protections observées (à préserver)

- **Authentification** : tokens `qwen_…` CSPRNG, stockés uniquement en sha256, `hmac.compare_digest` partout, révocations append-only fail-closed **re-vérifiées pendant le streaming** (`remote.py`) ; contexte Kiara signé HMAC-SHA256 (méthode+cible+query+opérateur, fenêtre 60 s, nonce anti-rejeu borné) — identité jamais lue du client ; cookie `httponly/samesite=strict` + `X-Agent-Token` ≥ 32 cars + contrôle `Origin`/`Host` loopback ; pont Thunderbird restreint à `moz-extension://` + token d'appairage DPAPI.
- **Autorisation** : `authorize()` fail-closed par projet (anti-IDOR) systémique dans le backend agent ; journal de commandes idempotent (`v2_` + nonce, rétention 5 000/30 j, limite anti-rejeu durable incluse aux sauvegardes).
- **Couche réseau** : binds `127.0.0.1` systématiques ; moteur refusant toute écoute non-loopback sans clé ≥ 24 cars et interdisant `CORS *` sans clé (`lanceur/core.py:150-168`) ; serveur HTTP borné anti double `Content-Length`/chunked (`kiara_shared/http.py`) ; budgets de corps par route.
- **Fichiers non fiables** : parsing dans un worker dédié (1 Go / 90 s) ; zip sans `extractall`, anti-bomb, membres sous UUID, zip-slip bloqué ; `defusedxml` pour DOCX/PPTX ; `.gan` avec rejet DOCTYPE/ENTITY + limites ; contrôles `is_relative_to` + symlink + TOCTOU (`GetFinalPathNameByHandleW`, `O_NOFOLLOW`, reparse points refusés) ; stockage par hash/UUID, jamais par nom client.
- **SSRF contenue** : DNS-pinning + `is_global` sur toutes les IP résolues, connexion à l'IP déjà validée, bearer réservé à `www.googleapis.com` en HTTPS, 50 Mio max (`source_connectors.py`) ; WebDAV : URL fixée par env serveur, HTTPS exigé, pas de redirection.
- **SQL** : 100 % paramétré ; les seules f-string portent sur des constantes internes de noms de tables.
- **Distribution** : Ed25519 + clé publique épinglée dans le profil, anti-downgrade, re-hash du binaire, smoke test, rollback ; serveur refuse de servir un binaire non vérifié ; APK : certificat de signature == certificat installé.
- **Sauvegardes** : Fernet + PBKDF2 600 000 it., sel aléatoire, manifeste sha256 vérifié, écriture atomique, rétention journalisée, restauration vérifiée ; archives agent chiffrées par blocs avec compteur anti-réordonnement.
- **Front** : CSP `script-src 'self'` + `frame-ancestors 'none'` + `nosniff` + `no-store` sur chaque réponse ; un seul `dangerouslySetInnerHTML` sur constantes internes ; markdown `html:false` + `validateLink` https-only ; rendu mail en iframe sandboxé sans `allow-scripts` + CSP interne `script-src 'none'`, images distantes masquées par défaut ; pièces jointes servies `attachment` hors types d'aperçu + CSP `sandbox` ; téléchargements same-origin vérifié + noms assainis (`AsyncDownloadLink`) ; actions destructrices confirmées (2 clics côté console) ; jeton de session jamais en localStorage ni en URL.
- **Clients** : Tauri — navigation verrouillée sur l'origine loopback du relais, fenêtres de récupération verrouillées (ports réservés, chemins `/recovery*`), écriture atomique `.gan.avant` ; Android — WebView durcie (pas d'accès fichiers/URLs, `MIXED_CONTENT_NEVER_ALLOW`, 403 hors loopback), manifeste : cleartext interdit, `allowBackup=false`, seul MainActivity exporté, AES-GCM KeyStore ; Linux — `umask 077`, `O_NOFOLLOW`, `--require-hashes`.
- **Hygiène** : aucun secret en dur sur les 7 754 fichiers suivis ; `.gitignore` couvre clés, certificats, `.db`, `.env`, `wireguard-prive/`, `sessions/`, `lanceur/*.json` (vérifié par `git check-ignore`) ; logs sans accès (`--no-access-log`), refus journalisés par hash de token, pas de stack traces renvoyées.

## 6. Pistes d'amélioration priorisées

| Priorité | Action | Bloque | Fichiers cibles | Effort |
|---|---|---|---|---|
| P0-1 | Restreindre `open-path` aux racines `AGENT_OPEN_ROOTS` (ne plus inclure les `NetworkLink`) et borner `scanFolder`/`importFolder` à une racine serveur configurée | H1, M10 | `agent/backend/app/routers/network_links.py`, route scan/import côté serveur | faible |
| P0-2 | CSP sur la console lanceur + token admin hors du DOM (cookie HttpOnly) | M4 | `lanceur/app.py`, `lanceur/web/index.html`, `app.js` | faible |
| P0-3 | `withGlobalTauri: false` + capability `remote` limitée à l'URL exacte du relais (ou sans `remote`) | M5 | `client-tauri/tauri.conf.json`, `capabilities/gantt-files.json` | faible |
| P0-4 | Ne plus écrire `phrase-recuperation.txt` en clair (secret DPAPI seul, ou phrase chiffrée + alerte) | M3 | `lanceur/backups.py:467-485` | faible |
| P0-5 | Valider `base_url`/`embedding_endpoint` (loopback ou consentement explicite) et supprimer la valeur par défaut `192.9.110.115` | M6 | `agent/app/routers/settings.py:27,60` | faible |
| P0-6 | Cloudflare Access (mTLS/SSO) sur `nas.karenax.net` | M2 | configuration Cloudflare (hors dépôt) | faible (config) |
| P1-1 | Clé API obligatoire (ou proxy authentifiant) pour l'exposition LAN 8080 ; restreindre `RemoteAddress` | M1 | `lanceur/local_network.py`, `Configurer-Qwen-LAN.ps1` | moyen |
| P1-2 | Vérifier la signature (Authenticode/Ed25519) au moment du spawn de l'installeur Tauri ; signer les archives Linux et vérifier à l'installation | M7, M8 | `client-tauri/src/main.rs:325-381`, `client-linux/installer.py`, `linux_launch.py` | moyen |
| P1-3 | Rate limiting sur `POST /connexion` (portail) et `POST /api/v1/session`, réponses 429 | F2, F13 | `lanceur/agent_web.py`, `agent/app/security.py` | moyen |
| P1-4 | DOMPurify pour le rendu mail ; iframe `sandbox` sans `allow-same-origin` ni `allow-popups-to-escape-sandbox` ; filtrer `position`/`background` dans les styles de mail | F7 | `agent/web/src/components/MessageContent.tsx` | faible |
| P1-5 | `Secure` sur le cookie de session quand servi en HTTPS ; `X-Agent-Token` sur tout non-GET | F5, F6 | `agent/app/security.py:148`, `agent/web/src/lib/http.ts` | faible |
| P1-6 | Token exigé sur **tous** les `/api/*` du lanceur (GET compris) ; masquer la tail des logs dans `/api/state` | F1 | `lanceur/app.py` `do_GET` | faible |
| P1-7 | Empreintes de tokens salées (HMAC à sel serveur) | F4 | `lanceur/remote.py`, `acces-distants.json` (migration) | faible |
| P1-8 | `defusedxml` (ou pré-check DOCTYPE/ENTITY comme `xml_input.py`) sur MSPDI et PROPFIND WebDAV | F10 | `mspdi.py:109`, `remote_files.py:126` | faible |
| P2-1 | Réutiliser `simpleName()`/`nomSansChemin()` pour **tous** les `download=` | F9 | 6 sites listés §4.3 | faible |
| P2-2 | Brouillons sensibles en `sessionStorage` ou chiffrés ; `autoComplete="new-password"` sur les champs de clés | F8, F18 | `NoteRichEditor.tsx`, `ProjectNotesPanel.tsx`, `MeetingStudio.tsx`, `SettingsForms.tsx:98` | faible |
| P2-3 | Messages d'erreur génériques côté client, détail complet en logs serveur | F11 | ~18 sites `str(exc)` | moyen |
| P2-4 | CSP `img-src` : retirer `http:`, proxy local d'images pour les aperçus | F12 | `agent/app/http_protection.py:75` | faible |
| P2-5 | Confirmation + contrôle de rôle sur « Dissocier » | M9 | `agent/web/src/App.tsx:958` | faible |
| P2-6 | Double décodage avant contrôle dans le proxy agent (ou validation finale côté agent prouvée) | F3 | `lanceur/agent_gateway.py:126-130` | faible |
| P2-7 | Android : `https:` uniquement pour `openExternal` ; ne pas embarquer la clé dans `GET /chat/<bootstrap>` | F14, F15 | `MainActivity.java:143`, `LoopbackServer.java:94` | moyen |
| P2-8 | Jetons Tauri/qwen en cookie HttpOnly plutôt qu'en URL/stdout | F20, F21 | `client-tauri/src/main.rs`, `recovery_init.js`, `client-qwen/client.py:1840` | moyen |
| P2-9 | CI avec scan de secrets + audit dépendances à chaque commit ; audit externe (ou sources dans le dépôt) du pont WireGuard | F26, §4.4 | `.github/workflows/`, `client-qwen/wireguard-tools/` | moyen |
| P3 | Hygiène : supprimer `cheminRefuse()` mort et les `.tmp` résiduels ; documenter EXE=credentials, TLS Cloudflare, règle FW WG, `/health` public ; borner `/import-json` (220 Mio) | §4.4, F13 | divers | faible |

**Recommandation d'ordre** : commencer par les P0 (toutes sont des correctifs
ciblés à faible effort qui ferment les seules chaînes complètes menant à une
ouverture de fichier arbitraire, une élévation via la console, une lecture/
écriture de fichiers via l'IPC Tauri, un déchiffrement des sauvegardes ou une
exfiltration de prompts). Les P1 concernent le réseau exposé et la chaîne de
distribution. Aucun P0 ne nécessite de refonte : l'architecture de confiance
(loopback + signatures + anti-rejeu) est déjà la bonne.

## 7. Suites proposées

- Faire valider H1 et M10 par un test dynamique sur une base isolée (preuve
  d'ouverture hors racines), comme les recettes existantes du dépôt.
- Rejouer cet audit après les correctifs P0/P1, en incluant cette fois une
  exécution dynamique (rendu des pages, endpoints d'upload) et l'audit du
  binaire `wireguard-bridge.exe`.
- Documenter explicitement le modèle de menace (mono-opérateur vs petite équipe)
  : plusieurs constats MOYENNES deviennent HAUTES en multi-opérateurs.
