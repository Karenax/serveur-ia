# Brique `agent/web` — Portail web privé de Kiara (SPA Vite/React)

## 1. Responsabilité

`agent/web` est le **portail web privé unifié** de Kiara : une SPA React 19 construite par Vite
(`pnpm --dir agent/web run build` → `agent/web/dist`), servie par le service Projets
(`agent/app/main.py`) sous `/` et `/app/*`, elle-même exposée en HTTPS par le lanceur
(`lanceur/agent_web.py` + `lanceur/agent_gateway.py`) derrière les préfixes `/kiara` et `/agent`.
Elle couvre l'espace de travail : Accueil, Projets (portefeuille + fiche projet à 7 onglets),
Notes, Mails, Réunions, Activité, Sources, Informations, Recherche, Connexions/imports et
Réglages. La page **Conversations** (`/app/conversations`) n'est pas dans cette SPA : elle est
servie séparément par `lanceur/web_conversations.py` quand le lanceur pose
`data-kiara-web-conversations="true"` sur le `<body>` (réécrit à la volée,
`lanceur/agent_gateway.py:213-215`) ; la SPA n'y fait que des liens (`lib/agentRoutes.ts:19-27`).
Périmètre audité : `package.json`, `vite.config.ts`, `index.html`, `src/` hors
`components/gantt/` et `lib/gantt/` (autre brique).

## 2. Carte des fichiers

```
agent/web/
├── package.json / pnpm-lock.yaml / pnpm-workspace.yaml   # pnpm 11.18.0, node >=22.16 <27 ; seules deps runtime: react, react-dom
├── tsconfig.json (strict, noEmit) · vitest.config.ts (jsdom, restoreMocks)
├── vite.config.ts         # dev proxy /api,/v1,/ui → 127.0.0.1:8001 ; renderBuiltUrl relatif (préfixe portail) ; outDir dist
├── vite.gantt-local.config.ts  # hors périmètre (build IIFE de l'éditeur Gantt local)
├── index.html             # coquille unique : <div id="root"> + /src/main.tsx + favicon /assets/agent-favicon.svg
├── public/assets/         # favicon servie dans dist/assets
├── dist/                  # build servi tel quel par agent/app (2,3 Mo, 67 assets, index.html + chunks hashés)
├── recette-e13.html · src/recette-e13.tsx · recette-0753-etat.json   # pages/états de recette manuels (hors build)
└── src/                   # 401 fichiers (252 tsx, 116 ts, 33 css), 155 *.test.* colocalisés
    ├── main.tsx           # point d'entrée : createRoot → ErrorBoundary → <App/> (AppEntry) + <AsyncActivityIndicator/>
    ├── AppEntry.tsx       # bootstrap : rôles via /api/v1/session, portefeuille /api/v1/portfolio, 4 vues lazy vers App.tsx
    ├── App.tsx (1731 l.)  # vues lourdes exportées : ProjectWindow, MailApp, ScanImport, SagePanel, Detail
    ├── components/ (248 f., hors gantt/)
    │   ├── WorkspaceShell.tsx (731 l.)  # coquille + routeur maison + sidebar + palette de commandes + réglages + cache vues projet
    │   ├── WorkspaceViews.tsx           # vues globales : GlobalMeetingsView, GlobalJobsView, GlobalKnowledgeView (+ home/notes/mail…)
    │   ├── NotesWorkspace.tsx, AssistantPanel.tsx, SearchView.tsx, SourcesLibrary.tsx, OperationsPanel.tsx…
    │   ├── SettingsForms.tsx            # formulaires réglages serveur (IA, mail, mémoire) avec garde beforeunload
    │   ├── MeetingStudio*.tsx, NativeMeetingCapture.tsx, MeetingCaptureBar.tsx   # réunions/transcription
    │   ├── Project*Panel.tsx, Planning*.tsx, Deliverable*.tsx, Document*.tsx, Cdc*.tsx  # fiche projet (7 onglets)
    │   └── Ui.tsx, ErrorBoundary.tsx, ConnectionStatus.tsx, WorkspaceViewBoundary.tsx, workspaceViewUtils.ts…
    ├── hooks/ (17 f.)     # useAssistantHistory, useProjectData, useQueryState, useWorkspaceAppearance, useWorkspaceWheel, usePublicationLease…
    ├── lib/ (102 f., hors gantt/)
    │   ├── agentRoutes.ts     # préfixe portail (/kiara|/agent) : agentPath/agentLocation/agentFetch, hrefs conversations
    │   ├── http.ts            # request<T>() unique : token X-Agent-Token (cache, invalidé sur 403), timeout, activité, HttpError
    │   ├── api.ts             # API ERP /api/v1/* (portefeuille, projets, CDC, BOM, Sage…) — 284 l.
    │   ├── workspaceApi.ts    # /api/v1/workspace/* (meetings, jobs, knowledge, triage) + /v1/projects, /v1/proposals…
    │   ├── searchApi.ts       # /v1/search (preuves hybrides)
    │   ├── assistantStream.ts # SSE manuel POST /v1/projects/chat/stream (delta/metadata/done)
    │   ├── sessionEvents.ts   # SSE /api/v1/meeting-sessions/{id}/events?follow=true&after=N : reconnexion backoff, curseur, validations
    │   ├── projectNotes.ts    # notes : commandes idempotentes (command_id, expected_revision, replayed), budget pièce 25 Mo
    │   ├── meetingSessions.ts, meetingAudio*.ts, meetingCapture*.ts, mailTriage.ts, projectDocuments*.ts, noteTransfers.ts…
    │   └── retryableLazy.tsx  # React.lazy + retry par vue (?kiara-retry=1) quand un chunk/CSS échoue
    ├── os/icons.tsx       # bibliothèque d'icônes SVG maison (Glyph, P.*)
    ├── styles.css (2476 l.) + styles/app.css  # design system : variables CSS --kiara-appearance-*, thèmes clair/sombre
    ├── test/publicationLocks.ts  # helper jsdom : navigator.locks pour les tests d'arbitrage
    └── 33 feuilles CSS colocalisées par vue (workspace-shell.css, project-*.css, meeting-*.css…)
```

## 3. Points d'entrée

- **`src/main.tsx:5-11`** : `createRoot(#root).render(<StrictMode><ErrorBoundary><App/><AsyncActivityIndicator/></ErrorBoundary></StrictMode>)`.
- **`src/AppEntry.tsx` `App()`** : lit `/api/v1/session` (rôle `reader`/`owner`, `project_ids`) pour les droits
  (`AppEntry.tsx:65-77`), charge le portefeuille `/api/v1/portfolio` (polling 10 s sur les pages liste,
  `AppEntry.tsx:82-97`), valide la réponse (`validPortfolio`, `AppEntry.tsx:31-41`), puis rend
  `WorkspaceShell` avec 4 vues passée en lazy : `ProjectWindow`, `MailApp`, `ScanImport`, `SagePanel`
  (toutes exportées de `App.tsx`, chargées via `retryableLazy` + `?kiara-retry=1`, `AppEntry.tsx:17-35`).
- **Routeur maison (pas de react-router)** : `lib/workspaceNavigation.ts` — `workspacePages`
  (ligne 8) = home, projects, notes, mail, meetings, activity, sources, stats, preparation,
  knowledge, search, jobs, imports, settings, create ; `parseWorkspaceRoute(path, search)` (l. 24)
  lit l'URL `/app/...`, `workspacePath(route)` (l. 55) la réécrit. `WorkspaceShell.tsx` fait
  `history.pushState` (l. 317), `popstate` (l. 380), garde "modification en cours" avant navigation
  (`canLeaveCurrentView`, l. ~300). Onglets projet : `projectTabs` = pilotage, cdc, planification,
  atelier, reviews, documents, connaissance (`workspaceNavigation.ts:1`).
- **États globaux** : pas de store externe (pas de Redux/Zustand). Singletons module : activité
  globale pub/sub (`lib/asyncActivity.ts`), session token mise en cache (`lib/http.ts:7-17`),
  préférences `localStorage` (`WorkspaceShell.tsx:135-137`), cache de vues projet montées
  (`MAX_CACHED_PROJECTS = 6`, `WorkspaceShell.tsx:134`), contexte React pour le retry de vues
  (`lib/retryableLazy.tsx`). Le thème/palette est appliqué en style inline + `data-workspace-theme`
  sur le shell (`WorkspaceShell.tsx:238, 545`).
- **API publiques consommées** (côté serveur, hors brique) : `/api/v1/session`, `/api/v1/portfolio`,
  `/api/v1/workspace/*` (`agent/app/routers/workspace.py`, ex. fils assistant `assistant-threads`
  l. 553-582), `/v1/projects/chat/stream` (`agent/app/routers/core.py:419`),
  `/v1/search`, `/api/v1/meeting-sessions/*/events` (SSE), `/api/v1/notes/*`.

## 4. Flux de données

- **Requête REST** : composant → `request()` (`lib/http.ts:19`) → ajoute `X-Agent-Token` (obtenu
  de `GET /api/v1/session`, mis en cache, invalidé sur 403, `lib/http.ts:9-17,40`) sur toute
  mutation → `agentFetch()` ajoute le préfixe portail (`lib/agentRoutes.ts:3-6`) →
  lanceur `agent_web.py` (cookie `__Host-kiara-agent`) → `agent_gateway.py` (allowlist de chemins
  l. 139, body ≤ 272 Mo l. 15, signature par requête `X-Kiara-Agent-Context`, re-check à chaque
  chunk) → FastAPI `agent/app` (`local_guard`, `agent/app/security.py`) → routeur → SQLite.
  Timeout par appel (`request(url, init, timeoutMs)`), `AbortController` chaîné au signal appelant.
- **Assistant (streaming)** : `AssistantPanel` → `streamAssistant()` (`lib/assistantStream.ts:12`)
  POST `/v1/projects/chat/stream`, lecture manuelle SSE (événements `delta`/`metadata`/`done`/`error`),
  contexte borné (12 derniers messages, ≤ 12 000 caractères, tronqués à 4 000) ; historique
  persisté côté serveur via `useAssistantHistory` (`/api/v1/workspace/assistant-threads`,
  `expected_revision` en PUT, sauvegardes sérialisées, brouillon conservé sur conflit).
- **Événements de séance (SSE)** : `subscribeSessionEvents()` (`lib/sessionEvents.ts:30`) boucle
  `GET /api/v1/meeting-sessions/{id}/events?follow=true&after=N` avec backoff exponentiel
  (500 ms → 5 s, `retry:` SSE pris en compte), timeout 35 s, curseur `id` jamais régressif,
  validation stricte de chaque frame (JSON, kind, revision, date UTC), plafond 1 Mo/frame
  (`MAX_BUFFER`, l. 15). Consommé par `lib/meetingSessions.ts:116` (`watchEvents`).
- **Polling** : portefeuille 10 s (pages liste), statut des connexions 60 s
  (`ConnectionStatus.tsx`), alertes de jalons 15 s (`WorkspaceShell.tsx` ~530), triage mail.
- **Sauvegarde notes** : commandes idempotentes `command_id` + `expected_revision`, réponse
  `replayed` (`lib/projectNotes.ts:20-25`) ; pièces jointes ≤ 25 Mo (`NOTE_ATTACHMENT_BUDGET`, l. 14).
- **Préférences locales** : `localStorage` (clés `fred-theme`/`agent-ui-theme`,
  `kiara-appearance-colors`, `fred-reading-font`, `fred-reading-size`, `agent-ui-density`,
  `agent-project-favorites`, `fred-sidebar-collapsed`, `agent-meeting-layout-v2`, brouillons audio)
  ; synchro inter-vues par événement `storage` (`hooks/useWorkspaceAppearance.ts:34-46`,
  `WorkspaceShell.tsx:210-215`). La palette (14 rôles × clair/sombre) est la même clé
  `kiara-appearance-colors` que `client-qwen/ui.js:197` : portail et Conversations partagent la
  palette **par origine**.

## 5. Dépendances

- **Librairies externes** (verrouillées, `pnpm-lock.yaml`) : runtime uniquement
  `react@19.3.0`, `react-dom@19.3.0`. Dev : `vite@7.3.7`, `@vitejs/plugin-react@5.2.0`,
  `typescript@5.9.3`, `vitest@5.0.5`, `jsdom@30.1.1`, `@testing-library/react@16.3.3`,
  `@testing-library/user-event@14.6.7`. Aucune autre dépendance runtime (pas de routeur, pas de
  store, pas de client HTTP externe).
- **Vers autres briques** :
  - import source direct de `client-qwen` : `openHelp` + `help.css` et `help.html?raw`
    (`components/WorkspaceShell.tsx:19-20,566`) — couplage fort à la brique client-qwen ;
  - runtime vers `agent/app` (service Projets) : sert `dist/` (`agent/app/main.py:42,303-312`) et
    toutes les API `/api/v1/*`, `/v1/*` ;
  - runtime vers `lanceur` : portail HTTPS + cookie (`lanceur/agent_web.py`), proxy signé et
    réécriture du préfixe dans le HTML (`lanceur/agent_gateway.py:213-215`), Conversations
    (`lanceur/web_conversations.py`) ;
  - `shared/kiara_shared` n'est pas importé par le web (usage serveur : signatures
    `kiara_shared.agent_auth` côté `agent/app/security.py`) ;
  - packaging : `maintenance/build_manifest.py:23-25,49,88` inclut les sources web et exige
    `agent/web/dist` pour le paquet serveur ; `maintenance/verify_project.py:182-186` exécute les
    checks `business-web`, `desktop-portal`, `package-server` avec `cwd=agent/web` ;
    build documenté dans `RECONSTRUIRE-FRED.md:261-262`.

## 6. Stockage et données

- **Côté serveur** : la brique web ne possède aucune base ni fichier de données propre. `dist/` est
  statique (index.html + assets hashés). Toutes les données persistées passent par le service
  Projets (`agent/app` : `project_brain.db` schéma 2, base workspace, base séances, MiniPilot
  `minipilot.db`) — hors périmètre de cette brique mais consommées ici.
- **Côté navigateur** : `localStorage` uniquement pour les préférences d'apparence (thème,
  palette 14 rôles clair/sombre, police, taille), densité, sidebar, favoris projets, layout de
  réunion, brouillons audio locaux (`lib/projectAudioDrafts.ts`, `hooks/useMeetingSessionSnapshot.ts`),
  réservations de capture (`lib/browserCaptureReservation.ts`). Écritures protégées par try/catch
  (`WorkspaceShell.tsx:135-137`) : en cas d'indisponibilité (mode privé/quota), la préférence reste
  en session sans erreur affichée. Pas d'IndexedDB, pas de service worker, pas de cache applicatif
  hors `dist` servi en `no-store` par le portail (`agent_gateway.py` : `Cache-Control: private,
  no-store` pour le navigateur). Quotas : pièces jointes note 25 Mo côté client
  (`lib/projectNotes.ts:14`) ; budgets de corps serveur `agent/app/http_protection.py:8-12`.

## 7. Concurrence / transactions / idempotence

- **Côté client** : sauvegardes assistant sérialisées (chaîne de promesses `serial`,
  `hooks/useAssistantHistory.ts`) avec `expected_revision` (409 → brouillon local conservé,
  `blocked`) ; guards de génération (`loadGeneration` dans `AppEntry.tsx:88`, `generation` dans
  `useProjectData.ts`) pour ignorer les réponses périmées ; un `AbortController` par requête,
  annulés au changement de vue ; `navigator.locks` pour l'arbitrage de publication de documents
  (helper de test `src/test/publicationLocks.ts`) ; commandes de notes idempotentes
  (`command_id`, `expected_revision`, `replayed`, `lib/projectNotes.ts:20-25`) ; retry de chunks
  par `?kiara-retry=1` (`lib/retryableLazy.tsx`) ; cache de vues projet borné à 6 avec libération
  uniquement si la vue se déclare recréable sans perte (`WorkspaceShell.tsx:178-195`).
- **Côté serveur** (hors brique, rappel) : opérateur scoping `project_ids`, signatures par requête,
  budgets de corps en streaming, SQLite avec pragmas et migrations versionnées dans `agent/app`.

## 8. Sécurité

- **Portail (lanceur)** : cookie `__Host-kiara-agent` `Secure; HttpOnly; SameSite=Strict`, session
  8 h, entrées en mémoire indexées par SHA-256 du token, plafond 4096 sessions
  (`lanceur/agent_web.py:21-44`) ; vérification `Host` et `Origin` stricts, origine HTTPS validée
  (`validate_origin`) ; CSP `default-src 'none'` + nonce sur les pages de connexion,
  `frame-ancestors 'none'`, `nosniff`, `Referrer-Policy` (`agent_web.py:86-105`) ; redirection des
  `/app/*` non authentifiés vers la page de connexion ; téléchargement de l'installateur réservé à
  un opérateur autorisé.
- **Pont (gateway)** : allowlist de chemins (`/api/v1/`, `/v1/`, `/assets/`, `/app/`),
  rejet de `..`, `\\`, `Transfer-Encoding` multiple, `MAX_BODY` 272 Mo, token signé
  (`X-Kiara-Agent-Context`) avec contexte opérateur, re-vérification de l'autorisation à chaque
  chunk transféré (`lanceur/agent_gateway.py:134-260`).
- **Service Projets** : `local_guard` — mode signé `AGENT_KIARA_KEY` (verifier
  `kiara_shared.agent_auth`, host limité à 127.0.0.1/localhost) ou garde de session locale
  (`agent/app/security.py:18-64`) ; budgets de corps par route (`agent/app/http_protection.py`).
- **Côté web** : `X-Agent-Token` exigé sur toute mutation non-GET (`lib/http.ts:33-35`), invalidé
  sur 403 et re-obtenu ; `credentials: "same-origin"` ; Content-Type JSON forcé sauf `FormData` ;
  exception ciblée pour l'arrêt de capture native locale (`lib/http.ts:31-35`) ; aucune clé API
  stockée côté client (le formulaire IA renvoie `api_key` vide, `components/SettingsForms.tsx`)
  ; libellés d'activité globalisés sans données (pas d'ID, ni corps, ni query,
  `lib/asyncActivity.ts:55+`) ; validations de schémas de réponses avant `setState`
  (`validPortfolio`, `useProjectData.ts:27-33`) ; SSE : pas de WebSocket, frames validées, plafond
  de taille, refus propre sur `stream.denied` (`lib/sessionEvents.ts`). Le HTML servi est
  réécrit par le lanceur pour le préfixe portail, les assets restent sous `/assets/` mappé sur
  `dist/assets` (`agent/app/main.py:311-312`).

## 9. Tests et recettes

- **Tests unitaires** : 155 fichiers `*.test.ts(x)` colocalisés dans `src/` (lib + composants),
  exécutés par `pnpm test` = `vitest run` (`package.json`), config `vitest.config.ts`
  (`environment: "jsdom"`, `restoreMocks: true`), aides dans `src/test/publicationLocks.ts`.
  Couverture qualitative forte sur la couche transport : `lib/http.test.ts` (403 vs erreur réseau,
  timeouts), `lib/sessionEvents.test.ts` (framing SSE, curseur, backoff, trames invalides),
  `lib/assistantStream.test.ts`, `lib/asyncTransports.test.ts`, idempotence notes
  (`lib/projectNotes` via composants), retry de chunks (`AppEntry.retry.test.tsx`,
  `WorkspaceShell.deferred.test.tsx`, `WorkspaceShell.settings-retry.test.tsx`), portefeuille
  (`App.portfolio.test.tsx`). Tests de composants ciblés (WorkspaceShell, AssistantPanel, notes,
  réunions, livrables…). **Pas de mesure de couverture chiffrée** (pas de provider coverage dans
  `vitest.config.ts`).
- **Scripts UX** : `ux:check` / `ux:test` / `ux:smoke` → `agent/scripts/ux-quality-check.mjs`
  (référencé par `AGENTS.md`).
- **Recettes manuelles** : `recette-e13.html` + `src/recette-e13.tsx` (page de capture hors build,
  données fictives, documentée dans `agent/docs/gantt/recette-editeur.md`) ;
  `recette-0753-etat.json` (état du moteur Gantt, copie 0753).
- **Intégration CI locale** : `maintenance/verify_project.py` (checks `business-web`,
  `desktop-portal`, `package-server` lancés dans `agent/web`).

## 10. Forces constatées

- Architecture volontairement minimale : 2 dépendances runtime, routeur URL maison simple et
  testé, une seule couche HTTP homogène (`lib/http.ts`) avec timeout/abort/activity/invalidation 403.
- Chargement différé robuste : chaque vue lourde est un chunk lazy rejouable (`retryableLazy` +
  `?kiara-retry=1`), le CSS des chunks résout en relatif pour suivre le préfixe portail
  (`vite.config.ts:17-19`).
- Client SSE très défensif (curseur, backoff, validation de frames, plafond 1 Mo,
  `stream.denied`) — `lib/sessionEvents.ts`.
- Validation systématique des réponses avant mise à jour d'état (anti-état incohérent).
- Préférences d'apparence partagées par origine avec le client Conversations (même clé
  `kiara-appearance-colors`) et synchronisées entre vues ouvertes via l'événement `storage`.
- Bundle compact (dist ≈ 2,3 Mo, 67 assets) ; code-split par vue ; i18n français natif ;
  accessibilité prise en compte (aria, focus, `.sr-only`, raccourcis clavier Ctrl+K / Ctrl+B).
- 155 tests colocalisés couvrant surtout la logique (transport, SSE, idempotence, retry).

## 11. Faiblesses / risques / dettes techniques

- **`src/App.tsx` monolithique (1731 lignes)** : 4 vues distinctes (`ProjectWindow`, `MailApp`,
  `ScanImport`, `SagePanel`, `Detail`) + onglets projet dans un seul module — maintenance coûteuse.
- **`components/WorkspaceShell.tsx` (731 lignes)** : routeur + navigation + réglages + palette de
  commandes + cache de vues + assistant flottant dans un seul composant (composant « Dieu »).
- **`components/` au plat (248 fichiers)** : pas de regroupement par domaine
  (conversations/projets/notes/réglages mélangés) ; navigation par nom de fichier difficile.
- **Doublement des chunks de retry** : chaque vue lazy embarque une copie `?kiara-retry=1`
  (ex. `dist/assets/App-B0zba179.js` et `App-DFepGCFo.js` de taille identique) — empreinte JS
  doublée pour le chemin de secours.
- **API Vite expérimentale** : `experimental.renderBuiltUrl` (`vite.config.ts:18`) dépendante du
  récriture du lanceur (`lanceur/agent_gateway.py:213`) — couplage build/runtime à ne pas casser.
- **Dev proxy en dur** : `127.0.0.1:8001` dans `vite.config.ts:9-14`.
- **Préférences en `localStorage` sans versionnage de schéma** : migration implicite
  clair/sombre (`useWorkspaceAppearance.ts:28-35`) ; perte silencieuse en mode privé (try/catch
  muet, `WorkspaceShell.tsx:135-137`).
- **Fichiers de recette dans l'arbre source** : `src/recette-e13.tsx`, `src/gantt-local.tsx`,
  `recette-0753-etat.json` à la racine — hors build mais mélangés au code livré.
- **Écart de versions majeures** : `vitest@5.0.5` avec `vite@7.3.7` ; pas de couverture mesurée.
- **Session token en promesse module-level** (`lib/http.ts:7`) : invalidée seulement sur 403,
  pas sur 401 réseau ; un 403 race peut rejouer une requête avec l'ancien token.
- **Pas de mode hors ligne applicatif** : « hors ligne » = diagnostic + reprise polling
  (`OfflineModeDialog`), aucune file de synchronisation locale.

## 12. Pistes d'amélioration (priorisées)

- **P0** — Aucune dette bloquante identifiée. Préserver tel quel le contrat de réécriture du
  préfixe (`agent_gateway.py:213` + `renderBuiltUrl`) et le couvrir par un test gateway existant.
- **P1** — Découper `App.tsx` par vue (un module par export) et extraire de `WorkspaceShell.tsx`
  le routeur, la palette de commandes et le cache de vues en hooks/composants dédiés.
- **P1** — Ajouter la couverture Vitest (`coverage.provider: 'v8'`) et un seuil dans
  `verify_project.py` pour objectiver les 155 tests.
- **P2** — Regrouper `components/` par domaine (`projects/`, `notes/`, `meetings/`, `settings/`,
  `workspace/`) avec des barrels, sans casser les imports de tests.
- **P2** — Versionner les clés `localStorage` de préférences (préfixe `v1-`) avec migration
  explicite, et journaliser (console) la perte de persistance au lieu du try/catch muet.
- **P2** — Déplacer `recette-e13.tsx` / `gantt-local.tsx` / `recette-0753-etat.json` dans un
  dossier `recettes/` hors `src/` ; documenter pourquoi ils restent hors build.
- **P2** — Aligner `vitest` sur la majeure de `vite` (ou documenter le choix), et remplacer
  `experimental.renderBuiltUrl` par l'API stable équivalente quand Vite la publiera.
- **P2** — Évaluer un service worker minimal pour rejouer les mutations notes hors ligne
  (file de commandes `command_id` rejouables, déjà compatibles côté serveur).
