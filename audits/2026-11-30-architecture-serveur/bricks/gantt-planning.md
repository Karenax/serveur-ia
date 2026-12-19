# Brique Gantt / Planning (serveur Kiara + portail + relais hors ligne)

Audit d'architecture du 30 novembre 2026, lecture seule. Périmètre : `agent/backend/app/services/gantt/` (55 fichiers), les routeurs `agent/backend/app/routers/project_gantt*.py` et `project_planning.py`, les modèles `agent/backend/app/project_planning_*.py`, le portail `agent/web/src/components/gantt/` + `agent/web/src/lib/gantt/`, le relais hors ligne `client-qwen/gantt_*.py`, et la référence `client-tauri/src/gantt_*.rs`. Docs : `agent/docs/gantt/`, `agent/docs/PLAN-GANTT-KIARA.md`.

## 1. Responsabilité

La brique fournit le **moteur de planification Gantt de Kiara** : un calcul d'ordonnancement déterministe et indépendant (dates, dépendances, contraintes, calendriers, groupes, jalons, charge, coûts, chemin critique), exposé par le service Projets sous `/api/v1/projects/{id}/gantt/*` avec un contrat d'instantané immuable, une simulation sans mutation et une application transactionnelle journalisée. Elle couvre aussi l'échange de fichiers (`.gan` GanttProject, CSV/XLSX/MSPDI/iCalendar, WebDAV), les rapports (CSV à PDF), les outils de l'assistant (lecture, simulation, propositions signées) et, via le relais Windows, le même moteur embarqué pour l'édition hors ligne de fichiers locaux.

## 2. Carte des fichiers

### Cœur de calcul — `agent/backend/app/services/gantt/`
- `domain.py` (708 l.) — contrat `kiara.contrat-calcul/1` : dataclasses figés `Instantané`, `Tâche`, `Lien`, `Ressource`, `Affectation`, `Calendrier`, `Contrainte`, `Résultat` ; sérialisation/validation (`depuis_dict`, `valider` → alertes, jamais d'exception métier), empreinte SHA-256, `LIMITES`.
- `scheduler.py` — `calculer(instantane) -> Plan` : tri topologique (heapq, enfants avant parents, prédécesseurs avant successeurs), propagation des dates, enveloppes de groupes ; cycle = `ContratInvalide`, incohérences = diagnostics nommés.
- `graph.py`, `dependencies.py`, `constraints.py`, `intervals.py`, `summaries.py`, `calendar.py` — graphe et rangs, bornes de liens/contraintes, intervalles `[début, fin exclusive)`, semaine ouvrée/fériés, enveloppes.
- `critical_path.py`, `resource_load.py`, `costs.py`, `calculated_fields.py`, `custom_fields.py`, `baseline_projection.py` — chemin critique, charge par ressource, coûts, colonnes calculées/personnalisées, comparaison à une baseline.
- `simulation.py` — `simuler(instantane, operations) -> Simulation` : applique ≤200 opérations en mémoire, recalcule, rend diff + diagnostics + **condensat SHA-256** (`preview_sha256`) ; aucune écriture. `MOTEUR = "kiara-gantt/1"`.
- `explain.py` — explications des dates (cause : lien/contrainte/calendrier, codes `SANS_DATE`, `DUREE`, `CRITIQUE`, `MARGE`).
- `legacy.py` — construit l'`Instantané` depuis la base ERP (`instantane_projet`) et la version masquée des coûts pour l'opérateur (`instantane_pour_operateur`).
- `projection.py` — projection de lecture alternative utilisée par les rapports (`reports/`).
- `apply.py` + `apply_structure.py` — application transactionnelle d'un lot : rejoue la simulation, compare le condensat, écrit via `planning_revision.begin_change`, persiste la structure (tâches/liens/ressources/calendrier), journalise dans `project_planning_changes`, calcule les contre-opérations d'annulation.
- `undo.py` — inversion des opérations publiées (contre-opérations), brouillons d'annulation.
- `access.py` — facultés dérivées du rôle Projets (reader/editor/owner), jetons d'aperçu signés HMAC (`kga1`, TTL 900 s, secret `AGENT_GANTT_PREVIEW_SECRET` ou éphémère), masquage des champs financiers.

### Échange de fichiers
- `gan/` — codec `.gan` GanttProject : `profiles.py` (profils par version, lecture binaire bornée 8 Mo, sans parseur XML générique), `xml_input.py`, `reader.py` + `read_*.py` (projet, tâches, liens, ressources, calendriers, baselines), `mapping.py` (rapprochement par clé externe, `PlanningExchangeIdentity`), `import_service.py` (`.gan` → aperçu + opérations du contrat, modes `fusion`/`sous_planning`/`nouveau`/`dates_seules`), `export_service.py` + `writer.py` (export profil `3.3.3330`, locale `fr_FR`).
- `exchange/` — `csv.py`, `spreadsheet.py` (XLSX), `msproject/mspdi.py`, `ical.py`, `format_imports.py` (traduit ces formats en opérations du contrat, clés préfixées `csv-…`/`xlsx-…`), `remote_files.py` (WebDAV : PROPFIND, lecture avec empreinte, publication avec `If-Match`/ETag, `412`/`423`/`401` nommés ; transport injecté, aucune donnée d'auth conservée).
- `reports/` — `jobs.py` (file de travaux d'export sur disque, états `en_attente…expire`, fichier valable 1 h, instantané ≤ 4 Mo, fichier ≤ 12 Mo, ≤ 200 travaux), `csv` via `exchange/`, `html.py`, `pdf.py` (ReportLab), `images.py` (PNG/JPEG), `projection.py` (projection rapport).

### Assistant
- `assistant_read.py` (lecture bornée paginée, recherche, coûts selon droit), `assistant_simulation.py` (scénarios/variantes avec impact livraison), `assistant_proposals.py` (propositions signées HMAC avec reçu, révision, conversation ; approuver/refuser), `assistant_evidence.py` (preuves/sources rattachées), `resource_scenarios.py` (options de charge/désallocation).

### Intégration serveur — `agent/backend/app/`
- `routers/project_gantt.py` — `/gantt/simulate`, `/gantt/apply`, `/gantt/undo`, `/gantt/state`, `/gantt/flags`.
- `routers/project_gantt_imports.py` — `/gantt/imports/preview|apply` (upload `.gan` borné 8 Mo).
- `routers/project_gantt_exports.py` — `/gantt/exports/gan`.
- `routers/project_gantt_format_exports.py` — `/gantt/reports*` (création/suivi/annulation/reprise/téléchargement/ purge de travaux).
- `routers/project_gantt_format_imports.py` — `/gantt/imports/format/*` (CSV/XLSX/MSPDI/ICS → aperçu d'opérations).
- `routers/project_gantt_remote.py` — `/gantt/remote*` (liste/lecture/publication WebDAV).
- `routers/project_gantt_assistant.py` — `/gantt/assistant/{read,search,simulate,propose,revue,approve,refuse}`.
- `routers/project_planning.py` — API historique planning (state, items, preview/apply GanttProject, history, baselines, templates) sous `/api/v1/projects/{id}/planning` et `/api/v1/planning-templates`.
- `project_planning_models.py` — 7 tables `PLANNING_TABLES` (templates, états, plans tâches/jalons, baselines, **journal `project_planning_changes`**) + 8 tables `GANTT_TABLES` (calendriers, détails, arêtes, ressources, affectations, absences, identités d'échange) ; `IMMUTABLE_TABLES` protégées par triggers SQLite.
- `project_planning_schemas.py` — schémas Pydantic (dont `DomainInput`, `extra="forbid"`).
- `services/project_planning_migration.py` — `install_gantt_schema` : préflight par réflexion (colonnes/CL/PK/FK/unique/checks/index/triggers comparés, refus si divergence), **sauvegarde obligatoire avant DDL**, création additive, ajout du champ `rates` ; rejouable sans effet si à jour.
- `services/planning_revision.py` — verrou de révision : INSERT `on_conflict_do_nothing` puis UPDATE conditionnel `revision = expected` (le verrou d'écriture SQLite est pris avant le prédicat), `record_change` dans le journal.

### Portail web — `agent/web/src/`
- `components/gantt/` (~50 composants) — `GanttWorkspace.tsx` (2080 l., orchestrateur), `TaskTreeTable.tsx` (grille hiérarchique), `Timeline.tsx` + `TimelineInteractions.tsx` + `DependenciesLayer.tsx` (diagramme), `TaskEditor.tsx` (fiche latérale), `PlanPreview.tsx` (aperçu simulation), `AssistantPlanReview.tsx`, `GanImportWizard.tsx`/`GanExportDialog.tsx`, `CsvExchange`/`SpreadsheetExchange`/`MsProjectExchange`/`FormatExchange`, `RemoteProjectActions`/`SharedFileActions` (WebDAV/fichiers partagés), `LocalProjectTransfer.tsx` (transfert hors-ligne → projet), `PlanningHistory.tsx`, `BaselineOverlay.tsx`, éditeurs (ressource, calendrier, dépendances, colonnes, formules), rapports (`PdfReportOptions`, `HtmlReportOptions`, `ChartExport`), vues charge/PERT/chemin critique. Chaque composant a son `.test.tsx`.
- `lib/gantt/` — `api.ts` (client HTTP `/api/v1/projects/{id}/gantt*`, erreurs traduites, `ConflitRevision` sur 409), `apiLocale.ts` + `localSession.ts` + `files.ts` (mode hors ligne via routes `/client/*` du relais et dialogues Tauri `gantt_choisir_fichier`/`gantt_enregistrer_fichier`), `types.ts`, `taskTree.ts`, `timeScale.ts`, `criticalPath.ts`, `resourceLoad.ts`, `taskCosts.ts`, `calendar.ts`, `undo.ts`, `assistantProposition.ts`, `transfertLocal.ts`, `viewPreferences.ts`, etc.

### Hors ligne (relais Windows)
- `client-qwen/gantt_moteur.py` — **embarque le moteur serveur** (`domain.py`/`scheduler.py` du dépôt, via `KIARA_MOTEUR_GANTT` ou `_MEIPASS/moteur-gantt`) : une seule source de calcul, pas de copie. Sans moteur : `MoteurIndisponible`, le document porte `ordonnance: false`.
- `client-qwen/gantt_local.py` — session locale : fichier JSON au format contrat, opérations, écriture atomique (temporaire + renommage + copie de secours), détection de modification externe par empreinte.
- `client-qwen/gantt_routes.py` — routes `/client/*` (même porte d'authentification), dispatcher.
- `client-qwen/gantt_edition_locale.py`, `client-tauri/src/gantt_commands.rs`, `gantt_files.rs`, `client-tauri/capabilities/gantt-files.json` — dialogues Tauri d'ouverture/enregistrement `.gan`.

## 3. Points d'entrée

- **Montage** : `agent/app/main.py:53-60, 211-218` — `include_router` des 7 routeurs gantt + `mp_planning.router`/`catalog_router`.
- **Démarrage** : `agent/backend/app/db.py:47,99,124` — `init_db()` appelle `install_gantt_schema(engine, backup=ensure_backup)` (sauvegarde `.db` dans `backups/` avant toute DDL).
- **Routes principales** (toutes sous `/api/v1/projects/{project_id}`) :
  - `POST /gantt/simulate` — simulation sans écriture → diff, diagnostics, `preview_token` (`project_gantt.py:46`).
  - `POST /gantt/apply` — applique un lot : rejoue, compare `expected_preview_sha256`, `begin_change` (409 si révision dépassée), persiste, journalise, commit/rollback par l'appelant (`project_gantt.py:80`, `apply.py:101`).
  - `GET /gantt/state` — état complet : instantané (coûts masqués si besoin), plan, chemin critique (`project_gantt.py:109`).
  - `GET /gantt/undo`, `GET /gantt/flags`.
  - `POST /gantt/imports/preview|apply` (upload `.gan`), `POST /gantt/exports/gan`, `POST /gantt/imports/format/preview`, `GET|POST /gantt/reports…`, `GET|POST /gantt/remote…`.
  - `POST /gantt/assistant/{read,search,simulate,propose,revue,approve,refuse}` (`project_gantt_assistant.py:88-208`) — propositions signées ; l'écriture reste soumise à `require_ecriture` + révision courante.
  - API planning historique : `project_planning.py` (state, items, history, baselines, templates).
- **Moteur embarqué** : `client-qwen/gantt_moteur.py` importe les modules serveur ; `gantt_local.py` expose créer/ouvrir/simuler/enregistrer ; `gantt_routes.py:205` `dispatcher()`.
- **Fonctions cœur** : `scheduler.calculer(instantane)`, `simulation.simuler(instantane, operations)`, `apply.appliquer(db, project_id, demande, verifier_base=True)`, `gan.import_service.apercu_import(...)`, `gan.export_service.exporter(instantane, profil="3.3.3330")`.

## 4. Flux de données

```
Portail (GanttWorkspace) --GET /gantt/state--> routers/project_gantt.py --legacy.instantane_projet--> tables ERP/planning (Task, TaskPlan, PlanningTaskDetail/Edge, PlanningResource/Allocation/Absence, ProjectPlanningState)
        |                                                                    |
        | POST /gantt/simulate {instantané, opérations}                     v
        |   access.require_simulation -> simulation.simuler (mémoire) -> Plan (scheduler.calculer) -> diff + condensat + jeton kga1 signé (HMAC, 15 min)
        v
PlanPreview (aperçu) --POST /gantt/apply {request_id, expected_revision, expected_preview_sha256, engine_version}-->
  apply.appliquer : rejoue simulation, compare condensat/moteur, begin_change (UPDATE conditionnel, révision+1)
  -> apply_structure.persister (structure) + milestones.apply_dates (jalons) + TaskPlan/PlanningTaskDetail (dates)
  -> record_change('gantt_applied', previous, value) dans project_planning_changes -> commit
        |
        v
Import .gan : upload -> gan/reader (binaire borné) -> mapping (rapprochement) -> import_service.apercu_import -> opérations -> même flux simulate/apply
Export : /gantt/exports/gan -> export_service.exporter -> .gan ; rapports -> reports/jobs (file disque) -> csv/xlsx/mspdi/html/pdf/png
Assistant : /gantt/assistant/* -> assistant_read/simulation/proposals (instantané depuis la base, propositions signées) -> revue/approve -> /gantt/apply classique
Hors ligne : relais client-qwen/gantt_local.py (.json/.gan local, écriture atomique) + gantt_moteur (moteur serveur embarqué) -> LocalProjectTransfer -> simulate/apply serveur avec arbitrage des divergences
WebDAV : /gantt/remote -> exchange/remote_files (PROPFIND/GET/PUT If-Match) -> import .gan du fichier distant
```

## 5. Dépendances

- **Internes** : `agent/backend/app/services/project_operator.py` (Operator, `current_operator`, `require_project_access` — rôle + portée projet), `services/planning_revision.py` (verrou de révision), `services/milestones.py` (`apply_dates` avec preuve), `models.py` (Project, Task, Milestone), `project_planning_models.py`, `db.py` (`get_db`, `init_db`), `schemas.py` (`DomainInput`). Côté relais : le moteur importe directement `app/services/gantt/{domain,scheduler,…}` (mêmes sources, pas de duplication).
- **Externes** (versions épinglées dans `agent/requirements.txt`) : FastAPI 0.142.2, Uvicorn 0.54.0, SQLAlchemy 2.1.1, Pydantic 2.13.5, httpx 0.28.1, openpyxl 3.1.5 (XLSX), ReportLab 4.5.1 (PDF). Stdlib ailleurs : `hmac`/`hashlib`/`secrets` (jetons), `urllib.request` (WebDAV), `xml` minimal fait main pour `.gan` (lecture binaire par regex, volontairement sans parseur XML générique).
- **Web** : React/TypeScript/Vite ; `lib/http.ts` (`request`, jeton de session, `X-Agent-Token`) et `lib/agentRoutes.ts` (préfixe `/kiara` ou `/agent`) ; Tauri `invoke` pour les fichiers locaux.

## 6. Stockage et données

- **Base ERP SQLite** (via SQLAlchemy) : 7 tables planning L2 (`project_planning_states` avec `revision`, `project_planning_changes` journal JSON `previous`/`value`, templates, baselines, plans) + 8 tables Gantt GAN-B03 (`project_planning_calendars`, `…_task_details`, `…_task_edges`, `…_milestone_edges`, `…_resources` (+`rates` JSON), `…_allocations`, `…_absences`, `…_exchange_identities` pour le rapprochement `.gan`). Tables métier existantes (`tasks`, `milestones`, `projects`) non modifiées par la brique.
- **Protection** : triggers SQLite `trg_*_immutable` sur `project_planning_template_versions`, `project_planning_baselines`, `project_planning_changes` (UPDATE/DELETE → ABORT).
- **Install** : `install_gantt_schema` (`services/project_planning_migration.py:133`) — préflight complet par réflexion, sauvegardeCopie `.db` horodatée dans `agent/backend/app/backups/` exigée avant création, DDL additif, idempotent.
- **Fichiers** : travaux d'export dans `$PB_STORAGE_DIR/gantt-exports` ou `~/.minipilot/gantt-exports` (1 travail = 1 dossier JSON + fichier, expiration 1 h) ; fichiers locaux `.gan`/`.json` dans le profil utilisateur (relais). Bornes : `.gan` ≤ 8 Mo, instantané rapport ≤ 4 Mo, fichier export ≤ 12 Mo, ≤ 200 travaux, ≤ 200 opérations/lot, ≤ 500 changements détaillés.

## 7. Concurrence / transactions / idempotence

- **Verrou de révision** : `planning_revision.begin_change` — l'INSERT `on_conflict_do_nothing` prend le verrou d'écriture SQLite, puis `UPDATE … WHERE revision = expected` rend 0 ligne → 409 ; incrément atomique, une seule transaction, rollback par l'appelant (`project_gantt.py:94-96`).
- **Contrôle au moment de l'application** : faculté d'écriture re-vérifiée sous le verrou, révision, condensat de l'aperçu (`expected_preview_sha256`), version du moteur (`kiara-gantt/1`), et avec `verifier_base=True` l'instantané entier est comparé à celui de la base (`apply.py:101,130-134`).
- **Idempotence** : `request_id` — `apply._demande` retrouve la ligne `gantt_applied` et rejoue le résultat enregistré ; même `request_id` + contenu différent → 409 (`apply.py:71-86`). Côté assistant, journal en mémoire (`_JOURNAL`, lock, 500 entrées, `project_gantt_assistant.py:39-42`) en complément de la ligne DB.
- **Annulation** : contre-opérations calculées à l'application (`undo.inverse_publication`) et stockées dans le journal ; annulable uniquement pour la révision courante (`apply.annulation_disponible`, `project_gantt.py:99-107`) — annulation à un seul niveau.
- **Jetons d'aperçu** : HMAC-SHA256 (`kga1`), liés au projet, opérateur, révision, condensat, moteur, expiration 15 min ; vérifiés avec `hmac.compare_digest` (`access.py:120-260`).

## 8. Sécurité

- **Auth/droits** : opérateur contextualisé (`project_operator.current_operator`), rôle owner/editor/reader + portée projet ; 404 hors portée, 403 par faculté. Six facultés (`lecture, simulation, ecriture, couts, exports, partage`) ; chaque route d'écriture appelle `require_*` elle-même (`/flags` n'est qu'indicatif). Masquage des champs financiers (`CHAMPS_FINANCIERS`) pour qui n'a pas `couts` (`access.masquer_couts`, `legacy.instantane_pour_operateur`).
- **Validation** : schémas Pydantic `extra="forbid"`, `request_id` à pattern, condensats à 64 hex, limites de taille (upload `.gan` lu avec `LIMITE_OCTETS + 1`), noms de fichiers WebDAV bornés (`Query(max_length=184)`).
- **Secrets** : secret des jetons dans `AGENT_GANTT_PREVIEW_SECRET` (≥ 32 car.) ou secret éphémère par processus (`access.py:122-131`) — les jetons sont invalidés au redémarrage, ce qui est sûr mais à documenter pour un déploiement multi-worker.
- **Réseau** : WebDAV sans conservation d'identifiants dans la brique (en-têtes fournis par le transport), pas de redirection suivie, timeout 15 s ; publication protégée par `If-Match` (pas d'écrasement aveugle).
- **Limites opérationnelles** : 200 opérations/lot, 8 Mo par `.gan`, 4 Mo d'instantané par rapport, 12 Mo de fichier exporté, 200 travaux conservés.

## 9. Tests et recettes

- `agent/tests/gantt/` — 44 fichiers, ~6 000 lignes : contrat, moteur (calendar, constraints, critical_path, costs, dependencies, explain…), `.gan` (reader/writer/roundtrip/profils/mapping), rapports (csv, html, ical, images, jobs). `agent/tests/` — ~5 600 lignes sur `test_gantt_*.py` et `test_project_planning*.py` (access, apply, assistant API, exports, imports, remote WebDAV avec faux serveur, migration/retour, performance). Docs de preuve : `agent/docs/gantt/README.md` (table carte → preuve), recettes datées (`recette-editeur.md`, `recette-hors-ligne.md`, `recette-ia.md`, `qualification-plateformes.md`, `reprise-projets-pilotes.md` — recette du 26/27 novembre sur copie isolée : aller-retour `.gan` natif, annulation, restauration).
- Web : tests colocalisés (`components/gantt/*.test.tsx`, `lib/gantt/*.test.ts`). Relais : `client-qwen/test_gantt_local.py`, `test_gantt_routes.py`, `test_gantt_edition_locale.py`.
- Couverture qualitative : forte sur le contrat/moteur/transactions (propriétés, différentiels, roundtrip `.gan`), recettes bout en bout documentées ; la parité avec GanttProject 3.3.3330 reste une matrice partiellement validée (`docs/gantt/parite.md`).

## 10. Forces constatées

- **Un seul moteur, deux exécutions** : le relais embarque les modules serveur (`client-qwen/gantt_moteur.py`) — mêmes dates et motifs en ligne/hors ligne, aucune divergence de calcul.
- **Contrat d'instantané immuable et versionné** (`kiara.contrat-calcul/1`) : sérialisation ordonnée, empreinte SHA-256, validation par alertes ; le client envoie l'instantané, le serveur rejoue et compare (`verifier_base`) — pas de confiance dans l'état client.
- **Transaction honnête** : verrou SQLite réel (UPDATE conditionnel), 409 explicites, journal `project_planning_changes` immuable (triggers), idempotence par `request_id`, annulation avec contre-opérations.
- **Simulation sans mutation + jeton signé lié au projet/opérateur/révision/condensat** : l'aperçu engageable ne peut pas être rejoué ailleurs ou après coup.
- **Sécurité par couches** : 404 hors portée, facultés revérifiées à l'écriture, champs financiers masqués, entrées bornées partout, secrets hors dépôt.
- **Install de schéma exemplaire** : préflight par réflexion, refus en cas de divergence, sauvegarde avant DDL, idempotent, tables additives hors du `create_all` générique.
- **Échange `.gan` sans parseur XML générique**, lecture binaire bornée avec profils de version et diagnostics explicites ; aller-retour prouvé en recette.

## 11. Faiblesses / risques / dettes techniques

- `apply.py:71-78` (`_demande`) — recherche d'idempotence par scan Python de **toutes** les lignes `gantt_applied` du projet à chaque apply : coût O(n) croissant avec l'historique ; pas d'index sur `(project_id, action)` ni de colonne `request_id` requêtable.
- Annulation à un seul niveau, liée à la révision courante (`apply.py:95-99`, `project_gantt.py:99-107`) : on ne peut annuler que la dernière modification ; pas d'historique d'annulation navigable au-delà.
- `routers/project_gantt_imports.py:83-86` — `source_conservee=True` renvoie **501** : la conservation du fichier source importé n'est pas branchée, l'API l'admet comme option.
- `access.py:122` — sans `AGENT_GANTT_PREVIEW_SECRET`, secret éphémère par processus : jetons invalides au redémarrage et **invalides entre workers** si le service passe à plusieurs processus Uvicorn ; à documenter/exiger en déploiement.
- `routers/project_gantt_assistant.py:39-42` — journal d'idempotence des propositions en mémoire (500 entrées, lock) : non durable, perdu au redémarrage ; la garantie durable repose heureusement sur la ligne `gantt_applied`, mais le commentaire le dit lui-même.
- `legacy.py:160` — devise du projet codée en dur `EUR` dans l'instantané ; les coûts multi-devises ne sont pas modélisés.
- `services/gantt/reports/jobs.py` — file de travaux 100 % disque, mono-processus (pas de verrou inter-processus visible) ; un second processus peut entrer en course sur le même répertoire. Pas de thread : un export long bloque l'appel (documenté comme assumé).
- `gan/profiles.py:122-141` — lecture `.gan` tronquée à 8 Mo **avec diagnostic** mais l'import peut donc porter un fichier incomplet si le diagnostic est ignoré ; la limite est cohérente avec l'upload mais le tronquage silencieux côté `lire_contenu` mérite un refus strict plutôt qu'un avertissement.
- `exchange/remote_files.py` — `TransportHttp` en `urllib` synchrone dans un routeur FastAPI sync (acceptable) mais sans gestion de proxy ni de certificat spécifique ; la matrice d'interopérabilité GanttProject Cloud reste vide (documenté).
- Web : `GanttWorkspace.tsx` = 2 080 lignes, orchestrateur monolithique (état, simulation, apply, assistant, échanges) ; risque de régression à chaque évolution transversale malgré les tests colocalisés.
- Deux chemins de projection coexistent (`legacy.instantane_projet` pour l'API, `projection.charger` pour les rapports) — risque de divergence sémantique à terme.
- Parité GanttProject : matrice `parite.md` partiellement validée ; jalons/ressources du fichier pilote non exercés par la recette du 26 novembre.

## 12. Pistes d'amélioration

- **P0** — Déployer `AGENT_GANTT_PREVIEW_SECRET` (≥ 32 car.) dans tous les environnements de production et documenter l'incompatibilité multi-worker du mode éphémère (`access.py:122`) ; sinon refuser le démarrage en mode multi-processus.
- **P0** — Brancher ou retirer l'option `source_conservee` de `/gantt/imports/apply` (501 actuellement) : soit conserver le `.gan` via la bibliothèque documentaire projet avec droits, soit supprimer le champ du schéma (`routers/project_gantt_imports.py:39,83`).
- **P1** — Rendre le `.gan` tronqué (> 8 Mo) **refusé** à l'import applicatif, pas seulement diagnostiqué (`gan/profiles.py:140-141`, `gan/import_service.py`) ; garder le diagnostic pour l'aperçu.
- **P1** — Indexer/queroser l'idempotence : colonne ou index sur `(project_id, action)` et extraction du `request_id` hors du JSON, ou table dédiée `gantt_apply_requests`, pour éviter le scan complet (`apply.py:71-78`).
- **P1** — Unifier les deux projections (`legacy.py` vs `projection.py`) ou documenter explicitement leurs divergences pour éviter deux vérités.
- **P2** — Annulation multi-niveaux : permettre d'annuler une révision antérieure précise via son `change_id` (contre-opérations déjà journalisées) plutôt que seulement la révision courante.
- **P2** — Verrou inter-processus (fichier lock) sur le répertoire `gantt-exports` si un second worker est un jour déployé (`reports/jobs.py:92-103`).
- **P2** — Découper `GanttWorkspace.tsx` en conteneurs (simulation/apply, assistant, échanges fichiers) pour réduire le risque de régression transversale ; poursuivre la validation de la matrice de parité (jalons, ressources, calendriers iCalendar en écriture — `exchange/format_imports.py` iCal est lecture seule aujourd'hui).
