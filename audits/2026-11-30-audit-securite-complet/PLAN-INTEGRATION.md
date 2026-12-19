# Plan d’intégration de la sécurité Kiara

**1er décembre 2026 · Plan proposé · Windows et portail privé en premier**

Référence de travail `0788679`. Le rapport du 30 novembre examine la 4.0.32 au commit `29c4956`. La dernière publication documentée pour Windows et le portail privé est la 4.0.33. Le plan couvre le registre, les actions proposées, l’annexe par écran et les compléments de la revue. Les constats de configuration sont à confirmer sur les installations concernées avant de choisir la mesure à appliquer. [Rapport](RAPPORT.md) · [Annexe](ANNEXE-PAGES.md) · [Publication 4.0.33](../2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4033)

## Ordre de livraison

| Étape | Lots | Condition de passage |
| --- | --- | --- |
| Préparation | 0 | Inventaire daté et environnement de recette isolé |
| Exploitation prioritaire | 1 et 2, indépendants | Restauration portable vérifiée et exposition effective traitée, ou absence d’exposition consignée |
| Correctifs serveur | 3, 5 et mesures serveur du 6 | Contrôles de périmètre, console, destinations IA et authentification validés sur le portail privé et Windows |
| Prochaine livraison Windows | 4 et distribution Windows du lot 7 | Mise à niveau vérifiée à partir d’un manifeste signé depuis le canal actuel, Gantt hors ligne, récupération et coexistence avec les profils en service |
| Recette complémentaire | 6 et suite du 7 | Couverture des écrans et qualification par plateforme avant élargissement |
| Contrôles continus | 8, dès la préparation | Contrôles reproductibles et circuit de qualification des artefacts natifs |

Les lots 3, 4, 5 et 6 peuvent être développés en parallèle. Le serveur du lot 7 accepte les profils historiques pendant la migration. Toute suppression d’un mode historique intervient après qualification de son remplaçant et vérification des appareils qui l’utilisent.

## Lot 0 · État initial et modèle de menace

- Figer les références du service, du bundle web, du lanceur et des clients utilisés, avec version et empreinte. Inventorier les racines locales et partages par usage, les voies d’accès au NAS, les règles Cloudflare, WireGuard et pare-feu, les destinations IA effectivement utilisées et les consommateurs des API locales. Consigner les catégories et les états utiles sans recopier de jetons, phrases de récupération, clés ou données métier.
- Décrire trois contextes de vérification. Le poste mono-opérateur, le poste partagé entre comptes Windows et le service qui héberge plusieurs opérateurs Kiara. Vérifier les frontières entre applications d’un même compte Windows, comptes Windows distincts et rôles Kiara. Définir les droits attendus pour le propriétaire, l’éditeur, le lecteur, l’opérateur hors projet et l’accès révoqué.
- Préparer une instance et un profil isolés sur D: avec données fictives ou copies protégées autorisées. Fixer les paramètres compatibles et les données qui doivent rester lisibles pour chaque lot. Repérer les tests existants de sauvegarde, de passerelle et de contrôle d’accès avant d’ajouter une couverture ciblée.

**Validation.** Les versions, usages réseau et responsabilités sont identifiés. Chaque écart distingue le code, la configuration observée et le résultat de recette. [Architecture](../../ARCHITECTURE-ACTUELLE.md) · [Reconstruction](../../RECONSTRUIRE-FRED.md)

## Lot 1 · Sauvegardes et récupération portable

**M3 · Exploitation et lanceur**

1. Identifier les familles d’archives et la phrase requise par chacune. Vérifier séparément la copie secondaire et l’étendue des copies éventuelles du fichier en clair, avec contrôle de présence et d’accès.
2. Conserver DPAPI pour l’automatisation sur le poste. Pour la récupération portable, déposer la phrase dans un coffre distinct, accessible lors d’une perte du poste. Remplacer la création persistante du fichier en clair par un parcours de remise explicite au propriétaire et de confirmation que la copie de récupération a été conservée.
3. Vérifier la reprise des sauvegardes automatiques et une nouvelle copie secondaire.
4. Retirer le fichier en clair de son emplacement courant après confirmation d’une copie de récupération séparée et de la reprise des sauvegardes automatiques. Si la phrase a circulé avec les archives, évaluer les copies concernées et la nécessité d’une rotation. Rattacher la nouvelle phrase aux futures archives et garder l’ancienne au coffre tant qu’une archive conservée en dépend. Vérifier la lisibilité des deux générations.

**Validation.** Restauration portable vérifiée sur des archives de recette. Aucune nouvelle phrase persistée à côté des archives. En cas d’échec, conserver les archives et leurs phrases séparées et reprendre via la restauration manuelle documentée. [Gestion des sauvegardes](../../lanceur/backups.py) · [Tests de sauvegarde](../../lanceur/test_backups.py)

Le 1er décembre, Fred a confirmé la récupération du NAS après perte du compte d’origine et a écarté l’essai réel hors compte sur le NAS du périmètre Kiara. Le retrait du fichier historique reste conditionné à la disponibilité de la copie de récupération séparée et à la reprise de l’automatisation. La perte maximale acceptée est de 48 heures. [Décision d’exploitation](<D:/KRecette/arch-serveur-recette/coordination-securite-nas/RECOUPEMENT-ARCHITECTURE-SECURITE-NAS.md#périmètre-confirmé-par-fred-le-1er-décembre-2026>)

Décision du 3 décembre 2026. L’essai réel de sauvegarde sur un autre compte Windows ou un autre PC est retiré des critères de clôture. Les preuves obtenues en recette servent à valider la restauration.

## Lot 2 · NAS, inférence LAN et frontières réseau

**M1, M2 et § 4.4 · Exploitation réseau et lanceur**

- **NAS.** Confirmer les usages depuis Internet et de l’intérieur, dont les tâches automatiques. Si WireGuard couvre les usages, retirer la publication publique. Si le navigateur est requis, protéger la publication par Cloudflare Access avec identité autorisée et MFA selon le fournisseur, valider le jeton au tunnel ou à l’origine et vérifier l’absence de voie publique directe. Traiter les usages machine séparément si nécessaire. Garder une voie d’administration privée.
- **Inférence LAN.** Vérifier l’état du relais, du portproxy et des règles appliquées sur l’hôte. La coupure du 1er décembre a fermé le port direct 8080. Maintenir cette coupure à la mise en service. Pour les usages maintenus, conserver les parcours Kiara authentifiés via HTTPS et WireGuard et afficher le statut dans la console. Le garde contre la réouverture est qualifié sur copies. Sa mise en service reste à faire. Aligner la configuration PowerShell et la console pour qu’un redémarrage ne rétablisse pas une exposition sans contrôle.
- **WireGuard et données en transit.** Documenter la terminaison TLS Cloudflare et les flux qui y transitent, le rôle de l’ouverture UDP WireGuard et les conditions réelles d’exposition. Vérifier les pairs, les révocations et la limitation du périmètre accessible par tunnel. Restreindre les sources UDP uniquement si les usages d’itinérance le permettent.

**Validation.** L’accès NAS autorisé fonctionne encore. Le parcours non authentifié est refusé pour toute publication maintenue. Vérifier après relance la réponse locale de Strata chargé, le refus du port direct depuis un poste cible et les parcours autorisés HTTPS et WireGuard. [Bascule réseau](../2026-11-30-architecture-serveur/BASCULE-EXPLOITATION.md#garde-lan-et-tâche-du-lanceur). [Configuration LAN](../../lanceur/local_network.py) · [Tests LAN](../../lanceur/test_local_network.py) · [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

La recette architecture a validé le HTTPS authentifié du candidat fusionné sur les deux préfixes en boucle locale et la révocation sur deux ponts WireGuard natifs de recette. Les parcours d’exploitation restent à vérifier depuis le poste cible. Fred conserve l’exploitation et les tests NAS. La perte maximale acceptée est de 48 heures. [HTTPS authentifié de la passerelle fusionnée](<D:/KRecette/arch-serveur-recette/https-authentifie-fusionne-089aff5/preuve.json>) · [Contrôles prévus depuis le poste cible](../2026-11-30-architecture-serveur/BASCULE-EXPLOITATION.md#vérification-depuis-le-poste-cible).

## Lot 3 · Ouverture de fichiers, racines et autorisation

**H1, M10, F3, F16, F22 et santé publique · Agent et passerelle**

- **H1.** Retirer les `NetworkLink` des sources de racines d’ouverture. Faire autorité avec les racines configurées pour cet usage et vérifier le projet auquel l’action se rattache. Résoudre le chemin avant l’ouverture et réutiliser les contrôles de chemins spéciaux, liens et jonctions là où le mode d’ouverture le permet. Conserver l’action uniquement sur le poste prévu. Les liens historiques hors périmètre restent consultables comme références, avec une indication claire si leur ouverture est indisponible.
- **M10.** Le scan et l’import appliquent déjà `configured_policy` et vérifient le chemin résolu. Valider les racines et les correspondances de lecteurs en service, les permissions de création de projet et la cohérence scan/import. Couvrir les documents parcourus, les jonctions, les UNC configurés et les budgets de parcours. L’interface communique les racines utilisables ou propose une sélection issue de la politique serveur.
- **F3 et F22.** Aligner la représentation de chemin utilisée pour le filtrage, l’autorisation et le routage de la passerelle. Refuser les chemins ambigus. Inventorier les routes de données GET derrière les deux préfixes du portail et contrôler leur politique par défaut. Réduire la réponse publique de santé au signal de disponibilité utile et déplacer l’état détaillé dans le diagnostic protégé.
- **F16.** Relire les deux parcours d’ouverture du client classique et harmoniser les contrôles sur fichiers et répertoires avec leur politique locale. Garder l’ouverture explicite par l’utilisateur, les types attendus et les prévisualisations existantes.

**Validation.** Un lien de projet ne peut agrandir le périmètre d’ouverture. Un compte limité ne voit et n’ouvre que les ressources qui lui sont autorisées. Le scan et l’import autorisés aboutissent sur des données de recette. L’appel distant d’une action d’ouverture locale reste refusé. En cas d’écart, suspendre l’ouverture locale concernée. [Ouverture locale](../../agent/backend/app/routers/network_links.py) · [Scan](../../agent/backend/app/routers/scan.py) · [Passerelle](../../lanceur/agent_gateway.py) · [Tests d’accès](../../agent/tests/test_project_access.py)

## Lot 4 · Installation, IPC et récupération Windows

**M5, M7, F20 et F21 · Tauri, relais et client classique**

1. **M7.** Transmettre à Tauri le manifeste signé du candidat. Vérifier dans le processus qui lance l’installateur la signature avec la clé approuvée, la version, le canal ou le protocole attendu, la taille et l’empreinte du fichier. Garder le confinement du staging et la protection du fichier ouvert jusqu’au lancement. Vérifier où la clé est obtenue au premier enrôlement et comment une nouvelle clé est approuvée. Évaluer Authenticode pour les installateurs Windows et documenter la procédure de signature, de vérification et de renouvellement si un certificat est retenu.
2. **M5.** Migrer l’appel Gantt qui utilise actuellement `__TAURI__`. Réduire la capacité des commandes de fichiers à la fenêtre et à l’origine exactes du relais lancé, appliquer un périmètre équivalent à la récupération puis désactiver le global Tauri. Vérifier les permissions à partir de la fenêtre de récupération et de la fenêtre principale. Préserver les dialogues natifs, les limites de lecture et les écritures atomiques.
3. **F20/F21.** Remplacer progressivement les jetons persistants dans l’URL, le JavaScript et les sorties journalisées par un amorçage court, à usage unique et lié à la fenêtre ou au processus, suivi d’une session locale protégée. Synchroniser les versions du relais et du shell. Conserver une voie de récupération lorsque l’authentification distante ou le portail sont indisponibles.

**Validation.** Installer le candidat à neuf, puis vérifier la mise à niveau de 4.0.33 vers 4.0.34 dans un profil Windows isolé. Vérifier l’annulation avant le lancement de l’installateur, le refus des paquets invalides, le planning hors ligne, l’accès aux brouillons et fichiers après la mise à niveau, le rattachement au projet et la récupération après coupure de la passerelle. Vérifier la protection des secrets et l’origine locale autorisée pour Gantt. Suspendre la publication en cas d’échec de la mise à niveau ou de la récupération. Kit Windows r8 (`\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves\E-Kiara\archives-securite\recette-windows-deux-parcours-r8-20261203\Kit-installation-et-mise-a-niveau-Windows-Kiara-r8.zip`) · [Relais Windows](../../client-qwen/updater.py) · [Lancement Tauri](../../client-tauri/src/main.rs) · [Intégration Gantt](../../agent/web/src/lib/gantt/files.ts)

Le 2 décembre, Fred a confirmé avoir vérifié l’installateur Windows. Le dossier du kit natif ne contient aucun relevé exporté au contrôle du 2 décembre. [Suivi de l’architecture serveur](../2026-11-30-architecture-serveur/AVANCEMENT.md#contrôles-de-clôture-en-exploitation).

## Lot 5 · Console, sessions et destinations IA

**M4, M6, F1, F2, F5, F6 et F13 · Lanceur, portail et agent**

- **M4/F1.** Inventorier le contenu et les consommateurs des GET, y compris les scripts d’exploitation et le téléchargement d’installateurs. Ajouter une CSP compatible avec les scripts servis par la console, sortir le jeton du DOM et exiger une session locale pour les GET sensibles comme pour les écritures. En cas de cookie `HttpOnly`, garder les contrôles Host et origine ainsi qu’un mécanisme CSRF. Vérifier quels points d’entrée appliquent le contrôle de compte Windows et préserver cette protection. Réserver les logs détaillés au diagnostic autorisé et réviser les protections par route après migration.
- **F2/F5/F6/F13.** Tester la session du portail HTTPS et la session locale séparément. Préserver les attributs de cookie adaptés au transport et le contrôle CSRF des écritures, y compris l’arrêt de la capture native sur son chemin dédié. Appliquer des limites à la connexion et à la création de session, avec réponse 429 et reprise bornée. Dimensionner par identité et source fiable, prévoir un plafond transversal et éviter qu’une adresse partagée ne bloque durablement les utilisateurs autorisés. Borner la concurrence, la taille et la durée des traitements coûteux, dont l’import JSON, avec des seuils établis sur des archives représentatives.
- **M6.** Distinguer services locaux, destinations internes exactes approuvées et fournisseurs distants autorisés. Supprimer l’adresse d’embeddings codée en dur des réglages, valeurs par défaut et chemins d’exécution. Valider les destinations à l’enregistrement puis à la connexion, y compris profil existant, test de connexion, diagnostics, streaming, secours et redirections. Réserver les modifications au rôle autorisé, limiter le transfert des clés au fournisseur attendu et rendre visible la destination quand un flux externe est activé. Migrer les réglages existants par inventaire et validation avant de rendre la politique bloquante.

**Validation.** Recetter console, réglages, sauvegardes, révocation, téléchargements, expiration de session, capture et rétablissement après limitation. Vérifier IA locale, secours, embeddings et fournisseur approuvé avec données fictives, puis le refus des destinations non autorisées. Vérifier la sélection de la racine restaurée et la fermeture des accès distants pendant la restauration. [Console](../../lanceur/app.py) · [Portail](../../lanceur/agent_web.py) · [Sessions Agent](../../agent/app/security.py) · [Réglages IA](../../agent/app/routers/settings.py)

## Lot 6 · Rendu web, imports, erreurs et confidentialité locale

**M9, F7–F12 et F17–F19 · Portail et interfaces partagées**

| Sujet | Intégration | Critère de validation |
| --- | --- | --- |
| Association Brain · M9 | Confirmation nommant le projet et expliquant la suppression de l’association. Affichage conditionné au rôle et contrôle serveur vérifié. | Annuler conserve le lien. Confirmer retire le lien visé. L’accès hors rôle est refusé et le rattachement reste testable. |
| Mails et images · F7/F12 | Assainissement HTML maintenu et liste de styles autorisés, iframe sans accès à l’origine parente ni sortie automatique du sandbox. Conserver la politique d’images distantes par défaut. Retirer HTTP de la CSP et limiter les destinations d’images. Pour un proxy éventuel, reprendre la politique réseau du lot 5 et borner types, taille et délai. | Mails réels représentatifs, liens et pièces jointes restent utilisables. Aperçu sans chargement automatique de ressources distantes. |
| Brouillons et secrets saisis · F8/F18 | Séparer le stockage par compte et projet, choisir une durée de vie adaptée et limiter le stockage persistant. Préserver hors ligne sur Windows dans le profil protégé. Migrer les brouillons et images existants avant purge des anciens emplacements. Ajuster l’autocomplétion et l’affichage des clés. | Réouverture après mise à jour, notes avec images, réunions, déconnexion et changement de compte vérifiés. Les autres comptes ne récupèrent pas le brouillon. |
| Téléchargements et navigation · F9/F17 | Utiliser l’assainissement commun sur les usages remontés dans l’annexe et vérifier aussi les exports du client classique. Encadrer liens externes, nouvelles fenêtres et types de téléchargement avec les règles de navigation du client. | Noms portables pour JSON, Markdown, PDF, pièces jointes et Gantt. Ouverture externe explicite et téléchargement autorisé conservés. |
| XML · F10 | Utiliser un parseur durci pour MSPDI et PROPFIND WebDAV. Fixer budgets avant analyse et limiter taille de réponse, délai et volume traité. | Imports et échanges habituels valides. Documents hors politique et réponses au-delà du budget rejetés proprement. |
| Erreurs et métadonnées · F11/F19 | Retourner un message métier et une référence de diagnostic. Garder chemins internes, ports et détails d’exception dans une vue d’exploitation protégée, avec filtrage des secrets. Préserver les chemins dont l’utilisateur a besoin pour ouvrir ou choisir un fichier. | Message exploitable en cas d’échec. Diagnostics corrélables sans révéler les détails à un compte non habilité. |

**Recette par écran.** Reprendre les parcours signalés dans l’annexe. Couvrir Projets et Planning, Documents et exports, Informations et Brain, Notes, Mails, Réunions, Activité, Sources, Connexions, Réglages, Conversations, console et client classique. Pour les écrans modifiés, vérifier clavier, focus, états vide et erreur, puis 720p, 1080p et 1440p sur les parcours bureau. [Annexe par écran](ANNEXE-PAGES.md) · [Vérifications UI](../../maintenance/ux-ui/README.md)

## Lot 7 · Enrôlement, inventaire de jetons et autres plateformes

**F4, F14, F15, M8, identifiants embarqués et § 4.4 · Distribution et clients**

1. **Enrôlement et identifiants.** Préparer des installateurs génériques et un code d’enrôlement à durée courte, à usage unique, lié au périmètre autorisé. Émettre ensuite des identifiants par appareil. Conserver côté client le jeton et les clés nécessaires dans le stockage natif protégé. Traiter les copies d’installateurs personnalisés historiques comme des secrets. Migrer un groupe d’appareils à la fois, puis révoquer les identifiants historiques après confirmation que chaque appareil migré fonctionne.
2. **F4.** Après l’enrôlement, prévoir un format versionné d’empreintes HMAC avec une clé serveur protégée et une procédure de rotation. Migrer lors d’une authentification valide ou par réémission des jetons, avec une période de coexistence bornée. Préserver la révocation après redémarrage et restauration des données. Définir et tester la récupération de la clé serveur avant d’imposer le nouveau format.
3. **Linux · M8.** Produire un manifeste Ed25519 couvrant version, plateforme, taille et empreinte. Vérifier l’archive avec une clé approuvée avant extraction et installation. Qualifier installation neuve, mise à niveau, refus des paquets invalides et stockage des identifiants. Si un client Tauri Linux est distribué en parallèle, qualifier son canal et son stockage explicitement.
4. **Android · F14/F15.** Déplacer l’authentification d’API vers la couche native et n’exposer à la page que les capacités nécessaires. Faire expirer l’amorçage local après utilisation. Autoriser les liens externes HTTPS selon la politique du client et conserver la vérification du certificat de mise à jour. Planifier la qualification lors de la reprise Android, avec appareil physique et scénarios de démarrage, reconnexion, récupération et mise à jour.
5. **Client classique.** Intégrer le retrait des secrets des pages Conversations, de l’URL et de stdout au calendrier de compatibilité du lot 4. Garder la révocation et les usages historiques tant que les appareils concernés sont en migration.

**Validation.** Un installateur générique ne fournit aucun identifiant réutilisable. Un code expiré ou déjà utilisé est refusé. Après révocation ou restauration, les contrôles de droits restent effectifs. Un client ancien qualifié peut coexister pendant la migration. Conserver les révocations actives pendant cette période. Linux et Android ont des critères de publication indépendants. [Vérification des manifestes](../../shared/kiara_shared/releases.py) · [Démarrage Linux](../../client-linux/linux_launch.py) · [Authentification distante](../../lanceur/remote.py)

## Lot 8 · Contrôles continus, composants natifs et entretien

**P2-9, P3 et limites du § 1 · Maintenance et distribution**

- Étendre les contrôles existants par des vérifications sur les changements proposés et les paquets construits. Couvrir secrets, dépendances Python et JavaScript, Rust, Java et Go lorsque leurs sources ou inventaires sont disponibles, puis les signatures, manifestes et artefacts attendus. Fixer les règles de blocage sur les résultats pertinents et consigner les dérogations avec justification, responsable et date de revue.
- Inventorier le pont WireGuard, le relais, la capture native et la bibliothèque Android mentionnés dans les exclusions de l’audit. Pour chaque binaire, consigner source, commit, version de chaîne de construction, empreinte et provenance. En priorité, qualifier la source et la construction du pont WireGuard, ou commander sa revue externe via le circuit approuvé. Couvrir ensuite les skills Hermes à privilèges, les dépendances hors dépôt et les accès de la chaîne de construction.
- Vérifier les références de `cheminRefuse()` et des fichiers temporaires signalés. Nettoyer les éléments effectivement orphelins après inventaire. Documenter les responsabilités de signature, la terminaison TLS, l’accès UDP WireGuard, la page de santé publique et la transition des installateurs personnalisés.
- Corriger le suivi de l’audit. La mention F26 dans P2-9 n’a pas d’entrée dans le registre fourni. Rattacher cette action au § 4.4. Pour H1, qualifier l’ouverture locale hors politique et retirer l’hypothèse de macros comme preuve. Pour M10 et M9, reporter les reclassements des lots 3 et 6.

**Validation.** Une recette et une construction produisent des preuves reliées à la version et à l’empreinte. Chaque binaire hors dépôt a une provenance établie ou une action de qualification identifiée. [Reconstruction et contrôles](../../RECONSTRUIRE-FRED.md) · [Vérifications projet](../../maintenance/verify_project.py)

## Recette de mise en service

Décision du 2 décembre 2026. La rétrogradation logicielle est retirée des exigences et des recettes d’intégration. Les essais d’installation et de mise à niveau s’arrêtent sur le candidat. La restauration des sauvegardes reste une recette de données.

Décision du 3 décembre 2026. Fred effectue la mise à jour Windows dans son parcours habituel. L’essai sur un PC utilisateur, la désignation d’un poste pilote et le créneau de relance associé sont retirés des critères de clôture.

1. **Avant la mise en service.** Exécuter les contrôles ciblés du lot, les contrôles de sources et le profil approprié de `maintenance/verify_project.py`. Tester en instance de recette les droits propriétaire, éditeur, lecteur et accès révoqué sur les parcours modifiés. Vérifier les preuves de restauration obtenues en recette, les paquets signés et la lecture des données et réglages migrés.
2. **Mise en service.** Déployer par canal avec les procédures versionnées du projet. Vérifier les accès au portail, l’ouverture des sources par le service, la sauvegarde automatique, les accès NAS et la destination IA attendue selon les lots actifs. Consigner les versions, les preuves et la décision.
3. **Avant élargissement.** Suspendre en cas de perte d’accès légitime, de données ou de récupération, de refus d’une mise à niveau vérifiée par manifeste signé, de dépassement de périmètre ou de destination réseau inattendue. Conserver les écritures et les révocations pendant le diagnostic. Pour un lot réseau ou sauvegardes, maintenir le mode d’accès privé et la séparation des secrets.
4. **Clôture.** Pour chaque identifiant, consigner le statut, le changement de code ou de configuration, la preuve et sa date, le résultat de la recette. Identifier séparément les décisions d’exploitation conditionnelles, la qualification Android reportée à sa reprise et les binaires dont la portée reste à vérifier. [Procédure de fusion historique](../2026-11-15-fusion-kiara/BASCULE.md) · [Bascule du lanceur](../2026-11-30-architecture-serveur/BASCULE-EXPLOITATION.md#garde-lan-et-tâche-du-lanceur)

## Correspondance avec l’audit

| Lot | Registre de constats | Propositions du rapport |
| --- | --- | --- |
| 0 | Périmètre et modèle de menace, § 1 et 7 | Préparation et diagnostic |
| 1 | M3 | P0-4 |
| 2 | M1, M2, § 4.4 | P0-6, P1-1, P3 |
| 3 | H1, M10, F3, F16, F22, santé § 4.4 | P0-1, P2-6, P3 |
| 4 | M5, M7, F20, F21, Authenticode § 4.4 | P0-3, P1-2, P2-8 |
| 5 | M4, M6, F1, F2, F5, F6, F13 | P0-2, P0-5, P1-3, P1-5, P1-6, P3 |
| 6 | M9, F7, F8, F9, F10, F11, F12, F17, F18, F19, annexe | P1-4, P1-8, P2-1 à P2-5 |
| 7 | M8, F4, F14, F15, F20, F21, identifiants § 4.4 | P1-2, P1-7, P2-7, P2-8, P3 |
| 8 | Limites § 1, pont et hygiène § 4.4 | P2-9, P3 et mise à jour du suivi |