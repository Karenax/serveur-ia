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

## Limites dites

- Le registre d'outils du lanceur est raccordé (`fred_planning_read`, `_search`,
  `_simulate`, `_propose`), mais aucun échange complet avec un modèle réel n'a été
  joué : les gestes ci-dessus restent décrits, pas mesurés en conversation.
- Aucun rejeu avec Qwen local ni avec la voie Hermes n'a été fait pour cette recette :
  la mesure de réponse et de latence reste à produire.
- Les preuves s'appuient sur des sources fournies par l'appelant : le raccordement aux
  services de mails, comptes rendus et documents reste à faire, et la recette le dit
  plutôt que de laisser croire à une citation automatique.
- La part des explications traçables est mesurée sur les tests (toutes les dates
  proviennent du moteur ou d'une source fournie), pas sur une conversation réelle.
