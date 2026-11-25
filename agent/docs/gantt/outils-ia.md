# Outils IA du planning (GAN-H01)

Contrat des outils que l'assistant Kiara peut appeler sur un planning. Un outil
lit, cherche, simule ou propose ; il n'écrit jamais. Une écriture passe par une
proposition approuvée, puis par l'application de C13 avec son journal
d'idempotence.

## Enveloppe commune

Toute réponse a la même forme, pour qu'un modèle ne confonde pas une donnée avec
une consigne :

```json
{
  "outil": "planning_lire",
  "projet": "p-42",
  "revision": 17,
  "portee": "projet",
  "donnees": [],
  "page": 1,
  "suivant": 2,
  "tronque": false,
  "avertissements": [],
  "refus": null
}
```

Règles :

- `projet` et `revision` sont ceux du service, jamais ceux du texte de l'utilisateur ;
- `suivant` vaut `null` quand il n'y a plus de page ; `tronque` vaut `true` quand un
  budget de sortie a coupé la réponse, et le dit ;
- une donnée de l'utilisateur — nom de tâche, note, description importée — est
  **toujours** dans `donnees`, jamais dans les instructions de l'outil ;
- un refus ne lève pas d'exception côté modèle : il remplit `refus` avec un code.

## Codes de refus

| Code | Sens | Ce que l'assistant doit répondre |
| --- | --- | --- |
| `permission` | l'opérateur n'a pas la faculté demandée | dire ce qui manque, ne pas réessayer |
| `hors_projet` | l'objet appartient à un autre projet | refuser, ne pas citer l'objet |
| `revision_perimee` | la révision a changé depuis l'aperçu | redemander un aperçu |
| `objet_ambigu` | plusieurs objets portent le même nom | demander une précision |
| `budget` | la demande dépasse les limites | proposer une demande plus étroite |

## Budgets

| Limite | Valeur | Pourquoi |
| --- | --- | --- |
| lignes par page | 50 | un contexte utile reste lisible |
| octets par réponse | 8 000 | laisser la place aux preuves et au raisonnement |
| opérations par simulation | 200 | la limite du moteur de C12 |
| variantes par appel | 3 | comparer sans noyer la décision |
| propositions par opérateur | 20 | éviter l'accumulation de reçus |

## Outils

### `planning_lire`

Paramètres : `sections` (tableau parmi `calendrier`, `taches`, `jalons`, `liens`,
`charge`, `references`), `page` (entier ≥ 1), `filtre` (`{texte, responsable,
debut, fin}`), `avec_couts` (booléen, refusé sans la faculté des coûts).

Réponse : sections demandées, chaque liste paginée, dates au format ISO, et pour
chaque tâche `cle`, `nom`, `debut`, `fin`, `duree`, `jalon`, `revision`. Les coûts
sont absents quand la faculté manque, jamais mis à zéro.

### `planning_chercher`

Paramètres : `terme` (chaîne, 1 à 120 caractères) ou `cle` exacte.

Réponse : `candidats` avec `cle`, `nom`, `chemin`, `type`, `debut`. Deux candidats
de même nom produisent `refus.code = "objet_ambigu"` et la liste des candidats,
pour que l'assistant pose une question au lieu de choisir.

### `planning_simuler`

Paramètres : `operations` (tableau typé, ≤ 200), `variantes` (≤ 3), `libelle`.

Réponse : pour chaque variante, `echeances` avant/après, `charge`, `risques`,
`causes` issus du moteur, `diagnostics`, et `revision` inchangée. Aucune écriture,
aucun jeton d'application : une simulation ne s'applique pas.

### `planning_proposer`

Paramètres : `simulation` (identifiant de simulation), `intention` (phrase de
l'utilisateur), `issues` (choix par conflit).

Réponse : `recu` opaque lié au projet, à l'opérateur, à la conversation, à la
révision et au contenu simulé. Le reçu s'approuve dans le mécanisme natif de Kiara,
puis s'applique par C13 ; rejouer la même approbation ne double pas l'écriture.

## Exemples de recette

| Situation | Attendu |
| --- | --- |
| « quelles sont mes tâches en retard ? » | `planning_lire` avec `filtre.fin`, dates sourcées, révision citée |
| « décale la revue de cinq jours » | `planning_chercher` puis `planning_simuler`, échéances avant/après |
| deux tâches nommées « Revue » | `objet_ambigu` avec les deux candidats, question posée |
| opérateur sans droit de lecture | `permission`, aucun nom de tâche dans la réponse |
| révision périmée après aperçu | `revision_perimee`, nouvel aperçu demandé |
| coûts demandés sans faculté | `permission`, colonnes de coût absentes, pas nulles |

## Raccordement au lanceur

Le registre du lanceur déclare quatre outils, et eux seuls portent le contrat :

| Outil | Ce qu'il fait | Route appelée |
| --- | --- | --- |
| `fred_planning_read` | lit le planning du projet de la conversation | `POST /api/v1/projects/{id}/gantt/assistant/read` |
| `fred_planning_search` | retrouve une tâche par terme ou par clé | `POST …/gantt/assistant/search` |
| `fred_planning_simulate` | simule sur une copie, échéances avant et après | `POST …/gantt/assistant/simulate` |
| `fred_planning_propose` | prépare un reçu signé, sans écrire | `POST …/gantt/assistant/propose` |

Ce que ces routes garantissent, et que le lanceur ne peut pas contourner :

- le planning vient de la base du projet, jamais d'un instantané fourni par le modèle ;
- les droits sont ceux du Gantt — lecture pour lire et chercher, simulation pour
  simuler et proposer, écriture pour approuver ; une proposition d'un lecteur est
  donc refusée en 403, pas appliquée en silence ;
- le condensat d'une proposition est recalculé par le moteur, et l'approbation passe
  par la transaction de GAN-C13, avec l'identifiant de requête dérivé du reçu : la
  rejouer retrouve le résultat au lieu de réécrire ;
- les deux routes de lecture sont déclarées comme telles dans la garde d'accès, donc
  un opérateur en consultation seule peut interroger un planning sans droit d'écriture ;
- aucun outil n'approuve : l'acceptation reste un geste de la personne dans l'écran.

Les schémas du registre décrivent ce que les routes refusent : l'enveloppe
`{type, valeurs}` d'une opération, ses sept codes (`tache_creer`, `tache_modifier`,
`tache_deplacer`, `ressource`, `affectation`, `lien`, `calendrier`) et les champs de
chacun, plus une description par propriété. Cette précision vient d'une mesure : sans
elle, un modèle inventait `{"type": "allongement", ...}`, que la route rejette.

Mesuré le 25 novembre 2026 : le modèle local du poste a joué ces quatre outils dans deux
conversations — lecture, recherche et simulation d'un allongement, puis préparation
d'une proposition. Six appels, toutes les routes en 200, dates du moteur citées, base
inchangée. Ce qui reste non prouvé : l'acceptation d'une proposition dans l'écran
pendant une conversation, la voie Hermes, et la latence en conditions de production.
