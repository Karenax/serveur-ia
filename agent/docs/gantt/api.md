# Contrat d'API des commandes Gantt

Carte **GAN-B06** · Rédigé le 24 novembre 2026, après le contrat de calcul B02 et la lecture B05.

**Statut : schémas écrits et testés, route de simulation branchée (GAN-C12).** Les commandes
existent dans [`project_planning_schemas.py`](../../backend/app/project_planning_schemas.py) et
les jeux JSON dans [`jeux-commandes.json`](../../tests/gantt/api/jeux-commandes.json), vérifiés
par vingt-sept tests. La route `POST /api/v1/projects/{project_id}/gantt/simulate` expose
l'aperçu sans mutation ; les commandes d'application attendent GAN-C13.

## Socle commun

Toute commande hérite de `GanttCommand` :

| Champ | Type | Règle | Pourquoi |
| --- | --- | --- | --- |
| `expected_revision` | entier ≥ 0 | Obligatoire | Une écriture sans révision attendue écrase un travail concurrent |
| `request_id` | texte | 8 à 64 caractères, minuscules, chiffres, `_` et `-` | Trace, idempotence et cible d'annulation |

Toute **application** hérite en plus de `GanttPreviewed` :

| Champ | Type | Règle | Pourquoi |
| --- | --- | --- | --- |
| `expected_preview_sha256` | 64 hexadécimaux | Obligatoire | Le calcul entre l'aperçu et l'application ne peut pas changer sous les pieds de l'utilisateur |
| `engine_version` | texte ≤ 32 | Obligatoire | Un condensat n'a de sens que pour la version de moteur qui l'a produit |

`DomainInput` interdit tout champ inconnu. Un appelant qui envoie `droits`, `owner` ou
`operator_id` est refusé : les privilèges viennent du contexte serveur, jamais du corps de la
requête.

## Les neuf commandes

| Commande | Schéma | Champs | Validations |
| --- | --- | --- | --- |
| Créer une tâche | `GanttTaskCreate` → `GanttTaskCreateApply` | `title`, `parent_task_id`, `duration_days`, `start_date`, `constraint_code`, `constraint_date`, `priority`, `responsible_id` | Contrainte complète (code et date ensemble) ; durée 0 à 10 000 |
| Modifier une tâche | `GanttTaskPatch` → `GanttTaskPatchApply` | `task_id` + champs modifiés | Au moins un champ ; titre ≤ 255 ; durée 0 à 10 000 |
| Déplacer une tâche | `GanttTaskMove` → `GanttTaskMoveApply` | `task_id`, `parent_task_id` (nul = racine), `order_index` | Ordre 0 à 100 000 |
| Ressource | `GanttResourceCommand` → `GanttResourceApply` | `action` (`creer`, `modifier`, `supprimer`), `resource_id`, `name`, `role`, `contacts`, `phone`, `active`, `rates`, `absences` | Créer exige un nom, modifier ou supprimer exige une ressource ; un taux est positif et nommé, une indisponibilité finit après son début |
| Affectation | `GanttAllocationCommand` → `GanttAllocationApply` | `action`, `task_id`, `resource_id`, `load_percent`, `responsible`, `role` | Charge 0 à 1000 % ; au-delà de 100, c'est une surcharge, pas un refus |
| Lien | `GanttLinkCommand` → `GanttLinkApply` | `action` (`creer`, `supprimer`), prédécesseur, successeur, `link_type` 1 à 4, `lag_days`, `hardness` | Décalage ± 3 650 jours ; une tâche ne se lie pas à elle-même |
| Calendrier | `GanttCalendarCommand` → `GanttCalendarApply` | `action`, `calendar_id`, `name`, `week` (`GanttWeek`), `holidays` | 200 jours fériés au plus ; créer exige un nom ; supprimer exige un identifiant |
| Import | `GanttImportCommand` → `GanttImportApply` | `format` (`gan`), `filename`, `content_sha256`, `include_calendar`, `include_resources` | Empreinte obligatoire, 64 hexadécimaux ; le contenu n'est jamais dans le corps |
| Annulation | `GanttCancelCommand` → `GanttCancelApply` | `target_request_id`, `reason` | La cible est un `request_id` valide ; la raison est obligatoire |

Une extension du 24 novembre 2026 ajoute deux champs optionnels à la commande ressource, pour
GAN-F01 : `rates` (taux par profil) et `absences` (indisponibilités, bornes incluses). Un champ
absent laisse la valeur en place ; une liste vide d'absences les retire toutes. L'ajout est
rétrocompatible : les charges existantes restent valides.

Une note du même jour (GAN-F02) précise le sens de l'action `modifier` d'une affectation :
`load_percent`, `responsible` et `role` remplacent les valeurs de la ligne désignée par
`task_id` et `resource_id` ; un champ omis garde sa valeur. Modifier une affectation absente
est refusé. La tâche et la ressource ne se changent pas en place : on retire, puis on crée.

Deux choix à noter :

- **l'import ne transporte pas le fichier** : il désigne une empreinte et un nom, le contenu
  ayant été déposé par le parcours documentaire existant. Cela évite un corps de requête
  illimité et réutilise les contrôles d'intégrité déjà en place ;
- **`action` est explicite** plutôt que trois routes différentes : une ressource, une
  affectation, un lien et un calendrier partagent leurs contrôles, et l'annulation d'une action
  reste possible par `request_id`.

## Réponses et erreurs

| Réponse | Champs |
| --- | --- |
| `GanttPreviewResponse` | `revision`, `engine_version`, `preview_sha256`, `alertes`, `taches_impactees` |
| `GanttApplyResponse` | `revision`, `engine_version`, `changes`, `request_id` |

| Situation | Réponse | Corps |
| --- | --- | --- |
| Requête invalide (champ inconnu, date, borne) | 422 | Erreurs Pydantic nommées par champ |
| Révision attendue dépassée | 409 | `revision` courante et `request_id` concurrent |
| Condensat d'aperçu périmé | 409 | `preview_sha256` attendu par le serveur |
| Opérateur en lecture seule | 403 | Aucun détail métier, jamais de valeurs |
| Projet inconnu ou hors portée | 404 | Identifiant seul |
| Alerte bloquante dans l'aperçu | 200 avec `alertes` | L'application répond 422 avec les mêmes alertes |

L'aperçu ne modifie rien : il calcule, rend un condensat et se périme dès qu'une révision
change. Une application rejoue la commande, recalcule, compare le condensat, puis écrit dans
**une seule transaction** : incrément de révision, écritures, journal (GAN-C13). Aucune écriture
partielle n'est possible.

## Pagination et états

Les listes suivent les conventions déjà en place (`offset`, `limit`, bornes 0 à 1 000 000 et 1
à 200). Les états d'une tâche restent ceux de `TaskPlan` ; un aperçu ne les change pas, il
projette seulement les dates. `retry` sur conflit : l'appelant relit la révision et rejoue sa
commande avec un nouveau `request_id`.

## Jeux JSON

[`jeux-commandes.json`](../../tests/gantt/api/jeux-commandes.json) contient vingt-six cas, sans
identifiant Python : chaque entrée porte son modèle, son attente (`accepte` ou `refuse`), le
motif attendu et sa charge. Sont couverts : champ inconnu, droit déclaré par l'appelant, date
invalide, contrainte incomplète, titre excessif, édition vide, décalage hors bornes, lien vers
soi-même, charge hors bornes, calendrier trop chargé, empreinte invalide, révision manquante,
condensat manquant, identifiant de demande invalide.

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/gantt/test_api_contract.py -q
```

Le même fichier reste lisible par le client TypeScript : il ne contient que du JSON et des noms
de modèles. Le client de GAN-E02 (`agent/web/src/lib/gantt/api.ts`) reprend les neuf noms et
leurs champs. `node` est installé dans `toolchain/node` ; la suite Vitest tourne :

```bash
cd agent/web
../toolchain/node/node.exe node_modules/vitest/vitest.mjs run src/lib/gantt/api.test.ts
```

### Accès en lecture seule

Le jeu d'accès n'est pas un jeu de schéma : un opérateur en lecture seule envoie une commande
**valide** et reçoit 403. GAN-B07 applique ces habilitations dans
[`services/gantt/access.py`](../../backend/app/services/gantt/access.py) et les vérifie dans
`agent/tests/test_gantt_access.py` ; voir [droits.md](droits.md). Le cas hors schéma reste hors
de `jeux-commandes.json`, où il ferait croire que le schéma suffit à protéger l'écriture.

## Limites de charge utile

| Élément | Borne | Raison |
| --- | --- | --- |
| `title` | 255 | Colonne existante |
| `duration_days` | 10 000 | Au-delà, la saisie est une erreur, pas un projet |
| `lag_days` | ± 3 650 | Dix ans de décalage couvrent tous les cas métier |
| `load_percent` | 0 à 1 000 | Surcharge admise, folie non |
| `holidays` | 200 | Un calendrier de référence en compte une dizaine par an |
| `taches_impactees` | 2 000 | Même borne que le contrat de calcul |
| `alertes` | 500 | Un écran ne peut pas en afficher plus |
| `request_id` | 8 à 64 | Lisible dans un journal, unique par commande |

## Points ouverts

1. **Une seule route branchée.** `gantt/simulate` expose l'aperçu sans mutation (C12) ; les
   commandes d'application restent à brancher avec la transaction de C13, sans changer les
   noms de champs.
2. **Idempotence.** `request_id` est prévu pour rejouer une commande sans doubler l'effet ; la
   table des demandes traitées appartient à GAN-C13 et n'existe pas encore.
3. **Annulation.** Le schéma décrit la demande, pas la compensation : annuler une création
   devra laisser une trace, jamais effacer l'historique (protections de `PlanningChange`).
4. **Test TypeScript.** À écrire dès que `node` existe sur la machine ; le fichier de jeux est
   déjà au bon format.
