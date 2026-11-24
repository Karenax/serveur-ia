# Recette de comparaison avec la référence

Carte **GAN-A08** · Rédigé le 24 novembre 2026, après les mesures A03, A05, A06 et A07.

**Statut : protocole écrit et outillé, exécuté sur la référence, en attente de la
partie Kiara.** Le protocole existe en code exécutable
([`agent/tests/gantt/reference/`](../../tests/gantt/reference/)) et il est prouvé sur
la référence : deux collectes du même scénario donnent la même projection, et une
date, une dépendance ou une allocation altérée produit un écart localisé. La seconde
moitié de la recette — comparer **la sortie de Kiara** — suppose que la projection
versionnée de GAN-B05 existe ; d'ici là, le producteur Kiara est exercé sur des
exemples, pas sur la base réelle.

Le protocole existe pour empêcher trois confusions : croire que deux fichiers
identiques à l'œil ont le même planning, croire qu'un fichier réécrit par
l'application est une nouvelle mesure, et croire qu'un écart de dates peut se lire
dans un diff d'octets.

## Ce qui est comparé

Une projection, au format `kiara.projection.gantt/1`, ne retient que ce qui décide
des dates et des charges :

| Bloc | Champs | Pourquoi |
| --- | --- | --- |
| `calendrier` | `semaine` (lundi → dimanche, jour travaillé ou non), `feries`, `jours_speciaux_non_qualifies` | Les dates n'ont aucun sens sans le calendrier qui les produit |
| `taches` | `cle`, `nom`, `debut`, `duree`, `avancement`, `jalon`, `fin_affichee`, `contrainte`, `cout_manuel` | La date affichée et la durée ouvrée sont les deux grandeurs que Kiara doit reproduire |
| `liens` | `predecesseur`, `successeur`, `type`, `decalage`, `fermete` | Le sens du lien et le décalage sont les erreurs les plus fréquentes (A05) |
| `ressources` | `cle`, `nom`, `role`, `courriel`, `telephone`, `taux` | Une affectation ne se compare que si les rôles et les taux suivent |
| `affectations` | `tache`, `ressource`, `role`, `charge`, `responsable` | La charge est ce que la référence ne recalcule pas (A06) |
| `absences` | `ressource`, `debut`, `fin` | Une absence conservée sans effet sur les dates doit rester visible |

Tout le reste est **hors projection** et assumé : colonnes affichées et leur largeur,
zoom, dernier onglet ouvert, styles, libellés d'interface, propriétés personnalisées,
baselines, coûts calculés, journal. Une projection n'est pas une sauvegarde : elle ne
sert pas à restaurer un projet, seulement à dire si deux états planifient pareil.

Exemple, réduit à une tâche et un lien (fichier réel : `entree.projection.json` d'une
collecte) :

```json
{
  "format": "kiara.projection.gantt/1",
  "origine": "ganttproject",
  "calendrier": {
    "semaine": {"lundi": true, "mardi": true, "mercredi": true, "jeudi": true,
                "vendredi": true, "samedi": false, "dimanche": false},
    "feries": [],
    "jours_speciaux_non_qualifies": false
  },
  "taches": [
    {"cle": "c10c3bab5937412c829c2fdd4bcb062a", "nom": "t0", "debut": "2026-11-27",
     "duree": 2, "avancement": 0, "jalon": false, "fin_affichee": "2026-11-30",
     "contrainte": null, "cout_manuel": null}
  ],
  "liens": [
    {"predecesseur": "c10c3bab5937412c829c2fdd4bcb062a",
     "successeur": "9b92327d15bd454a89e58b1939ba47de",
     "type": 2, "decalage": 0, "fermete": "forte"}
  ],
  "ressources": [], "affectations": [], "absences": [], "avertissements": [],
  "source": {"fichier": "entree.gan", "octets": 2854, "sha256": "488795f1…"}
}
```

### Formats et précisions

Ce sont des règles, pas des préférences : deux producteurs qui les ignorent ne sont
pas comparables.

| Grandeur | Forme retenue | Précision attendue |
| --- | --- | --- |
| Date civile | `AAAA-MM-JJ`, sans heure ni fuseau | Le jour, jamais l'instant. Aucune conversion de fuseau n'est admise dans la projection |
| Durée, décalage | Entier de jours **ouvrés**, signe conservé | Aucune fraction : la référence ne connaît que des jours entiers |
| Charge, taux | Nombre décimal normalisé | Égalité à 10⁻⁶ ; `100.0` de la référence vaut `100` |
| Coût manuel | Chaîne décimale à deux chiffres | Comparaison textuelle, pour ne pas réintroduire de binaire |
| Booléen | `true` / `false` JSON | Un `"true"` texte est un écart, pas une tolérance |
| Absent | `null` | `null` n'égale pas `0` : une date absente est une information |
| Fermeté d'un lien | `forte` ou `souple` | La référence écrit des noms de classe Java (`Strong`, `Rubber`) ; la projection les traduit une fois, pour que deux applications se comparent |

La **fin affichée** (`fin_affichee`) est dérivée, pas lue : le fichier stocke un début
et une durée ouvrée, la colonne « Date de fin » affiche le dernier jour travaillé,
**inclusif**. La projection la recalcule avec le calendrier du même fichier, ce qui
vérifie du même coup la lecture du calendrier. Quand le calendrier n'est pas
qualifiable (`<days>` spéciaux, durée négative, semaine absente), elle vaut `null` et
un avertissement est écrit — jamais une valeur devinée.

### Tri stable

Deux projections égales doivent s'écrire à l'identique, sinon aucune empreinte n'est
comparable :

| Bloc | Clé de tri |
| --- | --- |
| `taches` | `cle`, numérique quand la clé est `res:12` / `res:2` |
| `liens` | `predecesseur`, `successeur`, `type`, `decalage`, `fermete` |
| `ressources` | `cle` |
| `affectations` | `tache`, `ressource`, `charge`, `responsable` |
| `absences` | `ressource`, `debut`, `fin` |
| `feries` | ordre chronologique |
| `avertissements` | ordre alphabétique, doublons retirés |

L'ordre du document, l'ordre des attributs et l'indentation n'entrent jamais dans la
projection : c'est ce qui permet de comparer deux versions de l'application.

### Deux empreintes, deux usages

- `empreinte` couvre le planning **et** la provenance (nom, taille, SHA-256 du
  fichier) : elle identifie une collecte.
- `empreinte_planning` couvre le seul planning : elle identifie un état. Deux
  collectes du même scénario ont la même empreinte de planning, même si les fichiers
  portent des noms différents.

## Identité des objets

Comparer deux versions du même fichier se fait par `cle` (les `uid` de la référence,
stables d'une sauvegarde à l'autre). Comparer **deux applications** ne le peut pas :
Kiara a ses propres UUID. Le mode `nom` apparie donc les tâches et les ressources par
nom, et réétiquette les liens, affectations et absences en conséquence.

Conséquences à assumer :

- un nom dupliqué rend l'appariement ambigu ; c'est un écart `identite`, pas un
  silence ;
- un renommage apparaît comme un objet absent d'un côté et un autre de l'autre ;
- le mode `nom` ne sert pas à comparer deux fichiers de la référence entre eux.

## Différences XML autorisées

Un `.gan` change d'octets pour des raisons qui n'ont rien à voir avec le planning. La
liste ci-dessous est **fermée** : tout ce qui n'y figure pas est signalé.

| Chemin ou attribut | Pourquoi il est ignoré |
| --- | --- |
| `project/@view-date`, `@view-index` | Dernière date et dernier onglet regardés |
| `project/@gantt-divider-location`, `@resource-divider-location` | Largeur des volets |
| `project/@locale`, `@version`, `@company`, `@webLink` | Métadonnées d'application |
| `project/description` | Texte libre du projet |
| `project/view` (tout le sous-arbre) | Colonnes, largeurs, ordre, zoom, filtres |
| `project/tasks/@empty-milestones`, `@displayed-custom-fields` | Réglages d'affichage |
| `project/tasks/taskproperties` | Déclaration des propriétés, pas leurs valeurs |
| `project/previous` | État interne de l'application |
| `project/roles/@roleset-name` | Nom du jeu de rôles |

L'indentation, l'ordre des attributs et les commentaires ne produisent aucune
différence : la comparaison passe par les chemins d'éléments, pas par le texte.

## Écarts localisés

Un écart porte un chemin, une classe et les deux valeurs :

```text
2 ecart(s)

[date] taches/9b92327d15bd454a89e58b1939ba47de/debut : 2026-12-01 -> 2026-12-02
[date_derivee] taches/9b92327d15bd454a89e58b1939ba47de/fin_affichee : 2026-12-02 -> 2026-12-03
```

| Classe | Ce qu'elle signale | Exemple de chemin |
| --- | --- | --- |
| `date` | Début, contrainte ou jour férié changé | `taches/<cle>/debut`, `calendrier/feries` |
| `date_derivee` | La fin affichée suit une autre règle que la référence | `taches/<cle>/fin_affichee` |
| `duree` | Durée, décalage ou avancement changé | `taches/<cle>/duree`, `liens/<a>-><b>/decalage` |
| `dependance` | Type ou fermeté d'un lien changé | `liens/<a>-><b>/type` |
| `allocation` | Charge, responsable ou absence changés | `affectations/<t>/<r>/charge` |
| `calendrier` | Semaine type ou fériés changés | `calendrier/semaine/samedi` |
| `identite` | Un objet existe d'un côté seulement | `taches/<nom>` |
| `champ` | Champ descriptif changé, sans effet sur les dates | `taches/<cle>/nom` |

Le rapport est trié par chemin : deux exécutions produisent le même texte.

## Parcours de collecte hors production

La collecte ne touche **ni base, ni dossier de l'application** : elle ne manipule que
des fichiers, dans `toolchain/collecte/a08/`, donc hors du dépôt versionné. Le code
refuse un dossier placé dans une zone de production (`backend`, `storage`,
`app-data`, `kiara-home`, `kiara-data`).

```bash
# 1. préparation : copie de travail, projection de l'entrée et consigne
toolchain/build-python/Scripts/python.exe agent/tests/gantt/reference/collecte.py \
  preparer --entree agent/tests/fixtures/gantt/scheduling/m3-fs-weekend-entree.gan \
           --scenario m3-recollecte

# 2. exécution dans la référence (application réelle, hors production)
powershell -NoProfile -ExecutionPolicy Bypass \
  -File toolchain/ganttproject-3.3.3330/mesure.ps1 \
  -Gan "D:\Serveur IA\toolchain\collecte\a08\m3-recollecte\entree.gan"

# 3. enregistrement : projection de la sortie, comparaison, écarts écrits
toolchain/build-python/Scripts/python.exe agent/tests/gantt/reference/collecte.py \
  enregistrer --scenario m3-recollecte \
              --reference agent/tests/fixtures/gantt/scheduling/m3-fs-weekend-sortie.gan
```

Le dossier de collecte contient `entree.gan`, `sortie.gan`, les deux projections,
`ecarts.json`, `ecarts.txt` et `journal.json` (horodatages, empreintes, nombre
d'écarts, référence utilisée). Le code de sortie d'`enregistrer` vaut `1` dès qu'un
écart existe : la collecte est utilisable dans une chaîne automatique.

Deux précautions apprises en collectant (voir [collectes.md](../../tests/gantt/reference/collectes.md)) :

- **valider le « Rapport de l'ordonnanceur »** avant `Ctrl-S` : la boîte modale
  intercepte les touches et bloque l'automatisation ;
- ne pas conclure d'un fichier inchangé : une sauvegarde sans modification n'écrit
  rien, donc un cas déjà stable ne produit aucun témoin.

## Ce que la recette prouve aujourd'hui

18 tests, exécutables sans dépendance :

```bash
toolchain/build-python/Scripts/python.exe agent/tests/gantt/reference/recette.py
```

| Clause de la carte | Preuve | Test |
| --- | --- | --- |
| Deux collectes du même scénario donnent la même projection | Deux préparations distinctes → même empreinte de planning | `test_deux_collectes_du_meme_scenario_donnent_la_meme_projection` |
| Deux collectes réelles de l'application concordent | Collecte neuve = témoin déposé, octet pour octet (`9278b0af…`) | [collectes.md](../../tests/gantt/reference/collectes.md) |
| Une date altérée produit un écart localisé | Deux écarts sur la même tâche, `date` et `date_derivee` | `test_date_alteree_ecart_localise` |
| Une dépendance altérée produit un écart localisé | Un écart `liens/<a>-><b>/type` | `test_dependance_alteree_ecart_localise` |
| Une allocation altérée produit un écart localisé | Un écart `affectations/<t>/<r>/charge` | `test_allocation_alteree_ecart_localise` |
| Une absence altérée produit un écart localisé | Un écart `absences/<r>-><date>/fin` | `test_absence_alteree_ecart_localise` |
| La mise en forme et la vue ne sont pas des écarts | Variante réécrite (colonnes, zoom, version, langue) → zéro écart | `test_vue_et_metadonnees_ne_sont_pas_des_ecarts` |
| L'ordre des tâches et des attributs n'est pas un écart | Permutations → projection identique | `test_ordre_des_taches_sans_effet`, `test_ordre_des_attributs_sans_effet` |
| Une vraie différence XML reste signalée | `project/tasks/task[2]/@start` | `test_une_vraie_difference_reste_signalee` |
| La comparaison entre applications se fait par nom | Mêmes valeurs, UUID différents → zéro écart | `test_meme_planning_malgre_des_identifiants_differents` |
| La collecte refuse une zone de production | `CollecteRefusee` sur un chemin `backend/` | `test_collecte_refuse_une_zone_de_production` |
| La fin affichée suit le calendrier mesuré | 27/11 + 2 jours ouvrés = 30/11 ; férié et samedi travaillé vérifiés | `FinAfficheeTest` |

## Limites

1. **Aucun producteur Kiara réel.** Le format est défini et l'adaptateur existe, mais
   la projection versionnée de GAN-B05 n'est pas écrite : la comparaison Kiara ↔
   référence reste une démonstration sur exemple.
2. **Pas de collecte sans interface.** La référence n'a ni mode sans tête ni option
   d'export (écart A07-6) : chaque collecte passe par une fenêtre, donc par un poste
   Windows et une session ouverte.
3. **Les valeurs calculées restent hors d'atteinte.** Le rapport de l'ordonnanceur
   affiche une durée de projet et des causes, mais aucun fichier ne les contient : la
   projection ne peut pas les comparer (écart A03-5).
4. **Le périmètre est planification et charge.** Styles, colonnes personnalisées,
   baselines et journal ne sont pas projetés ; une comparaison de ces objets demandera
   un autre format, pas une extension silencieuse de celui-ci.

## Conséquences pour la suite

1. **GAN-B05 doit produire exactement ce format.** Pas un format voisin : le même
   `format`, les mêmes noms, les mêmes unités. C'est la condition pour que la recette
   de GAN-B09 et les comparaisons ultérieures aient un juge.
2. **Le contrat de dates est celui de la projection.** Date civile ISO, durée ouvrée
   entière, fin affichée inclusive : ces trois règles traversent A05, A07 et cette
   carte, et doivent passer telles quelles en GAN-C02.
3. **Toute mesure nouvelle se dépose avec sa collection.** Un témoin sans
   `journal.json` ni empreinte de planning n'est pas vérifiable ; la collecte est le
   mode d'emploi, pas une commodité.
