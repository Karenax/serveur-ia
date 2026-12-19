# Mistral 5 Nano — diagnostic des performances de Maya-L, Maya-M et Unsloth

Étude sur RTX 4080 16 Gio, Threadripper PRO 3955WX 16 cœurs, 256 Gio de DDR4-2400 et Windows, avec Project Maya **1.2.26**, commit `1bce4ec`, compilé avec CUDA 12.4 pour SM89. EG2 est resté sur la Quadro P2200. Qwen a été arrêté durant les mesures GPU, puis restauré.

## 1. Conclusions démontrées

Les trois principaux facteurs ont été mesurés indépendamment.

1. **Coût de traitement IQ3_S.** À nombre d'experts, dimensions, activation et nombre de threads identiques, le kernel CPU de Maya-M prend 2,59 fois plus de temps en lecture RAM froide que celui de Maya-L et 3,18 fois plus à chaud. Sur CUDA, les opérations des experts IQ3_S passent également par des kernels distincts, plus coûteux par expert traité. Les projections denses Q8_0 de Maya-M perdent par ailleurs la fusion de six projections BF16.
2. **Résidence et réutilisation des experts.** Les poids compactés de Maya-M permettent d'installer environ deux fois plus d'experts en VRAM. Après apprentissage d'un profil d'experts, Maya-M sans MTP devient plus rapide que Maya-L sans MTP dans la campagne contrôlée. Maya-L avec MTP est cependant le meilleur profil hybride mesuré à chaud.
3. **Pression VRAM et trafic PCIe.** Augmenter la réserve du moteur de 0,7 à 2 Gio a réduit fortement l'activité PCIe excédentaire et les variations de débit. Maya-L est passée d'une médiane de 20,05 à 31,20 t/s, malgré un nombre d'experts résidents en VRAM inférieur. La mesure démontre l'effet de la marge mémoire. L'identification des migrations WDDM individuelles nécessite les compteurs ou événements du pilote.

Les premiers résultats de 28,09 t/s pour L et 9,32 t/s pour M sans MTP étaient des mesures courtes et isolées. La campagne répétée montre que ce ratio ne constitue pas un résultat reproductible indépendant du cache et de la disponibilité de VRAM.

## 2. Inventaire des poids et formats réellement chargés

Analyse intégrale des en-têtes GGUF, sans lecture des poids complets. Le [CSV par tenseur](inventaire-tensors.csv) contient les noms, formes, types et volumes. [Comparaison par signature](inventaire-comparatif.csv), [agrégation par famille](inventaire-familles.csv).

| Pack | Tenseurs | Experts routés | Autres types et volume | MTP |
|---|---:|---|---|---|
| Maya-L | 1 251 | 58 MXFP4, 49,627 Go | 1 052 BF16, 10,154 Go et 141 F32, 0,163 Go | Inclus |
| Maya-M | 1 251 | 58 IQ3_S, 40,139 Go | 247 Q8_0, 5,154 Go, 805 BF16, 0,453 Go et 141 F32, 0,163 Go | Inclus |
| Unsloth UD-Q8_K_XL | 1 048 | 56 MXFP4, 47,916 Go | 394 BF16, 9,903 Go et 598 F32, 0,187 Go | Séparé |
| Unsloth MTP Q8_0 | 29 | 2 MXFP4, 1,711 Go | 13 Q8_0, 1,794 Go et 14 F32, 0,006 Go | Drafter |

Les deux packs Maya possèdent les mêmes noms et formes de tenseurs. Le tronc comprend 40 blocs, dont 28 MoE avec 512 experts et sélection top-10. Chaque expert a deux matrices de formes 768×4 096 et 4 096×768. Les 58 tenseurs incluent les deux matrices supplémentaires de la tête MTP. Le moteur annonce la résidence des 14 336 experts du tronc.

Un expert complet occupe 3 342 336 octets en MXFP4 et 2 703 360 octets en IQ3_S. La réduction de 19,1 % en taille ne présume pas du coût de calcul. Le format MXFP4 utilise 17 octets par bloc de 32 valeurs, IQ3_S 110 octets par bloc de 256 valeurs. Unsloth conserve réellement les experts MXFP4, malgré le suffixe UD-Q8_K_XL de son fichier principal. Le moteur natif a reconnu et exécuté les deux variantes Unsloth.

## 3. Protocole reproductible et conditions de cache

Campagne principale avec 4 profils (L/M, MTP off/on), 2 états de profil d'experts, 2 états de préfixe KV et 5 prompts différents. **80 requêtes valides**, chacune de 128 identifiants de prompt et 128 tokens générés, soit 10 240 tokens générés. Les cinq premiers IDs sont distincts afin de garantir un préfixe froid. Tous les essais utilisent les mêmes hashes de prompts, mêmes paramètres `temperature=0`, `top_p=1`, `min_p=0`, `seed=42`, contexte 32 768, KV F16, 16 threads et réserve 0,7 Gio. Le profil de cache d'experts froid est neuf. Après les dix requêtes d'un premier démarrage, le moteur écrit un profil `.nc_eprof`, puis redémarre avec ce profil pour les essais chauds. Les mêmes prompts sont répétés intentionnellement. Ces résultats chauds décrivent la réutilisation d'une charge connue, et ne constituent pas une mesure de généralisation sur un corpus inédit.

En froid KV, `reused=0` pour les 40 requêtes. En chaud KV, `reused=127` pour les 40 autres. Tous les `DONE` annoncent `length` et 128 tokens. Les sorties en génération gloutonne sont généralement stables entre conditions. Deux exceptions ont été observées entre MTP et mode simple (L, mémo et M, préfixe), et une variation interne au mode M/MTP pour le préfixe. Les hashes figurent dans les données. Cela interdit de prétendre à une identité bit à bit de toutes les sorties de vérification MTP.

- [Paramètres et hashes des prompts](conditions-campagne.json)
- [80 mesures agrégées par requête](mesures-inference.jsonl)
- [Synthèse des médianes](resume-inference.csv)
- [Script de campagne natif](campagne.py)

### Débit médian de génération, tokens/s

| Profil | Experts froids, KV froid | Experts froids, KV chaud | Experts chauds, KV froid | Experts chauds, KV chaud |
|---|---:|---:|---:|---:|
| Maya-L sans MTP | 18,55 | 21,52 | 26,62 | 22,83 |
| Maya-L avec MTP | 23,45 | 23,77 | **51,86** | **50,77** |
| Maya-M sans MTP | 19,47 | 20,51 | 33,40 | 34,89 |
| Maya-M avec MTP | 18,23 | 21,80 | 32,06 | 39,30 |

Les écarts min/max demeurent significatifs avec la réserve de 0,7 Gio. Le contrôle séparé à 2 Gio est présenté plus loin. La campagne mesure le décodeur natif et neutralise la variabilité de la longueur de réponse. Le test conversationnel initial utilisait des réponses de longueur variable et des tirages à température 0,2.

Le cache de fichiers Windows n'a pas été vidé entre essais. Les états froids désignent le profil de résidence des experts et le préfixe KV, indépendamment du cache disque du système. Toutes les mesures d'inférence commencent après READY, avec zéro expert SSD dans les profils hybrides courts. Le microbenchmark RAM froid utilise une rotation de matrices préchargées en RAM plutôt qu'un chargement depuis le disque.

### Résidence, hits et occupation de VRAM

| Profil | Experts VRAM / tronc | En RAM | Hits experts froids / chauds (KV froid) | Pic VRAM médian, Mio (expert froid, KV froid) | Pic VRAM médian, Mio (expert chaud, KV chaud) |
|---|---:|---:|---:|---:|---:|
| L sans MTP | 1 678 / 14 336 | 12 658 | 12,37 % / 65,68 % | 15 995 | 16 030 |
| L avec MTP | 1 563 / 14 336 | 12 773 | 11,52 % / 62,05 % | 16 080 | 16 037 |
| M sans MTP | 3 454 / 14 336 | 10 882 | 24,65 % / 81,84 % | 16 068 | 16 019 |
| M avec MTP | 3 287 / 14 336 | 11 049 | 23,62 % / 79,51 % | 16 110 | 16 040 |

La capacité reste de 16 376 Mio, y compris les applications d'affichage. Aucun expert SSD ni staging d'experts dans la campagne courte hybride. Les hits comptent les sélections d'experts du moteur, préfill compris. Les compteurs de flux par phase comptent les experts uniques de chaque batch MoE, ce qui diffère des paires token-expert quand T > 1.

Le nombre d'experts en VRAM est identique entre premier et second démarrage : ce sont leurs **identités** qui changent. Le moteur sauvegarde les compteurs de sélection, puis classe les experts par hits descendants au chargement suivant. Références [chargement et classement](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:15403), [lecture du profil](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:18927), [sauvegarde](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:18985).

## 4. Déquantification et calcul CPU

Microbenchmark sur les matrices réelles de la couche 5, 16 threads, T=1, 10 mêmes indices experts par batch et même vecteur d'entrée. Vingt mesures internes par condition, cinq exécutions alternées par modèle. Prélecture des poids hors mesure. À chaud, les 10 experts sont répétés. À froid, les groupes parcourent 64 experts préchargés, quantité supérieure aux caches CPU.

| Mesure médiane des cinq exécutions | MXFP4 Maya-L | IQ3_S Maya-M |
|---|---:|---:|
| Temps batch 10 experts à chaud | 0,4919 ms | 1,5635 ms |
| Temps batch 10 experts en RAM froide | 0,6109 ms | 1,5843 ms |
| Temps amorti par expert, chaud | 49,2 µs | 156,4 µs |
| Temps amorti par expert, froid | 61,1 µs | 158,4 µs |
| Débit logique des poids, chaud | 63,28 Gio/s | 16,10 Gio/s |
| Débit logique des poids, froid | 50,95 Gio/s | 15,89 Gio/s |
| SIMD effectif | AVX2 INT8 (`avx2-i8`) | AVX2+FMA |
| Déquantification scalaire de référence, ligne up (768 valeurs) | 510 ns | 960 ns |
| Déquantification scalaire de référence, ligne down (4 096 valeurs) | 2 544 ns | 5 814 ns |

La déquantification optimisée est fusionnée avec le produit scalaire. Le temps par expert ci-dessus mesure la fonction réellement utilisée par le moteur, activation quantifiée et dot inclus. La sonde `dequantize_row` isolée est explicitement une référence scalaire, utile pour comparer la complexité de décodage, et ne constitue pas le temps de déquantification interne du kernel SIMD.

La sonde de streaming RAM du pool donne une médiane d'environ 60 Go/s et une plage de 50 à 69 Go/s sur les dix exécutions. MXFP4 approche cette limite en RAM froide. IQ3_S ne l'exploite qu'à une fraction de ce débit logique ; son coût est donc celui du décodage et du calcul, même quand les données sont déjà en RAM. Les débits logiques utilisent les octets complets des matrices divisés par le temps, et n'incluent pas les compteurs physiques du contrôleur mémoire.

Dans [nc_cpu_moe.cpp](E:/Maya/src/nemochonk/nc_cpu_moe.cpp:291), MXFP4 utilise un LUT de 16 valeurs AVX2 (`_mm256_shuffle_epi8`), puis les opérations entières `maddubs`/`madd` et les facteurs d'échelle. Dans [nc_cpu_iq_moe.cpp](E:/Maya/src/nemochonk/nc_cpu_iq_moe.cpp:396), `AvxIq3S::decode` constitue chacun des huit sous-groupes par des lectures du codebook de 512 entrées, des masques de signes et des multiplicateurs. Le dispatch [ligne 508](E:/Maya/src/nemochonk/nc_cpu_iq_moe.cpp:508) sélectionne `rows_avx2_t<AvxIq3S>` ; la voie scalaire en ligne 526 est un repli qui n'a pas été utilisé dans cette mesure. Le type CPU IQ est vérifié par `iq_cpu_tier_name()` ; le texte `avx2-i8` du journal du backend est celui du sélecteur MXFP4, même quand un expert IQ passe par la voie IQ.

Le backend choisit explicitement les deux fonctions en fonction du type des deux matrices, voir [nc_gpu_backend.cu ligne 22155](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:22155). Les experts MXFP4 de ce modèle sont donc exploités efficacement sur Ada grâce aux kernels CUDA et AVX2 INT8, sans Tensor Core FP4 natif.

[Données CPU](mesures-cpu.csv) · [Microbenchmark](bench_experts.cpp).

## 5. Kernels CUDA réellement exécutés

CUPTI 12.4 chargé par DLL d'injection, avec événements kernel concurrent et mémoire. Six configurations (L/M/Unsloth avec et sans MTP), deux fenêtres de décodage par configuration, 1 219 035 enregistrements collectés, aucun enregistrement perdu, alignement des horloges validé. Les temps de cette session instrumentée ne sont pas utilisés comme les mesures de vitesse de référence.

[Noms complets, nombre d'appels et durées](analyse-20261218-152356-kernels.csv) · [Catégories](analyse-20261218-152356-classes.csv) · [Fenêtres](analyse-20261218-152356-fenetres.csv) · [Copies CUDA](analyse-20261218-152356-memcpy.csv) · [Méthode](analyse-20261218-152356-lecture.txt).

| Profil sans MTP, KV chaud, experts froids | Kernel MoE up | Kernel MoE down | Durée cumulée up + down | Hits VRAM |
|---|---|---|---:|---:|
| L | `moe_up_mxfp4_grouped_dp4a_kernel` (2 688) | `moe_down_slot_mxfp4_grouped_dp4a_kernel` (2 688) | 59,92 ms | 4 662 |
| M | `moe_up_iq_grouped_dp4a_kernel<21,512>` (3 361) | `moe_down_slot_iq_grouped_dp4a_kernel<21,512>` (3 361) | 190,71 ms | 8 965 |
| Unsloth | `moe_up_mxfp4_grouped_dp4a_kernel` (2 697) | `moe_down_slot_mxfp4_grouped_dp4a_kernel` (2 697) | 59,56 ms | 4 592 |

Le type 21 est IQ3_S. `NC_IQ_DISPATCH` dans [nc_iq_gpu.cu ligne 1460](E:/Maya/src/nemochonk/gpu/nc_iq_gpu.cu:1460) instancie les kernels avec ce type et son codebook. Les traces montrent des kernels quantifiés spécialisés DP4A pour les deux voies. Aucun kernel expert générique de secours n'a été identifié dans les fenêtres mesurées. Le trafic d'activation `quant_x_q8_kernel` est une préparation INT8 des activations, distincte de la déquantification des poids. À cache KV chaud, une seule nouvelle position de préfill est nécessaire ; les hits par requête sont une approximation très proche des expert-tokens du décodage T=1.

En divisant le volume logique complet des matrices des hits VRAM par la somme des durées des kernels up/down, on obtient 260,1 Go/s pour L, 127,1 Go/s pour M et 257,7 Go/s pour Unsloth. Ce débit logique n'est pas un compteur physique DRAM : la réutilisation L2, les lignes ignorées à zéro et les optimisations de stockage modifient les lectures matérielles. Les temps cumulés des kernels peuvent également se chevaucher avec le calcul CPU.

Les traces denses montrent une seconde différence. L sans MTP utilise `gemv_bf16_fused6_2r_kernel` 8 568 fois (792,8 ms). M utilise principalement `gemm_q8_0_dp4a_tile_kernel<1>` 30 607 fois (1 006,4 ms), plus quelques projections BF16 fusionnées (4 572, 60 ms). L'optimisation [run_gdp](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:20913) fusionne les six projections uniquement si leurs types sont tous BF16 et T ≤ 8. La voie de repli quand cette condition n'est pas remplie appelle `launch_gemm_multi` puis `launch_gemm`, qui sélectionne les kernels Q8_0 DP4A spécialisés. Il s'agit d'une perte de fusion, pas d'un repli expert scalaire.

Pendant les fenêtres de préfill froid des mêmes traces de 128 tokens, les kernels experts réellement exécutés sont les variantes `moe_up_mxfp4_grouped_wmma_k64_kernel` et `moe_down_slot_mxfp4_grouped_wmma_k64_kernel` pour L et Unsloth, et `moe_up_iq_grouped_cuda_wmma_kernel<21,512>` et `moe_down_slot_iq_grouped_cuda_wmma_kernel<21,512>` pour M. Sans MTP, chaque chemin up/down apparaît 56 fois pour chaque modèle. La famille WMMA est donc bien exploitée pendant la lecture du prompt, tandis que le décodeur court utilise les variantes DP4A. [Tenseurs et kernels observés dans la fenêtre préfill](analyse-cupti-prefill-128.csv).

## 6. Débit mémoire, copies PCIe et sensibilité à la pression VRAM

Sonde CUDA indépendante, 256 Mio de payload, 8 copies par mesure, cinq mesures. RTX 4080 libérée, PCIe Gen4 ×16.

| Direction | Débit utile mesuré |
|---|---:|
| Hôte → GPU (buffer pinned) | 26,71 Go/s |
| GPU → hôte | 22,57 Go/s |
| GPU → GPU (payload) | 302,72 Go/s |
| GPU → GPU (lecture + écriture VRAM) | 605,45 Go/s |

[Mesures de la sonde](mesures-bande-passante-cuda.txt) · [Source de la sonde](bande_passante_cuda.cu).

Dans les traces de décodage hybrides sans MTP, les copies explicites HtoD et DtoH sont respectivement d'environ 0,085 Mo/token et 1,04 Mo/token pour L, M et U. Le retour des logits (262 144 floats) est déjà d'environ 1,05 Mo/token. Le journal de flux indique `staged_exps=0` pendant les prompts courts ; les matrices hors VRAM sont traitées dans la RAM par le CPU. NVML (échantillonné toutes les 100 ms avec appel réel plus lent, couverture médiane ~58 %) permet en complément une estimation du trafic PCIe agrégé de la carte. CUPTI ne recense pas les accès GPU aux buffers host-mapped en tant que copies, ni toutes les migrations de mémoire pilotées par WDDM.

### Intervention sur la réserve VRAM

Même modèle et paramètres de génération, cache experts froid, 5 prompts × 2 états KV, réserve passée de 0,7 Gio à 2 Gio.

| Profil et réserve | Médiane t/s | Étendue t/s | Experts VRAM | Pic VRAM médian | PCIe RX / TX estimé, Mo/token |
|---|---:|---:|---:|---:|---:|
| L, 0,7 Gio | 20,05 | 9,42–28,92 | 1 678 | 15 992 Mio | 49,28 / 70,35 |
| L, 2 Gio | **31,20** | **30,21–31,73** | 1 261 | 14 886 Mio | 2,18 / 2,73 |
| M, 0,7 Gio | 19,99 | 14,41–22,17 | 3 454 | 16 044 Mio | 19,63 / 38,35 |
| M, 2 Gio | 22,22 | 17,78–23,05 | 2 938 | 15 289 Mio | 3,74 / 3,08 |

La réduction de la saturation de VRAM est associée à un très fort recul du trafic PCIe résiduel et de la dispersion, en dépit d'une baisse du nombre d'experts résidents. L'occupation GPU de départ a aussi varié de quelques centaines de Mio entre les deux fenêtres (bureau Windows). L'essai démontre donc l'effet de disposer d'une marge réelle, et non une valeur universelle de réserve. Le trafic supplémentaire est compatible avec la résidence WDDM et les accès mappés ; aucun événement de migration individuel n'a été instrumenté pour attribuer chaque octet à une cause précise.

[Mesures réserve 2 Gio](mesures-reserve-2g.jsonl) · [Résumé](resume-reserve-2g.csv).

### Compteurs matériels

Nsight Compute 2024.1.1 est disponible, mais sa sonde CUDA renvoie `ERR_NVGPUCTRPERM` pour les métriques `dram__bytes_read.sum`, `dram__bytes_write.sum` et `gpu__time_duration.sum`. Le réglage du panneau NVIDIA n'a pas été confirmé. Les octets de DRAM physiques par kernel restent donc à mesurer. La sonde DtoD et les débits logiques ci-dessus sont des mesures distinctes et ne doivent pas être présentées comme des compteurs matériels par kernel.

La procédure officielle explique l'autorisation via le panneau NVIDIA ou l'exécution élevée du profileur. Le dernier contrôle d'accès après les essais échoue toujours. [Documentation NVIDIA](https://developer.nvidia.com/ERR_NVGPUCTRPERM).

## 7. MTP et coût de vérification

Les lignes STAT du protocole natif contiennent les temps de proposition et de vérification depuis la dernière ligne. Les agrégations portent sur les 128 tokens de chaque requête, donc sur un multiple de l'intervalle de huit tokens. Source [nc_draft.cpp 1215](E:/Maya/src/nemochonk/nc_draft.cpp:1215), [temps de proposition](E:/Maya/src/nemochonk/nc_draft.cpp:1439) et [temps de vérification](E:/Maya/src/nemochonk/nc_draft.cpp:1788).

| Profil MTP (KV chaud, 5 prompts) | Cache experts | Proposés / acceptés | Acceptation | Proposition ms/token final | Vérification ms/token final | Débit médian |
|---|---|---:|---:|---:|---:|---:|
| L | froid | 150 / 135 | 90,00 % | 5,749 | 37,231 | 23,77 t/s |
| L | chaud | 308 / 283 | 91,88 % | 2,277 | 16,242 | 50,77 t/s |
| M | froid | 189 / 171 | 90,48 % | 4,155 | 64,670 | 21,80 t/s |
| M | chaud | 205 / 177 | 86,34 % | 1,687 | 26,396 | 39,30 t/s |

Ces prompts artificiels de longueur fixe, à température zéro, ont une acceptation plus élevée que les réponses de conversation initiales. Le gain de MTP n'est donc pas constant : il dépend du taux d'acceptation, de la fenêtre effective, du coût de proposition, du calcul groupé de vérification, du cache d'experts et de la pression mémoire. La vérification inclut l'append du modèle principal. `draft_ms` inclut la production des propositions ; elle n'est pas le coût de vérification.

## 8. Optimisation expérimentale de Maya-M et effet sur le préfill

Nous avons isolé le calcul des experts sur CPU de la promotion dynamique de leur cache. Les profils suivants utilisent 2 Gio de réserve et les cinq prompts de 128 tokens, avec cache experts initial froid. Les sorties sont **mesurées** ; le paramètre n'a pas été enregistré dans le profil Kiara de production.

| Maya-M | Décode médian KV froid | Décode médian KV chaud | Préfill froid 128 tokens (médiane) |
|---|---:|---:|---:|
| Hybride CPU/GPU, sans MTP | 22,06 t/s | 22,45 t/s | 1,45 s |
| GPU, cache promotion désactivé | 23,15 t/s | 23,27 t/s | 7,37 s |
| GPU, cache promotion activé | **43,77 t/s** | **51,33 t/s** | 5,95 s |
| GPU, cache promotion et MTP | 40,95 t/s | 46,06 t/s | 6,80 s |

Le réglage `MAYA_NC_CPU_MOE=0` ne change pas seulement la répartition des calculs. Le code [ligne 16489](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:16489) conditionne `promote_enabled_` à l'absence de CPU MoE, et autorise la promotion des experts RAM dans le cache GPU lorsque `MAYA_NC_EXP_PROMOTE` n'est pas à zéro. En le désactivant explicitement, le débit retombe à ~23 t/s et la réception PCIe sature à environ 26 Go/s, ce qui correspond à la sonde PCIe indépendante. Avec promotion, les hits GPU à KV chaud atteignent 86,7 %, réduisant fortement les transferts. Le MTP de cette configuration devient presque inactif par politique adaptative (23 propositions sur 640 tokens KV froid, aucune à KV chaud). La comparaison montre que la promotion dynamique est l'optimisation décisive dans cette configuration, et non le simple fait de déplacer les experts sur GPU.

Une trace CUPTI supplémentaire du mode GPU avec promotion confirme les copies de poids dans le hot-cache. Sur le même prompt, première génération : 46,44 Mo HtoD et 47,47 Mo DtoH explicites par token. Après répétition du prompt : 13,53 Mo HtoD et 14,54 Mo DtoH par token. Les débits sur la durée effective des copies HtoD de 25,6 à 25,7 Go/s correspondent à la sonde de liaison. Le moteur a achevé les deux requêtes et produit 296 780 enregistrements sans perte. Le fichier eprof n'a cependant pas été écrit au QUIT de cette session ; les marqueurs horodatés et les lignes du journal moteur ont permis de reconstituer uniquement les fenêtres vérifiables. [Fenêtres reconstituées](mesures-cupti-experts-gpu-reconstitue.jsonl) · [Kernels](analyse-20261218-154517-kernels.csv) · [Copies CUDA](analyse-20261218-154517-memcpy.csv).

[Experts GPU](mesures-experts-gpu.jsonl) · [Promotion désactivée](mesures-gpu-sans-promotion.jsonl) · [GPU et MTP](mesures-gpu-mtp.jsonl).

## 9. Préfill long : documents de 2K et 8K

Entrées distinctes de 2 048 (cinq documents) et 8 192 tokens (deux documents) issues de documentation Maya publique et de requêtes synthétiques. Génération fixée à 32 tokens, contexte 32K, réserve 2 Gio, mêmes hashes entre profils. Le cache KV froid réutilise zéro token ; le cache chaud réutilise 2 047 ou 8 191 IDs. Les vitesses suivantes sont les médianes **à froid**, pour les nouveaux tokens du document. La lecture d'un préfixe déjà en cache est mesurée séparément. Les résultats incluent la totalité du préfill et pas seulement un kernel GPU.

| Profil | 2 048 tokens, t/s | Temps de préfill 2K | 8 192 tokens, t/s | Temps de préfill 8K |
|---|---:|---:|---:|---:|
| Maya-L sans MTP | **382,26** | 5,36 s | **730,04** | 11,22 s |
| Maya-L avec MTP | 350,88 | 5,84 s | 694,49 | 11,80 s |
| Maya-M sans MTP | 286,08 | 7,16 s | 519,27 | 15,84 s |
| Maya-M avec MTP | 259,84 | 7,88 s | 530,12 | 15,46 s |

[Mesures préfill L/M](mesures-prefill-LM.jsonl) · [Résumé préfill L/M](resume-prefill-LM.csv) · [Conditions](conditions-prefill-LM.json) · [Script de préfill](prefills.py).

Les mêmes sept documents et le même nombre de tokens ont été rejoués avec Unsloth et le mode GPU avec promotion de Maya-M, sans MTP.

| Profil supplémentaire | 2 048 tokens, t/s | Temps de préfill 2K | 8 192 tokens, t/s | Temps de préfill 8K |
|---|---:|---:|---:|---:|
| Unsloth MXFP4 | 380,45 | 5,38 s | 703,93 | 11,64 s |
| Maya-M, experts GPU et promotion | **34,44** | 59,46 s | **80,17** | 102,18 s |

Le mode GPU intégral de Maya-M dégrade donc le débit de préfill froid d'environ 8,3 fois en 2K et 6,5 fois en 8K par rapport à Maya-M hybride. Les quatorze requêtes de ce mode ont terminé avec les longueurs et réutilisations attendues. La vérification finale du fichier eprof a échoué car le moteur n'a pas produit ce fichier ; le collecteur n'a pas conservé les compteurs NVML de cette phase. Les mesures de temps de chaque requête ont été récupérées dans le journal natif, sans reconstruction de télémétrie inexistante. Le journal est conservé comme preuve de ce diagnostic. [Unsloth, données par requête](mesures-prefill-Unsloth.jsonl) · [M-GPU, données directes du journal](mesures-prefill-M-GPU.csv) · Journal `preuve-prefill-M-GPU.log`, exclu du versionnement par la règle `*.log` et conservé localement · [Configuration](config-prefill-M-GPU.json).

Le moteur hybride possède déjà une voie préfill différente du décodeur. À T ≥ 128, il peut transférer en double tampon les experts lourds vers des kernels GPU WMMA, en parallèle du calcul en RAM. Voir [nc_gpu_backend.cu 17544](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:17544), [sélection des experts à transférer](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:22459), [calibrage CPU/GPU observé](E:/Maya/src/nemochonk/gpu/nc_gpu_backend.cu:22844). Les compteurs effectifs des essais longs montrent 58 678 experts staged pour L sans MTP et 109 135 pour M sans MTP ; le chemin hybride est donc effectivement actif et contribue au débit de lecture.

### Validation combinée du profil équilibré

Maya-L hybride, MTP actif, réserve de 2 Gio, profil d'experts préalablement entraîné sur les sept documents de la campagne longue. Deux des documents exacts sont rejoués (2K et 8K), cette fois avec **128 tokens générés** pour mesurer lecture et génération dans la même requête.

| Document | Préfill froid | Génération après préfill froid | Génération avec KV chaud |
|---|---:|---:|---:|
| 2 048 tokens | 377,12 t/s | 44,82 t/s | 44,37 t/s |
| 8 192 tokens | 736,64 t/s | 40,75 t/s | 40,90 t/s |

L'essai confirme que le profil L/MTP hybride peut conserver un préfill élevé tout en atteignant plus de 40 t/s en génération sur ces deux documents à cache d'experts chaud. Il constitue la combinaison la mieux équilibrée parmi les profils contrôlés sur ce poste ; les valeurs représentent ces deux documents et non un minimum garanti pour toutes les conversations. [Mesures combinées](mesures-prefill-combine.jsonl) · [Résumé](resume-prefill-combine.csv).

## 10. Cibles d'optimisation transposables

1. **Unsloth** : les experts sont déjà MXFP4 et empruntent les mêmes kernels et le même chemin CPU que Maya-L. La politique de réserve VRAM et les profils d'experts se transposent directement. Son MTP Q8_0 demande un fichier séparé et ses poids denses diffèrent du tronc, à qualifier indépendamment.
2. **Maya-M, experts IQ3_S** : conserver le format et améliorer `AvxIq3S::decode` (lecture du codebook, empaquetage des signes/échelles, dot INT8), en prenant le kernel MXFP4 comme référence d'organisation des boucles et de scheduling. Un réarrangement réversible des poids IQ3_S au chargement, par exemple codebook pré-déplié et échelles séparées, pourrait supprimer des opérations redondantes. Il faut mesurer le compromis débit RAM contre volume déplié, puis vérifier les logits et la qualité. L'écart de temps des kernels réels est démontré ; l'amélioration de cette nouvelle représentation reste à implémenter et mesurer.
3. **Projections denses Q8_0** : la fusion BF16 des six projections GDP dans Maya-L est un exemple concret à adapter à Q8_0, avec quantification de l'activation partagée, regroupement des projections et réutilisation des buffers. Le coût des lancements séparés est observable dans CUPTI. La fusion Q8_0 proposée doit préserver les résultats numériques.
4. **Préfill et génération** : le cache dynamique GPU démontre son intérêt pour Maya-M en génération, tandis que le mode hybride existant préserve la lecture. Il faut découpler le choix du calcul CPU/GPU de la promotion d'experts, distinguer la lecture par grand batch et les petits batches de décodage/vérification, puis garantir la cohérence des tables `exp_tier` et des pointeurs de poids RAM/VRAM quand les experts changent de tier. Le paramètre actuel `cpu_moe_` conditionne globalement `promote_enabled_` ; le simple passage à `MAYA_NC_CPU_MOE=0` ne fournit donc pas un mode hybride optimal.

Les changements proposés sont des pistes techniques identifiées dans le code, pas des correctifs déjà développés. Une qualification doit mesurer les logits, le taux d'acceptation spéculative, le débit de préfill 2K et 8K, le débit de génération fixe et le débit à cache expert froid et chaud, avec la même réserve VRAM.
