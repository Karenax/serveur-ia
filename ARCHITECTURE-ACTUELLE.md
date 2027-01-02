# Kiara — architecture et versions actuelles

Référence du 2 janvier 2027. La [livraison 4.0.81](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-4081-du-bureau-et-du-portail)
est active sur le Bureau Windows de Fred, le service Projets et le portail
privé. Le canal Windows signé sert la 4.0.81. Le portail présente les demandes d’accord avec Kiara et le Bureau utilise son moteur OpenCode local. Hermes est arrêté. La 4.0.80 constitue le point de retour. Le paquet Linux AMD64 4.0.75
est disponible pour installation manuelle et a passé la recette isolée Ubuntu WSL.
Le client classique 3.5.63 sert à la migration vers Kiara 4.
Basalt 0.3.18 sert la production avec quatre emplacements, Maya 1.2.33 reste
installé en secours, avec un profil réaligné par UUID et une recette réelle validée
le 26 décembre (modèle sur RTX, vision sur Quadro) ; Basalt a été restauré. La version 4.0.73 route les demandes d’image vers ComfyUI
avec Qwen Image 2.1, sert la vue complète de création d’images et en stabilise la
barre de progression. Le Bureau Pilote est installé en 4.0.79.

## Éditions maintenues

Le Bureau Kiara a deux éditions maintenues. **Bureau Pilote** sert au
développement et à la recette sur une seule installation dédiée. La mise à jour
de cette installation et de son serveur de recette se fait sur demande explicite.
La qualification d’une promotion peut utiliser les artefacts exacts dans un
profil isolé.
**Production** reçoit le candidat validé sur le canal de distribution
et le portail privé. Le point de retour est un lot à réactiver au besoin.
[Procédure de promotion](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production)

## Versions et responsabilités

La version serveur `4.0.81` et son point de retour `4.0.80` lisent les données du lanceur dans
`D:\Kiara\donnees-lanceur`. Ce répertoire contient notamment les espaces
privés, les comptes et les données de l’assistant Hermes. Les données ERP
restent au chemin configuré dans le service Projets. La console de développement
utilise `.kiara-dev\lanceur` et les ports 18765 et 18766. Le pont WireGuard des
deux versions installées utilise l’exécutable vérifié dans le répertoire
`client-qwen` de la version active.
[Démarrage et reprise](maintenance/production/README.md)

La 4.0.73 corrige les sauts d’interface pendant un rendu d’image (commit
`056f0e1`) : barre de progression indéterminée et stable, sans interrogation
superflue ni pourcentage fictif, bouton PNG ouvrant le dialogue natif
**Enregistrer sous** côté Windows, repli par sélecteur de fichier et blob sur le
portail, annulation et erreur gérées. Elle reprend les changements d’image
`ef6167f` et `c63f099`, avec la
préparation de version `9c27d18`. Elle réintègre les onze fichiers de stockage déjà actifs en
`4.0.71-stockage` (`5845cc5`), dont `backup_stream.py`, `backup_v3.py`,
`backups.py`, `client_storage.py`, `hermes_backup.py`, `operations.py`,
`restoration.py`, `server_state.py`, `web/workspace.js`, `workspace.py` et
`ESPACES-FRED.txt`. Les quotas de 20 Go par compte et 80 Go au total, ainsi que la
sauvegarde FREDBACKUP3, restent en place. La 4.0.74 utilisait son propre canal et son installateur. Les archives d’images dont un rendu
dépasse 512 px de côté ou dont un PNG dépasse 2 Mio doivent être lues ou
restaurées avec la 4.0.72 ou une version ultérieure ; les données restent intactes.

Conversations sert trois onglets : Conversations, Correcteur et **Créer une
image**. L’onglet image réunit le formulaire, l’aperçu et l’historique. Le
formulaire accepte le prompt négatif, une largeur et une hauteur de 256 à
2 048 px par pas de 32, les étapes, la CFG, le débruitage, l’échantillonneur,
l’ordonnanceur, la graine et le cache. Les 17 tests d’image et les 39 tests
d’intégration du stockage réussissent. Un rendu réel isolé en 2048 × 1024 à
4 étapes avait réussi avant la publication. Le premier rendu réel en production
a depuis abouti : la base de production, lue en lecture seule, montre une tâche
4.0.72 terminée `ready`, avec un PNG 768 × 512 d’en-tête décodé, 25 étapes, CFG 1
et 632 231 octets. Fred a alors constaté des sauts d’interface pendant le rendu ;
la 4.0.73 les corrige, avec enregistrement PNG par dialogue natif.

Les espaces privés disposent de 20 Go par compte et d’un plafond global de
80 Go. Les instantanés SQLite et Hermes volumineux utilisent la sauvegarde
FREDBACKUP3 chiffrée par blocs, avec lecture et restauration des anciens formats.
Le quota est logique et les opérations restent soumises à l’espace libre réel
du disque D:. La sauvegarde locale est conservée sur D: et copiée sur le NAS.

Le moteur local Basalt sert la production avec le runtime exact
`E:\Basalt-RTX40\basalt-rtx40-v0.3.18-windows-x64`, promu le 26 décembre 2026,
et le modèle vérifié par empreinte
`H:\Basalt-data\NemoChonk-Nano-95B-A7B-ACSI.basalt` depuis le 30 décembre 2026.
L’alias API historique reste celui du lanceur. Le [guide Basalt](maintenance/basalt/EXPLOITATION.md)
indique les empreintes des modèles et la procédure de récupération de l’ancien fichier.
Son superviseur, son profil, son état et l’état de retour Maya sont dans
`D:\Kiara\donnees-lanceur\basalt`. Depuis le rechargement de 22 h 39 le
26 décembre, le profil épingle la RTX 4080 par UUID
(`GPU-7d35736d-3ef5-1304-0e9e-1d26021be1a0`) plutôt que par son index
`nvidia-smi`, actuellement 1 ; la génération de validation et le moniteur ont été
revérifiés. Le retour immédiat à la 0.3.16 est conservé
dans `D:\Kiara\moteurs\basalt-retour-0.3.16` avec son manifeste, son profil, son
adaptateur, son superviseur et sa clé Run ; l’ancien runtime reste installé. Le
client Windows le joint en HTTPS public par le relais TCP 443 et affiche son
libellé natif. Le 20 décembre, le client distant, la vision par Hermes, EG2 et
le moniteur ont été vérifiés en production ; le 23 décembre, la production 0.3.16
a été contrôlée en santé, contexte maximal, vision dynamique et quatre
emplacements, avec moniteur HTTP opérationnel, et le candidat a été comparé à
réglages identiques. Le 26 décembre, la recette de Basalt 0.3.18 a confirmé
le moniteur, deux échanges HTTPS et une entrée de 524 152 tokens dans la
fenêtre de 524 288 tokens.

Le mode Gantt introduit en 4.0.32 partage la chronologie et la fiche de tâche entre
le portail et le client Windows. Le portail utilise le service Projets.
Le relais Windows embarque une construction Vite autonome de l’éditeur.
Il utilise le moteur d’ordonnancement partagé et enregistre les fichiers dans
le profil local. **Appliquer** valide l’aperçu en mémoire. La commande
**Enregistrer** écrit le fichier.

| Composant | Version ou contrat | Rôle |
|---|---|---|
| Lanceur et client Windows de transition | 3.5.63 | Services Kiara et migration vers Kiara 4 |
| Bureau Pilote Windows | 4.0.79 relevée sur le poste Fred le 1er janvier | Développement et recette |
| Bureau Production Windows de Fred | 4.0.81 | Bureau partagé embarqué. Canal signé en 4.0.81 et retour immédiat en 4.0.80 |
| Service Projets et portail privé | 4.0.81 | Artefacts du Bureau partagés et propriété personnelle des projets |
| Lanceur de production | 4.0.81 | Quotas et sauvegardes. Retour immédiat en 4.0.80 avec son canal et son installateur |
| Linux | Tauri 4.0.75 AMD64, paquet Debian 4.0.75-2 signé pour installation manuelle | Recette Ubuntu 24.04 WSL réussie. Installation, connexion distante et microphone sur le poste physique à vérifier. |
| Android | 1.0.26, code 27 | Travaux reportés jusqu’à leur reprise explicite |
| Contrat de conversation | 4 | Conversations, outils et approbations existants |
| Identifiants de commandes | Version 2 négociée par `/v1/status` | Rétention bornée et refus du rejeu après expiration |
| Base Workspace | Schéma 2 | Données canoniques et migrations versionnées |
| Paquet partagé | `kiara-shared` 0.1.0 | Validation, HTTP, fichiers protégés, signatures et contrôleur vocal |
| Go du pont | 1.27.4 pour les nouveaux builds | Transport WireGuard et proxies bornés |
| Inférence locale | [Basalt 0.3.18](maintenance/basalt/EXPLOITATION.md) (retour 0.3.16) · [Maya 1.2.33](maintenance/maya/EXPLOITATION.md) et Strata/Qwen4 en secours | Mistral 5 Nano NemoChonk et vision dynamique sur RTX 4080, EG2 sur Quadro P2200. Exécution du moteur séparée du portail et du client |
| Hermes privé | Commit `79651b71bd56efd76d06f3de1df64dde09b58ff3`, patch et verrous locaux | Agent natif et outils autorisés |
| Synthèse | Phonon 0.4.1, voix Tiphaine | Voix française sur CPU |
| Reconnaissance Low Windows | TinyASR français, Silero et Smart Turn | Dictée et conversation locales, en développement |
| Reconnaissance Android | TinyASR français | Dictée et conversation locales, en développement |
| Pack Max actuel | Format 2, `runtime_api` 6 | Whisper Turbo Q5 Vulkan et Phonon CPU |

L’état effectivement installé et les empreintes des livrables sont dans les manifestes de construction et de déploiement. Cette table ne remplace pas leurs preuves de publication.

Le [plan de correction des limites LLM](analyses/plans/PLAN-LIMITES-LLM-KIARA.md)
suit les changements en développement et leurs recettes. La passerelle
distingue la fin confirmée de plusieurs formes d’interruption. Le catalogue
Hermes et les profils locaux prennent leur capacité dans l’état du modèle
chargé. La lecture de suivi fractionne les pièces longues en sections
rattachées à leur révision. La passerelle cède le moteur au dialogue dès qu’une
demande interactive arrive. Le suivi répartit les créneaux libres selon le
dernier passage de chaque affaire et conserve le dernier bilan complet autorisé
pendant la lecture suivante.
Conversations affiche les 40 derniers messages et ouvre les pages précédentes
sur demande. L’historique complet reste la référence pour l’export et pour le
rappel d’un passage après compression Hermes. Windows et le portail
synchronisent cet historique par conversation. Le stockage étendu accepte plus
de 1 000 messages par conversation et jusqu’à 64 Mio par historique, selon le
quota du compte. En cas de retour à la 4.0.65, les messages récents restent
accessibles. Le serveur et le cache Windows chiffré conservent les messages
anciens et les réintègrent avec les nouveaux messages à la reprise.

Sur le poste Windows, exécuter `pwsh -NoProfile -File .\maintenance\Inventaire-Kiara-Windows.ps1` depuis le dépôt pour reproduire le relevé daté. Le JSON distingue la version du canal définie dans le code, celle du client installé pour le compte courant et les cartes que Windows détecte. Pour vérifier l’usage effectif d’une carte, consulter le processus ou le service concerné.

La machine utilise une RTX 4080, une Quadro P2200 et une AMD Radeon RX 7800 XT
ajoutée le 26 décembre 2026. Les bus PCI, index `nvidia-smi`, UUID et
affectations sont enregistrés dans [Positions des GPU](maintenance/GPU-POSITIONS.md).
Basalt, Maya, Strata/Qwen4, ComfyUI et EG2 utilisent les UUID documentés ;
Maya conserve aussi les index entiers requis par son code. Un index `nvidia-smi`
ne doit pas servir d’identité durable. Un nouveau profil de lanceur est initialisé depuis
`lanceur/base-strata.json`. Les installations
existantes conservent le profil de leur répertoire de données. Sur le poste
Fred, les compilations, caches et recettes sont sur D: et les archives
nécessaires à la reprise sont sur le NAS.

## Planification Gantt

- **Serveur.** Le moteur de calcul vit dans `agent/backend/app/services/gantt/` : domaine et contrat d’instantané, ordonnancement, graphe, calendrier, charge, coûts, chemin critique, simulation, application transactionnelle, rapports (`reports/`), échanges (`exchange/`) et lecture/écriture `.gan` (`gan/`). Les routeurs dans `agent/app/main.py` couvrent le planning, ses échanges, les travaux de rapport, WebDAV et la revue des propositions de l’assistant.
- **Données.** Le démarrage ERP appelle `install_gantt_schema`. Celui-ci contrôle les tables du planning et exige une sauvegarde avant la création des tables manquantes ou l’ajout des taux. La transaction d’écriture utilise la révision ERP et conserve le journal dans `project_planning_changes`.
- **Clients.** L’espace de travail web (`agent/web/src/components/gantt/`) porte la grille, les éditeurs, l’aperçu commun, les rapports et les échanges. Le diagramme ouvre l’historique et les références partagés. Le client de bureau donne accès à l’écran local et aux dialogues Tauri pour ouvrir ou enregistrer un fichier `.gan`.
- **Hors ligne.** Le relais édite les copies `.gan` ou `.json` dans le dossier du profil. À la lecture d’un `.gan`, le moteur embarqué restitue les dates calculées, y compris les fins. Le transfert vers un projet partagé exige un choix explicite pour les valeurs divergentes entre le fichier et l’état publié, puis une simulation liée à la révision du projet.
- **Assistant.** `assistant_read`, `assistant_simulation`, `assistant_proposals`, `assistant_evidence` et `resource_scenarios` alimentent un écran de revue ; une proposition porte dates avant/après, sources et révision, et une écriture reste soumise aux droits.
- **Échanges.** L’import `.gan` distingue le mode Dates seules et les modes qui reprennent la structure. L’ordre est enregistré à l’import. À l’export, les dates et la durée d’un groupe sont calculées à partir de ses enfants. L’ordre, la hiérarchie et les dépendances du fichier pilote ont été vérifiés jusqu’au réenregistrement dans GanttProject 3.3.3330.
- **Qualification.** La recette du 26 novembre couvre l’éditeur web relié à une base isolée, l’aller-retour `.gan` natif, l’annulation d’une modification et la restauration de la base. Le fichier fourni n’exerce ni jalons ni ressources. [Recette pilote](agent/docs/gantt/reprise-projets-pilotes.md#recette-du-26-novembre-2026) · [Parité](agent/docs/gantt/parite.md) · [Qualification des plateformes](agent/docs/gantt/qualification-plateformes.md)

## Projets et Conversations

- **Accès** — Le lanceur supervise le service Projets. Le portail privé Kiara s’ouvre sous `/kiara/` et accepte les anciens liens sous `/agent/`. Chaque compte possède ses propres projets et son carnet personnel. Depuis le 21 décembre 2026, le service Projets borne les autorisations signées à la propriété enregistrée dans `project_ownership`. La création d'un projet privé enregistre son propriétaire dans la transaction ERP. Les habilitations des intégrations restent distinctes. [Correctif de cloisonnement](audits/2026-11-15-fusion-kiara/BASCULE.md#correctif-urgent-de-cloisonnement-des-projets-4073)
- **Données** — Les bases ERP et Brain et les fichiers de projet sont côté serveur. Les nouveaux documents rejoignent les dossiers clients sur D:. La sauvegarde chiffrée inclut les deux bases et les dossiers clients. Une copie NAS a été restaurée dans un dossier isolé.
- **Fichiers personnels.** Le Bureau et le portail utilisent l’API privée `/v1/personal-files`. Le dépôt envoie le fichier en une seule requête. Depuis la 4.0.80, le Bureau et le portail acceptent les dépôts de plus de cinq minutes. WireGuard permet au Bureau de transférer les fichiers qui dépassent la limite HTTPS de Cloudflare. Le serveur déduit le compte de l’accès authentifié. L’explorateur charge chaque branche à la demande et conserve le chemin du dossier courant. Le dépôt passe par le contrôle antivirus avant que le serveur rende le fichier téléchargeable. [Plan et critères de recette](analyses/2026-12-06-plan-integration-fichiers-personnels-kiara.md)
- **Recherche.** Qwen local répond avec des citations tirées des sources autorisées. EmbeddingGemma 2 (EG2) doit rester chargé et disponible tant que le serveur Kiara fonctionne, y compris pendant les changements de modèle de conversation. Sur le poste Fred, [La configuration EG2](lanceur/MEMOIRE-EG2.md) cible la Quadro P2200 en float32 avec un secours CPU. Les vecteurs de recherche sont conservés en float32. Les images et l’audio sont recherchés à partir du texte extrait. Les deux anciens runtimes LiteRT ont été retirés.
  Avant une bascule de version du serveur, vérifier que le dossier d’exécution dispose des poids EG2 et des runtimes GPU et CPU, puis contrôler l’état « prêt » et exécuter une recherche après le démarrage.
- **Suivi d’affaires.** Le service Projets produit un bilan à partir des indicateurs Sage/XProji et des sources attribuées à l’affaire. Ce suivi est désactivé par défaut. Les propositions de dates passent par la revue des jalons, sans modifier les échéances officielles. [Contrat de suivi](agent/docs/61_PROJECT_AUTONOMY.md)
- **Mails et réunions.** La liaison Thunderbird collecte les dossiers sélectionnés sur le poste associé. Les imports, le classement manuel, le rejet et le brouillon ont été validés sur le poste Fred. Le classement automatique s’applique à partir d’un score de 75 %. Dans Réunions, le Bureau présente les notes, la transcription et le compte rendu. Le serveur transcrit l’audio conservé d’une séance rattachée à un projet, puis prépare le brouillon du compte rendu.
- **Interface.** Dans Conversations, le sélecteur Projet et la case Éphémère se trouvent dans la barre du chat. Le même composeur sert aux échanges personnels et de projet, avec leurs brouillons respectifs. Historique permet de rouvrir les échanges enregistrés et les réponses donnent accès aux sources citées. La fiche projet affiche son assistant à droite.
- **Images.** Une file serveur transmet une seule génération à la fois à ComfyUI. Stable Diffusion 1.5 FP16 tourne sur la RTX 4080 et le VAE décode sur CPU. Le formulaire de la vue **Créer une image** couvre le prompt négatif, les dimensions de 256 à 2 048 px, les étapes, la CFG, le débruitage, l’échantillonneur, l’ordonnanceur, la graine et le cache, avec aperçu et historique. Les PNG sont liés à l’accès et à la conversation personnelle. [Création d’images](lanceur/IMAGES-CONVERSATIONS.md)
- **Schémas.** Hermes appelle `fred_mermaid`, qui transforme les étapes et les liens en SVG dans un Chromium local sans réseau. Les références aux schémas suivent l’historique de leurs réponses. [Schémas Mermaid](lanceur/MERMAID-CONVERSATIONS.md)
- **Notes.** Le portail réunit les notes privées de l’opérateur et les notes des projets actifs auxquels il a accès. L’éditeur riche permet le collage direct d’images. Les pièces jointes et l’historique des notes de projet relèvent de l’ERP, qui conserve également les versions et images des notes personnelles. [Guide d’utilisation](GUIDE-ASSISTANT-KIARA.md#prendre-des-notes-dans-kiara)
- **Vocal.** La conversation vocale et la dictée sont disponibles dans le composeur Windows. Le web privé indique où ouvrir le client Windows pour utiliser le microphone.
- **Réglages.** Le menu reste visible pendant que la rubrique sélectionnée s’affiche à droite. Le client Windows et le portail servent les formulaires du compte et de l’appareil via un panneau authentifié limité à la même origine. Les mises à jour utilisent le relais du client et le canal signé. [Recette des réglages](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4015)
- **Apparence.** L’entrée unique **Réglages → Apparence** intègre l’éditeur partagé de Conversations dans l’espace unifié. Le navigateur transmet ses changements de stockage à la fenêtre qui héberge le formulaire. Conversations, l’espace Projets et ses vues Gantt, ainsi que le planning hors ligne, appliquent les couleurs personnalisées par rôle. Les modes clair et sombre sélectionnent chacun leur palette dans la même préférence. Le relais Windows valide et conserve les deux palettes dans le profil chiffré. Le portail les conserve dans le navigateur. La lecture reste compatible avec un profil contenant une palette commune.
**Navigateur du Bureau Windows.** Le raccourci **Ctrl + Maj + B** ouvre Chromium. La première utilisation télécharge 145,5 Mo depuis Kiara et vérifie le complément avant extraction. OpenCode accède à la page partagée via MCP et Playwright. La sortie Internet directe ou via WireGuard est indépendante du transport du Bureau. [Guide du navigateur](GUIDE-ASSISTANT-KIARA.md#naviguer-avec-kiara-sur-windows)

- **Distribution.** La console sert la version Windows indiquée par `DESKTOP_INSTALLER_VERSION` dans le lanceur actif, avec le manifeste Ed25519. Les versions serveur sont préparées dans `D:\Serveur IA\installation-kiara\versions`, et la tâche d’ouverture de session y sélectionne la version après bascule. Le retour 4.0.80 démarre depuis `D:\Serveur IA\installation-kiara\versions\4.0.80-sans-hermes`, avec son canal et son installateur. Le canal Linux AMD64 est distinct. Le client classique 3.5.63 reste un chemin de migration. Le point de retour est l'archivage exploitable de l'édition précédente. [Publication 4.0.81](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-4081-du-bureau-et-du-portail)

Le [plan global](analyses/plans/PLAN-GLOBAL-SERVEUR-FRED.md) reprend les vérifications qui restent à faire et le report des imports Sage.

## Organisation du code

Le bureau et la navigation des fenêtres sont portés par le frontend Projets.
Le relais Windows sert le bundle embarqué et ouvre Conversations dans la fenêtre
native. Les fenêtres réutilisent les vues métier du portail, dont Projet et
son sélecteur. Le moteur Gantt et les données de travail hors ligne restent
attachés au profil local.

Le serveur reste un monolithe modulaire, avec des processus séparés pour les moteurs. `lanceur/app.py` pilote la console et `remote.py` la passerelle. Workspace garde la transaction et le contrôle d’accès. Les opérations sont réparties dans `workspace_project.py`, `workspace_document.py`, `workspace_conversation.py`, `workspace_memory.py` et `workspace_knowledge.py`. Le service Projets gère ses traitements dans `agent/app/services/workspace_jobs.py`.

`memory_service.py` porte les règles de mémoire des deux protocoles. `assistant_commands.py` orchestre les commandes ; `assistant_repository.py` fournit les primitives de stockage et `command_journal.py` leur idempotence. Les adaptateurs historiques n’inventent pas de révision pour un brouillon.

`shared/kiara_shared` est un paquet installé explicitement dans les environnements serveur et constructeur. Le serveur importe ses primitives directement. Les anciens noms de modules Windows restent des alias de compatibilité. Aucun chargement dynamique du contrôleur vocal depuis un fichier du client n’est nécessaire.

Les sources HTML/CSS/JS Windows restent la base de l’interface. Android fournit ses capacités et ses vues natives dans `client-android/mobile-ui`. Les régions de code adaptées ont des noms stables, déclarés dans `platform-adapters.json` ; le générateur vérifie leur présence et leur unicité. Les remplacements de libellés servent uniquement aux différences de vocabulaire de plateforme. Les assets Android sont générés, puis vérifiés, et ne se modifient pas à la main.

## Autorités des données

- ERP et Brain portent le portefeuille de projets Kiara et ses données métier.
- Workspace SQLite porte les espaces privés Kiara, les accès, les souvenirs, les conversations publiées, les commandes et les notifications.
- Historique protégé du client : copie locale et brouillons pour le fonctionnement hors ligne ; les conflits se résolvent par synchronisation.
- Sessions Hermes : état natif du moteur et projection liée au périmètre Kiara.
- Index EG2, chunks et exports : données dérivées, invalidables ou reconstructibles.
- Sauvegardes chiffrées : récupération et portabilité, avec les procédures de clés existantes.

La console distingue l’archive Projets, la sauvegarde globale, la copie secondaire
et la dernière restauration vérifiée. Une sauvegarde automatique interrompue
reprend au prochain horaire configuré. Les retraits de rétention disposent d’un
journal pour terminer ou reprendre une opération interrompue.

La [matrice des autorités et échanges](maintenance/CONTRATS-DONNEES.md) précise identités, révisions et projections. Les caches et sauvegardes ont donc une fonction propre. Une opération métier possède une implémentation canonique, même lorsqu’elle dispose de plusieurs adaptateurs.

Le lanceur conserve dans `activite-clients.json`, sous `KIARA_DATA_DIR`, les compteurs quotidiens de connexions et de durée ainsi que le dernier contact par identifiant d’accès. Lors d’un enregistrement ou d’une consultation, il conserve les 180 jours calendaires, jour courant compris. Le détail du stockage et du suivi figure dans la documentation du lanceur. [Statistiques d’activité des clients](lanceur/ACTIVITE-CLIENTS.md).

## Concurrence, saturation et migrations

Chaque modification ou suppression d’un souvenir fournit sa révision. Une version périmée provoque un conflit ; l’éditeur conserve le brouillon et propose de recharger explicitement la version du serveur. Les anciens clients qui ne transmettent aucune révision doivent être mis à jour pour modifier leurs souvenirs.

Les nouvelles demandes de commandes portent un identifiant `v2_` avec date et nonce. Le client choisit ce format uniquement lorsque le serveur l’annonce et compense son horloge avec l’heure du serveur. Les clients et API historiques continuent à utiliser leurs identifiants opaques. Les adaptateurs conservent l’identité d’une demande lors d’un nouvel essai.

Le journal conserve au maximum 5 000 reçus datés par accès, avec une rétention de 30 jours. Lors du compactage, une limite durable interdit de rejouer les demandes retirées ; elle est incluse dans les sauvegardes et exports clients. Les reçus opaques anciens ne sont pas supprimés à l’aveugle : leur réserve de compatibilité est bornée à 5 000 et exige ensuite un client actuel. Oubli et annulation utilisent une voie de récupération qui reste disponible à quota plein pour les nouvelles commandes.

Le schéma 2 ajoute les index de lecture et le registre de migration. L’absence d’un ancien marqueur de réinitialisation n’efface plus les conversations. Un cache chiffré valide est conservé ; un cache inconnu reste disponible dans un fichier protégé de récupération. Les anciens schémas de sauvegarde restent reconnus explicitement avant migration ; le SQL fourni par une archive n’est pas exécuté comme une nouvelle définition de schéma.

## Environnements et déploiement

Sept profils sont verrouillés : Strata, EG2 CPU de secours, EG2 CUDA, voix serveur, conversation Windows, Hermes privé et construction Windows. Le runtime et les budgets d’EG2 figurent dans `lanceur/eg2-runtime.json`. Le profil local du lanceur fixe la répartition des modèles entre les cartes. Le constructeur est dans `toolchain/build-python` ; PyInstaller n’est plus nécessaire dans le runtime Strata. Strata n’hérite plus des bibliothèques de l’outillage Codex.

Le runtime Hermes privé est sélectionné avant toute consultation de l’installation personnelle. Le pointeur déclare ses sources, Python, dépendances et outils. Les répertoires de dépendances partagés conservés lors de la migration restent des prérequis explicites ; retirer l’installation personnelle ne doit pas entraîner la suppression de ces répertoires tant qu’ils sont référencés.

`KIARA_DATA_DIR` permet d’utiliser un répertoire de données distinct, avec le chemin historique `lanceur` comme valeur par défaut. `KIARA_RUNTIME_PYTHON` permet de choisir le Python d’exécution. Changer un emplacement de données exige une sauvegarde vérifiée et une restauration par la procédure existante ; définir un dossier vide ne déplace pas les accès ni leurs clés.

Les manifestes distinguent `server`, `windows`, `android` et, si nécessaire, `voice`. Le manifeste d’ensemble refuse un binaire ou des sources modifiés depuis la construction et exige tous les groupes de validation. Le paquet serveur de sources exclut les données privées, modèles et secrets. Les distributions signées et les anciennes versions restent gérées par les procédures de reconstruction et de retour existantes.

## Diagnostic et performance

Les lectures de l’espace utilisent des requêtes par lots ; leur nombre ne dépend plus du nombre de projets. Les index couvrent propriétaire, projet et date. Les quotas restent vérifiés sur les données réelles dans la transaction.

La console expose les mesures d’attente du verrou, de transaction et de snapshot : nombre d’échantillons, médiane et p95. Les diagnostics sont bornés et limités aux catégories, durées, composants et références ; les prompts, documents et sorties brutes des workers n’y sont pas enregistrés. Les erreurs restent visibles dans les parcours utilisateur et leurs références dans le journal administratif.

## Validation et documentation

Le point d’entrée est `maintenance/verify_project.py`. Il agrège les résultats et écrit les preuves dans un répertoire d’exécution. Les tests UI utilisent tous ce répertoire et ne remplacent plus les captures historiques. Voir [RECONSTRUIRE-FRED.md](RECONSTRUIRE-FRED.md) pour les commandes, puis [la matrice des compatibilités vocales](client-voice/COMPATIBILITE.md).

Les [audits](audits/2026-10-25-global/RAPPORT.md), recherches et dossiers de maintenance datés décrivent les décisions et états passés. Le [suivi des corrections](maintenance/2026-10-26-correctifs-audit-global/AVANCEMENT.md) indique les validations et les limites de cette livraison.

La [matrice des compatibilités](maintenance/COMPATIBILITE.md) indique les responsabilités et les conditions de retrait des anciens clients, routes et formats.

## Conversations Windows avec OpenCode local

Le [candidat Windows et ses recettes](recherche/opencode-local/README.md) intègrent OpenCode 2.6.7 au relais géré du Bureau 4.0.75. Chaque tour écrit admissible lance un processus natif temporaire. Le relais lui présente un accès borné à l’inférence Kiara et des outils MCP selon le profil choisi. Le Bureau conserve le fil, la passerelle contrôle les droits, Workspace enregistre les décisions approuvées et le relais garde les reçus de reprise. Le lanceur permet de rouvrir le même profil de recette avec Hermes. Les éditions installées utilisent toujours leur moteur publié.
