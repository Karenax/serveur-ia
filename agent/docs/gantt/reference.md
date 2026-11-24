# Distribution de référence GanttProject

Carte **GAN-A01** · Rédigé le 24 novembre 2026, après une session d'observation réelle.

**Statut : atteint sur le fond, relecture à faire.** La distribution est figée, installée,
lancée, et les menus ont été relevés sur l'application en fonctionnement le 24 novembre 2026.
Il manque la relecture par une seconde personne exigée par la recette.

## Artefact figé

| Élément | Valeur |
| --- | --- |
| Distribution | GanttProject Desktop 3.3.3330, archive multiplateforme |
| Fichier | `ganttproject-3.3.3330.zip` |
| Taille | 54 858 538 octets |
| SHA-256 | `331c71cfd14c2638dc3c44b51f6eeac665748c4674d79a06316a1fc70dc4e9d7` |
| Source | `https://github.com/bardsoftware/ganttproject/releases/download/ganttproject-3.3.3330/ganttproject-3.3.3330.zip` |
| Version déclarée | `plugins/base/VERSION` = `3.3.3330`, confirmée par la boîte « À propos » |
| Contenu | 575 fichiers, 66 458 249 octets décompressés |
| Licence livrée | GPLv3, `Copyright (C) 2003-2022, GanttProject Team` |

Relevé complet, reproductible par une seconde personne :
[inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt).

L'archive et les captures sont conservées hors du dépôt dans
`toolchain/ganttproject-3.3.3330/`, déjà exclu par `.gitignore` (`/toolchain/`, `*.zip`).
Aucun octet de la distribution n'entre dans le dépôt : voir [provenance.md](provenance.md).

### Environnement d'exécution

| Élément | Valeur |
| --- | --- |
| JRE | Liberica Full JDK 21.0.5, JavaFX inclus, 306 917 399 octets, SHA-256 `b4d7a719b28efbc0d47d9ae2e3bd075ecf77bbbd15c7d5bf817231d7fad95e11` |
| Décompressé dans | `toolchain/java/jdk-21.0.5-full/` |
| Lancement | `eclipsito.jar` avec `--app net.sourceforge.ganttproject.GanttProject` |
| Session observée | 24 novembre 2026, Windows, écran 1920×1080, interface française |

L'archive multiplateforme n'embarque pas de JRE et le poste n'avait pas de Java : sans
installation, l'application ne démarre pas. Un JRE standard ne suffit pas non plus, il faut
JavaFX. Procédure complète et pièges : [outils-observation.md](outils-observation.md).

## Inventaire de l'interface

### Fenêtre principale

| Zone | Contenu observé |
| --- | --- |
| Barre de titre | `GanttProject`, puis `GanttProject [nom du fichier]` avec `*` si non enregistré |
| Barre de menus | Projet, Éditer, Affichage, Tâches, Ressources, Aide |
| Barre d'outils | Nouveau, Ouvrir, Enregistrer, Annuler, Rétablir, Nouvelle ressource, Supprimer, Informations, Couper, Copier, Coller, puis un champ de recherche |
| Onglets | « Diagramme de Gantt », « Diagramme des Ressources » |
| En-tête de diagramme | « Début du projet » (liste), « Reculer », « Avancer », « Afficher le chemin critique », « Etats de référence du projet… », zoom avant et arrière |
| Tableau | colonnes Nom, Date de début, Date de fin |
| Échelle de temps | mois puis jours, semaine civile numérotée |
| Barre d'état | « Cloud : Déconnecté », RSS, Alertes, Erreurs |

### Menus et raccourcis

Relevés à l'écran, interface française, sur un projet neuf. L'état grisé est indiqué.

| Menu | Éléments |
| --- | --- |
| Projet | Nouveau `Ctrl-N` · Ouvrir `Ctrl-O` · Enregistrer `Ctrl-S` (grisé) · Enregistrer sous `Ctrl-Maj-S` · — · Paramètres du projet · — · Importer… · Exporter… · Imprimer `Ctrl-P` · — · Quitter `Ctrl-Q` |
| Éditer | Annuler `Ctrl-Z` (grisé) · Rétablir `Ctrl-Y` (grisé) · — · Rafraîchir `F5` · Rechercher… `Ctrl-F` · — · Couper `Ctrl-X` · Copier `Ctrl-C` · Coller `Ctrl-V` · — · Préférences… `Ctrl-G` |
| Affichage | Diagramme de PERT — **seul élément observé** |
| Tâches | Nouvelle tâche `Ctrl-T` · Propriétés tâche `Alt-Entrée` (grisé sans sélection) · Supprimer tâche `Suppr.` (grisé sans sélection) |
| Ressources | Nouveau Personnel… `Ctrl-H` · Propriétés du Personnel… `Alt-Entrée` (grisé) · — · Envoyer un courriel · — · Ajouter depuis le Cloud de GanttProject |
| Aide | À propos… · Voir le log… · Restaurer le dernier projet… |

Les sous-menus de « Importer… », « Exporter… », « Paramètres du projet », « Préférences… »
et « Etats de référence du projet… » n'ont pas été ouverts : ce sont les prochaines cibles
pour GAN-A07 et GAN-F09.

### Boîte « À propos »

Affiche « GanttProject 3.3.3330 », le texte GPLv3 et
`Copyright (C) 2003-2026 Contributeurs à GanttProject, BarD Software s.r.o.`

Écart avec le fichier `LICENSE` livré, qui porte `Copyright (C) 2003-2022, GanttProject
Team`. Les deux mentions coexistent dans la même distribution : voir [provenance.md](provenance.md).

### Boîte « Propriétés de tâche »

Quatre onglets : **Général**, **Prédécesseurs**, **Ressources**, **Colonnes personnalisées**.
L'onglet Général porte : Nom · case Jalon · Options de planification · Date de début ·
Date de fin · Durée · « Date de début au plus tôt » avec « Copier la date de début » ·
Priorité (défaut « Normale ») · Avancement · case « Afficher dans la planification » ·
Graphisme · Couleurs · Lien Internet · Notes.

C'est la source des champs attendus par GAN-E07 et GAN-F09. Les trois autres onglets restent
à inventorier.

## Comportements observés

| Observation | Détail |
| --- | --- |
| Projet neuf | Aucune tâche, aucun jalon, table vide ; « Enregistrer » grisé tant que rien n'est modifié |
| Nom de projet par défaut | `Untitled Gantt Project`, **non traduit** en interface française |
| Nouvelle tâche | `Ctrl-T` crée `tâche_0` au jour courant, durée 1, avancement 0, repliée ouverte |
| Édition en ligne | Le nom se modifie directement dans la cellule, `Échap` annule |
| Enregistrement | Passe par une boîte « Mes projets » : « Nouveau stockage », « Cet ordinateur », « Documents récents », « GanttProject Cloud » |
| Répertoire proposé | `Documents\GanttProject`, fichier `Projet sans titre 1.gan`, indice « Utilisez un Double-clic ou Ctrl+Entrée pour enregistrer » |
| Cloud | Visible dans trois endroits : entrée de menu Ressources, stockage d'enregistrement, indicateur permanent « Cloud : Déconnecté » |

## Modules livrés

Huit modules sont déclarés sous `plugins/base/`. Les points d'extension relevés indiquent
les capacités réellement présentes : ils fondent les lignes de la [matrice de parité](parite.md)
et bornent les cartes du lot G.

| Module | Version | Rôle déclaré | Points d'extension |
| --- | --- | --- | --- |
| `ganttproject` | 2.0.0 | Application principale | application, `chart`, `importer`, `exporter`, `search`, `OptionPageProvider` |
| `biz.ganttproject.core` | 2.5.0 | Cœur métier | — |
| `biz.ganttproject.app.libs` | 3.0 | Dépendances embarquées | — |
| `biz.ganttproject.app.localization` | 3.0.0 | Traductions et calendriers | `calendar`, `l10n` |
| `biz.ganttproject.impex.msproject2` | 2.0.0 | Import/export Microsoft Project | `importer`, `exporter` |
| `biz.ganttproject.impex.ical` | 2.8.4 | Import/export iCalendar | `importer` |
| `org.ganttproject.impex.htmlpdf` | 2.0.0 | Export HTML et PDF | `exporter`, feuilles de style HTML et PDF, répertoire de polices |
| `org.ganttproject.chart.pert` | 1.0.0 | Diagramme PERT | `chart` |

Conséquences pour le plan :

- L'import iCalendar est livré en **import seul** (aucun `exporter` déclaré) : GAN-G04 ne
  doit pas promettre d'export `.ics`.
- L'import/export Microsoft Project existe (GAN-G03) mais ne dit pas quels formats :
  MSPDI, MPX ou MPP restent à qualifier par un fichier témoin (GAN-A07).
- Les exports HTML et PDF sont deux sorties d'un même module (GAN-G07, GAN-G08).
- Aucun module WebDAV ni connecteur de fichiers distant n'est livré : les parcours de
  GAN-G11 relèvent de la collaboration Kiara et d'un échange fichier, le client Cloud
  observé étant un service propre à l'éditeur amont.

### Ressources embarquées

| Ressource | Nombre |
| --- | --- |
| Calendriers `.calendar` (dont `i18n_fr`, `i18n_fr_la_reunion`, `i18n_fr_martinique`, `i18n_fr_polynesie_francaise`, `i18n_fr_nouvelle_caledonie`) | 70 |
| Traductions `.properties` | 46 |
| Feuilles XSLT et XSL-FO | 27 |
| Polices embarquées | 2 |

Les calendriers par territoire confirment que les jours fériés et la semaine type varient
par locale : GAN-C01 et GAN-D05 ne peuvent pas traiter le calendrier comme une constante.

### Options d'exécution déclarées

`ganttproject.l4j.ini` fixe `-Xmx2048m`, active JavaFX et définit `-Dgpcloud=prod`.

## Fichiers `.gan` observés

Deux profils sont disponibles, ce qui isole l'écart de version demandé par la recette.

| Source | Version écrite | Contenu |
| --- | --- | --- |
| `HouseBuildingSample.gan`, livré dans l'archive | `3.3.3309` | 20 tâches, 17 dépendances, 7 ressources, 6 rôles, calendrier, colonnes personnalisées, coûts |
| `essai-1-une-tache.gan`, écrit le 24 novembre 2026 | `3.3.3330` | 1 tâche, aucune dépendance |

Structure observée, utile aux cartes D03 à D08 :

| Observation | Détail |
| --- | --- |
| Racine | `<project name company webLink view-date view-index gantt-divider-location resource-divider-location version locale>` |
| Encodage et fins de ligne | UTF-8, CRLF |
| Jalons | Tâches `meeting="true"` avec `duration="0"` dans l'échantillon livré |
| Contraintes de date | attributs `thirdDate` et `thirdDate-constraint` |
| Dépendances | `<depend id type difference hardness/>`, `type="2"` et `hardness="Strong"` observés |
| Calendrier | `<calendars><day-types><default-week …/>` puis `<date year month date type="HOLIDAY"/>` |
| Personnalisation | `<taskproperties>` avec propriétés par défaut et `type="custom"` |
| Attributs facultatifs | `color`, `cost-manual-value`, `cost-calculated` présents dans l'échantillon, absents d'un projet neuf |

Le corpus reproductible et son manifeste sont dans
[`agent/tests/fixtures/gantt/native/`](../../tests/fixtures/gantt/native/manifeste.md).

## Ce qui reste à observer

| Sujet | Carte | Pourquoi ce n'est pas fait |
| --- | --- | --- |
| Comportement des quatre types de lien, décalages, contraintes | A05 | Demande des séquences scriptées et une vérification visuelle ; une tentative d'ouverture de l'onglet « Prédécesseurs » n'a pas abouti |
| Calendriers, ressources, coûts, colonnes calculées | A06 | Même raison, plus la création de ressources |
| Formats d'import et d'export réels | A07 | Les sous-menus Importer et Exporter n'ont pas été ouverts |
| Protocole de comparaison | A08 | Dépend d'A05 à A07 |
| Relecture par une seconde personne | A01 | Aucune session à deux sur la référence |

## État de la recette

| Critère de la carte | État | Preuve |
| --- | --- | --- |
| Version et provenance vérifiables | Atteint | Empreinte, `VERSION`, boîte « À propos » |
| Inventaire des menus relevé | Atteint | Six menus, libellés, raccourcis et états grisés ci-dessus |
| Inventaire des modules | Atteint | Huit modules et leurs points d'extension |
| Relecture par une seconde personne | Non atteint | Aucune session de relecture |
| Écarts de versions isolés | Atteint | Échantillon 3.3.3309 contre fichier 3.3.3330 ; mention de copyright divergente |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A01-1 | Relecture par une seconde personne absente | Session à organiser, avec les captures comme support |
| A01-2 | Échantillon livré en 3.3.3309 | Devient le profil historique de référence de GAN-D01 |
| A01-3 | Formats Microsoft Project non qualifiés | Reporté à GAN-A07, fichier témoin exigé |
| A01-4 | Menu « Affichage » ne présentant que « Diagramme de PERT » | À recontrôler : d'autres éléments peuvent dépendre du contexte |
| A01-5 | Sous-menus Importer, Exporter, Préférences, Paramètres non ouverts | Cibles immédiates de GAN-A07 et GAN-F09 |
| A01-6 | Relevé des raccourcis lu à l'écran, sans extraction machine | Assumé : l'arbre d'accessibilité est vide, voir [outils-observation.md](outils-observation.md) |
