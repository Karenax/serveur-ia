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
# puis, hors dépôt, avec le Chrome du poste piloté par Playwright :
node toolchain/preuve-e13/captures.cjs   # trois captures et mesures.txt
node toolchain/preuve-e13/ax.cjs         # arbre accessible dans arbre-accessible.json
```

Les captures et les relevés sont sous `toolchain/preuve-e13/` (`editeur-1280x720.png`,
`editeur-1920x1080.png`, `editeur-2560x1440.png`, `mesures.txt`,
`arbre-accessible.json`), hors dépôt. Contrôle de transport : le serveur Playwright MCP
n'est pas configuré sur ce poste (`~/.codex/config.toml` n'a pas d'entrée `playwright`) ;
les captures sont donc prises par Playwright en ligne de commande, pas par MCP. NVDA n'est
pas installé : ce qui est relevé est **l'arbre que le navigateur expose aux technologies
d'assistance** (protocole DevTools), pas un lecteur d'écran joué.

### 4.2 Mesures relevées

| Résolution | Largeur de page | Hauteur de page | Débordement horizontal | Lignes de table | Chronologie |
| --- | --- | --- | --- | --- | --- |
| 1280 × 720 | 1280 px pour 1280 | 1211 px pour 720 | non | 7 | présente, sous la ligne de flottaison |
| 1920 × 1080 | 1920 px pour 1920 | 1139 px pour 1080 | non | 7 | présente, visible après défilement court |
| 2560 × 1440 | 2560 px pour 2560 | 1440 px pour 1440 | non | 7 | présente, entièrement visible |

Aucune largeur fixe ne déborde aux trois tailles, et le défilement interne de la table reste
de 346 px. La page de l'éditeur dépasse la hauteur de l'écran en 720p et 1080p : c'est le
défilement de la page, pas un débordement de la table.

### 4.2 bis Arbre accessible

Relevé du 25 novembre 2026 sur la même page, à 1920 × 1080 : 487 nœuds exposés.

| Élément | Relevé |
| --- | --- |
| table des tâches | `treegrid` nommé « Tâches du planning », légende lue, 15 lignes, 7 en-têtes de colonne, 49 cellules |
| éléments interactifs sans nom accessible | 0 |
| titres | 1 (`h1` « Planning du projet », ajouté à la page de capture) |
| régions | `main`, deux `region`, une `status` |
| erreurs de page pendant le relevé | 0 |

Ce relevé a corrigé la page de capture elle-même : elle n'importait pas la feuille
`styles/app.css` du portail, donc la légende prévue invisible du tableau s'affichait, et elle
n'avait aucun titre de page. Les deux sont réparés ; les captures ci-dessus sont refaites
après correction.

### 4.3 Constats visuels

| Niveau | Constat | Preuve | Suite proposée |
| --- | --- | --- | --- |
| P2 | En 1280 × 720, la barre d'actions (trois rangées de boutons) occupe le bas de l'écran et la chronologie n'apparaît qu'après défilement | `editeur-1280x720.png` | replier les actions secondaires dans le menu « Outils du planning » sous 1440 px de large, ou compacter la barre |
| P3 | En 2560 × 1440, les libellés du zoom de chronologie se chevauchent : « Semaine » est partiellement recouvert par son état actif | `editeur-2560x1440.png` | donner une largeur minimale au bouton actif |
| P3 | En 2560 × 1440, un second bouton « Aujourd'hui » apparaît tronqué à gauche de la rangée de zoom, et celui de droite est coupé par le bord | `editeur-2560x1440.png` | hypothèse : positionnement absolu dépendant du conteneur de l'application ; à revérifier dans l'écran complet avant correction |

Ces constats portent sur l'éditeur monté seul ; les deux P3 touchent des éléments positionnés
par rapport à leur conteneur, donc **à confirmer dans l'écran complet** avant d'être traités
comme des défauts du produit. Deux mesures de la sonde nuancent le troisième constat : les
boutons « Aujourd'hui », « Recharger le planning » et « Colonnes » finissent exactement au
bord droit de la fenêtre et ne sont pas coupés ; la page de capture n'a simplement pas la
marge latérale de l'application. Un lecteur d'écran réel (NVDA) reste non joué : la carte E13
n'est pas close sur ce point, même si l'arbre accessible est relevé et sans nom manquant.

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
| P3 | Aucun lecteur d'écran réel : captures aux trois résolutions et arbre accessible relevé depuis le 25 novembre 2026 (§4), mais NVDA n'est pas installé sur ce poste | E13, reste à jouer |

## 7. Ce que la recette ne prouve pas

- L'ouverture réelle des fichiers exportés par GanttProject : elle reste manuelle (réserve J2).
- L'écriture serveur depuis l'écran : elle dépend de la base et des droits réels, testés côté
  Python mais pas parcourus ici.
- La conformité WCAG 2.2 AA complète : seuls les points du §3 sont couverts.
- Le rendu sur le portail privé isolé : le préfixe de portail est testé, pas le déploiement.

## 8. Refonte de l'éditeur (branche `kiara/refonte-gantt-lots-0-2`, 26 novembre 2026)

Plan : `refonte-editeur/PLAN.md` (ZIP de la passation). Lots 0 à 8 réalisés ; chaque lot a
sa recette. Toutes les captures et journaux sont hors dépôt sous
`D:\KRecette\refonte-gantt-lots0-2/` (`captures-avant`, `captures-apres`, `captures-lots36`,
`captures-lots78` avec `recette.json`).

### Résultats par lot

| Lot | Résultat | Preuve |
| --- | --- | --- |
| 0–2 | Défauts 4.0.27 reproduits puis corrigés : axe visible avec 8 jalons sans date à 1280×720, `tâche_3` finit le 30/12 avec flèche ancrée ; arborescence à gauche et calendrier à droite sur les mêmes lignes, commandes au-dessus de la grille | 351 tests verts ; captures `captures-apres` ; alignement mesuré à 0 px après défilement, zoom, filtre, repli (`verifier-alignement.cjs`) |
| 3–6 | Aperçu fiable (réponses périmées ignorées, garde double-clic, Échap rend le focus) ; création tâche/jalon/groupe, placement au clic, plage tracée ; gestes barre avec seuil et badge de dates ; liens tirés aux poignées, cycle refusé sans envoi | `GanttLot3.test.tsx` (8), `GanttLots456.test.tsx` (13) ; recette `captures-lots36/recette.json` |
| 7 | Référence figée affichée sur la même ligne (barre fantôme + badge d'écart « +3 j » après déplacement) ; chemin critique surligné avec marges ; charge tracée sur la même échelle que le diagramme (alignement 140 px = 140 px) ; coûts masqués sans la faculté ; la mesure de performance est remplacée par la contre-recette ci-dessous | `GanttLot7.test.tsx` (9) ; recette `captures-lots78/recette.json` (scénarios `reference`, `cheminCritique`, `charge`, `performance`) |
| 8 | Annulation publiée rejouée (apply → undo → état initial restauré, révisions 1→2→3) ; aller-retour `.gan` : 33 tests backend verts dont idempotence et réimport sans doublon ; captures clair/sombre à 1280×720, 1920×1080, 2560×1440 | `captures-lots78` (F1/F2, E-*) ; `pytest tests/gantt/test_gan_roundtrip.py test_gan_mapping.py test_gan_writer.py` |

### Conditions de la mesure initiale (lot 7.5)

La première recette utilisait un moteur fictif en page. Le script a atteint le délai
d'attente de l'aperçu sur une barre de groupe et les chiffres publiés diffèrent du
journal remis. Les relevés corrigés figurent dans la contre-recette ci-dessous.

### Quatre résultats de qualification (lot 8)

| Surface | Résultat | Statut |
| --- | --- | --- |
| Recette web (fixture locale) | Parcours joués de bout en bout avec moteur fictif en page, captures aux 3 résolutions × 2 thèmes | **fait** (preuve ci-dessus) |
| Fichiers natifs `.gan` | Aller-retour différentiel idempotent, réimport identique sans doublon (33 tests backend) | **fait au niveau moteur** ; l'ouverture dans GanttProject 3.3.3330 reste à jouer manuellement par Fred |
| Mode hors ligne / transfert local | Composants et tests existants (`LocalProjectTransfer`, `localSession`) non modifiés par la refonte | à rejouer sur profil fictif |
| Portail authentifié + client Windows | Non exécuté ici : pas de portail déployé ni de client installé sur ce poste | **à rejouer par Fred** (parcours décrit dans `refonte-editeur/PLAN.md` lot 8.1) |

Environnement consigné : Kiara 4.0.27, branche `kiara/refonte-gantt-lots-0-2` (commits
`3ac2e69`, `59c1cda` et suivants), Node 24 (toolchain), Python 3.12.14 (toolchain agent),
Chromium Playwright (`client-qwen/browser_test_support.cjs`), Windows, 26 novembre 2026.

### Contre-recette après corrections — 27 novembre 2026

- **Fiche projet.** Pilotage → Planning ouvre le diagramme. À 1280 × 720, les huit
  jalons et l'axe sont visibles. Les centres des lignes restent alignés. Placement
  d'un jalon au clavier, aperçu en losange et annulation sans écriture.
- **Copie du 0753.** Le vrai moteur importe cinq lignes et trois liens. Dans
  l'aperçu, `tâche_0` indique 26/11 → 27/11 et `tâche_3` finit le 30/12. Le tableau,
  les barres et le détail concordent. Enregistrement, téléchargement `.gan` et
  annulation rejoués sur une base isolée. Un nouveau jalon est visible avant
  application. La référence enregistrée côté serveur reste visible après
  rechargement avec ses dates figées.
- **Grand planning.** Jeu de 525 lignes et 1 000 liens, navigateur Chromium à
  1280 × 720, serveur Vite et simulation FastAPI locale. Chargement 648 ms. Sur
  cinq déplacements d'une tâche éditable, médiane de réponse visuelle 55 ms
  (52 à 136 ms) et médiane de simulation jusqu'à l'aperçu prêt 700 ms (554 à
  790 ms). Le premier mouvement dépasse la cible de 100 ms sur ce relevé.
- **Preuves.** Captures depuis le shell projet réel avec services annexes simulés,
  clair et sombre à 1280 × 720, 1920 × 1080 et 2560 × 1440. Captures, mesures
  et journaux sous `D:/KRecette/contre-recette-gantt-20261127`. Vitest 361 tests
  réussis sans erreur, TypeScript et build réussis, 181 tests serveur ciblés réussis.
