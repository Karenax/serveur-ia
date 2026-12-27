# Positions des GPU — poste Fred

Relevé du 26 décembre 2026 à 22 h 51 (UTC+1), après l’ajout d’une
**AMD Radeon RX 7800 XT** et le redémarrage de Windows.

| Carte | Bus PCI | Index `nvidia-smi` | UUID | Affectation enregistrée |
|---|---:|---:|---|---|
| AMD Radeon RX 7800 XT | `0x43` (67) | — | — | Carte ajoutée ; aucune affectation dans les profils Basalt, Maya, Strata, ComfyUI et EG2 examinés |
| NVIDIA Quadro P2200 | `0x44` (68) | `0` | `GPU-97ca6406-8625-b829-b053-191c238ff046` | EG2 en float32 ; carte de vision prévue pour Maya |
| NVIDIA GeForce RTX 4080 | `0x61` (97) | `1` | `GPU-7d35736d-3ef5-1304-0e9e-1d26021be1a0` | Basalt, Maya et base Strata par UUID ; ComfyUI documenté sur cette carte |

Les bus PCI ont été relevés avec `Get-PnpDevice` (`BusNumber`, converti en
hexadécimal) et recoupés avec `nvidia-smi` pour les cartes NVIDIA. L’index
`nvidia-smi` ne numérote que les cartes NVIDIA et peut changer après une
modification matérielle ou un redémarrage : **il ne constitue pas une identité
durable**. Les profils doivent cibler l’UUID ou le bus PCI lorsque l’outil le
permet.

## Ciblage enregistré

- **Basalt** : `maintenance/basalt/basalt.json` et le profil installé dans
  `D:\Kiara\donnees-lanceur\basalt\basalt.json` portent
  `env.CUDA_VISIBLE_DEVICES = GPU-7d35736d-3ef5-1304-0e9e-1d26021be1a0`.
  Le `--gpu 0` du profil désigne la seule carte de cette vue CUDA restreinte,
  actuellement la RTX 4080 `nvidia-smi 1`, et non la Quadro `nvidia-smi 0`.
- **Strata/Qwen4** : `lanceur/base-strata.json` épingle déjà le même UUID de
  RTX 4080 dans `CUDA_VISIBLE_DEVICES`.
- **ComfyUI** : `runtimes/comfyui-0.47.0/start-kiara.py` fixe le même UUID de
  RTX 4080 ; `nvidia-smi` confirme son utilisation effective de cette carte au
  relevé.
- **EG2** : `lanceur/eg2-runtime.json` et le profil actif
  `installation-kiara/versions/4.0.77/lanceur/eg2-runtime.json` épinglent
  `GPU-97ca6406-8625-b829-b053-191c238ff046`, en float32 avec une limite de
  2 700 Mio. La ligne de commande du worker actif confirme ce ciblage. Une copie
  dans `D:\Kiara\donnees-lanceur` peut différer : l’état du moteur et le worker
  actif font foi, pas cette copie seule.

## Réalignement des autres moteurs du 26 décembre

- **Maya 1.2.33** : le profil actif et la nouvelle référence
  `maintenance/maya/maya.json` ont été alignés à 22 h 59. `gpu: [1]` et
  `vision_gpu: 0` fournissent les index entiers requis par le code, tandis que
  `env.CUDA_VISIBLE_DEVICES` fixe l’ordre physique « UUID de la RTX 4080, puis
  UUID de la Quadro P2200 ». Maya produit `--gpus 0` pour le modèle et
  `--vision-gpu 1` pour la tour de vision. Un contrôle CUDA a confirmé
  `cuda:0 = RTX 4080` et `cuda:1 = Quadro P2200`. La sauvegarde est
  `D:\Kiara\donnees-lanceur\maya-l\maya-avant-realign-gpu-20261226-225910.json`.
  Le chargement réel a réussi à 23 h 03 : prêt en 83 s, 36 tokens de validation
  et moniteur valide. La recette vision a répondu « compilation à 39 % » avec
  `reconcile: completed` ; 55 observations `nvidia-smi` ont confirmé le processus
  Maya sur la Quadro. Maya a été arrêtée proprement, puis Basalt restauré à
  23 h 07 (62,4 s, 21 tokens), avec EG2 et ComfyUI préservés.
- **Strata/Qwen4 et ComfyUI** : aucun changement nécessaire, leurs profils
  utilisaient déjà l’UUID de la RTX 4080.
- Les profils de retour Basalt 0.3.14/0.3.16 et Maya 1.2.26 ont été réalignés à
  23 h 02 et leurs manifestes ré-empreintés. Basalt utilise l’UUID de la RTX ;
  Maya 1.2.26 utilise `gpu: [1]` et l’UUID de la RTX seule, son binaire étant
  compilé pour `sm_89` uniquement. Toutes les empreintes listées ont été
  revérifiées. Les originaux portent le suffixe `.avant-gpu-20261226-230203`.
  **Leurs chargements réels restent à requalifier avant toute restauration.**
- La RX 7800 XT n’a reçu aucune affectation Kiara dans les profils examinés.

## Incident et validation Basalt du 26 décembre

À 22 h 19, Basalt 0.3.18 a refusé la Quadro `nvidia-smi 0` (`sm_61`), ce runtime
étant compilé pour `sm_89`. Après l’ajout de l’UUID RTX au profil installé, le
superviseur a été relancé à 22 h 39. Le moteur a été déclaré prêt en 64,7 s après
une génération de validation de 21 tokens. Le journal confirme
`RTX 4080 (nvidia-smi 1)` et `verify_engine_monitor.py --engine basalt` réussit.
EG2 est resté prêt sur la Quadro P2200 en float32 avec des vecteurs de 768
dimensions.
