# Brique agent/backend — backend ERP « MiniPilot » du service Projets de Kiara

Audit lecture seule du 30 novembre 2026. Périmètre : `agent/backend/app/` (db.py, models.py, schemas.py, `routers/*.py`, `services/*.py`), hors `services/gantt/` et `routers/project_gantt*.py` (autre brique). ~205 fichiers Python dans le périmètre ; 27 routeurs et 92 services hors Gantt.

## 1. Responsabilité

Le backend ERP porte le portefeuille de projets Kiara (11 projets en production) et ses données métier : identité projet, CDC (cahier des charges), documents et jobs de génération, notes de projet et notes personnelles, livrables, revues de projet, planification (hors moteur Gantt), opérations (tableau de bord), imports Sage, scan des dossiers réseau affaire, réunions, atelier (BOM/heures), cockpit, liens réseau et pont vers Brain. C'est l'ancien « MiniPilot » absorbé : il vit en mémoire dans le service Projets (`agent/app/main.py`) et n'a pas de processus propre. Stockage : SQLite local sans serveur, sans login (`agent/backend/app/db.py:1`).

## 2. Carte des fichiers

```
agent/backend/app/
├── db.py                        # Moteur ERP SQLite ($MINIPILOT_HOME/minipilot.db) + init_db() : sauvegardes avant DDL, installateurs gardés, migrations enregistrées
├── models.py                    # 26 tables cœur : projects, cdc_*, sage_*, brain_links, milestones(+candidates/changes/inputs/jobs), meetings, tasks, deliverables, bom_lines, time_entries, kiara_project_memories, kiara_conversations, delivery_versions
├── schemas.py                   # Validation commune : DomainInput (extra=forbid), IsoDate, ProjectCode (anti path-traversal), statuts
├── *_models.py (10)             # Schémas par domaine : project_identity (L1), project_planning (L2, tables immuables), project_deliverable (L3), project_review (L4), project_document + project_document_job (L5), project_note, personal_note, personal_document, note_evidence, project_knowledge
├── *_schemas.py (8)             # Schémas Pydantic par domaine (jobs, documents, notes, planning, revues, identité…)
├── data/*.json (5)              # Catalogues embarqués : deliverable_catalogue, document_templates, document_forms_schema, document_jobs_schema, notes_schema
├── routers/ (27 hors gantt)     # Un APIRouter par domaine, tous préfixés /api/v1 (voir §3)
└── services/ (92 hors gantt)
    ├── Migrations/garde         # migration_guard.py (baseline hash en lecture seule), *_migration.py, *_schema.py (validate/install backup-first par domaine)
    ├── Archives/sauvegardes     # project_archive.py (+ _v5, _transaction, _files, _brain) et *_archive / *_archive_store par domaine (identité, planning, deliverables, documents, jobs, notes, revues)
    ├── Workers asynchrones      # cdc_jobs.py, milestone_scan.py, document_job_worker.py + document_worker_lease.py, project_knowledge_analysis.py
    ├── Domaine                  # project_identity, project_planning(+_rules), project_deliverables(+_rules), project_reviews, project_documents + document_* (10), project_notes + project_note_* (12), personal_notes, milestones, project_cockpit, project_knowledge_analysis, deliveries, work_hours, cdc_extraction/generation/output
    ├── Catalogue/référentiels   # deliverable_catalogue, document_template_catalogue, document_forms, planning_templates
    ├── Fichiers/chemins         # document_file_access, document_paths, client_directory, project_note_files, project_note_binary, note_clipboard
    ├── Concurrence/révisions    # planning_revision.py (OCC par révision), project_operator.py (contexte opérateur serveur), note_evidence_outbox.py, note_projection_port.py
    └── gantt/                   # EXCLU de cet audit
```

Rôles des routeurs clés : `projects.py` CRUD projets/tâches/jalons/livrables + révision planning ; `brain.py` pont vers Brain (mapping `brain_links`, lecture REST/interne, jamais de duplication) ; `cdc.py` upload sources + extraction page par page + analyses IA ; `project_document_jobs.py` file durable de jobs documentaires (soumission idempotente) ; `project_documents.py` brouillons/versions de documents ; `project_notes.py` + `project_note_*` notes riches de projet (versions immuables, pièces jointes, imports) ; `workspace_notes.py` `/api/v1/notes` notes personnelles + vue projets ; `project_deliverables.py`, `project_reviews.py`, `project_planning.py`, `project_identity.py` commandes L1–L4 scopingées ; `operations.py` tableau de bord lecture seule ; `sage.py` imports CSV Sage (achats/pointages) ; `scan.py` import depuis dossiers réseau affaire (TDAO/TDSP) ; `workshop.py` BOM + saisie d'heures ; `meetings.py`/`meeting_audio.py` comptes rendus et audio ; `milestones.py` revue des dates à évidence ; `ai.py` relais IA locale (OpenAI-compatible) ; `portfolio_tools.py` recherche globale + export/import JSON ; `network_links.py`, `project_cockpit.py`, `project_knowledge_analysis.py` compléments.

## 3. Points d'entrée

- **Lancement** : `lanceur/agent_service.py:423` démarre `python -m uvicorn app.main:app --host 127.0.0.1 --port <port>` (cwd `agent/`, `PYTHONPATH=agent:shared`), supervisé par `lanceur/app.py` (console du lanceur, supervision du service Projets). Bind localhost uniquement.
- **Assemblage** : `agent/app/main.py:44-73` importe les 27 routeurs non-Gantt de `backend.app.routers` et les enregistre via `app.include_router(...)` (`main.py:179-236`) sous `/api/v1/*` ; `main.py:73` importe `backend.app.db.init_db as mp_init_db`.
- **Démarrage** : le `lifespan` de `main.py:76-141` appelle `init_workspace_db()`, `init_db()` (Brain) puis `mp_init_db()` (ERP), et démarre les workers in-process : `cdc_jobs.start_worker`, `milestone_scan.start_worker`, `document_job_worker.start_worker`, `project_knowledge_analysis.start_worker` (groupes contrôlés par `AGENT_WORKER_GROUPS` via `kiara_shared.agent_workers.validate_groups`).
- **Santé** : `GET /health` (`main.py:239-259`) teste `SELECT 1` + `PRAGMA foreign_key_check` sur Brain et ERP.
- **Signatures typiques** : `GET/POST /api/v1/projects…` (`routers/projects.py:20`), `POST /api/v1/projects/{project_id}/documents/jobs` avec `DocumentBatchSubmit{command_id, …}` (`routers/project_document_jobs.py:50-66`), dépendances `db: Session = Depends(get_db)` (`backend/app/db.py:203-210`).
- **Qui appelle** : le portail privé Kiara servi par le même processus (`/app` → `agent/web/dist`), le client Windows via le lanceur, et en interne `routers/brain.py` qui dispatche vers Brain soit en interne (`app.services.local_dispatch.call`) soit en HTTP `http://127.0.0.1:8001` (`MINIPILOT_BRAIN_URL`).

## 4. Flux de données

```
Client (portail /app, client Windows via lanceur)
  -> lanceur (supervision, port local) -> uvicorn 127.0.0.1 app.main:app
  -> middleware local_guard (session signée X-Kiara-Agent-Context) + project_access (scoping opérateur)
  -> routers /api/v1/* (validation Pydantic schemas.py / *_schemas.py)
  -> services/<domaine> -> SessionLocal ERP (minipilot.db, journal DELETE, FK ON)
  -> réponse JSON ; fichiers métier écrits sous AGENT_DOCUMENT_PROJECT_ROOT (dossiers clients sur D:)

Pont Brain : routers/brain.py -> brain_links (ERP) -> local_dispatch ou HTTP 127.0.0.1:8001 -> project_brain.db (agent/app, hors périmètre)

Jobs asynchrones (CDC, scan jalons, documents, knowledge) :
  POST …/jobs -> ligne durable en SQLite (status queued) -> thread worker in-process
  (verrou RLock + Event ; worker documents avec WorkerLease = verrou fichier OS)
  -> reprise des 'running' au démarrage (recover_interrupted) -> artifacts/history en base -> GET polling

Sauvegarde : avant toute DDL, backup_sqlite (snapshot sqlite3.backup autonome + integrity_check)
  vers <db>/backups/*.db ; archives chiffrées complètes (2 bases + dossiers clients) pilotées par
  lanceur/agent_archive.py ; archives projet versionnées par services/project_archive*.py (MAX 150 Mo)
```

## 5. Dépendances

- **Internes** : 37 fichiers de `backend/app` importent `app.*`, c.-à-d. des modules de `agent/app` (`db_support`, `config`, `db` Brain, `models`, `services/project_access`, `routers/settings`, `operational_limits`…) — couplage intra-processus fort : le backend ne tourne pas seul. En sens inverse, `agent/app/main.py` importe `backend.app.routers` et `backend.app.db`. `lanceur/agent_service.py` supervise le process et passe `PYTHONPATH=agent:shared`. `shared/kiara_shared` est utilisé par `agent/app/main.py` (`agent_workers.validate_groups`) et le lanceur (`agent_auth.issue`), pas importé directement par `backend/app`.
- **Externes majeures** (agent/requirements.txt, hashes épinglés) : fastapi 0.142.2, uvicorn 0.54.0, starlette 1.7.0, sqlalchemy 2.1.1, pydantic 2.13.5, pydantic-settings 2.15.0, httpx 0.28.1, python-multipart, jinja2, pypdf ≥6.21, openpyxl, defusedxml, reportlab ≥4.4.9, Pillow ≥13, opentelemetry-api. Pas d'Alembic. Stdlib lourde : sqlite3, hashlib, threading, zipfile, xml (defusedxml).

## 6. Stockage et données

- **Bases** : ERP = `$MINIPILOT_HOME/minipilot.db` (défaut `~/.minipilot`, `db.py:14-18`) ; Brain = `agent/project_brain.db` (`agent/app/config.py`, hors périmètre, ouverte par `agent/app/db.py`) ; tables workspace (TriageJob, MailEnrichmentJob, AssistantThread) dans la base Brain. Une base = un domaine `schema_migrations`.
- **Schéma** : ~26 tables dans `models.py` + ~50 tables réparties dans les 10 `*_models.py` (identité L1 : `project_references/people/profiles/members/*_changes` ; planning L2 + Gantt exclu ; livrables L3 ; revues L4 ; documents/brouillons/jobs L5 ; notes + versions/attachments/imports ; notes personnelles + versions/images ; outbox `note_evidence_outbox` ; `project_knowledge_analyses`). Tables d'historique immuables déclarées (`IMMUTABLE_TABLES` dans `project_planning_models.py:118`, `project_deliverable_models.py:133`) protégées par triggers posés par les installateurs.
- **Migrations** : sans Alembic. `init_db()` (`db.py:60-210`) : 1) `validate_*_schema(require_prerequisites=False)` de chaque domaine L3/L4/L5/notes/outbox avant toute DDL ; 2) une seule sauvegarde par lancement si migration ERP11 non enregistrée (`db.py:98-108`, flag `backed_up`) ; 3) `Base.metadata.create_all` sur les tables runtime (Gantt/L3/L4/L5/notes/outbox/foresight exclues) ; 4) installateurs explicites `install_*_schema(engine, backup=ensure_backup)` ; 5) ALTER TABLE manuels via `PRAGMA table_info` (milestones dates, cdc_items, projects taux/marges) ; 6) `record_schema(engine, "erp", 2..11)` (`agent/app/db_support.py:44-52`) ; 7) marquage `cdc_llm_runs.status='failed'` pour les runs interrompus (`db.py:207-210`).
- **Sauvegardes / rétention** : `backup_sqlite` (`agent/app/db_support.py:26-41`) exige un snapshot autonome (journal DELETE) + `integrity_check=ok`, refuse d'écraser ; copies dans `<db>/backups/minipilot-<stamp>.db` et `brain-<stamp>.db`. Rétention/purge et archives chiffrées complètes gérées côté lanceur (`lanceur/backup_retention.py`, `lanceur/agent_archive.py`, `lanceur/backups.py`) — hors périmètre mais consommées par `routers/operations.py` (vérification de la dernière sauvegarde coordonnée). Archives projet versionnées en base via `services/project_archive*.py`. Catalogues en lecture seule : `app/data/*.json`.

## 7. Concurrence / transactions / idempotence

- Un seul processus Agent possède la base ERP (commentaire `db.py:206-207`). SQLite en journal DELETE (pas de WAL ; `backup_sqlite` exige explicitement DELETE), `PRAGMA foreign_keys=ON`, `busy_timeout=10000` (`agent/app/db_support.py:19-32`).
- Workers in-process : threads daemon + `threading.RLock` + `Event` de réveil (`cdc_jobs.py:20-25`, `app/services/workspace_jobs.py:19-23`) ; reprise des jobs `running` → `queued` au démarrage (`cdc_jobs.py:60-63`, `document_job_worker.py:57-75`).
- Worker documents : `WorkerLease` (`document_worker_lease.py`) = verrou fichier OS exclusif (`msvcrt.locking` / `fcntl.flock`) sur `<db>.document-worker.lock`, refus des symlink/junction — la preuve d'unicité est le verrou OS, pas des métadonnées.
- Idempotence des commandes : `command_id` unique + snapshot figé + sha256 (`document_jobs.py:121-127`, `routers/project_document_jobs.py:57-66` gère la course IntegrityError avec relecture) ; table `project_document_job_receipts` ; `milestone_inputs` unique `(project_id, input_key)`.
- OCC planning : `planning_revision.begin_change` (`planning_revision.py:24-46`) prend le verrou d'écriture SQLite via INSERT…ON CONFLICT puis UPDATE conditionnel sur `revision == expected_revision` — jamais de lecture puis écriture inconditionnelle.
- Transactions : sessions `autoflush=False, autocommit=False`, commit/rollback explicites dans les routeurs (ex. `_command` `project_document_jobs.py:24-30`).

## 8. Sécurité

- Authentification au bord : middleware `local_guard` (`agent/app/security.py:18+`) — hôte local uniquement, identité Kiara signée (`X-Kiara-Agent-Context`, émise par `kiara_shared.agent_auth.issue` côté lanceur), limites de taille de requête/corps JSON, origines de liaison contrôlées ; `HTTPProtection` en second middleware.
- Droits par projet : `agent/app/services/project_access.py` (`filter_erp`, listes `SCOPED_LISTS` fail-closed, préfixes admin) + `backend/app/services/project_operator.py` — l'opérateur (rôle owner/editor/reader, périmètre project_ids) vient **uniquement des variables d'environnement serveur** (`configured_operator`, `project_operator.py:33-40`), jamais des headers/JSON client ; `require_project_access(project_id, write=True)` appelé par `_project()` (`project_identity.py:56-60`) sur chaque commande scopingée.
- Validation : `schemas.py` — `DomainInput` `extra="forbid"`, `allow_inf_nan=False` ; `ProjectCode` refuse séparateurs de chemin et `..` (anti path-traversal, `schemas.py:19-26`) ; dates ISO strictes.
- Fichiers : `document_file_access.py` / `document_worker_lease.py` / `client_directory.py` résolvent les chemins sous la racine configurée `AGENT_DOCUMENT_PROJECT_ROOT`, refusent symlinks/jonctions et alias (nlink≠1).
- Secrets : clé API IA chiffrée `dpapi:` dans Brain au démarrage (`agent/app/db.py:74-82`, hors périmètre) ; le worker documents est opt-in (`AGENT_DOCUMENT_JOBS_ENABLED=1`).
- Limites opérationnelles : `MAX_FILE_BYTES = 20 Mo`, `MAX_DOCUMENT_TEXT = 300 000`, `MAX_BATCH = 30` (`milestone_scan.py:29-32`) ; archives projet plafonnées à 150 Mo (`project_archive.py:29`).

## 9. Tests et recettes

- `agent/tests/` : 215 fichiers pytest, dont 132 référencent `backend` — ex. `test_backend.py` (idempotence, provenance), `test_project_document_job_api.py`, `test_document_jobs_backup.py`, `test_project_archive_transaction.py`, `test_project_deliverable_archive_contract.py`, `test_project_notes_core.py`, `test_milestones.py`, `test_cdc_engine.py`, `test_project_access.py`. Recettes documentées dans `agent/docs/` (gantt exclu) et preuves dans `audits/` datés. Couverture qualitative bonne sur l'idempotence des commandes, les sauvegardes avant migration et les archives ; pas de tests de charge des workers ni de chaos multi-process.

## 10. Forces constatées

- Sauvegarde vérifiée (`integrity_check`) **avant toute DDL** et installateurs gardés par domaine qui valident un schéma dormant avant écriture (`db.py:86-135`).
- Migrations enregistrées (`schema_migrations`) et additivement sûres ; `migration_guard.py` capture une baseline hashée en lecture seule avant migration.
- Idempotence forte des commandes (command_id + sha256 du snapshot figé) et OCC par révision pour le planning (`planning_revision.py:24-46`).
- Unicité du worker prouvée par verrou OS, pas par métadonnées (`document_worker_lease.py`).
- Sécurité fail-closed : opérateur serveur uniquement, scoping par projet, validation stricte des entrées, chemins fichiers résolus sous racine fixe.
- Historique immuables protégés par triggers (planning, livrables) ; reprise des jobs interrompus au démarrage.

## 11. Faiblesses / risques / dettes techniques

- **Couplage fort** : 37 fichiers de `backend/app` importent `app.*` (`agent/app`) — le backend n'est ni autonome ni testable isolément ; ex. `backend/app/db.py:8` dépend de `agent/app/db_support.py`.
- **`init_db()` monolithique** (`db.py:60-210`) : ordre des validations/installations/ALTER manuels difficile à auditer ; une seule sauvegarde par lancement même si plusieurs domaines migrent (flag `backed_up`, `db.py:86-91`).
- **Pas de WAL** : journal DELETE par défaut → lectures bloquées pendant les écritures longues (imports Sage, archives), malgré `busy_timeout=10000`.
- **Dépendance croisée vers le hors-périmètre** : `db.py:68` appelle `install_gantt_schema` de `services/gantt/` — la brique Gantt est un prérequis de démarrage de l'ERP.
- **Pont Brain hybride** (`routers/brain.py:30-48`) : dispatch interne ou HTTP avec timeout 20 s ; la voie HTTP dépend d'un second port (`MINIPILOT_BRAIN_URL`).
- **Migrations manuelles** par `PRAGMA table_info` + ALTER inline (`db.py:165-197`) : pas de downgrade, test manuel requis ; pas d'Alembic.
- **Limites en dur** dans le code (`milestone_scan.py:29-32`, `project_archive.py:29`) : non configurables par l'exploitant.
- Journaux workers et erreurs IA tracés en base (`cdc_llm_runs`) mais sans rétention déclarée côté ERP (la rétention 30 jours du journal de commandes vit côté Workspace, hors périmètre).

## 12. Pistes d'amélioration

- **P0** — Extraire `init_db()` en orchestrateur par domaine (validate → backup → install → record) avec ordre déclaré et testable, et documenter la dépendance à `install_gantt_schema` ou la rendre optionnelle.
- **P0** — Découpler `backend/app` de `agent/app` : déplacer `db_support`/config partagés dans `shared/kiara_shared` (ou un paquet `backend_common`) pour permettre tests et exécution isolés.
- **P1** — Évaluer le passage en WAL avec checkpoints bornés (compatible avec `backup_sqlite` via snapshot) pour réduire les blocages lecture/écriture ; rendre `busy_timeout` configurable.
- **P1** — Remplacer les ALTER inline par un mini-gestionnaire de migrations versionnées déclaratif (up/down testé), ou introduire Alembic sur l'ERP.
- **P2** — Rendre configurables les limites opérationnelles (taille fichiers, batch, plafond d'archive) via `app_settings`/env au lieu de constantes.
- **P2** — Ajouter des tests de charge/chaos pour les workers (double soumission, kill pendant un job, deux workers concurrents) et une rétention explicite des traces IA (`cdc_llm_runs`) côté ERP.
