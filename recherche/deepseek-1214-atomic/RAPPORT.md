# DeepSeek V4.1 Flash 1214 sur RTX 4080

**État des mesures** — Qualification terminée.
374 requêtes Atomic enregistrées dans cette campagne, échauffements compris. Le fichier historique conserve séparément 26 mesures du fil précédent.

## Réglage conseillé sur ce poste

Le meilleur débit équilibré confirmé est celui du profil `vram0.5+cpu12+eg32`. Sur cette machine, le réglage combine 12 threads de calcul, 32 lecteurs Engram, DSpark compact et une fraction de 0,5 du budget VRAM disponible pour les experts. Le tableau compare les mêmes trois prompts et trois répétitions par profil.

| Prompt | Référence 8 threads | Profil retenu | Gain de la médiane | Après rechargement du profil retenu |
|---|---:|---:|---:|---:|
| chat | 13.3 t/s | 15.1 t/s | +13.5 % | 14.1 t/s |
| code | 18.3 t/s | 20.0 t/s | +9.3 % | 19.2 t/s |
| raisonnement | 14.5 t/s | 16.3 t/s | +12.4 % | 15.1 t/s |

La première répétition de code du profil retenu est descendue à 10,2 tokens/s lors de la confirmation. La médiane décrit les passages typiques de ce lot. Le nouveau chargement donne une mesure indépendante de cette variabilité.

À 30 000 tokens, le premier token arrive en 23.8 s en médiane avec le cache de contexte vide, puis en 4.3 s après prolongation du document (29488 tokens réutilisés). Les caches des fichiers et des experts peuvent être chauds.

**Évolution matérielle.** Je conserverais la RTX 4080 et ce profil logiciel pour DeepSeek. Le trafic PCIe déjà mesuré, le faible nombre d’experts résidents et les résultats du mode CPU rendent une hausse du nombre de threads insuffisante. Pour un achat destiné au débit de DeepSeek, je privilégierais un GPU pris en charge avec davantage de VRAM et une liaison large. Les chiffres disponibles ne justifient pas un achat de V100 ou de 5060 Ti pour accélérer ce modèle sur cette carte mère. Pour deux modèles simultanés, une carte dédiée à chacun répond à un autre besoin. [Scénarios et limites par matériel](MATERIEL-ET-MOTEURS.md)


## Génération avec DSpark compact

Chaque cellule du criblage représente un seul appel, à température zéro, graine 17 et plafond de 192 tokens. Les mêmes trois prompts sont employés pour chaque réglage. Le nombre de threads indiqué est celui demandé au moteur. Les contrôles de confirmation figurent plus bas lorsqu’ils sont disponibles.

| Threads demandés | Chat (t/s) | Code (t/s) | Raisonnement (t/s) |
|---:|---:|---:|---:|
| 2 | 8.0 | 10.2 | 7.7 |
| 4 | 8.1 | 13.7 | 11.0 |
| 6 | 11.3 | 15.9 | 12.9 |
| 8 | 12.6 | 16.5 | 13.9 |
| 10 | 13.0 | 16.5 | 11.2 |
| 12 | 14.5 | 19.5 | 16.4 |
| 14 | 13.6 | 18.0 | 14.6 |
| 16 | 13.2 | 16.1 | 14.0 |
| 20 | 10.1 | 12.4 | 10.9 |
| 24 | 10.3 | 12.1 | 11.2 |
| 28 | 10.5 | 12.2 | 12.1 |
| 32 | 7.0 | 11.7 | 10.9 |

![Débit individuel par prompt](threads.png)

## Comparaisons répétées

| Profil | Série | Prompt | Répétitions | Médiane (t/s) | Min–max | Écart-type | TTFT médian (s) |
|---|---|---|---:|---:|---:|---:|---:|
| eg1 | prefill | prefill-2048-first | 3 | 14.5 | 13.7–15.9 | 0.909 | 6.047 |
| eg1 | prefill | prefill-2048-prefix | 3 | 14.3 | 13.3–15.5 | 0.899 | 24.515 |
| eg8 | prefill | prefill-2048-first | 3 | 13.6 | 12.1–15.5 | 1.391 | 6.0 |
| eg8 | prefill | prefill-2048-prefix | 3 | 14.4 | 13.8–16.2 | 1.02 | 24.953 |
| eg32 | prefill | prefill-2048-first | 3 | 15.0 | 12.7–16.8 | 1.678 | 5.969 |
| eg32 | prefill | prefill-2048-prefix | 3 | 13.8 | 13.2–14.9 | 0.704 | 24.687 |
| cpu8 | prefill | prefill-2048-first | 3 | 13.8 | 12.2–14.6 | 0.998 | 5.953 |
| cpu8 | prefill | prefill-2048-prefix | 3 | 13.8 | 12.7–15.0 | 0.939 | 24.688 |
| cpu8 | confirmation | chat | 3 | 13.3 | 12.7–13.7 | 0.411 | 1.625 |
| cpu8 | confirmation | code | 3 | 18.3 | 18.1–18.4 | 0.125 | 1.844 |
| cpu8 | confirmation | raisonnement | 3 | 14.5 | 14.5–16.9 | 1.131 | 2.719 |
| vram0.5 | confirmation | chat | 3 | 13.0 | 10.2–14.1 | 1.642 | 1.609 |
| vram0.5 | confirmation | code | 3 | 18.7 | 18.6–19.2 | 0.262 | 1.812 |
| vram0.5 | confirmation | raisonnement | 3 | 15.6 | 14.2–16.1 | 0.804 | 2.719 |
| cpu12 | confirmation | chat | 3 | 13.4 | 13.0–13.5 | 0.216 | 1.547 |
| cpu12 | confirmation | code | 3 | 17.3 | 17.2–17.4 | 0.082 | 1.719 |
| cpu12 | confirmation | raisonnement | 3 | 14.6 | 14.4–14.7 | 0.125 | 2.641 |
| vram0.5+cpu12+eg32 | confirmation | chat | 3 | 15.1 | 10.0–15.5 | 2.504 | 1.453 |
| vram0.5+cpu12+eg32 | confirmation | code | 3 | 20.0 | 10.2–20.2 | 4.668 | 1.703 |
| vram0.5+cpu12+eg32 | confirmation | raisonnement | 3 | 16.3 | 15.8–16.7 | 0.368 | 2.468 |
| vram0.5+cpu12+eg32 | holdout | chat | 3 | 13.7 | 13.4–15.3 | 0.834 | 1.094 |
| vram0.5+cpu12+eg32 | holdout | code | 3 | 18.5 | 18.4–18.8 | 0.17 | 1.079 |
| vram0.5+cpu12+eg32 | holdout | raisonnement | 3 | 17.8 | 17.0–18.1 | 0.464 | 3.281 |
| vram0.5+cpu12+eg32 | instrumentation-False | chat | 3 | 15.6 | 15.3–16.0 | 0.287 | 0.187 |
| vram0.5+cpu12+eg32 | instrumentation-True | chat | 3 | 15.9 | 15.3–16.6 | 0.531 | 0.141 |
| vram0.5+cpu12+eg32 | cumul-0.35 | chat | 3 | 16.9 | 16.4–17.1 | 0.294 | 1.375 |
| vram0.5+cpu12+eg32 | cumul-0.35 | code | 3 | 19.3 | 18.5–19.3 | 0.377 | 1.563 |
| vram0.5+cpu12+eg32 | cumul-0.35 | raisonnement | 3 | 17.2 | 17.1–17.5 | 0.17 | 2.422 |
| vram0.5+cpu12+eg32 | cumul-0.5 | chat | 3 | 17.1 | 16.5–17.1 | 0.283 | 1.406 |
| vram0.5+cpu12+eg32 | cumul-0.5 | code | 3 | 19.8 | 19.3–19.8 | 0.236 | 1.625 |
| vram0.5+cpu12+eg32 | cumul-0.5 | raisonnement | 3 | 17.9 | 17.2–18.1 | 0.386 | 2.375 |
| vram0.5+cpu12+eg32 | cumul-0.65 | chat | 3 | 15.6 | 15.1–15.7 | 0.262 | 1.406 |
| vram0.5+cpu12+eg32 | cumul-0.65 | code | 3 | 19.9 | 19.3–19.9 | 0.283 | 1.625 |
| vram0.5+cpu12+eg32 | cumul-0.65 | raisonnement | 3 | 17.0 | 16.9–17.8 | 0.403 | 2.375 |
| vram0.5+cpu12+eg32 | prefill | prefill-128-first | 3 | 14.1 | 9.0–15.5 | 2.793 | 5.266 |
| vram0.5+cpu12+eg32 | prefill | prefill-128-prefix | 3 | 15.2 | 13.0–16.9 | 1.597 | 5.484 |
| vram0.5+cpu12+eg32 | prefill | prefill-512-first | 3 | 16.1 | 14.4–17.6 | 1.307 | 20.547 |
| vram0.5+cpu12+eg32 | prefill | prefill-512-prefix | 3 | 17.2 | 16.3–17.5 | 0.51 | 20.938 |
| vram0.5+cpu12+eg32 | prefill | prefill-1024-first | 3 | 17.4 | 17.0–17.6 | 0.249 | 4.625 |
| vram0.5+cpu12+eg32 | prefill | prefill-1024-prefix | 3 | 16.9 | 16.4–18.1 | 0.713 | 4.562 |
| vram0.5+cpu12+eg32 | prefill | prefill-2048-first | 3 | 17.0 | 16.9–18.5 | 0.732 | 5.985 |
| vram0.5+cpu12+eg32 | prefill | prefill-2048-prefix | 3 | 16.0 | 15.7–16.0 | 0.141 | 3.907 |
| vram0.5+cpu12+eg32 | prefill | prefill-4096-first | 3 | 16.2 | 14.5–16.2 | 0.801 | 7.687 |
| vram0.5+cpu12+eg32 | prefill | prefill-4096-prefix | 3 | 14.6 | 14.6–17.0 | 1.131 | 4.125 |
| vram0.5+cpu12+eg32 | prefill | prefill-8192-first | 3 | 17.3 | 15.4–18.4 | 1.239 | 8.734 |
| vram0.5+cpu12+eg32 | prefill | prefill-8192-prefix | 3 | 16.6 | 14.8–16.9 | 0.927 | 4.14 |
| vram0.5+cpu12+eg32 | prefill | prefill-16384-first | 3 | 17.2 | 14.6–19.3 | 1.922 | 13.875 |
| vram0.5+cpu12+eg32 | prefill | prefill-16384-prefix | 3 | 15.9 | 15.4–16.4 | 0.408 | 3.891 |
| vram0.5+cpu12+eg32 | prefill | prefill-30000-first | 3 | 15.4 | 14.6–16.5 | 0.779 | 23.797 |
| vram0.5+cpu12+eg32 | prefill | prefill-30000-prefix | 3 | 16.7 | 15.6–17.3 | 0.704 | 4.328 |
| none | holdout | chat | 3 | 15.3 | 13.0–16.4 | 1.417 | 0.938 |
| none | holdout | code | 3 | 14.3 | 11.8–15.3 | 1.472 | 1.015 |
| none | holdout | raisonnement | 3 | 17.7 | 16.6–18.6 | 0.818 | 3.016 |
| vram0.5+cpu12+eg32 | stabilite | chat | 3 | 14.1 | 14.1–16.9 | 1.32 | 1.453 |
| vram0.5+cpu12+eg32 | stabilite | code | 3 | 19.2 | 18.1–19.2 | 0.519 | 1.625 |
| vram0.5+cpu12+eg32 | stabilite | raisonnement | 3 | 15.1 | 14.7–15.9 | 0.499 | 2.391 |
| none+vram0.5+cpu12+eg32 | holdout | chat | 3 | 14.4 | 13.1–14.4 | 0.613 | 0.922 |
| none+vram0.5+cpu12+eg32 | holdout | code | 3 | 12.9 | 12.3–14.5 | 0.929 | 1.0 |
| none+vram0.5+cpu12+eg32 | holdout | raisonnement | 3 | 16.2 | 15.1–17.5 | 0.981 | 2.875 |
| vram0.5+cpu12+eg32+tail64 | prefill | prefill-2048-first | 3 | 15.7 | 13.2–16.2 | 1.312 | 6.157 |
| vram0.5+cpu12+eg32+tail64 | prefill | prefill-2048-prefix | 3 | 15.1 | 14.3–15.4 | 0.464 | 3.156 |
| cpu-lane | repartition | chat | 3 | 7.2 | 6.5–7.2 | 0.33 | 3.328 |
| cpu-lane | repartition | code | 3 | 8.0 | 7.9–8.1 | 0.082 | 3.156 |
| cpu-lane | repartition | raisonnement | 3 | 7.6 | 7.6–7.7 | 0.047 | 5.859 |
| mapped64 | memoire | chat | 3 | 7.3 | 7.1–9.2 | 0.946 | 2.468 |
| mapped64 | memoire | code | 3 | 10.1 | 9.6–10.4 | 0.33 | 3.0 |
| mapped64 | memoire | raisonnement | 3 | 8.8 | 6.1–9.7 | 1.53 | 4.609 |
| cache1024 | prefill | prefill-2048-first | 3 | 14.3 | 11.2–16.9 | 2.33 | 6.109 |
| cache1024 | prefill | prefill-2048-prefix | 3 | 14.6 | 13.6–16.0 | 0.984 | 25.125 |
| split-moitie-8 | repartition | chat | 3 | 8.2 | 8.2–8.2 | 0.0 | 3.282 |
| split-moitie-8 | repartition | code | 3 | 8.0 | 8.0–8.1 | 0.047 | 3.203 |
| split-moitie-8 | repartition | raisonnement | 3 | 8.2 | 8.1–8.2 | 0.047 | 5.953 |
| split-tout-8 | repartition | chat | 3 | 7.3 | 7.2–7.3 | 0.047 | 3.328 |
| split-tout-8 | repartition | code | 3 | 7.8 | 7.7–8.0 | 0.125 | 3.156 |
| split-tout-8 | repartition | raisonnement | 3 | 7.8 | 7.4–7.8 | 0.189 | 5.954 |

## Interprétation et limites

Au premier passage à huit threads, la RTX 4080 recevait environ 22,7 Go/s en chat et 26,95 Go/s en code pendant le décodage. La voie CPU, la vérification DSpark et les transferts s’exécutent en partie simultanément. Une utilisation GPU proche de 100 % ne permet pas de déduire le taux d’occupation arithmétique des SM. Les compteurs de temps de la mémoire GPU indiquent des périodes d’activité. Ils ne mesurent pas les octets de VRAM lus par les kernels.

La ligne de fin du serveur nommée « expert cache hit » agrège dans ce worker les routes hors voie CPU, ce qui inclut des experts transférés. Le compteur interne STAT vram_hit calcule séparément les routes résidentes en retirant aussi les routes de la voie PCIe. Les compteurs cpu et pcie de STAT sont normalisés par token interne traité, ce qui diffère d’un token émis après acceptation DSpark.

L’essai code à deux threads a coïncidé avec une inspection des métadonnées par llama.cpp. Il figure dans les mesures brutes et est exclu des tableaux comparatifs. Les autres moteurs doivent être mesurés dans une fenêtre séparée. Les variations de VRAM libre au chargement affectent le placement. Le criblage conserve la calibration de transfert du moteur entre les lancements. Les confirmations la désactivent pour repartir de conditions connues.

Les réponses du criblage peuvent atteindre le plafond de génération. Le contrôle qualité doit porter sur les sorties complètes du lot réservé et sur les divergences avec le modèle cible. Les prompts dits de raisonnement du criblage posent un problème d’ordonnancement avec le mode de réflexion désactivé. Le lot réservé active également le mode de réflexion pour son problème de calcul.

## Reproduction et données

Depuis le dossier de l’étude avec le Python de E:/Maya/.venv, exécuter `python -B campagne.py cpu8 confirmation` pour trois passages par prompt ou `python -B campagne.py cpu8 prefill=512,2048` pour les préfixes froids puis prolongés. Les services locaux et les poids indiqués dans le profil initial sont nécessaires. Le script suspend temporairement Qwen via le lanceur et le recharge en sortie. `analyse.py` produit le CSV. `graphique.ps1` produit la courbe.

[Source et réglages du moteur](MOTEUR.md) · [Autres moteurs et matériel](MATERIEL-ET-MOTEURS.md) · [Mesures par requête](mesures.jsonl) · [Comparatif CSV](comparatif.csv) · [Compteurs internes horodatés](telemetrie.jsonl) · [Placement des experts](placement.jsonl) · [Topologie CPU](topologie.json) · [Mesures antérieures](historique.jsonl)

## Répartition et bus PCIe

| Profil, prompt de code | Débit (t/s) | Entrant (Go/s) | Sortant (Go/s) | Go entrants par token | W GPU |
|---|---:|---:|---:|---:|---:|
| cpu8 (screen) | 16.5 | 26.948 | 3.376 | 1.63 | 98.641 |
| cpu4 (screen) | 13.7 | 23.838 | 3.05 | 1.74 | 93.799 |
| cpu6 (screen) | 15.9 | 27.086 | 3.484 | 1.70 | 98.099 |
| cpu10 (screen) | 16.5 | 28.582 | 3.691 | 1.73 | 93.28 |
| cpu12 (screen) | 19.5 | 27.13 | 3.221 | 1.39 | 100.338 |
| cpu14 (screen) | 18.0 | 26.989 | 3.429 | 1.50 | 97.748 |
| cpu16 (screen) | 16.1 | 19.095 | 2.618 | 1.19 | 92.562 |
| cpu20 (screen) | 12.4 | 8.998 | 1.095 | 0.73 | 83.003 |
| cpu24 (screen) | 12.1 | 8.707 | 0.933 | 0.72 | 82.172 |
| cpu28 (screen) | 12.2 | 5.053 | 0.699 | 0.41 | 82.082 |
| cpu32 (screen) | 11.7 | 6.074 | 0.866 | 0.52 | 81.184 |
| eg1 (screen) | 17.4 | 27.928 | 3.091 | 1.61 | 94.995 |
| eg2 (screen) | 18.4 | 28.656 | 3.441 | 1.56 | 98.79 |
| eg4 (screen) | 18.4 | 31.74 | 3.689 | 1.73 | 98.962 |
| eg8 (screen) | 17.0 | 25.021 | 2.947 | 1.47 | 96.184 |
| eg16 (screen) | 18.4 | 30.563 | 3.284 | 1.66 | 98.944 |
| eg32 (screen) | 18.3 | 27.091 | 3.193 | 1.48 | 98.825 |
| no-stream (screen) | 8.0 | 0.103 | 0.059 | 0.01 | 74.206 |
| cache0 (screen) | 18.1 | 29.005 | 3.498 | 1.60 | 99.143 |
| vram0.5 (screen) | 18.6 | 31.316 | 3.583 | 1.68 | 100.14 |
| adaptive8 (screen) | 17.7 | 26.58 | 3.261 | 1.50 | 97.902 |
| full8 (screen) | 17.7 | 27.062 | 3.501 | 1.53 | 97.641 |
| none (screen) | 10.1 | 7.365 | 0.947 | 0.73 | 89.519 |
| cpu2 (screen) | 10.2 | 20.32 | 2.372 | 1.99 | 86.468 |
| smt20 (screen) | 17.7 | 25.19 | 3.286 | 1.42 | 96.726 |
| smt24 (screen) | 14.7 | 18.826 | 2.654 | 1.28 | 91.308 |
| smt28 (screen) | 14.9 | 25.069 | 3.256 | 1.68 | 94.438 |
| smt32 (screen) | 12.6 | 20.023 | 2.713 | 1.59 | 89.825 |
| spread (screen) | 12.8 | 20.104 | 2.674 | 1.57 | 84.873 |
| cpu8 (confirmation) | 18.3 | 25.813 | 3.23 | 1.41 | 99.19 |
| vram0.5 (confirmation) | 18.7 | 29.769 | 3.654 | 1.59 | 100.837 |
| cpu12 (confirmation) | 17.3 | 22.749 | 2.936 | 1.31 | 95.844 |
| cpu-lane (screen) | 7.3 | 0.095 | 0.041 | 0.01 | 73.725 |
| vram0.5+cpu12+eg32 (confirmation) | 20.0 | 29.836 | 3.5 | 1.49 | 101.823 |
| cpu-lane (repartition) | 8.0 | 0.098 | 0.043 | 0.01 | 74.439 |
| split-moitie-8 (repartition) | 8.0 | 0.111 | 0.048 | 0.01 | 74.278 |
| split-tout-8 (repartition) | 7.8 | 0.603 | 0.115 | 0.08 | 74.681 |

Les échantillons NVML commencent après le premier fragment de sortie, avec 250 ms de marge. Le calcul du trafic entrant par token divise le débit échantillonné de l’ensemble du périphérique par le débit de génération. Le relevé à huit threads, DSpark compact, estime environ 1,63 Go par token sur le code. L’arrêt de la voie de transfert porte le temps par token de 60,6 à 125 ms et laisse environ 0,10 Go/s de trafic entrant. Le coût inclut le changement de placement induit par la désactivation de cette voie.

Le passage à 12 threads sur le code consomme environ 1,39 Go reçus par token, soit 27,13 Go/s à 19,5 tokens/s. Si le volume par token restait identique, la capacité théorique unidirectionnelle du PCIe 4.0 ×16 limiterait le débit à environ 22,6 tokens/s même avec un CPU plus rapide. Une plus grande VRAM ou une voie CPU plus performante peut modifier ce volume, d’où l’intérêt de comparer les routes plutôt que de multiplier le débit par le nombre de cœurs.

Le compteur CPU de Windows est global pour le système dans les échantillons par processeur logique. Le compteur processus est exprimé sur une base de 100 % par processeur logique. La puissance mesurée correspond au GPU seul. Aucun compteur matériel de puissance CPU, de trafic DDR par canal ou d’occupation des unités arithmétiques par kernel n’a été validé sur ce poste.

## Bande passante RAM utile

| Threads | Triade médiane (Go/s), après échauffement |
|---:|---:|
| 1 | 13.96 |
| 4 | 40.73 |
| 8 | 39.83 |
| 16 | 72.50 |
| 32 | 61.23 |

Ces mesures de la triade, réalisées hors inférence Atomic avec 768 Mio de tableaux, caractérisent le système entier. Elles constituent un point de comparaison pour les experts en RAM. La répartition instantanée des octets entre les huit canaux reste inconnue.

## Préfill mesuré et réemploi du préfixe

| Profil | Prompt | n | Tokens en cache | Préfill médian (t/s) | TTFT médian (s) | Génération (t/s) |
|---|---|---:|---:|---:|---:|---:|
| eg1 | prefill-2048-first | 3 | 0 | 339.8 | 6.047 | 14.5 |
| eg1 | prefill-2048-prefix | 3 | 1536 | 21.1 | 24.515 | 14.3 |
| eg8 | prefill-2048-first | 3 | 0 | 342.2 | 6.0 | 13.6 |
| eg8 | prefill-2048-prefix | 3 | 1536 | 20.7 | 24.953 | 14.4 |
| eg32 | prefill-2048-first | 3 | 0 | 345.2 | 5.969 | 15.0 |
| eg32 | prefill-2048-prefix | 3 | 1536 | 21.0 | 24.687 | 13.8 |
| cpu8 | prefill-2048-first | 3 | 0 | 344.8 | 5.953 | 13.8 |
| cpu8 | prefill-2048-prefix | 3 | 1536 | 21.0 | 24.688 | 13.8 |
| vram0.5+cpu12+eg32 | prefill-128-first | 3 | 0 | 24.5 | 5.266 | 14.1 |
| vram0.5+cpu12+eg32 | prefill-128-prefix | 3 | 0 | 24.3 | 5.484 | 15.2 |
| vram0.5+cpu12+eg32 | prefill-512-first | 3 | 0 | 25.0 | 20.547 | 16.1 |
| vram0.5+cpu12+eg32 | prefill-512-prefix | 3 | 0 | 24.8 | 20.938 | 17.2 |
| vram0.5+cpu12+eg32 | prefill-1024-first | 3 | 0 | 224.0 | 4.625 | 17.4 |
| vram0.5+cpu12+eg32 | prefill-1024-prefix | 3 | 0 | 227.9 | 4.562 | 16.9 |
| vram0.5+cpu12+eg32 | prefill-2048-first | 3 | 0 | 345.3 | 5.985 | 17.0 |
| vram0.5+cpu12+eg32 | prefill-2048-prefix | 3 | 1536 | 134.0 | 3.907 | 16.0 |
| vram0.5+cpu12+eg32 | prefill-4096-first | 3 | 0 | 535.5 | 7.687 | 16.2 |
| vram0.5+cpu12+eg32 | prefill-4096-prefix | 3 | 3584 | 127.1 | 4.125 | 14.6 |
| vram0.5+cpu12+eg32 | prefill-8192-first | 3 | 0 | 945.3 | 8.734 | 17.3 |
| vram0.5+cpu12+eg32 | prefill-8192-prefix | 3 | 7680 | 127.3 | 4.14 | 16.6 |
| vram0.5+cpu12+eg32 | prefill-16384-first | 3 | 0 | 1184.9 | 13.875 | 17.2 |
| vram0.5+cpu12+eg32 | prefill-16384-prefix | 3 | 15872 | 135.8 | 3.891 | 15.9 |
| vram0.5+cpu12+eg32 | prefill-30000-first | 3 | 0 | 1262.6 | 23.797 | 15.4 |
| vram0.5+cpu12+eg32 | prefill-30000-prefix | 3 | 29488 | 124.1 | 4.328 | 16.7 |
| vram0.5+cpu12+eg32+tail64 | prefill-2048-first | 3 | 0 | 334.4 | 6.157 | 15.7 |
| vram0.5+cpu12+eg32+tail64 | prefill-2048-prefix | 3 | 1984 | 22.2 | 3.156 | 15.1 |
| cache1024 | prefill-2048-first | 3 | 0 | 337.4 | 6.109 | 14.3 |
| cache1024 | prefill-2048-prefix | 3 | 1536 | 20.6 | 25.125 | 14.6 |

![Préfill mesuré en fonction de la longueur](prefill.png)

Le débit du préfill porte sur les tokens effectivement évalués. Pour un préfixe repris, le TTFT et le nombre de tokens réutilisés donnent une comparaison plus informative qu’un nombre de tokens par seconde sur quelques tokens résiduels.

## Cohabitation

Chargement des deux modèles essayé avec les profils isolés. Les débits individuels sont enregistrés séparément dans le fichier brut.

[Mesures de cohabitation](cohabitation.json)

Avec le contexte habituel Qwen à 524 288 et une réserve demandée de 8 192 Mio, il restait 5 477 Mio sur la RTX 4080 avant chargement de DeepSeek. Un second essai a utilisé des configurations isolées avec 32 768 tokens de contexte Qwen, 1 024 cellules KV résidentes et MTP Qwen actif. Le profil de production est restauré après chaque essai.

qwen_reserve_alone — qwen_reserve_alone 49.9 t/s. Charge CPU médiane 60 %, RAM disponible minimale 185.1 Gio, trafic PCIe entrant médian 10.9 Go/s.

Qwen4-35B-A3B-abliterated-UD-Q8_K_XL_active — Qwen4-35B-A3B-abliterated-UD-Q8_K_XL_active 51.6 t/s. Charge CPU médiane 22 %, RAM disponible minimale 51.5 Gio, trafic PCIe entrant médian 3.1 Go/s.

deepseek-v4.1-flash-1214_active — deepseek-v4.1-flash-1214_active 7.8 t/s. Charge CPU médiane 33 %, RAM disponible minimale 52.4 Gio, trafic PCIe entrant médian 0.1 Go/s.

simultaneous — Qwen4-35B-A3B-abliterated-UD-Q8_K_XL 26.4 t/s, deepseek-v4.1-flash-1214 5.6 t/s. Charge CPU médiane 31 %, RAM disponible minimale 50.2 Gio, trafic PCIe entrant médian 6.1 Go/s.

## Contrôle des réponses réservées

| Profil | Vérification du code | Heures et écart retrouvés | Sorties arrêtées par la limite |
|---|---|---:|---:|
| none | 7 cas corrects | 3/3 | 0/9 |
| none+vram0.5+cpu12+eg32 | 7 cas corrects | 3/3 | 0/9 |
| vram0.5+cpu12+eg32 | 7 cas corrects | 3/3 | 0/9 |

Le contrôle fonctionnel de code emploie sept entrées indépendantes pour la fonction de préfixe commun. Le contrôle numérique recherche 21 h 27, 20 h 42 et un écart de 45 minutes. Les résultats détaillés permettent également de vérifier les réponses tronquées ou différentes du décodage sans drafter. [Vérifications](qualite.json)

## Profils retenus

**Performance maximale.** vram0.5+cpu12+eg32, sélection par moyenne harmonique des trois débits médians confirmés. [Profil](profils/performance-maximale.json)

**Usage quotidien.** vram0.5+cpu12+eg32, consommation GPU par token la plus basse parmi les candidats confirmés à au moins 95 % du meilleur débit équilibré. [Profil](profils/usage-quotidien.json)

**Multi-agents.** Configuration isolée testée pour deux services locaux. Qwen réserve 8192 Mio, DeepSeek utilise un budget experts nul et fonctionne sans drafter. Reproduire les arguments Qwen du fichier cohabitation.json avec cohabitation.py --compact. Le service Qwen habituel conserve son profil. [Profil](profils/multi-agents.json)

## Compteurs du profil confirmé

Médianes des trois appels par prompt. Les routes CPU et PCIe sont exprimées par token interne traité. L’acceptation DSpark rapporte les propositions acceptées aux propositions émises. La dernière colonne rapporte les propositions acceptées aux étapes spéculatives.

| Prompt | Routes résidentes VRAM | Routes CPU | Routes PCIe | Engram (ms/token interne) | DSpark accepté | Acceptés/étape |
|---|---:|---:|---:|---:|---:|---:|
| chat | 29.56 % | 84.61 | 96.38 | 0.46 | 82.18 % | 1.08 |
| code | 35.00 % | 66.55 | 96.91 | 0.03 | 86.71 % | 2.54 |
| raisonnement | 32.71 % | 79.85 | 91.50 | 0.19 | 81.82 % | 1.54 |

## Mémoire du worker pendant la confirmation

| Prompt | Mémoire privée médiane (Gio) | Ensemble résident médian (Gio) | Minimum RAM disponible (Gio) |
|---|---:|---:|---:|
| chat | 139.4 | 126.8 | 92.5 |
| code | 139.4 | 126.8 | 92.5 |
| raisonnement | 139.4 | 126.8 | 92.5 |

La mémoire privée engagée peut dépasser l’ensemble résident. Les fichiers mappés et les pages épinglées peuvent apparaître dans plusieurs vues. Ces valeurs ne s’additionnent pas.

## Comparaison llama.cpp

Les sept shards et les identifiants de tokens du prompt de code ont été passés au binaire b13382. Préfill à 2.7 tokens/s et génération à 0.6 tokens/s. [Résultat et diagnostic](llama.json)

## Décisions après les derniers essais

- La répartition automatique reste préférable. Sur le code à huit threads, les deux répartitions forcées ont donné 8,0 et 7,8 t/s en médiane. Le profil de référence à huit threads atteint 18,3 t/s lors de la confirmation. Le mode de calcul CPU et le mapping des experts avec cache de 64 Go ont donné respectivement 8,0 et 10,1 t/s.
- À 2 048 tokens, une fin de préfixe de 64 tokens au lieu de 512 a permis de réutiliser 1 984 tokens au lieu de 1 536. Le TTFT médian sur prolongation est passé de 3,91 à 3,16 s. Le premier passage a pris 6,16 s contre 5,99 s. La valeur par défaut est conservée dans les profils livrés, car le réglage court a seulement été essayé à cette longueur.
- L’échantillonnage local par requête donne 15,9 t/s activé et 15,6 t/s désactivé sur le chat, trois répétitions par mode. Les collecteurs externes restent actifs dans les deux cas. Cette mesure ne quantifie donc pas leur propre coût.
- Le contrôle indépendant des fonctions de préfixe commun a réussi sur sept entrées pour les neuf fonctions générées. Les neuf réponses de calcul comportaient les deux heures et leur écart. Le texte exact variait entre générations avec et sans brouillon. Ces contrôles portent sur trois tâches réservées.
- Le serveur Qwen standard a été rechargé avec le contexte habituel et a produit une réponse par API. La requête réelle à EmbeddingGemma 2 a renvoyé un vecteur de 768 dimensions sur la P2200. DeepSeek a été arrêté après la recette simultanée pour rendre la RTX 4080 au profil Qwen de production. [Contrôle Qwen](services-restaures.json) · [Contrôle EG2](eg2.json)
