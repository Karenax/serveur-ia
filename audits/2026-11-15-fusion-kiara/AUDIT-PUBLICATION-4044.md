# Audit des bascules Kiara 4.0.44

Les reprises du 7 décembre ont mélangé trois étapes qui ont des causes d’échec différentes. La 4.0.44 pouvait être servie pendant quelques minutes alors que la vérification était encore en cours. Seule la concordance du serveur, du poste et de la preuve finale confirme une publication.

| Incident observé | Conséquence | Correction ou contrôle |
| --- | --- | --- |
| Demande Windows annulée ou lancement refusé avant élévation | Aucun redémarrage, journal inchangé | Vérifier le lot hors élévation, afficher la demande au moment de publier, distinguer son annulation d’un échec de production. |
| Une requête démarre entre la lecture de l’activité et les deux contrôles du lanceur | Arrêt avant redémarrage | Recontrôler l’inactivité avant chaque vérification et retenter en cas de requête concurrente. Le lanceur confirme encore l’inactivité avant de s’arrêter. |
| Le service Projets répond après le lanceur et la première lecture du catalogue renvoie 503 | Retour automatique malgré le démarrage du lanceur | Retenter jusqu’à trois lectures sur indisponibilité, puis comparer les identifiants, codes, titres et états du catalogue au relevé avant bascule. |
| Le contrôle exige les changements d’historique et XProji du candidat 4.0.43 | Échec d’une vérification qui ne correspond pas au périmètre 4.0.44 | Contrôler l’ouverture de l’historique existant et la lecture de ses données. Documenter les écarts de livraison avant la bascule. |
| Le contrôle exige le bouton **Nouveau projet** avec un compte aux droits limités | Faux échec sur un portail qui respecte les droits du compte | Vérifier la visibilité selon le rôle et la portée de la session en production. Recetter l’ouverture du formulaire avec un compte autorisé sur données fictives. |
| Le journal PowerShell contient le résultat du navigateur sans le détail de son échec | Cause du retour impossible à préciser depuis le journal principal | Enregistrer séparément le résultat et les erreurs, lire le code du processus et contrôler le contenu du résultat. Le navigateur n’émet sa preuve qu’une fois le contrôle et le nettoyage de la session terminés. |

Le [point d’entrée versionné](../../maintenance/production/README.md) scelle le lot, compare les artefacts distribués à ceux de la recette et vérifie le point de retour avant la demande Windows. Sous élévation, il relit les empreintes, prend un verrou commun aux publications et appelle les scripts de la version. Il vérifie ensuite le résultat de cet essai, la version servie et installée, et le démarrage automatique. Les scripts de bascule propres à la version restent responsables du retour automatique et des contrôles de production.
