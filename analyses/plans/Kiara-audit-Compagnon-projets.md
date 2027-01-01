# Kiara · Audit du Compagnon de gestion de projets

1er janvier 2027 · [Plan de réalisation et critères de recette](Kiara-plan-Compagnon-projets.md)

## Décision proposée

**Confier au Compagnon un résultat à obtenir pour chaque affaire.** Pour un livrable, il doit savoir ce qui est attendu, ce qui existe déjà, ce qui manque, qui peut le vérifier et quelle opération il peut exécuter maintenant. Il doit produire le fichier, le contrôler et reprendre le travail après une réponse ou un changement de source.

Kiara sait déjà surveiller un projet, chercher des preuves, simuler un planning, remplir des cellules, fabriquer une copie et faire viser une version. Ces opérations ont des points d’entrée distincts. Aucun service ne suit le livrable de la demande initiale à la remise. Le Compagnon s’arrête aujourd’hui à la question, au bilan ou à la proposition.

**Premier cas recommandé** — AIRB25LTH0806-A. C’est la seule affaire qui réunit des tâches, un cahier des charges (CDC), une fiche projet et les deux liens TDAO et TDSP. Elle permet de tester une reprise de planning, un transfert au bureau d’études (BE) et une copie Excel. Commencer sur une copie isolée autorisée. La présence d’un lien ne prouve ni l’obligation de remettre le document ni l’existence d’une trame exploitable.

## Ce que les données montrent

Relevé en lecture seule des bases configurées pour la production et le Pilote. Les chiffres ci-dessous décrivent les enregistrements à la date du relevé. Les codes de projet servent uniquement à identifier le cas de recette.

| Périmètre | Mesure | Conséquence pour le Compagnon |
|---|---|---|
| Portefeuille | 17 projets actifs, 2 comptes propriétaires, 16 projets en mode proposition, 1 suivi désactivé. Les 16 suivis sont prêts et réglés sur Équilibré. | Le suivi fonctionne déjà en fond. Le mandat de préparation doit être explicite et distinct du réglage des relances. |
| Activité | 366 audits historiques, dont 324 terminés et 42 partiels. Le 31 décembre, 16 audits terminés sur 16 et 15 avec zéro lot documentaire. Aucune proposition d’autonomie enregistrée. | Un audit terminé indique que le passage s’est achevé. Il faut afficher aussi ce qui a réellement été couvert et ce qui a été produit. |
| Sollicitations | Sur les 16 suivis, 71 lots historiques contenant 144 occurrences de questions et 31 alertes. 121 questions ouvertes au relevé, dont 16 sur le reste à faire. | Une même question peut revenir plusieurs fois. Mesurer les décisions obtenues et les opérations réalisées, en plus des sollicitations. |
| Connaissance | 16 liens ERP vers Brain, tous distincts. 1 574 mails résolus, 1 574 corps et 5 848 textes de pièces jointes. Aucun de ces textes de mail ne porte l’identifiant ERP attendu dans les métadonnées de la source ou de l’extrait. | Une recherche peut retrouver un contenu que le suivi automatique écarte faute de preuve d’appartenance. Réparer la provenance avant d’utiliser ces contenus pour remplir un fichier. |
| Couverture | Les derniers bilans des 16 suivis comptent six lots de lecture, tous sur une seule affaire. Les 17 analyses de connaissances sont terminées, dont 16 avec zéro connaissance retenue. Une seule analyse retient neuf connaissances. | Le nombre de lots mesure le travail du lecteur. Un même document peut produire plusieurs lots. L’analyse des connaissances a son propre filtre. |
| Planning | 64 lignes sur une seule affaire, toutes à faire, aucune affectation de responsable, aucune tâche en cours. Parmi 52 tâches terminales, 50 ont une échéance passée et deux une échéance future, dont la première le 4 janvier 2027. | Vérifier le progrès réel avant de recalculer la fin. Les 50 dates dépassées sont des écarts au planning enregistré. |
| Temps et achats | Aucun reste à faire explicite sur les 17 projets. Dans les 16 bilans, aucun pointage consommé exploitable, cinq budgets en heures, aucun reste à faire. | La charge à terminaison reste inconnue. Une estimation de lot ou le solde d’un budget ne suffit pas pour l’affaire entière. |
| CDC | 4 sources prêtes sur 3 affaires, 332 éléments, 328 candidats et 4 données confirmées. Les 231 exigences, contraintes et fonctions sont toutes candidates. 101 contrôles enregistrés, dont 3 bloquants. | Le premier produit utile est un brouillon technique sourcé qui met en évidence les décisions à prendre. |
| Livrables | 0 livrable, 0 type enregistré en base, 0 checklist, 0 version, 0 transfert BE, 0 revue de projet, 0 brouillon de formulaire, 0 lot documentaire. | Il faut établir le périmètre des remises et le relier aux sources avant de programmer leur production. |
| Identité | 14 fiches sur 17. 16 codes affaire, 6 numéros d’offre, 5 noms de client dans les projets. Aucun contact client ni responsable de projet renseigné dans les fiches. Aucun membre actif avec le rôle responsable de projet. | Les informations administratives communes peuvent être préparées une fois pour plusieurs documents. Les rôles à confirmer doivent rester distincts. |
| Fichiers | 66 liens sur 17 affaires. 14 liens TDAO et 15 TDSP, dont 9 et 10 renseignés. Les 19 chemins renseignés sont hors de la racine des dossiers gérés par le serveur. | Une préparation automatique doit savoir où lire la trame et comment reprendre après une sélection sur le poste. |

## Deux versions du suivi à distinguer

Le Bureau installé et la tâche de démarrage indiquent **4.0.77**. Les 16 états de travail de la base configurée pour la production portent la politique de lecture **6**, celle du lot 4.0.77. Le dépôt de travail à la révision Git **82394f8**, avec modifications locales, contient la politique **8**. Le projet isolé du Pilote porte aussi la politique 8. Son dernier bilan contient une question et deux constats. Le portail authentifié et les fenêtres installées n’ont pas été ouverts.

| Règle | 4.0.77 et données historiques | Dépôt de travail |
|---|---|---|
| Phase | Déduction à partir des jalons, des tâches et d’une déclaration possible. | Seules les tâches en cours marquées études ou fabrication donnent une phase. Sans signal unique, phase inconnue. |
| Questions | Des anomalies peuvent devenir des demandes répétées. | Deux catégories automatiques subsistent, le reste à faire et le conflit de pièces. Retards, responsables manquants et autres constats restent au bilan. |
| Dates | Le lecteur peut extraire des dates de jalon et les proposer. | Les propositions de dates de jalon sont refusées. Le Gantt reste utilisable pour les tâches, les liens et les affectations. |
| Livrables | Contrôles de visas rattachés aux jalons dans certaines phases. | Les contrôles documentaires sont autonomes. La sélection des livrables conserve les codes historiques comme clés de checklist. |

Sources du [lot 4.0.77](../../installation-kiara/versions/4.0.77/agent/backend/app/services/project_autonomy_inputs.py#L211), du [dépôt](../../agent/backend/app/services/project_autonomy_inputs.py#L188), de la [phase](../../agent/backend/app/services/project_audit_phase.py#L48), des [propositions](../../agent/backend/app/services/project_autonomy_proposals.py#L80) et de la [sélection des livrables](../../agent/backend/app/services/deliverable_catalogue.py#L305).

**Conséquence mesurée.** J’ai appliqué en mémoire le filtre du dépôt aux 121 questions ouvertes des 16 suivis. Il classe 105 entrées parmi les anciens constats et conserve 16 questions de reste à faire. Toutes sont de priorité faible. Au niveau Équilibré, une question ordinaire de cette priorité ne déclenche pas de sollicitation. La phase inconnue et l’absence de pointages rendent cette situation durable. C’est une projection des règles sur les données présentes, sans migration ni envoi. Une nouvelle pièce, une demande de rappel ou un changement de priorité peut modifier le résultat.

Le choix de réduire les interruptions est pertinent. Le travail à faire doit désormais survivre à la disparition de la question. Une tâche critique sans responsable peut entraîner une simulation ou une recherche de décision antérieure, puis une demande de validation uniquement si le résultat l’exige. [Filtre](../../agent/backend/app/services/project_autonomy_findings.py#L9) · [Conservation de l’historique](../../agent/backend/app/services/project_autonomy_memory.py#L114) · [Règles de sollicitation](../../agent/backend/app/services/project_autonomy_solicitations.py#L63).

## Constats et corrections par priorité

P0 conditionne les écritures autonomes. P1 conditionne le premier livrable utile. P2 améliore la gestion du portefeuille. Chaque constat indique le mécanisme concerné et la correction à réaliser.

### P0.1 · Une preuve doit appartenir à l’affaire et rester valable

Le service d’accès limite les projets au compte. Pour l’autonomie, le lecteur exige en plus un rattachement ERP positif, une source résolue, une version courante et un extrait vérifiable. Les mails sont classés dans Brain sans cette attribution ERP explicite. Une jointure sur le lien Brain seul contournerait le contrôle attendu, même si les liens actuels sont distincts.

À l’arrivée d’un mail, enregistrer l’affaire ERP confirmée, le compte, la décision de rattachement et la version de la source. Pour l’historique, produire une liste de rapprochements justifiés et une liste à arbitrer. Une pièce commune, ambiguë, retirée ou déplacée doit être écartée des calculs tant que son attribution reste incertaine. Recalculer les faits dérivés concernés. [Accès](../../agent/app/security.py#L62) · [Ingestion](../../agent/app/services/mail_ingest.py#L111) · [Preuves](../../agent/backend/app/services/progress_evidence.py#L109).

À la lecture d’une note, les extraits sont revérifiés et le résumé peut être masqué. Les questions et le bloc d’audit sont retournés séparément. L’historique d’audit reprend les résumés persistés. Vérifier aussi les constats, agrégats, propositions, fichiers et notifications dérivés d’une preuve retirée. Le risque porte sur la réutilisation d’une conclusion périmée. Aucun incident de fuite n’a été établi. [Lecture d’une note](../../agent/backend/app/routers/project_autonomy.py#L62) · [Historique](../../agent/backend/app/routers/project_autonomy.py#L257).

### P0.2 · Le Compagnon peut interpréter une heure de rendez-vous comme une charge

Rejeu isolé des fonctions de lecture de réponse du dépôt, sur données fictives, sans base ni appel au modèle. Le résultat ci-dessous concerne la décision du parseur avant persistance.

| Réponse à la question sur le reste à faire | Résultat observé |
|---|---|
| « Rendez-vous à 14 h. » | 14 heures en attente de validation |
| « Ce n’est pas 12 h. » | 12 heures en attente de validation |
| « 12 h sur le lot câblage. » | 12 heures en attente de validation |
| « Probablement 12 h. » | Hypothèse à confirmer |
| « Il reste 12 h ou 20 h. » | Demande de précision |
| « Je ne sais pas. » | Question ouverte |
| « Il reste 12 h à faire au total. » | 12 heures en attente de validation |

Une valeur unique suffit au parseur. La proposition issue de la réponse cible le total du projet. Le contrôle final exige une décision humaine. Ajouter un contrôle du sens, de la négation, du périmètre, de la date et de l’unité avant de proposer. Une réponse courte « 12 h » reste valable si la question sélectionnée désigne explicitement le total. La lecture automatique des pièces doit également distinguer une charge de lot d’un total. [Extraction](../../agent/backend/app/services/project_autonomy_question_sources.py#L16) · [Interprétation](../../agent/backend/app/services/project_autonomy_dialog.py#L123) · [Proposition](../../agent/backend/app/services/project_autonomy_proposals.py#L400).

### P0.3 · Une réponse enregistrée peut laisser le travail bloqué

La question de conflit documentaire annonce que la réponse fixe la version retenue. « La seconde version » est classée comme déclaration résolue dans le rejeu. Le circuit ne lie pas ce choix à l’identifiant et à l’empreinte d’un fichier. Au passage suivant, deux contenus distincts peuvent encore porter le même nom et le même indice.

Afficher les versions avec leur origine, leur date et les différences utiles. Enregistrer le choix explicite de la pièce et le jeu de versions examiné. Reprendre uniquement les champs concernés. Une troisième version ou un retrait doit rouvrir l’arbitrage. Pour les heures, un refus de proposition doit aussi rendre visible la prochaine étape de la question. [Détection](../../agent/backend/app/services/project_audit_checks.py#L187) · [Réponse](../../agent/backend/app/routers/project_autonomy.py#L594) · [Décision](../../agent/backend/app/services/project_autonomy_proposals.py#L321).

### P0.4 · Les autorisations de lecture et d’exécution doivent suivre le travail

Le suivi dispose d’un bail, d’une révision de politique, d’une vérification après génération et d’un opérateur de lecture limité à l’affaire. La file documentaire emploie son propre opérateur configuré. Elle contrôle ses lots et leurs révisions. Une pause du suivi et une annulation de lot documentaire sont deux commandes distinctes.

Le mode de suivi et le niveau de contact répondent à deux questions différentes. À la création d’un projet actif, le service peut initialiser le mode proposition. Le passage par le mode désactivé initialise le niveau Équilibré. Le dialogue peut préparer une proposition de reste à faire à partir d’une réponse explicite. Pour les nouveaux travaux, vérifier l’autorisation propre à l’opération, y compris quand elle est demandée dans le chat. [Initialisation](../../agent/backend/app/services/project_autonomy.py#L190) · [Niveau de contact](../../agent/backend/app/services/project_autonomy_memory.py#L69) · [Réponse](../../agent/backend/app/routers/project_autonomy.py#L594).

Lier chaque travail délégué à son compte, son projet, son autorisation, son objectif et ses entrées. Vérifier ces éléments à la prise en charge, après génération et avant toute inscription d’une version. Un changement de droits, une pause ou un archivage doit empêcher la prochaine écriture. Une copie déjà créée peut rester isolée avec son reçu. [Suivi](../../agent/backend/app/services/project_autonomy.py#L117) · [Accès du lecteur](../../agent/backend/app/services/progress_evidence.py#L61) · [File documentaire](../../agent/backend/app/services/document_job_worker.py#L63) · [Reprise](../../agent/backend/app/services/document_jobs.py#L263).

### P1.1 · Le portefeuille ignore les résultats à produire

Le catalogue standard contient 11 types de livrables et trois typologies. La base ne contient aucun type enregistré. La sélection par modèle est explicite. Le catalogue des huit trames Office a un autre rôle. Aucune relation générale ne lie un type de livrable à une trame, à un ensemble d’exigences et à une échéance de tâche.

Construire une liste à partir de la commande, du CDC, des décisions, de la typologie confirmée et des fichiers existants. Pour chaque candidat, indiquer l’origine, la raison, le responsable, le vérificateur, la tâche liée, le format et les critères de fin. Distinguer une obligation prouvée, une suggestion de modèle et un fichier déjà disponible. Une validation groupée suffit pour démarrer. [Catalogue](../../agent/backend/app/data/deliverable_catalogue.json#L10) · [Aperçu de sélection](../../agent/backend/app/services/deliverable_catalogue.py#L165) · [Schéma](../../agent/backend/app/project_deliverable_schemas.py#L102).

### P1.2 · Le Compagnon lit les problèmes sans porter la suite

Les audits enregistrent les constats, les différences hebdomadaires et les tendances. Les propositions d’autonomie couvrent le reste à faire et le Gantt. Un scénario peut être comparé automatiquement sur autorisation, puis choisi et validé. Les 17 réglages relevés ne contiennent aucun accord de comparaison automatique. Les plans documentaires et les tâches de préparation ne font pas partie du contrat des propositions.

Créer une suite d’opérations persistante par résultat attendu. Pour chaque résultat, choisir la première opération réalisable avec les données et les droits disponibles. Si une preuve manque, chercher les sources autorisées, préparer le reste, puis poser la seule question qui débloque la suite. Conserver l’action même après lecture du message. [Bilan](../../agent/backend/app/services/project_autonomy_audits.py#L110) · [Anticipation](../../agent/backend/app/services/project_autonomy_anticipation.py#L152) · [Choix du scénario](../../agent/backend/app/routers/project_autonomy.py#L379).

### P1.3 · Une phase inconnue réduit la couverture technique

Les 16 bilans ont une phase inconnue. Dans le dépôt, le contrôle des exigences dépend de la phase. Les tâches en cours peuvent donner études ou fabrication, alors que le projet témoin n’a aucune tâche en cours. Les contrôles généraux restent disponibles. Les vérifications d’exigences doivent aussi partir du livrable demandé et de la présence du CDC. Cette règle évite de solliciter une estimation de phase.

Le moteur CDC accepte un rapprochement tolérant aux espaces et à la casse. Le contrôle d’autonomie cherche la citation brute par inclusion exacte. Sur les 231 exigences, contraintes et fonctions, 37 trouvent une citation brute dans la page référencée. Les 231 retrouvent un passage avec la règle du moteur CDC. Sur AIRB25LTH0806-A, le résultat passe de 36 à 121. Cela établit la présence des passages, sans valider le sens de l’exigence ni sa réalisation. Utiliser la même fonction de localisation et conserver le passage original, la page, la version et les positions. [Moteur CDC](../../agent/backend/app/services/cdc_generation.py#L422) · [Contrôle de phase et de preuve](../../agent/backend/app/services/project_audit_checks.py#L155).

### P1.4 · Le transfert BE laisse une partie du travail au lecteur

Le transfert Markdown versionné reprend les demandes et les preuves. Son générateur réserve deux sections à compléter pour la réponse technique et l’arbitrage. Le mode final vérifie les candidats et les contrôles bloquants. L’analyse des connaissances rapproche les éléments du CDC de faits validés et peut signaler une contradiction. Elle doit alimenter le brouillon en conservant la nature de chaque information.

Pour chaque exigence, produire la demande client, la réponse BE documentée, la preuve, le critère d’acceptation, le responsable et l’arbitrage. Un manque doit rester visible avec l’opération utile. Une exigence prouve une demande. Un essai ou un relevé de réalisation prouve l’exécution. [Transfert](../../agent/backend/app/services/deliveries.py#L16) · [Blocage de la sortie finale](../../agent/backend/app/services/cdc_output.py#L8) · [Analyse des connaissances](../../agent/backend/app/services/project_knowledge_analysis.py#L399).

### P1.5 · Le remplissage Office couvre surtout l’identification

Les huit trames utilisent un dictionnaire de 19 champs. Le catalogue distingue les formats, les cellules et les signets. Le moteur vérifie l’empreinte de la trame, les champs manquants, les protections et le résultat de la copie. Le catalogue exclut les calculs financiers.

| Trame | Portée actuelle |
|---|---|
| TDAO et TDSP | Sept cibles chacun. Offre, affaire, description, client, demandeur, responsable client et trigramme du chef de projet. |
| Offre LT simplifiée | Identification, interlocuteurs, agence et date. |
| CDC de fabrication simple | Numéro d’équipement et coordonnées du chef de projet. |
| Notice d’utilisation | Un signet de désignation. |
| Demande CE | Deux signets pour le code affaire. |
| Enquêtes de satisfaction produit et forfait | Informations de projet et de contact. |

Le contact client unique alimente deux rôles distincts. Le chef de projet peut venir de la fiche ou d’un membre actif. Les avertissements d’archivage doivent bloquer un remplissage autonome. Pour TDAO et TDSP, cinq affaires réunissent code, offre et client, aucune ne réunit aussi les deux informations de contact et de responsabilité nécessaires. Une décision de l’utilisateur peut confirmer qu’une personne occupe deux rôles. [Trames](../../agent/backend/app/data/document_templates.json) · [Valeurs](../../agent/backend/app/services/document_project_values.py#L13) · [Aperçu](../../agent/backend/app/services/document_package_preview.py#L370).

### P1.6 · Le fichier préparé et le livrable ont deux circuits

Le serveur en mode fichiers sur le poste limite sa lecture aux répertoires gérés par affaire. Le Bureau permet la sélection d’un fichier pour un aperçu et une copie. Le lot documentaire exige une source accessible au serveur. Sa publication peut mettre à jour un lien. La version d’un livrable accepte un dépôt, un fichier réseau ou un transfert CDC. Il manque le rattachement direct d’une copie produite par le lot à la version du livrable.

Lier le résultat de préparation à l’affaire, au livrable et à la trame contrôlée. Prévoir une sélection initiale sur le poste avec conservation autorisée d’une copie de référence. Deux livrables peuvent utiliser la même trame. Le brouillon actuel est unique par projet et type de document. Il faut donc isoler les valeurs par livrable et par révision pour éviter d’écraser un choix. [Accès aux fichiers](../../agent/backend/app/services/document_file_access.py#L57) · [Préparation du Bureau](../../agent/web/src/components/ProjectDocumentsPanel.tsx#L78) · [Brouillons](../../agent/backend/app/project_document_models.py#L40) · [Versions](../../agent/backend/app/routers/project_deliverables.py#L111).

### P1.7 · Les tâches et les livrables ne partagent pas une priorité

Le tableau À traiter trie les dates, les échecs d’analyse et les points CDC. Il inclut les lignes parentes. Le tableau de bord compte les tâches terminales. Le cockpit connaît les documents à revoir. Les scénarios Gantt comparent des tâches planifiées à partir du jour courant. Une tâche déjà en retard peut donc rester en dehors de la comparaison automatique.

Sur l’affaire témoin, traiter les 50 échéances dépassées comme un besoin de rapprochement. Rechercher les décisions et les comptes rendus qui attestent l’avancement. Reconstituer les prérequis, isoler les tâches qui conditionnent une remise et proposer un recalcul sur les données confirmées. Afficher les dates prévues et réelles séparément. [À traiter](../../agent/backend/app/routers/operations.py#L23) · [Décompte](../../agent/backend/app/services/project_dashboard.py#L44) · [Comparaison](../../agent/backend/app/services/project_autonomy_scenarios.py#L75).

### P2.1 · Le Compagnon montre surtout ce qui exige une réponse

Le panneau global sélectionne les projets ayant un lot actif, présente le dernier lot pertinent et interroge le serveur toutes les 60 secondes en vue visible, 180 secondes en arrière-plan. Son compteur compte les questions. La conversation de projet expose les propositions, les décisions et la reprise. Un projet avec un fichier prêt et aucune question peut manquer dans le panneau.

Présenter les résultats prêts, les décisions indispensables et les prochaines actions avec un lien direct vers la pièce. Conserver la lecture par compte, le projet épinglé et les brouillons locaux. Une notification doit ouvrir le travail exact et respecter la confidentialité du compte. [Panneau](../../client-qwen/project-companion.js#L345) · [Agrégation](../../agent/backend/app/routers/project_autonomy.py#L495) · [Cartes de décision](../../client-qwen/project-followup.js#L458) · [Notifications](../../lanceur/notifications.py#L41).

### P2.2 · Le suivi sait relancer, mais il lui manque un objectif durable

Les niveaux de sollicitation, les horaires, les reports et les rappels après réunion existent. Le contrôle de relance est local au projet. La recherche d’une réponse documentaire est liée à cette boucle de contact. Une attente libre sans date ni réunion peut rester sans reprise explicite. Le prototype de mémoire personnelle explore le rythme et le silence. Son branchement au suivi de production reste à réaliser.

Le travail autorisé doit continuer pendant le silence. Surveiller la pièce ou l’événement attendu, annuler la relance quand le travail reprend et regrouper les demandes sur l’ensemble des projets du compte. Un report ou un refus doit modifier la suite prévue. [Relances](../../agent/backend/app/services/project_autonomy_solicitations.py#L37) · [Mémoire des questions](../../agent/backend/app/services/project_autonomy_memory.py#L154) · [Prototype](../../recherche/memoire-compagnon/README.md).

### P2.3 · La reprise doit survivre au changement de poste et à la restauration

Les analyses disposent de curseurs, de preuves réutilisables et de contrôles après génération. La file documentaire possède des reçus et des reprises. L’export portable de projet écarte les tables d’autonomie. La sauvegarde complète et l’export d’une seule affaire ont donc des responsabilités différentes.

Conserver l’état de travail, les décisions et les liens vers les fichiers dans la sauvegarde complète. Pour l’export d’une affaire, prévoir un état portable explicite, sans délégation active. À la restauration, réconcilier fichiers et reçus avant reprise, et demander une nouvelle autorisation si le propriétaire ou la destination change. [Archive](../../agent/backend/app/services/project_archive.py#L34) · [Reprise documentaire](../../agent/backend/app/services/document_jobs.py#L246) · [Lecture incrémentale](../../agent/backend/app/services/project_autonomy.py#L381).

## Méthode et limites

- Lecture des sources de travail, comparaison ciblée avec les fichiers du lot 4.0.77 et consultation des réglages de démarrage. La présence d’un code dans le dépôt ne certifie pas son déploiement.
- Requêtes SQLite en lecture seule sur les bases ERP et Brain configurées, et sur la base de recette du Pilote. Les agrégats sont pris par base. Aucun contenu de mail ni extrait client n’est reproduit.
- Pour les bilans, jointure de l’état de suivi avec sa note courante par projet et révision. Pour les questions, filtre sur les projets en mode proposition et les entrées ouvertes. Pour les tâches terminales, exclusion des parents de tâches actives. Pour les citations, rapprochement par affaire, source prête et page référencée.
- Rejeu en mémoire des règles de qualification des questions, de phase, de lecture des heures et de réponse. Les scénarios de réponse emploient des données fictives et un double de la commande de persistance. Les contrôles de citations emploient la règle de recherche du moteur CDC. Les tests existants ont été lus comme références de recette.
- Aucun déploiement, changement de configuration, envoi, traitement de fichier client, génération de modèle ou test visuel. Les documents réels, leurs macros, les résultats des simulations de planning et la qualité des textes générés restent à qualifier sur un environnement isolé.

[Plan de réalisation](Kiara-plan-Compagnon-projets.md) · [Audit précédent de l’autonomie](../../audits/2026-12-12-autonomie-projet/Audit-autonomie-projet.md) · [Plan Timon](Kiara-plan-developpement-Timon.md)
