# Compatibilité `.gan` : import, export et écarts

Cartes **GAN-D14** et **GAN-D15** · Rédigé le 24 novembre 2026 après D01 à D13 et l'import
serveur D11.

**Statut : profil 3.3.3330 couvert à l'import et à l'export, aller-retour prouvé ; profil 2.x
classé mais non prouvé.** Ce document dit, par version, ce qui est importé, exporté, préservé
ou à relire, comment ajouter une fixture et comment expliquer un écart à un utilisateur.

## 1. Par version

| Version | Import | Export | Aller-retour | Statut |
| --- | --- | --- | --- | --- |
| `3.3.3330` | complet : projet, vues, calendrier, tâches, liens, ressources, affectations, absences, champs | complet vers le même profil | prouvé sur 84 fichiers | **mesuré** |
| `2.x` | classé `ganttproject-2`, lu par les mêmes modules | version déclarée conservée | non testé, aucune fixture | **à relire** |
| sans version | classé `ganttproject-sans-version` | version vide | non testé | **à relire** |
| autre racine | refusé (`profil`), diagnostic nommé | — | — | **refusé** |

## 2. Ce qui est importé

| Section | Champs | Écarts connus |
| --- | --- | --- |
| Projet | `name`, `company`, `webLink`, `locale`, `version`, `view-date`, séparateurs | date d'affichage = préférence, jamais date du projet |
| Vues et colonnes | `view`, `field`, `option`, `zooming-state` | préférences locales, non partagées |
| Calendrier | semaine type, `HOLIDAY`, `WORKING_DAY` | fériés sous `day-types/days` ignorés par la référence (A05-m11) |
| Tâches | `id`, `uid`, `name`, `start`, `duration`, `complete`, `expand`, `meeting`, `color`, `thirdDate`, contraintes | champs sans définition refusés |
| Liens | `depend` écrit dans le prédécesseur, `id` = successeur, type 1 à 4, `difference`, `hardness` | cible absente, doublon, cycle et lien sur soi isolés |
| Ressources | `id`, `name`, `function`, `contacts`, `phone`, `rate` | homonymes jamais fusionnés |
| Affectations | `task-id`, `resource-id`, `function`, `responsible`, `load` | charge hors 0 à 100 signalée |
| Absences | `vacation start end resourceid` | ressource absente signalée |
| Baselines | structure déclarée, non observée | aucune fixture : lecture tolérante, écriture non faite |
| Extensions | tout élément hors schéma, conservé passivement | jamais interprété comme commande |

### Ce que l'import rejoue, et ce que l'application en écrit

Le lecteur ci-dessus est complet. La chaîne d'import a deux étages, et le second est
plus étroit que le premier. Mesuré le 25 novembre 2026 sur deux fixtures.

**Étage 1 — l'aperçu** (`import_service.construire_operations`) :

| Section | Lue et comptée | Traduite en opérations |
| --- | --- | --- |
| Tâches | oui | oui, `tache_creer` / `tache_modifier` |
| Groupes et jalons | oui | oui, le type est posé : `groupe` à durée nulle, `jalon` à durée nulle |
| Hiérarchie (`parent`) | oui | oui, quand le parent est dans le même fichier |
| Liens | oui | oui, `lien` avec type, décalage et fermeté |
| Ressources, absences | oui | oui, `ressource` avec `absences` |
| Affectations | oui | oui, `affectation` avec rôle, charge et responsable |
| Calendrier | oui | oui, opération `calendrier` : semaine type et fériés, puis dates recalculées |
| Baselines, extensions | oui | non : le writer ne les réécrit pas |

**Étage 2 — l'application** (`apply.appliquer`, partagée avec C13) : elle persiste la
structure que le lot ajoute — tâches et détails, jalons et leur plan, liens, ressources,
affectations, absences — par `apply_structure.persister`, puis écrit les dates. Une tâche
que le lot ne crée pas et que le projet ignore reste refusée en 422 (« Application
partielle refusée : tâches inconnues du projet »), et un parent absent du projet fait
refuser le lot entier.

| Mode | Aperçu | Application |
| --- | --- | --- |
| `dates_seules` | modifications de dates des tâches appariées | les dates seules, aucune structure |
| `fusion` | modifications et créations | les deux : structure nouvelle et dates |
| `nouveau`, `sous_planning` | créations | les deux, sur un projet vide de ces clés |

Limites qui restent : les extensions opaques ne sont pas réécrites, et la conservation du
document source reste refusée faute de stockage. Détail en
[reprise-projets-pilotes.md](reprise-projets-pilotes.md).

## 3. Ce qui est exporté

L'export part d'une révision du contrat et écrit : projet, calendrier, tâches renumerotées,
liens remappés, ressources avec leurs taux, affectations, absences. Le nom porte le projet et
la révision (`Projet_fictif-r7.gan`) ; la réponse HTTP porte aussi taille, empreinte, profil et
nombre d'avertissements.

Ce que le profil ne porte pas sort dans le rapport de compatibilité : coût manuel, devise non
euro, contrainte de tâche au-delà de ce que le profil mesure, priorité. Rien n'est inventé
dans le fichier.

## 4. Ajouter une fixture

1. Produire le fichier avec GanttProject, jamais à la main quand on veut mesurer.
2. Le déposer dans `agent/tests/fixtures/gantt/<famille>/` avec un nom explicite.
3. Ajouter une ligne au `manifeste.md` de la famille : cas, entrée, sortie, ce que le cas
   établit, et l'empreinte SHA-256.
4. Lancer `tests/gantt/test_gan_roundtrip.py` : la fixture doit survivre à l'aller-retour.
5. Si un champ diffère, l'ajouter aux écarts D13-* avec sa justification, ou corriger le codec.

## 5. Expliquer un écart à un utilisateur

Chaque écart a un code lisible dans le rapport d'import : `SECTION_ILLISIBLE`,
`LIEN_VERS_ABSENT`, `CHARGE_HORS_BORNES`, `FERIE_IGNORE`, `EXTENSION_REFERENCE_INVALIDE`.
Un écart se dit en trois parties : ce que le fichier contient, ce que Kiara en fait, ce que
l'utilisateur peut décider. Exemple : « le férié est écrit sous `day-types/days`, GanttProject
ne l'applique pas ; Kiara le conserve sans l'appliquer ; pour le rendre actif, déplacez-le
sous `calendars` ».

## 6. Points de montage

| Route | Propriétaire | État |
| --- | --- | --- |
| `/api/v1/projects/{id}/gantt/simulate`, `/apply`, `/state`, `/flags` | C12, C13, C14 | montées |
| `/api/v1/projects/{id}/gantt/imports/preview`, `/apply` | D11 | montées |
| `/api/v1/projects/{id}/gantt/exports/gan` | D14 | montée |

L'intégrateur vérifie ces montages à chaque évolution : une route ajoutée sans
`include_router` n'existe pas pour l'utilisateur.

## 7. Réserves

- Import `.gan` partiel : baselines signalées à l'aperçu et non importées, document source non conservé.
  Le reste — calendrier, tâches, jalons, liens, ressources, absences, affectations —
  est traduit et persisté.
- Inventaire des copies avant reprise : `maintenance/inventaire_gantt.py`, lecture seule,
  cinq tests dans `maintenance/tests/test_inventaire_gantt.py`.

- Le 26 novembre 2026, GanttProject 3.3.3330 a ouvert et réenregistré le fichier pilote.
  Le contrôle des deux fichiers a retrouvé les mêmes tâches, dates, durées, liens et ordre.
  [Recette pilote](reprise-projets-pilotes.md#recette-du-26-novembre-2026)
- Profil 2.x : classé, jamais mesuré.
- Conservation du document source à l'import refusée en 501 tant qu'aucun stockage n'existe.
- Baseline : structure déclarée, aucune observation, écriture non branchée.

## Réouverture native d'un export Kiara

GanttProject Desktop 3.3.3330 a ouvert l'export du projet témoin de révision 12.
Son export CSV confirme les deux enfants de la phase, le jalon de durée nulle,
la ressource et son affectation à la tâche. Avec le jour férié du 25 novembre,
la tâche se termine le 27 et le jalon se place le 30. La même ouverture sans ce
jour férié produit respectivement le 26 et le 27.

Les deux moteurs donnent les mêmes dates pour la tâche et le jalon sur ce
témoin. GanttProject affiche le 27 novembre comme fin de la phase, dernier
jour travaillé avant sa borne de fin exclusive du 30. Dans Kiara, le
récapitulatif inclut la date affichée du dernier jalon et se termine le
30 novembre. Les rapports Kiara suivent cette même règle. Les coûts de
GanttProject suivent son modèle de taux et d'unités. Le coût saisi dans Kiara
fait partie des champs signalés dans le rapport de compatibilité de l'export.
