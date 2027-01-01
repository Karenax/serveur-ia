# Qualité UX/UI permanente de Fred

Installation du 22 octobre 2026, portée du dépôt `D:\Serveur IA` et de ses
sous-dossiers. Les autres projets ne reçoivent pas automatiquement ces règles locales.
Playwright MCP est configuré au niveau utilisateur et peut servir aux autres projets.

## Fonctionnement courant

Depuis le 18 novembre 2026, le client Windows et le web privé sont les surfaces
de travail actives. Les recettes visuelles de bureau utilisent 1280 × 720,
1920 × 1080 et 2560 × 1440. Codex définit les scénarios et assure l’analyse.
L’agent Terra manipule le navigateur ou le bureau, prend et examine les captures
à la taille cible après stabilisation
de l’interface. Le travail sur mobile et sa qualification
sont reportés jusqu’à une demande explicite de reprise.

Le client utilise HTML/CSS/JavaScript sans framework UI et des variables
clair/sombre dans `client-qwen/ui.css`. Le portail et le client reprennent
Segoe UI, la police de Serveur IA, avec la police système en secours. Le réglage
**Police des conversations** personnalise le texte des échanges et du correcteur.
Android réutilise les sources du client via
`client-android/scripts/Prepare-Assets.py`, avec `mobile-ui/android.css`. La console
est dans `lanceur/web`. Les tests UI existants et Playwright 1.62.1 sont conservés.

Les petites corrections demandent des vérifications proportionnées. Sur « audit UX
complet », vérifier les parcours accessibles, le clavier et les états, fournir un
rapport P0–P3 et vérifier les corrections demandées.
L'installation elle-même n'est pas une refonte ni un audit complet de Fred.

## Contrôle automatique léger

Depuis la racine :

```powershell
npm.cmd --prefix client-qwen run ux:check
npm.cmd --prefix client-qwen run ux:check:all
npm.cmd --prefix client-qwen test
```

La première commande examine les sources frontend modifiées, indexées et nouvelles.
La seconde examine toutes les sources du périmètre. `npm test` exécute les cinq suites
UI existantes puis le contrôle léger via `posttest`. Aucune dépendance applicative
supplémentaire. `run-check.cjs` choisit `PYTHON_EXE`, le Python du projet, puis Python
>= 3.10 dans le PATH ; en son absence, il signale explicitement le contrôle non fait.

Le script Python standard `maintenance/ux_check.py` produit des avertissements
fichier:ligne : textes techniques visibles, textes longs, terminologie configurable,
quelques problèmes statiques d'accessibilité, transitions CSS et blocs HTML identiques
à examiner. Il accepte des chemins explicites et `--json`. Exemple :

```powershell
node maintenance/ux-ui/run-check.cjs client-qwen/chat.html --json
```

Le périmètre et le seuil de longueur (180 caractères) sont dans `ux-check.json`.
Les fichiers ignorés par Git, tiers, tests et générés sont exclus. Les logs ne sont
pas considérés comme du texte UI ; les termes techniques de la console et des sections
API/diagnostic sont exemptés de cette seule règle. Leur accessibilité reste examinée.
Une exclusion locale `ux-ignore: raison explicite` sur la ligne ou la précédente
permet de documenter un faux positif. Ne pas en ajouter pour cacher un vrai défaut.

Ces contrôles sont heuristiques : ils ne résolvent pas toutes les interpolations JS,
les appels indirects, les composants React, les traductions ou les labels dynamiques.
La duplication repère seulement de grands blocs HTML identiques. Contrastes réels,
focus, clavier, reflow, nom accessible calculé et WCAG AA nécessitent le navigateur.
Les avertissements retournent 0, ne suppriment rien et ne bloquent pas la compilation.
Une erreur d'exécution du contrôle reste distincte d'une suspicion UX.

## Playwright MCP et validation après redémarrage

Configuration historique de l’installation : `C:\Users\karen\.codex\config.toml`,
section `mcp_servers.playwright`. Sur un autre profil Windows, utiliser le dossier
Codex courant et confirmer la déclaration avec `codex mcp get playwright --json`
avant de lancer une recette. Serveur `@playwright/mcp` **0.0.83** installé et verrouillé
hors application dans `C:\Users\karen\.codex\tools\playwright-mcp`. Node absolu,
Chrome existant, `--headless --isolated` : aucun profil Chrome personnel réutilisé.
Les artefacts par défaut vont dans `C:\Users\karen\.codex\cache\ux-ui-playwright`.
Le package embarque Playwright `1.64.0-alpha-1790635538000` ; les tests du projet
continuent d'utiliser leur version distincte 1.62.1.
