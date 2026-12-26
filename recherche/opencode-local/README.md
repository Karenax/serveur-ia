# OpenCode dans Conversations — candidat Windows du 26 décembre 2026

## Utiliser le candidat

Ouvrir `installation-kiara/versions/4.0.75-opencode-recette/Ouvrir Kiara.cmd`. Le lanceur contrôle les empreintes des sept fichiers, utilise le profil Windows de Fred et prépare une origine et un stockage WebView distincts dans `%LOCALAPPDATA%/Kiara-Recette-OpenCode`. La connexion HTTPS emploie les droits ordinaires de Fred. Les conversations saisies manuellement dans ce Bureau suivent la synchronisation habituelle de son compte. Les scénarios automatisés utilisent des données fictives.

| Démarrage | Comportement |
| --- | --- |
| Double-clic | Mode Assistant. Le fil Conversations emploie OpenCode pour le texte avec le modèle Kiara local et la recherche autorisée. |
| `"Ouvrir Kiara.cmd" -Mode agent` | Ajoute une note locale dédiée au périmètre et une proposition de décision pour les projets Workspace classiques. Le Bureau affiche le texte et attend un accord ponctuel. |
| `"Ouvrir Kiara.cmd" -Mode hermes` | Après fermeture du candidat, rouvre le même profil et la même origine avec le moteur historique. |

Le mode Computer Use est réservé au scénario `qualifier_fenetre.py` sur la fenêtre fictive explicitement désignée par son processus et sa poignée Windows. La lecture structurée vise le champ Note. La modification et l’envoi d’une capture de cette fenêtre exigent chacun un accord distinct. Le lanceur utilisateur propose les modes du tableau.

## Fonctionnement et qualification

### Rappel d’un long fil et restauration sans Hermes

**Rappel automatique du candidat Windows corrigé.** Le Bureau conserve le fil complet. Pour un long échange écrit avec OpenCode, il transmet au plus 96 messages récents et sélectionne dans les anciens messages du même fil jusqu’à quatre extraits qui partagent des mots avec la question. Leur ordre chronologique et le rôle de leur auteur sont conservés. Le relais tient également compte des messages natifs dans le plafond de la passerelle. Cette sélection lexicale ne garantit pas une correspondance entre synonymes.

Le test de 1 003 messages génère une référence aléatoire dans le premier échange. Il exerce le sélecteur JavaScript servi par le relais compilé, puis le POST habituel de Conversations via le cookie de session, sur le HTTPS du profil de Fred. Le candidat a transmis 97 messages et Basalt a restitué la référence dans sa réponse finale en 15,38 s. Le précédent transport en sélectionnait 999, perdait le premier échange et atteignait 1 001 messages après ajout des messages natifs. Empreinte SHA-256 du relais corrigé : `913f1caaa9426e4b017cb4de47b5ed4427d22dcacd411d78b49adf5c3e727f16`.

**Restauration du serveur : vérifiée sur deux installations temporaires.** Une installation source crée la paire d’archives du lanceur et du service Projets à partir de registres, de bases ERP/Brain et de files fictives. Sur la destination, la recette démarre le vrai processus Hermes sur des ports locaux, vérifie sa disponibilité, l’arrête et constate sa sortie avant de restaurer les archives. Hermes reste désactivé pendant les deux démarrages de vérification. La restauration suspend l’accès importé. La recette réactive le seul compte fictif dans le registre de destination avant de démarrer le worker des rappels. Aucun écouteur WireGuard n’est ouvert.

| Travail restauré | Résultat observé |
| --- | --- |
| Rappel de projet arrivé à échéance | Le worker a terminé le rappel et émis une seule notification pour son propriétaire. Au deuxième démarrage il y avait toujours une notification. |
| Classement de mail | La restauration a marqué la tâche interrompue. Après une relance explicite, le worker a traité le mail fictif et enregistré une seule trace de classement. Le deuxième processus a retrouvé le résultat. Cette recette utilise l’adaptateur mémoire de test. |
| Analyse du cahier des charges | La relance reprend le même identifiant d’exécution au lot 1/2 (page de garde déjà traitée dans la fixture). Le worker analyse la page 2 avec Kiara et passe à 2/2. Une preuve liée à la page 2 contient la valeur exigée de 42 litres par minute ; le second démarrage retrouve le résultat. |
| Transcription de réunion | Le worker reprend le WAV français synthétique conservé dans l’archive, le transcrit avec le modèle vocal local sur CPU et enregistre la révision 1. Le texte mentionne les fenêtres et vendredi. Le deuxième démarrage conserve cette révision. |

Les dix tests complémentaires sur bases isolées ont réussi. Ils exercent notamment l’archive des travaux documentaires, les états de l’enrichissement mail, la reprise entre publication ERP et Brain, le curseur du suivi autonome, les audits et les contrôles d’indexation. Les deux relances ci-dessus passent par les workers réels sur données fictives. La restauration couvre ces traitements et leurs données. Le retrait général de Hermes reste à qualifier pour ses autres consommateurs.

Depuis la racine du dépôt, ces commandes rejouent les deux scénarios. Les bases temporaires sont créées sous `D:/temp`. Les identifiants HTTPS du profil Windows de Fred servent uniquement à l’inférence. Le serveur de destination utilise un compte de recette indépendant.

```powershell
$env:TMP = $env:TEMP = 'D:/temp'
$env:PYTHONUTF8 = '1'
./toolchain/build-python/Scripts/python -B -u recherche/opencode-local/qualifier_compression.py
./toolchain/build-python/Scripts/python -B -u recherche/opencode-local/qualifier_restauration.py
```

### Résultats de l’intégration initiale

| Parcours | Preuve et portée |
| --- | --- |
| Conversation écrite | `qualifier_paquet.py` ouvre la page livrée via le protocole de démarrage Tauri, le cookie du Bureau et le relais compilé. Il attend une réponse complète de Basalt sur HTTPS et contrôle le moteur déclaré. |
| Connaissances | `qualifier_bureau.py` relie le Bureau au vrai OpenCode, à l’inférence de Fred et à un Workspace SQLite fictif. Le modèle retrouve ORME-714 et la révision 3. La sortie du tour et sa reprise revalident les sources avec les droits du compte. `qualifier_erp.py` couvre la recherche lexicale jusque dans les bases ERP et Brain sur deux affaires homonymes, deux propriétaires et un compte vide. Le service EG2 réel a son propre essai HTTPS. |
| Écritures | Le moteur réel a lu et fait modifier la note de recette après accord. `qualifier_decision.py` exerce le contrat MCP de décision avec le service Workspace réel sur une base fictive. Il refuse une proposition, accepte la suivante et perd l’accusé après le commit. La répétition avec la même clé retourne l’unique décision enregistrée. |
| Fenêtre de recette | `qualifier_fenetre.py` a exercé lecture, modification, capture et réponse du modèle. La vérification visuelle a retrouvé « Champ vérifié ». Le modèle a aussi lu sur la capture un code aléatoire de cinq chiffres qui ne figurait pas dans la question. Le périmètre est celui de la fenêtre fictive. |
| Arrêt et reprise | Le relais arrête le tour nommé, refuse le rejeu sous une identité déjà utilisée et rattache chaque accord à la demande active. Les réponses de reprise sont protégées par DPAPI et consultables pendant 24 heures après contrôle des droits. L’historique métier reste celui du Bureau. |
| Parcours conservés | Les demandes vocales, pièces jointes personnelles, images générées, reprises explicites et modèles externes suivent le routage existant. Les demandes textuelles mentionnant certains termes d’image empruntent aussi ce chemin par précaution. |
| Moteurs | Basalt a servi les premiers essais. Sa perte de disponibilité a interrompu deux essais en cours. Après la prise de relais automatique par Maya-L, le candidat a de nouveau obtenu la source attendue, appliqué une écriture autorisée et arrêté le tour suivant. Le relais compilé final a obtenu la réponse HTTPS de Maya-L, avec premier texte à 47,81 s et fin à 48,06 s pour un tour court. Le moniteur de Maya affichait des mesures réelles. |
| Workers et parité | Les 346 contrôles ciblés portent sur les accès ERP, les recherches, les rappels, les audits, les travaux de fond, le portail et le relais. Ils utilisent des services isolés et des inférences simulées selon le scénario. La reprise des références sur une autre machine, les autres consommateurs de Hermes et la restauration intégrale du portail restent à vérifier. |

`qualifier_retour.py` a rouvert le même profil quatre fois, de Hermes vers OpenCode puis en sens inverse et de nouveau vers OpenCode. Avec le vrai historique et une inférence simulée, les deux fils, leurs trois tours, le reçu et la source à la bonne révision ont été retrouvés. Le rejeu HTTP 409 a empêché une seconde action. `qualifier_eg2.py` a vérifié séparément le service EG2 via le HTTPS de Fred avec trois vecteurs de 768 valeurs. Le passage attendu obtient une similarité cosinus de 0,913 et le distracteur 0,631.

Le relais lance un processus limité à la durée du tour, avec une configuration temporaire, une API locale authentifiée et un Job Windows. La passerelle du poste limite les outils permis, fixe le modèle et conserve les identifiants HTTPS dans le relais. Les confirmations passent par la carte d’accord existante du Bureau. Les reçus locaux empêchent un rejeu du même tour après un redémarrage. La clé de commande Workspace protège la transaction métier en cas de perte de l’accusé.

Le code du candidat est dans `client-qwen/client.py`, `chat.html` et les modules `opencode_*.py` du même dossier. Les tests de reçus et d’accords sont dans `client-qwen/test_opencode_desktop.py`. Les scripts de recette, le lanceur, l’assembleur et la licence MIT du binaire OpenCode sont dans ce dossier. Le manifeste `empreintes.json` livré avec le candidat identifie les fichiers exacts.

Sur le paquet initial, la fenêtre Tauri a ouvert Conversations. Après le redémarrage du service, **Réessayer la connexion** a rétabli l’état connecté et affiché Maya-L. La réponse HTTPS a été vérifiée sur le même binaire avec le protocole Tauri, dans un profil temporaire. L’empreinte SHA-256 de ce relais initial était `14a13e66ad8ab7b3ce5d7905a3eb09b0947da8098db8f931e26a2b9fd3980bd6`.

Sur Maya-L, le prompt court identique a donné un premier texte à 47,81 s avec le paquet et à 12,41 s avec Hermes isolé. Le premier trajet inclut le démarrage du processus natif et la passerelle HTTPS ; le second utilise le moteur sur la boucle locale. Ces deux observations isolées ne permettent pas d’attribuer l’écart à OpenCode ni de garantir une latence habituelle.

**Décisions de recette.** Le chat écrit et les outils d’accord sont disponibles dans le candidat de Fred. La promotion du chat attend notamment la réouverture distante d’une référence après révocation. Computer Use demeure limité à la fenêtre fictive. Le retrait de Hermes exige un exercice complet de redémarrage et de restauration des workers, du portail et des historiques sur une installation isolée représentative.

Les trois cas de `qualifier_erp.py` utilisent le processus OpenCode du paquet, le vrai service ERP/Brain de recette et des fragments d’inférence simulés. Dans le cas témoin, le Bureau reçoit le texte et la citation après le dernier contrôle. Lorsque le propriétaire est retiré ou le passage modifié après le premier fragment, le relais ne livre ni texte ni citation. Pendant cette vérification, le Bureau continue d’afficher l’avancement. Le texte hors recherche documentaire conserve son affichage progressif.

Le parcours `qualifier_paquet.py --fenetre PID HWND CODE` a également réussi avec le relais compilé final, une fenêtre neuve et un accord transmis par HTTP au Bureau. Le modèle a lu le code visuel aléatoire sur la capture. Ce tour a duré 60,48 s. Lors d’un premier lancement de deux profils jetables simultanés, l’ouverture du Bureau de recette a renvoyé HTTP 403 avant tout accord. Les deux scénarios réservent désormais leurs origines à partir d’extrémités différentes de la plage de ports.

## Rejouer le prototype initial

Depuis le checkout Kiara, sur Windows x64, utiliser le Python de build du projet et le profil DPAPI du Bureau de Fred. Le prototype lit le nom du profil, impose le modèle local `fred-qwen` et appelle la passerelle publique avec le client HTTPS Kiara. Le jeton du compte reste dans ce processus. L'enfant reçoit une configuration vierge et des secrets de recette différents pour sa propre API, l'inférence et la recherche.

Télécharger l'archive `opencode-windows-x64.zip` de la version 2.6.7 dans un dossier temporaire et vérifier son SHA-256 `f0714eb89b2dc8390b75f1a739f7ac6bd1a873b046db6673672dd9d8d939f1c2` avant extraction. Le script contrôle aussi l'empreinte de l'exécutable extrait. Prévoir environ 410 Mo pour les deux fichiers. OpenCode est sous licence MIT ; conserver la notice de licence avec toute redistribution. Aucun binaire n'est distribué dans ce prototype. [Version officielle](https://github.com/anomalyco/opencode/releases/tag/v2.6.7) · [Licence de la version](https://github.com/anomalyco/opencode/blob/v2.6.7/LICENSE) · [Contrat HTTP épinglé](https://github.com/anomalyco/opencode/blob/v2.6.7/packages/protocol/openapi.json)

```powershell
& '.\toolchain\build-python\Scripts\python.exe' -B -u '.\recherche\opencode-local\qualifier.py' 'D:\temp\kiara-oc-qualification-267\opencode.exe' --observer-basalt-local
```

Le commutateur de supervision lit les emplacements du moteur sur le poste qui exécute la commande. Sur un autre poste Windows, l'omettre et observer les emplacements côté serveur séparément. Le mode sans supervision locale attend un premier fragment de sortie avant l'interruption. Les délais de la recette bornent ses propres attentes.

## Résultats et matrice de parité

Référence source `5c058e2` avec modifications préexistantes. Bureau installé 4.0.75. La passerelle annonce 3.5.63 et le catalogue annonce Mistral-5-Nano-Uncensored-Basalt. Le moniteur de Basalt 0.3.16 expose quatre emplacements. Le runtime Hermes résolu par le checkout pointe sur `toolchain/hermes-security-runtime`, commit source déclaré `79651b71bd56efd76d06f3de1df64dde09b58ff3`. Le profil d'OpenCode Desktop 2.4.5 installé sur le poste est distinct de l'exécutable 2.6.7 testé.

| Capacité | Référence Kiara | Observation et condition restante |
|---|---|---|
| Conversation écrite | `client-qwen/chat.html`, `client.Remote.open`, `remote.handle_chat`, `HermesConversations.stream` dans `lanceur/hermes_conversations.py` | Le protocole tiers sans identifiants de conversation donne une inférence directe. Le chemin avec identifiants Kiara est orchestré par Hermes. Le prototype associe la conversation à la session OpenCode par ses métadonnées. Le raccordement Tauri et la présentation dans le fil restent à qualifier. |
| Outil et source | `hermes_tools._call`, `Workspace.context/search/read_source` | Le modèle a sélectionné une recherche MCP. Le relais fixe le propriétaire et le projet. Un vrai Workspace SQLite de recette a recherché le document, fourni son identifiant et sa révision. Le modèle a restitué ORME-714, REC-17 et la révision 3. Ce scénario couvre la recherche documentaire locale de Workspace. Le chemin ERP/Brain avec EG2 et les notes métier restent à comparer. |
| Cloisonnement | `Workspace.own`, `agent/app/services/project_access.py`, `test_project_access.py` | Deux jeux de données homonymes, deux propriétaires et un compte vide. Refus de la recherche, de la citation et de la conversation d'autrui après réouverture. Le changement de compte dans un Bureau actif et la révocation d'un droit en cours de tour restent à tester. |
| Historique et reprise | `workspace_conversation.execute`, `history_prefixes.store`, `hermes_conversations.reconcile/_project` | Rejeu du même ID de message dans OpenCode, ouverture de la conversation Workspace par une nouvelle instance, résolution de la révision. La preuve inscrit une référence textuelle dans un fil de projet de recette. Le contrat de message publié refuse un champ libre `sources`. Le fil du Bureau devra rattacher les références au tour et les résoudre avec les droits courants. La reprise n'a pas traversé deux machines. |
| Écriture à issue inconnue | `assistant_commands.execute`, `command_journal.prepare` | La recette abandonne la réponse après le commit d'une décision fictive et réutilise la même clé v2 sur une seconde instance du service. Une seule décision et le même identifiant sont retrouvés. Contrôle au niveau du service ; approbation visuelle et coupure réseau bout en bout ouvertes. |
| Streaming et arrêt | `gateway_cancel.handle`, `Scheduler.cancel`, `/api/session/{id}/interrupt` | Trames SSE de la passerelle observées. Sur une génération distincte, interruption OpenCode et annulation nominative Kiara ; fin du flux et libération de l'emplacement actif observées. Le flux d'événements vers le composeur reste à intégrer. |
| Temps observés | `qualifier.py`, chronomètre du relais | Lors du passage avec recherche Workspace et interruption qualifiée, le premier fragment de l'appel d'outil est arrivé à 5,25 s et celui du second appel à 7,67 s. Durées totales respectives 5,27 s et 8,17 s. Ces mesures n'incluent pas le démarrage du Bureau. Une comparaison répétée à prompts, contexte et transport identiques reste nécessaire avant de fixer un seuil de promotion. |
| Mémoire longue, vocal, images | `hermes_conversations.relevant_history`, `voice_response.respond`, `remote.personal_attachment_turn` | Tests de référence du rappel ancien et des tours interrompus. Les parcours spécifiques vocal, vision, pièces jointes et leur rendu sont à exercer côté Bureau. |
| Workers et historique serveur | `agent/app/services/workspace_jobs.py:start_worker`, `assistant_commands`, `hermes_backup`, `restoration` | Tests isolés des documents, rappels et réunions. Le lanceur sauvegarde et restaure explicitement Hermes. Les traitements de mail, audits, indexation ERP et restauration complète avec Hermes arrêté doivent encore être exercés ensemble sur une installation isolée. |
| Secours et clients | `web_conversations.py`, contrats du Bureau et d'Android | Le test utilise uniquement Basalt. Maya, le portail authentifié, Android et la réversibilité d'un profil distribué restent ouverts. |

La recette native Hermes existante `lanceur/validate_hermes_native.py` a également réussi sur le moteur chargé avec des comptes et fichiers temporaires. Quatre tours réels ont vérifié le calcul par outil (73,875 s), le rappel dans la même session (10,688 s), le refus de restituer le marqueur d'un autre compte (66,313 s) et la recherche avec citation du document attendu (18,125 s). Les questions et le transport diffèrent de la recette OpenCode. Ces mesures décrivent les scénarios individuels.

Les contrôles ciblés du dépôt ont donné 163 réussites : 57 sur Hermes, 53 sur les accès Projets, 34 sur les workers et 19 sur les commandes et la recherche documentaire. Le contrôle de retour arrière du portail a été exécuté avec les bundles existants 4.0.74 et 4.0.75. Il couvre la base de départ du projet. Le dernier passage OpenCode avec vérification du reçu d'écriture après reprise a également réussi, avec un premier fragment à 4,42 s puis à 10,06 s pour les deux appels.

## Candidat Windows et portail 4.0.76 du 26 décembre

Le serveur candidat est identifié par le SHA-256 `25b96b01651333179ce2ca8cf4ca27985348585973499e5a39a603cb9949478e`. La comparaison des 48 fichiers du ZIP également modifiés dans les sources versionnées depuis minuit retrouve le contenu du checkout, y compris les ressources de Conversations. La production reste en 4.0.75 avec Hermes.

Le NSIS final pèse 244 737 678 octets (SHA-256 `264811b942703053402b08924bae984aa5bb99576d8b2c5fd41eee9afabe18e4`). Les cinq fichiers extraits sont identiques aux binaires et à la licence de référence. Le manifeste signé du candidat est vérifiable avec la clé du canal 4.0.75. La recette automatisée a exercé les cinq rubriques et les seize anciennes adresses pendant la préparation. Le rapport portail de navigation porte encore le numéro 4.0.75 et le cadran du WebView2 final reste à requalifier aux trois résolutions.

| Parcours | Résultat |
| --- | --- |
| Bureau Windows de Fred en HTTPS | Le relais empaqueté active OpenCode en mode installé. Sur 1 003 messages, 97 sont transmis et la réponse restitue le code placé au début du fil. |
| Édition d’images | Les tests d’interface couvrent l’import et l’aperçu. Le service extrait du ZIP a aussi transmis un JPEG synthétique à ComfyUI, obtenu et décodé un PNG 256 × 256 de 50 821 octets, puis retiré le fichier source temporaire. Le rendu visuel de l’aperçu dans le WebView2 du dernier installateur reste à confirmer. |
| Portail candidat avec le profil de Fred en HTTPS | Sur installation isolée, le chat servi contient l’édition d’images. Un tour interrompu sauvegardé est reconnu, repris avec une inférence de recette et réconcilié comme terminé. Un second envoi du même tour reçoit HTTP 409. |
| Restauration du portail | `maintenance/rehearse_portal_packages.py` ouvre la session locale par le mécanisme de la version testée. Les quatre démarrages 4.0.75 → 4.0.76 → 4.0.75 → 4.0.76 conservent les écritures dans les deux sens et refusent la lecture du projet hors périmètre. |
| Traitements serveur | Après deux relances sans Hermes, la transcription est retrouvée, l’analyse du cahier des charges termine ses deux lots et conserve la preuve de la page 2. Le mail et le rappel restent traités une seule fois. |
| Modèles | Le choix local canonique `fred-qwen` est conservé. Pour le modèle OpenRouter exposé à Fred, la génération réelle via la passerelle sans Hermes rend 42 à la question synthétique « 6 × 7 ». Le connecteur utilise uniquement la clé autorisée du profil existant et vérifie l’identité native dans la réponse du fournisseur. |

**Limite de ce premier paquet.** La demande de rappel arrivait au moteur sans outil et la route d’approbation renvoyait HTTP 400.

### Portail avec demandes d’accord sans Hermes

Le correctif `3a957a5` ajoute les outils Kiara aux tours écrits, affiche la commande proposée et lie la décision au compte, à la conversation, au tour et à un ticket à usage unique. L’échéance, le fuseau, le texte et la récurrence d’un rappel sont contrôlés avant l’affichage puis dans la transaction d’écriture. La reprise d’un texte interrompu reste sans action. Avec un modèle externe, le serveur conserve les résultats des lectures métier et rend lui-même la réponse à la personne.

Le ZIP serveur qualifié a pour SHA-256 `e7546d1428ca5569e5e2baf96c319db1f78c7a70e345c1f850ea77b6900905d6`. Les quatre changements par rapport au premier paquet sont `portal_actions.py`, `remote.py`, `gateway_commands.py` et `assistant_commands.py`. Le NSIS signé et les ressources visuelles sont identiques.

Sur l’installation isolée sans Hermes, Fred s’est connecté en HTTPS et Basalt a proposé le rappel. L’accord a fait passer le total de trois à quatre, le refus suivant l’a laissé à quatre. Le serveur a retrouvé le résultat terminé dans le fil sauvegardé et a refusé les deux types de rejeu (décision et tour) avec HTTP 409. Les deux comptes propriétaires ont reçu leurs propres réponses IA et citations, et le troisième compte sans projet a reçu HTTP 404. La mémoire de recherche de ce scénario était simulée ; EG2 a donné séparément trois vecteurs de 768 valeurs sur le HTTPS de Fred. Le retour 4.0.76 → 4.0.75 puis la réouverture de la 4.0.76 ont conservé les écritures et le cloisonnement des comptes.

### Reconnexion du Bureau Windows de Fred

Le correctif `5ea6070` classe la réponse HTTP 503 du relais comme une erreur de connexion. Le Bureau peut ainsi effacer ce bandeau quand le catalogue et le statut du modèle redeviennent disponibles, tout en conservant les erreurs métier à l’écran. Le manifeste signé du candidat identifie l’installateur par son SHA-256 `df6151aeaa296b7ada536ddd4e81c805d191d093ee8aea3c6420d4a3d94c9652` et le relais extrait par `6e96594b615b5c39515d1a0f4081e0f0c83e77bdfc885c368287f30abbb913ac`. Avec ce relais et le moteur OpenCode extrait du même paquet, la recette du profil de Fred en HTTPS a transmis 97 messages sur 1 003 et restitué la référence du premier échange en 31,86 s.

### Panne du catalogue Projets

Le correctif `e0f67d7` affiche l’erreur de chargement dans la fenêtre Projets. Le catalogue se recharge automatiquement après le retour du service, y compris si la personne utilise Conversations. Lors d’une panne HTTP 503 provoquée dans le portail isolé, le Bureau et Conversations sont restés utilisables. Projets a proposé « Réessayer ». Après rétablissement du service, la liste est revenue en sept secondes, sans clic. Les deux Python du runtime ont validé le manifeste `5369597a881965975d8fc39463a48a4d50082e5c2b414adcaf3fab6a941ae3f6`. Le nouveau ZIP serveur porte l’empreinte `b3123891626323a44c99e3faf00d0292e097e47ed046b2a780a36c5baa1b1cd6`. Le passage en 4.0.75 puis la réouverture de la 4.0.76 ont rendu les deux versions de l’interface attendues et conservé les écritures des deux périodes.

L’installateur qui inclut les deux corrections d’affichage a pour SHA-256 `afd51d7315a69e99a7bf208a6d602f1374c868e5825b3feb6eaea4aa46f0674a`. Le relais extrait est `32110d6dbfef30a00cecece5453164fb1fe3801e9b9e046298c84b7a51f05479`. Avec le profil de Fred en HTTPS, le dernier essai sur ce paquet a retrouvé la référence du premier échange dans un fil de 1 003 messages, en 19,12 s.

## Outils du poste

Le prototype autorise une seule fonction de lecture du corpus. Il ne distribue pas de capacité de contrôle graphique. Kiara possède déjà une sélection de région consentie dans `client-qwen/screen_capture.py`. Pour une application Windows de recette, évaluer d'abord UI Automation sur un processus explicitement sélectionné. Playwright convient ensuite à un scénario DOM sur navigateur isolé. Office COM exige la présence de l'application et un document fictif. [UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/entry-uiauto-win32) · [Référence Office](https://learn.microsoft.com/en-us/office/vba/api/overview/)

Versions publiées relevées : Windows-MCP v0.9.1 (MIT), Playwright v1.66.1 (Apache-2.0) et OpenAdapt Flow v4.3.0 (MIT du dépôt principal). Ces relevés concernent les dépôts amont. L'aptitude à limiter effectivement applications, actions et données doit être testée avant de choisir un composant. [Windows-MCP](https://github.com/CursorTouch/Windows-MCP) · [Playwright](https://github.com/microsoft/playwright) · [OpenAdapt](https://github.com/OpenAdaptAI/OpenAdapt)

## Reprise

Le prototype s'exécute à la demande dans son dossier temporaire. Il utilise un processus OpenCode de recette et termine son arbre de processus à la fin. Les données métier de la recette sont jetables. Pour revenir au fonctionnement usuel, quitter la recette et ouvrir le Bureau installé. Le projet de production n'a reçu aucune migration.
