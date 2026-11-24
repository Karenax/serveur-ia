# Cartographie des opérations de planification Kiara

Carte **GAN-B01** · Rédigé le 24 novembre 2026.

**Statut : atteint.** Les trois scénarios de la recette sont vérifiés dans les sources, et
les écrivains, la révision et la chaîne d'autorité des dates sont identifiés. Ce document
est le raccord que les cartes B02 à B08 et C13 à C14 doivent lire avant de toucher au
planning.

Convention de référence : `chemin:ligne` renvoie au dépôt, chemins relatifs à la racine.

## Deux couches, une jointure

Kiara sépare déjà l'identité métier de la planification. Toute lecture passe par une
jointure externe, jamais par une hypothèse de présence.

| Couche | Tables | Rôle | Modèle |
| --- | --- | --- | --- |
| L1 · identité | `projects`, `tasks`, `milestones`, `project_people` | Ce que le projet porte : intitulé, statut, responsable, échéance | `models.py` |
| L2 · planification | `project_planning_states`, `project_milestone_plans`, `project_task_plans`, `project_planning_baselines`, `project_planning_changes`, modèles et versions | Ce qui est ordonné : code de jalon, workflow, parenté, priorités, heures, dates planifiées, historique | [project_planning_models.py](../../backend/app/project_planning_models.py) |

Jointures de référence : `project_cockpit.py:37` pour les tâches, `project_cockpit.py:47`
pour les jalons, `project_planning.py:59` (`_rows`) pour la projection de lecture. Toutes
utilisent `outerjoin`, ce qui rend le L2 facultatif : une tâche sans ligne `TaskPlan` reste
visible.

`PLANNING_TABLES` et `IMMUTABLE_TABLES` (`project_planning_models.py:115`) fixent la
frontière : les versions de modèle, les versions de référence et le journal sont immuables.

## Révision et transaction

Deux fonctions portent tout le contrat d'écriture :

- `begin_change` (`planning_revision.py:16`) — vérifie l'accès en écriture, crée l'état de
  planification s'il manque, puis exécute un `UPDATE` conditionné par la révision attendue.
  L'insertion préalable prend le verrou d'écriture SQLite : la révision est comparée sous
  verrou, jamais lue puis réappliquée sans condition. Un `rowcount` différent de 1 produit
  un 409 « Planning modifié : recharger avant de réappliquer la commande ».
- `record_change` (`planning_revision.py:38`) — ajoute la ligne `PlanningChange` à la
  nouvelle révision. Le journal n'est jamais modifié ensuite : les déclencheurs immuables
  sont installés par `immutable_triggers()` (`project_planning_migration.py:18`) et
  `install_planning_schema` (`project_planning_migration.py:66`).

La révision avance donc même sans révision attendue : une vue ancienne devient caduque, ce
qui est le comportement voulu par le contrat 5 du plan.

Vocabulaire du journal observé : `task_created`, `task_changed`, `milestone_created`,
`milestone_changed`, `candidate_accepted`, `meeting_action_converted`, `project_changed`,
`baseline_created`, `baseline_metadata_changed`, `template_applied`.

## Écrivains

| Opération | Point d'entrée | Écrit | Révision | Journal |
| --- | --- | --- | --- | --- |
| Ajouter une action de réunion | `meetings.py:75` | `MeetingAction` seul | **inchangée** | aucun |
| Convertir une action en tâche | `meetings.py:88` | `Task` + `MeetingAction.task_id` (`:105`) | +1 | `meeting_action_converted` (`:107`) |
| Import d'actions en lot | `portfolio_tools.py:203`, lien `:215` | `MeetingAction` + `Task` | +1 par conversion | via le service de réunions |
| Créer un jalon | `projects.py:255` | `Milestone` + `apply_dates` | +1 | `milestone_created` |
| Valider une date proposée | `milestones.py:365`, journal `:369` | `Milestone` + `date_sources` + `candidate.status` | +1 | `candidate_accepted` |
| Modifier une tâche | `project_planning.py:429` → `:451` | `Task` + `TaskPlan` | +1 | `task_changed` |
| Créer une tâche planifiée | `project_planning.py:441` | `Task` puis `TaskPlan` via `_patch_task` | +1 | `task_created` (`:502`) |
| Modifier un jalon | `project_planning.py:331` | `MilestonePlan` + `Milestone` | +1 | `milestone_changed` (`:360`) |
| Importer des jalons `.gan` | `project_planning.py:279` | `Milestone.forecast_date` (`:307`) + identité projet | +1 | `milestone_changed` (`:309`) |
| Appliquer un modèle | `planning_templates.py:317`, `:343` | dates de jalons + tâches | +1 | `template_applied` |
| Saisir les dates de la fiche projet | `project_identity.py:354`, relais `:373` | `ProjectProfile.start_date`, `planned_end_date` | +1 | `project_changed` |
| Créer une version de référence | `project_planning.py:507` | `PlanningBaseline` avec empreinte SHA-256 | +1 | `baseline_created` (`:522`) |

Trois points de vigilance ressortent de ce tableau.

1. **`add_action` ne touche pas la révision.** Une action de réunion ajoutée n'invalide
   aucun aperçu, ce qui est correct : elle ne modifie pas le planning. Seule sa conversion
   en tâche le fait.
2. **La conversion d'une action ne crée pas de `TaskPlan`.** La tâche existe en L1, apparaît
   dans la liste des tâches, mais n'a aucune ligne planifiée tant qu'une route de
   planification ne l'a pas touchée : `_task_plan` (`project_planning.py:390`) la crée à la
   volée, avec `end_date = Task.due_date`. Le futur graphe Gantt doit décider si cette
   création implicite est un repli acceptable ou un écart à signaler.
3. **Les dates de la fiche projet passent par un garde-fou** (`planning_revision.py:52`) :
   l'écriture n'est journalisée que si les tables L2 existent **et** si tous les
   déclencheurs immuables attendus sont installés à l'identique. Sinon rien n'est écrit, ou
   un 409 « Protections du planning incomplètes » est levé.

## Autorité des dates

La chaîne est explicite et doit être reprise telle quelle par le contrat de calcul.

| Champ | Nature | Écrit par |
| --- | --- | --- |
| `contractual_date` | Engagement, saisi | `apply_dates`, saisie manuelle |
| `forecast_date` | Prévision, saisi ou importé | `apply_dates`, import `.gan`, modèle |
| `actual_date` | Réalisé, saisi | `apply_dates` |
| `due_date` | **Dérivé**, jamais saisi seul | `forecast_date or contractual_date` (`milestones.py:110`) |
| `date_sources` | Preuve par champ | `apply_dates` (`milestones.py:96`) |

`apply_dates` n'écrit que les champs qui changent, ajoute une ligne `MilestoneChange` par
champ avec sa preuve, puis recalcule `due_date`. Conséquence pour GAN-B02 : `due_date` ne
doit pas entrer dans le contrat de calcul comme une entrée, seulement comme un affichage.

`describe` (`milestones.py:59`) calcule l'écart entre le réalisé ou la prévision et
l'engagement, et classe l'état en `completed`, `overdue`, `scheduled` ou `undated`.

Les propositions de dates suivent un autre chemin, plus prudent :
`MilestoneCandidate` porte une assertion datée avec sa citation, sa preuve, une empreinte
unique par projet et une confiance, et ne modifie rien avant validation humaine. La
validation vérifie que la date n'a pas changé depuis la lecture (`milestones.py:362`) et
refuse d'inventer un troisième jalon homonyme. L'extraction (`dates_in`, `milestones.py:113`)
n'accepte que des dates explicites — ISO, jour/mois/année, mois en français — sans année
implicite ni date relative.

## Identifiants

- Les identités sont des UUID textuels de 36 caractères (`uid()` dans
  `project_planning_models.py:11`), y compris pour les tâches et les jalons.
- `MeetingAction.task_id` (`models.py:122`) est une chaîne **sans clé étrangère** : une
  référence orpheline est possible. GAN-C03 et GAN-D10 doivent la valider.
- **Aucune identité externe `.gan` n'est stockée aujourd'hui.** Le rapprochement se fait par
  titre normalisé : `_gantt_title_key` et `Counter` détectent les homonymies et marquent la
  ligne `ambiguous` (`project_planning.py:247`). C'est déjà la règle « une correspondance par
  nom reste une suggestion à valider » du contrat 6, et GAN-D10 doit la conserver en y
  ajoutant l'UID externe.

## Lecteurs

| Lecteur | Emplacement | Couche |
| --- | --- | --- |
| Structure de pilotage | `project_cockpit.py:93` | L1 + L2 |
| Page de tâches | `project_cockpit.py:156` | L1 + L2 |
| État de planification | `project_planning.py:65` | L2 |
| Liste paginée de tâches ou jalons | `project_planning.py:87` | L2 |
| Historique et détail | `project_planning.py:159`, `:171` | L2 |
| Portefeuille et outils | `portfolio_tools.py:118` | L1, avec `date_sources` |
| Assistant de conversation | `milestones.py:73` | L1, lecture directe de la table validée |
| Interface web | `web/src/lib/projectPlanning.ts`, composants `Planning*` | API |

L'assistant lit la table de jalons directement, avec pour commentaire explicite qu'il évite
ainsi des dates indexées périmées : GAN-H02 doit réutiliser ce chemin plutôt que d'en créer
un second.

## Les trois scénarios de la recette

### 1. Un compte rendu crée une tâche

`POST /api/v1/projects/{projet}/meetings/{réunion}/actions/{action}/to-task`
(`meetings.py:88`) : contrôle d'accès et révision par `begin_change`, rejet d'une action
déjà convertie, création d'un `Task` dont le titre reprend l'intitulé et le responsable de
l'action, échéance recopiée, lien écrit dans `MeetingAction.task_id` (`:105`), journal
`meeting_action_converted` (`:107`). Le même parcours existe en import de réunions dans
`portfolio_tools.py:203`.

**Écart constaté** : aucune ligne `TaskPlan` n'est créée. La tâche n'entre donc pas dans le
graphe planifié tant qu'une route de planification ne l'a pas touchée.

### 2. Une source propose une date de jalon

Extraction depuis un texte par `dates_in` puis qualification par `date_type_in`, dépôt d'une
`MilestoneCandidate` avec citation, preuve et empreinte. Rien n'est appliqué. La validation
humaine rejoue la valeur attendue, appelle `apply_dates` avec la preuve enrichie de
l'identifiant de candidat, de la citation et de l'acteur (`milestones.py:365`), passe le
candidat à `accepted`, puis journalise `candidate_accepted` (`:369`).

**Point à conserver** : la date contractuelle n'est jamais modifiée par une inférence. Seul
le champ désigné par le candidat change.

### 3. La fiche projet change la fin prévue

`patch_identity` (`project_identity.py:354`) écrit `ProjectProfile.planned_end_date` et
`start_date`, puis appelle `record_project_dates` (`:373`) qui relit l'état courant, exige
les protections L2 complètes et journalise `project_changed`. Le budget d'heures suit le
même chemin.

**Conséquence pour GAN-C14** : la fiche projet est un écrivain de dates comme un autre. Elle
doit invalider les aperçus, et le futur moteur doit lire `planned_end_date` comme une entrée
de contrainte, pas comme un résultat.

## Ce que ce raccord impose aux cartes suivantes

| Carte | Conséquence |
| --- | --- |
| B02 | Distinguer identité et plan ; `due_date` est dérivée ; reprendre `date_sources` comme champ de preuve |
| B03 | Ajouter l'identité externe d'échange, les arêtes, contraintes et calendriers ; traiter `MeetingAction.task_id` sans clé étrangère |
| B05 | La projection lit les deux couches et doit supporter l'absence totale de lignes L2 |
| C13 | Réutiliser `begin_change` / `record_change` et le verrou de révision ; ne jamais lire puis écrire sans prédicat |
| C14 | Brancher aussi la conversion d'action et l'application de modèle ; trancher la création implicite de `TaskPlan` |
| D10 | Conserver le rapprochement par titre normalisé et son statut `ambiguous`, en ajoutant l'UID externe |
| H02 | Réutiliser la lecture directe des jalons plutôt que d'inventer un second chemin |

## Écarts constatés

| Référence | Écart | Traitement |
| --- | --- | --- |
| B01-1 | Une tâche issue d'une action de réunion n'a pas de `TaskPlan` | Décision à prendre en GAN-C14 ; en attendant, ne pas compter ces tâches comme planifiées |
| B01-2 | `MeetingAction.task_id` sans clé étrangère | Validation en GAN-C03 et GAN-D10 |
| B01-3 | L'import de dates et les modifications du moteur de planification ne sont pas commités | À sécuriser avant toute réutilisation ; voir [provenance.md](provenance.md) |
| B01-4 | `_task_plan` crée une ligne planifiée à la volée avec `end_date = due_date` | À documenter comme repli explicite, ou à supprimer au profit d'une création contrôlée |
