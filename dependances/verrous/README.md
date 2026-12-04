# Environnements Kiara verrouillés

Les sept fichiers `*.requirements.txt` enregistrent les versions effectivement
résolues par Python et les empreintes SHA-256 des distributions publiques PyPI
et des roues CUDA officielles PyTorch.
`manifest.json` enregistre aussi l’empreinte de chaque verrou.

Vérification sans accès réseau :

```powershell
& '.\Strata-src\.venv\Scripts\python.exe' maintenance/verrous_runtime.py check
```

Quand `launcher-runtime.json` est présent dans le dossier de données du lanceur,
le contrôle complet vérifie aussi son interpréteur et l’installation de
`kiara-shared` contre le verrou Strata. Le résultat `lanceur` est distinct
du contrôle du serveur HTTP Strata. Le contrôle utilise le pointeur local du
poste et le chemin `KIARA_DATA_DIR` lorsqu’il est défini.

Pour reconstruire, créer un environnement neuf avec la même version de Python,
puis installer son verrou avec `pip install --require-hashes -r <verrou>`.
Les verrous ne doivent pas être synchronisés aveuglément dans un environnement
partagé ou dans l’installation personnelle Hermes.

Strata, EG2 et la voix utilisent Python 3.12 ; Hermes Fred utilise Python 3.14.
EG2 possède deux profils : `eg2` pour le secours CPU et `eg2-gpu` pour CUDA 12.6.
Le profil actif est sélectionné dans `lanceur/eg2-runtime.json`. Préparer un
venv autonome en recette avec `maintenance/prepare_eg2_gpu.py --destination <dossier>`.
Le paquet CPU de repli conserve son propre verrou. Le même préparateur accepte
`--profile voix-serveur` pour restaurer Phonon dans un venv distinct.
Les SDK et poids restent séparés. `artifact-tool-v2` est un outil du poste et
n’appartient pas à l’application. `hermes-agent` provient du commit et du patch
locaux, pas d’un paquet PyPI versionné `0.0.0` : installer ses dépendances publiques
avec le verrou puis sa source locale en mode éditable avec `--no-deps`.

## Préparer le runtime privé Hermes

Utiliser CPython 3.14 Windows x64, un dépôt Git local qui contient le commit
Hermes `79651b71bd56efd76d06f3de1df64dde09b58ff3` et un dossier candidat neuf.
Le préparateur extrait ce commit et vérifie l’empreinte du patch canonique
`hermes-fred.patch` au format LF. Il vérifie le verrou public
`hermes-fred.requirements.txt` avec le manifeste et installe les roues avec
`--require-hashes --no-build`. Il installe ensuite la source extraite en
editable hors ligne avec `--no-deps --no-build-isolation`.

```powershell
& $python314 -B maintenance/2026-10-21-correctifs-audit/preparer_hermes.py --base-python $python314 --source-repository $depotHermes --destination $candidatHermes
```

Dans cette commande, `$python314` est le chemin de Python 3.14 et
`$depotHermes` le dépôt Git local. `$candidatHermes` désigne le nouveau
dossier de préparation. Ajouter `--offline` lorsque les roues sont présentes
dans le cache uv. `$env:UV_CACHE_DIR` permet de choisir ce cache et `--uv`
permet de préciser l’exécutable uv.

Le reçu `candidate.json` contient les empreintes et les versions vérifiées.
Les références de l’installation effective sont dans le pointeur
`toolchain/hermes-security-runtime/runtime.json`. La sélection du candidat
fait partie de l’intervention de mise en service.

## Reconstruire et contrôler les profils

Un environnement de développement peut hériter du `site-packages` du runtime
d’outillage. Le générateur retient la première distribution réellement résolue
par Python ; les doublons des dossiers de repli ne remplacent pas ses versions.
Une reconstruction avec les verrous dans un venv neuf n’exige pas cet héritage.

Depuis le 26 octobre, Strata n’hérite plus du runtime d’outillage et le constructeur
Windows dispose de son propre profil `construction-windows`. Préparer ce dernier
avec `maintenance/prepare_build_environment.py`. Le contrôle rapporte tous les
environnements avant d’échouer, afin qu’un écart ne masque pas les suivants.
Utiliser `check --profile conversation-windows` pour ne vérifier que ce profil.

La wheel `kiara-shared` est construite avec les outils du constructeur verrouillé.
Son manifeste conserve l’empreinte de chaque fichier copié dans l’instantané de
construction, la date utilisée pour produire la wheel et l’empreinte de la wheel.
Les constructions serveur, client Linux et client Windows exigent que cet
instantané corresponde aux sources de travail.
Le paquet serveur inclut la wheel et son manifeste. Installer la wheel avec
`maintenance/build_shared_wheel.py --install` après installation du verrou public.
Le contrôle des profils Strata, EG2 et construction Windows vérifie également
l’installation de la wheel. `check --shared-wheel <dossier>` fournit le manifeste
et la wheel quand le profil ne possède pas encore son propre dossier de livraison.
`check --profile eg2 --python <interpréteur>` vérifie un runtime de recette
avec le même verrou que le profil configuré.
Le pointeur Hermes privé est résolu avant le bootstrap personnel et son verrou
est vérifié par le contrôle du profil. Les répertoires Hermes de dépendances
et d’outils restent des prérequis explicites.

Les versions approuvées et les URL directes des roues CUDA sont déclarées dans
`profils.json`. Chaque profil choisit ses pins communes dans `use_common_pins`.
Les versions propres au profil restent dans `pins`. Pour déroger à une version
commune, retirez sa référence de `use_common_pins` et déclarez la version dans
`pins`. Préparer de nouveaux verrous dans un dossier de recette avec
`maintenance/compile_runtime_locks.py --output <dossier>`. Le compilateur vérifie
que la résolution correspond aux versions déclarées. Avant de promouvoir les
verrous, tester les venvs neufs et comparer les profils. Les verrous sont stockés
en LF pour que leur empreinte reste identique après un checkout Git.
Le contrôle des versions installées reste disponible via
`maintenance/verrous_runtime.py check`.

Les fichiers sources de dépendances qui reprennent une version commune sont
déclarés dans `requirement_sources` par chemin relatif au dépôt. Après une
modification de `common_pins`, exécuter
`python maintenance/compile_runtime_locks.py --sync-sources write`. Cette
commande actualise les lignes déclarées dans les fichiers sources. Régénérer
ensuite les verrous concernés avec la procédure propre à chaque composant.
Reporter aussi toute modification de la pin `cryptography` dans
`shared/pyproject.toml`. Le contrôle compare cette dépendance à la pin commune.
Le contrôle `--sync-sources check` est aussi exécuté par
`maintenance/check_sources.py`.
Le bootstrap du fork Strata appartient à son propre dépôt et se régénère séparément.
