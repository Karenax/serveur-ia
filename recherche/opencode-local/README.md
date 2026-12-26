# OpenCode local — prototype Windows du 26 décembre 2026

## Rejouer la recette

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

## Outils du poste

Le prototype autorise une seule fonction de lecture du corpus. Il ne distribue pas de capacité de contrôle graphique. Kiara possède déjà une sélection de région consentie dans `client-qwen/screen_capture.py`. Pour une application Windows de recette, évaluer d'abord UI Automation sur un processus explicitement sélectionné. Playwright convient ensuite à un scénario DOM sur navigateur isolé. Office COM exige la présence de l'application et un document fictif. [UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/entry-uiauto-win32) · [Référence Office](https://learn.microsoft.com/en-us/office/vba/api/overview/)

Versions publiées relevées : Windows-MCP v0.9.1 (MIT), Playwright v1.66.1 (Apache-2.0) et OpenAdapt Flow v4.3.0 (MIT du dépôt principal). Ces relevés concernent les dépôts amont. L'aptitude à limiter effectivement applications, actions et données doit être testée avant de choisir un composant. [Windows-MCP](https://github.com/CursorTouch/Windows-MCP) · [Playwright](https://github.com/microsoft/playwright) · [OpenAdapt](https://github.com/OpenAdaptAI/OpenAdapt)

## Reprise

Le prototype s'exécute à la demande dans son dossier temporaire. Il utilise un processus OpenCode de recette et termine son arbre de processus à la fin. Les données métier de la recette sont jetables. Pour revenir au fonctionnement usuel, quitter la recette et ouvrir le Bureau installé. Le projet de production n'a reçu aucune migration.
