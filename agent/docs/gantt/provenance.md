# Règles de provenance et de licence

Carte **GAN-A02** · Rédigé le 24 novembre 2026.

**Statut : atteint sur le fond.** Les règles sont posées et applicables aux cartes
suivantes. Deux points restent à trancher par le responsable du dépôt : la licence cible
du code Kiara et le régime des captures d'écran (voir [§ Décisions à prendre](#décisions-à-prendre)).

## Principe

Le moteur Kiara est une **réimplémentation indépendante**. GanttProject Desktop est publié
sous GPLv3 ; son code Java, ses feuilles de style et ses ressources graphiques sont
protégés. Le travail de Kiara part de trois sources autorisées :

1. le **comportement observé** de la distribution de référence, consigné en mesures et
   comptes rendus dans `agent/docs/gantt/` ;
2. la **documentation publique** du produit (guide utilisateur, notes de version) ;
3. des **fichiers et données produits par l'équipe Kiara**.

Rien d'autre n'entre dans le contexte d'un agent qui écrit du code Kiara : ni source Java,
ni extrait de ressource, ni fichier `.gan` de tiers, ni capture contenant du contenu
protégé.

## Base juridique

| Référence | Portée retenue |
| --- | --- |
| GPLv3 de la distribution (vérifiée, `Copyright (C) 2003-2022, GanttProject Team`) | Interdit de recopier, d'adapter ou de traduire le code et les ressources livrées dans un composant distribué par Kiara. Ne contamine pas un composant écrit sans dérivation. |
| Mention de la boîte « À propos » (relevée le 24 novembre 2026) | `Copyright (C) 2003-2026 Contributeurs à GanttProject, BarD Software s.r.o.` — la distribution porte donc **deux mentions de titulaire différentes** : celle du fichier `LICENSE` et celle de l'interface. Toute notice de livraison doit reprendre les deux, et aucune ne doit être citée seule. |
| CJUE, 2 mai 2012, C-406/10, *SAS Institute* | La fonctionnalité d'un programme, son langage de programmation et le format de ses fichiers de données ne sont pas protégés par le droit d'auteur. Le code qui les met en œuvre l'est. |
| CPI, art. L122-6-1 | Les idées, les méthodes et les algorithmes ne sont pas protégeables ; seule leur expression l'est. |

Conséquence opérationnelle : reproduire un comportement de calcul constaté est licite.
Traduire une classe Java en Python ne l'est pas. La frontière est donc **l'origine du
raisonnement**, et c'est pourquoi chaque livrable du lot A doit nommer sa source.

## Ce qu'un agent d'observation transmet

L'agent qui observe la distribution ne transmet jamais de matière amont. Il produit :

- des **mesures** : entrées, résultat attendu, méthode de reproduction ;
- des **descriptions** de format : nom d'attribut, type, valeurs observées, sans copie de
  fichier tiers ;
- des **fixtures créées par l'équipe** dans `agent/tests/fixtures/gantt/` ;
- des **renvois** vers l'archive amont par empreinte SHA-256, jamais par fichier joint.

L'agent d'implémentation ne reçoit que ces livrables et n'a pas accès à
`toolchain/ganttproject-3.3.3330/`. C'est la règle qui rend la séparation vérifiable : le
code produit ne peut pas être une dérivation de ce qu'il n'a pas vu.

## Fixtures

| Catégorie | Emplacement | Règle |
| --- | --- | --- |
| Fixtures créées par l'équipe | `agent/tests/fixtures/gantt/` | Versionnées, fictives, avec manifeste : scénario, action, profil, résultat attendu |
| Corpus amont de référence | `toolchain/ganttproject-3.3.3330/` | Jamais copié dans le dépôt ; cité par empreinte |
| Fichiers reçus d'un tiers | hors dépôt, bibliothèque documentaire | Traités comme données métier, avec droits et rétention |
| Fichier réel d'un projet pilote | hors dépôt | Anonymisé avant tout usage en recette |

`HouseBuildingSample.gan`, livré dans l'archive, reste un corpus amont : il sert à
observer et à comparer, jamais de fixture versionnée. Son empreinte est reprise dans
[reference.md](reference.md).

## Captures d'écran

Une capture de l'application de référence contient de l'interface, des icônes et des
polices amont. Elle ne doit pas entrer dans un livrable distribué. Elle reste une preuve
interne d'observation, conservée hors dépôt et citée par nom et empreinte. Si une capture
doit figurer dans un dossier de livraison, elle est traitée comme un élément tiers avec
notice, sur décision explicite de l'intégrateur.

Pour Kiara, les preuves visuelles attendues par les cartes E13 et I05 sont des captures de
**l'interface Kiara**, produites sur données fictives : elles ne posent pas cette question.

## Registre des dépendances

Aucune dépendance nouvelle n'est introduite à ce stade. Le registre est ouvert pour les
cartes qui en ajouteront ; chacune doit être inscrite ici avant sa mise en œuvre.

| Dépendance | Carte prévue | Licence | État |
| --- | --- | --- | --- |
| Analyseur XML de la bibliothèque standard Python | D02 | PSF | À utiliser par défaut, aucune bibliothèque tierce |
| Évaluation d'expressions de colonnes calculées | F06 | — | Grammaire restreinte écrite par Kiara ; pas d'évaluateur tiers |
| Génération PDF | G08 | — | À trancher : filière déjà présente dans Kiara ou dépendance validée |

Le dépôt pratique déjà le recensement des notices tierces, par exemple sous
`client-android/app/src/main/assets/third-party/`. Toute dépendance ajoutée par le
chantier Gantt y ajoute sa notice au moment de la livraison (GAN-I07).

## Provenance de l'import de dates existant

L'import de dates `agent/web/src/lib/ganttProject.ts` et son écran
`agent/web/src/components/GanttProjectImport.tsx` sont **présents dans l'arbre de travail
et absents de l'historique Git** : `git ls-files` ne les connaît pas, aucun commit ne les
mentionne. Leur origine ne peut donc pas être établie par l'historique, et l'absence de
traçabilité est en soi un constat à corriger : il faut les commiter avant de les réutiliser.

Sur le fond, leur lecture est originale et ne dérive d'aucune source amont visible :

- analyse XML par `DOMParser` sur une chaîne, refus des `<!DOCTYPE>` ;
- calendrier reconstruit depuis `<default-week>` et `<calendars > date` ;
- durée convertie en jours ouvrés par itération sur des jours civils ;
- aucune portion de texte, de ressource ou de structure copiée de la distribution.

Deux lectures de format y sont douteuses au regard de l'observation consignée dans
[reference.md](reference.md), et doivent être revues avant toute réutilisation :

| Point | Constat | Risque |
| --- | --- | --- |
| Détection du jalon | Le code retient `meeting="true"`. Dans l'échantillon amont, les 4 jalons portent bien `meeting="true"` **et** `duration="0"` ; un jalon ordinaire de durée zéro serait compté comme tâche | Jalon perdu à l'import ; GAN-D04 et GAN-D10 doivent fixer la règle |
| Jours ouvrés | `only-show-weekends` est interprété comme « tous les jours travaillés ». L'attribut relève de l'affichage | Fin de tâche fausse sur un fichier portant cette option |

Ces deux constats justifient la réserve du plan sur le mode « dates seules » : il reste
utilisable, mais son calcul doit être aligné sur le moteur avant d'être présenté comme
comparable.

## Décisions à prendre

| Décision | Pourquoi elle bloque | Qui décide |
| --- | --- | --- |
| Licence cible du code Kiara (MIT annoncée dans le contrat 1 du plan) | Le dépôt n'a **aucun fichier de licence racine**. Une cible MIT ne peut pas être supposée : elle engage la distribution | Responsable du dépôt |
| Régime des captures d'écran amont | Détermine si une capture peut entrer dans un dossier de livraison | Intégrateur |
| Sort de l'import de dates non commité | Décide s'il devient la base du mode « dates seules » ou s'il est réécrit après GAN-D04 | Intégrateur, avec GAN-E11 |

## Preuves de la carte

| Critère de recette | État |
| --- | --- |
| Une fixture témoin a une origine et une destination tracées | Atteint : `HouseBuildingSample.gan` → corpus amont hors dépôt, empreinte citée, jamais fixture |
| Une dépendance témoin a une origine et une destination tracées | Atteint : le registre nomme la dépendance XML standard et son emploi |
| Le dossier de livraison sait justifier ses composants et notices | Non atteint : dépend du lot I (GAN-I07) |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A02-1 | Aucune licence racine dans le dépôt | Décision du responsable ; tant qu'elle manque, ne rien distribuer sous MIT |
| A02-2 | Import de dates absent de l'historique | À commiter, puis à réviser selon les deux constats ci-dessus |
| A02-3 | Régime des captures amont non tranché | Décision de l'intégrateur avant la première capture de menu |
