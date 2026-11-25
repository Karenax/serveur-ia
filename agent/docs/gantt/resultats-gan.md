# Aller-retour `.gan` : résultats mesurés

Carte **GAN-D13** · Mesuré le 24 novembre 2026 sur le poste de Fred, corpus de
`tests/fixtures/gantt` (84 fichiers) et writer de D12.

**Statut : l'aller-retour Kiara → `.gan` → Kiara est prouvé sur tout le corpus.** Chaque
fixture relue après écriture rend exactement le même état métier — tâches, dates, durées,
avancements, liens, calendrier, ressources, taux, affectations, absences. Deux exports de la
même révision rendent la même chaîne, et un réimport avec rapprochement ne crée aucun doublon.

Ce que cette recette ne dit pas : GanttProject n'a pas été rouvert automatiquement sur les
fichiers produits. L'ouverture par l'application reste une vérification manuelle, à faire
avant d'annoncer la compatibilité complète.

## Méthode

Le test [test_gan_roundtrip.py](../../tests/gantt/test_gan_roundtrip.py) lit chaque `.gan`
avec [reader.py](../../backend/app/services/gantt/gan/reader.py), l'écrit avec
[writer.py](../../backend/app/services/gantt/gan/writer.py), relit la sortie et compare un
état métier normalisé : niveaux et noms de tâches, débuts, durées, avancements, jalons, notes,
liens traduits en rangs de tâches, semaine type, fériés appliqués et ignorés, ressources avec
leur taux, affectations et absences.

Reproduction :

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/gantt/test_gan_roundtrip.py -q
```

## Ce qui a été mesuré

| Grandeur | Valeur |
| --- | --- |
| Fichiers `.gan` relus et réécrits | 84 |
| Tâches | 177 |
| Liens | 65 |
| Ressources | 20 |
| Affectations | 18 |
| Fixtures avec état identique après aller-retour | 84 sur 84 |
| Rapport d'écriture non vide | 1 fixture (`m11`, férié ignoré réécrit au même endroit) |

## Différences assumées

| Réf. | Différence | Traitement |
| --- | --- | --- |
| D13-1 | Les identifiants de tâches sont renumérotés dans l'ordre de lecture | table `correspondances` rendue par l'écriture, reprise par le rapprochement |
| D13-2 | Les extensions opaques ne sont pas réécrites | nommées dans `Ecriture.rapport`, jamais perdues en silence |
| D13-3 | Les extensions opaques ne sont pas réécrites | nommées dans le rapport ; les baselines, elles, sont réécrites depuis le 25 novembre 2026 |
| D13-4 | L'ordre des attributs et l'indentation sont normalisés | sans effet métier ; deux exports identiques |
| D13-5 | Les jours fériés écrits sous `day-types/days` sont réécrits au même endroit | la référence les ignore (écart A05-m11) ; les déplacer changerait le calcul |

## Réserves

- **Ouverture par GanttProject non automatisée.** La recette du plan demande que l'application
  ouvre un planning simple et un planning avec groupes, liens et coûts. Le codec produit des
  fichiers relus par Kiara ; l'ouverture visuelle reste à faire.
- **Profil 2.x.** Le writer conserve la version déclarée, mais aucune fixture 2.x n'existe :
  le profil `ganttproject-2` n'est pas prouvé.
- **Coûts.** Les coûts ne vivent pas dans le `.gan` observé ; ils restent portés par Kiara
  (C10), et l'export ne les invente pas.
