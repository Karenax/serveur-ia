# Instructions du projet Kiara

Préserver les modifications en cours. Les conventions et commandes de reconstruction
existantes sont décrites dans `RECONSTRUIRE-FRED.md` ; les contrôles de sources sont
dans `maintenance/check_sources.py` et les tests UI partagés dans `client-qwen`.
Réserver la racine aux entrées communes du projet et aux chemins exigés par
la distribution. Ranger les plans dans `analyses/plans`, les expériences dans
`recherche` et les interventions dans `maintenance`.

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

## Travail en arrière-plan et accord de Fred

- Codex et tous les agents délégués travaillent en arrière-plan par défaut,
  y compris pour les installations, les recettes et les contrôles visuels.
  Utiliser les commandes et API du projet, avec les fenêtres auxiliaires masquées.
- Pour le portail et le moniteur, utiliser un navigateur sans interface visible
  avec un profil de test isolé. Pour le client Windows, capturer le rendu réel
  de l’application hors écran ou dans une session de test isolée. Vérifier les
  captures sans afficher de fenêtre sur le bureau de Fred. Distinguer les
  contrôles du portail de ceux du client Windows.
- Si une intervention sur la session interactive de Fred est indispensable,
  expliquer pourquoi, préciser les actions et leur durée estimée, puis **demander
  son accord et attendre sa réponse affirmative avant de prendre la main**.
  Cela inclut la capture de son écran, l’ouverture ou la manipulation de fenêtres
  visibles, le changement de focus, l’usage de sa souris ou de son clavier et
  la modification du presse-papiers ou des réglages d’affichage.
- Une demande de test ou de mise à jour ne vaut pas autorisation de prendre la
  main. L’accord couvre uniquement l’intervention décrite. Sans accord, poursuivre
  les autres travaux en arrière-plan et signaler les contrôles restant à faire.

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
- Avant chaque publication, ouvrir les cinq rubriques visibles de Projet dans les
  artefacts exacts. Vérifier que chacune des 16 anciennes adresses ouvre sa vue
  attendue, puis contrôler le menu **Plus** de Planning et le cadran d’Apparence.
  Après la bascule, répéter le contrôle dans le client Windows installé
  et le portail authentifié. Appliquer la
  [procédure de promotion](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production).
- Conserver un seul point de retour immédiatement exploitable en dehors
  des éditions actives. Les compilations et recettes temporaires sont à
  retirer dès qu’elles ne servent plus à une validation ou à un diagnostic.

## Cloisonnement des comptes et des projets

- Chaque projet ERP appartient à un seul compte Kiara. Le service Projets
  vérifie cette propriété pour les listes, les accès directs, les recherches,
  les connaissances et les modifications. La création attribue le projet au
  compte authentifié dans la même transaction.
- Toute migration d'anciens projets sans propriétaire exige une attribution
  explicite. Interdire l'ouverture ou le partage implicite des projets d'un
  autre compte.
- Avant toute publication ou restauration, qualifier au moins deux comptes
  possédant des projets différents et un compte sans projet. Vérifier les
  catalogues, les adresses directes, les recherches et les réponses IA.
  Maintenir les accès concernés suspendus pendant un retour vers un service
  dont le cloisonnement est absent ou reste à qualifier.

## Moteurs d’inférence et moniteur

- Conserver le [moniteur local](http://127.0.0.1:8080/#monitor) pour le moteur
  d’inférence qui est effectivement actif (Maya ou Strata). À chaque mise à jour,
  mettre également à jour l’interface web native et ses ressources avec celles
  de la version de ce moteur, en conservant les adaptations Kiara nécessaires.
- À chaque mise à jour, changement de moteur ou retour arrière, exécuter la
  [recette du moniteur](RECONSTRUIRE-FRED.md#moniteur-des-moteurs-dinférence)
  sur le candidat puis sur le moteur actif. Vérifier visuellement les mesures
  réelles après une génération courte et les données de supervision. La santé
  de l’API seule ne valide pas cette interface.

## Répartition entre Codex, OpenCode et Terra

- Codex assure l’analyse, le diagnostic, la conception, la revue et les conclusions.
  Il définit le changement attendu et vérifie le diff et les tests pertinents.
- Réserver OpenCode à l’écriture de code, y compris les correctifs et le code des
  tests. Préciser le comportement attendu et les fichiers autorisés. Préserver les
  modifications en cours.
- Confier à un sous-agent Terra en niveau de raisonnement `high` les scénarios
  visuels en arrière-plan, les captures isolées et leur lecture. Codex transmet
  le scénario et la règle d’accord préalable de Fred. Si Terra est indisponible,
  poursuivre les tests automatisés et signaler les contrôles visuels restants.
- Lancer `opencode run --standalone --archived --format json --model "mistral-vibe/deepseek-v4-1-flash-1017#low"`,
  puis ajouter la consigne de la sous-tâche. Sous Windows, si `opencode` est absent
  du PATH, utiliser `opencode-cli.exe` dans le dossier de version sous
  `%APPDATA%\ai.opencode.desktop\cli`. Si Mistral Vibe est indisponible,
  poursuivre l’implémentation dans Codex.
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
  comprendre ou décider. Ajouter une précision au point de décision si la personne
  doit encore deviner la portée de son action.
- Garder logs, codes internes, identifiants techniques et états backend dans les
  diagnostics ou l'administration. Conserver les informations techniques utiles au
  public d'un écran explicitement technique (API, connexion, administration).
- Préserver les informations métier, avertissements, erreurs de sauvegarde et moyens
  de récupération. Ne pas sacrifier une fonctionnalité pour l'esthétique.
- Partir de la tâche. Réutiliser les mots, commandes et comportements familiers,
  les composants adaptés et les réglages d’Apparence. Pour une nouvelle vue ou une
  refonte, choisir librement l’organisation, la composition et le parcours selon
  ce que la personne doit repérer, comparer ou décider.
- Si plusieurs pistes crédibles répondent différemment au besoin, les comparer
  sur un scénario concret avant la réalisation. Quelques lignes ou un croquis
  suffisent. Réaliser directement une correction ciblée.
- Favoriser une navigation stable, des actions directes et une densité adaptée à
  l’écran d’ordinateur. Concevoir et vérifier sur le client Windows et le portail
  privé. Consulter une dépendance partagée avec Android si elle éclaire le changement.
  La conception et la recette Android reprennent sur demande explicite.
- Vérifier la solution retenue en 720p (1280 × 720), 1080p (1920 × 1080) et
  1440p (2560 × 1440). Une fois l’interface stabilisée, Terra fixe les dimensions
  de la vue de test en arrière-plan et conserve la résolution du poste de Fred.
- Vérifier erreurs, états vide/chargement, clavier, focus et accessibilité pertinente
  WCAG 2.2 AA ; ne pas annoncer une conformité complète sans vérification suffisante.

Mode normal : vérification proportionnée, contrôles existants et `npm --prefix
client-qwen run ux:check` pour les sources UI touchées. Une petite correction sans
impact visuel ne déclenche pas un audit complet. Les suspicions du script restent des
avertissements à examiner, jamais une raison de supprimer automatiquement du contenu.

Sur « audit UX complet », parcourir les écrans
accessibles ; rapport avec preuves et classement P0 (action critique impossible/perte
de données), P1 (ergonomie/accessibilité importante), P2 (texte/cohérence/hiérarchie),
P3 (finition). Proposer les corrections, effectuer celles demandées puis revérifier.
Employer des données fictives ; ne pas modifier la production pour tester. Documenter
les écrans inaccessibles et les limites, sans inventer de validation visuelle.

Procédures, portée, installation et commandes : `maintenance/ux-ui/README.md`.
