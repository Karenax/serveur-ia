# Livrables du chantier Gantt

Ce répertoire reçoit les livrables du [plan de réalisation du moteur Gantt](../PLAN-GANTT-KIARA.md).
Chaque fichier appartient à une carte ; une carte n'est écrite ici que si son contenu peut
être prouvé maintenant.

| Fichier | Carte | État | Portée |
| --- | --- | --- | --- |
| [reference.md](reference.md) | GAN-A01 | Atteint sur le fond | Distribution figée, installée et observée : menus, raccourcis, boîtes, profils `.gan` |
| [provenance.md](provenance.md) | GAN-A02 | Atteint sur le fond | Règles de provenance, de licence et de fixtures |
| [parite.md](parite.md) | GAN-A03 | Structure | Matrice de parité, aucune ligne validée |
| [regles-calcul.md](regles-calcul.md) | GAN-A05 | Mesuré sur 17 cas | Liens, décalages, calendriers, jalons et instabilité du recalcul de la référence |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [outils-observation.md](outils-observation.md) | Intégration | Atteint | Installation du JRE, lancement, capture et séquences d'actions |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |
| [../../tests/fixtures/gantt/native/manifeste.md](../../tests/fixtures/gantt/native/manifeste.md) | GAN-A04 | Partiel | Deux fichiers produits par la référence, manifeste et scénarios restants |
| [../../tests/fixtures/gantt/scheduling/manifeste.md](../../tests/fixtures/gantt/scheduling/manifeste.md) | GAN-A05 | Preuve | Dix-sept cas de planification, entrée et sortie, plus répétitions de stabilité |

## Où en est le chantier

Le lot A est engagé et la référence **tourne** sur ce poste depuis le 24 novembre 2026 :
JRE portable installé, application lancée, menus et boîtes relevés, deux fichiers `.gan`
écrits par l'application elle-même, dix-sept cas de planification mesurés.

1. **A01 est couvert sur le fond.** Version triple-vérifiée (archive, `VERSION`, À propos),
   huit modules inventoriés, six menus avec libellés, raccourcis et états grisés, deux
   profils de fichier isolés. Il manque la relecture par une seconde personne.
2. **Le corpus natif existe mais reste embryonnaire.** Deux scénarios sur les quatorze de
   la carte A04. Les autres demandent des séquences scriptées, désormais outillées.
3. **A05 est mesuré sur son cœur.** Les quatre liens, les décalages, les jours ouvrés et
   fériés, les jalons, les chaînes et les cycles sont établis par mesure sur des fichiers
   relus, et l'instabilité du recalcul est prouvée par répétition. Restent les liens de
   groupe, l'ordre des opérations et les options d'application.
4. **A06 et A07 restent ouvertes.** Rien n'a été mesuré sur les ressources, les coûts ni les
   formats d'échange.
5. **Rien n'est codé.** Le seul actif applicatif est l'import de dates présent dans l'arbre
   de travail, non commité, dont les lectures de format sont à aligner sur
   [regles-calcul.md](regles-calcul.md).

## Prochaine étape utile

Poursuivre A05 sur ses trois écarts restants (groupe, ordre des opérations, options), puis
ouvrir A06 sur les ressources et les coûts. Chaque mesure alimente `regles-calcul.md` et
rapproche B02, donc les lots C à I.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  les captures et l'archive restent sous `toolchain/`, citées par empreinte.
