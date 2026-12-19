# Kiara 4.0.32 — Audit UX complet de l'interface, brique par brique

**30 novembre 2026 · trois surfaces · 256 captures · données 100 % fictives · aucune écriture réelle**

Périmètre : portail web privé (`agent/web`, build `dist/` reconstruit le 30/11), client Windows Kiara 4
(`client-qwen/chat.html` + vues injectées), console d'administration du lanceur (`lanceur/web`).
Android et le client Linux historique sont hors périmètre, comme prévu par les consignes.

## 1. Méthode et environnement

- **Serveur de test** : `harnais/fixture-server.cjs` sert le build du portail et simule les API
  `/api/v1/*` et `/v1/*` avec des formes conformes aux types du client (session owner, 4 projets
  fictifs, notes, mails, réunions, jobs, sources, connaissances, Gantt, réglages). Les requêtes
  non reconnues sont journalisées (`harnais/requests-unknown.log`).
- **Client Windows** : `harnais/audit-client.cjs` rend `chat.html` comme `client.py` (mêmes
  remplacements `__UI_CSS__`/`__CONFIG__`/`__NONCE__`, mêmes scripts injectés) avec un mock
  `/client/*` ; page hors ligne `/planning-local` rendue de même.
- **Console** : `harnais/audit-console.cjs` sert `lanceur/web` avec jeton fictif et mock `/api/*`.
- **Navigateur** : Playwright + Chrome (channel `chrome`, headless), via `client-qwen/browser_test_support.cjs`.
- **Résolutions** : 1280×720, 1920×1080, 2560×1440, thèmes clair et sombre, capture de la zone visible
  après stabilisation. **~256 captures** : `captures/` (81, portail), `captures-client/` (85),
  `captures-console/` (90). Rapports machine : `rapport-technique.json`, `rapport-technique2.json`,
  `rapport-client.json`, `rapport-console.json`.
  Le rangement du 13 décembre a laissé les 71 captures citées à leur emplacement.
  Les 185 autres sont dans `D:\temp\kiara-rangement-20261213\audits\2026-11-30-audit-complet`,
  avec leur arborescence d’origine.
- **Tests réellement joués** : balayage de 31 routes du portail (15 pages + fiche projet à 7 onglets
  + 11 rubriques de réglages) ; 16 vues du client + planning hors ligne ; 15 onglets de la console.
  Interactions : filtre/recherche de projets (état vide), filtres de statut, Ctrl+K → page Recherche,
  requête de recherche, palette « Accès rapide » (focus à l'ouverture, Échap rend le focus au bouton),
  12 Tab depuis le début (lien d'évitement « Aller au contenu » en premier), onglets projet, sous-onglet
  Planning → Diagramme Gantt, ouverture d'une note (éditeur riche), recherche sans résultat dans les
  notes, état d'erreur du portefeuille (503 simulé) puis **Réessayer → récupération confirmée**, sidebar
  repliée à 720p (les liens gardent leur nom accessible).
- **Métriques automatiques par page** : débordement horizontal, noms accessibles des boutons/liens/champs
  (aria-label, aria-labelledby, label englobant), images sans `alt`, cibles < 24 px, contraste WCAG
  (échantillon de textes visibles, ratio vs fond effectif, seuil 4.5 / 3 pour les grands titres).
- **Contrôle statique existant** : `npm --prefix client-qwen run ux:check:all` → 98 fichiers,
  2 avertissements LONG-TEXT (`lanceur/web/workspace.js:34` et `:37`), 0 exclusion.
- **Limites** : quelques panneaux restent en état d'erreur « Impossible de charger cette vue » à cause
  de formes de mock imparfaites (vue d'ensemble projet, onglet CDC, page Mails côté portail) — le
  *comportement d'erreur* est lui bien vérifié (borne d'erreur + Réessayer). Le panneau Apparence du
  portail web n'affiche que la densité + un lien, par conception (l'éditeur complet vit dans
  Conversations) — vérifié côté client. Aucune donnée réelle consultée ou modifiée.

## 2. Schéma complet de l'ensemble

### 2.1 Portail web privé (`/kiara/app/…` → `agent/web/src`)

```
Coquille WorkspaceShell.tsx (sidebar + en-tête + zone principale + panneau assistant)
├── En-tête : recherche (Ctrl+K) · accès rapide (palette) · état du système · aide · assistant de projet
├── Sidebar : Conversations (si activé) · Projets · Notes · Mails · Réunions · Activité · [Réglages]
│   (Sources / Informations / Suivi des analyses / Recherche n'y figurent pas — voir P2-1)
├── Pages (workspaceNavigation.ts)
│   ├── /app/                     Accueil — « À traiter » (ActionDashboard), chiffres, portefeuille compact
│   ├── /app/projets             Portefeuille — tableau, recherche, filtres (Actifs/Tous/Archivés/Retard/Examiner), favoris, « + Nouveau projet »
│   ├── /app/projets/:id/…       Fiche projet (App.tsx Detail) — 4 sections × onglets :
│   │   ├── vue-ensemble (pilotage)      Cockpit (cartes, jalons, tâches, alertes) · identité projet
│   │   ├── pilotage (planification)     sous-onglets : Diagramme (GanttWorkspace) · Échéances · Tâches
│   │   │                                + menu Outils : dates & charge, modèles, baselines, historique, documents à remettre
│   │   ├── pilotage/cdc                 CDC & BE : sources, analyses (jobs), revue, contrôles, transfert
│   │   ├── pilotage/atelier             Atelier : achats, pointage, nomenclature
│   │   ├── documents                    Documents : À remettre (livrables) · Fichiers et dossiers · Notes · (liens réseau)
│   │   ├── documents/connaissance       Informations (Brain) : liaison, connaissances, actions, risques
│   │   └── reunions                     Réunions & revues : RLP + comptes rendus et audio
│   ├── /app/notes(?project=)    Notes — carnets (Toutes/Personnel/Projets), liste, éditeur riche, historique, transferts
│   ├── /app/mail                Mails — file de tri (pending/classés/rejetés), glisser-déposer vers projets, propositions
│   ├── /app/reunions            Réunions — séances (studio), comptes rendus, inspecteur de source
│   ├── /app/activite(?view=)    Activité — À traiter · Analyses (jobs) · Statistiques (fusion)
│   ├── /app/sources             Sources — bibliothèque paginée, filtres, graphe, inspecteur
│   ├── /app/knowledge           Informations — connaissances, propositions à valider, citations
│   ├── /app/search              Recherche documentaire (filtres projet/type/dates, pagination)
│   ├── /app/create              Nouveau projet — scan dossier / manuel
│   ├── /app/imports             Connexions et imports — Sage, Thunderbird, dossiers réseau, archive JSON
│   └── /app/settings?settings=  Réglages — menu latéral à 5 groupes :
│       ├── Mes préférences      Apparence (densité + lien éditeur) · Notifications · Mon accès
│       ├── Voix et dictée       Conversation vocale · Dictée            (panneaux appareil embarqués)
│       ├── Cet appareil         Mises à jour · Connexion au serveur · API locale et intégrations
│       ├── Espace de travail    Assistant IA · Mails et Thunderbird · Réunions et transcription · Recherche documentaire · Connexions et imports
│       └── Projets et administration  Clients et équipe · Modèles de livrables · Modèles de documents · Sauvegarde du service Projets
└── Modales/états : palette Accès rapide (dialog), états vide/chargement/erreur avec Réessayer,
   dialogue mode hors ligne IA, panneau assistant de projet (suggestions + composer + sources citées)
```

Briques transverses : `Ui.tsx` (boutons, EmptyState, LoadingState), `WorkspaceModal`, `ErrorBoundary`/
`WorkspaceViewBoundary`, `ConnectionStatus`, `AsyncActivityIndicator`, `ChatMarkdown`, `SourceInspector`,
`components/gantt/*` (grille + diagramme + fiche tâche latérale + simulation/validation), `gantt-local.tsx`
(édition hors ligne embarquée).

### 2.2 Client Windows Kiara 4 (`client-qwen/`, servi en local par `client.py`)

```
chat.html (coquille : sidebar + vue active) — serveur HTTP embarqué 127.0.0.1
├── Vues (data-view, boutons data-view-button)
│   ├── Conversations (chat) — liste + filtres + recherche, titre éditable, menu ···, sélecteur de
│   │   modèle, messages (rendu markdown, sources citées), compositeur (texte, pièces jointes,
│   │   options de réponse, envoi/arrêt, file d'attente), barre de réflexion, statut historique
│   ├── Projets — liste/recherche/création, onglets Documents / Discussions / Mémoire / Consignes,
│   │   éditeur de document, recherche documentaire, panneau sources, lien « Planning hors ligne ↗ »
│   ├── Notes · Mails · Réunions · Activité (liens vers l'espace de travail)
│   ├── Correcteur — texte à corriger, tons, résultat (copier/reprendre)
│   ├── Vocal — orbe/ondes, conversation/muet, dictée (micro), transcript
│   ├── Notifications — liste, actualiser, tout marquer lu, préférences
│   ├── Mémoire et rappels — souvenirs, rappels, bilan de projet
│   ├── Réglages — sous-navigation : Mes préférences (Apparence, Notifications, Mon accès) ·
│   │   Voix et dictée · Cet appareil (connexion, mises à jour, API locale) · Mémoire
│   ├── Mon accès personnel · Connexion au serveur · Mises à jour · API locale · Apparence
│   │   (ces 5 dernières vues sont aussi servies seules en /device-settings?section=…)
├── Modales : choix de connexion (HTTPS/WireGuard), panneau diagnostic connexion, bannière d'erreur,
│   « Votre accord est nécessaire » (approbation agent), récupération d'historique plein,
│   réglages vocaux, menu de sélection
├── /planning-local — Planning hors ligne : liste des .gan, ouvrir/copie, nouveau, tableau des
│   tâches (ajouter/modifier/supprimer/relier), enregistrer/exporter (atelier Gantt embarqué)
├── Aide contextuelle (help.html injecté) · Portails de récupération (/recovery*)
```

### 2.3 Console du lanceur (`lanceur/web`, `GET /`)

```
index.html — un document, onglets data-tab (hash), pied d'actions fixe (Définir par défaut ·
Enregistrer · Arrêter · Lancer), toast, bannière notice
├── PILOTAGE        Vue d'ensemble · Calcul & lancement · Modèle & fichiers
├── CLIENTS         Clients & accès (cartes d'accès, droits projets, activité) · Appareils ·
│                   Accès distant (WireGuard) · API & réseau local · Mises à jour
├── ESPACES         Espaces et fichiers · Mémoire et connaissances · Recherche web
└── MAINTENANCE     Sauvegardes (programmation, catalogue, vérifier/restaurer, retour arrière) ·
                    Démarrage & surveillance · Notifications admin · Journaux & diagnostic
```

### 2.4 Flux de navigation entre surfaces

`Console (lanceur)` → « Ouvrir le chat ↗ » → serveur du poste → `Client Windows (/)` →
« Projets / Planning hors ligne » (local) et « Réglages du portail » → `Portail web (/kiara/app)` ;
le portail renvoie vers `Conversations` (client ou `/app/conversations`) pour l'apparence et les
réglages d'appareil via des hash (`#reglages-…`, `#apparence`, `#projet=…`, `#notifications`).

## 3. Constats classés (preuves en captures, métriques en JSON)

**P0 — aucun.** Aucune action critique impossible ni perte de données observée. L'état d'erreur du
portefeuille (503 simulé) affiche un message clair + **Réessayer**, et la récupération a été confirmée
en rejouant la page (`captures/inter-projets-erreur.png`, `rapport-technique.json` → `recovered: true`).

### P1 — accessibilité majeure

| # | Constat | Preuve | Correction proposée |
|---|---------|--------|---------------------|
| P1-1 | **Liens/accents illisibles en thème sombre** : couleur de lien #176779 codée en dur (5 usages dans `workspace-views.css`, ex. `.workspace-text-button` ligne 13) et `--state-information: #438ed8` (`styles.css:38`) sur fond sombre #202021 → **2,52:1** mesuré (liens « Réunion fictive… », « PRJ-1 »). WCAG 1.4.3 non atteint. Ces couleurs ne font pas partie des 14 rôles de la palette personnalisable. | `captures/reunions-720p-sombre.png` ; `rapport-technique.json` (contraste 2.52, fg rgb(23,103,121), bg rgb(32,32,33)) | Ajouter un rôle « accent/lien » à la palette (clair + sombre) et l'appliquer à la place des #176779/#438ed8 codés en dur dans les vues tableau ; ou définir des valeurs sombre dédiées ≥ 4,5:1. |
| P1-2 | **Textes muted/gris #7f8289** (`styles.css:1689`) à **3,85:1** sur clair et 4,23:1 sur sombre — sous 4,5:1. S'applique notamment aux messages d'erreur de la borne (« Impossible de charger cette vue », « Cette rubrique ne peut pas être affichée »). | `captures/home-720p-clair.png`, `captures/inter-gantt.png` ; métriques `contraste ratio 3.85 fg rgb(127,130,137)` sur toutes les pages | Remonter `--muted` à ≥ 4,5:1 sur les deux thèmes (p. ex. #5b6470 sur clair), en gardant la hiérarchie visuelle par la taille/gras plutôt que par la couleur. |

### P2 — texte, cohérence, hiérarchie

| # | Constat | Preuve | Correction proposée |
|---|---------|--------|---------------------|
| P2-1 | **Sources, Informations, Suivi des analyses et Recherche absents de la sidebar du portail** : `settingsPages = ["sources","knowledge","jobs","imports"]` (`WorkspaceShell.tsx:109`) les retire de la navigation principale ; on ne les atteint que par la recherche, la palette « Accès rapide » ou des liens de contexte. | `captures/home-1080p-clair.png` (sidebar à 5 entrées) | Remonter ces rubriques dans la sidebar (ou un groupe « Explorer »), la recherche restant en complément. |
| P2-2 | **Messages d'erreur JS bruts exposés** : bannière du client `error()` (`chat.html:72`) affiche `e.message` (« Cannot read properties of undefined (reading 'filter') »), idem toast console `toast(error.message, true)` (`lanceur/web/app.js:96`). | `captures-client/projects-1080p-light.png` ; `captures-console/console-sauvegardes-light-1080p.png` (toast rouge) — cause fictive, mais le canal brut est réel | Afficher un message métier + une référence de journal, garder le détail technique côté console/diagnostic (règle AGENTS.md : états backend hors de l'UI métier). |
| P2-3 | **Cibles < 24 px** (WCAG 2.5.8) : boutons-liens du tableau portefeuille (h≈20, `WorkspaceShell.tsx:485`), « Trier par Tâche » dans la grille Gantt (h≈12, `TaskTreeTable`), « Enregistrer comme document » (h≈21) et « Options de réponse » (h≈20) du composeur client. | métriques `btn petit` dans `rapport-technique.json` / `rapport-client.json` | `min-height: 24px` (viser 32 px) sur les boutons inline de tableau/ligne, padding vertical plutôt que hauteur fixe. |
| P2-4 | **Apparence : asymétrie web/Windows** — sur le portail, Réglages → Apparence n'offre que la densité + un lien « Ouvrir les réglages d'apparence » vers Conversations (`WorkspaceShell.tsx:667-676`) ; l'éditeur complet (thème, 14 couleurs, police, taille) n'existe que dans le client (`captures-client/appearance-1080p-light.png`, qui est bien complet). | `captures/settings-appearance-1080p-clair.png` (carte quasi vide) vs `captures-client/appearance-1080p-light.png` | Envisager d'embarquer l'éditeur de palette dans le portail (comme la densité) pour éviter la dépendance à la fenêtre Conversations. |
| P2-5 | Deux textes longs signalés par le contrôle statique : `lanceur/web/workspace.js:34` (242 car.) et `:37` (199 car.). | `harnais/ux-check-all.txt` | Raccourcir en deux phrases ou un lien « en savoir plus ». |

### P3 — finition

- **P3-1** Grand espace vide sous le contenu sur Accueil à 1080p (`captures/home-1080p-clair.png`) — acceptable, à densifier si souhaité.
- **P3-2** Côté console, un GPU sans VRAM lisible produirait « NaN / NaN Go » (vu avec le mock ; à confirmer en réel) — prévoir « — » quand la valeur est absente. *Hypothèse.*
- **P3-3** Libellés de navigation projet proches : section « Pilotage » et onglet « Planning » se côtoient (`captures/projet-pilotage-1080p-clair.png`) — vérifier la compréhension par les utilisateurs.

### Points positifs vérifiés (à préserver)

- Lien d'évitement « Aller au contenu » en premier au clavier ; ordre de tabulation logique
  (sidebar → en-tête → contenu) sur les 12 premiers Tab (`rapport-technique.json`).
- Palette « Accès rapide » : le focus entre dans le champ à l'ouverture, Échap ferme et **rend le focus
  au bouton d'origine** (`rapport-technique2.json` → `focusIn INPUT|…`, `focusBack "Accès rapide"`).
- États vides explicites (« Aucun projet dans cette vue / Changez le filtre ou créez un projet. »),
  état erreur avec réessai fonctionnel, aucun débordement horizontal détecté sur les 31 routes.
- Sidebar repliée à 720p : les liens conservent leur nom accessible (défaut signalé dans l'audit du
  18/11 corrigé).
- Diagramme Gantt plein écran fonctionnel avec fiche latérale et assistant de projet
  (`captures/projet-pilotage-1080p-clair.png`, `captures/inter-projet-tabs.png`).
- Éditeur de notes riche lisible, carnets bien séparés (`captures/notes-720p-clair.png`).
- Console d'administration : regroupement PILOTAGE/CLIENTS/ESPACES/MAINTENANCE clair, formulaires de
  sauvegarde complets (`captures-console/console-sauvegardes-light-1080p.png`).

## 4. Pistes d'amélioration priorisées

1. **Contraste sombre (P1-1, P1-2)** : rôle « accent/lien » dans la palette + `--muted` ≥ 4,5:1 —
   deux petites PR CSS à fort impact, mesurables au prochain audit.
2. **Messages d'erreur métier (P2-2)** : remplacer `error.message` brut par un libellé + référence de
   journal dans `chat.html:72` et `lanceur/web/app.js:96`.
3. **Découvrabilité (P2-1)** : entrées Sources / Informations / Analyses dans la sidebar du portail.
4. **Cibles tactiles (P2-3)** : hauteur min 24 px sur les boutons de ligne (tableau portefeuille, Gantt,
   composeur).
5. **Apparence web (P2-4)** : embarquer l'éditeur de couleurs dans le portail au lieu du seul lien.
6. **Micro-textes (P2-5, P3-2, P3-3)** : raccourcir les deux textes de `workspace.js`, garder « — » pour
   les valeurs GPU absentes, clarifier « Pilotage » vs « Planning ».

## 5. Preuves et reproductibilité

- Harnais : `harnais/fixture-server.cjs`, `harnais/audit-run.cjs`, `harnais/audit-run2.cjs`,
  `harnais/audit-client.cjs`, `harnais/audit-console.cjs`, `harnais/metrics.js`, `harnais/debug-pages.cjs`.
- Rapports machine : `rapport-technique.json`, `rapport-technique2.json`, `rapport-client.json`,
  `rapport-console.json` (métriques par page/vue/onglet + interactions + erreurs console).
- Captures : `captures/` (portail), `captures-client/` (client Windows + planning local),
  `captures-console/` (console), toutes en 720p/1080p/1440p × clair/sombre.
- Rejouer : `node harnais/fixture-server.cjs` (port écrit dans `harnais/fixture-port.txt`) puis
  `node harnais/audit-run2.cjs` (idem client/console). Aucune donnée réelle impliquée ; processus
  arrêtés après l'audit.
