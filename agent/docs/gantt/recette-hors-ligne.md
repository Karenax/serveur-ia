# Recette hors ligne (GAN-G13, GAN-G14)

Un planning doit pouvoir vivre sans réseau, puis rejoindre un projet partagé sans
perdre ce qui a été saisi. Cette recette dit ce qui est vérifié automatiquement et ce
qui reste à jouer sur un poste outillé.

## Ce qui est livré

| Élément | Rôle | État |
| --- | --- | --- |
| `client-qwen/gantt_local.py` | session locale : document, opérations, écriture atomique, reprise | [tests de session](../../../client-qwen/test_gantt_local.py) |
| `client-qwen/gantt_moteur.py` | moteur du serveur embarqué dans le relais, repli nommé s'il manque | livré, sonde PyInstaller gelée |
| `client-qwen/gantt_routes.py` | [routes locales](../../../client-qwen/gantt_routes.py) sous `/client/gantt/local/*`, dont la liste, les échanges .gan et l’atelier | [tests des routes](../../../client-qwen/test_gantt_routes.py) |
| `client-qwen/planning_local.{html,css,js}` et `planning_local_page.py` | écran du planning hors ligne, sur l'origine locale du relais | livré, 5 tests de page et 10 tests d'écran |
| `agent/web/src/lib/gantt/localSession.ts` | état de la session côté portail | livré, neuf tests |
| `agent/web/src/components/gantt/LocalProjectTransfer.tsx` | transfert vers un projet partagé, conflits et issues | livré, onze tests |

## Ce que vérifient les tests automatiques

**Session locale (Python).**

1. document neuf écrit puis relu ;
2. création puis modification, fin recalculée en jours ouvrés ;
3. jour férié qui décale la fin ;
4. lien accepté, boucle refusée ;
5. clé doublon et tâche inconnue refusées ;
6. opération inconnue refusée sans rien changer ;
7. copie `.avant` laissée à l'enregistrement ;
8. modification externe qui bloque puis se confirme ;
9. enregistrement sous un autre fichier ;
10. reprise du document principal, puis de la copie de secours ;
11. document illisible ou d'un autre format refusé ;
12. document qui se dit non ordonnancé.

**Transfert (écran).**

1. identité du fichier local affichée ;
2. transfert refusé sans fichier local ;
3. aperçu obligatoire avant application ;
4. aperçu d'un autre projet invalidé ;
5. aperçu invalidé si le droit d'écriture manque ;
6. application sans conflit ;
7. une issue par conflit, sinon application bloquée ;
8. seules les issues prévues sont proposées ;
9. avertissements de l'aperçu affichés ;
10. brouillon local récupérable après échec ;
11. changement de projet par la liste.

## L'écran du planning hors ligne

L'écran vit sur l'origine locale du relais, à la même porte que les autres routes
`/client/*` : aucune clé, aucun port, aucune surface nouvelle. Il s'ouvre par le bouton
« Planning hors ligne » de l'en-tête du projet, à côté de « Discuter du projet ». Le
choix d'origine laissé ouvert par `parite.md` est donc tranché : le relais, puisque c'est
lui qui tient la session et qui porte le moteur.

Ce qu'il permet : lister et ouvrir un planning du poste, en créer un, voir ses tâches
avec leurs dates calculées, changer une durée et voir les dates proposées avant de
l'appliquer, ajouter une tâche, relier deux tâches, supprimer une tâche après
confirmation, enregistrer en gardant ou non la version précédente. Les messages disent
toujours si la modification est en mémoire ou enregistrée.

Recette navigateur du 25 novembre 2026 (`toolchain/preuve-g13/`, hors dépôt), sur un
serveur qui monte la page réelle et les vraies routes : onze champs tous nommés par un
libellé, trois tâches affichées avec les dates du moteur, simulation puis application
d'une durée, création d'une tâche, création d'un lien, suppression après confirmation,
enregistrement confirmé, aucune erreur de console, aucun débordement horizontal en
1280 × 720, 1920 × 1080 et 2560 × 1440. Les captures sont prises aux trois tailles.

## Ce qui se vérifie à la main

1. **Réseau coupé avant lancement.** Démarrer le poste sans réseau, créer un
   planning local, ajouter trois tâches et un lien, enregistrer, rouvrir.
2. **Fermeture brutale.** Tuer le processus pendant une écriture : au redémarrage, le
   document principal ou la copie `.avant` doit être proposé, jamais un fichier vide.
3. **Modification externe.** Modifier le fichier JSON avec un éditeur pendant que la
   session est ouverte, puis enregistrer : l'écran doit demander une confirmation.
4. **Réouverture dans GanttProject.** Ouvrir le fichier produit : les dates doivent
   correspondre à ce que Kiara affiche, à la tolérance des jours ouvrés près.
5. **Transfert.** Éditer le même fichier hors ligne, modifier la même tâche dans le
   portail, reconnecter, demander l'aperçu : le conflit doit être nommé et recevoir une
   issue. Après application, réexporter et vérifier la révision.
6. **Droit retiré.** Préparer un aperçu de transfert, retirer le droit d'écriture, puis
   appliquer : l'application doit être refusée et le brouillon local rester lisible.

## Limites dites

- Sans moteur embarqué, la session locale ne calcule pas les liens : le document porte
  `ordonnance: false` et l'écran le dit. Avec le moteur, chaîne critique et coûts restent
  au serveur : aucune date locale n'est présentée comme un ordonnancement complet.
- La recette navigateur parle à un serveur de recette qui monte la page et les routes
  réelles, pas au relais empaqueté : le paquetage est vérifié par la sonde PyInstaller et
  par l'auto-test du relais, pas par un parcours dans l'application installée.
- L'écran ne se recharge pas quand le fichier change en dehors : c'est l'enregistrement
  qui demande la confirmation, et l'avertissement apparaît alors.
- L'écran de transfert du portail ne voit **aucun fichier local** dans cette fenêtre :
  il décrit l'aperçu et les issues, mais l'ouverture du fichier passe par le client
  bureau. Aucun transfert réel n'a donc été joué ici.
- Les conflits de calendrier sont déclarés possibles (`genre: calendrier`) mais aucun
  cas réel n'a été produit : le serveur ne renvoie pas encore de conflit de ce genre.

## Mise à jour du 26 novembre 2026 — refonte de l'éditeur

La refonte de l'éditeur (branche `kiara/refonte-gantt-lots-0-2`) ne modifie pas la
session locale ni le transfert : `LocalProjectTransfer` et `localSession` sont inchangés
et leurs tests restent verts (360 tests web au total). Le parcours « hors ligne » du
§ « Ce qui se vérifie à la main » reste à rejouer sur un profil fictif avec le nouvel
éditeur, notamment : créer/modifier hors ligne, fermer, rouvrir, rattacher via
**Transfert local**, vérifier le rapprochement et l'aperçu avant application.

## Requalification après correction sur le 0753

Dans le client Windows sur profil fictif, l’écran hors ligne montre le **30/11/2026**
pour la tâche de trois jours après fermeture et réouverture du `.gan`. La date de fin
affichée provient de l’ordonnancement du fichier relu. La copie a été exportée et
rattachée depuis la fiche projet sur un portail HTTPS de recette authentifié.

Le format `.gan` ne contient pas de révision Kiara commune au fichier et au projet.
Le transfert signale les valeurs différentes comme **Conflits possibles** et demande
de garder le projet ou de reprendre le fichier pour chaque modification concernée.
Le remplacement d’une dépendance est traité en un seul choix. Le calcul et la
confirmation de l’aperçu restent requis avant l’écriture.
