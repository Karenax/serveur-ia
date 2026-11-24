# Collectes réelles pour la recette de comparaison

Carte **GAN-A08** · Collectes du 24 novembre 2026, GanttProject Desktop 3.3.3330,
hors production (dossiers de travail sous `toolchain/collecte/a08/`).

Deux collectes ont été réellement faites, avec l'application, pour vérifier le
protocole sur autre chose que des copies :

| Collecte | Entrée | SHA-256 de l'entrée | Sortie | SHA-256 de la sortie | Empreinte du planning | Écarts |
| --- | --- | --- | --- | --- | --- | --- |
| A, cas déjà stable | `m3-fs-weekend-sortie.gan` | `9278b0af…c25f` | inchangé, aucun enregistrement | `9278b0af…c25f` | `08234a12…4218` | 0 |
| B, cas à recalculer | `m3-fs-weekend-entree.gan` | `488795f1…cf55` | réécrit par l'application | `9278b0af…c25f` | `08234a12…4218` | 0 contre le témoin `m3-fs-weekend-sortie.gan` |

La collecte B est la preuve cherchée : **une exécution neuve de l'application,
sur l'entrée déjà mesurée, réécrit le fichier octet pour octet comme le témoin
déposé** (`9278b0af4d1d22f1fc2e73ebd00d129ba72d6bcc7ad8317f88149bb78274c25f`).
Deux collectes indépendantes du même scénario donnent donc la même projection —
et ici, davantage : le même fichier.

## Deux faits de parcours découverts en collectant

1. **Le rapport de l'ordonnanceur bloque l'enregistrement.** À l'ouverture du cas
   B, une boîte « Rapport de l'ordonnanceur » s'affiche : « Après la première
   passe de l'ordonnanceur, les changements dans le projet sont les suivants :
   certaines tâches ont été modifiées ; la durée du projet est passée de 11,0 à
   6,0 jour », avec le tableau des « Tâches déplacées » (t1, début 1 déc. 2026,
   cause « Autres »). Tant qu'elle est ouverte, aucune touche n'atteint la
   fenêtre principale : `mesure.ps1` se bloque. Il faut valider la boîte
   (`{ENTER}`) avant `Ctrl-S`.
2. **Une sauvegarde sans modification n'écrit rien.** La collecte A, faite sur
   un projet déjà stable, laisse le fichier intact : même empreinte avant et
   après `Ctrl-S`, titre sans astérisque. L'application n'écrit que si le
   document est modifié — un cas stable ne produit donc aucun témoin nouveau.

## Ce que ces collectes n'ont pas prouvé

- Rien sur les cas à ressource ou à contrainte : seuls deux cas de planification
  ont été rejoués.
- Rien sur le calcul lui-même : la projection compare des dates écrites, elle ne
  juge pas si elles sont justes. C'est le rôle de `regles-calcul.md`.
- Le rapport de l'ordonnanceur affiche des valeurs calculées (durée du projet)
  qu'aucun fichier ne contient : elles restent hors projection.
