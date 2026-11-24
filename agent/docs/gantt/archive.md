# Archive Gantt, version 10 (GAN-B08)

L'archive projet est un fichier JSON `agent-project-archive` versionné. GAN-B08
ajoute une section Gantt autoportante et une version d'enveloppe : une archive
Gantt se reconnaît à `"version": 10` et à une clé `gantt` supplémentaire. Une
archive sans ligne Gantt garde exactement sa version antérieure (2 à 9) : les
sauvegardes existantes ne changent pas.

## Format de la section

| Clé | Valeur |
| --- | --- |
| `format` | `agent-project-gantt` |
| `version` | `1` |
| `tables` | Les sept tables Gantt, toujours présentes, éventuellement vides |
| `sha256` | Empreinte du JSON canonique de `tables` |

Les sept tables sont `project_planning_calendars`, `project_planning_task_details`,
`project_planning_task_edges`, `project_planning_resources`,
`project_planning_allocations`, `project_planning_absences` et
`project_planning_exchange_identities`. Les six autres tables du lot planification
restent dans l'enveloppe historique : la section ne les duplique pas.

## Fermeture et intégrité

À l'export, le service refuse d'écrire une archive si le schéma Gantt est incomplet
(409) et valide la section avant de rendre l'enveloppe : une donnée incohérente
ne peut pas sortir. À l'import, la section est contrôlée **avant la moindre
écriture** :

1. clés exactes, format et version connus ;
2. empreinte recalculée et comparée ;
3. égalité stricte entre la section et les tables de l'enveloppe ;
4. projet unique, identique au projet de l'archive ;
5. fermeture des relations : une tâche détaillée existe dans `tasks`, un parent
   et un calendrier appartiennent au projet, une arête relie deux tâches connues,
   une affectation et une absence désignent une ressource du projet ;
6. forme des données : semaine type à sept booléens, jours fériés ISO uniques
   (200 au plus), dates ISO, charge de 0 à 1 000 %, liens de type 1 à 4, fermeté
   `forte`/`souple`, décalage de ± 3 650 jours, noms uniques de calendrier et de
   ressource, identités externes uniques.

Une atteinte à l'une de ces règles rend un 400 et **aucune ligne n'est écrite** :
la validation précède l'insertion, la restauration se fait dans une transaction
coordonnée.

## Identités et fichiers originaux

Les identifiants internes sont remappés : chaque ligne reçoit un UUID neuf et les
références suivent (tâche, parent, calendrier, ressource, dates d'absence,
`entity_id` des identités d'échange). Rien ne pointe vers la base d'origine.

Les identités d'échange (`scheme`, `external_id`) sont conservées telles quelles :
c'est le lien avec l'outil d'origine, par exemple `ganttproject` et l'identifiant
interne du fichier `.gan`. Une tâche restaurée garde donc son identifiant
GanttProject, sans garder son UUID Kiara. Le contenu binaire du fichier importé
n'est pas recopié par cette archive : il reste du ressort de la sauvegarde globale,
comme les autres pièces jointes.

Une absence n'a pas de `project_id` : elle se rattache par sa ressource. À l'export,
les absences retenues sont celles des ressources du projet exporté ; à l'import,
une absence dont la ressource manque est refusée.

## Compatibilité

| Archive | Contenu Gantt | Résultat |
| --- | --- | --- |
| 2 à 9, sans ligne Gantt | aucun | Import inchangé |
| 2 à 9, avec lignes Gantt | présent | Refus 400 : « Les données Gantt exigent une archive version 10 » |
| 10 | section `gantt` | Contrôles puis restauration, résultat `version: 10` |
| 10 | section absente ou modifiée | Refus 400 avant écriture |

La version 10 exige la transaction coordonnée ERP/Brain, comme les versions 6 à 9 :
un échec laisse la base intacte. Le résultat de l'import reprend la version 10 de
l'archive, alors que la restauration interne se fait sur la version de base
correspondante (2 à 9).

## Vérifications

`agent/tests/test_project_planning_archive.py` contient onze cas Gantt : aller-retour
complet sur deux bases isolées, relations et identités d'échange vérifiées une à
une, empreinte fausse, section différente de ses tables, section absente, archive
ancienne portant des lignes Gantt, arête pendante, absence orpheline, semaine
incomplète, identité dupliquée, et projet sans ligne Gantt qui conserve sa version.

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/test_project_planning_archive.py -q
```

## Points ouverts

1. **Base isolée seulement.** La restauration est prouvée sur des fichiers SQLite
   neufs ; un import dans une base déjà peuplée de plusieurs projets Gantt n'est
   pas testé.
2. **Un seul projet par archive.** La section suit l'enveloppe : elle refuse deux
   projets, comme le reste de l'archive projet.
3. **Pas de reprise de conflit.** Les identités d'échange ne sont pas réconciliées
   avec un projet existant : l'import crée toujours un projet neuf, jamais une
   fusion.
4. **Binaire non inclus.** Le fichier `.gan` n'est pas conservé dans l'archive ;
   seule la correspondance d'identifiants l'est.
