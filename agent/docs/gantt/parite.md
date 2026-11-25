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

Les **formats d'échange** ont leur propre mesure, avec onze témoins de fichiers réellement
produits et leurs empreintes ([formats-et-collaboration.md](formats-et-collaboration.md),
[exchange/](../../tests/fixtures/gantt/exchange/manifeste.md)). Cette mesure couvre l'écriture
et l'interface ; **la lecture reste sans témoin**, et deux lignes ci-dessous en portent la
trace.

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
| Microsoft Project | `impex.msproject2` : `importer` + `exporter` | MPX **écrit et conservé** : en-tête ANSI, séparateur `;`, champs et valeurs **en français**, IDs à partir de 1, ligne de synthèse ; import sans témoin (écart A07-4) | G03 | absent | mesuré en écriture, écart ouvert A07-1 |
| iCalendar | `impex.ical` : `importer` seul | aucun exporteur `.ics` dans la distribution ; import déclaré, non essayé | G04 | `exchange/ical.py` | déclaré ; aucun exporteur déclaré |
| HTML | `impex.htmlpdf` : `exporter` | quatre pages plus deux images liées en relatif, `charset=UTF-8` déclaré, contenu ASCII ; thème `Samara` | G07 | `reports/html.py`, autonome et reproductible | mesuré, écart ouvert A07-7 |
| PDF | `impex.htmlpdf` : `exporter` | PDF 1.4 de quatre pages, thème `Sortavala`, options A4, portrait, notes, police 12 | G08 | `reports/pdf.py`, texte extractible et reproductible | mesuré, écart ouvert A07-7 |
| Images et impression | `ExporterToImage` ; Projet › Imprimer (`Ctrl-P`) | PNG 1494 × 135 ; impression exportée en **archive ZIP d'une page PNG**, identique à l'image de l'export HTML | G06 | `reports/images.py`, PNG et JPEG paginés | mesuré |
| CSV et tableur | `ExporterToCSV` + préférences « Export en texte CSV » | seize colonnes, UTF-8 sans BOM, durée en jours ouvrés, fin **inclusive**, IDs à partir de 0 ; deux exports identiques ; **réimport du même CSV en échec** | G01, G02 | `exchange/csv.py`, `exchange/spreadsheet.py` | mesuré en écriture, écart ouvert A07-4 |
| Export automatisé | `app/ganttproject.bat` | aucun mode sans interface : six arguments positionnels seulement, aucune option d'export | G09 | `reports/jobs.py` et `maintenance/export_gantt.py`, une ligne JSON par travail | écart ouvert A07-6 |

## Partage et collaboration

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Dossier local, partage réseau | hors application | aucune notion dans l'application : un `.gan` sur partage réseau se comporte comme un fichier local, sans verrou | G10 | à couvrir par le client Tauri | à observer |
| WebDAV | classes `document.webdav` ; préférences « Serveurs WebDAV » | page de réglages observée : URL, utilisateur, mot de passe, verrou de 1 minute, libération à la fermeture ; **aucun serveur configuré, aucun aller-retour essayé** | G11 | `exchange/remote_files.py` | déclaré ; réglages mesurés, écart A03-1 corrigé |
| GanttProject Cloud | client `gpcloud` déclaré dans `ganttproject.l4j.ini` | bandeau `Cloud : Déconnecté`, option `-Dgpcloud=prod`, aucune entrée de menu ; sans compte, parcours non qualifiable | G11 | hors périmètre | écart ouvert A07-6 |
| Publication FTP | préférences « Paramètres du serveur FTP » ; case « Publier les fichiers par FTP » à l'étape 2 des exports | deux pages de réglages observées, aucun serveur essayé | G11 | absent | déclaré |
| Insertion d'un projet dans un autre | menu Projet | menu relevé : Nouveau, Ouvrir, Enregistrer, Enregistrer sous, Paramètres, Importer, Exporter, Imprimer, Quitter — **aucune insertion** | G10 | absent | écart ouvert A07-6 |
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
| A03-1 | **Corrigé le 24 novembre 2026** : l'écart affirmait « aucun module livré » pour WebDAV. WebDAV est livré et configurable (URL, identifiants, verrou), et le Cloud déclaré. Ce qui manque est un serveur configuré, pas un module | Retenu comme parcours fichier et partage Kiara (GAN-G11) ; l'interopérabilité WebDAV reste non revendiquée faute d'aller-retour prouvé |
| A03-2 | Les colonnes calculées de la référence utilisent une grammaire propre | Grammaire Kiara restreinte et documentée (GAN-F06) ; expression inconnue signalée, jamais exécutée |
| A03-3 | Aucune ligne `vérifié` : la matrice est un cadre, pas un résultat | À remplir par A04–A08 puis D13, G12, H09 ; le juge est désormais [recette-reference.md](recette-reference.md) |
| A03-4 | `cost-calculated="true"` n'est pas conservé par la référence | Ne pas fonder le mode de coût sur ce drapeau (GAN-C10, F04) ; le stocker dans nos propres tables si le métier en a besoin |
| A03-5 | Les valeurs calculées de la référence (coût, charge, surcharge) ne sont écrites dans aucun fichier | Les relever à l'écran dans une observation datée, ou les recalculer dans Kiara et comparer |
| A03-6 | **Aucun importeur n'a de témoin** : le seul essai, CSV sur CSV, échoue avec `this.myReader` nul (voir A07-4). Six lignes de cette matrice décrivent donc un sens lecture non prouvé | Ne pas fonder d'aller-retour sur MPX, CSV, iCalendar ni texte ; tout échange automatisé passe par le `.gan` |

## Ce que la matrice ne doit pas laisser croire

- La présence d'un module (`déclaré`) ne prouve pas un comportement : les formats
  d'échange étaient « déclarés » jusqu'à la mesure A07, qui les a établis **en écriture
  seulement**. Lire un fichier produit par la référence reste non prouvé.
- `mesuré` décrit la référence, pas Kiara : ces lignes disent comment GanttProject se
  comporte, et plusieurs de nos constats sont des écarts à l'import (sens du lien, égalité
  imposée, coût calculé non conservé).
- Les colonnes « état Kiara » antérieures au lot C décrivent des identités et un journal,
  pas un moteur : aucune date n'est calculée aujourd'hui.
