# Kiara · Audit complet des dépendances, brique par brique

**30 novembre 2026 · Dépôt `D:\Serveur IA` (HEAD `29c4956`) · Rapport d'audit en lecture seule**

Cet audit inventorie **toutes les dépendances de toutes les briques** du dépôt — externes (paquets, crates, modules, binaires, modèles) et internes (brique → brique) — avec pour chacune le manifeste, le verrou, la présence d'empreintes, puis un schéma global de l'ensemble et des pistes d'amélioration classées par priorité.

**Chiffres clés.** 10 briques auditées · 7 gestionnaires de dépendances différents (pip/uv, pnpm, npm, cargo, Go modules, Gradle, CMake/git-commit) · **≈ 1 900 paquets et crates verrouillés au total**, dont **≈ 13 800 empreintes SHA-256** réparties dans les locks hashés · **7 profils runtime verrouillés** dans `dependances/verrous/` (357 pins, 7 821 hashes) · 6 moteurs tiers épinglés par commit dans `dependances/moteurs.json`.

**Constat d'ensemble.** La politique est globalement bonne là où elle s'applique (locks `uv` à hashes côté serveur, `Cargo.lock` `--locked`, `requirements.lock` Linux modèle, verrous runtime hashés avec manifeste) mais **inégale** : cinq fichiers de dépendances restent sans aucune empreinte, le paquet partagé `kiara-shared` est installé en éditable sans verrou, la brique Android n'a aucun verrouillage Gradle, et plusieurs binaires natifs lourds sont commités sans vérification d'intégrité à la commit.

---

## 1. Méthodologie et périmètre

- Lecture seule de tout le dépôt ; aucun fichier modifié. Six auditeurs parallèles ont parcouru chaque brique ; les chiffres clés ont été re-vérifiés en direct (comptage des pins, hashes, crates, entrées de locks).
- « Brique » = un répertoire racine produisant un livrable ou un service : `agent/`, `lanceur/`, `shared/`, `client-tauri/`, `client-qwen/`, `client-linux/`, `client-android/`, `client-voice/`, `Strata-src/`, `toolchain/` + `dependances/`.
- Pour chaque brique : manifestes trouvés, dépendances directes (épinglage exact vs plage vs flottant), verrou et empreintes, dépendances internes vers d'autres briques, dépendances natives, outils de build, risques.

## 2. Carte des briques et de leurs gestionnaires de dépendances

| Brique | Rôle / version | Gestionnaires de paquets | Verrou présent | Empreintes |
|---|---|---|---|---|
| `agent/` | Service Projets, API `127.0.0.1:8001`, portail web | pip/uv (4 locks), pnpm 11.18.0 | ✅ `requirements*.txt` (uv), `pnpm-lock.yaml` v9 | ✅ 2 637 hashes + lock pnpm (372 paquets) |
| `lanceur/` | Console Kiara 3.5.60, superviseur de processus | pip (4 fichiers) | ⚠️ aucun lock local ; couvert par `dependances/verrous/strata` | ✅ indirecte (1 187 hashes) |
| `shared/` | `kiara-shared` 0.1.0, contrats communs | setuptools (pyproject) | ❌ aucun | ❌ dep en plage `cryptography>=50,<51` |
| `client-tauri/` | Client Windows Kiara **4.0.32** (Tauri 2) | cargo | ✅ `Cargo.lock` (436 crates), build `--locked` | ✅ checksums crates.io |
| `client-qwen/` | Client classique **3.5.63** + relais `kiara-relay` | pip (build), npm, Go modules, PyInstaller | ⚠️ lock Python **externe** (`verrous/construction-windows`, 24 pins/454 hashes) + repli **sans hash** ; `go.sum` ; `package-lock.json` | ✅ partiels |
| `client-linux/` | Paquet Linux **3.5.62** | pip | ✅ `requirements.lock` (23 pins / 470 hashes), install `--require-hashes --only-binary` | ✅ — **modèle à suivre** |
| `client-android/` | APK **1.0.26** (code 27 ; sources 1.0.27/28) | Gradle (AGP 8.13.2) + 2 file-deps | ❌ pas de `gradle.lockfile`, pas de wrapper, pas de `dependencyVerification` | ❌ |
| `client-voice/` | Pack vocal Max (ASR Whisper Turbo Vulkan, TTS Phonon/qwentts) | pip (4 fichiers), CMake | ⚠️ ASR/TTS hashés (146 pins / 2 917 hashes) ; conversation/realtime **sans hash** ; torch en URL+sha256 | ✅ partiels |
| `Strata-src/` | Moteur d'inférence C++/CUDA, fork Strata 0.1.35 + patch | pip + CMake FetchContent (ggml par commit) | ⚠️ `requirements.txt` sans hash ; lock externe `verrous/strata` (48 pins/1 187 hashes) ; ggml épinglé par commit `3cf03257…` | ⚠️ partiels |
| `toolchain/` + `dependances/` | 6 venvs Python, moteurs tiers, verrous runtime | uv, pip `--require-hashes`, git (commits + patches) | ✅ 7 verrous hashés (357 pins / 7 821 hashes) + `manifest.json` ; `moteurs.json` (6 commits) ; uv.lock Hermes (327 paquets) | ✅ |

## 3. Schéma global de l'ensemble

### 3.1 Vue en couches (qui fournit quoi à qui)

```mermaid
flowchart TB
  subgraph MOT["Moteurs et runtimes natifs"]
    STRATA["Strata-src — fork Strata 0.1.35 + patch local (C++/CUDA)"]
    DEP["dependances — moteurs officiels 0.1.43.1 / 0.1.45.3 (binaires + sha256), 6 dépôts tiers épinglés, 7 verrous hashés"]
    NAT["client-voice C++ — whisper.cpp 1.9.5, qwentts.cpp, ggml Vulkan"]
  end
  subgraph OUT["Outils de construction (toolchain/)"]
    TOOL["6 venvs Python verrouillés · Rust 1.99 · Tauri CLI 2.12.2 · Go 1.27.4 · Gradle 8.13 + AGP 8.13.2 · NDK 27.3 · CUDA 12.4/12.6 · Vulkan SDK 1.4.363"]
  end
  subgraph SVC["Services locaux (poste Fred)"]
    LANC["lanceur — console 3.5.60, supervise les processus"]
    AGENT["agent — service Projets, API 8001 + portail"]
    EG2["EG2 — embeddings sur P2200 (torch 2.14.1+cu126)"]
    PHO["Phonon — TTS CPU (ptts 0.4.1, voix Tiphaine)"]
    HER["Hermes privé — commit 79651b71 + patch + lock 141 paquets"]
  end
  subgraph CLI["Clients livrés"]
    TAURI["client-tauri — Kiara 4.0.32 Windows (NSIS + manifeste Ed25519)"]
    QWEN["client-qwen — client 3.5.63 + relais (PyInstaller + WireGuard Go)"]
    LIN["client-linux — 3.5.62 (tar.gz + build-manifest sha256)"]
    ANDR["client-android — APK 1.0.26 (Java + JNI + Go .so)"]
    VOICE["client-voice — pack vocal Max embarqué"]
  end
  SHARED["shared — kiara-shared 0.1.0 (18 modules, dep cryptography)"]
  WEB["agent/web — React 19 · Vite 7 · pnpm (372 paquets verrouillés)"]

  LANC --> AGENT
  LANC --> STRATA
  LANC --> EG2
  LANC --> PHO
  LANC --> HER
  AGENT --> WEB
  TOOL --> CLI
  TOOL --> SVC
  DEP --> STRATA
  NAT --> VOICE
  SHARED -. import .-> LANC
  SHARED -. import .-> AGENT
  SHARED -. embarqué .-> QWEN
  SHARED -. embarqué .-> LIN
```

### 3.2 Graphe des dépendances internes brique → brique (constaté dans le code)

```mermaid
flowchart LR
  LANC["lanceur"]
  AGENT["agent"]
  WEB["agent/web"]
  SHARED["shared/kiara-shared"]
  TAURI["client-tauri"]
  QWEN["client-qwen"]
  LIN["client-linux"]
  ANDR["client-android"]
  VOICE["client-voice"]
  STRATA["Strata-src"]
  TOOL["toolchain"]
  DEP["dependances"]
  MAINT["maintenance"]

  LANC -->|"supervise (uvicorn app.main, PYTHONPATH+shared)"| AGENT
  LANC -->|"venv Strata-src/.venv, lance strata.exe"| STRATA
  LANC -->|"6 venvs: eg2, phonon, conversation, build, hermes"| TOOL
  LANC -->|"verrous hashés, binaires moteurs"| DEP
  LANC -->|"40 fichiers importent"| SHARED
  LANC -->|"teste dist/ client compilé"| QWEN
  AGENT -->|"6 fichiers importent"| SHARED
  AGENT -->|"install_thunderbird.py: sys.path client-qwen"| QWEN
  WEB -->|"citationLinks.ts importe ../../../../client-qwen/project-reply.js ; gantt: noms de client-qwen/gantt_routes.py"| QWEN
  TAURI -->|"sidecar kiara-relay.exe produit par Build-Client.ps1 ; icône fred.ico"| QWEN
  TAURI -->|"Rust 1.99, Tauri CLI 2.12.2, cache tauri-work"| TOOL
  TAURI -->|"Build-AgentCapture.ps1: agent/scripts/native_audio_capture.py + requirements-audio"| AGENT
  TAURI -->|"version 4.0.32 depuis lanceur/releases.py"| LANC
  QWEN -->|"12 fichiers importent ; Build-Client.ps1 --collect-all kiara_shared"| SHARED
  QWEN -->|"Build-Client.ps1 exécute Build-Voice/Prepare-Windows/Build-Conversation ; voice/ 145 Mo hashé"| VOICE
  QWEN -->|"kiara-relay.spec embarque agent/backend (gantt) + extensions + build web vite"| AGENT
  QWEN -->|"embarque client-tauri/src/recovery_init.js"| TAURI
  QWEN -->|"build-python, node, conversation-client-python, wireguard-tools (Go 1.27.4)"| TOOL
  QWEN -->|"prepare_build_environment, build_manifest, ux-ui"| MAINT
  QWEN -->|"releases.py (canal)"| LANC
  LIN -->|"binaire compilé depuis client-tauri + recovery_init.js"| TAURI
  LIN -->|"modules UI copiés, wireguard-bridge Go compilé, wakeword, wg_bridge.py"| QWEN
  LIN -->|"modules vocaux copiés"| VOICE
  LIN -->|"kiara_shared copié"| SHARED
  LIN -->|"Go épinglé go1.27.4"| TOOL
  ANDR -->|"Prepare-Assets copie l'UI client-qwen (sha256), wireguard-bridge copié, toolchain json, licences"| QWEN
  ANDR -->|"CMake JNI fred_voice_jni.cpp, model.json, licences"| VOICE
  ANDR -->|"prepare_wakeword"| MAINT
  VOICE -->|"sys.path client-qwen + lanceur: advanced_voice, max_installation, signing ; sortie vers client-qwen/voice"| QWEN
  VOICE -->|"whisper.cpp-1.9.5, qwentts-max-src, cmake/ninja/msvc/vulkan"| TOOL
  STRATA -->|"moteurs.json: remote+branche+patch_base+Strata-src.patch (32 fichiers)"| DEP
  STRATA -->|".venv: kiara_shared installé editable depuis shared/"| SHARED
  TOOL -->|"android-wireguard-build: copie des sources Go de client-qwen (doublon)"| QWEN
  MAINT -->|"prepare_build_environment installe shared; verrous_runtime mappe les venvs"| SHARED
  MAINT -->|"scripts de build lisent lanceur/ et client-qwen/"| LANC
```

**Points de couplage les plus forts** : `shared/kiara-shared` (≈ 82 fichiers dans 5 briques en dépendent) ; `client-qwen` (source de l'UI, du relais, du bridge WireGuard, du vocal embarqué — presque tout passe par elle) ; `toolchain/` (hors git, référencé par chemins absolus) ; `agent/web` importe directement un fichier JS de `client-qwen`.

### 3.3 Chaîne de livraison Windows (build → publication)

```mermaid
flowchart LR
  A["toolchain/build-python<br/>(verrou construction-windows, 24 pins hashés)"] --> B["client-qwen/Build-Client.ps1<br/>PyInstaller 6.22.3 --paths shared --collect-all kiara_shared"]
  B --> C["client-qwen/dist<br/>Accès serveur Fred.exe + kiara-relay.exe"]
  C --> D["client-tauri/Build-Installer.ps1<br/>Tauri CLI 2.12.2, cargo --locked, NSIS"]
  D --> E["Kiara_4.0.32_x64-setup.exe<br/>manifeste Ed25519, sans Authenticode"]
  E --> F["lanceur/releases.py<br/>canal signé → clients 4.x"]
  F --> G["client-tauri reçoit KIARA_RELAY_UPDATE &lt;sha256&gt;<br/>puis met à jour via le relais"]
```

---

## 4. Audit détaillé, brique par brique

### 4.1 `agent/` — serveur Projets + portail web

- **Manifestes** : `requirements.in` (16 deps, toutes en **plages** `>=`), `requirements.txt` (lock uv, **36 pins == + 894 hashes**, header `uv pip compile --generate-hashes`), `requirements-dev.in` → `requirements-dev.txt` (**69 pins / 1 311 hashes**, inclut les 36 runtime), `requirements-audio.in` (5 deps **épinglées exact**) → `requirements-audio.txt` (**28 pins / 409 hashes**, venv `.venv-speech` : faster-whisper 1.2.1, sherpa-onnx 1.12.35, av 16.1.0, onnxruntime 1.31.0, PyAudioWPatch Windows-only), `requirements-pdf.txt` (pypdfium2 5.14.0, 23 hashes, édition manuelle), `requirements-benchmark.txt` (psutil 7.2.2, **0 hash**, et le script visé `scripts/embedding_resource_probe.py` **n'existe plus**), `web/package.json` (12 deps en caret), `web/pnpm-lock.yaml` v9 (**372 paquets** + 184 snapshots, `pnpm@11.18.0` via `packageManager`, node `>=22.16 <27`, override `source-map-js >=1.2.2 <2` correctif documenté), `web/pnpm-workspace.yaml`, 2 extensions navigateur Manifest V2 sans gestionnaire de paquets.
- **Verrouillage** : ✅ exemplaire côté serveur (uv + hashes + `pip install --require-hashes`) ; ✅ pnpm `--frozen-lockfile`. Install reproductible documentée dans `README_BACKEND.md`.
- **Internes** : importe `kiara_shared` (6 fichiers, via `sys.path ../shared`, **non installé par pip**) ; `scripts/install_thunderbird.py` ajoute aussi `client-qwen` au `sys.path` ; `web/src/lib/citationLinks.ts` **importe directement** `client-qwen/project-reply.js` ; `web/src/lib/gantt/*` réutilise les noms de `client-qwen/gantt_routes.py` et `gantt_local.py` ; cœur historique `backend/app` absorbé dans `app/` ; services externes : relais LLM `127.0.0.1:17841`, XPilot 8000, OCR Windows via powershell, binaire whisper.cpp externe (tracé par SHA-256 dans les scripts de qualification seulement).
- **Natif** : pydantic-core (Rust), httptools, websockets, pillow, numpy, av/FFmpeg, onnxruntime, ctranslate2, pypdfium2 (PDFium embarqué). Pas de torch (LiteRT retiré).
- **Risques** : (1) `requirements-benchmark.txt` orphelin et sans hash ; (2) `kiara_shared` non verrouillé côté serveur ; (3) 6 paquets communs entre `requirements.txt` et `requirements-audio.txt` recompilés séparément (risque de divergence) + `pip` embarqué dans le venv audio ; (4) noms trompeurs `httpx2`/`httpcore2`/`sherpa-onnx-core` dans le lock audio ; (5) extensions MV2 avec URLs `http://127.0.0.1:*` en dur.

### 4.2 `lanceur/` — console et superviseur

- **Manifestes** : `requirements.txt` (6 pins == : psutil 7.2.2, cryptography 50.0.2, pypdf 6.21.4, python-docx 1.2.0, certifi 2026.10.19, Pillow 13.0.0), `requirements-eg2.txt` (9 pins == : **torch 2.14.1**, torchvision 0.29.1, torchcodec 0.17.0, transformers 5.19.0, sentence-transformers 6.1.0, soundfile, pillow **12.3.0** ⚠ vs 13.0.0 ailleurs), `requirements-phonon.txt` (ptts 0.4.1, numpy 2.5.4, huggingface-hub **1.18.0** ⚠), `requirements-voice.txt` (alias `-r requirements-phonon.txt`), `eg2-runtime.json` (pointe le venv `toolchain/eg2-gpu-benchmark-python-20261104` — nom trompeur, utilisé en production).
- **Verrouillage** : ❌ **aucun lock local, aucun hash** ; le lanceur tourne avec `Strata-src/.venv/Scripts/python.exe` (`core.py:19`) et est couvert indirectement par `dependances/verrous/strata.requirements.txt` (48 pins / 1 187 hashes, sha256 du lock dans `manifest.json`). Les sous-runtimes ont leurs propres verrous : eg2 (51/992), eg2-gpu (49/944, roues torch `+cu126` en URL hashée), voix-serveur (27/230), conversation-windows (17/243), hermes-fred (141/2 771).
- **Internes** : pilote `agent/` en subprocess (uvicorn, `PYTHONPATH = agent + shared`), Strata (`runtime.py` → `serve.server`), EG2, Phonon, Hermes (pointeur `toolchain/hermes-security-runtime/runtime.json` : commit `79651b71…` + patch + lock sha256 — bonne pratique), importe `kiara_shared` dans **40 fichiers**, invoque `nvidia-smi`, `git`, `powershell.exe`, `strata.exe` **sans vérification de version/hash**.
- **Risques** : reproductibilité du lanceur dépend entièrement d'un venv partagé non verrouillé localement ; deux générations de pins coexistent (Pillow 12.3.0/13.0.0, hf-hub 1.18.0/1.33.0) ; `requirements-voice.txt` alias à synchroniser à la main ; nom « benchmark » pour un runtime de production.

### 4.3 `shared/` — paquet `kiara-shared` 0.1.0

- **Manifeste** : `pyproject.toml` (setuptools ≥ 84.2.1) ; **seule dépendance `cryptography>=50,<51` — en plage**, seule entorse à la politique `==` du dépôt.
- **Verrouillage** : ❌ aucun lock ; installé en **editable `--no-deps --no-build-isolation`** dans `Strata-src/.venv`, `toolchain/build-python`, `toolchain/eg2-python` (empreintes `direct_url.json` figées sur **`F:
Serveur IA
estored`** ⚠ chemin absolu d'une ancienne machine) ; exclu des `local_exclusions` des verrous (non vérifiable par `--require-hashes`).
- **Internes** : point unique de défaillance — importé par `lanceur` (40 fichiers), `agent` (6), `client-qwen` (12), `client-linux`, `maintenance` (22) ; embarqué dans les EXE PyInstaller via `--collect-all kiara_shared` ; **non utilisé** par client-tauri/android/voice.
- **Risques** : toute modification de `shared/` prend effet immédiatement partout sans réinstallation ni hash ; une release 50.x non revue de cryptography peut arriver sans changement de manifest ; `kiara_shared.egg-info/` et `__pycache__` commités.

### 4.4 `client-tauri/` — client Windows Kiara 4.0.32

- **Manifeste** : `Cargo.toml` — 7 dépendances directes **toutes en plages caret** (`tauri "2"` → 2.12.5, `tauri-plugin-dialog "2"` → 2.7.2, `serde "1"` → 1.0.229, `serde_json`, `tauri-build`, `sha2 "0.10"` Windows, `gtk "0.18.2"` Linux) ; aucune dep git/URL/path.
- **Verrouillage** : ✅ `Cargo.lock` **436 crates**, 435 checksums, 0 source git, builds en `--locked`. Le lock est le **seul** verrou réel.
- **Natif** : wry 0.57.2/tao 0.37.2 → WebView2 (Windows) ; webkit2gtk-sys 2.0.2 + gtk-sys (Linux) via pkg-config ; binaires embarqués au packaging commités dans `installer-input/` (**~171 Mo d'EXE**, `kiara-relay-*.exe` 116 Mo + `kiara-agent-capture-*.exe` 55 Mo) bien que `.gitignore` ignore ce dossier ⚠.
- **Outils** : Rust 1.99.0 + Tauri CLI **2.12.2** (version strictement vérifiée par `Build-Installer.ps1`) ⚠ vs crate tauri 2.12.5 ; MSVC 14.44 + Windows Kits ; NSIS.
- **Internes** : sidecar `kiara-relay.exe` produit par `client-qwen/Build-Client.ps1` (`src/main.rs:77` le spawne) ; icône `client-qwen/fred.ico` ; `Build-AgentCapture.ps1` embarque `agent/scripts/native_audio_capture.py` (PyInstaller, `requirements-audio.txt`) ; version 4.0.32 depuis `lanceur/releases.py` ; reçoit `KIARA_RELAY_UPDATE <sha256> <setup.exe>`.
- **Risques** : double identité de config (`tauri.conf.json` = prototype 0.1.0 `fr.kiara.integration.prototype` vs `installer-input/installer.json` = 4.0.32 `fr.kiara.desktop` régénéré à chaque build) ; capability `remote.urls = ["http://127.0.0.1:*/*"]` très large ; binaires commités non audités ; `gtk 0.18.2` branche vieillissante.

### 4.5 `client-qwen/` — client classique 3.5.63 + relais

- **Manifestes** : `requirements-build.txt` (11 pins == : PyInstaller **6.22.3**, pywebview 6.2.1, pythonnet 3.2.0, clr_loader, cryptography 50.0.2, psutil, PyYAML, certifi, Pillow 13.0.0, ptts 0.4.1, numpy 2.5.4) **sans hashes** ; `package.json` = harnais de tests seulement (`kiara-shared-ui-tests` **3.5.62** ⚠ en retard, playwright 1.62.1 exact, `package-lock.json` v3 à 3 paquets) ; `wireguard-bridge/go.mod` (wireguard pseudo-version commit `ecfc5a8d…` + 7 indirects dont **wintun commit de 2023**, gvisor pseudo-version) + `go.sum` (8 modules) ; `wireguard-toolchain.json` (Go **1.27.4** sha256 — ⚠ `go.mod` dit `go 1.27.1` et la doc aussi) ; `vendor/markdown-it.min.js` 15.0.2 hashé ; 3 specs PyInstaller avec **chemins absolus `D:/Serveur IA/...` en dur** ⚠.
- **Verrouillage** : lock Python **externe** `dependances/verrous/construction-windows.requirements.txt` (24 pins / 454 hashes, `uv pip install --require-hashes`) **mais** `maintenance/prepare_build_environment.py:19-20` a un **chemin de repli sans aucun hash** ⚠ ; `go mod verify` avant build ✅ ; `pytest` utilisé par 4 tests mais **non déclaré** ⚠.
- **Natif** : `wireguard-bridge.exe` commité (+ `.exe~`) ⚠, voice/ **145 Mo de DLL** hashées post-build dans `native-manifest.json`, DPAPI via ctypes.
- **Internes** : `kiara_shared` (12 fichiers, `PYTHONPATH=shared`, `--collect-all`) ; build lance `client-voice` (DLLs vers `client-qwen/voice`) ; `kiara-relay.spec` embarque `agent/backend` (gantt), `agent/extensions/thunderbird-agent`, build vite de `agent/web` via `toolchain/node`, et `client-tauri/src/recovery_init.js` — **la brique ne build pas seule en mode relais** ; scripts de maintenance ; tests `.cjs` lisent aussi `client-android` (couplage de test circulaire).
- **Risques** : EXE commités (`dist/` 3.5.63 **et 3.5.64** ⚠ vs `product-version.txt` 3.5.63 vs `LISEZ-MOI.txt` 3.5.62) non reproductibles vérifiés ; repli d'install sans hash ; chemins absolus ; `KIARA_BUILD_GANTT_LOCAL` requis.

### 4.6 `client-linux/` — paquet Linux 3.5.62

- **Manifestes** : `requirements.txt` (9 pins == : keyring 25.7.0, cryptography 50.0.2, PyYAML, psutil, dbus-next 0.2.3, sherpa-onnx 1.13.8, onnxruntime 1.24.4, numpy 2.2.6, scipy 1.15.3) ; `requirements.lock` (**23 pins / 470 hashes**, install `pip --require-hashes --only-binary=:all:`).
- **Verrouillage** : ✅ **le meilleur exemple du dépôt** : cohérence txt↔lock vérifiée automatiquement (`maintenance/package_linux_client.py:37-50`), sha256 du lock vérifié par l'installateur, `build-manifest.json` (sha256 fichier par fichier) — mais **non signé** (reconnu dans le README).
- **Internes** : embarque le binaire Tauri compilé depuis `client-tauri` (marqueur `KIARA_TAURI_VERSION=` injecté par `build.rs`), copie `client-tauri/src/recovery_init.js`, ~80 fichiers de `client-qwen` + `client-voice` + `shared` figés par `linux_launch.py:24-39`, compile le bridge Go de `client-qwen/wireguard-bridge` (Go 1.27.4 épinglé, `GOPROXY=off`, `go mod verify`).
- **Risques** : `dist/` contient encore 3.5.55/3.5.61/3.5.62 ⚠ vs 4.0.32 ailleurs ; ~680 Mo de modèles Parakeet téléchargés au runtime (empreintes client, hors lock) ; couplage fort : toute évolution des briques sources impose une reconstruction.

### 4.7 `client-android/` — APK 1.0.26

- **Manifestes** : `build.gradle` racine (plugin `com.android.application` **8.13.2** exact), `app/build.gradle` (compileSdk/targetSdk 36, minSdk 26, Java 17, **2 seules dépendances, toutes deux des `files(...)` vers `../toolchain/` hors git** : AAR `sherpa-onnx-1.13.8.aar` et `kotlin-stdlib-2.0.21.jar` extrait de la distribution Gradle ⚠), `mobile-ui/platform-adapters.json` (contrat d'adaptation fail-closed de l'UI).
- **Verrouillage** : ❌ **aucun** — pas de wrapper Gradle (Gradle 8.13 invoqué par chemin fixe `toolchain/gradle-8.13`), pas de `gradle.lockfile`, pas de `dependencyVerification` ; AGP et ses transitifs résolus en ligne depuis `google()` à chaque build sans checksum ; empreintes des file-deps documentées seulement au téléchargement initial.
- **Natif** : jniLibs arm64 (2 `.so`) / x86_64 (20 `.so` dont 16 variantes `ggml-cpu-*`) ; WireGuard Go compilé en `.so` exécuté comme processus ; JNI `fredvoice` depuis `client-voice/fred_voice_jni.cpp` (whisper.cpp 1.9.5, NDK 27.3.13750724, CMake 3.31.8, pages 16 Ko).
- **Internes** : `Prepare-Assets.py` génère `android-chat.html` depuis `client-qwen` (sha256 par source, `--check` bloque si périmé) ; copie `client-qwen/wireguard-bridge` ; importe `wg_bridge.validate_profile` (entraîne `kiara_shared`) ; licences copiées de `client-qwen` et `client-voice`.
- **Risques** : build **non reproductible depuis le repo seul** (dépend de `toolchain/` exclu du git, sans empreinte dans `build.gradle`) ; kotlin-stdlib jar brut probablement requis par l'AAR, déclaré de façon fragile ; asymétrie ABI x86_64 (16 variantes CPU) alourdissant l'APK ; sources 1.0.27/code 28 vs APK publié 1.0.26/code 27 ⚠ ; `local.properties` chemin absolu machine.

### 4.8 `client-voice/` — pack vocal (ASR + TTS + natif)

- **Manifestes** : `requirements-max-asr.txt` (**59 pins / 1 294 hashes** : transformers 5.20.2, huggingface_hub 2.3.0, tokenizers 0.23.3, numpy 2.3.5, `httpx2/httpcore2` ⚠ noms non standard…), `requirements-max-tts.txt` (**87 pins / 1 623 hashes** : qwen-tts 0.1.1, transformers **4.57.3** ⚠, gradio 6.17.3, fastapi 0.162.0, numba, pandas 3.1.0, onnxruntime 1.31.0…), `requirements-conversation.txt` (5 pins == **sans hashes** : sherpa-onnx 1.13.8, onnxruntime 1.24.4, numpy 2.2.6, scipy, pyinstaller 6.16.0), `requirements-max-realtime.txt` (3 pins sans hashes) ; `max-torch-wheels.json` (torch/torchaudio **2.10.0+cpu / +cu128** en URL directe `download-r2.pytorch.org` + sha256) ; `CMakeLists.txt` + `max-asr/CMakeLists.txt` (whisper.cpp 1.9.5 fetché, GGML_VULKAN ON) ; manifestes de modèles (`model.json`, `max-models.json`, `conversation-models.json`, `wakeword-models.json`) avec URL HF + révision + sha256 ✅.
- **Verrouillage** : partiel — seuls ASR/TTS sont hashés ; torch hors pip mais hashé ; modèles hashés ✅ ; licences copiées (`licenses/`, Phonon **CC-BY-NC-4.0** ⚠ non-commercial).
- **Internes** : `prepare_max_pack.py`/`package_max.py` insèrent `client-qwen` et `lanceur` dans `sys.path` (imports `advanced_voice`, `max_installation`, `signing`) — **brique non autonome** ; build natif depuis `toolchain/whisper.cpp-1.9.5` et `toolchain/qwentts-max-src` (sous-module ggml sur **fork personnel `ServeurpersoCom/ggml` master** ⚠, commit `cc5df49a`) ; patchs locaux `whisper-vulkan-windows-spaces.patch` / `qwentts-windows-spaces.patch` à réappliquer ; garde-fou d'isolation interdisant d'installer le pack Max dans le venv Strata ✅.
- **Risques** : dérive de versions entre les 4 environnements (numpy 2.2.6/2.3.5/2.4.6/2.5.4, transformers 5.20.2 vs 4.57.3, onnxruntime 1.24.4 vs 1.31.0 — volontairement séparés, **à ne jamais fusionner**) ; conversation/realtime sans hashes ; vérification d'intégrité de whisper.cpp limitée à 3 fichiers patchés.

### 4.9 `Strata-src/` — moteur d'inférence (fork Strata)

- **Identité** : fork de `github.com/Niko1221/Strata` branche `community/p100-resident-hybrid-q4`, head `5c284bf…`, patch local `dependances/Strata-src.patch` (32 fichiers, base `d9ab843…` ≠ head ⚠) ; version interne 0.1.35 ; moteur de production effectif : **Strata 0.1.45.3** binaire officiel + serveur Python 0.1.43.1 patché (combinaison hybride documentée dans `dependances/README.md`).
- **Manifestes** : `requirements.txt` (16 pins == **sans hashes**, numpy selon version de Python), `setup.py` (3 416 lignes : `LLAMA_CPP_COMMIT = 3cf03257…` fetché en zip GitHub, `CUDA_WHEELS` nvidia-cublas 13.0.2.14 / cuda-runtime 13.0.96, 4 révisions HF épinglées, **`PREBUILT_URL = releases/latest/download/` ⚠ « latest » mouvant, non hashé dans le code**), `CMakeLists.txt` (C++20, CUDA/HIP, FetchContent ggml au commit `3cf03257…`, `GIT_SHALLOW FALSE` ⚠ clone complet, pas de hash de contenu), `third_party/ggml/VERSION.txt`.
- **Verrouillage** : lock externe `dependances/verrous/strata.requirements.txt` (48 pins / 1 187 hashes) ✅ — mais il contient des paquets Kiara absents du `requirements.txt` (pandas, pdfplumber, pywebview, pythonnet, lxml…) : deux mondes de pins pour le même venv ⚠ ; `kiara_shared` editable dans `.venv` (chemin `F:
…` ⚠).
- **Risques** : patch à réappliquer à chaque montée de version (fragile si la branche amont avance) ; `moteurs.json` décrit 6 dépôts **historiques** mais pas le moteur actif 0.1.45.3 ⚠ ; binaires du moteur actif exclus du git (`*.exe` gitignoré) → restauration dépend d'une source externe ⚠ ; `strata-0.1.43.1/source/requirements.txt` encore sur `certifi 2026.7.22` (avant correctif).

### 4.10 `toolchain/` + `dependances/` — environnements verrouillés et moteurs tiers

- **6 venvs toolchain** : `build-python` (25 paquets installés, PyInstaller 6.22.3), `audio-python` (10, uv 0.13.5, Python 3.13), `conversation-client-python` (17, PyInstaller **6.16.0** ⚠ double version), `eg2-python` (52, torch 2.14.1 CPU), `eg2-gpu-benchmark-python-20261104` (**3 dist-info seulement** — tient par `eg2_dependencies.pth` vers `eg2-python` ⚠ venv chaîné fragile), `phonon-server-python` (27, créé depuis `toolchain/voice-server-python` **absent du dépôt** ⚠). Les `.lock` à la racine sont des marqueurs vides uv. `pyvenv.cfg` figent des chemins `F:
…` et des runtimes Codex ⚠.
- **Verrous** : `dependances/verrous/` — 7 environnements (`strata` 48, `eg2` 51, `eg2-gpu` 49, `voix-serveur` 27, `conversation-windows` 17, `construction-windows` 24, `hermes-fred` 141 pins ; **7 821 hashes** au total), `manifest.json` (sha256 de chaque lock), génération/vérification par `maintenance/verrous_runtime.py` (`create` interroge PyPI, `check` hors-ligne), install `pip install --require-hashes` ✅ ; `local_exclusions` : `hermes-agent`, `artifact-tool-v2`, `kiara-shared` (non vérifiables) ⚠ ; `hermes-fred.patch` rejoue les bumps de sécurité sur le commit `79651b71…` ; `toolchain/hermes-security-runtime/source/uv.lock` : **327 paquets** ✅.
- **Moteurs tiers** : `moteurs.json` — 6 entrées (Strata ×2, cafe-llama.cpp, llama.cpp `qwen4exp/mtp`, ik_llama.cpp, recherche) épinglées par remote/branche/commit + patchs binaires (`Strata-src.patch` 2 421 lignes) ; procédure : clone → checkout `patch_base` → `git apply --binary` → copier `additional_directory` ; régénération par `Sauvegarder-Dependances.py`.
- **Sécurité** : scans ponctuels existants — OSV (`audits/2026-10-21/analyser_dependances.py`, correctifs appliqués le 2026-10-21 : certifi 2026.10.19, pillow 13.0.0, PyJWT 2.15.0, aiohttp 3.14.4…) et CVE Go (`toolchain/wireguard-security-2026-11-11/audit.json` : x/crypto GO-2025-4116/4134/4135, GO-2026-5005/5006/5013) — **mais manuels, sans planification**.
- **Risques** : `requirements-hermes-fred.lock.txt` (141 pins) **sans hashes** et sha256 ne correspondant plus à celle enregistrée dans `runtime.json` ⚠ (dérive post-création) ; pin vs installé désynchronisés (`lanceur/requirements-eg2.txt` pillow 12.3.0 vs verrou 13.0.0 — les `.txt` sources ne sont pas régénérés après les correctifs) ⚠ ; venv chaîné eg2-gpu ; `voice-server-python` référencé mais absent.

---

## 5. Matrice de verrouillage (synthèse)

| Fichier de dépendances | Pins | Hashes | État |
|---|---|---|---|
| `agent/requirements.txt` (uv) | 36 | 894 | ✅ |
| `agent/requirements-dev.txt` (uv) | 69 | 1 311 | ✅ |
| `agent/requirements-audio.txt` (uv) | 28 | 409 | ✅ |
| `agent/requirements-pdf.txt` | 1 | 23 | ✅ (manuel) |
| `agent/requirements-benchmark.txt` | 1 | **0** | ❌ orphelin |
| `agent/web/pnpm-lock.yaml` | 372 | lock v9 | ✅ frozen |
| `lanceur/requirements{,-eg2,-phonon,-voice}.txt` | 19 | **0** | ⚠️ couvert par verrou externe |
| `shared/pyproject.toml` | 1 (plage) | 0 | ❌ |
| `client-tauri/Cargo.lock` | 436 crates | 435 checksums | ✅ `--locked` |
| `client-qwen/requirements-build.txt` | 11 | 0 | ⚠️ verrou externe + repli sans hash |
| `dependances/verrous/construction-windows…txt` | 24 | 454 | ✅ |
| `client-qwen/package-lock.json` | 3 | integrity | ✅ |
| `client-qwen/wireguard-bridge/go.sum` | 8 modules | h1: | ✅ |
| `client-linux/requirements.lock` | 23 | 470 | ✅ modèle |
| `client-android/build.gradle` | 3 (1 plugin + 2 file-deps) | **0** | ❌ aucun lock Gradle |
| `client-voice/requirements-max-asr.txt` | 59 | 1 294 | ✅ |
| `client-voice/requirements-max-tts.txt` | 87 | 1 623 | ✅ |
| `client-voice/requirements-conversation.txt` | 5 | **0** | ⚠️ |
| `client-voice/requirements-max-realtime.txt` | 3 | **0** | ⚠️ |
| `client-voice/max-torch-wheels.json` | 4 wheels | sha256 | ✅ (hors pip) |
| `Strata-src/requirements.txt` | 16 | **0** | ⚠️ verrou externe strata 48/1 187 |
| `dependances/verrous/*` (7 envs) | 357 | 7 821 | ✅ + `manifest.json` |
| `toolchain/hermes-security-runtime/source/uv.lock` | 327 | uv | ✅ |
| `dependances/moteurs.json` + patches | 6 moteurs | commits git | ⚠️ binaires actifs hors git |

---

## 6. Risques consolidés (classés P0–P3, convention des audits Kiara)

| Priorité | Constat | Conséquence |
|---|---|---|
| **P0 · `shared/` non verrouillé** | `cryptography>=50,<51` en plage, installé editable `--no-deps` dans 4 venvs, exclu des verrous, ~82 fichiers en dépendent | Point unique de défaillance ; une mise à jour non revue ou une dérive du venv touche serveur + lanceur + clients sans filet |
| **P0 · Chemins d'installation sans empreintes** | `requirements-benchmark.txt` (0 hash, script absent), `client-voice` conversation/realtime, `lanceur/*.txt`, `Strata-src/requirements.txt`, **repli sans hash** de `prepare_build_environment.py:19-20` | Typosquatting / régression silencieuse installables sans détection |
| **P0 · Android sans aucun verrouillage** | Pas de wrapper, pas de `gradle.lockfile`, pas de `dependencyVerification` ; 2 file-deps vers `toolchain/` hors git sans empreinte dans `build.gradle` | Build non reproductible depuis le repo ; résolution en ligne non vérifiée à chaque build |
| **P0 · Binaires commités non vérifiés** | `client-tauri/installer-input/*.exe` (~171 Mo, dossier pourtant gitignoré), `client-qwen/wireguard-bridge.exe(.exe~)`, `dist/*.exe`, `voice/` 145 Mo de DLL | Empreintes enregistrées seulement **après** build ; aucune preuve de reproductibilité ni d'audit de ces binaires |
| **P0 · Moteur actif hors du dépôt** | Binaires Strata 0.1.45.3 gitignorés (`*.exe`) ; `moteurs.json` ne décrit pas le moteur actif ; `setup.py` télécharge `releases/latest` (mouvant, non hashé) | Restauration du moteur de production dépend d'une source externe non épinglée |
| **P1 · Chemins absolus machine** | `D:/Serveur IA/...` dans les 3 `.spec` client-qwen, `F:\...` dans `pyvenv.cfg`/`direct_url.json`, `sdk.dir=D:/...` Android, `toolchain/...` en dur | Dépôt et venvs non relocalisables, builds non portables |
| **P1 · Venvs chaînés et orphelins** | `eg2-gpu-benchmark-…` tient par un `.pth` vers `eg2-python` ; `phonon-server-python` créé depuis `voice-server-python` absent | Suppression d'un venv parent casse le runtime GPU ; chemins morts |
| **P1 · Doublons de sources** | `client-qwen/wireguard-bridge` copié dans `toolchain/android-wireguard-build` ; JS partagé web↔client-qwen (`project-reply.js`) importé en relatif `../../../../` | Divergence possible entre deux copies ; couplage web → client-classique |
| **P1 · Patchs moteurs fragiles** | `Strata-src.patch` (32 fichiers) sur `patch_base ≠ head` ; fork ggml perso en `master` pour qwentts ; combinaison hybride 0.1.45.3 + serveur 0.1.43.1 | Rejeu incertain à chaque montée de version |
| **P2 · Dérives de versions entre manifests** | Pillow 12.3.0 (`requirements-eg2.txt`) vs 13.0.0 (verrous) ; hf-hub 1.18.0/1.33.0/2.3.0 ; numpy ×4 ; transformers 5.20.2 vs 4.57.3 ; PyInstaller 6.22.3 vs 6.16.0 ; tauri CLI 2.12.2 vs crate 2.12.5 ; `go.mod` 1.27.1 vs toolchain 1.27.4 | `.txt` sources non régénérés après les correctifs sécurité ; maintenance manuelle lourde |
| **P2 · Noms/versions trompeurs** | venv « benchmark » en production (`eg2-runtime.json`) ; `httpx2/httpcore2` dans les locks ; `requirements-voice.txt` alias ; `tauri.conf.json` prototype 0.1.0 vs livraison 4.0.32 ; doc 3.5.62 vs code 3.5.63 vs dist 3.5.64 ; Android sources 1.0.27 vs APK 1.0.26 | Confusion opérationnelle, diagnostics faux |
| **P2 · Artefacts et résidus commités** | `dist/` multi-versions (Linux 3.5.55–62, Windows 3.5.63/64), `egg-info`, `__pycache__`, `toolchain/android-smoke/app/build/` | Dépôt alourdi, preuves ambiguës |
| **P3 · Divers** | extensions MV2 (pas Chrome) ; wintun commit 2023 ; `pytest` non déclaré ; `package.json` client-qwen à 3.5.62 ; capability Tauri `127.0.0.1:*/*` large ; licence Phonon CC-BY-NC-4.0 à garder en tête pour toute diffusion | Finition et surveillance |

## 7. Pistes d'amélioration (proposées, par ordre d'effet)

1. **Verrouiller `kiara-shared` comme un paquet, pas comme un code live.** Épingler `cryptography==50.0.2` dans `shared/pyproject.toml`, le retirer des `local_exclusions` des verrous, et distribuer une **wheel hashée** (ou l'inclure dans chaque verrou) au lieu de l'editable `--no-deps`. C'est le point unique qui couvre 5 briques.
2. **Généraliser `--require-hashes` à 100 % des installations.** Ajouter des hashes à `requirements-benchmark.txt` (ou supprimer le fichier, son script n'existe plus), `client-voice/requirements-conversation.txt` et `requirements-max-realtime.txt`, `lanceur/requirements*.txt`, `Strata-src/requirements.txt` ; **supprimer le repli sans hash** de `prepare_build_environment.py`. Faire générer tous ces locks par `uv pip compile --generate-hashes` ou `verrous_runtime.py create`, comme pour le serveur.
3. **Verrouiller la brique Android.** Ajouter le wrapper Gradle, `gradle.lockfile` (lockfile des dépendances) et `gradle/verification-metadata.xml` (checksums AGP + transitifs) ; remplacer les 2 `files(...)` par des dépendances versionnées avec empreinte (AAR sherpa-onnx publié sur Maven, kotlin-stdlib officiel) ou au moins hashées dans le manifest de build.
4. **Épingler le moteur actif et ne plus télécharger « latest ».** Ajouter Strata 0.1.45.3 (commit `f6d65cb584c0`, sha256 `c97c3e84…`) dans `moteurs.json` ; remplacer `PREBUILT_URL releases/latest` par une URL taguée + vérification sha256 ; conserver une copie des binaires ou un manifeste de restauration versionné (ils sont gitignorés).
5. **Unifier les pins communs.** Faire de `dependances/verrous/manifest.json` (ou un fichier racine de pins) la source unique pour cryptography, certifi, pillow, psutil, numpy, pypdf, PyYAML — référencée par tous les `requirements*.txt` — et **régénérer les `.txt` sources automatiquement après chaque correctif** (`verrous_runtime.py` peut le faire).
6. **Supprimer les chemins absolus machine.** Variables d'environnement (`KIARA_ROOT`, `KIARA_TOOLCHAIN`) dans les `.spec`, `local.properties`, `pyvenv.cfg` régénérés ; rends le dépôt relocalisable (D: ↔ autre poste).
7. **Dédupliquer les sources partagées.** Une seule source pour `wireguard-bridge` (référencée par les builds Windows et Android) ; déplacer le JS partagé entre `agent/web` et `client-qwen` (`project-reply.js`, contrats Gantt) dans un paquet versionné (ex. extension de `kiara-shared` côté JS) au lieu d'un import relatif `../../../../`.
8. **Rendre les binaires commités vérifiables — ou ne plus les committer.** Soit reconstruire `wireguard-bridge.exe`, les DLL voix et les sidecars à chaque build avec hash enregistré **avant** livraison, soit les sortir du git avec une procédure de restauration hashée. Corriger l'incohérence `.gitignore` vs `installer-input/`.
9. **Aplatir les venvs chaînés.** Fusionner `eg2-gpu-benchmark-python-20261104` dans `eg2-python` (ou documenter le `.pth` comme contrat), renommer le venv « benchmark » utilisé en production, recréer proprement `phonon-server-python` sans parent absent.
10. **Planifier la veille sécurité.** Cron local (ex. hebdomadaire) : `pip-audit --require-hashes` sur tous les locks + `verrous_runtime.py check` + OSV sur `uv.lock` Hermes + scan CVE Go (`go vulncheck` sur les deux modules wireguard) — les scans du 2026-10-21 et du 2026-11-11 montrent la méthode, il manque la récurrence.
11. **Aligner Tauri CLI et crate** (2.12.2 → même version), corriger `tauri.conf.json` (prototype vs 4.0.32), réduire la capability `remote.urls` à des ports nommés, et envisager d'épingler les directes Rust en `=`.
12. **Nettoyer les résidus.** Purger `dist/` (garder la version publiée + point de retour), `egg-info`, `__pycache__`, `toolchain/android-smoke/app/build/` ; déclarer `pytest` dans le profil dev ; mettre à jour `package.json` client-qwen (3.5.62 → 3.5.63) et les LISEZ-MOI.

## 8. Comment reproduire cet audit

```powershell
# Inventaire des manifestes
Get-ChildItem -Recurse -Include requirements*.txt, requirements*.in, pyproject.toml, package.json, Cargo.toml, build.gradle, go.mod, CMakeLists.txt -Depth 4
# Comptage des pins et hashes
Select-String -Path dependances\verrous\*.txt -Pattern '^[A-Za-z0-9_.-]+==' | Group-Object Path
# Vérification des verrous runtime (hors ligne)
Strata-src\.venv\Scripts\python.exe maintenance\verrous_runtime.py check
# Audit vulnérabilités (exemple, déjà fait le 2026-10-21)
pip-audit --require-hashes -r agent\requirements.txt -r agent\requirements-audio.txt
# Moteurs tiers : rejouer depuis moteurs.json (clone + git apply --binary)
```

**Sources** : rapports détaillés des six auditeurs de briques (agent ; lanceur+shared ; tauri+linux ; qwen+android ; voice+Strata ; toolchain+dependances), recoupés avec `ARCHITECTURE-ACTUELLE.md`, `dependances/README.md`, `dependances/verrous/README.md`, `maintenance/verrous_runtime.py`, `shared/pyproject.toml`, `agent/web/package.json`, `client-tauri/Cargo.toml`, `client-qwen/wireguard-bridge/go.mod`, `client-android/app/build.gradle` et les locks eux-mêmes.
