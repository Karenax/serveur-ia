# Manifeste des cas de planification

Carte **GAN-A05** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330.

Chaque cas existe en deux fichiers : `-entree.gan` (ce qui a été présenté à l'application)
et `-sortie.gan` (ce que l'application a réécrit après chargement et enregistrement). Le
squelette de tous les fichiers vient de l'application elle-même ; seules les dates, les
durées, le drapeau de jalon, les liens et les contraintes ont été posés à la main dans les
entrées. Contenu fictif, aucune donnée de projet réelle.

Trente-trois cas, dont deux répétés trois fois pour éprouver la stabilité du recalcul.

Empreintes : [empreintes.txt](empreintes.txt), vérifiables par `sha256sum -c empreintes.txt`
depuis ce répertoire. Règles et analyse : [regles-calcul.md](../../../../docs/gantt/regles-calcul.md).

Calendrier des entrées : semaine type de la référence, samedi et dimanche chômés, aucun
férié sauf dans les cas `m11`, `m16` et `m17`. Le lien est écrit dans la tâche
**prédécesseur**, son `id` désigne le successeur.

## Cas mesurés

| Cas | Lien | Entrée | Sortie écrite par l'application | Ce que le cas établit |
| --- | --- | --- | --- | --- |
| `m2-fs-base` | fin-début | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 27/11 | Le successeur est posé au lendemain ouvré de la fin du prédécesseur |
| `m3-fs-weekend` | fin-début | `t0` 27/11 durée 2 ; `t1` 20/11 | `t1` = 1/12 | Le week-end n'est pas consommé : fin le lundi 30, successeur le mardi 1er |
| `m4-fs-plancher` | fin-début | `t0` 24/11 durée 1 ; `t1` 1/12 | `t1` = 25/11 | Le lien est une égalité : un successeur daté plus tard est ramené |
| `m5-fs-lag3` | fin-début, décalage +3 | `t0` 24/11 durée 3 ; `t1` 20/11 | `t1` = 2/12 | Le décalage compte en jours ouvrés après la fin exclusive |
| `m6-fs-jalon` | fin-début, successeur jalon | `t0` 24/11 durée 3 ; `t1` jalon au 20/11 | `t1` = 27/11 | Un jalon successeur prend la frontière du lien |
| `m7-fs-rubber` | fin-début souple | `t0` 24/11 durée 3 ; `t1` 20/11 | `t1` = 27/11 à un passage, 20/11 aux deux suivants | Une contrainte souple n'est pas appliquée de façon stable |
| `m8-ff` | fin-fin | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 25/11 | Les fins exclusives sont alignées, donc la fin vaut le 27/11 |
| `m9-jalon-pred` | fin-début depuis un jalon | `t0` jalon au 24/11 ; `t1` 20/11 durée 2 | `t1` = 24/11 | Un jalon prédécesseur ne consomme pas de jour |
| `m10-lag-negatif` | fin-début, décalage −2 | `t0` 24/11 durée 3 ; `t1` 20/11 | `t1` = 25/11 | Le décalage négatif est accepté et remonte dans les jours ouvrés |
| `m11-jour-ferie` | fin-début, férié sous `<day-types><days>` | `t0` 23/11 durée 4 ; `t1` 20/11 | `t1` = 27/11, férié perdu | Cet emplacement n'est pas le porteur des fériés |
| `m12-cycle` | fin-début dans les deux sens | `t0` 24/11 durée 3 ; `t1` 20/11 | `t1` = 27/11 avec un lien conservé, 20/11 avec deux | Un cycle est conservé ou amputé selon le passage, sans message |
| `m13-chaine-3` | fin-début en chaîne | `t0` 24/11 durée 3 ; `t1` 20/11 ; `t2` 20/11 | `t1` = 27/11 ; `t2` = 1/12 | La contrainte se propage de proche en proche |
| `m15-sf` | début-fin | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | inchangé | Le lien déjà satisfait ne déplace rien |
| `m16-ferie-mois1` | fin-début, férié sous `<calendars>` | `t0` 23/11 durée 4 ; férié 25/11 | `t1` = 30/11 | Le férié est appliqué à cet emplacement, mois en base un |
| `m17-ferie-mois0` | fin-début, férié en base zéro | `t0` 23/11 durée 4 ; `month="10"` | `t1` = 27/11 | Le mois est lu en base un : le férié tombe en octobre |
| `m18-sf-inverse` | début-fin contraignant | `t0` 20/11 durée 2 ; `t1` 24/11 durée 2 | `t1` = 18/11 | La fin du successeur vient sur le début du prédécesseur |
| `m19-ss` | début-début | `t0` 24/11 durée 3 ; `t1` 20/11 durée 2 | `t1` = 24/11 | Les débuts sont alignés sur le prédécesseur |

## Liens de groupe, ordre et semaine type

| Cas | Situation | Entrée | Sortie écrite par l'application | Ce que le cas établit |
| --- | --- | --- | --- | --- |
| `m20-groupe-pred` | fin-début depuis un groupe | groupe de deux enfants (24/11 durée 3 et 27/11 durée 2) ; `t3` au 20/11 durée 2 | `t3` = 1/12 | Un groupe transmet la fin la plus tardive de ses enfants |
| `m22-samedi-travaille` | fin-début, samedi travaillé | `t0` 27/11 durée 2 ; `t1` 20/11 | `t1` = 30/11 | La semaine type déplace le décalage, d'un jour ici |
| `m23-ordre-a` | deux fin-début forts sur la même tâche | `p1` 24/11 durée 3 ; `succ` 20/11 ; `p2` 1/12 durée 2 | `succ` = 3/12 | Le lien le plus tardif l'emporte |
| `m23-ordre-b` | même cas, éléments du fichier inversés | `p2`, `succ`, `p1` | `succ` = 3/12 | L'ordre du fichier ne change pas le résultat |

## Contraintes de date

`thirdDate` porte la date, `thirdDate-constraint` le code. Les cas avec lien mesurent la
précédence ; les cas isolés mesurent l'effet propre de chaque code, sans aucun lien.

| Cas | Situation | Entrée | Sortie écrite par l'application | Ce que le cas établit |
| --- | --- | --- | --- | --- |
| `m24-contrainte-0` | code `0`, date au 15/12, avec un lien qui impose le 27/11 | `t1` 20/11 | `t1` = 27/11 | Le lien décide |
| `m25-contrainte-1` | code `1`, date au 15/12, même lien | `t1` 20/11 | `t1` = 15/12 | La contrainte dure l'emporte sur le lien |
| `m26-contrainte-2` | code `2`, date au 15/12, même lien | `t1` 20/11 | `t1` = 27/11 | Le lien décide |
| `m27-contrainte-3` | code `3`, date au 15/12, même lien | `t1` 20/11 | `t1` = 27/11 | Le lien décide |
| `m27-isole-c0-tard` | code `0` seul, date au 15/12 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |
| `m28-isole-c1-tard` | code `1` seul, date au 15/12 | `t0` 20/11 | `t0` = 15/12 | La date est imposée |
| `m29-isole-c2-tard` | code `2` seul, date au 15/12 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |
| `m30-isole-c3-tard` | code `3` seul, date au 15/12 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |
| `m31-isole-c0-tot` | code `0` seul, date au 2/11 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |
| `m32-isole-c1-tot` | code `1` seul, date au 2/11 | `t0` 20/11 | `t0` = 2/11 | Imposée aussi vers le passé |
| `m33-isole-c2-tot` | code `2` seul, date au 2/11 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |
| `m34-isole-c3-tot` | code `3` seul, date au 2/11 | `t0` 20/11 | `t0` = 20/11 | Aucun déplacement |

## Répétitions de stabilité

Trois passages du même fichier d'entrée, pour deux cas dont le résultat a varié d'un
chargement à l'autre.

| Fichier | Lien | Sortie |
| --- | --- | --- |
| `m7-fs-rubber-repetition-1.gan` | fin-début souple conservé | `t1` = 27/11 |
| `m7-fs-rubber-repetition-2.gan` | fin-début souple conservé | `t1` = 20/11 |
| `m7-fs-rubber-repetition-3.gan` | fin-début souple conservé | `t1` = 20/11 |
| `m12-cycle-repetition-1.gan` | un seul lien conservé | `t1` = 27/11 |
| `m12-cycle-repetition-2.gan` | deux liens conservés | `t1` = 20/11 |
| `m12-cycle-repetition-3.gan` | deux liens conservés | `t1` = 20/11 |

Les quinze autres cas ont été passés deux fois au moins, sans variation.

## Limites

- Les cas ne portent ni groupe, ni ressource, ni coût, ni calendrier personnalisé par tâche.
- Le déplacement manuel dans le diagramme n'a pas été mesuré : seul le recalcul au
  chargement est observé.
- Un jalon d'une journée déclenche à l'ouverture une question bloquante ; aucun cas ne
  l'utilise, ce dialogue n'ayant pas été franchi.
