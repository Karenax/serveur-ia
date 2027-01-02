# Suivi automatique d'une affaire

Le point d'avancement est un **bilan dérivé de projet**, pas une mise à jour des notes humaines ni une modification du planning. Il associe les indicateurs calculés par le cockpit à des extraits de pièces primaires encore attribuées à l'affaire. Un lien Brain partagé n'est pas à lui seul une autorisation de lecture.

## Analyse et dialogue

Une fois les extraits vérifiés, le modèle local rapproche les faits du projet en
réflexion élevée, même sans pièce jointe. Kiara laisse Strata générer jusqu’à
la fin naturelle de la réponse ou l’épuisement du contexte restant. Le flux
est lu progressivement. Seule la réponse finale complète est conservée. Il peut poser une question si la réponse
change son appréciation. Sa lecture est une interprétation, jamais une preuve.
La synthèse est masquée dès qu’une pièce citée perd son rattachement.

Dans Conversations, le modèle local reçoit le bilan daté de l’affaire, les extraits
encore accessibles et les dernières réponses consignées. La discussion reste
libre. Pour inscrire une réponse dans le suivi ou programmer un rappel, ouvrir
**Suivi du projet**. Les modifications du planning demandent une validation.

## Modes

> **Dépôt de travail en politique 11.** Les règles ci-dessous décrivent le HEAD `8e67e32`, non promu. La Production 4.0.80 et les versions antérieures peuvent conserver le comportement précédent. Voir la [note de migration](../../analyses/plans/Kiara-migration-jalons-politique-11.md).

- **Désactivé** sur choix explicite. Les nouveaux projets actifs, y compris les imports, démarrent en mode **Observation et propositions** lorsque le service est disponible.
- **Observation** : observe les écarts, actualise un bilan et signale les informations manquantes.
- **Propositions** : même bilan, avec préparation de propositions sur le reste à faire chiffré et les changements Gantt autorisés. En politique 11, les dates de jalon ne sont plus extraites ni proposées ; les retards, blocages et absences de responsable restent des constats. Toute écriture métier exige une validation explicite.
- **Pause** : empêche de réserver de nouveaux passages et de publier le résultat du passage en cours. Un calcul local déjà admis peut finir ; le moteur n'est pas préempté. La reprise conserve les lots déjà consignés et relit les preuves.

Un responsable ayant l'écriture sur l'affaire change ces réglages. Le serveur compare une révision ; une ancienne fenêtre reçoit un conflit plutôt que d'écraser la décision courante. Une lecture, un retour dans l'onglet ou le rechargement du navigateur ne démarre pas d'analyse.

Le déploiement réutilise le groupe de traitements `knowledge`, le service Projets et la passerelle existants. `start_workers: false`, un groupe `knowledge` absent de la sélection, ou `autonomy_enabled: false` dans le fichier de configuration du service arrêtent le traitement correspondant. `KIARA_PROJECT_AUTONOMY_ENABLED=0` est la surcharge du lanceur ; aucune de ces options ne remplace le choix de chaque projet.

## Observation et analyse

Le bilan prend les heures, échéances et tâches à leurs services canoniques. Les heures de travail, la charge commerciale et les budgets ne relèvent pas du modèle. La version d'une note n'avance que si le contenu change. L'import qui modifie réellement un instantané réveille la vérification ; le serveur contrôle également l'état par projet toutes les 45 secondes environ lorsque l'affaire a un bilan et dispose d'un tour. La cadence n'est pas un SLA. Une nouvelle preuve, un retrait, un changement de chantier ou des informations opérationnelles peuvent modifier le contenu. Aucun changement de preuve ne demande une nouvelle génération sur une preuve déjà examinée avec les mêmes cibles et le même mode.

Pour l’extraction, le modèle lit des passages locaux sans outils, contexte privé, détail de pointages individuels ni agrégats financiers. Il sélectionne des citations exactes. Le serveur vérifie l’extrait, sa nature, le projet et la version avant de l’utiliser. La synthèse rapproche les citations retenues des indicateurs de l’affaire. Les catégories du bilan sont des sélections de Kiara. Les corps de texte et les embeddings de cette note restent hors de Brain.

L’inventaire parcourt les pièces accessibles par pages. Les pièces longues sont lues en sections numérotées. Le suivi enregistre les sélections vérifiées par section et réutilise celles dont la source, la révision et les paramètres sont toujours valides. Le worker parcourt quatre pages par famille et par créneau et persiste son curseur. Il revérifie les métadonnées et les droits en fin d’inventaire. La couverture comptabilise les lectures terminées et signale les extraits vérifiés qui dépassent la place disponible dans le bilan. Le bilan conserve une sélection de citations courtes. L’absence de passerelle locale laisse les indicateurs déterministes disponibles.

## Audits programmés et ponctuels

L'activation crée un audit initial. Par défaut, le contrôle quotidien est prévu
à 7 h et la revue hebdomadaire le lundi à 6 h, heure de Paris. Les horaires, le
jour, le fuseau et les familles Planning, Exploitation et Documents se règlent
par affaire. Le fuseau de Paris et UTC sont disponibles sur le serveur Windows
sans base IANA additionnelle. Les autres fuseaux dépendent des données du serveur.
Un créneau répété au changement d'heure compte une fois. Au redémarrage, seuls
les derniers créneaux atteints sont repris et regroupés.

Le relevé des modifications rapproche les indicateurs ERP, les échéances et les
révisions des pièces admissibles. Une arrivée de pièces, un import ou une
modification de planning se retrouve ainsi au prochain passage. Le réveil XProji
accélère le contrôle. Plusieurs changements saisis entre deux passages sont
regroupés. Un constat de retard peut changer à minuit avec des pièces identiques.
Les passages de modèle déjà vérifiés sont réutilisés tant que leurs entrées
restent valides. Ce cycle utilise une revue bornée des pièces. Les audits métier
approfondis appartiennent au lot 6 du plan.

Les commandes utilisent le préfixe `/api/v1/projects/{project_id}/autonomy`.

- `GET /schedule` lit les réglages et les prochaines échéances. `PUT /schedule`
  accepte leur révision et les nouveaux horaires, familles et fuseau.
- `POST /refresh` demande un cycle avec la révision du suivi. Le client peut
  fournir un `request_id` stable pour retrouver le même cycle après une coupure.
  Deux demandes simultanées rejoignent le cycle en cours. Un projet actif dont
  le suivi est désactivé reçoit un bilan ponctuel en observation. Le mode, les
  échéances planifiées et les règles de validation restent indépendants.
- `GET /audits` retourne l'historique paginé. `GET /audits/{audit_id}` ouvre
  la révision du bilan avec les sources encore autorisées. La lecture du suivi
  inclut également l'audit courant ou le dernier résultat.

Une pause, un projet clos, une habilitation de lecture ou un service arrêté
empêche une nouvelle demande. Pendant le cycle, les droits et la réservation
sont revérifiés avant publication. Le résultat indique les raisons du
déclenchement, la couverture et l'évolution des constats. Si le modèle local
est indisponible, les contrôles métier disponibles donnent un bilan partiel.
Le suivi actif peut compléter l'analyse lors d'un passage ultérieur. Une analyse
ponctuelle s'arrête après son bilan. Le panneau Projet affiche l’avancement de
la lecture. Le bouton **Reprendre l’analyse** demande un nouveau passage lorsque
le modèle redevient disponible.

## Ressources et conservation

- Le bail initial dure 120 secondes. Les fragments utiles et la progression confirmée par le moteur le renouvellent. Un processus qui a perdu son bail ne peut plus publier. Les décisions candidates et l’avancement du lot sont enregistrés ensemble.
- L’admission attend 30 secondes sans activité IA Agent et une file locale vide. Une conversation qui arrive interrompt l’extraction ou la synthèse en cours. Les passages déjà vérifiés restent acquis. Les autres applications du poste ne sont pas observées.
- Parmi les affaires admissibles, le moteur sert d’abord celle dont le dernier créneau remonte le plus loin, en tenant compte des créneaux des dernières 24 heures. Il n’y a plus de quota horaire bloquant. Trois indisponibilités successives suspendent les appels pendant 15 minutes. Un contenu inutilisable est réessayé une fois par lot, puis marqué partiel.
- Les notes, réglages, observations, curseurs et reçus sont dans les tables `project_autonomy_*`. Leur installation est additive avec sauvegarde préalable de l'ERP existant. Les versions et leur contenu ne sont pas réinjectés dans Brain et sont exclus des archives portables de projet. Le contrôle n'est pas transporté lors d'un import.
- Même dans l'historique, les blocs dont la source a été retirée, réaffectée ou révisée sont masqués. Une note historique n'atteste pas l'état courant. Une synthèse précédente qui reste autorisée est gardée pendant l'analyse ou en cas d'erreur.

Les tests isolés `agent/tests/test_project_autonomy.py`, `agent/tests/test_worker_groups_xproji.py`, `lanceur/test_agent_inference.py` et les contrôles ciblés du service Projets vérifient les contrats. Les résultats d'un moteur fictif ne certifient ni la qualité du modèle réellement chargé ni la latence du serveur de production.

## Mémoire des questions par affaire

Chaque cycle rapproche les questions détectées du registre ERP. La clé identifie
l'information cherchée et, le cas échéant, l’objet concerné. Les réponses et
les changements d'état sont conservés par révision. Une réponse ou une décision
consignée dans le registre ne modifie aucun champ métier.

Sous `/api/v1/projects/{project_id}/autonomy` :

- `GET /questions` retourne la liste paginée. `GET /questions/{key}/history`
  affiche les versions avec leurs auteurs et leurs dates.
- `PUT /questions/{key}` permet à un responsable habilité de préciser l’état, la
  réponse et sa nature, les pièces, le motif ou la condition de reprise. Un
  report enregistre un horodatage avec décalage. Un changement concurrent exige
  une actualisation.
- `PUT /proactivity` enregistre le niveau et sa révision. La première activation
  utilise Équilibré par défaut. Les suivis hérités sans choix explicite exposent
  Silencieux. La programmation des sollicitations et les options du Bureau
  relèvent des lots suivants.

La lecture revérifie les pièces dans l'affaire courante, y compris pour
l’historique. Une réponse dont le justificatif est retiré ou révisé passe à
confirmer. La sauvegarde ERP inclut le registre et ses révisions. Le démarrage
crée ces tables après une sauvegarde si elles manquent dans une base existante.
Les archives portables restent régies par la politique du suivi automatique.

## Dialogue et relances par affaire

| Niveau | Questions par point | Fréquence et relance ordinaire |
|---|---:|---|
| Silencieux | 0 | Consultation à la demande |
| Discret | 1 | Un point quotidien sur les sujets importants, relance après 5 jours ouvrés |
| Équilibré | 3 | Un point quotidien et les nouvelles alertes critiques, relance après 3 jours ouvrés |
| Soutenu | 5 | Jusqu’à deux points quotidiens si des sujets restent éligibles, relance après 1 jour ouvré |

Kiara donne la priorité aux rappels demandés, puis trie les questions par gravité,
échéance, impact et ancienneté. Les retards, les blocages et les absences de responsable
figurent dans le bilan avec les dates, les écarts et les causes connues.
Ils ne déclenchent aucune question automatique. Les anciens points de ce
type sont archivés avec leurs réponses et leur historique.
Les points sont persistés par affaire. Le serveur applique la pause,
le niveau et la plage de sollicitation du projet. Par défaut, la plage est
de 8 h à 18 h, du lundi au vendredi. Les reports explicites prévalent sur
la fréquence ordinaire. Une indisponibilité prolongée ne crée pas de points
de rattrapage.

Avant de poser une question pour laquelle le serveur sait extraire une réponse
explicite, il vérifie les pièces admissibles du projet. Cette extraction couvre
le reste à faire chiffré. Une contradiction est présentée avec ses références.
Les décisions officielles restent dans les services métier.

- `GET /questions` expose les questions, y compris celles hors du dernier
  point, avec le format attendu et les actions disponibles.
- `GET /dialog/solicitations` retourne les points et alertes internes ainsi que
  leur état actif. Windows et le portail pourront lire les mêmes identifiants.
- `POST /dialog/reply` reçoit le texte, l’identifiant du projet et les clés et
  révisions des questions. Une réponse peut couvrir plusieurs questions.
  Le modèle local propose uniquement des fragments exacts du texte pour les
  rattacher. Une réponse ciblée ou numérotée fonctionne aussi sans le modèle.
  Le serveur conserve les incertitudes et demande une précision si l’association
  ou la date reste ambiguë. Le projet et les révisions sont contrôlés de nouveau
  avant l’enregistrement.
- Un rappel daté est interprété dans le fuseau de l’affaire. Un rappel lié à une
  réunion est éligible au premier créneau après sa date enregistrée. Plusieurs
  réunions possibles déclenchent un choix. Le serveur relit la date et
  l’appartenance de la réunion avant le rappel.

Le raccord au composeur et les notifications système restent hors de ce
panneau et relèvent du lot 5. Les validations de changements métier relèvent du
lot 4.

## Propositions et décisions métier

Une réponse chiffrée sur le reste à faire peut produire une proposition liée
à la révision de la réponse. Le serveur peut aussi préparer des changements
sur les tâches, les dépendances et les affectations du Gantt.

L’aperçu indique le champ, la valeur actuelle, la valeur proposée, le motif et
les justificatifs consultables. Pour les heures, il montre la prévision à
terminaison et l’écart au budget si les entrées sont connues. Une prévision
ventilée existante utilise le circuit détaillé par lot. Pour le Gantt, le
moteur calcule les dates, les marges, les dépendances et les affectations. Les opérations financières suivent leurs
circuits métier. Les lots trop grands pour un aperçu complet doivent être
divisés avant décision.

Les commandes utilisent le préfixe `/api/v1/projects/{project_id}/autonomy`.

- `POST /proposals` prépare un aperçu. `GET /proposals` et
  `GET /proposals/{id}` lisent les propositions.
- `POST /proposals/{id}/decision` accepte, refuse ou reporte. La décision
  transmet la révision et l’empreinte de l’aperçu affiché. Le refus exige un
  motif, le report une date future.
- `POST /proposals/{id}/correction` prépare une proposition de remplacement à valider.
  `GET /proposals/{id}/history` expose les décisions et leur auteur.
- `POST /proposals/{id}/reversal` prépare le rétablissement de la valeur
  précédente pour les heures lorsque l’état le permet.
  Le Gantt conserve son propre aperçu d’annulation.

La validation recharge les données et les preuves, compare l’aperçu et vérifie
les droits d’écriture dans la transaction ERP. Le service métier applique le
changement et le registre enregistre la décision dans la même transaction.
Une répétition de la validation rend le même résultat. Une valeur ou une preuve
modifiée exige un nouvel aperçu.

## Suivi dans Conversations

Sur Windows et le portail privé, **Conversation du projet** ouvre la conversation
habituelle de l’affaire. Le sélecteur **Projet** retrouve la conversation de
chaque affaire avec son historique et son brouillon. La fiche héberge le mode,
la pause et le niveau de proactivité.

Le **compagnon** reprend le suivi dans une pastille discrète **Suivi** ancrée au
Bureau. Il ne mélange jamais deux affaires : un seul projet est épinglé, et
l’en-tête permet d’en changer lorsque plusieurs sont suivis. Son badge compte
les questions encore actionnables sur l’appareil, sans les alertes ni les
propositions à valider. **Réduire en icône** replie le panneau sans le fermer
ni quitter le Bureau ; l’icône rouvre le même projet, son fil et son brouillon.
Les questions forment une liste, avec le contexte replié et un seul composeur
ouvert. Si l’association ou la date d’une réponse reste ambiguë, une précision
est demandée et la question, le brouillon et le focus sont conservés. Aucune
fenêtre ni notification système n’est ouverte par le compagnon.

Le fil présente les questions et alertes de l’affaire. La lecture d’une
notification est enregistrée par compte et synchronisée entre les clients.
**Questions du projet** affiche un point à la fois, avec une liste par sujet.
**Répondre** rattache le message à la question affichée. Échap quitte la réponse
sans effacer le brouillon. **Me le rappeler** propose une date et une heure.
**Sans objet** demande un motif avant de classer la question. Les propositions
affichent leur motif, leurs sources et leur aperçu. **Confirmer et appliquer**
envoie la décision à partir de la révision et de l’empreinte affichées.

**Lancer une analyse** transmet une demande au serveur. Si le modèle est
indisponible, le fil indique l’attente pour les étapes qui en ont besoin.
La saisie d’une réponse, le report et la validation d’un aperçu existant
restent accessibles tant que le service Projets est joignable.

## Audits métier par phase

Chaque cycle consulte les étiquettes des tâches en cours pour reconnaître
les phases Études et Fabrication. Si les indications manquent ou se contredisent,
la phase reste inconnue sans solliciter l'utilisateur.

| Phase | Priorités du contrôle |
|---|---|
| Lancement | Périmètre, cahier des charges et revue publiée |
| Études | Exigences à démontrer, versions des pièces et visas |
| Approvisionnement | Réceptions attendues, achats et couverture des imports |
| Fabrication | Approvisionnements, pièces et visas, prévision d’heures |
| Essais | Critères d’acceptation, preuves et visas |
| Installation | Conditions de passage, engagements de livraison et charge |
| Réception | Procès-verbal, visas, réserves et livraisons ouvertes |
| Clôture | Réserves, procès-verbal, écarts et couverture de la valorisation |

Le Gantt fournit les dates calculées, les dépendances et les marges lorsqu’un
planning exploitable existe. Les heures à terminaison utilisent les heures
consommées sur un flux complet et un reste à faire déclaré. La valorisation
courante provient des calculateurs ERP et reste accessible aux rôles autorisés.
Les bilans partagés et historiques conservent la couverture des flux sans
montants financiers.

Une échéance fournisseur ou client échue est signalée à partir d’une ligne
ERP ouverte et datée. Kiara recherche la référence dans les échanges attribués
à l’affaire, dans la limite des sources examinées. La présence de la référence
est un indice à relire. Le brouillon de relance reste dans le bilan. Les
réserves et visas détectés nécessitent une décision humaine.

La revue hebdomadaire compare les constats avec le précédent bilan hebdomadaire.
Les points d’une phase quittée restent dans la mémoire de l’affaire. Leur
sortie du périmètre est distinguée d’une résolution. Un changement de phase
pendant l’analyse force une réconciliation avant publication.

La couverture dépend des exigences, preuves, visas et données ERP déjà
structurés. Un document non rattaché, une dérogation en texte libre ou une
réserve non enregistrée ne peut pas établir à lui seul un résultat de contrôle.

## Anticiper et comparer des scénarios

Dans **Conversation du projet**, demander **Risques à venir** ou **Comparer les
scénarios**. Kiara rapproche les quatre dernières semaines consécutives du même
projet, de la même phase et des mêmes familles d’audit. Le bilan cite les dates
et valeurs comparées. Une prévision d’heures exige un budget stable, des
pointages à jour et un reste à faire déclaré. L’horizon suppose que le rythme
observé se poursuit. Les reports, marges et réceptions fournisseurs utilisent
leurs propres données. Une série incomplète reste signalée comme telle.

Le report de cinq jours ouvrés, le partage de charge avec un renfort et la
réaffectation repartent du même instantané Gantt. Chaque variante indique les
dates, la marge, la surcharge et l’affectation envisagée. Le renfort maintient
la durée et exige une ressource active de même rôle, disponible sur les jours
concernés. La compétence réelle reste à confirmer. Une variante incompatible
ou un planning trop volumineux affiche la raison de son indisponibilité.

**Examiner le scénario** crée un aperçu métier. **Confirmer et appliquer**
déclenche le circuit de décision du Gantt. Le serveur compare à nouveau
l’instantané, les opérations et les habilitations sous verrou. Un changement
de planning impose une nouvelle comparaison.

Les **Réglages des scénarios** dans le fil permettent d’autoriser et de
révoquer la préparation automatique de comparaisons pour cette affaire.
Les modifications conservent leur auteur et leur date. L’application continue
d’exiger une confirmation. Une révocation invalide les aperçus issus de cette
autorisation avant application. Après des refus répétés, Kiara suggère de
proposer ce choix en dernier. Le responsable peut modifier cette préférence.

La clôture conserve un bilan des décisions et des points de vigilance.
La fermeture et la réouverture renouvellent la révision du planning et
l’autorisation de préparation. Le bilan reste consultable avec la demande
**Bilan de clôture** et une nouvelle comparaison exige un projet actif.

Les routes sous `/api/v1/projects/{project_id}/autonomy` exposent
`GET /anticipation` pour les tendances et le bilan de clôture,
`GET /anticipation/scenarios` pour une comparaison à la demande et
`POST /anticipation/scenarios` pour préparer l’aperçu d’un choix.
`PUT /anticipation/settings` enregistre une autorisation ou une préférence
avec la révision du réglage. Le circuit `/proposals/{id}/decision` applique
la décision confirmée.

### Lecture d’un cahier des charges et provenance

La route `POST /api/v1/projects/{project_id}/cdc/ai-generate` parcourt le texte
par lots recouvrants. Le service associe chaque proposition à un passage de
l’original et enregistre le lot de propositions en une transaction. Une erreur
d’inférence indique le numéro du lot interrompu et annule cette écriture.
Une réponse réussie indique les caractères et lots lus dans `coverage`.
La revue métier porte aussi sur le sens des conditions, des dates et des annulations.

Les améliorations de lecture s’appliquent aux nouveaux mails et documents. La préparation concernant l’historique est close.

## Synthèse automatique du dossier

La synthèse de dossier présente le contenu des pièces déposées dans le dossier
d’une affaire. Elle ne remplace ni le point d’avancement, ni un audit, ni une
décision. C’est une lecture descriptive du dossier, sans planning et sans
écriture métier. Elle reprend le suivi ERP courant comme contexte de situation,
sans recalculer la charge ni produire un nouveau bilan.

### Sources lues

Le planificateur relit chaque dossier après un scan complet, puis la synthèse
suit dans un second fil. Elle ne relit jamais le dossier lui-même. Elle reprend
le manifeste complet du cache privé et les textes déjà extraits par le scan.
Elle y ajoute trois sources complémentaires, limitées à l’affaire et à son
propriétaire.

- Les sources Brain encore courantes de l’affaire. Elles passent les règles
  d’accès habituelles et sont écartées si elles viennent du dossier lui-même,
  d’une autre affaire, d’un état remplacé, d’une origine privée ou d’une
  attribution explicitement incertaine.
- Les connaissances validées du même Brain. Aucun brouillon, aucune proposition
  et aucune version remplacée n’est retenu. La fenêtre de validité de chaque
  connaissance est respectée.
- Le contexte de suivi ERP courant, limité au statut, à l’avancement, aux tâches,
  aux jalons datés et aux livrables de l’affaire.

Un mapping Brain absent, partagé par une autre affaire ou différent du
propriétaire arrête la lecture. Une attribution explicitement incertaine est
refusée et jamais interprétée. Un compte tiers ne reçoit rien.

### Références de pièces jointes

Une pièce jointe est rapprochée du dossier par l’empreinte binaire exacte
`sha256`, jamais par un texte identique. Toutes les occurrences de la même
empreinte et leurs chemins, doublons compris, restent cités. Les pages d’une
même occurrence sont regroupées par indice, nom et empreinte, sans perdre une
page ni sa provenance. Quand le dossier a réellement lu la même empreinte, le
texte n’est pas répété et la synthèse renvoie aux chemins du manifeste. Une
lecture partielle, vide, CAD, non prise en charge ou en erreur ne prouve aucune
lecture et conserve le texte déjà extrait de la source.

La direction déclarée d’un message fait foi. À défaut, seul le nom de boîte
d’une provenance IMAP, boîte de réception ou éléments envoyés, sert d’indice de
classement. Cet indice n’est jamais une preuve de réception effective et ne
reprend pas l’identifiant du compte.

### Fonctionnement et dates

Une même génération de scan n’est synthétisée qu’une fois. Une nouvelle
génération, un rapport publié perdu ou corrompu, un mapping Brain changé, ou un
changement des connaissances comme du suivi ERP déclenche une nouvelle passe à
partir du cache. L’empreinte des textes complémentaires est comparée à chaque
tour. Un rapport publié cesse d’être servi dès que cette empreinte change, même
sans nouveau scan.

Sans horloge injectée, l’instant de référence est relu pour chaque affaire une
fois son verrou obtenu, et non au début de la boucle commune. Un gros dossier
traité pendant une heure ne décale ni l’échéance ni la reprise des affaires
suivantes. Avec une horloge injectée, cette horloge virtuelle reste la référence
de toute la décision.

- `scan_started_at` — début du scan réussi, instant de référence de l’affaire.
- `scan_finished_at` — fin réelle du scan.
- `last_scan_at` — date du manifeste, ou fin du scan lorsqu’elle est connue.
- `cadence` — `daily` pour une affaire active, `every_3_days` pour toute autre
  affaire non archivée. La cadence de 24 h ou 72 h repart du début du scan
  réussi, pas de sa fin.
- `next_due_at` — prochaine lecture prévue. Une reprise due passe avant la
  cadence normale.
- `retry_at` — reprise après échec. Elle patiente quinze minutes depuis
  l’échec réel, jamais depuis le début d’une analyse qui a pu durer des heures.

### Affaires archivées

Une affaire dont le statut ERP est `archived` ne relève d’aucun automatisme.
Elle est exclue dès la requête de sélection des candidats, puis l’archivage est
recontrôlé sous le verrou de l’affaire avant toute lecture, connaissance,
reprise, scan, synthèse, projection ou publication. Un candidat listé juste
avant l’archivage est donc écarté, et un autre projet de la même passe continue.

Pendant un traitement, l’archivage interrompt le travail : la validation de
droits le refuse, et chaque nouvel appel de modèle est précédé d’un contrôle
léger du seul statut ERP, sans relire le dossier ni son cache. Aucun travail
n’est replanifié pour l’affaire archivée. Le rapport déjà publié n’est ni
supprimé ni remplacé : la vue `folder-summary` reste une lecture manuelle des
données encore autorisées, sans cadence, sans `next_due_at` et sans `retry_at`.
Les autres affaires ne sont pas bloquées. Une réactivation ultérieure rend
l’affaire de nouveau planifiable et synthétisable.

### Cache et purge

Le cache de synthèse est réutilisé. Les branches intermédiaires déjà obtenues
ne sont pas redemandées. Une création ou une suppression de document
n’invalide que le groupe concerné. Un lot trop grand est découpé par octets
UTF-8 et jamais tronqué, puis réduit en une synthèse unique.

Après une passe de scan entièrement réussie, les caches d’extraction qui ne
correspondent plus à aucun fichier du manifeste complet sont supprimés
automatiquement. Le nettoyage se limite au dossier privé des documents, ne
suit jamais un lien ni une jonction, et vérifie chaque charge avant de
supprimer. Le verrou de synthèse est pris sans attente, si bien qu’une synthèse
en cours garde son instantané. Un scan incomplet, une erreur ou une projection
en échec fait renoncer au nettoyage.

### Conditions de publication

La synthèse revalide avant lecture et avant publication le propriétaire, le
mapping Brain unique, la racine autorisée, la génération exacte du manifeste et
l’empreinte des textes complémentaires. Le rapport n’est servi que pour la
dernière génération encore autorisée. Un nouveau scan, un changement de droits,
de Brain, de connaissances ou de suivi ERP, une racine refusée ou un échec le
retire. Les chemins absolus ne sont jamais renvoyés. Un manifeste partiel n’est
jamais synthétisé.

### Endpoint

La route `GET /api/v1/projects/{project_id}/autonomy/folder-summary` est
réservée au propriétaire de l’affaire, même sans portée limitée et même si la
portée du contexte est obsolète. La réponse indique `pending`, `ready`,
`empty`, `failed`, `skipped` ou `unavailable`, avec le motif, les dates
ci-dessus, la cadence, le rapport publié, la date du rapport et la reprise
éventuelle. Le cloisonnement des comptes reste appliqué. Un autre propriétaire
reçoit une réponse absente.

### EG2 et modèle

Les documents du dossier sont projetés dans l’index EG2 par le scan, comme les
autres preuves. La synthèse elle-même n’appelle pas EG2 et ne relit aucun
document du dossier hors du cache privé. Les sources Brain et le suivi ERP
passent, eux, par les filtres d’accès décrits plus haut.

L’index EG2 conserve une seule copie de chaque vecteur, en BLOB SQLite dans la
colonne `vector`, sans seconde colonne JSON ni table dérivée. Un index écrit
dans l’ancien format est converti en place, dans une seule transaction, et
l’ancienne table dérivée est supprimée après vérification. Un vecteur illisible
annule la migration et laisse le fichier intact. Avant de publier une version
qui migre un index existant, sauvegarder cet index et vérifier que la sauvegarde
se restaure. La conversion ne remplace pas cette précaution.

Hors recette explicite, elle utilise seulement la passerelle locale du service,
sans tiers. Si la passerelle manque, la synthèse échoue et sera reprise. Les
scans restent intacts.

### Limites d’usage

- La taille d’un lot est bornée par `PROJECT_PROGRESS_MAX_BYTES` moins une marge
  de transport.
- Un texte attendu mais absent du cache interrompt la synthèse (`MissingText`)
  au lieu de rescanner le dossier. Il faut attendre un nouveau scan complet.
- L’échec est repris après quinze minutes depuis l’échec réel, sans rescanner.
- La cadence 24 h ou 72 h est une intention de service, pas un engagement de
  délai. Le scan et la synthèse d’un gros dossier peuvent prendre du temps.
- La synthèse ne remplace pas une validation humaine et ne produit aucune
  connaissance, proposition ou modification de planning.

### Distinction avec la note d’avancement

La note d’avancement est le bilan versionné du suivi automatique. Elle
rapproche les indicateurs du cockpit, les échéances et des extraits vérifiés de
pièces encore autorisées, avec historique et propositions soumises à
validation. La synthèse de dossier lit les documents du dossier et les sources
complémentaires décrites plus haut, sans alimenter ce bilan, ni les audits, ni
les décisions. Les deux résultats restent séparés dans les tables, les dates et
l’API.
