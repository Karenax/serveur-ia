# Analyse automatique du cahier des charges

Dans **Projet → Documents → Cahier des charges**, le dépôt suffit. Kiara extrait les pages, recherche les exigences puis les relit à partir du texte. Les résultats restent modifiables. La génération d’un document destiné au bureau d’études reste une action distincte.

## Flux

```
upload CDC → stockage MINIPILOT_HOME/cdc/<projet>/<sha16>-<nom>
           → extraction page par page (cdc_source_pages)
           → mise en file durable puis lots de pages (2 par défaut)
           → LLM (JSON strict si le serveur l'accepte, sinon validé localement)
           → filtre citation mot-pour-mot  ← garde-fou central
           → CdcItem (FCT/CST/EXG/DAT/INT/QST-001) + CdcEvidenceAnchor
           → relecture IA des propositions et recherche des oublis
           → contrôles déterministes (CdcCheck)
```

## Formats acceptés

`.pdf` `.docx` `.xlsx/.xlsm` `.csv` `.txt` `.md` — 50 Mo max.
Extraction : PDF page par page, Word (texte barré marqué `[BARRE]`), Excel
(feuilles avec coordonnées de cellules, 200 000 cellules max), CSV/texte.
Qualité par page : `>=200` car. → 1.0, `>=30` → 0.5, sinon 0.2 ; sous 0.5 la
source passe en `review_required` (revue visuelle).

## Garde-fous conservés de XPilot

1. **Citation obligatoire** : un élément dont la citation n'apparaît pas mot
   pour mot dans la page source est rejeté (compteur `rejected`).
2. **Typage strict** : `kind`, `modality`, `priority` validés par Pydantic.
3. **Confiance normalisée** : « très haute » → 0.98, « 90 % » → 0.9, 0.5 → 0.5.
4. **Prompt durci** : documents non fiables, pas d'invention, une option /
   préférence / exemple ne devient jamais une exigence obligatoire ; les
   lacunes deviennent des `open_point`.
5. **Déduplication** (kind + wording normalisé) et identifiants humains
   `FCT-001`, `CST-001`, `EXG-001`, `DAT-001`, `INT-001`, `QST-001`.
6. **Contrôles déterministes** après génération : `ANALYSIS_EMPTY`,
   `EVIDENCE_MISSING`, `CONTRADICTION_OPEN`, `INACTIVE_SOURCE` (texte barré),
   `UNIT_MISSING`, `POSSIBLE_DUPLICATE`.
7. **Audit** : `CdcLlmRun` (modèle, empreinte de requête, durée, retournés /
   acceptés / rejetés, erreur).
8. **Idempotence** : un document au même SHA-256 n'est pas réenregistré ;
   rejouer une analyse ne duplique pas les éléments.

## Différences assumées

- L'appel LLM passe par `app/services/ai_client.py` (Ollama ou API
  OpenAI-compatible, réglage dans l'app Réglages) au lieu du client XPilot figé.
- `reasoning_effort: none` + `chat_template_kwargs.enable_thinking: false`
  sont envoyés comme chez XPilot : sans cela, un modèle à raisonnement épuise
  le budget en `reasoning_content` et renvoie un contenu vide.
- Le schéma JSON strict est tenté, puis abandonné si le serveur le refuse ou
  renvoie du vide ; la validation reste assurée par le schéma Pydantic.
- File SQLite durable et worker unique : progression par lots, annulation aux
  frontières de lots, reprise automatique après arrêt du serveur. Les erreurs et
  annulations nécessitent une reprise explicite ; les lots acquis restent conservés.

## API

| Route | Rôle |
|---|---|
| `POST /api/v1/projects/{id}/cdc/sources/upload` | upload + extraction (200/400/413) |
| `GET /api/v1/projects/{id}/cdc/sources` | sources (réf, révision, état, pages) |
| `GET /api/v1/projects/{id}/cdc/sources/{sid}/pages` | texte extrait par page |
| `POST /api/v1/projects/{id}/cdc/analyze` | compatibilité synchrone (409 IA, 400 source, 502 réponse) |
| `POST /api/v1/projects/{id}/cdc/jobs` | mise en file durable, HTTP 202 |
| `GET /api/v1/projects/{id}/cdc/jobs` | état et progression |
| `POST /api/v1/projects/{id}/cdc/jobs/{job}/cancel` ou `/retry` | annulation ou reprise |
| `GET /api/v1/projects/{id}/cdc/deliveries` | historique des transferts versionnés |
| `GET /api/v1/projects/{id}/cdc/items` | matrice + preuves + statuts |
| `GET /api/v1/projects/{id}/cdc/checks` | contrôles déterministes |
| `GET /api/v1/projects/{id}/cdc/runs` | traces d'appels IA |

## Écran du projet

Le dépôt, la progression, les sources et les résultats partagent la même vue. Le serveur poursuit le traitement après la fermeture de l’écran. La liste se met à jour à la fin de l’analyse. En cas d’interruption, la reprise utilise le travail enregistré.

Les filtres donnent accès aux exigences, aux contraintes et aux points ouverts. Pour corriger un résultat, ouvrir sa citation et modifier les champs concernés. Les commandes de relance, la saisie manuelle et les transferts restent disponibles dans les actions complémentaires.

Une confirmation automatique est enregistrée avec l’acteur `cdc-auto`. Elle décrit la concordance avec le texte source. Elle ne prouve ni la conformité du matériel ni la réalisation d’un essai. Les décisions humaines sont conservées séparément. Les contrôles bloquants empêchent toujours la sortie finale.

## API de revue

| Route | Rôle |
|---|---|
| `GET /api/v1/projects/{id}/cdc/review` | avancement : total, validés, restants, répartition |
| `PATCH /api/v1/projects/{id}/cdc/items/{item_id}` | statut + retouches ; rejoue les contrôles |
| `POST /api/v1/projects/{id}/cdc/items/bulk-status` | même statut pour plusieurs ids |

`knowledge_status` : `candidate` (généré, non revu), `confirmed`, `to_confirm`,
`not_provided`, `contradictory`, `rejected`, `superseded`. Toute modification
relance `run_deterministic_checks` : confirmer un élément sans preuve crée donc
un bloqueur `EVIDENCE_MISSING`, et un élément rejeté sort des contrôles actifs.

## Tests

`tests/test_operational_improvements.py` vérifie checkpoints, annulation, reprise,
versions immuables et portabilité des archives.

`tests/test_cdc_engine.py` — extraction, normalisation de confiance, nettoyage
`<think>`/```json, garde-fou citation (un élément fabriqué est rejeté),
pipeline complet, 409 sans IA, format refusé, contrôle `UNIT_MISSING`.

`scripts/cdc_live_check.py` vérifie le dépôt et la tâche automatique dans une base isolée. Il utilise un profil IA explicite et un texte de démonstration.
