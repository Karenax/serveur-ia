# Plan d’intégration du bureau Kiara et des applications métier

1er décembre 2026 · Référence fonctionnelle Kiara 4.0.33 · Client Windows et portail privé

**Suivi du 4 décembre.** Le bureau a été publié dans le client Windows 4.0.38.
La recette du paquet exact couvre les fenêtres indépendantes, le focus, la
reprise et l’ouverture de Conversations dans une fenêtre native. Le bureau web
a été vérifié séparément dans Chrome. Les lots ci-dessous décrivent le plan
initial. [Publication Windows](../audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4038)

Le bureau devient l’entrée commune de Kiara. Il donne accès à une instance de chaque application. Chaque application possède une barre supérieure pour ses rubriques et, lorsque son contenu dépend d’un périmètre, un sélecteur pour le changer dans la même fenêtre. **Projet** applique le principe d’XPilot. Le graphique des jalons est sa page d’ouverture et les éléments liés s’affichent à la sélection d’un jalon.

Le modèle d’application unique et le sélecteur interne sont validés. Le regroupement des fonctions secondaires, la reprise des sélections et l’ordre des lots ci-dessous sont des choix d’intégration proposés. La base de recette est la version documentée au 1er décembre. Le comportement réel des parcours est relevé en début de chantier. [Contexte Kiara](../CONTEXTE-PROJET.md) · [Architecture](../ARCHITECTURE-ACTUELLE.md)

## 1. Bureau et règles communes

- **Bureau.** Afficher un fond d’écran et les raccourcis Projet, Conversations, Notes, Mails, Réunions, Recherche, Activité et Réglages, selon les capacités disponibles. Les favoris et les accès récents pointent vers une application avec un contexte. Ouvrir un favori projet active ainsi l’app Projet sur le bon dossier.
- **Fenêtres.** Lancer une app déjà ouverte la remet au premier plan. La barre du bas affiche Bureau et les apps ouvertes. Réduire ramène au bureau et conserve l’état. Agrandir laisse l’espace nécessaire au Gantt, aux tables et à la relecture. Le premier lot utilise des fenêtres internes avec une seule vue au premier plan. La juxtaposition et le redimensionnement libre font l’objet d’un lot ultérieur, à partir de parcours vérifiés.
- **En-tête.** Garder le nom de l’app, son contexte et ses rubriques au même endroit. Afficher l’intitulé et le code du projet dans les vues concernées. L’entrée **Bureau** et les actions de fenêtre restent utilisables au clavier. Au retour, le focus reprend sur le raccourci ou le dernier contrôle pertinent.
- **Changement de contexte.** Garder la rubrique active lorsqu’elle existe dans le nouveau contexte. Recharger ses données, réinitialiser la sélection d’objet au niveau du contexte cible, puis restaurer sa dernière sélection si elle est encore valide. Une absence de données affiche un état vide explicite. Une perte de droit écarte le contenu précédemment affiché et propose un autre contexte autorisé.
- **Contexte par app.** Un changement manuel dans Projet ne change pas la réunion, le carnet ou le fil déjà affiché ailleurs. Un lien explicite transmet le projet et l’objet demandé. Les brouillons et opérations en cours conservent leur contexte d’origine.
- **Fermeture et interruption.** Réduire conserve une saisie. Fermer ou changer de contexte utilise les protections existantes. En présence d’une modification non enregistrée, proposer les choix permis par l’écran, dont rester sur place et enregistrer. Distinguer une tâche serveur qui continue, un enregistrement à reprendre et une opération locale nécessitant de garder l’écran actif.
- **Apparence.** Dans Réglages → Apparence, proposer des fonds intégrés puis un import local dans un lot distinct. Utiliser des fenêtres opaques, une palette claire et sombre et un fond de secours. Les préférences décoratives sont propres au profil Windows ou au navigateur. Le réglage du fond se recharge à l’ouverture du bureau, selon la politique de stockage de la plateforme.

### Comportement des accès

| Action | Résultat |
| --- | --- |
| Ouvrir le bureau après connexion | Afficher les apps disponibles, les travaux à reprendre et l’état de connexion utile. |
| Ouvrir Projet depuis son icône | Afficher Vue d’ensemble et le dernier projet autorisé connu. Au premier usage, proposer le portefeuille ou une sélection explicite. |
| Choisir un projet depuis le portefeuille, la recherche ou un favori | Activer Projet et ouvrir le dossier désigné. Utiliser Vue d’ensemble si la destination ne spécifie aucune rubrique. |
| Ouvrir un lien reçu vers une rubrique ou un objet | Après la vérification d’accès, ouvrir l’app, le dossier et la cible du lien. L’adresse explicite prime sur les préférences précédentes. |
| Revenir au bureau puis réactiver une app réduite | Reprendre le contexte, la rubrique, le focus et la position utile si disponibles. |
| Appuyer sur Précédent ou Suivant | Rejouer les changements de destination métier dans le navigateur, avec les protections de navigation. Un changement de taille de fenêtre reste une préférence d’interface. |

## 2. Application Projet

### Vue d’ensemble

Placer le graphique des jalons sous l’en-tête du projet. Les nœuds suivent l’ordre métier des étapes et indiquent leur état en texte. Afficher le jalon courant par défaut, puis conserver le dernier jalon consulté par projet pendant la session. Si aucun jalon courant n’est défini, proposer le premier jalon ouvert, puis le premier jalon disponible. Le contexte **Tout le projet** permet de consulter les agrégats et **Sans jalon** les éléments non rattachés.

La fiche latérale présente les dates contractuelle, prévisionnelle et réelle séparément, l’état de validation, l’écart pertinent, les tâches, les livrables et leurs contrôles disponibles. Afficher la cause d’un blocage lorsqu’elle est renseignée. Les actions **Modifier le jalon** et **Créer une tâche** utilisent les formulaires et les droits en place. Chaque lien vers une tâche, un document ou une revue ouvre la cible dans le contexte correct. L’utilisateur retrouve le jalon à son retour.

Au chargement du projet, redonner la priorité à l’identité, au graphique et au jalon courant. Charger ensuite par branche les listes et les alertes, avec pagination, erreur et relance localisées. Garder les options de recherche, les couches tâches et livrables et le filtre des jalons passés accessibles près du graphique. Dans une fenêtre étroite, placer le détail sous le graphique. Un projet sans jalon offre les actions que son rôle permet déjà. [Cockpit](../agent/web/src/components/ProjectCockpit.tsx) · [Implémentation relationnelle XPilot](../agent/docs/33_XPILOT_COCKPIT_REVIEWS.md#cockpit-relationnel-qualifié-dans-le-worktree)

### Barre supérieure

| Rubrique | Contenu et parcours |
| --- | --- |
| Vue d’ensemble | Graphique des jalons, prochaine étape, points à traiter et fiche de l’étape sélectionnée. |
| Planning | Gantt, jalons, tâches, historique, modèles, référence et écarts. Conserver les imports, exports et simulations dans leur périmètre existant. |
| CDC et BE | Sources client, analyses, exigences, contrôles et transfert au bureau d’études selon les fonctions disponibles. |
| Atelier | Vues atelier disponibles et liens vers les étapes de fabrication. |
| Documents | Livrables, contrôles, versions, préparation documentaire, notes du projet, liens de dossiers et informations documentaires. |
| Réunions et revues | Réunions du projet, comptes rendus et revues. Les objets communs renvoient vers Réunions avec le projet et l’élément concernés. |
| Fiche et équipe | Identité, client, équipe, informations de référence et actions de cycle de vie déjà autorisées. Le portefeuille reste accessible via le sélecteur. |

Le sélecteur recherche par code, intitulé ou client et respecte les droits du portefeuille. Prévoir un accès aux favoris, aux projets actifs et archivés visibles, et à la création pour les profils habilités. Préserver la destination lorsque l’utilisateur suit une citation ou un lien existant. Les notes et l’assistant doivent pouvoir travailler côte à côte comme aujourd’hui. [Rubriques et routes](../agent/web/src/lib/workspaceNavigation.ts) · [Fiche projet](../agent/web/src/App.tsx) · [Portefeuille et navigation](../agent/web/src/components/WorkspaceShell.tsx)

### Correspondance avec l’inventaire XPilot

L’inventaire d’octobre recense 19 entrées historiques. Le lot de cadrage associe chaque entrée à une destination, avec une preuve dans les sources actuelles et un parcours de recette. Les libellés historiques décrivent des besoins et peuvent regrouper des fonctions de maturité différente. [Audit historique XPilot](../agent/docs/27_XPILOT_PROJECT_AUDIT.md) · [Plan historique L0 à L9](../agent/docs/28_XPILOT_PROJECT_PLAN.md)

| Entrées XPilot | Destination proposée | Vérification à inscrire au lot de cadrage |
| --- | --- | --- |
| Pilotage, Synthèse | Projet → Vue d’ensemble | Retrouver jalons, relations, compteurs, alertes et accès à la fiche. |
| Jalons, Tâches, Écarts | Projet → Planning | Contrôler dates, décisions de workflow, rattachements, historique et référence. |
| Documents, Livrables, Notes | Projet → Documents, avec accès transversal dans Notes | Retrouver les mêmes objets, preuves, versions, pièces jointes et droits. |
| CDC et BE | Projet → CDC et BE | Inventorier les étapes disponibles de l’analyse au transfert. |
| Revues | Projet → Réunions et revues | Distinguer les types opérationnels des types seulement prévus dans le catalogue historique. |
| BOM / Nomenclature, Tubes | Projet → Atelier, selon fonctions qualifiées et familles concernées | Relever la disponibilité de la nomenclature et le périmètre conditionnel Tubes pour la famille T&P. |
| Discussion | Conversations ou assistant contextuel de Projet | Vérifier les distinctions entre fil privé, échange de projet et publication. |
| Pointage, Achats, Ventes | Heures et charges dans Planning. Suivi technique dans Atelier ou Documents si disponible. | Appliquer le périmètre financier documenté dans l’audit et relever les écarts de fonctions techniques. |
| Import | Réglages → Connexions et imports pour les connexions. Accès depuis la rubrique métier pour le fichier concerné. | Relever le traitement TDAO effectivement disponible et qualifier séparément les imports métier. |
| Équipe, Clôture | Projet → Fiche et équipe | Vérifier les rôles métier et les droits d’accès séparément. Distinguer statut d’archivage et workflow de clôture. |

## 3. Autres applications

Les autres apps reprennent le même cadre. Leur contexte initial sélectionne la portée naturelle de l’app, par exemple **Personnel**, **Tous les projets** ou **Cet appareil**. Le changement de contexte s’applique à ses propres rubriques et aux données que l’utilisateur est habilité à consulter.

| App | Première page | Barre supérieure et sélecteur | Parcours à conserver |
| --- | --- | --- | --- |
| Conversations | Composeur | Conversation, Historique, Correcteur selon disponibilité. Sélecteur Personnel / Projet, choix du fil dans Historique. | Brouillons, éphémère, citations, historique et publication explicite. Conserver les actions vocales et la dictée là où elles fonctionnent. |
| Notes | Carnet sélectionné | Carnet, Notes du projet, accès à l’historique de la note. Sélecteur Carnet personnel / Projet autorisé. | Note riche, collage d’images, pièces jointes, versions et assistant à côté de la note. |
| Mails | À classer | À classer, Classés, Récemment classés et autres vues de tri exposées. Sélecteur Tous les projets / Projet selon les droits et la file. | Import, classement, reclassement, accès au message d’origine et réponse préparée. La liaison Thunderbird se règle dans Réglages. |
| Réunions | Séances et comptes rendus | Séances, Comptes rendus et accès aux revues de projet. Sélecteur Tous les projets / Projet, puis sélection de séance. | Reprise d’une capture, transcription, relecture, publication et export. Rendre visible une capture active depuis le bureau. |
| Recherche | Recherche documentaire | Recherche, Sources, Informations. Sélecteur Tous les projets autorisés / Projet et filtres de type utiles. | Recherche, aperçu, page ou citation cible, retour aux résultats avec la requête et les filtres. |
| Activité | Événements et actions à traiter | Notifications, Suivi des analyses, Statistiques pour les profils concernés. Filtres de projet et d’état quand la source les permet. | État lu, tâches en cours, progression, relance autorisée, demande de validation et accès à l’objet. |
| Réglages | Dernière rubrique accessible, Apparence au premier accès | Apparence, Compte, Connexions, Appareil et Administration selon les droits et la plateforme. | Palette claire et sombre, préférences, accès, sauvegardes, imports, mises à jour et accès au planning hors ligne en mode de récupération. |

Notes et Réunions sont des apps transversales. Leurs liens depuis Projet transmettent son contexte et réutilisent leurs objets sources. Les intitulés définitifs et les sous-rubriques secondaires sont vérifiés dans la matrice de parité du lot 0. [Conversations et chemins par plateforme](../agent/web/src/lib/agentRoutes.ts) · [Notes](../agent/web/src/components/NotesWorkspace.tsx) · [Mails](../agent/web/src/components/MailWorkspace.tsx) · [Réunions et vues transversales](../agent/web/src/components/WorkspaceViews.tsx)

## 4. Intégration technique

```mermaid
flowchart LR
    Entry["Entrée Windows ou portail privé"] --> Desktop["Bureau Kiara"]
    Link["Lien vers un objet ou une rubrique"] --> Route["Destination et droits"]
    Desktop --> Route
    Route --> Apps["Registre des applications"]
    Apps --> Window["Instance unique de l’application"]
    Window --> Scope["Rubrique et contexte"]
    Scope --> Existing["Écrans et services métier existants"]
    Recovery["Connexion et récupération Windows"] --> Offline["Planning local et réglages disponibles"]
```

### Conteneur d’applications

1. Partir de `WorkspaceShell.tsx` et de la navigation existante. Construire un registre partagé avec l’identifiant stable de chaque app, son icône, ses rubriques, son adaptateur de contexte et les capacités qui déterminent les entrées visibles.
2. Identifier une fenêtre par application. Identifier les vues chargées et les états de saisie par application, contexte et objet, selon les contrats existants. Séparer l’état de présentation, le cache et le brouillon durable. Centraliser l’activation, le retour au bureau, la fermeture et la résolution de liens.
3. Charger les apps et leurs données à la demande. Réutiliser les mécanismes de chargement différé et de libération des vues sûres. Protéger les vues avec saisie, capture ou enregistrement en cours. Tester les réponses réseau arrivées après un changement de contexte, notamment A → B → A.
4. Conserver comme autorités les services actuels pour les projets, conversations, données documentaires et commandes. Le bureau stocke des préférences d’interface versionnées et peu volumineuses. Les fichiers, brouillons, secrets, droits et données métier restent dans leurs stockages actuels. [Shell](../agent/web/src/components/WorkspaceShell.tsx) · [Autorités des données](../ARCHITECTURE-ACTUELLE.md#autorités-des-données)

### Routes et liens directs

Conserver `workspaceNavigation.ts` comme point de normalisation des liens métier. Une destination résolue porte une application, une rubrique et, si nécessaire, un identifiant de contexte puis d’objet. Un changement de projet ou de rubrique explicite crée une entrée d’historique. Une normalisation ou une correction de préférence met à jour l’entrée courante. L’activation d’une fenêtre depuis la barre reprend sa route.

| Lien ou entrée à préserver | Traitement |
| --- | --- |
| `/kiara/app/`, entrée authentifiée actuelle et entrée historique sous `/agent/` | Ouvrir le bureau après autorisation. Garder la compatibilité des préfixes et éviter une double redirection. |
| `/app/projets` et `/app/projects` | Résoudre le portefeuille dans l’app Projet. Reprendre les filtres et favoris disponibles. |
| `/app/projets/<id>/vue-ensemble`, `pilotage`, `documents`, `reunions` et alias historiques | Ouvrir le bon projet et la rubrique correspondante. Conserver les variantes CDC et Atelier. Prévoir une destination directe pour Fiche et équipe. |
| Liens Notes et Réunions avec paramètre projet, liens de citation, notifications et documents | Conserver les paramètres légitimes et le contexte d’origine utile. Résoudre l’objet et ses droits avant affichage. |
| `/app/conversations` sur le web et `/chat` sur Windows | Conserver l’accès au composeur et les ancres de projet, notifications et réglages. Le démarrage Windows consomme d’abord son lien d’ouverture authentifié existant. |
| Accès local depuis Connexion et mode de récupération | Atteindre le planning hors ligne et les réglages compatibles en situation de panne du service Projets. |

Tester la résolution depuis une session fermée, depuis une autre app, après rechargement et avec un identifiant invalide, inaccessible ou supprimé. Pour un lien à accès refusé, afficher une récupération explicite à partir du portefeuille autorisé. Éviter la bascule silencieuse vers un autre projet lors de l’ouverture d’un lien ciblé. [Routes](../agent/web/src/lib/workspaceNavigation.ts) · [Préfixes des clients](../agent/web/src/lib/agentRoutes.ts)

### Windows et portail privé

- **Portail privé.** Héberger le conteneur dans l’origine déjà authentifiée sous `/kiara/`. Garder les liens `/agent/` et les chemins de retour après connexion. Vérifier les panneaux intégrés et les liens profonds avec les mêmes restrictions d’origine.
- **Windows.** Conserver l’amorçage Tauri et le relais local. Changer la destination après l’amorçage, avec un chemin de secours local accessible si le service Projets est indisponible. Raccorder Conversations et les panneaux Appareil à leurs contrats actuels. Préserver le stockage par profil, l’origine locale, le planning autonome, les dialogues de fichiers, la dictée, la voix et les mises à jour.
- **Transitions entre surfaces.** Privilégier un composant directement intégrable lorsqu’il existe. Pour les pages existantes hébergées à part, réutiliser l’intégration authentifiée de même origine ou une route transitoire prise en charge par l’app. Qualifier le focus, les messages d’intégration, les raccourcis et les brouillons avant activation au démarrage. Toute modification d’origine locale exige sa propre recette de migration.
- **Préférences.** Utiliser les préférences protégées du profil Windows pour le bureau et le stockage du navigateur sur le portail. Introduire une version des réglages de présentation lisible par l’interface de secours. En cas d’indisponibilité, afficher les valeurs par défaut et laisser les réglages existants accessibles. Pour l’image locale, valider le type et les limites de lecture de la plateforme avant stockage.

Points d’entrée à vérifier dans le client au moment de l’implémentation. [Tauri](../client-tauri/src/main.rs) · [Relais Windows](../client-qwen/client.py) · [Conversations partagées](../client-qwen/workspace.html) · [Historique des origines locales](../audits/2026-11-16-architecture-interface/MIGRATION-ORIGINES-LOCALES.md)

## 5. Ordre des lots et critères de sortie

| Lot | Travaux | Critère de sortie |
| --- | --- | --- |
| 0. Inventaire de référence | Relever chaque parcours et son point d’entrée sur les deux plateformes. Recenser fonctionnalités par rôle, liens, brouillons, opérations longues et écarts XPilot. Fixer la version de recette, les fixtures et la référence de temps de chargement. | Matrice des parcours existants et historiques complétée avec rôle, destination, propriétaire de la donnée et cas de recette. |
| 1. Bureau pilote | Ajouter registre d’apps, barre des fenêtres, fond intégré, navigation, focus et préférence d’activation réversible. Raccorder un accès de secours au démarrage Windows. | Ouverture, réduction, retour au bureau, réouverture et accès au mode de récupération validés avec un profil isolé. |
| 2. Projet | Installer le sélecteur interne, le graphique de premier niveau, le panneau de jalon et les sept rubriques. Raccorder portefeuille, favoris et liens directs. | Projet A et B restent isolés dans la même app. Une tâche et un livrable se rouvrent depuis un jalon. L’utilisateur retrouve sa sélection au retour. |
| 3. Notes, Mails, Réunions | Intégrer les trois apps en reprenant leurs composants et filtres. Ajouter les liens depuis Projet et les indications de capture. | Rejouer saisie riche avec image, reclassement de mail, capture réduite puis reprise, et publication de compte rendu en recette. |
| 4. Conversations, Recherche, Activité | Raccorder le composeur et l’historique, les sources et les notifications. Retrouver les contextes personnels et projet. | Une citation, une notification et un résultat ouvrent chacun le bon objet. Le retour conserve le travail et la recherche initiés. |
| 5. Réglages et apparence | Raccorder préférences, intégrations, administration, fond personnalisé et capacités locales. | Lecture et écriture des préférences vérifiées par plateforme. Les thèmes et l’accès à Connexion tiennent pendant l’indisponibilité de Projets. |
| 6. Bascule | Exécuter la recette transversale et le test de mise à niveau, activer en recette puis sur le périmètre pilote. Qualifier le retour à l’entrée actuelle. | Candidats Windows et web qualifiés sur les mêmes scénarios métier. Autorisation de publication, point de retour et preuves consignés. |
| 7. Fenêtres côte à côte | Qualifier les cas Note et assistant, puis Planning et Documents. Proposer l’organisation de deux fenêtres en fonction de la largeur. | Clavier, sélections, brouillons, lisibilité et ressources vérifiés à toutes les tailles retenues. |

Les lots 1 à 5 restent activables en recette. Le lot 6 conditionne le changement d’accueil. Toute extension de fonctions historiques relevée au lot 0 est estimée à partir de son écart métier et liée au lot propriétaire.

## 6. Recette et publication

### Scénarios de recette

| Scénario | Résultat à constater |
| --- | --- |
| Connexion, bureau, app, réduction, fermeture | Une seule instance visible par app. Focus, historique et reprise cohérents depuis la souris et le clavier. |
| Projet A → Projet B depuis Documents puis retour au graphique | Documents et jalons appartiennent au projet sélectionné. Les sélections par projet se reprennent correctement, y compris après des réponses réseau arrivées dans le désordre. |
| Jalon → tâche ou livrable → retour | Le lien cible le bon objet. L’état du jalon, son contexte et sa sélection sont récupérés au retour. |
| Brouillon de projet, note, chat ou mail | Une réduction conserve la saisie. Fermeture, erreur de sauvegarde et conflit montrent les choix existants et donnent accès à la reprise. |
| Réunion pendant un changement d’app | Le statut du microphone est visible. Revenir à la capture ou l’arrêter agit sur la séance et le projet d’origine. |
| Trois profils avec accès distincts, puis révocation | Sélecteurs, affichage, restauration de contexte et liens reflètent les droits effectifs. Un lien ancien provoque un message et propose une destination autorisée. |
| Lien direct, connexion, rechargement, retour navigateur | La même ressource reste atteignable. Les alias et chemins historiques reprennent la bonne destination. |
| Panne Projets ou perte de réseau | Message et relance accessibles. Sur Windows, récupération, réglages compatibles et édition Gantt locale restent joignables. |
| Installation par-dessus une version existante et retour | Historique, brouillons, palette, préférences de connexion et fichiers du planning local restent utilisables. Le retour d’interface fonctionne sur les deux plateformes. |
| Performance | Comparer au lot 0 le premier affichage, le changement de projet, les requêtes et la mémoire après plusieurs ouvertures. Fixer les seuils à partir de ces mesures et suivre les régressions avant activation. |

Exécuter les suites React et les tests UI partagés, les contrôles d’architecture et de sources applicables, puis la recette de navigateur sur le portail privé et la recette WebView2 dans un client Windows de test. Utiliser des projets et profils fictifs, avec au moins un projet sans jalon, un projet archivé et un profil lecteur. Vérifier thèmes clair et sombre, zoom, focus, raccourcis et états de chargement, erreur et absence de données. Examiner les captures stabilisées en 1280 × 720, 1920 × 1080 et 2560 × 1440. [Procédure UX et commandes](../maintenance/ux-ui/README.md) · [Recette Gantt](../agent/docs/gantt/recette-editeur.md)

### Mise en service et retour

1. Construire et vérifier les candidats avec les procédures Kiara en vigueur. Rejouer le démarrage, l’authentification, les accès historiques et les principales écritures sur une recette isolée. Associer la version testée aux résultats et à ses preuves.
2. Activer le bureau en pilote Windows et web privé avec un chemin réversible dans chaque canal. Suivre les ouvertures, les liens refusés légitimes ou inattendus, les erreurs de reprise et les interruptions de capture. Qualifier le pilote avant de changer l’accueil par défaut.
3. En cas d’accès impossible, de perte de saisie, de confusion de contexte ou de blocage de la récupération, rétablir l’entrée actuelle et rejouer les parcours concernés. Utiliser la version de retour préalablement qualifiée si le désamorçage du bureau ne suffit pas. Vérifier la réouverture des dossiers et des brouillons après chaque retour.
4. Consigner dans la livraison les routes compatibles, le périmètre validé, les mesures, le mode de retour et les décisions sur les écarts historiques. [Procédure de construction](../RECONSTRUIRE-FRED.md) · [Précédente bascule et retour](../audits/2026-11-15-fusion-kiara/BASCULE.md)
