# Guide du planning dans Kiara (GAN-I06)

Pour un chef de projet ou un planificateur qui reprend un planning existant, le déplace,
le fait valider et le ressort en `.gan`. Ce guide suit les libellés réels des écrans ;
il ne suppose aucune connaissance des services.

## Ouvrir le planning

Le planning d'un projet s'ouvre depuis la fiche du projet. La barre d'actions donne :
`Colonnes`, `Formules`, `Références`, `PERT`, `Calendrier`, `Réglages`, `Historique`,
`CSV`, `Tableur`, `Microsoft Project`, `iCalendar`, `Images`, `Rapport HTML`,
`Rapport PDF`, `Fichier`, `Fichiers distants`, `Transfert local`, `Assistant`.
`Coûts` et `Affectations` n'apparaissent que si vous en avez le droit ou si une tâche
est sélectionnée.

L'écran affiche la révision du planning. Cette révision est votre point d'appui :
une modification préparée sur une révision périmée sera refusée, jamais appliquée à
l'aveugle.

## Régler l'affichage

**Réglages** règle les repères (ligne d'aujourd'hui, jalons, liens), le contraste des
barres, les colonnes affichées et la période du diagramme. **Appliquer les réglages**
mémorise le choix pour ce projet et pour votre compte : il revient à la prochaine
ouverture, et seulement sur ce poste. Ces réglages ne modifient jamais le planning ;
une période fixe peut masquer des tâches hors bornes, elles restent dans le projet.

## Importer un fichier GanttProject

1. Cliquer **Fichier**, choisir le `.gan` sur le poste.
2. Choisir le mode :
   - **Complet** : crée les tâches manquantes et met à jour les existantes ;
   - **Dates seules** : ne reprend que les dates, sans créer ni renommer ;
   - **Nouveau planning** : importe le fichier comme un planning neuf ;
   - **Sous-planning** : importe sous le groupe sélectionné.
3. Lire l'aperçu : projet et version lus, nombre de tâches, de liens, de ressources,
   et les constats. Un fichier portant un cycle est nommé comme tel.
4. Accepter l'aperçu : les opérations passent par l'aperçu commun du planning, puis
   par **Appliquer**. Rien n'est écrit avant cette validation.

**Ce que l'import écrit.** L'aperçu montre tout ce que le fichier porte, et
l'application l'écrit :

| Mode | Ce qui est écrit |
| --- | --- |
| **Dates seules** | uniquement les dates des tâches reconnues, ni structure ni personne |
| **Complet** | les tâches manquantes, les liens, les jalons, les ressources, les affectations et les absences, puis les dates |
| **Nouveau planning** | un planning neuf avec tout ce que le fichier porte |
| **Sous-planning** | la même chose, rattachée au groupe sélectionné |

Le calendrier du fichier est repris avec la structure : semaine type et fériés sont
appliqués avant les dates, et le recalcul part de ce calendrier. Ce qui n'est pas
repris : les versions de référence et le fichier source lui-même, qui n'est pas
conservé.

Un refus est explicite : parent absent du projet, ressource homonyme, clé trop longue,
ou tâche citée que le lot ne crée pas.

## Vérifier le calendrier

**Calendrier** affiche la semaine type et les fériés du planning — celle du fichier
quand un `.gan` a été importé. Samedi travaillé, jour férié ou absence changent les
dates calculées : après une modification, les dates de fin se recalculent et le
déplacement est expliqué par la cause.

## Déplacer une tâche et accepter la simulation

1. Sélectionner la tâche dans la grille.
2. Modifier sa date de début ou sa durée dans l'éditeur de tâche.
3. L'**Aperçu du planning** s'ouvre : dates avant et après, écart en jours, tâches
   décalées en cascade, marge, révision de départ.
4. Contrôler les lignes, puis **Appliquer**.

Un refus est explicite : révision périmée, droit manquant, opération invalide ou cycle.
Rien n'est appliqué partiellement.

## Revenir en arrière

**Historique** liste les événements avec leur auteur et leur cause. Une action
réversible propose une contre-opération ; une action déjà annulée ne se rejoue pas.
Un brouillon de contre-opération préparé puis périmé n'est pas rejoué en silence.

## Comparer à une référence

**Références** compare le planning à une référence enregistrée : tâches inchangées,
déplacées, ajoutées, retirées, avec l'écart signé. Une référence incomplète est dite
incomplète et n'affiche pas de faux écart.

## Projet partagé : conflits et reprise

Le planning vit sur le serveur, avec une révision. Deux personnes sur la même révision :
la première application passe, la seconde reçoit un refus de révision périmée, avec la
révision attendue. Recharger l'écran, relire l'aperçu, puis appliquer.

**Fichiers distants** ouvre les fichiers d'un partage distant. Kiara ne prend pas de
verrou long : un refus `423` est signalé et il faut réessayer plus tard.

## Éditer hors ligne puis transférer

**Transfert local** prépare une session locale : le planning est chargé sur le poste,
modifiable sans réseau. Rien n'est calculé automatiquement — la session locale ne fait
pas tourner le moteur d'ordonnancement (limite G13). Au retour du réseau, le transfert
est explicite : vous voyez ce qui part, et un conflit est signalé avant écriture.

## Exporter

| Besoin | Où | Remarque |
| --- | --- | --- |
| rouvrir dans GanttProject | `Fichier`, puis exporter | profil et version annoncés |
| CSV ou tableur | `CSV`, `Tableur` | colonnes choisies, formules neutralisées |
| Microsoft Project | `Microsoft Project` | les prédécesseurs MSPDI ne sont pas convertis en liens |
| calendrier | `iCalendar` | lecture seule du calendrier, aucune écriture déclarée |
| image, page, PDF | `Images`, `Rapport HTML`, `Rapport PDF` | rapports non réimportables |

Un export `.gan` ne contient que ce que Kiara porte : si les liens et les personnes n'ont
pas été recréés après un import, ils manquent au fichier produit.

## Demander à l'assistant

**Assistant** prépare des propositions : consulter le chemin critique, expliquer un
glissement, proposer une contrainte, une réaffectation ou une modification groupée.
Chaque proposition porte les dates avant et après, les sources et la révision. Accepter
une proposition reste une écriture soumise à vos droits ; refuser ne change rien.

L'assistant ne devine pas vos dates : une date citée vient du service ou d'une source
affichée. Si aucune source ne la porte, il le dit.

Une proposition arrive dans l'écran du planning, pas dans la conversation : le lien porte
le reçu signé, et **Réglages** puis **Assistant** — ou le lien direct — ouvre la revue.
Le tableau montre, ligne par ligne, la date avant, la date après et la raison lue dans
l'opération. **Accepter et appliquer** passe par la transaction du planning : la révision
affichée après confirmation est celle du service, jamais celle du texte. Une proposition
périmée, expirée ou préparée par un autre compte est refusée avec son motif, et rien
n'est écrit. Une proposition qui vous revient par un lien ouvert deux fois se rejoue sans
réécrire : l'écran dit que rien n'a été appliqué de nouveau.

## Exercice complet sur un projet fictif

À faire sur un projet de recette, jamais sur un planning réel.

1. Créer un projet « Refonte du portail » et ouvrir son planning.
2. Créer trois tâches A, B, C avec des durées de deux jours, puis les lier
   A → B → C dans la grille.
3. **Calendrier** : ajouter un férié au milieu de la chaîne et vérifier que la fin
   recule d'un jour ouvré.
4. Noter les dates de B. Sélectionner B, allonger sa durée de deux jours, lire
   l'**Aperçu du planning**, puis **Appliquer**.
5. **Historique** : retrouver les deux événements et leurs contre-opérations.
6. **Références** : enregistrer une référence, déplacer C, vérifier l'écart.
7. `Fichier`, exporter le `.gan`, l'ouvrir dans GanttProject et comparer les trois
   dates avec celles de l'écran.
8. **Assistant** : demander le chemin critique et vérifier que les tâches citées
   existent bien dans la grille.

**Variante import de dates.** Reprendre le fichier exporté à l'étape 7, changer une date
dans GanttProject, puis le réimporter en mode **Dates seules** : les tâches reconnues
(même `uid`, ou même nom à défaut) reçoivent les dates du fichier, les autres sont
listées comme ignorées, et aucune tâche n'est créée.

**Variante import complet.** Toujours avec le fichier exporté, ajouter une tâche et un
lien dans GanttProject, puis réimporter en mode **Complet** : la tâche et le lien
arrivent, et l'historique porte l'application.

Si l'étape 7 montre des dates différentes, noter l'écart : c'est un défaut à remonter,
pas une fatalité.

## Limites connues

- L'import `.gan` ne réécrit pas les versions de référence et ne conserve pas le
  document source.
- Les réglages du diagramme sont gardés dans le navigateur, par projet et par compte,
  pas sur le serveur : un autre poste repart des défauts. Le choix des colonnes
  calculées et la référence affichée ne sont pas encore mémorisés.
- La session locale ne calcule pas les dates.
- Aucun verrou long sur les partages distants.
- Aucune bibliothèque de planning multi-projets : un projet, un planning.
