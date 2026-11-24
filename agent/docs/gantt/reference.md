# Distribution de référence GanttProject

Carte **GAN-A01** · Rédigé le 24 novembre 2026.

**Statut : partiel.** La version, la provenance et l'inventaire des modules sont figés et
reproductibles. L'inventaire des menus et des raccourcis n'a pas été relevé : il exige
l'exécution de l'application, impossible sur ce poste en l'état (voir
[§ Ce qui reste à observer](#ce-qui-reste-à-observer)). La recette de la carte n'est donc
pas atteinte.

## Artefact figé

| Élément | Valeur |
| --- | --- |
| Distribution | GanttProject Desktop 3.3.3330, archive multiplateforme |
| Fichier | `ganttproject-3.3.3330.zip` |
| Taille | 54 858 538 octets |
| SHA-256 | `331c71cfd14c2638dc3c44b51f6eeac665748c4674d79a06316a1fc70dc4e9d7` |
| Source | `https://github.com/bardsoftware/ganttproject/releases/download/ganttproject-3.3.3330/ganttproject-3.3.3330.zip` |
| Version déclarée | `plugins/base/VERSION` = `3.3.3330` |
| Contenu | 575 fichiers, 66 458 249 octets décompressés |
| Licence livrée | GPLv3, `Copyright (C) 2003-2022, GanttProject Team` |

Relevé complet, reproductible par une seconde personne :
[inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt).

L'archive est conservée hors du dépôt dans `toolchain/ganttproject-3.3.3330/`, déjà exclu
par `.gitignore` (`/toolchain/`, `*.zip`). Aucun octet de la distribution n'entre dans le
dépôt : voir [provenance.md](provenance.md).

### Reproduction du relevé

```bash
Z=toolchain/ganttproject-3.3.3330/ganttproject-3.3.3330.zip
sha256sum "$Z"
unzip -p "$Z" plugins/base/VERSION
unzip -p "$Z" LICENSE | head -11
unzip -l "$Z" | awk '{print $4}' | grep '^plugins/base/[^/]*/plugin.xml$'
unzip -p "$Z" HouseBuildingSample.gan | sed 's/<?xml[^>]*?>//' | grep -o 'version="[0-9.]*"'
```

## Modules livrés

Huit modules sont déclarés sous `plugins/base/`. Les points d'extension relevés indiquent
les capacités réellement présentes dans la distribution : ils fondent les lignes de la
[matrice de parité](parite.md) et bornent les cartes du lot G.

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
  MSPDI, MPX ou MPP restent à qualifier par observation (GAN-A07).
- Les exports HTML et PDF sont deux sorties d'un même module (GAN-G07, GAN-G08).
- Aucun module WebDAV ni connecteur cloud n'est livré : les parcours de GAN-G11 relèvent
  de la collaboration Kiara et d'un échange fichier, pas d'une interopérabilité directe.

### Ressources embarquées

| Ressource | Nombre |
| --- | --- |
| Calendriers `.calendar` (dont `i18n_fr`, `i18n_fr_la_reunion`, `i18n_fr_martinique`, `i18n_fr_polynesie_francaise`, `i18n_fr_nouvelle_caledonie`) | 70 |
| Traductions `.properties` | 46 |
| Feuilles XSLT et XSL-FO | 27 |
| Polices embarquées | 2 |

Les calendriers par territoire confirment que les jours fériés et la semaine type varient
par locale : GAN-C01 et GAN-D05 ne peuvent pas traiter le calendrier comme une constante
unique.

### Options d'exécution déclarées

`ganttproject.l4j.ini` fixe `-Xmx2048m`, active JavaFX et définit `-Dgpcloud=prod`. La
distribution embarque donc un client du service GanttProject Cloud et une interface
JavaFX. Aucun service tiers de ce type n'est joignable depuis Kiara de façon documentée :
GAN-G11 doit rester sur le parcours fichier.

## Exemple `.gan` livré

L'archive contient `HouseBuildingSample.gan` : 20 tâches, 17 dépendances, 7 ressources,
6 rôles. Son attribut `version` vaut **`3.3.3309`**, soit un écart avec la version 3.3.3330
de la distribution qui le livre. C'est le premier **profil historique** à couvrir
(GAN-D01) et la preuve qu'un fichier courant n'est pas forcément écrit par la version qui
le lit.

Structure observée, utile aux cartes D03 à D08 :

| Observation | Détail |
| --- | --- |
| Racine | `<project name company webLink view-date view-index gantt-divider-location resource-divider-location version locale>` |
| Jalons | 4 tâches `meeting="true"` avec `duration="0"`, toutes deux conditions réunies |
| Contraintes de date | attributs `thirdDate` et `thirdDate-constraint` sur la tâche |
| Dépendances | `<depend id type difference hardness/>`, `type="2"` observé, `hardness="Strong"` |
| Calendrier | `<calendars><day-types><default-week …/>` puis `<date year month date type="HOLIDAY"/>` |
| Personnalisation | `<taskproperties>` avec `taskproperty` par défaut et `type="custom"` |

Le fichier est conservé comme **corpus amont**, jamais comme fixture Kiara : voir
[provenance.md](provenance.md). Il ne doit pas être copié dans `agent/tests/`.

## Ce qui reste à observer

L'archive téléchargée est la variante Java : elle contient un démarreur `ganttproject.exe`
de 82 Ko et aucun JRE. Le poste n'a pas de Java (`java: command not found`). L'application
n'a donc jamais été lancée, et les éléments suivants ne peuvent pas être affirmés :

- inventaire des menus Projet, Édition, Tâche, Ressource, Vue, Outils, Aide ;
- raccourcis clavier, y compris ceux attendus par GAN-E01 et GAN-E13 ;
- options actives par défaut, langue et unités de la première ouverture ;
- comportements du planificateur mesurés (GAN-A05), des ressources et coûts (GAN-A06) ;
- capacités réelles des échanges (GAN-A07) : chaque format doit être prouvé par un
  fichier témoin produit, pas par la présence d'un module.

Deux voies, à trancher par l'intégrateur :

1. Installer la distribution Windows (`ganttproject-3.3.3330.exe`, 143 Mo, JRE inclus) sur
   un poste de recette, puis relever menus et raccourcis à la main, captures à l'appui.
2. Installer un JRE puis lancer l'archive déjà figée, en vérifiant qu'elle produit le même
   `VERSION`.

Tant que ce relevé n'existe pas, les cartes A04 à A08 restent bloquées, et avec elles
B02 puis tous les lots C à I (voir l'ordre de livraison du
[plan](../PLAN-GANTT-KIARA.md)).

## État de la recette

| Critère de la carte | État | Preuve |
| --- | --- | --- |
| Version et provenance vérifiables | Atteint | [inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt), SHA-256 et URL |
| Inventaire des modules relu par une seconde personne | Partiel | Relevé produit ; relecture non faite |
| Inventaire des menus relu par une seconde personne | Non atteint | Application non exécutée |
| Écarts de versions isolés | Atteint | Échantillon livré en 3.3.3309 sous une distribution 3.3.3330 |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A01-1 | Menus et raccourcis non relevés | Exige l'exécution de la référence ; décision d'installation à prendre |
| A01-2 | Échantillon livré en 3.3.3309 | Devient le profil historique de référence de GAN-D01 |
| A01-3 | Formats Microsoft Project non qualifiés | Reporté à GAN-A07, avec fichier témoin exigé |
