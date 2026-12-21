# Reconstruire et vérifier Kiara

La livraison de référence Windows et du portail privé figure dans le
[contexte de reprise](CONTEXTE-PROJET.md). Le Bureau Kiara a deux éditions.
**Bureau Pilote** sert au développement et à la recette. **Production** sert
le client Windows et le portail privé à partir des mêmes sources du Bureau.
Le client classique sert à la migration vers Kiara 4. Linux et Android
suivent leur propre calendrier de qualification.

Chaque construction produit un `build-manifest.json` qui relève les
empreintes des sources et du binaire, les versions des paquets et outils
utilisés et le commit Hermes.
Les sources modifiées avant commit sont identifiées par leurs empreintes.
Le manifeste est propre à son composant ; `maintenance/deployment_manifest.py`
relie les livrables et les résultats de validation, puis vérifie leurs empreintes.
La [référence d’architecture](ARCHITECTURE-ACTUELLE.md) décrit les données, versions
et compatibilités courantes.

## Préparer le poste

Après mise à jour du client, fermer Kiara et ses intégrations pour renouveler
une clé locale précédemment copiée dans OpenCode ou Hermes. Exécuter
`kiara-relay.exe --renew-local-api-key` sous Windows, ou
`./kiara-relay --renew-local-api-key` depuis le paquet Linux. La commande
conserve les brouillons et renouvelle les identifiants des fournisseurs Kiara
détectés. Les anciens fichiers de configuration peuvent être conservés, car
leur clé est révoquée. Si la migration s’interrompt, relancer la même commande.
Les autres clients de l’API locale devront utiliser la nouvelle clé affichée
dans les réglages de Kiara.

1. Extraire le dépôt sur Windows, avec Git, PowerShell 7 ou Windows PowerShell 5.1,
   Node.js compatible avec agent/web/package.json, pnpm 11.18.0 et Chrome.
   Sur le poste Fred, placer sur D: le dépôt, les outils,
   les caches, les fichiers temporaires et les résultats de recette. Les archives
   et preuves finalisées sont sur le NAS DS218. Utiliser les chemins de la
   configuration locale du lanceur pour retrouver le moteur et les modèles.
   [dependances/moteurs.json](dependances/moteurs.json) conserve les références des
   dépôts historiques et de leurs patchs, décrites dans
   [dependances/README.md](dependances/README.md).
2. Préparer Python 3.12 dans `Strata-src/.venv`, sans héritage des bibliothèques
   d’outillage, puis installer `dependances/verrous/strata.requirements.txt` avec
   vérification des empreintes. Dans l’environnement distinct du service Projets,
   installer `agent/requirements.txt` avec le même contrôle.
   `maintenance/prepare_build_environment.py` prépare le constructeur Windows
   et produit la wheel locale avec son manifeste dans `toolchain/build-python/local-wheels`.
   La préparation vérifie les empreintes des dépendances Python et des outils utilisés
   pour compiler les archives sources. Utiliser `--uv` et `--base-python` pour
   indiquer leur chemin dans une copie de recette.
   Dans une archive serveur, la wheel et son manifeste sont sous `dependances/kiara-shared`.
   Installer cette wheel dans les environnements du lanceur et du service Projets avec
   `maintenance/build_shared_wheel.py --install --python <cible> --output <dossier-wheel>`.
   Ajouter `--installer-python <python-avec-pip>` si la cible n’embarque pas pip. Les
   modèles GPU, CUDA, compilateur et dépendances propres à Strata se préparent
   suivant le moteur épinglé ; leurs poids restent hors Git.
3. Préparer un candidat Hermes privé selon la [procédure verrouillée](dependances/verrous/README.md#préparer-le-runtime-privé-hermes).
   Le pointeur `toolchain/hermes-security-runtime/runtime.json` déclare ses sources,
   Python, dépendances et outils ; il est résolu avant le bootstrap personnel.
   Le commit utilisé par une livraison
   figure dans son manifeste et se vérifie avec `hermes_service.installation()`.
   Kiara réutilise ce runtime ; il ne télécharge pas de dépendances pendant une conversation.
4. Préparer les dépendances vocales selon [client-voice/README.md](client-voice/README.md)
   et [CONVERSATION-WINDOWS.md](client-voice/CONVERSATION-WINDOWS.md). Le build utilise
   Whisper.cpp 1.9.5, CMake 3.31.8, Ninja 1.12.1 et MSVC sous `toolchain` ; les
   dépendances du worker sont verrouillées dans `dependances/verrous/conversation-windows.requirements.txt`.
   Windows utilise Parakeet v3 pour dictée et conversation avec le runtime ONNX
   existant ; Android conserve Whisper Small. Le catalogue Windows épinglé se
   vérifie avec `client-voice/prepare_conversation.py` (`--download` pour installer).
   L'[étude du 23 octobre](maintenance/2026-10-23-reconnaissance/README.md) décrit les
   mesures et les propositions Android non encore déployées.
5. Pour Android, disposer du SDK 36, build-tools 36.0.0, NDK 27.3.13750724,
   Gradle 8.13 et JDK 21 aux emplacements définis par
   `client-qwen/android-outils/Environnement-Android.ps1`. Lancer
   `Verifier-Android.ps1` pour vérifier ces outils avant compilation.
6. Installer le Go épinglé avec `maintenance/prepare_go.py`. La version et
   l’empreinte publique figurent dans `client-qwen/wireguard-toolchain.json`.
   Conserver l’archive vérifiée. Les builds Windows, Android et Linux depuis
   Windows comparent les fichiers installés à cette archive avant de lancer Go.
   Conserver les modules vérifiés par `go.mod/go.sum` et les clés privées dans leurs dossiers exclus de Git :
   une nouvelle clé empêcherait les mises à jour des clients déjà installés.

Les emplacements sont explicités par les scripts et les manifestes. Un checkout
seul ne contient pas les SDK, moteurs, modèles et clés privées. Le manifeste décrit
la construction réalisée ; il ne promet pas un binaire bit à bit identique sur un
autre poste ou avec une autre clé.

Pour chaque livraison, identifier une révision qualifiée et reproductible.
Construire le client Tauri et le paquet serveur avec le portail compilé. Utiliser
la validation de périmètre `windows` pour le manifeste de déploiement.
Réutiliser le même candidat Windows scellé, identifié par son empreinte, et le
même bundle du portail déjà testé. Vérifier la signature Ed25519 du manifeste du
canal et l’empreinte de l’installateur téléchargé. Conserver le manifeste signé,
l’installateur et l’index du portail du point de retour. Après la bascule,
vérifier la signature et les parcours réels dans le client Windows installé et le
portail authentifié. Traiter les compilations temporaires et le point de
retour selon la [politique d’archivage](ARCHIVES-ET-PREUVES.md).
[Promotion du Bureau Pilote en Production](audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production)
[Construction Windows](client-tauri/README.md)
[Procédure de bascule et preuves](audits/2026-11-15-fusion-kiara/BASCULE.md)

Construire le relais avec `Build-Client.ps1 -Relay -SkipManifest`. La recette
PyInstaller utilise `client-qwen/kiara-relay.spec` pour embarquer les ressources de
récupération et du portail. Extraire le NSIS de distribution et comparer les
empreintes de `Kiara.exe`, `kiara-relay.exe` et `kiara-agent-capture.exe` aux
binaires de construction. Vérifier WebView2 en 720p, 1080p et 1440p.

Pour activer le service Projets au démarrage du lanceur, créer `project-service.json` dans
`KIARA_DATA_DIR` (par défaut `.kiara-dev/lanceur` en développement et
`D:\Kiara\donnees-lanceur` dans le modèle de démarrage de production). Renseigner `data` avec le
chemin absolu du dossier des données des projets qui contient `brain`, `erp` et `storage`,
et `python` avec celui de l’exécutable Python du service. Le champ facultatif
`speech_python` désigne le runtime audio.
Le champ `speech_models` désigne le dossier des modèles audio et de leur rapport
`audio-qualification.json`. `KIARA_PROJECT_SPEECH_MODELS_DIR` prime sur le fichier.
Pour le rendu PDF, installer `agent/requirements-pdf.txt` dans le Python du service avec `pip install --require-hashes -r agent/requirements-pdf.txt`.
La recherche multimodale locale est obsolète. La recherche sémantique utilise
EmbeddingGemma 2 via EG2, y compris pour le texte extrait des images et de l’audio.
Les variables `KIARA_PROJECT_DATA_DIR`, `KIARA_PROJECT_PYTHON` et
`KIARA_PROJECT_SPEECH_PYTHON` priment sur les champs correspondants.
Les variables de démarrage `KIARA_AGENT_*` restent lues lorsque la variable
`KIARA_PROJECT_*` correspondante est absente. Pendant le pilote, conserver
les anciennes valeurs pour un retour vers le lanceur précédent.
Après modification du fichier, relancer le lanceur.
Sous Windows, pour relancer uniquement le lanceur depuis une session de même
niveau de droits, exécuter `& '.\Start-Interface-Qwen.ps1' -Redemarrer -SansNavigateur`.
L’option `-VerifierBascule` exécute les vérifications préalables sur le lanceur
en service. Lors de la première activation, elle vérifie aussi en lecture seule
que le catalogue Kiara historique ne contient aucun projet ni document, puis
relève les projets de la base ERP restaurée. À chaque redémarrage, le script
compare les identifiants, codes, intitulés et états relevés avant l’arrêt
au catalogue du service Projets.
Quand `dependances/kiara-shared` est présent, le précontrôle et le démarrage
vérifient la wheel et les fichiers installés dans le Python du service Projets.
Lancer le précontrôle avec `-SansActiverLivraisons` pour un changement de runtime
indépendant des livraisons client et WireGuard.
Dans **Clients & accès**, ouvrir **Droits sur les projets** pour consulter les erreurs de configuration et de démarrage.
Les journaux du processus sont dans `logs/service.log` sous le dossier des données des projets.
Le lanceur force un seul processus Uvicorn, même si `WEB_CONCURRENCY` est défini.
Le profil supervisé écarte les variables `AGENT_*` et `PB_*` héritées avant
d’appliquer sa configuration propre. Les tests qui utilisent `AGENT_TESTING=1`
démarrent le service séparément sur une base et un stockage dédiés. Le profil de
restauration suspend les traitements par la configuration du lanceur.

Pour la recette d’une restauration, `start_workers: false` suspend le démarrage
automatique des traitements. La variable `KIARA_PROJECT_START_WORKERS` accepte `0`
ou `1` et prime sur le fichier. Les traitements démarrent par défaut.
Pour une reprise progressive, régler `start_workers` à `true` et renseigner
`worker_groups` avec les groupes à démarrer parmi `mail`, `cdc`, `audio`,
`documents`, `planning` et `knowledge`. Une liste vide les
suspend tous. Sans ce champ, le service applique le démarrage habituel.
Pour les documents de projet, `document_roots` et `document_write_roots`
sont deux listes distinctes de chemins absolus vus par le service Projets.
`document_drive_mappings` associe si nécessaire une lettre de lecteur
au chemin absolu du partage sur le serveur. Les variables JSON
`AGENT_DOCUMENT_ROOTS`, `AGENT_DOCUMENT_WRITE_ROOTS` et
`AGENT_DOCUMENT_DRIVE_MAPPINGS` priment sur le fichier. Sans racines
configurées, le service désactive l’accès correspondant.
L’aperçu d’un dossier affaire et son import depuis TDAO/TDSP utilisent
`document_roots`. Le scan EML utilise le dossier enregistré dans les réglages
Mails et ses sous-dossiers. Thunderbird conserve son circuit d’appairage.
Le champ `document_project_root` désigne le répertoire privé des dossiers
clients. Kiara crée un sous-dossier par projet lors de la création ou de
l’import. La configuration autorise le projet à lire et publier dans son
sous-dossier. Les racines partagées doivent être distinctes de ce répertoire.
`AGENT_DOCUMENT_PROJECT_ROOT` accepte un chemin absolu encodé en JSON.
La sauvegarde chiffrée inclut les dossiers clients. Une restauration isolée
place les fichiers sous `data/dossiers-clients` et reloge les liens correspondants.
Le snapshot temporaire est libéré après chiffrement. La vérification ouvre
ensuite l’archive chiffrée dans un dossier de préparation distinct et contrôle
les fichiers ainsi que les deux bases avant de publier l’archive.
Pour remettre une restauration en service, définir `data` sur son répertoire de
données et `document_project_root` sur le dossier client restauré.
Dans Kiara, le scan des jalons utilise les mêmes racines de lecture et les
mêmes correspondances de lecteurs pour ses sources réseau.
Pour activer le web privé, renseigner `web_origin` avec son origine HTTPS
dédiée et, si nécessaire, `web_port` avec le port local (8767 par défaut).
Le proxy HTTPS conserve l’en-tête `Host` et transmet au port d’écoute sur
`127.0.0.1`. Les variables `KIARA_PROJECT_WEB_ORIGIN` et `KIARA_PROJECT_WEB_PORT`
priment sur le fichier.
Pour les imports Thunderbird, renseigner `thunderbird_device` avec l’identifiant
de l’accès Kiara du poste prévu. Cet accès doit avoir le rôle Propriétaire sans
restriction de projets. `KIARA_PROJECT_THUNDERBIRD_DEVICE` prime sur le fichier.

L’intégration de l’assistant ajoute des ressources de détection locale épinglées
(sherpa-onnx 1.13.8, modèle int8, AAR Android) : exécuter
`maintenance/2026-10-25-assistant-integration/prepare_wakeword.py --download` avec
le Python du projet si elles sont absentes. Les deux scripts de build vérifient
leurs empreintes sans téléchargement implicite. Le modèle reste expérimental
pour la phrase française ; voir le [rapport et ses limites](maintenance/2026-10-25-assistant-integration/README.md).

## Exécuter les vérifications

Depuis la racine du dépôt, lancer `python -B maintenance/check_documentation.py`
pour vérifier les liens locaux des fichiers Markdown suivis par Git. Le contrôle
inclut les documents historiques et vérifie aussi les renvois aux titres.
Il ne contacte aucun site externe et ne produit aucun fichier.

Les runtimes applicatifs, dont EG2 CPU et CUDA, et le constructeur Windows disposent de sept
[verrous avec empreintes](dependances/verrous/README.md). Vérifier leur conformité
avec `maintenance/verrous_runtime.py check`. Reconstruire dans des environnements
neufs à partir des verrous ; ne pas modifier le runtime personnel Hermes. Kiara
sélectionne son runtime privé validé par le pointeur
`toolchain/hermes-security-runtime/runtime.json`. La [préparation isolée](dependances/verrous/README.md#préparer-le-runtime-privé-hermes)
produit un candidat à partir du commit et du verrou vérifiés.

Sur ce poste, le projet actif est `D:\Serveur IA`. Préparer sur **D:** les outils,
caches, fichiers temporaires, builds, restaurations de recette et nouvelles preuves.
Archiver les livrables et les preuves finalisées dans `\\DS218\home\Sauvegarde\Serveur IA\Archives-et-preuves`.
Depuis PowerShell ou Python sous Windows, utiliser le chemin UNC. Pour une
recette hors ligne ou une extraction, recopier les entrées vérifiées dans un dossier
sur D: et conserver les résultats de travail sur D:. Si le NAS est indisponible,
laisser les originaux sur D: jusqu’à vérification de la copie.

Depuis la racine, indiquer explicitement la sortie sur D:. `--output` est prioritaire
sur `KIARA_EVIDENCE_DIR`, qui peut contenir un ancien chemin.

```powershell
$Recette = Join-Path $PWD ('toolchain\test-results\' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
& '.\Strata-src\.venv\Scripts\python.exe' maintenance/verify_project.py --desktop-audit --output $Recette
```

Il agrège les échecs et produit `validation.json` dans un répertoire d’exécution
sous `toolchain/test-results`. `--output` permet un emplacement explicite et
`--checks` un sous-ensemble. Les vérifications OSV et Go consultent les avis publics.
Les captures UI restent dans ce répertoire et ne remplacent aucune preuve historique.

La tâche `Kiara-Audit-Dependances` consigne les avis du verrou dans
`locked-security.json`. Pour les avis Rust, `cargo-security-graphs.json`
indique aussi si la version est sélectionnée pour les cibles vérifiées sur
l’hôte, avec la fonction de livraison `tauri/custom-protocol` et les dépendances
normales et de construction. Le relevé lie chaque graphe aux empreintes du
manifeste et du verrou. Il peut utiliser le registre local `toolchain/cargo-veille`
pour la résolution hors ligne. Une cible que Cargo ne peut pas résoudre apparaît
avec un état indéterminé. `status.json` remonte cet échec dans le champ
`cargo_graph`, séparément du résultat OSV.

Le fichier `runtime-locks.json` indique le chemin du Python vérifié. Pour Strata,
la veille suit le pointeur `strata-http-runtime.json` du dossier de données du
lanceur et contrôle ses empreintes. En l’absence du pointeur, elle vérifie le
Python de référence du lanceur. Le paquet HTTP portable embarque la wheel et son
manifeste dans `local-wheels`. La veille vérifie aussi la provenance et le contenu
de la wheel installée.

### Moniteur des moteurs d’inférence

Le lien de référence est [Monitor](http://127.0.0.1:8080/#monitor). Le moteur
qui occupe le port 8080 sert les ressources web de sa propre version. À chaque
mise à jour de Basalt, de Maya ou de Strata, conserver l’interface native du
candidat et adapter ses accès aux données de supervision si le contrat change.
Pour Strata, les ressources de `source/serve/web` font partie du manifeste
`strata-http-runtime.json`. Pour Maya, suivre aussi la [procédure d’exploitation](maintenance/maya/EXPLOITATION.md#contrôle).
Pour Basalt, suivre [son exploitation](maintenance/basalt/EXPLOITATION.md#contrôle)
et conserver sa page native `api-monitor` et ses routes `/web/*`.

Sur les artefacts exacts du candidat puis après activation ou retour arrière,
exécuter le contrôle en lecture seule avec le moteur attendu :

```powershell
python maintenance/verify_engine_monitor.py --engine basalt
python maintenance/verify_engine_monitor.py --engine maya
python maintenance/verify_engine_monitor.py --engine strata
```

Exécuter uniquement la commande correspondant au moteur en cours de recette.
Sur un profil de recette isolé, préciser son adresse locale avec `--base-url`.
Si le moteur exige une clé API, utiliser la variable d’environnement
`KIARA_MONITOR_API_KEY` dans la session de contrôle.

Faire ensuite une courte génération, ouvrir `/#monitor` dans le navigateur
et vérifier le modèle, le GPU et la RAM, l’activité, les débits de préfill et
de génération, les dernières requêtes et les compteurs MTP lorsque disponibles.
Un échec de la recette exige une correction de l’interface ou de son accès aux
métriques avant de considérer la mise à jour ou le changement de moteur validé.
Vérifier également la santé d’EG2 sur la P2200 après l’activation.

Pour la vérification ciblée Windows et Linux de l'audit, sans lancer Android ni
les anciens tests Qt, utiliser `--desktop-audit` et fournir au besoin
`--business-python` avec un environnement Python contenant les dépendances du
service Projets. Ce profil contrôle les droits d'accès et la restauration des
notes sur des données de test. Il lance les tests ciblés de navigation et d'audio,
les contrôles statiques, la compilation du portail et deux simulations Chromium
aux tailles de bureau de 720p à WQHD. Choisir un chemin de sortie court sur D:
pour les fichiers temporaires de restauration. Le champ `coverage` du rapport énumère les
groupes non enregistrés ; la réussite concerne les seules commandes exécutées.
Ces simulations ne remplacent pas les recettes Tauri natives Windows et Linux,
ni la suite complète du service ou du portail.
Sans `--desktop-audit` ni sélection `--checks`, le contrôle historique lance un
ensemble plus large qui comprend Android et des scénarios mobiles.

La recette de migration du client Windows classique 3.1 lit son exécutable de
référence dans `toolchain/recette-client-windows/QwenClient-3.1.0.exe`. Pour
utiliser la copie archivée, donner son chemin à
`lanceur/verify_fred_update.py --legacy-executable`. Le script vérifie l’empreinte
de la référence et celle du client publié désigné par `client-qwen/dist/release.json`.
Utiliser un dossier de données de recette neuf via `KIARA_DATA_DIR` pour conserver
le reçu `native-update-fred.json`. La clé de signature de recette est générée
pour le test.

Les commandes individuelles restent disponibles :

`Install-EG2.ps1` prépare le runtime CPU avec `uv`, un CPython de base 3.12,
le verrou `dependances/verrous/eg2.requirements.txt` et la wheel locale vérifiée.
Le runtime est contrôlé dans un dossier de préparation avant son installation.
Pour remplacer le runtime CPU principal, arrêter le lanceur pendant le créneau de
maintenance. L’ancien environnement reste disponible à côté du nouveau.

```powershell
.\Install-EG2.ps1
```

`-Python` désigne l’interpréteur de départ. Le préparateur résout sa base CPython
et vérifie son autonomie. En recette, `-Destination` prépare un autre runtime,
et `-HorsLigne` utilise le cache `uv` et les roues de `-SourceRoues` disponibles.
Cette option limite l’opération au runtime. Après une réparation, **Activer EG2**
remet à zéro les essais de démarrage sans redémarrer Qwen.

Le profil du dépôt `lanceur/eg2-runtime.json` cible la Quadro P2200 en
float32. Vérifier [la configuration du moteur](lanceur/MEMOIRE-EG2.md)
dans la version exécutée. Préparer d’abord le runtime CPU de secours, puis le runtime CUDA
verrouillé avec `maintenance/prepare_eg2_gpu.py`. Le chemin actif est
`toolchain/eg2-gpu-python`. Le calcul utilise un secours CPU float32 lorsque la
marge VRAM est insuffisante. L’index conserve les vecteurs en float32.
Il partage les dépendances publiques verrouillées du runtime CPU et charge ses
propres roues PyTorch/torchvision CUDA 12.6. Les sources locales `shared` restent
référencées explicitement. Le verrou `eg2-gpu.requirements.txt` permet aussi une
reconstruction autonome avec toutes les dépendances.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' -m pip check
& '.\Strata-src\.venv\Scripts\python.exe' -m unittest discover -s lanceur -v
& '.\Strata-src\.venv\Scripts\python.exe' -m unittest discover -s client-qwen -v
& '.\Strata-src\.venv\Scripts\python.exe' -m unittest discover -s client-voice -v
& '.\Strata-src\.venv\Scripts\python.exe' -m unittest discover -s client-android/tests -v
```

Pour les tests Python du planning, créer un environnement séparé à partir du
Python de construction. Le verrou du client reprend les versions de pytest et de
ses dépendances depuis le verrou de développement du serveur.

```powershell
$PlanningEnv = Join-Path $PWD 'toolchain\gantt-tests-python'
& '.\toolchain\build-python\Scripts\python.exe' -m venv $PlanningEnv
$PlanningPython = Join-Path $PlanningEnv 'Scripts\python.exe'
& $PlanningPython -m pip install --require-hashes --only-binary=:all: -r client-qwen/requirements-dev.txt
& $PlanningPython -B -m pytest -q client-qwen/test_gantt_local.py client-qwen/test_gantt_routes.py client-qwen/test_gantt_edition_locale.py client-qwen/test_planning_local_screen.py
```

Après un changement du verrou de développement du serveur, régénérer celui du
client depuis `client-qwen` avec la commande suivante.

```powershell
uv pip compile --python-version 3.12 --universal --generate-hashes --no-header --no-annotate --output-file requirements-dev.txt requirements-dev.in
```

Les tests natifs Hermes utilisent des dossiers temporaires et des fournisseurs
HTTP synthétiques. Ils nécessitent le runtime installé. Des suites sans interface
testent directement les mêmes sources du chat Windows et de l’interface Android.
Leurs dépendances et versions sont désormais indépendantes d’un dossier Codex personnel :

```powershell
Push-Location client-qwen
npm ci --ignore-scripts
npm test
Pop-Location
```

`PLAYWRIGHT_MODULE` permet facultativement de réutiliser un module déjà installé.
`CHROME_PATH` permet un navigateur personnalisé ; sous Windows, Chrome est recherché
par son canal Playwright. Sous les autres systèmes, installer Chromium avec
`npx playwright install chromium`. Aucun chemin `C:/Users/karen` n’est imposé.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' client-android/scripts/Prepare-Assets.py --check
. '.\client-qwen\android-outils\Environnement-Android.ps1'
& '.\client-android\gradlew.bat' --offline --no-daemon --console=plain --dependency-verification=strict -p client-android lintDebug assembleDebugAndroidTest
```

Les tests d’instrumentation se lancent sur un émulateur/appareil de test avec l’APK
debug et son APK de tests. `SelfTestInstrumentation` et `-e fred_updates true`
vérifient notamment la politique des signatures et la conservation du cache.

## Construire avant publication

Avant les tests locaux de transport WireGuard, lancer
`& '.\client-qwen\Build-WireGuard.ps1'` depuis la racine. Les fixtures Windows
et Android utilisent le pont reconstruit et son écoute UDP sur `127.0.0.1`.
Pour reconstruire le pont du serveur 4.0.39, utiliser
`-OutputBinary "$PWD\client-qwen\wireguard-bridge-4039.exe"`. Le lanceur de cette
livraison charge ce chemin pour conserver le pont de la 4.0.38 prêt au retour.
Le relais Windows embarque le pont reconstruit sous le nom `wireguard-bridge.exe`.
Les services optionnels de Conversations disposent de leurs propres procédures.
[ComfyUI](lanceur/IMAGES-CONVERSATIONS.md) · [Mermaid](lanceur/MERMAID-CONVERSATIONS.md)
Avant de créer l’archive serveur, installer les dépendances verrouillées du
portail Kiara avec `pnpm --dir agent/web install --frozen-lockfile`, puis
compiler avec `pnpm --dir agent/web run build`. L’archive serveur contient
l’interface compilée et les sources du service Projets. Les données et le fichier
`lanceur/project-service.json` se préparent sur le serveur cible. `agent-service.json` reste lu si le nouveau fichier est absent.

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' maintenance/prepare_go.py
& '.\client-qwen\Build-WireGuard.ps1' -OutputBinary "$PWD\toolchain\releases-staging\wireguard-bridge.exe"
& '.\client-qwen\Build-Client.ps1' -DistributionDirectory "$PWD\toolchain\releases-staging\windows" -SkipManifest -WireGuardBinary "$PWD\toolchain\releases-staging\wireguard-bridge.exe"
& '.\client-android\Build-Android.ps1' -OutputDirectory "$PWD\toolchain\releases-staging\android"
& '.\Strata-src\.venv\Scripts\python.exe' maintenance/package_server.py --output toolchain/releases-staging/server
```

Vérifier les manifestes, les ressources incluses et les tests des exécutables avant
de remplacer les dossiers `dist`. Le serveur doit disposer d’une sauvegarde chiffrée
vérifiée. Le manifeste Windows est signé avec `lanceur/releases.py` et les EXE
personnels sont reconditionnés avec `client-qwen/Mettre-A-Jour-Clients.py`, en
préservant leurs profils et clés. Conserver les distributions précédentes pour
le retour. La preuve de chaque mise en service doit confirmer les empreintes des
données et des clés, les processus Qwen et la programmation des sauvegardes.

Pour constituer le manifeste d’ensemble, fournir les trois `build-manifest.json`
et le `validation.json` réussi à `maintenance/deployment_manifest.py`. Le script
refuse une validation incomplète, un fichier remplacé ou des sources changées
depuis la construction. Le paquet serveur contient les sources et les verrous,
pas les modèles, clés ni données privées.

`KIARA_DATA_DIR` permet de séparer les données de la version exécutable ; le chemin
historique reste la valeur par défaut. Toute migration utilise une sauvegarde
vérifiée et la restauration existante. Le démarrage Windows lit `launcher-runtime.json`
dans le dossier de données. Le fichier contient `format` à `1`, `python` avec le
chemin relatif à la racine du dépôt sous `toolchain/`, et `sha256` avec l’empreinte
de `python.exe`. Sans ce fichier, le démarrage reprend le chemin historique.
`KIARA_RUNTIME_PYTHON` garde la priorité pour une recette ou une intervention
ponctuelle. `Start-Interface-Qwen.ps1 -VerifierBascule -SansActiverLivraisons`
vérifie l’interpréteur choisi et le service Projets avant redémarrage.

## Synthèse française Phonon (22 octobre 2026)

Le runtime actif est `toolchain/phonon-server-python` (Python 3.12), isolé de Strata. Reconstruire avec le verrou `dependances/verrous/voix-serveur.requirements.txt`. Télécharger ensuite le checkpoint épinglé avec `maintenance/2026-10-22-phonon/prepare.py --download` dans cet environnement, après acceptation des conditions Hugging Face et connexion. Ses empreintes sont dans `lanceur/phonon-model.json`. La synthèse exige uniquement les fichiers locaux. La procédure et les tests natifs/HTTP sont dans [le rapport de migration](maintenance/2026-10-22-phonon/README.md). Ne pas relancer `activate.py` sur une production déjà migrée.


Depuis le 23 octobre 2026, la voix serveur est Tiphaine (français de France). Le moteur Phonon et son checkpoint restent identiques ; l’embedding de voix est vérifié et épinglé dans `lanceur/phonon-model.json`. Voir [la sélection et les preuves](maintenance/2026-10-23-tiphaine/README.md).

## Client Linux avec vocal

Le [guide Linux](client-linux/README.md) décrit l’installation Ubuntu/Debian,
l’import d’un accès personnel, le trousseau, la dictée et la conversation vocale.
Sous Linux, exécuter le [constructeur Tauri avec le verrou et la vérification GLib](client-linux/README.md#construire-et-vérifier).
Transférer ensemble le binaire `kiara`, `tauri-build.json` et `Cargo.lock`.
Le conditionneur contrôle ces trois fichiers avant d’assembler le candidat.
Voici la commande pour la version 4.0.12 AMD64.

```powershell
& '.\toolchain\build-python\Scripts\python.exe' maintenance/package_linux_client.py `
  --tauri-binary 'D:\Chemin\Vers\kiara' --tauri-version 4.0.12 `
  --desktop-dist '<dossier-bureau-compile-avec-base-bureau-pilote>' `
  --gantt-dist '<dossier-gantt-compile>' `
  --architecture amd64 --output 'D:\Serveur IA\installation-kiara\lots\linux-4.0.12'
```

Le constructeur compile le pont WireGuard pour Linux avec la version Go épinglée.
L’archive `Kiara-linux-amd64-4.0.12-tauri.tar.gz` contient Tauri et le relais
Python. L’installateur vérifie le manifeste, installe les dépendances en contrôlant
leurs empreintes et crée le raccourci de la session. Le premier lancement et le
retour avec Secret Service ont été exercés sous WSL isolé. La qualification sur
une machine Linux avec un accès de test reste à faire avant publication.
L’archive inclut le worker Python de reconnaissance et le modèle public du mot
d’appel. Le microphone utilise
`parec` (PipeWire/PulseAudio) ; installer `pulseaudio-utils`. Les modèles Low
sont téléchargés et vérifiés par le client. Max utilise le serveur Kiara ; les
compléments Windows ne sont pas exécutés sous Linux. L’écoute se suspend pendant
la réponse puis reprend automatiquement. Voir le [rapport vocal Linux](maintenance/2026-11-01-client-linux/VOCAL.md).

## Codex avec Qwen via Kiara

Le [guide Codex](maintenance/codex/README.md) décrit le profil client, le stockage
Windows chiffré de la clé, les sous-agents et les qualifications Responses.
Les scripts de mise en service conservent le modèle chargé, les accès et les
historiques ; les EXE personnels restent utilisables sans reconstruction pour
les connexions Codex directes en HTTPS.
