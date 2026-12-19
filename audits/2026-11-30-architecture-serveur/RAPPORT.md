# Audit complet de l'architecture du code serveur IA — rapport d'ensemble

Audit réalisé le 30 novembre 2026, en lecture seule, sur le dépôt `D:\Serveur IA` (branche `main`,
commit `29c4956`). Périmètre : **tout le code serveur** — `agent/` (service Projets + portail web),
`lanceur/` (lanceur/superviseur Windows, hors `hermes-fred/` embarqué), `shared/kiara_shared`,
`Strata-src/` (moteur d'inférence C++/CUDA). Les clients (`client-qwen`, `client-tauri`,
`client-android`, `client-linux`, `client-voice`) n'entrent dans le périmètre que comme
consommateurs des interfaces serveur.

Méthode : cartographie complète, puis audit brique par brique mené en parallèle par six auditeurs
dédiés, dont les rapports détaillés sont dans [`bricks/`](bricks/) :

| Brique | Rapport détaillé | Taille du code |
|---|---|---|
| Service Projets — app FastAPI front | [bricks/agent-app.md](bricks/agent-app.md) | ~110 fichiers Python |
| Service Projets — backend ERP/Brain | [bricks/agent-backend.md](bricks/agent-backend.md) | 91 services + 30 routeurs, ~76 tables |
| Moteur Gantt + éditeur web/offline | [bricks/gantt-planning.md](bricks/gantt-planning.md) | 55 fichiers moteur + routes + composants web |
| Portail web privé (SPA React/Vite) | [bricks/agent-web.md](bricks/agent-web.md) | 368 fichiers TS/TSX |
| Lanceur / superviseur Windows | [bricks/lanceur.md](bricks/lanceur.md) | ~130 modules + 83 tests |
| Paquet partagé `kiara_shared` | [bricks/06-shared.md](bricks/06-shared.md) | 18 modules |
| Moteur d'inférence Strata (C++/CUDA) | [bricks/07-strata.md](bricks/07-strata.md) | ~190 sources C++/CUDA + serveur Python |

Sections : 1. vision d'ensemble · 2. schéma complet de l'ensemble · 3. audit brique par brique ·
4. dettes transverses · 5. pistes d'amélioration priorisées.

---

## 1. Vision d'ensemble

Le serveur IA de Kiara est un **monolithe modulaire volontaire** sur le poste Windows de Fred,
organisé en **processus séparés** plutôt qu'en services distribués :

- un **lanceur/superviseur** (`lanceur/app.py`) qui possède la console opérateur en loopback et
  démarre/veille tous les autres processus ;
- un **service Projets** (`agent/`, processus `uvicorn`) qui concentre l'API métier (Brain +
  ERP + workspace + Gantt) et sert le portail web ;
- un **moteur d'inférence local** Strata (C++/CUDA + serveur HTTP Python) ;
- des **workers dédiés** (embeddings EG2 sur P2200, voix Phonon/Parakeet/pack Max, Hermes privé)
  lancés en sous-processus, jamais importés dans le processus principal ;
- un **paquet partagé** `kiara_shared` (0.1.0) qui fournit les primitives de confiance
  (auth signée, HTTP borné, signatures Ed25519, identifiants de commandes v2) avec une dépendance
  strictement unidirectionnelle : tout le monde l'importe, il n'importe personne.

La frontière de confiance réseau est nette : loopback `127.0.0.1` partout en interne, exposition
externe uniquement via le **tunnel WireGuard** (`wireguard://10.77.0.1:8766`) avec auth Bearer
hashée, révocations append-only fail-closed, et ponts internes signés HMAC
(`X-Kiara-Agent-Context`). Les autorités de données sont séparées et documentées
(`maintenance/CONTRATS-DONNEES.md`) : ERP et Brain pour le portefeuille de projets, Workspace
SQLite pour les espaces privés, index EG2 comme donnée dérivée reconstructible, sauvegardes
chiffrées `FREDBACKUP2` vérifiées avant commit.

Points forts transverses constatés par tous les auditeurs : défense en profondeur cohérente
(fail-closed, bornes partout, anti-rejeu, anti zip-slip), migrations « backup-first » avec
registre `schema_migrations`, idempotence des commandes par reçus transactionnels (journal avec
floor durable), concurrence par révisions (OCC, 409 explicites), sauvegardes chiffrées vérifiées
bout en bout, tests nombreux (83 tests lanceur, 155 tests web, suite `maintenance/verify_project.py`).

---

## 2. Schéma complet de l'ensemble

### 2.1 Déploiement — processus, ports et frontières de confiance

```mermaid
flowchart TB
    subgraph EXT["Frontière externe"]
        CLIENT["Clients Kiara<br/>Windows 4.0.32 / 3.5.63 · Android 1.0.26 · Linux 3.5.62"]
        NAV["Navigateur — portail privé /kiara"]
        OPER["Opérateur — console locale"]
    end

    subgraph WG["Pont WireGuard (Go 1.27.x, netstack)<br/>client-qwen/wireguard-bridge.exe — 10.77.0.1:8766"]
    end

    subgraph HOST["Poste Fred — processus du serveur IA"]
        direction TB
        LANC["lanceur/app.py — console<br/>127.0.0.1:8765 (token X-Launcher-Token, même user Windows)"]
        GW["lanceur/remote.py — passerelle API<br/>127.0.0.1:8766 (Bearer→sha256, révocations fail-closed)"]
        PORTAIL["lanceur/agent_web.py — portail /kiara<br/>session cookie __Host- (8 h) sur 8766 (ou 8767)"]
        SVC["Service Projets — uvicorn agent/app/main.py<br/>127.0.0.1:port éphémère (AGENT_KIARA_KEY, HMAC X-Kiara-Agent-Context)<br/>sert la SPA agent/web/dist sous /app"]
        STRATA["Strata — serve/server.py<br/>127.0.0.1:8080 (api_key) → sous-processus `strata --serve` (stdin/stdout)"]
        EG2["Worker EG2 — embedding_worker.py<br/>port éphémère (P2200, float32/SDPA, repli CPU)"]
        VOIX["Voix — Phonon 0.4.1 CPU · Parakeet v3 · pack Max (worker dédié)"]
        HERMES["Hermes privé — ports 8643/8768<br/>(runtime tiers embarqué, hors périmètre)"]
        LANC -. supervise .-> STRATA
        LANC -. supervise .-> SVC
        LANC -. lance .-> EG2
        LANC -. lance .-> VOIX
        LANC -. lance .-> HERMES
        GW -. proxy signé /v1/business/* .-> SVC
        PORTAIL -. proxy /kiara/* .-> SVC
        GW -. proxy /v1/chat/completions .-> STRATA
        GW -. file 1+16 .-> EG2
        SVC -. AGENT_KIARA_INFERENCE_URL .-> GW
    end

    CLIENT -->|tunnel WireGuard| WG --> GW
    NAV -->|HTTPS portail| PORTAIL
    OPER -->|loopback| LANC
```

Ports et interfaces : console `8765` · passerelle `8766` (WireGuard `10.77.0.1:8766`) · portail
`8766`/`8767` · Strata `8080` · service Projets et worker EG2 sur ports éphémères · Hermes
`8643`/`8768`. Aucun composant n'écoute hors loopback sauf via le tunnel.

### 2.2 Flux principal — requête de chat d'un client jusqu'à la réponse du modèle

```mermaid
flowchart LR
    A["Client Kiara"] -->|"POST /v1/chat/completions<br/>Bearer + appareil"| B["Passerelle remote.py:8766<br/>auth sha256 + révocations + re-check à chaque chunk"]
    B -->|"file Scheduler (16) + budget 15 min"| C["Strata 127.0.0.1:8080<br/>POST /v1/chat/completions (SSE)"]
    C -->|"protocole lignes GEN/T/DONE"| D["strata --serve (C++/CUDA)<br/>VRAM + RAM épinglée ~34 Go + CPU<br/>KV INT8, cache experts, prefill GEMM"]
    D -->|SSE| C -->|SSE| B -->|SSE| A
    B -. injecte contexte .-> E["Workspace SQLite<br/>FTS5 + mémoires + instructions"]
    B -. embeddings .-> F["EG2 P2200 → index storage/eg2"]
    G["Service Projets (agent/app)"] -->|"AGENT_KIARA_INFERENCE_URL → passerelle"| B
    G -->|"chat avec citations EG2 (unified_search)"| H["Brain + ERP SQLite"]
```

### 2.3 Flux portail web et service Projets

```mermaid
flowchart LR
    NAV["Navigateur"] -->|"/kiara/… cookie __Host-kiara-agent"| AW["agent_web.py — portail"]
    AW -->|"proxy signé HMAC X-Kiara-Agent-Context"| AG["agent_gateway.py → AgentBridge"]
    AG -->|"uvicorn 127.0.0.1:éphémère, AGENT_KIARA_KEY"| APP["agent/app/main.py — FastAPI<br/>~60 routeurs (app + backend ERP montés)"]
    APP --> APPDB["Brain SQLite (agent/project_brain.db)"]
    APP --> ERP["ERP SQLite (MINIPILOT_HOME/minipilot.db) — backend/app"]
    APP --> GANTT["Moteur Gantt — backend/app/services/gantt<br/>(contrat kiara.contrat-calcul/1, snapshots, .gan)"]
    APP --> WS["Workspace via lanceur (workspace_jobs)"]
    APP -->|"sert dist/ en no-store"| SPA["agent/web — SPA React 19/Vite sous /app"]
    APP -->|"workers: triage mail, cdc, audio, documents,<br/>knowledge, note bridge, live speech"| JOBS["Files durables SQLite + threads in-process"]
```

### 2.4 Autorités des données, dérivés et sauvegardes

```mermaid
flowchart TB
    subgraph AUTORITES["Bases canoniques (autorité)"]
        ERP["ERP SQLite — projets, documents, notes,<br/>planning/Gantt, livrables, revues, outbox"]
        BRAIN["Brain SQLite — sources, connaissances,<br/>propositions, séances de réunion"]
        WSP["Workspace SQLite (schéma 2, WAL) — espaces privés,<br/>accès, mémoires, conversations publiées,<br/>commandes + journal (5000 reçus / 30 j, floor durable)"]
    end
    subgraph DERIVES["Données dérivées (invalidables/reconstructibles)"]
        EG2["Index EG2 (storage/eg2/index.db, WAL)<br/>+ connaissances-cache.sqlite3"]
        FTS["FTS5 Workspace"]
        PROJ["Projections Brain (notes → sources)"]
    end
    subgraph COPIES["Copies et sauvegardes"]
        BK["FREDBACKUP2 chiffré Fernet + manifest sha256,<br/>vérifié avant commit · copie secondaire NAS · rétention journalisée"]
        ARCH["Archive Projets .kiara-agent (chiffrée, séparée)"]
        CLIENT["donnees-clients/<id>/ — synchro dossiers clients (manifest signé)"]
        HIST["Historique/brouillons client — copie locale, conflits par synchro"]
    end
    ERP --> PROJ
    BRAIN --> EG2
    WSP --> FTS
    ERP & BRAIN & WSP --> BK
    ERP --> ARCH
    WSP -. synchro .-> CLIENT
    BK -. restore vers dossier neuf uniquement .-> ERP
```

### 2.5 Matrice des dépendances entre briques

| Depuis \ Vers | `kiara_shared` | `lanceur` | `agent/app` | `agent/backend` | `agent/web` | `Strata-src` |
|---|---|---|---|---|---|---|
| `lanceur` | import direct (~25 fichiers) | — | **sous-processus uvicorn + HTTP/HMAC** (aucun import) | idem via `app.main` | sert `web/dist` (fichiers) | lance/supervise le processus, HTTP 8080 |
| `agent/app` | import direct (auth, workers, thunderbird, attachments) | lancé par `agent_service.py` (env `PB_*`, `AGENT_KIARA_KEY`) | — | **importe `backend.app`** (routeurs montés dans `main.py`) | sert `dist/` | via passerelle (`AGENT_KIARA_INFERENCE_URL`) |
| `agent/backend` | via `app.*` | — | **37 fichiers importent `app.*`** (couplage bidirectionnel — dette) | — | — | — |
| `agent/web` | — | réécriture de préfixe côté `agent_gateway.py` | appels HTTP `/api/v1/*`, `/v1/*` | idem | — | — |
| `Strata-src` | `kiara_shared.attachments` (côté passerelle) | HTTP loopback + lancement processus | HTTP via passerelle | — | app web embarquée (`serve/web`) | — |
| `kiara_shared` | — | **unidirectionnel : n'importe personne** | | | | |

Arborescence synthétique du code serveur :

```
Serveur IA (poste Fred)
├── lanceur/                 # superviseur : console 8765, passerelle 8766, portail /kiara, WireGuard,
│                            #   Workspace SQLite (schéma 2), journal de commandes, sauvegardes FREDBACKUP2,
│                            #   EG2/embeddings, voix, releases signées, 83 tests
│   └── hermes-fred/         # runtime tiers embarqué (hors périmètre)
├── agent/
│   ├── app/                 # service Projets FastAPI : 19 routeurs + ~70 services, Brain DB,
│   │                        #   sécurité (local_guard, HMAC), workers, sauvegardes, secrets DPAPI, EG2
│   ├── backend/app/         # ERP : 30 routeurs, 91 services (~76 tables), dont services/gantt/ (55 fichiers)
│   ├── web/                 # portail privé : SPA React 19/Vite (368 fichiers TS/TSX, dist ~2,3 Mo)
│   ├── extensions/          # connecteurs (thunderbird-agent, infomaniak-auto-local)
│   ├── scripts/ storage/ tests/ docs/  # recettes, stockage brut, tests, ADR et doc Gantt
├── shared/kiara_shared/     # paquet partagé 0.1.0 : auth HMAC, HTTP borné, Ed25519, request_ids v2,
│                            #   history chiffrée, profils WireGuard, vocal — dépendance unidirectionnelle
└── Strata-src/              # moteur d'inférence C++/CUDA : serve/ (HTTP Python) → `strata --serve`,
                             #   src/{artifact,core,kernels,prefill,program,spec,ngram}, tests CTest
```

---

## 3. Audit brique par brique (résumé exécutif)

### 3.1 `agent/app` — service Projets, façade FastAPI
([rapport détaillé](bricks/agent-app.md))
Monte ~60 routeurs (19 propres + ~35 du backend ERP) dans `main.py`, démarre les workers du
lifespan par groupes (`AGENT_WORKER_GROUPS`), sert la SPA `web/dist`. Sécurité en couches :
`local_guard` (signature Kiara `X-Kiara-Agent-Context` ou session locale), middleware
`HTTPProtection` (budgets de corps en streaming, CSP/nosniff/no-store), `project_access.authorize`
fail-closed réutilisé par HTTP et dispatch interne. Concurrence : CAS sur révisions (409), claims
atomiques de jobs, file d'inférence bornée, sandbox de parsing documentaire (Job Object). Forces :
migrations backup-first, sauvegardes offline vérifiées, secrets DPAPI. Dettes : `main.py`
monolithique, `asyncio.run` dans des handlers sync, `local_dispatch` par introspection,
pas de WAL sur Brain, `templates/` vide.

### 3.2 `agent/backend` — ERP/Brain du service Projets
([rapport détaillé](bricks/agent-backend.md))
L'ancien « MiniPilot » absorbé : ~76 tables, migrations enregistrées (`schema_migrations`,
backup vérifié avant toute DDL), historiques immuables protégés par triggers, jobs asynchrones en
files durables SQLite + threads avec verrou OS (`WorkerLease`). Idempotence par `command_id` +
sha256, OCC par révision pour le planning. Dettes principales : **couplage bidirectionnel avec
`agent/app`** (37 fichiers importent `app.*`), `init_db()` monolithique, pas de WAL (journal
DELETE), ALTER inline manuels, limites en dur non configurables, dépendance de démarrage à
`install_gantt_schema`.

### 3.3 Moteur Gantt et planning
([rapport détaillé](bricks/gantt-planning.md))
Moteur de calcul déterministe en Python pur (`services/gantt/`, contrat versionné
`kiara.contrat-calcul/1`, condensat SHA-256), le même code embarqué côté client Windows pour le
hors ligne — un seul moteur, deux exécutions. Snapshot immuable rejoué et comparé côté serveur,
simulation sans mutation avec jeton HMAC lié à projet/opérateur/révision, apply transactionnel
(verrou SQLite réel, journal immuable `project_planning_changes`, idempotence par `request_id`).
Import/export `.gan` binaire borné (8 Mo) sans parseur XML générique, aller-retour prouvé en
recette (profil GanttProject 3.3.3330). Dettes : scan O(n) de l'idempotence dans `apply.py`,
`source_conservee` en 501 non branché, secret de jeton éphémère par processus (dangereux en
multi-worker), annulation mono-niveau, deux chemins de projection (`legacy.py` vs
`projection.py`), `GanttWorkspace.tsx` monolithique (2080 lignes).

### 3.4 `agent/web` — portail privé
([rapport détaillé](bricks/agent-web.md))
SPA React 19/Vite volontairement minimale (2 dépendances runtime), routeur URL maison, une seule
couche HTTP (`lib/http.ts`, token, invalidation 403, timeouts), SSE défensif (curseur, backoff,
validation de frames), chargement lazy rejouable des vues, préférences d'apparence partagées par
origine avec le client Windows. Bundle compact (2,3 Mo), 155 tests colocalisés. Dettes :
`App.tsx` (1731 l.) et `WorkspaceShell.tsx` (731 l.) monolithiques, `components/` au plat
(248 fichiers), doublement des chunks de retry, vitest 5 vs vite 7 sans couverture mesurée,
fichiers de recette dans `src/`, pas de mode hors ligne applicatif (diagnostic + polling).

### 3.5 `lanceur` — superviseur Windows
([rapport détaillé](bricks/lanceur.md))
Cœur du poste : console 8765 (token, same-user), passerelle 8766 derrière WireGuard (auth Bearer →
sha256, révocations append-only fail-closed, re-vérification sous lock à chaque chunk), Workspace
SQLite schéma 2 (WAL + authorizer + RLock global, quotas, FTS5), journal de commandes (reçu +
mutation dans la même transaction, `v2_` timestamp+nonce, rétention 5000/30 j, floor durable
fail-closed), assistant/mémoires transactionnels, sauvegardes `FREDBACKUP2` chiffrées et vérifiées
avant commit avec rétention journalisée et reprise, EG2 sur P2200 (worker isolé, budgets), pont
WireGuard (Go, JSON stdin/stdout, coffre DPAPI), releases signées Ed25519. Dettes : verrou global
du Workspace (goulot multi-clients), relecture disque d'`acces-distants.json` par requête d'auth,
handlers monolithiques (`app.py`, `remote.py`), pool de reçus legacy opaques à purger, MAX_BODY
272 Mo sur `/v1/business/*`, pont WireGuard synchrone, parsing HTML dans `Appliquer-WireGuard.py`.

### 3.6 `shared/kiara_shared` — paquet partagé 0.1.0
([rapport détaillé](bricks/06-shared.md))
18 modules, une seule dépendance externe (`cryptography` épinglée 50.0.2), install editable
partout, embarqué dans les clients Windows/Linux. Contrats : auth HMAC anti-rejeu
(`agent_auth`), HTTP loopback borné, validation messages/PJ, historique chiffré + verrous
cross-process, profils WireGuard signés, signatures Ed25519 des releases, identifiants de
commandes `v2_`, pont Thunderbird, contrôleur vocal. Alias de compatibilité propres pour les
anciens noms Windows. Dettes : aucun test unitaire dédié au paquet, `version.py` = 3.5.63 (canal
classique, potentiellement trompeur), double validation dans `history_store`, assemblage du shell
par regex d'ancres, vocal Max Windows-only.

### 3.7 `Strata-src` — moteur d'inférence local
([rapport détaillé](bricks/07-strata.md))
Moteur C++/CUDA (source auditée 0.1.35) servi par `serve/server.py` (HTTP 8080, OpenAI/Anthropic)
qui pilote le binaire `strata --serve` via un protocole ligne stdin/stdout. Architecture en
couches lisible : artifact GGUF → core (device, arènes VRAM/RAM épinglée, graphes CUDA, session,
cache d'experts, snapshots de conversation) → kernels CPU AVX2/512 + CUDA → prefill GEMM →
`program/generate.cpp`. Intégration Kiara **purement par HTTP loopback et processus**, aucune
import — excellente isolation. Dettes : **divergence source (0.1.35) / binaire déployé (0.1.56)**,
la route `/v1/responses` consommée par le lanceur n'existe pas dans cette source ;
`api_key` vide par défaut en loopback ; watchdog par `std::abort()` (rechargement complet) ;
`generate.cpp` = 6603 lignes ; mono-séquence FIFO (la latence est gérée côté lanceur) ;
`.venv/` versionné dans l'arborescence ; `bench/micro/` absent du checkout.

---

## 4. Dettes transverses (ce qui traverse plusieurs briques)

1. **Couplage `agent/app` ↔ `agent/backend` bidirectionnel** : `main.py` monte les routeurs du
   backend, et 37 fichiers du backend importent `app.*`. Le « monolithe modulaire » est réel mais
   la frontière s'efface ; rien n'empêche le backend de lire l'état interne de l'app.
2. **Verrous et journaux non WAL sur les bases cœur** : Brain et ERP en journal DELETE (WAL
   uniquement sur Workspace et l'index EG2) ; verrou global `RLock` sur tout le Workspace côté
   lanceur. C'est le principal goulot de concurrence identifié.
3. **Handlers/fichiers monolithiques** : `main.py` (~60 routeurs), `lanceur/app.py` + `remote.py`
   (handlers de plusieurs centaines de lignes), `App.tsx`/`WorkspaceShell.tsx`/`GanttWorkspace.tsx`
   côté web, `generate.cpp` (6603 l.) côté moteur.
4. **Divergence source/binaire Strata** : la source du dépôt (0.1.35) ne couvre pas la route
   `/v1/responses` du binaire déployé (0.1.56) — toute revue de code du moteur porte aujourd'hui
   sur une version fantôme.
5. **Bypass de test** (`AGENT_TESTING`, `AGENT_START_WORKERS=0`) et secrets éphémères par processus
   (`AGENT_GANTT_PREVIEW_SECRET` non exigé) : sûrs en l'état, mais à documenter comme interdits en
   production et à verrouiller en multi-worker.
6. **Dette de compatibilité planifiée** : pool de 5000 reçus opaques legacy dans le journal de
   commandes, à purger à échéance annoncée via `/v1/status`.
7. **Observabilité partielle** : métriques lock/transaction/snapshot et diagnostics bornés existent
   côté lanceur, mais pas de couverture de tests mesurée (web), pas de rétention déclarée des
   traces IA côté ERP (`cdc_llm_runs`), pas de rate limiting applicatif sur les uploads.

---

## 5. Pistes d'amélioration priorisées

### P0 — à traiter avant toute évolution risquée

| # | Piste | Où | Pourquoi |
|---|---|---|---|
| P0-1 | **Aligner la source Strata sur le binaire déployé** : taguer/publier la source 0.1.56 (delta 0.1.35→0.1.56 incluant `/v1/responses`) | `Strata-src/`, `lanceur/gateway_responses.py:186` | la route consommée en production n'est couverte ni par la revue ni par les tests de cette source |
| P0-2 | **Durcir le démarrage de Strata** : refuser `--host 0.0.0.0` sans `api_key` non vide | `Strata-src/serve/server.py`, `lanceur/base-strata.json:91` | `api_key: ""` désactive l'auth ; une exposition non loopback serait ouverte |
| P0-3 | **Exiger `AGENT_GANTT_PREVIEW_SECRET` (≥32 car.) en production** et refuser le mode multi-worker sans lui | `agent/backend/app/services/gantt/access.py:122` | en mode éphémère par processus, les jetons de simulation sont invalides entre workers |
| P0-4 | **Brancher ou retirer `source_conservee`** (501 aujourd'hui) | `routers/project_gantt_imports.py:83-86` | l'API admet une option non implémentée |
| P0-5 | **Déplacer les `asyncio.run` des handlers sync** vers des handlers `async`/threadpool dédié | `agent/app/routers/core.py`, `routers/settings.py` | recrée une event loop par appel ; fragile et coûteux |
| P0-6 | **Découpler `backend/app` de `agent/app`** : déplacer `db_support`/config partagés dans `kiara_shared` (ou `backend_common`) | 37 fichiers `backend/app` importent `app.*` | rend le backend testable et exécutable isolément |
| P0-7 | **Orchestrateur de migrations ERP par domaine** (validate → backup → install → record, ordre déclaré et testé), dépendance à `install_gantt_schema` rendue explicite/optionnelle | `agent/backend/app/db.py:60-210` | `init_db()` monolithique difficile à auditer |

### P1 — à planifier dans le prochain cycle

| # | Piste | Où |
|---|---|---|
| P1-1 | **WAL + checkpoints bornés sur Brain et ERP**, `busy_timeout` configurable ; snapshots toujours via `backup_sqlite` | `agent/app/db_support.py`, `agent/backend/app/db.py` |
| P1-2 | **Lever le verrou global du Workspace** (connexions par thread + WAL, ou sharding par owner) ; mettre `acces-distants.json` en cache mémoire avec invalidation sur `_access_changed` | `lanceur/workspace.py:240-266`, `lanceur/remote.py:220-402` |
| P1-3 | **Indexer l'idempotence Gantt** : table dédiée `gantt_apply_requests` ou index `(project_id, action)` au lieu du scan O(n) | `services/gantt/apply.py:71-78` |
| P1-4 | **Refuser strictement le `.gan` tronqué** à l'import applicatif (diagnostic conservé pour l'aperçu) | `services/gantt/gan/profiles.py:140-141` |
| P1-5 | **Unifier les deux projections Gantt** (`legacy.py` vs `projection.py`) ou documenter leurs divergences | `services/gantt/` |
| P1-6 | **Remplacer `local_dispatch` par un registre explicite** (méthode → callable) ou des appels de service directs | `agent/app/services/local_dispatch.py` |
| P1-7 | **Borner `memory.index_path` à `storage/eg2/`** et réduire/soumettre à confirmation le budget `/import-json` (220 Mio) | `agent/app/services/eg2_memory.py`, `http_protection.py` |
| P1-8 | **Migrations déclaratives up/down testé** (mini-gestionnaire ou Alembic) à la place des ALTER inline | `agent/backend/app/db.py:165-197` |
| P1-9 | **Découper les monolithes web** (`App.tsx`, `WorkspaceShell.tsx`, `GanttWorkspace.tsx`) + couverture Vitest v8 avec seuil dans `verify_project.py` | `agent/web/src/` |
| P1-10 | **Découper `generate.cpp` par domaine** et remplacer le watchdog `std::abort()` par un arrêt gracieux avec checkpoint | `Strata-src/src/program/generate.cpp` |
| P1-11 | **Planifier la purge du pool de reçus legacy opaques** (exiger `v2_` à échéance annoncée via `/v1/status`) | `lanceur/command_journal.py:49-58` |

### P2 — à embarquer au fil de l'eau

| # | Piste | Où |
|---|---|---|
| P2-1 | Limites opérationnelles configurables (tailles, batchs, plafonds) au lieu de constantes en dur ; rétention explicite des traces IA `cdc_llm_runs` | `agent/backend` (`milestone_scan.py`, `project_archive.py`, `cdc_llm_runs`) |
| P2-2 | Rate limiting léger sur les uploads (`/v1/sources`, `/import-json`) ; documenter les variables `AGENT_TESTING*` comme interdites en production | `agent/app` |
| P2-3 | Annulation Gantt multi-niveaux par `change_id` ; verrou inter-processus sur le répertoire d'exports | `services/gantt/apply.py`, `services/gantt/reports/jobs.py` |
| P2-4 | Scinder les handlers monolithiques du lanceur en routeurs par domaine ; borner MAX_BODY business (ex. 64 Mio) ; `Engine.update` asynchrone ; endpoint JSON à la place du parsing HTML de `Appliquer-WireGuard.py` ; purger `appareils-activite.json` | `lanceur/app.py`, `remote.py`, `agent_gateway.py:16`, `wireguard_access.py`, `Appliquer-WireGuard.py` |
| P2-5 | Web : regrouper `components/` par domaine, versionner les clés `localStorage`, déplacer les recettes hors de `src/`, aligner vitest sur vite 7, ne pas doubler les chunks de retry | `agent/web/src/`, `vite.config.ts` |
| P2-6 | Tests unitaires dédiés à `kiara_shared` (request_ids, profiles, releases, attachments, agent_auth, file_lock) exécutés par `verify_project.py` ; clarifier `version.py` (3.5.63 = canal classique) ; dé-dupliquer `history_store.validate` ; test de régression des ancres `<!-- shell:… -->` | `shared/` |
| P2-7 | Strata : retirer `.venv/` du dépôt, restaurer ou documenter `bench/micro/`, exposer les compteurs du watchdog dans `/metrics`, documenter `RESUME/REUSED` | `Strata-src/` |
| P2-8 | Nettoyages : `templates/` vide, double `BASE_DIR` dans `config.py`, priorité `and`/`or` explicite dans `body_budget`, imports relatifs uniformes dans `routers/workspace.py`, documenter la rétention 180 j de `client_usage.py` dans `ARCHITECTURE-ACTUELLE.md` | divers |

---

## 6. Limites de cet audit

- Audit en **lecture seule** sur le dépôt au commit `29c4956` ; aucun test exécuté pendant
  l'audit, aucune donnée de production inspectée (les bases `agent/project_brain.db` etc. n'ont
  pas été ouvertes en écriture).
- `lanceur/hermes-fred/` (runtime tiers embarqué, commit `79651b71…`) est mentionné comme
  dépendance externe mais hors périmètre.
- La source `Strata-src/` (0.1.35) ne correspond pas exactement au binaire déployé (0.1.56) —
  voir P0-1 ; les constats sur Strata portent sur la source du dépôt.
- Les constats de performance (goulots, verrous) sont issus de la lecture du code et des métriques
  existantes, pas de nouvelles mesures de charge.
