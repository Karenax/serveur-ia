# Serveur IA

Kiara est un serveur IA privé et un bureau de travail pour les conversations,
les projets, les notes, les réunions, le planning et la recherche documentaire.

Le Bureau Kiara existe en deux éditions. **Production** fournit le client
Windows et le portail privé à partir des mêmes sources. **Bureau Pilote** sert
au développement et à la recette. Son installation se met à jour sur demande
explicite.

La production **4.0.56** a été vérifiée le 13 décembre 2026 sur Windows et le
portail privé. La **4.0.55** est le point de retour et le client classique
**3.5.63** sert à la migration vers Kiara 4.
[Contexte de reprise](CONTEXTE-PROJET.md) ·
[Architecture, versions et compatibilités](ARCHITECTURE-ACTUELLE.md) ·
[Journal de bascule](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4056)

Le candidat Linux suit une qualification sur poste cible. Les travaux Android
sont reportés jusqu’à leur reprise explicite.

## Livraisons précédentes

L’application et l’assistante s’appellent **Kiara**. Les noms des EXE clients sont
conservés. Le [rapport du renommage](maintenance/2026-10-24-kiara/README.md) décrit
les compatibilités conservées et les paquets reconstruits.

Le 22 octobre 2026, [Phonon français remplace Pocket TTS côté serveur](maintenance/2026-10-22-phonon/README.md), sans mise à jour du client : streaming CPU, interruption et reprise validés, Qwen conservé.

## Plan et contexte du projet

Le [plan d’intégration de l’assistant Kiara](analyses/plans/PLAN-INTEGRATION-ASSISTANT-KIARA.md)
organise les améliorations : mémoire en conversation, actions vocales,
rappels, bilans de projet, activation mains libres et images pendant le vocal.
Il précise les dépendances, les critères de validation et les limites matérielles ;
une première version est publiée en **serveur/Windows 3.5.52 et Android
1.0.23/code 24**. Le [rapport d’intégration](maintenance/2026-10-25-assistant-integration/README.md)
décrit leur utilisation, les vérifications et les essais matériels restants.
Le [guide de l’assistant](GUIDE-ASSISTANT-KIARA.md) explique les six parcours
depuis Windows et Android.
L’attente de « Bonjour Kiara » reste expérimentale et limitée à l’application
visible ; les alertes Android hors application sont facultatives et non exactes.

L’espace [Projets de Kiara](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
réunit le portefeuille, les mails Thunderbird, les réunions, les documents et
la recherche avec citations. Les données métier sont conservées et traitées côté serveur.

Le [plan global](analyses/plans/PLAN-GLOBAL-SERVEUR-FRED.md) découpe en lots les sauvegardes, la gestion des appareils, le tableau de bord, la recherche documentaire, la voix, les notifications et les outils de l’assistant. Le [contexte de reprise](CONTEXTE-PROJET.md) conserve les décisions, l’état actuel et les prochaines étapes. Les lots 0 à 4 sont implantés : sauvegardes quotidiennes côté serveur, restauration guidée et gestion des appareils. Consulter le [mode d’emploi](lanceur/SAUVEGARDES-APPAREILS.md) et les [preuves](preuves/lots-0-4/VALIDATION.md). Les **lots 6 et 8 sont également achevés et en service** : recherche avec passages cités et boîte de notifications persistante. Consulter leur [mode d’emploi](lanceur/RECHERCHE-NOTIFICATIONS.md) et les [preuves finales](preuves/lots-6-8/VALIDATION.md), dont 246 tests réussis. Versions de cette livraison historique : serveur/Windows **3.5.34**, Android **1.0.13, code 14**. Le [correctif du 14 octobre](maintenance/2026-10-14-opencode/README.md) rétablit l’affichage du modèle ajouté dans OpenCode 2. Le lot 7 comprend désormais la dictée et la conversation Windows/Android ; les essais physiques restants sont décrits dans les guides actuels. Hermes traite les conversations avec les outils Kiara autorisés ; les trois actions du correcteur utilisent directement Qwen. Le tableau de bord complet du lot 5 et les extensions des lots 9/10 restent planifiés.

## Organisation

- `lanceur/` : pilotage du serveur, interface web, comptes, espaces de travail et accès distant.
- `client-qwen/` : client Windows, interface de conversation, historique et mises à jour.
- `client-linux/` : première version Ubuntu/Debian 64 bits, installation et limites dans [son guide](client-linux/README.md).
- `client-android/` : client Android téléphone/tablette, APK signé, guide et validation.
- [Campagne P100](comparatifs/rapports-p100/LISEZ-MOI.txt) donne accès aux [scripts de lancement et d’arrêt](comparatifs/outils/serveurs/), de [construction](comparatifs/outils/construction/) et de [mesure](comparatifs/outils/mesures/), ainsi qu’aux [profils d’essai](comparatifs/profils-p100/).
- [Analyses](analyses/) contient les [plans](analyses/plans/) et l’[historique du projet](analyses/historique/).
- [Comparatifs](comparatifs/) conserve les protocoles et résultats, dont les relevés [Café Q4](comparatifs/2026-10-02-cafe-q4-p100/releves/), [Café IQ3](comparatifs/releves-cafe-iq3/), [Strata P100](comparatifs/2026-10-02-strata-q4-p100/releves/) et [Huihui](comparatifs/releves-huihui/).
- [Preuves](preuves/) contient les [validations du client classique](preuves/captures-client-classique/) et le [dossier OVH et Cloudflare](preuves/ovh-cloudflare-20261006/).
- `contribution-strata-p100/` contient la proposition expérimentale soumise à Strata : https://github.com/Niko1221/Strata/pull/527.
- `dependances/` conserve les références des moteurs tiers et leurs adaptations locales sous forme de patchs.

## Utilisation locale

Sur le poste Fred, le développement, les compilations et la préparation des
versions se font dans `D:\Serveur IA`. `D:\Kiara` contient le logiciel de
production et ses données. Les rapports historiques peuvent citer d’anciens
chemins Windows.

`Serveur Qwen.cmd` lance `Start-Interface-Qwen.ps1`. Consulter `lanceur/LISEZ-MOI.txt` et `client-qwen/LISEZ-MOI.txt` pour les commandes et prérequis du lanceur et du client.

Sur le PC serveur, le [chat Strata](http://127.0.0.1:8080/) permet de discuter directement avec Qwen local ; la [console Kiara](http://127.0.0.1:8765/) propose aussi **Ouvrir le chat**. Ces interfaces écoutent sur `127.0.0.1`. Le PC est configuré en IP fixe **192.168.1.41/24**, DHCP IPv4 désactivé, passerelle et DNS `192.168.1.1`. WireGuard utilise le port UDP **51820** ; les profils corrigés privilégient `192.168.1.41:51820` sur le réseau local. [Configuration et vérification](maintenance/2026-10-13-ip-fixe/README.md).

Le moteur et ses chemins sont sélectionnés par la configuration locale du
lanceur. Les fichiers régénérables vont dans `D:\temp`. Les éléments nécessaires
à la publication ou à la reprise sont conservés sur le NAS.
[Archives et preuves](ARCHIVES-ET-PREUVES.md) ·
[Inventaire des moteurs](dependances/README.md)

Les moteurs Strata et llama.cpp restent des dépôts distincts. Leurs sources, outils CUDA et environnements Python doivent être installés séparément. Les références et patchs enregistrés dans `dependances/` permettent de retrouver les versions et modifications locales.

## Périmètre de sauvegarde Git

Ce dépôt conserve les sources du projet, les scripts, configurations de modèle, protocoles et résultats textuels. Les poids des modèles, logiciels téléchargés, binaires compilés et journaux de fonctionnement sont exclus.

Les comptes, clés et paramètres d'accès WireGuard, fichiers chiffrés DPAPI, bases de données et historiques de conversations restent sur le poste. Leur sauvegarde doit être organisée séparément ; ils ne sont pas inclus dans ce dépôt privé.

Les performances consignées correspondent aux versions et au matériel indiqués dans chaque rapport. Elles ne constituent pas une garantie pour d'autres configurations.

La dictée et la conversation sont disponibles sur Windows et Android. Low utilise
Parakeet sur Windows, Whisper Small sur Android et la voix française Phonon du
serveur. Le complément Windows Max utilise Whisper Turbo Q5 sur le GPU choisi et
Phonon français Q8 sur CPU. Voir le [guide vocal](client-voice/README.md),
le [guide Windows](client-voice/CONVERSATION-WINDOWS.md) et les
[mesures du 25 octobre](maintenance/2026-10-25-vocal-realtime/README.md).
Les [preuves Small](preuves/voix-small-20261011/VALIDATION.md) et
[preuves de la première conversation Windows](preuves/conversation-windows-20261011/VALIDATION.md)
décrivent les anciennes livraisons et leurs moteurs de l’époque.

La mémoire sémantique **EmbeddingGemma 2** est installée et activée sur le serveur : encodeur indépendant de Qwen/Strata, calcul sur la P2200 avec secours CPU, connaissances cloisonnées par projet et par accès. Les conversations synchronisées sont indexées automatiquement. [Utilisation et limites](lanceur/MEMOIRE-EG2.md), [validation](preuves/eg2-20261011/VALIDATION.md).

Les données connues du serveur sont également regroupées dans un dossier privé par client, sous `lanceur/donnees-clients/<identifiant>/` : base individuelle, historiques, conversations, documents, souvenirs et configuration. Les chemins et dates de mise à jour sont affichés dans la console. [Organisation et fonctionnement](lanceur/DOSSIERS-CLIENTS.md).

Les conversations Windows/Android sont intégrées à **Hermes** : profil créé automatiquement pour chaque accès, session par conversation et projet natif associé à chaque projet Kiara. Les trois actions du correcteur utilisent directement Qwen, avec une consigne imposée côté serveur. Le Qwen local est partagé ; les recherches documentaires EG2 et outils web conservent les droits Kiara. La recherche web des conversations utilise les outils et connexions natifs Hermes du serveur. Coupures, annulation, sauvegarde et restauration sont raccordées. [Fonctionnement et limites](lanceur/HERMES-FRED.md), [preuves](preuves/hermes-fred/VALIDATION.md).

Windows **3.5.23** corrige l’arrêt de la conversation vocale pendant la synchronisation normale de l’historique ; la lecture et le microphone restent actifs, et le tour suivant attend la fin de l’enregistrement. [Validation](preuves/conversation-fix-20261011/VALIDATION.md).

Windows **3.5.26** et Android **1.0.9/code 10** corrigent le sélecteur de modèle par conversation : profil actif Hermes natif Windows, modèles indisponibles masqués et menu stable pendant les actualisations. La console **Clients → Modèles disponibles dans Hermes** permet de choisir les modèles proposés aux clients. Le partage des connexions reste activé pour tous les comptes Kiara, avec quotas communs et données séparées. Qwen reste utilisable et le correcteur le conserve en direct. [Guide](lanceur/HERMES-FRED.md), [validation et publication](preuves/model-picker-fix-20261011/VALIDATION.md).

La console propose aussi des cases par fournisseur et **Tout désélectionner**, pour retirer notamment tous les modèles Nous Portal en une action. Le choix est enregistré côté serveur et appliqué aux deux clients ; Qwen local reste disponible. [Validation](preuves/provider-selector-20261011/VALIDATION.md).

Windows/serveur **3.5.27** et Android **1.0.10/code 11** règlent la réflexion selon les niveaux disponibles pour chaque modèle et gardent ce choix par modèle. Nemotron Ultra OpenRouter propose Sans/Moyen/Élevé ; Maximum apparaît seulement si la route l’accepte. Le serveur refuse les niveaux incompatibles et préserve les valeurs exactes. Les rafraîchissements de bibliothèque ne modifient plus le sélecteur utilisé. [Audit, tests et publication](preuves/reasoning-models-20261011/VALIDATION.md).

Les sept défauts confirmés lors de l’audit du 12 octobre sont corrigés et publiés : historiques, exports clients, quotas et conservation Hermes, outils liés au tour, images et scripts. Les mesures montrent une réduction proche de 45 % du pic de mémoire sur le test de sauvegarde/restauration de 16 Mio. [Validation complète](audits/2026-10-12/VALIDATION-CORRECTIONS.md), [reconstruction et tests](RECONSTRUIRE-FRED.md), [index des archives](ARCHIVES-ET-PREUVES.md).

L’API des clients Windows et Android expose aussi [EmbeddingGemma 2](maintenance/2026-10-21-api-embeddings/README.md) pour les applications utilisant des embeddings compatibles OpenAI.
