# Préparer et contrôler les livrables (GAN-I07)

Ce que contient une livraison Kiara, comment ses empreintes se réconcilient, et à quelles
conditions elle peut être promue. Relevés du 25 novembre 2026 sur le poste de Fred.

Ce relevé décrit le lot de novembre. Pour une nouvelle livraison, vérifier les
[versions actuelles](../../../ARCHITECTURE-ACTUELLE.md#versions-et-responsabilités)
et les inclusions dans [app/main.py](../../app/main.py). Les routeurs
`mp_gantt_assistant` et `mp_gantt_remote` complètent désormais les cinq du lot.

## Versions coordonnées

| Composant | Version ou référence | Où la lire |
| --- | --- | --- |
| sources serveur et agent | commit `171b037227ed64edcb4a7d167059a5eab00249ec`, branche `main` | `build-manifest.json`, clé `source_commit` |
| relais et installateur Windows | commit `8d9d201b52fb0eb5172fdf238eeae66ed3e30fd5`, branche `main` | `toolchain/preuve-i07/relais/build-manifest.json`, clé `source_commit` |
| client Windows | `3.5.62` | `client-qwen/package.json` |
| portail web | `0.4.0` | `agent/web/package.json` |
| moteur Gantt | `kiara.contrat-calcul/1`, version de moteur portée par la révision | `domain.py`, réponses du service |
| outils de construction | Go 1.27.4, CMake 3.31.8 | `build-manifest.json`, clé `tools` |

Un manifeste ne vaut que si le commit qu'il cite est celui des sources empaquetées : le
générer après le dernier commit du lot, jamais avant.

## Artefacts produits

Commande passée, avec le portail déjà construit par le contrôle `desktop-portal` :

```bash
cd "D:/Serveur IA"
./Strata-src/.venv/Scripts/python.exe maintenance/package_server.py \
  --output "toolchain/preuve-i07/package-server" \
  --web-dist "toolchain/preuve-i05/desktop-web"
```

| Artefact | Taille | SHA-256 |
| --- | --- | --- |
| `kiara-server-sources.zip` | 3 757 897 o, 1 071 fichiers au manifeste | `e3a62dfca40543200126e85d961c6b9f138fe38e85669675bc514b98030288d7` |
| `build-manifest.json` | 132 110 o | `53397d0dff8608d02352f08983b53f7469c61144d5f7542a531b03441195cb0d` |

L'empreinte du zip déclarée dans le manifeste (`artifact.sha256`) est identique à celle du
fichier produit : la réconciliation est faite, pas supposée.

Le manifeste décrit 1 071 fichiers sources avec leur SHA-256, dont 464 sous `agent/web`
(le portail construit), et les verrous de dépendances (`runtime_locks`).

## Migration incluse

L'archive contient la migration du schéma Gantt et les cinq routeurs du chantier :

| Élément | Preuve |
| --- | --- |
| `agent/backend/app/services/project_planning_migration.py` | présent dans le zip, 8 591 o |
| 156 entrées `project_planning` ou `gantt` | `unzip -l kiara-server-sources.zip \| grep -c` |
| `project_gantt`, `project_gantt_imports`, `project_gantt_exports`, `project_gantt_format_exports`, `project_gantt_format_imports` | montés dans `agent/app/main.py`, lignes 210 à 214 |
| notices de dépendances | `agent/THIRD_PARTY_NOTICES.md` présent dans l'archive |

Une livraison sans le fichier de migration installerait un serveur dont les routes Gantt
échouent à la première lecture : la présence de ce fichier est un critère, pas un détail.

## Contrôles de dépendances

```bash
cd "D:/Serveur IA"
./Strata-src/.venv/Scripts/python.exe maintenance/check_dependencies.py \
  --output "toolchain/preuve-i07/python-security.json"
```

Résultat au 25 novembre 2026, après correctif : **219 versions vérifiées sur 7
environnements** (`strata`, `eg2`, `eg2-gpu`, `voix-serveur`, `conversation-windows`,
`hermes-fred`, `construction-windows`), **`passed: true`**, aucune version affectée, aucune
erreur de requête (`technique/preuve-securite/dependances-2.json`).

L'alerte unique de la première passe était `opentelemetry-api` 1.45.1
(`GHSA-mf5v-w3w3-f6cg` / `CVE-2026-126360`, déni de service sur l'analyse de `traceparent`,
corrigé en 1.45.2). Elle a été levée par mise à jour, pas par acceptation : le verrou
`dependances/verrous/hermes-fred.requirements.txt` portait déjà 1.45.2, l'environnement
`hermes-fred` a été remis à ce niveau (`uv pip install --python … opentelemetry-api==1.45.2`),
et les exigences du serveur et de la voix passent à 1.45.2. Relevé refait après coup : plus
aucune version affectée.

## Packaging

| Cible | État | Preuve |
| --- | --- | --- |
| sources serveur + portail | produit et empreinté | `toolchain/preuve-i07/package-server/` |
| portail web | construit, manifeste et budget vérifiés | `toolchain/preuve-i05/desktop-portal-6.txt` et `-7.txt` |
| client Tauri Windows | compilé, testé et **empaqueté en NSIS** | `toolchain/preuve-i05-tauri2/tauri-2.txt` (24 tests), `toolchain/preuve-i07/installeur-3.txt` |
| composant de capture WASAPI | compilé, inventaire des périphériques vérifié | `toolchain/preuve-i07/wasapi/kiara-agent-capture.exe`, 54 011 188 o, SHA-256 `528a0cc5bbfc8c57fe3946c8ea6122a38a8bab764a97bf718df7074a5ebc41ec` |
| relais Kiara | reconstruit avec l'écran du planning hors ligne | `toolchain/preuve-i07/relais/kiara-relay.exe`, 115 866 467 o, SHA-256 `522890eb31f91c662f0e8dce9ee13f360d5165c3b0504490d06cf261e17b3676`, commit `8d9d201`, auto-test du binaire gelé `OK` (il assemble la page et lit ses trois ressources dans l'archive) ; `xref-relais.html` liste les onze modules `app.services.gantt.*`, `gantt_local`, `gantt_moteur`, `gantt_routes` et `planning_local_page` |
| client Windows historique | version `3.5.62`, non reconstruit dans ce lot | `client-qwen/package.json` |
| client Linux | non produit, non qualifié | `qualification-plateformes.md` |
| Android | hors périmètre de ce lot | — |

Le composant de capture se compile avec un environnement Windows Python 3.13 dédié
(`toolchain/audio-python`, créé par `uv`, PyInstaller 6.22.3, `av` 16.1.0, `numpy` 2.5.4,
`PyAudioWPatch` 0.2.12.9 — les versions verrouillées de `agent/requirements-audio.txt`).
`Build-AgentCapture.ps1` refuse un binaire dont l'inventaire WASAPI est vide : le binaire
retenu répond `installed: true`.

Deux installateurs existent désormais :

| Installateur | Profil | Nom, version | Composant de capture | Signature |
| --- | --- | --- | --- | --- |
| prototype | `debug` | `Kiara Prototype_0.1.0_x64-setup.exe` | absent | aucune |
| distribution | `release` | `Kiara_0.1.0_x64-setup.exe` | `kiara-agent-capture.exe` (WASAPI) | aucune |

Le prototype tenait en 118 201 847 octets, SHA-256
`46dc7471599d0b38355e69efd2f027d17af2eb0af6bc844f4c36bbba959d5d37`
(`toolchain/preuve-i07/installeur-3.txt`). Le mode distribution exigeait `-Version` et le
composant de capture : les deux sont maintenant fournis. Reconstruit après l'écran du planning
hors ligne, il tient en 171 607 163 octets, SHA-256
`80ee2726d07080a75f41509a96a33dcc7d0f28dcd893a9562fd81c6f0686b9dd`, sortie sous
`toolchain/tauri-work/Build/tauri-prototype/release/bundle/nsis/`, journal et relevé dans
`toolchain/preuve-i07/build-installeur.txt` et `empreinte-installeur-distribution.txt`. Les
trois binaires qu'il installe ont été empreintés avant empaquetage : `Kiara.exe` (sous-système
graphique vérifié), `kiara-relay.exe` et `kiara-agent-capture.exe`.
**Seule la signature Authenticode manque** : le poste n'a pas de certificat d'éditeur, et
`Build-Installer.ps1` refuse de signer sans empreinte de certificat. Aucun essai
d'installation n'a été fait sur un poste vierge.

## Critères de promotion

Une livraison ne se promeut que si les six lignes suivantes sont vraies le même jour, sur
le même commit :

| Critère | Vérification |
| --- | --- |
| sources saines | `maintenance/check_sources.py`, code de sortie 0 |
| suites vertes | 939 tests serveur du périmètre Gantt, 327 tests d'interface Gantt, `tsc -b` sans erreur |
| client Windows compilé | `cargo test` 24 tests, dont les 8 de `gantt_files` et les 4 de `gantt_commands` |
| manifeste réconcilié | `artifact.sha256` du manifeste égal au SHA-256 du zip |
| dépendances traitées | `check_dependencies.py` : toute alerte est corrigée ou écrite comme acceptée |
| démarrage sur copie | serveur lancé sur une copie de base, migration jouée, planning lu sans erreur |
| installateur signé | `Get-AuthenticodeSignature` valide et empreinte de l'éditeur vérifiée sur les trois binaires et le paquet NSIS |

L'alerte `opentelemetry-api` est levée par mise à jour et l'installateur de distribution est
produit en profil release avec le composant de capture : deux des écarts de la précédente
revue sont fermés. Reste la **signature** du paquet et des trois binaires. Tant qu'elle
manque, la promotion doit être explicitement demandée avec cet écart nommé.

## Démarrage sur copie

La procédure de démarrage sur copie est celle de
[migration-et-retour.md](migration-et-retour.md) : copie du fichier, migration, contrôle
des comptes, ouverture d'un planning, retour possible. Elle a été jouée sur des bases
d'essai (5 tests), pas sur une base de production.

## Limites

- Aucun exécutable Windows ni paquet Linux produit dans ce lot.
- Le manifeste porte les sources et le portail, pas les binaires clients.
- L'audit de dépendances ne couvre pas les paquets Node du portail.
- Aucun démarrage réel du serveur empaqueté sur une machine vierge.
