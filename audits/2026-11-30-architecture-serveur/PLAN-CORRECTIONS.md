# Plan de corrections de l’architecture serveur Kiara

1er décembre 2026 · Audit `29c4956` · Référence de travail `0788679` et Kiara 4.0.33

Le serveur conserve le service Projets et ses bases SQLite, la passerelle du lanceur et les moteurs dans leurs processus dédiés. Les premiers lots portent sur l’exposition directe de Strata, l’identification des composants livrés et la reprise de Projets. Les changements de concurrence et les refactorings suivent les preuves de fonctionnement et de restauration.

Le périmètre couvre les sept briques de l’[audit d’architecture](RAPPORT.md). Le [plan de sécurité](../2026-11-30-audit-securite-complet/PLAN-INTEGRATION.md) porte les changements communs sur l’accès LAN, la récupération portable, les sessions et les entrées réseau. Réutiliser ses changements et ses preuves lorsque les deux plans couvrent le même parcours. Les rôles indiqués ci-dessous désignent les composants ou responsabilités concernés.

## Ordre des travaux

| Lot | Priorité d’exécution | Prérequis | Condition de clôture |
| --- | --- | --- | --- |
| 0 · Exposition réseau | Immédiat. P0 si accès direct sans authentification confirmé | Inventaire local en lecture seule et client LAN de recette autorisé | Accès direct fermé ou authentifié et chiffré, avec état vérifié après redémarrage |
| 1 · Livraison Strata | P1, en parallèle du diagnostic du lot 0 | Identification du couple serveur HTTP et moteur | Artefacts identifiés et contrat de chat validé sur le paquet exact |
| 2 · Démarrage de Projets | P1, livrable indépendamment | Recette de démarrage isolée | Un processus Uvicorn, un propriétaire ERP et comportement des aperçus documenté |
| 3 · Migrations et retour | P1, avant toute modification de schéma | Lot 2 | Migration reprise après interruption et retour avec les données de recette |
| 4 · Planning Gantt | P1 pour l’intégrité et le rejeu | Lot 3 pour le nouvel index | Éditeur et rapports cohérents, imports bornés et rejeu sûr |
| 5 · Capacité et données dérivées | P1 pour les mesures et la maîtrise des entrées. Optimisations sur preuve | Mesures avant changement. Lot 3 avant changement SQLite | Budget par parcours, saturation prévisible et résultat comparatif |
| 6 · Frontières Python | P2, par domaine | Recettes des parcours concernés | Droits et transactions équivalents entre façade, ERP et appels internes |
| 7 · Portail et Windows | P2, par parcours | Contrats des lots 4 et 6 pour les parcours touchés | Portail HTTPS, relais Windows et planning local validés |
| 8 · Compatibilité et entretien | P2, selon les conditions de décision | Inventaire pour les retraits. Lot 1 avant les travaux Strata | Retraits qualifiés et entretiens traçables |

## Lot 0 · Exposition réseau et accès direct à Strata

**Responsabilité · Lanceur, configuration Windows et exploitation.** Le diagnostic initial a identifié une redirection Windows du port 8080 vers le loopback et une clé API vide. La coupure du 1er décembre retire la redirection, la règle et l’écoute LAN. Le port direct est refusé depuis le serveur, et Strata répondait en boucle locale lors du contrôle de la coupure. Il reste à livrer le garde de réactivation et à vérifier les parcours autorisés depuis un poste client après redémarrage. [Preuve de la coupure](<D:/KRecette/arch-serveur-recette/strata-lan-coupure-verifiee-20261201.json>). [Configuration Strata](../../lanceur/base-strata.json#L56-L58) · [Contrat actuel de la console LAN](../../lanceur/local_network.py#L97) · [Lot réseau du plan de sécurité](../2026-11-30-audit-securite-complet/PLAN-INTEGRATION.md#lot-2--nas-inférence-lan-et-frontières-réseau)

1. Relever l’écoute, l’état de la redirection, la portée effective du pare-feu, la présence d’une clé sous forme booléenne et les consommateurs du mode LAN. Vérifier la connexion de base depuis le client de recette et établir la topologie distincte du loopback, du LAN, de WireGuard et de HTTPS via Cloudflare.
2. Désactiver la redirection si les usages passent par Kiara. Pour un usage LAN maintenu, utiliser un accès authentifié et chiffré, de préférence la passerelle Kiara sur le transport déjà prévu. Modifier ensemble la console, le script Windows et la validation de démarrage pour éviter le rétablissement du profil sans clé. Le contrôle doit couvrir tout bind non loopback ainsi que la redirection Windows d’une écoute locale.
3. Vérifier localement le chat, puis depuis un poste de recette les refus et les parcours autorisés. Rejouer après redémarrage. Vérifier aussi le portail HTTPS, WireGuard et la révocation en cours de réponse sur la passerelle.

**Retour.** En cas d’échec du profil LAN, conserver l’inférence locale et les accès Kiara existants, avec la redirection directe désactivée. Si une exposition non authentifiée est confirmée, traiter ce lot avant tout changement du moteur.

## Lot 1 · Provenance et qualification de Strata

**Responsabilité · Lanceur et intégration du moteur.** `/v1/responses` existe dans le serveur Python référencé par la configuration. Le paquet CUDA 0.1.56 et le tag de l’application amont portent des révisions distinctes dans les preuves existantes. [Lancement du serveur Python](../../lanceur/runtime.py#L32) · [Route Responses](../../maintenance/2026-10-26-ram-verrouillee/avant/dependances/strata-0.1.43.1/source/serve/server.py#L5223) (copie conservée avant l’intervention du 26 octobre ; la source vendorisée `dependances/strata-0.1.43.1/source/serve/server.py` n’est pas versionnée) · [Provenance du paquet CUDA](https://github.com/Karenax/serveur-ia/blob/08185347475a50167a86313c3a3338d5ce338c04/maintenance/2026-11-03-rtx4080/split-windows/README.md#L6-L10)

1. Relever l’origine, la révision ou l’empreinte du serveur Python et de ses adaptations locales, ainsi que l’identifiant du build, l’empreinte du binaire CUDA, son runtime et le profil utilisé. Étendre le manifeste existant et conserver les références du dernier couple validé. Lorsqu’une correspondance source-build reste incertaine, consigner le périmètre vérifiable.
2. Qualifier le paquet exact en environnement isolé. Couvrir le démarrage, `/v1/chat/completions`, `/v1/responses`, le flux SSE terminal, l’annulation, les appels d’outils transmis à Kiara et une relance après interruption. Réutiliser les [tests passerelle](../../lanceur/test_gateway_responses.py) pour leurs assertions de contrat et ajouter la preuve intégrée sur le couple réel.
3. Documenter les événements `RESUME/REUSED` observables. Vérifier ce que contient le mode de diagnostic des requêtes et limiter sa collecte en exploitation aux données nécessaires. Consigner le temps de remise en service et les compteurs d’interruption disponibles.

**Clôture et retour.** Un tiers peut identifier le même couple à partir du manifeste et rejouer les contrôles avec des données fictives. Revenir au couple serveur Python, binaire et profil précédemment validé si le candidat échoue.

## Lot 2 · Contrat de démarrage du service Projets

**Responsabilité · Lanceur, FastAPI et ERP.** Uvicorn peut lire `WEB_CONCURRENCY` en l’absence d’un nombre de processus explicite. L’ERP prévoit un seul propriétaire pour la reprise des traitements. [Lancement Projets](../../lanceur/agent_service.py#L397) · [Reprise ERP](https://github.com/Karenax/serveur-ia/blob/da682e644f5acc8bdcfdfefa4f593c777aedeffd/agent/backend/app/db.py#L197) · [Configuration Uvicorn](https://github.com/Kludex/uvicorn/blob/main/uvicorn/config.py#L1998-L2000)

1. Passer `--workers 1` dans le lancement supervisé. Vérifier qu’un environnement hérité et un redémarrage du lanceur conservent cette propriété. Définir les réglages admis en exploitation, en test et en restauration. Refuser les contournements de test dans le profil normal tout en conservant la suspension explicite des workers pour les opérations de reprise.
2. Documenter que les jetons d’aperçu Gantt expirent et que le secret éphémère les invalide au redémarrage. Si la continuité d’aperçu au redémarrage devient un besoin, faire injecter par le lanceur un secret durable dédié et protégé. Tester la même révision, l’expiration, le changement de révision et la rotation de clé. [Jetons Gantt](../../agent/backend/app/services/gantt/access.py#L119)
3. Traiter un éventuel déploiement multiprocessus comme un changement d’architecture. Qualifier alors l’unicité des migrations et de la reprise des jobs, la cohérence des jetons et de l’anti-rejeu, ainsi que les écritures concurrentes d’exports.

**Clôture et retour.** Les tests couvrent démarrage normal, mode de reprise, jobs interrompus et refus des réglages incompatibles. Le retour s’effectue avec le lanceur précédent sur le même état de recette.

## Lot 3 · Migrations et restauration de Projets

**Responsabilité · Brain, ERP et sauvegardes.** Réutiliser le registre `schema_migrations`, les installateurs de domaine et `backup_sqlite`. Étendre la recette de migration partielle déjà présente. [Initialisation ERP](../../agent/backend/app/db.py) · [Sauvegarde SQLite](../../agent/app/db_support.py#L32) · [Recette Gantt de reprise](../../agent/tests/test_gantt_migration_retour.py) · [Lot de récupération portable](../2026-11-30-audit-securite-complet/PLAN-INTEGRATION.md#lot-1--sauvegardes-et-récupération-portable)

1. Constituer une base neuve de référence, des copies historiques représentatives et une copie de schéma partiellement migré. Associer aux bases les fichiers nécessaires aux parcours d’ouverture et les états de jobs utiles à la preuve. Prendre une sauvegarde cohérente au point de retour et en vérifier la lecture indépendante.
2. Extraire progressivement les étapes de `init_db()` avec un ordre déclaré par domaine. Pour chaque évolution, préciser la version de départ, la validation préalable, le moment de la sauvegarde, l’installation et la validation finale. Inscrire la version après réussite de l’étape. Déclarer explicitement la dépendance au schéma Gantt.
3. En recette, interrompre entre deux étapes, relancer deux fois, examiner intégrité, contraintes, références de fichiers, droits, révisions et reprise des travaux. Simuler une sauvegarde impossible et vérifier le refus de migrer. Faire réouvrir la génération précédente sur la copie restaurée. Couvrir création, mise à niveau, réexécution et retour avant d’évaluer un nouvel outillage de migrations.
4. Conserver les preuves acquises de copie secondaire, de récupération et de temps de restauration. Fred fixe la perte maximale à 48 heures. Il retire l’essai sous un autre compte ainsi que la gestion du NAS du périmètre de ces corrections.

**Clôture et retour.** La recette démontre ouverture des projets, documents, notes, planning et continuité des droits. Prévoir une fenêtre sans écritures pour la migration. Après réouverture des écritures, inventorier et préserver les opérations postérieures à la sauvegarde avant toute restauration de l’ancienne génération.

## Lot 4 · Intégrité du planning et échanges Gantt

**Responsabilité · ERP, moteur Gantt, portail et éditeur hors ligne.** L’import principal refuse déjà les fichiers de plus de 8 Mio. Le lecteur de diagnostic, les autres routes d’échange et les points d’entrée locaux restent à vérifier selon le même contrat. [Import principal](../../agent/backend/app/services/gantt/gan/import_service.py#L71) · [Journal d’application](../../agent/backend/app/services/gantt/apply.py#L71) · [Audit Gantt](bricks/gantt-planning.md)

1. Comparer les projections `legacy.py` et `projection.py` sur un même état de projet. Couvrir hiérarchie, jalons, calendriers, ressources, absences, dates, chemin critique, coûts et droits financiers. Corriger les écarts et partager les règles de projection communes, avec distinction documentée des champs spécifiques aux rapports.
2. Ajouter un reçu indexé et unique par projet et `request_id`, écrit dans la transaction de mutation. Reprendre les anciens reçus depuis l’historique sans réécrire les lignes immuables. Tester la reprise de l’indexation, le rejeu après redémarrage, la concurrence sur un même identifiant et le conflit sur un corps divergent. Une opération échouée doit laisser l’état métier et les reçus cohérents.
3. Tester la limite des `.gan` et le rejet des entrées incomplètes sur les parcours web, Windows et d’échange concernés. Employer des jeux fictifs aux limites de taille, puis compléter la recette de parité GanttProject 3.3.3330 avec jalons, ressources et calendriers. Vérifier aperçu, application, export, réouverture native et transfert depuis le hors ligne.
4. Décider si conserver l’original importé répond à un usage métier. Si oui, utiliser la bibliothèque documentaire du projet et borner le stockage, avec droits, reçu et reprise après échec. Sinon, documenter la capacité indisponible et conserver un comportement explicite pour les appelants historiques de `source_conservee`.
5. Programmer l’annulation multi-niveaux seulement après décision métier. Simuler une compensation de la révision choisie, contrôler la révision courante et refuser les dépendances devenues incompatibles. Examiner le verrou des exports inter-processus au moment d’une évolution du modèle d’exécution.

**Clôture et retour.** Deux envois identiques produisent un seul changement durable. L’export présente les mêmes résultats métier que l’éditeur pour le jeu commun. La recette de retour utilise les données et le paquet validés au lot 3.

## Lot 5 · Mesures de charge, budgets et index EG2

**Responsabilité · Lanceur, Projets et exploitation.** La passerelle transfère déjà les corps par blocs de 64 Kio. Workspace dispose de mesures de verrou et de transaction. [Passerelle](../../lanceur/agent_gateway.py#L185) · [Métriques Workspace](../../lanceur/workspace.py#L240) · [Résolution du chemin EG2](../../agent/app/services/eg2_memory.py#L61)

1. Relever une référence avec un seul client puis avec plusieurs, pendant un import, une sauvegarde et une réponse en cours. Mesurer p50 et p95 des parcours, occupation des connexions, mémoire, attente de verrou, durée des transactions, erreurs SQLite et taille du journal. Pour l’inférence, distinguer attente en file, premier fragment, débit et annulation. Fixer les seuils de décision à partir de cette référence.
2. Définir des budgets de taille, durée et concurrence par route, en tenant compte des gros imports et des archives valides. Partager ou tester la cohérence des plafonds entre passerelle et Projets. Vérifier le refus explicite des requêtes surdimensionnées, la saturation bornée, la libération des ressources après déconnexion et la révocation pendant un transfert. Coordonner la limitation de débit avec les lots sessions et imports du plan de sécurité.
3. Si les mesures justifient le WAL sur Brain ou ERP, tester une base à la fois sur disque local, avec un runtime SQLite corrigé, checkpoints mesurés et copie autonome via `backup_sqlite`. Vérifier aussi la version SQLite de Workspace, déjà en WAL. Choisir le mode de journal et le délai d’attente d’après les résultats, avec une recette de sauvegarde et de retour. [SQLite WAL](https://sqlite.org/wal.html#the_wal_reset_bug)
4. Si l’attente du verrou Workspace domine, réduire d’abord la durée des transactions et des lectures sous verrou. Qualifier une évolution des connexions uniquement avec preuves sur quotas, révisions, notifications et idempotence. Tout cache d’autorisations doit préserver la révocation immédiate, la vérification en streaming et le refus lorsque l’état des accès devient incertain.
5. Borner les nouveaux chemins de l’index EG2 à la racine gérée. Inventorier et reprendre la configuration et les index existants qui utilisent une autre racine, en préservant les restaurations légitimes. Vérifier la reconstruction sur un projet fictif et la signalisation d’un changement de profil d’embedding.
6. Établir la rétention de `cdc_llm_runs` et des diagnostics d’activité à partir de leur usage opérationnel. Protéger les traitements en cours et les traces qui servent de preuve, puis tester la reprise et la purge par lots.

**Clôture et retour.** Chaque réglage est associé à une mesure avant/après, un seuil et un moyen de revenir à la valeur de référence. Les tests de sauvegarde, révocation, quotas et reprise restent verts.

## Lot 6 · Frontières métier et contrats Python partagés

**Responsabilité · FastAPI, ERP, lanceur et `kiara_shared`.** Commencer par un parcours Brain appelé depuis les deux façades. [Dispatch interne](../../agent/app/services/local_dispatch.py) · [Fiche ERP](bricks/agent-backend.md) · [Fiche du paquet partagé](bricks/06-shared.md)

1. Extraire la commande du routeur vers une fonction métier explicite avec identité, session et entrée typée. Réutiliser la même autorisation et la même transaction depuis le routeur et le chemin interne. Comparer réponses, erreurs, délais et refus par rôle. Remplacer l’introspection par tranches, avec un contrôle amont des dépendances circulaires.
2. Garder l’assemblage de Projets dans la façade, regrouper les routeurs par domaine et déplacer les utilitaires SQLite propres au serveur dans un module commun au serveur. Réserver `kiara_shared` aux contrats de ses consommateurs serveur, construction et clients. Dissocier les changements de frontière des changements de schéma.
3. Examiner les `asyncio.run` avec des mesures par route. Pour chaque conversion utile, isoler les traitements synchrones et préserver l’annulation, les délais et la durée de vie de la session SQLAlchemy.
4. Couvrir directement les identifiants de commandes, profils, signatures, pièces jointes, HMAC et anti-rejeu, verrous de fichiers et réactions aux ancres de construction. Intégrer les contrôles dans `verify_project.py`. Documenter le canal classique dans `version.py` et simplifier la validation de l’historique après comparaison des comportements.
5. Extraire les routes du lanceur par domaine lors des changements associés. Pour faire évoluer le script WireGuard, fournir une interface JSON locale soumise aux mêmes contrôles que la console. Si la mise à jour des pairs devient asynchrone, préserver la confirmation de prise en compte et la cohérence en cas de timeout.

**Clôture et retour.** Un parcours vaut preuve lorsqu’il donne le même résultat et les mêmes refus sur ses points d’entrée, avec ses anciens appelants. Livrer par parcours afin de pouvoir rétablir l’adaptateur précédent.

## Lot 7 · Portail privé et éditeur Windows

**Responsabilité · Portail, relais Windows et planning hors ligne.** `src/gantt-local.tsx` est le point d’entrée de production de l’éditeur local. Identifier les autres fichiers d’après leurs points d’entrée de build et leurs appels de recette. [Build de l’éditeur local](../../agent/web/vite.gantt-local.config.ts#L10) · [Fiche du portail](bricks/agent-web.md)

1. Capturer une référence des parcours et du budget initial de chargement. Ajouter la couverture Vitest par périmètre utile. Prioriser les refus d’accès, les conflits de révision, la conservation de brouillon, l’expiration de session et le chargement après changement de version.
2. Découper `App.tsx`, `WorkspaceShell.tsx` et `GanttWorkspace.tsx` par parcours. Conserver les liens profonds, `/kiara/` et `/agent/`, ainsi que le chargement de secours. Mesurer le coût réel des chunks de retry avant de faire évoluer ce mécanisme. Vérifier compatibilité Vite/Vitest sur les verrous et les builds existants avant de changer une version.
3. Versionner les préférences persistées au moment d’une évolution de schéma, avec migration des valeurs et brouillons existants. Pour le stockage et les sessions, appliquer les protections du plan de sécurité aux mêmes parcours.
4. Rejouer le portail authentifié, Windows et Gantt hors ligne à 720p, 1080p et 1440p lorsque l’interface est touchée. Vérifier conflit, clavier, focus, perte de connexion, rechargement d’un lien, réouverture du brouillon et retour au bundle précédent.

**Clôture et retour.** Les données saisies en recette restent lisibles après activation et retour des bundles, les liens restent valides et les rôles gardent les mêmes accès. Qualifier la mise à niveau du relais séparément si son contrat change.

## Lot 8 · Compatibilité, exploitation et entretien

| Sujet | Condition et travail |
| --- | --- |
| Reçus historiques | Inventorier les clients et consommateurs encore dépendants. Annoncer via `/v1/status` une transition compatible et vérifier la reprise d’une ancienne commande. Retirer le format opaque uniquement lorsque le serveur peut toujours refuser un rejeu retiré. Répéter la migration sur copie et garder la preuve du périmètre avant la bascule. [Matrice de compatibilité](../../maintenance/COMPATIBILITE.md) |
| Code natif Strata | Intervenir sur la version identifiée au lot 1. Évaluer ensemble temps de reprise, compteurs watchdog et restauration de session avant un changement d’arrêt. Séparer le découpage de `generate.cpp` du changement de comportement. Identifier les benchmarks reproductibles et ceux qui nécessitent les sources amont. [Fiche Strata](bricks/07-strata.md) |
| Environnement Strata | Le relevé Git de l’arbre `Strata-src` donne zéro fichier `.venv` suivi à la référence lue. Le chemin du venv sert encore de valeur de repli au lanceur. Documenter sa reconstruction et le séparer des sources quand tous les profils ont un runtime explicite. [Choix du Python du lanceur](../../lanceur/core.py#L19) |
| Configuration et dette locale | Clarifier les limites au point d’usage, retirer les résidus après contrôle des appels, expliciter `body_budget`, corriger la double définition de `BASE_DIR` et uniformiser les imports dans les fichiers touchés. Documenter la rétention usage de 180 jours. |
| Documentation d’exploitation | Mettre à jour la cartographie réseau, l’architecture courante et les procédures de reconstruction après chaque lot livré. Associer à chaque changement version, preuve et procédure de retour. [Architecture](../../ARCHITECTURE-ACTUELLE.md) · [Reconstruction](../../RECONSTRUIRE-FRED.md) |

## Recette et mise en service

- Utiliser des données fictives ou des copies dédiées sur D:. Figer commit, versions du runtime, versions de schéma, empreintes et configuration non secrète. Conserver les résultats de la recette avec le lot traité.
- Réutiliser `maintenance/verify_project.py` avec les groupes `sources`, `runtimes`, `server`, `transport`, `business`, `business-restore` et `business-web` selon les surfaces modifiées. Ajouter les contrôles Windows et les essais natifs nécessaires. Le [guide de reconstruction](../../RECONSTRUIRE-FRED.md#exécuter-les-vérifications) donne les commandes de référence.
- Qualifier chaque livraison avec les paquets exacts, un chemin autorisé et un refus d’accès, les opérations de reprise pertinentes et le scénario de retour. Après activation, vérifier localement état des processus, service Projets, base ou schéma attendu, portail, inférence et tâches différées selon le périmètre.
- Suspendre une bascule si les droits, la restauration, les écritures Gantt ou la reprise après interruption échouent. Conserver le paquet de retour et la preuve de lecture des données par ce paquet. Consigner les décisions encore ouvertes, le résultat de chaque critère et le prochain lot autorisé.

## Correspondance avec les propositions du rapport

| Propositions d’origine | Lot | Décision proposée |
| --- | --- | --- |
| P0-1 | 1 | Identifier et qualifier le couple Python et CUDA effectivement utilisé |
| P0-2 | 0 | Traiter à la fois le bind et la redirection Windows. P0 si exposition sans authentification confirmée |
| P0-3 | 2 | Fixer un seul processus. Clé durable selon le contrat de redémarrage |
| P0-4 | 4 | Arbitrer la conservation du document source selon son usage |
| P0-5, P0-6 | 6 | Extraire par parcours. Optimiser les chemins asynchrones selon les mesures |
| P0-7, P1-8 | 3 | Déclarer l’ordre des migrations et qualifier une restauration réelle |
| P1-1, P1-2, P1-7 | 5 | Mesurer, tester par base et borner la racine EG2 et les entrées |
| P1-3, P1-5 | 4 | Reçus indexés et parité des projections |
| P1-4 | 4 | Refus déjà présent dans l’import principal. Vérifier les autres entrées |
| P1-6 | 6 | Sortir la logique métier du dispatch par introspection |
| P1-9, P2-5 | 7 | Découper par parcours, mesurer et préserver le build Windows |
| P1-10, P2-7 | 1 et 8 | Qualifier les artefacts et mesurer la reprise avant changement natif |
| P1-11 | 8 | Maintenir la réserve opaque bornée pour cette livraison. Retirer le support historique après qualification des producteurs et du refus de rejeu |
| P2-1 | 5 et 8 | Budgets motivés par l’usage et politique de rétention |
| P2-2 | 2 et 5 | Profil de test explicite et admission bornée des requêtes |
| P2-3 | 4 | Compensation conditionnée au besoin métier. Verrou à qualifier si multiprocessus |
| P2-4 | 5, 6 et 8 | Budgets par route, évolutions du lanceur et rétention d’activité |
| P2-6 | 6 | Tests de contrats directs et simplification à comportement constant |
| P2-8 | 8 | Entretien lors des changements concernés |
