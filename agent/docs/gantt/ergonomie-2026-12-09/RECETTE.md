# Refonte du Gantt · réalisation et recette

**9 décembre 2026 · Projet → Planning → Diagramme**

[Audit initial](AUDIT.md) · [Plan des huit lots](PLAN.md) · [Guide du planning](../guide-planning.md)

## Parcours livré

Sélectionner PDR, puis CDR avec Ctrl+clic, et cliquer sur **Relier**. L’aperçu indique le sens, le type, le décalage et les dates calculées. **Détails du lien** permet d’inverser le sens ou de régler les paramètres. **Appliquer** écrit le lot simulé. **Délier** prépare le retrait en conservant les deux jalons.

Un double-clic dans le tableau ou sur le calendrier ouvre **Propriétés**. Le clavier permet la sélection et la liaison sans glisser. La rubrique **Liens** donne accès aux relations entrantes et sortantes, y compris si aucune flèche ne peut être placée. Depuis un jalon de Projet, la fiche métier reste accessible. Les fonctions de fichier, historique, rapports, calendrier, ressources, références et planification locale conservent leurs entrées.

## Lots et contrôles

| Lot | Réalisation | Vérification |
|---|---|---|
| 0 · Cas de référence | Jeux de huit et quatorze jalons, données volontairement désordonnées dans le contrat de test | Script Playwright du dépôt et tests de persistance sur SQLite temporaire |
| 1 · Ordre et droits | Positions métier et dates de la fiche dans la réponse de lecture, validation anticipée des champs | Deux projets fictifs, création, modification et effacement d’une date, contrôle de l’historique |
| 2 · Sélection | Sélection ordonnée commune, marqueurs 1 et 2, focus indépendant, mode sans Ctrl | Clic, Ctrl+clic, navigation par flèches et Entrée |
| 3 · Liens | Création rapide, modification, inversion et retrait. Accès au lien depuis les deux éléments | Quatre types de lien, cas sans date, doublons et cycles. Tests des échanges .gan existants |
| 4 · Aperçu | Sens et nature du geste, dates groupées pour un jalon, erreur récupérable et protection du brouillon | Tests d’annulation, de réponse périmée, de révision concurrente et d’application unique |
| 5 · Propriétés | Dialogue commun avec Général, Liens, Ressources et Champs personnalisés lorsque disponibles | Ouverture, clavier, focus, dates de jalon, réglage du décalage et lecture seule |
| 6 · Manipulation | Poignées déplacées autour des losanges, glisser avec seuil et annulation, tracé proposé distinct, axe aligné | Géométrie à trois résolutions et tests des gestes existants |
| 7 · Qualification | Vérification des sources, compilation et recette sur données fictives | Chrome pour la présentation portail, copie isolée du client Windows et WebView2, scénarios automatisés et guide mis à jour |

## Résultats

- **Serveur** – 619 tests Gantt et droits, dont les tests .gan et les cas des nouveaux jalons. Les tests de persistance ont été rejoués après l’ajustement final du correctif serveur.
- **Interface** – 362 tests Vitest du Gantt réussis. Deux tests de navigation Livrables sont restés en chargement lors de la dernière exécution parallèle. Les 25 tests de navigation Projet ont ensuite réussi en exécution isolée.
- **Calcul rejoué dans l’interface** – avec la réponse du service isolé, l’aperçu indique que CDR passe du 17 au 11 décembre. Le lien entre deux jalons sans date est nommé, persiste à la relecture et reste modifiable malgré l’absence de flèche.
- **Sources** – syntaxe de 1 335 fichiers Python, 151 fichiers JavaScript et 111 scripts PowerShell contrôlée. Compilation TypeScript et Vite réussie.
- **Fenêtre Projet et mode Gantt** – à 1280 × 720, la fenêtre Projet montre 11 des 14 lignes au repos, en liaison et en aperçu. Le mode Gantt montre les 14 lignes. À 1920 × 1080 et 2560 × 1440, les 14 lignes restent visibles. Dans WebView2, l’écart mesuré entre les lignes du tableau et celles du calendrier est de 0 px. La chronologie fait 843 px de large à 720p. Les configurations clair et sombre ont été vérifiées.
- **Fenêtre étroite** – la boîte et ses commandes tiennent dans des zones de 1024 × 576 et 640 × 360 pixels CSS, qui représentent l’espace disponible à 125 % et 200 % sur un écran 720p.
- **Sous-traitance** – quatre premières délégations ont échoué avec une erreur du connecteur Mistral Vibe. Une sonde du même modèle a ensuite répondu. OpenCode a produit un correctif serveur et des tests sur les dates de jalon et leur historique. Le périmètre du correctif a été resserré après revue du diff. Les deux relances OpenCode ont été arrêtées après vérification des changements disponibles, sans compte rendu final de leur part.

Pour rejouer le cas sans dates avec le navigateur de test et l’application compilée à la volée, lancer `node maintenance/ux-ui/gantt_recette.cjs` depuis la racine. Le script écoute sur la machine locale, utilise des données fictives et ferme ses propres processus.

Les premiers essais Windows utilisaient une copie de l’exécutable 4.0.52 et un profil fictif distinct. Les sources web recompilées étaient servies au client par interception des requêtes. Les captures et journaux de ces essais sont temporaires.

Le 10 décembre 2026, la recette du lot 4.0.53 a rejoué les 619 tests serveur et les 362 tests du Gantt web. Le portail et l’exécutable extrait de l’installateur signé ont validé le parcours de liaison et les propriétés sur données fictives. Après la bascule, l’ouverture du planning a été vérifiée sur le portail authentifié et dans le client installé. Le test de prise en main avec trois utilisateurs reste à faire. [Journal de bascule 4.0.53](../../../../audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4053)
