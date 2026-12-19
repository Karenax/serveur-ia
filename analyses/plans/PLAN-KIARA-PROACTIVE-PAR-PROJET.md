# Kiara proactive — Plan de développement par projet

16 décembre 2026 · **Anticipation et scénarios du lot 7 qualifiés en recette isolée** · Bureau Windows et portail privé

Kiara surveille les affaires choisies, recherche les réponses dans les sources autorisées, pose les questions utiles et prépare des décisions vérifiables. Chaque affaire conserve ses réglages, son historique et ses droits. Les fréquences, seuils et plafonds ci-dessous sont des valeurs de départ à qualifier sur des affaires fictives.

## Point de départ

Le [suivi automatique](../../agent/docs/61_PROJECT_AUTONOMY.md) produit un bilan par affaire. Le [service](../../agent/backend/app/services/project_autonomy.py) gère ses révisions, sa pause et les cycles en arrière-plan. Les [questions](../../agent/backend/app/services/project_autonomy_inputs.py) signalent les informations manquantes. La fiche accueille les [réglages](../../agent/web/src/components/ProjectProgressPanel.tsx). Les [actions de suivi](../../client-qwen/project-followup.js) passent par Conversations.

Conserver les services métier, la revue des jalons, l’historique des bilans et les cinq rubriques du Bureau. Étendre le suivi aux réponses, relances et arbitrages. Voir l’[architecture du Bureau](../../ARCHITECTURE-ACTUELLE.md#projets-et-conversations).

## Deux commandes à intégrer

### Options du projet → Kiara → Niveau de proactivité

Afficher le nom et le numéro de l’affaire à côté du réglage. Présenter quatre choix avec leur effet en langage courant. Un responsable habilité enregistre le choix pour cette affaire depuis Windows ou le portail. Montrer la valeur active aux autres lecteurs autorisés.

| Niveau | Questions par sollicitation | Initiatives de Kiara | Relance ordinaire proposée |
|---|---:|---|---|
| Silencieux | 0 | Actualise le bilan et classe les points à éclaircir. Consultation à la demande. | Aucune |
| Discret | 1 | Regroupe les blocages importants dans un point quotidien. | Après 5 jours ouvrés |
| Équilibré | 3 | Point quotidien, questions importantes et alerte sur un nouveau risque critique. | Après 3 jours ouvrés |
| Soutenu | 5 | Réexamine aussi les sujets de vigilance après un changement significatif. Deux points groupés par jour au maximum, plus les nouvelles alertes critiques. | Après 1 jour ouvré |

- **Valeur initiale proposée** — Équilibré lors d’une nouvelle activation volontaire. Conserver le suivi désactivé par défaut. Pour les affaires déjà suivies, migrer en Silencieux jusqu’au choix du responsable afin de préserver les habitudes de notification.
- **Portée du plafond** — Compter les questions distinctes présentées ensemble pour un projet. Une alerte critique supplémentaire signale le risque et ouvre le détail. Elle ne déclenche aucune série de questions supplémentaire. Les points restants sont consultables à tout moment. Une demande explicite de l’utilisateur permet de poursuivre le dialogue.
- **Priorité** — Trier par gravité, échéance, impact puis ancienneté. Regrouper les questions sur une même décision. Le niveau ne réduit ni la couverture de l’audit ni la visibilité des alertes dans le bilan. Dédupliquer les notifications entre Windows et le web.
- **Relances** — Respecter le calendrier de l’affaire, les plages de sollicitation, les reports explicites et les attentes conditionnelles. Une nouvelle preuve peut résoudre un point avant son rappel. Un changement de niveau recalcule les sollicitations futures sans rafale de rattrapage.
- **Autorisations** — Le mode de suivi détermine les actions permises. Le niveau règle les sollicitations. Passer en Soutenu ne donne aucun droit d’écriture supplémentaire. La pause suspend calculs à venir, publication et relances.

Exemple de recette avec huit questions éligibles de même priorité et un premier point quotidien.

| Niveau | Questions présentées spontanément | Autres questions consultables |
|---|---:|---:|
| Silencieux | 0 | 8 |
| Discret | 1 | 7 |
| Équilibré | 3 | 5 |
| Soutenu | 5 | 3 |

### Conversation du projet → Lancer une analyse

Ouvrir **Conversation du projet** depuis la fiche, puis cliquer sur **Lancer une analyse** dans le fil ou le demander à Kiara. La même commande serveur lance un cycle ponctuel quand le suivi est désactivé. L’ouverture de la fiche ou du fil reste une consultation.

| Situation | Comportement attendu |
|---|---|
| Suivi actif | Demander un cycle maintenant selon les permissions du mode actif. Conserver les prochaines échéances automatiques. |
| Suivi désactivé | Exécuter un cycle ponctuel en observation. Conserver le bilan et les questions consultables. Aucune activation, proposition métier automatique ou relance future. |
| En pause | Expliquer la suspension et proposer « Reprendre » au responsable. La reprise reste une action explicite. |
| Déjà en file ou en cours | Afficher l’état du cycle existant. Un deuxième clic ou une seconde fenêtre rejoint ce cycle. |
| Droits insuffisants, projet clos ou service indisponible | Expliquer la cause, conserver le dernier bilan accessible et proposer la reprise appropriée si elle est permise. |

1. Vérifier côté serveur l’affaire sélectionnée, les droits de pilotage, l’état et la révision. Associer la demande à un cycle unique.
2. Afficher « En attente » puis « Analyse en cours ». L’utilisateur peut continuer à travailler et changer de projet. Le traitement conserve son affaire d’origine.
3. Recontrôler les indicateurs, la fraîcheur, les sources et les échéances. Réutiliser les résultats encore valides. Distinguer pièces éligibles, examinées, ignorées et en échec.
4. Réconcilier les constats avec les questions, réponses et décisions antérieures. Préparer les propositions permises. Revérifier les droits, la version des pièces et la pause avant publication.
5. Afficher l’heure, les changements, les points résolus, les questions et les décisions. Proposer « Voir le bilan » et « Répondre ». Respecter le niveau choisi, y compris en manuel. Une analyse manuelle ne réinitialise aucun compteur de relance.
6. Si la couverture est incomplète, afficher « Analyse partielle » et préciser les éléments non vérifiés. En cas d’échec, conserver le dernier bilan daté et proposer « Réessayer ». Ne jamais conclure que tout va bien à partir d’une absence de données.

## Réalisation et critères de réception

Chaque lot comprend dix tâches principales et huit scénarios de base. Les contrôles complémentaires **P** et **M** qualifient les deux commandes. Chaque scénario se joue avec des données fictives et des résultats attendus définis à l’avance.

### Lot 1 — Mémoire de suivi · P0

Dépend du suivi existant. Livrable attendu — un dossier de suivi persistant par affaire, consultable et restaurable.

**Clôture du lot** — Le service Projets enregistre les questions, versions de
réponse, décisions, reports et réglages par affaire. La recette isolée couvre
la migration avec sauvegarde préalable, la restauration, le cloisonnement,
le retrait de justificatifs, la déduplication et les conflits de révision.
Quinze tests ciblés sont passés, y compris les régressions du suivi existant.
L’envoi des relances, le bouton d’analyse et les options visibles du Bureau
relèvent des lots suivants. [Contrat de suivi et commandes](../../agent/docs/61_PROJECT_AUTONOMY.md#mémoire-des-questions-par-affaire)

| Réf. | Travail à réaliser |
|---|---|
| L1.01 | Enregistrer chaque question avec projet, objet métier, champ recherché, motif, priorité et état. |
| L1.02 | Associer les réponses à leur auteur, date, source et degré de certitude. Distinguer déclaration, fait, hypothèse et décision. |
| L1.03 | Gérer les transitions entre à renseigner, en attente, reporté, à confirmer, à valider, résolu et sans objet. |
| L1.04 | Conserver échéance, condition et motif de relance avec le calendrier du projet. |
| L1.05 | Dédupliquer par affaire, objet et information recherchée, même après reformulation. |
| L1.06 | Rattacher les justificatifs à une version et à un emplacement vérifiables. |
| L1.07 | Réévaluer les réponses après modification, retrait ou réaffectation d’une preuve. |
| L1.08 | Contrôler chaque lecture et écriture. Stocker niveau, mode, pause et révision au niveau du projet. |
| L1.09 | Historiser les arbitrages, motifs, changements de niveau et corrections utiles à la reprise. |
| L1.10 | Préparer migration additive, sauvegarde préalable, retour arrière et restauration des affaires existantes. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T1.01 | Deux projets homonymes → questions, pièces, réglages et rappels isolés. |
| T1.02 | Redémarrage → mêmes états, prochaines échéances et niveaux. |
| T1.03 | Trois analyses du même manque → une seule question ouverte. |
| T1.04 | Report à vendredi → aucune relance avant vendredi. |
| T1.05 | Correction d’une réponse → ancienne version traçable et nouvelle valeur active. |
| T1.06 | Justificatif réaffecté → extrait inaccessible et conclusion réexaminée. |
| T1.07 | Deux réponses simultanées → conflit visible et choix de réconciliation. |
| T1.08 | Migration puis restauration → ancienne affaire lisible, relations conservées et aucun envoi inattendu. |

### Lot 2 — Audits et déclenchement manuel · P0

Dépend du lot 1. Livrable attendu — un même cycle fiable pour les analyses planifiées, événementielles et manuelles.

**Clôture du lot** — Le service Projets planifie les contrôles selon le calendrier
de l'affaire, rapproche les changements lors des passages de suivi et conserve
les cycles et leurs résultats. Le lancement manuel fonctionne aussi en
observation ponctuelle sur une affaire active dont le suivi est désactivé.
La recette des API et du service a couvert la concurrence, le rejeu après
coupure, le changement de jour ou d'heure, la reprise, la pause, les droits et
l'indisponibilité du modèle. La recette a utilisé des bases isolées et un
moteur fictif. Le bouton et les réglages visibles du Bureau relèvent du lot 5.
[Contrat des audits et commandes](../../agent/docs/61_PROJECT_AUTONOMY.md#audits-programmés-et-ponctuels)

| Réf. | Travail à réaliser |
|---|---|
| L2.01 | Enregistrer horaires, fuseau, périmètre et familles d’audits pour chaque projet. |
| L2.02 | Constituer un état initial à l’activation. Étendre la commande manuelle aux analyses ponctuelles. |
| L2.03 | Programmer le contrôle quotidien à 7 h et la revue du lundi à 6 h, horaires modifiables. Fusionner les contrôles redondants. |
| L2.04 | Regrouper les événements proches issus des imports Sage/XProji, mails attribués, documents, réunions publiées et modifications du Gantt. |
| L2.05 | Comparer les versions et les échéances. Réexaminer ce qui change avec le temps, même sans nouvelle pièce. |
| L2.06 | Contrôler les champs requis, responsables, dates, tâches bloquées et fraîcheur des données. |
| L2.07 | Classer les constats en critique, important, vigilance et information. Suivre la résolution séparément. |
| L2.08 | Distinguer les points nouveaux, persistants, aggravés et résolus depuis le précédent bilan comparable. |
| L2.09 | Réutiliser la réservation du traitement, les quotas et la priorité interactive. Gérer concurrence, interruption et reprise. |
| L2.10 | Publier un bilan daté avec origine du cycle, couverture, écarts, questions, sources et limites. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T2.01 | Première activation → un bilan initial et une prochaine échéance. |
| T2.02 | Suivi désactivé → aucun départ automatique, y compris à l’ouverture. |
| T2.03 | Mail attribué à A → réexamen du seul projet A. |
| T2.04 | Import en rafale → une analyse regroupée couvrant les changements. |
| T2.05 | Pièces inchangées mais date dépassée → alerte actualisée sans nouvelle génération inutile. |
| T2.06 | Conversation pendant l’audit → priorité aux requêtes interactives. |
| T2.07 | Modèle indisponible → indicateurs disponibles, couverture partielle explicite et reprise bornée. |
| T2.08 | Pause pendant le calcul → aucune publication tardive et reprise contrôlée. |

### Lot 3 — Dialogue proactif · P0

Dépend des lots 1 et 2. Livrable attendu — Kiara pose les questions prioritaires et exploite des réponses naturelles sans perdre leurs nuances.

**Clôture du lot** — Les points par affaire utilisent les plafonds de 0, 1, 3 ou
5 questions, les plages de sollicitation et les délais de relance. Le dialogue
conserve les réserves, les réponses multiples et les rappels datés ou liés à
une réunion. Les contrôles documentaires ciblent les dates de jalon et le reste
à faire explicites. Le serveur demande un arbitrage en cas de contradiction.
La qualification a passé 66 tests avec des bases isolées et des réponses de
modèle simulées. Le raccord au composeur et l’affichage des notifications
restent au lot 5. [Contrat du dialogue](../../agent/docs/61_PROJECT_AUTONOMY.md#dialogue-et-relances-par-affaire)

| Réf. | Travail à réaliser |
|---|---|
| L3.01 | Définir la voix de Kiara, directe et professionnelle. Faire expliciter les incertitudes et désaccords. |
| L3.02 | Chercher la réponse dans les sources autorisées et décisions en vigueur avant chaque sollicitation. |
| L3.03 | Formuler une question courte avec sa raison, son incidence et le lien vers la preuve ou le champ vide. |
| L3.04 | Appliquer le classement, le plafond et la fréquence du niveau actif au moment de présenter les questions. |
| L3.05 | Proposer date, quantité avec unité, personne, choix rapide, texte libre, report et classement motivé. |
| L3.06 | Rattacher chaque partie d’une réponse aux questions correspondantes. Conserver les conditions et réserves. |
| L3.07 | Demander une précision uniquement sur les éléments ambigus. Accepter « Je ne sais pas ». |
| L3.08 | Résoudre les dates relatives dans le calendrier du projet. Confirmer l’événement si plusieurs réunions correspondent. |
| L3.09 | Présenter les versions contradictoires et demander un arbitrage avant de proposer un changement. |
| L3.10 | Regrouper les relances, vérifier les nouvelles pièces avant envoi et suspendre les sollicitations selon les options. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T3.01 | Réponse explicite déjà documentée → source retrouvée, question évitée. |
| T3.02 | « Normalement vendredi » → date prévisionnelle incertaine, aucune décision ferme. |
| T3.03 | Trois réponses dans une phrase → chaque valeur rejoint son sujet. |
| T3.04 | « Je ne sais pas » → point ouvert et aucune valeur inventée. |
| T3.05 | « Après la réunion » → rappel lié au bon événement ou précision demandée. |
| T3.06 | Réponse contraire au contrat → deux références visibles et arbitrage demandé. |
| T3.07 | Vingt manques en Équilibré → trois questions prioritaires et dix-sept autres accessibles. |
| T3.08 | Changement d’affaire pendant le dialogue → conservation du contexte d’origine, aucun enregistrement sur la nouvelle affaire. |

### Lot 4 — Propositions et validations · P0

Dépend des lots 1 à 3. Livrable attendu — toute opération métier passe par une décision explicite et vérifiable.

**Clôture du lot** — Les réponses et les preuves peuvent produire des
propositions pour les dates de jalon et le reste à faire. Le service prépare
également l’aperçu des tâches, dépendances et affectations du Gantt à partir
de l’instantané serveur. Il conserve les décisions et vérifie l’aperçu,
les données, les justificatifs et les droits avant toute application.
La qualification isolée couvre le rejet, le report, la correction, le
rejeu concurrent, la révocation d’une preuve et le retour arrière
transactionnel. Le raccord des décisions à l’interface relève du lot 5.
[Contrat des propositions](../../agent/docs/61_PROJECT_AUTONOMY.md#propositions-et-décisions-métier)

| Réf. | Travail à réaliser |
|---|---|
| L4.01 | Enregistrer une proposition unique par objet, changement, version et affaire. |
| L4.02 | Identifier la cible et son service responsable, notamment la revue des jalons pour les dates. |
| L4.03 | Présenter valeur actuelle, valeur envisagée, unité et nature de la date. |
| L4.04 | Relier la proposition aux extraits autorisés, à la réponse éventuelle et aux hypothèses. |
| L4.05 | Calculer les impacts par les moteurs de planning et de gestion, sur un aperçu isolé. |
| L4.06 | Vérifier les droits du décideur pour chaque opération. |
| L4.07 | Permettre d’accepter, corriger, refuser ou reporter. Recalculer l’aperçu en cas de correction. |
| L4.08 | Revérifier les versions de la cible, du projet et des preuves juste avant l’application. |
| L4.09 | Appliquer par le service métier, protéger contre le double envoi et signaler les échecs partiels. |
| L4.10 | Conserver décision, auteur, motif, date et résultat. Prévoir la correction des opérations réversibles. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T4.01 | Réponse donnant une date → proposition distincte de la validation du planning. |
| T4.02 | Acceptation → seule la modification prévisualisée est appliquée. |
| T4.03 | Refus motivé → conservation du motif et suppression des répétitions à preuve constante. |
| T4.04 | Cible modifiée entre aperçu et acceptation → nouvel examen obligatoire. |
| T4.05 | Preuve retirée → proposition périmée et extrait masqué. |
| T4.06 | Compte sans habilitation → refus côté serveur. |
| T4.07 | Double clic ou reprise après coupure → une seule application. |
| T4.08 | Simulation Gantt → mêmes dates, marges et dépendances que le moteur de référence. |

### Lot 5 — Interface et notifications · P1

Dépend des lots 1 à 4. La fiche du projet donne accès à sa conversation et aux réglages de suivi. Windows ouvre la fenêtre Conversations du Bureau et le portail ouvre sa page Conversations. Le composeur habituel sert aussi aux analyses, aux questions et aux décisions.

| Réf. | Travail à réaliser |
|---|---|
| L5.01 | Lancer une analyse depuis le fil, par le bouton « Lancer une analyse » ou en le demandant à Kiara. |
| L5.02 | Lire dans le fil le bilan, sa date et les limites de couverture. |
| L5.03 | Recevoir les questions prioritaires et répondre ou demander une relance dans le composeur. |
| L5.04 | Examiner la justification, les sources et les impacts dans le fil. Appliquer la proposition après confirmation explicite. |
| L5.05 | Consulter les bilans datés et ouvrir les sources encore autorisées. |
| L5.06 | Afficher les notifications dans la conversation du projet et synchroniser leur lecture par compte. |
| L5.07 | Ouvrir Conversations sur le bon projet depuis la fiche et choisir un autre projet sans déplacer l’historique ni les brouillons. |
| L5.08 | Intégrer les quatre niveaux dans les options, avec effet chiffré, réglage enregistré, pause et gestion des conflits. |
| L5.09 | Ouvrir le dialogue sur la question choisie dans le contexte du projet et préserver les brouillons. |
| L5.10 | Vérifier clavier, focus, contrastes, annonces des états et mise en page aux trois résolutions. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T5.01 | 1280 × 720 → bouton, niveau et actions de réponse accessibles sans chevauchement. |
| T5.02 | 1920 × 1080 → lecture simultanée du contexte et des actions principales. |
| T5.03 | 2560 × 1440 → textes lisibles et messages correctement dimensionnés. |
| T5.04 | Régler sur Windows puis consulter sur le portail → niveau et état du cycle identiques. |
| T5.05 | Basculer rapidement entre deux projets → aucun contenu résiduel, y compris au retour d’une réponse tardive. |
| T5.06 | Clavier seul → réglage, lancement, décision et retour du focus accessibles. |
| T5.07 | Thèmes clair et sombre → états reconnaissables sans dépendre de la couleur. |
| T5.08 | Projet vide, chargement, erreur ou déconnexion → état explicite et récupération adaptée. |

### Lot 6 — Audits métier approfondis · P1

Dépend des lots 1 à 4. Développement possible en parallèle du lot 5. Livrable attendu — des contrôles adaptés à la phase d’une affaire industrielle.

**Réalisation** — La phase se déduit des jalons ouverts ou bloqués, avec un
secours fondé sur les tâches réellement en cours. Les contrôles et les
questions varient par phase. Les données manquantes et l’incertitude restent
visibles dans le bilan de Conversations. Les éléments sortis du périmètre après
un changement de phase conservent leur historique. Le contrat précise les
sources couvertes et les limites de l’observation.
[Audits métier par phase](../../agent/docs/61_PROJECT_AUTONOMY.md#audits-métier-par-phase)

**Recette isolée** — Les 79 tests d’autonomie couvrent notamment les huit
phases, l’absence d’indices, le changement de phase pendant un cycle, le
cloisonnement, les écarts du Gantt, les droits financiers et le comparatif
hebdomadaire. Deux affaires fictives ont été ouvertes dans Conversations en
configuration Bureau Windows et portail à 1280 × 720, 1920 × 1080 et
2560 × 1440. L’inférence était simulée et aucun déploiement n’a été effectué.

| Réf. | Travail à réaliser |
|---|---|
| L6.01 | Définir les informations requises au lancement, en études, approvisionnement, fabrication, essais, installation, réception et clôture. |
| L6.02 | Examiner dates, dépendances, chemin critique, marges et prérequis avec le Gantt. |
| L6.03 | Rapprocher exigences du cahier des charges, responsables, preuves, essais et dérogations. |
| L6.04 | Comparer budget d’heures, consommation et reste à faire déclaré. Indiquer la fraîcheur des pointages. |
| L6.05 | Contrôler achats, coûts, valorisation et marge prévisionnelle avec les calculateurs ERP et la couverture par flux. |
| L6.06 | Examiner versions des plans, pièces attendues, visas et comptes rendus publiés. |
| L6.07 | Identifier engagements clients et fournisseurs, échéances et réponses parmi les échanges attribués. |
| L6.08 | Relier chaque risque à sa cause, son horizon, son responsable éventuel et son suivi. |
| L6.09 | Vérifier livrables, réserves, procès-verbaux et conditions de clôture. |
| L6.10 | Produire la revue hebdomadaire des écarts, risques croisés, décisions et actions avec références. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T6.01 | Tâche critique sans responsable → question contextualisée et priorisée. |
| T6.02 | Retard d’un prédécesseur → décalage cohérent avec les marges disponibles. |
| T6.03 | Exigence sans justificatif → statut à démontrer. |
| T6.04 | Budget 100 h, consommé 84 h, reste 32 h → prévision 116 h et dépassement 16 h. |
| T6.05 | Coûts partiels ou import incomplet → limites visibles et valeurs inconnues préservées. |
| T6.06 | Deux versions incompatibles d’un plan → sources et conflit identifiés. |
| T6.07 | Engagement fournisseur échu → alerte, recherche d’une réponse et projet de relance. |
| T6.08 | Clôture avec réserves ouvertes → liste des réserves et décision humaine demandée. |

### Lot 7 — Anticipation et autonomie encadrée · P2

Dépend des lots 1 à 6. Livrable attendu — des scénarios comparables et une exécution limitée aux autorisations accordées.

**Réalisation** — Les tendances proviennent de quatre bilans hebdomadaires
comparables. Le fil présente leurs références, puis des variantes calculées
sur un même planning. Le choix crée une proposition et le Gantt applique
uniquement l’aperçu explicitement confirmé. L’autorisation révocable porte
sur la préparation de scénarios pour une affaire. Les préférences et le bilan
de clôture restent consultables dans la conversation.
[Anticipation et scénarios](../../agent/docs/61_PROJECT_AUTONOMY.md#anticiper-et-comparer-des-scénarios)

**Recette isolée** — Les 84 tests d’autonomie couvrent les signaux sur
quatre semaines, les variantes Gantt, le cloisonnement des autorisations,
la révocation avant application, les préférences et la réouverture.
Le portail et la configuration Bureau Windows ont vérifié le parcours
Conversations à 1280 × 720, 1920 × 1080 et 2560 × 1440 avec un catalogue
de modèles vide. Aucun déploiement n’a été effectué.

| Réf. | Travail à réaliser |
|---|---|
| L7.01 | Suivre les tendances sur des historiques de même périmètre et de qualité connue. |
| L7.02 | Repérer reports successifs, baisse des marges, hausse du reste à faire et silences fournisseurs. |
| L7.03 | Préparer les prévisions à terminaison avec hypothèses, limites et données manquantes. |
| L7.04 | Qualifier impact, horizon et probabilité lorsque les observations le permettent. |
| L7.05 | Simuler report, renfort et réorganisation à partir du même état initial. |
| L7.06 | Présenter ordre des actions, responsables pressentis, charges, contraintes et validations requises. |
| L7.07 | Définir les autorisations permanentes par affaire et action interne, avec auteur et révocation. |
| L7.08 | Revérifier les permissions au départ et avant chaque effet. Arrêter les opérations révoquées. |
| L7.09 | Tenir compte des corrections explicites dans l’affaire, en gardant les préférences consultables et modifiables. |
| L7.10 | Produire un bilan de clôture avec écarts, décisions utiles et enseignements propres à l’affaire. |

| Test | Mise en situation → résultat exigé |
|---|---|
| T7.01 | Quatre semaines de dérive préparée → signal avant le dépassement et indicateurs cités. |
| T7.02 | Historique insuffisant → incertitude explicitée, précision demandée si utile. |
| T7.03 | Trois scénarios → mêmes données initiales et contraintes explicites. |
| T7.04 | Comparaison au Gantt → dates et dépendances reproductibles. |
| T7.05 | Autorisation sur A → aucune extension à B, même en Soutenu. |
| T7.06 | Révocation pendant le traitement → aucun nouvel effet après révocation. |
| T7.07 | Refus motivés répétés → préférence prise en compte dans cette seule affaire. |
| T7.08 | Clôture puis réouverture → historique disponible, reprise maîtrisée et droits revérifiés. |

## Recette complémentaire des deux commandes

| Test | Mise en situation → résultat exigé |
|---|---|
| P01 | Huit questions éligibles dans chacun des quatre niveaux → respectivement 0, 1, 3 et 5 présentées, huit consultables à chaque fois. |
| P02 | Même jeu de données aux quatre niveaux → mêmes anomalies et calculs, fréquence et priorités de sollicitation conformes au tableau. |
| P03 | Passer de Soutenu à Silencieux avant un rappel → envoi suspendu, historique conservé. Revenir en Équilibré → aucun rattrapage massif. |
| P04 | Passer en Soutenu avec une question reportée → maintien de la date choisie et des exigences de validation. |
| P05 | Deux responsables changent le niveau simultanément → détection du conflit. Le réglage d’une autre affaire reste indépendant. |
| P06 | Simuler une semaine ouvrée avec alerte critique répétée → fréquence des points et délais de relance respectés, alerte dédupliquée. |
| M01 | Lancer sur A avec suivi actif → progression visible puis bilan de A, prochaine analyse planifiée conservée. |
| M02 | Lancer sur B avec suivi désactivé → un bilan ponctuel, aucune activation et aucune relance ultérieure. |
| M03 | Clic simultané Windows et portail pendant un départ automatique → un seul cycle, un seul bilan et une seule série de questions. |
| M04 | Projet en pause, clos ou compte en lecture seule → commande expliquée et refus vérifié côté serveur. |
| M05 | Lancer sur A puis ouvrir B et revenir sur A → résultat uniquement dans A, aucune perte de progression. |
| M06 | Source indisponible puis coupure et nouvelle tentative → couverture partielle indiquée, reprise sans doublon et dernier bilan valide accessible. |

## Décisions réservées à l’utilisateur

| Situation | Ce que Kiara prépare | Validation attendue |
|---|---|---|
| Mise en service d’une affaire | Mode, niveau, calendrier, périmètre et destinataires autorisés | Le responsable choisit les réglages et peut suspendre le suivi. |
| Information manquante | Question, sources et réponses possibles | Répondre, préciser, différer ou classer. Une réponse seule ne modifie aucun champ officiel. |
| Planning et affectations | Aperçu des tâches, responsables, dates, types de date, dépendances et impacts | Confirmer la modification dans le service métier concerné. |
| Heures et finances | Valeurs avant/après, incidences et hypothèses | Valider toute modification du reste à faire, du budget ou tout engagement financier. |
| Communication et documents | Brouillon, destinataires, pièces jointes ou version à publier | Relire et confirmer chaque envoi extérieur ou publication. |
| Exigences, livrables et clôture | Justificatifs, visas, réserves et conséquences | Décider de la validation, de la dérogation, de la suppression ou de la clôture. |

Kiara peut actualiser son bilan, rechercher des justificatifs, gérer ses questions et rappels et préparer des brouillons dans les limites du mode choisi. Une autorisation permanente d’action interne doit être explicite et révocable. Les validations métier du tableau restent obligatoires à tous les niveaux.

## Qualification transversale et ordre de livraison

| Étape | Lots | Condition de sortie |
|---|---|---|
| A — Surveillance | 1 et 2 | Reprise après incident, cloisonnement et cycle manuel vérifiés au niveau du service. |
| B — Assistance | 3 et 4 | Réponses nuancées, plafonds et décisions vérifiés sur scénarios contrôlés. |
| C — Usage quotidien | 5 et 6 | Recette P01 à M06 sur les deux clients, trois résolutions et contrôles métier vérifiés. |
| D — Anticipation | 7 | Scénarios reproductibles, révocation effective et qualification de bout en bout. |

**Données de recette** — Préparer dix affaires fictives couvrant situation maîtrisée, dossier incomplet, retard critique, dérive budgétaire, pièces contradictoires, attente client, pause, clôture, droits restreints et forte volumétrie. Définir les constats attendus avant les essais et rejouer les cas sur le modèle local réel.

**Résistance** — Simuler redémarrage brutal, indisponibilité du modèle, import interrompu, concurrence entre postes, retrait de pièce, changement des droits, changement rapide de projet, arrivée massive de pièces, consigne indésirable dans un document, restauration de sauvegarde, pause des traitements et exécution prolongée sur plusieurs affaires. Traiter le texte des sources comme des données. Recontrôler l’accès aux extraits avant affichage, y compris dans l’historique.

**Ressources** — Conserver Qwen local via Strata et EG2 disponible sur la Quadro P2200. Mesurer la latence des conversations sur un même jeu de demandes avec puis sans audit. Réutiliser les plafonds de calcul du suivi et limiter les journaux et fichiers temporaires aux besoins de diagnostic.

**Objectifs proposés** — Zéro fuite entre affaires, perte de réponse, double application, relance prématurée, modification ou envoi non autorisé. Résultats exacts sur les calculs de référence. Sur le jeu préparé, retrouver tous les cas critiques et au moins 95 % des autres anomalies. Faire évaluer la pertinence des questions par un responsable avec une cible de 90 %. Viser une augmentation inférieure à 10 % du temps de réponse interactif médian à charge comparable.

**Vérifications avant livraison** — Pour chaque étape, examiner les changements et exécuter les contrôles ciblés du service, puis les tests UI partagés lorsque l’interface est concernée. Vérifier les parcours existants, les états vides et les erreurs. Appliquer la [procédure de promotion](../../audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production) lors d’une publication demandée. La mise à jour du Bureau Pilote et la promotion en production relèvent de demandes distinctes.

### Candidat de recette 4.0.62

Deux audits ont utilisé Qwen4 déjà chargé, sur deux affaires fictives en
phases Études et Fabrication. Chaque bilan a cité sa propre pièce. Le portail
compilé et la configuration Bureau sous Chromium ont présenté les trois
scénarios dans la conversation. Le planning a changé après la confirmation
finale et la comparaison a disparu au changement d’affaire. Le parcours a
été vérifié en 720p, 1080p et 1440p. Les 84 tests serveur et 69 tests des
composants web sont passés, ainsi que les tests du Correcteur en réponse
progressive, de la récupération de conversation et des réglages de réflexion.
Les 161 tests de la suite de navigation préalable à la publication sont
également passés.

Le paquet serveur et portail
(`installation-kiara/versions/4.0.62-recette/serveur/kiara-server-sources.zip`,
paquet de publication local ignoré par Git)
contient les 77 fichiers du portail compilé et les sources du suivi. Son
SHA-256 est `eb9f142505f52a6e01a5d741a41b27632b9d46413beb0b32d055d7144f5b85d`.
Le lot Windows (`installation-kiara/lots/4.0.62`, paquet de publication local
ignoré par Git) contient l’installateur
et le manifeste de distribution signé. Les trois exécutables extraits
correspondent à la compilation. Le portail et WebView2 ont passé les
contrôles des 24 vues, des 16 anciennes adresses, de Plus, du cadran et de
l’ouverture d’une source citée à partir du bilan. Le portail candidat
a également passé ces contrôles en session authentifiée. Les deux appels
au modèle ont couvert le parcours fonctionnel.
La mesure de latence et le jeu complet d’affaires fictives restent à exécuter.

Le point de retour Windows utilise
l’installateur 4.0.60 (`installation-kiara/lots/4.0.60/Kiara_4.0.60_x64-setup.exe`,
paquet de publication local ignoré par Git),
dont l’empreinte correspond au contrôle du lot 4.0.61. Le retour serveur
utilise la base 4.0.56 corrigée. La sauvegarde des projets du 16 décembre a
été vérifiée avant la bascule.
