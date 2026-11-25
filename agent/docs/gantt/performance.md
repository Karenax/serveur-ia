# Charge et protections du planning (GAN-I02)

Mesures relevées le 25 novembre 2026 sur le poste de Fred : Windows 11 (10.0.26300),
32 cœurs logiques, Python 3.12.14, Node 24.22.3, checkout `main` de `D:\Serveur IA`.
Chaque opération est rejouée sept fois ; les temps sont en millisecondes.

## Protocole

```bash
cd agent
PYTHONPATH="D:/Serveur IA/agent" PYTHONIOENCODING=utf-8 \
  ../toolchain/agent-python/Scripts/python.exe tests/gantt/mesure_performance.py
```

Le script construit un planning synthétique de 50, 200 ou 500 tâches, avec un lien
fin-début tous les deux objets, une ressource et une affectation par tâche, puis mesure :

| Opération | Ce qui est mesuré |
| --- | --- |
| calcul | `scheduler.calculer(instantane)` sur l'instantané complet |
| simulation | `simulation.simuler` avec une opération `tache_modifier` |
| rapport et PDF | projection puis `reports.pdf.generer` sur toutes les colonnes |
| CSV | `exchange.csv.ecrire` de toutes les lignes |
| export `.gan` | `gan.export_service.exporter` de l'instantané |
| import `.gan` | `gan.import_service.lire_contenu` du fichier exporté |

## Résultats

| Taille | Opération | p50 | p95 | max |
| --- | --- | --- | --- | --- |
| 50 tâches (13 613 o) | calcul | 1,4 | 1,5 | 1,6 |
| 50 tâches | simulation | 4,4 | 4,5 | 4,6 |
| 50 tâches | rapport et PDF | 20,3 | 20,5 | 22,0 |
| 50 tâches | CSV | 0,2 | 0,2 | 0,2 |
| 50 tâches | export `.gan` | 1,0 | 1,0 | 1,0 |
| 50 tâches | import `.gan` | 13,3 | 13,5 | 17,0 |
| 200 tâches (50 440 o) | calcul | 5,7 | 5,8 | 5,9 |
| 200 tâches | simulation | 17,7 | 17,7 | 17,7 |
| 200 tâches | rapport et PDF | 69,6 | 69,8 | 70,5 |
| 200 tâches | CSV | 0,8 | 0,8 | 0,9 |
| 200 tâches | export `.gan` | 3,5 | 3,5 | 3,6 |
| 200 tâches | import `.gan` | 17,7 | 18,2 | 19,4 |
| 500 tâches (124 540 o) | calcul | 14,3 | 14,4 | 18,1 |
| 500 tâches | simulation | 46,2 | 46,3 | 46,6 |
| 500 tâches | rapport et PDF | 167,4 | 167,4 | 168,8 |
| 500 tâches | CSV | 2,1 | 2,3 | 2,4 |
| 500 tâches | export `.gan` | 8,7 | 9,0 | 9,0 |
| 500 tâches | import `.gan` | 28,1 | 28,6 | 31,9 |

Lecture : le calcul croît linéairement (1,4 → 5,7 → 14,3 ms pour 50 → 200 → 500 tâches).
Le rapport PDF domine à toutes les tailles (20 → 70 → 167 ms) parce qu'il compose un
tableau, un diagramme et une pagination sur deux passages, pour un document de plusieurs
centaines de kilo-octets. L'import `.gan` passe par un fichier temporaire borné, d'où son
coût plus élevé que l'export.

## Plafonds vérifiés

`tests/test_gantt_performance.py` rejoue trois mesures sur un planning de 200 tâches et
échoue si un p95 dépasse un plafond large, choisi pour ne pas dépendre de la machine de
recette :

| Opération | Plafond p95 |
| --- | --- |
| calcul | 800 ms |
| simulation | 3 000 ms |
| rapport et PDF | 8 000 ms |
| CSV | 800 ms |

Relevé de la suite : 6 tests en 1,9 s, marge d'au moins vingt fois sur chaque mesure.

## Bornes et messages visibles

Les limites sont publiées par le contrat et joignables par l'utilisateur, pas seulement
par le développeur :

| Limite | Valeur | Message |
| --- | --- | --- |
| tâches d'un instantané | 2 000 | `taches : 2000 tâches au plus` (`ContratInvalide`) |
| liens | 8 000 | alerte `LIMITE_DEPASSEE` : « 8 001 objets pour une borne de 8 000 » |
| ressources | 500 | alerte `LIMITE_DEPASSEE` |
| affectations | 10 000 | alerte `LIMITE_DEPASSEE` |
| absences | 2 000 | alerte `LIMITE_DEPASSEE` |
| taille JSON | 4 000 000 caractères | alerte `LIMITE_DEPASSEE` sur `instantane` |
| opérations de simulation | 200 | `simulation : 200 opérations au plus, 201 reçues` |
| diff d'une simulation | 500 changements | diff tronqué, la mention le dit |
| fichier `.gan` importé | 8 Mio (8 388 608 o) | `fichier_trop_gros` : « 8388608 octets au plus » |
| opérations d'un import | 200 | « 200 opérations au plus; le fichier en demande davantage » |

## Saturation, arrêt et reprise

| Scénario | Ce qu'on observe |
| --- | --- |
| 2 001 tâches | refus avant calcul, message chiffré ; l'instantané reçu garde sa révision |
| 201 opérations de simulation | `ContratInvalide` avant toute écriture ; l'empreinte de l'instantané est identique avant et après |
| export interrompu | travail passé en échec à code stable, rejouable ; fichier expiré non téléchargeable |
| travaux accumulés | nombre de travaux conservés borné, nettoyage des fichiers expirés vérifié |

Ces cas sont couverts par `test_saturation_du_contrat_refusee_avec_message`,
`test_saturation_de_simulation_laisse_la_revision_intacte` et les tests de
`tests/test_gantt_report_jobs.py`.

## Limites de la mesure

- Les temps viennent d'un seul poste Windows ; aucun relevé Linux ni sur le portail web.
- Le planning synthétique est régulier (une affectation par tâche, un lien tous les deux
  objets) ; un projet réel très ramifié peut coûter davantage sur le calcul.
- Les exports de rapports s'exécutent encore en synchrone dans la requête (limite G09) :
  c'est du temps de réponse serveur, pas un travail de fond.
- Aucune mesure de mémoire ni d'occupation disque du journal et du cache n'a été prise ;
  seules les bornes déclarées sont vérifiées.
