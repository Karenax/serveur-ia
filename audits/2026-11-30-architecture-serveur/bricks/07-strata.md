# Brique `Strata` — moteur d'inférence local C++/CUDA du serveur IA

Audit en lecture seule du 30 novembre 2026. Périmètre : `Strata-src/` (moteur C++/CUDA/HIP,
serveur HTTP Python, installateur, tests, outils). Chemins relatifs depuis la racine du dépôt
sauf mention contraire. La source auditée est la version **0.1.35** (`Strata-src/CMakeLists.txt:11`) ;
le binaire effectivement déployé est `strata-0.1.56-cuda12` (voir §11).

## 1. Responsabilité

Strata est le **moteur d'inférence local « Qwen »** du poste Fred : il exécute le modèle
mixture-d'experts Qwen3.8-Flash-Next (125 Md paramètres, 48 couches, 24 576 experts dont 10 actifs
par token) sur une carte NVIDIA/AMD (12 Go+ de VRAM) en répartissant le travail entre VRAM, RAM
système (~34 Go d'experts épinglés) et CPU. Il expose un serveur HTTP **compatible OpenAI et
Anthropic** sur `127.0.0.1:8080` plus une petite application web (Chat / Monitor), un client
terminal (`chat.py`) et un installateur one-click (`setup.py`). Dans Kiara, c'est le profil
«Strata» verrouillé décrit dans `ARCHITECTURE-ACTUELLE.md` : « Inférence locale — Strata, selon la
configuration du lanceur ; exécution des modèles et état du moteur séparés du portail et du
client ». EG2 (embeddings) est un runtime séparé (`lanceur/eg2_runtime.py`) qui ne parle pas à
Strata.

## 2. Carte des fichiers

```
Strata-src/
├── AGENTS.md / README.md / docs/      # contrats, docs détaillées (DETAILS.md, INSTALL.md, MULTI_GPU.md, paper/)
├── CMakeLists.txt (1035 l)            # project(strata VERSION 0.1.35) ; options CUDA/HIP, cibles ci-dessous
├── setup.py (3416 l) + setup.sh / SETUP.bat / START-HERE.bat   # installateur one-click (venv, modèle, build)
├── chat.py (116 l)                    # client terminal SSE vers /v1/chat/completions
├── requirements.txt                   # jinja2, numpy, psutil, pillow, requests, tqdm, cmake, ninja (pinnés)
├── Dockerfile + docker-entrypoint.sh  # image GPU (compile au build, /data en volume, port 8080)
├── data/                              # profils embarqués : expert-profile.bin, draft_vocab*.bin, cvec
├── third_party/ggml/                  # llama.cpp/ggml vendored (parité + noyaux empruntés)
├── bench/results/                     # campagnes de bench datées (JSON/MD) ; bench/micro/ absent de ce checkout
├── serve/                             # serveur HTTP Python (point d'entrée Kiara)
│   ├── server.py (2619 l)             # ThreadingHTTPServer, routes, Service, StrataEngine (sous-proc `strata --serve`), MockEngine
│   ├── frontend.py (579 l)            # normalisation OpenAI/Anthropic, template Jinja (chat_template.jinja, golden chat_golden.json), parseur de flux
│   ├── mcp.py (676 l)                 # client MCP : outils externes offerts au modèle (`strata_mcp: true`)
│   ├── structured.py                  # sortie JSON structurée validée
│   ├── telemetry.py                   # sondes NVML (ctypes) / sysfs AMD / psutil pour le Monitor
│   ├── winjob.py                      # job object Windows : tue moteur/vision/MCP à la fermeture du serveur
│   ├── web/                           # app web : index.html (Chat), monitor.html/.js, app.js, app.css
│   └── test_*.py / test_*.cjs         # tests serveur (mock engine, lifecycle, MCP, structured, monitor, winjob)
├── chat.py, tools/                    # outils Python : pack/gguf (strata_pack, gguf_reader/writer, iq_pack, pack_layer/index),
│                                      # calibrate, conversation_cache_* (parity/soak/isolation/http_smoke), strata_mcp.py (serveur MCP stdio),
│                                      # strata_tokenizer.py, mtp_*, needle_bench, hip/ (build/package Windows), test_setup_*.py (tests sans GPU)
├── src/ + include/strata/             # moteur C++, organisé en couches :
│   ├── artifact/    gguf_reader(.hpp/.cpp), gguf_split, dequant   # lecture GGUF multi-shards, garde-fou d'architecture qwen4exp, déquant
│   ├── core/        device.cu, pinned.cu, platform/memory|direct_file  # arène VRAM (1 cudaMalloc/région), arène hôte épinglée (large pages), I/O direct
│   │                graph.cpp        # GraphRegistry : capture/replay CUDA graphs par (layer_type, n_tokens), tampons à adresses fixes
│   │                weights.cpp      # poids denses chargés en VRAM en forme moteur (pack → engine, index.txt)
│   │                layer.cpp (1321 l)# une couche GDN composée (ordre des noyaux = spec ref/gdn.py)
│   │                session.cpp (970 l)# SessionState : état par couche (12 QSA + 36 GDN), boucle hôte un token à travers 48 couches, handoff CPU↔GPU
│   │                expert_source.cpp (2384 l), expert_cache.cpp, remote_experts.cpp  # experts : source fichier/mmap, cache VRAM (slots, profil de fréquence), tiers sur autres GPU
│   │                conversation_snapshot/state/memory/buffer  # checkpoints KV (prompt-cache) et conversations parkées (conversation-cache)
│   │                mtp.cpp, native_dense/head, verify.cpp   # couche draft MTP, tête native, vérif logits
│   │                *_main.cpp       # strata-device, strata-load, strata-concurrent, strata-overlap (diagnostics)
│   ├── kernels/     cpu/ (pool de workers AVX2/AVX512, expert, iq_*, kq_avx2) et cuda/ (*.cu : gemv s2/s, iq, kv_q4/kv_q8, qsa, gdn/gr, rope, router, sampler, native_*) + *_parity.cpp (parité bitwise)
│   ├── prefill/     gemm.cu (cuBLAS/hipBLASLt), kernels.cu, moe_mmq.cu, prefill.cpp   # lecture du prompt par chunks (GEMM tensor-core)
│   ├── program/     generate.cpp (6603 l)  # binaire `strata` : CLI (--tokens) et --serve (boucle stdin/stdout)
│   ├── plan/        plan_main.cpp (`strata-plan`)  # plan mémoire VRAM vs cudaMemGetInfo
│   ├── spec/        controller, draft_policy, suffix_drafter   # décodage spéculatif (MTP/DFlash2, fenêtre, politique)
│   └── ngram/       ple_reader   # table de hachage PLE sur SSD
└── tests/                             # core/ (gguf_split, expert_layout, expert_cache_per_layer, file_expert_source, native_dense_ple_key),
                                       # cuda/ (prefill_p100, prefill_mmq_kquant), hip/ (8 tests), platform/, data/ (fixtures)
```

## 3. Points d'entrée

| Exécutable / route | Signature / contrat | Qui appelle quoi |
|---|---|---|
| `strata` (C++) | `strata --pack DIR --native FILE.gguf [--max-context N --kv int8 --expert-cache auto --spec 6 --draft dflash2 ...] --serve` ; CLI one-shot `--tokens i,i,...` | Lancé en sous-processus par `serve/server.py` (`StrataEngine.__init__`, server.py:246 : `[exe, "--serve", *args]`, stdin/stdout texte) |
| Protocole `--serve` | stdin : `GEN <max_new> <sampling…> <id,id,...>` / `GENI <max_new> <fichier> <ids>` / `STOP` / `QUIT` ; stdout : `READY <ctx> stop`, `INFO k=v…`, `T <id>`, `PP <pos> <total> <ms> <tok/s>`, `RESUME/REUSED <n>`, `DONE <gen> <prompt> <p_ms> <d_ms> <finish> …`, `ERR <msg>` (`src/program/generate.cpp:3703-4800`) | `StrataEngine.generate()` (server.py:396) écrit GEN, lit T/DONE ; STOP si le client part tôt |
| `python -m serve.server` | `main()` server.py:2405 : `--engine mock|strata --config <json> --host --port (défaut 8095) --api-key --lazy --idle-unload --mcp-config …` ; port 8080 en config Kiara | **Lanceur Kiara** : `lanceur/runtime.py:32` exécute `[PYTHON, -u, -m, serve.server, --engine strata, --config <sessions/<ts>/strata.json>, --host, --port]` avec `cwd` = source Strata déployée ; supervisé par `lanceur/app.py:167-176` (`start()` → `build_config` core.py:187 depuis `base-strata.json`) |
| HTTP GET | `/health` `/api/health` (service=strata, loaded), `/status`, `/v1/status`, `/v1/models` `/models`, `/props`, `/slots`, `/metrics`, `/api/requests`, `/settings`, `/mcp`, `/` (index.html), `/api-monitor`, `/web/*`, `/fonts/*` (server.py:1824-1935) | `lanceur/core.py:252 health(host, port=8080)` ; moniteur web ; lanceur |
| HTTP POST | `/v1/chat/completions` (OpenAI, stream SSE `data:` ou JSON), `/v1/messages` + `/v1/messages/count_tokens` (Anthropic), `/v1/load` `/v1/unload`, `/load` `/unload`, `/settings` (server.py:1937-2023) | `lanceur/runtime.py:88` (warmup 1 token, seed 42) ; passerelle `lanceur/remote.py:1020` (proxy `POST /v1/chat/completions` vers `127.0.0.1:8080`) ; `lanceur/gateway_responses.py:186` (proxy `POST /v1/responses` — **route absente de cette source 0.1.35**, présente dans le binaire déployé 0.1.56) ; `chat.py`, app web |
| `chat.py` | `python chat.py [--port 8080] [--think …]` — SSE vers `/v1/chat/completions` | opérateur en terminal |
| `setup.py` / `tools/strata_mcp.py` | installateur one-click (venv, téléchargement modèle, build) ; serveur MCP stdio (install/start/stop/status/benchmark) | `START-HERE.bat` / `setup.sh` ; assistants externes (docs/MCP_SERVER.md) |
| Binaires de diagnostic | `strata-gguf`, `strata-dequant`, `strata-plan`, `strata-device`, `strata-load`, `strata-concurrent`, `strata-overlap` (CMakeLists.txt:151-204) | recettes manuelles (`Check-Strata-*.cmd`, `Build-Strata-*.cmd` à la racine) |

Ports/interfaces : **8080** (config Kiara, `lanceur/base-strata.json`: host `127.0.0.1`, port 8080,
`api_key` vide en local) ; 8095 pour le moteur mock de test. Le moteur C++ n'a pas de port réseau :
il parle en lignes sur stdin/stdout avec le processus serveur.

## 4. Flux de données

Flux principal (question Kiara → réponse) :

```
client Kiara / agent
  → lanceur/remote.py (auth session, quotas, scheduler.py file d'attente, proxy 127.0.0.1:<port passerelle>)
      → AGENT_KIARA_INFERENCE_URL (agent_service.py:415) = http://127.0.0.1:<inference_port>
  → agent/app/services/ai_client.py  POST /v1/chat/completions (stream SSE)
      (inference_scheduler.py : lease par engine_key(url), priorités, attente bornée)
  → lanceur/remote.py:1020  proxy POST http://127.0.0.1:8080/v1/chat/completions  (Bearer api_key si présente)
      (ou /v1/responses → gateway_responses.py:186 → POST /v1/responses sur 8080, dialecte natif, store=false)
  → Strata-src/serve/server.py  (auth api-key, FIFO une séquence, template Jinja, tokenization)
  → sous-processus `strata --serve`  ligne "GEN <max_new> … <ids>"        (server.py:396)
      → src/program/generate.cpp : chargement pack/GGUF → poids denses VRAM (weights.cpp),
        arène experts ~34 Go épinglée en RAM (pinned.cu), cache experts VRAM (expert_cache.cpp)
        + tiers distants (remote_experts.cpp), KV int8 (kv_q8) dont --kv-resident en VRAM,
        prefill par chunks GEMM (prefill/), decode spéculatif (spec/), pool CPU experts (kernels/cpu/pool)
      ← lignes "T <id>" … "DONE …"      →  server.py détokenize → SSE "data: {choices:[{delta…}]}" → client
```

Flux de démarrage supervisé : `lanceur/app.py start()` → écrit `lanceur/sessions/<ts>/strata.json`
→ `lanceur/runtime.py supervise()` → lance `python -m serve.server --engine strata …` → scrute la
RAM (floor, `strata-data/cuda-debug.flag`) → attend `health()== {service:'strata', loaded:true}` →
warmup `POST /v1/chat/completions {max_tokens:1, seed:42}` → écrit `derniers-reglages-valides.json`.

Flux conversation : chaque requête renvoie la conversation complète ; le moteur réutilise le plus
long checkpoint KV correspondant (`--prompt-cache N`, `--prompt-cache-every N`) ou une
conversation parkée (`--conversation-cache-mib/slots`, `conversation_cache/snapshot/state.cpp`) ;
les checkpoints vivent **en mémoire uniquement** dans le processus moteur.

## 5. Dépendances

- **Auncune import Python directe** depuis `agent/` ou `lanceur/` vers `Strata-src` : l'intégration est
  purement HTTP loopback (port 8080) + lancement de processus. `lanceur/runtime.py`, `lanceur/app.py`,
  `lanceur/core.py` (`health`, `build_config`, `defaults_from_config`), `lanceur/remote.py`,
  `lanceur/gateway_responses.py` consomment l'API ; `agent/app/services/ai_client.py` +
  `inference_scheduler.py` consomment la passerelle via `AGENT_KIARA_INFERENCE_URL`.
- **`shared/kiara_shared`** côté lanceur : `gateway_responses.py:14` importe
  `kiara_shared.attachments.image_data` (validation des images, jamais d'URL/chemin fetché par Strata) ;
  `http_boundary.json_body` borne les corps (10 Mo).
- **Librairies externes majeures** : CUDA runtime + cuBLAS/cuBLASLt (backend NVIDIA), HIP + rocBLAS/
  hipBLASLt (backend AMD, `cmake/hip_backend.cmake`, shim `include/strata/hip_compat/`), NVML via ctypes,
  `third_party/ggml` (llama.cpp vendored, parité oracle optionnelle `STRATA_ORACLE_*`), Python :
  jinja2, numpy, psutil, pillow, requests, tqdm (requirements.txt, installés dans `Strata-src/.venv`).
- **Build** : CMake 4.x + Ninja ; options `STRATA_ENABLE_CUDA` / `STRATA_ENABLE_HIP` (exclusives,
  CMakeLists.txt:35-47), `STRATA_PORTABLE`, `STRATA_BUILD_TESTS` ; le Python constructeur est dans
  `toolchain/build-python` (hors runtime, cf. `ARCHITECTURE-ACTUELLE.md`).
- **Données externes** : modèle GGUF (`D:/Qwen3.8-Flash-Next-*.gguf`), pack préparé et profils sous
  `strata-data/` (`iq4-xs-local`, `mtp-local-rt`, `vision`), tokenizer sous
  `dependances/strata-0.1.43.1/tokenizer`, binaire déployé sous `D:/Kiara/moteurs/strata-0.1.56-cuda12`.

## 6. Stockage et données

Pas de base de données. Fichiers :

- **Configs** : `lanceur/base-strata.json` (profil Strata verrouillé : exe, args moteur, env CUDA,
  host/port/api_key, vision P2200), `lanceur/strata-*.json` (profils legacy P100), par session
  `lanceur/sessions/<ts>/strata.json` + `state.json` + `warmup.json` + logs.
- **Modèles/données** : GGUF shardés, pack (`strata-data/iq4-xs-local`), `expert-profile.bin`,
  `draft_vocab.bin` (MTP), PLE GGUF, `mmproj` vision, tokenizer — hors dépôt, sur D:.
- **Journaux** : `strata-engine-iq4-rtx4080.log` (moteur, stderr), `server.stdout/stderr.log` par
  session, `strata-*.txt` de preuves à la racine. `STRATA_REQUEST_LINES` peut recopier les requêtes
  dans le log (server.py:133 `echo_requests`).
- **État moteur** : KV cache, checkpoints de conversation et experts résidents vivent en RAM/VRAM du
  processus `strata` ; rien n'est persisté sur disque côté moteur (les conversations web sont gérées
  côté portail/lanceur, pas ici). Quotas : `--conversation-cache-mib 4096`, `--conversation-cache-slots 20`,
  `--max-context 524288` (YaRN ×2), `--kv-resident 20480` cellules en VRAM, reste en RAM (INT8).

## 7. Concurrence / transactions / idempotence

- Serveur HTTP `ThreadingHTTPServer` + **FIFO à une seule séquence** (`Service.fifo`, server.py:749) :
  une requête active bloque les suivantes (`ModelBusy` → 409, server.py:1968-1989) ; `STOP` interrompt
  une génération en cours côté moteur ; heartbeat SSE toutes les 10 s ; watchdog client (`_watch_client`).
- Moteur : watchdog interne (`STRATA_WATCHDOG_S`, défaut 60 s sans progrès → `std::abort()` pour que le
  serveur redémarre le processus, generate.cpp:4764, issue #29) ; redémarrage automatique du
  sous-processus mort (`restart()`, issue #27/#344) ; `--idle-unload` ; pool CPU à `--pool-workers 15`
  threads avec handoff via mémoire épinglée (doorbell, `SessionState`, session.hpp).
- Idempotence : la passerelle lanceur ne rejoue **pas** une requête après un début de réponse ; seul un
  refus temporaire explicite (503 + `Retry-After`, cas voix) est retenté (remote.py:1032-1040). Côté
  moteur, `RESUME/REUSED` rend la relecture de prompt déterministe (checkpoints KV).

## 8. Sécurité

- Auth HTTP : `--api-key` / `STRATA_API_KEY`, en-têtes `Authorization: Bearer` ou `x-api-key`,
  comparaison à temps constant (`hmac.compare_digest`, server.py:1814-1822) ; une clé vide explicite
  est refusée au démarrage (server.py:2508-2512, #213). **Sans clé, tout est ouvert** — acceptable
  uniquement en loopback : `Strata-src/AGENTS.md` « Never expose the server beyond 127.0.0.1 without
  --api-key » ; la config Kiara actuelle a `"api_key": ""` (`lanceur/base-strata.json:91`) avec
  `host 127.0.0.1`.
- CORS : `cors_origins`/`trusted_origins` en config, appliqués aux routes `/v1/` (server.py:1769-1790).
- Validation : corps JSON bornés, `Content-Length` lu explicitement, prompts trop longs rejetés 400
  (jamais tronqués, docstring server.py:16) ; `/web/*` et `/fonts/*` filtrés contre la traversée de
  répertoires (pas de `/` ou `\`, extension whiteliste, server.py:1826-1857).
- Images : `gateway_responses.py:69` valide via `kiara_shared.attachments.image_data` — Strata ne
  fetch jamais d'URL ni de fichier serveur ; la vision passe par `strata-vision.exe` (mmproj, carte
  dédiée P2200 dans la config).
- Processus : `serve/winjob.py` place moteur/vision/MCP dans un job object Windows tué à la fermeture
  du serveur. Secrets : l'`api_key` est en clair dans les JSON de config (vide en local).
- Le moteur C++ ne fait aucune I/O réseau ; surface d'attaque = le port HTTP uniquement.

## 9. Tests et recettes

- **CTest C++** (`STRATA_BUILD_TESTS`, CMakeLists.txt:57) : ~56 cibles `*_test.cpp` / `*_parity.cpp`
  — parité **bitwise** des noyaux vs selftest (`--selftest`) et vs llama.cpp oracle optionnel
  (`STRATA_ORACLE_SOURCE_DIR/BUILD_DIR`, CMakeLists.txt:311-328) ; `SKIP_RETURN_CODE 77` = skip sans GPU ;
  `tests/core/` (gguf_split, expert_layout, expert_cache_per_layer, file_expert_source,
  native_dense_ple_key), `tests/cuda/` (prefill_p100, prefill_mmq_kquant), `tests/hip/` (8 tests),
  `tests/platform/`, fixtures `tests/data/native_experts/`, génération fixtures iq via
  `tools/iq_fixture.py` (numpy + gguf-py vendored).
- **Python** : `serve/test_server.py`, `test_lifecycle.py`, `test_mcp.py`, `test_structured.py`,
  `test_monitor.py`, `test_detok.py`, `test_winjob.py`, `test_chat_conversations.cjs` (moteur **mock**,
  sans GPU) ; `tools/test_setup_*.py` (setup sans GPU ni téléchargement) ; outils
  `tools/conversation_cache_{parity,soak,isolation,growth,disabled,http_smoke}.py` + tests associés.
- **Recettes Kiara** : démarrage supervisé + warmup 1 token seed 42 (`lanceur/runtime.py:80-95`) ;
  health `service=strata, loaded` (`lanceur/core.py:252`) ; preuves à la racine (`strata-parity-p100.txt`,
  `strata-q4-p100-hybride.json`, `test-request.json`/`test-response.json`) ; `bench/results/` conserve
  les campagnes datées.

## 10. Forces constatées

- Architecture en couches lisible et explicite (artifact → core → kernels → engine → prefill →
  program), chaque couche documentée en tête de fichier avec les **mesures** qui justifient le choix
  (ex. `graph.hpp`, `expert_cache.hpp`, `pinned.hpp`).
- Contrat binaire simple et robuste entre Python et C++ (lignes `GEN/T/DONE/READY` sur
  stdin/stdout), avec watchdog, STOP, restart automatique et job object Windows.
- Discipline de parité systématique : ~56 tests bitwise, oracle llama.cpp optionnel, fixtures
  synthétiques générés — la confiance dans les noyaux quantifiés est justifiée.
- Protection RAM au lancement (superviseur lanceur + floor), refus des contextes trop grands,
  VRAM reserve configurable, multi-GPU (layer split, `remote_experts`).
- Sécurité loopback soignée : clé à temps constant, refus clé vide, anti path-traversal, images
  validées côté lanceur, aucune persistance des conversations côté moteur.

## 11. Faiblesses / risques / dettes techniques

- **Divergence source/binaire** : la source auditée est 0.1.35 (`CMakeLists.txt:11`) mais le binaire
  déployé est `strata-0.1.56-cuda12` avec `cwd` = `dependances/strata-0.1.43.1/source`
  (`lanceur/base-strata.json:2-3`). La route `POST /v1/responses`, consommée par
  `lanceur/gateway_responses.py:186`, **n'existe pas** dans `Strata-src/serve/server.py` (grep négatif
  sur `serve/`) : elle vient du binaire plus récent. Cet audit couvre donc mal la surface réelle du
  moteur déployé (risque : revue de code sur une version fantôme).
- **Auth désactivée par défaut** : `api_key: ""` (`lanceur/base-strata.json:91`) → `server.py:1815-1816`
  renvoie `True` sans vérification ; toute exposition `0.0.0.0` sans clé serait ouverte.
- **Watchdog = `std::abort()`** (`generate.cpp:4764`) : le processus moteur est tué brutalement (perte
  de l'état de session) puis redémarré à vide ; acceptable mais coûteux (rechargement ~minutes).
- **`generate.cpp` = 6603 lignes**, `main()` avec chaîne de 120+ `else if` (contournement MSVC C1061
  commenté dans le code) : maintenabilité faible, revue difficile.
- **Mono-séquence FIFO** : une requête longue bloque toutes les autres (409) ; la latence est gérée
  côté lanceur (scheduler) mais le serveur lui-même ne parallélise pas.
- **`bench/micro/` absent de ce checkout** (`CMakeLists.txt:52` le documente comme exclu de la source
  publiée ; seules les `bench/results/` sont là) : parité oracle non rejouable depuis ce dépôt seul.
- **`.venv/` embarqué dans `Strata-src/`** : environnement Python complet versionné dans l'arborescence
  source (lourd, non audité ici).
- **Logs de requêtes** : `STRATA_REQUEST_LINES` recopie les requêtes (prompts) dans le log moteur
  (server.py:133) — à maîtriser sur un poste partagé.
- **`expert_cache.hpp` (docstring)** : dans cette version le cache VRAM des experts est alloué mais
  **non consommé** par le graphe (« the engine is slower by the fill cost »), `--expert-cache` défaut 0 ;
  la config Kiara passe `--expert-cache auto` (binaire récent).
- KV/snapshots de conversation en mémoire seulement : crash = perte de la conversation en cours ;
  borné mais non persistant.

## 12. Pistes d'amélioration (priorisées)

- **P0** — Aligner la source auditée sur le binaire déployé : taguer/publier la source 0.1.56 (ou le
  delta 0.1.35→0.1.56) incluant la route `/v1/responses`, afin que `lanceur/gateway_responses.py:186`
  soit couvert par la revue et les tests (`serve/test_server.py` mock) de cette source.
- **P0** — Durcir le démarrage : refuser `--host 0.0.0.0` sans `api_key` non vide (comme le demande
  déjà `Strata-src/AGENTS.md`), et masquer la valeur de la clé dans `/health` (déjà `bool`, OK) et les
  logs de config.
- **P1** — Découper `src/program/generate.cpp` par domaine (parse args, chargement, serve loop,
  watchdog) pour rendre la revue praticable ; extraire le parseur d'options dans un fichier dédié.
- **P1** — Remplacer le `std::abort()` du watchdog par un arrêt gracieux (`QUIT` + exit code dédié)
  avec conservation d'un checkpoint de conversation, pour éviter le rechargement complet.
- **P1** — Retirer `.venv/` de l'arborescence versionnée (`.gitignore` + build reproductible via
  `requirements.txt`) ; documenter `bench/micro/` manquant ou le restaurer pour rejouer la parité oracle.
- **P2** — Exposer les compteurs du watchdog/stall (`stall_report`) dans `/metrics` pour le Monitor ;
  P2 : documenter dans `docs/` la sémantique exacte de `RESUME/REUSED` côté passerelle (rejeu idempotent).
