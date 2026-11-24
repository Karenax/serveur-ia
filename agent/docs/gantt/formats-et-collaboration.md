# Formats d'échange et collaboration dans la référence

Carte **GAN-A07** · Mesuré le 24 novembre 2026 sur GanttProject Desktop 3.3.3330, langue
français (`fr_FR`), installation figée de `toolchain/`.

**Statut : capacités d'écriture couvertes par témoins, sens inverse incomplet.** Les cinq
types d'export sont établis par un fichier réellement produit pour quatre d'entre eux et par
la déclaration du module pour le cinquième ; l'impression, le partage WebDAV et la publication
FTP sont observés dans l'interface. En revanche **aucun import n'a pu être prouvé** : le seul
essai, sur un CSV produit par l'application elle-même, a échoué (écart A07-4). La recette de la
carte demande « un fichier témoin original par capacité prise en charge ou une raison
vérifiable » : c'est fait pour l'écriture, pas pour la lecture.

## Méthode

Trois sources, citées ensemble pour chaque affirmation :

1. **La distribution** — les points d'extension `net.sourceforge.ganttproject.exporter` et
   `net.sourceforge.ganttproject.importer` de `app/plugins/base/*/plugin.xml` listent les
   classes livrées, sans ambiguïté sur ce qui existe.
2. **L'application** — l'assistant d'exportation et l'assistant d'importation énumèrent les
   types proposés à l'utilisateur ; les pages de préférences montrent les options persistantes.
   Captures sous `toolchain/ganttproject-3.3.3330/captures/a07-*.png`, citées par empreinte.
3. **Les fichiers produits** — chaque export a été exécuté sur le projet jouet
   [m3-fs-weekend-sortie.gan](../../tests/fixtures/gantt/scheduling/m3-fs-weekend-sortie.gan)
   et l'octet écrit est conservé dans
   [exchange/](../../tests/fixtures/gantt/exchange/manifeste.md), avec ses empreintes.

Le parcours d'écran est reproductible : menu Projet › Exporter (`capture:a07-export2.png`),
choix du type, flèches haut/bas pour changer de type, `Suivant`, chemin proposé, `OK`. Un
`Ctrl-S` puis `Ctrl-Q` referme proprement. Rien n'a été retouché après export.

## Écriture

Cinq exporteurs déclarés, cinq types dans l'assistant — la déclaration et l'interface
concordent.

| Type dans l'assistant | Classe déclarée | Extension écrite | Témoin | Empreinte |
| --- | --- | --- | --- | --- |
| Fichier Microsoft Project | `biz.ganttproject.impex.msproject2.ExporterToMsProjectFile` | `.mpx` | `m3-fs-weekend-export.mpx` | `7d54490c…` |
| Rapport HTML | `org.ganttproject.impex.htmlpdf.ExporterToHTML` | `.html` + pages liées | `m3-fs-weekend-html/` | quatre fichiers |
| Rapport PDF | `org.ganttproject.impex.htmlpdf.ExporterToPDF` | `.pdf` | `m3-fs-weekend-export.pdf` | `dafa2c31…` |
| Fichier image matricielle | `net.sourceforge.ganttproject.export.ExporterToImage` | `.png` | `m3-fs-weekend-export.png` | `8e63274a…` |
| Fichier CSV | `net.sourceforge.ganttproject.export.ExporterToCSV` | `.csv` | `m3-fs-weekend-export.csv` | `7ce82601…` |

Ce qui se règle à l'étape 2 de l'assistant, relevé écran par écran :

| Type | Options observées |
| --- | --- |
| Microsoft Project | « Choisissez la langue MPX » : `français` (capture `a07-mpx-etape2.png`) |
| HTML | Thème HTML `Samara` ; plage d'export du graphe, 24/11 → 29/12/2026 (`a07-html-etape2b.png`) |
| PDF | Plage d'export du graphe ; « Afficher les notes » oui/non ; format du papier `A4` ; taille de police 12 ; orientation portrait/paysage ; table de substitution des polices (`a07-pdf-etape2.png`) |
| Image | Plage d'export du graphe, mêmes bornes par défaut (`a07-png-etape2.png`) |
| CSV | Aucune option à l'étape 2 ; les champs se règlent dans les préférences (voir plus bas) |

Tous les types partagent le même écran d'étape 2 : chemin de sortie, case « Écraser » et, pour
le CSV, le HTML et l'image, « Publier les fichiers par FTP » oui/non.

### Ce que chaque format contient réellement

**MPX** — en-tête `MPX;Microsoft Project for Windows;4.0;ANSI`, encodage **ANSI
(ISO-8859-1)**, séparateur `;`, fins de ligne CRLF, dates `jj/mm/aaaa`, décimales à virgule.
Les enregistrements sont ceux du format MPX : `10` à `12` (réglages), `20` et `25`
(calendriers), `30` (projet), `60` et `61` (définition des colonnes), `70` (tâches). **Les
noms de champs sont en français** — `Nom`, `WBS`, `Niveau hiérarchique`, `Durée`, `% Achevée`,
`Début`, `Fin`, `Prédécesseurs`, `Fixe`, `ID`, `Type de Contrainte`, `Priorité`, `ID Unique`,
`Numéro Externe` — et les valeurs aussi : `Dès Que Possible`, `Moyen`, `Non`. Une ligne de
synthèse sans nom précède les tâches (`70;;0;0;6j;…;27/11/2026;02/12/2026`).

**CSV** — encodage **UTF-8 sans BOM**, délimiteur virgule, fins de ligne CRLF, seize colonnes :
`ID, Nom, Date de début, Date de fin, Durée, Avancée, Coût, Priorité, Responsable,
Prédécesseurs, Numéro hiérarchique, Ressources, Assignments, Nouvelle tâche, Notes,
Lien internet`. La colonne `Durée` compte en **jours ouvrés** (`2` pour vendredi 27 →
lundi 30) et `Date de fin` porte le **dernier jour travaillé**, inclusif — la même convention
que la colonne affichée, établie en [regles-calcul.md](regles-calcul.md).

**HTML** — quatre pages (`-index`, `-tasks`, `-resources`, `-chart`) et deux images,
référencées entre elles par des liens relatifs. Le titre reprend le nom du projet. Le
document déclare `charset=UTF-8` et n'écrit que de l'ASCII, les accents passant en entités
(`T&acirc;ches`). La page des tâches porte quatre colonnes : `Nom`, `Date de début`,
`Date de fin`, `Ressources`.

**PDF** — PDF 1.4 de quatre pages, graphe et tableaux, thème `Sortavala` (moteur iText).

**Image** — PNG RGB 1494 × 135, la seule bande du diagramme sur la plage demandée.

### Trois chemins, une image

`m3-fs-weekend-export.png`, l'image du rapport HTML (`m3-fs-weekend-html/m3-fs-weekend.png`)
et la page extraite de l'archive d'impression (`m3-fs-weekend.gan_page0.png`) ont la **même
empreinte** `8e63274a712706abd229838b9488afc04a1227cfe2747ee4041782d96f2308d6`. L'export
d'image, l'export HTML et l'impression partagent donc un seul rendu ; seule l'enveloppe
change. Deux exports CSV successifs, par deux parcours différents, donnent aussi la même
empreinte. L'écriture est donc **déterministe** pour ces deux formats au moins.

## Impression

Projet › Imprimer (`Ctrl-P`) ouvre un aperçu : A4, paysage, intervalle « Vue actuelle »
24/11/2026 → 29/12/2026, réglage d'échelle, bouton « Exporter les pages en tant que fichier… »
et « Impr… ». L'export de pages propose **un seul format**, « Archive au format ZIP (zip) »,
et produit `m3-fs-weekend-impression.zip` : une archive contenant une image PNG nommée
`m3-fs-weekend.gan_page0.png`. Il n'y a donc pas d'export PDF direct par l'impression ; le PDF
passe par l'assistant d'exportation.

## Lecture

Cinq importeurs déclarés, cinq types dans l'assistant d'importation (une seule étape pour le
type, puis le fichier et les options) :

| Type dans l'assistant | Classe déclarée | Extensions annoncées | Preuve |
| --- | --- | --- | --- |
| Fichiers Microsoft Project | `biz.ganttproject.impex.msproject2.ImporterFromMsProjectFile` | non précisées | liste de l'assistant (`a07-import-etape1.png`) |
| fichier iCalendar | `biz.ganttproject.impex.ical.IcsFileImporter` | `.ics` | identique |
| Fichiers GanttProject | `net.sourceforge.ganttproject.importer.ImporterFromGanttFile` | `.gan`, `.xml` | identique |
| Fichiers texte | `net.sourceforge.ganttproject.importer.ImporterFromTxtFile` | `.txt` | identique |
| Fichiers de valeurs séparées par des virgules | `biz.ganttproject.impex.csv.ImporterFromCsvFile` | `.csv` | identique, plus l'essai ci-dessous |

L'étape 2 offre deux options communes : « Fusionner les ressources en double » (`par ID`) et
« Calendrier du projet » (`laisser l'existant`).

**Aucun de ces importeurs n'a produit de témoin.** Le seul essai, CSV sur CSV, a échoué :

```
Une erreur s'est produite
Failed to read input file=C:\Users\Fred\kiara-import-test.csv
Cannot invoke "net.sf.mpxj.reader.ProjectReader.read(java.io.File)"
because "this.myReader" is null
```

L'erreur a été reproduite deux fois, une fois par le sélecteur de fichier, une fois par saisie
directe du chemin (captures `a07-import-mapping.png`, `a07-import-chem3.png`). Le message
désigne le lecteur MPXJ interne, jamais construit : ce n'est pas un problème de chemin. Le
fichier d'essai était une copie octet pour octet du CSV exporté par la même version.

Dire qu'un import « marche » demanderait un témoin : rien de tel ici. **iCalendar n'est
déclaré qu'en lecture** : aucun exporteur `.ics` n'existe dans la distribution.

## Collaboration

| Capacité | Ce que montre la distribution | État |
| --- | --- | --- |
| WebDAV | Page de préférences « Serveurs WebDAV » : URL, utilisateur, mot de passe, enregistrement du mot de passe, liste de serveurs (vide par défaut), « Paramètres de verrouillage » avec délai dépassé de 1 minute et libération du verrou à la fermeture du projet (`a07-prefs-webdav2.png`) ; classes `net.sourceforge.ganttproject.document.webdav` | **livré, non configuré** ; aucun serveur essayé |
| Publication FTP | Page « Paramètres du serveur FTP » et case « Publier les fichiers par FTP » à l'étape 2 des exports | livré, non configuré |
| GanttProject Cloud | Bandeau d'état `Cloud : Déconnecté`, option `-Dgpcloud=prod` dans `app/ganttproject.l4j.ini`, aucune entrée de menu | présent, **sans compte** : parcours non qualifiable |
| Dossier partagé | Aucune notion dans l'application : un `.gan` sur un partage réseau se comporte comme un fichier local, sans verrou | hors application |
| Insertion d'un projet dans un autre | Le menu Projet ne contient que Nouveau, Ouvrir, Enregistrer, Enregistrer sous, Paramètres du projet, Importer, Exporter, Imprimer, Quitter | **absent** (`a07-menu-projet.png`) |
| Export automatisé | `app/ganttproject.bat` transmet au plus six arguments positionnels à `com.bardsoftware.eclipsito.Launch` ; aucun mode sans interface, aucune option d'export | **absent** |

Le seul accès programmatique est donc le **fichier `.gan` lui-même**, document XML décrit par
[reference.md](reference.md) et mesuré par les corpus A04 à A06. Toute chaîne d'échange
automatisée avec Kiara passe par lui, pas par les formats d'export.

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A07-1 | Le MPX exporté est **localisé en français** : noms de champs et valeurs traduits, alors que le format est un format Microsoft Project attendu en anglais | Kiara n'écrit que l'anglais si un jour elle produit du MPX ; ne jamais importer un MPX français en supposant les en-têtes anglais |
| A07-2 | Les identifiants de tâche ne se correspondent pas d'un format à l'autre : le CSV numérote à partir de `0` (`t0 = 0`), le MPX à partir de `1` (`t0 = 1`) et réordonne même `ID Unique` (`t1` reçoit 1, `t0` reçoit 2) | Ne jamais déduire une correspondance d'identifiants entre deux exports ; refaire la table de correspondance à chaque lecture |
| A07-3 | La date de fin exportée est **inclusive** (dernier jour travaillé), jamais la fin exclusive du calcul | Convertir explicitement à chaque frontière ; c'est la source d'erreur la plus probable d'un import CSV |
| A07-4 | Le **réimport du CSV exporté par la même version échoue** (`this.myReader` nul), reproduit deux fois | Ne pas fonder d'aller-retour sur le CSV ; à revérifier sur une autre version avant d'annoncer un support CSV |
| A07-5 | Trois thèmes HTML et un thème PDF sont déclarés, mais l'assistant n'en propose qu'un par catégorie dans les cas observés | Ne pas promettre le choix du thème dans un futur écran Kiara |
| A07-6 | Ni export automatisé, ni insertion de projet, ni export iCalendar ; MSPDI (XML Microsoft Project) non établi | L'échange automatisé avec Kiara passe par `.gan` ; tout autre canal reste manuel et documenté |
| A07-7 | PDF et HTML produits une seule fois : reproductibilité non établie, contrairement au CSV et au PNG | Refaire deux exports avant de s'appuyer sur une empreinte de PDF ou de HTML |

L'écart **A03-1** de [parite.md](parite.md) est corrigé par cette mesure : la matrice disait
« aucun module WebDAV livré ». C'est faux — WebDAV est livré et configurable, simplement non
configuré sur ce poste.

## Ce qui reste à qualifier

1. **Le sens lecture, entièrement.** Aucun import n'a de témoin : ni `.gan` (les corpus
   prouvent le chargement, pas une fusion), ni MPX, ni iCalendar, ni texte.
2. **Les parcours Cloud.** Sans compte, le bandeau reste « Déconnecté » : ni la création, ni
   le partage, ni la reprise ne sont observables.
3. **WebDAV réel.** Une page de réglages ne prouve pas un aller-retour : il faudrait un
   serveur WebDAV local et un projet écrit puis relu avec verrou.
4. **Le texte (`.txt`).** Le format attendu par `ImporterFromTxtFile` n'est décrit nulle part
   dans la distribution.

## Conséquences pour Kiara

1. **Un seul format d'aller-retour fiable aujourd'hui : le `.gan`.** C'est ce que le plan
   suppose déjà ; cette carte le confirme et retire l'illusion d'un échange CSV.
2. **Les exports sont des rapports, pas des canaux.** MPX, CSV, HTML, PDF et PNG servent à
   donner à voir ; aucun n'est relu par la référence elle-même dans nos essais.
3. **La fin inclusive est le piège transversal.** Elle apparaît à l'écran, dans le CSV et dans
   le MPX. Le contrat de Kiara doit nommer la convention retenue, et convertir à chaque
   frontière (GAN-B02, C04).
4. **Rien à promettre sur le partage.** WebDAV existe chez la référence et pas chez nous ;
   Kiara reste sur son parcours fichier et son partage applicatif (GAN-G11).
