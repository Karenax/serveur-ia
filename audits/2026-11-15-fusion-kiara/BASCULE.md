# Bascule de Kiara et retour arrière

## Livraison 4.0.81 du Bureau et du portail

Le 2 janvier 2027 à 16 h 07, la publication 4.0.81 a été vérifiée sur le serveur, le portail privé, le canal signé et le Bureau Windows installé. La tâche d’ouverture de session et la règle WireGuard UDP 51820 désignent la 4.0.81. Le retour immédiat est la 4.0.80 du répertoire `4.0.80-sans-hermes`, avec ses binaires Windows. Au retour, rétablir aussi le chemin du pont dans la règle UDP. Le Bureau Pilote reste inchangé.

Après bascule, le portail authentifié et le client Windows installé ont chacun ouvert les 23 vues et les 16 anciennes adresses. Les contrôles de Planning, du menu Plus et du cadran ont réussi aux trois résolutions. Les deux interfaces ont présenté le même bundle SHA-256 `8d6b361f7dfba78a3f9d7b6ad4d9d863e616e1a2c19be65f1b8fbce30e1d97af`. Basalt est resté chargé et EG2 est prêt sur la Quadro P2200. Le reçu local se trouve dans `installation-kiara/lots/4.0.81/publication-reussie.json`.

Le téléchargement authentifié du complément par HTTPS via Cloudflare a renvoyé HTTP 200 et l’empreinte attendue. Avec le Bureau en HTTPS, le relais installé a ouvert une page en direct puis via WireGuard. Le partage a été révoqué lors du changement de connexion. La réouverture a conservé WireGuard et le retour explicite en direct a réussi.

Avec le Bureau connecté en WireGuard depuis le serveur lui-même, le téléchargement a réussi sur la route locale choisie par Kiara. Sur deux profils de test vierges, le premier passage de la navigation directe à WireGuard après installation du complément a échoué au contrôle du proxy. La réouverture testée sur le second profil a permis la navigation par le tunnel. Le téléchargement en forçant l’adresse publique depuis le serveur a échoué. Le trajet depuis un poste extérieur reste à confirmer.

Le client Windows passe de 244 751 522 à 247 350 891 octets. [Navigateur](../../GUIDE-ASSISTANT-KIARA.md#naviguer-avec-kiara-sur-windows) installe le complément Chromium 1260, Node et Playwright à la première ouverture. La [procédure de publication](../../maintenance/production/README.md#navigateur-windows-à-la-demande-en-4081) donne les deux empreintes et le chemin de distribution.

Le serveur reprend les modules de production Projets, Basalt et EG2 de la 4.0.80 sans Hermes. Le périmètre comprend le Bureau partagé recompilé, le canal de mise à jour, la livraison du complément, la bibliothèque partagée et le pont WireGuard. Le manifeste serveur a pour SHA-256 `de0377abf6c5ef5d5f6995a85fb7ee8dabea7b7f05ea01c8e3dd5381b95ef624`. Le lot ne promeut pas l’ensemble des changements serveur du dépôt.

Les contrôles du portail et de WebView2 en profil isolé ont couvert les cinq rubriques, 23 vues et les 16 anciennes adresses. L’ancienne adresse Jalons ouvre Tâches. Planning présente trois accès directs et le menu Plus. Le menu et le cadran d’Apparence ont été testés en 720p, 1080p et 1440p. Les 101 contrôles de cloisonnement sur trois comptes fictifs ont réussi. Le portail candidat authentifié a été testé en lecture seule. La recette WebView2 utilise un pont de test. Un essai séparé du relais compilé a confirmé le téléchargement unique du complément et l’absence de repli direct après coupure du tunnel local.

## Livraison 4.0.80 du Bureau et du portail

Le 1er janvier 2027 à 15 h 10, le serveur, le portail privé, le Bureau Windows installé, le canal signé et le démarrage automatique ont été vérifiés en 4.0.80. Le point de retour immédiat est la 4.0.77. Le candidat reprend la 4.0.77 avec les correctifs locaux du serveur et la suppression du délai de cinq minutes de **Mes fichiers** (commit `7ca182e`). La 4.0.78 est restée candidate et la 4.0.79 est installée dans le Bureau Pilote.

Le dépôt utilise une seule requête. En HTTPS, Cloudflare a refusé une taille annoncée de 680 Mo avec le code HTTP 413. Pour les gros fichiers, utiliser WireGuard dans le Bureau. Un dépôt fictif de 680 Mio a réussi en 53 secondes sur un tunnel local avec contrôle antivirus et vérification SHA-256. Les deux interfaces compilées ont accepté un dépôt de test sans démarrer le minuteur de cinq minutes. Le transfert du fichier de Fred reste à confirmer.

Le premier essai a restauré la 4.0.77 car le lanceur du candidat annonçait encore cette version. Après correction du canal, les contrôles du portail ont déclenché trois autres retours vérifiés. La recette finale ouvre chaque ancienne adresse dans une page distincte du même contexte authentifié. Le portail et le Bureau installé ont validé les cinq rubriques Projet, les 24 vues, les 16 anciennes adresses, le menu Plus et le cadran d’Apparence. Les 101 contrôles de cloisonnement sur trois comptes fictifs ont réussi. Basalt est resté chargé et EG2 prêt sur la Quadro P2200.

L’installateur signé mesure 244 751 522 octets. Son SHA-256 est `6282929e53f578df11ff861e2cc2c5e9d1f6fcd875c0cece2c1b5f67ed1e179b`. Le manifeste serveur qualifié a pour SHA-256 `82f24edaa04842c420820da50be5adafa2efea6e196520f6411504c3b608aecf`. [Reçu de publication](../../installation-kiara/lots/4.0.80/publication-reussie.json)

## Candidat Windows, portail et serveur 4.0.78

Révision `3e76792f856c17f6d3e535402713f179bf7f125b` du 27 décembre 2026. La livraison regroupe les quatre lots UX, la retouche d’images, la protection des travaux à la fermeture du Bureau et les évolutions de la passerelle, de la console et du serveur. Le code Linux est inclus dans le dépôt. Son paquet Debian et son canal restent distincts de cette publication Windows.

Le moteur Basalt en service doit conserver son processus. La 4.0.77 déclare le profil Qwen4 alors que la réponse de santé identifie Basalt. Dans ce cas précis, la 4.0.78 doit présenter Basalt comme profil actif et conserver Qwen4 dans la liste. EG2 doit rester prêt sur la Quadro P2200. Un retour rétablit le profil de référence de la 4.0.77.

| Pièce contrôlée | SHA-256 |
| --- | --- |
| Installateur Windows signé par manifeste | `53e56568487371e93b0b4c280d1835080731845c0a56830d27c4207f279ed2c8` |
| Manifeste du serveur | `b274f7d01af0bb01d23cf312fed03807421c6406f74a3a5fd8dc3d7b5043acef` |
| Module principal du portail | `7697307679a511b16cf0dea0ea82312375d2a1c38b856ce548ed363f46f4a28e` |

Le paquet Windows 4.0.77 et ses cinq composants installés ont été vérifiés. Les archives serveur ont passé le parcours 4.0.77 → 4.0.78 → 4.0.77 → 4.0.78 sur données fictives. La bascule reste conditionnée à la recette des interfaces et au scellement.

## Candidat Debian 4.0.77-8 et canal Linux

Le paquet Debian AMD64 porte l’empreinte SHA-256 `c624b1e332672b27981cbe7854287296cb8e23b7c24d7f3dd4b6c2dcadb5e206`. La recette Ubuntu a confirmé la migration directe depuis la 4.0.75-2 avec le profil de Fred en HTTPS. Les fichiers chiffrés du profil et des réglages avaient la même empreinte avant et après. Le serveur a répondu en six secondes. Le parcours automatique entre les révisions 7 et 8 a confirmé la détection, l’installation par apt, la relance et la restitution du brouillon. Une règle polkit temporaire limitée au compte et au helper de recette a autorisé cette installation.

Une seconde recette dans une VM Ubuntu 24.04 a testé le helper livré avec le paquet et la fenêtre d’autorisation polkit du bureau. Après saisie du mot de passe de recette, le helper a vérifié le manifeste signé, puis installé la révision 8 depuis la 7. Le gestionnaire de paquets a confirmé la version et le code de sortie était nul. [Contrôle de l’autorisation](../../installation-kiara/lots/linux-4.0.77/polkit-valide.json)

La 4.0.75-2 exige une première installation manuelle du paquet. Le canal concerne les installations Debian AMD64. L’archive Linux se met à jour manuellement. OpenCode local, Max vocal local, l’ouverture des dossiers réseau de projet et l’installation de l’extension Thunderbird depuis le Bureau sont propres à Windows dans cette livraison. Linux utilise les fonctions serveur, le portail de capture du bureau et les périphériques audio Linux.

Le premier essai de bascule a restauré le serveur 4.0.77 avant activation du manifeste Linux. La correction des erreurs du portail et la retouche d’images sont intégrées au serveur candidat. Sa recette isolée couvre les cinq rubriques Projet, 24 vues, 16 anciennes adresses et les droits de trois comptes. La publication nécessite encore la qualification en HTTPS public et le contrôle du service EG2 sur la Quadro P2200. [Lot et contrôle de migration](../../installation-kiara/lots/linux-4.0.77/qualification.json)

## Affichage de M5nano sur la console locale 4.0.77

Le script `lanceur/web/app.js` servi à chaud porte l’empreinte SHA-256 `9A73F6E4A6FAB0D2BDE12E4D8F7CBEE369AD7C4751316BBE707CB5161F52B99A`. La console distingue les réglages Qwen du profil Basalt. Quand M5nano est prêt et que le moteur confirme son chargement, la console affiche le modèle actif même si le lanceur indique encore une phase de démarrage. Le correctif du suivi du superviseur dans `model_profiles.py` sera chargé au prochain redémarrage du lanceur.

## Relance locale de M5nano depuis la console 4.0.77

Les fichiers `lanceur/app.py`, `lanceur/model_profiles.py` et `lanceur/web/app.js` ont été remplacés dans la version locale 4.0.77. Le profil installé reste disponible à l’arrêt et les deux boutons de démarrage utilisent le superviseur Basalt. Les 5 tests de profils et les 10 tests de la console ont réussi. Les fichiers précédents sont conservés dans `D:/temp/kiara-4077-relance` pour le retour immédiat.

Le redémarrage du lanceur reste à effectuer en administrateur. Windows a refusé l’arrêt du processus en cours et la demande d’élévation a été annulée. La console sert le nouveau script et son API renvoie encore uniquement Qwen4. Après redémarrage, vérifier la liste à l’arrêt, le démarrage de M5nano et la disponibilité du moteur.

## Correction locale de la console 4.0.77 du 27 décembre 2026

Le script `lanceur/web/app.js` de la console locale a été corrigé à chaud pour afficher M5nano (Basalt) parmi les modèles du serveur et le sélectionner lorsque Basalt le sert. Le script utilise la réponse de santé du moteur pour compléter la liste de la version 4.0.77. Le dépôt contient également la correction de la liste côté serveur pour le prochain lot.

L’empreinte SHA-256 du script servi est `D3002F0D8A0E2B9622BD90CE6DC5A0B60CFECF8A104627E4B6ECE8411B17DBF8`. Cet écart local par rapport au manifeste initial concerne uniquement la console d’administration.

## Livraison 4.0.77 du Bureau et du portail

Le 26 décembre 2026, le canal signé, le serveur, le client installé sur le poste de Fred et le démarrage automatique ont été vérifiés en 4.0.77. Les cinq composants installés correspondent à ceux extraits de l’installateur. La recette a ouvert les cinq rubriques du projet, 24 vues et 16 anciennes adresses sur chaque surface.

Avec le profil de Fred en HTTPS, trois messages de recette ont été saisis et envoyés sur chaque surface pendant trois contrôles de reprise successifs. Les six réponses sont arrivées. Le navigateur a utilisé l’adresse HTTPS du portail de production avec validation normale du certificat.

Le premier parcours Windows a dépassé son délai de 15 secondes sur une ancienne adresse. La tentative de retour automatique s’est arrêtée lors du contrôle préalable de Projets, avant le changement de version. Ce contrôle préalable et le parcours Windows d’origine ont ensuite réussi. Trois caches Python régénérables ont été écartés après comparaison du code avec les sources scellées. Le lot et son runtime ont été revérifiés en production. Le retour désigné est la 4.0.76. [Reçu de vérification après reprise](../../installation-kiara/lots/4.0.77/publication-reussie.json)

## Livraison 4.0.76 du Bureau et du portail

Le 26 décembre 2026 à 18 h 24, le portail privé et le Bureau Windows installé de Fred ont passé la procédure de publication. Les deux surfaces ont ouvert les cinq rubriques du Projet, les 24 vues et les 16 anciennes adresses. L’installateur est distribué sous un manifeste signé par la clé du canal précédent. Le démarrage automatique désigne la 4.0.76.

| Pièce vérifiée | SHA-256 |
| --- | --- |
| Installateur Windows | `afd51d7315a69e99a7bf208a6d602f1374c868e5825b3feb6eaea4aa46f0674a` |
| ZIP serveur | `b3123891626323a44c99e3faf00d0292e097e47ed046b2a780a36c5baa1b1cd6` |
| Module principal du Bureau et du portail | `1b2308720d5d440f48ab602fc680dac2fa48261ab489a345680ff2e7da3e85c9` |

Le premier essai a restauré la 4.0.75 lorsque le contrôle d’EG2 a échoué. Le chemin de l’interpréteur CUDA est maintenant propre au candidat. Une seconde répétition a vérifié la fermeture de l’ancienne passerelle Hermes native et son redémarrage au retour. Après la publication, la session HTTPS de Fred a confirmé le moteur Kiara, le modèle Basalt, le canal Windows 4.0.76 et la déconnexion. Les ports privés d’Hermes sont fermés.

Sur le Bureau installé, le relais et le moteur OpenCode distribués ont également retrouvé la référence du premier échange d’un fil de 1 003 messages via le HTTPS de Fred. Le relais a transmis 97 messages et le tour a duré 24,30 secondes.

Le point de retour immédiat est la 4.0.75. Conserver son runtime, son paquet Windows et le journal de bascule du drapeau Hermes. La clé OpenRouter de Fred reste dans son fichier personnel existant. Les empreintes et le reçu final figurent dans `installation-kiara/lots/4.0.76/lot-production.json` et `publication-reussie.json`.

## Promotion du Bureau Pilote en production

**Bureau Pilote** est l’unique édition de développement et de recette.
**Production** est l’unique édition distribuée. Les deux utilisent les mêmes
sources pour le Bureau Windows et le portail privé. Les fonctions encore
en recette sont consignées dans le périmètre du Pilote. Le point de retour
est la dernière livraison exploitable conservée hors des éditions actives.

Utiliser le [point d’entrée de publication](../../maintenance/production/README.md)
pour contrôler le lot puis lancer la bascule avec une seule demande Windows.
Les incidents qui ont conduit à cette procédure sont décrits dans
[l’audit de la 4.0.44](AUDIT-PUBLICATION-4044.md).

1. Partir de la révision qualifiée dans Bureau Pilote, avec les corrections
   approuvées. Comparer son périmètre au contenu de la production active et
   identifier chaque écart attendu. Consigner la révision, le périmètre, la
   version et les empreintes des artefacts. Construire la production à
   partir de ces sources communes.
2. Qualifier l’installateur Windows exact et le bundle exact du portail
   sur données fictives. Rejouer les tests de navigation, de Projet et des
   parcours touchés. Pour la suite de navigation, lancer depuis `agent/web`
   la commande suivante.

   ```powershell
   node ./node_modules/vitest/vitest.mjs run src/components/WorkspaceShell.test.tsx src/components/ProjectNavigation.test.tsx src/components/ProjectCockpit.test.tsx src/lib/workspaceNavigation.test.ts
   ```

3. À 720p, 1080p et 1440p, ouvrir les cinq rubriques visibles de Projet.
   Ouvrir chacune des 16 anciennes adresses et vérifier la vue obtenue.
   En fenêtre étroite, ouvrir un outil secondaire de Planning depuis **Plus**
   et vérifier que sa vue devient visible et active.
   Ouvrir **Réglages → Apparence**, vérifier la roue et les 14 sélecteurs,
   puis modifier une couleur de recette et vérifier la mise à jour du
   cadran. Réaliser ces contrôles dans WebView2 et le navigateur.
4. Publier lorsque les contrôles requis réussissent. Suivre la
   [procédure de mise en attente des demandes](../../maintenance/production/README.md#mettre-les-demandes-en-attente)
   selon la capacité du lanceur actif. Utiliser l’installateur
   et le bundle contrôlés. Toute reconstruction impose de vérifier les
   nouvelles empreintes et de rejouer les contrôles des artefacts obtenus.
   Vérifier après bascule la version servie, le téléchargement signé, le
   catalogue des projets et les parcours du Bureau. Contrôler à nouveau
   les cinq rubriques de Projet, les destinations des 16 anciennes adresses,
   le menu **Plus** de Planning et le cadran dans le client Windows installé et le
   portail authentifié, sans modifier les données de production. Consigner
   le transport réellement testé et les éventuelles limites.
5. Si un contrôle de production échoue, appliquer le point de retour,
   vérifier le canal et le démarrage automatique, puis corriger et rejouer
   la recette dans le Pilote. Garder les journaux tant qu’ils servent au
   diagnostic. Après les vérifications, retirer les copies de travail selon
   [la politique d’archivage](../../ARCHIVES-ET-PREUVES.md).

## Correctif urgent de cloisonnement des projets 4.0.73

Le 21 décembre 2026, le compte Niko a affiché des projets historiques de Fred.
Le contexte signé par l'ancienne passerelle donnait un rôle propriétaire et un
périmètre global à tous les comptes du Bureau. Les accès Didou, Thom et Niko
ont été suspendus le temps de l'intervention.

Le service Projets de la version 4.0.73 a reçu six fichiers Python corrigés et a
redémarré. Le schéma ERP 14 introduit `project_ownership`. L'attribution a été
effectuée après une sauvegarde cohérente de l'ERP et contrôle des 17 projets.
Fred possède les 16 projets historiques. Niko possède « refonte sprites world
of xeen », sur confirmation de Fred. Didou et Thom ont chacun un portefeuille
vide. Les nouveaux projets privés sont enregistrés avec leur propriétaire dans
la transaction de création. Le service vérifie la propriété à chaque requête.

Les quatre comptes ont été réactivés après la vérification authentifiée dans
l'API et le portail privé. Le portefeuille, le catalogue, la session et
Conversations donnent les mêmes périmètres. Les 51 tentatives d'ouverture
directe des projets d'un autre compte ont été refusées par l'API. Les tests
isolés d'authentification Kiara et d'accès aux projets ont réussi (64 tests,
un test ignoré). La modification des projets étrangers, le contexte de projet
et les connaissances ont été contrôlés en recette avec des comptes fictifs.

| Fichier serveur déployé | SHA-256 |
| --- | --- |
| `agent/app/security.py` | `1d460838cc3164fb1747b9fe20d61cfec9b578861209b2ec99bee5c2ad18d406` |
| `agent/app/services/project_access.py` | `59b4c072e8cf42cf8f035066789ac19d53b99d6814725621896bf4dcfb55f0bc` |
| `agent/backend/app/db.py` | `1253b87c396811199b0a24c3610e676512d17d1c4b39e5faf75ebde43c8f5fdd` |
| `agent/backend/app/models.py` | `b8ea9855239b32bf806dc19f44c3b4a054ab896f27aeb606e5701a8a9908328d` |
| `agent/backend/app/routers/projects.py` | `eac9e9edf656639f879010362d1e2e20a2d02d2affb684b91776e6178431468a` |
| `agent/backend/app/services/project_operator.py` | `252f8d96970fb517f01c6259079a3fd73d2a036c018dff51a518580a732b0e61` |

Cette intervention serveur d'urgence conserve le canal Windows 4.0.73 et ses
artefacts clients. L'affichage dédié à la création manuelle des projets privés
devra rejoindre la prochaine publication du Bureau. Le retour 4.0.72 comporte
l'ancienne politique d'accès. Suspendre les comptes concernés avant de
réactiver un service ancien, puis qualifier son cloisonnement avant de lever la
suspension. Une sauvegarde antérieure au schéma 14 exige une attribution des
projets avant leur réouverture.

La recette de la 4.0.74 a révélé un refus des réponses du compagnon pour un
projet privé. Le contrôle de l'identifiant ERP dans le corps de la requête
utilisait le périmètre des connaissances. Le commit `0ec2766` corrige cette
route en conservant tous les contrôles d'accès aux autres projets. Les 64 tests
ciblés ont réussi, avec un test ignoré. Le correctif a été appliqué au service
de la 4.0.73 le 21 décembre vers 11 h 23, pour préserver aussi le futur retour.
Le fichier `agent/app/services/project_access.py` a désormais l'empreinte
`0e45e5d336f2afa417e80e5168a2cfe920cf6788d4900a16fb8750d9e6b42305`.
Les quatre comptes ont été revérifiés dans l'API et le portail authentifié,
avec les mêmes périmètres et les 51 accès étrangers refusés.

## Correctif serveur 4.0.71-stockage

Activé le 20 décembre 2026 à 19 h 08. Le candidat serveur reprend les
artefacts 4.0.71 et onze fichiers relatifs aux quotas, aux dossiers clients et
aux sauvegardes. Le manifeste du dossier d’exécution `4.0.71-stockage` identifie
les fichiers et leurs empreintes. Le canal Windows et les artefacts du portail
utilisent la 4.0.71. Le point de retour immédiat du lanceur est `4.0.71`.

La recette du candidat exact a validé 72 tests, dont les archives chiffrées en
flux, les formats antérieurs, la reprise interrompue et les quotas. Les tests
ont utilisé des données fictives, sans remplissage de 20 Go. Le contrôle de
bascule, la tâche d’ouverture de session, les quotas réels de 20 Go pour chacun
des quatre comptes, le plafond de 80 Go, WireGuard et l’état vocal ont été
vérifiés. Les sauvegardes restent sur D: et leur copie secondaire sur le NAS.

## Livraison Kiara 4.0.75 Windows et Linux

Le 21 décembre 2026, les changements restants ont été commités et poussés sur
`main`. Le commit `21e8be5` couvre les fichiers personnels, les sauvegardes en
flux, le relais WireGuard et l'intégration Linux du Bureau commun. Le prototype
de mémoire et son guide sont versionnés par `678446c` dans `recherche` et
`analyses/plans`.

Le lot `installation-kiara/lots/4.0.75` est scellé et vérifié avec la 4.0.74
comme point de retour. L'installateur Windows signé par manifeste porte le
SHA-256 `a3c13bd3088e274aa55848a2ea5a0bb0ba2f29dec85e9e1ac5dd04cae5e5d0b7`.
Le ZIP `Kiara-Linux-4.0.75-AMD64.zip` porte le SHA-256
`b24dd968db5024f8d96ecc884fabc7f6939a9fa07fb5a1785bb93f9a13b3fcf8` et contient
l'installateur Debian révision 2 et sa notice. L'archive Linux est signée avec la clé
de la 4.0.73. Les trois surfaces ont le même bundle React, de SHA-256
`c6d523986c2c0e146a1c2b31b6562e00bff3ef329a106007332e0a051fb74ded`.

Les recettes isolées du portail authentifié et de WebView2 ont ouvert les
cinq rubriques Projet, leurs 24 vues, les 16 anciennes adresses, le menu Plus
de Planning et les 14 sélecteurs d'Apparence aux trois résolutions. Les preuves
`web-navigation.json` et `webview2-navigation.json` portent l'attestation du
runtime serveur. Les tests ciblés du service Projets incluent le cloisonnement
de deux comptes propriétaires et d'un compte sans projet. Un dépôt HTTP réel
de 65 Mio, son téléchargement et la comparaison de son empreinte ont réussi
sur le serveur candidat isolé. Le fichier fictif a été purgé.

LUNA a observé sur le WebView2 candidat la disparition immédiate d'une question
acceptée avant le retour de la lecture GET, le compteur de quatre à trois, la
question conservée après demande de précision et la persistance après recharge.
Le scénario a été rejoué sur le Bureau natif masqué avec un profil fictif neuf.
LUNA a constaté l'absence de fenêtre ou notification externe, le retrait immédiat
de la question et la persistance du compteur. L'attestation finale figure dans
`luna-compagnon.json`.

Linux AMD64 a passé l'installation Debian et l'autotest sous Ubuntu WSL, ainsi
que les 39 tests Linux et les 15 tests d'installation Tauri. LUNA a reproduit
un écran blanc du premier paquet, alors que la référence 4.0.73 s'affichait.
Le conditionnement avait reçu l'index du portail (`/assets/`). Le constructeur
refuse désormais cette base grâce au commit `8856481` et le paquet révision 2
embarque l'index du Bureau (`/bureau-pilote/assets/`). Le paquet final a affiché
le Bureau sous Xvfb en 720p. Les réglages de l'archive corrigée avaient été
observés avec les trois dimensions de moniteur, la fenêtre étant plafonnée par
Xvfb aux deux tailles supérieures. La mise à jour manuelle du poste physique
de Niko et l'accès distant depuis Linux restent à vérifier.

Avant la bascule, Basalt avait été arrêté par sa protection
mémoire/disque, puis une relance manuelle avait confirmé le défaut d'authentification
de l'ancien superviseur. Les deux superviseurs et la passation ont été corrigés
et les modules communs installés (`eaac244`). Le redémarrage a abouti, Basalt
0.3.14 est prêt avec Mistral-5-Nano-Uncensored-Basalt et EG2 est toujours sur
la P2200. Le contrôle automatique et l'examen visuel du moniteur actif montrent
les mesures réelles après la génération courte de démarrage.

La première bascule a constaté le refus du Python EG2 du candidat, dont la
jonction résolue pointait hors du répertoire de version. Le retour automatique
en 4.0.74 a conservé Basalt et a rétabli EG2 sur la P2200. Le candidat a ensuite
reçu son exécutable de venv EG2 dans son répertoire propre, avec les dépendances
partagées, et ses caches Python générés ont été retirés. La configuration CUDA
et les imports du Python candidat ont été vérifiés avant une nouvelle bascule.

La publication Windows et portail a réussi le 21 décembre 2026 à 18 h 09 min
26 s. Le serveur, le canal signé, le poste Windows installé et le démarrage
automatique sont en 4.0.75. Les preuves `production-verifiee-4.0.75.json`,
`portail-production-4.0.75.json`, `windows-production-4.0.75.json` et
`publication-reussie.json` figurent dans le lot. Basalt, WireGuard et EG2 sur
la P2200 ont été confirmés après bascule. L'inventaire ERP lu en lecture seule
confirme 17 projets attribués, 16 à Fred, un à Niko, aucun à Didou et Thom. La
répétition des requêtes authentifiées sur les quatre comptes réels reste ouverte :
la lecture des exécutables d'accès protégés a été refusée et la demande de
contrôle élevé bloquée par la politique d'exécution. Les tests isolés de la
4.0.75 et le contrôle authentifié du compte Fred en production ont réussi.

## Livraison Kiara 4.0.74

La version a été publiée et vérifiée le 21 décembre 2026 à 12 h 11 min 45 s
(heure de Paris). Le reçu `installation-kiara/lots/4.0.74/publication-reussie.json`
confirme le statut `verifie` et le retour 4.0.73. Une tentative précédente a
échoué sur un délai de réponse du portail et le retour automatique a été
vérifié. La seconde tentative a validé les mêmes artefacts scellés.

La livraison reprend le cloisonnement par compte (`70a310f`) et le correctif
de réponse au compagnon (`0ec2766`). La recette authentifiée en production
confirme les portefeuilles Fred 16, Niko 1, Didou 0, Thom 0. Les 51 tentatives
d'ouverture de projets étrangers ont été refusées. Le portail et le client
Windows ont validé les cinq rubriques de Projet, 24 sous-vues, 16 anciennes
adresses, le menu Plus de Planning et les 14 sélecteurs d'Apparence sur trois
résolutions. EG2 est prêt sur la Quadro P2200, WireGuard actif, modèle chargé.

L'exécutable Windows est identique à l'artefact extrait de l'installateur signé
(SHA-256 `db5cdd748fc6f107afdde5450743223c664c08ca1b12f2e4ffb3cd50743c3ecc`).
L'installateur signé mesure 174 125 322 octets (SHA-256
`2c220c73b87a7acec28ae4faf745e352791800f36fb0c6101176046caa5f6867`). Le
portail et Windows servent `index-ovHVLIsM.js` (SHA-256
`62faf104dcd5d8bc5a04196350e1ecea6f44a1aabf2bbbe8d9c4dab79fccae69`).
L'archive serveur `kiara-server-sources.zip` mesure 4 744 096 octets (SHA-256
`29e89c44121ab1e77bd80a0e3733b913721ad9167e17d94b251b9960bdecda3d`).
Le démarrage automatique cible le répertoire `versions/4.0.74`. Le retour
4.0.73 conserve les correctifs de propriété personnelle et du compagnon.

## Livraison Kiara 4.0.73

Le 20 décembre 2026 à 20 h 31 min 33 s (heure de Paris), la version 4.0.73 a été
publiée sur le serveur, le portail privé et le client Windows installé de Fred. Le
reçu est `installation-kiara/lots/4.0.73/publication-reussie.json` : version
4.0.73, retour 4.0.72, statut vérifié. Le point de retour immédiat est la 4.0.72,
avec son canal Windows et son installateur 4.0.72.

La livraison corrige les sauts d’interface constatés pendant un rendu d’image
(commit `056f0e1`). La barre de progression est désormais **indéterminée et
stable** : elle évite le re-rendu à chaque interrogation du serveur et n’affiche
plus de pourcentage fictif. Le bouton d’enregistrement du PNG ouvre le dialogue
natif **Enregistrer sous** côté Windows (commande Tauri dédiée) ; le portail
conserve un repli par sélecteur de fichier et blob. L’annulation et l’erreur
d’écriture sont gérées dans les deux cas.

La recette a couvert les tests d’interface aux trois tailles et deux thèmes, huit
tests Rust, et l’UX sans avertissement. Sur WebView2, le candidat a confirmé
l’IPC et l’écriture réelle d’un fichier de 1 496 octets, un PNG 512 × 512 de
SHA-256 `0EE480150129F6A02031E81388E0A3E36069EC2A815A7982554B2DF3345A3DE7`,
identique à la source. Le dialogue **Enregistrer sous** lui-même n’est pas visible
dans les captures LUNA : l’observation porte sur le fichier écrit, pas sur la
boîte de dialogue. Le PNG de recette a été déplacé sous `D:/temp`.

Les contrôles ont été joués sur les artefacts exacts, puis dans le portail
authentifié et le client Windows installé : cinq rubriques de Projet, les
destinations des 16 anciennes adresses, le menu **Plus** de Planning, la roue et
la palette d’Apparence aux trois résolutions, et le Gantt réel. Les 16 projets
sont accessibles, WireGuard est actif, EG2 est prêt sur la Quadro P2200 et le
modèle est chargé. Le portail et le client servent le même bundle
`assets/index-CuBqCYHJ.js` (SHA-256 `336bf929131c83a801dac4fb98b564e234b1165ba05a5973ae5af2bc13607b3b`).

L’installateur Windows signé `Kiara_4.0.73_x64-setup.exe` mesure 174 133 816
octets, de SHA-256 `f78b6940fe242ea4bbb3cb68a322940d4a308da72583dc44afedc7fe7d34fb81`,
signé par la clé de canal `8fSJ5YLYBVF0GvxnS5RyD6LjgMSTi39H+4YGeS2Ac/M=`. Les
sources serveur `kiara-server-sources.zip` mesurent 4 743 086 octets, de SHA-256
`51f4ce1ab6b0708ae6fac458fc4e260046ed714fa6d1b0f7b72316165cd38a1f`.

Pour un retour, réactiver la 4.0.72 avec son canal et son installateur. Les
données restent intactes.

## Livraison Kiara 4.0.72

Le 20 décembre 2026 à 19 h 53 (heure de Paris), la version 4.0.72 a été publiée
sur le serveur, le portail privé et le client Windows de Fred. Le reçu est
`installation-kiara/lots/4.0.72/publication-reussie.json` : version 4.0.72,
retour 4.0.71, statut vérifié, terminé à 19 h 53 min 35 s. Le point de retour
immédiat est le lanceur `4.0.71-stockage`, avec le canal et l’installateur 4.0.71.

La livraison reprend les changements d’image `ef6167f` et `c63f099`, avec la
préparation de version `9c27d18`. Elle réintègre les onze fichiers de stockage
déjà actifs en `4.0.71-stockage` (`5845cc5`) : `backup_stream.py`, `backup_v3.py`,
`backups.py`, `client_storage.py`, `ESPACES-FRED.txt`, `hermes_backup.py`,
`operations.py`, `restoration.py`, `server_state.py`, `web/workspace.js` et
`workspace.py`. Les quotas de 20 Go par compte et de 80 Go au total, ainsi que la
sauvegarde FREDBACKUP3 en flux, restent en place. Le commit source du paquet
serveur est `c63f099`.

Le paquet des sources serveur `kiara-server-sources.zip` mesure 4 740 558 octets,
de SHA-256 `675efb1e92a884861cf939b06de8ff65d5e26ceedfab853c90adb0e6a218139b`.
L’installateur Windows signé `Kiara_4.0.72_x64-setup.exe` mesure 174 115 987
octets, de SHA-256 `b719eaab4dd069840b126e6ec462c796545af7137b8d21b633bcf62b43e359cc`.
Le manifeste `kiara-4.0.72.json` porte la signature du canal avec la clé
`8fSJ5YLYBVF0GvxnS5RyD6LjgMSTi39H+4YGeS2Ac/M=`. Le bundle du portail
`assets/index-CuBqCYHJ.js` mesure 427 355 octets, de SHA-256
`336bf929131c83a801dac4fb98b564e234b1165ba05a5973ae5af2bc13607b3b`, identique
dans le portail et dans le client Windows.

Les contrôles ont été joués sur les artefacts exacts, puis dans le portail
authentifié et le client Windows installé. Les deux surfaces ont ouvert les cinq
rubriques de Projet, les 24 sous-vues et les destinations des 16 adresses
historiques. Le menu **Plus** de Planning a présenté charge, modèles et
historique. **Réglages → Apparence** a affiché la roue, la palette et les
14 sélecteurs. Le mode Gantt a chargé le diagramme et sa navigation. Ces contrôles
ont réussi en 1280 × 720, 1920 × 1080 et 2560 × 1440, avec le focus rétabli.
EG2 était prêt sur la Quadro P2200, WireGuard actif, le modèle chargé et les
16 projets accessibles. Le canal signé et la tâche d’ouverture de session
désignent la 4.0.72.

Conversations sert trois onglets : Conversations, Correcteur et **Créer une
image**. L’onglet image propose le prompt négatif, une largeur et une hauteur de
256 à 2 048 px par pas de 32, les étapes, la CFG, le débruitage, l’échantillonneur,
l’ordonnanceur, la graine et le cache, avec aperçu et historique de la
conversation. Les 17 tests d’image et les 39 tests d’intégration du stockage
réussissent. Un rendu réel isolé en 2048 × 1024 à 4 étapes avait réussi avant la
publication. Le premier rendu réel en production a depuis abouti : la base de
production, lue en lecture seule, montre une tâche 4.0.72 terminée `ready`, avec
un PNG 768 × 512 d’en-tête décodé, 25 étapes, CFG 1 et 632 231 octets. Fred a
alors constaté des sauts d’interface pendant le rendu ; la 4.0.73 les corrige.

Le 20 décembre 2026, un correctif local de la console d’administration a été
appliqué à chaud dans `versions/4.0.72/lanceur/web`. Les trois scripts
`client-usage.js`, `maintenance.js` et `notifications.js` lisent à nouveau le
jeton courant de la console. L’erreur `token is not defined` empêchait notamment
l’affichage de l’activité des clients malgré des contacts authentifiés récents.
Les sources du dépôt portent aussi ce correctif. Les empreintes SHA-256 des
ressources servies après l’intervention sont :

- `client-usage.js` : `71dbcd1c29ac804439dd716b0e74ef7d57c2f1ff4a27aa284c791faf58d8fe4f`
- `maintenance.js` : `2646f9207f4ae8973ded48f39cfbe968bf3ec5cf959c938092c76971dc4fb2d7`
- `notifications.js` : `8e3058ee42b8054f08aaf338d676fdcb400b24bed4f0846a8308b414732e1dde`

Le manifeste scellé initial reste la référence de la publication du Bureau
4.0.72 ; ces trois ressources locales constituent un écart consigné à intégrer
au prochain lot serveur qualifié. Aucun redémarrage du service n’a été nécessaire.

Pour un retour, réactiver `4.0.71-stockage` avec le canal et l’installateur
4.0.71. Les données restent intactes. Les archives d’images dont un rendu dépasse
512 px de côté ou dont un PNG dépasse 2 Mio doivent être lues ou restaurées avec
la 4.0.72, car la 4.0.71 ne les accepte pas.

## Livraison Kiara 4.0.71

Le 20 décembre 2026 à 17 h 59 (heure de Paris), la version 4.0.71 a été publiée sur le serveur, le portail privé et le client Windows de Fred. Le point de retour serveur est `installation-kiara/versions/4.0.70-basalt-4`, avec le canal Windows 4.0.70. La tâche d’ouverture de session désigne la 4.0.71.

La livraison intègre le routage des demandes d’image vers ComfyUI Qwen Image 2.1 (`f67d2bf`) et les trois modules de concurrence Basalt déjà déployés (`b6f4742`). Basalt conserve quatre emplacements, EG2 reste prêt sur la Quadro P2200. Les sources serveur qualifiées ont pour SHA-256 `816842407f01ec9d651f1d6225b44a0f79a322f06468c8965a95f96e20903165`. L’installateur Windows signé mesure 174 109 765 octets, SHA-256 `aeab734215981d8eaf4eb0ef90d8d0bae42e554e25928e87e774a8bd5687a710`.

Recettes réussies sur les artefacts exacts, puis dans le portail authentifié de production et le client Windows installé en HTTPS : cinq rubriques Projet, 24 vues, 16 anciennes adresses, menu Plus de Planning, cadran et 14 sélecteurs d’Apparence aux trois résolutions. Le reçu de bascule est `installation-kiara/lots/4.0.71/publication-reussie.json`.

La demande réelle « génère moi une image de chevalier médiéval sur sa monture », envoyée par le client Windows installé en HTTPS, a alimenté une seule tâche Qwen Image 2.1. ComfyUI a terminé le rendu en 74 secondes. LUNA a vérifié l’image affichée dans la conversation et le téléchargement PNG disponible.

## Livraison Kiara 4.0.70

Le 19 décembre 2026, la version 4.0.70 a été publiée sur le serveur, le portail privé et le poste Windows de Fred. Le point de retour est la 4.0.69. Le compagnon reste dans le Bureau Kiara et retire la question dès que le serveur confirme la réponse.

## Livraison Kiara 4.0.68

Le 18 décembre 2026 à 14 h 33 (heure de Paris), le canal de production a
validé la mise à disposition de la 4.0.68 et son installation sur le poste
Windows de Fred. Le relais embarque le Bureau partagé et les entrées Windows
ouvrent le Bureau. Le point de retour du serveur et du poste est la 4.0.67.

L’installateur signé par le manifeste du canal mesure 173 810 710 octets.
Son SHA-256 est `75b56724478ee64c6d77a68a611393e9e62127e7fa7feefd02995d40e756a771`.
Le téléchargement authentifié en production, le portail privé et la fenêtre
Windows installée ont été vérifiés. Les deux surfaces ont ouvert les cinq
rubriques de Projet, leurs 24 vues et les destinations des 16 anciennes
adresses. Le reçu de bascule est
`installation-kiara/lots/4.0.68/publication-reussie.json`, paquet de
publication local ignoré par Git.

## Livraison Kiara 4.0.67

Le 18 décembre 2026, la 4.0.67 est servie par le lanceur de production, le
portail privé et le canal Windows signé. Le candidat reprend le commit
`a29ce71` et les correctifs d'interface du 18 décembre. Le point de retour
serveur est la 4.0.66 ; le dernier installateur signé conservé pour le retour
client est la 4.0.65.

L'installateur `Kiara_4.0.67_x64-setup.exe` mesure 173 232 979 octets, de
SHA-256 `ed0cb80ff6e8f1257b2d23abfd7501f5549a5be65988a2121324edef87f5966d`.
Le manifeste `kiara-4.0.67.json` est signé avec la clé du canal
(`8fSJ5YLYBVF0GvxnS5RyD6LjgMSTi39H+4YGeS2Ac/M=`). Le paquet serveur
`kiara-server-sources.zip` mesure 4 618 197 octets, de SHA-256
`cfd24071879656abc20fa74c43cf7d7bdbdd654ce0b46c0a976eb708bd735457`. Les
composants installés sont `Kiara.exe`
`a3cb684be8c1c38c0a74a9e886253d2b6ea81dc660ec4235fae757e0dbf4a305`,
`kiara-relay.exe` `6b9ea73c…` et `kiara-agent-capture.exe` `fbd885de…`.

L'alerte Defender sur `nsis-tauri-utils-0.6.1.zip` a été neutralisée par la
désactivation temporaire de la protection en temps réel, demandée par Fred.
L'archive a été vérifiée contre `dependances/nsis-windows.json` avant usage.
La 4.0.66 n'ayant ni lot scellé ni installateur signé, et son lanceur annonçant
encore 4.0.65, la bascule a été menée hors du script de lot : redémarrage en
4.0.67, mise à jour de la tâche d'ouverture de session et de la règle
`Qwen-WireGuard-UDP`.

Contrôles réussis : `desktop_version` à 4.0.67, manifeste et téléchargement
signés conformes, portefeuille de 16 projets, EmbeddingGemma 2 prêt sur la
Quadro P2200, WireGuard actif. Le client Windows du poste a été réinstallé avec
l'installateur qualifié et ses trois composants vérifiés.

Limites : la preuve portail complète des 24 vues et la preuve WebView2 native
restent à rejouer. Le harnais de recette doit être adapté aux appels paginés de
l'historique et à la page d'accueil Conversations du client de bureau. Le
retour serveur s'obtient avec le `Demarrer-Production.ps1` de la 4.0.66 et
`-Redemarrer -PreserverEtatModele -SansNavigateur -SansActiverLivraisons`.

## Correctif Kiara 4.0.66

Le 16 décembre 2026, le Bureau Windows de Fred, le lanceur, le service
Projets et le portail privé passent en 4.0.66. Le canal Windows signé
sert la 4.0.65. Le comptage multimodal supplémentaire a été abandonné.
Le paquet serveur actif est identifié par le SHA-256
`8cf58c4f350e3cce12997163313a893aa3bb51efdd6b97431d9d32d86ab4fb91`.
Son manifeste est dans le répertoire d’exécution
`installation-kiara/versions/4.0.66`.

Le service de production a répondu sur l’index paginé authentifié et
le portefeuille Projets. Le portail authentifié a passé les contrôles des
24 vues, des 16 anciennes adresses, du menu Plus et du cadran à 720p, 1080p
et 1440p. WireGuard écoute avec le pont 4.0.66, la
tâche d’ouverture de session pointe sur son démarrage et EmbeddingGemma 2
est prêt sur la Quadro P2200. Qwen4 était arrêté avant la bascule.
L’installateur NSIS reste bloqué par l’alerte Defender sur la dépendance
Tauri. Le Bureau Pilote demeure en dehors de cette bascule.

Le premier démarrage a déclenché le retour à la 4.0.65 en raison du
chemin du runtime GPU. Le retour a été confirmé avant une deuxième
bascule réussie. En cas de retour ultérieur, utiliser le
`Demarrer-Production.ps1` de la 4.0.65 avec
`-Redemarrer -PreserverEtatModele -SansNavigateur -SansActiverLivraisons`
dans une session élevée, remettre la tâche d’ouverture de session et la
règle pare-feu `Qwen-WireGuard-UDP` sur les chemins de la 4.0.65, puis
vérifier le portail, WireGuard et EG2. Les données restent dans
`D:\Kiara\donnees-lanceur`. Les exécutables Windows de retour sont dans
`D:\Kiara\Sauvegardes\retour-bureau-4.0.65`.

## Livraison Kiara 4.0.65

Le 16 décembre 2026, le commit `cfbf8ba` retire les plafonds de génération
du relais local Hermes et le délai total des demandes. Le serveur inclut
aussi `e6ebb0d`, qui maintient la surveillance des accès sur les échanges
longs. Ce dernier correctif concerne uniquement le serveur et son test.
Le Bureau Windows provient de `cfbf8ba`. Aucune modification visuelle.
Le Bureau Pilote reste inchangé. Le retour commun est la version 4.0.64.

Le moteur local génère dans le contexte disponible. Le contrôle
d’inactivité reste actif, tout comme l’annulation, la révocation des
accès et les protections contre les boucles d’outils. La recette sur
le serveur assemblé a transmis 20 000 fragments simulés après deux heures
simulées. La passerelle de développement manque du module `approval`.
Les tests de passerelle sont donc repris sur le runtime de production.
Le test spécifique à Copilot dépend de `copilot_auth`, absent de ce dernier.

L’installateur Windows mesure 173 772 607 octets. Son SHA-256 est
`77f2ce5d9197057d02e3b023e13f637c1158ad0911a410a2951bc824c6e59ac7`.
Le SHA-256 du paquet serveur et portail est
`6111ca5221d13ebf97b4569e4ec4f69da744c964766243a481dfb98cc7097685`.

La publication a été confirmée à 16 h 12. Les quatre tests de passerelle
native ont réussi sur le serveur assemblé. La configuration centrale et
les quatre profils ont un budget de durée désactivé et conservent leurs
contrôles d’inactivité. Le client Windows installé et le portail authentifié
ont passé les contrôles des 24 vues, des 16 anciennes adresses, de Plus,
du cadran et des sources aux trois résolutions. Le canal signé et le
démarrage sont vérifiés. Qwen4 a conservé son processus et EG2 est prêt
sur la Quadro P2200.

## Livraison Kiara 4.0.64

Le candidat du 16 décembre 2026 provient du commit `ed64040`. Le bilan
croise les sources du projet avec Qwen4 en raisonnement élevé. Le modèle
peut terminer son analyse dans le contexte disponible, sans plafond de
4 096 tokens. L’utilisateur peut poursuivre le dialogue dans Conversations.
Le suivi conserve la priorité aux échanges interactifs et la validation
humaine des modifications du planning.

Le point de retour Windows, serveur et portail est la 4.0.63. Le Bureau
Pilote reste inchangé. Aucun autre écart fonctionnel prévu.

L’installateur Windows mesure 173 769 452 octets. Son SHA-256 est
`646c1b5b9a4278fbcf86a775a6d64106024f3c9870a39e91bac6505556efb089`.
Le SHA-256 du paquet serveur et portail est
`0383e957263bf22d3df0f071a33ad5f41ad3fbd20c3f88b477d8b60cac72b3ec`.

La publication a été confirmée à 14 h 37. Le Bureau Windows et le portail
privé authentifié ont passé les contrôles en recette puis en production
aux trois résolutions. Les contrôles couvrent 24 vues, 16 anciennes
adresses, le menu Plus, le cadran et les sources. Le canal signé et le
démarrage Windows pointent vers la 4.0.64. Qwen4 a conservé son processus
et EG2 est prêt sur la Quadro P2200. Les 15 projets restent en mode
**Observation et propositions**.

Le test de génération longue a utilisé un flux simulé de 12 000 tokens.
Un essai distinct avec Qwen4 a porté sur un projet fictif. Une analyse
interrompue ne remplace pas un bilan complet. Les réponses interactives
gardent les limites propres à Hermes.

## Livraison Kiara 4.0.63

Le candidat du 16 décembre 2026 provient du commit `63f8667`. Il allège la
synthèse, regroupe les alertes sur les tâches et propose une question à la
fois dans Conversations. Les nouveaux projets actifs démarrent en mode
**Observation et propositions** lorsque le service de suivi est disponible.
Les choix explicites et la validation humaine du planning sont conservés.
Les 15 projets actifs avaient déjà ce réglage avant publication.

Le point de retour Windows, serveur et portail est la 4.0.62. Le Bureau
Pilote reste inchangé. Aucun autre écart fonctionnel prévu.

L’installateur Windows mesure 173 774 162 octets. Son SHA-256 est
`660f7363b47559d37c45e1960647490eb31c51579874cb7cda8583f1d5ee2972`.
Le SHA-256 du paquet serveur et portail est
`424740a7f9ed87bfa6b27dc0af69016f8f92921e59a90472f355eae35e5393fd`.

La publication a été confirmée à 12 h 14 sur le serveur, le portail privé et
le poste Windows. En recette puis après installation, les deux interfaces
ont passé les contrôles des 24 vues, des 16 anciennes adresses, de Plus et
du cadran aux trois résolutions. Le volet de synthèse et la réponse à une
question de phase ont été vérifiés sans envoyer de réponse métier. Le canal
signé et la tâche de démarrage ont été contrôlés. Qwen4 a conservé son
processus et EG2 est prêt sur la Quadro P2200.

Après bascule, les 15 projets actifs sont en mode propositions sans pause.
Les 29 tâches critiques sans responsable encore ouvertes apparaissent dans
une seule alerte. La création avec le mode par défaut a été testée sur des
données fictives avec le serveur du candidat.

## Livraison Kiara 4.0.62

Le 16 décembre 2026 à 11 h 17, le service Projets, le portail privé, le canal
Windows et le poste Fred sont passés en 4.0.62. Le point de retour associe
l’installateur 4.0.60 et la base serveur 4.0.56 corrigée. Le Bureau Pilote
conserve sa version.

Kiara suit chaque affaire dans Conversations. Les audits tiennent compte de
la phase du projet et citent les pièces utilisées. Les questions, les relances,
les notifications et la comparaison des scénarios passent par le fil du projet.
Une modification de planning exige la confirmation finale. Les réglages de
suivi restent accessibles dans la fiche projet. Deux affaires fictives ont été
vérifiées avec Qwen4 avant publication.
[Plan et recette du suivi](../../analyses/plans/PLAN-KIARA-PROACTIVE-PAR-PROJET.md)

Le portail authentifié et le client Windows installé ont passé les contrôles
des 24 vues, des 16 anciennes adresses, de Plus et du cadran d’Apparence. Le
téléchargement signé et les 15 projets ont été vérifiés. Qwen4 a conservé son
processus et EG2 était prêt sur la Quadro P2200 après la bascule. L’installateur
mesure 173 764 927 octets et son SHA-256 est
`fe4478437f5d7e16b03e410ee55c1db7838ee7fecc7d2741036f07162abbabd`.

## Livraison Kiara 4.0.60

Le 15 décembre 2026, le canal Windows et le poste de Fred sont passés en
4.0.60. Le service Projets et le portail restent sur la base 4.0.56 corrigée.
Le Bureau Pilote est inchangé. Le point de retour Windows est la 4.0.59.

Conversations privilégie un fil personnel à l’ouverture. Le sélecteur indique
le projet réel du fil et bloque un envoi si le périmètre affiché diverge.
Le pont Hermes refuse les messages vides et normalise les deux noms de la
réflexion lors de la reprise du fil.

L’installateur Kiara_4.0.60_x64-setup.exe mesure 173 732 047 octets.
Le téléchargement HTTPS a été vérifié avec la clé Ed25519 du canal.
SHA-256 `18b6fea0ad47ec67f9820eea3bf01439565b0a2e13d08e9b5d64c4b691f39e62`.

Les trois composants installés correspondent au lot de recette. Les contrôles
avant et après bascule sur Windows et le portail authentifié ont validé les
16 accès historiques, les 24 vues, Plus et le cadran avec ses 14 sélecteurs.
La navigation a été testée en 720p, 1080p et 1440p. Les 160 tests de navigation
et les 16 tests du pont et du catalogue ont réussi.

## Livraison Kiara 4.0.59

Mise à jour du client Windows publiée le 13 décembre 2026. L’installateur
`Kiara_4.0.59_x64-setup.exe` mesure 173 727 945 octets et porte le SHA-256
`f1da6386a8b8eaa62c7513d7cbc71dc2182442521c9ea8c7c57d5b86fcb9cf25`.
Le manifeste `kiara-4.0.59.json` est signé avec la clé Ed25519 du canal, comme
la 4.0.58. Le point de retour est la 4.0.58.

La 4.0.59 intègre le correctif [8b754c0](https://github.com/Karenax/serveur-ia/commit/8b754c003fbadc1ec833d4ddac0bbcda47bba980)
du chat décrit ci-dessous : la propriété `phase` n’est plus ajoutée au message
sauvegardé (elle reste sur l’élément HTML), et le portail privé adopte la
révision annoncée par Hermes uniquement pour le tour actif terminé sans erreur
d’historique. Elle conserve l’indicateur animé et la réflexion streamée de la
4.0.58, ainsi que le correctif de liaison Hermes aux réponses.

Le poste de production a été installé en 4.0.59 : `DisplayVersion` et
`Kiara.exe` en 4.0.59, relais
`5a27afea6d44aaf0ccb877acec6239f31af3abd6e5fed04ea8dd8cd847bee516` et capture
`4d65df0a0d1fc51dc04892bf817c42480bfa7af87c05d3c62fdea5ad8cb8ea1b`.
Le canal local annonce `desktop_version: 4.0.59` et le téléchargement a été
vérifié avec le SHA-256 ci-dessus. Le `chat.html` servi par le nouveau relais
contient l’indicateur animé sans propriété `phase` sur le message. Un envoi
complet via le relais local répond « OK. ».

Le service Projets et le portail conservent la base 4.0.56 avec l’interface
web corrigée et le correctif Hermes. Le lot de publication est dans
`installation-kiara/lots/4.0.59`.

## Correctif du chat en 4.0.58

Le 13 décembre 2026, le correctif [8b754c0](https://github.com/Karenax/serveur-ia/commit/8b754c003fbadc1ec833d4ddac0bbcda47bba980)
a été appliqué au relais Windows du poste de Fred et au formulaire du portail
privé sur la base 4.0.56. Le lot Windows 4.0.58 publié reste inchangé.

### Diagnostic et correction

- **Windows — « Message invalide ».** Le formulaire ajoutait la propriété
  `phase` à la réponse en préparation. La validation de l’historique refusait
  cette propriété avant l’appel à Hermes. Dans `client-qwen/chat.html`,
  `setReplyPhase` conserve désormais cet état sur l’élément HTML uniquement.
  Le test direct du relais contournait cette sauvegarde préalable.
- **Portail — saisie bloquée après une réponse.** Hermes enregistrait déjà la
  réponse. La sauvegarde suivante utilisait l’ancienne révision et recevait
  HTTP 409. Le portail adopte la révision annoncée si elle suit immédiatement
  la révision locale et correspond au tour actif terminé sans erreur
  d’historique dans la conversation courante. Un saut de révision ou un autre
  tour reste soumis au contrôle de conflit.

### Vérifications en production

| Parcours | Résultat observé |
| --- | --- |
| Client Windows installé, Qwen4 | Réponse « 17 plus 26 font 43. » en 5 s. Question et réponse enregistrées sur le serveur avec le même identifiant de tour. Second envoi et réouverture du fil non vérifiés sur Windows. |
| Portail privé authentifié | Avant correction, réponse 37 suivie d’un conflit 409. Après correction, réponses 42 puis 84 dans le même fil. Les trois réponses sont présentes après rechargement. |

Le test `client-qwen/test_thinking_ui.cjs` vérifie l’absence de `phase` dans
l’historique et les conditions d’adoption de la révision. Il a réussi, de même
que l’autotest du relais compilé.

### Relais installé et retour arrière

| Fichier | SHA-256 |
| --- | --- |
| `D:\Kiara\Kiara\kiara-relay.exe` | `97bd02e85e5cb68b133ae9c92ba30d54528fa38e74337b3d96d34d252e341822` |
| `D:\Kiara\Sauvegardes\kiara-relay-4.0.58-avant-chat.exe` | `0d7b6098b3467600e4200741978be85337fcc95ae9790a8191700c4091b7a925` |

Pour annuler uniquement le remplacement local, fermer Kiara, vérifier l’arrêt
du relais et l’empreinte de la sauvegarde, puis recopier celle-ci à la place
du relais installé. Vérifier l’empreinte avant de relancer Kiara. Ce retour
rétablit aussi le défaut d’envoi de la 4.0.58 initiale.

## Livraison Kiara 4.0.58

Mise à jour du client Windows publiée le 13 décembre 2026. L’installateur
`Kiara_4.0.58_x64-setup.exe` mesure 173 735 563 octets et porte le SHA-256
`fc15be457b67d1fa7169b548b200b1cb383d7474583e4bbd39468f0bbfc2c8f3`.
Le manifeste `kiara-4.0.58.json` est signé avec la clé Ed25519 du canal, comme
la 4.0.57. Le point de retour est la 4.0.57.

La mise à jour remplace l’astérisque « Assistant » par un indicateur circulaire :
animation lente au repos, rotation pendant la requête, la réflexion et la
rédaction, arrêt à la réponse terminée. La réflexion reçue en flux s’ouvre en
direct (« Réflexion en cours… ») puis se replie à la fin du tour.

Elle embarque aussi le correctif de liaison Hermes : l’identifiant du run
admis est conservé pour le thread fournisseur qui perd le contexte, avec repli
sur le run actif unique. Les réponses qui restaient sans retour sont revenues :
un test complet via le relais local a répondu « OK. » en 4,2 s après le
redémarrage d’Hermes. Les 15 tests `test_hermes_inference` et
`test_hermes_conversations` passent, ainsi que les tests d’interface de
réflexion et de conversation.

Le poste de production a été installé en 4.0.58 : `DisplayVersion` et
`Kiara.exe` en 4.0.58, relais
`0d7b6098b3467600e4200741978be85337fcc95ae9790a8191700c4091b7a925` et capture
`4d65df0a0d1fc51dc04892bf817c42480bfa7af87c05d3c62fdea5ad8cb8ea1b`.
Le canal local annonce `desktop_version: 4.0.58` et le téléchargement a été
vérifié avec le SHA-256 ci-dessus. Le `chat.html` servi par le nouveau relais
contient l’indicateur animé et le streaming de réflexion, sans l’ancien
astérisque.

Le service Projets et le portail conservent la base 4.0.56 avec l’interface
web corrigée et le correctif Hermes. Le lot de publication est dans
`installation-kiara/lots/4.0.58`.

## Livraison Kiara 4.0.57

Mise à jour du client Windows publiée le 13 décembre 2026 à 16 h 50 (heure de
Paris). L’installateur `Kiara_4.0.57_x64-setup.exe` mesure 173 731 625 octets et
porte le SHA-256 `ca4b91087776e8b78d106d9fbe62d35c53a747d85bf590ec19a4a2460c2841bb`.
Le manifeste `kiara-4.0.57.json` est signé avec la clé Ed25519 du canal, comme
la 4.0.56. Le point de retour est la 4.0.56.

La mise à jour apporte les noms de toutes les applications dans la barre, le
menu **Masquer** au clic droit ou avec Maj+F10 avec rétablissement par les
options de la barre, le bouton **Retour** près de **Bureau**, l’écran unique
**Import XProji** avec secours Sage et l’activation de l’import XProji de
production. Elle a été construite avec les 66 tests de la barre, `tsc`, les
builds web et `desktop-pilot`, puis l’auto-test du relais.

Le poste de production a été installé en 4.0.57 : `DisplayVersion` et
`Kiara.exe` en 4.0.57, relais
`1a05ab3384655a30c93f618338496a2fd21decedae96a4ee5cc9d8ab3490b52e` et capture
`4d65df0a0d1fc51dc04892bf817c42480bfa7af87c05d3c62fdea5ad8cb8ea1b`.
Le canal local annonce `desktop_version: 4.0.57` et le téléchargement a été
vérifié avec le SHA-256 ci-dessus. L’endpoint client externe répond 401 sans
jeton, ce qui est attendu.

Le service Projets et le portail conservent la base 4.0.56 avec l’interface
web corrigée. Le lot de publication est dans
`installation-kiara/lots/4.0.57` ; le relais précédent reste dans
`D:\Kiara\Kiara\kiara-relay-avant-20261213-1635.exe`.

## Livraison Kiara 4.0.56

Publication vérifiée le 13 décembre 2026 à 08 h 36 (heure de Paris) : serveur, canal Windows signé, client installé, portail privé et démarrage automatique en 4.0.56. Point de retour : 4.0.55. La recette après bascule a couvert 24 vues, 16 accès historiques, le menu Plus et le cadran d’apparence en trois résolutions sur le portail et le poste Windows. À 09 h 13, le serveur et le client étaient toujours en 4.0.56 et EG2 était actif sur la Quadro P2200.

Le suivi d’avancement est désactivé par défaut pour chaque affaire. L’information est présentée dans une liste, avec sources et historique des exceptions. Les propositions de dates ne modifient pas les dates officielles. Voir le [contrat de suivi d’affaire](../../agent/docs/61_PROJECT_AUTONOMY.md).

SHA-256 de l’installateur signé : `4194e05af45854469c79b837589cc880441229a54879b266f8253156fef20eb6`. Les installateurs, journaux de mise en production, preuves et données du poste restent hors du dépôt.

## Livraison Kiara 4.0.55

Publication vérifiée le 12 décembre 2026 à 18 h 45. Le serveur, le portail privé, le client Windows, le canal signé et le démarrage automatique sont en 4.0.55. Les 15 projets répondent. La console de production affiche les deux modèles et confirme Qwen4 actif. La règle UDP WireGuard référence le pont de la version publiée.

Le sélecteur de la console locale permet de charger **Qwen4 AtomicChat** ou **Qwen3.8 Flash Next** depuis **Calcul & lancement**. La bascule de version conserve le modèle en cours. Le catalogue serveur référence les deux moteurs vérifiés. Le relais Windows, le composant de capture et le bundle du portail reprennent les artefacts de la 4.0.54. La 4.0.54 est le point de retour.

Le SHA-256 de l’installateur 4.0.55 est `629ac5cc74042e81b0c784664233a0f615c051a430366b507bbb0241df475661`. Le lot scellé conserve le manifeste signé du canal, les empreintes des fichiers et les preuves de navigation du portail et de WebView2.

## Livraison Kiara 4.0.54

Publication vérifiée le 12 décembre 2026 à 14 h 23. Le serveur, le portail privé, le canal Windows, le poste Fred et le démarrage automatique sont en 4.0.54. Retour en 4.0.53 vérifié pendant la reprise. Aucun écart fonctionnel autorisé.

Le lot scellé dans `installation-kiara/lots/4.0.54` contient le manifeste Ed25519 et les empreintes des éléments publiés. SHA-256 de l’installateur NSIS : `41387b3146b3be6c52c06a057e096712b917fbc0a767369cca0b6c9d31e52a6e`. La protection en temps réel était désactivée. L’analyse à la demande du paquet final n’a signalé aucune détection. La détection antérieure sur la dépendance reste distincte.

Le service Projets sélectionne le Python livré même au démarrage WMI. Les chemins du pont réseau et des modèles audio sont propres à la version. Les recettes avant et après publication ont couvert les 24 vues, 16 accès historiques, Plus et les 14 sélecteurs du cadran aux trois résolutions. Après bascule, vérification Windows en session normale, portail authentifié via la passerelle locale, téléchargement signé, 15 projets, modèle chargé et écoute WireGuard. Aucun essai depuis un poste distant.

## Candidat Kiara 4.0.54

Préparation du 12 décembre 2026 pour Windows et le portail privé. Le retour
prévu est la [4.0.53](#livraison-kiara-4053). Les deux versions doivent utiliser
`D:\Kiara\donnees-lanceur`. Le profil de développement reste séparé.
Les scripts de publication antérieurs à la migration désignent l’ancien
répertoire et doivent être adaptés avant emploi.

### Changements depuis la 4.0.53

- **Bureau et portail**. La connexion ouvre le Bureau. Conversations permet
  d’y revenir. Le répertoire des applications et le lanceur partagent trois
  groupes. Les favoris et les projets récents restent accessibles. Les menus
  et dialogues gèrent mieux le clavier, la fermeture et le retour du focus.
- **Projet**. Le portefeuille indique code et avancement. Chaque rubrique
  retrouve sa dernière vue. Les 24 vues et les 16 anciennes adresses sont
  conservées. Les informations indisponibles peuvent être redemandées. Les
  erreurs de sauvegarde de la nomenclature sont visibles et la quantité
  saisie peut être renvoyée.
- **Gantt**. La barre d’outils reste accessible en 720p avec une annulation
  disponible. Les propriétés offrent un retour à Général depuis Ressources
  et Champs personnalisés.
- **Fichiers et imports**. Mes fichiers garde les actions accessibles en petite
  fenêtre et distingue une corbeille vide d’un filtre sans résultat. Les
  dépôts invalides sont bloqués. L’import XProji permet de réessayer après
  correction de la configuration. Ces corrections ne valent pas autorisation
  d’ouvrir de nouvelles fonctions en production.
- **Serveur et données**. Les droits projet sont vérifiés dans la recherche,
  les conversations et les traitements IA. Notes et Studio isolent les données
  par compte. La réaffectation des réunions et les imports Sage sont encadrés.
  Les sauvegardes chiffrées incluent les médias des conversations et leur
  propriétaire. Les règles de restauration des anciennes archives sont
  détaillées dans le [suivi technique](../../analyses/2026-12-11-audit-code-et-cloisonnement-kiara.md#suivi-des-corrections-dans-les-sources).
- **Exploitation**. La console corrige l’indication du modèle local. Le pont
  WireGuard utilise Go 1.27.5. Le manifeste serveur relie les sources, la
  bibliothèque partagée, le portail et les imports contrôlés en recette.

### Qualification

La recette de développement sur données fictives a couvert 96 visites de
vues Projet et les formats 1280 × 720, 1920 × 1080 et 2560 × 1440. Elle
précède la constitution du lot. Avant activation, vérifier le serveur préparé,
le portail et le client extrait du paquet, dont les anciennes adresses,
**Plus** et le cadran d’Apparence. Refaire les contrôles sur le portail
authentifié et le client installé après bascule. Aucun écart supplémentaire
de fonctionnalités n’est autorisé.

### État de la préparation du 12 décembre

**Historique du premier essai, avant la reprise réussie.** La production reste en 4.0.53
avec la 4.0.52 comme retour. Microsoft Defender a bloqué l’archive
`nsis-tauri-utils-0.6.1.zip` pendant la préparation de NSIS. Le diagnostic
`Trojan:Win32/Suschil!rfn` concerne cette archive. Aucun installateur
4.0.54 n’a été signé ni distribué. Les manifestes vocaux ont été régénérés
après reconstruction du composant de conversation Windows.

La recette web a utilisé le portail compilé, des scénarios fictifs et une
session authentifiée sur la passerelle existante. Elle confirme notamment
que **Mes fichiers** reste accessible. Elle ne qualifie pas le serveur en
exécution isolée. Les vérifications d’intégrité et d’imports ont porté sur
deux interpréteurs préparés dans le dossier du candidat. Le service Projets
actif utilise encore un autre environnement.

Pour reprendre, résoudre la détection sur la dépendance de construction,
vérifier le [verrou NSIS](../../dependances/nsis-windows.json) et reconstruire
le paquet Windows. Aligner la sélection du Python Projets entre démarrage
et recette sans changer celui du retour. Vérifier les chemins des installateurs
après migration et l’état initial du moteur avant toute bascule. Les scripts
du lot précédent attendent un modèle chargé sur le port 8080. Refaire la
qualification des deux surfaces avec le serveur isolé avant scellement.

## Livraison Kiara 4.0.53

La 4.0.53 livre la refonte du Gantt de Projet et du planning local Windows.
Le lot reprend la 4.0.52, qui sert de point de retour. Le serveur conserve
son schéma de données et les règles de création de projets de la 4.0.52.

Les 619 tests serveur et les 362 tests du Gantt web réussissent. La recette
avec projet fictif valide la liaison de jalons sans date, l’aperçu et les
propriétés dans le portail candidat et dans WebView2 avec l’exécutable exact
extrait de l’installateur. Après bascule, l’ouverture du Gantt, Projet,
le menu **Plus** et le cadran d’Apparence ont été contrôlés dans le portail
privé authentifié et dans Windows installé. La vérification Windows utilise
un profil isolé en HTTPS. Les trois résolutions prévues ont été contrôlées.
Le test de prise en main avec trois utilisateurs reste à faire.

[Manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.53.json) · [Recette Gantt](../../agent/docs/gantt/ergonomie-2026-12-09/RECETTE.md)

## Livraison Kiara 4.0.52

La 4.0.51 sert de point de retour. La 4.0.52 regroupe Projet en cinq
rubriques et conserve les 16 accès historiques. Les tâches, les livrables,
les notes, les comptes rendus et les mails liés ouvrent leur détail dans
Projet. Le passage par un profil isolé a permis de qualifier l’installateur
signé et le portail exacts.

Les 229 tests d’interface et les 44 tests serveur ciblés ont réussi. La
bascule a vérifié le portail authentifié, le Bureau Windows installé, le
démarrage automatique et les 14 projets. Le modèle Qwen est resté chargé.
[Manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.52.json)

## Livraison Kiara 4.0.51

Le lot repart de la production 4.0.50, qui sert de point de retour.
Dans Projet, le sélecteur Windows ouvre les dossiers vus par le poste
client. La création précède l’analyse qui prépare les liens TDAO, TDSP
et Offre. Les données Sage concordantes sur le code affaire complètent
la fiche. La recette a vérifié la reprise de l’analyse en attente avec
un dossier et des données fictifs.

Le premier paquet de recette Windows a été reconstruit après correction
du chemin des ressources d’interface. Les exécutables qualifiés dans
WebView2 correspondent à ceux extraits de l’installateur signé. Le portail
et le Bureau partagent les mêmes ressources compilées.

La publication a été confirmée le 9 décembre à 13 h 49 après mise en
attente des demandes. Le canal signé, le portail authentifié, le poste
Windows installé en HTTPS et son démarrage automatique correspondent à
la 4.0.51. Les 13 projets sont accessibles et Qwen est resté chargé. Les
contrôles ont couvert la création depuis un dossier fictif, les citations
de Conversations, les 16 rubriques de Projet, **Plus** et le cadran.
Les 37 fichiers de livraison et de preuve sont archivés et contrôlés sur
le NAS dans `2026-12-09-Kiara-4.0.51`.
[Manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.51.json)

## Livraison Kiara 4.0.50

Le lot repart de la production 4.0.49, qui sert de point de retour.
Dans Conversations, les repères P et V ouvrent le passage cité dans une
fenêtre du Bureau Windows ou du portail. Selon la source, la fenêtre donne
accès au texte indexé, à la version citée ou au téléchargement de l’original.
La vue Conversations utilise les sources de la 4.0.50. Le reste du bundle
du portail reprend celui de la 4.0.49.

La première tentative a rétabli la 4.0.49 après un HTTP 503 du portail
pendant la mise en attente. La sonde de démarrage reconnaît désormais cette
réponse lorsqu’elle porte l’en-tête de mise en attente. Le contrôle
authentifié est effectué après la réouverture des demandes.

La publication a été confirmée le 9 décembre à 11 h 37. Le canal signé,
le portail authentifié, le poste Windows installé en HTTPS et son démarrage
automatique correspondent à la 4.0.50. Les 13 projets sont accessibles,
Qwen est resté chargé et la mise en attente a pris fin. Les contrôles de Projet,
de **Plus** et du cadran ont été rejoués dans les deux interfaces en 720p,
1080p et 1440p. P1 et P2 ont été vérifiés avec des citations fictives.
Les 32 fichiers de livraison et de preuve sont archivés et contrôlés sur
le NAS dans `2026-12-09-Kiara-4.0.50`.
[Manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.50.json)

## Livraison Kiara 4.0.48

Le lot part de la production 4.0.47. Tous les comptes Kiara authentifiés
peuvent créer un projet. Pour un compte au périmètre limité, le serveur
rattache le nouveau projet à son accès. Les rôles et les autorisations
sur les projets existants continuent de s’appliquer. La console locale
renouvelle son jeton d’administration après un redémarrage du lanceur.

La diarisation des réunions utilise Nemotron 3 sur CPU Windows avec
NeMo-Speech.cpp 0.3.1 et le mode `v3-offline`. Faster-Whisper conserve
la reconnaissance française. Kiara rapproche les blocs consécutifs du
même locuteur et conserve Sherpa pour les séances déclarées à plus de huit
voix. Le lanceur charge les modèles de réunion du dossier
`audio-reunions` de la version et les transmet au processus Agent.
Le réglage `KIARA_PROJECT_MEETING_SPEECH_MODELS_DIR` peut désigner un
autre dossier local.

L’installateur signé et le portail exacts ont passé la recette des 16
rubriques, de **Plus**, du cadran et de ses 14 sélecteurs en 720p, 1080p
et 1440p. Les essais ont couvert la création avec un compte fictif sans
projet attribué, le renouvellement des droits d’administration et une
transcription française sur deux fenêtres avec quatre voix. Le point de
retour est la 4.0.47.

Le 8 décembre à 15 h 59, le canal signé, le portail privé, le client Windows
installé et le démarrage automatique ont été vérifiés en 4.0.48. Les 11 projets
sont accessibles et Qwen est resté chargé. Les contrôles du portail et du
client Windows ont retrouvé **Nouveau projet**, les 16 rubriques de Projet,
**Plus**, le cadran d’Apparence et Nemotron prêt pour les réunions. Le lot signé
4.0.48 a été qualifié avant l’ajout de la mise en attente automatique. La
bascule a utilisé un créneau sans requête. Les preuves vérifiées sont archivées
dans `2026-12-08-Kiara-4.0.48/production` sur le NAS.

## Livraison Kiara 4.0.47

La 4.0.47 part de la 4.0.46 et promeut la refonte de Réunions et ses
réglages associés. La fenêtre présente **Notes**, **Transcription** et
**Compte rendu**. Les séances audio rattachées à un projet et les audios
importés sont traités à leur conservation. La transcription et le brouillon
s’affichent à mesure qu’ils sont prêts. La relecture précède la publication.

Les sources du lot ont passé 340 tests web et 117 tests serveur ciblés.
Le paquet Windows exact et le bundle du portail ont passé la recette des
16 rubriques de Projet, du menu **Plus**, du cadran et de ses 14 sélecteurs
en 720p, 1080p et 1440p. Le parcours de fin de réunion et l’arrivée
automatique du texte et du compte rendu ont été rejoués avec des données
fictives. [Manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.47.json)

Le 8 décembre à 10 h 13, le canal signé, le portail privé, le client Windows
installé en HTTPS et son démarrage automatique ont été vérifiés. Les 11 projets
sont accessibles et Qwen est resté chargé. Les trois onglets de Réunions ont
été contrôlés sur une séance existante dans les deux interfaces. L’accès à
l’audio et à la fiche de référence de 350 fragments a été vérifié en lecture.
La version 4.0.46 est le point de retour. Les preuves sont conservées dans
`2026-12-08-Kiara-4.0.47` sur le NAS.

## Livraison Kiara 4.0.46

La 4.0.46 corrige le chargement du moteur de transcription et le rapprochement
des voix dans les extraits successifs d’un long enregistrement. Quand une
réunion rattachée à un projet est conservée, Kiara lance la transcription puis
prépare le brouillon du compte rendu. La relecture autorise sa publication.
Le candidat part de la 4.0.45, qui sert de point de retour.

Les suites ciblées totalisent 124 tests serveur et 258 tests web réussis,
dont deux au second passage. Les artefacts exacts ont passé la recette des
16 rubriques, du menu **Plus** et du cadran en 720p, 1080p et 1440p. Le paquet
et le manifeste Ed25519 sont conservés avec les sources et les preuves.

Le 7 décembre à 18 h 59, le canal signé, le portail privé, le client Windows
installé en HTTPS et son démarrage automatique ont été vérifiés. Les 11 projets
sont accessibles et Qwen est resté chargé. La séance de référence de 350
fragments a répondu en 78 ms, avec accès à l’enregistrement. Les preuves sont
conservées dans `2026-12-07-Kiara-4.0.46` sur le NAS.

## Livraison Kiara 4.0.45

La 4.0.45 corrige l’ouverture des longues réunions. La fiche lit l’état
déjà enregistré pour chaque fragment. Le contrôle des fichiers reste au
moment du lancement d’une transcription. Pour une séance terminée avec
une seule piste, le lecteur utilise directement le fichier conservé et ne
charge l’audio qu’à la demande. Si l’ouverture expire, **Réessayer** relance
la lecture de la séance.

Sur la réunion de référence, qui compte 350 fragments, la préparation de la
fiche est passée de 11 s à 0,14 s dans une reproduction en lecture seule.
Le candidat part de la 4.0.44, qui sert de point de retour. La recette utilise
les artefacts exacts dans un profil isolé. Le Bureau Pilote se met à jour sur
demande explicite.

La publication a été confirmée le 7 décembre à 17 h 37 sur le serveur, le
poste Windows et le démarrage automatique. La fiche de la séance longue a
répondu en 78 ms via l’API authentifiée. La lecture partielle du fichier
conservé et le téléchargement de l’installateur signé ont réussi. Les 11
projets, le portail et le poste installé en HTTPS ont passé les contrôles.
Qwen est resté chargé. EG2 a calculé un vecteur de 768 dimensions en secours
CPU, déjà actif avant la bascule. Les preuves sont dans
`2026-12-07-Kiara-4.0.45` sur le NAS.

## Livraison Kiara 4.0.44

La 4.0.44 ajoute **Nouveau projet** à côté du sélecteur sur la fiche Projet,
dans le Bureau Windows et le portail. Le bouton ouvre le formulaire existant
et reste réservé aux comptes autorisés à créer des projets. L’accès depuis le
portefeuille est toujours disponible.

Le candidat reprend la 4.0.42 comme base de production. Il ajoute également
la sélection et l’envoi des deux CSV Sage depuis Kiara Windows pour les
propriétaires ayant accès à tous les projets. Les travaux XProji et Conversations
préparés pour la 4.0.43 ainsi que **Mes fichiers** restent dans le périmètre de
développement de cette promotion. Le point de retour prévu est la 4.0.42.

Le 7 décembre, le portail et le paquet Windows exact ont passé la recette
en 720p, 1080p et 1440p. Elle couvre le nouveau raccourci, les 16 rubriques,
le menu **Plus**, le cadran et ses 14 sélecteurs. Un import Sage avec deux
CSV fictifs a réussi dans WebView2. Les suites ciblées totalisent 113 tests
web et 17 tests Sage réussis. L’installateur est identifié par son
[manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.44.json).

Au premier essai de bascule, le service Projets a démarré mais la lecture du
catalogue a renvoyé une erreur 503. Le retour automatique a rétabli la 4.0.42
avec les 11 projets. Au redémarrage, la vérification du catalogue peut désormais
faire jusqu’à trois lectures en cas d’indisponibilité. Elle vérifie toujours la
correspondance des projets avec le catalogue relevé avant la bascule.

Le 7 décembre à 14 h 56, la 4.0.44 a été confirmée sur le serveur, le poste
Windows et le démarrage automatique. Le téléchargement signé, les 11 projets,
les 16 rubriques, **Plus** et le cadran ont été vérifiés. Le modèle Qwen est
resté chargé et EG2 a calculé un vecteur de 768 dimensions sur GPU en float16.
Le client installé a été vérifié en HTTPS dans la session Windows normale,
avec un profil isolé. Le compte authentifié de la recette avait des droits
limités à certains projets. Le contrôle a confirmé que le raccourci de
création ne s’affiche pas pour ce compte, conformément aux droits établis.
Le point de retour est la **4.0.42**. Les preuves sont conservées sur le NAS
dans `2026-12-07-Kiara-4.0.44`.

## Livraison Kiara 4.0.42

Le 6 décembre 2026, la version 4.0.42 a été publiée sur le canal Windows.
Projet retrouve ses 16 rubriques. Le menu **Plus** rend accessibles celles
qui débordent en fenêtre étroite. Le cadran et ses 14 sélecteurs sont
disponibles dans Réglages → Apparence. Les 102 tests de navigation et de
Projet passent, dont les 18 scénarios en échec sur la 4.0.41.

Le paquet Windows exact a été testé dans WebView2 en 720p, 1080p et 1440p.
Le portail privé authentifié en production a affiché les 16 rubriques et
le cadran. Le client Windows installé a affiché les mêmes éléments en HTTPS
avec un profil de vérification isolé. Le poste recevait une erreur de
connexion sur sa route WireGuard.
Les téléchargements depuis la console et le canal Windows
correspondent au [manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.42.json).
Le catalogue des 11 projets, le processus Qwen et WireGuard ont été vérifiés.
EG2 a calculé un vecteur de 768 dimensions en secours CPU.

La construction de production réserve Mes fichiers et Import XProji au
pilote. Le script de démarrage de la 4.0.42 attend jusqu’à 75 secondes
la réponse du lanceur.

La tâche d’ouverture de session lance la 4.0.42. La **4.0.41** est le point
de retour. Les preuves sont dans `2026-12-06-Kiara-4.0.42` sur le NAS.

## Livraison Kiara 4.0.41

La 4.0.41 ouvre le Bureau Kiara même lorsque l’ancienne préférence
d’interface classique est enregistrée. Le lanceur a perdu l’option de
bascule. Réglages → Apparence affiche le cadran et ses 14 sélecteurs.
Les parcours d’ouverture du Bureau, de Projet et d’Apparence ont été vérifiés
sur les bundles web et Windows. WebView2 a affiché le cadran en 720p,
1080p et 1440p depuis l’installateur exact. La suite WorkspaceShell compte
31 tests réussis et 18 échecs lors de la qualification de la version publiée.

Le 6 décembre 2026, la version Windows installée sur le poste Fred a été
mise à jour en 4.0.41 avec conservation du profil. Le Bureau unique et le
cadran ont été vérifiés depuis cette installation. La relance en session
élevée a ensuite activé la 4.0.41 en production et au démarrage automatique.
Les téléchargements complets depuis le canal Windows et la console
correspondent au [manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.41.json).

Le portail authentifié a affiché le cadran, ses 14 sélecteurs et le Bureau
unique. Les mêmes 11 projets et le même processus Qwen ont été conservés.
WireGuard répond et EG2 a calculé un vecteur de 768 dimensions sur la RTX 4080
en float16. La **4.0.40** reste le point de retour.
Le paquet signé, les sources et les preuves de la 4.0.41 sont archivés
dans `2026-12-06-Kiara-4.0.41` sur le NAS.

### Recette de correction de la navigation

Le candidat isolé reprend la navigation du Bureau Pilote et ses 16
rubriques Projet. Les contrôles dans le navigateur et dans WebView2 ont
ouvert les 16 rubriques aux trois résolutions de référence. Le menu
**Plus** conserve les rubriques disponibles quand la fenêtre rétrécit.
Les 18 scénarios de la 4.0.41 ont été rejoués dans la suite de 102 tests,
dont le retour protégé du Studio de réunion vers le Bureau.
Les preuves sont dans `2026-12-06-Kiara-navigation-4.0.41-recette` sur le NAS.
La 4.0.42 met cette correction en production.

## Livraison Kiara 4.0.40

Le 6 décembre 2026, la version 4.0.40 a été mise en production sur le canal
Windows. Elle actualise les réglages d’Apparence sur Windows et le portail
privé. Le paquet de **173 464 817 octets** téléchargé depuis la console et le
canal authentifié correspond au
[manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.40.json).

Les contrôles ont retrouvé le même catalogue de 11 projets, le processus Qwen
chargé et l’écoute WireGuard. Le portail privé sert les ressources de la 4.0.40
et affiche le cadran d’Apparence. EG2 a calculé un vecteur de 768 dimensions
en float32 sur CPU avant et après le redémarrage. Le manque de mémoire vidéo
avait déclenché ce même secours sur les deux versions.

La tâche `Kiara - ouverture de session` démarre le lanceur depuis
`D:\Kiara\versions\4.0.40`. La **4.0.39** reste le point de retour.
Le dossier NAS `2026-12-06-Kiara-4.0.40` contient le paquet, les preuves et
les scripts de bascule. Depuis une session élevée, le script local
`D:\temp\kiara-publication-4040\activer.ps1 -Retour` vérifie le canal et
rétablit le démarrage de la 4.0.39.

## Livraison Kiara 4.0.39

Le 5 décembre 2026, la version 4.0.39 a été mise en production sur le canal Windows.
Le téléchargement complet de **173 463 743 octets** depuis la console et le canal
authentifié correspond au [manifeste Ed25519](../../lanceur/installateurs/kiara-4.0.39.json).
Le pont WireGuard serveur et le relais Windows prennent en charge les routes des
images et des schémas. La **4.0.38** est le point de retour.

Le redémarrage du lanceur a conservé le processus Qwen et les 11 projets. En
production, ComfyUI a généré un PNG en 14,33 s sur la RTX 4080. Hermes a produit
le circuit de validation et renvoyé sa référence dans la réponse. Après le
rendu, la file ComfyUI était vide et EG2 répondait en float16 sur la même carte.
L’assistant IA, le calcul du vecteur et l’index répondaient. La recherche d’un
passage dans un document fictif a été testée dans l’index séparé du Pilote.

La recette Windows a vérifié le clic et le clavier pour le sélecteur de
réflexion et la transmission du niveau au message suivant. Le paquet standard
conserve à l’identique les ressources vocales, du bureau et du planning de la
4.0.38. Les 41 tests ciblés de la livraison ont réussi.

Les preuves et l’installateur sont conservés dans le dossier NAS
`2026-12-05-kiara-production-4.0.39` avec leurs empreintes. Pour revenir à la
4.0.38, restaurer ensemble la sélection du canal et les fichiers serveur du
point de retour `retour-4038`, puis redémarrer le lanceur avec conservation de
l’état du modèle. Les bases d’images et de schémas nouvellement créées sont à
conserver pendant ce retour.

## Livraison Kiara 4.0.38

Le 4 décembre 2026, la version 4.0.38 a été publiée sur le canal Windows.
La signature du manifeste de mise à jour a été vérifiée côté client. Le
téléchargement via la console et le canal Windows pointe vers le même paquet
de 173 371 742 octets. Le [manifeste de distribution](../../lanceur/installateurs/kiara-4.0.38.json)
donne son empreinte SHA-256. Le retour disponible sur le canal est la 4.0.33.

L’extraction du NSIS exact et la comparaison des exécutables ont passé la
recette. Sur profil isolé, le relais extrait et WebView2 ont été vérifiés en
720p, 1080p et 1440p. Les contrôles couvrent l’ouverture du bureau, les fenêtres
indépendantes, la reprise du focus, Conversations native et les applications
ouvertes à droite de la recherche. La recette Chrome du bureau web a été
effectuée séparément. Le cycle NSIS natif avec retour documenté ci-dessous
porte sur la 4.0.33.

## Livraison Kiara 4.0.33

Le portail privé authentifié retrouve les 11 projets. Le bundle servi, le
tri des mails par date de classement, les ressources de Conversations et le
mode Gantt du 0753 ont été vérifiés. La révision du planning du 0753 est
restée identique.

Le canal Windows propose la 4.0.33 depuis la 4.0.32. Le manifeste Ed25519
et l’empreinte du téléchargement HTTPS complet concordent. Les exécutables
extraits démarrent avec WebView2 et retrouvent les deux palettes, le
brouillon et le planning dans un profil de recette isolé. Le 3 décembre 2026,
le paquet du canal a passé le cycle NSIS natif 4.0.32 → 4.0.33 → 4.0.32 dans
un compte Windows standard de la VM de recette. La 4.0.32 constitue le point
de retour. Reçu du paquet publié (`\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves\E-Kiara\archives-dependances\windows-nsis-vm-20261202\tests-qemu\nsis-publie-natif-valide.json`)

Les preuves du canal et du téléchargement figurent dans `D:\KRecette\publication-433`.
Le 3 décembre, le téléchargement complet depuis le canal HTTPS actif a été
rapproché de l’installateur exact testé dans la VM. Les manifestes Ed25519 de
la 4.0.33 et de la référence 4.0.32 ont été vérifiés avec la clé épinglée dans
le profil Kiara. Les deux installateurs ont le statut Authenticode `NotSigned`.
Preuve du canal actif (`\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves\E-Kiara\archives-dependances\windows-nsis-vm-20261202\canal-actif-20261203\canal-https.json`)

## Livraison Kiara 4.0.32

Le mode Gantt, la fiche latérale et l’éditeur partagé hors ligne ont passé
la recette du 0753. La mise à niveau NSIS de la 4.0.31 à la 4.0.32 a été
exécutée dans un compte Windows standard isolé. Les réglages chiffrés,
le brouillon et le fichier local ont été conservés. Le relais installé
ouvre le planning et valide l’aperçu, l’application et l’annulation.

Le paquet Windows est vérifié par empreinte SHA-256 et signature Ed25519
du canal. La 4.0.31 constitue le point de retour. Les preuves sont dans
D:\KRecette\publication-432.

Publication vérifiée le 28 novembre 2026 à 11 h 33. Le portail authentifié
retrouve les 11 projets et ouvre le mode Gantt et la fiche latérale du
0753. La révision du planning est identique avant et après ce contrôle.
Le canal Windows propose la 4.0.32 depuis la 4.0.31. Le téléchargement
HTTPS complet de 172 870 702 octets correspond au manifeste signé.

## Livraison Kiara 4.0.31

Les modes clair et sombre disposent de deux palettes indépendantes. Le
bouton **Rétablir les couleurs par défaut** au-dessus des sélecteurs rétablit
le mode affiché. Le mode système suit la palette active. L’ancienne palette
commune est reprise dans le mode actif lors de sa conversion.

Publication vérifiée le 28 novembre 2026 à 09 h 22. Le portail authentifié
retrouve les 11 projets et la chronologie du 0753. L’apparence est commune
aux vues de projet et de conversation. Les couleurs restent indépendantes
entre modes et survivent au rechargement. Le canal Windows propose la mise
à jour depuis la 4.0.30. Le paquet HTTPS signé a été téléchargé intégralement
et ses 172 708 195 octets correspondent au manifeste.

Le point de retour est la 4.0.30. Le manifeste, le paquet Windows, l’index du
portail et les ressources de Conversations sont conservés. Les preuves de
publication sont dans D:\KRecette\publication-431.

## Livraison Kiara 4.0.30

Le 27 novembre 2026, le portail authentifié a confirmé une seule rubrique
Apparence. La recette a appliqué les couleurs à Projets, au diagramme du
0753 et à Conversations, puis vérifié la réinitialisation et la redirection
de l’ancien lien. Un client 4.0.29 a téléchargé intégralement le paquet
4.0.30 en HTTPS. Le manifeste Ed25519 et son empreinte correspondent.

La mise à jour sur le poste Windows a été vérifiée dans le client Tauri
installé. Le menu Réglages affiche une seule rubrique Apparence. Le fond
personnalisé est visible dans Conversations après redémarrage, dans la
liste Projets et dans le diagramme du 0753.

Le premier contrôle a expiré en revenant au diagramme depuis les réglages,
ce qui a déclenché le retour automatique à la 4.0.29. La seconde bascule
a validé la palette dans plusieurs onglets de la même session authentifiée.

La page **Réglages → Apparence** partage une palette entre Conversations,
Projets, le Gantt et le planning hors ligne. L’ancien lien ouvre la rubrique
unifiée quand l’espace de travail est disponible. La recette contrôle aussi
la réinitialisation des couleurs et leur persistance après rechargement.

Le point de retour est la 4.0.29. Le manifeste, le paquet Windows, l’index du
portail et les ressources de Conversations sont conservés. Les preuves de
publication sont dans D:\KRecette\publication-430.

## Livraison Kiara 4.0.29

Le 27 novembre 2026, un client déclaré en 4.0.28 a reçu la 4.0.29 depuis
le canal Windows. Les 172 706 780 octets téléchargés en HTTPS correspondent
au manifeste Ed25519. Le portail authentifié propose le même installateur
et retrouve les 11 projets. Strata a conservé son processus.

La recette Windows a remplacé les binaires extraits des deux installateurs
dans un dossier isolé avec le même profil de test. Le relais 4.0.28 a
reproduit le refus. Après passage à la 4.0.29, la palette, le thème et la
police sont enregistrés puis relus après redémarrage. Le brouillon déjà
enregistré est conservé, y compris après réinitialisation de la palette.

Le relais Windows accepte le champ `appearance_colors` que le client envoie
avec ses préférences, y compris une palette vide. Les couleurs sont validées
par rôle et les brouillons gardent leur contenu lors de la sauvegarde et de
la réinitialisation de la palette.

Si la 4.0.28 affiche « Réglages invalides. » en appliquant la mise à jour,
fermer Kiara et télécharger l’installateur Windows depuis le portail
authentifié. Le bouton intégré tente de sauvegarder ces préférences avant
de démarrer l’installation.

La preuve de construction et les contrôles sont dans
`D:\KRecette\publication-429`. Le point de retour du canal est la 4.0.28.
Le portail garde les ressources qualifiées avec la 4.0.28. Le lanceur est
redémarré pour sélectionner le nouveau manifeste et l’installateur.

## Livraison Kiara 4.0.28

Publication vérifiée le 27 novembre 2026. Le canal Windows propose la 4.0.28
au client 4.0.27. Le manifeste Ed25519 et les 172 704 309 octets téléchargés en
HTTPS correspondent au paquet qualifié. Le client extrait de cet installateur
a aussi rejoué le parcours hors ligne sur la copie du 0753 dans WebView2.

Les entrées HTTPS `/kiara/` et `/agent/` répondent. La session authentifiée a
retrouvé les 11 projets et ouvert le diagramme du 0753, avec la grille des tâches
et la chronologie. L’empreinte du JavaScript servi correspond à celle du build.
Strata a conservé son processus. Une sauvegarde chiffrée du lanceur et des
données Projets a été vérifiée et sa copie sur le NAS a été confirmée.

Le premier contrôle suivait une URL incorrecte du planning et a déclenché le
retour automatique à la 4.0.27. La publication a réussi après correction de la
route du contrôle.

La 4.0.28 livre le nouvel éditeur de Gantt. Le diagramme s’ouvre dans
**Projets → Planning**. Il réunit la chronologie et le tableau des tâches,
l’édition avec aperçu avant application, les dépendances et l’historique.

La recette pilote a utilisé une copie du projet 0753. Elle couvre l’import
et le réexport dans GanttProject, l’annulation, la réouverture après
enregistrement hors ligne et l’arbitrage des révisions au retour en ligne.
Le portail et le client Windows ont été construits au commit `60adca3`.

Le point de retour est la 4.0.27. Le manifeste et l’installateur Windows,
l’index et les ressources du portail, ainsi que les fichiers serveur
modifiés pour cette version, sont conservés. Les journaux et les preuves
de publication sont dans `D:\KRecette\publication-428`.

## Livraison Kiara 4.0.27

Le 26 novembre 2026 à 20 h 44 (heure de Paris), le canal Windows a proposé
la 4.0.27 à un client déclaré en 4.0.26. Le manifeste Ed25519 et les
172 703 272 octets téléchargés en HTTPS correspondent à l’installateur qualifié.
La bascule utilise le commit `56594ea` et le client a été construit au commit
`823709b`.

Les deux entrées HTTPS `/kiara/` et `/agent/` répondent. La recette authentifiée
a vérifié le bundle du portail, retrouvé les 11 projets, lu un planning et
ouvert son diagramme. Strata a conservé son processus pendant la bascule.

La préparation a vérifié sur une copie la migration additive de la colonne
`rates` pour les anciennes bases Gantt. Une sauvegarde chiffrée protégée a été
vérifiée sur D: et recopiée sur le NAS avant le redémarrage. L’installateur et
le manifeste 4.0.26, le sélecteur de canal et l’index de portail précédents sont
conservés pour le retour. Les preuves et le journal sont dans
`D:\KRecette\publication-427`.

## Livraison Kiara 4.0.26

Le 24 novembre 2026 à 13 h 45 (heure de Paris), le canal Windows a proposé
la 4.0.26 à un client déclaré en 4.0.25. La signature Ed25519 du manifeste et
le téléchargement HTTPS complet ont été vérifiés. Les 11 projets sont
disponibles et Strata a conservé son processus.

La vérification authentifiée du portail a sélectionné un projet et a
actionné la case Éphémère dans la barre de Conversations. Elle a retrouvé
la discussion enregistrée dans Historique, ouvert une source citée et
retrouvé le brouillon personnel au retour.

Les trois exécutables de l’installateur et les six ressources Conversations
du relais ont été vérifiés. Les 491 ressources vocales correspondent à la
4.0.25. La recette WebView2 du paquet extrait a vérifié la navigation, les
sources et le téléchargement de l’original sur données fictives.

Les preuves sont dans `D:\KRecette\publication-426`. L’installateur et le
manifeste 4.0.25 sont conservés pour le retour.

## Livraison Kiara 4.0.25

Le 24 novembre 2026 à 12 h 36 (heure de Paris), le canal Windows a proposé
la 4.0.25 à un client déclaré en 4.0.24. La signature Ed25519 du manifeste et
le téléchargement HTTPS complet ont été vérifiés. Le service Projets a
retrouvé les 11 projets et Strata a conservé son processus.

Sur le portail privé authentifié, la recette a activé l’assistant dans
Conversations, rouvert une discussion de projet et ouvert une source citée.
La zone de messages et le composeur sont restés en place. Le retour à la
conversation personnelle a restauré le brouillon. La fiche projet affichait
son assistant à droite.

Les trois exécutables de l’installateur ont été vérifiés. Le relais contient
les sept ressources Conversations du candidat et les 491 ressources vocales
de la 4.0.24 à l’identique. La recette WebView2 avec le binaire extrait a
contrôlé la navigation et l’accès à l’original sur des données fictives.

Les preuves et l’index de retour du portail sont dans
`D:\KRecette\publication-425`. L’installateur et le manifeste 4.0.24 sont
conservés pour le retour.

## Livraison Kiara 4.0.24

Le 24 novembre 2026 à 09 h 35 (heure de Paris), le canal Windows a proposé
la 4.0.24 à un client déclaré en 4.0.23. Le manifeste Ed25519 et le
téléchargement HTTPS complet ont été vérifiés. Le catalogue compte toujours
11 projets et Strata a conservé son processus.

Le CSS partagé modernise les thèmes et le composeur. Le repère actif laisse
l’icône lisible dans la barre repliée. Le relais extrait embarque le CSS du
commit `e22d20b`. Les 39 suites partagées et les 1 238 tests du portail passent.
WebView2 a passé les recettes de navigation, des sources et des réglages en
720p, 1080p et 1440p. Le contrôle authentifié a ouvert le Correcteur et vérifié
Conversations, la recherche documentaire en lecture seule, Réunions et Activité.

Le dossier `D:\KRecette\publication-424-corrigee` conserve les preuves, le sélecteur
et le CSS de retour à la 4.0.23. Le script vérifie les fichiers de retour avant
la bascule. Le remplacement et la restauration des deux fichiers ont été
testés sur des copies. L’installateur et le manifeste 4.0.23 restent disponibles.

## Livraison Kiara 4.0.23

Le 21 novembre 2026 à 09 h 28, Kiara 4.0.23 a été vérifiée en production sur le
canal Windows et le portail privé. Le lanceur a retrouvé les 11 projets et
Strata a conservé le même processus. Les deux entrées HTTPS ont répondu.
Le portail authentifié a servi le nouveau bundle et les métadonnées de session
sans jeton. Les pages Réunions et Activité et la recherche groupée en lecture
seule dans Documents ont répondu.

Le relais extrait du candidat a été vérifié avec un profil isolé. L’hôte Tauri
extrait a passé la recette WebView2 en 720p, 1080p et 1440p. Le téléchargement
HTTPS complet de l’installateur a correspondu au manifeste Ed25519 depuis un
client 4.0.21. L’installateur suit le canal Windows sans Authenticode. Le
complément Max téléchargeable `vocal-rt-153a134e7cc7496f` a également passé la
vérification de signature et de téléchargement complet en HTTPS.
Le serveur utilise la même révision de Max. Les poids existants ont été
vérifiés et réutilisés. La sonde native a retrouvé deux cartes Vulkan et le
service a confirmé sa disponibilité après activation.

Les preuves, l’index du portail 4.0.22, les sources serveur du point de retour
et le complément Max précédent sont conservés sous
`D:\KRecette\publication-audit-423`. Le retour 4.0.22 rétablit ces fichiers, puis
redémarre le lanceur en préservant le moteur. L’installateur 4.0.22 reste dans
le catalogue des versions. `runtime-max-avant.json` conserve le pointeur Max
du serveur avant activation.

## Livraison Kiara 4.0.22

Le 20 novembre 2026 à 11 h 20, la vérification en production a retrouvé les
11 projets et le nouvel écran Documents sur le portail privé. Elle a confirmé
la recherche groupée, les huit types actifs et la vue en lecture seule.
Depuis un client 4.0.21, le canal HTTPS a proposé la 4.0.22. Le contrôle a
vérifié la signature Ed25519 du manifeste et le téléchargement complet de
l’installateur.

Les preuves `production-verifiee.json` et `canal-client-verifie.json`, ainsi
que les fichiers conservés pour le retour à la 4.0.21, se trouvent dans
`D:\KRecette\publication-documents-422`.

## Livraison Kiara 4.0.16

Conversations adopte la navigation Kiara dès la réponse du portail privé
ou du relais Windows authentifié. Les préférences d’apparence sont reprises
dès le début du chargement et l’état des brouillons partage la ligne de
l’historique sous le composeur.

La recette a retardé l’historique et le catalogue en 720p, 1080p et 1440p.
La largeur de la barre et la position du composeur visible sont restées
stables en clair et en sombre. L’installateur a passé la recette WebView2
et sa signature de manifeste a été vérifiée. Les preuves sont conservées
sous D:\KRecette\conversations-416 avec la procédure de retour à la 4.0.15.

## Livraison Kiara 4.0.15

Le correctif serveur de la 4.0.15 permet à chaque compte d’enregistrer ses
préférences de réunion et ses critères pour les huit trames documentaires.
Les traitements suivent le créateur de la séance. Les recherches de trames
et leur historique suivent le compte qui lance la recherche. Les critères
communs servent de point de départ aux comptes sans version personnelle.
Le propriétaire conserve les réglages des moteurs et les critères communs
dans les sections d’administration. Les preuves du déploiement et les recettes
sont dans D:\KRecette\preferences-personnelles-415.

Le 18 novembre 2026, la navigation des réglages a été harmonisée sur le
portail privé et sous Windows. Les 17 entrées Windows et les 14 entrées
du portail conservent le menu à gauche. Les formulaires pris en charge
apparaissent à droite. Les boutons Précédent et Suivant restaurent la
rubrique sélectionnée.

Les parcours ont été vérifiés avec des données fictives en 720p, 1080p
et 1440p, avec l’installateur candidat pour WebView2. Le téléchargement
signé, les deux accès HTTPS et les 11 projets ont été contrôlés en
production. Le moteur d’inférence a conservé son processus.

Les preuves et le script de retour à la 4.0.14 sont conservés sous
D:\KRecette\publication-415. Le retour complet du portail comprend
l’index compilé et la restauration du code du panneau côté serveur.

## Livraison Kiara 4.0.14

Le 18 novembre 2026, le canal Windows et le portail privé ont reçu la
navigation principale de 216 px et l’ouverture directe des réglages de
l’appareil et du compte. Le bouton de retour ramène à l’espace de travail.

Le portail et l’installateur Windows ont passé la recette à 720p, 1080p et
1440p. Le téléchargement signé, les deux accès HTTPS et le catalogue de
11 projets ont été contrôlés après publication. Le moteur d’inférence a
conservé son processus.

Les preuves se trouvent dans D:\KRecette\publication-414. La commande
`publier.ps1 -Retour` y rétablit le canal Windows et l’index du portail
compilé de la 4.0.13. Les anciennes ressources de Conversations sont
conservées dans le dossier `conversations-4.0.13`.

## Livraison Kiara 4.0.13

Le 18 novembre 2026 à 19 h 48, le canal Windows et le portail privé ont
reçu les quatre lots de l’[audit de cohérence](../2026-11-18-coherence-interface/RAPPORT.md).
Les nouveaux réglages, Notes et les accès aux parcours transversaux figurent
dans le [guide Kiara](../../GUIDE-ASSISTANT-KIARA.md#retrouver-les-réglages).

La recette a contrôlé les trois exécutables extraits de l’installateur,
les panneaux de réglages dans WebView2 et le manifeste Ed25519 avec la clé
du canal existant. L’empreinte SHA-256 de l’installateur téléchargé depuis
le canal est 00187d85bfc12041b237abc77b5d92970d6d0d3098e9ee7db910cccb417225af. Les deux entrées HTTPS ont répondu 200
avec le nouveau rendu de connexion. Le catalogue a conservé ses 11 projets
et le processus d’inférence est resté actif.

Les preuves et les scripts sont sous D:\KRecette\publication-413.
En cas de retour, publier.ps1 -Retour rétablit le canal Windows et le
portail compilé 4.0.12. Les ressources précédentes de Conversations sont
conservées dans conversations-4.0.12. La réinstallation locale se fait
séparément avec l’installateur de la version voulue, Kiara fermé.

Le client Windows de Fred a été mis à niveau de la 4.0.8 à la 4.0.13.
Le registre et les trois exécutables ont été contrôlés. Conversations et
Réglages ont répondu 200 via le relais installé avec le bundle publié.

## Audit des réglages de Kiara 4.0.11

La passe a comparé les réglages du client Serveur IA historique, la 4.0.10
distribuée et le portail qui l’accompagne. Les actions du poste reprennent les
écrans et les contrôles de signature existants du client Windows.

| Priorité | Constat | Correction et vérification |
| --- | --- | --- |
| P1 | Les mises à jour se trouvaient derrière « Compte et appareil », puis dans un second écran. | **Réglages → Mises à jour** figure dans la page du portail Windows. Un client 4.0.10 ouvre ses onglets locaux. Un client 4.0.11 ouvre directement l’onglet Mises à jour. |
| P1 | Depuis Conversations, le bouton Réglages dépendait de l’ouverture du portail. Une coupure pouvait empêcher d’atteindre les réglages de connexion. | Conversations ouvre les réglages locaux. Le bouton **Réglages du portail** revient aux réglages serveur en ligne. Accès local et message d’erreur de vérification rejoués hors connexion. |
| P1 | Statistiques, transcription, recherche documentaire, modèles de livrables et de documents et maintenance dépendaient du menu « … ». | Les 11 rubriques sont visibles à l’ouverture. Les parcours de navigation, le chargement différé, la reprise après erreur et la protection des modifications en cours sont couverts par les tests du portail. |
| P2 | Les réglages audio et de notifications se trouvaient dans des pages différentes. Dans le web privé, les préférences de lecture étaient accessibles depuis Conversations. | Les accès Windows à la connexion, à l’API et aux intégrations, à la mémoire, au vocal, à la dictée et aux préférences de notification figurent dans Réglages. Le navigateur donne accès à Mon accès et Lecture des conversations. |

La navigation a été rejouée dans WebView2 à 1280 × 720, 1920 × 1080 et
2560 × 1440 avec les binaires extraits de l’installateur 4.0.11. La recette a
utilisé des données fictives et simulé la disponibilité et le lancement de la
mise à jour. Le parcours de secours emploie les ressources du relais 4.0.10.
Les 85 tests ciblés du portail, les 18 tests de transport Windows exécutés et
la suite de navigation et de récupération Windows ont réussi.

La bascule du 18 novembre à 13 h 57 a vérifié l’installateur signé, les deux
entrées HTTPS, les 11 projets et le processus Qwen. Le téléchargement donne
le SHA-256 `de65111d87c68e5cb108d9d0502e0c7139f51055d814948fc5a2c6343f283102`.
Les captures, la preuve de bascule et les références de retour sont sous
`D:\KRecette\reglages-410`. Le script `publier.ps1 -Retour` remet le canal et
l’index du portail 4.0.10 en préservant l’état de Qwen.

## Correctif d’interface 4.0.10

La comparaison de la 4.0.9 avec la 4.0.8 a porté sur Conversations, Vocal,
le Correcteur, l’historique et l’Assistant de projet. Les contrôles du
portail privé ont utilisé le rendu du serveur avec des données fictives.

| Priorité | Régression constatée | Correction |
| --- | --- | --- |
| P1 | Vocal et Correcteur étaient dans les options de rédaction. Le seul micro visible démarrait la dictée. | Boutons Vocal et Correcteur dans le composeur Windows. Le clavier ouvre Vocal et place le focus sur son titre. |
| P1 | En 720p, les ondes repoussaient le bouton de démarrage du vocal sous la partie visible. | La visualisation s’ajuste à la hauteur disponible pour garder le bouton de démarrage visible. |
| P1 | Les commandes de reprise d’historique et d’enregistrement d’un échange projet dépendaient d’un menu fermé. | Les actions de reprise et le statut d’enregistrement restent visibles lorsque l’intervention est nécessaire. Le rattachement des sources se fait depuis l’Assistant de projet. |
| P1 | Après une réflexion sans réponse finale, le menu extérieur masquait l’action proposée. | « Réessayer sans réflexion » s’affiche lors de l’erreur si le modèle permet ce réglage. |
| P1 | Le web privé présentait des commandes microphone et des rubriques d’appareil sans relais local. | Vocal explique où ouvrir le client Windows. Les entrées Connexion au serveur, Mises à jour et API locale sont retirées de la navigation du navigateur. |
| P2 | Le modèle, la réflexion, les sources et les choix de session projet avaient perdu leur accès direct. Le bouton Historique occupait toute une ligne de la barre. | Le modèle, la réflexion, les sources disponibles, l’historique de projet et le mode éphémère sont accessibles dans leurs vues. Historique et Nouvelle conversation partagent la barre, avec retour du focus au clavier. |

La recette a ouvert Conversations et Vocal dans WebView2 en 1280 × 720,
1920 × 1080 et 2560 × 1440. Aux mêmes tailles, le rendu du web privé a passé
le parcours Historique au clavier et l’ouverture de l’aide Vocal. Les suites
du client Windows et de la passerelle web ont donné 309 et 5 réussites.
Les scénarios vocaux Low et Max utilisent une reconnaissance et un son
simulés. L’essai sur microphone physique reste à faire.

La **4.0.10** a été activée le 18 novembre à 12 h 15, heure de Paris. Le
téléchargement de production correspond au manifeste Ed25519 du canal et au
SHA-256 `c734c954382430787ddd7e65d58fc14f3a5f8ffc96a4812895f7ff7fde52b362`.
Les entrées `/kiara/` et `/agent/` répondent en HTTPS. Les 11 projets sont
présents et Qwen a gardé son processus pendant la bascule.

Les preuves de recette et de bascule sont sous
`D:\KRecette\correctif-interface-4.0.10`. Le script `publier.ps1 -Retour`
rétablit le canal Windows 4.0.9 en conservant Qwen chargé. Pour revenir aussi
sur les écrans web de Conversations, reprendre les fichiers sous `client-qwen`
dans `sources-conversations-4.0.9.zip`. Les données et le portail Projets
gardent leur procédure de reprise décrite ci-dessous.

### Typographie du portail

Le 18 novembre à 13 h 22, Segoe UI a été rétablie sur le portail chargé par
Kiara 4.0.10, avec la police système en secours. La recette a vérifié Projets,
Notes, Mails et Réunions dans Chrome et WebView2 en 720p, 1080p et 1440p.
Les 238 tests ciblés du portail passent. La publication des ressources a
conservé le processus Qwen et le catalogue de 11 projets. Le rapport de
production et l’index précédent se trouvent sous
`D:\KRecette\typographie-serveur-ia`.

## Livraison Windows et web du 18 novembre 2026

**Kiara 4.0.9** a été activée à 11 h 43, heure de Paris. Le canal classique
continue de servir la 3.5.63. Le portail ajoute Notes et regroupe les corrections
de reprise de navigation, de capture audio, de projection des notes et de
sauvegarde consignées dans le [suivi d’architecture](../2026-11-16-architecture-interface/AVANCEMENT.md).

- **Windows.** Les trois exécutables extraits du NSIS correspondent aux binaires
  de recette. Le manifeste Ed25519 est vérifié avec la clé du canal existante et
  les octets téléchargés depuis le lanceur correspondent au SHA-256
  `a2c85c74c55a8533901a179da6fd11ebce776d9679c4b94a96baf8ecdaae7d2b`.
  L’installateur est distribué sans Authenticode. La recette du candidat a
  exécuté WebView2 depuis les binaires extraits et simulé le collage d’une image.
  L’installation et la rétrogradation natives de ce NSIS restent à qualifier.
- **Suites Windows.** Le client compte 309 tests réussis et 24 ignorés. Le
  lanceur compte 672 tests réussis et un ignoré. Les tests du démarrage et du
  contrôle de taille des requêtes ont été alignés sur le comportement livré.
- **Portail.** Les 1 228 tests d’interface ont réussi. Notes a été ouvert dans
  WebView2 en 1280 × 720, 1920 × 1080 et 2560 × 1440 avec un projet fictif. Le
  passage du paquet précédent au candidat puis retour a conservé les écritures
  de recette et les refus hors périmètre.
- **Production.** Les 11 projets, leurs identifiants et états ont été comparés
  avant et après redémarrage. L’ERP passe les contrôles SQLite d’intégrité et de
  clés étrangères et contient les trois nouvelles tables de notes personnelles.
  `/kiara/` et `/agent/` répondent 200 en HTTPS. Le PID Qwen est resté le même.
- **Point de reprise.** Les empreintes de la paire chiffrée du 18 novembre à 03 h
  concordent sur D: et sur le NAS. Le contrôle de cette paire porte sur ses
  empreintes. Les preuves de la livraison, le sélecteur et l’index précédents,
  ainsi que le ZIP serveur de référence, sont sous
  `D:\KRecette\livraison-1794997317710`.

Pour revenir au canal 4.0.8, rétablir le sélecteur `releases.py` et l’index
conservés sous `retour-production`, puis lancer le redémarrage documenté en
préservant l’état de Qwen. Les ressources du portail 4.0.8 sont conservées.
Pour un retour complet du service, utiliser aussi le ZIP serveur de référence
et les contrôles de la section [Revenir en arrière](#revenir-en-arrière).

## Historique de la fusion

La première mise en service porte sur les écrans et le routage. Conversations conserve les API et les identifiants des fils existants. Le catalogue de recette laisse les projets et leurs objets dans leurs bases propriétaires. Une migration des données, si elle s’avère nécessaire, fera l’objet de sa propre répétition et de son propre point de reprise.

Sur cette machine, utiliser D: pour les compilations, les caches, les fichiers temporaires, les restaurations de recette et la production des preuves. E: sert à conserver les archives et les preuves finalisées. Tant que les accès à E: sont suspendus, utiliser des copies de recette déjà présentes sur D: et y conserver tous les résultats.

## Préparer le poste pilote

La console présente les habilitations sous **Clients & accès → Droits sur les projets**. Dans le lanceur candidat, la console utilise `/api/project-service`. Les scripts d’exploitation antérieurs peuvent encore appeler `/api/agent-service` avec les mêmes contrôles locaux. Pendant le retour à un lanceur antérieur, la console reprend cette route de compatibilité.

Le script de démarrage Windows interroge aussi `/api/project-service` avant et après un redémarrage. Il utilise l’ancienne route uniquement si la nouvelle répond 404. Le contrôle vérifie que les refus d’accès et les indisponibilités remontent sans nouvel appel.

Pour le portail HTTPS partagé, publier `/kiara/` après avoir vérifié que le tunnel achemine cette adresse vers la passerelle. Les liens déjà publiés sous `/agent/` restent utilisables, y compris pour les documents, et les deux préfixes partagent la même session sur la passerelle. En cas de retour vers une passerelle antérieure, publier à nouveau `/agent/`. Une installation qui utilise un port dédié conserve son adresse sans préfixe.

Le 16 novembre, une recette Chrome derrière un proxy HTTPS de boucle locale a ouvert `/kiara/` avec deux comptes fictifs, contrôlé les autorisations, et réutilisé la session depuis `/agent/`. Conversations a relu le brouillon personnel après rechargement et gardé hors du stockage du navigateur le brouillon de projet éphémère. Le catalogue des projets a répondu avec le moteur arrêté. La trace et les huit fichiers du portail de production sauvegardés par empreinte se trouvent sous `D:\Kiara\essais\pilote-https-kiara`.

Sur ce poste, `D:\Kiara\essais\pilote-https-kiara\bascule-production.ps1` vérifie le ZIP testé, les sources courantes, le portail actif, les deux archives de retour et l’existence d’une paire de sauvegardes vérifiée sur le NAS. L’exécution sans option réalise le contrôle préalable. En session Windows administrateur, `-Activer` met en place le bundle candidat et redémarre le lanceur en conservant le moteur chargé. `-Retour` remet le bundle précédent et les sources du lanceur de référence. Le fichier `activer-pilote.ps1` journalise la bascule et tente le retour si une erreur survient après la mise de côté du bundle précédent.

Le 16 novembre à 09 h 24, le candidat a pris le relais sur la passerelle en service. `/kiara/` et `/agent/` ont tous deux servi leur page de connexion via le tunnel HTTPS. Le contrôle de production a retrouvé les 11 projets, le moteur chargé et l’empreinte du bundle testé. La preuve est dans `D:\Kiara\essais\pilote-https-kiara\pilote-production-verifie.json`. Les scénarios avec connexion, échanges et reprise de brouillon qui précèdent ont été exécutés sur la recette isolée.

Pour une installation neuve, le fichier de configuration du service Projets est `project-service.json` dans le dossier des données du lanceur. Le lanceur lit `agent-service.json` quand le nouveau fichier est absent. Si les deux fichiers existent, seul le nouveau fait autorité. Reporter la migration du fichier en production après le pilote ou répercuter les changements de configuration avant tout retour vers une version qui ne lit que l’ancien fichier.

Le lanceur candidat accepte les variables de démarrage `KIARA_PROJECT_*` et lit encore les variables `KIARA_AGENT_*` correspondantes. Sur une copie isolée de la configuration actuelle, le lanceur candidat a obtenu les mêmes paramètres métier et HTTPS avec le fichier historique, sa copie sous le nouveau nom et le retour au fichier historique. La vérification des variables de démarrage couvre également leur priorité et le retour aux valeurs héritées.

1. Identifier le commit et les dépendances du serveur, du portail et de chaque client distribué. Construire le paquet serveur avec le nouveau bundle du portail. Relever la version, l’empreinte et l’emplacement de chaque paquet candidat et de la version précédente. Vérifier les signatures des installateurs utilisés en déploiement.
2. Constituer un point de reprise cohérent avec le mécanisme de sauvegarde du lanceur. Relever l’identifiant de l’archive, les empreintes validées et l’heure en UTC. Contrôler la copie hors machine et restaurer en environnement isolé. Vérifier l’ouverture des bases, l’accès aux objets liés et les téléchargements d’originaux. Garder l’accès aux secrets via le mécanisme de restauration prévu pour la machine.
3. Répéter le contrôle du catalogue à partir des trois bases isolées. Comparer les identifiants et les liens de projet, et traiter tout historique orphelin ou changement de propriétaire avant la mise en service.
4. Choisir un poste pilote et des accès de test avec des périmètres distincts. Consigner la version cliente initiale, les raccourcis publiés et les réglages de connexion à rétablir si nécessaire.

Le volet de projet a été retiré du portail candidat. Le nouveau lien utilise la capacité annoncée par le portail ou le relais. Pour les postes de bureau, déployer d’abord un relais qui annonce Conversations avec l’assistant de projet, puis activer le bundle du portail candidat. Pour rétablir le volet, restaurer le bundle précédent en même temps que le paquet serveur correspondant.

Le candidat reconstruit le 16 novembre dans `D:\Kiara\essais\kiara-serveur-sans-panneau` retire aussi le composant React et ses styles dédiés. Les écrans Projets et la console de maintenance utilisent les libellés Kiara. Le composeur commun a relu un fil historique et enregistré sa suite sur les parcours de recette Windows et Android. La recette couvre aussi la liaison explicite au projet, la conservation des brouillons, la résolution d’un conflit et l’absence d’écriture pour un échange éphémère.

Pour la répétition serveur de ce candidat, utiliser `maintenance/rehearse_portal_packages.py --previous-has-conversations` avec le paquet `kiara-serveur-route-projets` comme référence. Le rapport `recette-retour.json` consigne les empreintes des deux paquets et de leurs bundles. La répétition a conservé les écritures du pilote et du retour et vérifié le refus hors périmètre sur des données fictives.

Le 16 novembre, `publier-portail.ps1 -Operation Activer` a publié le nouveau portail en copiant ses ressources puis en remplaçant l’index de façon atomique. Le lanceur et le service Projets sont restés actifs. La console locale a confirmé les 11 projets lors du précontrôle. Les deux entrées HTTPS répondent 200 avec `Cache-Control: no-store`. La preuve `publication-statique-verifiee.json` contient les empreintes et le PID du lanceur. Ce contrôle HTTPS porte sur l’entrée publique de connexion. Les parcours connectés ont été validés en recette.

Pour revenir au portail précédent, exécuter le même script avec `-Operation Retour`. Le script restaure l’index de référence et retrouve ses ressources conservées dans le dossier du portail. Cette publication couvre le portail Projets compilé. Les nouveaux libellés du lanceur seront chargés lors de sa prochaine mise en service.

Depuis la racine du dépôt et avec le Python de construction du projet, les commandes suivantes préparent le paquet et vérifient le catalogue sur la restauration. Les variables désignent des chemins absolus vers le bundle validé, les trois bases restaurées et des répertoires de recette.

```powershell
& $Python maintenance/package_server.py --output $Paquets --web-dist $BundleWeb
& $Python maintenance/rehearse_project_migration.py --workspace $BaseEspaces --erp $BaseProjets --brain $BaseConnaissances --output $CatalogueRecette
```

## Activer et observer

1. Mettre en place le paquet serveur validé et vérifier l’état du lanceur et des services. Contrôler la session HTTPS du portail, le relais natif et les liens déjà publiés. Rendre le client candidat accessible au pilote et conserver le paquet précédent à portée de main.
2. Sur le pilote, ouvrir les cinq rubriques principales. Depuis une fiche, ouvrir le composeur sur le projet courant. Reprendre un fil existant, enregistrer une suite et rouvrir le brouillon après relance. Exécuter un échange éphémère et vérifier qu’aucune écriture de fil n’en découle. Interrompre une réponse, la relancer et simuler une révision concurrente. Contrôler une citation et l’empreinte de l’original téléchargé. Répéter les refus avec un accès hors périmètre.
3. Suspendre l’élargissement si un accès dépasse son périmètre, si un brouillon ou un fil disparaît, si un échange éphémère est enregistré ou si le retour arrière ne peut plus être exécuté. Noter le parcours, le client, les versions et l’heure. Les guides d’exploitation et les anciens liens restent disponibles durant le pilote.

## Revenir en arrière

### Retour sur la version précédente

1. Stopper le déploiement et faire fermer le client pilote après enregistrement des brouillons. Exporter les conversations utiles si un client les indique comme non synchronisées.
2. Rétablir le paquet serveur, son bundle web et sa configuration issus du même inventaire. Remettre la version précédente du client pilote suivant sa procédure de retour. Garder les bases actuelles tant que la compatibilité de lecture et d’écriture est démontrée.
3. Confirmer la connexion, le périmètre des accès, le fil créé pendant le pilote et l’ouverture des projets. Reprendre le service après ces contrôles.

### Restauration des données si nécessaire

1. Geler les écritures et établir un inventaire des opérations intervenues depuis le point de reprise. Faire une copie de l’état incident complet pour permettre leur récupération. Contrôler que les écritures à préserver disposent d’un export ou d’une procédure de rejeu vérifiée.
2. Restaurer l’ensemble cohérent dans un emplacement isolé. Comparer les bases, les accès, les liens, les révisions et les empreintes avec l’inventaire du point de reprise. Tester le rejeu sur cette restauration.
3. Réouvrir les écritures après confirmation de l’intégrité et de la récupération des opérations à préserver. Tant que leur récupération reste indémontrée, garder l’état incident en lecture seule et différer la reprise.

Pour une sauvegarde appairée, partir de l’archive principale `.qwenbackup` et vérifier l’empreinte du fichier `.kiara-agent` associé. Restaurer le lanceur et les espaces personnels, puis utiliser la restauration des Projets vers un dossier isolé pour le fichier associé. Vérifier les trois bases et les originaux avant de rattacher les données et de rouvrir les accès.

Pour répéter cette restauration depuis la racine du dépôt, placer les deux fichiers de la paire dans le même dossier sur D:. `$ArchivePrincipale` désigne le fichier `.qwenbackup`. `$DossierRecette` désigne un dossier existant et réservé à cette exécution sur D:. Utiliser les interpréteurs de recette du lanceur et du service métier sur D:.

```powershell
$env:TEMP = $DossierRecette
$env:TMP = $DossierRecette
& $Python maintenance/rehearse_paired_restore.py --archive $ArchivePrincipale --work $DossierRecette --business-python $PythonMetier
```

Saisir la phrase de récupération à l’invite. La procédure vérifie l’empreinte du fichier associé avant de restaurer, garde les accès distants fermés et contrôle l’intégrité des trois bases ainsi que les originaux référencés. Après suppression des données de recette, le script écrit `restauration.json` dans le dossier de travail. Exiger un code de sortie nul et le rapport de cette exécution avant de considérer la répétition comme validée.

## Répétition du portail

Le bundle précédent est conservé dans `E:\Kiara-Integration\Build\fusion-kiara\reference-portail-avant-retrait` avec les empreintes de ses fichiers. Cette référence couvre le portail web.

Le test `test_portal_rollback_preserves_writes_and_project_scopes` sert successivement le portail précédent, le candidat, puis le précédent et le candidat à nouveau. Il utilise le véritable stockage SQLite de recette. Il compare le HTML et le JavaScript servis à chaque phase, crée un fil sur le candidat, le relit et le prolonge après retour arrière, puis vérifie la suite sur le candidat. Un compte limité à un autre projet reçoit un refus. Le test est passé avec les deux bundles de recette.

Les deux ZIP serveur ont aussi été extraits et leur service métier lancé dans quatre processus distincts avec les mêmes bases de recette. Le rapport `E:\Kiara-Integration\Build\fusion-kiara\recette-retour-paquets.json` consigne les empreintes et les écritures relues après chaque redémarrage. Le script utilise le Python du service métier et crée lui-même les bases fictives.

```powershell
& $PythonMetier maintenance/rehearse_portal_packages.py --previous $PaquetPrecedent --candidate $PaquetCandidat --report $RapportRecette
```

Le 16 novembre, la répétition a été rejouée sur D: avec le ZIP candidat et le paquet précédent conservé dans `D:\Kiara\integration-agent\verification-kiara\reprise-20261113\serveur-agent-distribution`. Les deux écritures ont été relues après retour et réactivation. Un accès cantonné à un autre projet a reçu un refus. Le ZIP, son manifeste et `recette-retour.json` se trouvent dans `D:\Kiara\essais\kiara-serveur-portail-candidat`.

Le candidat suivant retire le code de l’ancien bureau, de ses fenêtres et de sa navigation. Ses 1 041 tests web passent et son retour arrière a été rejoué sur la base de recette. Utiliser le ZIP, son manifeste et `recette-retour.json` sous `D:\Kiara\essais\kiara-serveur-sans-bureau` pour ce candidat. Le contrôle préalable du lanceur a retrouvé les 11 projets avant tout redémarrage de production.

La suite isolée du lanceur a passé 62 tests de sauvegarde, de restauration et de reprise après interruption. Le contrôle de volume a restauré huit originaux totalisant 16 Mio avec des empreintes identiques. La répétition sur une paire d’archives du serveur réel et le contrôle des opérateurs de production restent à qualifier.

## Pilote Windows

La finalisation et la qualification portent d’abord sur Windows. Reporter les nouvelles recettes Linux et Android après la mise en service Windows. Sur ce poste, l’installation Windows actuellement enregistrée est la 4.0.4. Le lanceur distribue la 4.0.5. Prévoir les deux références pour qualifier une mise à niveau depuis un poste existant et le retour au paquet précédemment distribué.

Les empreintes des installateurs 4.0.4 et 4.0.5 concordent avec leurs manifestes locaux. Le canal de mise à jour Kiara contrôle les manifestes signés en Ed25519. Authenticode est un mécanisme distinct. Les deux installateurs de référence sont dépourvus de cette signature Windows, et aucun certificat de signature de code avec clé privée n’a été trouvé dans les magasins consultés sur ce poste.

Le candidat x64 4.0.6 a été construit avec l’identité de distribution `fr.kiara.desktop`. Les empreintes des trois exécutables extraits du NSIS concordent avec les fichiers construits. L’autotest du relais et la recette Conversations dans WebView2 ont passé les contrôles sur données fictives, dont l’historique de projet, les brouillons et le mode éphémère. Le paquet, `recette-distribution.json` et `references-retour.json` sont sous `D:\Kiara\essais\windows-distribution-4.0.6`. Ce paquet de recette est sans Authenticode.

La recette NSIS sur le poste Windows a mis à niveau la 4.0.4 vers la 4.0.6 dans le dossier d’installation existant, avec le client fermé. Les versions au registre et les empreintes des trois exécutables ont été vérifiées aux deux étapes. WebView2 a passé la recette depuis le binaire installé avec un profil fictif. Le retour par l’installateur 4.0.4 a restauré les trois empreintes de référence et la version au registre. Voir `recette-nsis.json`.

Le manifeste Ed25519 de la 4.0.6 a été vérifié avec la même clé publique que celui de la 4.0.5. Depuis Réglages → Mises à jour, le client 4.0.4 a téléchargé le paquet par un tunnel de recette, l’a vérifié puis a lancé NSIS et s’est fermé. La 4.0.6 a redémarré automatiquement dans le même dossier, avec Conversations et Projets visibles. La preuve est dans `mise-a-jour-interface/mise-a-jour-verifiee.json`. Le profil de ce parcours est fictif et séparé du profil habituel.

Le canal Windows sert la 4.0.6 depuis le redémarrage du lanceur en session administrateur. La console locale annonce la nouvelle version et le fichier téléchargé depuis le canal de production correspond au manifeste signé. Le service Projets a retrouvé les 11 projets et le lanceur a conservé l’état du moteur. La preuve est dans `\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves\Tri-D-20261204\Fichiers\Kiara\essais\windows-distribution-4.0.6\publication-windows-verifiee.json`. Pour revenir au canal précédent, rétablir `releases-avant-publication.py` en tant que `lanceur/releases.py`, puis redémarrer le lanceur en conservant le moteur. Le paquet 4.0.5 et son manifeste restent disponibles.

Le candidat Windows 4.0.7 inclut les libellés corrigés dans le relais. L’extraction NSIS a confirmé les trois empreintes et la recette WebView2 a validé Conversations depuis l’exécutable extrait, avec des données fictives. Le candidat et son rapport sont sous `D:\Kiara\essais\windows-distribution-4.0.7`. Le paquet serveur de recette se trouve sous `D:\Kiara\essais\kiara-serveur-libelles-windows`. Il incorpore les messages serveur corrigés et le même bundle web que la production. Le canal en service distribue la 4.0.6.

Dans `D:\Kiara\essais\recette-couple-windows-4.0.7`, le rapport
`recette-retour-portail-actuel.json` compare le paquet de référence du portail
sans panneau et le candidat. Les quatre phases servent le même bundle web.
L’empreinte du service Projets change à l’activation et revient à sa valeur de
référence au retour. Les deux écritures de recette et le contrôle de périmètre
ont passé les vérifications sur la même base fictive.

La recette Windows Sandbox de la 4.0.7 a désormais réussi. Elle a installé la
4.0.6, mis à niveau vers la 4.0.7 puis réinstallé la 4.0.6. Les versions au
registre et les trois exécutables ont été contrôlés à chaque étape. Le fichier
sentinelle du profil fictif est resté intact. Voir
`sandbox-resultats/installation.json` dans le dossier de recette.

La publication Windows 4.0.7 a ensuite été vérifiée après redémarrage du lanceur. Le canal sert le manifeste signé et l’installateur correspondant. La 4.0.6 est conservée pour le retour arrière. Voir `publication-4.0.7/publication-verifiee.json` dans le même dossier.

La répétition du portail de fusion compare ce ZIP serveur de référence à un ZIP construit depuis les sources courantes avec un nouveau bundle. Les deux empreintes, service et interface, reviennent à leur valeur de référence pendant le retour. Les deux écritures de recette et le refus hors périmètre sont vérifiés sur les mêmes bases isolées. Voir `D:\Kiara\essais\fusion-windows-web-3ec6b20c\retour-verifie.json`.

La qualification suivante inclut le retrait des derniers écrans historiques. Le dossier `D:\Kiara\essais\fusion-windows-qualification` réunit le ZIP serveur et sa répétition de retour arrière sous `serveur`, ainsi que le paquet NSIS de recette et `recette-installee.json` sous `client`. Le paquet a été installé sous l’identité Kiara Prototype dans un dossier séparé sur D:, sans raccourci, puis désinstallé. Les trois binaires installés ont les empreintes attendues. Le relais installé a conservé le brouillon et le thème après redémarrage sur un profil fictif hors ligne. La recette `client/recette-wireguard.json` utilise l’application installée et le tunnel WireGuard en boucle locale avec un serveur fictif. Elle confirme le nom Unicode et les octets de l’original téléchargé, la reprise de l’historique et du brouillon et l’absence d’écriture pour l’échange éphémère. La mise à niveau avec l’identité de distribution reste à qualifier.

Le dossier `distribution` contient le candidat Windows 4.0.8 sous l’identité Kiara. Il contient également le manifeste de construction, la preuve du canal signé avec une clé isolée, la recette WireGuard exécutée avec les binaires extraits et le journal des 1 032 tests du portail. La configuration `recette-mise-a-niveau.wsb` vise la séquence 4.0.7 → 4.0.8 → 4.0.7 et contrôle le registre, les trois empreintes et la conservation du profil fictif. Cette séquence est préparée et attend un Bac à sable Windows fonctionnel ou un poste Windows isolé.

Pour enregistrer une livraison limitée à Windows, utiliser `maintenance/deployment_manifest.py --scope windows` avec les manifestes de l’installateur et du serveur. La preuve d’interface Windows est produite par `maintenance/verify_project.py --checks ui-windows`. Elle couvre Conversations, Projets, les brouillons, le mode éphémère, Vocal et l’assistant. La recette de mise à niveau reste une étape distincte.

Le contrôle Go et l’audit npm du client passent. Le rapport Python signale `opentelemetry-api 1.45.1` dans l’environnement Hermes. La version corrigée 1.45.2 a été chargée depuis un dossier de recette sur D: avec l’interpréteur de Hermes. Le contrôle des dépendances dans cet environnement de test passe. Le verrou Hermes et son manifeste référencent désormais 1.45.2. Une superposition de recette confirme que les dépendances sont cohérentes et que la version ne remonte aucun avis OSV. Le runtime en service reste à mettre à niveau puis à vérifier au moment de la bascule. Voir `validation-dependances/python-security.json` et [l’avis OpenTelemetry](https://github.com/open-telemetry/opentelemetry-python/security/advisories/GHSA-mf5v-w3w3-f6cg).

Le rapport `E:\Kiara-Integration\Build\fusion-kiara\recette-pilote-natif.json` identifie par empreinte le relais précédent et le relais candidat. La recette lance Kiara avec son hôte Tauri et WebView2, quatre fois, sur un même profil fictif et un stockage DPAPI isolé. L’ordre est précédent, candidat, retour au précédent, puis candidat. Le tunnel WireGuard de recette est renouvelé entre les phases. Les deux brouillons et le fil enregistré pendant le pilote sont retrouvés après retour et après réactivation. Les deux demandes de réponse ont produit une seule écriture de fil, celle de l’échange enregistré.

Cette répétition échange le relais sous un même hôte Windows. La mise à niveau et le retour par l’installateur signé restent à qualifier sur un poste pilote.

Le 16 novembre, le pont WireGuard, le relais et l’hôte Tauri ont été reconstruits sur D:. L’hôte candidat a exécuté la recette Conversations dans WebView2, avec un serveur fictif. Les brouillons par fil, la reprise après rechargement, l’historique de projet, les conflits et le mode éphémère ont passé les contrôles. Les trois exécutables extraits de l’installateur NSIS correspondent par empreinte aux fichiers de recette. Le composant WASAPI est repris de l’installation existante et son inventaire a été vérifié. L’installateur de recette et `recette-windows.json` se trouvent sous `D:\Kiara\essais\windows-fusion-20261116`. La recette a exécuté l’hôte directement. L’installation, le retour par installateur et la signature Authenticode restent à qualifier.

La recette NSIS en bac à sable prépare l’installation de la référence, du candidat puis le retour à la référence. Elle compare les trois exécutables, l’identité d’installation et un fichier local fictif. Le lancement standard a été refusé par Windows et la demande d’élévation a été annulée. La recette n’a produit aucun résultat d’installation.

La suite générale du serveur a exécuté 651 tests. 649 réussissent, un est ignoré et un échoue dans le scénario de corruption du manifeste du canal Android. Le contrôle `server-windows`, requis pour la livraison Windows, a exécuté les 647 autres tests du lanceur avec 646 réussites et un test ignoré faute de binaire hérité 3.5.63. Les rapports sont dans `validation-serveur-windows`. Les quatre tests propres au canal APK restent dans la suite générale.

Le binaire classique 3.5.63 a été retrouvé sur D: et son empreinte comparée à celle de l’artefact conservé. Le test omis par la suite a passé avec ce binaire. Il vérifie le remplacement signé de l’exécutable, la conservation du profil et la conservation de la version précédente. Voir `validation-serveur-windows\reprise-client-3.5.63.txt`.

Le paquet serveur du candidat regroupé est dans `D:\Kiara\essais\fusion-windows-qualification\serveur-verrou-hermes`. Son manifeste identifie le commit amont Hermes, dont le dépôt local a retrouvé les objets Git après la restauration de Windows. Le rapport `retour-verifie.json` couvre l’archive exacte avec le verrou Hermes 1.45.2. Le portail a conservé les écritures faites avant et après le retour, puis a interdit l’accès au projet d’un autre compte. Les deux roues Python avec leurs empreintes sont dans `validation-dependances\hermes-roue`. Le rapport `recette-bascule-hermes.json` vérifie la mise à jour, le retour et la réapplication du correctif hors ligne en Python 3.14.9, dans un environnement temporaire.

La copie complète du runtime Hermes corrigé a également passé `pip check` et chargé le module de passerelle depuis le dossier de lancement réel. Les sept verrous et l’audit OSV des 219 versions passent avec cette copie utilisée comme environnement de recette Hermes. Voir `validation-dependances\runtime-locks-candidat.json` et `validation-dependances\python-security-candidat.json`. La version active de Hermes reste sur 1.45.1 jusqu’à la bascule.

La recette Python ciblée couvre la bibliothèque de sources, l’accès aux projets, les régressions de la fusion, la restauration des notes et le triage. Elle compte 153 réussites et un test ignoré. Le journal JUnit se trouve dans `validation-projets-python\resultats.xml`.

La fiche projet utilise les quatre rubriques Vue d’ensemble, Pilotage, Documents et Réunions. Le rendu secondaire et les styles de son menu ont été retirés. Les sauvegardes JSON manuelles sont téléchargées sous le nom `Kiara-Projet-<code>.json`. Les 1 032 tests du portail, le contrôle TypeScript et la compilation passent dans `validation-portail-unifie`.

Le paquet serveur final a été lancé derrière un proxy HTTPS local et testé dans Chrome avec deux comptes fictifs. Le certificat de recette est épinglé pour le navigateur et approuvé uniquement pour le processus Node des requêtes de test. La recette a vérifié les quatre rubriques, le rechargement d’un lien Documents, les refus hors périmètre, la reprise du brouillon et l’absence de stockage du brouillon éphémère. Le rapport et l’empreinte du paquet sont dans `recette-https-paquet-final\recette-https.json`.

La recette NSIS peut être lancée sans Bac à sable depuis PowerShell administrateur avec `D:\Kiara\essais\fusion-windows-qualification\distribution\recette-installateur-compte-local.ps1`. Elle utilise un compte Windows standard temporaire, un dossier de travail sur D:, les deux installateurs de distribution et le registre du compte de recette. Le scénario qualifie le passage 4.0.7 vers 4.0.8 puis le retour à 4.0.7. La recette du compte temporaire reste à exécuter.

Le même cycle a passé sur le poste Windows hôte, sans Bac à sable et avec le client fermé. Le test a sauvegardé les binaires et la clé de désinstallation de la 4.0.6 locale sur D:, puis exécuté les trois phases 4.0.7 → 4.0.8 → 4.0.7. Chaque phase a contrôlé la version au registre, le dossier d’installation et les empreintes des trois exécutables. L’environnement de l’installateur pointait vers un profil fictif. Le test a réinstallé et vérifié la 4.0.6 locale, et le canal du lanceur répondait toujours 4.0.7. Voir `distribution\recette-installateur-poste.json`.

La recette du canal de mise à jour a passé avec l’archive serveur finale et les deux installateurs exacts. Le client a rejeté un téléchargement dont un octet était altéré et a supprimé le fichier incomplet. Au retour du canal sur la 4.0.7, un client 4.0.6 a reçu le paquet signé de référence. Un client 4.0.8 ne s’est pas vu proposer de rétrogradation automatique. Le rapport `distribution\recette-canal.json` renseigne les empreintes. La clé Ed25519 utilisée est celle de la recette isolée.

Les installateurs de retour 4.0.7 et 4.0.6 ont été contrôlés avec la clé du lanceur en service. Leurs tailles et empreintes correspondent aux manifestes signés et aux copies conservées sur D:. Le canal en service annonce la 4.0.7 et le flux téléchargé depuis le lanceur local correspond à cette référence. Voir `distribution\retour-references-verifiees.json`.

Le précontrôle de la bascule regroupée a retrouvé les 11 projets via le lanceur. Les quatre fichiers du portail actif contenus dans l’archive du serveur 4.0.7 sont identiques à la référence de retour. Les preuves HTTPS, canal de mise à jour, cycle NSIS et retour serveur correspondent aux empreintes du paquet et de l’installateur candidats. Voir `precontrole-couple-windows.json`. Aucun certificat avec clé privée autorisé pour Authenticode n’est disponible dans les magasins personnels consultés sur le poste. La signature Ed25519 du canal et Authenticode de l’installateur sont deux opérations distinctes.

Le manifeste 4.0.8 est signé avec la clé Ed25519 du canal Kiara et préparé sous `distribution\canal-pret`. Le sélecteur 4.0.8 a accepté le manifeste et l’installateur dans un dossier de publication isolé. Le rapport `precontrole.json` enregistre les empreintes du sélecteur candidat et du sélecteur de retour 4.0.7. Le certificat Authenticode n’a pas été ajouté. Toute modification de l’installateur, y compris l’ajout d’une signature Authenticode, invalide son empreinte et impose de signer un nouveau manifeste Ed25519.

Les 23 écarts des fichiers exécutés ou servis entre les deux ZIP ont été inventoriés dans `fichiers-bascule-et-retour.json`. La répétition 4.0.8 → 4.0.7 → 4.0.8 a contrôlé leur contenu, y compris la réapparition des fichiers supprimés, et préservé un fichier de données fictif hors de cette liste. Voir `repetition-fichiers-bascule.json`. Le droit de redémarrage du PID du lanceur a été vérifié par ouverture d’un handle Windows, sans arrêter le processus.

La 4.0.8 Windows a été publiée avec l’installateur validé sans Authenticode et son manifeste Ed25519. Le portail unifié a été activé dans la même fenêtre. Après redémarrage du lanceur, le service Projets a retrouvé les 11 projets et le téléchargement du canal a renvoyé l’empreinte du paquet candidat. L’installateur et le manifeste 4.0.7, ainsi que le sélecteur du canal et l’index du portail de référence, ont été conservés. La procédure de retour du canal et du portail est `publication-4.0.8\publier-windows-4.0.8.ps1 -Retour`. Voir `publication-4.0.8\publication-verifiee.json`.

Le superviseur autonome qui subsistait dans le dépôt a été retiré. Il était
déjà absent du paquet serveur 4.0.8. Le lanceur Kiara reste l’entrée de
production, et le contrôle d’isolation des variables de test a été déplacé
vers sa suite de supervision.

## APK Android de recette du 16 novembre

Le paquet debug 1.0.27 (code 28) et l’APK de tests sont sous `D:\Kiara\essais\android-fusion-20261116`. Le lint Gradle, la signature Android Debug et l’empreinte de l’interface embarquée ont été vérifiés. Sur l’émulateur API 36, le démarrage, le chiffrement et la fusion des historiques, la conservation du rattachement projet et les contrôles du mécanisme de mise à jour ont passé la recette. La sonde vers le serveur réel valide DNS et TLS et reçoit le refus attendu sans identifiant. Le téléchargement de gros originaux avec ce paquet et le parcours autorisé sur téléphone physique restent à vérifier. Voir `recette-android.json` et les journaux du dossier.

## Compatibilité à suivre après le pilote

État relevé le 16 novembre 2026. Revoir ces compatibilités avant le retrait de toute route ou de tout format. Les liens et archives précédemment distribués peuvent rester nécessaires après la mise à jour des clients.

L’activité déclarée au lanceur enregistre un poste Windows en 4.0.5 le
16 novembre à 10 h 51 et un poste en 3.5.55 le 7 novembre à 12 h 25.
Les deux déclarations indiquent HTTPS et le protocole 4. Le catalogue de
distribution enregistre par ailleurs quatre profils générés en 3.5.63 et
un en 3.5.3. La version générée renseigne la distribution, tandis que
l’activité renseigne le dernier contact connu. Ces relevés ne donnent
pas le chemin HTTP emprunté par ces postes.

| Contrat en transition | Composant responsable | Versions et preuve à obtenir avant retrait |
| --- | --- | --- |
| `/agent/` et les liens sous ce préfixe | Passerelle HTTPS Kiara | `/kiara/` est disponible depuis le pilote du 16 novembre. Recenser les liens publiés, tester leurs remplacements et conserver un accès aux destinations diffusées. |
| `/api/agent-service` et `agent-service.json` | Lanceur Kiara | Le candidat accepte `/api/project-service` et `project-service.json`. Migrer la configuration et les appels des scripts d’exploitation puis éprouver le retour en lisant la configuration précédente. |
| `/client/agent/session` | Relais Windows et client Linux | L’interface extraite du relais livré dans l’installateur Windows 4.0.5 appelle cette adresse. La version candidate utilise `/client/project-session`. Conserver l’alias tant que la 4.0.5 reste une version installée ou une référence de retour. Vérifier l’ouverture de Projets après la mise à niveau des postes relevés. |
| `/v1/client/kiara4/release` et `/v1/client/kiara4/download` | Canal Windows | Le lanceur candidat sert le même manifeste signé et le même installateur que le canal Windows courant. Garder les anciennes adresses pendant la migration des clients qui les appellent. La 3.5.63 a été validée en recette. Pour le poste déclaré en 3.5.55, confirmer la mise à jour ou le remplacement de son accès avant de retirer ces adresses. |
| `.qwenbackup` et compagnon `.kiara-agent` | Sauvegardes et restauration Kiara | La restauration isolée de la paire du 16 novembre est vérifiée. Garder le lecteur du format ancien tant que des points de reprise conservés l’utilisent. |

## Paquets Linux

Les archives Linux candidates pour amd64 et arm64 sont dans `E:\Kiara-Integration\Build\fusion-kiara\candidat-linux`. Les empreintes des 80 fichiers de chaque archive, la présence du composeur commun et l’architecture du relais ELF ont été contrôlées. Le démarrage avec un WebView sur un poste Linux reste à tester.

Les archives 3.5.63 reconstruites le 16 novembre et le rapport `recette-linux.json` sont sous `D:\Kiara\essais\linux-fusion-20261116`. Les 80 fichiers par architecture correspondent à leur manifeste. Chaque pont WireGuard est un ELF de l’architecture annoncée et l’interface embarquée correspond aux sources communes de Conversations. Le démarrage Qt/WebView sur Linux reste à vérifier.

La recette Ubuntu 24.04 amd64 sous WSL a installé le paquet et validé l’autotest du relais avec un profil fictif chiffré. Qt WebEngine a chargé l’interface après ajout de `libxcb-shape0`. La sonde graphique échoue ensuite car `pywebview.evaluate_js` utilise `eval`, que la politique de contenu de Kiara bloque. Lors de la reprise Linux, traiter aussi l’appel équivalent du contrôle de fermeture et vérifier la conservation des brouillons. La distribution de recette est arrêtée et son disque est sur D:.
