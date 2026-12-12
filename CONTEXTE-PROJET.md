# Contexte de reprise — serveur Kiara

Mise à jour du 12 décembre 2026.

Le poste Fred utilise Kiara.exe 4.0.54 depuis le 12 décembre. Le relais et la capture ont été remplacés avec le Bureau depuis le MSI vérifié, sans seconde installation. Le retour local est dans installation-kiara/versions/4.0.53/client-local. La recette Windows a couvert 24 vues, 16 accès historiques et trois tailles d’écran. Le canal de téléchargement, le serveur et le portail restent en 4.0.53.

La [4.0.54 en préparation](audits/2026-11-15-fusion-kiara/BASCULE.md#candidat-kiara-4054)
réunit la refonte du Bureau et les corrections de cloisonnement. Le
[guide utilisateur](GUIDE-ASSISTANT-KIARA.md#retrouver-une-application-ou-un-projet)
décrit les nouveaux parcours. La version distribuée reste celle du tableau
jusqu’à la validation de la bascule. La construction de l’installateur NSIS est
[bloquée par une détection Defender sur une dépendance NSIS](audits/2026-11-15-fusion-kiara/BASCULE.md#état-de-la-préparation-du-12-décembre).

Le Bureau Kiara a deux éditions actives.

| Édition | Usage |
| --- | --- |
| **Bureau Pilote** | Développement et recette, avec le profil de test et les données fictives. |
| **Production 4.0.53** | Client Windows distribué et portail privé. Le point de retour est la 4.0.52. |

Depuis le 12 décembre, la production et son retour utilisent `D:\Kiara\donnees-lanceur` pour les comptes, les espaces privés, les historiques et la supervision Hermes. La console de développement utilise `.kiara-dev\lanceur`. Le catalogue Projets conserve son emplacement configuré. Le démarrage de session Windows lance toujours la 4.0.53. Les autres corrections de l’audit sont préparées dans le projet pour une prochaine livraison. [Architecture](ARCHITECTURE-ACTUELLE.md) · [Suivi de l’audit](analyses/2026-12-11-audit-code-et-cloisonnement-kiara.md#suivi-des-corrections-dans-les-sources)

Projet propose cinq rubriques. Les 16 adresses historiques ouvrent leurs vues
correspondantes. **Plus** donne accès aux outils secondaires de Planning. Le
cadran est dans Réglages → Apparence.
[Procédure de promotion](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production) · [Publication 4.0.53](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4053)

Dans Projet → Planning → Diagramme, la 4.0.53 permet de relier deux jalons,
de prévisualiser le calcul et d’ouvrir les propriétés par double-clic.
[Guide du planning](agent/docs/gantt/guide-planning.md)

La 4.0.51 utilise le sélecteur Windows pour choisir un dossier réseau.
Après création, Kiara analyse le dossier depuis le poste client, prépare
les liens TDAO, TDSP et Offre et complète les champs Sage concordants.

Dans la 4.0.50, les repères P et V de Conversations ouvrent le passage
cité dans une fenêtre au-dessus de la réponse. La mise en attente des
demandes, introduite en 4.0.49, a été vérifiée lors de la bascule.

La 4.0.48 ouvre la création de projets à tous les comptes Kiara authentifiés
et utilise Nemotron sur CPU pour distinguer les voix en réunion.

La 4.0.47 regroupe Réunions dans **Notes**, **Transcription** et **Compte rendu**.
Après la fin d’une séance rattachée à un projet, la transcription apparaît
quand le traitement aboutit et le compte rendu s’affiche dans sa vue dédiée.
La publication du brouillon demande une validation humaine.

La 4.0.46 rétablit la reprise de la transcription et préserve la séparation
des voix entre les extraits d’un long enregistrement. À la fin d’une réunion
rattachée à un projet, Kiara prépare automatiquement un brouillon de compte
rendu à relire avant publication.

La 4.0.45 corrige l’ouverture des longues séances et propose **Réessayer**
si la lecture expire. En production, la fiche de la réunion de référence
avec 350 fragments a répondu en 78 ms. Le Bureau Pilote se met à jour sur
demande explicite.

La 4.0.44 ajoute **Nouveau projet** à côté du sélecteur pour les comptes ayant
le droit de créer un projet. Le contrôle final du poste a utilisé HTTPS dans
la session Windows normale, avec un profil de vérification isolé.

Le bureau Windows ouvre les applications
dans des fenêtres indépendantes. Projet dispose d’un sélecteur commun et
s’ouvre sur le suivi des jalons. Les applications ouvertes sont affichées
à droite de la recherche. Conversations s’ouvre dans une fenêtre native.

Le 6 décembre, **Bureau Pilote** a reçu l’explorateur **Mes fichiers**
dans son installation locale et sur son serveur de recette. Le raccourci Bureau
Pilote du menu Démarrer ouvre le profil de test. Le dossier **Exemple explorateur**
contient un sous-dossier et des fichiers fictifs pour la prise en main.
[Guide de l’explorateur](GUIDE-ASSISTANT-KIARA.md#explorer-ses-fichiers-dans-bureau-pilote)

Conversations personnelles propose **Créer une image** avec ComfyUI et une file
serveur qui ne lance qu’un rendu à la fois. Hermes affiche les schémas Mermaid
dans ses réponses. Le sélecteur de réflexion du composeur compact transmet
le niveau choisi. La vérification de production a retrouvé les 11 projets,
Qwen est resté chargé et EG2 répondait sur la RTX 4080 en float16 après le rendu.
[Images](lanceur/IMAGES-CONVERSATIONS.md) · [Schémas](lanceur/MERMAID-CONVERSATIONS.md)

Les parcours suivants viennent de la publication 4.0.33.
Les deux chats de projet partagent la mise en forme des sources et demandent
le niveau de raisonnement **low**. Depuis Notes, l’assistant de projet s’ouvre
à côté du carnet. Mails permet de retrouver et de reclasser les 20 derniers
mails classés. Le raccourci Apparence attend le chargement de Conversations
et propose le sélecteur local quand le service Projets est indisponible.
L’accès au planning hors ligne passe par l’écran de connexion ou les réglages
de connexion lorsque le serveur est indisponible.
[Publication 4.0.33](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4033)

## Travaux du 1er au 4 décembre

| Chantier | État au 4 décembre |
| --- | --- |
| Bureau Windows | Publication 4.0.38 et recette WebView2 du paquet exact sur profil isolé en 720p, 1080p et 1440p. Le navigateur a servi à la recette séparée du bureau web. [Plan d’intégration](analyses/2026-12-01-plan-integration-bureau-kiara.md) |
| Interface web et Windows | Corrections de contraste, de navigation, de focus, des messages d’erreur et de la présentation des données GPU qualifiées localement. Le périmètre de la publication Windows est décrit dans le journal de bascule. |
| Chaîne de construction | Audit des dépendances clos le 3 décembre dans le périmètre convenu. Sept lots validés, douze recommandations traitées. Les deux cycles NSIS de l’audit ont réussi dans une VM Windows. La réparation de Windows Sandbox relève de la maintenance du poste. |
| Lanceur et recherche | Le lanceur utilise un Python verrouillé et une wheel vérifiée de `kiara-shared`. Strata CUDA 0.1.56 sert Qwen3.8-Flash-Next. EG2 utilise la RTX 4080 avec un secours CPU. [Mémoire et recherche](lanceur/MEMOIRE-EG2.md) |
| Sécurité et architecture | Les lots du candidat serveur ont leur propre qualification. Le candidat r35 et le canal Windows 4.0.38 ont des preuves de livraison distinctes. |
| Essai Qwen4 | Le comparatif W4A8 a été mené avec un moteur Strata expérimental isolé. Le service a repris sur Qwen3.8-Flash-Next. L’inférence a répondu et les empreintes des réglages concordent avec celles d’avant l’essai. |
| Archivage | Les preuves finalisées et les lots historiques de recette sont conservés sur le NAS avec leurs manifestes. [Archives et restauration](ARCHIVES-ET-PREUVES.md) |

## Fonctions et compatibilité

Le **mode Gantt** s’ouvre dans **Projets → Pilotage → Planning**.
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

Dans le client Windows 4.0.28, le relais rejette la sauvegarde si l’interface
envoie `appearance_colors`, y compris lorsque la palette est vide. Cela bloque
aussi les actions qui enregistrent les préférences avant de continuer, dont
le bouton de mise à jour. Le correctif accepte les 14 rôles d’apparence et
conserve les brouillons lors de la sauvegarde ou de la réinitialisation des
couleurs. Depuis une 4.0.28 touchée, fermer Kiara puis utiliser l’installateur
Windows du portail authentifié pour appliquer la version corrigée.

Le lanceur Kiara supervise le service Projets et son catalogue de 11 projets.
Conversations réunit le composeur, l’historique et l’assistant de projet, avec
les brouillons, le choix du projet et le mode éphémère. Les échanges enregistrés
se rouvrent depuis Historique et les sources citées s’ouvrent depuis les réponses.
Projets propose la fiche à quatre rubriques
dans le style Kiara. Le superviseur autonome a été retiré du dépôt.

Le canal Windows utilise un manifeste Ed25519 et un installateur sans
Authenticode. La **3.5.63** reste la
référence du canal classique. Les paquets Linux et Android ont leur propre
qualification et suivent un calendrier distinct.

La livraison 4.0.9 a ajouté **Notes** à l’accueil et à la navigation, avec un carnet
personnel, les notes des projets actifs et le collage direct d’images. Elle
regroupe aussi les corrections récentes du portail, des réunions et des
sauvegardes. Le catalogue de 11 projets et les deux entrées HTTPS ont été vérifiés
après la bascule. [Livraison du 18 novembre](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-windows-et-web-du-18-novembre-2026)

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

Le dépôt de travail est `D:\Serveur IA`. Utiliser **D:** pour les constructions,
caches, fichiers temporaires et recettes. Les archives et preuves finalisées se trouvent
sur `\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves`. Si le NAS est indisponible, conserver
les nouvelles preuves sur D: jusqu’à vérification de leur copie. Voir [l’architecture](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
et [la publication avec retour arrière](audits/2026-11-15-fusion-kiara/BASCULE.md).

Les versions et décisions antérieures figurent dans l’historique [d’octobre et novembre 2026](HISTORIQUE-PROJET-OCTOBRE-NOVEMBRE-2026.md).
