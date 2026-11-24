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
| [recette-reference.md](recette-reference.md) | GAN-A08 | Outillé et prouvé sur la référence | Projection comparable, identité par clé ou par nom, écarts localisés, collecte hors production |
| [contrat-calcul.md](contrat-calcul.md) | GAN-B02 | Contrat écrit, calcul non implémenté | Instantané, résultat, alertes, bornes de taille, ordre stable et projection A08 |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [outils-observation.md](outils-observation.md) | Intégration | Atteint | Installation du JRE, lancement, capture et séquences d'actions |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |
| [../../tests/fixtures/gantt/native/manifeste.md](../../tests/fixtures/gantt/native/manifeste.md) | GAN-A04 | Partiel | Deux fichiers produits par la référence, manifeste et scénarios restants |
| [../../tests/fixtures/gantt/scheduling/manifeste.md](../../tests/fixtures/gantt/scheduling/manifeste.md) | GAN-A05 | Preuve | Trente-trois cas de planification, entrée et sortie, plus répétitions de stabilité |
| [../../tests/fixtures/gantt/resources/manifeste.md](../../tests/fixtures/gantt/resources/manifeste.md) | GAN-A06 | Preuve | Cinq cas de ressources, d'affectations, d'absences et de coûts |
| [../../tests/fixtures/gantt/exchange/manifeste.md](../../tests/fixtures/gantt/exchange/manifeste.md) | GAN-A07 | Preuve | Onze fichiers exportés par la référence et leurs empreintes, vérifiés par `sha256sum -c` |
| [../../tests/gantt/reference/](../../tests/gantt/reference/) | GAN-A08 | Outil exécutable | Projection, comparaison localisée, collecte en deux temps et dix-huit tests sans dépendance |
| [../../tests/gantt/contrat/](../../tests/gantt/contrat/) | GAN-B02 | Preuve | Instantané témoin et vingt-six tests du contrat, dont la comparabilité avec la référence |

## Où en est le chantier

Le lot A est engagé et la référence **tourne** sur ce poste depuis le 24 novembre 2026 :
JRE portable installé, application lancée, menus et boîtes relevés, deux fichiers `.gan`
écrits par l'application elle-même, trente-trois cas de planification, cinq cas de
ressources, onze témoins d'export et un protocole de comparaison exécuté.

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
6. **A08 existe et tourne.** La projection comparable est implémentée en Python standard,
   la collecte hors production est un outil à deux temps, et les dix-huit tests passent :
   deux collectes du même scénario donnent la même projection, une date, une dépendance
   ou une allocation altérée produit un écart localisé. Une recollecte réelle du cas à
   recalculer a reproduit le témoin déposé octet pour octet.
7. **B02 est écrit, le moteur ne l'est pas.** Le contrat de calcul existe en code
   ([domain.py](../../backend/app/services/gantt/domain.py)) : instantané, résultat, alertes,
   bornes et projection comparable, vérifiés par vingt-six tests. Aucune date n'est encore
   calculée. L'autre actif applicatif est l'import de dates présent dans l'arbre de travail,
   non commité, dont les lectures de format sont à aligner sur [regles-calcul.md](regles-calcul.md).

## Prochaine étape utile

Le lot A est mesuré sur ses huit cartes et B02 est écrit. La suite immédiate est **B03**, qui
traduit le contrat en tables (métadonnées Gantt, arêtes, contraintes, calendriers, ressources,
identité d'échange) sans changer un seul nom de champ, puis **B05**, qui remplit l'instantané
depuis les lignes et projette au format de [recette-reference.md](recette-reference.md) : toute
projection de Kiara devra s'y comparer sans écart sur un cas mesuré.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  les captures et l'archive restent sous `toolchain/`, citées par empreinte.
