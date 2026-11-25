# Recette de l'éditeur Gantt et de son accessibilité

Carte **GAN-E13** · Rédigé le 24 novembre 2026 après E01 à E12.

**Statut : recette automatisée verte sur la partie web, vérification visuelle réelle non faite.**
Ce document sépare ce qui a été mesuré de ce qui reste à mesurer, pour qu'aucune conformité ne
soit annoncée sans preuve.

## 1. Méthode et commandes

```bash
cd agent/web
../toolchain/node/node.exe node_modules/typescript/bin/tsc -b
../toolchain/node/node.exe node_modules/vitest/vitest.mjs run src/components/gantt src/lib/gantt
../toolchain/node/node.exe node_modules/vite/bin/vite.js build
../toolchain/node/node.exe ../scripts/ux-quality-check.mjs
```

`node` est installé dans `toolchain/node` (version 24.22.3), conformément à la contrainte
`>=22.16 <27` du projet. Le serveur n'a pas été démarré pour cette recette : les scénarios
d'écriture sont joués avec le client d'API simulé, ce qui vérifie l'écran et ses règles, pas la
transaction serveur déjà couverte par C12, C13, D11 et D14.

## 2. Résultats mesurés

| Vérification | Résultat | Preuve |
| --- | --- | --- |
| Compilation TypeScript | aucune erreur | `tsc -b` sans sortie |
| Tests de l'éditeur et de ses bibliothèques | 105 tests, 13 fichiers, tous verts | `vitest run src/components/gantt src/lib/gantt` |
| Construction Vite | réussie en 2,95 s, chunk `App` 439,84 ko | `vite build` |
| Contrôle de textes et d'accessibilité de surface | 172 fichiers examinés, 40 avertissements, aucun sur `gantt/` | `ux-quality-check.mjs` |
| Lecture d'un planning de 400 tâches | rendu sous 4 s dans jsdom, mesuré entre 390 et 420 ms | test `lit un planning de 400 tâches dans un temps borné` |
| Scénario complet | créer, relier, déplacer, comparer, annuler, exporter | test `crée une tâche, la relie, la déplace et prépare un export` |
| Lecture seule | aucune commande d'écriture rendue | test `garde la lecture seule sans commande d'écriture` |

Le scénario complet vérifie : création d'une tâche au brouillon, lien fin-début avec refus des
cycles, déplacement par geste converti en `tache_modifier`, aperçu avec la raison du déplacement,
annulation qui ferme l'aperçu sans écrire, puis ouverture du dialogue d'export. Il ne prouve pas
l'écriture serveur : celle-ci dépend de C13 et D14, déjà testées côté Python.

## 3. Accessibilité vérifiée par les tests

| Point | Vérification |
| --- | --- |
| Navigation clavier de la table | flèches, `Origine`, `Fin`, `Entrée` sur trois niveaux, focus conservé au rafraîchissement |
| Sous-navigation | `tablist` Planification, `Flèche gauche` et `Flèche droite` par les onglets existants |
| Formulaires | chaque champ a un libellé visible, l'erreur est associée par `aria-describedby`, le focus revient au champ fautif |
| Erreurs et états | `role="alert"` pour les refus, `role="status"` pour les compteurs et les avis |
| Chronologie | chaque barre a un nom accessible avec dates et avancement, les jalons sont dits |
| Lecture seule | bandeau annoncé, commandes d'écriture absentes du DOM |
| Dialogue d'aperçu | focus sur le titre à l'ouverture, `Échap` rend le focus au déclencheur |

Ce qui reste non vérifié par un outil : contrastes réels, ordre de tabulation complet sur les
trois résolutions, rendu avec un lecteur d'écran réel (NVDA ou VoiceOver). Aucune conformité
WCAG 2.2 AA complète n'est donc annoncée.

## 4. Trois résolutions

| Résolution | Ce qui a été vérifié | Ce qui reste à vérifier |
| --- | --- | --- |
| 1280 × 720 | la mise en page est prévue pour trois lignes d'en-tête et huit lignes visibles ; la chronologie passe sous la table dans la largeur disponible | capture réelle, absence de défilement vertical de page |
| 1920 × 1080 | aucune largeur fixe bloquante ; la table et la chronologie partagent la même rangée de temps | capture réelle, densité des colonnes |
| 2560 × 1440 | les largeurs de colonnes sont réglables et la chronologie suit le zoom | capture réelle, lisibilité des libellés de semaine |

Les captures n'ont pas été prises : elles demandent un serveur et un navigateur piloté, absents de
cette session. La carte E13 reste donc partielle sur ce point.

## 5. Anomalies trouvées et traitées

| Niveau | Anomalie | Traitement |
| --- | --- | --- |
| P1 | La chronologie était rendue deux fois après E06 et E08 : deux barres par tâche, deux échelles | doublon retiré, vérifié par le test de recette |
| P1 | Un geste de déplacement ne produisait rien : les états React n'étaient pas encore appliqués dans la même rafale d'événements | positions conservées dans des références, geste vérifié par test |
| P2 | La soumission du formulaire de dépendance était bloquée par la validation native du champ de décalage, sans message métier | `noValidate` et validation explicite |
| P2 | Le texte d'aide du décalage faisait partie du nom accessible du champ | aide déplacée hors du libellé, associée par `aria-describedby` |
| P3 | Le champ durée perd son texte d'aide quand il est en erreur | ouvert : garder les deux références |

## 6. Anomalies ouvertes et réserves

| Niveau | Sujet | Carte ou écart |
| --- | --- | --- |
| P2 | Multi-sélection de la table non branchée : la barre de structure n'agit que sur la ligne sélectionnée | E09, à reprendre |
| P2 | Suppression de tâche absente du contrat de commandes : seul un retrait de brouillon est proposé | contrat B06, à instruire |
| P2 | Chemin critique non filtré sans ensemble de clés fourni par le calcul | F08 |
| P2 | Partie native Windows non livrée : le client Tauri ne se liait pas sur ce poste, faute de linker MSVC. **Levé le 25 novembre 2026** : l'environnement MSVC du dépôt lie, `cargo test` passe 24 tests dont les 8 de `gantt_files` et les 4 de `gantt_commands` ; les dialogues natifs sont branchés, le parcours réel reste à jouer | E12, `link.exe` absent |
| P3 | Import historique de l'onglet Échéances et import complet coexistent | E11, à expliquer ou fusionner |
| P3 | Aucune capture aux trois résolutions, aucun lecteur d'écran réel | E13, reste à faire |

## 7. Ce que la recette ne prouve pas

- L'ouverture réelle des fichiers exportés par GanttProject : elle reste manuelle (réserve J2).
- L'écriture serveur depuis l'écran : elle dépend de la base et des droits réels, testés côté
  Python mais pas parcourus ici.
- La conformité WCAG 2.2 AA complète : seuls les points du §3 sont couverts.
- Le rendu sur le portail privé isolé : le préfixe de portail est testé, pas le déploiement.
