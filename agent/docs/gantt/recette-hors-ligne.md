# Recette hors ligne (GAN-G13, GAN-G14)

Un planning doit pouvoir vivre sans réseau, puis rejoindre un projet partagé sans
perdre ce qui a été saisi. Cette recette dit ce qui est vérifié automatiquement et ce
qui reste à jouer sur un poste outillé.

## Ce qui est livré

| Élément | Rôle | État |
| --- | --- | --- |
| `client-qwen/gantt_local.py` | session locale : document, opérations, écriture atomique, reprise | livré, treize tests |
| `agent/web/src/lib/gantt/localSession.ts` | état de la session côté écran | livré, neuf tests |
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

- La session locale **n'ordonnance pas** les liens et ne calcule ni chaîne critique ni
  coûts : le document porte `ordonnance: false`, et aucune date locale ne doit être
  présentée comme un ordonnancement complet.
- Le cœur de calcul n'est pas empaqueté avec le relais : la recette qui compare, sur le
  corpus, les dates locales et les dates du serveur reste à faire.
- L'écran de transfert du portail ne voit **aucun fichier local** dans cette fenêtre :
  il décrit l'aperçu et les issues, mais l'ouverture du fichier passe par le client
  bureau. Aucun transfert réel n'a donc été joué ici.
- Les conflits de calendrier sont déclarés possibles (`genre: calendrier`) mais aucun
  cas réel n'a été produit : le serveur ne renvoie pas encore de conflit de ce genre.
