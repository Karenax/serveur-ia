# Refonte de l’éditeur Gantt Kiara

Plan de réalisation et de recette à transmettre à Mistral, établi le 26 novembre 2026 sur Kiara 4.0.27. La cible couvre le portail privé et Windows. La première livraison doit rendre le diagramme utilisable dès l’ouverture. La suivante permet de construire un planning entièrement dans cet espace.

## Mandat prêt à copier

> Dans `D:\Serveur IA`, lis `AGENTS.md`, puis `agent/docs/gantt/refonte-editeur/PLAN.md`. Ouvre `cible.html` dans un navigateur et compare les deux états illustrés dans le même dossier. Réalise les lots dans l’ordre indiqué, par changements ciblés dans une branche de travail. Préserve les modifications en cours. Utilise le moteur et les API Kiara existants, ainsi que des projets et fichiers de recette isolés. Pour chaque lot, fournis le diff, les résultats des critères d’acceptation et les écarts restant à traiter. Commence par reproduire et corriger les huit jalons sans date et l’écart du 22 au 30 décembre. La mise en production fait l’objet d’un ordre séparé.

## 1. Cible visuelle et comportement de l’écran

- [Cible interactive à ouvrir dans un navigateur](cible.html). Les deux onglets du bandeau bleu sélectionnent les données fictives. Tester le déplacement, la poignée de durée, **Placer**, la référence, **Appliquer** et **Annuler**. Les commandes dessinées dans la barre supérieure spécifient leur placement. Leurs effets attendus sont décrits ci-dessous.
- [Planning daté avec aperçu d’une modification](cible-planning-1280.png).
- [Projet avec huit jalons à placer](cible-sans-date-1280.png).

![Cible du planning daté à 1280 × 720](cible-planning-1280.png)

Le calendrier occupe la droite et l’arborescence la gauche. Une ligne garde la même hauteur et le même index visuel dans les deux volets. La barre d’outils se trouve au-dessus du calendrier. Les propriétés de la tâche active s’ouvrent à la demande. La bande d’aperçu combine la fin de projet, le nombre d’éléments touchés et les actions **Annuler** et **Appliquer**.

Les deux vues partagent la sélection. Utiliser le bleu pour une tâche, un trait récapitulatif pour un groupe, un losange pour un jalon, un repère fin pour la référence et un tracé distinct pour le chemin critique. L’état sélectionné et les modifications restent visibles avec un contour ou un libellé. Afficher les jours chômés en fond discret et signaler les jours fériés dans la règle. Utiliser Segoe UI et les variables des thèmes de Kiara.

À 1280 × 720, viser un volet gauche de 360 à 420 px, au moins 480 px de calendrier et des lignes d’environ 34 px. Ajuster à la largeur utile réelle, navigation comprise. Ouvrir les propriétés en bandeau bas ou en panneau superposé à cette résolution. À 1920 et 2560 px, permettre un inspecteur latéral repliable. Prévoir un réglage clavier du séparateur et une action **Ajuster** pour cadrer la période. Le calendrier a son défilement horizontal. **Les huit lignes sans date et l’axe doivent être visibles ensemble dès l’ouverture à 1280 × 720.**

## 2. Défauts à reproduire

| Cas | Mesure dans Kiara 4.0.27 | Test à garder |
| --- | --- | --- |
| Projet sans date | Le portail affiche huit jalons, zéro tâche et aucune chronologie. | Rendre l’axe dès la première image stable. Les huit jalons gardent leurs dates vides avant toute application. |
| Projet daté | Sur le 0753, `tâche_3` commence le 3 décembre 2026. Le tableau donne le 30 décembre comme fin, la barre le 22. | Vérifier le texte, la géométrie et les dépendances avec la même fin calculée. La fixture conserve le calendrier du 0753. |
| Petite hauteur | À 1280 × 720, la chronologie commence à 779 px dans la recette datée. | Mesurer la première ligne, la barre d’outils et l’axe dans le premier écran. |
| Commandes et clavier | L’audit compte 24 boutons dans le bloc d’actions. Échap ferme le formulaire sans restituer le focus au déclencheur. | Tester l’accès aux commandes principales, la navigation clavier et le retour du focus. |

Le problème de date est dans [Timeline.tsx](../../../web/src/components/gantt/Timeline.tsx), qui calcule une fin calendaire à partir d’une durée ouvrée, y compris au repos. Le masquage dépend de `bornesDesTaches` dans [GanttWorkspace.tsx](../../../web/src/components/gantt/GanttWorkspace.tsx), dérivé des seules lignes visibles. Le [plan UX initial](../ux.md) donne le contexte des composants existants.

## 3. Points d’entrée et décisions techniques

| Partie | Sources | Décision |
| --- | --- | --- |
| Navigation connectée | [App.tsx](../../../web/src/App.tsx), [WorkspaceShell.tsx](../../../web/src/components/WorkspaceShell.tsx), [workspaceNavigation.ts](../../../web/src/lib/workspaceNavigation.ts) | Garder **Projets → Pilotage → Planning** et faire du diagramme l’entrée principale. Préserver **Échéances**, **Tâches** et les actions qui les ciblent directement. |
| Surface Gantt | [GanttWorkspace.tsx](../../../web/src/components/gantt/GanttWorkspace.tsx), [project-gantt.css](../../../web/src/project-gantt.css) | Un montage par projet, une sélection, une liste ordonnée de lignes et un état de vue. Le mode plein cadre replie l’assistant pendant la séance. |
| Tableau et chronologie | [TaskTreeTable.tsx](../../../web/src/components/gantt/TaskTreeTable.tsx), [Timeline.tsx](../../../web/src/components/gantt/Timeline.tsx), [DependenciesLayer.tsx](../../../web/src/components/gantt/DependenciesLayer.tsx) | Alimenter tableau, calendrier et liens depuis la même liste, filtrée et repliée une seule fois. Réutiliser la grille et les éditeurs existants. |
| Aperçu et écriture | [api.ts](../../../web/src/lib/gantt/api.ts), [types.ts](../../../web/src/lib/gantt/types.ts), [project_gantt.py](../../../backend/app/routers/project_gantt.py) | Préparer les opérations, simuler sur la révision lue, afficher la projection, appliquer explicitement, relire l’état serveur. |
| Windows | [workspace.html](../../../../client-qwen/workspace.html), [client.py](../../../../client-qwen/client.py), [gantt_commands.rs](../../../../client-tauri/src/gantt_commands.rs) | Qualifier l’entrée connectée réelle du client installé jusqu’à l’éditeur commun. Réutiliser les dialogues Tauri pour les fichiers. |
| Hors ligne | [planning_local.html](../../../../client-qwen/planning_local.html), [gantt_routes.py](../../../../client-qwen/gantt_routes.py), [gantt_local.py](../../../../client-qwen/gantt_local.py) | Préserver le parcours de fichier et qualifier son aller-retour. La refonte visuelle hors ligne constitue une extension après la recette connectée. |

### Calendrier et géométrie

- Utiliser `EtatProjet.projection.taches` pour les débuts et fins planifiés. L’instantané fournit identités, types, parents et champs à écrire. Utiliser `ReponseSimulation.projection` pour afficher distinctement le résultat proposé.
- Calculer les positions des barres, losanges, groupes, repères et liens par la même transformation date → pixel. La barre couvre les dates calendaires entre son début et la fin d’affichage incluse. La durée du travail reste en jours ouvrés. Un jalon est une date matérialisée par un losange. Une barre de groupe reprend l’enveloppe calculée de ses enfants datés.
- Manipuler des dates civiles ISO. Vérifier les passages de mois, année bissextile, week-ends, jours fériés et fuseaux. L’axe peut couvrir un projet vide sans attribuer de date au projet. Le filtre conserve une période utile quand aucune ligne n’est visible.
- Persister les préférences par projet et opérateur via les mécanismes existants. Préserver zoom, ancre horizontale, séparation, colonnes et groupes repliés. Réserver l’UUID au diagnostic ou à une colonne activée volontairement.

### Brouillon, aperçu et transaction

Le brouillon référence le projet, la révision de base, l’instantané lu, les opérations et l’empreinte du dernier aperçu valide. Les filtres, la sélection et le zoom constituent des préférences de vue.

| État | Comportement |
| --- | --- |
| Lecture | Charger `GET /state` et `GET /flags`. Autoriser chaque action selon les capacités renvoyées, y compris lecture seule, export et coûts. |
| Geste ou saisie | Montrer immédiatement un repère provisoire. À la fin du geste, construire les opérations et appeler `POST /simulate`. Échap rend l’état précédent et libère le pointeur. |
| Calcul | Invalider l’aperçu dès que l’intention change. Identifier la demande côté client et utiliser `AbortSignal` quand l’adaptateur l’accepte. Seule la dernière réponse du projet actif peut activer **Appliquer**. |
| Aperçu valide | Mettre en évidence les tâches touchées et la fin de projet avant/après. Donner les contraintes ou décalages expliquant une modification. |
| Application | Appeler `POST /apply` avec les opérations simulées, l’instantané correspondant, `expected_revision`, `expected_preview_sha256`, `engine_version` et un `request_id` stable pour la tentative. Pendant l’application, neutraliser les doubles clics. |
| Succès | Relire la révision serveur. Garder la sélection et les défilements. Si la relecture échoue après le reçu, proposer de retrouver le résultat à partir de ce reçu. |
| Conflit ou erreur | Conserver le brouillon récupérable. Pour un conflit, relire l’état, vérifier les identités et champs touchés, puis resimuler avant confirmation. En cas de coupure sans reçu, retrouver l’état avant toute nouvelle tentative et conserver la même clé lorsque le rejeu idempotent est possible. |

Les suffixes sont relatifs à `/api/v1/projects/{project_id}/gantt`. Utiliser les routes spécialisées pour l’aperçu d’import, l’export et l’annulation. Vérifier le contrat HTTP dans les routeurs et les tests. Le moteur borne un lot à 200 opérations. Si une intention l’atteint, conserver la saisie et proposer une répartition explicite avant simulation.

## 4. Lots de réalisation

### Lot 0 — Figer les jeux de recette

**Dépendance** — Aucune. **Sortie** — Des scénarios rejouables sur les deux surfaces.

1. Relever le commit de départ et les différences locales avant de créer une branche isolée. Suivre l’entrée de l’éditeur depuis le portail, le client Windows connecté et le planning local.
2. Préparer une fixture vide, huit jalons sans date et un jeu daté reproduisant le calendrier et les bornes utiles du 0753. Utiliser des noms fictifs. Garder le fichier d’origine dans l’espace de recette de Fred et mesurer son empreinte si on utilise une copie.
3. Ajouter un week-end, un férié, un samedi travaillé, un groupe imbriqué, quatre types de liens et un compte lecteur. Réutiliser [fixtures.ts](../../../web/src/lib/gantt/fixtures.ts), [les jeux Gantt](../../../tests/fixtures/gantt) et la [recette existante](../recette-editeur.md).
4. Mesurer la version de départ. Capturer les trois tailles bureau avant défilement et relever le début, la fin et la durée ouvrée dans le jeu 0753.

**Acceptation** — Le cas de divergence reproduit le 22/12 et le 30/12. La fixture sans date reproduit l’absence de chronologie sans attribuer de date aux jalons.

### Lot 1 — Fiabiliser les dates et garder l’axe visible

**Dépendance** — Lot 0. **Sortie** — Une lecture correcte, même sur un projet vide.

1. Corriger la source des dates des barres. Transmettre la même géométrie aux flèches, groupes et jalons. Vérifier début, fin incluse, durée ouvrée et points d’ancrage.
2. Séparer période de l’axe et dates métier. Pour un projet sans date, proposer six semaines à partir de la semaine courante ou de la période choisie. Garder l’axe après filtre, suppression de la dernière date et chargement. Pour un projet vide, placer **Ajouter une tâche** près de la grille.
3. Afficher **À placer** sur les lignes dépourvues de date et laisser les cellules Début et Fin vides. Garder le repère et la sélection quand une simulation est en attente.
4. Vérifier les styles calculés dans l’intégration en clair et en sombre. Employer des couleurs explicites pour les barres, événements, sélections et repères. Réparer à la source les variables de thème manquantes pour le Gantt.

**Fichiers de départ** — `GanttWorkspace.tsx`, `Timeline.tsx`, `TimelineInteractions.tsx`, `DependenciesLayer.tsx`, `timeScale.ts`, `project-gantt.css`.

**Acceptation** — La barre de `tâche_3` finit le 30/12 et sa flèche part du bon point. Les huit jalons restent non datés même si l’axe est visible. Le filtre sans résultat garde l’axe et permet de revenir aux lignes.

### Lot 2 — Installer l’espace de travail

**Dépendance** — Lot 1. **Sortie** — Arborescence et calendrier côte à côte.

1. Construire la surface et ses en-têtes alignés. Partager clés visibles, niveaux, hauteurs de ligne, défilement vertical, états repliés et sélection. Vérifier l’alignement après tri, filtre, ouverture d’un groupe et arrivée d’un aperçu.
2. Donner une largeur réglable aux deux volets, par pointeur et clavier. Laisser le calendrier défiler horizontalement sans déplacer les noms. Ancrer le zoom sur la date sous le pointeur ou la sélection. Donner **Aujourd’hui**, **Ajuster**, **Jour**, **Semaine**, **Mois** à la règle.
3. Installer **Ajouter**, **Relier**, **Annuler**, **Fichier**, puis les options de vue. Regrouper les imports, exports et rapports dans **Fichier**. Ranger colonnes et filtres ensemble. Garder Ressources, Charge, Coûts, Formules, PERT, Références, Fichiers distants et Historique dans les menus ou panneaux correspondants.
4. Ouvrir les propriétés depuis la tâche sélectionnée, et l’assistant à la demande. Au retour à la fiche, récupérer un focus utile et la position. Tester les noms accessibles, les menus au clavier, Échap et le retour du focus.

**Fichiers de départ** — `App.tsx`, `WorkspaceShell.tsx`, `GanttWorkspace.tsx`, `TaskTreeTable.tsx`, `Timeline.tsx`, `project-gantt.css`, `viewPreferences.ts`.

**Acceptation** — Huit lignes sans date et l’axe sont visibles ensemble à 1280 × 720. Au zoom et au défilement de 30 lignes, noms, barres et liens restent alignés. Les accès Échéances, Tâches, Historique et Références restent utilisables.

### Lot 3 — Sécuriser le cycle d’édition

**Dépendance** — Lots 1 et 2. **Sortie** — Aperçu cohérent et publication transactionnelle.

1. Isoler le brouillon de l’affichage dans GanttWorkspace. Faire converger gestes, propriétés et liens vers les opérations du moteur. Garder les parcours propres à l’import et à l’annulation publiée.
2. Associer chaque réponse au projet, au numéro de demande et à la révision de base. Lors d’un changement de projet, abandonner les réponses en vol. Récupérer le brouillon via le mécanisme existant ou proposer à l’utilisateur de poursuivre ou d’annuler sa navigation.
3. Replacer PlanPreview près des actions. Comparer l’élément manipulé, les successeurs et la livraison. Donner accès à la liste complète pour les lots longs. Si une intention est sans effet, expliquer la contrainte ou le calendrier.
4. Pour **Annuler la dernière modification**, lire GET /undo et publier la contre-opération validée avec le champ annulation_de. Garder l’annulation du brouillon locale. Couvrir les écritures dont le serveur fournit une contre-opération.
5. Tester réponses arrivant dans le désordre, double clic, erreur réseau, droits révoqués et deux onglets sur la même révision. Vérifier le rejeu à l’identique quand une réponse est perdue.

**Fichiers de départ** — GanttWorkspace.tsx, PlanPreview.tsx, api.ts, types.ts. Pour un manque démontré du contrat, [project_gantt.py](../../../backend/app/routers/project_gantt.py), [apply.py](../../../backend/app/services/gantt/apply.py) et [undo.py](../../../backend/app/services/gantt/undo.py).

**Acceptation** — Simuler laisse les données intactes. Un lot valide crée une seule révision. Une réponse périmée ne permet aucune application. Un conflit préserve le brouillon et les écritures d’un autre opérateur. Échap ramène le focus.

### Lot 4 — Construire depuis une grille vide

**Dépendance** — Lots 1 à 3. **Sortie** — Première tâche, premier jalon et premier groupe créés dans le planning.

1. Donner **Ajouter une tâche**, **Ajouter un jalon** et **Ajouter un groupe**. Prépositionner le nouvel élément sous le groupe ou près de la ligne active. Un clic sur la grille propose une date. Une plage tracée sur une ligne de création propose une tâche et une durée ouvrée.
2. Sur une ligne **À placer**, dater par clic sur la grille, par champ ou au clavier. Afficher la date contractuelle en regard de la prévision lorsqu’elle existe. Le placement change la prévision par la voie métier existante.
3. Donner une saisie courte pour nom, début et durée. Entrée ouvre ou valide selon le contexte. Échap restitue le focus. Un champ invalide garde sa saisie et reçoit son message. Une simulation datée affiche le nouveau jalon en losange. Un groupe vide reste dans la hiérarchie.
4. Réutiliser TaskEditor pour les propriétés complètes. Vérifier types, capacités et validations de tache_creer et tache_modifier. Tester le passage d’un jalon sans date à un jalon planifié après relecture.

**Fichiers de départ** — TaskEditor.tsx, TaskTreeTable.tsx, Timeline.tsx, GanttWorkspace.tsx, fixtures.ts. Lire [simulation.py](../../../backend/app/services/gantt/simulation.py) et [apply_structure.py](../../../backend/app/services/gantt/apply_structure.py) avant toute extension.

**Acceptation** — Placer **Validation du CDC** au clavier, voir le losange et annuler. Sur un projet vide, créer trois tâches dans le planning, puis créer un groupe et y déplacer une tâche.

### Lot 5 — Modifier directement les barres

**Dépendance** — Lots 3 et 4. **Sortie** — Déplacement, durée et avancement avec aperçu.

1. Distinguer clic, déplacement et redimensionnement. Utiliser un seuil et une capture du pointeur. Gérer perte de capture, Échap, changement de zoom et défilement assisté aux bords. Donner une cible identifiable à la poignée.
2. Déplacer la barre en conservant sa durée ouvrée et la redimensionner par son extrémité. Donner le même résultat dans les champs au clavier. Déplacer un jalon par sa date. Sélectionner un groupe pour agir sur ses enfants et lire son enveloppe.
3. Montrer la date candidate pendant le geste. Utiliser la projection serveur pour l’aperçu final. Si un jour chômé ou une contrainte décale le résultat, afficher la date retenue et la raison. Employer les mêmes règles pour le champ d’avancement et son contrôle direct.
4. Produire une intention par fin de geste. Regrouper les saisies successives du même champ dans le brouillon en préservant les autres modifications.

**Fichiers de départ** — TimelineInteractions.tsx, Timeline.tsx, TaskEditor.tsx, TaskTreeTable.tsx, GanttWorkspace.tsx.

**Acceptation** — Déplacer une tâche de deux jours ouvrés, traverser un week-end, allonger puis annuler. Refaire par les cellules et comparer les projections. Couvrir une tâche d’un jour, un jalon, un jour férié et la perte de capture.

### Lot 6 — Relier et structurer dans le diagramme

**Dépendance** — Lots 3 à 5. **Sortie** — Dépendances et hiérarchie modifiables dans le planning.

1. Donner des points de liaison début et fin et prévisualiser la flèche. Offrir **Relier** comme alternative clavier avec choix du prédécesseur et du successeur.
2. Déduire le type des extrémités. Faire confirmer **Fin → Début**, **Début → Début**, **Fin → Fin** ou **Début → Fin**, le décalage ouvré signé et la fermeté prévue par le contrat. Réutiliser DependencyEditor et l’opération lien.
3. Permettre sélection, modification et retrait d’un lien. Garder les ancrages après zoom, filtre et repli. Pour un cycle, un doublon ou un lien vers soi, présenter un refus ciblé, conserver les données publiées et restituer le focus.
4. Donner déplacer, indenter, désindenter et réordonner depuis une commande de ligne et au clavier. Employer tache_deplacer et tache_ordonner selon le contrat. Vérifier identité, parent, ordre et dates après rechargement.

**Fichiers de départ** — DependenciesLayer.tsx, DependencyEditor.tsx, TaskTreeActions.tsx, GanttWorkspace.tsx, taskTree.ts. Référence de calcul dans [dependencies.py](../../../backend/app/services/gantt/dependencies.py).

**Acceptation** — Construire A → B → C, déplacer A et lire ses répercussions sur B, C et la livraison. Jouer les quatre types. Simuler C → A, obtenir un refus et conserver le planning antérieur.

### Lot 7 — Lire les écarts et la charge sur un grand planning

**Dépendance** — Lots 1 à 6. **Sortie** — Référence, chemin critique, ressources et mesures de performance.

1. Réutiliser BaselineOverlay et les comparaisons existantes. Afficher la référence choisie sur la même ligne. Donner les dates de référence, prévues, observées et leurs écarts quand elles existent. Distinguer l’absence de référence et l’absence de la tâche dans la référence.
2. Utiliser le chemin critique serveur et les marges effectivement exposées. Donner la marge et la cause d’un décalage en contexte. Vérifier le changement de chemin critique après édition d’une durée, d’un lien ou d’une contrainte.
3. Donner accès à Charge et Ressources depuis la tâche et la barre de vue. Aligner les dates de charge sur la même échelle. Afficher absences et surcharges avec les capacités existantes. Vérifier le masquage des coûts pour les profils concernés.
4. Mesurer le jeu existant de 400 tâches puis viser 500 lignes et 1 000 liens acycliques. Limiter le rendu hors champ si les mesures le justifient. Une éventuelle virtualisation doit préserver le clavier, la sélection et les ancrages.
5. Viser une réponse visuelle locale dans les 100 ms sur le poste de recette. Mesurer à part le chargement, la simulation et les gestes. Renseigner les conditions de mesure et le résultat obtenu.

**Fichiers de départ** — BaselineOverlay.tsx, ResourceTimeline.tsx, GanttWorkspace.tsx, Timeline.tsx, baseline.ts, resourceLoad.ts, [critical_path.py](../../../backend/app/services/gantt/critical_path.py) et [GanttRecette.test.tsx](../../../web/src/components/gantt/GanttRecette.test.tsx).

**Acceptation** — Déplacer une tâche, relire son écart à la référence, voir le chemin critique recalculé et ouvrir la charge. Fournir les mesures. Le focus et les liens restent alignés à grande échelle.

### Lot 8 — Qualifier Windows, le portail et les fichiers

**Dépendance** — Lots 0 à 7. **Sortie** — Candidat de recette pour Fred.

1. Jouer le parcours depuis la fiche projet sur le portail authentifié de recette et dans le client Windows de recette installé. Couvrir éditeur, lecteur, session expirée, navigation retour, dialogue système Windows et téléchargement navigateur.
2. Importer une copie .gan, modifier, exporter depuis **Fichier** et ouvrir dans GanttProject 3.3.3330. Comparer ordre, identité, hiérarchie, dates, durées, avancement et liens au réenregistrement natif. Réimporter le fichier identique et vérifier zéro opération.
3. Qualifier **Planning hors ligne** sur un profil fictif. Ouvrir et enregistrer une copie, fermer, rouvrir, rattacher via **Transfert local** et vérifier le rapprochement. Consigner les limites de la surface locale.
4. Refaire l’annulation d’une édition réversible et la restauration d’une base isolée avant import structurel. Consigner les opérations couvertes par l’annulation publiée. Vérifier droits et conflit à l’application.
5. Actualiser le guide, capturer les thèmes clair et sombre aux résolutions 1280 × 720, 1920 × 1080 et 2560 × 1440. Consigner environnement Windows, navigateur, version du moteur et profil GanttProject. Décrire le retour du candidat et ses effets sur les écritures publiées.

**Fichiers de départ** — [recette-fichiers.md](../recette-fichiers.md), [reprise-projets-pilotes.md](../reprise-projets-pilotes.md), [guide-planning.md](../guide-planning.md), [qualification-plateformes.md](../qualification-plateformes.md), client-qwen et client-tauri pour les écarts reproduits.

**Acceptation** — Fournir quatre résultats distincts pour la recette web, Windows, les fichiers natifs et le mode hors ligne.

## 5. Parcours de validation pour Fred

1. Ouvrir **Pilotage → Planning** à 1280 × 720. Voir le calendrier et huit jalons sans date. Placer un jalon, lire l’aperçu et annuler. Les huit dates restent vides après rechargement.
2. Sur un projet vide, créer **Études**, **Fabrication** et **Essais**. Les dater, puis relier Études à Fabrication et Fabrication à Essais. Voir les flèches, appliquer et recharger. Les dates et l’ordre persistent.
3. Déplacer Études au-delà d’un week-end. Lire les dates des deux successeurs et de la livraison ainsi que la raison calendaire. Appliquer, puis annuler la modification publiée. L’état métier revient et l’historique enregistre une nouvelle révision.
4. Refaire au clavier. Vérifier focus après Échap et au retour de panneau, alternative aux gestes et annonce d’un conflit.
5. Dans une deuxième session, modifier une tâche avant que la première confirme son aperçu. La première garde son brouillon et la valeur publiée par la deuxième session. Vérifier la relecture et la nouvelle simulation avant confirmation.
6. Sur la copie du 0753, comparer la barre et la cellule au 30 décembre. Exporter depuis **Fichier**, ouvrir dans GanttProject, réenregistrer sur une copie et comparer le contenu métier. Vérifier zéro opération au réimport identique.

### Commandes de contrôle

```powershell
pnpm --dir agent/web exec vitest run src/components/gantt src/lib/gantt
pnpm --dir agent/web run build
npm.cmd --prefix client-qwen run ux:check
npm.cmd --prefix client-qwen test
git diff --check
```

Depuis le dossier agent, avec son Python de recette isolé, relancer les tests de calcul, d’application, de droits, d’échange et de retour.

```powershell
python -m pytest tests/gantt tests/test_gantt_simulation.py tests/test_gantt_apply.py tests/test_gantt_access.py tests/test_gantt_full_import.py tests/test_gantt_export_api.py tests/test_gantt_migration_retour.py
```

Si le relais ou Tauri change, jouer les tests de fichiers et de navigation Windows puis lancer cargo test --locked dans client-tauri. Préparer l’environnement selon le [guide de construction Windows](../../../../client-tauri/README.md). Exécuter aussi Playwright sur une interface reliée à une base de recette. Les gestes, le focus, les tailles et la persistance demandent une interface réelle. Les fichiers et dialogues Windows se vérifient dans le client lui-même.

### Revues de livraison

| Revue | Lots | Preuve attendue |
| --- | --- | --- |
| Diagramme visible et fiable | 0 à 2 | Les deux états sont visibles à 1280 × 720. La barre du 0753 et le tableau donnent la même date. |
| Édition dans le diagramme | 3 à 6 | Départ sans date, création, liens, déplacement et annulation au pointeur et au clavier. |
| Candidat de diffusion | 7 et 8 | Référence et charge mesurées, client Windows et portail authentifiés, aller-retour natif .gan, conflit et restauration. |

Chaque lot remis indique les fichiers touchés, le commit de recette, les commandes et résultats, les écarts ouverts et le lot suivant. Les captures contrôlent la composition. Les assertions et les révisions contrôlent l’effet métier.
