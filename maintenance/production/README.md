# Publier une version Kiara

Le [Bureau Pilote](../../audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production) sert à qualifier le candidat. Une publication réutilise le paquet signé et le portail de cette recette. Le dossier de lot sous `D:\temp` rassemble les artefacts, les preuves et les scripts d’exécution propres à la version. Le dossier d’exécution installé sous `D:\Kiara\versions` doit être préparé avant la publication.

Depuis la racine du dépôt, l’opérateur lance une seule commande sous PowerShell 7. Le script contrôle le lot puis ouvre une seule demande d’élévation Windows si la session en a besoin.

```powershell
.\maintenance\production\Publier-Kiara.ps1 -Lot 'D:\temp\kiara-production-4044'
```

Lancez cette commande depuis la session Windows normale. Après installation, la recette WebView2 revient dans cette même session avec un profil HTTPS isolé. Le processus administrateur attend la preuve de cette recette avant de confirmer la publication.

La sortie confirme la version réellement servie et installée, ou indique le journal `publication.log` pour le diagnostic. Le déploiement reste en cours jusqu’à la vérification du portail authentifié, du client installé et du démarrage automatique. En cas d’échec après le redémarrage, le script de bascule vérifie le retour à la version précédente. Avant de relancer, comparez les versions du serveur, du poste et du démarrage automatique et lisez la dernière erreur de l’essai.

## Préparer le lot

1. Identifiez la version et le point de retour. Indiquez dans le journal de bascule ce que le candidat livre et les écarts autorisés. Utilisez des comptes fictifs ayant des droits représentatifs pour vérifier les actions réservées. Les contrôles en production doivent respecter les droits du compte authentifié.
2. Construisez le candidat et qualifiez les artefacts exacts. Vérifiez les 16 rubriques, l’accès par **Plus**, le cadran et la mise à jour après changement de couleur, sur le portail et dans WebView2 en 720p, 1080p et 1440p. Vérifiez les nouvelles fonctions dans ce périmètre. Faites une répétition du contrôle du portail authentifié avant de publier, en mode candidat. Quand le script de contrôle le prévoit, cette répétition affiche le bundle candidat avec un accès existant et effectue uniquement des lectures sur le serveur actif.
3. Rassemblez `dist-web`, `Kiara_<version>_x64-setup.exe`, `kiara-<version>.json`, `paquet-verifie.json`, `web-navigation.json` et `webview2-navigation.json` dans le même lot que `publier-production.ps1`, `activer.ps1`, `installer-poste.ps1`, `terminer-poste.ps1`, `verifier-poste.ps1`, `verifier-production.py` et `verifier-interface.cjs`. Les deux preuves de navigation consignent les trois résolutions, le nombre de rubriques directes en fenêtre partagée et l’activation d’une rubrique de **Plus**, ainsi que l’effet d’un changement de couleur. Le script d’activation de la version doit appliquer les contrôles et le retour décrits dans le journal de bascule.
4. Scellez le lot une fois ces contrôles réalisés. Le contrôle lie les preuves aux artefacts prêts à publier, vérifie les signatures contre la clé du point de retour et compare le portail candidat à celui du dossier d’exécution. Une reconstruction ou une modification impose une nouvelle qualification du périmètre concerné et un nouveau scellement.

```powershell
.\maintenance\production\Publier-Kiara.ps1 -Lot 'D:\temp\kiara-production-4044' -Sceller -Version 4.0.44 -Retour 4.0.42
.\maintenance\production\Publier-Kiara.ps1 -Lot 'D:\temp\kiara-production-4044' -Verifier
```

`-Verifier` vérifie le lot et les versions actives sans élévation ni redémarrage. `-Sceller` produit `lot-production.json` sans activer la version. Les commandes de préparation de l’installateur et du portail restent celles de [reconstruction](../../RECONSTRUIRE-FRED.md). Une fois la publication vérifiée, conservez sur le NAS le lot, les contrôles et le point de retour selon la [politique d’archivage](../../ARCHIVES-ET-PREUVES.md).

## Contrat de la recette Windows du lot

Après installation, `terminer-poste.ps1` lit l’identifiant `KIARA_PUBLICATION_SESSION_RECETTE`, dépose `poste-a-verifier-<identifiant>.json` avec la `version` servie et attend `poste-verifie-<identifiant>.json`. Le point d’entrée lance `verifier-poste.ps1 -HttpsIsole` dans la session normale et publie le résultat `version` et `ok`, après lecture de la preuve `windows-production-<version>.json`. Écrire les messages sous un nom provisoire puis les renommer pour éviter une lecture partielle. L’identifiant est propre à chaque tentative. Une réponse manquante, négative ou d’une autre version déclenche le retour par le script de la version.
