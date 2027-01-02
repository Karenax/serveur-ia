# Publier une version Kiara

## Préparer la séparation des données du lanceur

Le développement utilise par défaut `.kiara-dev/lanceur` et les ports 18765 et 18766. Le modèle de démarrage de production lit `D:\Kiara\donnees-lanceur` et utilise le port de console 8765. Le service Projets conserve son emplacement configuré.

Avant de suspendre les accès, qualifier les permissions dans la session Windows élevée qui réalisera la migration. Donner un répertoire privé neuf, voisin de la destination. Le programme construit une arborescence de témoins vides, exerce la mise en place des propriétaires et des DACL de tous les éléments à reprendre, puis les relit après propagation de l’héritage. Le lanceur peut continuer à fonctionner.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' -I -B '.\maintenance\production\prepare_launcher_data.py' 'D:\Serveur IA\lanceur' 'D:\Kiara\donnees-lanceur' --qualifier-permissions 'D:\Kiara\qualification-permissions-lanceur'
```

Le résultat de la qualification doit indiquer `permissions_verifiees`. Les compteurs `dacl_verifiees` et `proprietaires_verifies` doivent correspondre à la somme de `fichiers_vides` et `dossiers`. Si l’arborescence change pendant le contrôle, le diagnostic donne les compteurs d’ajouts et de retraits et jusqu’à huit chemins relatifs. Requalifier dans un répertoire neuf après stabilisation des éléments signalés. Les journaux SQLite présents sont inclus dans le contrôle.

Pour une migration avec élévation, vérifier aussi `privilege_restauration_actif` et `temoin_systeme_verifie`. Ce dernier contrôle attribue réellement un témoin au propriétaire SYSTEM et lui rend son propriétaire initial. Le processus active `SeRestorePrivilege` pour la restitution du propriétaire quand Windows l’a accordé au jeton. En cas de refus, le diagnostic indique le chemin relatif et le SID attendu. [Privilèges du jeton Windows](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-adjusttokenprivileges) · [Restitution du propriétaire Windows](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow)

Pendant le service, un amorçage facultatif peut précopier les EXE finalisés du répertoire `installateurs`, les EXE des clients, leur retour actif et les archives finalisées `.qwenbackup` et `.kiara-agent` du dossier `sauvegardes`. Le cache doit être neuf, voisin de la destination sur le même volume.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' -I -B '.\maintenance\production\prepare_launcher_data.py' 'D:\Serveur IA\lanceur' 'D:\Kiara\donnees-lanceur' --amorcer 'D:\Kiara\amorcage-lanceur'
```

Pendant le créneau de migration convenu, suspendre les nouveaux accès et arrêter le lanceur et ses processus d’écriture. Conserver une sauvegarde récupérable et les deux scripts de démarrage actuels. Depuis le projet, avec l’identité Windows qui possède les données, lancer la copie hors ligne vers un répertoire neuf.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' -I -B '.\maintenance\production\prepare_launcher_data.py' 'D:\Serveur IA\lanceur' 'D:\Kiara\donnees-lanceur'
```

Si un cache a été préparé, ajouter `--depuis-amorcage 'D:\Kiara\amorcage-lanceur'` à cette commande. Le programme déplace les fichiers précopiés dont l’empreinte correspond. Il reprend à la source tout fichier absent, modifié ou altéré. Après validation, retirer le cache temporaire, qui peut encore contenir des versions périmées.

Le programme compare les empreintes SHA-256, ouvre les bases SQLite copiées et revérifie la source avant de publier le répertoire préparé. Sous Windows, il remet les propriétaires et les DACL protégées, reprend les règles explicites et réapplique l’héritage depuis les répertoires préparés. Le cache élevé réserve la lecture des profils aux Administrateurs et à SYSTEM. Le programme contrôle les identités de processus enregistrées pour le lanceur, le superviseur et le modèle de la session. Il adapte les chemins des réglages JSON de premier niveau, de `sessions/<session>/state.json` et de `strata.json` pour rouvrir les configurations et journaux depuis la copie. Les historiques et les références aux moteurs externes gardent leur contenu.

La copie conserve les clés pour le même compte Windows, les sous-dossiers vides et le retour client référencé par `retour-client.json`. Les anciennes installations utilisent aussi le dossier `clients-retour` par défaut. Les autres retours client restent à leur emplacement d’origine.

Le préparateur compare les PID et dates de création du superviseur Hermes, de la passerelle native et des processus déclarés dans les profils. Un processus encore actif bloque le passage hors ligne. Hermes recrée ses registres de processus et sa jonction vers les dépendances épinglées au démarrage depuis la nouvelle racine. Les mémoires, conversations et configurations personnelles sont reprises. Toute autre redirection ou erreur de lecture dans les données à reprendre interrompt la préparation.

Après vérification de la copie, préparer le même [démarrage](Demarrer-Production.ps1) dans le répertoire de la version et dans celui de son retour, aux côtés de leur propre `Start-Interface-Qwen.ps1`. Pendant la maintenance, vérifier les accès privés, le catalogue Projets, les historiques et les médias avec chaque version avant d’autoriser de nouvelles écritures. En cas d’échec avant réouverture, remettre les scripts conservés et l’ancienne racine. Après réouverture, les deux versions doivent utiliser les données les plus récentes. Conserver l’original jusqu’à validation de la récupération.

Après la 4.0.53, copier le `build-manifest.json` produit par `maintenance/package_server.py` dans le lot sous le nom `build-manifest-serveur.json`. Pour chaque surface, préparer sa commande de recette habituelle avec l’adresse du **serveur candidat isolé**, son profil et un nouveau chemin de preuve. Lancer cette commande avec le vérificateur ci-dessous. `$runtimeRecette` est le répertoire d’exécution du candidat et `$donneesRecette` celui du lanceur isolé. `$commandeRecette` contient l’exécutable de recette et `$argumentsRecette` ses arguments habituels, dont le chemin de sortie de la preuve.

```powershell
& '.\toolchain\build-python\Scripts\python.exe' -I -B '.\maintenance\verify_server_runtime.py' `
    $runtimeRecette "$lot/build-manifest-serveur.json" --data $donneesRecette `
    --qualify "$lot/web-navigation.json" --recipe $commandeRecette @argumentsRecette
```

Répéter pour WebView2 avec `webview2-navigation.json` et la commande de cette surface. Le vérificateur compare les sources, la wheel Kiara et les deux Python avant et après chaque parcours. Il ajoute les quatre empreintes au champ `serveur_qualifie` uniquement après le succès de la recette. Le scellement et la relecture sous verrou confrontent les deux preuves au répertoire prêt à démarrer, aux réglages de production et aux imports effectifs du lanceur et du service Projets. Ils contrôlent aussi les caches Python présents contre leurs sources. Les données métier et les dépendances tierces des environnements Python gardent leurs propres procédures de qualification.

Le [Bureau Pilote](../../audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production) sert à qualifier le candidat. Une publication réutilise le paquet signé et le portail de cette recette. Sur le poste Fred, préparez le lot avec ses artefacts, preuves et scripts dans `D:\Serveur IA\installation-kiara\lots\<version>`. Préparez le dossier d’exécution du candidat dans `D:\Serveur IA\installation-kiara\versions\<version>`. `D:\Kiara` est réservé au logiciel installé et à ses données de production.

Depuis la racine du dépôt, utilisez PowerShell 7 et indiquez le dossier du lot qualifié pour cette publication. Le script contrôle le lot puis ouvre une seule demande d’élévation Windows si la session en a besoin.

```powershell
.\maintenance\production\Publier-Kiara.ps1 -Lot (Read-Host 'Chemin complet du lot qualifié')
```

Lancez cette commande depuis la session Windows normale. Après installation, la recette WebView2 revient dans cette même session avec un profil HTTPS isolé. Le processus administrateur attend la preuve de cette recette avant de confirmer la publication.

La sortie confirme la version réellement servie et installée, ou indique le journal `publication.log` pour le diagnostic. Le déploiement reste en cours jusqu’à la vérification du portail authentifié, du client installé et du démarrage automatique. En cas d’échec après le redémarrage, le script de bascule vérifie le retour à la version précédente. Avant de relancer, comparez les versions du serveur, du poste et du démarrage automatique et lisez la dernière erreur de l’essai.

### Préparer le réseau des versions 4.0.52 et 4.0.53

Les deux versions installées cherchent le pont dans `client-qwen` à côté du répertoire des données. Elles lancent les scripts du pare-feu et du réseau local depuis ce répertoire de données. Le contrôle compare les deux installations et l’ancienne racine aux empreintes qualifiées. Il signale les fichiers divergents et les DLL ajoutées à côté du pont.

Depuis la racine du projet, établir l’inventaire puis préparer le pont. Cette phase peut être exécutée pendant que le lanceur utilise encore l’ancienne racine.

```powershell
$python = (Resolve-Path '.\Strata-src\.venv\Scripts\python.exe').Path
$controle = (Resolve-Path '.\maintenance\production\launcher_network_compat.py').Path
$racines = @('D:\Kiara\versions', 'D:\Serveur IA\lanceur', 'D:\Kiara\donnees-lanceur')
& $python -I -B $controle @racines
& $python -I -B $controle @racines --installer pont
```

Le pont attendu est `D:\Kiara\client-qwen\wireguard-bridge-4039.exe`. Son SHA‑256 est `1eaffd4cca049e2a280610fcd77aaf3b9385205f87ecbdd83f1d52b0d156528a`. Le dossier et le programme sont contrôlés en écriture. Une installation interrompue peut être reprise avec la même commande.

Après la préparation hors ligne des données et avant le redémarrage, installer les deux scripts puis contrôler les trois fichiers.

```powershell
& $python -I -B $controle @racines --installer aides
& $python -I -B $controle @racines --verifier-cible
```

`donnees-lanceur\Autoriser-WireGuard.ps1` reçoit le script corrigé qui reconnaît les deux noms distribués dans le dossier `client-qwen` attendu. `donnees-lanceur\Configurer-Qwen-LAN.ps1` reçoit le script LAN des versions qualifiées. Le lanceur de développement charge `Configurer-Reseau-Kiara.ps1` depuis son code et conserve `qwen-lan-action.json` dans son dossier de données actif. Chaque fichier conserve son propre contrôle de propriétaire et d’écriture. Sur le poste Fred, le contrôle du répertoire de données accepte aussi son ancien propriétaire lorsque son SID correspond à celui de la source, reste intraduisible sur ce poste hors domaine et appartient à un autre domaine de comptes que le SAM local. La DACL doit être protégée et réserver l’écriture effective à Fred, aux administrateurs et à SYSTEM.

Le contrôle des fichiers et la règle de pare-feu constituent deux opérations distinctes. Dans le créneau autorisé, vérifier que la règle UDP existante désigne le chemin absolu du pont réellement démarré. Un changement de cible doit préserver les autres paramètres de cette règle. Consigner le chemin précédent pour le retour.

## Mettre les demandes en attente

1. Vérifiez le lot avec `-Verifier`, puis lancez la publication depuis la session Windows normale. Fermez le client Windows du poste à mettre à jour après avoir enregistré la saisie en cours.
2. Si `/api/remote` présente l’état `publication`, laissez les utilisateurs garder les onglets Projet ouverts. Le script contrôle la configuration avec `-VerifierBascule`. `-Redemarrer` met alors les nouvelles demandes en attente et laisse jusqu’à 60 secondes aux requêtes admises et à la sauvegarde en cours pour se terminer. Si elles occupent encore le serveur, la bascule s’arrête avant le redémarrage et les demandes reprennent. Relancez la bascule après la fin des opérations en cours.
3. Le lanceur rouvre les demandes après ses contrôles de redémarrage. Vérifiez ensuite le portail authentifié, le Bureau Windows installé, le canal signé et le démarrage automatique. Sur les postes utilisateurs, ouvrez **Réglages → Mises à jour** pour installer la version signée après avoir enregistré le travail en cours.

Sur un lanceur qui ne présente pas l’état `publication`, planifiez un créneau sans requête. Le lot signé 4.0.48, préparé avant ce changement, a suivi ce parcours depuis la 4.0.47. La mise en attente automatique s’appliquera après installation d’une version qui intègre le mécanisme côté lanceur et côté Bureau.

Les nouvelles requêtes reçoivent HTTP `503` avec `X-Kiara-Publication: waiting` et `Retry-After`. Cet en-tête garantit que la passerelle n’a pas transmis la requête. Les écrans Projet du Bureau Windows et du portail conservent la demande dans l’onglet ouvert jusqu’à quatre minutes. Ils la reprennent dès que le serveur accepte de nouveau les demandes. Une erreur de transport pendant l’envoi d’une écriture demande une vérification du résultat avant un nouvel envoi. Les sessions du portail restent valides jusqu’à leur expiration, leur révocation ou la déconnexion.

En cas d’arrêt imprévu de la commande, la mise en attente expire au bout de cinq minutes. Une sauvegarde qui a déjà démarré conserve la priorité. Les sauvegardes suivantes attendent la fin de la bascule.

## Navigateur Windows à la demande en 4.0.81

Construire le client sans `-WithBrowser`. Suivre [la procédure du navigateur](../../client-tauri/README.md) pour préparer le complément. Placer `browser-1260.tar.xz` dans le lot et dans `D:\Kiara\donnees-lanceur\installateurs` avant la bascule. Conserver cette archive tant que des clients utilisent la révision 1260. Le relais vérifie son empreinte avant extraction.

| Fichier | Octets | SHA-256 |
| --- | ---: | --- |
| Kiara_4.0.81_x64-setup.exe | 247 350 891 | `71fb365e43ae38d7fe351b4bca5fd8fe1c63672c56cdc9f795fd615ba80efae4` |
| browser-1260.tar.xz | 145 499 460 | `583bc9e5b1fdde8de17ec0d43f0c55c65faca646e3b8b278bc8670538c5af1c0` |

Vérifier le téléchargement authentifié par les deux transports du Bureau et la réouverture depuis le cache. Tester séparément la sortie Internet du navigateur. Après une coupure WireGuard, aucune page ne doit repartir par la connexion directe sans action de l’utilisateur. Vérifier que la règle UDP 51820 désigne le pont de la version active, y compris au retour sur `4.0.80-sans-hermes`.

## Préparer le lot

1. Identifiez la version et le point de retour. Indiquez dans le journal de bascule ce que le candidat livre et les écarts autorisés. Utilisez des comptes fictifs ayant des droits représentatifs pour vérifier les actions réservées. Les contrôles en production doivent respecter les droits du compte authentifié.
2. Construisez le candidat et qualifiez les artefacts exacts. Ouvrez les cinq rubriques de Projet et toutes leurs vues (24 de la 4.0.52 à la 4.0.80, 23 en 4.0.81 où « Jalons » redirige vers « Tâches »), puis vérifiez que les 16 anciennes adresses ouvrent les vues attendues, y compris Tâches et Atelier. En 720p, 1080p et 1440p, contrôlez **Plus** dans Planning côte à côte, y compris l’ouverture d’une vue et le retour du focus avec Échap. Dans **Réglages → Apparence**, ouvrez **Personnaliser les couleurs** et vérifiez que le cadran réagit à un changement de couleur. Faites ces contrôles sur le portail et dans WebView2. Répétez le contrôle sur le portail authentifié en mode candidat avant de publier. Ce mode affiche le bundle préparé et se limite aux lectures sur le serveur actif.
3. Rassemblez `dist-web`, `Kiara_<version>_x64-setup.exe`, `kiara-<version>.json`, `paquet-verifie.json`, `web-navigation.json` et `webview2-navigation.json` avec `publier-production.ps1`, `activer.ps1`, `installer-poste.ps1`, `terminer-poste.ps1`, `verifier-poste.ps1`, `verifier-production.py` et `verifier-interface.cjs`. Depuis la 4.0.52, ajoutez `recette-reunions.cjs`, `recette-citations.cjs` et `recette-dossier.cjs`. Les preuves au format 2 consignent les vues et les accès historiques effectivement ouverts, les contrôles de **Plus** aux trois résolutions, ainsi que l’effet du changement de couleur. Les lots antérieurs définissent leur preuve sur les 16 rubriques d’origine. Le script d’activation configure la tâche de démarrage sur le dossier d’exécution du candidat dans le projet et applique le retour décrit dans le journal de bascule.
4. Scellez le lot une fois ces contrôles réalisés. Le contrôle lie les preuves aux artefacts prêts à publier, vérifie les signatures contre la clé du point de retour et compare le portail candidat à celui du dossier d’exécution. Une reconstruction ou une modification impose une nouvelle qualification du périmètre concerné et un nouveau scellement.

```powershell
.\maintenance\production\Publier-Kiara.ps1 -Lot '.\installation-kiara\lots\4.0.44' -Sceller -Version 4.0.44 -Retour 4.0.42
.\maintenance\production\Publier-Kiara.ps1 -Lot '.\installation-kiara\lots\4.0.44' -Verifier
```

`-Verifier` vérifie le lot et les versions actives sans élévation ni redémarrage. `-Sceller` produit `lot-production.json` sans activer la version. Les commandes de préparation de l’installateur et du portail restent celles de [reconstruction](../../RECONSTRUIRE-FRED.md). Une fois la publication vérifiée, archivez les éléments nécessaires à l’installation et au retour arrière selon la [politique d’archivage](../../ARCHIVES-ET-PREUVES.md). Les captures et les rapports de contrôle restent dans le lot temporaire jusqu’à la fin de la vérification.

## Contrat de la recette Windows du lot

Après installation, `terminer-poste.ps1` lit l’identifiant `KIARA_PUBLICATION_SESSION_RECETTE`, dépose `poste-a-verifier-<identifiant>.json` avec la `version` servie et attend `poste-verifie-<identifiant>.json`. Le point d’entrée lance `verifier-poste.ps1 -HttpsIsole` dans la session normale et publie le résultat `version` et `ok`, après lecture de la preuve `windows-production-<version>.json`. Écrire les messages sous un nom provisoire puis les renommer pour éviter une lecture partielle. L’identifiant est propre à chaque tentative. Une réponse manquante, négative ou d’une autre version déclenche le retour par le script de la version.
