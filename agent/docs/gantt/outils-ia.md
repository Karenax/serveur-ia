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

## Limite dite

Le registre d'outils du lanceur n'enregistre pas encore ces quatre outils : les
modules existent, sont appelés par les tests et suivent ce contrat, mais le
raccordement au registre du processus lanceur reste à faire. Aucun outil ne peut
donc écrire un planning depuis une conversation aujourd'hui.
