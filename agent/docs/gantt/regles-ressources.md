# Ressources, coûts et champs calculés dans la référence

Carte **GAN-A06** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330.

**Statut : format établi, calculs non mesurables en l'état.** Le format des ressources,
rôles, affectations, taux, absences et coûts manuels est vérifié par aller-retour complet dans
l'application. En revanche les **valeurs calculées** — coût calculé, charge journalière,
surcharge — ne sont écrites dans aucun fichier : elles n'existent qu'à l'écran, et l'écran
n'est pas pilotable sur ce poste. La recette de la carte, qui exige une table d'attendus par
jour et par ressource, n'est donc **pas atteinte**.

## Méthode

Même méthode que [regles-calcul.md](regles-calcul.md) : des fichiers `.gan` présentés à
l'application, puis relus dans ce que l'application a réécrit. Les cas vivent dans
[../../tests/fixtures/gantt/resources/](../../tests/fixtures/gantt/resources/), avec entrée,
sortie et empreintes. Reproduction : `gen-mesures5.sh` puis `run-mesures.sh`, hors dépôt.

## Format vérifié par aller-retour

| Élément | Forme écrite | Ce que l'aller-retour établit |
| --- | --- | --- |
| Ressource | `<resource id="0" name="Camille Roy" function="0" contacts="" phone="0600000001">` | `id`, `name`, `function`, `contacts`, `phone` conservés à l'identique |
| Taux | `<rate name="standard" value="40"/>` | Taux horaire conservé, un seul taux par ressource dans nos cas |
| Rôle | `<roles><role id="0" name="Concepteur"/></roles>` | Rôles du projet conservés avec leurs identifiants |
| Jeu de rôles | `<roles roleset-name="Default"/>` | Un jeu de rôles par défaut vide coexiste avec les rôles du projet |
| Affectation | `<allocation task-id="0" resource-id="0" function="0" responsible="true" load="100.0"/>` | Quatre propriétés utiles : tâche, ressource, rôle au moment de l'affectation, responsable, charge |
| Charge | `load="100.0"`, `load="50.0"` | Décimal à un chiffre, en pourcentage ; conservé tel quel |
| Absence | `<vacation start="2026-11-23" end="2026-11-25" resourceid="0"/>` | Absence conservée à l'identique |

Les identifiants de ressource et de rôle sont **locaux au fichier** : ce sont des entiers
séquencés, sans rapport avec un identifiant métier. Le même entier peut désigner un rôle dans
un fichier et une ressource dans un autre ; seule la position dans le document donne le sens.

## Coûts

| Cas | Entrée | Sortie écrite par l'application |
| --- | --- | --- |
| `r4-cout-manuel` | `cost-manual-value="1234" cost-calculated="false"` | `cost-manual-value="1234" cost-calculated="false"` conservé |
| `r1-ressources` | `cost-manual-value="0" cost-calculated="true"` avec deux affectations | **les deux attributs disparaissent** |
| `r5-cout-calcule-sans-affectation` | `cost-manual-value="0" cost-calculated="true"` sans affectation | **les deux attributs disparaissent** |

Le calcul ne dépend donc pas des affectations : c'est le **drapeau** `cost-calculated="true"`
qui n'est pas conservé. L'échantillon livré avec la distribution ne contient d'ailleurs que
`cost-calculated="false"` sur ses vingt tâches. Conséquence : dans un fichier enregistré par
la référence, un coût est **toujours** un coût saisi à la main ; le coût calculé est une
valeur d'affichage, recalculée à l'ouverture depuis les affectations et les taux.

## Absences et dates des tâches

`r2-absence` place une absence du 23 au 25 novembre sur la ressource affectée à une tâche qui
court du 24 au 26. Les dates des tâches sont **inchangées** après passage : dans cette
référence, une absence retire de la disponibilité de la ressource, elle ne déplace pas la
tâche. C'est une différence de nature avec un calendrier de tâche, qui déplace les dates
(voir `m16-ferie-mois1` dans [regles-calcul.md](regles-calcul.md)).

## Surcharge

`r3-surcharge` affecte la même ressource à deux tâches qui se chevauchent, à 100 % chacune.
L'application conserve les trois affectations sans rien refuser ni corriger, et ne signale
rien dans le fichier. La détection de surcharge, si elle existe, est donc une affaire
d'affichage et d'alerte, pas de données.

## Ce que la mesure ne peut pas atteindre

| Attendu de la carte A06 | Obstacle | Contournement proposé |
| --- | --- | --- |
| Table d'attendus par jour et par ressource | Les charges journalières ne sont écrites nulle part | Export de la référence par un humain au clavier, ou calcul de contrôle dans Kiara |
| Valeur du coût calculé | Absente du fichier, visible seulement en colonne | Relever la colonne « Coût » sur une capture faite à la main |
| Agrégation du coût sur un groupe | Aucune donnée écrite | Idem |
| Effet d'une absence sur la charge | Seulement à l'écran | Idem |
| Colonnes personnalisées calculées | Non mesuré | À traiter avec l'outillage d'écran |

Aucune de ces lignes n'est un constat négatif sur la référence : c'est une limite de ce que
nous pouvons prouver par fichiers. Elle doit être levée par une observation d'écran, humaine
et datée, ou par une autre voie vérifiable.

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A06-1 | Coût calculé non mesurable par fichier | Capturer la colonne de coût sur un cas jouet, à la main |
| A06-2 | Charge journalière et surcharge non mesurables par fichier | Vérifier l'affichage « Diagramme des ressources » et les alertes |
| A06-3 | `cost-calculated="true"` non conservé par la référence | Ne pas s'appuyer dessus à l'import ; stocker le mode de coût dans nos propres tables si le métier en a besoin |
| A06-4 | Unités et précision des coûts non établies | Aucune unité n'apparaît dans le fichier ; relever la devise et les décimales à l'écran |
| A06-5 | Colonnes personnalisées et expressions calculées non mesurées | Reprendre l'observation d'écran, puis un cas de fichier |

## Conséquences pour Kiara

1. Les affectations de la référence portent le **rôle au moment de l'affectation**, distinct
   du rôle actuel de la ressource. Ce champ doit être conservé à l'import sous peine de perdre
   l'historique des rôles.
2. Les identifiants de ressource et de rôle sont des entiers locaux au fichier : la
   conversion vers les identifiants de Kiara doit passer par une table de correspondance
   stable, comme pour les tâches.
3. Le coût d'un projet importé est un **coût saisi** dès que le fichier vient de la
   référence ; il ne faut pas le remplacer par un coût recalculé sans décision métier.
4. Une absence ne déplace pas les dates dans la référence. Si Kiara décide l'inverse, l'écart
   doit être explicite et documenté, sinon les deux outils produiront des plannings différents
   sur le même projet.
