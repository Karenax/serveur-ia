# Qualification du chantier Gantt (GAN-I01)

Batterie de régression inter-lots : ce que la suite locale rapide couvre, ce que la
suite exhaustive ajoute, et les cas limites qui restent des constats plutôt que des
échecs silencieux.

Relevés du 25 novembre 2026, sur le poste de Fred (Windows 11, 32 cœurs, Python 3.12.14,
Node 24.22.3), checkout `main` de `D:\Serveur IA`.

## Deux suites, deux usages

| Suite | Commande | Relevé | Usage |
| --- | --- | --- | --- |
| locale rapide | `cd agent && PYTHONIOENCODING=utf-8 ../toolchain/agent-python/Scripts/python.exe -m pytest tests/gantt -q -p no:cacheprovider` | 555 tests en 9,3 s | à chaque modification du moteur, du contrat ou des échanges |
| locale rapide, interface | `cd agent/web && npx vitest run src/components/gantt src/lib/gantt` | 327 tests, 38 fichiers, 47 s | à chaque modification d'un écran ou d'une projection |
| exhaustive serveur | `cd agent && … -m pytest tests/gantt tests/test_gantt_*.py tests/test_project_planning*.py -q` | 939 tests en 169 s | avant commit de lot, et pour la recette de livraison |
| client relais et écran hors ligne | `cd client-qwen && … -m pytest test_gantt_routes.py test_gantt_local.py test_planning_local_screen.py -q` puis `node test_planning_local_ui.cjs` | 37 tests Python, 10 tests d'écran en jsdom | avant commit touchant `gantt_*` ou `planning_local*` |
| assistant du lanceur | `cd lanceur && … -m unittest test_hermes_tools test_hermes_inference test_hermes_codex_compat test_hermes_conversations test_agent_gateway test_agent_service` | 67 tests | avant commit touchant le registre d'outils |
| types | `cd agent/web && npx tsc -b` | aucune erreur | à chaque modification TypeScript |
| sources | `python maintenance/check_sources.py` | 1 285 fichiers Python, 147 JavaScript et 100 PowerShell analysés, `passed: true` | avant commit touchant le dépôt |
| textes d'interface | `npm --prefix client-qwen run ux:check:all` | 96 fichiers, 2 avertissements hors Gantt (`lanceur/web/workspace.js`), aucun sur `agent/web/src/components/gantt` ni sur l'écran du planning hors ligne | avant commit touchant le web |

La suite exhaustive ajoute les vingt-deux modules de premier niveau (`test_gantt_access`,
`test_gantt_apply`, `test_gantt_export_api`, `test_gantt_format_import_api`,
`test_gantt_full_import`, `test_gantt_integration`, `test_gantt_legacy_paths`,
`test_gantt_models`, `test_gantt_performance`, `test_gantt_remote_exchange`,
`test_gantt_report_jobs`, `test_gantt_resource_scenarios`, `test_gantt_simulation`,
`test_project_planning_gantt_migration`, `test_project_planning_archive`…) : routes,
droits, import complet, échanges distants, exports en tâche de fond et migrations.

## Ce que la batterie couvre

| Domaine | Où | Ce qui est prouvé |
| --- | --- | --- |
| modèles legacy et migrations | `tests/test_gantt_models.py`, `tests/test_project_planning_gantt_migration.py` | installation additive, refus d'intégrité, sauvegarde avant migration |
| calcul | `tests/gantt/test_scheduler.py`, `test_graph.py`, `test_intervals.py` | chaînes, diamants, cycles, contraintes, idempotence |
| CRUD et droits | `tests/test_gantt_access.py`, `test_gantt_apply.py` | trois rôles, portée projet, transactions, rejeu |
| import et export | `tests/gantt/test_gan_*.py`, `test_gantt_full_import.py` | `.gan`, CSV, iCalendar, MS Project, aller-retour |
| rapports | `tests/gantt/test_gantt_pdf.py`, `test_gantt_html.py`, `test_gantt_images.py` | contenu, empreintes, pagination, images |
| collaboration et fichiers | `tests/test_gantt_remote_exchange.py`, `test_gantt_report_jobs.py` | échanges, statuts, refus, reprise |
| IA | `tests/test_gantt_assistant_*.py`, `test_gantt_resource_scenarios.py` | lecture tracée, simulations, propositions signées |
| archives | `tests/test_project_planning_archive.py` | aller-retour, huit refus, section Gantt signée |
| intégration inter-lots | `tests/test_gantt_integration.py` (10 tests) | parcours de bout en bout : témoin refusé pour cycle, calcul, simulation, export `.gan` relu, rapports, périmètre d'import |
| migration et retour | `tests/test_gantt_migration_retour.py` (5 tests) | sauvegarde, migration, écritures post-bascule, restauration comparée, interruptions |
| charge | `tests/test_gantt_performance.py` (6 tests) | plafonds p95, refus de saturation, révision conservée |

## Cas limites ajoutés par ce lot

| Cas | Test | Résultat |
| --- | --- | --- |
| grand fichier `.gan` | `tests/gantt/mesure_performance.py`, `test_gantt_performance.py` | 500 tâches : 124 540 octets, import 28 ms |
| grand graphe | `tests/gantt/test_graph.py` (`test_graphe_profond_sans_epuiser_la_pile`), `tests/gantt/test_properties.py` | graphe profond sans épuiser la pile, bornes à 2 000 tâches |
| saturation | `test_saturation_du_contrat_refusee_avec_message`, `test_saturation_de_simulation_laisse_la_revision_intacte` | refus avant écriture, empreinte de la révision conservée |
| panne du serveur | `tests/test_gantt_report_jobs.py` | travail interrompu passé en échec puis repris, échec à code stable, fichier expiré non téléchargeable, nombre de travaux borné |

## Décision : le témoin A08 ne porte plus de lien de groupe

`tests/gantt/contrat/instantane-temoin.json` déclarait deux liens, dont
`t-groupe → t-lot` : un groupe vers son propre enfant, donc un cycle avec la
hiérarchie. Le témoin n'était donc pas calculable, alors qu'un témoin de contrat
doit pouvoir être rejoué.

La question posée était de savoir si la référence écrit un tel lien. Vérification
faite sur les **84 fichiers `.gan`** du corpus, lus par notre propre lecteur : deux
groupes, **aucun** lien d'un groupe vers son enfant, dans aucun fichier. Le lien
venait donc du témoin écrit à la main, pas de GanttProject.

Le témoin est corrigé : il garde son lien entre deux tâches sœurs (`t-lot → t-jalon`)
et plus celui du groupe. `tests/test_gantt_integration.py` calcule désormais le témoin
tel quel, et atteste le refus du moteur sur le lien fautif par un cas construit dans
le test, pour que la règle de graphe reste prouvée sans garder un témoin cassé.
`tests/gantt/contrat/recette_domaine.py` attend un lien et passe ses 26 tests.

## Échecs non silencieux

- Un test en échec arrête la suite (`-q` sans `--maxfail` garde le code de sortie non nul) ;
  les scripts de lot lisent le code de sortie, pas seulement la dernière ligne.
- `tests/test_kiara_auth.py` échoue à la collecte hors de son environnement
  (`ModuleNotFoundError: kiara_shared`), indépendamment du Gantt : la suite exhaustive
  du chantier cible ses fichiers, pas `pytest tests` entier.
- Les deux suites d'interface hors Gantt qui avaient échoué passent isolément :
  `ProjectNavigation.test.tsx` et `WorkspaceShell.test.tsx` donnent 72 tests verts en
  23,7 s quand on les lance ensemble. Le `vitest run` complet, lui, n'a pas été mené à
  terme dans cet environnement : la commande ne rend pas la main dans le temps borné.
  Ce n'est pas un résultat, et aucune suite n'est déclarée verte à sa place.

## Reproductibilité

Les chemins d'outils sont ceux du dépôt : `toolchain/agent-python/Scripts/python.exe`
et `toolchain/node`. Les tests n'écrivent ni dans `data/` ni hors du répertoire
temporaire ; les preuves qui doivent être conservées vont sous `toolchain/preuve-*/`,
gitignoré.
