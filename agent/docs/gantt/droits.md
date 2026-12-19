# Droits, portée et aperçus (GAN-B07)

Un opérateur ne déclare jamais ses privilèges : il les reçoit du service Projets
(`agent/backend/app/services/project_operator.py`) et le module Gantt les applique.
Ce fichier décrit la matrice, la portée, les jetons d'aperçu, le rattachement des
références et le masquage des champs financiers.

## Droits hérités du service Projets

Un opérateur porte un rôle (`owner`, `editor`, `reader`) et, s'il est borné, une
**portée** de projets (`project_ids`). Rien n'est propre au Gantt : la matrice
ci-dessous dérive des mêmes rôles, sans exception ni rôle supplémentaire.

| Faculté | Propriétaire | Éditeur | Lecteur | Effet |
| --- | --- | --- | --- | --- |
| `lecture` | oui | oui | oui | Lire le planning, les tâches, les liens, les calendriers |
| `simulation` | oui | oui | oui | Calculer un aperçu, émettre et vérifier un jeton |
| `ecriture` | oui | oui | non | Appliquer une commande, changer la révision |
| `couts` | oui | non | non | Voir les champs financiers d'une projection |
| `exports` | oui | oui | oui | Exporter et imprimer ce qui est déjà lisible |
| `partage` | oui | non | non | Modifier les membres et les droits du projet |

L'ordre des contrôles est fixe : **portée d'abord, rôle ensuite**. Un projet hors
portée répond 404 « Projet introuvable », jamais 403 : un opérateur borné
n'apprend pas l'existence d'un projet qu'il ne voit pas. Un projet dans la portée
mais sans la faculté répond 403 avec un motif métier.

Les modules qui administrent les référentiels (`require_reference_write`) restent
réservés au propriétaire **non borné** ; le Gantt n'ouvre aucune dérogation sur ce
point. Un partage réel (ajout de membres) n'est pas encore implémenté : la faculté
`partage` existe pour que la route ne puisse pas être ouverte par erreur plus tard.

## Jetons d'aperçu

Un aperçu coûte un calcul complet. Pour qu'une application ne puisse pas rejouer un
aperçu calculé sur d'autres données, l'aperçu rend un jeton opaque signé, en plus du
condensat et de la version de moteur déjà portés par la commande.

| Élément | Valeur |
| --- | --- |
| Format | `corps.signature`, base64url sans remplissage |
| Version | `kga1` |
| Contenu signé | projet, opérateur, révision, condensat, version de moteur, expiration |
| Signature | HMAC-SHA256 sur `kga1.corps` |
| Durée | 900 s par défaut, 1 s à 24 h, jamais au-delà |
| Secret | `AGENT_GANTT_PREVIEW_SECRET`, 32 caractères minimum ; à défaut, secret éphémère du processus |

Le lanceur Projets démarre un seul processus et écarte les variables `AGENT_*`
héritées, dont `AGENT_GANTT_PREVIEW_SECRET`. Dans ce profil, un redémarrage renouvelle
le secret éphémère. Relancez la simulation pour obtenir un nouveau jeton après un
redémarrage ou après les 15 minutes de validité par défaut.

Un démarrage autonome peut injecter un secret dédié par le mécanisme de configuration
protégé de son superviseur. Avec la même clé, le jeton reste valide jusqu’à son
expiration si le projet, l’opérateur, la révision, le condensat et le moteur
correspondent toujours. Une rotation de la clé invalide les jetons émis
précédemment.

| Situation | Réponse | Motif |
| --- | --- | --- |
| Signature fausse, format ou version inconnus | 403 | « Jeton d'aperçu invalide » |
| Jeton d'un autre projet | 403 | « rattaché à un autre projet » |
| Jeton d'un autre opérateur | 403 | « émis pour un autre opérateur » |
| Projet hors portée de l'opérateur | 404 | « Projet introuvable » |
| Jeton expiré | 410 | « Aperçu expiré, relancez la simulation » |
| Révision, condensat ou version de moteur différents | 409 | Le planning ou le moteur a changé |

Un jeton ne donne **aucun** droit : `verifier_application` exige la faculté
d'écriture au moment de l'application. Un éditeur qui devient lecteur entre la
simulation et l'application garde un jeton valide et reçoit malgré tout 403 ; un
opérateur qui change de projet reçoit 404. Le jeton lie donc l'aperçu à un projet et
à un opérateur, il ne remplace pas le contrôle de rôle.

## Références d'objets

Toute référence d'objet (tâche, lien, ressource, affectation, calendrier, jalon,
baseline, import, aperçu) est construite avec son projet : `reference(project_id,
genre=..., identifiant=...)`. Une référence d'un autre projet, ou d'un autre genre que
celui attendu, est introuvable (404) dans le projet consulté — jamais « interdite »,
ce qui confirmerait son existence. Un genre inconnu ou un identifiant vide est une
erreur de programmation (`ValueError`), pas une réponse HTTP.

## Champs financiers

Une projection destinée à un opérateur sans la faculté `couts` est filtrée en
profondeur, sans inventer de zéro :

| Retiré | Conservé |
| --- | --- |
| `cout`, `couts`, `cout_fixe`, `cout_horaire`, `cout_unitaire` | `budget_hours` — charge en heures, engagement opérationnel |
| `taux_horaire`, `tarif`, `prix` | `charge`, `heures`, `duree_jours` |
| `montant`, `montants`, `devise`, `budget`, `budget_financier` | Textes, alertes et messages, jamais réécrits |

Le filtre s'applique aux dictionnaires imbriqués et aux listes ; il ne modifie pas
l'objet reçu. Le masquage n'est pas un contrôle d'accès : il vient toujours après
`require_lecture` sur le projet concerné, et une route qui oublie ce contrôle reste
fautive même si elle filtre.

## Vérifications

`agent/tests/test_gantt_access.py` couvre la matrice des trois rôles, la portée sur
deux projets, les drapeaux d'affichage, les six refus du jeton (autre projet, autre
opérateur, hors portée, expiré, révision, condensat, moteur, falsifié, malformé), le
changement de rôle entre simulation et application, le masquage des coûts imbriqués
et le rattachement des références.

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/test_gantt_access.py -q
```

## Points ouverts

1. **Routes non branchées.** Les fonctions ci-dessus ne sont appelées par aucun
   routeur Gantt : le branchement viendra avec le moteur, sans changer les signatures.
2. **Partage non implémenté.** La faculté `partage` protège une opération qui reste
   à écrire ; aucun écran ne la propose aujourd'hui.
3. **Coûts non projetés.** Le contrat de calcul ne transporte pas encore de montants :
   le filtre est prêt et testé sur des charges fictives, il n'a rien à masquer tant
   que le moteur n'écrit pas de coûts.
4. **Révocation.** Un jeton vit au plus 24 h et rien ne le révoque avant son
   expiration ; une déconnexion ne l'annule pas. À traiter avec l'authentification
   des routes, hors de cette carte.
