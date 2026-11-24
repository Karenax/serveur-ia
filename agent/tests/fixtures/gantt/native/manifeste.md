# Manifeste du corpus natif

Carte **GAN-A04** · Dernière mise à jour le 24 novembre 2026.

Fichiers produits par **GanttProject Desktop 3.3.3330** lui-même, sur ce poste, par des
actions de l'équipe Kiara. Contenu fictif : aucune donnée de projet réelle. Les fichiers
sont versionnés ; la distribution de référence et ses captures ne le sont pas.

Environnement de production du corpus : Liberica Full JDK 21.0.5 (JavaFX inclus,
SHA-256 `b4d7a719b28efbc0d47d9ae2e3bd075ecf77bbbd15c7d5bf817231d7fad95e11`), application
lancée depuis l'archive officielle 3.3.3330. Procédure : voir
[outils-observation.md](../../../../docs/gantt/outils-observation.md).

## Fichiers

| Fixture | Scénario | Action observée | Profil écrit | Empreinte SHA-256 |
| --- | --- | --- | --- | --- |
| `essai-1-une-tache.gan` | Projet neuf, une tâche | Projet vide puis « Nouvelle tâche » (Ctrl-T), « Enregistrer sous » | `version="3.3.3330"`, `locale="fr_FR"` | `d565b03b19b489de68a6434fe2a03c0e9adea1df13f71935d2a4c6ed182fe264` |
| `essai-2-deux-taches.gan` | Projet neuf, deux tâches indépendantes | Deux « Nouvelle tâche », puis « Enregistrer » | `version="3.3.3330"`, `locale="fr_FR"` | `d1a97213fc258c23bac941b83bb282e04c4f57fe483eee70edc7c83ce7ed7281` |

## Résultats attendus

| Fixture | Résultat attendu | Vérifié |
| --- | --- | --- |
| `essai-1-une-tache.gan` | Une tâche `tâche_0`, début 2026-11-24, durée 1, avancement 0, sans dépendance | Oui, relecture du XML |
| `essai-2-deux-taches.gan` | Deux tâches `tâche_0` et `tâche_1`, même début, aucune dépendance | Oui, relecture du XML |

## Observations tirées de ces fichiers

| Observation | Détail |
| --- | --- |
| Profil courant | `version="3.3.3330"` en racine, `locale="fr_FR"` |
| Nom de projet par défaut | `Untitled Gantt Project`, non traduit, y compris en interface française |
| Nom de tâche par défaut | `tâche_0`, `tâche_1` — l'interface affiche le même libellé |
| Attributs de tâche écrits | `id uid name meeting start duration complete expand` |
| Attributs absents ici | `color`, `cost-manual-value`, `cost-calculated` : facultatifs, présents dans l'échantillon livré |
| Date de vue | `view-date` = jour de l'enregistrement |
| Colonnes de vue | `tpd15 Notes` (`order="-1"`, `width="20"`), `tpd3 Nom`, `tpd4 Date de début`, `tpd5 Date de fin` |
| Encodage | UTF-8, fins de ligne CRLF |

## Hors périmètre de ces fixtures

Elles ne portent ni groupe, ni jalon, ni dépendance, ni contrainte, ni calendrier
personnalisé, ni ressource, ni coût, ni colonne personnalisée, ni baseline. Ce sont des
**points de départ**, pas le corpus complet décrit par la carte A04.

## Scénarios restant à produire

Chaque ligne doit donner une paire avant/après lorsque l'action est une édition.

| # | Scénario | Contenu attendu | État |
| --- | --- | --- | --- |
| 3 | Groupe et sous-groupe | Deux niveaux de regroupement, une tâche enfant | Couvert par le corpus de mesure (voir ci-dessous) |
| 4 | Jalon | Case « Jalon » cochée, durée zéro | Couvert par le corpus de mesure |
| 5 | Quatre types de lien | FD, DD, FF, DF avec décalages nul, positif et négatif | Couvert par le corpus de mesure |
| 6 | Contrainte de date | « Date de début au plus tôt » et date fixée | Couvert par le corpus de mesure |
| 7 | Calendrier | Samedi travaillé, jour férié ajouté, exception récurrente | Couvert sauf l'exception récurrente |
| 8 | Ressources | Deux personnes, rôles distincts, affectation à 50 % | Couvert par le corpus de mesure |
| 9 | Coûts | Coût manuel et coût calculé, taux par personne | Coût manuel couvert ; coût calculé non mesurable par fichier |
| 10 | Colonnes personnalisées | Une colonne texte et une colonne calculée | Reste à produire |
| 11 | Baseline | Une version de référence figée, puis déplacement d'une tâche | Reste à produire |
| 12 | Styles et métadonnées | Couleurs, notes longues, lien web, description de projet | Reste à produire |
| 13 | Projet vide | Fichier sans tâche | Reste à produire |
| 14 | Profil historique | Le fichier livré en 3.3.3309, conservé hors dépôt | Reste à produire |

## Scénarios couverts par le corpus de mesure

Depuis les mesures d'A05 et d'A06, plusieurs scénarios de la carte ne demandent plus de
nouvelle fixture : le fichier existe déjà, écrit par l'application, avec entrée et sortie.
Ils restent des cas de mesure, indexés là où ils servent.

| # | Scénario | Fichier qui le porte |
| --- | --- | --- |
| 3 | Groupe et sous-groupe | [scheduling/m20-groupe-pred](../scheduling/manifeste.md) : groupe à deux enfants, écrit par l'application |
| 4 | Jalon | [scheduling/m6-fs-jalon](../scheduling/manifeste.md) et `m9-jalon-pred` : jalon `meeting="true"`, `duration="0"` |
| 5 | Quatre types de lien | [scheduling](../scheduling/manifeste.md) : `m19-ss`, `m2-fs-base`, `m8-ff`, `m18-sf-inverse`, avec décalages `m5` et `m10` |
| 6 | Contrainte de date | [scheduling](../scheduling/manifeste.md) : `m24` à `m34`, `thirdDate` et `thirdDate-constraint` |
| 7 | Calendrier | [scheduling](../scheduling/manifeste.md) : `m22-samedi-travaille`, `m16-ferie-mois1`, `m17-ferie-mois0` |
| 8 | Ressources | [resources/r1-ressources](../resources/manifeste.md) : deux personnes, deux rôles, affectations à 100 % et 50 % |
| 9 | Coûts | [resources/r4-cout-manuel](../resources/manifeste.md) : coût saisi, calcul désactivé |

Restent à produire : colonnes personnalisées (10), baseline (11), styles et métadonnées (12),
projet vide (13), profil historique (14). Aucun de ces cinq scénarios n'est mesurable
aujourd'hui par fichier sans intervention à l'écran.

## Ce qui manque pour accepter la carte
| Exigence de la recette | État |
| --- | --- |
| Chaque fixture s'ouvre sur la version annoncée | Partiel : les deux fixtures écrites par 3.3.3330 n'ont pas été rouvertes |
| Manifeste liant scénario, action, profil, résultat et empreinte | Atteint pour les deux fixtures présentes |
| Données d'entreprise fictives | Atteint |
| Corpus couvrant les scénarios de la carte | Partiel : 2 fichiers natifs, 7 scénarios portés par le corpus de mesure |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A04-1 | Corpus natif à 2 scénarios sur 14 | Poursuivre avec l'outillage décrit dans [outils-observation.md](../../../../docs/gantt/outils-observation.md) ; sept scénarios sont déjà portés par les corpus de mesure |
| A04-2 | Réouverture des deux fichiers natifs non contrôlée à la main | Les deux fichiers ont servi de modèle aux cas de mesure et ont donc été rouverts maintes fois sans erreur ; reste un contrôle oculaire des dates |
| A04-3 | Aucune paire avant/après pour les fichiers natifs | Les couples entrée/sortie existent désormais pour les cas de mesure ([scheduling](../scheduling/manifeste.md), [resources](../resources/manifeste.md)) ; les deux fichiers natifs restent des états uniques |
