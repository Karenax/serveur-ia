# Contexte de reprise — serveur Kiara

Mise à jour du 27 novembre 2026.

**Kiara 4.0.29** est publiée sur le **canal Windows**. La mise à jour est
proposée depuis la 4.0.28 et l’installateur est disponible sur le **portail
privé** authentifié. Le portail retrouve les 11 projets et ouvre le diagramme
du 0753 dans **Pilotage → Planning**. Le point de retour du canal est la 4.0.28.
[Bascule 4.0.29](audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4029)

La page **Apparence** des réglages personnalise l’interface : thème clair,
sombre ou système, police et taille du texte, et couleurs choisies par type
d’élément (fonds, menu latéral, panneaux, textes, accent, bordures, états).
Chaque couleur règle une variable CSS de rôle (`--bg`, `--sidebar`, `--text`,
`--green`…) posée sur `:root` via une feuille `<style nonce>`, jamais un élément
isolé : un réglage s’applique à toute sa catégorie. Les choix s’appliquent immédiatement. Windows enregistre la palette dans les
préférences chiffrées du profil (`appearance_colors`). Le portail conserve
ses préférences par compte dans le navigateur. La palette locale
(`kiara-appearance-colors`) permet de réappliquer les couleurs au chargement. Le client Windows autonome y accède par le bouton « Apparence » de la
barre latérale ; le client unifié et le portail par « Réglages → Mes préférences
→ Apparence ». L’aide intégrée (rubrique `settings-appearance`) décrit la page.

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
