# Contrat de calcul du planning

Carte **GAN-B02** · Rédigé le 24 novembre 2026, après les mesures A05 à A07 et le protocole A08.

**Statut : contrat écrit et outillé, aucun calcul implémenté.** Le module
[`domain.py`](../../backend/app/services/gantt/domain.py) fixe les entrées, la sortie,
les alertes et les bornes ; il sait produire la projection comparable de
[recette-reference.md](recette-reference.md) et relire un état projeté. Vingt-six tests
sans dépendance vérifient l'aller-retour sans perte de précision, l'ordre stable, les
alertes et la comparabilité avec la référence.

Ce que ce document n'est pas : une spécification de l'algorithme. Le calcul arrive en
GAN-C01 (jours ouvrés), C02 (intervalles), C04 (liens) et C07 (ordonnancement). Ici on
décide seulement **de quoi** le moteur parlera, pour que deux développeurs puissent
écrire un calcul et un adaptateur sans se concerter.

## Trois objets

| Objet | Rôle | Format |
| --- | --- | --- |
| `Instantane` | L'état planifié d'un projet, entrée du moteur | `kiara.contrat-calcul/1` |
| `Resultat` | Dates calculées, alertes, provenance | `kiara.resultat-calcul/1` |
| Projection | L'état tel qu'il se compare à la référence | `kiara.projection.gantt/1` (A08) |

L'`Instantane` est immuable et complet : tout ce qui décide d'une date y figure, rien
d'autre. Le `Resultat` ne modifie jamais l'instantané : il le cite par son empreinte
SHA-256, ce qui rend un résultat vérifiable et rejouable.

## L'instantané

| Champ | Type | Obligatoire | Règle |
| --- | --- | --- | --- |
| `format` | texte | oui | Exactement `kiara.contrat-calcul/1`, sinon refus |
| `version_moteur` | texte | oui | Version du moteur qui a produit l'état, pour le diagnostic |
| `revision` | entier | oui | Révision de planification Kiara lue à la construction |
| `projet` | objet | oui | `cle`, `nom`, `devise`, `debut_reference` |
| `calendrier` | objet | oui | `semaine` (sept booléens, lundi d'abord) et `feries` |
| `taches` | liste | oui, peut être vide | Voir ci-dessous |
| `liens` | liste | oui, peut être vide | Arêtes du graphe, une seule liste |
| `ressources`, `affectations`, `absences` | listes | oui, peuvent être vides | Voir ci-dessous |

`debut_reference` est **une entrée**, jamais un résultat : la fiche projet de Kiara écrit
`planned_end_date` et `start_date` (raccord B01), et le moteur doit les lire comme des
contraintes.

### Une tâche

| Champ | Type | Défaut | Sens |
| --- | --- | --- | --- |
| `cle` | texte | — | Identité stable ; UUID Kiara, jamais un rang |
| `nom` | texte | — | Libellé métier |
| `type` | `tache`, `groupe`, `jalon` | `tache` | Un groupe n'a pas de durée propre, un jalon vaut un instant |
| `duree` | entier ≥ 0 | 1 | **Jours ouvrés**, pas jours calendaires |
| `parent` | texte ou `null` | `null` | Hiérarchie d'affichage et de regroupement |
| `contrainte` | objet ou `null` | `null` | `date` ISO et `code` 0 à 3 |
| `avancement` | entier 0–100 | 0 | Pourcentage saisi, jamais recalculé |
| `priorite` | texte | `normale` | Libellé métier, sans effet sur les dates |
| `responsable` | texte ou `null` | `null` | Personne responsable, distincte des ressources affectées |
| `debut` | date ISO ou `null` | `null` | Début stocké ; le moteur le recalcule, c'est une entrée |
| `debut_observe`, `fin_observee` | dates ou `null` | `null` | Réalisé constaté, **jamais** recalculé |
| `cout_manuel` | texte décimal ou `null` | `null` | Conservé tel quel, deux décimales |

Trois règles mesurées sur la référence passent dans le contrat :

1. **Un jalon vaut `duration="0"` et `meeting="true"`** (A05). Le contrat sépare les deux
   notions : `type: jalon` suffit, la durée doit valoir zéro, et l'écart est signalé.
2. **Seul le code de contrainte `1` déplace une tâche**, et il l'emporte sur un lien fort
   (A05). Les codes 0, 2 et 3 sont conservés sans effet, pour ne pas perdre l'information
   de la référence ; leur sémantique n'est pas inventée.
3. **La durée est ouvrée, la fin affichée est inclusive** (A05, A07). Le contrat ne
   stocke que `debut` et `duree` ; `fin_exclusive` et `fin_affichee` sont des résultats.

### Un lien

| Champ | Type | Règle |
| --- | --- | --- |
| `predecesseur`, `successeur` | clés de tâche | Absence = alerte bloquante |
| `type` | 1 à 4 | 1 début-début, 2 fin-début, 3 fin-fin, 4 début-fin (mesuré A05) |
| `decalage` | entier, signe libre | Jours ouvrés, négatif admis (mesuré A05) |
| `fermete` | `forte` ou `souple` | La référence écrit `Strong` / `Rubber` ; la projection traduit une fois |

Le lien est porté par le prédécesseur dans les fichiers de la référence, mais le contrat
le tient dans une **liste unique** : un graphe se lit, se trie et se compare mieux qu'une
liste d'attributs imbriqués.

### Calendrier, ressources, absences

- `semaine` : sept booléens, lundi → dimanche, `true` = jour travaillé. La référence écrit
  l'inverse (`sun="1"` signifie chômé) : la traduction se fait à la frontière, une fois.
- `feries` : dates civiles ISO, triées, sans doublon. Les jours ouvrés exceptionnels ne
  sont pas au contrat tant qu'ils ne sont pas mesurés : `<days>` est resté non qualifié.
- `Ressource` : `cle`, `nom`, `role`, `courriel`, `telephone`, `taux` (paires nom/valeur,
  décimales à 10⁻⁶). Le rôle est le `function` de la référence, c'est-à-dire un identifiant
  de rôle, pas un texte libre (A06).
- `Affectation` : `tache`, `ressource`, `role`, `charge` (pourcentage), `responsable`.
  Une charge négative est invalide ; une charge supérieure à 100 est une surcharge, pas une
  erreur.
- `Absence` : `ressource`, `debut`, `fin`, dates civiles, `fin` ≥ `debut`. Mesuré en A06 :
  une absence est conservée et **ne déplace aucune date** ; le contrat ne lui donne donc
  aucun effet sur le calcul, seulement sur la charge future.

## Le résultat

| Champ | Type | Sens |
| --- | --- | --- |
| `format` | texte | `kiara.resultat-calcul/1` |
| `version_moteur`, `revision` | texte, entier | Traçabilité de la passe |
| `variante` | `planifie` ou `realise` | Deux lectures du même instantané |
| `instantane_empreinte` | SHA-256 | Le résultat ne vaut que pour cet instantané |
| `taches` | liste de `DateTache` | Triées par clé |
| `alertes` | liste d'`Alerte` | Triées par chemin puis code |

`DateTache` porte `debut`, `fin_exclusive`, `fin_affichee`, `duree`, `jalon`, `raison`,
et recopie `debut_observe` / `fin_observee` quand ils existent.

La **raison** répond à la question de GAN-H02 (« pourquoi cette date ? »). Vocabulaire
fermé, un seul motif par date :

| Raison | Sens |
| --- | --- |
| `saisie` | La date vient d'un début stocké, sans lien ni contrainte qui la déplace |
| `lien` | Une dépendance impose la date |
| `contrainte` | Le code de contrainte `1` impose la date |
| `debut-projet` | La tâche part du début de référence |
| `calendrier` | La date a été décalée par un jour chômé |
| `groupe` | La date est héritée des enfants, le groupe n'a pas de durée propre |
| `non-planifiee` | Aucune date ne peut être produite (cycle, calendrier bloqué, tâche isolée) |

### Variantes planifié et réalisé

`planifie` lit `debut` et calcule ; `realise` ne calcule **rien** : il recopie les dates
observées et les rend comparables au plan. Un résultat `realise` sans date observée est
vide, pas faux. Le contrat refuse toute autre valeur, pour qu'aucun écran n'invente un
troisième mode.

## Alertes

Une alerte porte `code`, `gravite`, `chemin`, `message`. `bloquant` interdit de calculer
ou de publier ; `avertissement` laisse continuer en affichant le motif. Le vocabulaire est
fermé : ajouter un code demande de mettre à jour le contrat et ses exemples.

| Code | Gravité | Déclencheur |
| --- | --- | --- |
| `FORMAT_INCONNU` | bloquant | Le document n'annonce pas le format attendu |
| `CLE_VIDE`, `DOUBLON_CLE` | bloquant | Objet non référençable ou clé en double |
| `DATE_INVALIDE` | bloquant | Date qui n'est pas `AAAA-MM-JJ` valide |
| `DUREE_NEGATIVE` | bloquant | Durée ouvrée négative |
| `PARENT_INCONNU`, `CYCLE_HIERARCHIE` | bloquant | Hiérarchie cassée |
| `LIEN_VERS_TACHE_INCONNUE`, `LIEN_SUR_SOI` | bloquant | Graphe incohérent |
| `TYPE_LIEN_INCONNU`, `FERMETE_INCONNUE` | bloquant | Vocabulaire de lien hors contrat |
| `AFFECTATION_ORPHELINE` | bloquant | Affectation ou absence sans tâche ou ressource |
| `CHARGE_INVALIDE` | bloquant | Charge négative, avancement hors 0–100 |
| `ABSENCE_INVERSEE` | bloquant | Fin d'absence avant son début |
| `CALENDRIER_SANS_JOUR`, `CALENDRIER_INCOMPLET` | bloquant | Aucun jour travaillé, semaine incomplète |
| `LIMITE_DEPASSEE` | bloquant | Volume au-delà des bornes ci-dessous |
| `TYPE_TACHE_INCONNU` | bloquant | Type hors `tache`, `groupe`, `jalon` |
| `JALON_AVEC_DUREE`, `GROUPE_AVEC_DUREE` | avertissement | Durée incohérente avec le type, conservée |
| `CONTRAINTE_INCONNUE` | avertissement | Code de contrainte non documenté |
| `RESSOURCE_SANS_ROLE` | avertissement | Charge non imputable à un rôle |

## Bornes de taille

La référence n'en publie aucune : elles viennent du coût de la projection et de la
lisibilité d'un écran unique, et elles sont donc **nôtres**.

| Volume | Borne | Raison |
| --- | --- | --- |
| Tâches | 2 000 | Au-delà, un tableau unique n'est plus lisible ; GAN-B05 devra paginer |
| Liens | 8 000 | Quatre liens par tâche en moyenne, marge comprise |
| Ressources | 500 | Le sélecteur de ressource reste utilisable |
| Affectations | 10 000 | Cinq affectations par tâche en moyenne |
| Absences | 2 000 | Quatre par ressource |
| Instantané sérialisé | 4 000 000 caractères | Reste sous la limite de corps d'API prévue en B06 |

Une borne dépassée est une alerte `bloquant`, pas une troncature silencieuse.

## Ordre et précision

Mêmes règles que la projection A08, pour qu'un état se compare sans transformation :

- tâches triées par clé (numérique quand la clé est `res:12`), liens par prédécesseur puis
  successeur puis type puis décalage puis fermeté, ressources par clé, affectations par
  tâche puis ressource, absences par ressource puis début ;
- dates civiles ISO, sans heure ni fuseau ;
- durées et décalages entiers ;
- charges et taux arrondis à 10⁻⁶ ; coûts manuels en texte à deux décimales ;
- deux sérialisations du même instantané donnent le même texte et la même empreinte.

## Exemple

Le témoin complet est [`instantane-temoin.json`](../../tests/gantt/contrat/instantane-temoin.json).
Réduit à l'essentiel :

```json
{
  "format": "kiara.contrat-calcul/1",
  "revision": 12,
  "projet": {"cle": "prj-demo-a08", "nom": "Projet témoin du contrat",
             "devise": "EUR", "debut_reference": "2026-11-23"},
  "calendrier": {
    "semaine": {"lundi": true, "mardi": true, "mercredi": true, "jeudi": true,
                "vendredi": true, "samedi": false, "dimanche": false},
    "feries": ["2026-11-25"]
  },
  "taches": [
    {"cle": "t-lot", "nom": "Lot de travaux", "type": "tache", "duree": 4,
     "parent": "t-groupe", "contrainte": {"date": "2026-11-23", "code": 1},
     "debut": "2026-11-23"}
  ],
  "liens": [
    {"predecesseur": "t-lot", "successeur": "t-jalon", "type": 2,
     "decalage": 0, "fermete": "forte"}
  ],
  "ressources": [{"cle": "res:1", "nom": "Camille Roy", "role": "Concepteur",
                  "taux": {"standard": 40.5}}],
  "affectations": [{"tache": "t-lot", "ressource": "res:1", "role": "Concepteur",
                    "charge": 33.333333, "responsable": true}],
  "absences": [{"ressource": "res:1", "debut": "2026-11-23", "fin": "2026-11-25"}]
}
```

Sur ce témoin, le lot finit le 27 novembre 2026 après quatre jours ouvrés
(23, 24, 26 et 27). Le lien fin-début fort sans décalage place le jalon au
30 novembre. Le fichier GanttProject d’entrée indique le 4 décembre et la
réouverture dans GanttProject 3.3.3330 calcule également le 30 novembre. La
durée de la phase compte quatre jours ouvrés. Dans Kiara, la fin de la phase
inclut la date du jalon. GanttProject affiche le dernier jour travaillé, le
27 novembre.

## L’adaptateur de lecture (GAN-B05)

Le lecteur commun de `services/gantt/projection.py` produit l’état de départ
de l’éditeur, des rapports et des projections de lecture, à une même révision.
`legacy.py` conserve le contrat HTTP historique et filtre les coûts pour les
opérateurs sans droit financier.

| Source | Données utilisées |
| --- | --- |
| `projects`, `tasks` | Identités et titres |
| `project_task_plans` | Dates, priorité, responsable, parent et état actif. Les anciens écrans mettent à jour ces champs. |
| `project_planning_task_details` | Contrainte, dates réelles, ordre et métadonnées Gantt. Dates et parent servent aussi de repli quand le plan historique est absent. |
| `milestones` | Titre et date. Prévision, date contractuelle puis échéance héritée. La date contractuelle reste un engagement métier distinct du calcul. |
| `project_planning_task_edges`, `project_planning_milestone_edges` | Liens entre les éléments visibles du projet |
| `project_planning_milestone_parents` | Groupe d’un jalon, restauré avec les identifiants du projet de destination |
| `project_planning_resources`, `_allocations`, `_absences` | Ressources, taux, charges et absences |
| `project_planning_calendars`, `project_planning_states` | Semaine de travail, jours fériés, jours exclus et révision. Le calendrier Standard est prioritaire. |

La durée d’une tâche datée compte les jours ouvrés entre son début et sa fin,
bornes incluses. Les groupes explicites calculent leur enveloppe à partir des
enfants. Le moteur fournit les dates affichées à l’éditeur et aux rapports.
Le fichier `.gan` conserve la convention de durée du format GanttProject.

Le schéma ERP 13 crée la table de rattachement lors de la migration Gantt.
Les archives qui portent un rattachement utilisent la section Gantt v2.
Les archives sans rattachement gardent la section v1. À la restauration,
les dates de l’historique, les rattachements et les opérations d’annulation
retrouvent les identifiants du projet de destination. Les identifiants de
demande et les empreintes des reçus restent ceux de l’écriture d’origine.
Un rattachement perdu
par une version antérieure peut être rétabli en fusionnant le fichier source
qui porte encore la hiérarchie. Après restauration d’une sauvegarde ERP 12
ou antérieure, les rattachements saisis depuis cette sauvegarde se récupèrent
avec le candidat ERP 13 et une archive récente.

Une tâche sans date n'est jamais datée par défaut : elle entre dans `taches_sans_date`,
sa raison vaut `non-planifiee` et sa fin affichée reste vide.

### Trois projections ciblées

| Méthode | Usage | Contenu | Ce qu'elle n'expose pas |
| --- | --- | --- | --- |
| `pour_tableau()` | Colonne gauche du diagramme | Clé, nom, début, fin affichée, durée, jalon, parent, avancement, priorité, nombre d'alertes bloquantes | Charges, coûts, raisons, métadonnées d'échange |
| `pour_assistant()` | Réponse « pourquoi cette date » | Mêmes dates, raison, marqueur sans date, jalon métier, alertes nommées, calendrier | Détail des tables, identifiants techniques internes |
| `pour_export()` | Comparaison et export | Projection `kiara.projection.gantt/1` complète | Rien de plus que le format A08 |

**Budget de requêtes** : une par table lue, soit douze au plus, indépendamment du nombre de
tâches. Un test charge un projet de 31 tâches puis de 1 tâche et vérifie le même nombre de
requêtes ; un autre vérifie qu'aucune donnée d'un second projet n'apparaît dans la réponse.

## Ce qui est exclu du contrat

| Objet | Pourquoi |
| --- | --- |
| Styles, couleurs, colonnes, largeurs | Aucun effet sur les dates ; la projection les ignore déjà |
| Baselines et journal | Objets de comparaison, pas de calcul ; GAN-F07 et C13 |
| Coûts calculés | La référence ne les écrit nulle part (écart A03-5) ; rien à comparer |
| Propriétés personnalisées | Grammaire propre à la référence (écart A03-2) |
| Calendriers territoriaux | Inventaire A01 seulement ; le contrat n'a qu'une semaine type |
| Jours ouvrés ajoutés | Non mesurés : `<days>` reste non qualifié (A05) |

## Points ouverts

1. **Charge par jour.** Le contrat porte une charge en pourcentage ; A06 a mesuré des
   affectations multiples conservées sans calcul. Répartir une charge sur des jours est
   une décision de GAN-C09, pas du contrat.
2. **Durée en heures.** Kiara stocke `planned_hours` ; le contrat ne connaît que des jours
   ouvrés. La conversion est une décision de GAN-C02, à écrire avant B03.
3. **Contraintes 0, 2 et 3.** Conservées sans effet ; leur sémantique réelle reste à
   mesurer sur l'interface de la référence (écart A05 ouvert).
4. **Multi-projets.** Une arête interprojet est prévue par B03 ; le contrat ne décrit
   qu'un graphe. Il faudra une règle explicite, pas une exception implicite.

## Conséquences pour la suite

1. **GAN-B03 doit produire cet instantané**, pas une structure voisine : mêmes noms, mêmes
   unités, mêmes clés. Les tables ajoutent l'identité d'échange et l'ordre, pas un second
   vocabulaire.
2. **GAN-B05 remplit les listes** depuis les lignes `TaskPlan` / `MilestonePlan` et projette
   au format A08 ; son test de recette est déjà écrit : comparer sans écart sur un cas
   mesuré.
3. **GAN-B06 expose `Resultat`** tel quel : un aperçu est un `Resultat` non appliqué, avec
   la même empreinte d'instantané, pour qu'un jeton d'aperçu ne puisse pas servir à
   appliquer autre chose.
