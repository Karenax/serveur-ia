# Modèle de données Gantt

Carte **GAN-B03** · Rédigé le 24 novembre 2026, après les mesures A05–A07, le protocole A08
et le contrat B02.

**Statut : sept tables déclarées, protégées, installables.** Les tables existent dans
[`project_planning_models.py`](../../backend/app/project_planning_models.py), leurs
contraintes sont vérifiées par douze tests sur une base SQLite en mémoire
([`test_gantt_models.py`](../../tests/test_gantt_models.py)) et leur installation par huit
tests de migration ([`test_project_planning_gantt_migration.py`](../../tests/test_project_planning_gantt_migration.py)).
Aucune donnée de production n'a été migrée à ce jour : l'installateur existe, il n'a pas
encore tourné sur la base utilisateur.

## Principe

Ces tables **ajoutent** ce que le contrat de calcul exige et que les tables métier ne
portent pas. Elles ne renomment rien, ne remplacent rien et ne dupliquent pas les champs
existants :

| Ce qui existe déjà | Où il reste | Ce que les tables Gantt ajoutent |
| --- | --- | --- |
| `Project`, `Task`, `Milestone` | `backend/app/models.py` | Rien : ce sont les identités métier |
| Dates saisies, heures prévues, responsable | `TaskPlan`, `MilestonePlan` | Le parent Gantt, la contrainte, le calendrier, l'ordre |
| Baselines, journal | `PlanningBaseline`, `PlanningChange` | Rien : ce sont des objets d'historique |
| Préférences d'affichage | Préférences utilisateur | Rien : voir « Données de projet et préférences » |

Une tâche existante sans ligne Gantt reste lisible et planifiable par les parcours
actuels : les nouvelles tables sont facultatives, jamais un préalable à l'affichage d'un
projet.

## Les sept tables

| Table | Rôle | Clé |
| --- | --- | --- |
| `project_planning_calendars` | Semaine type et jours fériés | `id` |
| `project_planning_task_details` | Métadonnées Gantt d'une tâche | `task_id` (la tâche métier) |
| `project_planning_task_edges` | Arêtes du graphe | `id`, unicité par triplet |
| `project_planning_resources` | Ressources et rôles | `id` |
| `project_planning_allocations` | Affectations et charges | `id`, unicité tâche/ressource |
| `project_planning_absences` | Absences d'une ressource | `id` |
| `project_planning_exchange_identities` | Identité d'échange | `id`, deux unicitées |

### Calendriers

`project_id`, `name`, `week` (JSON, sept booléens, lundi d'abord, `true` = travaillé),
`holidays` (JSON, dates civiles ISO), `revision`, `created_at`, `updated_at`.
Unicité `(project_id, name)` : un projet a un seul calendrier « Standard ». Le contenu
JSON suit exactement la forme du contrat B02, pour qu'une projection n'ait pas à le
réécrire.

### Métadonnées de tâche

| Colonne | Sens |
| --- | --- |
| `task_id` | Clé primaire, référence `tasks.id` avec suppression en cascade |
| `project_id` | Portée projet, contrôlée par les clés composites des autres tables |
| `parent_task_id` | Parent Gantt, **même projet obligatoire** |
| `calendar_id` | Calendrier utilisé, suppression protégée |
| `order_index` | Ordre d'affichage et d'export |
| `constraint_code`, `constraint_date` | Contrainte 0 à 3 et sa date |
| `start_date`, `end_date` | Dates planifiées de la ligne Gantt |
| `actual_start`, `actual_end` | Réalisé constaté, jamais recalculé |
| `custom_properties` | Propriétés personnalisées, pour ne rien perdre à la réexportation |
| `origin` | Données d'origine utiles à la réexportation (libellés, rangs, source) |
| `updated_at` | Dernière écriture |

Unicité `(project_id, task_id)`, et non la seule clé primaire : c'est cette paire qui
permet aux clés composites de garantir la portée projet.

### Arêtes

`project_id`, `predecessor_task_id`, `successor_task_id`, `link_type` (1 à 4),
`lag_days` (entier, signe libre), `hardness` (`forte` ou `souple`).
Unicité `(project_id, predecessor_task_id, successor_task_id)` : une seule arête par
couple, quel que soit son type — un second lien entre les mêmes tâches serait une donnée
ambiguë, pas une nuance.

### Ressources, affectations, absences

- Ressource : `project_id`, `name`, `role`, `contacts`, `phone`, `active`. Unicité
  `(project_id, name)`.
- Affectation : `project_id`, `task_id`, `resource_id`, `role`, `load_percent` (≥ 0),
  `responsible`. Unicité `(task_id, resource_id)` : une charge par couple, à ajuster plutôt
  qu'à dupliquer.
- Absence : `resource_id`, `start_date`, `end_date`, avec `end_date >= start_date` et des
  dates de dix caractères.

### Identité d'échange

`project_id`, `entity_kind` (`task`, `milestone`, `resource`, `calendar`, `project`),
`entity_id`, `scheme`, `external_id`.

Deux unicitées, pour deux erreurs différentes :

1. `(project_id, scheme, external_id)` — un identifiant externe ne désigne qu'un objet.
   C'est la protection contre le doublon d'import, l'erreur qui casse une réexportation.
2. `(project_id, entity_kind, entity_id, scheme)` — un objet n'a qu'une identité par
   schéma. Un même `.gan` réimporté ne peut pas produire deux correspondances pour la même
   tâche.

`scheme` est un nom d'outil ou de format (`ganttproject`, `mpx`, `csv`), jamais un chemin
de fichier : un chemin change, une identité ne doit pas.

## Contraintes d'intégrité et ce qu'elles empêchent

Les clés composites ne sont pas décoratives. Chacune correspond à un test qui insère la
donnée fautive et vérifie que la base refuse.

| Contrainte | Ce qu'elle empêche | Test |
| --- | --- | --- |
| `fk_planning_edge_predecessor` / `_successor` sur `(project_id, task_id)` | Une arête entre deux projets | `test_arete_interprojet_refusee` |
| `fk_planning_task_detail_parent` sur `(project_id, parent_task_id)` | Un parent pris dans un autre projet | `test_parent_d_un_autre_projet_refuse` |
| `uq_planning_exchange_external` | Deux objets pour un même identifiant externe | `test_doublon_identite_externe_refuse` |
| `fk` calendrier, `ON DELETE RESTRICT` | Supprimer un calendrier encore utilisé | `test_calendrier_reference_protege` |
| `fk` ressource, `ON DELETE RESTRICT` | Retirer une ressource encore affectée | `test_ressource_affectee_non_supprimable` |
| `fk` tâche, `ON DELETE CASCADE` | Laisser des métadonnées orphelines après suppression d'une tâche | `test_suppression_tache_emporte_le_graphe` |
| `ck_planning_edge_type`, `ck_planning_edge_hardness`, `ck_planning_edge_not_self` | Types et fermetés hors vocabulaire, lien d'une tâche à elle-même | `test_valeurs_hors_vocabulaire_refusees` |
| `ck_planning_allocation_load`, `ck_planning_absence_order` | Charge négative, absence qui finit avant de commencer | `test_charge_et_absence_verifiees` |
| `uq_planning_calendar_name`, `uq_planning_resource_name` | Deux calendriers ou ressources de même nom dans un projet | — |

### Ordre d'écriture

Les contraintes **protègent** l'intégrité, elles n'**ordonnent** pas les écritures :
SQLAlchemy n'ordonne pas deux objets sans relation déclarée. Une affectation s'écrit donc
après sa ressource, une métadonnée après sa tâche, une arête après ses deux tâches. Les
adaptateurs de GAN-B05 écriront dans cet ordre explicite ; un service qui l'ignore échouera
bruyamment, ce qui est le comportement voulu.

## Données de projet et préférences

Les colonnes affichées, la largeur du diagramme, le zoom et le dernier onglet ne sont **pas**
des données de projet : ils restent dans les préférences utilisateur, où ils sont déjà, et
n'entrent ni dans ces tables ni dans la projection. Deux utilisateurs qui regardent le même
projet ont le même planning et des vues différentes ; mélanger les deux rendrait toute
comparaison dépendante du poste.

## Ce qui n'est pas dans ces tables

| Objet | Où il vit | Pourquoi |
| --- | --- | --- |
| Baselines et journal | `PlanningBaseline`, `PlanningChange` | Historique, pas état de calcul |
| Coûts calculés | Nulle part | La référence ne les écrit pas (écart A03-5) |
| Modèles et versions de modèle | `PlanningTemplate`, `PlanningTemplateVersion` | Déjà installés en L2 |
| Styles et couleurs | Préférences utilisateur | Aucun effet sur les dates |
| Liens vers les fichiers d'origine | Archives de projet (B08) | Le `.gan` importé est une pièce, pas une colonne |

## Migration (GAN-B04)

Le module `project_planning_models.py` expose `GANTT_TABLES`, **volontairement hors de
`PLANNING_TABLES`** : l'installateur L2 existant reste à sept tables, et sa recette ne
change pas. Les tables Gantt ont leur propre installateur, `install_gantt_schema`
(`services/project_planning_migration.py`), appelé après l'installation L2.

Quatre règles, chacune tenue par un test :

| Règle | Effet | Test |
| --- | --- | --- |
| Tout valider avant d'écrire | Colonnes, clés, contraintes et index des tables déjà présentes sont comparés au modèle ; un écart lève une erreur | `test_schema_divergent_refuse_avant_tout` |
| Sauvegarder avant le DDL | `backup()` est appelé une seule fois, avant la première table créée | `test_sauvegarde_avant_tout_ddl` |
| Ne créer que ce qui manque | Une installation partielle est reprise table par table | `test_installation_partielle_reprise` |
| Être rejouable | Une base déjà complète ne déclenche ni sauvegarde ni DDL | `test_repetition_sans_effet` |

`db.py` retire explicitement ces tables de `runtime_tables` : sans cela, `create_all` les
créerait en silence au lancement, sans validation ni sauvegarde. La seule voie
d'installation est donc l'installateur, et `test_tables_gantt_exclues_du_create_all_courant`
garde cette exclusion.

Aucune ligne n'est semée : une base existante dont les projets n'ont pas de métadonnées
Gantt reste intacte, et les parcours actuels continuent de fonctionner
(`test_donnees_metier_preservees`).

## Points ouverts

1. **Base cible.** Les tests tournent sur SQLite. Les clés composites et `ON DELETE
   RESTRICT` sont standard, mais PostgreSQL refusera une contrainte `RESTRICT` différée :
   la migration B04 devra le vérifier.
2. **Volume.** Aucun partitionnement : les bornes de B02 (2 000 tâches) sont l'hypothèse
   de dimensionnement, pas une mesure de charge.
3. **Ordre total.** `order_index` est un entier par projet ; la règle de renumérotation
   après déplacement n'est pas fixée et appartient à GAN-B06 (commandes).
4. **Multi-projets.** Une arête interprojet est aujourd'hui impossible par construction.
   Si le métier en a besoin (B03 le mentionne), ce sera une décision explicite, avec une
   table dédiée, pas un relâchement de contrainte.
