# Résultats du moteur et limites établies

Carte **GAN-C15** · Mesuré le 24 novembre 2026 sur le poste de Fred, avec l'interpréteur
`toolchain/agent-python`.

**Statut : moteur qualifié sur le corpus disponible.** Trente scénarios du corpus A05 rendent
exactement les dates de la référence, trois cas sont expliqués — un refus de cycle, deux
divergences localisées — et les budgets de taille et de temps sont fixés. Ce rapport ne dit
pas que la référence est couverte : le corpus reste partiel (deux scénarios sur quatorze pour
A04) et aucune observation d'écran n'a été faite.

## Méthode

Le test [test_parity.py](../../tests/gantt/test_parity.py) lit les fichiers `.gan` du corpus
avec l'outillage A08 ([projection.py](../../tests/gantt/reference/projection.py)), convertit
l'entrée en instantané du contrat, calcule, puis compare la projection du moteur au fichier
réécrit par la référence avec [comparaison.py](../../tests/gantt/reference/comparaison.py). Seules
les classes `date`, `date_derivee`, `duree` et `dependance` comptent : un champ descriptif qui
change sans effet sur les dates n'est pas un écart de parité.

Le test [test_properties.py](../../tests/gantt/test_properties.py) génère des graphes
déterministes à graine fixe — liens des quatre types, décalages de −2 à +2, liens souples,
jalons, jours fériés — et vérifie déterminisme, idempotence, isolement, bornes et refus de
cycle.

Reproduction :

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/gantt/test_parity.py tests/gantt/test_properties.py -q
```

## Parité sur le corpus

Trente scénarios rendent exactement les dates de la référence :

`m10-lag-negatif`, `m11-jour-ferie`, `m13-chaine-3`, `m15-sf`, `m16-ferie-mois1`,
`m17-ferie-mois0`, `m18-sf-inverse`, `m19-ss`, `m2-fs-base`, `m22-samedi-travaille`,
`m23-ordre-a`, `m23-ordre-b`, `m24-contrainte-0`, `m25-contrainte-1`, `m26-contrainte-2`,
`m27-contrainte-3`, `m27-isole-c0-tard`, `m28-isole-c1-tard`, `m29-isole-c2-tard`,
`m3-fs-weekend`, `m30-isole-c3-tard`, `m31-isole-c0-tot`, `m32-isole-c1-tot`,
`m33-isole-c2-tot`, `m34-isole-c3-tot`, `m4-fs-plancher`, `m5-fs-lag3`, `m6-fs-jalon`,
`m8-ff`, `m9-jalon-pred`.

Trois cas restent hors de l'égalité exacte, chacun avec une résolution nommée :

| Cas | Écart constaté | Résolution | Référence |
| --- | --- | --- | --- |
| `m12-cycle` | la référence conserve un cercle et des dates incohérentes ; Kiara refuse le calcul et ne rend aucun plan partiel | refus assumé, diagnostic `graphe/… : cycle` | C15-1, A05 |
| `m7-fs-rubber` | la référence déplace ou ignore un lien souple selon les passes ; Kiara ne transmet aucune borne depuis un lien souple | règle Kiara documentée en C04 et C08, divergence localisée aux deux dates de `9b92327d…` | C15-2, A05 |
| `m20-groupe-pred` | la référence compte une durée de groupe de 5 jours et place la tâche suivante un jour plus tôt ; Kiara compte 6 jours d'enveloppe et place au 2 décembre | écart ouvert, à trancher par une observation d'écran supplémentaire | C15-3 |

Aucune autre divergence n'apparaît : un scénario qui sort de cette liste fait échouer le test,
il ne peut donc pas être absorbé silencieusement.

## Budgets mesurés

Graphe déterministe de `n` tâches, liens multiples, cinq pour cent de jalons, deux jours
fériés, depuis une date de départ :

| Tâches | Calcul | Projection JSON | Diagnostics |
| --- | --- | --- | --- |
| 20 | 0,8 ms | 5,6 ko | 12 |
| 100 | 2,4 ms | 25,5 ko | 111 |
| 400 | 7,8 ms | 100,1 ko | 585 |
| 1 000 | 19,5 ms | 253,9 ko | 1 518 |
| 2 000 | 42,0 ms | 517,3 ko | 2 937 |

Les bornes du contrat sont tenues avec une marge large : deux mille tâches produisent une
projection de 517 ko pour une limite de 4 000 000 de caractères. Le test impose moins de cinq
secondes pour deux mille tâches, seuil volontairement cent fois supérieur à la mesure pour
rester valide sur une machine chargée.

## Limites établies

1. **Aucune date inventée.** Une tâche sans saisie, sans lien fort et sans contrainte reste
   non planifiée ; les jalons sans date et les groupes vides ne reçoivent pas de date.
2. **Un cycle arrête le calcul.** Aucun plan partiel n'est rendu, contrairement à la
   référence qui conserve un état incohérent.
3. **Les liens souples ne transmettent rien.** Ni date, ni marge : c'est une règle Kiara,
   signalée à chaque analyse, pas une mesure de la référence.
4. **Le calcul est pur.** Aucune horloge, aucun accès disque ou base, aucune mutation de
   l'instantané ; deux projets calculés l'un après l'autre ne s'influencent pas.
5. **Déterminisme.** Même graine, même graphe, mêmes dates ; l'ordre du fichier n'a pas
   d'effet, les clés départagent les ex æquo.
6. **Corpus partiel.** Deux scénarios natifs sur les quatorze de la carte A04 existent : la
   parité porte sur trente cas mesurés, pas sur la référence entière.

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| C15-1 | Cycle conservé par la référence, refusé par Kiara | documenté ici et dans `regles-calcul.md`, aucune ressemblance simulée |
| C15-2 | Lien souple instable dans la référence | règle Kiara fixée, divergence localisée par le test de parité |
| C15-3 | Durée de groupe prédécesseur différente | observation d'écran à faire, ou décision métier écrite |
| C15-4 | Budgets de temps mesurés sur un seul poste | à revérifier sur la machine cible avant une promesse de performance |
