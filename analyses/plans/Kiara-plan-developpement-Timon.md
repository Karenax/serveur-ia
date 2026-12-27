# Kiara · Plan de développement en huit priorités

26 décembre 2026 · Proposition fondée sur le [rapport comparatif Kiara et Timon](Kiara-retours-Timon.md) et le lot 4.0.75. Les intitulés de commandes sont provisoires. Les lots décrivent le développement à réaliser.

## Trajectoire

| Priorité | Première livraison utilisable | Dépendance utile | Complexité estimée |
|---|---|---|---|
| 1 · Bureau | Deux vues du même projet et une disposition enregistrée | Gestionnaire de fenêtres actuel | Élevée |
| 2 · Sélection | Comparaison sourcée de trois éléments | Instances de la priorité 1 pour l'ouverture à côté | Moyenne à élevée |
| 3 · Routines | Revue hebdomadaire en langage naturel | Références de la priorité 2 et services d'audit | Élevée |
| 4 · Activité | Historique commun et reprise sur un autre appareil | Identifiant d'exécution de la priorité 3 | Moyenne à élevée |
| 5 · Conversations | Deux hypothèses indépendantes et une file par fil | Références de la priorité 2, suivi de la priorité 4 | Élevée |
| 6 · Compétences | Catalogue des connecteurs et actions disponibles | Liste d'actions de la priorité 3 | Moyenne |
| 7 · Habitudes | Suggestion de préférence validée et révocable | Mémoire existante et décisions de la priorité 4 | Moyenne à élevée |
| 8 · Démonstration | Recherche d'une référence fournisseur | Routines, suivi et catalogue des priorités 3, 4 et 6 | Élevée |

L'ordre reflète la valeur attendue et les dépendances. Les charges sont relatives. Le premier lot permettra de mesurer le coût réel de la coexistence des vues avant de chiffrer le reste. Chaque priorité se termine par un parcours utilisable et une décision de poursuite.

## Règles de réalisation communes

- Le service propriétaire garde les données, les droits et la validation finale. Le Bureau transporte des références et affiche les résultats. Le modèle propose une intention. Le Gantt calcule, le service Projets contrôle, le service de mémoire enregistre.
- Réutiliser les identifiants de compte, projet, objet, version et commande. Identifier le compte depuis la session authentifiée. Recontrôler les droits lors de la lecture, de la reprise et de l'application. Un lien ou un identifiant mémorisé ne donne aucun droit.
- Préférer une évolution additive et versionnée. Lire les anciennes données sans migration forcée à l'ouverture. Prévoir avant écriture la reprise après interruption, les doublons, deux appareils concurrents et le retour à l'édition précédente.
- Réutiliser le [Bureau partagé](../../agent/web/src/components/WorkspaceShell.tsx), les styles d'Apparence et le [client de conversation](../../client-qwen/chat.html). Respecter les différences entre le poste Windows et le portail. Une action locale doit indiquer quand le poste est requis.
- Conserver Hermes comme parcours de référence pour le lot étudié. Vérifier séparément le [candidat OpenCode](../../recherche/opencode-local/README.md). Utiliser [l'ordonnanceur existant](../../lanceur/scheduler.py) pour les tâches de fond, mesurer l'effet sur les conversations et préserver le service EG2 sur la Quadro P2200.

## 1. Bureau multi-instance et dispositions enregistrables

**Objectif.** Lire deux révisions d'un CDC, ouvrir le planning dans la seconde fenêtre puis revenir à la comparaison sans perdre le passage sélectionné.

**Socle.** [WorkspaceShell](../../agent/web/src/components/WorkspaceShell.tsx#L137), [KiaraDesktop](../../agent/web/src/components/KiaraDesktop.tsx#L233), [navigation](../../agent/web/src/lib/workspaceNavigation.ts). Le regroupement projet, le choix du couple de fenêtres et la géométrie utilisent aujourd'hui la même identité d'application.

1. **1A · Distinguer les fenêtres.** Cartographier les usages de desktopWindowId, visited, desktopWindows, desktopGeometry et desktopSplit. Garder la clé d'application pour le dock. Créer une identité par ouverture explicite et conserver la route métier dans l'instance. Un clic ordinaire réactive la fenêtre courante. « Ouvrir à côté » crée une seconde instance.
2. **1B · Isoler l'état.** Donner à chaque fenêtre son filtre, sa sélection, son défilement, son focus et sa protection des modifications. Auditer les identifiants DOM partagés, les raccourcis et les abonnements réseau. Commencer par une seconde vue en lecture seule du même objet. Au changement de version, prévenir l'autre vue.
3. **1C · Enregistrer.** Séparer modèle de disposition et session personnelle. Le modèle contient les types de vues et proportions. La session mémorise les références et positions par compte et appareil. Ajouter enregistrer, renommer, restaurer et supprimer. Rejeter une disposition illisible et proposer la disposition standard. Garder l'URL de la vue active compatible avec les anciens liens.
4. **1D · Adapter l'espace.** Réutiliser le sélecteur côte à côte. Si les minima des vues ne tiennent plus, passer en onglets. Prévoir échange des côtés, navigation clavier et retour à une vue. Évaluer un troisième panneau seulement après mesure du premier parcours.

**Recette.** Étendre [WorkspaceShell.test.tsx](../../agent/web/src/components/WorkspaceShell.test.tsx). Ouvrir deux projets homonymes, réduire une fenêtre, changer l'autre, restaurer et recharger. Vérifier brouillon, focus et retour navigateur. Retirer un droit puis rouvrir la disposition. Aucun titre ou extrait du projet retiré ne doit réapparaître. Les anciennes préférences du dock doivent rester lisibles.

**Repli.** Revenir à une fenêtre par application après sauvegarde des brouillons. Ignorer les dispositions versionnées récentes en conservant les préférences antérieures.

## 2. Sélection universelle et panier de contexte

**Objectif.** Depuis un mail demandant une livraison le 15 avril, joindre le passage du CDC indiquant le 22 et une tâche. Obtenir une réponse qui distingue demande, engagement confirmé et conséquence calculée.

**Socle.** [Inspection des sources](../../agent/web/src/components/SearchView.tsx), [contexte des notes](../../agent/web/src/components/NotesWorkspace.tsx), [construction du contexte](../../lanceur/workspace.py#L529), [cartes de décision](../../client-qwen/project-followup.js#L452) et [revue du planning](../../agent/web/src/components/gantt/AssistantPlanReview.tsx).

1. **2A · Référencer une sélection.** Définir un format partagé comprenant type, projet, identifiant, révision et emplacement pertinent, par exemple page, passage ou tâche. Réutiliser le système de citations. Produire d'abord ces références depuis Documents, Mails et Planning. Étendre ensuite aux notes et réunions.
2. **2B · Composer.** Ajouter « Demander à Kiara » et « Ajouter à la demande » au menu et au clavier. Montrer les pièces dans le composeur avec aperçu, retrait, dédoublonnage et indication de la portée. Démarrer dans une seule affaire. Au changement de projet, restaurer son propre brouillon. Respecter le mode éphémère.
3. **2C · Envoyer.** Figer les références à l'envoi. Le serveur recharge les passages autorisés et contrôle la révision. Si une pièce manque ou dépasse le budget de contexte, présenter les choix avant de continuer. Utiliser EG2 pour les passages complémentaires et conserver les références explicitement choisies.
4. **2D · Vérifier et agir.** Ouvrir chaque citation à l'emplacement visé. Réutiliser le moteur de simulation et les cartes de proposition pour les modifications. Recalculer après évolution de la source. Une décision sur le planning reste indépendante de l'envoi d'un mail.

**Recette.** Étendre [SearchView.test.tsx](../../agent/web/src/components/SearchView.test.tsx), [droits du contexte](../../agent/tests/test_assistant_context_rights.py) et [preuves du Gantt](../../agent/tests/test_gantt_assistant_evidence.py). Tester deux révisions, source supprimée, accès révoqué en cours de réponse, double sélection et changement de projet en cours de calcul. Comparer les trois citations aux pièces d'origine.

**Repli.** Désactiver l'ajout de nouvelles sélections. Préserver le texte des brouillons et les citations historiques soumises aux contrôles de droits.

## 3. Automatisations en langage naturel

**Objectif.** « Chaque vendredi à 16 h, prépare la liste des retards et des engagements fournisseurs à vérifier sur mes projets actifs. » Présenter un aperçu que l'utilisateur peut corriger avant activation.

**Socle.** [Audits](../../agent/backend/app/services/project_autonomy_audits.py), [suivi autonome](../../agent/backend/app/services/project_autonomy.py), [anticipation](../../agent/backend/app/services/project_autonomy_anticipation.py), [rappels et commandes](../../lanceur/assistant_commands.py) et [ordonnanceur](../../lanceur/scheduler.py). Vérifier que les observations disponibles suffisent pour chaque engagement annoncé.

1. **3A · Fixer les actions disponibles.** Décrire trois actions existantes avec leurs entrées, droits, résultats et conditions de reprise. Lire les écarts de planning, rechercher les justificatifs et préparer une synthèse. Réutiliser ce descriptif en priorité 6. Interdire l'exécution de commandes libres issues du texte.
2. **3B · Transformer la demande.** Extraire fréquence, fuseau, périmètre, critères, livrable et destinataire interne. Demander une précision pour une ambiguïté qui change le résultat. Afficher les prochaines dates et un exemple de sortie. Proposer un essai en lecture seule et une activation explicite.
3. **3C · Planifier.** Réutiliser le calcul des échéances et les déclencheurs métier. Ajouter une définition versionnée par compte et une trace par occurrence. Dédupliquer par routine, révision et échéance. Réserver l'exécution à un seul traitement avec expiration et reprise. Après arrêt prolongé, regrouper les occurrences manquées dans une revue récente.
4. **3D · Exploiter.** Permettre pause, édition, duplication désactivée, exécution immédiate et arrêt des occurrences futures. Si une affaire est inaccessible, signaler un résultat partiel sans révéler ses données. Conserver les décisions métier dans leurs services. Étendre ensuite au déclenchement suivant une transcription ou une nouvelle révision.

**Recette.** Étendre [calendrier](../../agent/tests/test_project_autonomy_calendar.py), [suivi](../../agent/tests/test_project_autonomy.py) et [commandes](../../lanceur/test_assistant_commands.py). Simuler changement d'heure, redémarrage, deux traitements concurrents, révocation, modèle indisponible et absence de retard. Attendre une seule synthèse par occurrence, les sources et un état explicite pour chaque échec.

**Repli.** Suspendre les nouvelles routines et conserver leurs définitions et résultats. Les audits et rappels existants suivent leur calendrier propre.

## 4. Unifier le suivi des travaux dans Activité

**Objectif.** Lancer une analyse sur Windows, fermer le client, retrouver le résultat dans le portail et y examiner la décision attendue.

**Socle.** [Activité](../../agent/web/src/components/WorkspaceShell.tsx#L865), [actions prioritaires](../../agent/web/src/components/ActionDashboard.tsx), [sollicitations](../../agent/backend/app/routers/project_autonomy.py#L494), [notifications](../../lanceur/notifications.py), [traitements mail](../../agent/app/services/mail_enrichment.py) et [suivi des jalons](../../agent/backend/app/services/milestone_scan.py).

1. **4A · Inventorier les états.** Pour chaque service, relever identifiant durable, propriétaire, progression réellement mesurée, résultat, commandes autorisées et politique de reprise. Commencer par routines, mails et décisions du projet. Ajouter documents, audio et CDC après validation.
2. **4B · Agréger à la lecture.** Rattacher les étapes au travail d'origine. Exposer intitulé, affaire, état, date, lien profond et action disponible. Traduire les états en attente, en cours, décision requise, poste requis, terminé, interrompu ou échec. Conserver le motif technique dans le diagnostic. Signaler une source de suivi temporairement indisponible.
3. **4C · Raccorder le Bureau.** Réutiliser À traiter pour les décisions, Analyses pour les traitements et Statistiques pour les mesures. Afficher sur le Bureau les décisions urgentes et le dernier travail. Ouvrir la même proposition depuis le chat, le projet et Activité. Distinguer une alerte lue d'une décision résolue.
4. **4D · Reprendre.** Transmettre la commande au service propriétaire avec son identifiant et sa révision. Si l'accusé manque, relire l'état avant de proposer une nouvelle tentative. Afficher « En attente du poste » pour une dépendance locale. Utiliser les notifications existantes pour actualiser les autres vues.

**Recette.** Étendre [tests du compagnon](../../client-qwen/test_project_companion_ui.cjs) et [tests du suivi](../../agent/tests/test_project_autonomy.py). Décider simultanément sur deux appareils, couper la connexion après écriture, restaurer le service et vérifier une seule modification. Mesurer le délai de convergence entre Activité, le chat et le projet. Un utilisateur sans projet conserve ses traitements personnels.

**Repli.** Retirer l'agrégation et rouvrir les listes propres à chaque service. Chaque travail conserve son identifiant et son état d'origine.

## 5. Conversations ramifiées et demandes simultanées

**Objectif.** À partir du même échange, comparer une livraison au 15 avril et une autre au 22, puis demander une synthèse après la dernière réponse.

**Socle.** [Historique et interruptions](../../client-qwen/chat.html), [conversations](../../client-qwen/conversation.js), [contexte](../../lanceur/workspace.py), [ordonnancement](../../lanceur/scheduler.py) et [relais candidat](../../recherche/opencode-local/README.md).

1. **5A · Créer une branche.** Choisir un message, conserver l'origine et le point de départ, générer un nouveau fil et son propre brouillon. Réutiliser les pièces par référence autorisée. Signaler si une partie de l'historique est résumée. Définir les effets de la suppression du parent et de l'oubli d'une donnée. Une branche ne reprend aucun accord ni commande en attente.
2. **5B · Mettre en file.** Permettre l'ajout, l'édition et le retrait d'une demande différée. Sérialiser les messages d'un même fil. Laisser l'ordonnanceur répartir les fils indépendants selon la capacité réelle. Distinguer demande placée en file, envoyée et terminée. Interrompre les demandes dépendantes après un échec.
3. **5C · Distinguer les moteurs.** Tester la prise en compte d'une consigne pendant un tour pour chaque moteur. Montrer la commande immédiate uniquement si le relais peut confirmer la prise en compte. Sinon proposer le tour suivant. Lors d'une bascule, préciser quels éléments du contexte sont transmis.
4. **5D · Restaurer.** Dédupliquer les envois après reconnexion et empêcher deux clients de lancer le même tour. Présenter les branches côte à côte avec la priorité 1. Garder les échanges éphémères temporaires.

**Recette.** Étendre [interface des conversations](../../client-qwen/test_conversation_ui.cjs), [Hermes](../../lanceur/test_hermes_conversations.py) et [OpenCode en recette](../../client-qwen/test_opencode_desktop.py). Tester fil ancien, branche longue, retrait de pièce, suppression, double envoi et changement de moteur. Vérifier que les hypothèses, réponses et commandes restent affectées au bon fil.

**Repli.** Suspendre les départs automatiques. Présenter les branches comme fils ordinaires et conserver les demandes non envoyées sous forme de brouillons privés.

## 6. Gestionnaire de compétences et de connecteurs

**Objectif.** Comprendre ce que Kiara sait faire sur le poste et le portail, configurer un connecteur et vérifier son fonctionnement.

**Socle.** [Bibliothèque de sources](../../agent/app/routers/source_library.py), [client des connecteurs](../../agent/web/src/lib/fusionSources.ts), [extensions existantes](../../agent/extensions) et liste des actions de la priorité 3.

1. **6A · Recenser.** Distinguer capacité métier, connexion à un fournisseur et outil d'exécution. Pour chaque entrée, relever service propriétaire, plateformes, droits, configuration, entrées, effets, possibilité de simulation et disponibilité pour les routines.
2. **6B · Exposer.** Commencer par import URL, Drive, aperçu calendrier, OCR et Thunderbird. Calculer l'état depuis le service et le compte. Distinguer disponible, à configurer, indisponible sur cet appareil et désactivé. Lier les réglages existants et proposer un diagnostic limité à la lecture.
3. **6C · Partager.** Alimenter le composeur et l'éditeur de routines avec les mêmes capacités. Filtrer selon les droits et contrôler de nouveau à l'appel. Montrer les routines affectées avant désactivation. Conserver les secrets dans les mécanismes du connecteur.
4. **6D · Étendre.** Ajouter une capacité interne en suivant le contrat puis mesurer les adaptations requises. N'étudier le chargement de modules tiers qu'après cette démonstration. Maintenir les outils du candidat OpenCode dans son périmètre de recette.

**Recette.** Étendre [tests de bibliothèque](../../agent/tests/test_source_library.py) et [tests Thunderbird](../../agent/extensions/thunderbird-agent/core.test.cjs). Tester compte sans connexion, autorisation expirée, retrait avant exécution et indisponibilité du poste. Vérifier que l'aperçu calendrier ne crée aucun événement.

**Repli.** Garder les points d'entrée et réglages historiques. Suspendre les routines dépendantes d'une action retirée, avec un motif visible.

## 7. Généraliser l'apprentissage des habitudes

**Objectif.** Après des corrections indépendantes de comptes rendus, proposer de présenter les décisions en premier. L'utilisateur choisit la portée et peut revenir sur son choix.

**Socle.** [Mémoire par compte](../../lanceur/memory_service.py), [préférences globales](../../lanceur/workspace.py#L529), [apprentissage du tri](../../agent/app/services/mail_learning.py), [refus de scénarios](../../agent/backend/app/services/project_autonomy_anticipation.py#L134) et [atelier Compagnon](../../recherche/memoire-compagnon/README.md).

1. **7A · Évaluer dans l'atelier.** Construire un corpus fictif de corrections, contre-exemples, répétitions accidentelles et changements d'avis. Reprendre le mécanisme de preuve du prototype. Limiter le premier essai à l'ordre des rubriques d'un compte rendu.
2. **7B · Identifier les répétitions.** Compter des décisions humaines sur des documents distincts. Exclure les réessais, copies, suggestions du modèle et échanges éphémères. Tester trois confirmations cohérentes comme hypothèse initiale. Conserver le seuil spécialisé des scénarios. Vérifier les contradictions avant toute suggestion.
3. **7C · Demander une décision.** Montrer les exemples accessibles et proposer projet courant, préférence personnelle pour tous les projets, plus tard ou ignorer. Réutiliser le formulaire et les commandes de mémoire. Exiger une sélection explicite de la portée générale. Une suggestion en attente n'influence pas les réponses.
4. **7D · Corriger et oublier.** Répercuter modification, refus et oubli dans les suggestions, caches et références dérivées. Vérifier que les exemples d'un projet restent privés même si la règle générale est acceptée. Donner priorité à la consigne du moment et aux instructions de l'affaire.

**Recette.** Étendre [commandes mémoire](../../lanceur/test_assistant_commands.py), [tri des mails](../../agent/tests/test_mail_learning.py) et [signaux expérimentaux](../../recherche/memoire-compagnon/test_signaux.py). Mesurer suggestions pertinentes, refus, répétitions après refus et omissions. Exiger zéro règle ajoutée sans accord et zéro rappel d'un exemple supprimé.

**Repli.** Arrêter la détection et retirer les suggestions en attente. Les préférences explicitement validées restent modifiables dans Mémoire et rappels.

## 8. Apprentissage par démonstration

**Objectif.** Montrer comment consulter une référence sur un portail fournisseur de démonstration, puis rejouer la recherche avec une autre référence et contrôler le résultat.

**Socle.** [Extensions navigateur](../../agent/extensions), [connecteurs de sources](../../agent/app/services/source_connectors.py), catalogue de la priorité 6, exécution de la priorité 3 et reprise de la priorité 4. L'enregistrement générique des gestes reste à construire.

1. **8A · Délimiter le premier parcours.** Utiliser un site fictif et une session de test. Sélectionner le domaine et démarrer explicitement la capture. Afficher l'état et un arrêt accessible. Suspendre pendant l'authentification. Exclure mots de passe, cookies, jetons et données de paiement dès la capture.
2. **8B · Décrire les actions.** Enregistrer les opérations autorisées avec leur cible sémantique et le résultat attendu. Identifier référence variable, prix, unité, devise et disponibilité. Permettre la relecture, la correction et la suppression d'une étape. Versionner la procédure validée.
3. **8C · Rejouer sous contrôle.** Lancer à la demande sur le poste compatible. Vérifier le domaine, la référence retournée et les champs attendus. Suspendre si la cible est ambiguë, le formulaire change ou la connexion expire. Demander une reprise explicite après correction.
4. **8D · Restituer.** Afficher la provenance, la date de consultation et les champs extraits. Proposer séparément le rattachement au projet via l'import existant. Dédupliquer la pièce à la reprise. Reporter achats, envois et modifications externes à une qualification dédiée.

**Recette.** LUNA exécute le parcours sur le site fictif avec libellé déplacé, deux résultats identiques, devise différente, session expirée et poste déconnecté. Contrôler les étapes enregistrées avec des secrets factices. Exiger une suspension sur résultat ambigu et aucune action externe imprévue.

**Repli.** Désactiver l'enregistreur et les déclenchements associés. Garder les procédures validées inactives et permettre la consultation des pièces déjà importées.

## Recette et passage d'une priorité à la suivante

| Étape | Contrôle | Décision |
|---|---|---|
| Avant développement | Rejouer le parcours actuel sur données fictives. Relever durée, changements de vue, saisies répétées et erreurs. | Confirmer l'écart et choisir le plus petit changement utile. |
| Développement | Codex décrit les comportements et fichiers autorisés. OpenCode réalise les modifications et les tests. Codex revoit le diff, les migrations et les résultats. | Poursuivre si les anciens parcours fonctionnent et si le nouveau scénario aboutit. |
| Recette d'interface | LUNA vérifie Windows et portail à 1280 × 720, 1920 × 1080 et 2560 × 1440. Contrôler clavier, focus, zoom, chargement, erreur, état vide, brouillon et retour. Exécuter npm --prefix client-qwen run ux:check pour les sources UI touchées. | Comparer au parcours de référence. Corriger toute confusion d'affaire, perte de données ou commande inaccessible. |
| Reprise et cloisonnement | Deux comptes avec projets différents dont des noms similaires, un compte vide. Tester catalogue, accès direct, recherche, réponses IA, changement de compte, révocation, redémarrage et deux appareils. | Bloquer toute fuite, validation périmée ou double écriture. Vérifier les anciennes données. |
| Avant promotion demandée | Qualifier les artefacts exacts, leurs empreintes et le retour. Parcourir les cinq rubriques, seize anciennes adresses, Plus de Planning et le cadran d'Apparence. Refaire les contrôles après bascule sur Windows installé et portail authentifié. | Suivre la [procédure du projet](../../audits/2026-11-15-fusion-kiara/BASCULE.md). Conserver un seul retour exploitable. |

Le Bureau Pilote et la production évoluent sur demande explicite. Pour toute bascule de moteur, appliquer la [recette du moniteur](../../RECONSTRUIRE-FRED.md), vérifier le chemin et la version du runtime, le client distant, le rattachement de la conversation et la réponse réelle. Résumer les essais et les limites dans le bilan du lot. Utiliser D:/temp pour les validations temporaires.

**Premier jalon de décision.** Démontrer 1A et 1B sur Documents et Planning avec un brouillon ouvert. Vérifier que le changement de sélection dans une fenêtre préserve l'autre avant d'ajouter la persistance 1C. Si les deux vues partagent encore un état, corriger son propriétaire avant de généraliser aux autres applications.
