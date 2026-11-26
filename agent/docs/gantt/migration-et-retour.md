# Migration du schéma Gantt et retour arrière (GAN-I03)

Procédure rejouée sur des copies de fichiers, dans l'ordre où un pilote la vivrait :
sauvegarde, migration, écritures après bascule, export de ces écritures, retour,
comparaison. Aucune base de production n'a été ouverte.

Mesures du 25 novembre 2026, Windows 11, Python 3.12.14, base SQLite d'essai de
200 tâches et 5 projets (32 768 octets).

## Ce que fait la migration

`install_gantt_schema(engine, *, backup)` dans
`agent/backend/app/services/project_planning_migration.py` :

1. lit le schéma existant et calcule les tables Gantt manquantes ;
2. refuse si une table Gantt présente a divergé (colonnes, clés, index, contraintes) ;
3. refuse si `projects` ou `tasks` est absent ;
4. appelle la sauvegarde fournie par l'appelant — jamais l'inverse ;
5. crée les seules tables manquantes, sans semer de données ni toucher aux colonnes
   existantes.

Une base déjà migrée ne déclenche ni sauvegarde ni DDL : l'appel est rejouable, ce qui
rend une reprise sans risque après une interruption.

Une base Gantt antérieure peut avoir `project_planning_resources` sans la
colonne `rates`. L’installateur valide le reste du schéma, vérifie la sauvegarde,
puis ajoute cette colonne avec la valeur vide `{}`. Les ressources existantes
conservent leur identité. Une autre divergence reste un motif de refus.

## Mesures relevées

| Étape | Durée | Taille du fichier |
| --- | --- | --- |
| copie de sauvegarde | 1,3 ms | 32 768 octets, empreinte identique à la source |
| migration (7 tables) | 61,8 ms | 188 416 octets |
| retour (copie de la sauvegarde) | 1,1 ms | 32 768 octets |
| lecture après retour | — | 200 tâches, aucune table Gantt |

La migration multiplie la taille du fichier par 5,7 sur ce cas : les sept tables Gantt
et leurs index sont créés vides. C'est le coût d'installation, pas un changement des
données métier.

## Ordre de la procédure

1. **Arrêt de l'écriture.** Aucune session ne doit écrire pendant la copie. Le service
   de migration ne coupe pas les accès à lui seul.
2. **Sauvegarde mesurée.** Copie du fichier SQLite hors du répertoire actif, avec
   empreinte SHA-256 notée. Vérifier que la copie se relit (`PRAGMA integrity_check`).
3. **Migration.** Appel de `install_gantt_schema` avec la sauvegarde en paramètre. La
   sauvegarde est prise avant tout DDL : le test `test_sauvegarde_avant_tout_ddl` du lot
   B04 le prouve en inspectant les tables au moment de l'appel.
4. **Contrôle immédiat.** Comptes, identifiants, titres et échéances des tables métier
   doivent être inchangés. Les sept tables Gantt doivent exister, vides.
5. **Bascule de capacité.** Le nouveau binaire écrit dans les tables Gantt. C'est le
   point de non-retour fonctionnel : l'ancien binaire les ignore mais ne les lit pas.
6. **Export des écritures post-bascule.** Avant tout retour, les tâches, jalons,
   affectations et liens créés après la bascule doivent être exportés (JSON ou `.gan`).
   Sans cet export, un retour les perd : la sauvegarde est antérieure.
7. **Retour.** Arrêt du service, remplacement du fichier par la sauvegarde, redémarrage
   de l'ancien binaire. Les tables Gantt disparaissent avec le fichier.
8. **Rejeu.** Les écritures exportées se rejouent sur la base restaurée, avec les mêmes
   identifiants.

## Comparaison après retour

Critères vérifiés par `agent/tests/test_gantt_migration_retour.py` :

| Critère | Vérification |
| --- | --- |
| comptes | nombre de projets et de tâches identique à l'avant-migration |
| identités | couples `(id, titre)` de projets et `(id, projet, titre, échéance)` de tâches identiques |
| empreintes | SHA-256 du fichier sauvegardé identique à celui d'avant migration |
| absence de résidu | aucune table `project_planning_*` après restauration |
| écritures post-bascule | export puis rejeu produisent exactement l'état d'après bascule |

Cinq tests couvrent ce parcours, dont deux interruptions :

| Interruption | Chemin de récupération testé |
| --- | --- |
| sauvegarde impossible (disque plein) | aucune table créée, fichier inchangé (même empreinte) |
| migration partielle (table supprimée) | relance de `install_gantt_schema` : seule la table manquante est recréée, après une nouvelle sauvegarde |
| migration terminée deux fois | deuxième appel sans sauvegarde et sans DDL, empreinte du fichier inchangée |

## Ce que l'ancien binaire peut lire

Après migration, l'ancien binaire lit toujours `projects`, `tasks` et les autres tables
métier : la migration est strictement additive. Il ignore en revanche les sept tables
Gantt, donc les tâches, jalons et liens saisis après la bascule n'existent pas pour lui.
C'est la raison de l'étape 6 : exporter avant de revenir.

Un `.gan` exporté reste lisible par GanttProject lui-même, ce qui donne une seconde voie
de conservation indépendante de la base.

## Limites

- Base SQLite uniquement : aucune répétition sur PostgreSQL ni sur une base distante.
- Les mesures viennent d'une base d'essai de 200 tâches, pas d'une base de production.
- Le service ne prend pas la sauvegarde : c'est l'appelant (script d'exploitation) qui la
  fournit, et donc qui doit la mesurer.
- Aucun retour n'a été joué avec les deux binaires réellement installés côte à côte ; la
  bascule est simulée par remplacement de fichier.
- Les 5 tests citent `agent/tests/test_gantt_migration_retour.py` ; ils tournent sur des
  fichiers temporaires et ne touchent jamais `data/`.
