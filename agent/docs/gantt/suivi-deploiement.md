# Déployer sur un pilote et étendre par étapes (GAN-I08)

Ce document décrit l'activation d'un pilote, ce qu'il faut observer, et les critères de
passage d'un groupe à l'autre. **Aucun déploiement n'a été fait** : ni l'activation, ni la
publication ne relèvent de ce lot. Les cases de suivi sont donc vides, et c'est voulu.

## Préalables à l'activation

| Préalable | État au 25 novembre 2026 |
| --- | --- |
| livraison contrôlée et empreintée | produite sur le poste de recette ([livraison.md](livraison.md)) |
| alerte de dépendance tranchée | oui : `opentelemetry-api` montée en 1.45.2, audit à 219 versions sans alerte ([livraison.md](livraison.md)) |
| installateur Windows | distribution produite (NSIS, profil release, composant de capture WASAPI, non signée) ; signature à obtenir ([livraison.md](livraison.md)) |
| qualification Linux | non faite ([qualification-plateformes.md](qualification-plateformes.md)) |
| reprise des plannings du pilote | méthode prête, aucune copie reçue ([reprise-projets-pilotes.md](reprise-projets-pilotes.md)) |
| sauvegarde restaurable vérifiée sur une copie | oui, 5 tests de migration et retour |
| autorisation de publication | à demander, hors de ce dépôt |

Tant que les lignes non satisfaites le restent, l'activation n'est pas une décision
technique : c'est une décision d'exploitation, à écrire et à signer.

## Étapes d'activation

1. **Choisir le groupe.** Un projet, quelques utilisateurs nommés, un référent métier
   identifié. Pas de bascule d'équipe entière.
2. **Sauvegarder.** Copie de la base avant migration, empreinte SHA-256 notée dans le
   tableau de suivi. Aucune migration sans sauvegarde mesurée.
3. **Migrer.** Démarrer l’ERP sur la base sauvegardée. Il appelle `install_gantt_schema`. Vérifier les journaux, puis les comptes de projets et de tâches. [Migration et retour](migration-et-retour.md)
4. **Ouvrir les droits.** Trois rôles : lecture, simulation, écriture. Vérifier qu'un
   utilisateur en lecture ne voit ni les coûts ni les boutons d'écriture.
5. **Importer un planning.** Inventaire d'abord (`maintenance/inventaire_gantt.py`), puis
   import en mode **Dates seules** pour un premier essai : il ne crée ni ne renomme.
6. **Faire un geste complet.** Déplacer une tâche, lire l'aperçu, appliquer, relire
   l'historique, exporter en `.gan`, rouvrir dans GanttProject.
7. **Observer une semaine** avant d'élargir.

## Ce qu'il faut observer

| Observation | Où | Seuil d'alerte |
| --- | --- | --- |
| recalcul après modification | aperçu et grille | une date qui ne bouge pas alors que la cause est nommée |
| droits | boutons visibles, réponses du service | un bouton d'écriture visible en lecture seule |
| conflits | message de révision périmée | un écrasement silencieux |
| exports | fichier produit, empreinte | un export qui ne se rouvre pas dans GanttProject |
| sauvegarde | fichier et empreinte | une sauvegarde absente ou de taille nulle |
| erreurs | journaux du serveur | une route Gantt en 500 |

## Comparaison avec la recette

L'empreinte du planning pilote doit être comparable à celle de la recette. On compare :

- le nombre de tâches, de liens et de jalons, avant et après chaque étape ;
- l'empreinte de la révision (`empreinte` du contrat) quand le même contenu est rejoué ;
- les dates de livraison annoncées, écran par écran ;
- la liste des écarts connus (I04-1 à I04-5, G09 synchrone, G13 session locale sans calcul).

Un écart qui n'est pas dans cette liste est un défaut à traiter avant d'élargir.

## Retour arrière

Le retour est le remplacement du fichier par la sauvegarde, après export des écritures
post-bascule. Il est décrit pas à pas dans
[migration-et-retour.md](migration-et-retour.md) et prouvé par cinq tests. Un retour sans
export préalable perd les écritures faites après la bascule : c'est écrit dans la
procédure, et le référent doit le savoir avant l'activation.

## Promotion par groupes

| Groupe | Périmètre | Critère de passage |
| --- | --- | --- |
| 0 | recette interne | suites vertes, manifeste réconcilié, démarrage sur copie |
| 1 | un projet, deux utilisateurs | une semaine sans incident bloquant, export rouvert |
| 2 | un service | aucune perte de données, sauvegarde restaurée une fois pour de vrai |
| 3 | portail privé | parcours vérifié depuis un poste Windows et depuis le portail |

Un groupe ne passe au suivant que si le précédent a un résultat **signé** ci-dessous.

## Suivi du lot

À remplir par l'exploitant au fil des étapes. Une ligne vide est une étape non faite.

| Étape | Date | Opérateur | Résultat | Preuve | Signature |
| --- | --- | --- | --- | --- | --- |
| sauvegarde du pilote | | | | | |
| migration | | | | | |
| droits vérifiés | | | | | |
| import d'un planning | | | | | |
| geste complet (tâche, aperçu, application) | | | | | |
| export rouvert dans GanttProject | | | | | |
| sauvegarde restaurée | | | | | |
| parcours Windows | | | | | |
| parcours portail | | | | | |
| passage au groupe suivant | | | | | |

## Limites de ce document

- Aucun déploiement, aucune activation, aucune publication n'a été effectuée.
- Aucun parcours n'a été vérifié depuis un poste Windows ni depuis le portail.
- Aucune sauvegarde de production n'a été restaurée.
- Les seuils d'alerte sont des propositions, pas des valeurs mesurées sur un pilote.
