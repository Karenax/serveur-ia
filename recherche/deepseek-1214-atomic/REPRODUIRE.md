# Reproduction sur le poste Fred

Les commandes ci-dessous partent de `D:\Serveur IA\recherche\deepseek-1214-atomic`. L’environnement utilisé est `E:\Maya\.venv\Scripts\python.exe`. Le serveur écoutant sur 8080 doit être le Qwen habituel et le port 8081 doit être disponible. Le profil de départ est sauvegardé dans `profil-initial.json`. Les fichiers modèles restent sur H: et D:.

```powershell
$python='E:\Maya\.venv\Scripts\python.exe'
& $python -B campagne.py cpu8,cpu2,cpu4,cpu6,cpu10,cpu12,cpu14,cpu16,cpu20,cpu24,cpu28,cpu32,eg1,eg2,eg4,eg8,eg16,eg32,no-stream,cache0,vram0.5,adaptive8,full8,none screen
& $python -B qualification.py
& $python -B rapport.py
& ./graphique.ps1
```

Le criblage alterne trois prompts et conserve les compteurs dans `mesures.jsonl`. Une nouvelle exécution ajoute des mesures. Pour reproduire dans un lot distinct, conserver les données existantes dans leur dossier d’origine et donner à la nouvelle campagne son propre dossier de résultats. Pour une seule série, `campagne.py cpu8 confirmation` fait trois passages par prompt. `campagne.py cpu8 prefill=2048` produit trois premiers passages et trois extensions de préfixe. La longueur réellement lue se trouve dans `prompt_n`, le nombre de tokens réutilisés dans `cache_n`. Le premier passage qualifie le cache de contexte, pas l’état physique du cache Windows ni celui des experts.

Les nombres de générations ou les tokens/s de deux requêtes simultanées ne sont jamais additionnés dans les tableaux de débit individuel. Le suivi facultatif `compteurs.py PID` lit le journal temporaire du worker et `telemetrie.py PID` interroge le moniteur interne toutes les deux secondes pendant la durée du processus de campagne. Les échantillons NVML, RAM et CPU sont associés directement à chaque requête dans `mesures.jsonl`.

## Sondes natives

La triade lit deux tableaux de 256 Mio et écrit un troisième avec des écritures non temporelles. Le débit publié compte 12 octets utiles par élément. C’est une mesure synthétique de la plateforme. L’utilisation des huit contrôleurs pendant l’inférence nécessiterait des compteurs matériels par canal. Le test réserve environ 768 Mio, effectue quatre passages par nombre de threads et vérifie le résultat. Utiliser le premier passage comme échauffement.

La sonde llama.cpp utilise le binaire Windows CUDA 12.4 b13382, son fichier ZIP `llama-b13382-bin-win-cuda-12.4-x64.zip` d’empreinte SHA‑256 `794c229bb92b1f146b15c5d3fe2993f140a17d2fde32333843cba5aab7458a7e` et les en-têtes du commit `6d44fea7e`. La recette locale emploie MSVC 14.44 et réutilise les DLL CUDA de `D:\Serveur IA\toolchain\cuda-12.4\bin`. Depuis une invite MSVC initialisée par `D:\Serveur IA\toolchain\msvc\setup_x64.bat`, dans le dossier temporaire voulu, compiler ainsi en adaptant les chemins des sources et en-têtes.

```bat
cl /nologo /O2 /arch:AVX2 /EHsc /std:c++17 bande-passante.cpp /Fe:triade.exe
cl /nologo /O2 /EHsc /std:c++17 /Iheaders comparatif-llama.cpp /Fe:comparatif.exe
```

Les sondes attendues par `qualification.py` sont `D:\temp\atomic-campagne-1214\triade.exe` et `D:\temp\atomic-campagne-1214\llama\comparatif.exe`. Le second exécutable doit se trouver à côté de `llama.dll` et des backends ggml. Il ouvre les sept shards par leurs chemins individuels, dans l’ordre, et reçoit les IDs exacts du prompt de code via `tokens-code.json`. La sortie JSON précise le nombre de tokens décodés et la durée. [Distribution llama.cpp](https://github.com/ggml-org/llama.cpp/releases/tag/b13382)

## Utiliser les profils

Avec la RTX 4080 libérée via le lanceur, utiliser depuis `E:\Maya` son interpréteur `.venv\Scripts\python.exe` et la commande `maya.py --config "D:\Serveur IA\recherche\deepseek-1214-atomic\profils\performance-maximale.json" --port 8081 --yes --plain`. Le profil quotidien s’utilise de la même façon. Les poids et le worker sont référencés par leurs chemins existants sur ce poste.

Pour reproduire la cohabitation depuis le dossier de l’étude avec le Python de Maya, exécuter `python -B cohabitation.py --compact`. Le script libère la RTX via le lanceur, ouvre Qwen sur 18083 avec 32 768 tokens de contexte et 1 024 cellules KV résidentes, puis DeepSeek sur 18081 sans DSpark. Il teste les deux services et rétablit le profil Qwen de production. Les mesures de cohabitation sont réécrites lors de cet essai.
