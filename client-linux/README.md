# Kiara pour Linux — client vocal

Cible : PC Ubuntu 24.04 / Debian 13, processeur x86_64,
session graphique et Python 3.12 ou 3.13. Le constructeur peut aussi produire un
paquet ARM64 ; cette cible n’a pas été validée sur un appareil.

Le chat, les modèles disponibles, les projets, les documents, le correcteur,
les images jointes, l’historique synchronisé et l’API locale reprennent les
sources du client de bureau. WireGuard est intégré, sans configuration réseau
système ni droits administrateur. L’accès HTTPS existant est conservé.

La dictée et la conversation vocale utilisent le microphone Linux via
PipeWire/PulseAudio. Low reconnaît le français sur le PC avec Parakeet v3 et
lit la voix française du serveur. Max peut utiliser le serveur Kiara pour la
reconnaissance et la synthèse avancées ; le complément Max local Windows n’est
pas installé sur Linux. Le mot d’appel expérimental « Bonjour Kiara » est inclus.

Sous Linux, le microphone se ferme pendant la réponse de Kiara puis se rouvre
automatiquement. L’interruption par la parole est désactivée pour éviter que
Kiara ne retranscrive le son de ses haut-parleurs. Couper le micro ou raccrocher
ferme le processus de capture. Dans le vocal, « Choisir une capture » ouvre le
portail de capture du bureau Linux. Selon le bureau, celui-ci propose une zone,
une fenêtre ou capture directement l’écran entier. Kiara permet ensuite de
choisir localement une zone, à la souris ou par coordonnées. Vérifiez l’aperçu et retirez-le si nécessaire :
l’image n’est jointe qu’à la prochaine question. Le portail peut conserver une
copie locale de la capture. Si le portail est absent, joignez une image enregistrée.
Cette fonction nécessite `xdg-desktop-portal` et un backend de capture adapté au
bureau graphique ; elle peut ne pas être proposée par tous les environnements.
Les mises à jour sont manuelles :
les EXE Windows proposés par le serveur ne sont jamais installés sous Linux.

## Installer

Installer les prérequis système (Ubuntu 24.04) :

```sh
sudo apt install python3 python3-venv python3-tk gnome-keyring pulseaudio-utils gstreamer1.0-pulseaudio libegl1 libopengl0 libxcb-cursor0 libnss3 libasound2t64 libgtk-3-0 libwebkit2gtk-4.1-0
```

Télécharger **l’archive complète Tauri**, le manifeste externe `.manifest.json`
et sa signature `.manifest.json.sig`. Préparer séparément la clé publique Ed25519
de publication approuvée et le script `maintenance/verify_linux_release.py` issu
des sources Kiara authentifiées. À la première installation, obtenir la clé et
contrôler son empreinte par un canal de confiance avant de l’utiliser. Le script
utilise Python 3 et OpenSSL 3.
Les sources de l’installateur se trouvent dans le dossier `client-linux`. L’installation se lance depuis l’archive complète extraite.

Placer les trois fichiers téléchargés dans un dossier de téléchargement privé.
Indiquer la version annoncée par le canal de publication approuvé et
l’architecture du poste (`amd64` ou `arm64`). Depuis ce dossier, vérifier
l’archive avant de créer le dossier d’installation. Garder les fichiers vérifiés
dans ce dossier privé jusqu’à l’extraction. Si la destination existe, choisir
un autre dossier pour conserver l’installation existante.

```sh
version=4.0.33
architecture=amd64
archive="Kiara-linux-$architecture-$version-tauri.tar.gz"
destination="$HOME/.local/opt/kiara/${archive%.tar.gz}"
publication_key="$HOME/.config/kiara/cle-publication.pem"
verifier="$HOME/.config/kiara/verify_linux_release.py"
python3 "$verifier" "$archive" --version "$version" --public-key "$publication_key" &&
  mkdir -p "$HOME/.local/opt/kiara" &&
  mkdir "$destination" &&
  tar -xzf "$archive" -C "$destination" &&
  cd "$destination/Kiara-linux-$architecture" &&
  python3 installer.py &&
  ./start-tauri.sh
```

Sur une ancienne publication distribuée avant les manifestes, obtenir
l’archive, `.sha256` et `.sha256.sig`, puis ajouter explicitement `--legacy`
à la commande de vérification. La version attendue et la clé approuvée
protègent aussi un retour à une version antérieure choisie. Une publication
avec manifeste utilise la commande par défaut, qui s’arrête si un fichier
manque ou si un contrôle échoue.

Le raccourci `./start.sh` ouvre aussi le client Tauri. Le profil, le trousseau
et les données locales restent séparés du dossier d’installation. Si des
données d’une ancienne interface sont détectées, la récupération expérimentale
s’arrête et les conserve ; elle ne les migre pas automatiquement.

Le client Tauri empêche l’ouverture simultanée du même profil Linux, avant le
chargement de ses données. Fermez les anciennes versions avant de le lancer.
Si un brouillon local ou un audio en attente semble absent
après relance, ne pas le remplacer : un changement de port du relais peut le
masquer. Conserver le profil et les anciennes versions en attendant une
procédure de récupération vérifiée.

Le candidat vérifie les origines Tauri avant de choisir le port d'un profil
existant. Il s'arrête sans modifier les données si plusieurs origines sont
utilisées ou si la vérification échoue ; leur fusion reste à qualifier.

Le fichier `build-manifest.json` et le dossier `client` doivent
être présents à côté de `installer.py`. Si le manifeste est absent, reprendre
l’extraction de l’archive complète. Le paquet actuel contient wheelhouse, avec
la wheel kiara-shared vérifiée par l’installateur. Les anciens paquets conservent
leur dossier shared.

L’installateur vérifie les empreintes des roues Python du verrou, puis crée un
environnement neuf dans le dossier extrait et ajoute Kiara au menu des
applications de votre session. Pour réparer une installation, fermez Kiara
et relancez l’installateur dans le même dossier. Il conserve l’ancien
environnement au chemin affiché et le remet en place si la reconstruction
échoue. L’installation se fait avec les droits de votre session. Un bureau avec service
Secret Service et trousseau déverrouillé est nécessaire (GNOME Keyring ou service
compatible). Le paquet Tauri utilise WebKitGTK et requiert ses bibliothèques système.
Ne pas désactiver le bac à sable
du moteur web pour lancer l’application.

Pour enregistrer une réunion dans le portail Tauri, accepter la demande d’accès
au microphone. Lorsque WebKitGTK ne propose pas WebM, Kiara utilise des fragments
WAV PCM pour conserver l’audio. Le paquet GStreamer ci-dessus permet l’accès à
PulseAudio ; sa présence ne remplace pas la vérification du microphone sur le poste.
Pour enregistrer aussi le son du PC, sélectionner l’option correspondante et
autoriser les deux sources audio. Kiara enregistre le microphone et tous les sons
de la sortie par défaut au démarrage sur deux pistes distinctes. Si la sortie
change, arrêter la capture puis démarrer une nouvelle séance. La boucle est
retirée à la fin de la capture ; le périphérique de sortie par défaut ne change
pas. Cette fonction exige `pactl` et un serveur PulseAudio ou compatible qui
accepte les sources de boucle. Vérifiez son fonctionnement sur votre poste.

Les bibliothèques natives sont installées depuis leurs paquets binaires.

Au premier lancement, choisir le client personnel `.exe` fourni par
l’administrateur. Il est lu sans être exécuté ; seul son accès est importé et
enregistré chiffré. Aucun Wine ni WebView2 n’est nécessaire. Demander un accès
distinct pour chaque appareil utilisé simultanément ; importer le même fichier
sur deux appareils peut interrompre leurs connexions WireGuard.

## Utiliser le vocal

Choisir le microphone et la sortie audio dans les réglages Linux. La session
graphique doit disposer de PipeWire avec `pipewire-pulse` (standard sur Ubuntu
24.04) ou de PulseAudio. Pour le son du PC en réunion, Kiara crée une source de
boucle temporaire dans la session audio sans changer la sortie par défaut.

Ouvrir **Vocal**, garder **Low**, puis cliquer **Installer le vocal** : environ
680 Mo de modèles publics sont téléchargés une seule fois et vérifiés par leurs
empreintes. Cliquer ensuite **Démarrer la conversation**. Parler, attendre la
réponse lue, puis parler de nouveau. Les boutons **Couper le micro** et
**Raccrocher** restent disponibles. Les modèles de dictée et du vocal sont partagés.

Pour **Max**, choisir cette qualité dans les réglages du vocal : le traitement
est fixé au **Serveur Kiara**. Le serveur doit avoir Max disponible. Si les modèles
Low ne sont pas installés, environ 9,3 Mo d’outils de détection de parole suffisent
sur le PC. Dans ce mode, le son du micro est transmis au serveur par l’accès
authentifié existant. En Low et en dictée, l’audio reconnu reste sur le PC ;
seul le texte est envoyé lors de la conversation ou de l’envoi du message.

Les données sont conservées dans `${XDG_DATA_HOME:-~/.local/share}/kiara`,
chiffrées avec une clé enregistrée dans le trousseau de la session. Sauvegarder
ce dossier **et le trousseau**. Une clé perdue n’est jamais remplacée quand des
données chiffrées existent. Les conversations synchronisées restent sur le serveur ;
l’import n’emporte pas les brouillons locaux du PC Windows.

Pour une mise à jour, fermer Kiara et suivre la procédure d’installation avec
la nouvelle archive. Le raccourci est remplacé une fois l’installation réussie.
Garder le dossier de données personnelles et le trousseau de la session pour
retrouver les brouillons après la mise à jour.
Pour désinstaller, supprimer le raccourci `${XDG_DATA_HOME:-~/.local/share}/applications/kiara.desktop`
et le dossier de l’application. Sauvegarder les données personnelles avant de les supprimer.

## Construire et vérifier

Depuis la racine du dépôt, compiler le client avec Rust et les bibliothèques de
développement GTK 3 et WebKitGTK 4.1 installés sur Linux. La recette AMD64
avec Tauri 2.13.0 utilise Rust 1.99.0.

```bash
python3 -B maintenance/build_linux_tauri.py --version 4.0.12 \
  --work ./build-linux --output ./dist/kiara-linux
```

Le constructeur vérifie les sources GLib 0.22.11 sélectionnées par Cargo à
partir de leur archive officielle. Cette version inclut la correction
RUSTSEC-2024-0429. La construction garde les octets du verrou du dépôt.
Le constructeur réserve un cache de compilation distinct pour cette version
vérifiée. Utiliser `--offline` avec un cache Cargo déjà rempli. Avec `cargo vendor`,
rendre la configuration Cargo visible depuis le dossier de travail ou via
`CARGO_HOME`, puis fournir l’archive verrouillée avec `--glib-archive`.

Un ancien verrou qui épingle GLib 0.18.5 prend encore la voie du backport
vérifié. Pour cette voie hors ligne, fournir l’archive 0.18.5 avec `--glib-archive`.

Garder `kiara`, `tauri-build.json` et `Cargo.lock` ensemble, puis assembler le paquet
avec le Python de construction. Exemple sous Windows.

```powershell
& '.\toolchain\build-python\Scripts\python.exe' maintenance/package_linux_client.py --tauri-binary '<dossier-Linux>\kiara' --tauri-version 4.0.12 --require-tauri-provenance
```

Le conditionneur vérifie le marqueur de version, l’architecture et les empreintes
du binaire et du verrou, ainsi que la provenance GLib. Il inclut le manifeste de
compilation et le verrou Linux dans l’archive. La signature de publication reste
une étape séparée.

Sur le poste de publication Windows, signer l’archive vérifiée avec la clé Kiara existante.

```powershell
& '.\toolchain\build-python\Scripts\python.exe' maintenance/sign_linux_release.py '<archive>' --signing-home '.\lanceur'
```

Le programme conserve le format de `.sha256.sig` et crée le manifeste externe
`.manifest.json` ainsi que `.manifest.json.sig`. Le manifeste v1 contient le
nom de l’archive, la version, la plateforme, la taille en octets et le SHA-256.
La signature Ed25519 détachée de 64 octets couvre les octets exacts du manifeste.
Le vérificateur limite les métadonnées à 4 Kio et l’archive à 8 Gio. Publier
ensemble l’archive et ses quatre fichiers de vérification. L’option
`--public-key-out` exporte la clé publique au format PEM pour sa remise par
un canal de confiance. [Vérification Ed25519 OpenSSL](https://docs.openssl.org/3.0/man1/openssl-pkeyutl/#ed25519-and-ed448-algorithms)

`requirements.txt` décrit les dépendances directes. L'installateur utilise
`requirements.lock` : versions directes et transitives fixées et empreintes
SHA-256 des paquets binaires exigées par pip. Pour les mettre à jour, régénérer
le verrou depuis les dépendances directes, puis contrôler les paquets et les
installations pour Python 3.12 et 3.13, sur AMD64 et ARM64, avant publication.

Le constructeur utilise le Go épinglé de `wireguard-toolchain.json`, vérifie les
modules et compile le bridge pour Linux avec CGO désactivé. `--architecture arm64`
sélectionne ARM64. `--output` choisit un dossier de livraison distinct.
Les fichiers sont sélectionnés explicitement : aucun profil, token, historique,
clé ou fichier de production n’entre dans le paquet. Seul le petit modèle public
du mot d’appel est inclus ; les modèles Parakeet restent téléchargeables depuis
le client. Le manifeste donne
la version et les empreintes SHA-256 des fichiers. Il permet de repérer une
altération, mais ne remplace pas une signature de publication.

Sur Linux, après installation :

```sh
./start.sh --self-test
./start.sh --audio-self-test
```

Le premier contrôle vérifie le chiffrement via le vrai trousseau, les ressources
et le bridge natif, sans contacter le serveur. Le second ouvre le microphone,
reçoit une seconde de PCM puis le ferme, sans enregistrer ni envoyer d’audio.
Après installation des modèles, `./start.sh --conversation-self-test --self-test`
teste aussi l’ouverture, la coupure et la réouverture du micro avec la reconnaissance.
Tester ensuite la fenêtre, le clavier,
une connexion avec un accès de test, un échange, une pièce jointe, les projets,
la synchronisation et la fermeture avec sauvegarde. La recette
sous WSL AMD64 couvre l’installation, l’ouverture de la fenêtre et le retour
au paquet précédent. Vérifier le microphone et l’accès au serveur sur un poste
Linux avant diffusion générale.

Référence : [trousseau Secret Service](https://keyring.readthedocs.io/en/stable/).
La capture utilise [parec de PulseAudio](https://www.freedesktop.org/wiki/Software/PulseAudio/Documentation/User/).
