# Audit de la documentation active — 19 décembre 2026

## Périmètre

Comparaison de `main` (`620629a`) aux deltas documentaires de `0788679..bc4acd6`,
`..089aff5` et `..a7ca7dc`, puis relecture des guides actifs : `README.md`,
`AGENTS.md`, `CONTEXTE-PROJET.md`, `ARCHITECTURE-ACTUELLE.md`,
`ARCHIVES-ET-PREUVES.md`, `GUIDE-ASSISTANT-KIARA.md`, `RECONSTRUIRE-FRED.md`,
`maintenance/production/README.md`, `maintenance/ux-ui/README.md`,
`maintenance/COMPATIBILITE.md`, `lanceur/LISEZ-MOI.txt`,
`lanceur/MEMOIRE-EG2.md`, les guides `client-*`, `agent/README.md`,
`agent/PROJECT_CONTEXT.md`, `agent/docs/56_MEETING_START_GUIDE.md`,
`agent/docs/gantt/` et `dependances/verrous/README.md`.

## Correctifs réintégrés

- Gantt : instantanés de l’éditeur et des rapports, réouverture native d’un export
  Kiara dans GanttProject, contrat de lecture et calcul des dates, secret d’aperçu
  et profil supervisé (`README.md`, `compatibilite-gan.md`, `contrat-calcul.md`,
  `droits.md`).
- Réunions : parcours de transcription et de compte rendu actuel, conservation et
  récupération des brouillons du portail (`56_MEETING_START_GUIDE.md`).
- Lanceur : un seul processus Uvicorn, filtrage des variables `AGENT_*`/`PB_*`,
  profil de test et profil de restauration (`RECONSTRUIRE-FRED.md`).
- Versions et retour : guide utilisateur aligné sur 4.0.70 ; point de retour et
  lien de publication alignés sur 4.0.69/4.0.70 (`GUIDE-ASSISTANT-KIARA.md`,
  `ARCHITECTURE-ACTUELLE.md`).
- UX : les chemins Playwright de l’installation historique sont signalés comme
  tels, avec la commande de vérification à rejouer sur le profil courant
  (`maintenance/ux-ui/README.md`).

## Écarts volontairement non repris

- Guides de signatures et de sauvegardes : les branches suppriment
  `--phrase-file` et ajoutent le pilote d’empreintes, mais le code courant exige
  encore le fichier de phrase et ne contient pas ce pilote.
- `client-linux/README.md` : la version de branche documentait
  `verify_linux_release.py` et `sign_linux_release.py`, alors absents des sources
  courantes. Les deux outils sont désormais sur `main` ; le README décrit leurs
  commandes et la vérification avant installation, cet écart est clos.
- `RECONSTRUIRE-FRED.md` : l’option `-RuntimePython` a été remplacée par
  `launcher-runtime.json` et `KIARA_RUNTIME_PYTHON` ; l’ancien texte n’a pas été
  rétabli.
- Les numéros, choix et documents historiques des branches n’ont pas été
  réintroduits.

## Contrôles et limites

Seconde passe : `python -B maintenance/check_documentation.py` donne 342
documents, 2 275 liens internes inspectés, 0 erreur et 423 chemins de poste
entre chevrons non vérifiés.

### Correction des treize liens

- `analyses/plans/PLAN-KIARA-PROACTIVE-PAR-PROJET.md`,
  `analyses/plans/PLAN-LIMITES-LLM-KIARA.md` et
  `audits/2026-11-15-fusion-kiara/BASCULE.md` : les paquets sous
  `installation-kiara/` sont ignorés par Git ; ils restent cités comme
  emplacements de publication locaux, sans lien Markdown.
- `recherche/mistral5-nano-perf/RAPPORT.md` : le journal
  `preuve-prefill-M-GPU.log` est exclu par la règle `*.log` et cité localement ;
  la preuve versionnée `mesures-prefill-M-GPU.csv` reste liée.
- `audits/2026-11-15-fusion-kiara/RAPPORT.md` : `AssistantPanel.tsx` a été
  supprimé ; les deux liens passent au permalien `838f1c4`, lignes 72 et 189,
  dont le contenu a été relu.
- `audits/2026-11-30-architecture-serveur/PLAN-CORRECTIONS.md` :
  `lanceur/base-strata.json` est ramené aux lignes 56-58, qui portent l’hôte,
  le port et la clé API ; la route `/v1/responses` renvoie à la copie conservée
  avant l’intervention du 26 octobre (ligne 5223), la source vendorisée n’étant
  pas versionnée ; la provenance CUDA passe au permalien `0818534` (lignes 6-10)
  et la reprise ERP au permalien `da682e6` (ligne 197), tous deux vérifiés.

### Guide du suivi autonome

`agent/docs/61_PROJECT_AUTONOMY.md` décrit désormais le compagnon compact de la
4.0.70 : un seul projet épinglé et sélecteur d’en-tête, badge des questions
actionnables, repli en icône interne, liste avec contexte replié et composeur
unique, précision demandée en conservant question, brouillon et focus. Les
routes citées existent dans `agent/backend/app/routers/project_autonomy.py`
(préfixe `/api/v1/projects/{project_id}/autonomy`, plus `companion_router` sous
`/api/v1/autonomy`) ; les quatre fichiers de tests cités sont présents.

Limites : les contenus métier n’ont été vérifiés que par recoupement avec le code
et les tests présents ; aucune recette visuelle ni test sur données réelles n’a
été exécuté. Les archives du NAS, les captures et les preuves externes n’étaient
pas accessibles pour confirmer leur inventaire.
