# Livrables du chantier Gantt

Ce répertoire reçoit les livrables du [plan de réalisation du moteur Gantt](../PLAN-GANTT-KIARA.md).
Chaque fichier appartient à une carte ; une carte n'est écrite ici que si son contenu peut
être prouvé maintenant.

| Fichier | Carte | État | Portée |
| --- | --- | --- | --- |
| [reference.md](reference.md) | GAN-A01 | Atteint sur le fond | Distribution figée, installée et observée : menus, raccourcis, boîtes, profils `.gan` |
| [provenance.md](provenance.md) | GAN-A02 | Atteint sur le fond | Règles de provenance, de licence et de fixtures |
| [parite.md](parite.md) | GAN-A03 | Structure | Matrice de parité, aucune ligne validée |
| [regles-calcul.md](regles-calcul.md) | GAN-A05 | Mesuré sur 33 cas | Liens, contraintes, décalages, calendriers, jalons et instabilité du recalcul |
| [regles-ressources.md](regles-ressources.md) | GAN-A06 | Format établi | Ressources, rôles, affectations, absences et coûts ; calculs non mesurables |
| [formats-et-collaboration.md](formats-et-collaboration.md) | GAN-A07 | Écriture mesurée, lecture non prouvée | Cinq exports, impression, importeurs déclarés, WebDAV, Cloud, FTP, écarts A07-1…A07-7 |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [outils-observation.md](outils-observation.md) | Intégration | Atteint | Installation du JRE, lancement, capture et séquences d'actions |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |
| [../../tests/fixtures/gantt/native/manifeste.md](../../tests/fixtures/gantt/native/manifeste.md) | GAN-A04 | Partiel | Deux fichiers produits par la référence, manifeste et scénarios restants |
| [../../tests/fixtures/gantt/scheduling/manifeste.md](../../tests/fixtures/gantt/scheduling/manifeste.md) | GAN-A05 | Preuve | Trente-trois cas de planification, entrée et sortie, plus répétitions de stabilité |
| [../../tests/fixtures/gantt/resources/manifeste.md](../../tests/fixtures/gantt/resources/manifeste.md) | GAN-A06 | Preuve | Cinq cas de ressources, d'affectations, d'absences et de coûts |
| [../../tests/fixtures/gantt/exchange/manifeste.md](../../tests/fixtures/gantt/exchange/manifeste.md) | GAN-A07 | Preuve | Onze fichiers exportés par la référence et leurs empreintes, vérifiés par `sha256sum -c` |

## Où en est le chantier

Le lot A est engagé et la référence **tourne** sur ce poste depuis le 24 novembre 2026 :
JRE portable installé, application lancée, menus et boîtes relevés, deux fichiers `.gan`
écrits par l'application elle-même, trente-trois cas de planification et cinq cas de
ressources mesurés.

1. **A01 est couvert sur le fond.** Version triple-vérifiée (archive, `VERSION`, À propos),
   huit modules inventoriés, six menus avec libellés, raccourcis et états grisés, deux
   profils de fichier isolés. Il manque la relecture par une seconde personne.
2. **Le corpus natif existe mais reste embryonnaire.** Deux scénarios sur les quatorze de
   la carte A04. Les autres demandent des séquences scriptées, désormais outillées.
3. **A05 est mesuré sur son cœur.** Les quatre liens, les contraintes de date, les décalages,
   les jours ouvrés et fériés, les jalons, les groupes, les chaînes et les cycles sont établis
   par mesure sur des fichiers relus, et l'instabilité du recalcul est prouvée par répétition.
   Restent trois écarts : les libellés de l'écran de contrainte, les codes sans effet, les
   options « Début du projet ».
4. **A06 est mesuré sur son format seulement.** Ressources, rôles, affectations, absences et
   coût manuel sont vérifiés par aller-retour. Les valeurs calculées ne sont écrites nulle
   part : elles demandent une observation d'écran, impossible ici, et bloquent la recette.
5. **A07 est mesurée en écriture.** Les cinq exports ont été exécutés sur un même projet et
   leurs fichiers conservés comme témoins ; l'impression, WebDAV, le FTP et le Cloud sont
   observés à l'écran. La **lecture** reste sans preuve : le réimport du CSV produit par
   l'application elle-même échoue, et aucun autre importeur n'a été essayé.
6. **Rien n'est codé.** Le seul actif applicatif est l'import de dates présent dans l'arbre
   de travail, non commité, dont les lectures de format sont à aligner sur
   [regles-calcul.md](regles-calcul.md).

## Prochaine étape utile

Ouvrir **A08**, dont les prérequis A03, A05, A06 et A07 sont réunis : poser le protocole de
comparaison (`recette-reference.md`) qui dit, pour chaque carte du lot B, quel cas mesuré
sert de juge. Sans lui, B02 et B09 se coderaient sur des impressions. Ensuite le lot B.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  les captures et l'archive restent sous `toolchain/`, citées par empreinte.
