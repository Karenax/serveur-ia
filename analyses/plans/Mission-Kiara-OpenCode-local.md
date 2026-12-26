# Mission Codex — Intégrer OpenCode local aux Conversations Kiara

## Objectif final

Kiara conserve son identité, sa mémoire métier et sa proactivité serveur. OpenCode devient le moteur agentique local invisible de son interface Conversations. Une personne doit pouvoir ouvrir une affaire sur son poste Windows, poser une question, vérifier les sources citées, autoriser une action puis retrouver sur un autre poste la conversation et le résultat métier.

Conduis cette mission dans le dépôt `Karenax/serveur-ia`, sur le checkout de développement `D:\Serveur IA`. Livre un candidat Windows réversible. L’architecture doit permettre un portage Linux. Le portail et Android conservent leurs contrats. La réalisation d’un client OpenCode pour ces plateformes reste hors périmètre. La voix, les pièces jointes et les conversations historiques restent utilisables. Le retrait de Hermes du serveur fait l’objet d’une décision distincte, fondée sur les dépendances effectivement remplacées.

## Cadre de travail

- Lis les `AGENTS.md` applicables, `CONTEXTE-PROJET.md`, `ARCHITECTURE-ACTUELLE.md`, `RECONSTRUIRE-FRED.md`, les contrats et les tests concernés. Relève la révision du checkout, les modifications en cours, les versions et chemins des runtimes de production et de recette. Distingue les faits documentés des observations du jour.
- Codex conduit l’audit, conçoit les contrats, décide du passage entre lots et vérifie les diffs et les résultats. Confie à OpenCode des modifications et des tests avec un comportement attendu et des fichiers autorisés selon les consignes du dépôt. Confie à LUNA les interactions graphiques, captures et observations. Si un moyen de validation manque, consigne le scénario restant à exécuter. Distingue l’OpenCode utilisé pour écrire le code du binaire distribué avec le futur client.
- Utilise le checkout et les caches existants. Avant un build important, estime son volume et vérifie l’espace libre. Réserve `D:\temp` aux sorties régénérables. Préserve les travaux en cours et les éléments de reprise. Parallélise les lectures indépendantes si utile et attribue un seul responsable d’écriture à chaque fichier.
- Travaille sur profils, comptes, projets et données de recette. Préserve les installations actives, les secrets et les données professionnelles. Une expérience nécessitant l’arrêt de Hermes, une coupure réseau ou une simulation de panne doit viser un environnement isolé. Cette mission autorise la préparation du candidat. Toute mise à jour du Bureau Pilote ou publication en production exige une demande explicite.

## Lot 0 — Établir la référence Hermes

1. Suis une conversation écrite et une conversation vocale depuis le composeur jusqu’au stockage et au moteur. Identifie les responsables du streaming, de la poursuite des réponses longues, de l’annulation, des erreurs, de la compression, du rappel ancien, des pièces jointes et de la vision. Documente l’effet de la fermeture du client.
2. Suis une question projet de bout en bout. Repère où le système choisit les sources, contrôle leur accès, conserve leurs identifiants et révisions, construit les citations et les rouvre. Distingue mémoire personnelle, mémoire projet, notes, décisions et historique. Repère les calculs déterministes à conserver dans les services métier.
3. Recense les dépendances directes et indirectes à Hermes dans Conversations, le vocal, la vision, le portail, Android, les workers, le lanceur, les sauvegardes et les restaurations. Pour chaque tâche autonome, relève son déclencheur, son accès aux données et son chemin d’inférence lorsque le client est fermé.
4. Construis un petit corpus fictif reproductible. Prépare deux comptes ayant chacun un projet différent et un troisième compte sans projet. Place dans les deux affaires des documents aux titres proches avec des faits distincts. Prévois une question dont la réponse exige une révision précise, une conversation longue et une écriture métier soumise à validation.
5. Exécute la référence Hermes sur ce corpus. Relève temps au premier token, débit, durée totale, appels d’outils, succès et corrections humaines. Consigne modèle, moteur, réseau, taille du contexte et conditions de mesure. Définis ensuite, avant de mesurer le candidat, les écarts de performance acceptables et leur justification. Signale les mesures trop variables pour conclure.

**Livrable du lot.** Une matrice avec une ligne par capacité, sa référence fichier/fonction ou contrat, son comportement observé, son propriétaire cible, son scénario et son statut. À ce stade, marque les hypothèses et identifie les dépendances qui conditionnent uniquement le retrait de Hermes.

## Lot 1 — Prouver le trajet réel depuis un poste Windows distant

Étudie la version stable officielle d’OpenCode, sa licence, le SDK et les contrats de `opencode serve`. Vérifie les commandes, les événements, les mécanismes d’authentification et les capacités sur la version retenue. Épingle cette version, relève la provenance et l’empreinte du binaire, documente les dépendances et les conditions de redistribution. Identifie les réglages hérités du poste qui pourraient activer un fournisseur, une extension ou un outil supplémentaire.

Réalise la plus petite tranche qui traverse tout le trajet suivant sur un profil isolé. Un poste Windows distant lance OpenCode sous supervision du client. OpenCode utilise l’identité Kiara du profil pour joindre la passerelle. Celle-ci dirige l’inférence vers le modèle réel. La recherche d’affaire passe par le service Kiara et la réponse arrive dans une conversation identifiable. Utilise le mécanisme de recherche relevé au lot 0, avec un adaptateur minimal si nécessaire.

| Épreuve | Preuve attendue |
|---|---|
| Conversation distante | Identifier le poste, le compte de recette, la conversation, le moteur et le modèle qui a effectivement répondu. Observer le streaming jusqu’à la fin. |
| Question sur une affaire | Retrouver le fait attendu et ouvrir la bonne révision de la source avec le compte autorisé. Observer au moins un appel d’outil typé et le retour du résultat au modèle. |
| Annulation | Arrêter depuis le client une réponse en cours. Observer la fin des événements du tour et la libération de l’emplacement d’inférence côté serveur. |
| Reprise | Rouvrir le fil après déconnexion. Retrouver un seul tour, son état final ou interrompu et sa citation. Contrôler aussi le refus d’accès depuis l’autre compte. |
| Capacités des moteurs | Tester séparément Basalt et Maya en recette. Vérifier streaming, outils, arguments JSON, erreurs et contexte effectif. Relever le chemin vision disponible et ses dépendances. Une bascule vers le cloud est exclue. |

**Décision de passage.** Engage l’intégration complète lorsque le trajet distant, l’outil, la citation, l’annulation effective et la reprise sont démontrés sur le moteur principal. Si le secours présente un écart, définis son comportement visible et laisse sa qualification ouverte. Une preuve simulée, locale au serveur ou obtenue directement sur le moteur laisse le scénario distant ouvert. En cas d’échec, corrige la cause dans le périmètre du prototype, poursuis les travaux indépendants et documente le blocage avant d’étendre le chantier.

## Lot 2 — Intégrer le moteur dans le Bureau et préserver l’historique

- Fais superviser le processus enfant par Tauri. Prévois démarrage à la demande, écoute loopback sur un port disponible, authentification locale, contrôle de santé, arrêt propre et nettoyage des enfants. Isole configuration, sessions et accès par profil et compte. Au changement de compte, ferme les accès du précédent et traite explicitement les tâches en cours. Vérifie le comportement après crash et mise en veille.
- Définis un relais typé pour sessions, messages, événements SSE, outils, approbations, annulation et erreurs. Garde les clés serveur hors du frontend, des prompts et des outils. Vérifie le fournisseur utilisé et le refus explicite lorsqu’aucune route autorisée ne répond. Respecte les limites effectives de contexte. Prévois arrêt utilisateur, détection de boucles et budgets explicites pour les actions sensibles.
- Workspace porte l’historique canonique. Spécifie qui crée chaque conversation, tour, citation, demande d’approbation et résultat. Associe la session locale à la conversation avec son compte et son projet. Définis la durée et le nettoyage de l’état OpenCode. À la reconnexion, réconcilie le client avec l’état serveur. Avant de rejouer une écriture dont l’issue est inconnue, vérifie son résultat par un identifiant d’opération stable. Si le service ne permet pas de trancher, affiche l’incertitude et suspends la relance automatique.
- Réutilise Conversations, son composeur, les pièces jointes, le vocal, le sélecteur de projet et les réglages d’Apparence. Dans le fil, montre l’action en cours, son résultat, les fichiers produits, l’approbation attendue et l’arrêt. Réserve les détails techniques aux diagnostics. Active le moteur par profil de recette avec retour possible à Hermes.
- Qualifie le changement de poste et de modèle, l’ouverture d’un fil Hermes ancien et le rappel d’un fait après compression. Préserve les historiques existants en lecture. Si une migration est nécessaire, vérifie son aller et son retour sur une copie de recette. Les traces internes de raisonnement sont exclues de la mémoire métier.

**Épreuve décisive.** Sur une donnée fictive, coupe la liaison après l’enregistrement serveur d’une modification validée et avant la réception de sa confirmation. Rouvre la conversation sur un autre poste. Vérifie une seule modification métier, un résultat cohérent dans le fil et la conservation de la citation associée au tour.

## Lot 3 — Qualifier les connaissances et le cloisonnement

Réutilise Brain, EG2, ERP et Workspace par leurs API existantes. Fournis les adaptateurs typés nécessaires à la recherche, à la lecture des sources autorisées et aux propositions portant sur les notes, jalons, actions ou décisions. Les services métier vérifient la propriété et les droits à chaque accès. Toute écriture suit leur circuit de validation.

Compare sur le corpus l’injection automatique des sources et la recherche par outil lorsque le choix reste ouvert. Retiens le chemin qui restitue les faits attendus, leurs révisions et des citations ouvrables avec les droits du compte. Prévois une réponse explicite quand les sources autorisées sont insuffisantes. Contrôle les identifiants et les faits, sans imposer une formulation identique à Hermes.

Exécute les contrôles avec les trois comptes sur les catalogues, adresses directes, recherches, réponses IA, citations, historique et outils. Change de compte sur le même poste alors qu’une session du précédent existe. Reprends un fil depuis un autre poste. Teste aussi l’ouverture d’une citation après retrait d’un droit. Vérifie l’absence de contenu, d’identifiant sensible ou d’action provenant de l’autre projet. Toute fuite ou écriture intercompte bloque la qualification.

## Lot 4 — Ajouter les outils locaux et Computer Use

1. Compare les composants pertinents pour Windows UI Automation, les intégrations MCP et Computer Use disponibles pour OpenCode, Playwright, Office COM et, si utile, OpenAdapt. Vérifie auprès des projets officiels la maintenance, la licence, les versions, les dépendances et la compatibilité effective. Choisis le minimum nécessaire. Préfère dans l’ordre API native, automatisation structurée ou COM, script contrôlé, DOM, UI Automation, puis vision et coordonnées.
2. Définis trois profils compréhensibles. **Assistant** peut consulter les sources et outils métier autorisés. **Agent** ajoute les fichiers et scripts explicitement permis. **Computer Use** ajoute les interactions graphiques consenties. Associe à chaque capacité le composant qui l’autorise, celui qui l’exécute et la preuve du refus. Vérifie que les outils natifs d’OpenCode, les extensions et les sous-processus passent aussi par ces contrôles. Désactive une capacité si son périmètre ne peut pas être imposé.
3. Exécute sans privilèges administrateur. Restreins dossiers et applications, vérifie les chemins résolus et les liens avant action. Montre la cible, la portée et l’effet attendu avant une écriture sensible, une suppression, un envoi de mail, un téléchargement ou une exécution de code, un transfert externe ou une opération irréversible. Lie l’accord à l’action présentée. Tout changement de portée ou de profil exige une nouvelle décision de l’utilisateur.
4. Sur données fictives, lis et modifie un fichier autorisé, vérifie un refus hors dossier, inspecte une application de test, réalise une capture consentie puis une interaction structurée. Teste refus, annulation, arrêt d’urgence et perte de connexion. Vérifie qu’après l’arrêt aucune nouvelle action ne démarre et que le fil indique lesquelles ont déjà abouti. Utilise un document contenant une fausse consigne pour vérifier qu’un contenu consulté ne peut autoriser une action.
5. Garde un journal d’actions expurgé des secrets et, lorsque pertinent, un aperçu avant/après. La capture d’écran et la lecture du presse-papiers sont ponctuelles. Utilise l’inférence distante. Qualifie la route vision avec Hermes isolé si elle doit lui survivre. Ajoute les scénarios Playwright ou Office seulement si leurs prérequis sont disponibles et leurs permissions vérifiables.

**Décision indépendante.** Un défaut de confinement maintient la capacité concernée désactivée. Le chat écrit peut être qualifié séparément si son profil Assistant assure effectivement cette isolation.

## Lot 5 — Déterminer ce qui permet le retrait de Hermes

Dans une installation isolée représentative, ferme le client et arrête Hermes. Déclenche les workers, audits, traitements mail, réunions, rappels, indexation et suivi autonome recensés au lot 0. Vérifie pour chacun le déclenchement, l’accès au bon projet, l’inférence si nécessaire et le résultat métier enregistré. Teste la recherche RAG indépendamment du client. Contrôle le vocal, la vision, le portail, Android, le lanceur, les sauvegardes et la restauration selon leurs dépendances réelles.

Classe chaque dépendance comme remplacée et testée, conservée avec son consommateur identifié, ou restant à qualifier. Pour toute dépendance résiduelle, précise l’effet d’un arrêt, le périmètre à maintenir et le test qui permettrait sa levée. Propose le retrait uniquement après couverture des consommateurs, essai de restauration et preuve de retour arrière. La désinstallation du runtime de production est hors de cette mission.

## Lot 6 — Recette du candidat et livraison

- Identifie le candidat exact, ses empreintes, son binaire OpenCode, sa configuration de recette et les versions des moteurs. Exécute les tests unitaires, d’intégration et de bout en bout sur les chemins normaux du client. Répète le corpus Hermes dans des conditions comparables. Distingue les résultats réels, simulés, bloqués et différés.
- Rejoue chat simple, réponse longue, arrêt, question d’affaire, source inaccessible, historique ancien, compression, changement de modèle, pièce jointe, vocal, validation métier, crash, coupure réseau, reprise et retour à Hermes. Vérifie le contrôle d’accès des trois comptes avant et après retour arrière. Contrôle que le portail charge toujours Conversations et son historique, et que les contrats Android utilisés restent compatibles.
- Pour les sources UI modifiées, applique les skills et contrôles du dépôt, dont `npm --prefix client-qwen run ux:check`. Fais vérifier par LUNA le candidat Windows et les vues partagées du portail en 720p, 1080p et 1440p. Inclue clavier, focus, chargement, erreur, refus et annulation. Si le moteur ou son interface native change, applique aussi la recette du moniteur Kiara sur le candidat. Une publication ultérieure suivra tous les contrôles de promotion du dépôt.
- Effectue un exercice de retour arrière sur le candidat. Désactive OpenCode, rouvre un fil ancien et un fil créé pendant la recette, retrouve les citations et les résultats métier, et vérifie l’absence de duplication. Documente la restauration des données et garde un seul point de retour exploitable selon les conventions Kiara.

### Dossier de décision

Livre le code et les tests en changements cohérents, la liste des fichiers modifiés, la matrice de parité avec preuves, les choix techniques et licences, les résultats comparatifs, les limites résiduelles et les instructions d’installation et de retour arrière. Mets à jour `ARCHITECTURE-ACTUELLE.md` et `CONTEXTE-PROJET.md` en distinguant prototype, candidat qualifié et production effective. Conserve les seuls éléments nécessaires à l’usage, à la vérification ou à la reprise. Résume les tests réussis et retire les sorties temporaires devenues inutiles.

Conclus par trois décisions motivées et indépendantes : **chat écrit Windows**, **outils locaux et Computer Use**, **retrait serveur de Hermes**. Pour chacune, indique ce qui a été démontré, les capacités activables, le blocage éventuel et le prochain contrôle précis. Une perte d’historique, une fuite entre comptes, une double écriture, une action non autorisée ou une citation de référence inutilisable avec les droits attendus empêche de qualifier le périmètre concerné.
