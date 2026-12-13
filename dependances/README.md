# Moteurs tiers

Le relevé du 3 décembre 2026 identifie **Strata 0.1.56** CUDA 12.9
comme moteur texte actif. L’archive éditeur porte le tag de release
[v0.2.10](https://github.com/Niko1221/Strata/releases/tag/v0.2.10), avec
le build natif 06698c674673+cuda12.9. La note interne du manifeste mentionne 0.2.9.
Le serveur HTTP reste une adaptation Kiara de **0.1.43.1**, avec son tokenizer,
son profil experts et un encodeur P2200 séparé. La preuve du précédent
natif **0.1.54** et les contrôles du couple actuel sont consignés dans
[les archives internes des recettes d’architecture](../ARCHIVES-ET-PREUVES.md).
**0.1.45.3** reste l’[activation historique du 19 octobre](../maintenance/2026-10-19-strata-0.1.45.3/README.md).

Le [correctif des arguments XML/JSON mixtes et des champs obligatoires](../maintenance/2026-10-16-outils-mixtes/README.md), d'abord préparé sans interruption, a ensuite été [activé par un redémarrage demandé par l'utilisateur](../maintenance/2026-10-16-activation-outils-mixtes/README.md). Les 367 tests couvrent les cas fautifs et les essais réels après relance passent. Les patchs doivent être repris dans l'ordre : booléens, puis formats mixtes.

Le 16 octobre 2026, un [correctif local du parseur serveur Strata](../maintenance/2026-10-16-outils-booleens/README.md) a été installé : normalisation de `True`/`False` uniquement pour les arguments déclarés booléens, formats XML/JSON et streaming. Le binaire CUDA reste celui de la distribution officielle. Patch, sauvegarde de la source et empreintes sont conservés dans le dossier de maintenance ; 355 tests et des appels d'outils réels passent. Vérifier ce correctif lors d'une prochaine mise à jour des sources tierces. Le cache actif conserve désormais jusqu'à 20 conversations sauvegardées, dans un budget global de 30 Gio.

Le 13 octobre 2026, le moteur de production Flash-Next est devenu la distribution officielle CUDA 12 de Strata **0.1.43.1**, installée dans `strata-0.1.43.1/` avec sa source serveur, ses bibliothèques CUDA 12.9, son tokenizer et le profil experts testé. Les modèles restent dans `strata-data/`. La preuve de déploiement et la sauvegarde précédente sont dans `maintenance/2026-10-13-strata-0.1.43.1/`. L'ancien moteur P100 personnalisé reste disponible.

Depuis l'essai du 14 octobre, l'encodeur visuel P2200 utilise une compilation locale séparée dans `strata-0.1.43.1/vision-p2200-cuda12.4/` : CUDA 12.4.131, `61-real`, sources et empreinte dans son `BUILD.json`. L'encodeur officiel échouait à initialiser CUDA avec le pilote du poste et continuait sur CPU. Le moteur texte officiel reste inchangé. Le projecteur vérifié est dans `strata-data/vision/`. Voir [recette, preuves, mesures RAM/VRAM et retour arrière](../maintenance/2026-10-14-vision/README.md).

[Le catalogue de restauration](strata-recovery.json) épingle les archives
officielles du moteur actuel et des deux versions historiques. Depuis la
racine, passer l’une de ces archives depuis le NAS ou sa copie locale avec `--archive` et un dossier neuf
avec `--destination` à `maintenance/restore_strata_engine.py`. La commande
contrôle la taille et le SHA-256 de l’archive, l’empreinte du manifeste éditeur
et les sept fichiers natifs avant de rendre le dossier disponible. L’archive
éditeur 0.1.56 est conservée dans `//DS218/home/Sauvegarde/Serveur IA/Archives-et-preuves/E-Kiara/archives-dependances/strata-0.1.56`.
Pour contrôler une installation existante, passer son dossier à la même
commande avec `--installed`. Ce mode lit le manifeste du dossier et compare
la taille et le SHA-256 de chaque fichier déclaré avec le catalogue épinglé.
L’encodeur vision P2200 se contrôle séparément avec l’empreinte de son
`BUILD.json`.
Au démarrage, le superviseur reprend la version `strata_native_release` du
profil pour vérifier ce manifeste et les fichiers avant de créer le serveur
HTTP. Les profils existants qui pointent vers le moteur du profil de référence
reprennent sa version épinglée.

Le ZIP local du couple 0.1.56 et HTTP 0.1.43.1 est une archive distincte.
Sa copie vérifiée est conservée dans le sous-dossier `couple-kiara`.
Le catalogue consigne son empreinte et celle de son manifeste Kiara. Le ZIP
contient le Python applicatif et les roues verrouillées. Sa reconstruction exige
CPython Windows x64 3.12.14 avec SQLite 3.53.1. Le natif 0.1.54 est le
prédécesseur documenté. Les preuves historiques couvrent le natif et certaines
sources Python de cette version.

`moteurs.json` décrit les dépôts tiers et leurs modifications. Consulter le
catalogue de restauration pour les binaires éditeur.

Pour chaque entrée de `moteurs.json`, cloner `remote` dans `directory`, extraire le commit `patch_base`, puis appliquer le patch depuis ce dossier avec `git apply --binary <chemin-du-projet>/dependances/<patch>`. Copier ensuite les éventuels fichiers indiqués par `additional_directory` dans le moteur.

Le bootstrap de Strata installe les roues Python et CUDA avec leurs empreintes.
Il vérifie aussi le SHA-256 de toute archive de moteur préchargée dans
`engine/` avant de contacter la release épinglée. Une archive valide permet
l’installation hors ligne. Une archive altérée est écartée avec son marqueur
`.done`. Un miroir personnalisé exige `STRATA_PREBUILT_SHA256`.
Les verrous strata-bootstrap.lock et strata-cuda.lock sont fournis avec
les autres compléments du fork et se régénèrent depuis les fichiers .in
avec uv pip compile --python-version 3.11 --universal --generate-hashes.
Le bootstrap exige Python 3.11 ou supérieur et utilise Pillow 13.
Conserver un environnement 3.10 ancien comme sauvegarde lors de la migration.
Sur Windows, le lanceur contrôle le SHA-256 de l’installateur Python 3.14.10
avant de l’exécuter lorsqu’un interpréteur compatible doit être installé.
La recette couvre Python 3.11 sur Windows, Python 3.12 sous WSL et les roues
Windows CUDA. Sous Linux x86_64,
les trois profils TheRock installent ROCm avec des empreintes obligatoires.
Les familles gfx1100/gfx1101 et gfx1200/gfx1201 utilisent
`7.10.0a20251120`. gfx1030 utilise `7.13.0a20260422`, une version publiée
pour cette famille. La recette WSL couvre leur résolution hors ligne et le
refus d’une archive modifiée. La compilation et l’inférence sur une carte
AMD restent à vérifier.

Pour une restauration hors ligne, utiliser `STRATA_ROCM_LOCK` avec les liens
directs vers les copies locales et les mêmes SHA-256. Indiquer aussi la
version correspondante dans `STRATA_ROCM_VERSION`. Le bootstrap continue
d’utiliser un SDK ROCm système compatible lorsqu’il est disponible.

Le constructeur HIP Windows sélectionne les wheels TheRock 10.2.0a20260930
par carte et les vérifie par SHA-256 avant de compiler. La résolution pip
hors ligne a été vérifiée sur l’ensemble des six cartes et un sous-ensemble.
La compilation requiert les outils C++ x86/x64 de MSVC sur le poste de recette.

Les patchs contiennent les modifications locales, y compris les changements committés depuis la base. Les outils CUDA, modèles et environnements Python ne sont pas sauvegardés ici. Relancer `maintenance/Sauvegarder-Dependances.py` avant un commit pour actualiser cet instantané.
