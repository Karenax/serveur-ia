# Brique `lanceur` — Lanceur / superviseur Windows du serveur Kiara

Audit en lecture seule du 30 novembre 2026. Périmètre : `lanceur/` hors `lanceur/hermes-fred/`
(runtime tiers embarqué, dépendance externe hors périmètre — voir §5). Chemins relatifs depuis
la racine du dépôt.

## 1. Responsabilité

Le lanceur est le **processus superviseur local** de la poste Fred : il démarre et surveille le
moteur d'inférence Strata (Qwen local), le **service Projets** (sous-processus `agent/app`),
la **passerelle distante** derrière WireGuard, le **portail web privé** `/kiara`, le **Workspace
SQLite** des espaces personnels, les **sauvegardes chiffrées**, l'**index EG2** et le **pont
WireGuard**. Il expose une console d'administration en loopback (`app.py`, port 8765) et une
passerelle API en loopback (`remote.py`, port 8766) servie uniquement via le tunnel WireGuard
`wireguard://10.77.0.1:8766`.

## 2. Carte des fichiers

```
lanceur/
├── app.py                     # Console locale 127.0.0.1:8765 : Controller (start/stop Strata, état, GPU, logs) + Handler /api/* (token X-Launcher-Token, own_host, Origin)
├── remote.py                  # Passerelle 127.0.0.1:8766 (GATEWAY_PORT) : AccessStore (accès distants, auth Bearer→sha256, révocations) + serve_gateway() routes /v1/*
├── core.py                    # Constantes (ROOT/HOME via KIARA_DATA_DIR, PYTHON via KIARA_RUNTIME_PYTHON), read/write_json atomique, validate/build_config Strata, gestion processus (psutil), health()
├── runtime.py                 # Superviseur du moteur : subprocess lancé par Controller.start(), écrit sessions/<ts>/state.json + supervisor.log
├── operations.py              # Boucle watch 30 s (relance auto ≤3/h, ticks backups/notifications, réactivation WireGuard), cipher() Fernet PBKDF2 600k, FILES de sauvegarde
├── agent_service.py           # Supervise le service Projets : subprocess uvicorn app.main:app (127.0.0.1, port éphémère), clé AGENT_KIARA_KEY, AgentBridge, preflight, backup/restore archive Projets
├── agent_gateway.py           # Pont /v1/business/* → service Projets : proxy HTTP signé (X-Kiara-Agent-Context HMAC, kiara_shared.agent_auth), filtres chemins, MAX_BODY 272 Mo
├── agent_web.py               # Portail navigateur /kiara + /agent : sessions cookie __Host-kiara-agent (8 h, ≤4096), CSP+nonce, login par clé d'accès, proxy vers agent_gateway
├── agent_access.py            # Habilitations par appareil (rôle owner/editor/reader, project_ids) stockées dans Workspace settings (clé agent-access:<owner>)
├── agent_archive.py           # Archive Projets chiffrée (KIARA-AGENT-1, Fernet par blocs 1 Mo, ZIP_STORED, anti zip-slip)
├── workspace.py               # Workspace SQLite canonique (espaces-prives/espaces.sqlite3) : schéma, db() transactionnel WAL+authorizer, quotas, snapshot/action/context/search, backup/restore, worker lease
├── workspace_migrations.py    # Schéma versionné : VERSION=2, INDEX_SCHEMA (index lecture), ensure_supported(), upgrade() idempotent
├── workspace_{project,document,conversation,memory,knowledge}.py  # Opérations par domaine ; le caller possède la transaction ; révisions optimistes (Conflict 409)
├── workspace_types.py         # Validation (identifier 32 hex, text, MAX_TEXT 500k) + erreurs Conflict/Denied
├── bound_workspace_revision.py# Stub archivé (SystemExit) — outil one-shot historique
├── command_journal.py         # Reçus de commandes : prepare()/record() dans la même transaction, idempotence v2_, rétention 5000/30 j, floor durable par accès
├── assistant_commands.py      # Commandes assistant transactionnelles (mémoires, notes, rappels, bilans) : execute(), tick() rappels, check_intent, SCHEMA (assistant_items, assistant_commands)
├── assistant_repository.py    # Primitives : encoded/digest (sha256 JSON canonique), save() upsert assistant_items
├── memory_service.py          # Mémoires canoniques (memories/personal_memories), révisions par digest, règles d'oubli (blocked n-gram hashes), legacy_action
├── knowledge.py               # Index sémantique EG2 (connaissances-cache.sqlite3, vecteurs 768, MIN_SCORE .72), thread de synchro, reconstructible
├── embeddings.py              # EmbeddingService : subprocess embedding_worker.py (port éphémère + token), cache requêtes 64, repli GPU→CPU, tick santé
├── embedding_worker.py        # Worker EG2 privé (Bearer token, /health, /embeddings, watchdog parent + RSS 4 Go, 1 requête à la fois)
├── eg2_runtime.py + eg2-runtime.json  # Sélection carte (P2200 GPU-97ca…, cuda float32/SDPA), budgets mémoire (2200 Mo limite + 1024 Mo marge), repli CPU explicite
├── embedding_limits.py        # Budget 8192 tokens (EmbeddingGemma 2), NO_TRUNCATION, EmbeddingInputTooLong
├── gateway_commands.py        # /v1/agent/action, /v1/workspace/action, /v1/history, /v1/device, /v1/notifications/action (tailles bornées par route)
├── gateway_responses.py       # /v1/responses (SSE, file scheduler concurrente)
├── gateway_embeddings.py      # /v1/embeddings public borné : EmbeddingQueue (1 actif + 16 FIFO)
├── gateway_voice.py           # /v1/voice/max/* et /v1/voice/speech|cancel (adapters bornés)
├── gateway_cancel.py          # /v1/cancel (annulation file scheduler)
├── gateway_desktop_downloads.py # Routes téléchargement client Windows signées (DESKTOP_RELEASE/DOWNLOAD)
├── accounts.py                # Comptes mot de passe liés aux appareils : scrypt n=16384, 5 tentatives/5 min, sessions 12 h (≤4 actives), hash seul en mémoire
├── devices.py                 # Fiches appareils + Revocations : registre append-only, fail-closed si illisible (securite/revocations.json)
├── client_storage.py          # Synchro dossiers clients (donnees-clients/<id>/) : snapshots incrémentaux, manifest dossier.json signé (sha256), boucle 15 s
├── client_usage.py            # Activité clients : sessions/secondes par jour, rétention 180 j, fuseau Europe/Paris
├── backups.py                 # BackupManager : archives FREDBACKUP2 chiffrées Fernet + manifest sha256, vérifiées avant commit, copie secondaire NAS, rétention daily/weekly/monthly, catalogue sauvegardes/catalogue.json
├── backup_retention.py        # Retrait journalisé (retention-en-cours.json) : staging + commit, reprise au démarrage, jamais d'écrasement
├── restoration.py             # RestoreManager : preview/start/recover, validate_package, chemins autorisés, génération
├── external_api.py            # Appels fournisseurs externes (OpenAI/Anthropic/Codex) en sous-processus isolé, clés via stdin, 900 s max
├── codex_assets.py            # Assets Codex signés (Ed25519) servis aux clients (/v1/client/codex*)
├── android_releases.py        # Publication APK Android vérifiée (release.json + sha256) : /v1/client/android/release|download
├── wireguard_access.py        # Serveur WireGuard autonome : Engine (client-qwen/wireguard-bridge.exe, JSON stdin/stdout), peers 10.77.0.x/32, coffre DPAPI, activation, pare-feu
├── wg_crypto.py               # X25519 keypair, DPAPI CryptProtectData/UnprotectData, private_directory (icacls ACL restreint)
├── Appliquer-WireGuard.py     # Script one-shot migration : configure, redémarre la console, active le tunnel, crée un client
├── local_access.py            # LocalUserHTTPServer : accepte seulement le même utilisateur Windows (verify_request)
├── local_network.py           # Exposition LAN optionnelle (registre Windows, statut)
├── scheduler.py               # File d'inférence (capacité 16, budget arrière-plan 15 min, annulation, heartbeats)
├── http_boundary.py           # Re-export kiara_shared.http (BoundedHTTPServer, json_body borné)
├── notifications.py           # Notifications durables par espace (tables dédiées dans Workspace), prune, ≤1000/owner
├── server_state.py / runtime_diagnostics.py  # Génération/installation (reset historique), métriques lock/transaction/snapshot + diagnostics bornés
├── releases.py / signing.py / recovery_signing.py  # Distribution client Windows 3.5.63 signée Ed25519, repackage/rollback
├── voice*.py / phonon*.py     # Voix (Phonon 0.4.1 CPU, Parakeet v3 low, pack Max) — adapters gateway_voice
├── web/                       # UI statique de la console (index.html + js/css servis par app.py)
├── hermes-fred/               # HORS PÉRIMÈTRE : runtime tiers embarqué (agent natif Hermes, commit 79651b71…)
└── test_*.py (83 fichiers)    # Tests unitaires unittest (voir §9)
```

## 3. Points d'entrée

| Entrée | Signature | Rôle |
|---|---|---|
| `lanceur/app.py:660` | `if __name__ == '__main__'` → `Controller()` puis `serve(args.port)` (défaut 8765) | Démarrage console : démarre agent_service, hermes, client_storage, knowledge, voice, gateway 8766, portail web, WireGuard si activé ; boucle `server.serve_forever()` |
| `lanceur/app.py:296` | `serve(port=8765, controller=None) -> LocalUserHTTPServer` | HTTP loopback, token de session `secrets.token_urlsafe(32)` injecté dans `index.html` (`__TOKEN__`) ; `do_GET`/`do_POST` ~40 routes `/api/*` |
| `lanceur/app.py:148` | `Controller.start(settings)` / `:179 stop()` | Lance/arrête Strata via `subprocess.Popen(PYTHON, runtime.py --config …)` ; écrit `session.json` (pointeur) + `sessions/<ts>/state.json` |
| `lanceur/runtime.py:15` | `supervise(config_path, run_dir, floor)` | Superviseur fils du moteur (health, état, arrêt propre) |
| `lanceur/remote.py:442` | `serve_gateway(store, backend, port=GATEWAY_PORT=8766, agent_web_origin=None, browser_only=False)` | Passerelle API loopback : `Handler.do_GET/do_POST` routes `/v1/*`, `/v1/business/*` |
| `lanceur/agent_service.py:388` | `AgentService._start()` | `subprocess.Popen(python -m uvicorn app.main:app --host 127.0.0.1 --port <éphémère>)`, env `AGENT_KIARA_KEY`, `PB_DATABASE_URL`, `AGENT_KIARA_INFERENCE_URL=http://127.0.0.1:8766` ; sonde `/health` ≤60 s puis pose `store.agent_bridge` |
| `lanceur/agent_web.py:274` | `serve_agent_web(store, origin, port)` / handler embarqué dans `serve_gateway` | Portail `/kiara` servi sur 8766 (préfixes partagés) ou port dédié 8767 (`browser_only`) |
| `lanceur/embedding_worker.py:102` | `__main__` (sous-processus) | Worker EG2 privé : `/health`, `/embeddings` (Bearer token du parent) |
| `lanceur/Appliquer-WireGuard.py:17` | `main()` (CLI `--public-host`) | Migration one-shot : configure WireGuard, tue/reliance la console via `interface.pid.json`, poste `/api/remote/activate` |
| `maintenance/verify_project.py:85` | `python -m unittest discover -s lanceur -v` | Point d'entrée de validation (groupe `server`) |

Qui appelle quoi : `app.py` instancie `AccessStore` (`remote.py`), `Workspace`, `AgentService`,
`WireGuardAccess`, `ClientStorage`, `Operations`, `EmbeddingService` ; `serve_gateway` reçoit le
`store` et sert à la fois les clients WireGuard et le portail ; `agent_gateway.handle` est appelé
depuis `remote.py` pour `/v1/business/*` et depuis `agent_web` pour le navigateur.

## 4. Flux de données

```
Client Windows/Android (EXE/profil signé)
  → tunnel WireGuard (pont Go client-qwen/wireguard-bridge, netstack 10.77.0.1:8766)
  → lanceur/remote.py:8766 Handler (auth Bearer → sha256(acces-distants.json) + Revocations)
      → /v1/chat/completions|/v1/responses : Scheduler (file 16) → POST 127.0.0.1:<port Strata>/v1/chat/completions → SSE
         (contexte Workspace injecté avant envoi : workspace.context() → recherche FTS5 + EG2 + instructions/mémoires)
      → /v1/business/* : agent_gateway.proxy → AgentBridge HMAC → uvicorn agent/app (service Projets, Brain+ERP)
      → /v1/workspace/action|/v1/history|/v1/agent/action : gateway_commands → Workspace SQLite (transaction)
      → /v1/embeddings : file EmbeddingQueue → EmbeddingService → worker EG2 (P2200) → vecteurs 768
      → /v1/voice/* : gateway_voice → voice/voice_max (Phonon/Parakeet/pack Max)
Navigateur (portail privé) → agent_web.py (session cookie) → même proxy /kiara/* → agent_gateway
Console opérateur → app.py:8765 (/api/* token) → Controller → start/stop Strata, backups, restorations, WireGuard, releases
Ingestion document → workspace.action(document_upload) → isolated_extract (sous-processus, watchdog) → chunks FTS5 + knowledge (EG2)
Sauvegarde → BackupManager._capture (tous les locks) → FREDBACKUP2 chiffré + manifest → .qwenbackup (+ .kiara-agent) → copie secondaire → prune rétention journalisée
Synchro client → ClientStorage boucle 15 s → donnees-clients/<id>/ (dossier.json + donnees.sqlite3 + conversations/)
Rappels → Workspace.worker (thread 1 s) → assistant_commands.tick → notifications.publish
```

## 5. Dépendances

- **Briques internes** : `shared/kiara_shared` 0.1.0 (`shared/pyproject.toml`) importé directement :
  `agent_auth` (HMAC-SHA256 signé méthode/cible/opérateur + nonce, fenêtre 60 s, anti-rejeu),
  `http` (`BoundedHTTPServer`, `json_body` borné), `attachments`, `history_store`
  (`is_agent_project_id`, `HISTORY_RESET_ID`, `validate`), `releases` (DESKTOP_RELEASE/DOWNLOAD),
  `file_lock`, `thunderbird`, `version` (`VERSION='3.5.63'`, `COMMAND_NONCE_VERSION=2`).
- **`agent/`** : `agent_service.py` lance `uvicorn app.main:app` avec `PYTHONPATH=agent:shared` ;
  `agent_archive.py` appelle `app.services.backup` (create/verify/restore) en sous-processus.
- **`client-qwen/`** : `wireguard-bridge.exe` (pont Go, `client-qwen/wireguard-bridge/main.go`,
  netstack `10.77.0.1:8766`, proxy vers la passerelle avec contrôle Host/Origin), binaires
  clients `dist/`, `clients/`.
- **`toolchain/`** : `eg2-python`, `eg2-model` (EmbeddingGemma 2, `model.safetensors`),
  `eg2-gpu-benchmark-python-20261104`, `voice-max-server`, `build-python`.
- **`lanceur/hermes-fred/`** (hors périmètre) : runtime tiers embarqué ; référencé via
  `hermes_fred.configured()` / `HermesFred` depuis `app.py` et `remote.py` (`store.hermes`).
- **Librairies externes** (`lanceur/requirements.txt`) : psutil 7.2.2, cryptography 50.0.2,
  pypdf 6.21.4, python-docx 1.2.0, certifi 2026.10.19, Pillow 13.0.0. EG2
  (`requirements-eg2.txt`) : torch 2.14.1, transformers 5.19.0, sentence-transformers 6.1.0,
  torchvision 0.29.1, torchcodec 0.17.0 (worker isolé). Standard library omniprésente
  (`http.server`, `sqlite3`, `hmac`, `hashlib`).
- **Pont Go** : `client-qwen/wireguard-bridge/go.mod` (`go 1.27.1`, toolchain go1.27.4 selon
  `client-qwen/wireguard-toolchain.json` ; `ARCHITECTURE-ACTUELLE.md` documente Go 1.27.3) avec
  `golang.zx2c4.com/wireguard` (netstack) + gvisor ; binaire `client-qwen/wireguard-bridge.exe`.

## 6. Stockage et données

- **`lanceur/espaces-prives/espaces.sqlite3`** (ACL restreintes via `wg_crypto.private_directory`) :
  base Workspace canonique. Schéma 2 (`workspace_migrations.py:4 VERSION=2`, `PRAGMA user_version=2`)
  : tables `projects, documents, chunks, search (FTS5 externe content), memories, conversations,
  client_histories, policies, settings, jobs (historique, UNIQUE(owner,request_key)), events`, +
  `document_index, document_sources` (références cités), notifications, `personal_memories,
  knowledge_exclusions` (knowledge.py), `assistant_items, assistant_commands`
  (assistant_commands.py:14). Index de lecture schéma 2 (`INDEX_SCHEMA`). `secure_delete=ON`.
- **`lanceur/espaces-prives/connaissances-cache.sqlite3`** : index EG2 dérivé/reconstructible
  (`knowledge.py`, vecteurs BLOB 768, MAX_ROWS 16000, MAX_OWNER_ROWS 4000, cache 64 Mo).
- **JSON d'état** dans `lanceur/` : `acces-distants.json` (clients, hash sha256 du token),
  `comptes.json` (scrypt), `connexions.json`, `appareils-activite.json`, `reglages*.json`,
  `base-strata.json`, `wireguard.json`, `audit.json` (≤1000), `inference-errors.json` (≤50).
- **`lanceur/securite/`** : `revocations.json` (append-only, hors restauration), `generation.json`,
  `installation.json`.
- **`lanceur/wireguard-prive/`** : `secrets.dpapi`, `profils-restaures.dpapi`, `signature.dpapi`
  (DPAPI par compte Windows).
- **`lanceur/sauvegardes/`** : `catalogue.json` + archives `fred-*.qwenbackup` (FREDBACKUP2,
  Fernet PBKDF2 600k, manifest sha256 interne, ≤400 Mo) + `.kiara-agent` (archive Projets) +
  `automatisation.dpapi` (phrase automatique) + `retention-en-cours.json`.
- **`lanceur/donnees-clients/<id16>/`** : dossiers clients synchronisés (manifest `dossier.json`
  signé, `donnees.sqlite3`, conversations exportées).
- **`lanceur/clients/*.exe`** : binaires clients personnalisés (profil JSON append + footer
  `QWENPROFILE1`).
- **Données Projets** (gérées via `agent_service.data`) : `brain/project_brain.db`,
  `erp/minipilot.db`, `storage/` — sauvegardées via l'archive `.kiara-agent`.
- **Quotas** (`workspace.py:29-30`) : 20 Mo par accès (policy `storage_mb`, max 100), 50
  projets, 500 documents, 200 conversations, 50 souvenirs/esppace, 100 rappels, 128 Mo global
  (`GLOBAL_BYTES`), 2 Mo/fichier upload, 500 000 caractères extraits, 150 pages PDF.

## 7. Concurrence / transactions / idempotence

- Un seul processus Python à threads : `AccessStore.lock` (RLock) sérialise l'auth et les
  mutations d'accès ; `Workspace.db()` (`workspace.py:240`) prend `Workspace.lock` puis ouvre
  SQLite en **WAL** (`PRAGMA journal_mode=WAL`, `foreign_keys=ON`, timeout 20 s) avec un
  **authorizer** qui trace les tables modifiées, et journalise la transaction via `with db:`
  (commit/rollback implicite). Métriques `db_lock_wait` / `db_transaction` observed.
- **Révisions** : `full_revision` / `owner_revisions` / `source_revision` incrémentées post-commit
  ; conflits optimistes (`Conflict` → 409) sur projets, documents, conversations, souvenirs,
  rappels, historique client (`history_write`, `reset_id`/`generation` anti-restauration).
- **Journal de commandes** (`command_journal.py`) : `prepare()` + `record()` exécutés **dans la
  même transaction** que la mutation (`assistant_commands.execute`, `workspace.db(owner)` +
  `access_lock`). Idempotence par `request_key` : format `v2_<timestamp12hex><nonce20hex>`
  (`PATTERN` ligne 12), `UNIQUE(owner,request_key)` ; rétention `MAX_RECEIPTS=5000`,
  `KEEP_RECEIPTS=2500`, `RETENTION_MS=30 j` ; **floor durable** `command-journal-floor:<owner>`
  dans `settings` : après compactage, tout rejeu expiré échoue (`Conflict(EXPIRED)`, fail
  closed) ; les clés opaques legacy ne sont pas supprimées à l'aveugle (pool borné 5000 puis
  client actuel exigé) ; `RECOVERY={'memory_forget','reminder_cancel'}` reste disponible à quota
  plein. `derived_key()` garde l'identité d'une demande entre réessais. Négociation v2 via
  `/v1/status` (`command_nonce_version` = 2, `server_time_ms`).
- **Worker** : lease dans `settings` clé `worker` (pid+create_time+instance) pour qu'un seul
  lanceur exécute `tick()` des rappels (`workspace.py:690-757`).
- **Scheduler** (`scheduler.py`) : file 16 requêtes, budget arrière-plan 15 min
  (`BackgroundBudgetReached` → 429 + retry_after), annulation par owner/request, heartbeats SSE.
- **Rétention sauvegardes** (`backup_retention.py`) : journal `retention-en-cours.json` écrit
  avant renommage ; reprise au démarrage (`recover()`), commit catalogue puis suppression des
  seuls octets stagés vérifiés (sha256).

## 8. Sécurité

- **Console** (`app.py`) : bind 127.0.0.1 uniquement, `LocalUserHTTPServer` exige le même
  utilisateur Windows (`local_access.py:13`), contrôle `Host` (`own_host`), Origin POST, token
  `X-Launcher-Token` (comparaison `hmac.compare_digest`) ; en-têtes `nosniff`, `X-Frame-Options:
  DENY`, `no-store`.
- **Passerelle** (`remote.py`) : bind 127.0.0.1:8766, servie uniquement via le netstack WireGuard
  (pont Go : Host `10.77.0.1:8766` exigé, Origin vide, pas de requête transverse). Auth Bearer :
  seul le **sha256** du token est stocké (`acces-distants.json`), comparaison constante ;
  révocations append-only fail-closed (`devices.py:52-103`) ; suspension/expiration/hermes_pending
  ; jeton interne `kiara-internal-agent-inference` limité à `/v1/models|chat/completions|embeddings`
  et interdit de champs Kiara (project_id, etc.). Re-vérification de l'accès sous `store.lock`
  avant chaque envoi au moteur et à chaque chunk de stream.
- **Pont service Projets** : HMAC `X-Kiara-Agent-Context` (méthode+cible+opérateur+nonce, fenêtre
  60 s, anti-rejeu `kiara_shared.agent_auth.Verifier`) ; le lanceur forge l'opérateur depuis
  `agent_access.operator_for` (rôles stockés dans Workspace). Filtres anti-chemin
  (`..`, `\`, `/api/v1/open-path`, `native-capture` non-GET) dans `agent_gateway._proxy:141-145` ;
  `MAX_BODY=272 Mo` ; re-vérification `authorized()` à chaque chunk uploadé/téléchargé.
- **Portail** (`agent_web.py`) : cookie `__Host-kiara-agent` Secure/HttpOnly/SameSite=Strict,
  sessions 8 h, ≤4096, hash d'credential vérifié à chaque requête ; CSP stricte + nonce,
  `frame-ancestors 'none'` ; Origin strictement égale à l'origine HTTPS configurée.
- **Secrets** : DPAPI (`wg_crypto.protect`) pour coffre WireGuard, profils, phrase de sauvegarde
  automatique, clé web ; répertoires privés via `icacls` (inheritance:r, SID utilisateur +
  SYSTEM + Administrateurs) ; mots de passe comptes en scrypt n=16384 + sel, dummy hash pour
  timing ; phrases de sauvegarde : 12–1024 caractères, PBKDF2 600k (Fernet).
- **Validation** : `core.validate()` (bornes numériques, IPv4, origines CORS, chemins absolus
  existants), `workspace_types` (ids 32 hex, textes sans NUL), `chat_request` (whitelist de
  champs, `validate_parts` pièces jointes), tailles de corps bornées par route (`json_body`),
  PDF/DOCX parsés en **sous-processus isolé** avec watchdog (25 s, 384 Mo RSS, `isolated_extract`).
- **Limites opérationnelles** : 100 accès distants, adresses 10.77.0.2–254, rétention usage
  180 j, audit.json ≤1000, events ≤2000, document_sources ≤1999/owner et ≤11999 global,
  diagnostics bornés (pas de prompts/contenus bruts).
- **Maintenance** : flag `store.maintenance` bloque lancements, commandes, sauvegardes auto,
  accès distants (503 dédié).

## 9. Tests et recettes

- **83 tests unitaires** `lanceur/test_*.py` (unittest), exécutés par
  `maintenance/verify_project.py:85` (`python -m unittest discover -s lanceur -v`, groupe
  `server`). Couverture qualitative : `test_launcher.py`, `test_app_integrations.py`,
  `test_remote.py` (30 k lignes) + `test_remote_sources_revocation.py`, `test_workspace.py`,
  `test_workspace_worker.py`, `test_backups.py` + `test_backup_reconcile.py` +
  `test_backup_retention_safety.py`, `test_restoration*.py`, `test_agent_{service,gateway,web,access,admin,archive_long_paths,backup_acl}.py`,
  `test_assistant_commands.py`, `test_command_boundaries.py`, `test_eg2_{api,runtime}.py`,
  `test_embedding_{limits,queue}.py`, `test_gateway_{commands,responses,desktop_downloads}.py`,
  `test_devices.py`, `test_client_storage.py`, `test_accounts_updates.py`,
  `test_external_api.py`, `test_security_boundaries.py`, `test_wireguard_stable.py`,
  `test_notifications*.py`, `test_knowledge*.py`.
- Recettes documentées hors brique : `audits/2026-11-15-fusion-kiara/BASCULE.md`,
  `lanceur/SAUVEGARDES-APPAREILS.md`, `lanceur/AUDIT-CLIENT-WIREGUARD.txt`,
  `client-qwen/test_wireguard_resilience.py`, `client-qwen/wireguard-bridge/main_test.go`.

## 10. Forces constatées

- Défense en profondeur cohérente : loopback strict, même utilisateur Windows, tokens hashés,
  révocations append-only fail-closed, re-vérification de l'accès sous lock à chaque étape
  (y compris mi-stream), identités jamais prises du client (`gateway_commands.py:1`).
- Idempotence solide des commandes : reçu + mutation dans la même transaction SQLite, floor
  d'expiration durable et sauvegardé, fail-closed après compactage (`command_journal.py`).
- Sauvegardes chiffrées **vérifiées avant commit** (déchiffrement + manifest + intégrité
  SQLite), nommage géré, rétention journalisée avec reprise après crash
  (`backups.py:515-580`, `backup_retention.py`).
- Validation systématique des entrées (whitelists, bornes, chemins absolus, anti zip-slip,
  parsing documentaire isolé en sous-processus avec watchdog).
- Séparation nette moteur/embeddings/service Projets en sous-processus dédiés (ports éphémères,
  tokens dédiés), le processus lanceur ne charge ni torch ni le modèle.
- Observabilité : métriques lock/transaction/snapshot, diagnostics bornés sans contenu brut,
  audit borné, health checks.

## 11. Faiblesses / risques / dettes techniques

- **Verrou global du Workspace** : `Workspace.db()` sérialise toutes les transactions de tous les
  accès derrière un seul `RLock` process-wide (`workspace.py:240-266`) ; à forte charge
  multi-clients, c'est un goulot d'étranglement (les métriques `db_lock_wait` le mesurent mais ne
  le résolvent pas).
- **I/O disque par requête** : `AccessStore.authenticate`/`valid_owner`/`denial` relisent
  `acces-distants.json` à chaque appel et parcourent les clients en O(n) (`remote.py:220-402`) ;
  `audit()` réécrit tout `audit.json` à chaque événement (`remote.py:345-351`).
- **Monolithes HTTP** : `app.py` `Handler` (~360 lignes de routes) et `remote.py` `do_POST`
  (~250 lignes) concentrent routage + logique ; maintenabilité et testabilité réduites.
- **Clés legacy opaques** : le pool de reçus non `v2_` (5000) n'a pas d'expiration fiable —
  dette documentée (`command_journal.py:49-58`), à purger quand tous les clients seront à jour.
- **Corps très grands autorisés** sur `/v1/business/*` (MAX_BODY 272 Mo, `agent_gateway.py:16`)
  et `/v1/history` (10 Mo) ; les quotas Workspace bornent le stockage mais pas la lecture mémoire
  transitoire.
- **Pont WireGuard synchrone** : `Engine.update()` bloque jusqu'à 10 s sur une queue d'événements
  unique (`wireguard_access.py:64-71`) ; un peer update en cours bloque les autres.
- **EG2 sérialisé** : un seul slot d'encodage (`embeddings.py:38,161-196`) ; la file publique
  (16) ne protège que l'attente, pas le calcul.
- **`Appliquer-WireGuard.py`** récupère le token de console en parsant le HTML (`TokenParser`) et
  tue le processus via PID lu dans `interface.pid.json` — fragile si le format de page change.
- **Rétention usage 180 j** (`client_usage.py:15`) cohérente mais non documentée dans
  l'ARCHITECTURE ; `appareils-activite.json` croît sans prune visible côté `AccessStore`.
- Répertoires `clients-retour-3.5.x-*` encore présents (lecture `Permission denied` constatée) ;
  `bound_workspace_revision.py` est un stub archivé (OK).

## 12. Pistes d'amélioration (priorisées)

- **P0** : aucune dette bloquante identifiée à ce stade (sécurité et idempotence fail-closed
  vérifiées par les tests).
- **P1** : réduire le verrou global du Workspace (connexion par thread avec `check_same_thread=False`
  + WAL, ou sharding par owner) pour lever le goulot multi-clients ; mettre en cache
  `acces-distants.json` en mémoire avec invalidation sur `_access_changed` pour supprimer le
  re-read disque par requête d'auth.
- **P1** : planifier la purge du pool de reçus legacy opaques (exiger `v2_` à échéance annoncée
  via `/v1/status`), comme déjà prévu par le commentaire de `command_journal.py`.
- **P2** : scinder `app.py`/`remote.py` en routeurs par domaine (console, releases, backups,
  voice, business) pour réduire la taille des handlers monolithiques.
- **P2** : borner MAX_BODY business (ex. 64 Mo) et streamer les gros uploads hors mémoire.
- **P2** : rendre `Engine.update` asynchrone (file de commandes peers) et remplacer le parsing
  HTML de `Appliquer-WireGuard.py` par un endpoint JSON dédié.
- **P2** : documenter la rétention 180 j de `client_usage.py` dans `ARCHITECTURE-ACTUELLE.md`
  et purger `appareils-activite.json` des clients supprimés.
