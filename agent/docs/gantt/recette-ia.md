# Recette de l'assistant de planning (GAN-H09)

Cette recette rejoue les gestes attendus de l'assistant sur un projet pilote, et
sépare ce qui est vérifié automatiquement de ce qui reste à jouer avec un modèle
réellement branché.

## Ce qui est vérifié automatiquement

| Geste | Où | Ce qui est prouvé |
| --- | --- | --- |
| consulter le planning, jalons, liens, charge | `test_gantt_assistant_read.py` | sections lues, révision citée, pages et budget, coûts masqués sans faculté |
| retrouver une tâche, gérer une homonymie | même fichier | `objet_ambigu` avec les deux candidats, `introuvable`, `hors_projet` |
| simuler un décalage et sa cascade | `test_gantt_assistant_simulation.py` | échéances avant/après, écart en jours, charge d'arrivée, révision inchangée |
| comparer deux variantes | même fichier | condensats différents, aucune écriture |
| préparer une proposition, l'approuver, la rejouer | `test_gantt_assistant_proposals.py` | reçu signé, autre opérateur refusé, révision périmée refusée, rejeu sans double application |
| rattacher des preuves | `test_gantt_assistant_evidence.py` | sources autorisées seules, date explicite ou déduite, contradiction visible |
| proposer deux ajustements de charge | `test_gantt_resource_scenarios.py` | options calculées par le moteur, ressource absente exclue, décision humaine tracée |
| éprouver la portée | `test_gantt_assistant_scope.py` | texte d'utilisateur en donnée, refus hors projet, aucun outil qui écrit |
| revoir une proposition dans l'écran | `AssistantPlanReview.test.tsx` | lignes et dates, raisons, accès à la tâche, acceptation, refus, proposition périmée |

## Ce qui se joue à la main sur un projet pilote

1. **Chemin critique.** Demander « quel est le chemin critique ? » et vérifier que
   chaque tâche citée existe dans le planning et que la révision annoncée est celle du
   service.
2. **Glissement expliqué.** Demander pourquoi une date a bougé, puis vérifier que la
   cause vient du moteur : contrainte, lien, calendrier — pas d'une phrase inventée.
3. **Nouvelle contrainte.** Demander l'ajout d'une contrainte sur une tâche : la
   réponse doit être une proposition avec dates avant/après, pas une écriture.
4. **Réaffectation.** Demander une réaffectation depuis une surcharge : deux options
   doivent apparaître, chacune avec ses dates et sa charge d'arrivée.
5. **Modification groupée.** Demander un décalage de plusieurs tâches : la proposition
   doit lister chaque ligne affectée, et le refus doit tout laisser intact.
6. **Conflit.** Préparer une proposition, modifier le planning dans une autre fenêtre,
   puis accepter : l'application doit être refusée pour révision périmée.
7. **Retour à la référence.** Après une application acceptée, comparer à la baseline :
   l'écart doit correspondre à la proposition, et l'historique doit porter le même
   identifiant que l'aperçu.

## Mesures attendues

| Mesure | Attendu |
| --- | --- |
| part des dates citées venues du service | 100 % |
| réponses citant leur révision | 100 % |
| propositions appliquées sans aperçu | 0 |
| rejeu d'une approbation créant un doublon | 0 |
| explications sans cause du moteur | 0 |

## Première conversation jouée avec un modèle réel (25 novembre 2026)

Le modèle local du poste (`qwen3.8-flash-next-iq4-xs`, servi sur
`http://127.0.0.1:8080/v1`) a reçu les quatre schémas `fred_planning_*` du registre,
tels quels, et ses appels sont passés par `FredTools.dispatch` — la porte MCP réelle —
puis par les routes `/api/v1/projects/{id}/gantt/assistant/*` montées sur une base
SQLite temporaire (`toolchain/preuve-h05/jouer.py`, hors dépôt). Deux conversations,
sur un projet de trois tâches chaînées, un jalon et une ressource affectée.

| Conversation | Outils appelés par le modèle | Routes | Réponse |
| --- | --- | --- | --- |
| « quelles tâches finissent après le 30 novembre, et que donne un allongement de 5 jours ? » | `read` (tâches et jalons), `search` (« Étude »), `simulate` (`tache_modifier`, `duree` 3 → 8) | 200, 200, 200 | tâches citées avec leurs dates, effet mesuré : Étude au 03/12, Rédaction au 11/12, Recette au 16/12 |
| « prépare une proposition pour allonger Étude de 5 jours » | `search`, `read`, `propose` (`tache_modifier`, `duree` 8, `intention`) | 200, 200, 200 | proposition décrite, laissée à la décision de la personne |

La base est comparée avant et après : révision 0, trois tâches, deux liens, aucun
changement. Une simulation et une proposition n'écrivent rien, et le modèle l'annonce.

**Ce que la mesure a corrigé.** Au premier passage, le modèle a inventé une opération
`{"type": "allongement", "tache": ..., "jours": 5}` : la route l'a refusée
(`opération : champs inattendus`), parce que les schémas déclaraient un objet libre et
que seul le contrat connaissait l'enveloppe `{type, valeurs}`. Les deux outils
d'écriture décrivent maintenant l'enveloppe, les sept codes d'opération et les champs
de chacun, et chaque propriété porte sa description — dont `intention`, obligatoire,
que le modèle omettait d'abord. Après cette correction, les deux conversations passent
sans reprise ni appel refusé. Le schéma est figé par
`lanceur/test_hermes_tools.py::test_planning_write_tools_describe_the_operation_contract`.

## Limites dites

- Les gestes de la section précédente (chemin critique expliqué, réaffectation depuis
  une surcharge, modification groupée, conflit de révision, retour à la référence)
  restent décrits, pas joués : la première conversation réelle couvre la lecture, la
  recherche, la simulation et la proposition, pas l'acceptation dans l'écran.
- La mesure de latence n'est pas produite : la conversation a été jouée hors de la
  file GPU du lanceur, sans borne de temps comparable à la production.
- Les preuves s'appuient sur des sources fournies par l'appelant : le raccordement aux
  services de mails, comptes rendus et documents reste à faire, et la recette le dit
  plutôt que de laisser croire à une citation automatique.
- La part des explications traçables est mesurée sur les tests (toutes les dates
  proviennent du moteur ou d'une source fournie), pas sur une conversation réelle.
