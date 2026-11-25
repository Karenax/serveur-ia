# Éditeur Gantt : parcours, écrans et interactions

Carte **GAN-E01** · Rédigé le 24 novembre 2026 après D15.

Ce document fixe ce que l'éditeur Gantt montre, dans quel ordre l'utilisateur agit et
comment il récupère une erreur. Les cartes E02 à E13 l'implémentent ; toute divergence
constatée en recette se corrige ici ou se justifie dans `recette-editeur.md`.

## 1. Public et objectif

L'éditeur s'adresse au chef de projet et à ses contributeurs qui suivent déjà un projet
dans Kiara. Ils viennent pour trois raisons, dans cet ordre de fréquence :

1. **Voir où en est le planning** : quelles tâches sont en retard, ce qui bloque, ce qui
   arrive.
2. **Déplacer ou créer une tâche** puis vérifier l'effet sur les dates des suivantes.
3. **Échanger un fichier** avec un partenaire ou GanttProject : importer un `.gan` reçu,
   exporter l'état courant.

Le succès d'un passage se juge à une question : l'utilisateur sait-il, sans explication,
ce qui a changé et pourquoi ? L'écran ne montre donc ni identifiant interne, ni code
d'opération, ni nom de table. Les diagnostics restent accessibles dans les messages
d'erreur et dans les documents de preuve.

## 2. Place dans Kiara

L'éditeur vit dans l'onglet **Planification** du projet, comme troisième vue à côté de
celles qui existent déjà. La sous-navigation ne change pas de rôle : elle reste un
`tablist` « Planification » et prend la nouvelle entrée à la fin.

| Ordre | Libellé | Contenu | Carte |
| --- | --- | --- | --- |
| 1 | `Échéances N` | jalons du projet et dates contractuelles | existant |
| 2 | `Tâches N` | liste métier des tâches, hors diagramme | existant |
| 3 | `Diagramme` | table hiérarchique et chronologie | E03 |

Le compteur de tâches reste porté par la vue existante ; `Diagramme` n'ajoute pas de
compteur, car un planning filtré donnerait un nombre trompeur. Le menu discret
« Outils du planning » reste inchangé et continue de mener aux dates et charge, aux
modèles, au planning de référence et à l'historique.

Le montage est unique : un seul point dans `App.tsx`, chargé à la demande, qui reçoit le
projet actif et la révision. Les autres vues restent montées et masquées comme aujourd'hui,
pour ne pas perdre une saisie en cours. L'état brouillon de l'éditeur survit à un
changement d'onglet et se perd à un changement de projet.

### Rapprochement avec l'écran existant

Chaque fonction déjà offerte par `PlanningTab`, `PlanningMilestonesPanel`,
`PlanningTasksPanel` et `GanttProjectImport` doit rester atteignable sans régression.

| Fonction existante | Où elle reste | Où elle revient dans l'éditeur |
| --- | --- | --- |
| Dates de début et de fin prévisionnelles | Dates et charge du projet | bandeau de synthèse au-dessus de la table |
| Jours exclus du calendrier | Dates et charge du projet | jours chômés hachurés dans la chronologie |
| Liste des tâches, statut, échéance | Tâches | table hiérarchique, colonnes identiques en lecture |
| Création et modification d'une tâche | Tâches | formulaire de tâche et édition rapide |
| Jalons du projet | Échéances | losanges dans la chronologie, édition depuis la tâche jalon |
| Import `.gan` historique (dates et jalons) | Échéances | conservé tel quel ; l'import complet est un parcours distinct |
| Planning de référence et écarts | Outils du planning | conservé ; la comparaison de simulation nomme la référence |
| Historique des modifications | Outils du planning | conservé ; la révision affichée renvoie au même numéro |
| Droits et rôles | partout | mêmes facultés, aucun rôle propre à l'éditeur |

Deux écrans ne doivent jamais afficher deux vérités différentes : l'ancienne vue
« Dates et charge du projet » et le bandeau de l'éditeur lisent la même projection. En cas
d'écart constaté, la projection serveur fait foi et l'ancien écran est corrigé.

## 3. Parcours

Chaque parcours indique le point de départ, les étapes et le résultat visible. Les
libellés cités sont ceux que l'écran affiche.

### 3.1 Ouvrir un planning

1. L'utilisateur ouvre un projet, puis **Planification**, puis **Diagramme**.
2. La table et la chronologie apparaissent sur la même ligne de temps, la première tâche
   sélectionnée n'est pas imposée.
3. Le bandeau indique le début, la fin prévisionnelle et la révision lue.

Résultat : le planning est lisible sans action supplémentaire. Si le projet n'a aucune
tâche, l'état vide du §8 s'affiche avec l'action **Créer une tâche**.

### 3.2 Créer une tâche

1. **Créer une tâche** dans la barre de la table, ou touche `Inserr` sur une ligne.
2. La nouvelle ligne apparaît sous la tâche sélectionnée, en édition rapide, titre vide.
3. L'utilisateur saisit un titre, une durée en jours ouvrés, éventuellement un
   responsable, puis valide par `Entrée`.
4. Un aperçu serveur compare les dates avant et après ; l'utilisateur applique ou annule.

Résultat : la tâche existe, les dates des suivantes sont recalculées, la révision
augmente. Une création annulée ne laisse rien.

### 3.3 Éditer une tâche

1. Double-clic sur une ligne, ou `Entrée` sur la ligne sélectionnée : le panneau de détail
   s'ouvre à droite, le focus va au titre.
2. Champs : titre, durée, début, fin, contrainte, avancement, priorité, état, notes,
   responsable, style.
3. Une règle de champ s'affiche sous le champ concerné : « La fin découle de la durée et du
   calendrier » ; une date imposée est signalée comme telle.
4. **Enregistrer** applique le lot ; **Annuler** rend la tâche à son état lu.

Résultat : la modification est appliquée en une transaction, ou refusée en entier avec le
champ fautif marqué et le focus dessus.

### 3.4 Relier deux tâches

1. Depuis une ligne ou une barre, **Relier** ou touche `L`.
2. L'utilisateur désigne la tâche cible ; le type proposé est **Fin-début**, les trois
   autres sont dans une liste courte : Début-début, Fin-fin, Début-fin.
3. Le décalage en jours ouvrés et la fermeté (forte ou souple) sont facultatifs.
4. Un aperçu montre l'effet sur les dates ; un cycle est refusé au nœud fautif.

Résultat : la flèche apparaît entre les deux barres, l'aperçu explique le déplacement, ou
le message nomme la tâche qui ferme le cycle.

### 3.5 Recalculer et appliquer

1. Un déplacement, une durée ou un lien produit d'abord une projection locale, immédiate et
   réversible.
2. L'aperçu serveur rend les dates avant et après, les déplacements et leurs raisons.
3. **Appliquer** écrit ; **Annuler** ou `Échap` rend le brouillon tel qu'avant le geste.

Résultat : aucune écriture partielle. Si la révision a changé entre-temps, l'application est
refusée et le message propose **Actualiser l'aperçu**, sans perdre le geste.

### 3.6 Comprendre une date

1. Sur une tâche, **Pourquoi cette date ?** ou touche `I`.
2. Le panneau liste la cause du début : lien depuis telle tâche, date imposée, début au
   plus tôt, ou groupe qui impose une enveloppe.
3. Pour une marge ou un retard, la même explication nomme la tâche qui contraint.

Résultat : l'utilisateur peut décider sans ouvrir GanttProject. Aucun identifiant opaque
n'apparaît : les tâches sont nommées par leur titre et leur groupe.

### 3.7 Importer un fichier `.gan`

1. **Importer un fichier .gan** ouvre un assistant : sélection, puis lecture serveur.
2. L'assistant montre le nom du fichier, la version du format, le projet d'origine, les
   compteurs lus et le diagnostic.
3. L'utilisateur choisit **Complet** ou **Dates seules**, voit les rapprochements
   (nouvelles tâches, tâches modifiées, homonymes, tâches absentes du fichier), puis
   sélectionne ce qu'il applique.
4. L'application réutilise la transaction du planning ; l'aperçu ne modifie rien.

Résultat : les créations et modifications choisies sont écrites, le reste est dit. Un
fichier d'une autre racine est refusé avec le motif, pas avec une trace technique.

### 3.8 Exporter un `.gan`

1. **Exporter** demande une révision (celle affichée par défaut), puis prépare le fichier.
2. La boîte affiche le nom proposé, le profil, la taille, l'empreinte et les
   avertissements de compatibilité.
3. **Télécharger** enregistre le fichier ; le message final rappelle que ce que le format
   ne porte pas est listé dans le rapport.

Résultat : un fichier réimportable par Kiara et ouvrable par GanttProject. Un lecteur peut
exporter ; seul le propriétaire voit les coûts dans le rapport, et l'absence de coût est
dite, pas inventée.

## 4. Disposition

### 4.1 Principes

- Une seule ligne de temps pour la table et la chronologie : la barre de la tâche est sur
  la même ligne que son titre, sans décalage au défilement.
- La table garde la priorité : elle porte les libellés, les dates et l'édition. La
  chronologie illustre et permet le geste direct.
- Le panneau de détail est un panneau latéral à partir de 1440 px, un tiroir superposé en
  dessous. Il ne rétrécit jamais la chronologie sous 480 px utiles.
- Le bandeau de synthèse reste visible : début, fin, révision, état du brouillon.
- Aucune décoration : pas d'illustration, pas de carte intermédiaire, une seule barre
  d'outils par zone.

### 4.2 Maquette, projet profond, 1280 × 720

```text
+--------------------------------------------------------------------------------------------+
| Projets > Refonte du portail > Planification                                               |
| [ Échéances 3 ] [ Tâches 12 ] [ Diagramme ]                        Outils du planning  (i) |
+--------------------------------------------------------------------------------------------+
| [Rechercher]  [Filtres]   [ - ] [ Aujourd'hui ] [ + ]  [Semaine] [Mois]   Révision 14      |
| Début 04/01/2027   Fin prévisionnelle 28/03/2027            Brouillon : 2 changements      |
+--------------------------------------------+-----------------------------------------------+
| Tâche                    Début     Fin     | janv. 2027        févr.        mars           |
| ------------------------------------------ | 04  11  18  25 | 01  08  15  22 | 01  08  15  22 |
| > Lot cadrage            04/01   29/01      | [==========]                                   |
|    Atelier besoins       04/01   08/01      | [====]                                         |
|    Rédaction du cahier   11/01   22/01      |      [========]                                |
|    Validation du cahier  25/01   29/01      |               [==]                             |
|    Jalon : comité        29/01              |                |                               |
| > Lot réalisation        01/02   28/03      |              [=====================]           |
|    Développement         01/02   26/03      |              [==================]              |
|    Recette               22/03   28/03      |                                [==]            |
+--------------------------------------------+-----------------------------------------------+
| Détail de la tâche « Rédaction du cahier » : durée 8 j ouvrés · responsable A. Martin        |
| [ Enregistrer ] [ Annuler ]                             Pourquoi cette date ?   Relier      |
+--------------------------------------------------------------------------------------------+
```

À 1280 × 720, la barre d'onglets, le bandeau et la barre d'outils tiennent sur trois
lignes, la table garde au moins huit lignes visibles et la chronologie au moins six
colonnes de semaines. Le panneau de détail s'ouvre en tiroir pour ne pas réduire la
chronologie.

### 4.3 Maquette, projet vide

```text
+--------------------------------------------------------------------------------------------+
| Projets > Nouveau projet > Planification                                                   |
| [ Échéances 0 ] [ Tâches 0 ] [ Diagramme ]                        Outils du planning  (i) |
+--------------------------------------------------------------------------------------------+
| [Rechercher]  [Filtres]   [ - ] [ Aujourd'hui ] [ + ]  [Semaine] [Mois]   Révision 1       |
+--------------------------------------------------------------------------------------------+
|                                                                                            |
|                        Ce planning ne contient encore aucune tâche.                        |
|                                                                                            |
|              [ Créer une tâche ]        [ Importer un fichier .gan ]                       |
|                                                                                            |
|              Les dates se recalculent à mesure que les tâches sont ajoutées.                |
|                                                                                            |
+--------------------------------------------------------------------------------------------+
```

L'état vide ne montre ni chronologie sans échelle ni colonne fantôme : la table et la
chronologie n'apparaissent qu'avec la première tâche. Les deux actions sont les seules
offertes, dans cet ordre.

## 5. Vocabulaire

Le vocabulaire suit le métier du projet et le français courant. Les termes du format
restent dans les diagnostics et les documents de preuve.

| Ce que l'utilisateur lit | Ce qui est évité à l'écran |
| --- | --- |
| Tâche, groupe de tâches, jalon | élément, nœud, summary task, milestone |
| Début, fin, durée en jours ouvrés | start, end, duration, offset |
| Lien, Fin-début, Début-début, Fin-fin, Début-fin | depend, FF, SS, FS, SF |
| Date imposée, début au plus tôt | contrainte code 1, constraint |
| Décalage, fermeté forte ou souple | difference, hardness, rubber |
| Avancement | progression, percent complete |
| Responsable, ressource, affectation | assignment, resource id |
| Planning de référence | baseline |
| Jours chômés, jour ajouté | week-end, holiday type |
| Révision | revision id, version number |
| Fichier GanttProject (.gan) | XML, profil 3.3.3330 |

Les noms de produits restent tels quels : Kiara, GanttProject. Un libellé de bouton garde
le même verbe que le message de confirmation : **Enregistrer** puis « Modifications
enregistrées. », **Exporter** puis « Fichier prêt. ».

## 6. Interactions à la souris

| Geste | Effet | Récupération |
| --- | --- | --- |
| Clic sur une ligne | sélectionne la tâche, met la ligne et la barre en évidence | clic ailleurs |
| Double-clic sur une ligne ou une barre | ouvre le détail | `Échap` |
| Glisser une barre | déplace la tâche, avec aimantation au jour ouvré | `Échap` avant relâchement |
| Glisser une poignée de fin | change la durée | `Échap` avant relâchement |
| Glisser d'une poignée de lien vers une autre barre | crée le lien proposé, Fin-début par défaut | `Échap` |
| Molette avec `Ctrl` | zoome la chronologie autour du curseur | bouton de zoom |
| Défilement horizontal | déplace les deux zones ensemble | barre de défilement |
| Glisser l'en-tête de colonne | réordonne les colonnes | menu Colonnes > Réinitialiser |
| Double-clic sur un séparateur | ajuste la colonne au contenu | largeur par défaut |
| Clic sur un triangle de groupe | replie ou déplie les enfants | tout déplier |

Un geste ne s'applique jamais directement : il produit une projection visible, puis
l'aperçu serveur, puis l'application. Un déplacement qui traverse un jour chômé est
ramené au jour ouvré suivant et l'aperçu le dit.

## 7. Clavier et focus

Toutes les commandes principales sont atteignables sans souris. La table est un `treegrid`
avec une ligne focusable à la fois.

| Touche | Contexte | Effet |
| --- | --- | --- |
| `Flèche haut`, `Flèche bas` | table | ligne précédente ou suivante |
| `Flèche droite`, `Flèche gauche` | ligne de groupe | déplie ou replie |
| `Origine`, `Fin` | table | première ou dernière ligne |
| `Entrée` | ligne | ouvre le détail ou valide l'édition rapide |
| `Inserr` | table | crée une tâche sous la ligne |
| `Suppr` | table | demande la suppression ou l'archivage, jamais immédiat |
| `L` | table | démarre un lien depuis la ligne |
| `I` | table | ouvre « Pourquoi cette date ? » |
| `F2` | ligne | renomme sur place |
| `Échap` | édition ou aperçu | annule le geste et rend le focus à la ligne |
| `Ctrl+Entrée` | aperçu | applique le lot |
| `Tabulation` | panneau de détail | champ suivant, puis barre d'actions |
| `Alt+Flèche gauche` | barre | semaine précédente |

La sous-navigation garde la convention existante : `Flèche gauche` et `Flèche droite`
parcourent les onglets, `Origine` et `Fin` vont au premier ou au dernier. Le focus reste
visible, avec un contour de 2 px, sur toutes les surfaces, y compris les barres de la
chronologie.

## 8. États

| État | Ce qui s'affiche | Action proposée |
| --- | --- | --- |
| Chargement | squelettes de lignes et libellé « Chargement du planning » | aucune |
| Vide | message du §4.3, deux actions | créer ou importer |
| Vide après filtre | « Aucune tâche ne correspond à ce filtre. » | **Réinitialiser la vue** |
| Lecture seule | bandeau « Consultation seule : le planning ne peut pas être modifié » | aucune écriture proposée |
| Erreur de lecture | « Planning inaccessible. » et le motif serveur | **Réessayer** |
| Erreur de commande | message sous le champ ou en tête d'aperçu, focus sur le champ | corriger, **Annuler** |
| Conflit de révision | « Le planning a changé depuis l'ouverture. » | **Actualiser l'aperçu**, le geste est conservé |
| Cycle de liens | « Ce lien créerait un cycle : A dépend déjà de B. » | changer de cible ou annuler |
| Import refusé | motif nommé : racine inconnue, fichier trop gros, XML invalide | **Choisir un autre fichier** |
| Export impossible | motif : révision inconnue, droits insuffisants | **Actualiser** |
| Grand planning | compteur de tâches affichées, rendu progressif | **Filtrer** |
| Hors portée | « Projet introuvable. » | revenir à la liste |

Un message d'erreur ne remplace jamais la donnée : la table reste affichée sous l'erreur,
avec les valeurs lues. Un état de chargement ne masque pas les commandes déjà utilisables.

## 9. Recette de la conception

À vérifier avant de passer aux cartes suivantes, et de nouveau en E13 avec captures :

- [ ] Les trois onglets Planification restent atteignables au clavier et annoncent leur
      sélection.
- [ ] À 1280 × 720, la maquette du §4.2 tient sans défilement vertical de la page ; la
      table et la chronologie gardent au moins huit lignes visibles.
- [ ] Un projet profond de trois niveaux s'ouvre sans perte de sélection au repli d'un
      groupe, et un projet vide montre l'état du §4.3.
- [ ] Chaque fonction du tableau de rapprochement du §2 est retrouvée dans l'ancien écran
      ou dans l'éditeur, avec le même résultat.
- [ ] `Échap` annule un déplacement, un redimensionnement et un lien, et rend le focus à la
      ligne d'origine.
- [ ] Un conflit de révision conserve le geste et propose **Actualiser l'aperçu**.
- [ ] Les messages d'erreur nomment la tâche ou le champ, jamais un identifiant technique.

La vérification visuelle réelle, captures aux trois résolutions, appartient à E13. Ce
document fournit la cible ; il ne remplace pas la mesure.

## 10. Réserves

- **Import historique et import complet coexistent.** L'ancien import depuis Échéances
  envoie un planning déjà analysé par le navigateur ; le nouveau lit le fichier côté
  serveur. E11 doit expliquer la différence en un mot — « dates et jalons » contre
  « planning complet » — ou masquer l'ancien si le nouveau le couvre sans perte.
- **Coûts masqués.** L'éditeur n'affiche aucun montant pour un éditeur ou un lecteur. Le
  propriétaire voit le coût dans le panneau de détail et dans le rapport d'export (F04,
  C10).
- **Période longue.** Au-delà de deux ans, la chronologie n'affiche que les en-têtes de
  mois et le zoom par défaut se cale sur le mois courant ; la recette de E13 doit le
  confirmer.
- **Accessibilité.** La cible est WCAG 2.2 AA sur les parcours décrits. Aucune conformité
  complète ne sera annoncée sans la recette E13.
