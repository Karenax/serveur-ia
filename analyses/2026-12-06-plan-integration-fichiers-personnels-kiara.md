# Plan d’intégration de Mes fichiers dans Kiara

6 décembre 2026 · Client Windows et web privé · Plan de réalisation

Chaque compte Kiara dispose d’un dossier personnel en lecture et en écriture sur le serveur. **Mes fichiers** permet de le gérer et **Joindre depuis Mes fichiers** permet de choisir une pièce jointe dans Conversations. Le dépôt accepte tout type de fichier. Kiara effectue un contrôle antivirus à la réception. L’assistant accède au contenu à la demande de l’utilisateur, sans analyse documentaire, indexation RAG, OCR ni génération d’embeddings au dépôt.

## 1. Dossier du compte et gestion des fichiers

- Créer le sous-dossier `donnees-clients/<identifiant-de-l’accès>/fichiers-personnels/` sous `KIARA_DATA_DIR` à la première utilisation. Le backend déduit le propriétaire de l’accès authentifié et expose uniquement ce sous-dossier. Le synchroniseur des exports du compte laisse les fichiers personnels hors de son inventaire et de ses opérations de nettoyage. [Dossiers des clients](../lanceur/DOSSIERS-CLIENTS.md) · [Architecture](../ARCHITECTURE-ACTUELLE.md)
- Conserver l’identité du dossier si le compte est renommé. Une suspension ou une révocation ferme l’accès et préserve le contenu pour la récupération. Deux accès distincts ont actuellement deux identifiants. Si un dossier doit suivre une personne sur plusieurs accès, prévoir un rattachement explicite et vérifié avant de les associer. [Habilitations Kiara](../lanceur/agent_access.py)
- Ouvrir **Mes fichiers** dans une fenêtre du Bureau Kiara depuis le lanceur ou la barre d’applications. Afficher l’arborescence et la corbeille à gauche. Le panneau de droite affiche le contenu du dossier, le quota et les états de contrôle. Le fil d’Ariane et la flèche permettent de remonter dans le chemin. Le filtre porte sur le dossier affiché. Développer une branche charge ses sous-dossiers avec la même API que la liste. Permettre le dépôt par sélection ou glisser-déposer, le téléchargement, la création de dossiers, le renommage, le déplacement, la mise à la corbeille et la restauration. En cas de doublon, proposer de remplacer ou de garder les deux. [Guide d’utilisation](../GUIDE-ASSISTANT-KIARA.md#explorer-ses-fichiers-dans-bureau-pilote)

## 2. Dépôt et téléchargement sécurisés

Tous les transferts passent par l’API privée authentifiée sur HTTPS. Le serveur vérifie les droits à chaque opération et utilise des identifiants internes pour retrouver les fichiers. Le nom affiché reste une métadonnée contrôlée. Stocker les contenus hors des répertoires servis directement par le web et rejeter les chemins qui sortent de la racine du compte, les liens et les jonctions. Appliquer des limites de taille, de stockage et de transferts simultanés par compte. [OWASP — dépôt de fichiers](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

| État du dépôt | Comportement de Kiara |
| --- | --- |
| Transfert ou contrôle en cours | Le fichier reste en zone temporaire privée, inaccessible depuis les téléchargements, les conversations et les aperçus. |
| Contrôle terminé sans menace détectée | Le serveur publie exactement les octets contrôlés. Un remplacement s’effectue d’un seul bloc, en préservant la version précédente si le transfert échoue. |
| Menace détectée | Le dépôt est rejeté. Kiara indique à l’utilisateur que le fichier a été bloqué. La console consigne la référence du dépôt et le motif. Le fichier reste inaccessible jusqu’à son élimination par la procédure de quarantaine. |
| Contrôle interrompu ou résultat indéterminé | Le fichier reste indisponible. Kiara permet une nouvelle tentative selon la cause et élimine les dépôts temporaires arrivés à expiration. |

Microsoft Defender Antivirus est le premier moteur à qualifier sur le serveur Windows. Vérifier que le compte de service peut demander une analyse ciblée et distinguer un résultat exploitable d’une erreur ou d’un délai dépassé. La vérification s’applique à tout dépôt, quelle que soit son extension. Les fichiers restent stockés comme des données. Kiara sert l’original en téléchargement, sans affichage actif dans son interface ni lancement automatique. [Microsoft — analyses Defender](https://learn.microsoft.com/en-us/defender-endpoint/command-line-arguments-microsoft-defender-antivirus)

## 3. Pièces jointes et accès sur demande

1. **Joindre depuis Mes fichiers.** Ajouter cette entrée au bouton de pièce jointe de Conversations. Le sélecteur affiche les fichiers disponibles du compte et le composeur indique ceux choisis avant l’envoi. La pièce jointe référence une version précise côté serveur. Un renommage ou un déplacement ne casse pas cette référence. La mise à la corbeille suspend l’accès jusqu’à la restauration. Le serveur bloque aussi la consultation si l’accès est révoqué ou si le fichier est signalé comme dangereux. Le composeur existant a ses propres capacités et limites de lecture. Elles s’appliquent au traitement demandé, tandis que le dépôt dans Mes fichiers accepte tout format. [Composeur](../client-qwen/attachments.js) · [Contrat des pièces jointes](../shared/kiara_shared/attachments.py)
2. **Demander à Kiara d’ouvrir un fichier.** L’utilisateur peut joindre le fichier ou le désigner dans son message, par exemple « Lis `devis.txt` dans Mes fichiers ». Le serveur résout la référence dans l’espace de ce compte et demande le choix si plusieurs fichiers correspondent. Il limite l’accès de l’assistant aux fichiers demandés pour cette action. Un format que Kiara ne sait pas lire peut rester joint et téléchargeable. L’assistant indique la limite lorsqu’une lecture est demandée.
3. **Isoler la lecture.** Traiter les formats pris en charge à la demande, dans un environnement sans réseau et aux accès limités, avec des plafonds de temps, de mémoire et de volume extrait. Garder les macros, scripts et contenus actifs inertes. Les données lues n’autorisent aucune commande, transmission ni lecture d’autres fichiers. Les droits et les appels d’outils restent contrôlés en dehors du modèle. En mode éphémère, la lecture ne crée aucune entrée d’historique ni copie durable propre à la conversation. [OWASP — injection d’instructions](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

Le premier lot de Conversations vise les conversations personnelles. Le partage d’une pièce jointe avec les membres d’un projet demande une action explicite qui indique les destinataires. L’ajout d’un fichier à une conversation personnelle ne change pas ses droits.

## 4. Sauvegarde et exploitation

Inclure les fichiers acceptés, les versions encore référencées et la corbeille dans la procédure de sauvegarde chiffrée, avec un manifeste lié aux identités et aux empreintes. La procédure actuelle de sauvegarde des comptes ne reprend pas les fichiers déposés manuellement dans ces dossiers. La restauration doit retrouver le bon propriétaire et conserver l’état d’un accès révoqué. Les dépôts temporaires et fichiers bloqués restent en dehors des sauvegardes courantes. Les journaux administratifs conservent les références, les états et les motifs utiles au diagnostic. [Sauvegardes des dossiers clients](../lanceur/DOSSIERS-CLIENTS.md#droits-suppression-et-récupération)

Fixer les quotas, la durée de conservation de la corbeille et celle des versions remplacées avant l’ouverture aux comptes. Les versions conservées et la corbeille entrent dans le quota. Une suppression définitive rend la pièce jointe indisponible dans l’historique.

## 5. Ordre des travaux et recette

| Lot | Livraison attendue | Critères de recette |
| --- | --- | --- |
| 1. Stockage et transferts | Dossier par compte, cycle du dépôt, téléchargement et quotas. | Deux comptes fictifs isolés. Dépôt d’un fichier ordinaire et d’un fichier de format inconnu. Rejet d’un fichier de test antivirus inoffensif. Dépôt inaccessible en cas de panne du scanner. Révocation effective. Un transfert interrompu ou concurrent préserve la version précédente. |
| 2. Gestion dans Kiara | Explorateur Mes fichiers sur Windows et le web privé. | Déplier et replier les branches, changer de dossier, remonter par le fil d’Ariane et filtrer le dossier courant. Vérifier la mise à jour après création, les dépôts, les déplacements et la corbeille. Contrôler les états vides, les erreurs, le clavier et le focus en 720p, 1080p et 1440p. |
| 3. Conversations | Sélecteur de pièces jointes, références de version et lecture à la demande. | Un format inconnu reste joignable et téléchargeable. Déposer un fichier ne lance aucun traitement documentaire. Une lecture demandée reste limitée au fichier désigné. Vérifier le remplacement, la suppression, la révocation et le mode éphémère. Vérifier qu’un document contenant des consignes ne peut pas déclencher une action. |
| 4. Récupération et ouverture | Sauvegarde chiffrée, restauration et essai sur profil isolé. | Restaurer les fichiers et leurs références de conversation au bon compte. Vérifier les empreintes, la corbeille et l’état des comptes suspendus ou révoqués. |

Les quatre lots forment le périmètre à qualifier avant l’ouverture aux utilisateurs. Les limites de lecture de l’assistant, le message de rejet et les résultats de restauration doivent être vérifiés pendant la recette. [Consignes UX de Kiara](../maintenance/ux-ui/README.md)

## 6. Choix de la première intégration

- **Lecture.** Kiara lit à la demande les fichiers TXT et Markdown encodés en UTF-8, jusqu’à 2 Mio par pièce jointe. Les fichiers d’autres formats restent joignables et téléchargeables. Lors d’une lecture demandée, Kiara utilise le modèle local sans outils et sans transmettre le contenu à Hermes ou à un fournisseur externe.
- **Capacité.** Le plafond initial des fichiers personnels est de 64 Mio au total sur le serveur, corbeille et versions comprises. Ce plafond réserve de la capacité au reste des données dans l’archive chiffrée existante. Les versions restent accessibles jusqu’à la suppression définitive du fichier.
- **Qualification.** La recette locale utilise des comptes fictifs, un modèle simulé et des verdicts antivirus de test. La qualification de l’analyse Defender sous le compte qui exécute Kiara reste nécessaire avant ouverture.

## 7. Recette de l’explorateur dans Bureau Pilote

Le 6 décembre 2026, le relais de **Kiara Bureau Pilote 4.0.39** et le pont WireGuard
du serveur de recette ont été mis à jour. La vérification WebView2 a couvert
l’arborescence, le filtre, le retour au dossier parent et la corbeille en 720p,
1080p et 1440p. Le relais installé a repassé le parcours en 720p. Le compte de
recette contient **Exemple explorateur → Contrats → Lire-moi.txt**.

Un fichier texte fictif a été déposé, contrôlé et relu octet pour octet par le
tunnel. L’API a refusé la consultation du dossier par un deuxième compte de recette.
Le réglage d’import XProji s’ouvre toujours dans le pilote installé. Cette recette
porte sur le pilote local et son serveur de test. [Guide d’utilisation](../GUIDE-ASSISTANT-KIARA.md#explorer-ses-fichiers-dans-bureau-pilote)
