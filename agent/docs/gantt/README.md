# Livrables du chantier Gantt

Ce répertoire reçoit les livrables du [plan de réalisation du moteur Gantt](../PLAN-GANTT-KIARA.md).
Chaque fichier appartient à une carte ; une carte n'est écrite ici que si son contenu peut
être prouvé maintenant.

| Fichier | Carte | État | Portée |
| --- | --- | --- | --- |
| [reference.md](reference.md) | GAN-A01 | Atteint sur le fond | Distribution figée, installée et observée : menus, raccourcis, boîtes, profils `.gan` |
| [provenance.md](provenance.md) | GAN-A02 | Atteint sur le fond | Règles de provenance, de licence et de fixtures |
| [parite.md](parite.md) | GAN-A03 | Structure | Matrice de parité, aucune ligne validée |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [outils-observation.md](outils-observation.md) | Intégration | Atteint | Installation du JRE, lancement, capture et séquences d'actions |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |
| [../../tests/fixtures/gantt/native/manifeste.md](../../tests/fixtures/gantt/native/manifeste.md) | GAN-A04 | Partiel | Deux fichiers produits par la référence, manifeste et scénarios restants |

## Où en est le chantier

Le lot A est engagé et la référence **tourne** sur ce poste depuis le 24 novembre 2026 :
JRE portable installé, application lancée, menus et boîtes relevés, deux fichiers `.gan`
écrits par l'application elle-même.

1. **A01 est couvert sur le fond.** Version triple-vérifiée (archive, `VERSION`, À propos),
   huit modules inventoriés, six menus avec libellés, raccourcis et états grisés, deux
   profils de fichier isolés. Il manque la relecture par une seconde personne.
2. **Le corpus natif existe mais reste embryonnaire.** Deux scénarios sur les quatorze de
   la carte A04. Les autres demandent des séquences scriptées, désormais outillées.
3. **Les mesures de comportement ne sont pas faites.** A05, A06 et A07 restent ouvertes :
   rien n'a été mesuré sur les liens, les calendriers, les ressources ni les formats.
4. **Rien n'est codé.** Le seul actif applicatif est l'import de dates présent dans l'arbre
   de travail, non commité, dont deux lectures de format sont à revoir (voir
   [provenance.md](provenance.md)).

## Prochaine étape utile

Poursuivre A05 puis A06 avec les séquences scriptées : créer deux tâches, ouvrir l'onglet
« Prédécesseurs », poser un lien fin-début, et relever les dates obtenues. Chaque mesure
obtenue alimente `regles-calcul.md` et rapproche B02, donc les lots C à I.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  les captures et l'archive restent sous `toolchain/`, citées par empreinte.
