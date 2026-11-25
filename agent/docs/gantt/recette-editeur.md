# Recette de l'éditeur Gantt et de son accessibilité

Carte **GAN-E13** · Rédigé le 24 novembre 2026 après E01 à E12.

**Statut : recette automatisée verte, captures produites aux trois résolutions le
25 novembre 2026 ; lecteur d'écran réel toujours non joué.**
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

## 4. Trois résolutions, captures faites

### 4.1 Méthode

La page `agent/web/recette-e13.html` monte l'éditeur seul sur le planning fictif de
`fixtures.ts` (sept tâches et jalons, janvier à avril 2027) et répond aux deux routes de
l'éditeur dans `fetch` : aucune requête ne sort et aucune donnée réelle n'est lue. La colonne
latérale de l'application (258 px) est représentée par un aplat neutre, pour que la largeur de
travail soit la vraie. La page n'est pas une entrée de construction : `vite build` ne produit
que `index.html` et `dist/` ne contient aucun fichier `recette`.

```bash
cd agent/web
../toolchain/node/node.exe node_modules/vite/bin/vite.js --port 5179 --strictPort
# puis, pour chaque taille, avec le Chromium du poste :
chrome --headless=new --hide-scrollbars --window-size=1280,720   --virtual-time-budget=9000 --screenshot=.../editeur-1280x720.png   "http://127.0.0.1:5179/recette-e13.html"
```

Les captures sont sous `toolchain/preuve-e13/` (`editeur-1280x720.png`,
`editeur-1920x1080.png`, `editeur-2560x1440.png`), hors dépôt. Contrôle de transport : le
serveur Playwright MCP n'est pas configuré sur ce poste (`~/.codex/config.toml` n'a pas
d'entrée `playwright`) ; les captures ont donc été prises au navigateur piloté en ligne de
commande, pas par MCP, et l'arbre accessible n'a pas été inspecté.

### 4.2 Mesures relevées

| Résolution | Largeur de page | Hauteur de page | Débordement horizontal | Lignes de table | Chronologie |
| --- | --- | --- | --- | --- | --- |
| 1280 × 720 | 1264 px pour 1264 | 1253 px pour 625 | non | 7 | présente, sous la ligne de flottaison |
| 1920 × 1080 | 1904 px pour 1904 | 1182 px pour 985 | non | 7 | présente, visible après défilement court |
| 2560 × 1440 | 2544 px pour 2544 | 1366 px pour 1345 | non | 7 | présente, entièrement visible |

Aucune largeur fixe ne déborde aux trois tailles. La page de l'éditeur dépasse la hauteur de
l'écran en 720p et 1080p : c'est le défilement de la page, pas un débordement de la table
(367 px de hauteur de tableau, défilement interne).

### 4.3 Constats visuels

| Niveau | Constat | Preuve | Suite proposée |
| --- | --- | --- | --- |
| P2 | En 1280 × 720, la barre d'actions (trois rangées de boutons) occupe le bas de l'écran et la chronologie n'apparaît qu'après défilement | `editeur-1280x720.png` | replier les actions secondaires dans le menu « Outils du planning » sous 1440 px de large, ou compacter la barre |
| P3 | En 2560 × 1440, les libellés du zoom de chronologie se chevauchent : « Semaine » est partiellement recouvert par son état actif | `editeur-2560x1440.png` | donner une largeur minimale au bouton actif |
| P3 | En 2560 × 1440, un second bouton « Aujourd'hui » apparaît tronqué à gauche de la rangée de zoom, et celui de droite est coupé par le bord | `editeur-2560x1440.png` | hypothèse : positionnement absolu dépendant du conteneur de l'application ; à revérifier dans l'écran complet avant correction |

Ces constats portent sur l'éditeur monté seul ; les deux P3 touchent des éléments positionnés
par rapport à leur conteneur, donc **à confirmer dans l'écran complet** avant d'être traités
comme des défauts du produit. Le lecteur d'écran réel (NVDA) reste non joué : la carte E13
n'est pas close sur ce point.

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
| P3 | Aucun lecteur d'écran réel : les captures des trois résolutions sont faites depuis le 25 novembre 2026 (§4) | E13, reste à faire |

## 7. Ce que la recette ne prouve pas

- L'ouverture réelle des fichiers exportés par GanttProject : elle reste manuelle (réserve J2).
- L'écriture serveur depuis l'écran : elle dépend de la base et des droits réels, testés côté
  Python mais pas parcourus ici.
- La conformité WCAG 2.2 AA complète : seuls les points du §3 sont couverts.
- Le rendu sur le portail privé isolé : le préfixe de portail est testé, pas le déploiement.
