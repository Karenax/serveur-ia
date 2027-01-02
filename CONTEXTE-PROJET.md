# Contexte de reprise — serveur Kiara

Mise à jour du 2 janvier 2027.

La [livraison 4.0.81](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-4081-du-bureau-et-du-portail) est active sur le serveur, le portail privé et le Bureau Windows. Le démarrage automatique et le canal signé visent la 4.0.81. Le retour immédiat est la 4.0.80. Le Bureau Pilote est en 4.0.79.

**Navigateur du Bureau Windows.** Le raccourci **Ctrl + Maj + B** ouvre Chromium. La première utilisation télécharge 145,5 Mo depuis Kiara et vérifie le complément avant extraction. OpenCode accède à la page partagée via MCP et Playwright. La sortie Internet directe ou via WireGuard est indépendante du transport du Bureau. [Guide du navigateur](GUIDE-ASSISTANT-KIARA.md#naviguer-avec-kiara-sur-windows)

**Mes fichiers** accepte désormais les dépôts de plus de cinq minutes. Pour les gros fichiers, utiliser WireGuard dans le Bureau Windows. Cloudflare a refusé une requête HTTPS annonçant 680 Mo. Le dépôt fictif de 680 Mio a réussi en local. [Guide de l’explorateur](GUIDE-ASSISTANT-KIARA.md#explorer-ses-fichiers)

Le 30 décembre, Basalt 0.3.18 a chargé Mistral 5 Nano ACSI v8 en production.
La console et le démarrage automatique conservent le même alias. Le serveur
a répondu sur deux tours puis à nouveau après suppression des anciens poids.
Le moniteur a affiché la génération. Le débit de lecture restait sans valeur.
Le portail demandait une clé, donc le parcours distant authentifié reste à vérifier.
Le profil de retour du moteur 0.3.16 pointe également vers ACSI. Ses empreintes
ont été vérifiées sans démarrage. Voir le [guide Basalt](maintenance/basalt/EXPLOITATION.md).

Le 26 décembre, Fred a pu saisir et envoyer trois messages pendant trois contrôles périodiques sur le Bureau et le portail 4.0.77 en HTTPS. EG2 est prêt sur la Quadro P2200.

Le 26 décembre 2026 à 22 h 51, l’ajout d’une **AMD Radeon RX 7800 XT** et le
redémarrage de Windows ont changé la disposition des cartes. Les bus PCI, index
`nvidia-smi`, UUID et affectations sont enregistrés dans
[Positions des GPU](maintenance/GPU-POSITIONS.md). Basalt 0.3.18 a été rechargé à
22 h 39 : les profils source et installé ciblent la RTX 4080 par UUID, la
génération de validation et le moniteur sont validés, et EG2 reste prêt sur la
Quadro P2200.

Le profil Maya de secours a été réaligné à 22 h 59 : `maintenance/maya/maya.json`
et le profil installé fixent la RTX 4080 puis la Quadro P2200 par UUID, avec les
index entiers requis par Maya. La recette réelle de 23 h 03 a validé le modèle sur
la RTX et la vision sur la Quadro : chargement en 83 s, 36 tokens, moniteur valide,
image lue à 39 % et 55 observations du processus sur la Quadro. Maya a été arrêtée
puis Basalt restauré à 23 h 07 (62,4 s, 21 tokens), avec EG2 et ComfyUI préservés.
Les retours Basalt 0.3.14/0.3.16 et Maya 1.2.26 ont aussi été réalignés et
ré-empreintés à 23 h 02 ; leurs chargements réels restent à requalifier.

Le [lot commun Kiara 4.0.75](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4075-windows-et-linux)
a été publié sur Windows et le portail puis vérifié le 21 décembre à 18 h 09 min
26 s. Son point de retour était la 4.0.74. Les sources applicatives et le prototype
de mémoire ont été poussés sur `main` (`21e8be5`, `678446c`). Basalt a été remis
en service après le correctif d'authentification des superviseurs (`eaac244`).
EG2 est prêt sur la Quadro P2200. Le ZIP Linux AMD64 4.0.75 corrigé est disponible
dans `installation-kiara/lots/4.0.75` et a passé l'installation Debian et la
recette visuelle isolée sous WSL. L'installation sur le poste physique de Niko
et sa connexion distante restent à vérifier.

Le [correctif urgent de cloisonnement des projets](audits/2026-11-15-fusion-kiara/BASCULE.md#correctif-urgent-de-cloisonnement-des-projets-4073)
est actif en production sur le service Projets de la 4.0.75. Fred possède 16
projets, Niko en possède un, Didou et Thom n'en possèdent encore aucun. Les
quatre comptes ont été réactivés après vérification de leur périmètre par l'API
et le portail authentifié. La politique de partage implicite des projets a été
retirée. Le point de retour 4.0.74 contient ces correctifs. Au passage en 4.0.75,
les attributions de production ont été revérifiées en lecture seule. La recette
isolée 4.0.75 couvre les comptes propriétaires et le compte sans projet. La
répétition des 51 ouvertures directes sur les quatre comptes réels reste à faire.

La [publication 4.0.74](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4074)
a été vérifiée le 21 décembre à 12 h 11 min 45 s. Le serveur, le portail,
le client Windows installé et le démarrage automatique sont alignés. Le
contrôle du compagnon a validé le correctif ERP/Brain (`0ec2766`). Le reçu
de publication figure dans `installation-kiara/lots/4.0.74/publication-reussie.json`.

Consulter les [versions et points de retour](ARCHITECTURE-ACTUELLE.md#versions-et-responsabilités)
avant toute intervention. Le lanceur actif est `4.0.81`. Le point de retour
immédiat est `4.0.80`, avec son canal et son installateur. Le Bureau
Pilote se met à jour sur demande explicite.

La 4.0.73 corrige les sauts d’interface constatés pendant un rendu d’image
(commit `056f0e1`) : barre de progression indéterminée et stable, sans
interrogation superflue ni pourcentage fictif, bouton PNG ouvrant le dialogue
natif **Enregistrer sous** côté Windows, repli par sélecteur de fichier et blob
sur le portail, annulation et erreur gérées. Les tests d’interface couvrent trois
tailles et deux thèmes, huit tests Rust passent et l’UX ne remonte aucun
avertissement. Elle reprend les changements d’image `ef6167f` et `c63f099`,
avec la préparation de version `9c27d18`, et les onze fichiers de stockage déjà
actifs en `4.0.71-stockage` (`5845cc5`). Le quota des espaces privés reste à 20 Go par accès
et 80 Go au total, et la sauvegarde conserve le format chiffré FREDBACKUP3 en flux
avec la lecture des deux formats précédents. Les données et sauvegardes locales
restent sur D:, avec la copie secondaire NAS.

La vue **Créer une image** est désormais servie en production. Conversations
propose trois onglets — Conversations, Correcteur et **Créer une image** — et
l’onglet image réunit un formulaire de réglages, l’aperçu et l’historique. Le
formulaire couvre le prompt négatif, les dimensions de 256 à 2 048, les étapes,
la CFG, le débruitage, l’échantillonneur, l’ordonnanceur, la graine et le cache.
Les 17 tests d’image et les 39 tests d’intégration du stockage réussissent. Un
rendu réel isolé en 2048 × 1024 à 4 étapes avait réussi avant la publication. Le
premier rendu réel en production a depuis abouti : la base de production, lue en
lecture seule, montre une tâche 4.0.72 terminée `ready`, avec un PNG 768 × 512
d’en-tête décodé, 25 étapes, CFG 1 et 632 231 octets. Les sauts d’interface
constatés alors par Fred sont corrigés depuis la 4.0.73.

Le 26 décembre 2026, Basalt 0.3.18 a remplacé la 0.3.16 en production après
trois séries réussies de quatre conversations simultanées. La passerelle locale,
EG2 et le moniteur actif ont été vérifiés. Le retour immédiat est la 0.3.16.

Le 23 décembre 2026, le runtime Basalt de production est passé de 0.3.14 à
**0.3.16** sur la RTX 4080, avec la vision dynamique sur cette carte et EG2 sur
la P2200. Le runtime actif est
`E:\Basalt-RTX40\basalt-rtx40-v0.3.16-windows-x64` ; le modèle
`Mistral-5-Nano-Uncensored-Basalt` et son empreinte sont inchangés, le profil à
quatre emplacements et 524 288 tokens de contexte est repris tel quel, et le
rapport `/health` annonce la version 0.3.16 chargée. L’archive du candidat a pour
SHA256 `5f2640437fa4df1732ec573e7e19d4d9dcbf6bb5786ceab53ad2f5ec67716605`
et l’exécutable `D14117C4A332350F127D32505CBFF5C0289DD8BFA6B05445F123751B954AB981`.
Les deux DLL cuBLAS 13 absentes de l’archive ont été recopiées depuis le runtime
0.3.14, empreintes identiques. Le retour immédiat à la 0.3.14 est préparé dans
`D:\Kiara\moteurs\basalt-retour-0.3.14` (manifeste, profil, adaptateur,
superviseur et clé Run 0.3.14) et l’ancien runtime reste installé. Maya 1.2.33
reste le secours, `KiaraBasalt` est actif et `KiaraMaya` retiré. Après promotion,
le moteur a démarré en 52,3 s avec une RAM globale de 104,85 Gio, quatre
emplacements accordés et le moniteur HTTP opérationnel. À réglages identiques,
la génération courte progresse de 40,8 à 48,6 t/s en médiane (+19 %) et le
préfill médian de 2 000 tokens de 857,3 à 1 199,5 t/s (+40 %) ; le banc à quatre
requêtes simultanées reste correct. La recette visuelle du candidat a été faite avec LUNA ; le
contrôle visuel après bascule et le plein contexte 524K n’ont pas été vérifiés.
La publication 4.0.71 conservait déjà les quatre emplacements Basalt et EG2 sur
la P2200 ; la 4.0.72 les conserve et la 4.0.73 les reprend. [Basalt](maintenance/basalt/EXPLOITATION.md) ·
[Maya](maintenance/maya/EXPLOITATION.md)

La réintégration de sources sur `main` est distincte de cette livraison : elle
rattache les documents, les outils de signature Linux et leurs vérifications aux
sources courantes. La livraison 4.0.71 a ensuite qualifié les artefacts Windows
et le portail et comprend la correction de création d’images avec Qwen Image 2.1.
La 4.0.72 a qualifié à son tour les artefacts Windows et le portail, avec la vue
complète de création d’images. La 4.0.73 qualifie le correctif de stabilité de
cette vue et l’enregistrement PNG par dialogue natif.

Le [correctif 4.0.66](audits/2026-11-15-fusion-kiara/BASCULE.md#correctif-kiara-4066)
a introduit la reprise des réponses locales. Hermes poursuit les réponses locales tant que
le moteur progresse dans le contexte disponible. L’annulation et la détection
des blocages restent actives. Le [plan de correction des limites LLM](analyses/plans/PLAN-LIMITES-LLM-KIARA.md)
consigne les recettes et les travaux ouverts.

Depuis le 12 décembre, la production et son retour utilisent `D:\Kiara\donnees-lanceur` pour les comptes, les espaces privés, les historiques et la supervision Hermes. La console de développement utilise `.kiara-dev\lanceur`. Le catalogue Projets conserve son emplacement configuré. [Architecture](ARCHITECTURE-ACTUELLE.md) · [Suivi de l’audit](analyses/2026-12-11-audit-code-et-cloisonnement-kiara.md#suivi-des-corrections-dans-les-sources)

Projet propose cinq rubriques. Les 16 adresses historiques ouvrent leurs vues
correspondantes. **Plus** donne accès aux outils secondaires de Planning. Le
cadran est dans Réglages → Apparence.
[Procédure de promotion](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production)

Le [suivi automatique par affaire](agent/docs/61_PROJECT_AUTONOMY.md) est en mode
**Observation et propositions** par défaut pour les nouveaux projets actifs
quand le service de suivi est disponible. Les bilans, questions et propositions sont accessibles dans
la conversation du projet. Les modifications de planning exigent une confirmation. Dans Réunions,
relire le brouillon du compte rendu avant de le publier.

Le bureau Windows ouvre les applications
dans des fenêtres indépendantes. Projet dispose d’un sélecteur commun et
s’ouvre sur le suivi des jalons. Les applications ouvertes sont affichées
à droite de la recherche. Conversations s’ouvre dans une fenêtre native.

Le 6 décembre, **Bureau Pilote** a reçu l’explorateur **Mes fichiers**
dans son installation locale et sur son serveur de recette. Le raccourci Bureau
Pilote du menu Démarrer ouvre le profil de test. Le dossier **Exemple explorateur**
contient un sous-dossier et des fichiers fictifs pour la prise en main.
[Guide de l’explorateur](GUIDE-ASSISTANT-KIARA.md#explorer-ses-fichiers)

Conversations personnelles propose **Créer une image** avec ComfyUI et une file
serveur qui ne lance qu’un rendu à la fois. Depuis la 4.0.72, l’onglet **Créer
une image** réunit le formulaire de réglages, l’aperçu et l’historique de la
conversation. Hermes affiche les schémas Mermaid dans ses réponses. Le sélecteur
de réflexion du composeur compact transmet le niveau choisi.
EG2 doit rester disponible pendant les changements de modèle et les rendus.
[Configuration de la recherche](lanceur/MEMOIRE-EG2.md) · [Images](lanceur/IMAGES-CONVERSATIONS.md) · [Schémas](lanceur/MERMAID-CONVERSATIONS.md)

## Fonctions et compatibilité

Le **mode Gantt** s’ouvre dans **Projet → Planning**.
Le diagramme peut occuper tout l’espace et la tâche sélectionnée se modifie
dans une fiche latérale. Windows embarque le même éditeur hors ligne.
L’accès au planning local est disponible depuis l’écran de connexion.
Sur la copie du 0753, l’import, la modification, l’export GanttProject
et le retour arrière ont été vérifiés dans le client Windows de recette.
La mise à niveau NSIS depuis la 4.0.31, jouée sur un profil isolé, a
conservé le planning local, les deux palettes et le brouillon.
[Recette de l’éditeur Gantt](agent/docs/gantt/recette-editeur.md#mode-gantt-et-éditeur-hors-ligne)

**Réglages → Apparence** réunit le thème, la police, la taille du texte,
la densité et les 14 couleurs de Kiara dans l’interface unifiée. La palette
s’applique à Conversations, Projets et au diagramme Gantt. Le planning local
hérite aussi des couleurs. L’ancien raccourci de Conversations ouvre la même
rubrique quand l’espace de travail est disponible. La réinitialisation
rétablit les couleurs du mode affiché. Les modes clair et sombre disposent
de deux palettes indépendantes. Le mode « Comme le système » suit le thème
actif. Le bouton **Rétablir les couleurs par défaut** est au-dessus des
sélecteurs. Les couleurs de l’ancienne palette commune sont reprises dans
le mode actif lors de la migration.

Windows conserve la palette dans les préférences chiffrées du profil.
Sur le portail, les préférences restent dans le navigateur. Les vues
partagent la palette enregistrée sur leur origine et réagissent aux
changements ouverts dans une autre vue.

Le lanceur Kiara supervise le service Projets.
Conversations réunit le composeur, l’historique et l’assistant de projet, avec
les brouillons, le choix du projet et le mode éphémère. Les échanges enregistrés
se rouvrent depuis Historique et les sources citées s’ouvrent depuis les réponses.

Le canal Windows utilise un manifeste Ed25519 et un installateur sans
Authenticode. La **3.5.63** reste la
référence du canal classique. Les paquets Linux et Android ont leur propre
qualification et suivent un calendrier distinct.

Depuis le 18 novembre 2026, les travaux d’interface ciblent le bureau Windows
et le web privé. L’audit couvre aussi le client Tauri Linux et son candidat de
recette. Les essais bureau se font en 720p, 1080p et WQHD. Android est mis de
côté jusqu’à sa reprise explicite. Voir les [consignes UX](maintenance/ux-ui/README.md)
et le [suivi de l’audit](audits/2026-11-16-architecture-interface/AVANCEMENT.md).
L’[audit de cohérence](audits/2026-11-18-coherence-interface/RAPPORT.md) documente
les réglages, la navigation et les notes.

L’[analyse du circuit de l’information](analyses/2026-11-19-workflow-information-kiara.html)
décrit l’entrée des sources, leur indexation par EG2 et leur utilisation par Qwen.

## Planification Gantt

Le [plan de réalisation du moteur Gantt Kiara](agent/docs/PLAN-GANTT-KIARA.md)
décrit la réimplémentation indépendante du calcul, l’aller-retour `.gan`,
l’éditeur Windows Tauri et web privé, les échanges et les outils de l’assistant.
La référence fonctionnelle est GanttProject Desktop 3.3.3330. Dans Projets,
l’éditeur associe un tableau hiérarchique à un diagramme interactif. Il permet de
gérer tâches, groupes, jalons, liens, calendriers et ressources. Le moteur calcule
les dates, le chemin critique, la charge et les coûts. Les propositions de
l’assistant passent par une simulation et une validation explicite.

**Pilotage → Planning** ouvre le diagramme. Le bandeau sous la grille garde les
dates simulées, l’impact sur la livraison et les actions de validation accessibles.
Les références de projet sont partagées et la simulation recalcule le chemin
critique. Un jalon sans date peut être placé au clavier depuis sa ligne.

L’import complet `.gan` reprend aussi les liens, ressources, affectations,
absences et le calendrier. L’import Dates seules reste disponible. Le client
Windows raccorde les dialogues Tauri et permet d’éditer un fichier local hors
ligne, puis de le rattacher à un projet partagé après aperçu.

La recette du 27 novembre sur une copie du 0753 a validé la fin du 30/11 après
réouverture hors ligne, le transfert avec arbitrage explicite des valeurs
divergentes et le réimport à zéro opération après réenregistrement dans
GanttProject. Le portail de recette authentifié a passé les contrôles éditeur,
lecteur et révocation. [Qualification](agent/docs/gantt/qualification-plateformes.md#corrections-hors-ligne-et-nouvelle-qualification)

La recette du 26 novembre a utilisé une copie fournie par Fred contenant cinq
lignes, un groupe et trois dépendances. Elle a vérifié l’import, la propagation
des modifications, le réenregistrement natif du réexport dans GanttProject,
l’annulation d’une édition et la restauration de la base isolée. Les correctifs
préservent l’ordre des tâches, la durée des groupes et l’absence de modification
lors d’un réimport identique. Ce fichier ne contient ni jalons ni ressources.
[Recette pilote](agent/docs/gantt/reprise-projets-pilotes.md#recette-du-26-novembre-2026)

Le profil 3.3.3330 est le seul qualifié pour cet aller-retour. La reprise des
baselines, les extensions opaques du `.gan` et la qualification Linux restent
ouvertes. Les preuves, les écarts par fonction et les contrôles de livraison
sont indexés dans la [documentation Gantt](agent/docs/gantt/README.md).

## Repères de travail

Le dépôt de travail est `D:\Serveur IA`. Préparer les versions dans
`installation-kiara/versions` et placer les fichiers temporaires dans `D:\temp`.
Conserver uniquement les éléments nécessaires à la publication ou à la reprise
sur [le NAS](ARCHIVES-ET-PREUVES.md) après vérification de la copie. Voir [l’architecture](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
et [la publication avec retour arrière](audits/2026-11-15-fusion-kiara/BASCULE.md).

Les versions et décisions antérieures figurent dans l’historique [d’octobre et novembre 2026](analyses/historique/HISTORIQUE-PROJET-OCTOBRE-NOVEMBRE-2026.md).

**26 décembre 2026 — candidat OpenCode pour le Bureau Windows.** Le [dossier de recette](recherche/opencode-local/README.md) décrit le lancement avec le profil de Fred en HTTPS, le retour à Hermes, les droits et les scénarios exercés. Le chat a répondu avec Basalt puis avec Maya-L après la bascule automatique du serveur. Les citations Workspace, les accords, la fenêtre fictive et la réouverture des fils sur le même poste ont été testés. La reprise des références sur un autre poste et l’arrêt de Hermes sur une installation représentative restent ouverts.
