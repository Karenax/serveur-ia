# Client Windows Kiara 4

## Navigateur du Bureau Windows

Dans le Bureau Windows, ouvrir **Applications Kiara → Navigateur**.
Le raccourci **Ctrl + Maj + B** ouvre le navigateur à côté de Conversations.
La première ouverture télécharge environ 139 Mio via la connexion du Bureau.
Attendre la fin de la préparation. En cas d’échec, vérifier la connexion au
serveur Kiara puis rouvrir le navigateur. Les ouvertures suivantes réutilisent
le moteur installé pour le compte Windows.
Le raccourci de **Conversations** place les deux fenêtres côte à côte. **Détacher**
ouvre une autre vue de la même session. Le moteur Chromium dédié fonctionne en
arrière-plan. Le Bureau affiche son aperçu JPEG et lui transmet les gestes et la frappe.
Le profil du navigateur persiste par compte Kiara, indépendamment du profil Chrome habituel.
Les téléchargements se trouvent dans `Downloads\Kiara\<profil>` du compte Windows.

Pour donner accès à la page, choisir **Autoriser Kiara** avant d’envoyer la demande
dans Conversations. Un seul tour à la fois peut utiliser le navigateur. OpenCode
peut lire la page et la faire défiler via MCP. Il demande confirmation pour naviguer,
cliquer, remplir un champ ou transmettre une capture au modèle compatible.
Le partage concerne la session et son onglet actif. Éviter de partager des pages
confidentielles. **Reprendre la main** révoque le partage. **Arrêter** ferme aussi
Chromium. Fermer une vue ne remplace pas ces commandes.

### Connexion Internet du navigateur

**Directe (ce PC)** utilise la connexion du poste. C’est le réglage initial.
**WireGuard (serveur Kiara)** fait sortir le trafic web et résoudre les noms de
sites par le serveur Kiara. Le réglage est mémorisé par profil. Il est indépendant
du transport choisi dans le Bureau et ne modifie aucune route Windows.
En cas de changement, le navigateur redémarre, ferme ses onglets et révoque le
partage avec Conversations. Le profil de navigation reste le même.

Le mode WireGuard nécessite le pont compatible aux deux extrémités. Le client
vérifie la disponibilité de la sortie avant de lancer Chromium. Si le tunnel
est indisponible, sélectionner explicitement le mode direct pour continuer
depuis le poste ou rétablir WireGuard et rouvrir le navigateur.

Le service de sortie écoute uniquement dans le réseau WireGuard sur
`10.77.0.1:8767`. Les pairs WireGuard configurés peuvent l’utiliser. Il accepte
les destinations web IPv4 publiques sur les ports 80 et 443. Aucun port TCP
supplémentaire n’est à ouvrir sur Internet. Le pont local utilise un port
aléatoire en boucle locale et une autorisation distincte du jeton de l’API.
La sortie des sites HTTPS se fait par CONNECT, sans déchiffrement TLS côté pont.
Prévoir la mise à jour du pont serveur avant de proposer ce mode aux utilisateurs.

### Mise à jour légère

Construire le paquet de mise à jour sans `-WithBrowser`. Le serveur expose
`installateurs/browser-1260.tar.xz` sur `GET /v1/client/browser/1260/download`
aux clients authentifiés. Le relais vérifie les 145 499 460 octets et le SHA-256
`583bc9e5b1fdde8de17ec0d43f0c55c65faca646e3b8b278bc8670538c5af1c0`
avant de décompresser dans un répertoire provisoire et de publier le cache sous
`%LOCALAPPDATA%\Kiara\Navigateur\<empreinte>\browser`. Les profils et les
téléchargements restent indépendants de ce cache.

Pour reconstruire le complément, préparer le dossier avec `Prepare-Browser.ps1`,
puis lancer `maintenance/production/prepare_browser_runtime.py` avec `--source`
sur le dossier préparé, `--shell` sur `chrome-headless-shell-win64` de la
révision Playwright 1260 et `--output` sur une nouvelle archive. Conserver les
licences. Toute nouvelle empreinte implique de mettre à jour le relais avant
sa compilation et la signature du manifeste. Publier les révisions suivantes
sous un nouveau chemin pour préserver les clients déjà distribués.

### Installation complète hors ligne

Ajouter `-WithBrowser` à la commande de construction Windows avec `-Version`,
`-AgentCapture`, `-Relay` et `-OpenCode` de `Build-Installer.ps1`. Le script
`Prepare-Browser.ps1` réutilise Node, playwright-core et le Chromium du cache
Playwright. Il inventorie les fichiers dans `browser/inventaire-browser.json`.
Le paquet `*-complet.exe` est distinct du paquet de mise à jour automatique.
La navigation cible les pages HTTP et HTTPS publiques. Les sites nécessitant
un réseau privé ou des WebSockets peuvent ne pas fonctionner.

La version Windows publiée est indiquée par `DESKTOP_INSTALLER_VERSION` dans [le catalogue des versions](../lanceur/releases.py). Elle utilise le manifeste Ed25519 du canal
Kiara et un installateur sans Authenticode. [Publication et preuves](../audits/2026-11-15-fusion-kiara/BASCULE.md#livraison-kiara-4033)

Dans le client classique 3.5.62, ouvrir **Mises à jour** et installer la
3.5.63. Dans cette dernière, cliquer sur **Passer à Kiara 4**. Le client
vérifie l’installateur, l’exécute pour le compte Windows courant et ouvre
Kiara 4 avec l’accès existant. Le relais conserve le profil chiffré par
DPAPI et retrouve les réglages, l’historique et les brouillons de l’appareil.

Dans Kiara sur Windows, ouvrir **Réglages → Mises à jour**. En 4.0.10,
le raccourci du portail ouvre les réglages de l’appareil. Y choisir l’onglet
**Mises à jour**. Une fois sur Kiara 4.0.2 ou ultérieure, choisir
**Vérifier les mises à jour** et **Mettre à jour le client**. Kiara vérifie le
paquet du serveur, enregistre les changements en cours et redémarre après
l’installation pour le compte Windows courant. Une 4.0.0 ou 4.0.1 déjà installée
doit recevoir ce premier paquet via le téléchargement ci-dessous.

Pour une installation manuelle, ouvrir **Clients & accès** dans la console Kiara et
choisir **Télécharger Kiara 4 pour Windows**. Au premier lancement,
coller le code fourni depuis **Clients & accès** dans la console serveur.
Le même installateur convient à tous les utilisateurs.

Le candidat Windows de recette verrouille le profil avant l’ouverture des
données. Il détecte aussi une ancienne fenêtre WebView2 déjà ouverte avec le
même profil. Fermer les anciennes versions avant de lancer Kiara : elles ne
participent pas au nouveau verrou et peuvent encore démarrer après sa vérification.
Le client et son relais doivent provenir du même installateur.

Les brouillons de réunion et fragments audio locaux du portail dépendent aussi
du port du relais local. Dans le candidat, Kiara vérifie les origines Tauri et
enregistre le port lorsqu'une seule contient des données. Si plusieurs origines
contiennent des données ou si une origine ne peut pas être vérifiée, le démarrage
s'arrête sans les effacer ; leur fusion automatique reste à qualifier. Conserver
les données et éviter de remplacer un brouillon qui semble absent.
Sous Linux, le paquet de recette utilise uniquement Tauri. Le verrou protège
le profil contre une autre instance Tauri ; fermer les anciennes versions,
qui ne prennent pas nécessairement ce verrou. Tauri et son relais doivent
provenir du même paquet complet.

La navigation de la fenêtre est limitée à l’origine locale fournie au démarrage.
Sous Linux, seule la commande native de zoom est exposée au contenu de cette
origine et à la fenêtre Kiara ; Windows utilise le zoom natif de WebView2.
Pour agrandir ou réduire le contenu, utiliser Ctrl avec + ou - ; Ctrl + 0
rétablit la taille normale. Les incréments dépendent du système.
Les caches Cargo et npm, les fichiers temporaires et les résultats de compilation
vont dans `toolchain/tauri-work` sur le disque de travail. `-WorkRoot` permet de
choisir un autre dossier de travail. Par défaut, `-ToolsRoot` pointe vers
`toolchain` dans le dépôt. Pour fournir une autre installation de MSVC et Rust,
indiquez le dossier d’outils du disque de travail.
Sur ce poste, Cargo et Rust 1.99.0 sont sous `toolchain/Rust/cargo/bin` et Tauri CLI
2.13.0 sous `toolchain/TauriCLI-2.13.0`. Le script met aussi le cache des outils NSIS
dans le répertoire de compilation. [Configuration du cache Tauri](https://v2.tauri.app/reference/config/#uselocaltoolsdir)

L’archive Windows x64 officielle porte le SHA-256 `bc23ef46bd4fa12d8492a7b47c671b3da91aaff1599d127a39782d6fbd87d154`.
Le constructeur vérifie le SHA-256 de `cargo-tauri.exe` avant sa première exécution.
Le binaire Windows x64 extrait porte l’empreinte `bf4fb1860f538c234a844ccbe9694f77f19401236bec1c8c3e663236b0fe0265`.
[Téléchargement de Tauri CLI 2.13.0 et empreinte publiée](https://github.com/tauri-apps/tauri/releases/expanded_assets/tauri-cli-v2.13.0)

Le constructeur vérifie aussi le SHA-256 des archives NSIS 3.13 et
`nsis-tauri-utils` 0.6.1 avant extraction. Les fichiers du compilateur et du
plugin sont contrôlés dans le cache de travail avant leur utilisation.
Pour compiler hors ligne, placer `nsis-3.13.zip` et
`nsis-tauri-utils-0.6.1.zip` sous `<ToolsRoot>/nsis-archives` et définir
`CARGO_NET_OFFLINE=true`. Les URLs et empreintes attendues figurent dans
[le verrou NSIS](../dependances/nsis-windows.json).

Depuis la racine du dépôt actif :

```powershell
. .\maintenance\tauri-dev-env.ps1
cargo test -j 2 --locked --manifest-path .\client-tauri\Cargo.toml
cargo build -j 2 --locked --manifest-path .\client-tauri\Cargo.toml
```

Le binaire de recette se trouve sous `toolchain/tauri-work/Build/tauri-prototype`.
Compiler le pont WireGuard et le relais avec les ressources vocales Windows déjà
préparées. Placer le prototype compilé à côté de `kiara-relay.exe`.

```powershell
$dist = 'D:\Kiara\integration-agent\relais-tauri'
New-Item -ItemType Directory -Path $dist -Force | Out-Null
$bridge = Join-Path $dist 'wireguard-bridge.exe'
.\client-qwen\Build-WireGuard.ps1 -OutputBinary $bridge
.\client-qwen\Build-Client.ps1 -Relay -SkipManifest -DistributionDirectory $dist -WireGuardBinary $bridge
Copy-Item -LiteralPath (Join-Path $env:CARGO_TARGET_DIR 'debug\kiara-tauri-prototype.exe') -Destination $dist
& (Join-Path $dist 'kiara-tauri-prototype.exe') --profile-exe 'D:\Kiara\integration-agent\profil-de-recette.exe'
```

Le mode `--local-url http://127.0.0.1:PORT/chat` utilise un serveur de recette
démarré séparément. L’option `--hidden` masque la fenêtre pour l’automatisation.
L’option `--profile-exe` permet de choisir le fichier sans ouvrir la boîte de
sélection. En mode avec relais, la fenêtre attend la sauvegarde des conversations
et des brouillons avant de l’arrêter. Si l’enregistrement échoue ou si Kiara
signale des modifications en attente, Kiara demande de confirmer la fermeture.
Les fonctions natives et la distribution signée restent à qualifier.

Pour ouvrir les liens réseau et les preuves de jalon dans l’Explorateur,
définir `AGENT_OPEN_ROOTS` dans l’environnement de l’utilisateur Windows, avec
les chemins absolus des dossiers autorisés, séparés par `;`. Le relais vérifie
l’accès au projet et limite l’ouverture à ces dossiers et aux types de
documents pris en charge.

## Installateur de recette

Le script assemble un installateur NSIS en français pour le compte Windows
courant. Il prend le relais compilé par `Build-Client.ps1` et utilise Tauri CLI
2.13.0. Conserver le fichier build-manifest.json produit avec le relais.
Le script vérifie le nom, la taille et le SHA-256 avant de copier le binaire.
L’installateur de recette se trouve sous
`toolchain/tauri-work/Build/tauri-prototype/debug/bundle/nsis`
dans le dépôt sur D: avec les paramètres par défaut.

```powershell
.\client-tauri\Build-Installer.ps1 `
  -Relay (Join-Path $dist 'kiara-relay.exe') `
  -TauriCli '.\toolchain\TauriCLI-2.13.0\cargo-tauri.exe'
```

Pour construire un candidat en mode release, fournir `-Version` et
`-AgentCapture`. Le paquet utilise le nom **Kiara** et l’identifiant
`fr.kiara.desktop`, comme le client installé. Exemple avec un relais et un
composant WASAPI déjà compilés, depuis une copie de recette du dépôt.

```powershell
.\client-tauri\Build-Installer.ps1 `
  -Version 4.0.33 `
  -Relay (Join-Path $dist 'kiara-relay.exe') `
  -AgentCapture (Join-Path $captureDist 'kiara-agent-capture.exe') `
  -TauriCli (Join-Path $tools 'TauriCLI-2.13.0\cargo-tauri.exe') `
  -ToolsRoot $tools -WorkRoot $work
```

`$dist` et `$captureDist` désignent les dossiers des deux exécutables, `$tools`
le dossier `toolchain` du dépôt principal et `$work` un dossier de construction
de recette sur D:. Pour la recette native, installer la 4.0.32, appliquer la
4.0.33 puis réinstaller la 4.0.32 dans un environnement Windows isolé avec un
compte standard et un profil de test. Ce cycle a réussi pour le paquet publié
et le candidat e47 dans deux comptes distincts le 3 décembre 2026.
L’audit des dépendances a été clos le 3 décembre après validation de sept lots et traitement de douze recommandations. La réparation de Windows Sandbox reste du ressort de la maintenance du poste. La recette et le vérificateur hors ligne figurent dans les archives internes sous la référence `windows-nsis-vm-20261202`.

Pour signer le candidat avec Authenticode, fournir `-SigningTool`
avec le chemin de l’outil de signature, `-SigningArguments` avec ses arguments
et `-SignerThumbprint` avec l’empreinte du certificat de l’éditeur.
Le script ajoute le chemin de chaque binaire en dernier argument. Configurer les
identifiants du service de signature hors des arguments, car Tauri écrit la
configuration de construction sur disque. Le script vérifie la signature
Authenticode du relais, du helper, de l’application et du paquet NSIS, puis
affiche le SHA-256 du paquet. L’installateur `Kiara_<version>_x64-setup.exe` se trouve sous
`toolchain/tauri-work/Build/tauri-prototype/release/bundle/nsis`
dans le dépôt sur D: avec les paramètres par défaut.

## Helper WASAPI

Compiler le composant de capture avec un environnement Windows Python 3.13 qui contient
PyInstaller 6.22.3 et les versions de PyAV, NumPy et PyAudioWPatch verrouillées
dans `agent/requirements-audio.txt`. Le script vérifie que le binaire peut
inventorier les périphériques WASAPI. Passer le binaire à `Build-Installer.ps1`
avec `-AgentCapture` pour le livrer aux côtés du relais. Conserver le manifeste
kiara-agent-capture.build-manifest.json auprès de l’exécutable. Pour une
livraison, le fichier Kiara_<version>_x64-setup.exe.inputs.json associe
l’installateur aux empreintes des deux exécutables avant et après préparation.
Conserver aussi le fichier portant le suffixe .cdx.json auprès du paquet.
Le constructeur exige Tauri CLI 2.13.0 et Cargo.lock verrouille la crate Tauri à la même version.
Le profil de recette conserve l’identité prototype. Le profil
de distribution applique l’identité fr.kiara.desktop. Dans l’exemple, `$PythonAudio`
désigne le chemin de l’interpréteur de cet environnement sur D:.

```powershell
.\client-tauri\Build-AgentCapture.ps1 `
  -Python $PythonAudio `
  -OutputDirectory 'D:\Kiara\integration-agent\wasapi'
```

Pour la recette de transfert, après avoir fermé Tauri, le relais peut renvoyer
les fragments journalisés d’une séance existante avec
`kiara-relay.exe --sync-agent-capture <UUID-séance> <dossier-des-fragments>`.
Cette commande utilise le profil Kiara importé sous le compte Windows courant.
Elle conserve les fichiers locaux et vérifie chaque reçu du serveur. Dans Kiara,
les commandes de la séance pilotent la capture Windows. Si la connexion se coupe
pendant l’arrêt, le relais reprend le transfert des fragments dès qu’il peut joindre
le serveur, y compris après un redémarrage de Kiara.
## Paquet MSI du Bureau Windows

Pour embarquer le Bureau dans le relais Windows, passer `-Relay -DesktopPilot
-SkipManifest` à `client-qwen/Build-Client.ps1`. À cette étape, le paramètre
`-DesktopPilot` ajoute les ressources web au relais. Sans ces ressources le
client démarre sur Conversations et la recette du Bureau échoue.

Pour construire le MSI français de production, passer `-Bundle msi` à
`Build-Installer.ps1` avec la version, le relais, la capture et Tauri CLI.
Omettre `-DesktopPilot` à cette seconde étape pour conserver l’identité
`fr.kiara.desktop`. Tauri utilise WiX. Le constructeur conserve les empreintes
des entrées et l’inventaire à côté du MSI.

Le script `maintenance/production/Verifier-Msi.ps1` reçoit le chemin du MSI
dans `-Paquet`, la version dans `-Version` et le chemin du Kiara.exe de la
compilation dans `-Bureau`. Il contrôle une extraction administrative dans
`D:\temp`. La recette fonctionnelle reste nécessaire sur les fichiers extraits.

Le programme de mise à jour 4.0.53 attend un exécutable NSIS. Ne pas envoyer
de MSI sur ce canal. Le remplacement local des exécutables ne transfère pas
la gestion de l’installation à Windows Installer.
