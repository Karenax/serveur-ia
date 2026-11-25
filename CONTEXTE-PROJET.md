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
présent dans l’arbre de travail.

Le chantier est **livré sur le fond au 25 novembre 2026**, lots A à I. Ce qui existe
et se vérifie : le moteur de calcul (liens, contraintes, calendriers, groupes,
chemin critique, charge, coûts), le contrat d’instantané et ses bornes, les sept
tables additives et leur migration sauvegardée, l’aller-retour `.gan`, les échanges
CSV, tableur, MSPDI, iCalendar, une session locale et un relais de fichiers, les
rapports image, HTML et PDF, les exports en travaux, et l’assistant de planning en
lecture, simulation et propositions signées.

Les preuves sont dans [agent/docs/gantt/README.md](agent/docs/gantt/README.md) :
916 tests serveur du périmètre Gantt et 294 tests d’interface, 84 fichiers `.gan`
inventoriés sur un seul profil (`3.3.3330`). La recette, la charge, la migration et
la livraison sont écrites dans [qualification.md](agent/docs/gantt/qualification.md),
[performance.md](agent/docs/gantt/performance.md),
[migration-et-retour.md](agent/docs/gantt/migration-et-retour.md) et
[livraison.md](agent/docs/gantt/livraison.md).

Ce qui **reste ouvert** et ne doit pas être présenté comme fait : aucun planning réel
du pilote n’a été repris, l’import `.gan` ne rejoue que les tâches et la hiérarchie
(écarts I04-1 à I04-5), aucun installateur Windows n’est produit, les dialogues
natifs Tauri ne sont pas branchés, Linux n’est pas qualifié, aucune capture aux trois
résolutions n’a été prise, et l’audit de dépendances remonte une alerte
`opentelemetry-api`. « Parité complète » n’est employé nulle part : la matrice
[parite.md](agent/docs/gantt/parite.md) donne un résultat ou un écart par ligne, avec
son propriétaire.

## Repères de travail

Le dépôt de travail est `D:\Serveur IA`. Utiliser **D:** pour les constructions,
caches, fichiers temporaires et recettes. **E:** est réservé aux archives et aux
preuves conservées. Tant que les accès à E: sont suspendus, conserver aussi
les nouvelles preuves sur D:. Voir [l’architecture](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)
et [la publication avec retour arrière](audits/2026-11-15-fusion-kiara/BASCULE.md).

Les versions et décisions antérieures figurent dans l’historique [d’octobre et novembre 2026](HISTORIQUE-PROJET-OCTOBRE-NOVEMBRE-2026.md).
