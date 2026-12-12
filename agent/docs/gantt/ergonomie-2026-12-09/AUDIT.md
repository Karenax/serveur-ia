# Gantt Kiara · audit de l’interface et des gestes

**9 décembre 2026 · Projet → Planning → Diagramme · Bureau 4.0.52**

[Plan de travail et critères de recette](PLAN.md) · [Maquette des liaisons et des propriétés](maquette.html)

**Le moteur sait relier deux jalons. L’interface fait perdre de vue les jalons au moment de les relier.** À 720p, ouvrir la commande actuelle fait disparaître les dix lignes visibles et place la validation sous le bas de l’écran. Même en retrouvant le formulaire, il faut ressaisir la seconde extrémité et vérifier le sens du lien.

La priorité est de pouvoir sélectionner **PDR puis CDR**, utiliser **Relier**, lire **PDR → CDR** et vérifier la nouvelle date avant d’appliquer. La boîte **Propriétés** sert à régler les exceptions. Le diagramme reste le lieu de travail.

## 1. Ce qui se passe aujourd’hui

### Deux jalons déjà datés

1. Dans la grille, cliquer sur Réception puis faire Ctrl+clic sur Remise offre. Seule **Remise offre** reste sélectionnée, dans le tableau et le calendrier.
2. Cliquer sur **Relier deux tâches**. Le second jalon devient le prédécesseur. Le successeur affiche **Choisir…**. Il faut reprendre les deux choix pour obtenir le sens voulu.
3. Le formulaire de 420 px de large occupe une rangée entière. Son ouverture ajoute **461 px** au-dessus de la grille. À 720p, **Créer le lien** commence à 761 px. Il faut défiler pour l’atteindre.
4. Si le successeur manque, l’alerte « Choisissez la tâche qui suit. » désigne correctement le champ. Échap rend le focus à la commande. Ces comportements sont à conserver.

Mesures sur 14 jalons fictifs datés, fenêtre Projet agrandie, zoom Semaine, sans défilement volontaire. Une ligne compte quand elle est visible en entier. Les deux configurations de l’interface ont donné les mêmes mesures.

| Écran | Lignes à l’ouverture | En ouvrant Relier | En mode Gantt seul | Largeur du calendrier avant / avec la fiche |
|---|---:|---:|---:|---:|
| 1280 × 720 | 10 | **0** | 12 | 858 / 496 px |
| 1920 × 1080 | 14 | **7** | 14 | 1 446 / 1 084 px |
| 2560 × 1440 | 14 | 14 | 14 | 2 086 / 1 724 px |

À toute résolution, le haut de la première ligne passe de 375 à 836 px. Le mode Gantt seul la place à 221 px. La fiche de droite occupe 352 px auxquels s’ajoute l’espacement. À 720p, elle commence à 350 px et se termine à 816 px. Ses actions sont hors de la zone visible à l’ouverture.

### Deux jalons sans date

Sur un projet neuf de 14 jalons, le service accepte **PDR → CDR**. Il conserve les deux dates vides et signale que le prédécesseur n’a pas de date. Après application et nouvelle lecture, le lien existe bien.

Dans le Bureau, l’aperçu indique seulement **« Aucun changement de date. »**. Aucune flèche ne peut se placer dans le temps. L’arbre accessible annonce **« 1 dépendance est masquée par un groupe replié. »** alors que le projet ne contient aucun groupe. Sans flèche à sélectionner, les commandes contextuelles de modification et de retrait ne sont pas proposées par ce parcours. L’utilisateur risque de recommencer et de recevoir un refus pour doublon.

### Un lien peut avancer une échéance

Essai isolé avec PDR au **11 décembre** et CDR au **17 décembre 2026**. En fin-début, décalage nul et contrainte forte, le moteur ramène CDR au **11 décembre**. Un jalon a une durée nulle. L’aperçu compte le début et la fin du même jalon comme « 2 dates modifiées ». Il affiche aussi « Livraison du projet » alors que le jalon nommé Livraison est encore sans date et que 12 jalons restent à dater.

L’information utile dans ce cas est **« PDR → CDR · CDR passe du 17 au 11 décembre · 12 jalons restent à dater »**. La date de fin calculée sur les seuls éléments datés doit rester identifiable comme provisoire.

## 2. Écarts et priorités

Les références web ci-dessous partent de [components/gantt](../../../web/src/components/gantt/). Les références serveur partent de [services/gantt](../../../backend/app/services/gantt/). Les lignes se rapportent aux sources consultées le 9 décembre.

| Réf. | Gravité | Constat et impact | Correction attendue | Preuve |
|---|---|---|---|---|
| A1 | P1 | Ctrl+clic remplace le premier choix. La commande présélectionne donc le mauvais départ pour A puis B. | Paire ordonnée commune à la grille et au calendrier. Bouton Relier et sens écrit en toutes lettres. | `GanttWorkspace.tsx:181,1148-1156,1517-1523` · `TaskTreeTable.tsx:440-456` |
| A2 | P1 | Le formulaire de lien chasse le planning. La fiche de droite réduit le calendrier et coupe ses propres actions à 720p. | Bandeau d’aperçu de hauteur réservée et boîte de propriétés à pied fixe. | Mesures ci-dessus · `GanttWorkspace.tsx:1517-1540,1665-1687` · [gantt-focus.css:9-28](../../../web/src/gantt-focus.css#L9) |
| A3 | P1 | Un lien sans date est persistant, mais introuvable par une flèche. Le motif de masquage est erroné. | Résumer l’opération indépendamment des dates. Rendre chaque lien accessible depuis ses deux lignes. | `DependenciesLayer.tsx:49-55,93-96,152-157` · `PlanPreview.tsx:77-82,138-148` · `scheduler.py:116-133` |
| A4 | P1 | La fiche d’un jalon existant accepte une durée qui sera ramenée à zéro. Changer la priorité passe la simulation, puis échoue à l’application. | Limiter les champs éditables du jalon à son titre et sa date prévisionnelle. Éditer les liens séparément dans la même boîte. | `TaskEditor.tsx:141-154,198-214,235-300` · `apply_structure.py:86-103` · essai HTTP 200 puis 422 |
| A5 | P1 | Les 14 jalons d’origine apparaissent dans des ordres différents sur deux projets neufs. Le premier commence par Réception commande, le second par RLP. | Transmettre la position métier, garder la hiérarchie importée et un ordre de repli stable pour les anciens projets. | [milestones.py:67-86](../../../backend/app/services/milestones.py#L67) · `legacy.py:125-128` · `domain.py:342-344` · `GanttWorkspace.tsx:522-528` |
| A6 | P1 | Un lien fort peut avancer une date. L’aperçu compte deux changements pour un jalon et assimile la dernière date connue à la livraison. | Nommer les deux extrémités, la règle et le jalon déplacé. Séparer fin calculée et livraison métier. | Essai PDR → CDR · `PlanPreview.tsx:68-91,138-154` |
| A7 | P1 | Le glisser fonctionne, mais les poignées de 8 × 24 px recouvrent le losange sélectionné. Entrée sur la poignée ne démarre aucune liaison. Le tracé se sélectionne sur 1,4 px et son infobulle utilise les clés techniques. | Offrir la même action sans glisser. Élargir la cible invisible, nommer les jalons et éviter les arrêts clavier inactifs. | `Timeline.tsx:186-228,498-515` · `DependenciesLayer.tsx:126-146` · [project-gantt.css:612-618](../../../web/src/project-gantt.css#L612) et [3441-3471](../../../web/src/project-gantt.css#L3441) |
| A8 | P2 | Double-clic sur la ligne ou Alt+Entrée ouvre la fiche d’un jalon. Le double-clic sur son losange n’ouvre rien. Les liens ne sont pas dans la fiche. | Ouvrir la même boîte depuis toute représentation. Réserver le dépliage au chevron du groupe. | `TaskTreeTable.tsx:230-260,455` · `Timeline.tsx:424-430,489-515` · `GanttWorkspace.tsx:1564-1570` |
| A9 | P2 | La commande « Structure » apparaît pour un jalon, alors que le réordonnancement des tâches l’exclut et que son archivage passe par les échéances. | Afficher uniquement les actions applicables et donner accès à la fiche Jalons pour les autres opérations. | `GanttWorkspace.tsx:1343-1358` · `simulation.py:198-216` |
| A10 | P3 | Les lignes du tableau et celles de la chronologie ont un décalage vertical constant de 2 px sur les 14 lignes mesurées. | Partager la même hauteur d’en-tête et viser un écart inférieur ou égal à 1 px, y compris après défilement. | Mesures du haut des lignes du tableau et du calendrier, six configurations |

Aucun P0 démontré sur ces parcours. Le formulaire reste atteignable par défilement. L’absence de flèche ne signifie pas que le lien a été perdu.

### Libellés à reprendre

| Source | Texte actuel | Catégorie | Proposition |
|---|---|---|---|
| `GanttWorkspace.tsx:1155` | Relier deux tâches | Essentiel, périmètre ambigu | **Relier**, avec « Relier les deux éléments sélectionnés » comme aide |
| `DependencyEditor.tsx:151-188` | Tâche qui précède / Tâche qui suit | Utile, trop restrictif | **Prédécesseur / Successeur**, puis le sens **PDR → CDR** |
| `DependencyEditor.tsx:225-232` | Fermeté | Technique | **Effet sur les dates** avec « Forte · recalcule » et « Souple · suggère » |
| `TaskEditor.tsx:312-318` | Enregistrer la tâche | Ambigu avant simulation | **Voir l’aperçu**, puis **Appliquer** |
| `PlanPreview.tsx:146` | Aucun changement de date. | Incomplet | **Lien PDR → CDR préparé. PDR reste à dater.** |
| `DependenciesLayer.tsx:152-157` | Groupe replié | Cause parfois fausse | **Lien sans date**, **Élément filtré** ou **Groupe replié**, selon la cause |

## 3. Repères de comparaison

Le [relevé de GanttProject Desktop 3.3.3330](../reference.md#L82) et les captures de référence conservées sur le poste montrent les commandes de liaison et la boîte **Général, Prédécesseurs, Ressources, Colonnes personnalisées**. Le [support GanttProject](https://help.ganttproject.biz/t/shortcut-to-open-follow-a-tasks-hyperlink-web-link/4158) décrit le double-clic et Alt+Entrée. La [documentation du planificateur](https://docs.ganttproject.biz/user/scheduler/) décrit les quatre types de liens et les contraintes de planification.

La proposition Kiara conserve la grille à gauche, la chronologie à droite et les gestes directs. Elle ajoute un sens explicite A → B, une alternative sans Ctrl et un aperçu avant écriture sur un projet partagé. La correspondance avec GanttProject porte sur les gestes et l’organisation. Une équivalence complète des moteurs n’a pas été mesurée.

## 4. Portée et limites des preuves

- **Interface** – Chrome piloté par Playwright local, sans connecteur MCP Playwright disponible. Fichiers compilés de `D:\temp\kiara-production-4052\dist-web`. Navigation interceptée sur `/kiara/app/projets/p1/planning/diagramme` et `/app/projets/p1/planning/diagramme` avec les attributs Windows. Portail clair et configuration Windows sombre, aux trois résolutions. Arbre accessible, captures stabilisées à taille fixe et mesures de géométrie.
- **Gestes** – sélection, Ctrl+clic, double-clic sur ligne et losange, Alt+Entrée, Échap et retour du focus, validation incomplète, mode Gantt, glisser entre deux jalons à 720p et 1080p. Le glisser a bien envoyé l’opération fin-début. La structure des données de test est issue de [fixtures.ts](../../../web/src/lib/gantt/fixtures.ts).
- **États complémentaires à 720p** – vide, chargement suivi du succès, erreur 503 avec Réessayer, consultation seule, ancien projet de huit jalons sans date, groupes et tâches, 400 tâches et 20 groupes. Le grand jeu vérifie l’ouverture, sans mesure de performance prolongée.
- **Serveur** – trois essais ciblés réussis avec FastAPI et SQLite temporaires, à partir de [test_gantt_apply.py](../../../tests/test_gantt_apply.py). Deux projets fictifs amorcés par le service, avec ou sans dates sur PDR et CDR. Création, relecture, modification à +2 jours ouvrés, retrait et contrôle de l’absence du lien. Doublon, cycle et auto-lien refusés en simulation. Le troisième essai caractérise le refus de priorité à l’application.
- **Rapprochement** – les états et simulations de ces deux projets ont été rejoués dans l’interface. Les mesures de densité utilisent séparément 14 jalons tous datés. Les captures et scripts sont temporaires, sous `D:\temp\audit-kiara-gantt-091226-6831`.
- **Limites** – aucun accès au portail authentifié, au client Windows natif installé ou à des données réelles. GanttProject n’a pas été relancé. Ni test avec utilisateurs, ni certification WCAG, ni recette exhaustive des échanges, calculs, droits ou rapports. Le code de Kiara et les deux éditions installées sont inchangés.
- **Outillage** – les deux demandes de repérage en lecture seule confiées à OpenCode ont échoué sans diagnostic exploitable. Les vérifications ont été reprises directement dans les sources et les essais isolés. La recherche de règles OpenViking n’était pas exposée dans cette session.

## 5. Contrôle de la maquette

Le parcours a été rejoué en clair et sombre à 1280 × 720, 1920 × 1080 et 2560 × 1440. Les six configurations montrent les 14 jalons et les deux tâches de démonstration sans défilement horizontal. Cette vue isole le diagramme en mode Gantt, sans la fenêtre complète du Bureau.

Les essais couvrent Relier puis choix de la cible, Ctrl+clic, correction du décalage à +2 jours, application locale, retrait depuis Liens, paire sans date, Alt+Entrée, Échap, retour du focus et annulation. À 720p, le double-clic sur un losange et une barre, l’inversion et l’annulation du retrait ont aussi été vérifiés. Ces résultats concernent uniquement [la maquette](maquette.html).
