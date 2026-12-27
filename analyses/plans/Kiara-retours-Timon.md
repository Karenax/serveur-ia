# Faire évoluer le Bureau Kiara à partir de Timon

Étude du 26 décembre 2026 · [Timon, révision 0731dc4](https://github.com/ai-timon/timon/tree/0731dc40e2fcb5ba749f213671735b3f013ee86c) · Sources locales de Kiara. Lecture statique de modules ciblés et de la documentation. Les parcours proposés restent à éprouver sur Windows et le portail. Les gains sont des hypothèses mesurables.

**Décision proposée.** Commencer par ouvrir le CDC et le planning d'une même affaire côte à côte. Puis permettre à l'utilisateur de désigner les pièces que Kiara doit comparer. Le gain attendu tient à la continuité entre les outils déjà disponibles. Le [plan détaillé des huit priorités](Kiara-plan-developpement-Timon.md) traduit cette décision en lots vérifiables.

## Ce que la vérification de Kiara change

Le poste indique Kiara Windows 4.0.75. Comparaison ciblée du checkout de travail, à la révision Git 9b87ea2 avec modifications locales, et de [la préparation 4.0.75](../../installation-kiara/versions/4.0.75). Sur 31 chemins contrôlés, 24 fichiers sont identiques, cinq diffèrent et deux ne figurent pas sous la même forme source. Les écarts concernent project_autonomy.py, triage.py, chat.html, project-companion.js et workspace_jobs.py. Les deux chemins manquants sont client.py et project-reply.js. Ces comptages décrivent l'échantillon. La présence de code ne prouve ni son activation dans une affaire donnée ni son bon fonctionnement sur le poste.

| Domaine | Ce qui existe dans Kiara | Évolution justifiée |
|---|---|---|
| Bureau | [Fenêtres, dock, réduction, redimensionnement](../../agent/web/src/components/KiaraDesktop.tsx) et partage en deux. Les vues projet utilisent une clé commune. | **1** Identifier chaque fenêtre et restaurer les dispositions. |
| Assistant | [Cartes du chat](../../client-qwen/project-followup.js#L452) avec sources, impacts, refus, correction, report et recalcul. Le [service de propositions](../../agent/backend/app/services/project_autonomy_proposals.py#L364) contrôle la décision et sait revenir sur certaines opérations. | **2** Composer une demande à partir de sélections précises et ouvrir les cartes existantes depuis plusieurs vues. |
| Décisions et continuité | [Activité](../../agent/web/src/components/WorkspaceShell.tsx#L865) regroupe déjà actions, analyses et statistiques. Le [compagnon de projet](../../agent/backend/app/routers/project_autonomy.py#L494) agrège les sollicitations autorisées. Des traitements reprennent après interruption. | **4** Relier les états et les actions. **5** Explorer plusieurs hypothèses et ordonner les demandes. |
| Mémoire | Les [préférences globales](../../lanceur/workspace.py#L529) sont injectées selon le compte. Le [tri des mails](../../agent/app/services/mail_learning.py) exploite les décisions humaines. Dès deux refus du même type de scénario, [le suivi](../../agent/backend/app/services/project_autonomy_anticipation.py#L134) peut suggérer de le déprioriser. | **7** Soumettre les habitudes corroborées à validation. Le [prototype personnel](../../recherche/memoire-compagnon/README.md) reste expérimental, distinct du suivi des affaires. |
| Automatisations | [Audits quotidiens et hebdomadaires](../../agent/backend/app/services/project_autonomy_audits.py), plages de contact et [tendances sur quatre semaines comparables](../../agent/backend/app/services/project_autonomy_trends.py#L113). La préparation automatique de scénarios dépend d'une autorisation. | **3** Permettre à l'utilisateur de composer ses propres routines avec ces traitements. |
| Extensions | [Import URL et Drive, aperçu calendrier et OCR](../../agent/app/routers/source_library.py), [extensions de messagerie](../../agent/extensions) et outils MCP du [candidat OpenCode](../../recherche/opencode-local/README.md). | **6** Présenter les capacités et leurs droits dans un catalogue. **8** Enregistrer ensuite une procédure limitée aux actions prises en charge. |

Les services de suivi dépendent des groupes de traitements activés, des paramètres du projet et de ses autorisations. L'échantillon de configuration consulté active les traitements et inclut le groupe de connaissances. L'activation des connecteurs et l'état de chaque dossier restent à vérifier pendant la recette.

## 1. Partir d'une affaire réelle dans son déroulement

Exemple fictif. Un client avance la livraison du 22 au 15 avril dans un mail. Le cahier des charges indique encore le 22. Une réunion mentionne un accord sous réserve et le planning contient trois tâches dépendantes. Fred veut savoir ce qui est faisable avant de répondre.

| Organisation | Déroulement | Compromis |
|---|---|---|
| Conversation centrale | Décrire la question, joindre les pièces, lire une synthèse, ouvrir le Gantt pour vérifier. | Rapide pour une question courte. La personne doit retrouver les passages et les tâches pour contrôler le résultat. |
| Bureau entièrement personnalisable inspiré de Timon | Ouvrir mail, conversation, fichier et planning, arranger les panneaux, sauver la disposition. | Efficace pour un usage répété sur grand écran. Demande de savoir à l'avance quels outils réunir. |
| Bureau Kiara avec ouverture contextuelle | Depuis le mail, choisir « Vérifier la date ». Voir le passage source et la simulation ensemble. Ouvrir la réunion à la place du mail, revenir, préparer la réponse. | Demande des liens fiables entre objets. Le travail de composition est fait une fois pour chaque parcours fréquent. |

Je privilégie la troisième piste, avec enregistrement facultatif des dispositions. Le dossier garde les cinq rubriques du projet. Les personnes qui ne sollicitent jamais l'assistant bénéficient elles aussi de la comparaison et de la reprise.

## 2. Fenêtres et navigation

Dans [WorkspaceShell](../../agent/web/src/components/WorkspaceShell.tsx), les lignes 137–141 regroupent toutes les routes projet sous la clé « project ». Les lignes 761–768 refusent deux cibles identiques et les lignes 945–965 regroupent les vues par cette même clé. Le Bureau dispose déjà d'un dock, de fenêtres réductibles et du partage en deux. La difficulté vient de l'identité des fenêtres.

Timon représente la disposition par des groupes d'onglets et des divisions. Le glisser-déposer utilise le même calcul pour la prévisualisation et pour le placement. Si les largeurs minimales ne tiennent plus, un sélecteur remplace les divisions. Les dispositions nommées distinguent les paramètres durables du contenu temporaire. [Placement](https://github.com/ai-timon/timon/blob/main/app/src/lib/island-drop.ts) · [Affichage](https://github.com/ai-timon/timon/blob/main/app/src/components/islands/island-workspace.tsx#L632) · [Préréglages](https://github.com/ai-timon/timon/blob/main/app/src/lib/island-presets.ts)

### Organisation proposée

- **Bureau.** En haut, reprendre le dernier travail et voir les décisions attendues. Garder les applications et les favoris directement accessibles. Sur un compte neuf, commencer par les applications.
- **Projet.** Afficher en permanence le nom de l'affaire et la rubrique en cours. Un clic normal remplace la vue active. « Ouvrir à côté » crée une deuxième vue indépendante. Le dock regroupe les fenêtres par application et indique laquelle est active.
- **Comparaison.** Commencer avec deux panneaux et des onglets. Les modèles « Vérifier une échéance », « Préparer une réunion » et « Comparer deux versions » ouvrent respectivement sources/planning, ordre du jour/actions et document/document. Une commande permet d'échanger les côtés et de revenir à une seule vue.
- **Assistant.** La question suit la sélection. Afficher les pièces que l'assistant va utiliser et permettre d'en retirer. Geler cette sélection à l'envoi. Changer d'affaire pendant le calcul laisse la réponse attachée à son affaire d'origine.
- **Retour.** Restaurer sélection, filtre, position et focus après consultation d'une source. Demander quoi faire d'un brouillon avant de remplacer sa vue. En cas de retrait des droits, retirer la vue et ses aperçus.

| Écran de recette | Disposition à vérifier |
|---|---|
| 1280 × 720 | Un panneau si les deux minima ne tiennent pas. Onglets Source et Simulation, commande de validation visible au clavier. |
| 1920 × 1080 | Source à gauche, Gantt à droite, assistant accessible à la demande. |
| 2560 × 1440 | Même ordre, inspecteur épinglable si le diagramme reste lisible. |

Décider sur la largeur disponible après zoom, dock et réglages d'Apparence. Prévoir un raccourci de passage entre panneaux, une alternative au glissement et le retour du focus au déclencheur.

### Découpage technique

Séparer l'application qui fournit une vue, l'instance ouverte et la référence métier. Deux exemplaires du même document peuvent viser deux révisions. Une seule vue commence en édition. La seconde reçoit un aperçu en lecture seule. Détecter les conflits de version au moment d'enregistrer.

Conserver le [routeur actuel](../../agent/web/src/lib/workspaceNavigation.ts) pour les liens et les anciennes adresses. L'URL décrit la vue active. Le modèle de disposition conserve les types de vues et proportions. La session privée du compte conserve les références autorisées à rouvrir. Revalider chaque référence côté serveur. Un modèle réutilisé sur une autre affaire repart avec les objets de cette affaire.

Le [client de conversation](../../client-qwen/kiara-shell.html) et le Bureau React disposent chacun de leur navigation. Définir un contrat commun pour ouvrir une référence, signaler un brouillon, restaurer le focus et notifier une décision. Tester le passage entre les deux sur Windows et dans le portail avant d'envisager une mutualisation plus large du rendu.

## 3. Huit priorités issues de la comparaison

| Rang | Mécanisme de Timon | Premier résultat utile dans Kiara |
|---|---|---|
| 1 | [Dispositions nommées](https://github.com/ai-timon/timon/blob/main/app/src/components/workspace-layout-provider.tsx) | Retrouver deux vues indépendantes après fermeture. |
| 2 | [Annotations](https://docs.timon-ai.com/usage/browser-annotations) et [cartes](https://docs.timon-ai.com/usage/html-cards) | Vérifier une échéance à partir du mail, du CDC et d'une tâche sélectionnée. |
| 3 | [Routines et workflows](https://docs.timon-ai.com/usage/workflows) | Préparer la revue du vendredi à partir d'une consigne modifiable. |
| 4 | [Suivi des missions](https://docs.timon-ai.com/usage/missions) et [alertes](https://docs.timon-ai.com/usage/notifications) | Retrouver dans Activité le résultat et la décision attendue, même depuis le portail. |
| 5 | [Branches et file de messages](https://docs.timon-ai.com/usage/missions) | Explorer deux dates sans mélanger les réponses. Signaler le [contexte transmis](https://github.com/ai-timon/timon/blob/main/app/src/components/llm-handover-card.tsx) lors d'un changement de moteur. |
| 6 | [Connecteurs](https://docs.timon-ai.com/usage/connectors) | Comprendre quelles actions sont disponibles et comment les activer. |
| 7 | [Promotion des apprentissages](https://github.com/ai-timon/timon/blob/main/orchestrator/src/memory-promote.ts) et [suggestions périodiques](https://github.com/ai-timon/timon/blob/main/orchestrator/src/dreaming.ts) | Proposer une préférence métier en expliquant les corrections observées. |
| 8 | [Enregistrement de parcours](https://docs.timon-ai.com/usage/browser-recording) | Rejouer une consultation fournisseur supervisée. |

## 4. Une décision doit rester compréhensible hors du chat

Dans l'exemple du 15 avril, la fiche indique qui demande la date, la date contractuelle actuelle, le statut de la réserve, les tâches touchées et la date calculée par le moteur Gantt. Une demande du client reste une demande tant que la décision manque. La simulation peut conclure que le 15 est inaccessible.

Réutiliser [À traiter](../../agent/web/src/components/ActionDashboard.tsx), [l'inspecteur de sources](../../agent/web/src/components/SearchView.tsx) et [la revue du Gantt](../../agent/web/src/components/gantt/AssistantPlanReview.tsx). Cette dernière distingue déjà proposition à revoir, appliquée, refusée et périmée. Étendre cette convention aux engagements issus de réunions, aux modifications de documents et aux brouillons de mail.

Chaque proposition référence le compte, l'affaire, les versions lues, le résultat, les effets prévus et le service qui sait les appliquer. Le serveur vérifie à nouveau droits et versions lors de la décision. Une nouvelle révision invalide l'aperçu concerné. Valider un calendrier et envoyer un mail constituent deux décisions distinctes.

## 5. Exécution, reprise et coût

Timon distingue la mission du processus qui l'exécute. Son [moteur de workflows](https://github.com/ai-timon/timon/blob/main/orchestrator/src/workflows/engine.ts#L608) réexamine les étapes après un redémarrage. Certains appels interrompus passent en erreur. Son [ordonnanceur](https://github.com/ai-timon/timon/blob/main/orchestrator/src/dispatcher.ts#L94) borne le parallélisme et les échecs de lancement.

Pour Kiara, créer une référence stable reliant le fil, les traitements existants, les sources et la décision. Conserver les états métier dans leurs services respectifs. Le serveur suit la progression même quand le Bureau est fermé. Une opération nécessitant un poste éteint indique « En attente du poste ».

1. Une transcription devient disponible. Dédupliquer par compte, réunion, révision et routine.
2. Extraire les engagements candidats avec leurs citations. Laisser vides les dates ou responsables inconnus.
3. Rapprocher des tâches existantes, puis faire calculer les effets par le Gantt. Signaler les rapprochements ambigus.
4. Présenter les lignes à accepter, modifier ou écarter. Recalculer les dépendances après toute sélection partielle.
5. Appliquer avec une clé de commande durable. Si l'accusé se perd, consulter le résultat enregistré avant une relance. Si l'effet externe reste incertain, demander une vérification.

Donner la priorité aux conversations interactives sur Basalt. Commencer par une seule analyse de fond simultanée et mesurer son effet sur le délai de première réponse. Réserver l'inférence aux ambiguïtés et à la rédaction. Utiliser les services existants pour dates, droits, calculs et transactions.

## 6. Choix d'intégration

Les [droits OpenCode](https://docs.timon-ai.com/usage/opencode) et [Hermes](https://docs.timon-ai.com/usage/hermes) diffèrent. Timon ne présente pas de carte d'autorisation pour OpenCode. Le [candidat local](../../recherche/opencode-local/README.md) possède son propre relais et des reçus. Déclarer ce que chaque moteur sait réellement faire, y compris interruption, reprise, accord et changement de consigne. Si une consigne immédiate est impossible, proposer le prochain tour.

La [documentation Windows](https://docs.timon-ai.com/usage/mission-isolation) et les [conditions multi-comptes](https://github.com/ai-timon/timon#free-or-pro) rendent une substitution du serveur peu intéressante. Pour les extensions, commencer par un catalogue interne de vues et d'actions typées, avec leurs droits et leurs tailles minimales. Différer la place de marché, les panneaux librement programmables et l'éditeur de graphes jusqu'à l'existence de plusieurs usages récurrents.

## 7. Décision de lancement

Le premier essai porte sur deux vues du même dossier et la conservation des brouillons. Le second ajoute les pièces sélectionnées. Mesurer sur le scénario du 15 avril le temps pour vérifier la date, les changements de vue et les recopies. Une erreur de projet, une perte de saisie ou une modification appliquée deux fois bloque la promotion. Les étapes suivantes et les conditions de retour sont détaillées dans le [plan de développement](Kiara-plan-developpement-Timon.md).
