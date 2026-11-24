# Règles du planificateur de la référence

Carte **GAN-A05** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330.

**Statut : mesuré sur 17 cas, recette partielle.** Les quatre types de lien, les décalages
positifs et négatifs, les contraintes fortes, les jours ouvrés, les jours fériés, les jalons
et l'effet de chaîne sont établis par mesure. Deux situations ne sont **pas déterministes**
dans la référence : les contraintes souples et les cycles, dont le résultat change d'un
chargement à l'autre. Restent non mesurés : les liens portés par un groupe, l'effet de
l'ordre des opérations, et les options d'application qui changent le comportement.

## Méthode

Chaque cas est un fichier `.gan` à deux tâches, écrit dans
`agent/tests/fixtures/gantt/scheduling/` en deux versions : `<cas>-entree.gan` (dates et
liens posés par nous, sur un squelette écrit par l'application) et `<cas>-sortie.gan`
(fichier réécrit par l'application après chargement et enregistrement).

La mesure consiste à ouvrir le fichier d'entrée dans la référence, laisser le chargement
terminer, enregistrer (`Ctrl-S`), quitter, puis **relire les dates que l'application
elle-même a écrites**. Aucune date n'est lue à l'écran ni déduite : la seule source est
l'enregistrement de l'application. Les valeurs sont dans
[scheduling/manifeste.md](../../tests/fixtures/gantt/scheduling/manifeste.md).

Reproduction outillée, hors dépôt : `toolchain/ganttproject-3.3.3330/gen-mesures.sh`
(écrit les entrées) puis `run-mesures.sh` (fait passer chaque cas dans l'application et
conserve les sorties). Les deux scripts n'utilisent que le clavier, l'interface graphique
n'exposant pas d'arbre d'accessibilité exploitable.

## Ce que l'application écrit

### Sens du lien

Le `<depend>` est porté par la **tâche prédécesseur** et son attribut `id` désigne le
**successeur**. C'est l'inverse de la lecture naturelle d'un tableur, où la ligne du
successeur porte son prédécesseur.

| Preuve | Détail |
| --- | --- |
| Mesure | `m13-chaine-3` : trois tâches chaînées (`t0`→`t1`→`t2`) se relisent dans le même ordre après passage, et les dates recalculées confirment la propagation |
| Code livré | `TaskSaver` écrit les liens de `getDependenciesAsDependee()` et inscrit `getDependant()` dans `id` |
| Chargement | `TaskLoader.loadDependencies` construit `GanttDependStructure(tâche hôte, id du lien, …)` |
| Aller-retour | `m19-ss` : un lien placé sous `t0` vers `id="1"` déplace `t1` et laisse `t0` en place, alors que les deux tâches étaient désalignées |

### Attributs du lien

| Attribut | Valeurs observées | Sens mesuré |
| --- | --- | --- |
| `type` | `1`, `2`, `3`, `4` | `1` début-début, `2` fin-début, `3` fin-fin, `4` début-fin |
| `difference` | entier, négatif accepté | décalage en **jours ouvrés** |
| `hardness` | `Strong`, `Rubber` | `Strong` déplace les dates ; `Rubber` les déplace irrégulièrement selon les chargements |

Les valeurs de `type` suivent l'ordre de l'énumération livrée `ConstraintType`, dont la
valeur persistée est l'indice augmenté de un : `startstart=1`, `finishstart=2`,
`finishfinish=3`, `startfinish=4`. La correspondance est confirmée par les mesures
`m19-ss`, `m2-fs-base`, `m8-ff` et `m18-sf-inverse`.

### Jalons

Un jalon est une tâche `meeting="true"` de `duration="0"`. Les fichiers portent en plus
`empty-milestones="true"` sur l'élément `<tasks>`. La distribution contient en outre un
libellé de conversion pour les anciens jalons d'une journée (clés `legacyMilestones.*` du
paquet de traduction : « Votre projet comporte d'anciens jalons d'une durée d'un jour », avec
conversion en jalon de durée nulle ou conservation en tâche d'un jour). Ce dialogue n'a pas
été déclenché pendant les mesures : aucune fixture ne contient de jalon d'une journée, et le
cas reste à observer (écart A05-6).

### Jours fériés

| Emplacement | Effet mesuré |
| --- | --- |
| `<calendars><date year="2026" month="11" date="25" type="HOLIDAY"/></calendars>` | Férié pris en compte : `m16-ferie-mois1` décale la chaîne au 30 novembre |
| Même élément sous `<day-types><days>` | Ignoré et **perdu** à l'enregistrement : `m11-jour-ferie` revient à `<days/>` |
| `month` en base zéro (`month="10"` pour novembre) | Aucun effet en novembre : `m17-ferie-mois0` place le férié en octobre |

L'attribut `month` est donc en **base un**, comme dans les fichiers `.calendar` livrés. Les
types admis sont `HOLIDAY`, `WORKING_DAY` et `NEUTRAL`. L'élément `<days>` sous `<day-types>`
n'est pas le porteur des fériés dans ce profil de fichier.

## Modèle de dates

L'application raisonne sur une **fin exclusive** : une tâche d'une journée démarrant le
24 novembre se termine, au sens du calcul, le 25 novembre. Durée et dates se déduisent donc
l'une de l'autre sans ambiguïté :

`fin_exclusive = début + durée en jours ouvrés`

Un jalon de durée zéro a `fin_exclusive = début`. La colonne « Date de fin » du tableau
affiche, elle, le **dernier jour travaillé** (fin inclusive) : dans
`m3-fs-weekend`, `t0` démarre le vendredi 27/11 sur deux jours et la colonne affiche
`30/11`, le lundi suivant (capture `captures/m3-affichage-fin.png`, conservée hors dépôt avec
les autres). La même tâche, enregistrée, porte `start="2026-11-27" duration="2"`, sans date de
fin stockée : la fin affichée est calculée, jamais persistée.

## Les quatre liens

Toutes les mesures utilisent le calendrier par défaut (samedi et dimanche chômés) et un
décalage nul, sauf mention.

| Cas | Lien | Entrée | Sortie écrite par l'application | Règle |
| --- | --- | --- | --- | --- |
| `m19-ss` | début-début | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 24/11 | `début_successeur = début_prédécesseur + décalage` |
| `m2-fs-base` | fin-début | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 27/11 | `début_successeur = fin_exclusive_prédécesseur + décalage` |
| `m8-ff` | fin-fin | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 25/11, donc fin exclusive 27/11 | `fin_exclusive_successeur = fin_exclusive_prédécesseur + décalage` |
| `m18-sf-inverse` | début-fin | `t0` 20/11 durée 2 ; `t1` 24/11 durée 2 | `t1` = 18/11, donc fin exclusive 20/11 | `fin_exclusive_successeur = début_prédécesseur + décalage` |
| `m15-sf` | début-fin déjà satisfait | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | inchangé | la règle précédente est déjà vérifiée |

Les quatre liens s'appliquent au **successeur**, y compris le début-fin, qui aligne la fin
du successeur sur le début du prédécesseur.

## Propriétés vérifiées

| Propriété | Cas | Preuve |
| --- | --- | --- |
| Le lien est une **égalité**, pas un plancher | `m4-fs-plancher` | `t1` daté du 1/12 est ramené au 25/11, date imposée par le lien |
| Les jours non travaillés sont sautés | `m3-fs-weekend` | `t0` du vendredi 27/11 sur deux jours finit le lundi 30 ; `t1` démarre le 1/12 |
| Un jour férié du projet décale le calcul | `m16-ferie-mois1` | Férié du 25/11 : la chaîne finit le 27 et le successeur passe du 27 au 30 |
| Le décalage positif compte en jours ouvrés | `m5-fs-lag3` | `difference="3"` depuis une fin exclusive au 27/11 donne le 2/12 (30/11, 1/12, 2/12) |
| Le décalage négatif est accepté | `m10-lag-negatif` | `difference="-2"` depuis le 27/11 donne le 25/11 |
| Une contrainte `Rubber` ne déplace rien | `m7-fs-rubber` et ses trois répétitions | `t1` reste au 20/11 à deux passages, avant même le début du prédécesseur ; il passe au 27/11 au troisième. Le lien est conservé dans les trois cas |
| Un jalon en fin de lien place le successeur sur la frontière | `m6-fs-jalon` | Jalon successeur d'un prédécesseur finissant le 26 : posé au 27/11 |
| Un jalon en tête de lien ne consomme pas de jour | `m9-jalon-pred` | Jalon prédécesseur du 24 : successeur posé au 24/11, pas au 25 |
| Une chaîne se propage de proche en proche | `m13-chaine-3` | `t0` 24/11 durée 3 donne `t1` 27/11 puis `t2` 1/12 |
| Un cycle n'empêche pas l'ouverture | `m12-cycle` et ses trois répétitions | Aucune boîte, aucun plantage. Un passage conserve un seul lien et planifie au 27/11, les deux autres conservent les deux liens et ne planifient rien |

## Instabilité du recalcul à l'ouverture

Deux situations donnent des résultats différents **pour le même fichier d'entrée**, passé
trois fois de suite dans la même installation :

| Situation | Résultats observés sur 3 passages | Conséquence |
| --- | --- | --- |
| Contrainte `Rubber` violée | 1 fois appliquée (`t1` = 27/11), 2 fois ignorée (`t1` = 20/11) | L'application ne garantit pas un état stable pour une contrainte souple |
| Cycle de deux liens | 1 fois amputé d'un lien et planifié, 2 fois conservé et non planifié | Un aller-retour par la référence peut modifier un projet cyclique |

Les quinze autres cas ont été passés deux fois au moins et ont donné le même résultat à
chaque passage.

Pour Kiara, la conclusion est nette : **il ne faut pas utiliser la référence comme
normaliseur**. Un import doit lire les liens et les dates sans s'appuyer sur un recalcul de
GanttProject, et notre moteur doit définir un comportement déterministe pour les contraintes
souples et les cycles.

## Ce que la référence ne fait pas

| Absence | Constat |
| --- | --- |
| Aucune contrainte de date fixe | Ni « début au plus tôt », ni « doit commencer le ». L'énumération livrée ne contient que les quatre liens, et aucun libellé de l'interface française ne les mentionne |
| Aucun refus explicite de cycle | Le cycle est conservé ou amputé sans message ; voir l'instabilité ci-dessus |

Le scénario 6 du corpus natif (« Contrainte de date ») est donc sans objet dans cette
version : il sera clos par un constat, pas par une fixture.

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A05-1 | Liens portés par un groupe non mesurés | Créer un groupe à deux enfants, lier une tâche à ce groupe, relever la date |
| A05-2 | Effet de l'ordre des opérations non mesuré | Poser deux liens entrants sur la même tâche, dans deux ordres, comparer |
| A05-3 | Options d'application non mesurées | « Début du projet », « Afficher seulement les week-ends », semaine type modifiée |
| A05-4 | Déplacement manuel non mesuré | Le recalcul à l'ouverture impose l'égalité ; que fait un glissement à la souris ? Non testé, la souris n'étant pas pilotable sur ce poste |
| A05-5 | Contraintes de date fixes absentes de la référence | À trancher avec le métier : la parité ne peut pas s'appuyer sur une fonction inexistante |
| A05-6 | Jalon d'une journée bloquant à l'ouverture | Décrire le dialogue et le choix retenu pour Kiara à l'import |

## Conséquences pour Kiara

1. Le modèle de calcul de Kiara ne doit pas hériter du sens inversé du lien : dans nos
   tables, le successeur portera son prédécesseur, et l'adaptateur fera la conversion.
2. La contrainte de précédence de Kiara est aujourd'hui un **plancher** (voir
   [raccords-kiara.md](raccords-kiara.md)) ; la référence, elle, ramène le successeur sur la
   date imposée, y compris vers le passé. Le choix n'est pas technique mais métier : il doit
   être tranché avant d'importer des dates.
3. Le décalage s'exprime en jours ouvrés, jamais en jours calendaires : toute conversion en
   dates réelles doit passer par un calendrier de projet, pas par une addition de jours.
4. Un fichier importé peut contenir des cycles et des contraintes souples ; l'import doit
   les conserver sans les transformer silencieusement, puisque la référence ne les traite pas
   de façon reproductible.
5. L'import ne doit pas déclencher un recalcul de la référence pour normaliser un projet :
   le résultat de ce recalcul n'est pas stable. Kiara lit les dates écrites et applique ses
   propres règles.
