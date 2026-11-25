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

**Ce que l'import écrit vraiment.** Deux étages, à ne pas confondre :

| Mode | Ce que vous voyez dans l'aperçu | Ce qui est écrit |
| --- | --- | --- |
| **Dates seules** | les dates des tâches déjà présentes | les dates, sur ces tâches |
| **Complet** | modifications et tâches manquantes | les dates des tâches connues ; les créations font refuser le lot |
| **Nouveau planning**, **Sous-planning** | toutes les tâches en création | rien : l'application refuse un lot qui crée des tâches |

Autrement dit, importer un `.gan` inconnu de Kiara ne crée pas encore le planning. Pour
remettre des dates à jour sur un planning existant, **Dates seules** est le mode à
utiliser et le seul qui aboutit aujourd'hui.

**Ce que l'aperçu ne traduit pas.** Seules les tâches produisent des opérations. Les
liens, les jalons (créés comme tâches de durée nulle), les ressources, les affectations,
les absences, le calendrier et les références sont lus et comptés, mais restent à recréer
dans Kiara. Après un import, vérifier liens, type des jalons, personnes affectées, semaine
type et fériés.

## Vérifier le calendrier

**Calendrier** affiche la semaine type et les fériés. Samedi travaillé, jour férié ou
absence changent les dates calculées : après une modification, les dates de fin se
recalculent et le déplacement est expliqué par la cause.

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
(même nom, ou même UID quand le fichier en porte un) reçoivent les dates du fichier, les
autres sont listées comme ignorées, et aucune tâche n'est créée. C'est la seule forme
d'import que l'application écrit aujourd'hui (écart I04-6).

Si l'étape 7 montre des dates différentes, noter l'écart : c'est un défaut à remonter,
pas une fatalité.

## Limites connues

- L'import `.gan` ne reprend que les tâches et la hiérarchie (écarts I04-1 à I04-5), et
  son application n'écrit que des dates sur des tâches existantes (écart I04-6).
- Les configurations d'écran (colonnes, formules, périodes, références) ne sont pas
  encore conservées d'une session à l'autre.
- La session locale ne calcule pas les dates.
- Aucun verrou long sur les partages distants.
- Aucune bibliothèque de planning multi-projets : un projet, un planning.
