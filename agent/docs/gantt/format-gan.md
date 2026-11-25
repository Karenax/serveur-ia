# Format `.gan` observé et profils documentaires

Carte **GAN-D01** · Relevé le 24 novembre 2026 sur le poste de Fred, corpus de
`tests/fixtures/gantt` (84 fichiers, 4 répertoires) et archive de référence 3.3.3330.

**Statut : quatre profils déclarés, classes et prouvés.** Un fichier `.gan` se classe
aujourd'hui par son enveloppe — racine, version, encodage, locale, sections présentes — avec
ses diagnostics ; la lecture XML bornée arrive avec D02. Rien n'est réécrit : le module ouvre
le fichier en binaire, lit au plus 8 Mio et rend une empreinte SHA-256 de ce qu'il a lu.

## 1. Enveloppe observée

Tous les fichiers du corpus partagent la même enveloppe :

| Élément | Valeur observée |
| --- | --- |
| Déclaration | `<?xml version="1.0" encoding="UTF-8"?>` |
| Encodage réel | UTF-8, **sans BOM** |
| Racine | `<project>` |
| Version | `3.3.3330` |
| Locale | `fr_FR` |
| Fin de ligne | LF, un seul nœud racine, sections dans l'ordre de la liste ci-dessous |

Attributs de la racine rencontrés : `name`, `company`, `webLink`, `view-date`, `view-index`,
`gantt-divider-location`, `resource-divider-location`, `version`, `locale`.

## 2. Profils reconnus

| Profil | Reconnaissance | Traitement |
| --- | --- | --- |
| `ganttproject-3` | racine `project`, version majeure `3` | profil de référence, lu par D02 |
| `ganttproject-2` | racine `project`, version majeure `2` | classé, non prouvé : aucune fixture, lecture refusée tant que D02 ne l'a pas couverte |
| `ganttproject-sans-version` | racine `project` sans attribut `version` | classé avec diagnostic `version absente de la racine` |
| `inconnu` | racine absente ou étrangère, version non couverte, fichier vide ou illisible | jamais deviné : un diagnostic nomme la cause |

Un fichier d'une version non couverte reste lisible comme document, mais il n'est pas
interprété : le diagnostic `version non couverte: …` accompagne le profil `inconnu`.

## 3. Encodages et variantes

Ordre de décision de `lire_profil` :

1. **BOM** — `EF BB BF` (utf-8-sig), `FF FE` / `FE FF` (utf-16), `FF FE 00 00` / `00 00 FE FF`
   (utf-32) : le BOM gagne sur la déclaration et le profil porte `bom=True`.
2. **Déclaration XML** — `encoding="…"` dans les 1 024 premiers octets, normalisée en
   minuscules (`ISO-8859-1` devient `iso-8859-1`).
3. **Défaut** — `utf-8` sans déclaration.

Aucun réencodage n'a lieu : le module décode pour classer, jamais pour réécrire. Un fichier de
plus de 8 Mio est analysé sur ses 8 premiers Mio et porte le diagnostic
`fichier tronque a 8388608 octets pour analyse`.

## 4. Ordre documentaire des sections

`description`, `view` (une à trois occurrences), `calendars`, `tasks`, `resources`, `roles`,
`allocations`, `vacations`, `taskproperties`, `dependencies`. L'ordre est celui de
GanttProject 3.3 ; `SECTIONS` le fige et le profil rend les sections **présentes, dans
l'ordre du fichier**. Une absence de `tasks` est signalée, jamais corrigée.

## 5. Unités et conventions mesurées

| Notion | Écriture | Unité |
| --- | --- | --- |
| Date | `start`, `view-date`, `<date year month date>` | `AAAA-MM-JJ`, calendrier local |
| Durée | `duration` | jours ouvrés ; `0` = jalon |
| Avancement | `complete` | entier 0 à 100 |
| Charge | `allocation load` | pourcentage `0.0` à `100.0`, décimal point |
| Décalage de lien | `depend difference` | jours, négatif observé (−2, +3) |
| Type de lien | `depend type` | `1` à `4` |
| Dureté | `depend hardness` | `Strong`, `Rubber` |
| Calendrier | `day-type id`, `default-week sun…sat` | `0` ouvré, `1` chômé |
| Jour férié | `<date … type="HOLIDAY"/>` | date explicite |
| Contrainte de tâche | `thirdDate`, `thirdDate-constraint` | date ISO et code `0` à `3` |

Attributs de tâche observés : `id`, `uid`, `name`, `meeting`, `start`, `duration`, `complete`,
`expand`, `thirdDate`, `thirdDate-constraint`.
Attributs de ressource : `id`, `name`, `function`, `contacts`, `phone`.
Attributs d'affectation : `task-id`, `resource-id`, `function`, `responsible`, `load`.

## 6. Champ par champ : ce que Kiara en fait

| Champ | Lu (A05/A06) | Écrit | Préservé | Écart assumé |
| --- | --- | --- | --- | --- |
| `task id`, `uid` | oui | non | oui | l'identité Kiara est la clé d'échange, pas `uid` |
| `task name` | oui | non | oui | libellé métier conservé tel quel |
| `task start`, `duration` | oui | non | oui | recalcul seulement sur demande explicite (C13) |
| `task complete` | oui | non | oui | avancement saisi, jamais recalculé |
| `task meeting`, `expand` | non | non | oui | préférences d'affichage |
| `thirdDate`, `thirdDate-constraint` | oui (contrainte) | non | oui | `date-constraint` traduit en contrainte du contrat |
| `depend type`, `difference`, `hardness` | oui | non | oui | couverture des quatre types prouvée en C07 et C15 |
| `allocation load`, `responsible` | oui | non | oui | charge de travail, coûts en C10 |
| `calendars` (`day-type`, `days`) | oui | non | oui | fériés explicites seulement |
| `roles`, `vacations` | oui (rôle, absence) | non | oui | — |
| `description`, `view`, `taskproperties` | non | non | oui | décor de l'application |

L'écriture d'un `.gan` complet n'est pas ouverte : aucune carte du lot D ne la demande avant
D03, et le corpus d'échange A07 montre que les exports passent aujourd'hui par CSV, MPX, PDF
et HTML. Tant que l'écriture n'existe pas, aucun fichier n'est modifié — la seule preuve
opposable est l'empreinte stable.

## 7. Diagnostics opposables

| Diagnostic | Cause | Effet |
| --- | --- | --- |
| `lecture impossible: …` | fichier absent ou droits insuffisants | profil `inconnu`, `octets=0` |
| `fichier vide` | zéro octet | profil `inconnu` |
| `aucun element racine` | pas de balise ouvrante | profil `inconnu` |
| `racine inattendue: …` | racine étrangère | profil `inconnu` |
| `version absente de la racine` | pas d'attribut `version` | profil `ganttproject-sans-version` |
| `version non couverte: …` | version majeure inconnue | profil `inconnu` |
| `locale absente de la racine` | pas d'attribut `locale` | profil conservé |
| `section tasks absente` | document non planifié | profil conservé |
| `fichier tronque a …` | plus de 8 Mio | analyse partielle déclarée |

## 8. Lecture XML bornée

`gantt/gan/xml_input.py` lit le document derrière un profil connu, avec des limites
opposables, et rend un `Document` gelé : racine, profil, nombre d'éléments, profondeur,
octets et empreinte. Le parseur est celui de la bibliothèque standard, alimenté en mode
événementiel : chaque `start` compte et vérifie les bornes, chaque `end` décrémente la
profondeur.

| Limite | Valeur | Refus |
| --- | --- | --- |
| Octets du fichier | 8 Mio | `octets` |
| Profondeur d'imbrication | 64 | `profondeur` |
| Éléments | 20 000 | `elements` |
| Longueur d'un texte ou d'un attribut suivi | 1 000 000 | `texte` |
| Attributs sur un élément | 128 | `attributs` |

Ce qui est neutralisé :

- **Aucun chargement externe.** Une déclaration `DOCTYPE` est refusée avant analyse, donc
  aucune DTD distante ou locale n'est ouverte ; aucune fonction du module n'ouvre d'autre
  fichier que celui demandé et le module n'importe aucune bibliothèque réseau.
- **Aucune expansion d'entité.** `<!ENTITY` est refusé, et toute référence nommée hors
  `amp`, `lt`, `gt`, `quot`, `apos` l'est aussi.
- **Les URI restent des données.** `webLink`, `file:///…` dans une description ou un lien
  sont rendus tels quels, jamais suivis.
- **Rien n'est réécrit.** Le fichier est lu en binaire, décodé selon le profil, jamais
  réencodé ; l'empreinte rendue est celle des octets lus.

Codes de refus du module : `lecture`, `vide`, `octets`, `profil`, `encodage`, `doctype`,
`entite`, `syntaxe`, `elements`, `profondeur`, `texte`, `attributs`. Un refus de syntaxe
porte la ligne et la colonne d'expat quand elles existent ; les autres nomment la limite et
l'élément fautif.

## 9. Métadonnées et réglages du projet

`gantt/gan/read_project.py` lit les métadonnées et les réglages derrière un `Document` déjà
borné et affecte chaque champ à une seule portée : `partageable` quand le champ décrit le
projet pour tous, `preference_locale` quand il ne décrit que la machine de l'utilisateur.

| Champ | Source | Portée | Exemple mesuré |
| --- | --- | --- | --- |
| Nom | attribut `name` | partageable | `Untitled Gantt Project` |
| Organisation | attribut `company` | partageable | vide dans le corpus |
| Description | élément `<description>` | partageable | `Palette 2027 : réunion, congés` |
| Lien | attribut `webLink` | partageable | `http://` |
| Locale | attribut `locale` | partageable | `fr_FR` |
| Version | attribut `version` | partageable | `3.3.3330` |
| Date d'affichage | `view-date` | préférence locale | `2026-11-24` |
| Index de vue | `view-index` | préférence locale | `0` |
| Séparateur Gantt | `gantt-divider-location` | préférence locale | `351` |
| Séparateur ressources | `resource-divider-location` | préférence locale | `300` |
| Vues, colonnes, options, zoom | éléments `<view>`, `<field>`, `<option>` | préférence locale | `gantt-chart`, `zooming-state="default:2"` |

Règles tenues :

- un champ appartient à **une seule** portée : `partageables()` et `preferences()` sont
  disjoints, et `portee(champ)` refuse un nom inconnu plutôt que de deviner ;
- les attributs bruts de la racine (`brut`) et de chaque colonne (`attributs`) sont conservés
  tels quels, pour qu'une réexportation équivalente reste possible sans reconstruire le
  fichier à partir de valeurs typées ;
- un champ absent rend `None` ou la chaîne vide selon son type, jamais une valeur inventée ;
- la date d'affichage est une préférence : sur `m2-fs-base-entree`, elle vaut `2026-11-24`
  alors que la première tâche commence le `2026-11-20` — la confondre avec la date du projet
  décalerait la chronologie ;
- les accents, les espaces et les URL sont conservés sans normalisation.

## 10. Tâches, groupes, jalons et liens

`gantt/gan/read_tasks.py` rend les définitions de champs puis les tâches, dans l'ordre du
fichier et avec leur niveau de hiérarchie. Un groupe est une `<task>` sans `duration` dont
les `<task>` enfants portent la suite ; un jalon est une tâche de `duration="0"`.

| Champ | Source | Règle |
| --- | --- | --- |
| Identifiant | attribut `id` | unique dans le fichier, sinon refus `tasks` |
| UID | attribut `uid` | conservé tel quel, non utilisé comme identité Kiara |
| Nom | attribut `name` | homonymes admis : l'identifiant fait foi |
| Niveau, parent | imbrication des `<task>` | niveau 1 à la racine, `parent` = identifiant du groupe |
| Début | attribut `start` | date ISO, refus `tasks/task[n]/start` sinon |
| Durée | attribut `duration` | entier positif ou nul, absent pour un groupe |
| Jalon | `duration="0"` | marqueur déduit de la durée, jamais d'une couleur |
| Avancement | attribut `complete` | entier 0 à 100 |
| Contrainte | `thirdDate`, `thirdDate-constraint` | date ISO et code 0 à 3 |
| Déplié, réunion | `expand`, `meeting` | booléens `true`/`false` |
| Notes | élément `<notes>` | texte conservé, accents compris |
| Couleur | attribut `color` | conservée pour l'affichage |
| Champs | `<taskproperty id value>` | rattachés à leur définition `taskproperties`, sinon refus |
| Liens | `<depend id type difference hardness>` | type 1 à 4, décalage entier signé, dureté `Strong` ou `Rubber` |

Nature des quatre liens : `1` fin-début, `2` début-début, `3` fin-fin, `4` début-fin. La
résolution des références, les cycles et les liens orphelins sont du ressort de D06 : ce
module rend le lien tel qu'il est écrit, avec l'identifiant du prédécesseur.

Les erreurs sont localisées : un chemin `tasks/task[2]/depend[0]/type` désigne le troisième
lien de la troisième tâche, sans ambiguïté avec un homonyme. Une valeur invalide n'est jamais
corrigée ni ignorée en silence.

## 11. Calendrier de projet et exceptions

`gantt/gan/read_calendars.py` relit la semaine type et les jours spéciaux, puis confie le
temps de travail à `CalendrierTravail` (C01) : les jours ouvrés relus sont donc ceux du
moteur, et non un second calcul qui pourrait diverger.

**Semaine type.** `<calendars><day-types><default-week sun … sat>` porte sept codes où `0`
signifie travaillé et `1` chômé. Le lecteur les rend lundi d'abord, comme le contrat.

**Deux emplacements de jours fériés coexistent, et un seul compte :**

| Emplacement | Exemple | Effet mesuré |
| --- | --- | --- |
| `<calendars><date year month date type="HOLIDAY"/>` | `m16`, `m17` | appliqué |
| `<calendars><day-types><days><date …/></days>` | `m11` | **ignoré** par la référence, conservé et signalé |

Le mois est lu tel qu'il est écrit, en base un : `month="10"` tombe en octobre (`m17`). Sur
la période du 23 au 30 novembre 2026, `m16` rend quatre jours ouvrés — le 25 est férié — et
`m11` en rend cinq : son férié n'était pas au bon emplacement. `m11` produit donc un
avertissement `écart A05-m11` et `pret_pour_recalcul` vaut faux.

Un jour `WORKING_DAY` directement sous `<calendars>` devient un jour ajouté ; un type
inconnu est refusé.

**Ce qui est signalé plutôt que corrigé :**

| Situation | Effet |
| --- | --- |
| `<calendars>` absent | semaine du lundi au vendredi, `base_absente=True`, avertissement, recalcul non confirmable |
| Fériés sous `day-types/days` | conservés dans `ignores`, jamais appliqués, avertissement |
| Plusieurs `default-week` | la première retenue, avertissement |
| Jour hors `1..12` ou date impossible | refus `CalendrierInvalide` avec le chemin |
| Code de jour hors `0`/`1` | refus avec le chemin du jour |
| Semaine sans jour travaillé | refus : le planning serait incalculable |

Le calendrier déclare les champs dont dépend le calcul : `semaine`, `feries`, `ajoutes`,
`neutres`. Les absences de ressources (`<vacations><vacation … resourceid>`) ne modifient pas
le calendrier du projet : elles relèvent de D07.

## 12. Relations entre tâches

`gantt/gan/read_links.py` relit les `<depend>` et les résout après lecture de toutes les
tâches. Une arête écrite dans la tâche 0 vers l'identifiant 1 est résolue même si la tâche 1
apparaît plus loin dans le fichier.

**Orientation mesurée (A05).** Le `<depend>` est écrit dans la tâche **prédécesseur** et son
attribut `id` désigne la tâche **successeur**. Le lecteur rend donc `source` = tâche qui porte
l'élément, `cible` = tâche visée, ce qui évite l'inversion classique du fichier.

| Attribut | Sens | Rendu |
| --- | --- | --- |
| `type` | 1 fin-début, 2 début-début, 3 fin-fin, 4 début-fin | `type` et `nature` |
| `difference` | décalage en jours, signé | `difference` |
| `hardness` | `Strong` ou `Rubber` | `durete` et `souple` |

**Rien n'est corrigé ni supprimé.** Un lien cassé, une relation d'une tâche à elle-même, un
doublon ou un cycle restent dans `liens` et sont isolés dans `ecarts` avec la tâche et
l'identifiant concernés :

| Code | Cas | Ce que l'aperçu nomme |
| --- | --- | --- |
| `CIBLE_INCONNUE` | `depend id` absent du fichier | tâche porteuse et identifiant visé |
| `SOI_MEME` | `depend id` égal à sa propre tâche | tâche et identifiant |
| `DOUBLON` | deux liens identiques entre les mêmes tâches | tâche et identifiant |
| `CYCLE` | boucle de précédence | chemin complet, par exemple `0 -> 1` |

`resolus` ne contient que les liens dont la cible existe et qui ne visent pas leur source ;
`par_tache`, `successeurs` et `predecesseurs` s'appuient dessus. Les cycles sont détectés sans
récursion — une chaîne de deux mille tâches ne peut donc pas épuiser la pile — et chaque cycle
n'est rendu qu'une fois.

## 13. Ressources, rôles, affectations et absences

`gantt/gan/read_resources.py` relit les quatre sections qui portent le travail des personnes :

| Section | Attributs lus |
| --- | --- |
| `<resources><resource>` | `id`, `name`, `function`, `contacts`, `phone` |
| `<roles><role>` | `id`, `name` |
| `<allocations><allocation>` | `task-id`, `resource-id`, `function`, `responsible`, `load` |
| `<vacations><vacation>` | `start`, `end`, `resourceid` |

**L'identité est l'`id`, jamais le nom.** Deux ressources peuvent s'appeler « Camille Roy »
avec des rôles distincts : elles restent deux entités, chacune avec son rôle, son contact et
son téléphone.

**Affectations.** La charge est un pourcentage décimal (`50.0` pour une demi-charge), le
responsable un booléen, le rôle celui de l'affectation (`function`) et non celui de la
ressource. Une affectation vers une ressource ou une tâche absente, ou une charge hors de
0 à 100, sort dans `ecarts` avec la ressource et la tâche concernées.

**Taux et protection financière.** Chaque ressource du corpus porte un taux
`<rate name="standard" value="40"/>` : 40 pour la première, 55 pour la seconde. Le taux
`standard` devient `taux`, tous les taux restent dans `taux_detail`, et `taux_porte` vaut vrai
dès qu'une ressource en porte un. Un `rate` d'attribut ou une propriété `rate` sont lus de la
même façon. Aucun de ces champs n'apparaît dans l'aperçu par défaut : `vers_dict()` les omet
et `sans_financier()` rend le même relevé sans taux, pour qu'un public non habilité ne
reçoive aucune donnée financière.

**Rapprochement d'équipe.** `rapprocher(ressources, equipe)` compare les noms sans tenir
compte de la casse ni des espaces multiples et rend, pour chaque ressource, la liste triée des
fiches candidates : vide si aucune, plusieurs entrées si le nom correspond à plusieurs fiches,
auquel cas `multiple` vaut vrai. Le rapprochement ne choisit jamais à la place de
l'utilisateur.

Les refus sont localisés : `resources/resource[1]`, `allocations/allocation[0]/load`,
`vacations/vacation[0]`. Une absence terminée avant de commencer est refusée plutôt que
corrigée.

## 14. Baselines et extensions préservables

`gantt/gan/read_baselines.py` lit les instantanés datés et `gantt/gan/extensions.py` conserve
passivement tout élément hors schéma.

**Baselines.** Le corpus 3.3.3330 n'en contient aucune : la structure acceptée est déclarée et
l'absence est un écart nommé (`AUCUNE_BASELINE`), pas une erreur. Une baseline importée garde
ses propres dates — début, durée, avancement — même quand la tâche courante a été déplacée
ensuite : la liaison se fait par identifiant, la valeur reste celle de l'instantané. Un
identifiant absent du planning courant est signalé (`TACHE_INCONNUE`) et listé dans
`taches_inconnues` ; une tâche de baseline sans date est signalée (`TACHE_SANS_DATE`).

**Attributs retenus, un par un.** La structure déclarée est nommée : `id`, `name`, `date` pour
la baseline ; `id`, `start`, `duration`, `complete` pour ses tâches. Un attribut en plus n'est
pas inventé ni ignoré : il est listé dans `attributs_hors_schema` et signalé
(`ATTRIBUT_HORS_SCHEMA`). L'écriture s'en sert — elle refuse une baseline qu'elle ne saurait
pas rendre telle quelle.

**Extensions.** Tout élément absent de `SCHEMA` est conservé tel quel : balise, chemin,
attributs, texte, `opaque=True`. Il n'est jamais parcouru comme une structure et jamais
exécuté : une extension qui contient une `<task>` ne crée aucune tâche. Une référence
explicite (`task-id`, `resource-id`, `depends-on`, `ref`) vers un objet absent produit
`REFERENCE_INVALIDE` ; une extension hors des sections connues produit `PORTEE_INCONNUE`.

Le corpus ne contient aucune extension : `SCHEMA` couvre exactement les balises observées,
`previous` à la racine et `task` imbriquée des groupes comprises.

## 15. Assemblage et rapport d'import

`gantt/gan/reader.py` réunit les lecteurs déjà écrits et rend un `DocumentImporte` :
profil, projet, tâches, liens, calendrier, ressources, baselines, extensions, constats,
cardinalités, période, dates sauvegardées et version de profil.

**Un fichier peut porter plusieurs erreurs, et l'aperçu les montre toutes.** Une section
illisible produit un constat d'`erreur` à son emplacement, les autres sections restent
lisibles, et aucune exception ne remonte : un `duration="trois"` donne
`SECTION_ILLISIBLE` sur `tasks/task[0]/duration` sans empêcher la lecture du projet. Un XML
tronqué rend `FICHIER_ILLISIBLE` et un document vide de sections.

**Le rapport est trié et stable** par sévérité (`erreur`, `avertissement`, `information`),
puis par emplacement et par règle. Deux lectures du même fichier rendent exactement les mêmes
constats.

| Sévérité | Exemples de règles |
| --- | --- |
| `erreur` | `FICHIER_ILLISIBLE`, `SECTION_ILLISIBLE` |
| `avertissement` | `LIEN_VERS_ABSENT`, `LIEN_SUR_SOI`, `LIEN_EN_DOUBLE`, `CYCLE`, `CHARGE_HORS_BORNES`, `RESSOURCE_ABSENTE`, `TACHE_ABSENTE`, `FERIE_IGNORE`, `CALENDRIER_ABSENT`, `BASELINE_TACHE_ABSENTE`, `EXTENSION_HORS_SECTION`, `EXTENSION_REFERENCE_INVALIDE` |
| `information` | `PROFIL`, `BASELINE_ABSENTE`, `EXTENSION_PRESERVEE` |

**Dates sauvegardées, pas recalculées.** `dates_sauvegardees` rend les débuts tels qu'ils
sont écrits et `recalcul_effectue` vaut faux : le rapport ne fait pas passer un calcul pour
une donnée du fichier. La période se déduit des dates sauvegardées et du calendrier relu.

Les cardinalités comptent ce qui a été lu — tâches, jalons, liens, ressources, affectations,
absences, baselines, extensions, constats — et permettent de vérifier qu'un aperçu n'a rien
perdu en silence.

## 16. Rapprochement et diff d'import

`gantt/gan/mapping.py` propose le sort de chaque objet du fichier sans rien appliquer :
appariement par **UID**, jamais par nom, avec quatre modes explicites.

| Mode | Appariement | Créations | Suppressions proposées |
| --- | --- | --- | --- |
| `nouveau` | aucun | tout | aucune |
| `sous_planning` | par UID | les inconnus | aucune |
| `fusion` | par UID | les inconnus | les objets connus absents du fichier |
| `dates_seules` | par UID | aucune | aucune |

**Renommage et remplacement.** Un objet renommé garde son UID : il reste apparié, donc un
réimport identique ne crée aucun doublon. En `fusion`, un objet connu absent du fichier devient
une suppression **proposée**, jamais appliquée d'office : `decision_requise` passe à vrai.

**UID identique venu d'un autre projet.** L'objet n'est pas apparié : il devient `candidat`
avec la raison `UID_AUTRE_PROJET`, pour qu'une collision entre projets ne réécrive pas une
tâche qui n'a rien à voir.

**Homonymes.** Deux ressources de même nom ne sont jamais fondues : chacune devient
`candidat` avec la raison `HOMONYME` et la liste des clés concurrentes.

**Diff depuis la dernière importation.** Avec `origine` (UID → début connu), chaque début
changé est listé `uid: ancienne -> nouvelle`. Les références vers des objets hors périmètre
— liens cassés, affectations orphelines — sortent dans `references_hors_perimetre` au lieu
d'être ignorées.

## 17. Écriture du profil .gan cible

`gantt/gan/writer.py` sérialise un `DocumentImporte` en `.gan` : UTF-8 sans BOM, déclaration
XML, ordre des sections et des attributs celui du profil observé, identifiants de tâches
renumérotés dans l'ordre de lecture avec une table de correspondance.

| Élément | Règle |
| --- | --- |
| En-tête | `<?xml version="1.0" encoding="UTF-8"?>` puis `<project>` avec les attributs bruts |
| Sections | `description`, `view`, `calendars`, `tasks`, `resources`, `roles`, `allocations`, `vacations` |
| Tâches | `id`, `uid`, `name`, `meeting`, `start`, `duration`, `complete`, `expand`, puis `color`, `thirdDate`, `thirdDate-constraint` |
| Hiérarchie | groupes imbriqués réécrits tels quels, `depend` dans le prédécesseur |
| Calendrier | jours appliqués sous `<calendars>`, jours ignorés réécrits sous `day-types/days`, semaine en `0`/`1` |
| Ressources | identité, rôle, contacts, téléphone et `<rate>` par taux |
| Absences | `<vacations><previous/>` puis les `<vacation>` |

**Chaque référence est vérifiée avant écriture.** Un `depend` vers une tâche absente, une
affectation vers une tâche ou une ressource absente refusent l'écriture (`EcritureRefusee`)
au lieu de produire un fichier douteux.

**Les baselines sont réécrites.** La section `baselines` sort dans l'ordre des sections, après
`vacations`, avec les identifiants de tâches remappés comme les liens et les affectations. Une
baseline dont aucune tâche ne subsiste sort dans `rapport` plutôt que d'écrire une section vide.
Deux refus la précèdent : un attribut hors de l'ensemble déclaré, et une tâche de baseline
absente du planning — la même règle que pour un `depend` ou une affectation.

**Ce qui n'est pas réécrit est dit.** Les extensions opaques ne sont pas sérialisables sans
invention : elles sortent dans `rapport`, jamais silencieusement. Deux appels sur le même
document rendent exactement la même chaîne, sans horodatage.

## 18. Aller-retour différentiel

La recette d'aller-retour lit chaque fixture, l'écrit, relit la sortie et compare un état
métier normalisé : niveaux et noms de tâches, débuts, durées, avancements, jalons, notes,
liens traduits en rangs, semaine type, fériés appliqués et ignorés, ressources avec leur taux,
affectations et absences.

| Grandeur | Valeur mesurée |
| --- | --- |
| Fichiers relus et réécrits | 84 |
| Tâches | 177 |
| Liens | 65 |
| Ressources | 20 |
| Affectations | 18 |
| États identiques après aller-retour | 84 sur 84 |

Quatre différences sont assumées et documentées : identifiants renumérotés (table de
correspondance rendue), extensions opaques non réécrites (nommées dans le rapport), ordre et
indentation normalisés, fériés ignorés réécrits au même endroit. Une baseline est désormais
réécrite : elle n'est plus une différence, et un fichier qui en porte revient tel qu'il est
parti.
Le détail, les mesures et les réserves sont dans [resultats-gan.md](resultats-gan.md).

## 19. Import complet côté serveur

`gantt/gan/import_service.py` transforme un fichier téléversé en aperçu
sélectionnable : bornes de taille (`LIMITE_OCTETS`) et d'opérations
(`MAX_OPERATIONS` = 200), lecture par fichier temporaire effacé, rapprochement puis
traduction en opérations `tache_creer` / `tache_modifier` du moteur.

| Route | Rôle |
| --- | --- |
| `POST /imports/preview` | lire le `.gan`, rapprocher, rendre opérations, constats, cardinalités, `decision_requise` |
| `POST /imports/apply` | appliquer par la transaction commune de C13, ou refuser |

Le service n'écrit jamais la base : l'aperçu ne mute rien, l'application passe par
`apply.appliquer` et la transaction de l'appelant. Un remplacement d'ensemble reste proposé
avec `decision_requise`, jamais décidé par le service. La conservation du document source est
refusée explicitement (501) tant qu'aucun stockage n'est branché : aucune copie n'est écrite
en silence.

## 20. Export d'une révision

`gantt/gan/export_service.py` part d'un instantané du contrat et écrit un `.gan` UTF-8 sans
BOM : projet, calendrier, tâches renumerotées, liens remappés, ressources avec leurs taux,
affectations et absences. Le nom porte le projet et la révision (`Projet_fictif-r7.gan`), et
l'empreinte est celle des octets produits.

La route `POST /exports/gan` exige `access.require_exports`, vérifie la révision attendue,
puis rend le fichier avec `Content-Disposition`, l'empreinte, la révision, la taille, le profil
et le nombre d'avertissements en en-têtes. Le choix du profil est une entrée de la requête ;
les avertissements sont rendus avec le fichier, jamais remplacés par lui.

Ce que le profil ne porte pas sort dans `rapport` : coût manuel, devise non euro, contrainte de
tâche non mesurée, priorité. Rien n'est inventé dans le fichier.

## 21. Code et preuves

| Élément | Emplacement |
| --- | --- |
| Module de profils | [profiles.py](../../backend/app/services/gantt/gan/profiles.py) |
| Lecteur XML | [xml_input.py](../../backend/app/services/gantt/gan/xml_input.py) |
| Lecteur projet | [read_project.py](../../backend/app/services/gantt/gan/read_project.py) |
| Lecteur des tâches | [read_tasks.py](../../backend/app/services/gantt/gan/read_tasks.py) |
| Lecteur calendrier | [read_calendars.py](../../backend/app/services/gantt/gan/read_calendars.py) |
| Lecteur des liens | [read_links.py](../../backend/app/services/gantt/gan/read_links.py) |
| Lecteur des ressources | [read_resources.py](../../backend/app/services/gantt/gan/read_resources.py) |
| Lecteur des baselines | [read_baselines.py](../../backend/app/services/gantt/gan/read_baselines.py) |
| Extensions préservées | [extensions.py](../../backend/app/services/gantt/gan/extensions.py) |
| Assemblage et rapport | [reader.py](../../backend/app/services/gantt/gan/reader.py) |
| Rapprochement d'import | [mapping.py](../../backend/app/services/gantt/gan/mapping.py) |
| Écriture du .gan | [writer.py](../../backend/app/services/gantt/gan/writer.py) |
| Aller-retour | [resultats-gan.md](resultats-gan.md) |
| Import serveur | [import_service.py](../../backend/app/services/gantt/gan/import_service.py), [project_gantt_imports.py](../../backend/app/routers/project_gantt_imports.py) |
| Export serveur | [export_service.py](../../backend/app/services/gantt/gan/export_service.py), [project_gantt_exports.py](../../backend/app/routers/project_gantt_exports.py) |
| Recettes | [test_gan_profiles.py](../../tests/gantt/test_gan_profiles.py) — onze tests ; [test_gan_xml.py](../../tests/gantt/test_gan_xml.py) — dix-huit tests ; [test_gan_project.py](../../tests/gantt/test_gan_project.py) — douze tests ; [test_gan_tasks.py](../../tests/gantt/test_gan_tasks.py) — dix-neuf tests ; [test_gan_calendars.py](../../tests/gantt/test_gan_calendars.py) — dix-sept tests ; [test_gan_links.py](../../tests/gantt/test_gan_links.py) — onze tests ; [test_gan_resources.py](../../tests/gantt/test_gan_resources.py) — treize tests ; [test_gan_baselines_extensions.py](../../tests/gantt/test_gan_baselines_extensions.py) — treize tests ; [test_gan_reader.py](../../tests/gantt/test_gan_reader.py) — neuf tests ; [test_gan_mapping.py](../../tests/gantt/test_gan_mapping.py) — treize tests ; [test_gan_writer.py](../../tests/gantt/test_gan_writer.py) — dix tests ; [test_gan_roundtrip.py](../../tests/gantt/test_gan_roundtrip.py) — six tests ; [test_gantt_full_import.py](../../tests/test_gantt_full_import.py) — neuf tests ; [test_gantt_export_api.py](../../tests/test_gantt_export_api.py) — neuf tests |
| Corpus | [fixtures/gantt](../../tests/fixtures/gantt) — 84 `.gan`, classés sans diagnostic |
| Racines du corpus | A05 planification, A06 ressources, A04 natif, A07 échange |

Reproduction :

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest tests/gantt/test_gan_profiles.py tests/gantt/test_gan_xml.py tests/gantt/test_gan_project.py tests/gantt/test_gan_tasks.py tests/gantt/test_gan_calendars.py tests/gantt/test_gan_links.py tests/gantt/test_gan_resources.py tests/gantt/test_gan_baselines_extensions.py tests/gantt/test_gan_reader.py tests/gantt/test_gan_mapping.py tests/gantt/test_gan_writer.py tests/gantt/test_gan_roundtrip.py tests/test_gantt_full_import.py tests/test_gantt_export_api.py -q
```

Limites de ces cartes : la classification ne valide pas le XML, D02 s'en charge ; aucune baseline
réelle n'a été observée, la structure acceptée reste déclarée et le restera tant qu'une
fixture n'aura pas été produite par la référence ;
ne couvre pas la version 2 faute de fixture, et ne prétend pas épuiser les variantes de
GanttProject — seule la 3.3.3330 est mesurée. Les fichiers produits par d'autres outils
(MPX, CSV) restent du ressort du lot G.
