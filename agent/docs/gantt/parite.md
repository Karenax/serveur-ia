# Matrice de parité GanttProject → Kiara

Carte **GAN-A03** · Rédigé le 24 novembre 2026.

**Statut : structure ouverte, aucune ligne validée.** Les prérequis d'une matrice
comparable sont l'inventaire des menus (GAN-A01) et le corpus natif (GAN-A04). Le premier est
fait ; le second reste embryonnaire. Les lignes ci-dessous sont donc des **emplacements
nommés** : elles fixent la famille, le propriétaire et la preuve attendue. Quatre statuts
seulement sont autorisés :

| Statut | Sens |
| --- | --- |
| `déclaré` | Le module existe dans la distribution, prouvé par `plugin.xml` ou l'arborescence. Ne dit rien du comportement. |
| `à observer` | Aucune preuve encore. |
| `mesuré` | Une règle de comportement est établie par mesure sur la distribution, fichier en entrée et en sortie à l'appui. Ne vaut pas validation par la carte destinataire. |
| `écart ouvert` | Une limite connue et documentée, avec un traitement nommé. |

Une ligne ne peut passer à `vérifié` que par la recette de sa carte. **Un écart ne compte
jamais comme une réussite**, et aucun niveau global de couverture n'est annoncé tant que
les cartes A04 à A07 ne sont pas acceptées. Un statut `mesuré` dit seulement comment la
référence se comporte, pas si Kiara sait le faire.

Depuis le 24 novembre 2026, l'inventaire de la référence existe ([reference.md](reference.md))
et trente-huit cas sont mesurés, en planification ([regles-calcul.md](regles-calcul.md)) et
en ressources ([regles-ressources.md](regles-ressources.md)). Les lignes qui portaient sur la
**présence** d'une commande citent l'inventaire ; celles qui portent sur un **comportement**
citent désormais un cas mesuré quand il existe.

La colonne « état Kiara » décrit ce qui existe aujourd'hui dans le dépôt, pas ce que le
plan prévoit.

## Vie d'un document

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Nouveau projet vide | menu Projet › Nouveau, `Ctrl-N` | menu et projet vide observés | D09 | absent | déclaré |
| Ouvrir un `.gan` | `plugins/base/ganttproject` déclare `importer` | trente-huit fichiers d'entrée ouverts et réécrits sans erreur ([scheduling](../../tests/fixtures/gantt/scheduling/manifeste.md), [resources](../../tests/fixtures/gantt/resources/manifeste.md)) | D02–D09 | lecture partielle des dates ([ganttProject.ts](../../web/src/lib/ganttProject.ts)) | mesuré |
| Enregistrer sous / réouvrir | menu Projet › Enregistrer sous, `Ctrl-Maj-S` | boîte « Mes projets » observée | D12 | absent | déclaré |
| Insertion et fusion de projets | `importer` | plugin.xml | D10 | aperçu de jalons seulement ([project_planning.py](../../backend/app/services/project_planning.py)) | à observer |
| Récupération après incident | — | aucune | F10 | journal et versions de référence existants | à observer |

## Tâches, jalons, calendriers

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Tâche, groupe, jalon | `duration`, hiérarchie, `meeting` | groupes et jalons mesurés (`m20`, `m6`, `m9`) : un jalon vaut `meeting="true"` et `duration="0"` | D04 | `Task` + `TaskPlan` | mesuré |
| Quatre types de lien | `<depend type difference hardness/>` | quatre types, décalages positif et négatif, sens du lien et effet des contraintes souples mesurés (`m19`, `m2`, `m8`, `m18`, `m5`, `m10`, `m7`) | C04, D06 | absent | mesuré |
| Contraintes de date | `thirdDate`, `thirdDate-constraint` | seul le code `1` déplace la tâche, et il l'emporte sur un lien fort (`m24` à `m34`) ; libellés d'interface non relevés | C05 | absent | mesuré |
| Semaine type et exceptions | `<default-week>`, `<calendars > date>` | samedi travaillé et jour férié mesurés (`m22`, `m16`, `m17`) ; férié lu uniquement sous `<calendars>`, mois en base un | C01, D05 | import de dates seulement | mesuré |
| 70 calendriers territoriaux | `app.localization` | inventaire | D01, D05 | aucun | déclaré |
| Ordonnancement et propagation | module principal | égalité imposée plutôt que plancher, propagation en chaîne et par groupe, ordre du fichier sans effet (`m4`, `m13`, `m20`, `m23`) | C07 | absent | mesuré |
| Chemin critique et marges | module principal | aucune | C08, F08 | absent | à observer |

## Ressources, coûts, colonnes

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Ressources, rôles, taux | `<resource>`, `<role>`, `<rate>` | aller-retour sans perte de `name`, `function`, `contacts`, `phone` et `rate` (`r1`) | D07, F01 | absent | mesuré |
| Absences et disponibilités | `<vacation>`, `<vacations>` | absence conservée et sans effet sur les dates des tâches (`r2`) | C09, F01 | absent | mesuré |
| Charge et surcharge | module principal | affectations multiples conservées sans correction ; aucune charge calculée écrite (`r3`) | C09, F03 | absent | à observer |
| Coûts saisis et calculés | `cost-manual-value`, `cost-calculated` | coût saisi conservé, `cost-calculated="true"` perdu à l'enregistrement (`r4`, `r5`, `r1`) | C10, F04 | absent | mesuré |
| Colonnes personnalisées | `<taskproperties>`, `type="custom"` | échantillon amont | F05, D03 | absent | à observer |
| Colonnes calculées | `simple-select`, expressions | échantillon amont | F06 | absent | écart ouvert A03-2 |
| Diagramme PERT | `org.ganttproject.chart.pert` | plugin.xml | F08 | absent | déclaré |

## Versions de référence et historique

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Baselines | à observer | aucune | D08, F07 | `PlanningBaseline` avec empreinte SHA-256 | à observer |
| Comparaison de deux révisions | aucune preuve | aucune | F07 | `compare_baseline` | à observer |
| Journal des changements | — | — | F10 | `PlanningChange` immuable | non applicable à la référence |

## Formats externes, rapports, impression

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Microsoft Project | `impex.msproject2` : `importer` + `exporter` | plugin.xml | G03 | absent | déclaré ; formats à qualifier |
| iCalendar | `impex.ical` : `importer` seul | plugin.xml | G04 | absent | déclaré ; aucun exporteur déclaré |
| HTML | `impex.htmlpdf` : `exporter` | plugin.xml | G07 | absent | déclaré |
| PDF | `impex.htmlpdf` : `exporter` | plugin.xml | G08 | absent | déclaré |
| Images et impression | non qualifié | aucune | G06 | absent | à observer |
| CSV et tableur | non qualifié | aucune | G01, G02 | absent | à observer |
| Export automatisé | non qualifié | aucune | G09 | absent | à observer |

## Partage et collaboration

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Dossier local, partage réseau | hors application | aucune | G10 | à couvrir par le client Tauri | à observer |
| WebDAV | aucun module livré | inventaire | G11 | absent | écart ouvert A03-1 |
| GanttProject Cloud | client `gpcloud` déclaré dans `ganttproject.l4j.ini` | inventaire | G11 | hors périmètre | écart ouvert A03-1 |
| Édition hors ligne | — | — | G13 | relais local existant | à observer |

## Assistant

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Explication d'une date | sans équivalent | — | H02, H03 | journal et moteur existants | à observer |
| Simulation de scénario | sans équivalent | — | H03 | absent | à observer |
| Proposition applicable | sans équivalent | — | H04, H05 | approbation et journal existants | à observer |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A03-1 | Pas d'interopérabilité directe avec WebDAV ni GanttProject Cloud : aucun module livré | Retenu comme parcours fichier et partage Kiara (GAN-G11) ; interopérabilité directe non revendiquée |
| A03-2 | Les colonnes calculées de la référence utilisent une grammaire propre | Grammaire Kiara restreinte et documentée (GAN-F06) ; expression inconnue signalée, jamais exécutée |
| A03-3 | Aucune ligne `vérifié` : la matrice est un cadre, pas un résultat | À remplir par A04–A07 puis D13, G12, H09 |
| A03-4 | `cost-calculated="true"` n'est pas conservé par la référence | Ne pas fonder le mode de coût sur ce drapeau (GAN-C10, F04) ; le stocker dans nos propres tables si le métier en a besoin |
| A03-5 | Les valeurs calculées de la référence (coût, charge, surcharge) ne sont écrites dans aucun fichier | Les relever à l'écran dans une observation datée, ou les recalculer dans Kiara et comparer |

## Ce que la matrice ne doit pas laisser croire

- La présence d'un module (`déclaré`) ne prouve pas un comportement : les formats
  Microsoft Project, HTML et PDF restent à qualifier par fichier témoin (GAN-A07).
- `mesuré` décrit la référence, pas Kiara : ces lignes disent comment GanttProject se
  comporte, et plusieurs de nos constats sont des écarts à l'import (sens du lien, égalité
  imposée, coût calculé non conservé).
- Les colonnes « état Kiara » antérieures au lot C décrivent des identités et un journal,
  pas un moteur : aucune date n'est calculée aujourd'hui.
