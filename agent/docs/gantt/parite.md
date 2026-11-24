# Matrice de parité GanttProject → Kiara

Carte **GAN-A03** · Rédigé le 24 novembre 2026.

**Statut : structure ouverte, aucune ligne validée.** Les prérequis d'une matrice
comparable sont l'inventaire des menus (GAN-A01, non fait) et le corpus natif (GAN-A04, non
fait). Les lignes ci-dessous sont donc des **emplacements nommés** : elles fixent la
famille, le propriétaire et la preuve attendue. Trois statuts seulement sont autorisés :

| Statut | Sens |
| --- | --- |
| `déclaré` | Le module existe dans la distribution, prouvé par `plugin.xml` ou l'arborescence. Ne dit rien du comportement. |
| `à observer` | Aucune preuve encore. C'est l'état de la quasi-totalité des lignes. |
| `écart ouvert` | Une limite connue et documentée, avec un traitement nommé. |

Une ligne ne peut passer à `vérifié` que par la recette de sa carte. **Un écart ne compte
jamais comme une réussite**, et aucun niveau global de couverture n'est annoncé tant que
les cartes A04 à A07 ne sont pas acceptées.

Depuis le 24 novembre 2026, l'inventaire de la référence existe ([reference.md](reference.md)) :
version vérifiée, huit modules, six menus avec raccourcis, deux profils `.gan`. Les lignes
qui portaient sur la **présence** d'une commande peuvent donc citer cet inventaire ; celles
qui portent sur son **comportement** restent entièrement à observer.

La colonne « état Kiara » décrit ce qui existe aujourd'hui dans le dépôt, pas ce que le
plan prévoit.

## Vie d'un document

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Nouveau projet vide | menu Projet › Nouveau, `Ctrl-N` | menu et projet vide observés | D09 | absent | déclaré |
| Ouvrir un `.gan` | `plugins/base/ganttproject` déclare `importer` | plugin.xml | D02–D09 | lecture partielle des dates ([ganttProject.ts](../../web/src/lib/ganttProject.ts)) | déclaré |
| Enregistrer sous / réouvrir | menu Projet › Enregistrer sous, `Ctrl-Maj-S` | boîte « Mes projets » observée | D12 | absent | déclaré |
| Insertion et fusion de projets | `importer` | plugin.xml | D10 | aperçu de jalons seulement ([project_planning.py](../../backend/app/services/project_planning.py)) | à observer |
| Récupération après incident | — | aucune | F10 | journal et versions de référence existants | à observer |

## Tâches, jalons, calendriers

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Tâche, groupe, jalon | `duration`, hiérarchie, `meeting` | échantillon amont | D04 | `Task` + `TaskPlan` | déclaré |
| Quatre types de lien | `<depend type difference hardness/>` | échantillon amont | C04, D06 | absent | à observer |
| Contraintes de date | `thirdDate`, `thirdDate-constraint` | échantillon amont | C05 | absent | à observer |
| Semaine type et exceptions | `<default-week>`, `<calendars > date>` | échantillon amont | C01, D05 | import de dates seulement | à observer |
| 70 calendriers territoriaux | `app.localization` | inventaire | D01, D05 | aucun | déclaré |
| Ordonnancement et propagation | module principal | aucune | C07 | absent | à observer |
| Chemin critique et marges | module principal | aucune | C08, F08 | absent | à observer |

## Ressources, coûts, colonnes

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Ressources, rôles, taux | `<resource>`, `<role>`, `<rate>` | échantillon amont | D07, F01 | absent | à observer |
| Absences et disponibilités | `<vacation>`, `<vacations>` | échantillon amont | C09, F01 | absent | à observer |
| Charge et surcharge | module principal | aucune | C09, F03 | absent | à observer |
| Coûts saisis et calculés | `cost-manual-value`, `cost-calculated` | échantillon amont | C10, F04 | absent | à observer |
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

## Ce que la matrice ne doit pas laisser croire

- La présence d'un module (`déclaré`) ne prouve pas un comportement : les formats
  Microsoft Project, HTML et PDF restent à qualifier par fichier témoin (GAN-A07).
- Les colonnes « état Kiara » antérieures au lot C décrivent des identités et un journal,
  pas un moteur : aucune date n'est calculée aujourd'hui.
