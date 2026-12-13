# Instructions du projet Kiara

Préserver les modifications en cours. Les conventions et commandes de reconstruction
existantes sont décrites dans `RECONSTRUIRE-FRED.md` ; les contrôles de sources sont
dans `maintenance/check_sources.py` et les tests UI partagés dans `client-qwen`.
Réserver la racine aux entrées communes du projet et aux chemins exigés par
la distribution. Ranger les plans dans `analyses/plans`, les expériences dans
`comparatifs` ou `recherche` et les interventions dans `maintenance`.

Lire `CONTEXTE-PROJET.md` pour l’état de reprise et
`ARCHITECTURE-ACTUELLE.md` pour les responsabilités du serveur et des clients.
Sur le poste Fred, travailler dans le dossier projet `D:\Serveur IA` pour le
développement, les compilations, les recettes et les versions. Préparer les
versions dans `D:\Serveur IA\installation-kiara\versions`. Réserver `D:\Kiara`
au logiciel final et à ses données de production, et `D:\temp` aux fichiers
régénérables.
Conserver sur `\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves` les seuls
éléments nécessaires à la publication ou à la reprise. Vérifier la copie avant
de retirer l’original local. Les captures, journaux et rapports de tests réussis
restent temporaires. Résumer le résultat dans la réponse de fin de travail.

## Éditions et publication

- Maintenir exactement deux éditions du Bureau Kiara. **Bureau Pilote** sert
  au développement et à la recette. **Production** sert les utilisateurs.
  Windows et le portail privé partagent le même Bureau et les mêmes sources
  fonctionnelles. Mettre à jour l’installation ou le serveur du Bureau Pilote
  uniquement sur demande explicite. Pour une promotion demandée, employer au
  besoin un profil de recette isolé avec les artefacts exacts du candidat.
- Promouvoir un candidat identifié et qualifié dans le Pilote. Utiliser
  les artefacts vérifiés en recette et relever leurs empreintes. Consigner
  les écarts de fonctionnalités autorisés dans le journal de bascule.
- Avant chaque publication, contrôler dans les artefacts exacts les
  16 rubriques de Projet, le menu **Plus** et le cadran d’Apparence.
  Après la bascule, répéter le contrôle dans le client Windows installé
  et le portail authentifié. Appliquer la
  [procédure de promotion](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production).
- Conserver un seul point de retour immédiatement exploitable en dehors
  des éditions actives. Les compilations et recettes temporaires sont à
  retirer dès qu’elles ne servent plus à une validation ou à un diagnostic.

## Délégation à OpenCode avec Mistral Vibe

- Faire d’OpenCode le premier choix pour l’ensemble du projet Kiara. Découper le
  travail en sous-tâches bien délimitées et en déléguer le maximum possible, du
  repérage dans les sources au diagnostic, aux corrections et aux tests. Pour
  toute écriture, préciser les fichiers autorisés et préserver les changements
  en cours. Codex vérifie lui-même le résultat, le diff ciblé et, si nécessaire,
  les tests pertinents.
- Lancer `opencode run --standalone --archived --format json --model "mistral-vibe/deepseek-v4-1-flash-1017#low"`,
  puis ajouter la consigne de la sous-tâche. Sous Windows, si `opencode` est absent
  du PATH, utiliser `opencode-cli.exe` dans le dossier de version sous
  `%APPDATA%\ai.opencode.desktop\cli`. Ajouter `--agent kiara-lecture` pour limiter
  les tâches de lecture aux outils de consultation, avec le modèle Mistral explicitement
  sélectionné. Si Mistral Vibe est indisponible, poursuivre la tâche dans Codex.
- Demander par défaut au plus trois lignes et 400 caractères au total. Garder
  la conclusion, les références de fichiers utiles et les tests ou le blocage.
  Filtrer la sortie dans le shell avant de la transmettre à Codex. Conserver
  le texte final dans la limite demandée et le code de sortie. En cas
  d'échec, extraire seulement un court message d'erreur. Lire une portion de diff
  ou de journal séparément si elle est nécessaire à la vérification.
- Pendant l'exécution, attendre la fin du processus avec les outils d'attente.
  Éviter les appels de statut et les messages intermédiaires sans information
  nouvelle. En cas d'attente prolongée, utiliser des attentes bornées sans
  réinjecter de sortie partielle dans le contexte Codex.

## UX/UI — Règles permanentes

Toute interface nouvelle ou significativement modifiée doit être conçue pour son
utilisateur final, pas pour un développeur.

- Employer le langage métier et des libellés courts ; chaque texte doit aider à agir,
  comprendre ou décider. Éviter les longues explications sans besoin réel.
- Garder logs, codes internes, identifiants techniques et états backend dans les
  diagnostics ou l'administration. Conserver les informations techniques utiles au
  public d'un écran explicitement technique (API, connexion, administration).
- Préserver les informations métier, avertissements, erreurs de sauvegarde et moyens
  de récupération. Ne pas sacrifier une fonctionnalité pour l'esthétique.
- Réutiliser les composants, variables CSS, typographie et conventions existants.
  Éviter décoration gratuite et multiplication artificielle des cartes et boutons.
- Favoriser une navigation stable, des actions directes et une densité adaptée à
  l’écran d’ordinateur. Le périmètre actif est le client Windows et le web privé.
- Vérifier les écrans concernés en 720p (1280 × 720), 1080p (1920 × 1080) et
  1440p (2560 × 1440). Prendre les captures à taille d’écran fixe, une fois
  l’interface stabilisée. Les travaux et recettes mobile sont reportés jusqu’à
  leur reprise explicite.
- Vérifier erreurs, états vide/chargement, clavier, focus et accessibilité pertinente
  WCAG 2.2 AA ; ne pas annoncer une conformité complète sans vérification suffisante.

Charger seulement les skills utiles à la tâche depuis `.agents/skills/` :

| Situation | Skill |
| --- | --- |
| Interface nouvelle ou parcours modifié | `frontend-human-centered` |
| Texte visible créé ou modifié | `ux-writing-cleaner` |
| Design significativement modifié | `professional-ui-design`, puis `frontend-design` si utile |
| Nouvelle page, refonte, modification visuelle importante | `ux-visual-audit` |
| Cohérence entre écrans ou changement transversal | `ux-consistency-review` |
| Audit de bonnes pratiques | `web-design-guidelines` |

Les consignes esthétiques amont doivent être adaptées à Kiara : interface de travail,
conventions existantes et français courant, sans hero marketing ni changement de
police imposé. Le métier et la demande de l'utilisateur priment sur les préférences
génériques des skills. Ne pas charger tous les skills à chaque conversation.

Mode normal : vérification proportionnée, contrôles existants et `npm --prefix
client-qwen run ux:check` pour les sources UI touchées. Une petite correction sans
impact visuel ne déclenche pas un audit complet. Les suspicions du script restent des
avertissements à examiner, jamais une raison de supprimer automatiquement du contenu.

Sur « audit UX complet », appliquer `ux-visual-audit` et parcourir les écrans
accessibles ; rapport avec preuves et classement P0 (action critique impossible/perte
de données), P1 (ergonomie/accessibilité importante), P2 (texte/cohérence/hiérarchie),
P3 (finition). Proposer les corrections, effectuer celles demandées puis revérifier.
Employer des données fictives ; ne pas modifier la production pour tester. Documenter
les écrans inaccessibles et les limites, sans inventer de validation visuelle.

Procédures, portée, installation et commandes : `maintenance/ux-ui/README.md`.
