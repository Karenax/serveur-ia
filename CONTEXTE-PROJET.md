# Contexte de reprise — serveur Kiara

Mise à jour du 24 novembre 2026.

**Kiara 4.0.26** a été vérifiée en production sur le canal **Windows** et sur le
**portail privé**. Le projet et le mode éphémère se choisissent dans la barre
de Conversations. Les échanges de projet enregistrés se rouvrent depuis
Historique. Les sources citées s’ouvrent depuis les réponses. Le point de
retour est la 4.0.25.
[Bascule 4.0.26](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4026)

Le lanceur Kiara supervise le service Projets et son catalogue de 11 projets.
Conversations réunit le composeur, l’historique et l’assistant de projet, avec
les brouillons et le mode éphémère. Projets propose la fiche à quatre rubriques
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
Les 102 tâches sont délégables par carte avec leurs dépendances, leur périmètre
d’écriture et leur recette. La référence fonctionnelle est GanttProject Desktop
3.3.3330. Le plan s’appuie sur la planification Kiara et sur l’import de dates
présent dans l’arbre de travail. Le chantier du moteur reste à lancer.

Le [lot d’observation et de raccord](agent/docs/gantt/README.md) est engagé. La
distribution de référence est figée, installée avec un JRE portable et lancée le
24 novembre 2026 : menus, raccourcis, boîtes et profils `.gan` sont relevés, les
règles de provenance sont posées, la matrice de parité est ouverte, les écritures
de planification sont cartographiées et deux fichiers `.gan` produits par
l’application servent de premiers fixtures. Les mesures de comportement sur les
liens, les calendriers, les ressources et les formats restent à faire, ainsi que
la relecture de l’inventaire par une seconde personne.

## Repères de travail

Le dépôt de travail est `D:\Serveur IA`. Utiliser **D:** pour les constructions,
caches, fichiers temporaires et recettes. **E:** est réservé aux archives et aux
preuves conservées. Tant que les accès à E: sont suspendus, conserver aussi
les nouvelles preuves sur D:. Voir [l’architecture](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
et [la publication avec retour arrière](audits/2026-11-15-fusion-kiara/BASCULE.md).

Les versions et décisions antérieures figurent dans l’historique [d’octobre et novembre 2026](HISTORIQUE-PROJET-OCTOBRE-NOVEMBRE-2026.md).
