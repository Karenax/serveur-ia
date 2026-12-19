# DeepSeek 1214 sur le serveur Fred

## Moteur effectivement utilisé

Le serveur HTTP est Maya 1.2.18 à la révision `d6b923f`. Le processus qui calcule les tokens est le binaire Atomic Engine 0.1.66, construit en CUDA 13.0 à la révision `a03c157fe791`. Son SHA-256 est `6cb28d40552fd610dbd6759985cad19459fe29c3017049fb64347522f363107f`, identique au manifeste distribué. La recette de construction fixe le worker Maya à **58ad9406** (1.2.16), applique le patch Atomic, et fixe ggml à `3cf03257`. Le patch touche notamment la résolution des chemins GGUF et l’annonce du drafter à l’API. Il faut donc distinguer le serveur HTTP, le worker et le toolkit CUDA 12.4 installé sur le poste. [Recette Atomic](https://github.com/AtomicBot-ai/atomic-engine/blob/a03c157fe791/tools/maya/build.py) · [Patch appliqué](https://github.com/AtomicBot-ai/atomic-engine/blob/a03c157fe791/tools/maya/atomic.patch)

## Où vont les poids

Le contrôle `--pack-info` retrouve huit fichiers, soit 253,2 Go, dont les sept shards GGUF. Le pack décrit 40 couches cibles, 384 experts routés par couche et six experts sélectionnés par token et par couche. Les experts partagés et autres poids permanents occupent aussi la VRAM. Le drafter compact ajoute trois blocs. Les deux tables Engram IQ4_NL occupent 110,595 Go au total dans le troisième shard. Le modèle utilisé par les essais est la variante AtomicChat GSQ-RCO IQ2_XXS figurant dans le chemin du profil initial. Les appellations « UD » et « Unsloth » ne sont pas établies pour ces poids.

Au premier démarrage à 8 threads, le journal indique 6,61 Go de poids permanents, 1,88 Go d’experts résidents (205 sur 15 744 avec le drafter) et 0,03 Go de caches dans la ligne de placement du GPU. Le processus a copié les 15 539 autres experts dans une arène RAM de 133,7 Go en 87,5 s. Le moteur rapporte avoir épinglé les 133,7 Go et utilisé une seule partition NUMA. L’empreinte privée observée pendant le chargement atteignait 151,5 Go. Working set, mémoire privée et mémoire épinglée se recouvrent et ne doivent pas être additionnés.

Les 205 experts en VRAM sont un **inventaire de placement**. Le taux de succès du cache dépend des routes réellement suivies. Le profil de fréquence lu avec le pack représente environ 2 049 tokens. Sur cet historique, 2 412 experts cibles (20,8 Go) couvrent 50 % des routes, 6 411 (55,1 Go) en couvrent 80 %. Ces chiffres éclairent un achat de VRAM sous réserve que la nouvelle charge présente une distribution comparable. Les 16 Go d’une carte servent aussi au tronc, au brouillon et aux allocations de travail.

## Décodage, préfill et réglages

| Réglage | Valeur par défaut dans le worker | Effet observé dans le code |
|---|---|---|
| `--vram-experts` | 1,0 | Fraction du budget **disponible pour les experts**. Une valeur de 0,5 ne réserve pas la moitié de la VRAM totale. |
| `--cpu-threads` | 0, sélection automatique | Une valeur positive borne le nombre de workers par cœur disponible. La sélection des cœurs précède celle de leurs frères SMT. |
| `MAYA_DS4_CPU_LANE` | Sélection du moteur | Le mode `smt` autorise les frères logiques. Demander 20 à 32 threads avec le mode `cores` peut aboutir aux mêmes 16 workers. Vérifier le journal de placement. |
| `--mmap-experts` | auto | Copie les experts non résidents en VRAM dans une arène quand ils tiennent en RAM. Sinon ils sont lus dans les fichiers mappés. |
| `--ssd-cache` | 0 Go | Cache RAM des experts lus depuis les fichiers. Sur le profil initial tous les experts hors VRAM tiennent déjà dans l’arène. |
| `--no-expert-cache` | Cache dynamique actif | Désactive les échanges entre cache VRAM et voie CPU. Le profil de fréquence sert au placement initial. |
| `DS4_STREAM` | Décision adaptative | 0 force la voie CPU pour les experts hors VRAM durant le décodage. 2 conserve les emplacements du transfert mais laisse le CPU traiter les experts. Le préfill a sa propre voie de transfert. |
| `DS4_STREAM_FORCE` | Absent | La position n de la chaîne de chiffres fixe le nombre des n experts hors VRAM envoyés à la voie PCIe. Réglage expérimental qui court-circuite une partie de l’adaptation. |
| `DS4_ENGRAM_THREADS` | 64 sous Windows | Nombre de lecteurs synchrones, indépendant de la voie de calcul CPU. Une modification du code est superflue pour tester ce réglage. |
| `DS4_ENGRAM_CACHE_MB` | 16 à 256 Mio selon la RAM disponible, 64 si inconnue | Cache des lignes Engram. 0 le désactive. Les lecteurs peuvent anticiper une partie des lectures avant que la couche ait besoin du lot. |
| `DS4_ENGRAM_RAM` | Désactivé | Verrouille les tables entières. Ajouter 110,6 Go aux 133,7 Go d’arène ne laisse qu’environ 30,6 Go physiques sur les 256 Gio installés avant les autres allocations et services. La marge réellement disponible pendant les réponses doit guider cet essai. |
| `--dspark-conf`, `spec_min_p` | 0,5 | Seuil de confiance du **brouillon** avant vérification par la cible. |
| `spec_cum` | 0,5 | Seuil sur le produit des confiances dans la fenêtre. La valeur 0 supprime ce seuil cumulatif. |
| `MAYA_DS4_DRAFT_COST` | Désactivé | Module la fenêtre selon les coûts de vérification mesurés. Au réglage ordinaire, les seuils peuvent déjà raccourcir la fenêtre du bloc. |
| `--profile-readonly` | Désactivé | Protège le profil de fréquence des experts. La calibration de la voie PCIe possède ses propres données. |

La répartition est une décision par type d’expert et par ensemble de routes. Le GPU peut lire des poids épinglés via PCIe pendant que d’autres experts sont calculés sur CPU. Les résultats des voies doivent être additionnés avant de poursuivre les couches dépendantes. Le journal de ce serveur montre par exemple un expert mixte IQ2_XS/IQ2_XS/IQ2_XXS de 9,86 Mo chronométré à 0,616 ms sur la voie CPU et 0,392 ms sur la voie transférée, avant recalibrage sous charge. En préfill, plusieurs tokens peuvent réutiliser les poids lors du traitement des couches par lots. Une extrapolation des octets par token de décodage aux longs prompts serait trompeuse.

La clé HTTP `strata_tune.pcie_frac` est retransmise par le serveur Python générique. Le parseur de requêtes du worker DeepSeek expose `spec_cum` et `spec_min_p` et ne traite pas `pcie_frac`. Les contrôles de la voie PCIe DeepSeek doivent donc être testés par ses propres options. DSpark soumet des candidats à la vérification cible. Les essais gloutons à graine fixe permettent de comparer les sorties, sans démontrer à eux seuls l’identité de toutes les distributions d’échantillonnage.

[Options du worker](https://github.com/mw00/project-maya/blob/58ad9406b09306780e809c23f8ec70463f398b73/src/ds4/ds4_model.hpp) · [Placement, Engram et voies de calcul](https://github.com/mw00/project-maya/blob/58ad9406b09306780e809c23f8ec70463f398b73/src/ds4/ds4_model.cu) · [Requêtes et vérification DSpark](https://github.com/mw00/project-maya/blob/58ad9406b09306780e809c23f8ec70463f398b73/src/ds4/ds4_main.cpp)

## Kernels et compteurs disponibles

Les combinaisons de quantifications des matrices gate, up et down varient d’un expert à l’autre dans le même GGUF. Le fichier `ds4_iq.cu` distribue notamment IQ2_XXS, IQ2_XS, IQ1_M et IQ4_NL vers leurs spécialisations. Il contient le kernel fusionné gate/up, les produits matrice-vecteur du décodage et la voie MMQ par lots, avec conversion des activations et épilogue. Pour IQ1, `DS4_IQ_RP` choisit un ou quatre passages de lignes, un par défaut, et `DS4_IQ_AHEAD` pilote les lectures anticipées, désactivées par défaut sur NVIDIA. Les grilles persistantes, lorsqu’elles sont compilées, sont activées par défaut à partir de la capacité CUDA 8.0. Un nom de kernel présent dans les sources ne donne pas sa part du temps GPU sur le poste. [Kernels CUDA dans la révision du worker](https://github.com/mw00/project-maya/blob/58ad9406b09306780e809c23f8ec70463f398b73/src/ds4/ds4_iq.cu)

Pour l’arène d’experts, la source appelle `cudaHostRegister` par morceaux et prévoit une voie de copie intermédiaire pour les zones non enregistrées. Windows impose séparément des conditions à `VirtualLock`, dont une limite en fonction du working set minimal du processus. Cette règle ne constitue pas un plafond numérique universel de mémoire CUDA épinglée. Le résultat de 133,7 Go vient du journal du worker sur ce poste. Les compteurs de mémoire GPU partagée de Windows peuvent inclure ces pages et se recouper avec la RAM privée. [Enregistrement par morceaux](https://github.com/mw00/project-maya/blob/58ad9406b09306780e809c23f8ec70463f398b73/src/ds4/ds4_model.cu#L9858) · [VirtualLock dans Windows](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtuallock)

Le protocole STAT restitue les experts calculés sur CPU par token interne, les experts transférés sur la voie PCIe, la fraction des routes en VRAM, les promotions ainsi que les temps Engram, du brouillon et de vérification. Il fournit aussi les lectures, succès et prélectures de lignes Engram. La voie de lecture Windows peut ouvrir en mode non tamponné un shard qui ne contient que les tables afin de réduire le coût du cache système. Le système expose un seul nœud NUMA et quatre groupes de cache L3 de 16 Mio, chacun partagé par quatre cœurs physiques. Cela décrit les affinités visibles du système. La désignation d’un CCD physique ou d’une proximité NUMA particulière du GPU demanderait une correspondance supplémentaire.
