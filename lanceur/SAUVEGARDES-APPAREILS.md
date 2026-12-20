# Sauvegardes et appareils — mode d’emploi

La console locale est disponible sur <http://127.0.0.1:8765>. Ces fonctions sont exécutées par le serveur et administrées dans les rubriques **Sauvegardes** et **Appareils**.

État vérifié au 19 décembre 2026 : serveur/Windows **4.0.70**, APK Android
**1.0.26/code 27**. Les versions citées dans les preuves finales décrivent la
livraison de leur époque.

## Sauvegardes en service

La programmation en service produit **deux sauvegardes par semaine**, lors du
passage du **jeudi à 03 h**, heure du serveur : l’archive globale
`.qwenbackup` et son compagnon Projets `.kiara-agent`. Les deux fichiers d’un
même passage forment un jeu. Le dossier de production est `D:\Kiara\Sauvegardes`
et les données du lanceur sont dans `D:\Kiara\donnees-lanceur`. Une copie
secondaire est configurée sur `\\DS218\home\Sauvegarde\Serveur IA`.

**Trois jeux au maximum** sont conservés par la rétention courante. Le dernier
point vérifié et les points de retour de restauration sont protégés en plus.
Un seul **point de retour d’installation** est conservé hors de ce décompte :
c’est la version précédente exploitable (4.0.69 pour la 4.0.70). Les points
manuels ne sont pas supprimés par la rétention automatique.

Les archives antérieures à cette formule, notamment les anciennes sauvegardes
quotidiennes conservées selon 7 jours / 4 semaines / 6 mois dans
`D:\Serveur IA\lanceur\sauvegardes`, restent lisibles comme **archives
historiques**. Elles ne sont ni recomptées dans les trois jeux ni supprimées
par la rétention courante ; les conserver ou les retirer relève d’une décision
d’archivage distincte.

Une sauvegarde initiale a été créée et déchiffrée pour vérifier son contenu.
Le modèle déjà chargé peut rester en service pendant l’opération. Les anciens
rapports `preuves/lots-0-4/production-validation.json` et
`preuves/lots-6-8/production-validation.json` contiennent les dates, tailles et
empreintes de leur livraison, sans les valeurs secrètes.

Le secret d’automatisation est protégé par Windows DPAPI, sous le compte qui
exécute le serveur. Dans **Sauvegardes**, saisir une phrase forte issue d’un
coffre distinct, puis confirmer qu’elle y est conservée. Après une perte du
poste, utiliser cette phrase pour ouvrir les archives correspondantes. Aucun
fichier de phrase en clair n’est nécessaire au fonctionnement courant.

Si un ancien fichier `phrase-recuperation.txt` subsiste, inscrire sa phrase dans
le coffre, vérifier une restauration isolée avec cette phrase depuis un autre
compte ou une autre machine, puis retirer le fichier historique. Conserver la
phrase au coffre aussi longtemps qu’une archive ou un paquet de récupération de
signatures en dépend. Le dossier des sauvegardes est accessible au compte
Windows courant, aux administrateurs et au système ; il est exclu de Git.

Pour lancer un point supplémentaire, ouvrir **Sauvegardes**, puis **Sauvegarder maintenant**. Si la phrase n’est pas saisie, le serveur utilise le secret automatique déjà enregistré. Le catalogue présente la date, la taille, le contenu, l’empreinte et la vérification. Les paramètres de planification et de conservation se modifient dans la même rubrique.

Le processus de la console serveur doit fonctionner à l’échéance. Une échéance manquée est rattrapée au redémarrage, avec un seul travail. Le lancement actuel dépend de l’ouverture d’une session Windows. La sauvegarde ne nécessite ni navigateur ni client ouvert.

## Données couvertes

Les archives contiennent les conversations et préférences synchronisées, projets, documents et originaux, mémoire, rappels, tables historiques des tâches, quotas, comptes, réglages du serveur, configuration des accès, secrets WireGuard, profils personnels disponibles et clé de signature des mises à jour Windows. La programmation est incluse ; le secret DPAPI de la machine est conservé localement et la programmation est désactivée après restauration pour permettre sa vérification.

Les brouillons et réglages qui sont restés uniquement sur un client ne sont pas présents sur le serveur. Les modèles, caches, environnements de compilation, exécutables reconstructibles et sauvegardes sont exclus. Les clés de signature Android sont récupérables dans un paquet chiffré séparé ; voir `RECUPERATION-SIGNATURES.md`.

Les anciens fichiers `.qwenbackup` restent lisibles. Le format actuel chiffre et authentifie le contenu, puis vérifie l’archive par relecture avant publication de son succès. Le traitement se fait en mémoire avec des limites : stockage applicatif global de 128 Mio, restauration SQLite de 256 Mio, archive chiffrée de 400 Mio. L’essai de huit DOCX totalisant 16 Mio a mesuré un pic de mémoire de 398 Mio ; la consommation au volume maximal n’a pas été mesurée.

## Restaurer une archive

1. Dans **Sauvegardes**, sélectionner **Vérifier / restaurer** sur un point du catalogue, ou indiquer le chemin d’une archive présente sur le serveur.
2. Saisir sa phrase si elle diffère du secret automatique, puis lancer la vérification. Lire le contenu et les effets annoncés.
3. Confirmer la restauration. Les accès et écritures sont arrêtés, ainsi que le modèle ; un point de retour est créé avant de remplacer les données.
4. Attendre le résultat. Les tâches restaurées ne reprennent pas automatiquement. Vérifier les réglages, la programmation et les appareils avant de réactiver l’accès distant et de relancer le modèle dans la console.
5. Sur les clients Windows 3.5.17 et Android 1.0.1, confirmer **Reprendre l’historique du serveur**. Une copie chiffrée de l’historique local précédent est conservée avant sa reprise. Un ancien client reçoit un refus d’écriture explicite et doit être mis à jour.

Une interruption pendant le remplacement déclenche un retour à l’état précédent avant ouverture des clients au redémarrage. Si ce retour échoue lui aussi, le serveur garde les accès bloqués. Après correction du stockage, utiliser **Réessayer le retour à l’état précédent**. Les essais couvrent une coupure réelle du processus et ce parcours de réparation.

Une révocation reste valable après restauration d’une archive ancienne. Sur un serveur d’origine différente, les appareils restaurés sont suspendus jusqu’à validation. Les essais de restauration ont utilisé des installations isolées ; aucune restauration n’a remplacé les données de production pendant cette livraison.

## Gérer les appareils

Dans **Appareils**, créer un accès **Android** ou **Windows** et renseigner son nom, son type (PC, téléphone, tablette) et son propriétaire administratif. Chaque appareil possède une identité, une clé API et un pair WireGuard distincts. Les espaces existants sont conservés ; le champ propriétaire sert au classement et ne fusionne pas les données.

Pour Android, télécharger le **profil Android** `.fred-android` dans la fiche puis l’importer dans l’application. L’APK signé se trouve dans `client-android/dist/Acces-serveur-Kiara-Android.apk`. Un EXE Windows personnel peut également être importé par Android. Les profils contiennent des accès privés ; les remettre seulement au destinataire de l’appareil.

La fiche affiche la version et le type déclarés par le client, la dernière activité authentifiée, la suspension et l’expiration. Les valeurs déclarées servent au suivi ; elles ne donnent aucun droit supplémentaire. Une dernière activité ne garantit pas que l’appareil est encore connecté.

- **Suspendre** coupe temporairement l’accès ; la réactivation conserve les clés et la date d’expiration.
- **Révoquer** ferme l’accès et ses travaux en cours, retire le pair WireGuard et conserve les données. Cette décision est durable.
- **Remplacer** révoque l’ancien accès et crée un nouvel accès. Les conversations et documents de l’ancien restent sur le serveur ; le nouvel appareil commence avec un espace distinct.
- **Archiver** retire l’appareil de la liste active, révoque son accès et conserve ses données.

Les essais vérifient également que la révocation d’un appareil laisse l’autre accès fonctionner et interrompt un flux de réponse déjà ouvert.

## Empreintes des clés d’appareil

Le registre des accès peut lier chaque empreinte de clé au serveur par HMAC,
au lieu de conserver seulement l’empreinte SHA-256 de la clé. Le pilote est
**désactivé au démarrage normal**. Après qualification de l’enrôlement sur le
serveur et le relais Windows installés, lancer le candidat avec
`KIARA_DEVICE_FINGERPRINTS_PILOT=1` et armer l’action `pilot`. L’armement dure
24 heures. La première authentification d’un appareil actif convertit
atomiquement le registre entier. Les clés des appareils et leurs identités
locales restent identiques. Une tentative invalide ou la fin du délai sans
connexion laisse le format historique.

La console locale offre un POST authentifié vers `/api/remote/fingerprints` avec
un objet JSON contenant `action`. Les scripts locaux existants peuvent obtenir
leur session via `lanceur/console_client.py` et utiliser l’origine exacte de la
console. L’action `status` indique la version du registre et l’état du pilote.

- Pour une rotation, désactiver les accès distants, lancer `rotate`, puis
  contrôler l’accès d’un appareil et la révocation d’un autre après
  réactivation. La clé serveur est renouvelée et le registre est remplacé en
  une seule écriture.
- Avant un retour au logiciel précédent, désactiver les accès distants depuis
  la console candidate et lancer `legacy`. Le registre redevient lisible avec
  les empreintes historiques, y compris les appareils créés depuis le pilote.
  Le journal de révocation est conservé.
- Si la clé HMAC ne peut plus être lue sur le même compte Windows, désactiver
  les accès distants et lancer `recover` depuis la console candidate. Le retour
  utilise la copie DPAPI indépendante des anciennes empreintes. Si le compte
  Windows ou sa protection DPAPI est indisponible, restaurer une archive
  chiffrée vérifiée sur l’installation de secours et revalider les accès. Les
  archives portables restent lisibles sur une autre machine avec leur phrase de
  récupération.

Les sauvegardes et les retours contiennent toujours le registre **portable**
avec les empreintes historiques ; ils restent lisibles par les versions
antérieures et aucune clé d’appareil n’est modifiée par la conversion.

## Versions et preuves

Livraison serveur / Windows : **4.0.70**. Android : **1.0.26**, code 27, Android 8+, ARM64 et x86_64. Les deux formats d’écran ont été vérifiés sur émulateurs Android 16 x86_64 ; les appareils ARM64 physiques restent à vérifier.

Les rapports `preuves/lots-0-4/VALIDATION.md` et `preuves/lots-6-8/VALIDATION.md`
relient les journaux, captures, mesures, tests de restauration et empreintes de
leur livraison. Le plan global et le contexte de reprise sont conservés à la
racine du projet.
