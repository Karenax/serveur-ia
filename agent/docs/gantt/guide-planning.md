# Guide du planning dans Kiara (GAN-I06)

Pour un chef de projet ou un planificateur qui reprend un planning existant, le déplace,
le fait valider et le ressort en `.gan`. Ce guide suit les libellés réels des écrans ;
il ne suppose aucune connaissance des services.

## Ouvrir le planning

Dans la fiche du projet, ouvrez **Planning ▸ Diagramme**. Les jalons et la liste
des tâches restent accessibles dans les vues voisines.
L'écran est composé de
l'**arborescence à gauche** et du **calendrier à droite**, sur les mêmes lignes : la
ligne sélectionnée dans l'arbre est la ligne surlignée dans le diagramme, et les deux
volets défilent ensemble. La largeur de l'arbre se règle au pointeur ou au clavier sur
le séparateur.

Les **commandes principales sont au-dessus de la grille** : `+ Ajouter` (tâche, jalon,
groupe), `Relier`, `Fichier` (imports, exports, rapports), `Vue` (Ressources, Charge,
Coûts, Colonnes, Formules, Références, PERT, Calendrier, Réglages, Historique,
annulation) et `Assistant`, ouvert à la demande. La barre de vue sous les commandes
donne le zoom (`Jour`, `Semaine`, `Mois`, `Année`), `Aujourd'hui`, `Ajuster`,
`Filtres`, `Colonnes`, `Structure`, `Propriétés` et les cases `Référence` et `Chemin critique`.
`Coûts` et `Affectations` n'apparaissent que si vous en avez le droit ou si une tâche
est sélectionnée.

L'écran affiche la révision du planning. Cette révision est votre point d'appui :
une modification préparée sur une révision périmée sera refusée, jamais appliquée à
l'aveugle.

## Modifier directement dans le diagramme

- **Déplacer** : tirer la barre à la souris ; la date candidate s'affiche pendant le
  geste. **Allonger ou raccourcir** : tirer l'extrémité droite de la barre.
- **Placer un jalon sans date** — Activer **Placer**, saisir la date et prévisualiser.
  Un clic sur la ligne de la grille à la date voulue prépare directement l'aperçu.
- **Créer une tâche** : tracer une plage sur la grille vide, la durée ouvrée est
  proposée.
- **Relier deux éléments** — Sélectionnez le premier, faites Ctrl+clic sur le second,
  puis cliquez sur **Relier**. Pour travailler sans Ctrl, cliquez sur **Relier** et
  choisissez les lignes dans l’ordre souhaité. Au clavier, utilisez les flèches et
  Entrée pour choisir les lignes. Vous pouvez aussi tirer une poignée de liaison
  jusqu’à une autre barre. Le type du lien est déduit des extrémités.

L’aperçu au-dessus de la grille montre le sens du lien et les dates calculées.
**Détails du lien** permet de choisir le type, le décalage ouvré et l’effet sur
les dates. Vous pouvez aussi inverser le sens. Choisissez **Appliquer** pour
enregistrer ou **Annuler** pour revenir au planning publié.

Ouvrez **Propriétés** depuis la barre, par double-clic dans le tableau ou le
calendrier, ou avec Alt+Entrée dans le tableau. La rubrique **Liens** liste les
prédécesseurs et les successeurs, y compris sans date. Cette liste permet de
modifier ou de retirer un lien. Le bouton **Délier** de la barre devient
disponible quand vous sélectionnez une flèche ou les deux lignes liées.

Pour un jalon de Projet, modifiez le nom et la date prévisionnelle. Pour une
tâche, utilisez aussi les rubriques **Ressources** et **Champs personnalisés**.

## Régler l'affichage

**Réglages** règle les repères (ligne d'aujourd'hui, jalons, liens), le contraste des
barres, les colonnes affichées et la période du diagramme. **Appliquer les réglages**
mémorise le choix pour ce projet et pour votre compte : il revient à la prochaine
ouverture, et seulement sur ce poste. Ces réglages ne modifient jamais le planning ;
une période fixe peut masquer des tâches hors bornes, elles restent dans le projet.

## Importer un fichier GanttProject

1. Cliquer **Importer un fichier .gan**.
2. Choisir le mode puis sélectionner le fichier.
   - **Complet** : crée les tâches manquantes et met à jour les existantes ;
   - **Dates seules** : ne reprend que les dates, sans créer ni renommer ;
   - **Nouveau planning** : importe le fichier comme un planning neuf ;
   - **Sous-planning** : importe sous le groupe sélectionné.
3. Lire l'aperçu : projet et version lus, nombre de tâches, de liens, de ressources,
   et les constats. Un fichier portant un cycle est nommé comme tel.
4. Accepter l'aperçu : les opérations passent par l'aperçu commun du planning, puis
   par **Appliquer**. Rien n'est écrit avant cette validation.

L’aperçu liste les opérations proposées et les écarts de compatibilité.

| Mode | Ce qui est écrit |
| --- | --- |
| **Dates seules** | uniquement les dates des tâches reconnues, ni structure ni personne |
| **Complet** | les tâches manquantes, les liens, les jalons, les ressources, les affectations et les absences, puis les dates |
| **Nouveau planning** | ajoute les objets du fichier au projet, après aperçu |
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

**Historique** ouvre le journal durable du projet. **Annuler la dernière modification** s’affiche pour les révisions réversibles. Kiara prépare une contre-opération et demande confirmation. Une écriture intervenue depuis la préparation impose de relire le planning.

## Comparer à une référence

**Références** compare le planning à une référence enregistrée : tâches inchangées,
déplacées, ajoutées, retirées, avec l'écart signé. Une référence incomplète est dite
incomplète et n'affiche pas de faux écart. Quand la case **Référence** de la barre de
vue est cochée, la référence choisie est aussi tracée **sur la même ligne** du
diagramme : barre fantôme grise et badge d'écart en jours (`+3 j`, `à l'heure`,
`hors référence` quand la tâche n'existe pas dans la référence). L'écart se relit
immédiatement après un déplacement, dès l'aperçu.
**Figer la référence actuelle** enregistre le planning publié dans le projet. Les
références créées auparavant sur ce poste restent accessibles avec le libellé **locale**.

## Lire le chemin critique et la charge

La case **Chemin critique** surligne en rouge les tâches sans marge dans le diagramme ;
le panneau liste chaque tâche avec sa marge en jours. Le chemin critique est recalculé
par le serveur après chaque édition appliquée (durée, lien, contrainte).

**Vue → Charge** ouvre le diagramme de charge, avec en haut une bande tracée **sur la
même échelle que le planning** : barres d'affectation et absences par ressource,
surcharge signalée. La même information reste disponible en tableau par période.

## Projet partagé : conflits et reprise

Le planning vit sur le serveur, avec une révision. Deux personnes sur la même révision :
la première application passe, la seconde reçoit un refus de révision périmée, avec la
révision attendue. Recharger l'écran, relire l'aperçu, puis appliquer.

**Fichiers distants** utilise le dossier WebDAV du projet. L’administrateur renseigne `KIARA_GANTT_WEBDAV_URL` avec une racine HTTPS et crée le sous-dossier du projet. Le compte WebDAV se configure avec `KIARA_GANTT_WEBDAV_USER` et `KIARA_GANTT_WEBDAV_PASSWORD`. Lisez le fichier pour obtenir sa version avant de le remplacer, ou publiez une copie.

## Éditer hors ligne puis transférer

Dans le client de bureau, **Travailler hors ligne** ouvre une session locale. Créez un planning ou ouvrez une copie `.gan`, puis appliquez les modifications et enregistrez-les sur le poste. Au retour du réseau, choisissez **Télécharger une copie .gan** puis **Transfert local** dans le projet de destination. Vérifiez le rapprochement et l’aperçu avant d’appliquer. Les références et certaines extensions du fichier d’origine restent dans la copie source.

## Exporter

| Besoin | Où | Remarque |
| --- | --- | --- |
| rouvrir dans GanttProject | **Exporter un fichier .gan** | profil et version affichés |
| CSV ou tableur | `CSV`, `Tableur` | colonnes choisies, formules neutralisées |
| Microsoft Project | `Microsoft Project` | les prédécesseurs MSPDI ne sont pas convertis en liens |
| calendrier | **iCalendar** | les jours sélectionnés sont ajoutés aux jours fériés après validation de l’aperçu |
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
- Les préférences d'affichage du diagramme sont gardées dans le navigateur, par projet
  et par compte. Un autre poste reprend ses propres préférences.
- La session locale ne calcule pas les dates.
- Aucun verrou long sur les partages distants.
- Aucune bibliothèque de planning multi-projets : un projet, un planning.
