# Annexe A — Audit page par page des interfaces Kiara (30 novembre 2026)

Complément du [rapport principal](RAPPORT.md). Audit statique en lecture seule.
Authentification constatée : portail — la coquille SPA (`GET /app/*`,
`/assets/*`) est servie sans session (`agent/app/security.py:128-130`), les
**données** exigent le cookie `kiara_project_session` (httponly,
samesite=strict) ou le contexte signé Kiara, avec `X-Agent-Token` sur tout
non-GET (`agent/web/src/lib/http.ts:29`). Console lanceur — `Host:
127.0.0.1:8765` strict (`lanceur/app.py:308-311`), `X-Launcher-Token` sur les
POST, binding `127.0.0.1` (`app.py:656`). client-qwen — `Authorization: Bearer`
avec clé embarquée dans la page servie en loopback.

## Portail web (`agent/web/src`)

| Page / route | Fichier | Auth données | Risques (sévérité) | Données sensibles affichées |
|---|---|---|---|---|
| Accueil / portefeuille (`/app`) | `WorkspaceShell.tsx`, `App.tsx:581-823` | oui | export JSON : nom non assaini (`App.tsx:151`, FAIBLE) ; copie de chemin (`App.tsx:1033`, INFO) ; drop de mails sans confirm mais non destructeur | projets, clients, avancement |
| Liste projets (`/app/projets`) | `WorkspaceShell.tsx:294-333` | oui | — | codes/titres clients |
| Fiche projet — Pilotage | `App.tsx:232-256`, `ProjectCockpit` | oui | — | heures, coûts, tâches |
| Fiche projet — CDC & BE | `CdcSourceUpload.tsx`, `CdcReviewPanel`, `TransferPanel.tsx` | oui | upload CDC whitelisté (positif) | extraits CDC, citations |
| Fiche projet — Planning / Gantt | `components/gantt/*`, `gantt-local.tsx` | oui | `GanExportDialog.tsx:76` et `gantt-local.tsx:130` : `download=` non assaini (FAIBLE) ; chemins locaux affichés (`LocalProjectTransfer.tsx:119`, INFO) ; imports .gan/CSV/MSP/ICS envoyés au serveur | chemins réseau, noms de fichiers |
| Fiche projet — Atelier | `WorkshopPanels.tsx` | oui | — | nomenclature, coûts |
| Fiche projet — Réunions & revues | `ProjectReviewsPanel.tsx`, `LegacyMeetingsPanel` | oui | export md : `App.tsx:1392` `download=r.filename` non assaini (FAIBLE) ; export PDF vérifié avant lien (positif) | comptes rendus, PDF |
| Fiche projet — Documents | `ProjectDocumentsPanel.tsx:81,181` | oui | `download={result.filename}` non assaini (FAIBLE) ; publication avec confirmation (positif) | documents, sha256 |
| Fiche projet — Informations | `App.tsx:829-958` | oui | **« Dissocier » sans confirmation → DELETE brain (`App.tsx:958`, MOYENNE)** ; détail d'erreur + « port 8001 » (`App.tsx:915`, INFO) ; lien `${status.url}/ui` avec `rel="noreferrer"` (INFO) | config IA, nb mails |
| Notes (`/app/notes`) | `NotesWorkspace.tsx`, `ProjectNotesPanel.tsx`, `NoteRichEditor.tsx`, `NoteContentView.tsx`, `NoteAttachments.tsx`, `NoteImportPanel.tsx` | oui | brouillons en clair en localStorage (`ProjectNotesPanel.tsx:121`, `NoteRichEditor.tsx:89`) + image collée en IndexedDB (`lib/notePasteStore.ts`) (FAIBLE) ; suppression avec confirm (positif) ; collage image type/taille contrôlés, upload signé par `command_id` (positif) ; rendu React échappé + `safeNoteLink` bloque `javascript:`/userinfo (`lib/projectNotes.ts:82-88`, positif) | notes, images, pièces jointes |
| Mails (`/app/mail`) | `MailWorkspace.tsx`, `ClassifiedMailList.tsx`, `ThunderbirdPanel.tsx` | oui | suppressions avec confirm (`MailWorkspace.tsx:380,393`, positif) ; corps rendu en iframe sandboxé + CSP interne (`MessageContent.tsx`, positif, voir F7) ; PJ servies `attachment` hors types d'aperçu + nosniff (`agent/app/routers/sources.py:171-175`, positif) | corps de mails, expéditeurs, PJ |
| Réunions (`/app/meetings`) | `MeetingStudio.tsx`, `MeetingAudioPanel.tsx`, `NativeMeetingCapture.tsx`, `MeetingNotePublication.tsx` | oui | brouillon de note en localStorage (`MeetingStudio.tsx:250`, FAIBLE) ; copie presse-papiers (`l.518`, INFO) ; remplacements avec confirm (positif) ; `rel="noopener"` sans `noreferrer` (`l.580`, INFO) | transcriptions, comptes rendus, audio |
| Activité / suivi (`/app/activite`) | `WorkspaceViews.tsx`, `OperationsPanel.tsx`, `ActionDashboard.tsx`, `CdcJobsPanel.tsx` | oui | confirm avant validation (`WorkspaceViews.tsx:423`, positif) ; erreurs serveur affichées telles quelles (INFO) | jobs, erreurs moteur |
| Sources (`/app/sources`) | `SourcesLibrary.tsx`, `SourceInspector.tsx` | oui | jeton Google en `type=password` + `autoComplete=off` puis effacé (positif) ; téléchargements via `AsyncDownloadLink` (positif) | extraits, métadonnées |
| Connaissance (`/app/knowledge`) | `WorkspaceViews.tsx` | oui | — | propositions, passages indexés |
| Recherche | `SearchView.tsx` | oui | résultats rendus en React échappé (positif) | extraits de documents |
| Connexions & imports (`/app/imports`) | `WorkspaceShell.tsx:649-660` | oui | import d'archive JSON (validation serveur supposée, hors audit UI) | — |
| Réglages (`/app/settings`) | `SettingsForms.tsx`, `DeviceSettingsPanel.tsx` | oui (owner pour partagé) | champ clé API sans `autoComplete="off"` (`SettingsForms.tsx:98`, FAIBLE) ; affiche `data_dir`/`index_path` serveur (INFO) ; iframe réglages à chemin constant same-origin (`WorkspaceShell.tsx:434-436`) | clés API masquées, endpoints, chemins index |
| Création de projet | `App.tsx:1187-1270` | oui | **chemin de dossier arbitraire envoyé au serveur (`App.tsx:1191-1231`, MOYENNE — voir H1/M10 du rapport)** | arborescence scannée |
| Conversations (`/app/conversations`) | servies par `lanceur/web_conversations.py` depuis client-qwen | oui (Bearer embarqué) | `chat.html:62` : clé en clair dans `__CONFIG__` (INFO, CSP nonce côté serveur) ; markdown-it `html:false` + `validateLink https?` (positif) | historique, réponses IA |

## Console du lanceur (`lanceur/web/`)

| Onglet | Fichiers | Risques (sévérité) |
|---|---|---|
| Vue d'ensemble / launch / files / network / internet / updates / exploitation / logs | `index.html`, `app.js`, `local-network.js` | **meta `launcher-token` = token admin en clair dans le DOM (`index.html:6`, `app.js:3`, injecté `app.py:476`) + aucune CSP (`app.py:309-316`) (MOYENNE, M4)** ; GET `/api/state` (inclut logs moteur), `/api/settings`, `/api/remote`, `/api/remote/client/{id}` → 303 installeur sans token (INFO, F1) ; `window.open(chat_url)` (`app.js:399`, INFO) ; copie clé API / log (INFO) |
| Clients / appareils / sauvegardes | `maintenance.js`, `agent-access.js`, `client-usage.js`, `workspace.js` | actions destructrices à 2 clics (positif) ; `downloadName` assaini (`maintenance.js:25`, positif) ; innerHTML 100 % statiques (`workspace.js:8,32`) |

## client-qwen (base des écrans Windows/Android historiques)

| Écran | Fichiers | Risques (sévérité) |
|---|---|---|
| Chat / réglages | `chat.html`, `conversation.js`, `ui.js`, `device-settings.js`, `voice.js`, `attachments.js` | clé Bearer embarquée (`chat.html:62`, INFO) ; innerHTML statiques ; markdown `html:false` ; champ clé API `type=password` + toggle (positif) ; `clipboard.readText()` au clic avec permission navigateur (`ui.js:602`, INFO) ; import conversations validé en schéma (`chat.html:167`, positif) |
| Planning local / transfert / aide | `planning_local.html/.js`, `portal_origin_*.html/.js`, `help.html`, `workspace.html`, `kiara-shell.html` | `planning_local.js:445` et `project-conversation.js:131` : `download=` non assaini (FAIBLE, F9) |

## client-tauri (fenêtre unique)

| Zone | Fichiers | Constats |
|---|---|---|
| Fenêtre principale + commandes Gantt | `src/main.rs`, `gantt_commands.rs`, `gantt_files.rs` | positifs : URL de relais strictement validée `127.0.0.1` + `launch=<hex>` (`main.rs:133-141`) ; 2 commandes Tauri, toutes deux à dialogue natif ; nom réduit au basename (`gantt_commands.rs:82`) ; écriture atomique `.gan.avant` (`gantt_files.rs`). **Mais** `withGlobalTauri: true` + capability `remote: http://127.0.0.1:*/*` (M5 du rapport) ; jetons exposés à tout script (F20) |

## Synthèse des 10 risques UI les plus graves

1. `lanceur/web/index.html:6` + `lanceur/app.py:476,309-316` — token admin en clair dans le DOM, console sans CSP (M4).
2. `agent/web/src/App.tsx:1191-1231` — chemin arbitraire envoyé au serveur (M10/H1).
3. `agent/web/src/App.tsx:958` — dissociation brain sans confirmation (M9).
4. 6 sites `download=` non assainis (F9).
5. Brouillons/notes/images en clair en stockage local navigateur (F8).
6. `SettingsForms.tsx:98` — secret sans `autoComplete="off"` (F18).
7. `MessageContent.tsx:57` — sandbox iframe trop permissif (F7).
8. Divulgation de chemins/ports internes (F19).
9. `lanceur/app.py` `do_GET` — routes sans token (F1).
10. `client-qwen/chat.html:62` — clé Bearer en clair dans la page (INFO, CSP à nonce côté serveur).

**Limites** : audit statique (aucun rendu dynamique ni test d'injection exécuté)
; le backend (droits par rôle, restriction de racine des scans, parsing des
imports) et le relais Go ne sont pas couverts ici — voir le rapport principal.
