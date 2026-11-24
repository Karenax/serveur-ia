# Livrables du chantier Gantt

Ce répertoire reçoit les livrables du [plan de réalisation du moteur Gantt](../PLAN-GANTT-KIARA.md).
Chaque fichier appartient à une carte ; une carte n'est écrite ici que si son contenu peut
être prouvé maintenant.

| Fichier | Carte | État | Portée |
| --- | --- | --- | --- |
| [reference.md](reference.md) | GAN-A01 | Partiel | Distribution de référence figée : version, empreinte, modules, ressources |
| [provenance.md](provenance.md) | GAN-A02 | Atteint sur le fond | Règles de provenance, de licence et de fixtures |
| [parite.md](parite.md) | GAN-A03 | Structure | Matrice de parité, aucune ligne validée |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |

## Où en est le chantier

Le lot A est engagé, pas terminé. Trois constats commandent la suite.

1. **L'application de référence n'a jamais été exécutée.** L'archive figée est la variante
   Java, sans JRE sur ce poste. Les menus, les raccourcis et tous les comportements mesurés
   restent inconnus. Les cartes A04 à A08 sont donc bloquées, et B02 (contrat de calcul)
   avec elles, donc les lots C à I.
2. **Rien n'est codé.** Le seul actif est l'import de dates présent dans l'arbre de travail,
   non commité, dont deux lectures de format sont à revoir (voir
   [provenance.md](provenance.md)).
3. **La matrice de parité est un cadre.** Elle nomme les familles et les propriétaires, elle
   ne prouve aucun comportement.

## Prochaine étape utile

Obtenir l'observation de la référence : installer la distribution Windows 3.3.3330 sur un
poste de recette, relever menus et raccourcis, puis produire le corpus natif (GAN-A04). Sans
cela, écrire du code reviendrait à inventer les règles que le plan exige de mesurer.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  voir [provenance.md](provenance.md).
