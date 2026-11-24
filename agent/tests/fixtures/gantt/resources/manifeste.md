# Manifeste des cas de ressources

Carte **GAN-A06** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330.

Comme pour les cas de planification, chaque cas existe en `-entree.gan` (présenté à
l'application) et `-sortie.gan` (réécrit par l'application après chargement et enregistrement).
Le squelette vient de l'application ; ressources, rôles, affectations, absences et drapeaux de
coût ont été posés à la main dans les entrées. Données fictives : deux personnes inventées,
« Camille Roy » et « Dominique Petit ».

Empreintes : [empreintes.txt](empreintes.txt). Analyse :
[regles-ressources.md](../../../../docs/gantt/regles-ressources.md). Reproduction :
`gen-mesures5.sh` puis `run-mesures.sh`, hors dépôt.

## Cas

| Cas | Situation | Ce que la sortie établit |
| --- | --- | --- |
| `r1-ressources` | Deux ressources, deux rôles, deux affectations sur la même tâche, coût marqué calculé | Ressources, rôles, taux, affectations conservés ; attributs de coût perdus |
| `r2-absence` | Même projet, absence du 23 au 25 novembre sur la ressource affectée | Absence conservée ; dates des tâches inchangées |
| `r3-surcharge` | La même ressource affectée à deux tâches qui se chevauchent, 100 % chacune | Les trois affectations conservées, aucune correction ni alerte dans le fichier |
| `r4-cout-manuel` | Coût saisi à 1234, calcul désactivé | Coût manuel conservé à l'identique |
| `r5-cout-calcule-sans-affectation` | Coût marqué calculé, aucune affectation | Attributs de coût perdus : la perte vient du drapeau, pas des affectations |

## Observations

| Observation | Détail |
| --- | --- |
| Rôle de la ressource | `function` porte un identifiant entier de rôle, local au fichier |
| Rôle de l'affectation | Dupliqué sur l'allocation : le rôle au moment de l'affectation diffère du rôle actuel de la ressource |
| Charge | `load` en pourcentage décimal, un chiffre après la virgule dans nos cas |
| Responsable | `responsible` booléen, un seul responsable désigné par tâche dans nos cas |
| Absence | Bornes `start` et `end`, ressource désignée par `resourceid` |
| Coût | Seul le coût saisi survit à l'enregistrement |

## Limites

Les valeurs calculées — coût calculé, charge journalière, surcharge — ne sont écrites nulle
part : elles ne peuvent pas être mesurées par fichier. Voir les écarts A06-1 à A06-5 de
[regles-ressources.md](../../../../docs/gantt/regles-ressources.md).
