# Brique `shared/kiara_shared` — paquet Python partagé serveur / constructeur / client Windows

Audit en lecture seule du 30 novembre 2026. Périmètre : `shared/` (`pyproject.toml`,
`README.md`, `kiara_shared/` — 18 modules, `kiara_shared.egg-info/`). Chemins relatifs depuis la
racine du dépôt.

## 1. Responsabilité

`kiara-shared` 0.1.0 est le **paquet de contrats et primitives communs** installé explicitement
dans les environnements serveur (lanceur, service Projets) et constructeur Windows, et embarqué
dans le client Windows (PyInstaller `--collect-all kiara_shared`) et le paquet Linux. Il porte :
l'ingress HTTP borné des services loopback, la validation des messages/pièces jointes et des
niveaux de réflexion, l'historique chiffré verrouillé entre processus, les profils d'accès
WireGuard signés, la vérification Ed25519 des mises à jour et du complément vocal Max, l'auth
signée HMAC Kiara↔Agent, les identifiants de commandes v2, le pont Thunderbird et le contrôleur
vocal optionnel. Il ne dépend d'aucun répertoire de sources du client ni du serveur (dépendance
strictement unidirectionnelle : tout le monde importe `kiara_shared`, jamais l'inverse).

## 2. Carte des fichiers

```
shared/
├── pyproject.toml                  # name=kiara-shared, version=0.1.0, requires-python>=3.12, unique dep: cryptography>=50,<51
├── README.md                       # contrat du paquet + install editable + liste des alias de compatibilité
├── kiara_shared.egg-info/          # métadonnées d'install editable (SOURCES.txt partiellement obsolète, voir §11)
└── kiara_shared/
    ├── __init__.py                 # docstring uniquement
    ├── version.py                  # VERSION='3.5.63', AGENT_PROTOCOL=4, COMMAND_NONCE_VERSION=2 (constantes de canal/négociation)
    ├── request_ids.py              # REQUEST regex (32 hex ou v2_+32 hex), validate_request_id(value) — identifiants de commandes v2
    ├── http.py                     # BoundedHTTPServer(capacity=32), json_body(handler, maximum, allow_empty=False) — ingress HTTP borné
    ├── http_download.py            # HTTPSRedirect — refuse toute redirection non https://
    ├── agent_http.py               # AGENT_RESPONSE_HEADERS — allow-list d'en-têtes de réponse du pont Agent
    ├── agent_auth.py               # issue(secret, method, target, operator, now=None) + Verifier(secret, window=60, capacity=100000).verify(token, method, target)
    ├── agent_workers.py            # GROUPS (mail/cdc/audio/documents/planning/knowledge), validate_groups(value)
    ├── attachments.py              # MAX_FILE 2 Mo, FILE_TYPES, REASONING_EFFORTS/CANONICAL…, normalize_reasoning, image_data, validate_parts, validate_message, capabilities(live)
    ├── file_lock.py                # locked(path) — mutex Windows nommé (Local\FredFile-sha256) ou flock POSIX + RLock intra-process, LOCK_TIMEOUT=10 s
    ├── history_store.py            # historique chiffré : HISTORY_RESET_ID, HISTORY_BYTES 9 Mo, ENCRYPTED_HISTORY_BYTES 13 Mo, is_agent_project_id,
    │                               #   HistoryError/HistoryConflict, validate, atomic, read/write(path, protect, …, revision), recover (conserve l'original illisible)
    ├── profiles.py                 # validate_endpoint, validate_profile (WireGuard 10.77.0.0/24, token qwen_…), encode/decode_access_code (préfixe kiara1:)
    ├── releases.py                 # DESKTOP_RELEASE/DESKTOP_DOWNLOAD, version(value), verify(release, pinned) Ed25519, client_filename(number, name)
    ├── conversation_shell.py       # rendu de la coquille Kiara 4 : DEVICE_SETTINGS, modern_chat, device_settings, chat_contextual_help, notification_settings
    ├── thunderbird.py              # PREFIX '/v1/thunderbird/bridge/', bridge_route(path) — allow-list des routes du pont Thunderbird
    ├── thunderbird_package.py      # package(source, output, token, kiara=False) — zip XPI d'appairage atomique
    ├── voice_packs.py              # complément vocal Max : PACK_FORMAT=2, verify_catalogue (Ed25519 + inventaire sha256), relative_path/safe_directory (anti zip-slip/liens),
    │                               #   matches, max_home, hardware, MaxInstallation (plan/install/remove, téléchargements bornés vérifiés)
    └── voice_runtime.py            # AdvancedVoice : pilote max-worker.exe (asr/tts), audio_request, choose_execution, warm/release leases, test benchmark, MAX_PCM_BYTES 28 s
```

## 3. Points d'entrée

| Module | Contrat exposé | Appelé par |
|---|---|---|
| `version.py` | `VERSION`, `AGENT_PROTOCOL`, `COMMAND_NONCE_VERSION` | `lanceur/operations.py:16`, `lanceur/remote.py:649` (`/v1/status` annonce `command_nonce_version` + `server_time_ms`), `client-qwen/updater.py:18` |
| `request_ids.py` | `REQUEST`, `validate_request_id(value)` | `lanceur/scheduler.py:48`, `lanceur/hermes_conversations.py:168,226,256`, `lanceur/text_transform.py:48` |
| `http.py` | `BoundedHTTPServer(*args, capacity=32)`, `json_body(handler, maximum, *, allow_empty=False)` | `lanceur/http_boundary.py:2`, `lanceur/gateway_commands.py:2`, `gateway_embeddings.py:7`, `gateway_voice.py:4` ; alias `client-qwen/fred_http.py` |
| `http_download.py` | `HTTPSRedirect` | `client-qwen/local_voice.py:18`, `voice_packs.py` (téléchargement modèles) |
| `agent_http.py` | `AGENT_RESPONSE_HEADERS` (tuple) | `lanceur/agent_gateway.py:219`, `client-qwen/client.py:624` |
| `agent_auth.py` | `issue(secret, method, target, operator, *, now=None) -> token` ; `Verifier(secret, *, window=60, capacity=100000).verify(token, method, target, *, now=None) -> operator` | émission : `lanceur/agent_service.py:293,325,439`, `lanceur/agent_gateway.py:53,174` (header `X-Kiara-Agent-Context`) ; vérification : `agent/app/security.py:30` (`_kiara_guard`, clé `AGENT_KIARA_KEY`) |
| `agent_workers.py` | `GROUPS`, `validate_groups(value)` | `agent/app/main.py:98` (`AGENT_WORKER_GROUPS`), `lanceur/agent_service.py:23` |
| `attachments.py` | `normalize_reasoning(value)`, `image_data(url) -> int`, `validate_parts(content, role)`, `validate_message(message)`, `capabilities(live) -> dict` | `lanceur/workspace*.py`, `lanceur/remote.py:402`, `lanceur/hermes_models.py:19`, `hermes_conversations.py:267`, `hermes_reasoning.py:2`, `gateway_responses.py:14`, `agent/app/routers/kiara_admin.py:161` ; alias `client-qwen/chat_attachments.py` |
| `file_lock.py` | `locked(path)` (context manager), `LOCK_TIMEOUT` | `lanceur/devices.py:92`, `lanceur/releases.py:19`, `lanceur/signing.py:12`, `agent/scripts/install_thunderbird.py:42`, `client-qwen/thunderbird_integration.py:84`, `voice_packs.py`/`voice_runtime.py` ; alias `client-qwen/file_lock.py` |
| `history_store.py` | `validate(value)`, `atomic(path, raw)`, `read(path, protect) -> {'history','revision'}`, `write(path, protect, value, revision)`, `recover(path, protect, value)`, `is_agent_project_id(value)`, `HISTORY_RESET_ID`, `HistoryError/HistoryConflict` | `lanceur/hermes_conversations.py:19`, `lanceur/workspace.py:22,345,847`, `lanceur/agent_gateway.py:10`, `gateway_commands.py:3`, `hermes_tools.py:20`, `notifications.py:17`, `workspace_types.py:3`, `preview_conversations.py:66` ; alias `client-qwen/history_store.py` |
| `profiles.py` | `validate_endpoint(value)`, `validate_profile(profile)`, `encode_access_code(profile) -> 'kiara1:…'`, `decode_access_code(code)` | `lanceur/profiles.py:12`, `lanceur/wireguard_access.py:208`, `client-qwen/client.py:1656`, `client-qwen/wg_bridge.py:1` |
| `releases.py` | `version(value) -> tuple`, `verify(release, pinned)` (Ed25519), `client_filename(number, name)`, `DESKTOP_RELEASE`, `DESKTOP_DOWNLOAD` | `lanceur/releases.py:19-36`, `lanceur/remote.py:28`, `lanceur/gateway_desktop_downloads.py:2`, `client-qwen/updater.py:16`, `client-qwen/codex_integration.py:14` |
| `conversation_shell.py` | `DEVICE_SETTINGS`, `modern_chat(chat, shell, *, settings_panel, web, native_settings)`, `device_settings(read, nonce, section, *, key, recovery)`, `chat_contextual_help(markup, read)`, `add_contextual_help(...)`, `notification_settings(read, nonce, *, prefix, key, web)` | `lanceur/web_conversations.py:9,29,72,74`, `client-qwen/client.py:30-31,784-798` |
| `thunderbird.py` | `PREFIX`, `bridge_route(path) -> bool` | `lanceur/agent_gateway.py:11`, `lanceur/agent_web.py:17`, `agent/app/services/project_access.py:177` (garde `kiara-thunderbird`), `client-qwen/client.py:42` |
| `thunderbird_package.py` | `package(source, output, token, *, kiara=False)` | `agent/scripts/install_thunderbird.py:14`, `client-qwen/thunderbird_integration.py:12` |
| `voice_packs.py` | `PACK_FORMAT`, `verify_catalogue(value, pinned)`, `relative_path(name)`, `safe_directory(root, path)`, `matches(path, item)`, `max_home(default)`, `hardware()`, `canonical(value)`, classe `MaxInstallation(home, remote, runtime, shared_asr, location_file=None)` (plan/install/cancel/remove/storage/set_folder) | `lanceur/voice_max_package.py:7`, alias `client-qwen/max_installation.py` + `client-qwen/test_max_installation.py` |
| `voice_runtime.py` | `audio_request(value) -> bytes`, `choose_execution(local, server, requested)`, classe `AdvancedVoice(home)` (status/warm/release/start/unload/transcribe/frames/cancel/test/set_gpu/detect_devices/save_report/fingerprint) | `lanceur/voice_max.py:2`, alias `client-qwen/advanced_voice.py` |

Alias de compatibilité (anciens noms de modules Windows, simples relais `sys.modules`) :
`client-qwen/fred_http.py`, `chat_attachments.py`, `history_store.py`, `file_lock.py`,
`advanced_voice.py`, `max_installation.py` → redirigent vers les modules `kiara_shared.*`.

## 4. Flux de données

- **Requête client → passerelle loopback** : `BoundedHTTPServer` (32 workers, timeout 30 s, 503 si saturé) → `json_body` (taille bornée, `Content-Type: application/json`, `Transfer-Encoding` et `Content-Length` multiples refusés) → routes `lanceur/remote.py` `/v1/*` (auth Bearer, profil WireGuard validé par `profiles.validate_profile`).
- **Lanceur → service Projets (Agent)** : `agent_service.py`/`agent_gateway.py` signent chaque requête : `agent_auth.issue(AGENT_KIARA_KEY, method, path+query, operator)` → header `X-Kiara-Agent-Context` → `agent/app/security.py` : `Verifier.verify` (HMAC-SHA256 constant-time, fenêtre 60 s, nonce anti-rejeu à capacité 100 000) → `Operator` (rôle owner/editor/reader, project_ids) injecté dans le contexte. Le pont n'accepte que les en-têtes de `AGENT_RESPONSE_HEADERS`.
- **Mise à jour signée** : le serveur publie `{version, protocol, sha256, bytes, signature}` → client vérifie `releases.verify(release, pinned)` (Ed25519, clé épinglée `update_public_key`) → téléchargement via `DESKTOP_DOWNLOAD` → nom de fichier assaini `client_filename`.
- **Complément vocal Max** : catalogue signé `verify_catalogue` (Ed25519 + format 2 + `runtime_api` ≤ 6 + inventaire sha256, runtime exigé `max-worker.exe` + DLL native) → `MaxInstallation.plan/install` : runtime.zip téléchargé depuis l'endpoint authentifié `/v1/voice/max/package/download`, modèles depuis une allow-list HTTPS (HuggingFace `resolve/<sha40>`, sherpa-onnx silero-vad) avec `HTTPSRedirect` → extraction zip bornée (anti zip-slip, pas de symlinks) → `runtime.json` → `AdvancedVoice` vérifie chaque fichier du manifest sha256 avant de lancer `max-worker.exe`.
- **Historique client** : `history_store.read/write(path, protect, …)` — `protect` (DPAPI/Fernet, fourni par l'appelant) chiffre/déchiffre ; révision = sha256 du brut ; `write` refuse si révision périmée (`HistoryConflict`) ; `locked(path)` sérialise entre processus ; `recover` préserve l'original illisible (`*.unreadable-*.dpapi`).
- **Commandes v2** : `/v1/status` annonce `command_nonce_version: 2` + `server_time_ms` → le client forge des ids `v2_<32 hex>` → `validate_request_id`/`REQUEST.fullmatch` côté `lanceur/scheduler.py`, `hermes_conversations.py`, `text_transform.py` → idempotence dans `lanceur/command_journal.py` (hors brique).

## 5. Dépendances

- **Externes** : une seule — `cryptography>=50,<51` (Ed25519), épinglée à `cryptography==50.0.2` dans `dependances/verrous/` (strata, eg2, eg2-gpu, construction-windows). Tout le reste est stdlib (`http.server`, `urllib`, `ctypes`/`fcntl`, `zipfile`, `subprocess`, `hmac`…). `tkinter` importé localement dans `voice_packs.choose_folder` (UI Windows).
- **Internes (montantes)** : aucune. `kiara_shared` n'importe ni `lanceur/`, ni `agent/`, ni `client-qwen/`.
- **Installation** : `pip install --no-deps --no-build-isolation -e shared` (README) dans `Strata-src/.venv`, `toolchain/eg2-python`, et via `maintenance/prepare_build_environment.py:21` dans `toolchain/build-python` (constructeur, avec `--require-hashes` sur `dependances/verrous/construction-windows.requirements.txt`). Présent en editable aussi dans `toolchain/security-2026-11-11/strata-venv`. Embarqué tel quel (les 18 `.py`) dans le paquet Linux (`client-linux/linux_launch.py:35-38`, `REQUIRED_FILES`) et packagé par PyInstaller (`client-qwen/Build-Client.ps1:72`, `--paths shared --collect-all kiara_shared`). `maintenance/verify_project.py:199-203` met `shared/` au `PYTHONPATH` des checks business/transport/windows-client.
- **Version publiée** : `0.1.0` figée dans `shared/pyproject.toml` et dans les manifestes, ex. `toolchain/releases-staging/server/build-manifest.json:149` (`"kiara-shared": "0.1.0"`).

## 6. Stockage et données

Le paquet ne possède **aucune donnée propre** : pas de base, pas de fichier canonique. Il fournit
les primitives de stockage des appelants :
- `history_store` lit/écrit un fichier binaire chiffré (bornes 13 Mo chiffré / 9 Mo déchiffré) via le callback `protect` ; écriture atomique (`tempfile` + `fsync` + `os.replace`) ; la révision est le sha256 du contenu chiffré.
- `file_lock` crée `<path>.lock` (mode 0600) sur POSIX ; mutex nommé `Local\FredFile-<sha256>` sur Windows. Aucun contenu persistant.
- `voice_packs`/`voice_runtime` écrivent dans le dossier Max : `runtime.json`, `gpu.json`, `benchmark.json`, `voice-max-location.json`, `packs/<revision>/…`, `models/…`, `runtime.zip` (tous sous `home`, validés par `safe_directory`).
- `thunderbird_package.package` écrit un `.xpi` (ZIP_DEFLATED) atomiquement.
- Marqueur de migration exposé : `HISTORY_RESET_ID = '20261006-remove-assistants'` (consommé par `lanceur/workspace_types.py:3` et `maintenance/tests/test_project_migration_rehearsal.py:8`).

## 7. Concurrence / transactions / idempotence

- `file_lock.locked(path)` : réentrant intra-process (RLock + `threading.local` depth) et inter-process (mutex Windows / `flock` POSIX avec attente bornée `LOCK_TIMEOUT=10 s`, message « fichier occupé »). Registre `WeakValueDictionary` pour les verrous thread.
- `history_store` : `LOCK` RLock global + `locked(path)` + **concurrence optimiste** par révision sha256 (`write` → `HistoryConflict` si révision périmée) ; `recover` n'écrase que si le fichier est illisible, et sauvegarde d'abord l'original.
- `http.BoundedHTTPServer` : sémaphore bornée `capacity=32`, acquisition non bloquante → 503 immédiat ; libération garantie en `finally` (y compris sur exception de `process_request`).
- `agent_auth.Verifier` : **anti-rejeu** par nonce (dictionnaire `seen` purgé par expiry, capacité 100 000) + fenêtre temporelle ±60 s + comparaison HMAC constante (`hmac.compare_digest`) + validation stricte de l'opérateur (champs exactement `{id, role, project_ids, person_id}`).
- `voice_runtime.AdvancedVoice` : slots `asr`/`tts` acquis en non-bloquant (`BlockingIOError` si occupé), leases `(owner, session)` de 20 min, files de frames bornées (`maxsize=64`) avec backpressure hors du verrou d'état, timeouts de chargement (180 s) et de traitement (90 s).
- Idempotence des commandes : portée par `request_ids` (format v2) + `lanceur/command_journal.py` (hors brique).

## 8. Sécurité

- **Auth Kiara↔Agent** : HMAC-SHA256 sur payload canonique (JSON trié, `payload.signature`), clé ≥ 32 octets (`AGENT_KIARA_KEY`), token plafonné à 16 384 caractères, nonce 32 hex, cible = méthode + `raw_path` + query exactes → toute variation invalide le token.
- **Signatures de distribution** : Ed25519 (`releases.verify`, `voice_packs.verify_catalogue`) contre clé publique épinglée (`update_public_key` du profil) ; canonicalisation JSON sans le champ `signature` ; tailles bornées (release ≤ 256 Mo, pack ≤ 8 Go, catalogue ≤ 1 Mo).
- **Ingress HTTP** : `json_body` refuse `Transfer-Encoding`, `Content-Length` multiple/invalide, corps hors bornes, non-JSON, non-objet ; `BoundedHTTPServer` borne les workers et le timeout de socket ; `HTTPSRedirect` n'accepte que `https://`.
- **Validation de contenu** : messages strictement typés (`attachments.validate_message/validate_parts`) ; images en data-URL uniquement (jamais de chemin/URL hôte), magic bytes PNG/JPEG/WebP vérifiés, ≤ 2 Mo, ≤ 4 pièces jointes, fichiers texte ≤ 50 000 caractères ; profils WireGuard : IP /32 dans `10.77.0.0/24` (hors .0/.1/.255), clés 32 octets, token `qwen_[0-9a-f]{16}_[A-Za-z0-9_-]{43}`, routes locales privées non-loopback ; `thunderbird.bridge_route` allow-list stricte.
- **Fichiers protégés** : `relative_path`/`safe_directory` interdisent `..`, backslash, noms réservés Windows (con/prn/aux/nul/com1-9/lpt1-9), symlinks et junctions, à l'extraction comme à la suppression ; chaque fichier vérifié en sha256 (`matches`) avant lancement du worker natif (`voice_runtime.native_command`).
- **Secrets** : aucune clé en dur dans le paquet ; la clé Ed25519 et `AGENT_KIARA_KEY` restent côté appelants (profils signés, env). Les codes d'accès `kiara1:` embarquent le profil complet (clés WireGuard privées) encodé en base64 — transport chiffré par le tunnel, jamais en clair sur le réseau.

## 9. Tests et recettes

Pas de répertoire de tests **dans** `shared/` lui-même ; la couverture est indirecte, par les
consommateurs :
- `agent/tests/test_kiara_auth.py` — `issue`/`Verifier` : contexte signé, **rejeu → 403**, mauvaise cible/méthode → 403, lien ERP/Brain.
- `lanceur/test_agent_gateway.py`, `test_agent_backup_acl.py`, `test_client_management.py`, `test_devices.py`, `test_gateway_desktop_downloads.py`, `test_remote.py` — pont Agent, `decode_access_code`, routes `DESKTOP_*`.
- `client-qwen/test_max_installation.py` — `verify_catalogue` (signature, inventaire), extraction zip bornée, caches indépendants, consentement.
- `maintenance/tests/test_delivery_contracts.py:35` — assert `shared/kiara_shared/version.py` présent dans les sources Windows et **aucun fichier `lanceur/`** hérité par les composants windows/android.
- `maintenance/tests/test_project_migration_rehearsal.py` — `HISTORY_RESET_ID`.
- Exécution : `maintenance/verify_project.py:199-203` (PYTHONPATH incluant `shared/` pour les checks concernés).

## 10. Forces constatées

- Frontière de confiance nette : dépendance unidirectionnelle, aucune librairie lourde (stdlib + `cryptography` épingillée à 50.0.2 dans tous les verrous).
- Validation systématique en frontière (HTTP, JSON, messages, profils, chemins, signatures) avec bornes explicites et messages d'erreur en français, orientés utilisateur.
- Anti-rejeu + fenêtre temporelle sur l'auth Agent ; Ed25519 sur toutes les distributions signées ; allow-list stricte des en-têtes (`AGENT_RESPONSE_HEADERS`) et des routes Thunderbird.
- Alias de compatibilité propres (`sys.modules[__name__] = …`) : les anciens noms Windows continuent de fonctionner sans duplication de code.
- Packaging reproductible : `pyproject.toml` figé, install editable dans tous les environnements, `--require-hashes` côté constructeur, présence vérifiée dans les manifestes (`build-manifest.json`) et les paquets Linux.

## 11. Faiblesses / risques / dettes techniques

- `shared/kiara_shared/version.py:2` : `VERSION = '3.5.63'` est la version du **canal classique**, pas celle du client 4.0.32 du portail — dualité de version potentiellement trompeuse pour un lecteur externe (justifiée par le canal de transition, mais peu documentée dans le module).
- `shared/kiara_shared.egg-info/SOURCES.txt` est obsolète : il ne liste pas `agent_http.py`, `agent_workers.py`, `conversation_shell.py`, `thunderbird.py`, `thunderbird_package.py` (ajoutés après génération) — régénéré à chaque install editable, donc cosmétique, mais ne pas s'y fier.
- `history_store.validate` (lignes 70-89) re-valide chaque message après `validate_message` (double travail, code dupliqué) — inoffensif mais à nettoyer.
- `conversation_shell.py` : la coquille Kiara 4 est assemblée par regex sur des commentaires d'ancrage (`<!-- shell:… -->`, `<!-- conversation-toolbar -->`) dans `chat.html`/`kiara-shell.html` ; tout renommage de ces ancres casse la construction (ValueError explicite, heureusement).
- `profiles.validate_profile` : URL figée en dur `wireguard://10.77.0.1:8766` et préfixe `kiara1:` — couplage fort à la topologie réseau actuelle.
- `voice_packs.hardware()` et `voice_runtime` (subprocess `max-worker.exe`, `taskkill`, `ctypes.WinDLL`) sont **Windows-only** ; le paquet Linux embarque les fichiers mais le vocal Max ne peut pas y tourner (acceptable, documenté seulement par l'usage).
- `voice_runtime.save_report` écrit `benchmark.json` sans verrou cross-process (retries sur `PermissionError`) — acceptable en mono-utilisateur, mais non protégé contre deux instances simultanées.
- `agent_auth.Verifier.seen` : si la capacité (100 000) est atteinte entre deux purges, les requêtes légitimes sont refusées — la purge par expiry a lieu avant le test, donc le risque est faible.
- Aucun test unitaire dédié dans `shared/` (voir §9) : régressions possibles sur `request_ids`, `profiles`, `releases`, `attachments` détectées seulement via les consommateurs.

## 12. Pistes d'amélioration (priorisées)

- **P2 — Tests unitaires du paquet** : ajouter `shared/tests/` (unittest, exécuté par `maintenance/verify_project.py` avec `PYTHONPATH=shared`) couvrant `request_ids` (v2/opaque/rejet), `profiles` (encode/decode, mauvais tokens), `releases.verify` (mauvaise signature, version invalide), `attachments` (images hors bornes, pièces jointes), `agent_auth` (roundtrip, replay, expiry), `file_lock` (concurrence intra-process).
- **P2 — Clarifier `version.py`** : commenter que `VERSION` = canal classique 3.5.63 (transition) et pointer vers la version 4.x du portail, ou scinder en `LEGACY_CHANNEL_VERSION` + `AGENT_PROTOCOL`/`COMMAND_NONCE_VERSION` inchangés.
- **P3 — Dé-dupliquer `history_store.validate`** : ne garder que `validate_message` plus les contrôles spécifiques à l'historique (lignes 70-89).
- **P3 — Ancres de `conversation_shell`** : remplacer les regex par des remplacements explicites testés, ou ajouter un test de régression qui échoue si un `<!-- shell:… -->` manque dans `chat.html`.
- **P3 — egg-info** : confirmer que `shared/kiara_shared.egg-info/` est ignoré par git et ne jamais s'appuyer sur `SOURCES.txt` pour l'inventaire des modules.
- **P3 — `save_report`** : écrire `benchmark.json` via `history_store.atomic` (ou `locked`) pour la cohérence avec le reste du paquet.
