# Plan de réalisation du moteur Gantt de Kiara

**État au 24 novembre 2026** · Plan d’exécution. Les tâches ci-dessous restent à réaliser. L’import de dates et de jalons déjà présent dans l’arbre de travail constitue le point de départ.

## Résultat attendu

Depuis la fiche d’un projet, un opérateur peut ouvrir, créer, éditer, partager, comparer et exporter un planning complet. Les plannings GanttProject s’importent et se réexportent au format `.gan`. Le moteur calcule les dates et les effets des dépendances. L’éditeur Windows Tauri, le portail privé et l’assistant Kiara consultent la même révision et utilisent les mêmes commandes. Le projet pilote doit pouvoir être suivi dans Kiara de l’import initial à la prochaine revue de planning.

**Référence de parité.** GanttProject Desktop **3.3.3330**, puis profils de lecture des versions historiques représentées dans le corpus. La matrice ci-dessous inclut les modules visibles dans la distribution, les échanges de fichiers et les parcours de collaboration. Chaque fonction vérifiée du produit de référence est reliée à une tâche et à une preuve ou à un écart explicite. Une nouvelle version de référence fait l’objet d’un delta de recette.

### Sources publiques

- [Version de référence sur GitHub](https://github.com/bardsoftware/ganttproject/releases/tag/ganttproject-3.3.3330), [liste des fonctions du projet](https://github.com/bardsoftware/ganttproject#readme) et [guide utilisateur](https://docs.ganttproject.biz/user/).
- [Comportement du planificateur](https://docs.ganttproject.biz/user/scheduler/), [colonnes calculées](https://docs.ganttproject.biz/user/calculated-columns/), [coûts et calendriers iCalendar](https://docs.ganttproject.biz/releases/ostrava/), [FAQ éditeur sur les ressources](https://help.ganttproject.biz/t/read-me-first-faq-and-search/8).
- [Licence amont GPLv3](https://github.com/bardsoftware/ganttproject/blob/master/LICENSE), [CJUE C‑406/10, fonctions et formats](https://eur-lex.europa.eu/legal-content/FR/TXT/PDF/?uri=CELEX%3A62010CJ0406) et [CPI, art. L122‑6‑1](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000044365559).

### Points de raccord Kiara

| Fonction | Source actuelle | Cible proposée |
| --- | --- | --- |
| Moteur | [Règles de planification](../backend/app/services/project_planning_rules.py), [service de planification](../backend/app/services/project_planning.py) | Calcul déterministe en Python dans le service Projets, appelable avec des données en mémoire, compatible avec pytest. |
| Données | [Modèles ORM](../backend/app/project_planning_models.py), [initialisation ERP](../backend/app/db.py), [migration du planning](../backend/app/services/project_planning_migration.py) | Évolution additive SQLite/SQLAlchemy. Une seule identité par projet, tâche, jalon et personne. |
| API | [Routeur planning](../backend/app/routers/project_planning.py), [gestion des révisions](../backend/app/services/planning_revision.py), [modèles de planning](../backend/app/services/planning_templates.py) | FastAPI. Aperçu sans écriture, application atomique et journalisée avec contrôle de révision. |
| Prototype d’import local | `agent/web/src/lib/ganttProject.ts` et `agent/web/src/components/GanttProjectImport.tsx` dans l’arbre de travail | Garder l’action « dates seules » utilisable. Ajouter le mode planning complet avec le nouveau codec côté serveur. |
| Interface | [Application Projets](../web/src/App.tsx), [client API](../web/src/lib/projectPlanning.ts), [enveloppe Tauri](../../client-tauri/tauri.conf.json) | React/TypeScript/Vite partagé. Tauri et le relais existant prennent en charge les fichiers, les capacités natives et la session locale hors ligne. |
| Assistant | [Commandes](../../lanceur/assistant_commands.py), [journal](../../lanceur/command_journal.py), [habilitations Projets](../backend/app/services/project_operator.py) | Outils typés de lecture et de simulation pour Qwen/Hermes. Application après validation dans Kiara. |
| Continuité | [Contrats de données](../../maintenance/CONTRATS-DONNEES.md), [architecture](../../ARCHITECTURE-ACTUELLE.md), [plan Xpilot](31_XPILOT_PROJECT_PLANNING.md) | Baselines immuables, sauvegarde chiffrée existante et restauration testée sur copie. |

## Contrats à figer avant les lots dépendants

1. **Implémentation indépendante.** Viser MIT pour le nouveau code Kiara selon le périmètre de licence confirmé par GAN-A02. Produire des spécifications à partir du guide, de manipulations de la distribution et de fichiers créés par l’équipe. Les agents d’implémentation reçoivent ces spécifications et des fixtures originales. Consigner la provenance des cas, dépendances et visuels. Traiter toute reprise de code ou autre élément protégé comme une décision de licence distincte. La même règle s’applique aux prompts et aux références incluses dans le contexte des agents.
2. **Autorité des données.** L’ERP porte les données de projet et le planning. Le moteur reçoit une projection immuable composée des tâches, jalons, calendriers, relations et contraintes. Il rend les dates, marges, alertes et motifs. Les dates saisies, les dates calculées et les engagements ont des champs et des règles de priorité explicites. Le fichier `.gan` sert à l’échange. Une copie originale conservée passe par la bibliothèque documentaire du projet avec ses droits et sa rétention.
3. **Dates et unités.** Utiliser `date` et ISO `AAAA-MM-JJ` pour les jours civils, une durée entière dans l’unité confirmée par les profils .gan, des heures prévues séparées de la durée, et des décimaux pour les coûts et taux. Partir d’un intervalle interne `[début, fin exclusive)`, d’un jalon de durée zéro et d’une fin affichée convertie à la frontière API/fichier. Valider les conversions et l’ancrage d’un jalon par observation, notamment pour les anciennes représentations. La zone du projet s’applique aux formats horodatés et à « aujourd’hui ».
4. **Prédictibilité.** Le même instantané, les mêmes opérations et la même version du moteur produisent un résultat ordonné identique. Une prévision recalculée conserve sa cause et sa provenance. La date contractuelle, la date réelle, l’état du workflow et les visas restent des champs métier avec leurs propres commandes.
5. **Transactions.** Réutiliser le verrou de révision de Kiara. Calculer la simulation hors verrou, vérifier la révision, les droits, le condensat de l’aperçu et la version du moteur au moment d’appliquer, puis enregistrer le delta et le reçu ensemble. Si une autre personne a modifié le planning, présenter un aperçu actualisé à partir du brouillon conservé. Les scénarios, vues, exports et outils IA reposent sur cette même API.
6. **Identités d’échange.** Les UUID Kiara font autorité. Pour un fichier, préférer un identifiant externe stable vérifié, avec un identifiant numérique associé à une origine choisie lorsque nécessaire. Une correspondance par nom reste une suggestion à valider. Une réimportation compare l’origine et les révisions et affiche les créations, changements, suppressions proposées et ambiguïtés.
7. **Périmètres de parité.** Fonctions métier et échange de fichiers, parité de parcours sur Windows et web privé, puis qualification Linux Tauri selon le canal du projet. Le portail Kiara fournit la collaboration intégrée et l’accès multi-opérateurs. Les accès à WebDAV, partages et services tiers disposent d’une tâche et d’une recette propres. Le mobile suit son calendrier courant.
8. **Documents locaux et projets partagés.** Le même moteur s’exécute pour une session .gan locale hors ligne et un projet ERP connecté. Un fichier local possède son identité et sa session de travail. Son import dans un projet partagé suit le rapprochement, la révision et les habilitations du serveur. Le mode local conserve les règles de calendrier et la parité d’aller-retour.

### Index des fonctions

| Famille | Cartes principales | Démonstration |
| --- | --- | --- |
| Vie d’un document | D09–D15, E11–E12, G10, G13–G14 | Nouveau, ouvrir, insérer, fusionner, enregistrer sous, réouvrir hors ligne, récupérer. |
| Tâches, priorités, progression et jalons | C02, C06, E04, E07, E09, F10 | Créer une tâche, la regrouper, renseigner son avancement et défaire une édition. |
| Calendriers et ordonnancement | C01, C03–C08, F09, G04 | Changer un jour ouvré, propager une chaîne et afficher le chemin critique. |
| Diagrammes et préférences | E05, E06, E08, E10, F03, F08, F09 | Afficher et éditer le Gantt, la charge et le PERT, avec semaine relative au projet. |
| Ressources, taux et coûts | C09–C10, F01–F04 | Assigner deux ressources, expliquer une surcharge et comparer coûts saisis/calculés. |
| Colonnes, propriétés et calculs | D03–D04, F05–F06 | Configurer, renseigner et exporter une colonne personnalisée ou calculée. |
| Versions de référence et historique | B08, D08, F07, F10 | Figer un plan, comparer deux révisions et récupérer une version durable. |
| Formats externes et impression | G01–G09, G12 | Échanger avec un tableur et Microsoft Project, imprimer/automatiser un rapport. |
| Partage et collaboration | B07, C13, G10–G11, G14 | Collaborer sur le portail ou échanger via fichier, partage ou WebDAV. |
| Travail de l’assistant | H01–H09 | Expliquer une date, simuler deux scénarios et appliquer un choix validé. |

## Mode d’emploi pour déléguer

Chaque fiche indique ses **prérequis**, son **périmètre d’écriture**, le **travail** et la **recette**. Les références `A01`, `B02`, etc. désignent les cartes `GAN-A01`, `GAN-B02`, etc. Une carte peut être confiée à un agent dès que ses prérequis ont été acceptés. Préparer un checkout de travail isolé sur D: quand plusieurs agents éditent en parallèle. L’intégrateur conserve les fichiers partagés indiqués ci-dessous et vérifie chaque diff avant de fusionner.

- **Documentation et preuves** · `agent/docs/gantt/` pour contrats, matrice et décisions, `agent/tests/fixtures/gantt/` pour données fictives et résultats d’attendus reproductibles.
- **Cœur Python** · `agent/backend/app/services/gantt/` pour calcul et formats d’échange, `agent/tests/gantt/` pour tests unitaires, de propriété et différentiels.
- **Intégration serveur** · `agent/backend/app/` pour schémas, API et configuration, `agent/tests/` pour SQLite, routes et archives. Les cartes nomment les fichiers partagés autorisés.
- **Interface** · `agent/web/src/components/gantt/`, `agent/web/src/lib/gantt/` et `agent/web/src/project-gantt.css`. Le point de montage dans `App.tsx` appartient à GAN-E03. Préserver l’import de dates en cours.
- **Desktop, IA et opérations** · `client-tauri/`, `lanceur/`, `maintenance/` uniquement dans les cartes qui les citent.

Dans les cartes, `gantt/` désigne `agent/backend/app/services/gantt/`, `tests/` désigne `agent/tests/`, `ui/` désigne `agent/web/src/components/gantt/` et `ui-lib/` désigne `agent/web/src/lib/gantt/`. Les chemins préfixés par `agent/`, `client-tauri/`, `lanceur/` ou `maintenance/` suivent la racine du dépôt. Un fichier de test et un fichier produit cités ensemble appartiennent à la même carte.

**Prompt de délégation à copier.**

> Réalise uniquement GAN-… sur la révision convenue. Lis AGENTS.md, cette carte et les livrables de ses prérequis. Écris dans les fichiers autorisés par la carte et préserve le travail en cours. Valide les scénarios de recette sur données isolées sur D:. Retourne le statut, les fichiers, les commandes avec leurs résultats et les écarts. Si un contrat partagé doit évoluer, fournis le cas reproductible à l’intégrateur avec une proposition de modification.

Pour les petites cartes confiées à OpenCode, suivre le mode local et le plafond de sortie d’[AGENTS.md](../../AGENTS.md). Pour toute carte, tenir l’état et les preuves dans la matrice de suivi du lot. Les chemins suggérés sous un nouveau répertoire sont des cibles de développement.

## Ordre de livraison

| Jalon de livraison | Résultat à démontrer | Critère de passage |
| --- | --- | --- |
| J1 · Référence | Corpus observé, matrice exhaustive de la distribution figée, contrats serveur et dates validés. | A et B acceptés, lacunes et profils documentés. |
| J2 · Moteur et formats | Calcul hors UI, réimportation native et lecture/écriture `.gan`. | C et D acceptés, comparaison des résultats attendus et rapport de pertes utilisable. |
| J3 · Éditeur pilote | Windows et portail privé, planning, tâches, jalons, ressources et références. | E et F acceptés, scénario complet sur copies et revue de l’accessibilité. |
| J4 · Échange et IA | Formats annexes, partage, édition hors ligne, consultation et scénarios IA. | G et H acceptés, parité documentée par profil et approbations vérifiées. |
| J5 · Exploitation | Migration, restauration, recette des plateformes, déploiement pilote puis généralisation. | I accepté avec résultats mesurés, matrice complète et commandes de retour testées. |

La colonne « recette » ci-dessous définit la preuve minimale de chaque carte. Une fonctionnalité compte comme couverte après vérification de son cas d’usage, de la persistance et de l’échange lorsque applicable.

## Lot A · Inventaire et spécification indépendante

### GAN-A01 · Figer la distribution de référence
- **Prérequis** · Aucun. **Écriture** · `agent/docs/gantt/reference.md`.
- **Travail** · Relever version, OS, langue, plugins livrés et options actives de la distribution officielle. Photographier les menus pour la référence interne, puis cartographier Projet, Édition, Tâche, Ressource, Vue, Outils, Aide et raccourcis. Identifier les services externes et la frontière avec les versions en prépublication.
- **Recette** · Version et provenance vérifiables, inventaire des menus et plugs-ins relu par une seconde personne, écarts de versions isolés.

### GAN-A02 · Établir les règles de provenance et de licence
- **Prérequis** · A01. **Écriture** · `agent/docs/gantt/provenance.md`.
- **Travail** · Documenter la méthode d’observation, la licence cible MIT pour le moteur indépendant, les règles sur fixtures, screenshots et ressources tierces, et le registre des dépendances. Indiquer ce qu’un agent d’observation transmet à un agent d’implémentation. Vérifier la provenance de l’import de dates existant avant sa réutilisation.
- **Recette** · Une fixture et une dépendance témoins ont chacune une origine et une destination tracées. Le dossier de livraison sait justifier les composants distribués et leurs notices.

### GAN-A03 · Construire la matrice de parité
- **Prérequis** · A01. **Écriture** · `agent/docs/gantt/parite.md`.
- **Travail** · Une ligne par fonction et profil avec mode d’accès, documentation, carte responsable, fichier/cas test, données perdues ou converties, résultat Kiara et statut. Distinguer parité exacte de calcul/échange, parité de parcours métier et condition d’accès à un tiers.
- **Recette** · Chaque famille de l’inventaire A01 a au moins une ligne, chaque ligne a un propriétaire, et un écart ne peut être compté comme une réussite.

### GAN-A04 · Constituer le corpus natif original
- **Prérequis** · A01, A02. **Écriture** · `agent/tests/fixtures/gantt/native/`.
- **Travail** · Créer des fichiers depuis l’éditeur de référence pour tâches simples, groupes, jalons, dépendances, calendriers, ressources, colonnes, coûts, baselines, styles et métadonnées. Ajouter un projet multi-niveaux, un vide, un ancien si disponible, ainsi qu’une version anonymisée ou fictive proche de Xpilot. Produire des paires avant/après pour chaque édition.
- **Recette** · Chaque fixture s’ouvre sur la version annoncée. Le manifeste lie scénario, action, profil, résultat et empreinte du fichier. Données d’entreprise fictives.

### GAN-A05 · Mesurer les règles du planificateur
- **Prérequis** · A04. **Écriture** · `agent/docs/gantt/regles-calcul.md`, `agent/tests/fixtures/gantt/scheduling/`.
- **Travail** · Isoler les quatre liens, décalages positifs et négatifs, contraintes fixes, dépendances fortes/souples, liens de groupes, décalage d’une chaîne, cycles refusés, jours ouvrés, jalons et dates de fin affichées. Relever les cas où l’ordre des opérations influence le résultat et les options qui changent le comportement.
- **Recette** · Pour chaque règle, au moins un cas nominal et un cas limite avec entrées, dates attendues et méthode de reproduction. Toute règle incertaine a un cas d’investigation identifié.

### GAN-A06 · Observer ressources, coûts et champs calculés
- **Prérequis** · A04. **Écriture** · `agent/docs/gantt/regles-ressources.md`, `agent/tests/fixtures/gantt/resources/`.
- **Travail** · Relever rôles, affectations, taux, absences, charge, unités, précision, coûts manuels et calculés, agrégation et colonnes personnalisées. Tester les cas de ressource surchargée, d’absence et de chef de tâche. Inventorier types, valeurs par défaut et expressions calculées acceptées.
- **Recette** · Table d’attendus par jour et par ressource vérifiable sur un projet jouet. Noter séparément les effets d’un jour chômé sur la charge et sur la date des tâches.

### GAN-A07 · Inventorier les formats et la collaboration
- **Prérequis** · A01, A02. **Écriture** · `agent/docs/gantt/formats-et-collaboration.md`, `agent/tests/fixtures/gantt/exchange/`.
- **Travail** · Identifier par action et par format les capacités concrètes de lecture, écriture et partage. Tester les options de `.gan`, d’insertion, CSV/Excel, Microsoft Project, iCalendar, images, PDF, HTML, impression, export automatisé, dossiers partagés et WebDAV. Qualifier les parcours GanttProject Cloud visibles et les accès supportés publiquement.
- **Recette** · Les extensions et directions sont vérifiées sur la distribution, avec un fichier témoin original par capacité prise en charge ou une raison vérifiable si le service est indisponible.

### GAN-A08 · Établir le protocole de comparaison
- **Prérequis** · A03, A05, A06, A07. **Écriture** · `agent/docs/gantt/recette-reference.md`, `agent/tests/gantt/reference/`.
- **Travail** · Définir la projection comparée entre versions et applications, le tri stable, les formats de dates, les précisions attendues et les différences XML autorisées. Prévoir captures et sorties automatiques indépendantes de l’interface pour les résultats calculés. Installer le parcours de collecte hors production.
- **Recette** · Deux collectes du même scénario donnent la même projection. Une date, une dépendance ou une allocation altérée génère un écart localisé.

## Lot B · Contrats et données Kiara

### GAN-B01 · Cartographier les opérations existantes
- **Prérequis** · Aucun. **Écriture** · `agent/docs/gantt/raccords-kiara.md`.
- **Travail** · Identifier lecteurs et écrivains de tâches, jalons, profil, échéances, réunions, livrables, preuves, modèles et baselines. Relever quand ils incrémentent une révision et la source de chaque date ou identifiant.
- **Recette** · Les scénarios « compte rendu crée une tâche », « source propose une date de jalon » et « fiche change la fin prévue » ont chacun un trajet de lecture/écriture vérifié dans les sources Kiara.

### GAN-B02 · Spécifier le modèle de calcul
- **Prérequis** · A05, A06, B01. **Écriture** · `agent/docs/gantt/contrat-calcul.md`, `agent/backend/app/services/gantt/domain.py`.
- **Travail** · Définir les types du graphe, tâches/groupes/jalons, calendriers, allocations, contraintes, dates de référence et résultats. Fixer les champs requis et facultatifs, l’ordre stable, les variantes planifié/réalisé, les raisons et les alertes, ainsi que les limites de taille mesurables. Donner des exemples en JSON.
- **Recette** · L’instantané témoin se sérialise sans perte de précision. Deux développeurs peuvent implémenter chacun un calcul et un adaptateur à partir de ces exemples.

### GAN-B03 · Modéliser les tables ERP
- **Prérequis** · B02. **Écriture** · `agent/backend/app/project_planning_models.py`, `agent/docs/gantt/modele-donnees.md`.
- **Travail** · Ajouter métadonnées Gantt liées aux UUID existants, arêtes, contraintes, calendriers et exceptions, ressources/allocations et identité d’échange. Prévoir propriétés personnalisées, ordre et données d’origine nécessaires à la réexportation. Spécifier index, clés de portée projet, relations et unicité. Distinguer les préférences utilisateur des données de projet.
- **Recette** · Intégrité vérifiée pour arête interprojet, doublon d’identité externe, parent invalide, calendrier référencé et retrait d’une ressource affectée. Les champs métier existants restent lisibles.

### GAN-B04 · Installer une migration additive avec sauvegarde
- **Prérequis** · B03. **Écriture** · `agent/backend/app/db.py`, `agent/backend/app/services/project_planning_migration.py`, `agent/tests/test_project_planning_gantt_migration.py`.
- **Travail** · Suivre les installateurs ERP actuels, sauvegarder avant DDL, détecter les états partiels, ajouter et indexer les tables, définir les valeurs de repli pour projets historiques et préserver les protections des baselines. Migrer une base vide, une copie antérieure et une installation partielle simulée.
- **Recette** · Une migration répétée conserve données et schéma à empreinte stable. Un échec simulé laisse une base exploitable ou une restauration reproductible. DDL et résultats de contrôle conservés.

### GAN-B05 · Construire la projection de lecture versionnée
- **Prérequis** · B02, B04. **Écriture** · `agent/backend/app/services/gantt/projection.py`, `agent/tests/gantt/test_projection.py`.
- **Travail** · Charger en lot l’état d’un projet et convertir les relations existantes en identités stables. Marquer les tâches non datées, jalons métier et champs calculés. Ajouter des projections ciblées pour le tableau, l’assistant et les exports à partir d’une révision cohérente.
- **Recette** · Compatibilité avec projets sans tables peuplées, ordre stable après relecture, budget de requêtes vérifié, données d’un autre projet absentes de la réponse.

### GAN-B06 · Spécifier les commandes et l’aperçu
- **Prérequis** · B01, B02. **Écriture** · `agent/docs/gantt/api.md`, `agent/backend/app/project_planning_schemas.py`.
- **Travail** · Définir opérations typées de création, édition, déplacement, ressource, lien, calendrier, import et annulation. Décrire états, pagination, erreurs, droits, révision attendue, identifiant de demande, condensat d’aperçu, version du moteur et transaction. Donner exemples de succès, conflit et validation.
- **Recette** · Jeux JSON testables en Python et TypeScript, avec champ inconnu, date invalide, payload excessif, révision manquante et accès lecture seule.

### GAN-B07 · Couvrir l’accès par projet et par commande
- **Prérequis** · B05, B06. **Écriture** · `agent/backend/app/services/gantt/access.py`, `agent/tests/test_gantt_access.py`.
- **Travail** · Réutiliser les habilitations existantes pour lecture, simulation, écriture, coûts, exports et partage. Lier les références d’objets et d’aperçus au projet et à l’opérateur. Documenter les droits hérités du service Projets.
- **Recette** · Matrice propriétaire/éditeur/lecteur sur deux projets, réutilisation d’un jeton d’aperçu étranger, changement de rôle entre simulation et application et isolement des champs financiers.

### GAN-B08 · Étendre sauvegarde, archive et restauration
- **Prérequis** · B04, B05. **Écriture** · `agent/backend/app/services/project_planning_archive.py`, `agent/tests/test_project_planning_archive.py`.
- **Travail** · Ajouter les nouvelles entités et relations aux archives, versionner le contrat et tester restauration, mappage d’identités et import d’anciennes archives. Inclure le lien avec les fichiers originaux conservés et le contrôle d’intégrité.
- **Recette** · Export d’un projet fictif, restauration sur base isolée et comparaison des tâches, relations, calendriers, baselines et historiques. Simuler un fichier d’archive incomplet et un échec de restauration.

### GAN-B09 · Geler les contrats pour le travail parallèle
- **Prérequis** · A08, B05, B06, B07, B08. **Écriture** · `agent/docs/gantt/contrats-valides.md`.
- **Travail** · Réunir versions de schéma, API, projection, interfaces du moteur et résultat de migration. Attribuer chaque point partagé à son intégrateur. Documenter la procédure de changement de contrat avec tests inter-lots et exemples.
- **Recette** · Contrats et fixtures de J1 acceptés. Les lots C, D et E peuvent se lancer sur des données simulées, avec une liste explicite des intégrations à terminer.

## Lot C · Moteur de calcul et commandes

### GAN-C01 · Implémenter les jours ouvrés
- **Prérequis** · B09. **Écriture** · `gantt/calendar.py`, `tests/gantt/test_calendar.py`.
- **Travail** · Construire les calendriers hebdomadaires, exceptions datées, événements récurrents, jours neutres et journées travaillées ajoutées. Exposer recherche du prochain/précédent jour, décalage signé et comptage d’intervalle, avec limites et diagnostics de calendrier sans jour ouvré.
- **Recette** · Vendredi plus un jour ouvré, samedi exceptionnel, jour férié, année bissextile, fin d’année et calendrier bloqué concordent avec les attentes. Le même résultat est obtenu sous des fuseaux de machine différents.

### GAN-C02 · Normaliser les dates, durées et jalons
- **Prérequis** · C01. **Écriture** · `gantt/intervals.py`, `tests/gantt/test_intervals.py`.
- **Travail** · Convertir dates saisies, durée ouvrée, fin exclusive et fin affichée. Appliquer les règles observées pour zéro jour, jalon historique, dates non ouvrées et tâches non planifiées. Sérialiser explicitement les dates civiles à la frontière de chaque composant.
- **Recette** · Une tâche d’un jour finit le jour affiché attendu, un jalon garde sa date, une tâche sans date reste visible, calcul et sérialisation restent stables aux bornes et aux changements d’heure.

### GAN-C03 · Valider le graphe des tâches
- **Prérequis** · B09. **Écriture** · `gantt/graph.py`, `tests/gantt/test_graph.py`.
- **Travail** · Construire index, ordre topologique stable et relations de contenance. Identifier nœuds manquants, arêtes répétées, relation à soi-même, boucle de groupes, cycle combinant liens et hiérarchie. Produire un chemin d’erreur affichable.
- **Recette** · Ordre constant sur données permutées. Les cycles directs, indirects et hérités donnent le bon chemin, et un graphe profond n’épuise pas la pile.

### GAN-C04 · Implémenter les quatre types de liens
- **Prérequis** · C02, C03. **Écriture** · `gantt/dependencies.py`, `tests/gantt/test_dependencies.py`.
- **Travail** · Convertir fin–début, début–début, fin–fin et début–fin en bornes sur la tâche suivante. Intégrer décalages positifs, négatifs et nuls, calendrier salarié/projet selon règle observée et rigidité de chaque lien.
- **Recette** · Tableau des quatre types croisé avec signe du décalage, week-end et jalon. Cas à plusieurs prédécesseurs et différences entre liens forts et souples reproduits.

### GAN-C05 · Implémenter contraintes et priorités de dates
- **Prérequis** · C02, C04. **Écriture** · `gantt/constraints.py`, `tests/gantt/test_constraints.py`.
- **Travail** · Distinguer dates demandées, dates figées, contraintes temporelles et engagements Kiara. Choisir les limites appliquées à partir des observations et rendre les contradictions explicites avec la tâche, la date et la règle en cause.
- **Recette** · Contrainte dominante et conflit vérifiés pour démarrage au plus tôt, combinaison incompatible et date fixée lors d’un retard de prédécesseur.

### GAN-C06 · Calculer les tâches récapitulatives
- **Prérequis** · C02, C03. **Écriture** · `gantt/summaries.py`, `tests/gantt/test_summaries.py`.
- **Travail** · Calculer enveloppes et agrégations des enfants, profondeur quelconque, groupes vides, groupes de jalons, enfants archivés et progression selon règle spécifiée. Restituer les héritages nécessaires au calcul des liens de niveau supérieur.
- **Recette** · Deux niveaux de groupes, groupe vide et mélange tâche/jalon. Rejouer le déplacement d’un enfant et le changement d’un lien de groupe.

### GAN-C07 · Ordonner et propager les dates
- **Prérequis** · C04, C05, C06. **Écriture** · `gantt/scheduler.py`, `tests/gantt/test_scheduler.py`.
- **Travail** · Appliquer les contraintes sur le graphe, propager en chaîne les dates et recalculer les agrégats. Préserver les composants indépendants et les tâches sans dates. Fixer une politique d’arrêt et retourner les diagnostics en cas d’incohérence.
- **Recette** · Comparer chaîne, diamant, branches indépendantes et liens de groupes dans le corpus. Vérifier qu’un second calcul sans changement produit exactement la même projection.

### GAN-C08 · Calculer chemin critique et marges
- **Prérequis** · C07. **Écriture** · `gantt/critical_path.py`, `tests/gantt/test_critical_path.py`.
- **Travail** · Identifier les bornes tardives, marges, chaînes critiques et dates de référence, selon les cas validés. Prévoir chemins critiques ex æquo, jalons terminaux, tâches isolées et analyse à partir d’une sélection si présente dans la référence.
- **Recette** · L’ajout d’une durée sur une branche fait évoluer la criticité attendue. Les divergences entre criticité compatible et métriques supplémentaires de Kiara sont documentées.

### GAN-C09 · Calculer les charges des ressources
- **Prérequis** · C01, C07. **Écriture** · `gantt/resource_load.py`, `tests/gantt/test_resource_load.py`.
- **Travail** · Agréger des allocations concurrentes à partir des calendriers et de la disponibilité selon A06. Produire segments par jour, semaine et période, utilisation, capacité et dépassements, avec regroupement stable par personne et rôle.
- **Recette** · Cas à deux tâches simultanées, temps partiel, absence et chevauchement de périodes comparés au corpus. Un surcroît de charge alimente les alertes, conformément au comportement validé.

### GAN-C10 · Calculer les coûts
- **Prérequis** · C06, C09. **Écriture** · `gantt/costs.py`, `tests/gantt/test_costs.py`.
- **Travail** · Appliquer taux par unité, pourcentage d’affectation, coût saisi et coût calculé. Fixer décimaux et arrondis, agrégation des groupes et présentation conditionnée aux droits.
- **Recette** · Cas à deux taux et deux allocations, coût manuel de groupe, total sans double comptage, valeurs zéro et taux manquant.

### GAN-C11 · Produire des explications de calcul
- **Prérequis** · C07, C08, C09. **Écriture** · `gantt/explain.py`, `tests/gantt/test_explain.py`.
- **Travail** · Relier chaque date modifiée à son prédécesseur, contrainte, calendrier ou modification d’entrée. Produire une liste triée des conséquences, causes, champs et éléments critiques, réutilisable par l’interface et l’IA.
- **Recette** · Dans un cas où une branche glisse et une autre reste fixe, chaque changement porte les bons identifiants et une raison stable exploitable par l’API.

### GAN-C12 · Exposer le calcul sans mutation
- **Prérequis** · C10, C11, B07. **Écriture** · `gantt/simulation.py`, `agent/backend/app/routers/project_gantt.py`, `agent/tests/test_gantt_simulation.py`.
- **Travail** · Charger la révision, appliquer la liste d’opérations en mémoire, calculer et retourner le diff et les diagnostics. Enregistrer seulement le contexte d’aperçu si nécessaire via un reçu signé ou référencé, lié à l’opérateur, au projet et au contenu. Borner temps, mémoire et taille du résultat.
- **Recette** · Empreinte ERP métier inchangée après simulation. Rejouer le même instantané, une simulation invalide et l’expiration d’un aperçu.

### GAN-C13 · Appliquer un lot dans la transaction existante
- **Prérequis** · C12, B07. **Écriture** · `gantt/apply.py`, `agent/backend/app/services/planning_revision.py`, `agent/backend/app/routers/project_gantt.py`, `agent/tests/test_gantt_apply.py`.
- **Travail** · Vérifier la révision et la preuve de simulation sous le verrou d’écriture, recontrôler les habilitations, persister commandes et projections, journaliser avant/après et utiliser la même clé de demande après un échec réseau. Enregistrer les dates de jalons via le service existant et préserver visas et preuves.
- **Recette** · Deux éditeurs concurrents, rejeu et exception à mi-lot. Un seul lot gagne, l’autre reçoit une explication, et la sauvegarde ne contient aucun lot partiel.

### GAN-C14 · Raccorder les chemins historiques
- **Prérequis** · C13. **Écriture** · `agent/backend/app/services/project_planning.py`, `agent/backend/app/services/planning_templates.py`, `agent/app/main.py`, `agent/tests/test_gantt_legacy_paths.py`.
- **Travail** · Enregistrer le routeur et relier éditions existantes, modèles, réunions ou preuves de jalon au contrat de révision. Définir par commande si elle calcule le planning ou invalide le résultat. Exposer le même état aux anciens écrans et aux éditions Gantt.
- **Recette** · Une création depuis une réunion apparaît sur le diagramme. Toute modification historique concernée invalide un aperçu précédent. Les fonctions existantes passent leurs tests de régression.

### GAN-C15 · Qualifier le moteur et établir ses limites
- **Prérequis** · A08, C13, C14. **Écriture** · `agent/tests/gantt/test_parity.py`, `agent/tests/gantt/test_properties.py`, `agent/docs/gantt/resultats-moteur.md`.
- **Travail** · Exécuter le corpus de calcul et la comparaison à la distribution. Générer des graphes et calendriers déterministes de différentes tailles. Mesurer calcul, diagnostic et mémoire. Fixer les budgets de taille et temps compatibles avec les vrais projets.
- **Recette** · Rapport des différences par tâche, reproduction à graine fixe et tests d’isolement. Toute divergence de date sur une règle de parité exacte a une résolution ou un écart ouvert dans la matrice.

## Lot D · Compatibilité native .gan

### GAN-D01 · Établir les profils documentaires
- **Prérequis** · A04, B09. **Écriture** · `agent/docs/gantt/format-gan.md`, `gantt/gan/profiles.py`.
- **Travail** · Décrire racine, version, encodages, ordre, unités et variantes des familles observées. Recenser chemins de chaque champ, relations, valeurs par défaut, anciennes représentations et éléments propres à une version. Attribuer état lu/écrit/préservé/écart à chaque champ.
- **Recette** · Un fichier par profil se classe avec une explication. Un profil inconnu ouvre un diagnostic exploitable et aucune altération silencieuse ne fait partie du contrat.

### GAN-D02 · Lire le XML et contrôler ses limites
- **Prérequis** · D01. **Écriture** · `gantt/gan/xml_input.py`, `tests/gantt/test_gan_xml.py`.
- **Travail** · Utiliser un parseur XML compatible avec les contraintes Kiara, limiter octets, profondeur, nombre d’éléments et longueur des textes. Neutraliser chargement externe et expansion d’entités. Préserver caractères, espaces significatifs et messages de position lorsque disponibles.
- **Recette** · UTF‑8 avec et sans BOM, anciens encodages confirmés, fichier vide ou tronqué et limites dépassées. Les URI du texte restent des données et aucune lecture réseau ou accès fichier externe ne se produit.

### GAN-D03 · Lire les métadonnées et réglages
- **Prérequis** · D02. **Écriture** · `gantt/gan/read_project.py`, `tests/gantt/test_gan_project.py`.
- **Travail** · Convertir nom, organisation, description, lien, locale, réglages de projet, colonnes, vues, zoom et repères de chronologie. Distinguer données partageables et préférences locales. Conserver la valeur brute lorsqu’une représentation équivalente est requise à la réexportation.
- **Recette** · Fichier avec accents, URL, date d’affichage différente de la date du projet et personnalisations visibles. Chaque champ est identifié et affecté à la bonne portée.

### GAN-D04 · Lire tâches, groupes, jalons et propriétés
- **Prérequis** · D02, C02. **Écriture** · `gantt/gan/read_tasks.py`, `tests/gantt/test_gan_tasks.py`.
- **Travail** · Extraire IDs/UID, hiérarchie et ordre, dates, durée, avancement, priorités, contraintes, notes, styles, liens, état déplié, marqueurs de jalons et champs personnalisés. Valider types et lier les valeurs à leur définition.
- **Recette** · Groupe imbriqué avec un jalon et des tâches homonymes. Les IDs, la nature du nœud, l’avancement et les notes survivent au modèle intermédiaire.

### GAN-D05 · Lire le calendrier de projet et ses exceptions
- **Prérequis** · D02, C01. **Écriture** · `gantt/gan/read_calendars.py`, `tests/gantt/test_gan_calendars.py`.
- **Travail** · Convertir semaine type, jours travaillés ou chômés, répétitions, calendrier de base référencé et préférences. Distinguer calendrier embarqué, référence manquante et exceptions locales. Déclarer les champs dont dépend le calcul.
- **Recette** · Le calendrier relu donne les mêmes jours ouvrés sur une période connue. Une référence inconnue est signalée avant confirmation du recalcul.

### GAN-D06 · Lire les relations entre tâches
- **Prérequis** · D04, C03, C04. **Écriture** · `gantt/gan/read_links.py`, `tests/gantt/test_gan_links.py`.
- **Travail** · Traduire orientation, type, décalage, souplesse et relations de groupes depuis le profil observé. Résoudre les références après lecture de toutes les tâches et isoler liens inconnus ou orphelins.
- **Recette** · Quatre types, arête vers une tâche lue plus tard, cycles et lien cassé. L’aperçu donne la tâche ou l’ID associé à chaque écart.

### GAN-D07 · Lire ressources, fonctions et allocations
- **Prérequis** · D02, D04, A06. **Écriture** · `gantt/gan/read_resources.py`, `tests/gantt/test_gan_resources.py`.
- **Travail** · Récupérer profils, rôles, contacts, taux, indisponibilités et affectations aux tâches. Prévoir ressources externes à rapprocher avec la fiche équipe, avec indication de correspondances multiples et protection des champs financiers.
- **Recette** · Deux ressources homonymes avec rôles distincts, allocation à 50 %, contact et taux, puis référence absente. L’aperçu garde les choix explicites.

### GAN-D08 · Lire et préserver références et extensions
- **Prérequis** · D03, D04, D06, D07. **Écriture** · `gantt/gan/read_baselines.py`, `gantt/gan/extensions.py`, `tests/gantt/test_gan_baselines_extensions.py`.
- **Travail** · Importer les baselines reconnues comme snapshots et lier leurs tâches aux identités. Définir une liste des champs d’extension préservables sous forme passive avec portée et références vérifiables. Donner un diagnostic pour toute extension impréservable ou dépendance à une donnée omise.
- **Recette** · Une baseline ancienne garde ses dates après édition du planning courant. Une extension avec référence invalide est expliquée, et les données opaques préservées ne sont jamais interprétées comme commande.

### GAN-D09 · Assembler et valider le document importé
- **Prérequis** · D03, D05, D06, D07, D08. **Écriture** · `gantt/gan/reader.py`, `tests/gantt/test_gan_reader.py`.
- **Travail** · Construire un document normalisé et un rapport structuré par sévérité, emplacement, champ et règle. Différencier dates sauvegardées du résultat de recalcul. Exposer cardinalités, période et version de profil.
- **Recette** · Le corpus produit un rapport stable. Un fichier peut présenter plusieurs erreurs localisées au cours du même aperçu sans mutation de l’ERP.

### GAN-D10 · Faire le rapprochement et le diff d’import
- **Prérequis** · D09, B05, B07. **Écriture** · `gantt/gan/mapping.py`, `tests/gantt/test_gan_mapping.py`.
- **Travail** · Gérer modes nouveau planning, ajout d’un sous-planning et fusion avec l’origine connue. Calculer UUID appariés, candidats, créations, doublons et références non pertinentes. Présenter suppressions proposées et différences depuis la dernière importation. Réserver un mode explicite pour les dates seules.
- **Recette** · Renommage avec UID conservé, remplacement de fichier, réimport identique, UID identique issu d’un autre projet et deux ressources homonymes. Un réimport identique n’introduit aucun doublon.

### GAN-D11 · Appliquer l’import complet
- **Prérequis** · D10, C13. **Écriture** · `gantt/gan/import_service.py`, `agent/backend/app/routers/project_gantt_imports.py`, `agent/tests/test_gantt_full_import.py`.
- **Travail** · Mettre en oeuvre upload borné et aperçu sélectionnable, lier mappage et diagnostics au reçu de révision, appeler la transaction commune, conserver le document source si demandé. Préserver responsabilités, dates contractuelles/réelles, validations et associations ERP par défaut. Pour remplacer un ensemble, montrer le périmètre exact et demander une décision explicite.
- **Recette** · Import complet sur copie, confirmation partielle, collision, annulation, conflit entre aperçu et validation, et récupération après interruption. Vérifier l’import de dates existant en parallèle.

### GAN-D12 · Écrire le profil .gan cible
- **Prérequis** · D03, D05, D06, D07, D08, B05. **Écriture** · `gantt/gan/writer.py`, `tests/gantt/test_gan_writer.py`.
- **Travail** · Sérialiser la révision canonique en XML, avec encodage, IDs et ordre stables, calendrier, tâches, liens, ressources, colonnes, références et préférences reconnues. Construire une table de correspondance pour les IDs, vérifier chaque référence et produire un rapport pour champs absents du profil.
- **Recette** · Deux exports de la même révision donnent le même résultat métier. GanttProject ouvre les fichiers issus d’un planning simple et d’un planning avec groupes, liens et coûts.

### GAN-D13 · Mettre en place l’aller-retour différentiel
- **Prérequis** · D09, D12, A08, C15. **Écriture** · `tests/gantt/test_gan_roundtrip.py`, `agent/docs/gantt/resultats-gan.md`.
- **Travail** · Comparer GanttProject → Kiara → GanttProject, et Kiara → GanttProject → Kiara. Tester ouverture, modification d’une tâche de chaque côté, réimport sans doublon, changements de version et égalité sémantique. Tester aussi les profils historiques retenus.
- **Recette** · Chaque fixture affiche le résultat par champ. Aucune perte imprévue et les différences volontairement documentées se retrouvent dans le rapport utilisateur.

### GAN-D14 · Fournir export versionné et téléchargement
- **Prérequis** · D12, B07, C14. **Écriture** · `gantt/gan/export_service.py`, `agent/backend/app/routers/project_gantt_exports.py`, `agent/tests/test_gantt_export_api.py`.
- **Travail** · Exporter une révision déterminée et donner nom, extension, type, taille, empreinte et rapport de compatibilité. Réutiliser les autorisations et les conventions Kiara de téléchargement. Séparer le choix du profil et les avertissements de leur remise finale.
- **Recette** · Choix de profil, droits lecture/finance, concurrence lors de la génération et téléchargement authentifié. Contenu, révision et rapport correspondent à la même projection.

### GAN-D15 · Consolider contrats et compatibilité utilisateur
- **Prérequis** · D11, D13, D14. **Écriture** · `agent/docs/gantt/parite.md`, `agent/docs/gantt/compatibilite-gan.md`.
- **Travail** · Résumer par version ce qui est importé, exporté, préservé ou à relire. Brancher les suites codec au contrôle régulier et documenter comment ajouter une fixture et expliquer un écart à l’utilisateur. Vérifier la réutilisation des points de montage des nouveaux routeurs par l’intégrateur.
- **Recette** · J2 documenté avec preuve de réouverture, repro de conflit, exemple de rapport de pertes et liste datée des écarts.

## Lot E · Éditeur Gantt dans Kiara

### GAN-E01 · Définir les parcours et les écrans
- **Prérequis** · B09. **Écriture** · `agent/docs/gantt/ux.md`.
- **Travail** · Décrire parcours ouvrir/créer/importer, éditer une tâche, relier, recalculer, consulter une preuve et exporter. Définir disposition table et chronologie, navigation, vocabulaire métier, interactions souris et clavier, états vides, erreur et conflit. Appliquer les skills UX applicables d’AGENTS.md.
- **Recette** · Parcours lisible à 1280×720, accès aux commandes principales au clavier et maquette avec un projet profond et un projet vide. Validation du rapprochement entre l’ancien écran et le nouveau.

### GAN-E02 · Créer le client d’API et les jeux simulés
- **Prérequis** · B09. **Écriture** · `ui-lib/api.ts`, `ui-lib/types.ts`, `ui-lib/fixtures.ts`, `ui-lib/api.test.ts`.
- **Travail** · Réutiliser le client HTTP et les préfixes du portail. Implémenter requêtes annulables, révision, erreurs, lecture des capacités, accès et types des opérations. Simuler un petit planning et un de grande taille avec scénarios de conflit.
- **Recette** · Même chemin API sur Windows et URI préfixée sur portail. Types alignés sur B06, annulation de requête et révision périmée testées.

### GAN-E03 · Monter le nouvel écran dans Projets
- **Prérequis** · E01, E02. **Écriture** · `agent/web/src/App.tsx`, `ui/GanttWorkspace.tsx`, `agent/web/src/project-gantt.css`.
- **Travail** · Ajouter la vue Diagramme dans Planning, charger le composant à la demande et relier projet actif, sous-navigation, état brouillon et rafraîchissement. Utiliser un point de montage unique et exposer la capacité serveur de l’éditeur.
- **Recette** · Changement de projet sans fuite de sélection ou de réponse tardive. Retour aux échéances et à l’ancien planning, URL directe et état lecteur vérifiés.

### GAN-E04 · Construire la table des tâches hiérarchique
- **Prérequis** · E02, E03. **Écriture** · `ui/TaskTreeTable.tsx`, `ui/TaskTreeTable.test.tsx`.
- **Travail** · Afficher groupes, tâches, jalons, identifiants, dates, avancement, durée et responsables. Ajouter largeur, ordre, visibilité de colonnes, repli, tri et navigation clavier. Préserver l’identité des lignes au rafraîchissement et isoler le tri d’affichage de l’ordre métier.
- **Recette** · Parcours clavier sur trois niveaux, tâche homonyme et ordre métier stable après tri. Défilement réactif et lecteur d’écran exploitable.

### GAN-E05 · Construire la chronologie et ses repères
- **Prérequis** · E02, E03. **Écriture** · `ui/Timeline.tsx`, `ui-lib/timeScale.ts`, `ui/Timeline.test.tsx`.
- **Travail** · Afficher en-têtes de jours, semaines, mois et années, zoom, aujourd’hui, jours chômés, tâche/groupe/jalon, progression, marqueurs et couleurs. Gérer numérotation des semaines civiles et relative au début du projet. Synchroniser les lignes et le défilement avec la table. Calculer les positions en jours civils.
- **Recette** · Zooms et repères alignés, week-end et jalon du même jour rendent correctement. Le scroll garde les mêmes lignes à 720p, 1080p et 1440p.

### GAN-E06 · Afficher et éditer les dépendances
- **Prérequis** · E04, E05, C12. **Écriture** · `ui/DependenciesLayer.tsx`, `ui/DependencyEditor.tsx`, `ui/DependencyEditor.test.tsx`.
- **Travail** · Afficher arêtes, direction et types, en gérant leur visibilité hors fenêtre. Créer, modifier ou retirer une relation depuis le diagramme ou le formulaire accessible. Afficher décalage et souplesse, et remonter un cycle au bon nœud.
- **Recette** · Création à la souris et au clavier, édition des quatre types, suppression, annulation et erreur de cycle. Le résultat reste lisible avec des lignes repliées.

### GAN-E07 · Construire l’édition métier des tâches
- **Prérequis** · E04, C12. **Écriture** · `ui/TaskEditor.tsx`, `ui/TaskEditor.test.tsx`.
- **Travail** · Fournir édition rapide et formulaire détaillé pour titre, durée, dates, contrainte, progression, priorité, état, notes, liens et styles. Afficher règles du champ et erreurs localisées. Gérer création, duplication et conversion en jalon selon les règles d’usage.
- **Recette** · Tâche créée puis éditée, date et durée incompatibles, jalon et tâche récapitulative, retour au champ en erreur et source existante préservée.

### GAN-E08 · Ajouter glisser-déposer, redimensionnement et aperçu commun
- **Prérequis** · E05, E06, E07, C13. **Écriture** · `ui/TimelineInteractions.tsx`, `ui/PlanPreview.tsx`, `ui/PlanPreview.test.tsx`.
- **Travail** · Convertir déplacements et changements de durée en opérations typées. Montrer projections temporaires, puis simulation serveur avec comparaison et raisons. Gérer Échap, confirmation, conflit, reprise du brouillon et action équivalente par formulaire.
- **Recette** · Décalage déplace une chaîne, annulation garde les données, conflit conserve le geste, validation atomique et remontée du focus dans les sorties clavier.

### GAN-E09 · Organiser et copier la structure du planning
- **Prérequis** · E04, E07, C13. **Écriture** · `ui/TaskTreeActions.tsx`, `ui/TaskTreeActions.test.tsx`.
- **Travail** · Ajouter monter/descendre, indenter/désindenter, multi-sélection, copie, collage et suppression/archivage explicites. Rattacher correctement les relations internes au groupe copié et signaler les liens externes qui requièrent un choix.
- **Recette** · Copier un groupe lié, annuler une suppression et déplacer un sous-groupe. Les références internes sont cohérentes et le presse-papiers s’applique via l’aperçu.

### GAN-E10 · Fournir vue, recherche et navigation
- **Prérequis** · E04, E05. **Écriture** · `ui/ViewOptions.tsx`, `ui-lib/viewPreferences.ts`, `ui/ViewOptions.test.tsx`.
- **Travail** · Ajouter recherche, filtres d’avancement, échéances, retard, responsable, chemin critique, date à atteindre et restauration de la dernière vue par projet et opérateur. Conserver contexte, sélection et accès direct à une tâche depuis une autre vue.
- **Recette** · Approcher une tâche cachée par filtre, ouvrir un lien profond et réinitialiser la vue. Deux opérateurs conservent leurs configurations.

### GAN-E11 · Intégrer les parcours .gan
- **Prérequis** · E03, E08, D15. **Écriture** · `ui/GanImportWizard.tsx`, `ui/GanExportDialog.tsx`, `ui/GanExchange.test.tsx`.
- **Travail** · Importer par sélecteur, montrer projet d’origine et version, proposer mode complet ou dates seules, afficher rapprochements et diagnostics et sélectionner le delta. Exposer révision d’export, profil, avertissements et téléchargement.
- **Recette** · Démonstration Windows et portail avec ajout, fusion, dates seules, export, réouverture GanttProject, erreur de parse et récupération d’un conflit.

### GAN-E12 · Raccorder fichiers Windows et portail
- **Prérequis** · E11. **Écriture** · `client-tauri/src/main.rs` et module natif `client-tauri/src/gantt_files.rs`, `ui-lib/files.ts`, `ui-lib/files.test.ts`.
- **Travail** · Réutiliser les dialogues autorisés, bornes de fichiers, conventions de téléchargement et composant web de repli. Prévoir sélection annulée, absence du serveur, chemin refusé, téléchargement non terminé et reprise explicite. Restreindre les accès natifs à la portée de l’utilisateur.
- **Recette** · Ouverture et enregistrement depuis Windows, téléchargement web équivalent, chemin protégé, liens Unicode et retour après annulation.

### GAN-E13 · Recetter l’éditeur et son accessibilité
- **Prérequis** · E08, E09, E10, E12. **Écriture** · `agent/web/src/components/gantt/*.test.tsx`, `agent/docs/gantt/recette-editeur.md`.
- **Travail** · Vérifier performance de lecture sur grand graphe, ergonomie souris/clavier, focus, zoom, contrastes et messages. Capturer les trois résolutions prescrites, vérifier Windows réel et portail privé isolé. Exécuter Vitest, TypeScript/Vite et les contrôles UX.
- **Recette** · Scénario complet créer → lier → déplacer → comparer → enregistrer → exporter. Captures et résultats lient chaque anomalie à une carte ou à un écart qualifié.

## Lot F · Ressources, colonnes, références et vues

### GAN-F01 · Gérer ressources, profils et rôles
- **Prérequis** · E03, C13. **Écriture** · `ui/ResourceEditor.tsx`, `ui/ResourceEditor.test.tsx`.
- **Travail** · Créer et modifier ressources, rôles, contacts, taux et indisponibilités. Réutiliser la fiche équipe et le référentiel personnes quand il existe un lien. Gérer création d’une ressource externe et archivage avec affectations existantes.
- **Recette** · Personne ERP liée par UUID et ressource externe homonyme distincte. Coordonnées et tarifs respectent les droits, l’archivage conserve l’historique.

### GAN-F02 · Éditer les affectations et les taux d’effort
- **Prérequis** · F01, E07, C09. **Écriture** · `ui/AssignmentEditor.tsx`, `ui/AssignmentEditor.test.tsx`.
- **Travail** · Affecter plusieurs personnes, saisir pourcentages et rôle de coordination, modifier ou retirer une allocation et simuler l’impact. Afficher le responsable Kiara et ses usages aux bons endroits.
- **Recette** · Deux affectations sur une tâche, changement de taux avec résultat de charge, validation, conflit et retrait historisé.

### GAN-F03 · Construire le diagramme de charge
- **Prérequis** · E05, F02, C09. **Écriture** · `ui/ResourceTimeline.tsx`, `ui/ResourceTimeline.test.tsx`.
- **Travail** · Afficher charge, capacité, absence et surcharge par période, navigation et regroupement par ressource/rôle. Rendre explicites les tâches qui contribuent à un total et fournir une vue tabulaire équivalente.
- **Recette** · Sur un recouvrement à 150 %, l’interface indique la période et les deux tâches. Une absence et un projet vide ont des états lisibles.

### GAN-F04 · Rendre les coûts utilisables
- **Prérequis** · F02, C10, B07. **Écriture** · `ui/TaskCosts.tsx`, `ui/TaskCosts.test.tsx`.
- **Travail** · Présenter coût calculé et coût manuel, règle d’origine et total par groupe ou projet. Montrer clairement l’unité ou la devise paramétrée selon profil, et respecter l’autorité des montants ERP lors d’un import ou d’une comparaison.
- **Recette** · Cas manuel/automatique, arrondi et changement d’affectation, affichage cohérent entre planning et export pour une personne habilitée.

### GAN-F05 · Gérer colonnes et propriétés personnalisées
- **Prérequis** · E04, C13, D08. **Écriture** · `gantt/custom_fields.py`, `ui/CustomColumns.tsx`, `tests/gantt/test_custom_fields.py`.
- **Travail** · Configurer propriétés typées, valeurs par défaut, validation, ordre, visibilité, renommage et archivage. Étendre tâches et ressources selon l’inventaire. Définir les conversions d’import et d’export indépendantes du nom affiché.
- **Recette** · Valeurs texte, nombre, date et booléen, changement de type simulé, valeurs manquantes et aller-retour de la configuration.

### GAN-F06 · Implémenter les colonnes calculées
- **Prérequis** · F05, A06. **Écriture** · `gantt/calculated_fields.py`, `ui/FormulaEditor.tsx`, `tests/gantt/test_calculated_fields.py`.
- **Travail** · Définir grammaire limitée aux opérations, fonctions et données de planning documentées et vérifiées. Résoudre dépendances, conversions et valeurs vides. Borner le calcul et associer les expressions importées non reconnues à un diagnostic explicite. Évaluer sur une projection en lecture seule, sans exécuter de SQL fourni sur l’ERP.
- **Recette** · Cas de référence, null, division par zéro, cycle entre colonnes, expression inconnue et restriction des champs de coût. Rapport d’équivalence de formules par profil.

### GAN-F07 · Créer et comparer les versions de référence
- **Prérequis** · C14, E05, D08. **Écriture** · `gantt/baseline_projection.py`, `ui/BaselineOverlay.tsx`, `tests/gantt/test_gantt_baseline.py`.
- **Travail** · Étendre les snapshots à la hiérarchie, aux dates et aux champs planifiés nécessaires à la comparaison. Rendre la superposition d’origine, le delta et l’archivage d’usage accessibles depuis le Gantt. Continuer à lire les baselines déjà stockées.
- **Recette** · Deux baselines sur un même projet, différence après déplacement, baseline legacy incomplète et preuve d’immutabilité des données capturées.

### GAN-F08 · Afficher chemin critique, marges et réseau PERT
- **Prérequis** · E05, E06, C08. **Écriture** · `ui/CriticalPathView.tsx`, `ui/PertGraph.tsx`, `ui/PertGraph.test.tsx`.
- **Travail** · Mettre en évidence les branches critiques et afficher les marges disponibles. Construire une vue PERT lisible, à disposition stable, avec navigation vers la tâche, zoom et alternative textuelle. Prendre en charge les variantes observées.
- **Recette** · Diamant, deux branches critiques et projet sans liens. La sélection PERT mène à la même tâche et aux mêmes dates que le Gantt.

### GAN-F09 · Éditer les calendriers et les règles visuelles du projet
- **Prérequis** · C01, C13, E03, E05. **Écriture** · `ui/CalendarEditor.tsx`, `ui/ChartSettings.tsx`, `ui/CalendarEditor.test.tsx`.
- **Travail** · Gérer semaine type, exceptions, calendrier de base, jours fériés et évènements récurrents. Exposer réglages de repères, styles, champs affichés et période du projet. Simuler l’incidence d’une exception avant validation.
- **Recette** · Samedi travaillé, jour férié ajouté et choix de repère. Une modification de calendrier montre le décalage attendu et garde le lien avec la baseline.

### GAN-F10 · Raccorder historique, annulation et récupération
- **Prérequis** · E08, E09, F07. **Écriture** · `gantt/undo.py`, `ui/PlanningHistory.tsx`, `tests/gantt/test_gantt_undo.py`.
- **Travail** · Conserver les annulations de brouillon, exposer les événements durables et simuler une contre-opération pour un changement publié. Traiter les collisions et dépendances créées entre-temps. Réutiliser la récupération de brouillon et les versions de référence.
- **Recette** · Annuler/refaire un geste, rejeter une contre-opération devenue incompatible, retrouver un brouillon après fermeture et vérifier un historique lisible avec acteur et causalité.

## Lot G · Échanges, rapports et collaboration

### GAN-G01 · Importer et exporter en CSV
- **Prérequis** · A07, D10, D14, E11. **Écriture** · `gantt/exchange/csv.py`, `ui/CsvExchange.tsx`, `tests/gantt/test_gantt_csv.py`.
- **Travail** · Prendre en charge les profils de délimiteurs et de colonnes observés, encodages, citations, sauts de ligne, dates, regroupements, IDs et dépendances disponibles. Ajouter un aperçu de correspondance et neutraliser les valeurs interprétables comme formules lors d’un export ouvert dans un tableur.
- **Recette** · Aller-retour CSV de référence, UTF‑8, point-virgule, note multilignes et champ ambivalent. Les conversions et limites du profil figurent dans le rapport.

### GAN-G02 · Fournir l’échange tableur
- **Prérequis** · G01, A07. **Écriture** · `gantt/exchange/spreadsheet.py`, `ui/SpreadsheetExchange.tsx`, `tests/gantt/test_gantt_spreadsheet.py`.
- **Travail** · Implémenter les directions et formats Excel confirmés par A07, en réutilisant les bibliothèques disponibles dans Kiara. Exposer colonnes, feuilles, données typées et limites de compatibilité. Distinguer les fichiers tableur réels des profils CSV destinés à Excel.
- **Recette** · Fichier ouvert et vérifié dans un tableur, accents et dates exactes. Si un format additionnel est présent, preuve correspondante pour chaque direction observée.

### GAN-G03 · Importer et exporter avec Microsoft Project
- **Prérequis** · A07, D10, D14, C15. **Écriture** · `gantt/exchange/msproject/`, `ui/MsProjectExchange.tsx`, `tests/gantt/test_gantt_msproject.py`.
- **Travail** · Tester les profils disponibles du produit de référence, notamment MSPDI XML et les formats MPX/MPP dans les directions observées. Choisir une implémentation indépendante ou une dépendance licenciée et vérifiée pour chaque format. Mapper jours/heures, liens, contraintes, rôles, calendriers et ressources. Qualifier l’étendue des conversions et avertir avant modification des dates.
- **Recette** · Rapport par format avec ouverture et réexport compatibles, tests de fins de journée, durées et jours chômés, et rapport d’écarts sur champs non représentables.

### GAN-G04 · Importer les calendriers iCalendar
- **Prérequis** · A07, C01, F09. **Écriture** · `gantt/exchange/ical.py`, `ui/CalendarImport.tsx`, `tests/gantt/test_gantt_ical.py`.
- **Travail** · Extraire événements sur journée entière ou horodatés, récurrences et exceptions selon les capacités confirmées. Proposer calendrier, période et politique de doublon. Prévisualiser les jours concernés et le recalcul avant application.
- **Recette** · Fichier `.ics` avec récurrence, changement d’heure et doublon. La seconde importation du même contenu conserve un calendrier cohérent.

### GAN-G05 · Construire la projection commune des rapports
- **Prérequis** · B05, D14, F03, F07, F08. **Écriture** · `gantt/reports/projection.py`, `ui-lib/reportProjection.ts`, `tests/gantt/test_gantt_report_projection.py`.
- **Travail** · Définir dimensions, période, sélection, colonnes, légende, graphiques et révision du rendu. Filtrer les champs selon droits et partager le même contrat avec les exporteurs et impression.
- **Recette** · Sélection par période et lignes, rendu sans données et identité de révision confirmée entre rapport tabulaire et diagramme.

### GAN-G06 · Générer les images et préparer l’impression
- **Prérequis** · G05. **Écriture** · `gantt/reports/images.py`, `ui/ChartExport.tsx`, `tests/gantt/test_gantt_images.py`.
- **Travail** · Générer PNG/JPEG selon profil, Gantt et charge des ressources, PERT si confirmé par A07. Fournir plage, échelle, largeur, fond, légende et découpe pour les gros diagrammes. Préparer l’impression via aperçu système.
- **Recette** · Images lisibles aux tailles choisies, export partiel et dossier Windows avec caractères spéciaux. Les grands diagrammes respectent les limites et donnent un moyen de découpe.

### GAN-G07 · Générer les rapports HTML
- **Prérequis** · G05. **Écriture** · `gantt/reports/html.py`, `ui/HtmlReportOptions.tsx`, `tests/gantt/test_gantt_html.py`.
- **Travail** · Créer un rapport statique original avec synthèse, tâches, ressources, calendrier et diagrammes. Proposer les choix d’export confirmés et produire un fichier ou paquet autonome qui reste ouvrable localement. Assainir les champs de texte et liens.
- **Recette** · Lecture hors réseau et concordance dates/révision, thème lisible, données utilisateur affichées comme telles.

### GAN-G08 · Générer les rapports PDF
- **Prérequis** · G05. **Écriture** · `gantt/reports/pdf.py`, `ui/PdfReportOptions.tsx`, `tests/gantt/test_gantt_pdf.py`.
- **Travail** · Réutiliser une filière PDF de Kiara ou une dépendance validée. Fournir sélection des sections, plage, format papier, orientation, pagination et échelle. Préserver le texte et des diagrammes lisibles sur documents longs.
- **Recette** · Rapport de synthèse, rapport sur grosse période et planche large exportés, puis vérifiés après rendu à des résolutions de lecture et d’impression raisonnables.

### GAN-G09 · Raccorder export automatisé et gestion des rapports
- **Prérequis** · G01, G02, G03, G06, G07, G08. **Écriture** · `gantt/reports/jobs.py`, `agent/backend/app/routers/project_gantt_format_exports.py`, `maintenance/export_gantt.py` si entrée CLI, `agent/tests/test_gantt_report_jobs.py`.
- **Travail** · Brancher les exporteurs à la file de travaux Kiara et exposer le parcours CLI/automatisation relevé. Prévoir révision fixée, suivi, limites, annulation, reprise et expiration des fichiers. Donner des messages d’échec et résultats stables pour le traitement en lot.
- **Recette** · Export long annulé, sortie en lot contrôlée, reprise après incident et téléchargement par une personne autorisée. Les exports courants restent accessibles via l’interface.

### GAN-G10 · Couvrir dossiers locaux et partages
- **Prérequis** · A07, E12, D15. **Écriture** · `client-tauri/src/gantt_files.rs`, `ui/SharedFileActions.tsx`, `agent/docs/gantt/recette-fichiers.md`.
- **Travail** · Couvrir ouverture, ouvrir récemment, enregistrer sous, emplacement réseau autorisé et disque cloud monté. Détecter fichier changé depuis l’ouverture, refus d’accès et partage en lecture seule. Enregistrer les exports avec remplacement cohérent lorsque le système le permet.
- **Recette** · Deux sessions sur un partage fictif, déconnexion en écriture, conflit de contenu et reprise avec copie séparée. La version d’origine reste récupérable.

### GAN-G11 · Couvrir WebDAV et les parcours cloud
- **Prérequis** · A07, D15, G10. **Écriture** · `gantt/exchange/remote_files.py`, `ui/RemoteProjectActions.tsx`, `agent/tests/test_gantt_remote_exchange.py`.
- **Travail** · Implémenter WebDAV sur les connexions configurées, avec authentification via les dispositifs existants, versions/ETag et comportement de verrouillage confirmé. Couvrir les parcours de collaboration de référence par partage Kiara, droits, révisions, historique et récupération. Pour un échange avec le service GanttProject Cloud existant, vérifier les mécanismes publiquement supportés et proposer le parcours fichier documenté si la connexion directe reste indisponible. Traiter les autres destinations confirmées par A07 dans la même matrice de parité.
- **Recette** · Faux serveur WebDAV, deux opérateurs Kiara en concurrence, session expirée, fichier modifié hors Kiara et export/import de secours. La matrice distingue parcours équivalent et interopérabilité directe vérifiée.

### GAN-G12 · Fermer la couverture d’échange
- **Prérequis** · G04, G09, G11, E13, F10. **Écriture** · `agent/backend/app/routers/project_gantt_format_imports.py`, `agent/tests/test_gantt_format_import_api.py`, `agent/docs/gantt/parite.md`, `agent/docs/gantt/recette-echanges.md`.
- **Travail** · Raccorder sur la transaction commune les imports CSV, tableur, Microsoft Project, iCalendar et fichiers distants. Rejouer chaque ligne échange/partage/export de A07. Ajouter des tâches ciblées pour tout menu ou module pertinent découvert tardivement. Documenter profils, dépendances, formats historiques, pertes explicites et parcours d’accès.
- **Recette** · Les preuves montrent chaque direction annoncée, avec comparaison sur un projet réaliste et vérification des droits. Le niveau de couverture reste lisible pour les fonctions dépendantes d’un tiers.

### GAN-G13 · Éditer un planning local hors ligne
- **Prérequis** · C15, D15, E13, F10, G10. **Écriture** · `client-qwen/gantt_local.py`, `client-qwen/kiara-relay.spec`, `client-qwen/test_gantt_local.py`, `client-tauri/src/main.rs`, `ui-lib/localSession.ts`. Identifier le fichier de montage HTTP du relais avec l’intégrateur avant de le modifier.
- **Travail** · Lever les dépendances ERP du cœur de calcul et du codec par le contrat B02. Les empaqueter avec la filière PyInstaller du relais Kiara. Fournir, sur son origine locale existante, les opérations type B06 pour une session sans connexion. Implémenter document vide, ouverture, édition, simulation, enregistrement atomique et sauvegarde de récupération dans le profil local protégé. Associer à chaque fichier version/empreinte et détection d’une modification externe.
- **Recette** · Réseau coupé avant lancement et absence de runtime externe installé, créer puis éditer un fichier, recalculer, forcer une fermeture, restaurer le brouillon et réouvrir le fichier avec GanttProject. Sur le corpus, moteur embarqué et serveur donnent les mêmes dates et motifs.

### GAN-G14 · Rattacher un fichier local à un projet partagé
- **Prérequis** · G13, D11, B07. **Écriture** · `ui/LocalProjectTransfer.tsx`, `ui/LocalProjectTransfer.test.tsx`, `agent/docs/gantt/recette-hors-ligne.md`.
- **Travail** · Proposer le transfert explicite depuis le fichier local vers un projet autorisé. Reprendre identité externe, mappage et révision dans l’aperçu serveur. Présenter les conflits de versions, tâches et calendriers et laisser choisir l’issue par modification. Vérifier que réduire les droits ou changer de projet invalide l’aperçu.
- **Recette** · Éditer le fichier sans réseau, modifier la même tâche via le portail, reconnecter, fusionner et réexporter. Même planning après validation sur Tauri et web, brouillon local récupérable si le transfert est refusé ou échoue.

## Lot H · Assistant Kiara et scénarios de planning

### GAN-H01 · Fixer le contrat des outils IA
- **Prérequis** · B06, B07, C11. **Écriture** · `agent/docs/gantt/outils-ia.md`.
- **Travail** · Définir outils de lecture, synthèse, recherche de tâche, calcul de simulation et création de proposition. Fixer paramètres typés, réponses paginées, portée projet et budgets de sortie. Les ordres d’application passent par l’approbation Kiara.
- **Recette** · Contrat illustré pour consultation, simulation, homonymie, erreur de permission et révision périmée.

### GAN-H02 · Donner accès aux données de planning
- **Prérequis** · H01, B05, C14. **Écriture** · `lanceur/assistant_gantt_read.py`, `lanceur/test_assistant_gantt_read.py`, `gantt/assistant_read.py`, `agent/tests/test_gantt_assistant_read.py`.
- **Travail** · Autoriser l’assistant à lire calendrier, tâches, jalons, dépendances, charge et versions de référence par projet. Limiter ce qui remonte dans le contexte et rendre les dates sourcées accessibles depuis la réponse. Réutiliser la même identité d’opérateur que la conversation.
- **Recette** · Résoudre une tâche via UUID ou recherche, indiquer révision et lien, refuser la lecture d’un autre projet et filtrer les coûts.

### GAN-H03 · Simuler les changements en langage naturel
- **Prérequis** · H01, C12, C15. **Écriture** · `lanceur/assistant_gantt_simulation.py`, `lanceur/test_assistant_gantt_simulation.py`, `gantt/assistant_simulation.py`, `agent/tests/test_gantt_assistant_simulation.py`.
- **Travail** · Traduire une intention en opérations typées, demander une précision pour un objet non résolu, calculer sur un scénario temporaire. Retourner échéances avant/après, charge, risques et causes issues du moteur. Autoriser plusieurs variantes sans changer de révision.
- **Recette** · « Décale la revue de cinq jours ouvrés » avec FAT et livraison en cascade, comparaison de deux variantes, et vérification de la base au même état après simulation.

### GAN-H04 · Préparer des propositions applicables
- **Prérequis** · H02, H03, C13. **Écriture** · `lanceur/assistant_commands.py`, `lanceur/test_assistant_commands.py`, `gantt/assistant_proposals.py`, `agent/tests/test_gantt_assistant_proposals.py`.
- **Travail** · Raccorder les adaptateurs de lecture et de simulation au mécanisme des outils auditables. Créer un reçu opaque de proposition lié au projet, à l’opérateur, à la conversation, à la révision et au contenu simulé. Présenter dates, tâches et conséquences. Réutiliser l’approbation native et le journal d’idempotence au moment de l’application. Gérer refus, expiration ou modification concurrente.
- **Recette** · Accorder/refuser, rejouer sans double application, invalider une proposition périmée et vérifier qu’un second opérateur ne peut pas l’utiliser.

### GAN-H05 · Afficher les propositions dans le Gantt et le chat
- **Prérequis** · H04, E08. **Écriture** · `ui/AssistantPlanReview.tsx`, adaptateur convo de `client-qwen/` et tests ciblés.
- **Travail** · Relier une réponse à l’aperçu des lignes et dates affectées. Utiliser les mêmes libellés, raisons, validation et accès direct que l’éditeur. Actualiser la révision visible après confirmation et permettre la reprise après rechargement.
- **Recette** · Ouvrir la proposition depuis le chat projet et le Gantt, refuser, accepter, reprendre après rechargement et constater le même résultat sur portail et Windows.

### GAN-H06 · Relier les sources du projet aux suggestions
- **Prérequis** · H02, H04, C14. **Écriture** · `gantt/assistant_evidence.py`, raccord ciblé aux services de jalons, `agent/tests/test_gantt_assistant_evidence.py`.
- **Travail** · Associer à une proposition les mails, comptes rendus et documents déjà autorisés. Exposer citation, distinction date explicite/inférée, confirmation et provenance. Respecter les délais et validations de preuve actuels.
- **Recette** · Une réunion suggère une date prévisionnelle, une preuve contradictoire est visible, la citation s’ouvre et les données contractuelles gardent leurs commandes métier.

### GAN-H07 · Proposer des ajustements de charge
- **Prérequis** · F03, H03, H04. **Écriture** · `gantt/resource_scenarios.py`, tests de scénarios et contrat H01.
- **Travail** · Construire des simulations Kiara de réaffectation et décalage pour une surcharge identifiée. Comparer les impacts, la disponibilité, les délais et les engagements. Distinguer dans l’interface cette aide Kiara de la charge observée du profil compatible.
- **Recette** · Deux options pour une même surcharge, dates et charge vérifiées par le moteur, décision humaine enregistrée.

### GAN-H08 · Vérifier la portée des contenus et des outils
- **Prérequis** · H02, H04, H06. **Écriture** · `agent/tests/test_gantt_assistant_scope.py`, tests lanceur associés.
- **Travail** · Vérifier que notes, descriptions et colonnes importées restent des données. Tester changement de rôle, révocation, références hors projet et requêtes excessives. Vérifier qu’un résultat de moteur accompagné d’un texte d’utilisateur reste correctement délimité dans le contexte de l’assistant.
- **Recette** · Scénarios adverses de données internes fictives, autorisation par projet, refus de mutation directe et journal sans données étrangères.

### GAN-H09 · Recetter l’assistant avec un projet pilote
- **Prérequis** · H05, H06, H07, H08. **Écriture** · `agent/docs/gantt/recette-ia.md`, suites de scénario multi-services.
- **Travail** · Rejouer consultation du chemin critique, explication d’un glissement, nouvelle contrainte, réaffectation, modification groupée, conflit et retour à la référence. Mesurer la réponse et la part des explications traçables. Rejouer avec Qwen local et la voie Hermes lorsque disponibles.
- **Recette** · Toutes les dates citées proviennent du service ou d’une source exposée. Une mutation validée apparaît dans l’historique au même identifiant que l’aperçu.

## Lot I · Qualification, reprise des projets et livraison

### GAN-I01 · Construire la batterie de régression inter-lots
- **Prérequis** · C15, D15, E13, F10, G12, G14, H09. **Écriture** · `agent/tests/gantt/` pour intégration, tests TypeScript ciblés, `agent/docs/gantt/qualification.md`.
- **Travail** · Assembler validations de modèles legacy, calcul, CRUD, import/export, collaboration, IA et archives. Ajouter cas limites de grands fichiers, grands graphes et panne du serveur. Mettre en place suite locale rapide et suite exhaustive distincte.
- **Recette** · Rapport d’exécution pytest, tests frontend, build et vérification source. Échecs non silencieux et cas reproductibles au checkout annoncé.

### GAN-I02 · Vérifier charge et protections de l’application
- **Prérequis** · I01. **Écriture** · `agent/docs/gantt/performance.md`, scénarios de charge isolés.
- **Travail** · Mesurer import, calcul, opérations simultanées, taille du cache et du journal, mémoire et opérations graphiques. Fixer limites à partir du corpus et mesurer marge sur la taille des projets pilotes. Vérifier arrêt, reprise, saturation et nettoyage des fichiers temporaires.
- **Recette** · Tableau p50/p95, tailles et configuration, scénario de saturation sans perte de révision et seuils reproductibles. Les limites sont visibles dans les messages utilisateur.

### GAN-I03 · Répéter migration et retour arrière
- **Prérequis** · B08, I01. **Écriture** · `agent/docs/gantt/migration-et-retour.md`, recettes sur base et fichiers copiés.
- **Travail** · Mesurer sauvegarde avant migration, réexécution, restauration et bascule de capacité. Vérifier ce que l’ancien binaire peut lire en présence de nouvelles données et prévoir export ou conservation des écritures post-bascule avant tout retour. Rejouer dans l’ordre sur une copie à l’emplacement prévu.
- **Recette** · Comparaison des comptes, identités, tâches, jalons, historiques et empreintes après restauration. Une interruption simulée à chaque étape a un chemin de récupération testé.

### GAN-I04 · Préparer les plannings existants du pilote
- **Prérequis** · D15, E13, I03. **Écriture** · `agent/docs/gantt/reprise-projets-pilotes.md`.
- **Travail** · Inventorier les copies de fichiers disponibles, relever versions et sources, choisir deux profils de projet représentatifs et faire correspondre les personnes et jalons. Importer sur environnement de recette, expliquer les écarts et tester le réexport. Faire relire les dates et l’historique par l’opérateur référent.
- **Recette** · Rapport de simulation par projet avec avant/après, affectations, avertissements, date de livraison et méthode reproductible de validation par le métier.

### GAN-I05 · Qualifier Windows, portail privé et Linux
- **Prérequis** · I02, I04. **Écriture** · `agent/docs/gantt/qualification-plateformes.md`, `maintenance/verify_project.py` et ses tests de couverture si extension nécessaire.
- **Travail** · Exécuter build Tauri Windows et web, puis qualifier le candidat Linux selon le canal en vigueur. Inclure code d’accès, téléchargement, sélecteur fichier, clavier, contraste, résolutions et édition locale réseau coupé suivie d’un transfert explicite. Vérifier l’accès au projet authentifié sur chacun des clients.
- **Recette** · Captures et journaux par plateforme avec résultat réellement observé. Toute plateforme indisponible figure avec preuve à obtenir avant sa qualification.

### GAN-I06 · Documenter la migration et les usages
- **Prérequis** · I04, H09, G12, G14. **Écriture** · `GUIDE-ASSISTANT-KIARA.md`, `agent/docs/gantt/guide-planning.md`, `agent/docs/gantt/compatibilite-gan.md`.
- **Travail** · Expliquer import complet et dates seules, calendrier, simulation, édition locale et projet partagé, reprise, conflits, export et migration depuis les formats annexes. Annoter les profils et différences connues. Donner un exercice complet sur projet fictif.
- **Recette** · Un opérateur peut suivre le guide pour importer, déplacer une tâche, accepter la simulation et ouvrir le résultat dans GanttProject.

### GAN-I07 · Préparer et contrôler les livrables
- **Prérequis** · I03, I05, I06. **Écriture** · filière `maintenance/` existante et `agent/docs/gantt/livraison.md`.
- **Travail** · Vérifier versions coordonnées serveur/clients, migration incluse, capacités déclarées, packaging Windows et portail, notices et licences de dépendances. Générer les preuves des livrables par la filière de Kiara et définir les critères de promotion.
- **Recette** · Artefacts et empreintes réconciliés, manifeste conforme à la filière, démarrage sur copie, accès par ancien client et contrôle des fontes/assets exportés.

### GAN-I08 · Déployer sur un pilote et étendre par étapes
- **Prérequis** · I07. **Écriture** · `agent/docs/gantt/suivi-deploiement.md` et configuration de livraison validée pour le pilote.
- **Travail** · Activer d’abord le pilote suivant les procédures et autorisations de publication Kiara. Observer recalcul, droits, conflits, exports et sauvegarde. Comparer l’empreinte du planning à la recette, vérifier le retour et promouvoir par groupes quand les critères sont atteints.
- **Recette** · Parcours vérifié depuis un poste Windows et le portail, sauvegarde restaurable, écarts traités et résultat signé dans le suivi du lot.

### GAN-I09 · Clore la couverture et tenir la suite
- **Prérequis** · I08. **Écriture** · `agent/docs/gantt/parite.md`, `CONTEXTE-PROJET.md`, `ARCHITECTURE-ACTUELLE.md`.
- **Travail** · Relire inventaire et matrice, vérifier les résultats par version et plateformes, relier livraison et preuves, documenter les écarts maintenus et les dépendances. Prévoir la comparaison des futures versions de référence au corpus.
- **Recette** · Chaque ligne a un résultat attesté ou un écart avec traitement et propriétaire. La formule « parité complète » est réservée aux parcours effectivement vérifiés.

## Répartition initiale

| Front de travail | Cartes prêtes en premier | Point de synchronisation |
| --- | --- | --- |
| Observation fonctionnelle | A01, puis A02–A04 selon leurs prérequis | A08 publie les résultats attendus pour le calcul et les échanges. |
| Intégration données Kiara | B01 en parallèle d’A01 | B02 relie les observations au contrat, B09 autorise les autres implémentations. |
| Moteur | C01 et C03 en parallèle après B09 | C07 réunit calendriers, arêtes et contraintes, C15 vérifie la parité. |
| Fichiers et interface | D01, E01 et E02 après B09 | D15 et E11 raccordent l’éditeur, le codec et l’import de dates. |
| Capacités avancées | F01, F08 et H01 dès satisfaction de leurs prérequis | G12, G14 et H09 fournissent les preuves à I01. |

**Fichiers partagés.** Appliquer A03 avant D15, D15 avant G12, et G12 avant I09 sur la matrice de parité. C14 enregistre d’abord le routeur principal, puis l’intégrateur raccorde les routeurs de D11, D14, G09 et G12 dans `agent/app/main.py` à la réception de chaque carte. L’intégrateur met à jour le contrat H01 après H07. Le montage UI et la navigation restent sous responsabilité E03. Les migrations et le dossier des preuves de publication suivent un ordre d’intégration unique. Les sources d’empaquetage du relais sont intégrées après les dialogues natifs et les actions de fichier, dans l’ordre E12, G10, G13.
