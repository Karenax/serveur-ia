# Brique `agent/app` — Service Projets Kiara (FastAPI frontal)

## 1. Responsabilité

`agent/app` est le **service Projets** de Kiara : l'application FastAPI frontale du serveur local
(console / portail privé). Elle sert l'interface web SPA (`/app` depuis `agent/web/dist`), les API
« Brain » historiques (`/v1/*` : sources, triage, propositions, connaissance, mémoire, chat),
les vues « workspace » unifiées (`/api/v1/workspace/*`), les séances de réunion
(`/api/v1/meeting-sessions/*`), et absorbe l'ancien MiniPilot en montant ses routeurs ERP sous
`/api/v1/*` via `agent/backend`. Elle orchestre l'ingestion de sources (mails, audio, documents),
leur indexation mémoire EG2, le chat avec citations, et expose les primitives de sauvegarde
offline. Elle est lancée par le lanceur (`lanceur/agent_service.py`) via
`uvicorn app.main:app` sur `127.0.0.1`, avec `AGENT_KIARA_KEY` signant chaque requête du pont Kiara.

## 2. Carte des fichiers

```
agent/app/
├── main.py                     # Monte l'app FastAPI, le lifespan (workers), les ~60 routeurs, /health, /ui, SPA /app
├── config.py                   # Settings pydantic-settings (PB_*): database_url (Brain SQLite), storage_dir, memory_engine
├── db.py                       # Engine/SessionLocal SQLAlchemy + init_db() (migrations, sauvegardes préalables, DPAPI)
├── db_support.py               # Pragmas SQLite (FK ON, busy_timeout), backup_sqlite (snapshot vérifié), record_schema
├── security.py                 # Garde HTTP local_guard: mode signé Kiara (AGENT_KIARA_KEY) ou session locale (cookie/token)
├── http_protection.py          # Middleware: budgets de corps en streaming + en-têtes de sécurité (CSP, nosniff, no-store)
├── operational_limits.py       # Capacités partagées: tailles import, durées inférence/transcription, files d'attente
├── models.py                   # Domaine canonique Brain: Project, Source, SourceArtifact, KnowledgeItem, Proposal, ...
├── workspace_models.py         # Tables workspace ajoutées dans la base Brain (TriageJob, AssistantThread, MailEnrichmentJob)
├── source_library_models.py    # Bibliothèque de sources: LibraryItem/LibraryVersion (tables foresight_*)
├── meeting_session_models.py   # Schéma capture de séances (MeetingSession, chunks, commandes), installé à part
├── meeting_session_schemas.py / meeting_notes_publication_schemas.py   # Schémas Pydantic associés
├── schemas.py                  # Schémas Pydantic communs (BaseModel strict extra=forbid, ChatQuery borné, ...)
├── routers/                    # 19 routeurs (voir §3)
│   ├── core.py                 # /v1/projects, /v1 (knowledge), /v1/resolution, /v1/proposals, mémoire + /chat(/stream)
│   ├── workspace.py            # /api/v1/workspace: propositions/knowledge/meetings/jobs unifiés, fils assistant (révisions)
│   ├── settings.py             # /v1/settings: sections ai/mail/memory, tests de connexion, récupération mémoire
│   ├── sources.py, ingest_folder.py, triage.py, thunderbird.py, mail_search.py, search.py
│   ├── embedding_channel.py    # /v1/settings/embedding-channel: diagnostic EG2 (rank/test)
│   ├── meeting_sessions.py, session_assistant.py, session_calendar.py, session_export.py, meeting_notes_publication.py
│   ├── kiara_admin.py           # /internal/kiara: découverte privée pour le service Kiara (conversations, mémoires)
│   ├── source_library.py, source_search.py, fusion_insights.py, native_capture.py
├── services/                   # ~70 services (voir §4): child_process, inference_scheduler, local_dispatch, ai_client, ...
└── templates/                  # Répertoire vide (résidu Jinja; le HTML servi vient de agent/web/dist)
```

Rôles clés des services : `child_process.py` (Job Object Windows KILL_ON_JOB_CLOSE + veille du pipe
parent), `inference_scheduler.py` (leases bornées par moteur d'inférence, priorités, sans préemption),
`local_dispatch.py` (ré-invoque les handlers internes en process, utilisé par `backend/app/routers/brain.py`),
`ai_client.py` (client Ollama/OpenAI-compatible + fallback local LM Studio via `ai_routing.py`),
`backup.py` + `*_backup.py` (sauvegarde offline vérifiée par empreintes), `secrets_store.py` (DPAPI Windows),
`eg2_memory.py` + `embedding_channel.py` (index vectoriel EG2 + canal d'embeddings), `projections.py`
(file durable de projection mémoire), `workspace_jobs.py` (worker de triage mail), `project_access.py`
(politique d'opérateur partagée HTTP/dispatch), `document_sandbox.py` + `process_limits.py`
(sous-processus d'extraction borné), `unified_search.py` (recherche hybride SQL + EG2 en lecture seule).

## 3. Points d'entrée

- **`main.py: app = FastAPI(lifespan=lifespan)`** : `lifespan` appelle `protect_children()` /
  `watch_kiara_parent()` (hors `AGENT_TESTING=1`), `configure_logging()`, `init_workspace_db()`,
  `init_db()`, `mp_init_db()` (backend), `init_library_db(engine)`, puis démarre les workers
  (groupes `AGENT_WORKER_GROUPS`) : auto-scan mail, cdc, audio, enrichissement mail, jalons,
  documents, knowledge, note bridge, live speech, proactive, memory recovery — via `ExitStack`.
- **Middlewares** : `app.middleware("http")(local_guard)` (security.py) puis `HTTPProtection`
  (http_protection.py) ajouté en second (s'exécute en premier au niveau ASGI).
- **Routes racine** : `GET/POST /api/v1/session` (`session()`, `start_local_session()`),
  `GET /health` (intégrité `SELECT 1` + `PRAGMA foreign_key_check` sur Brain et ERP),
  `GET /ui*` (redirections), `GET /` `/app` `/app/{path}` (index.html de `agent/web/dist`),
  montage `/assets`.
- **Routeurs app** (préfixes) : `/v1/sources`, `/v1/projects` (sources), `/v1/ingest`, `/v1/settings`,
  `/v1/settings/embedding-channel`, `/v1/triage`, `/v1/thunderbird`, `/v1/mail`, `/v1/search`,
  `/api/v1/workspace`, `/api/v1/meeting-sessions`, `/internal/kiara`, `/api/v1/workspace/sources`,
  + `core.py` (`/v1/projects`, `/v1`, `/v1/resolution`, `/v1/proposals`).
- **Routeurs backend montés** (`from backend.app.routers import ...`, ~35 routeurs ERP sous
  `/api/v1/*` : projects, brain, cdc, meetings, gantt*, documents, notes, ...).
- **Articulation routeurs/services** : les routeurs valident (Pydantic), bornent le périmètre
  (`project_access.require_*`/`filter_*`) puis délèguent aux services ; ex. `routers/workspace.py`
  → `services/workspace_jobs.py`, `mail_activity.py`, `mail_enrichment.py` ; `routers/core.py`
  → `services/triage.py`, `projections.py`, `memory_factory.get_memory_adapter`, `ai_client.chat_text`,
  `ai_stream.AssistantStreamingResponse` ; `routers/settings.py` → `services/settings_service.py`,
  `ai_client`, `ai_routing`, `memory_recovery`.

## 4. Flux de données

- **Requête HTTP** : client/portail → `local_guard` (security.py) → si `AGENT_KIARA_KEY` : vérification
  signature `X-Kiota-Agent-Context` (kiara_shared.agent_auth.Verifier) + host 127.0.0.1 uniquement,
  sinon session locale (cookie `kiara_project_session` ou `x-agent-token` ≥ 32 car.) → `_operator_guard`
  → `project_access.authorize(method, path, query, body)` (fail-closed) → routeur → service → SQL.
- **Ingestion source** : upload `.eml`/audio (`routers/sources.py`, `ingest_folder.py`) →
  `services/ingestion.py` (sha256, parse EML) → écriture brute `storage/raw/<sha>.txt` →
  `Source`/`SourceArtifact` (statut `resolution_pending`) → `AuditLog` → triage
  (`services/triage.py`, worker `workspace_jobs.py`) → `Proposal project_attach` → validation
  (`routers/triage.py` accept/assign, `core.py` accept) → `Source.status=resolved` +
  `KnowledgeItem` validé + `ProvenanceLink` → `projections.enqueue` → worker →
  `eg2_memory.remember_evidence` (embeddings via `embedding_channel` → serveur EG2, index
  `storage/eg2/index.db` WAL).
- **Recherche** : `GET /v1/search` / `/api/v1/workspace/sources/search` → `services/unified_search.py`
  : lexical SQL (fonction `agent_fold` enregistrée en pragma) + lecture read-only de l'index EG2
  (`sqlite3 ...?mode=ro`), re-vérification `current_evidence` (jamais de révision obsolète).
- **Chat** : `POST /v1/projects/{pid}/chat(/stream)` (`core.py`) → `prepare_chat` : recall EG2 truth
  (lu depuis SQL) + evidence + jalons ERP → prompt avec citations [V]/[P] → `ai_client.chat_text`
  (lease `inference_scheduler`, fallback `ai_routing`) → réponse + métadonnées `chat_freshness`.
- **Séances de réunion** : `routers/meeting_sessions.py` → `services/meeting_sessions.py`,
  transcription par lots (`session_batch_transcription.py`), audio live (`live_speech.py`,
  `native_audio.py` lancent des processus externes), publication du compte rendu
  (`meeting_notes_publication.py` → ERP `Meeting`).
- **Sauvegarde/restauration** : `services/backup.py` (`create_backup`/`verify_backup`/`restore_backup`)
  invoqué hors-ligne par `agent/scripts/agent_backup.py` et exposé en vérification par
  `backend/app/routers/operations.py` ; snapshot SQLite autonome (`backup_sqlite`) + copie des
  fichiers storage/erp + manifeste `backup.json` à empreintes SHA-256 ; restauration vers un
  dossier neuf uniquement, avec relocalisation des chemins et passage des jobs en `interrupted`.
- **Processus enfants** (voir §7) : `document_sandbox.extract` → `scripts/extract_document_worker.py` ;
  `library_ocr.py` → powershell / `scripts/render_pdf.py` ; `meeting_audio.py`, `live_speech.py`,
  `native_audio.py` → moteurs audio externes (`Popen`, pipes) ; `ai_routing.ensure_local` →
  `lms.exe` (LM Studio) ; le serveur lui-même est un enfant du lanceur (`uvicorn app.main:app`).

## 5. Dépendances

- **Briques internes** : `agent/backend` (`backend.app.routers` montés dans main.py, `backend.app.db`
  engine ERP séparé, `backend.app.services.project_operator` pour l'opérateur courant,
  `document_schema_rules`, `project_planning_migration` pour la validation de schémas) ;
  `shared/kiara_shared` (`agent_auth.Verifier`, `agent_workers.validate_groups`, `thunderbird.bridge_route`,
  `attachments.validate_message`) ; `lanceur/agent_service.py` (démarrage, env `PB_DATABASE_URL`,
  `PB_STORAGE_DIR`, `MINIPILOT_HOME`, `AGENT_KIARA_KEY`, `AGENT_KIARA_INFERENCE_URL`, `PYTHONPATH`).
- **Librairies externes majeures** (`agent/requirements.in`, compilé avec hashes) : fastapi ≥0.115,
  uvicorn[standard] ≥0.30, sqlalchemy ≥2.0, pydantic ≥2 / pydantic-settings ≥2, python-multipart,
  httpx ≥0.28.1, jinja2, pypdf, openpyxl, defusedxml, reportlab, Pillow, email-validator,
  opentelemetry-api ; Windows uniquement via ctypes : crypt32 (DPAPI), kernel32 (Job Objects).

## 6. Stockage et données

- **Brain** : SQLite `agent/project_brain.db` par défaut (`PB_DATABASE_URL` ; le lanceur le place dans
  `data/brain/project_brain.db`) — tables de `models.py`, `workspace_models.py`, `source_library_models.py`,
  `meeting_session_models.py` ; schéma versionné par `schema_migrations` (domaines `brain` v1..7 via
  `record_schema`), sauvegardes préalables `backups/brain-*.db` avant toute migration structurelle
  (`db.py:init_db`, `workspace_jobs.init_workspace_db`, `source_library.init_library_db`,
  `meeting_session_schema.install_session_schema` — tables de séance exclues du `create_all` générique).
- **ERP** : SQLite `minipilot.db` sous `MINIPILOT_HOME` (backend), engine séparé, non migré ici.
- **Fichiers** : `storage/raw/` (contenus bruts hashés), `storage/eg2/index.db` (index vectoriel WAL,
  tables `passages` + `embedding_cache`), `storage/backup-status.json`, `backups/`.
- **EG2** : index local SQLite + embeddings calculés par le serveur EG2 distant/local
  (`memory.embedding_endpoint`, modèle 768 dim., profil hashé) ; l'index est une donnée dérivée
  reconstructible (`rebuild_project`), jamais autoritaire.
- **Quotas** : `operational_limits.py` (50 MiB doc, 256 MiB audio, 512 MiB capture, 12 h capture,
  files/backlogs bornés) + budgets de corps par route (`http_protection.body_budget`, 220 MiB pour
  `/import-json`) + validateurs Pydantic (historique chat ≤ 12 000 car., threads ≤ 300 Ko, etc.).

## 7. Concurrence / transactions / idempotence

- SQLite : `PRAGMA foreign_keys=ON`, `busy_timeout=10000`, `check_same_thread=False`
  (`db_support.configure_sqlite`) ; sessions `autoflush=False`; snapshots portables via
  `backup_sqlite` (backup API + `journal_mode=DELETE` + `integrity_check` sur la copie).
- **Validation canonique** : `RLock _canonical_validation_lock` (`core.py`) + compare-and-swap SQL
  sur `KnowledgeItem.status/version` (409 en cas de conflit) ; `AssistantThread` avec
  `expected_revision` → UPDATE conditionnel, 409 « relire la version » (`routers/workspace.py:update_thread`).
- **Jobs** : claim atomique par `UPDATE ... WHERE status='queued'` + `rowcount` (`workspace_jobs`),
  reprise au démarrage (`recover_interrupted`), idempotence par `AuditLog` (corrélation job/source) ;
  annulation coopérative (`cancel_requested`).
- **Inférence** : `inference_scheduler.lease/async_lease` — file par moteur (clé `scheme://host:port`),
  priorités (question < manual < ... < background), max 256 requêtes en attente, délai 15 min,
  **jamais de préemption** d'une requête en cours ; réentrance par thread (depth).
- **Processus enfants** : `child_process.protect_children()` place le serveur dans un Job Object
  `KILL_ON_JOB_CLOSE` (les enfants meurent avec lui) ; `watch_kiara_parent()` quitte (`os._exit(0)`)
  quand le lanceur ferme le pipe stdin ; `document_sandbox` lance l'extraction de documents non
  sûrs dans un sous-processus jetable limité (`process_limits.limit_process` : 1 GiO mémoire,
  90 s, résultat ≤ 16 MiO, `stdin=DEVNULL`, fenêtre cachée).
- **Idempotence ingestion** : dédoublonnage par `sha256` unique sur `Source`.

## 8. Sécurité

- **Authentification** (`security.py`) : deux modes. Mode Kiara : chaque requête porte
  `X-Kiara-Agent-Context` signé (HMAC vérifié par `kiara_shared.agent_auth.Verifier` avec
  `AGENT_KIARA_KEY`), host limité à 127.0.0.1/localhost/::1, et dépose un `Operator`
  (id, rôle, project_ids) dans un contexte. Mode local autonome : cookie de session
  `kiara_project_session` (httponly, samesite=strict, token 32 octets) ou en-tête `x-agent-token`
  (`AGENT_LOCAL_TOKEN`, `secrets.compare_digest`, ≥ 32 car.) ; `POST /api/v1/session` échange le
  token contre le cookie. Origin same-origin exigée (sauf pont Thunderbird `moz-extension://` avec
  token d'appairage dédié, CORS réfléchi).
- **Autorisation** : `services/project_access.authorize` — fail-closed (403 par défaut), listes
  `PUBLIC_PATHS`, `SCOPED_LISTS`, préfixes `ADMIN_PREFIXES` réservés à l'owner sans restriction,
  rôle `reader` limité aux lectures, filtrage SQL systématique (`filter_erp`/`filter_brain` via
  `BrainLink`), vérifications d'appartenance projet sur les corps (`_project_body`, `_record`).
  Appliqué aussi à l'invocation interne (`local_dispatch.call`).
- **Protection HTTP** (`http_protection.py`) : budget de corps compté en streaming (sans précharger),
  413 propre ; en-têtes `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, `Permissions-Policy` (microphone self), `Cache-Control: private, no-store`
  hors assets, CSP stricte (`default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`).
- **Secrets** : clé API LLM stockée chiffrée DPAPI (`dpapi:`) dans `app_settings` par
  `services/secrets_store.py` ; migration automatique au démarrage (`db.py`), sauvegarde préalable
  si une clé en clair est détectée ; masquage dans `GET /v1/settings` (`api_key_set`) ; la clé n'est
  réutilisée pour les embeddings que si même base API (`embedding_channel.shared_api_key`) ; hors
  Windows, la clé vient de l'environnement (`PB_API_KEY`).
- **Limites opérationnelles** : `operational_limits.py` + budgets de corps + timeouts + sandbox de
  parsing de documents (sous-processus à mémoire/temps bornés) + Job Objects Windows.

## 9. Tests et recettes

- `agent/tests/` : 218 fichiers, ~195 référencent `app.*` (pytest, `conftest.py` avec
  `AGENT_TESTING=1` qui désactive workers/garde process et autorise `testserver`) : couvre chat,
  EG2 (`test_eg2_memory.py`, `test_embedding_channel.py`, `test_embedding_queue.py`), triage,
  sauvegardes (`test_audit_regressions.py` exerce `create_backup`/`restore_backup`), droits
  (`test_project_access.py`, `test_assistant_context_rights.py`), streaming, audio, Gantt.
- Point d'entrée global : `maintenance/verify_project.py` (hors brique). Recettes documentées dans
  `agent/docs/` (ex. Gantt). Couverture qualitative bonne sur la sécurité et les sauvegardes ;
  pas de tests de charge/performance HTTP dédiés à cette brique.

## 10. Forces constatées

- Garde-fou fail-closed centralisé (`project_access.authorize`) réutilisé par HTTP et dispatch interne ;
  périmètre projet appliqué en SQL partout (Brain via `BrainLink`, ERP via `project_ids`).
- Migrations additives et « backup-first » : aucune table supprimée, snapshot SQLite vérifié
  (`integrity_check`, autonome sans WAL) avant migration, registre `schema_migrations`.
- Concurrence maîtrisée : compare-and-swap sur révisions (409 explicites), claims atomiques de jobs,
  file d'inférence bornée sans préemption, sandbox de parsing de documents non sûrs (mémoire/temps).
- Sauvegarde offline complète et vérifiée bout en bout (empreintes SHA-256, restauration vers dossier
  neuf uniquement, relocalisation des chemins, jobs remis en `interrupted`).
- Secrets chiffrés au repos (DPAPI) avec migration automatique des clés en clair ; CSP et en-têtes
  de sécurité systématiques ; budgets de corps comptés en streaming (pas de confiance au Content-Length).

## 11. Faiblesses / risques / dettes techniques

- `main.py` monolithique : ~60 `include_router` (dont ~35 routeurs backend) dans un seul fichier ;
  la frontière app/backend s'efface (ex. `from backend.app.routers import ...` en plein milieu).
- `asyncio.run(...)` appelé dans des handlers **sync** (`routers/core.py: accept`, `edit_accept`,
  `mem_status`, `settings.py: engines/test_memory`) : recrée une event loop par appel dans le
  threadpool — acceptable mais fragile (interdit si déplacé en handler async) et coûteux.
- `services/local_dispatch.py` invoque les routes par introspection (`inspect.signature`,
  `get_type_hints`, matching manuel) : couplage fort aux signatures des endpoints, difficile à maintenir.
- `config.py` définit `BASE_DIR` deux fois et crée `RAW_DIR` à l'import (effet de bord) ; chemins
  par défaut en dur (`agent/project_brain.db`) avant que le lanceur ne surcharge via `PB_*`.
- `http_protection.body_budget` : l'expression `'/recordings' in path or '/meeting-sessions/' in path
  and '/chunks/' in path` repose sur la priorité `and`/`or` — lisible mais trompeuse ; budget 220 MiO
  sur `/import-json` très élevé.
- `routers/workspace.py` mélange imports absolus (`from app.db import ...`) et relatifs (`from ..db`) ;
  requêtes lourdes à la volée (ex. `_source_citation` fait des `.all()` par source dans des boucles).
- Index EG2 : `memory.index_path` configurable librement (peut viser hors `storage/`, mitigé par
  `restored_eg2_index` à la restauration) ; un profil d'embedding différent rend les passages
  illisibles (health `reindex_required`).
- Un seul processus uvicorn (1 worker) : toute opération bloquante longue (gros `asyncio.run`,
  embeddings synchrones) pénalise la latence globale ; `check_same_thread=False` expose à des accès
  concurrents sans WAL côté Brain (journal par défaut).
- `templates/` vide (résidu) ; `AGENT_TESTING`/`AGENT_START_WORKERS`/`AGENT_WORKER_GROUPS` : plusieurs
  bypass de sécurité en mode test (documentés, mais à ne jamais exposer en prod).
- Pas de rate limiting applicatif ni de journalisation structurée OTel exploitée (dépendance posée,
  usage non visible ici).

## 12. Pistes d'amélioration

- **P0** : déplacer les appels `asyncio.run` des handlers sync vers des handlers `async` (ou
  `run_in_threadpool` + boucle dédiée) dans `routers/core.py` et `routers/settings.py` pour éviter
  la recréation d'event loop et tout risque d'appel depuis la loop principale.
- **P0** : activer le WAL sur la base Brain (`PRAGMA journal_mode=WAL` côté `db_support`) pour
  améliorer la concurrence lecture/écriture avec `check_same_thread=False`, avec snapshots
  toujours pris via `backup_sqlite` (déjà autonome).
- **P1** : factoriser le montage des routeurs de `main.py` en tableaux (app vs backend) avec
  commentaires de frontière, et centraliser les imports de `db` en relatif dans `routers/workspace.py`.
- **P1** : remplacer l'introspection de `local_dispatch.py` par un registre explicite
  (méthode → callable interne) ou des appels de service directs depuis `backend/app/routers/brain.py`.
- **P1** : borner `memory.index_path` à `storage/eg2/` (refuser hors racine sauf restauration
  vérifiée) et réduire le budget `/import-json` (220 MiO) ou le soumettre à confirmation.
- **P2** : supprimer le répertoire `templates/` vide ; nettoyer la double définition de `BASE_DIR`
  dans `config.py` ; expliciter la priorité `and`/`or` dans `body_budget`.
- **P2** : ajouter un rate limiting léger sur `/v1/projects/chat*` et `/v1/sources` (le scheduler
  borne déjà l'inférence, pas les uploads répétés) ; documenter les variables `AGENT_TESTING*`
  comme interdites en production (refus explicite si détectées hors CI).
