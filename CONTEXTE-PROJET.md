# Contexte de reprise — serveur Kiara

Mise à jour du 1er décembre 2026.

**Kiara 4.0.33** est publiée sur le **canal Windows** et le **portail privé**.
La mise à jour est proposée depuis la 4.0.32, qui reste le point de retour.
Les deux chats de projet partagent la mise en forme des sources et demandent
le niveau de raisonnement **low**. Depuis Notes, l’assistant de projet s’ouvre
à côté du carnet. Mails permet de retrouver et de reclasser les 20 derniers
mails classés. Le raccourci Apparence attend le chargement de Conversations
et propose le sélecteur local quand le service Projets est indisponible.
L’accès au planning hors ligne passe par l’écran de connexion ou les réglages
de connexion lorsque le serveur est indisponible.
[Publication 4.0.33](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4033)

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
caches, fichiers temporaires et recettes. **E:** est réservé aux archives et aux
preuves conservées. Tant que les accès à E: sont suspendus, conserver aussi
les nouvelles preuves sur D:. Voir [l’architecture](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
et [la publication avec retour arrière](audits/2026-11-15-fusion-kiara/BASCULE.md).

Les versions et décisions antérieures figurent dans l’historique [d’octobre et novembre 2026](HISTORIQUE-PROJET-OCTOBRE-NOVEMBRE-2026.md).
