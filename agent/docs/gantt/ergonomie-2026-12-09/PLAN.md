# Gantt Kiara · plan de travail UI et UX

**9 décembre 2026 · proposition à partir de la 4.0.52 · Windows et portail privé**

[Lire l’audit et les preuves](AUDIT.md) · [Essayer la maquette interactive](maquette.html) · [Référence GanttProject](../reference.md) · [Réalisation et recette](RECETTE.md)

## 1. Résultat attendu

Un chef de projet doit pouvoir construire l’enchaînement de ses jalons avant de connaître toutes les dates, puis déplacer une échéance en comprenant les conséquences. Il garde ses repères dans le tableau et sur la chronologie. Les réglages détaillés s’ouvrent dans **une seule boîte de propriétés**, à la demande.

**Premier parcours à livrer** – sélectionner PDR, faire Ctrl+clic sur CDR, cliquer sur **Relier**. L’aperçu indique **PDR → CDR**. Si CDR passe du 17 au 11 décembre, le changement est écrit en clair. **Appliquer** enregistre, **Annuler** restaure le planning. Aucun formulaire ne s’intercale dans la grille.

**À essayer dans la maquette** – PDR est sélectionné. Cliquer sur **Relier** puis sur CDR, ouvrir **Détails**, choisir un décalage et revenir à l’aperçu. Après application, double-cliquer sur CDR puis ouvrir **Liens**. Refaire le test avec **Sans dates**. Les données restent en mémoire dans la page. La maquette isole la surface du mode Gantt. Elle couvre Général, Liens et les propriétés du lien. Les ressources, les champs personnalisés, le glisser, les imports et la collaboration restent à réaliser dans la cible. Les dates illustrent un calendrier simplifié et ne valent pas simulation du moteur Kiara.

## 2. Objectifs mesurables

| Objectif | Point de départ | Critère d’acceptation proposé |
|---|---|---|
| UX · établir le lien habituel | Deux listes et une validation avant l’aperçu, sélection simple | 3 actions pour l’aperçu depuis une grille neutre, 4 avec l’application. Aucun choix dans une liste pour deux lignes visibles. |
| UX · vérifier le sens | Le dernier clic remplace le départ | A → B visible avant écriture, ordre indépendant du tri. Inversion possible dans les détails avec nouvelle simulation. |
| UI · garder les repères | 10 → 0 lignes à 720p, 14 → 7 à 1080p | Au moins 10 lignes complètes à 720p en vue Projet, 14 en mode Gantt, 14 en vue Projet à 1080p et 1440p sur le jeu de référence. Aucun déplacement de la première ligne à l’activation de Relier. |
| UI · préserver la largeur | Calendrier réduit à 496 px par l’inspecteur à 720p | Zone calendrier ≥ 600 px à 1280 px en vue agrandie. Largeur, zoom et ancre identiques avant et après fermeture de la boîte. |
| UX · comprendre sans date | Lien sans flèche et motif de masquage faux | Tout lien est consultable, modifiable et supprimable depuis chacune des deux fiches, même sans dates. Aucune date créée implicitement si les deux jalons sont vierges. |
| UX · réduire les erreurs | Priorité d’un jalon refusée seulement à l’application | Aucun champ non pris en charge présenté comme modifiable. Aucun brouillon perdu sur refus, conflit ou erreur réseau. |
| UI · manipuler au clavier | Poignées visibles au survol, sans action par Entrée | Tous les gestes essentiels ont une alternative sans glisser. Focus visible et restitué, cibles d’action de 24 × 24 px au minimum ou commande équivalente accessible. |

Ces seuils sont des objectifs de recette. Les seules valeurs mesurées aujourd’hui figurent dans l’audit.

## 3. Organisation de l’écran

Conserver **Projet → Planning → Diagramme**, les cinq rubriques du Bureau et les adresses historiques. **Mode Gantt** agrandit la même vue. Le retour ne change ni projet ni sélection.

| Zone | Contenu et règle de présentation |
|---|---|
| Barre principale | **Ajouter ▾** (tâche, jalon, groupe), **Relier**, **Délier**, **Propriétés**, puis annulation disponible. À droite, zoom, Aujourd’hui, Ajuster et Mode Gantt. Préserver Fichier, Vue et leurs outils existants. |
| Ligne de contexte réservée | Au repos, nom de la sélection et conseil de geste. En liaison, départ et cible. En aperçu, effet, Détails, Annuler et Appliquer. Garder les actions visibles sans faire défiler la page. |
| Tableau | Nom, début, fin et prédécesseurs disponibles. Pour un jalon, présenter une date unique lorsque le profil de colonnes le permet. Nom fixe, titres redimensionnables, ordre métier initial et tri utilisateur réversible. |
| Calendrier | Barres pour les tâches, crochets de synthèse pour les groupes et losanges pour les jalons. Même ligne active des deux côtés. Flèche orientée avec tracé distinct pour l’aperçu, nom et type accessibles. |
| Densité | Ligne de 30 à 34 px, en-têtes fixes, division réglable au clavier et au pointeur. À faible hauteur, replier les outils secondaires dans Vue sans déplacer Relier, Propriétés ou Appliquer. |
| Apparence | Segoe UI et couleurs du Bureau, clair et sombre. Distinguer départ, arrivée, lien proposé et changement par numéros, texte et tracé, en plus de la couleur. |

## 4. Règles des gestes

| État de départ | Action | Résultat et récupération |
|---|---|---|
| Aucune sélection | Relier, puis clic A, clic B | Le bandeau demande le départ, puis l’arrivée. Échap quitte le mode. |
| Une ligne A | Relier, puis clic B dans l’un des volets | A reste marqué 1. B prend le repère 2. Le lien standard entre en aperçu. |
| Deux lignes A puis B | Clic A, Ctrl+clic B, Relier | Même opération dans l’ordre des clics. Afficher les rôles, même si B est plus haut. Une troisième ligne ne crée jamais une chaîne implicitement. |
| Clavier seul | Flèches, Espace pour A, Relier, flèches puis Entrée sur B | Déplacer le focus sans remplacer A. Annoncer la paire et l’effet. Échap revient à A. Conserver Entrée pour les propriétés hors mode liaison. |
| Lien existant | Sélectionner la flèche ou ouvrir la liste Liens de A ou B | Montrer **Modifier** et **Délier**. Si la paire existe déjà, proposer sa modification. Double-clic sur la flèche pour ses paramètres. |
| Suppression | Délier | Annoncer « Retirer PDR → CDR » et les éventuelles dates recalculées. Les deux jalons restent intacts. Appliquer ou Annuler. |
| Date manquante | Relier depuis le tableau | Enregistrer la relation si le moteur l’accepte. Afficher un repère de ligne et l’élément à dater. Si une date peut être déduite, la montrer avant application. |
| Lien impossible | Même élément, boucle, parent incompatible ou projet différent | Refuser sans écrire. Expliquer le chemin par ses noms et permettre de changer la cible. Revalider côté serveur. |
| Contexte modifié | Filtre, groupe replié, réception d’une nouvelle révision | Nommer le motif exact. Proposer Révéler ou Actualiser l’aperçu. Ne jamais associer le lien à la ligne qui a pris la place de l’ancienne. |

Conserver le glisser par poignée comme raccourci. Ajouter un seuil pour distinguer clic, double-clic, déplacement et liaison. Afficher le nom de la cible et le type déduit pendant le survol. Empêcher le redimensionnement d’un jalon. Le tracé part de l’origine et suit le pointeur sur les deux axes. Au relâchement hors cible ou à Échap, ne rien envoyer.

## 5. Une boîte Propriétés

Ouverture par **double-clic** sur le nom, la barre ou le losange, **Alt+Entrée** ou **Propriétés**. Sur un groupe, le chevron conserve son rôle de dépliage. Le titre reprend le type et le nom de l’élément. Largeur indicative de 760 à 880 px, hauteur maximale de la fenêtre moins 48 px, défilement limité au contenu, actions toujours accessibles.

| Partie | Jalon | Tâche et groupe |
|---|---|---|
| **Général** | Nom et date prévisionnelle éditables pour le jalon métier. Durée nulle fixe. Afficher les dates contractuelle et réelle seulement si elles sont fournies, avec accès à la fiche Jalons selon les droits. | Nom, début, durée ouvrée, fin calculée, avancement, priorité, calendrier et contraintes réellement prises en charge. Bornes d’un groupe calculées sur ses enfants. |
| **Liens** | Entrants et sortants, y compris sans date. Nom de l’autre élément, type, décalage, effet et accès à la modification. | Même présentation, plusieurs prédécesseurs possibles. Sélection par recherche, contexte de groupe pour départager les homonymes. |
| **Ressources** | Masquer les affectations impossibles. | Responsable et affectations selon les droits. Garder la charge et les coûts protégés. |
| **Champs personnalisés** | Montrer uniquement les champs du jalon que le contrat permet de lire ou modifier. | Conserver les colonnes personnalisées et distinguer valeurs calculées et saisies. |

**Détails d’un lien** réutilise la même boîte, ouverte sur le lien concerné. Montrer les deux noms, **Inverser**, les types fin-début, début-début, fin-fin et début-fin, le décalage signé en jours ouvrés et l’effet fort ou souple. Par défaut, conserver fin-début, 0 jour et forte. Exemple d’aide pour la règle forte entre jalons, « Avec 0 jour de décalage, les deux jalons peuvent tomber le même jour. » Une contrainte souple est indicative dans Kiara.

**Validation** – Voir l’aperçu prépare une simulation commune. Appliquer intervient une seule fois après lecture des effets. Conserver les saisies lors des changements d’onglet et en cas d’erreur. Échap ferme une fiche intacte. En cas de brouillon modifié, proposer de poursuivre ou d’abandonner dans la même boîte. Focus initial sur le premier champ pertinent, tabulation interne, retour au déclencheur et annonce du résultat. En lecture seule, autoriser la consultation et retirer les actions d’écriture.

## 6. Lots de réalisation

Chaque lot se termine par un test automatisé et un contrôle du parcours correspondant avec données fictives. Les chemins des composants partent de [l’éditeur commun](../../../web/src/components/gantt/). Les chemins du moteur partent des [services Gantt](../../../backend/app/services/gantt/).

| Lot | Dépend de | Travaux et fichiers principaux | Preuve de sortie |
|---|---|---|---|
| **0 · Cas de référence** | — | Reprendre les jeux de `fixtures.ts`, les 14 positions de `project_planning_rules.py` et les tests `test_gantt_apply.py`. Créer deux projets avec des identifiants différents. Automatiser les mesures de hauteur et la paire PDR/CDR. | Reproduction A1 à A8. Cas à 8 et 14 jalons, projet mixte et 400 tâches disponibles. |
| **1 · Ordre et droits** | 0 | Vérifier `legacy.py`, `domain.py`, `apply_structure.py`, `simulation.py` et les types du client. Reporter la position métier sans changer le tri canonique des empreintes. Distinguer jalon métier, tâche importée et groupe. Vérifier les modifications permises dès la simulation. | Deux créations affichent Réception en premier et Clôture en dernier. Aucun refus tardif de priorité. L’ordre importé et les projets historiques sont préservés. |
| **2 · Grille et sélection** | 0 | Dans `GanttWorkspace.tsx`, `TaskTreeTable.tsx`, `Timeline.tsx` et les CSS, séparer focus, sélection ordonnée, mode liaison et lien actif. Préserver sélection simple pour Structure. Réserver la ligne de contexte et synchroniser le surlignage. | Clic, Ctrl+clic, flèches et mode sans Ctrl donnent les mêmes repères 1 et 2. Première ligne stable aux trois formats. |
| **3 · Relier et délier** | 1, 2 | Mutualiser la commande issue du bouton, du clavier et du glisser. Réutiliser `DependencyEditor.tsx`, `DependenciesLayer.tsx` et la validation serveur. Rendre les liens lisibles dans les lignes, avec ou sans flèche. | Créer, retrouver après rechargement, modifier à +2 jours, inverser après validation puis supprimer. Aucun doublon, auto-lien ou cycle accepté. |
| **4 · Aperçu fiable** | 3 | Dans `PlanPreview.tsx` et `GanttWorkspace.tsx`, résumer les opérations de lien indépendamment du différentiel de dates. Regrouper début et fin du jalon. Traduire les avertissements utiles par les noms. Garder révision, empreinte, jeton, application unique et relecture. | PDR → CDR sans date est nommé. Le cas daté annonce un seul jalon déplacé. Échec, conflit et annulation n’effacent pas le travail. |
| **5 · Propriétés** | 1, 2 puis 3–4 pour Liens | Remplacer l’inspecteur par un dialogue commun. Réutiliser `TaskEditor.tsx`, `DependencyEditor.tsx`, `AssignmentEditor.tsx`, `CustomColumns.tsx`. Lier les erreurs aux champs et prévoir le retour au bon onglet depuis l’aperçu. | Les trois ouvertures convergent. Pied visible à 720p. Le clavier ne sort pas de la boîte. Aucun champ trompeur, aucune seconde fenêtre. |
| **6 · Manipulation et densité** | 2–5 | Ajuster `TimelineInteractions.tsx`, `Timeline.tsx`, `DependenciesLayer.tsx`, `project-gantt.css` et `gantt-focus.css`. Vérifier déplacement, redimensionnement, seuil du geste, zoom, tracés, défilement et absence de décalage. | Les losanges restent reconnaissables. Le glisser part de la bonne poignée. Les dates, les lignes et les flèches concordent après zoom, filtre et défilement. |
| **7 · Qualification** | 1–6 | Tests de composants, API et navigation sur version isolée du Bureau. Rejouer les échanges .gan, les droits et les vues historiques. Mettre à jour [le guide](../guide-planning.md) à partir des gestes effectivement livrés. | Matrice ci-dessous complétée avec preuves, écarts et version des artefacts. Aucune publication dans ce lot. |

Les lots 1 et 2 peuvent avancer en parallèle après la constitution des jeux. La première démonstration utile réunit les lots 1 à 4 et les onglets Général et Liens du lot 5. La validation finale inclut les autres fonctions conservées, les gestes et l’accessibilité.

## 7. Recette de sortie

| Essai | À vérifier |
|---|---|
| R1 · Projet neuf et historique | Vérifier les 14 jalons dans l’ordre métier, puis les 8 historiques. Relier PDR et CDR sans dates, rouvrir, retirer depuis Liens, contrôler les deux dates toujours vides. |
| R2 · Calcul | Rejouer les 11 et 17 décembre 2026. Vérifier 0, +2 et −1 jours ouvrés, fin de semaine, férié, quatre types, forte et souple. Comparer aperçu, résultat relu et calendrier, y compris après suppression. |
| R3 · Sens et erreurs | Sélection inverse, homonymes, paire déjà liée, troisième sélection, cycle indirect, groupe replié et filtre. Aucune inversion silencieuse ni information technique dans les messages métier. |
| R4 · Propriétés | Ouvrir depuis la ligne, le losange, la barre, la flèche et le clavier. Tester dates, titre vide, priorité, ressource, onglet masqué, fermeture et restitution du focus. Vérifier qu’Annuler ne soumet rien. |
| R5 · Fiabilité | Lecture seule, chargement, vide, erreur de simulation, échec d’écriture, révision concurrente et double-clic sur Appliquer. Une seule écriture par intention, récupération explicite et relecture du résultat. |
| R6 · Affichage | Windows installé en environnement isolé et portail authentifié de recette, chacun en clair et sombre à 720p, 1080p et 1440p. Captures stabilisées, zoom navigateur 100 % puis contrôle à 125 % et 200 %. Mesurer lignes, largeur, focus, contraste et absence de débordement des commandes. |
| R7 · Non-régression | Groupes, saisie rapide, dates sans barre, ajustement, 400 tâches, 200 liens, charge, coûts selon droits, référence, chemin critique, historique, annulation et aller-retour .gan. Vérifier Fichier, Vue, Plus et les entrées historiques du projet. |
| R8 · Prise en main | Faire réaliser à trois personnes qui planifient un projet les scénarios « lier », « décaler de deux jours » et « retirer ». Cible proposée de trois réussites sans aide sur le premier geste, sans inversion. Relever les hésitations avant de figer les libellés. |

Contrôles prévus dans le dépôt après implémentation – suites Vitest de l’éditeur, tests Python de calcul, persistance et annulation, Playwright sur les deux surfaces, `npm --prefix client-qwen run ux:check` et contrôles de sources. Les mesures d’usage restent à conduire. Les installations du Pilote et de production restent inchangées jusqu’à une demande distincte.
