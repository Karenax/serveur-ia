# Contrats gelés pour le travail parallèle (GAN-B09)

Carte **GAN-B09** · Rédigé le 24 novembre 2026, après acceptation de A08 et de B02 à B08.

**Statut : contrats gelés pour le jalon J1.** Un lot C, D ou E peut démarrer sur des
données simulées sans attendre un autre lot. Ce document dit ce qui est figé, où, qui
possède chaque fichier partagé, comment un changement de contrat se demande et quelles
commandes prouvent que rien n'a bougé.

Ce que ce gel ne couvre pas : le codec `.gan` (lot D), les écrans (lot E), les formats
d'échange CSV, MPX, PDF (lot G) et l'assistant (lot H). Leurs contrats naîtront de leurs
propres cartes ; ils s'appuieront sur ceux-ci sans les renégocier.

## 1. Contrats en vigueur

| Contrat | Version | Fichier de référence | Code | Preuves |
| --- | --- | --- | --- | --- |
| Instantané de calcul | `kiara.contrat-calcul/1` | [contrat-calcul.md](contrat-calcul.md) | [domain.py](../../backend/app/services/gantt/domain.py) | 26 tests `tests/gantt/contrat/` |
| Résultat de calcul | `kiara.resultat-calcul/1` | [contrat-calcul.md](contrat-calcul.md) | [domain.py](../../backend/app/services/gantt/domain.py) | 26 tests, dont un témoin JSON |
| Projection comparable | `kiara.projection.gantt/1` | [recette-reference.md](recette-reference.md) | [projection.py](../../backend/app/services/gantt/projection.py) | 10 tests `tests/gantt/test_projection.py` |
| Modèle de données | 7 tables additives | [modele-donnees.md](modele-donnees.md) | [project_planning_models.py](../../backend/app/project_planning_models.py) | 12 + 8 tests modèles et migration |
| Commandes et réponses | 9 commandes, 4 réponses | [api.md](api.md) | [project_planning_schemas.py](../../backend/app/project_planning_schemas.py) | 27 tests sur 23 cas JSON |
| Habilitations et aperçus | 6 facultés, jeton `kga1` | [droits.md](droits.md) | [access.py](../../backend/app/services/gantt/access.py) | 31 tests `tests/test_gantt_access.py` |
| Archive projet | enveloppe `10`, section `agent-project-gantt/1` | [archive.md](archive.md) | [project_planning_archive.py](../../backend/app/services/project_planning_archive.py) | 11 cas dans `tests/test_project_planning_archive.py` |
| Migration | additive, idempotente, sauvegardée | [modele-donnees.md](modele-donnees.md) | [project_planning_migration.py](../../backend/app/services/project_planning_migration.py) | 8 tests, aucune exécution sur la base utilisateur |
| Jours ouvrés | `CalendrierTravail` (extension interne) | — | [calendar.py](../../backend/app/services/gantt/calendar.py) | 16 tests `tests/gantt/test_calendar.py` |

### Ce qui est exactement figé

1. **Noms de champs et de formats.** Renommer un champ, un format ou une facette de
   jeton est une rupture : elle exige une nouvelle version de format, pas une correction
   silencieuse. Les champs inconnus sont refusés (`DomainInput`), donc un ajout de champ
   est aussi une rupture côté client.
2. **Unité et forme des valeurs.** Dates civiles `AAAA-MM-JJ`, durées entières en jours,
   heures prévues séparées, charges en pourcentage de 0 à 1 000, montants décimaux,
   fermeté `forte`/`souple`, types de lien `1` à `4`, contraintes `0` à `3`.
3. **Ordre stable.** Toute liste produite par le moteur ou la projection est triée par clé
   stable : le même instantané donne le même document, octet pour octet.
4. **Séparation lecture / écriture.** `projection.py` lit sans écrire et ne décide d'aucune
   date. Un calcul rend un `Resultat` et ne touche jamais la base. Une commande applique un
   delta dans la transaction de révision existante.
5. **Autorité des identités.** Les UUID Kiara font autorité ; un identifiant externe
   (`scheme`, `external_id`) sert au rapprochement et ne remplace jamais un UUID.

## 2. Interfaces attendues du moteur

Le lot C écrit dans `agent/backend/app/services/gantt/` et `agent/tests/gantt/`. Pour que
les lots D et E puissent travailler en parallèle, ces interfaces sont arrêtées ici. Elles
sont pures : aucune n'importe SQLAlchemy, aucune ne lit d'environnement, aucune ne modifie
son argument.

| Module | Rôle | Signature de référence |
| --- | --- | --- |
| `gantt/calendar.py` | Jours ouvrés | `prochain(calendrier, jour) -> date`, `precedent(calendrier, jour) -> date`, `decaler(calendrier, jour, jours) -> date`, `compter(calendrier, debut, fin_exclue) -> int` |
| `gantt/intervals.py` | Dates et durées | `fin_exclue(debut, duree, calendrier) -> date`, `fin_affichee(fin_exclue, duree) -> date`, `normaliser(tache) -> Intervalle` |
| `gantt/graph.py` | Graphe | `index(taches, liens) -> Graphe`, `ordre(graphe) -> list[str]`, `cycles(graphe) -> list[list[str]]` |
| `gantt/dependencies.py` | Quatre liens | `borne(lien, dates_predecesseur, calendrier) -> Borne` |
| `gantt/constraints.py` | Contraintes et priorités | `appliquer(tache, borne, calendrier) -> Decision` |
| `gantt/scheduler.py` | Ordonnancement complet | `calculer(instantane) -> Plan` |
| `gantt/critical_path.py` | Chemin critique et marges | `analyser(plan) -> Analyse` |
| `gantt/resource_load.py` | Charges des ressources | `charges(plan) -> Charges` |
| `gantt/costs.py` | Coûts | `couts(plan, *, couts_manuels=None, heures_par_jour=8.0) -> Couts` |
| `gantt/explain.py` | Explications | `expliquer(plan, tache, *, analyse=None) -> tuple[Explication, ...]`, `comparer(avant, apres, *, complet=False) -> tuple[Explication, ...]` |
| `gantt/simulation.py` | Simulation sans mutation | `simuler(instantane, operations) -> Simulation` |
| `gantt/apply.py` | Application d'un lot | `appliquer(db, project_id, demande) -> dict` |
| `gantt/legacy.py` | Raccords historiques | `instantane_projet(db, project_id) -> Instantane` |
| `gantt/summaries.py` | Groupes | `enveloppes(graphe, intervalles, calendrier, *, groupes=None, archivees=(), avancements=None)`, `complet(...)` |
| `gantt/gan/profiles.py` | Profils `.gan` | `lire_profil(chemin) -> Profil`, `inventaire(chemins) -> list[Profil]` |
| `gantt/gan/xml_input.py` | Lecture XML bornée | `lire_document(chemin, *, limites=None) -> Document` |
| `gantt/gan/read_project.py` | Métadonnées et réglages | `lire_projet(chemin, *, document=None) -> Projet` |
| `gantt/gan/read_tasks.py` | Tâches et liens | `lire_taches(chemin, *, document=None) -> Taches` |
| `gantt/gan/read_calendars.py` | Calendrier de projet | `lire_calendrier(chemin, *, document=None) -> CalendrierGan` |
| `gantt/gan/read_links.py` | Résolution des liens | `lire_liens(chemin, *, taches=None) -> Liens` |
| `gantt/gan/read_resources.py` | Ressources et affectations | `lire_ressources(chemin, *, document=None, taches=None) -> Ressources`, `rapprocher(ressources, equipe)` |
| `gantt/gan/read_baselines.py` | Baselines | `lire_baselines(chemin, *, document=None, taches_connues=None) -> Baselines` |
| `gantt/gan/extensions.py` | Extensions préservables | `lire_extensions(chemin, *, document=None, taches=None, ressources=None) -> Extensions` |
| `gantt/gan/reader.py` | Assemblage et rapport | `lire_document_importe(chemin) -> DocumentImporte` |
| `gantt/gan/mapping.py` | Rapprochement d'import | `proposer(document, *, mode, connues=(), origine=None, projet='') -> Proposition` |
| `gantt/gan/writer.py` | Écriture du .gan | `ecrire_document(document) -> Ecriture` |
| `tests/gantt/test_gan_roundtrip.py` | Aller-retour | 84 fixtures, six tests, écarts D13-1 à D13-5 |
| `gantt/gan/import_service.py`, `routers/project_gantt_imports.py` | Import complet | `apercu_import(contenu, *, mode, connues, origine, projet) -> Apercu`, routes `preview` et `apply` |
| `gantt/gan/export_service.py`, `routers/project_gantt_exports.py` | Export `.gan` | `exporter(instantane, *, profil, locale) -> Export`, route `exports/gan` |

**Note du 24 novembre 2026 (C01).** `calendar.py` est écrit et ne change aucune signature
du tableau : il ajoute `CalendrierTravail` (jours ajoutés, récurrents annuels, jours
neutres), `liste`, et les conversions `vers_contrat` / `depuis_contrat`. Les jours
spéciaux restent internes : `vers_contrat` les refuse plutôt que de les perdre, car le
contrat mesuré ne porte que la semaine type et les fériés.

**Note du 24 novembre 2026 (C03).** `graph.py` est écrit et ne change aucune signature du
tableau : `index` rend un `Graphe` immuable, `ordre` reste l'ordre de calcul stable, et le
module ajoute `cycles`, `cycles_hierarchiques`, `diagnostics`, `depuis_instantane`,
`CheminErreur` et `Noeud`. Un cycle qui mêle contenance et précédence bloque l'ordre ; une
boucle de groupes seule reste un diagnostic.

**Note du 24 novembre 2026 (C02).** Correction de signature décidée par l'intégrateur : la
fin affichée ne se déduit pas de la seule fin exclusive, il faut le début, la durée et le
calendrier. `intervals.py` expose donc `fin_affichee(debut, duree, calendrier, *, jalon=False)`
et `fin_exclue(...)`, plus `intervalle`, `duree`, `normaliser`, `planifier`, `sans_date` et
`diagnostics`. Aucun autre contrat ne change.

**Note du 24 novembre 2026 (C04).** `dependencies.py` existe. Sa signature réelle est
`borne(lien, predecesseur, duree_successeur, calendrier)` : la forme gelée ne portait pas la
durée du successeur, indispensable aux types fin-fin et début-fin.
Le module ajoute `bornes`, `contrainte`, `proposee` et `ecart`. Deux règles mesurées y sont
inscrites : un lien `souple` propose une date mais ne contraint pas (la référence l'applique
parfois et l'ignore parfois), et aucun calendrier propre à une ressource n'a été observé, donc
seul le calendrier du projet s'applique.

**Note du 24 novembre 2026 (C05).** `constraints.py` remplace la signature gelée
`appliquer(tache, borne, calendrier)` par `decider(tache, plancher, *, engagement=None,
figee=None)`, qui rend une `Decision` avec la règle gagnante et ses contradictions ;
`decider_bornes` et `contrainte_dure` complètent le module. Les codes 0, 2 et 3 restent sans
effet, comme mesuré, et sont signalés au lieu d'être appliqués.

**Note du 24 novembre 2026 (C06).** Un huitième module est déclaré au tableau :
`summaries.py` calcule les enveloppes de groupes (début, fin exclusive, fin affichée,
durée), la progression et l'héritage vers les liens. La progression est une
spécification Kiara, pas une mesure : moyenne pondérée par la durée ouvrée, moyenne
simple à défaut de durée, aucune valeur inventée pour un groupe vide. Les enfants
archivés sont exclus par une liste explicite, le contrat ne portant pas cet état.

**Note du 24 novembre 2026 (C07).** Le module d'ordonnancement s'appelle finalement
`scheduler.py`, comme la carte le prévoit, et rend un `Plan` : instantané recalculé,
intervalles, enveloppes de groupes, diagnostics et ordre de calcul. La politique d'arrêt est
fixée : cycle, boucle de groupes ou valeur illisible lèvent `ContratInvalide` sans plan
partiel ; les incohérences de données deviennent des diagnostics nommés.

**Note du 24 novembre 2026 (C08).** `critical_path.py` rend une `Analyse` : fin et début de
projet, marges par tâche, chaîne critique, exclusions, avertissements et divergences. La
règle est une spécification Kiara, pas une mesure : borne tardive transmise par les seuls
liens forts selon leur type, marge totale en jours ouvrés, marge libre limitée aux
successeurs fin-début forts, toute tâche de marge nulle critique. Groupes et tâches non
datées sont exclus et signalés ; un lien dont une extrémité est exclue ne transmet rien. Le
paramètre est un `Plan` de C07 : l'analyse ne modifie aucune date.

**Note du 24 novembre 2026 (C09).** `resource_load.py` rend un relevé `Charges` : charge,
capacité, utilisation et dépassement par jour, agrégats par semaine ISO et par rôle, total
par ressource et pour le projet, surcharges nommées. La règle est une spécification Kiara,
la référence n'écrivant aucune charge : un jour-ressource par jour ouvré, une charge
d'affectation en pourcentage, une absence qui annule la capacité sans déplacer les dates.
Le rôle retenu est celui de l'affectation, à défaut le rôle actuel de la ressource.

**Note du 24 novembre 2026 (C10).** `costs.py` rend un relevé `Couts` : coût calculé, coût
saisi et coût retenu par tâche, totaux pour le projet, avertissements de taux. Le coût
saisi se lit dans le champ `cout_manuel` du contrat, qu'un dictionnaire explicite peut
compléter ou corriger. Les montants sont des `Decimal` arrondis à deux décimales au plus proche ; les heures par
jour sont une constante réglable de huit, la référence ne publiant ni unité ni précision.
Un coût saisi remplace le calculé, et sur un groupe il remplace la somme des enfants :
aucun montant n'est compté deux fois. `vers_dict(avec_couts=False)` retire montants et
devise, la faculté des coûts restant la seule à les ouvrir.

**Note du 24 novembre 2026 (C11).** La signature gelée de `explain.py` est corrigée :
`expliquer(plan, tache, *, analyse=None)` prend le `Plan` de C07, la clé de tâche et
l'`Analyse` de C08 facultative, et rend des `Explication` triées, chacune avec un code de
cause stable (`CONTRAINTE`, `PREDECESSEUR`, `CALENDRIER`, `SAISIE`, `GROUPE`, `SANS_DATE`,
`DUREE`, `CRITIQUE`, `MARGE`, `STABLE`). `comparer(avant, apres, *, complet=False)` rend les
mêmes objets pour un écart entre deux plans, la référence portant le prédécesseur ou la
contrainte qui a déplacé la date. `Explication.vers_alerte()` rend la forme `Alerte` du
contrat, ce qui remplace la liste d'alertes de la signature d'origine.

**Note du 24 novembre 2026 (C12).** `simulation.py` rend une `Simulation` : révision, version
du moteur, projection recalculée, `Diff` (changements de C11, tâches ajoutées ou retirées,
troncature), diagnostics et `Alerte`. Le condensat du résultat est le `preview_sha256` du
contrat B06 : il couvre la révision, le moteur, la projection, le diff et les diagnostics.
Bornes : deux cents opérations, cinq cents changements détaillés et la limite de caractères
du contrat. La route `POST /api/v1/projects/{project_id}/gantt/simulate` ne lit ni n'écrit la
base : elle vérifie la faculté `simulation`, la révision attendue, puis émet le jeton `kga1`
avec `access.emettre_jeton_apercu`. Les opérations ne portent que des champs du contrat ;
l'annulation reste réservée à l'application (C13).

**Note du 24 novembre 2026 (C13).** `apply.py` écrit sous le verrou de
`planning_revision.begin_change` : révision vérifiée, incrément atomique, une transaction.
La demande rejoue la simulation et compare le condensat et la version du moteur avant
d'écrire ; un identifiant déjà appliqué rend le résultat du journal, sans nouvelle écriture,
et un identifiant réutilisé avec un autre contenu est refusé. Les dates des tâches connues
vont dans `TaskPlan` et `PlanningTaskDetail` ; les jalons liés passent par
`milestones.apply_dates`, donc par `MilestoneChange` avec preuve, sans toucher aux visas
existants. `PlanningChange` garde l'avant, l'après, la demande, le condensat et le nombre
d'opérations. Une tâche créée par la simulation n'a pas encore d'identité stable : son
application est refusée avec la liste des clés inconnues, plutôt qu'appliquée à moitié. La
route `POST /gantt/apply` ouvre la transaction, commit ou rollback, et rend le résultat du
contrat B06.

**Note du 24 novembre 2026 (C14).** `legacy.py` lit les tables existantes et rend un
`Instantane` : tâches avec `TaskPlan` (dates, parent, priorité, jalon lié), jalons métier,
calendrier du projet, liens, ressources, affectations et absences. La durée d'une tâche se
déduit de sa fin affichée et du calendrier ; une tâche sans date reste non planifiée. La
révision est celle de `planning_revision`, donc une écriture historique la fait avancer et
périme tout aperçu. `COMMANDES` déclare l'effet de chaque commande, `calcule` ou `invalide`,
et `effet` refuse une commande inconnue plutôt que de deviner. La route `GET /gantt/state`
expose cet état et sa projection, sans écrire.

**Note du 24 novembre 2026 (C15).** Le moteur est qualifié sur le corpus A05 : trente cas
rendent les dates de la référence, le cycle est refusé, le lien souple ne transmet rien et la
durée de groupe prédécesseur diverge d'un jour. Les budgets sont mesurés et testés : deux
mille tâches en 42 ms, projection de 517 ko pour une limite de 4 000 000 de caractères. Le
rapport resultats-moteur.md porte les résolutions et les écarts C15-1 à C15-4 ; les tests
test_parity.py et test_properties.py les rendent opposables.

Règles communes, opposables à chaque carte du lot C :

- l'entrée est l'`Instantane` du contrat, jamais un dictionnaire libre ;
- la sortie est un objet du contrat (`Resultat`, `Alerte`, `DateTache`) ;
- un calendrier sans jour ouvré, une date impossible ou un cycle lèvent
  `ContratInvalide` avec un chemin lisible, jamais une exception nue ;
- aucune fonction n'écrit, ne journalise ni ne dépend de l'heure de la machine : la date
  du jour et le fuseau viennent du contexte appelant ;
- les bornes de `LIMITES` sont vérifiées avant tout calcul coûteux.

Les noms de modules sont ceux du plan ; si une carte doit en ajouter un, elle le déclare
dans le tableau ci-dessus avant de l'écrire, jamais après.

**Note du 24 novembre 2026 (D01).** `gantt/gan/profiles.py` ouvre le lot D et ne touche à
aucun contrat de calcul : `lire_profil` classe un fichier `.gan` par son enveloppe — BOM,
encodage déclaré, racine, version, locale, sections présentes — en lecture binaire bornée à
8 Mio, sans parseur XML ni réécriture, et rend un `Profil` gelé avec ses diagnostics.
Quatre profils sont reconnus : `ganttproject-3`, `ganttproject-2`, `ganttproject-sans-version`
et `inconnu`. Les 84 `.gan` du corpus sortent en `ganttproject-3` version 3.3.3330, UTF-8
sans BOM, sans diagnostic ; `format-gan.md` porte le format observé et le devenir de chaque
champ. D02 ajoute la lecture XML bornée, sans changer cette interface.

**Note du 24 novembre 2026 (D02).** `gantt/gan/xml_input.py` lit un `.gan` derrière un
profil connu et rend un `Document` gelé : racine, profil, éléments, profondeur, octets,
empreinte. Les limites sont opposables et surchargeables pour la recette — 8 Mio, profondeur
64, 20 000 éléments, 1 000 000 de caractères, 128 attributs — et chaque dépassement rend un
`Refus` nommé (`octets`, `profondeur`, `elements`, `texte`, `attributs`). `DOCTYPE`, toute
déclaration d'entité et toute référence nommée hors `amp`, `lt`, `gt`, `quot`, `apos` sont
refusés avant analyse : ni chargement externe ni expansion. Un XML invalide rend `syntaxe`
avec la ligne et la colonne d'expat ; un profil non couvert rend `profil`. Le fichier n'est
jamais réécrit et les URI du texte restent des données.

**Note du 24 novembre 2026 (D03).** `gantt/gan/read_project.py` rend un `Projet` gelé à
partir d'un `Document` déjà borné : nom, organisation, description, lien, locale et version
sont **partageables** ; date d'affichage, index de vue, séparateurs, vues, colonnes, options
et zoom sont des **préférences locales**. `portee(champ)` et `champ(nom)` refusent un nom
inconnu par `KeyError` plutôt que de deviner, les deux ensembles sont disjoints, et les
attributs bruts de la racine comme de chaque colonne restent disponibles pour une
réexportation équivalente. Aucune valeur n'est normalisée : accents, espaces et URL sont
conservés tels quels.

**Note du 24 novembre 2026 (D04).** `gantt/gan/read_tasks.py` rend un `Taches` gelé :
définitions de champs de `<taskproperties>`, tâches dans l'ordre du fichier avec niveau et
parent, dates ISO, durée entière, avancement 0 à 100, contraintes, notes, couleur, état
déplié, marqueur de réunion, champs personnalisés rattachés à leur définition et liens
écrits tels quels. Un groupe est une tâche sans durée, un jalon une tâche de durée nulle, et
deux homonymes restent distincts par leur identifiant. `TacheInvalide` nomme le chemin fautif
(`tasks/task[2]/depend[0]/type`) au lieu de corriger une valeur. La résolution des
références, les cycles et les liens orphelins restent à D06.

**Note du 24 novembre 2026 (D05).** `gantt/gan/read_calendars.py` rend un `CalendrierGan`
gelé : semaine type lundi d'abord (`0` travaillé, `1` chômé), jours spéciaux avec leur
emplacement, `seulement_weekends`, `base_absente`, avertissements et un `CalendrierTravail`
C01 pour les jours ouvrés. Un seul emplacement de fériés compte : `<calendars><date …/>` ;
les fériés sous `<calendars><day-types><days>` sont conservés dans `ignores` et signalés
(écart A05-m11), le mois restant lu en base un. `pret_pour_recalcul` vaut faux dès qu'un
avertissement subsiste, ce qui interdit de confirmer un recalcul sans l'avoir vu. Une semaine
sans jour travaillé est refusée plutôt que calculée ; les absences de ressources relèvent de
D07.

**Note du 24 novembre 2026 (D06).** `gantt/gan/read_links.py` résout les `<depend>` après
lecture de toutes les tâches et rend un `Liens` gelé : `liens` (tout ce qui est écrit),
`resolus` (cible existante et différente de la source), `ecarts`, `cycles`, `empreinte`.
L'orientation suit la mesure A05 : `source` est la tâche qui porte le `depend`, `cible` est
l'identifiant visé. Rien n'est corrigé ni supprimé : `CIBLE_INCONNUE`, `SOI_MEME`, `DOUBLON`
et `CYCLE` nomment la tâche et l'identifiant, et les cycles sont détectés sans récursion.

**Note du 24 novembre 2026 (D07).** `gantt/gan/read_resources.py` rend un `Ressources` gelé :
rôles, ressources identifiées par leur `id`, affectations avec charge et responsable,
absences, écarts et empreinte. Chaque ressource porte un taux `standard` (40 et 55 dans le
corpus), lu comme `taux` et conservé dans `taux_detail` ; `sans_financier()` et `vers_dict()`
sans option les retirent de l'aperçu. Une référence absente, une charge hors de 0 à 100 ou
une absence inversée sont nommées, jamais corrigées. `rapprocher(ressources, equipe)` rend
les fiches candidates, multiples comprises, sans choisir à la place de l'utilisateur.

**Note du 24 novembre 2026 (D08).** `gantt/gan/read_baselines.py` rend un `Baselines` gelé :
instantanés datés reliés aux tâches par identifiant, avec `taches_inconnues` et des écarts
nommés (`AUCUNE_BASELINE`, `TACHE_INCONNUE`, `TACHE_SANS_DATE`). Une baseline garde ses dates
même après édition du planning courant. `gantt/gan/extensions.py` conserve passivement tout
élément hors `SCHEMA` — balise, chemin, attributs, texte, `opaque=True` — sans jamais
l'interpréter ni l'exécuter : une `<task>` cachée dans une extension ne crée aucune tâche.
Une référence explicite invalide rend `REFERENCE_INVALIDE`, une extension hors section rend
`PORTEE_INCONNUE`. Le schéma couvre exactement le corpus observé.

**Note du 24 novembre 2026 (D09).** `gantt/gan/reader.py` rend un `DocumentImporte` gelé :
profil, projet, tâches, liens, calendrier, ressources, baselines, extensions, constats,
cardinalités, période, dates sauvegardées, version de profil et empreinte. Une section
illisible devient un constat `SECTION_ILLISIBLE` localisé, les autres restent lisibles, et un
XML tronqué rend `FICHIER_ILLISIBLE` : aucune exception ne sort de l'aperçu et rien n'est
écrit. Les constats sont triés par sévérité, emplacement et règle, donc stables d'une lecture
à l'autre. `recalcul_effectue` reste faux et `dates_sauvegardees` porte les débuts du fichier :
un calcul n'est jamais présenté comme une donnée lue.

**Note du 24 novembre 2026 (D10).** `gantt/gan/mapping.py` rend une `Proposition` gelée :
correspondances, créations, doublons, suppressions proposées, références hors périmètre,
différences depuis la dernière importation, `dates_seules` et `decision_requise`. Quatre modes
sont explicites : `nouveau`, `sous_planning`, `fusion`, `dates_seules`. L'appariement se fait
par UID, jamais par nom : un renommage reste un appariement, un UID d'un autre projet devient
candidat, deux homonymes restent deux candidats. Une suppression n'est que proposée, et
`dates_seules` ne crée ni ne supprime rien. Rien n'est appliqué par ce module.

**Note du 25 novembre 2026 (G13).** `client-qwen/gantt_moteur.py` embarque le moteur dans le
relais : `domain.Instantane.depuis_dict` et `scheduler.calculer`, sans copie ni dépendance
nouvelle. Le document local reste au format `kiara.contrat-calcul/1` ; ses champs hors contrat
(`fin_affichee`, `ordonnance`, `diagnostics`) sont retirés avant le calcul et réécrits après.
Aucun contrat ne change : c'est le même code appelé depuis un autre processus.

**Note du 24 novembre 2026 (D12).** `gantt/gan/writer.py` rend une `Ecriture` : texte XML,
correspondances d'identifiants, rapport et nombre de tâches. L'écriture est déterministe,
encode en UTF-8 sans BOM, respecte l'ordre des sections et des attributs du profil observé,
et renumérote les tâches dans l'ordre de lecture en remappant liens, affectations et champs.
Un `depend` ou une affectation qui ne se résout pas fait échouer l'écriture (`EcritureRefusee`)
plutôt que de produire un fichier incohérent. Les baselines sont réécrites avec les identifiants
renumérotés ; un attribut que le lecteur n'a pas retenu, ou une tâche de baseline absente du
planning, fait échouer l'écriture. Les extensions opaques, elles, ne sont pas réécrites : elles
sont nommées dans `rapport`.

**Note du 24 novembre 2026 (D13).** `tests/gantt/test_gan_roundtrip.py` prouve l'aller-retour
sur les 84 fixtures : même état métier après lecture, écriture et relecture — tâches, liens,
calendrier, ressources, taux, affectations, absences. L'écriture est idempotente sur elle-même
et un réimport avec rapprochement `fusion` ne crée ni doublon ni suppression. Quatre différences
sont documentées : renumérotation avec table, extensions opaques non réécrites, normalisation
d'ordre et d'indentation, fériés ignorés réécrits au même endroit. Une baseline traversait
jusqu'ici l'aller-retour sans être écrite ; elle est désormais réécrite à l'identique. L'ouverture
par GanttProject reste une vérification manuelle, et le profil 2.x n'est pas prouvé faute de
fixture.

**Note du 24 novembre 2026 (D11).** `gantt/gan/import_service.py` et
`routers/project_gantt_imports.py` branchent l'import complet : aperçu borné (taille et 200
opérations), rapprochement D10, traduction en `tache_creer` / `tache_modifier`, puis
application par `apply.appliquer` et la transaction de C13. L'aperçu ne mute rien et
`decision_requise` signale tout remplacement d'ensemble. La conservation du document source est
refusée en 501 tant qu'aucun stockage n'existe. Neuf tests couvrent le service, les bornes, les
modes et la déclaration des deux routes.

**Note du 24 novembre 2026 (D14).** `gantt/gan/export_service.py` et
`routers/project_gantt_exports.py` exportent une révision du contrat en `.gan` : contenu,
nom, type, taille, empreinte, révision, profil et rapport de compatibilité. La route exige
`require_exports`, refuse une révision dépassée en 409, et porte les métadonnées en en-têtes
pour qu'un téléchargement ne soit pas confondu avec un autre. Le profil est un choix explicite
de la requête ; ce que le format ne porte pas est dit dans le rapport. Neuf tests couvrent
métadonnées, déterminisme, tâches, liens, ressources, affectations, absences, calendrier,
rapport et route déclarée.

**Note du 24 novembre 2026 (D15).** `compatibilite-gan.md` réunit la compatibilité visible :
tableau par version (import, export, aller-retour, statut), ce qui est réellement importé puis
réécrit, la procédure d'ajout d'une fixture avec ses empreintes, la marche à suivre pour
expliquer un écart à un utilisateur, les points de montage à brancher pour que l'import et
l'export existent côté écran, et les réserves : profil 2.x classé mais non prouvé, ouverture
réelle par GanttProject non automatisée, baselines et extensions conservées en lecture seule.
Aucun contrat du §1 n'est modifié ; les réserves renvoient aux cartes qui les lèveront (E11,
I07, J2).

**Note du 24 novembre 2026 (E01).** `ux.md` fixe les parcours et les écrans de l'éditeur : vue
Diagramme en troisième onglet de Planification, disposition table et chronologie, vocabulaire
métier, interactions souris et clavier, états vides, d'erreur et de conflit, et tableau de
rapprochement avec l'ancien écran. Aucun contrat du §1 ne change : l'écran lit les mêmes
facultés d'`access.py` et la même projection ; les écarts constatés en recette seront tranchés
en E13.

**Note du 24 novembre 2026 (E02).** `agent/web/src/lib/gantt/` porte le client d'API et les
jeux simulés. Les chemins sont écrits sans préfixe et passent par `agentPath` : le même code
sert sur Windows et sous `/kiara` ou `/agent`. Les erreurs deviennent `ConflitRevision` (409)
et `ErreurGantt` (statut et message) ; l'export lit ses métadonnées dans les en-têtes D14.
Quatorze tests Vitest couvrent chemins, portail, simulation, application, conflit, droits,
annulation, import, export, contrat B06 et jeux simulés. Aucun contrat serveur ne change.

**Note du 24 novembre 2026 (E03).** La vue Diagramme est montée dans `App.tsx` comme troisième
onglet de Planification, chargée à la demande et protégée par `WorkspaceViewBoundary`.
`GanttWorkspace` ne lit que `/gantt/state` et `/gantt/flags`, annule sa requête au changement
de projet et ne requête rien quand la vue est inactive. Le test de navigation qui verrouillait
deux onglets accepte désormais le troisième, sans déplacer les outils du planning hors de leur
menu. Aucun contrat serveur ne change ; l'écriture reste en E07 et E08.

**Note du 24 novembre 2026 (E04).** `TaskTreeTable` rend la hiérarchie et laisse le tri à
l'affichage : l'ordre métier vient des tâches reçues, jamais du tri. Les lignes portent la clé
de la tâche et un index, ce qui conserve focus et sélection au rafraîchissement ; un homonyme
reste deux lignes. Le composant ne commande rien : les écritures restent en E07 et E08, et
`GanttWorkspace` remplace sa table provisoire par celle-ci. Sept tests Vitest couvrent le tout.

**Note du 24 novembre 2026 (E05).** `lib/gantt/timeScale.ts` ne manipule que des jours civils
UTC : `AAAA-MM-JJ` désigne un jour, jamais un instant. Les semaines sont numérotées deux fois,
civile (ISO) et relative au début du projet, parce que les deux servent : situer dans l'année
et suivre le chantier. `Timeline` reçoit les lignes visibles de `TaskTreeTable`, ce qui garde
l'alignement au repli ; elle ne calcule aucune date et n'écrit rien. Aucun contrat ne change.

**Note du 24 novembre 2026 (E06).** `DependenciesLayer` ne dessine que les liens dont les deux
extrémités sont visibles ; les autres sont comptés et dits, pour ne pas laisser croire qu'ils
n'existent plus. Le sens vient de la flèche et du titre, jamais de la couleur seule.
`DependencyEditor` valide avant tout appel : lien sur soi-même, cycle par parcours du graphe,
décalage entier borné à ±3 650 jours, et le formulaire porte `noValidate` pour que les messages
métier priment sur la bulle native. Le workspace garde les liens en brouillon ; l'écriture
passe par C12 et C13 en E08.

**Note du 24 novembre 2026 (E07).** `TaskEditor` n'expose que les champs du contrat B06 :
titre, durée, début, contrainte, priorité, responsable. L'avancement libre, les notes et les
styles ne sont pas dans les schémas de commande ; plutôt que d'afficher des champs qui ne
seraient pas enregistrés, le formulaire le dit et renvoie à la vue Tâches et au fichier `.gan`.
Un ajout de champ serait un changement de contrat, à instruire avant de l'écrire. La conversion
en jalon force une durée nulle, une tâche récapitulative refuse l'édition de sa durée.

**Note du 24 novembre 2026 (E08).** Les gestes de la chronologie se traduisent en opérations du
moteur C12 : `tache_modifier` avec `debut` ou `duree`. `tache_deplacer` n'est pas utilisé pour
un déplacement dans le temps — il change le parent — et cette distinction évite une opération
qui aurait silencieusement déplacé une tâche dans un autre groupe. L'aperçu ne valide rien : il
affiche la simulation, ses raisons et ses alertes, puis Appliquer rejoue le lot avec le condensat
et les jetons du serveur. Un conflit de révision conserve le geste et l'aperçu peut être rejoué.

**Note du 24 novembre 2026 (E09).** `lib/gantt/taskTree.ts` ne manipule que le brouillon :
l'ordre métier reste celui des tâches reçues, et une copie préfixe ses clés pour ne jamais
entrer en collision. Les liens internes suivent la copie ; les liens externes sont listés, pas
recréés. Le retrait d'une tâche n'est pas dans le contrat de commandes : le bouton le dit et
n'agit que sur le brouillon. Une vraie suppression demande une opération nouvelle, à instruire
avant de l'écrire. La multi-sélection de la table reste à brancher.

**Note du 24 novembre 2026 (E10).** Le filtrage est purement local : aucune requête, aucun
changement de contrat. Le chemin critique n'est proposé que si un ensemble de clés est fourni
par le calcul (F08) ; sinon la case est désactivée plutôt que de filtrer à faux. La vue est
mémorisée par projet et par opérateur fourni par le parent : la session n'expose pas
d'identifiant d'opérateur, la clé repose donc sur ce que le parent transmet. Un lien
`?tache=<clé>` sélectionne la tâche après lecture.

**Note du 24 novembre 2026 (E11).** L'import d'écran s'appuie sur l'aperçu D11 puis sur la
simulation C12 et l'application C13 : le mode choisi sert au rapprochement, l'écriture reste la
transaction commune. L'aperçu d'import ne rend ni version de fichier ni projet d'origine, et
l'écran ne les fabrique pas ; il montre ce que le serveur rend. L'export D14 exige une révision
explicite et un profil, et se refuse en 409 sans produire de fichier. Aucun contrat ne change.

**Correction du 25 novembre 2026 (E12, G10).** La partie Rust est désormais livrée et liée :
`maintenance/tauri-dev-env.ps1` fournit l'environnement MSVC, `gantt_files.rs` est déclaré dans
`main.rs`, et `cargo test` exécute vingt-quatre tests, dont les huit du module
(`toolchain/preuve-i05-tauri2/tauri-2.txt`). Les commandes Tauri des dialogues natifs sont
depuis enregistrées : `gantt_commands.rs` ouvre le dialogue, décrit le fichier choisi et
écrit l'export, `build.rs` déclare les deux commandes à la liste de contrôle d'accès, et
`capabilities/gantt-files.json` les autorise pour l'origine locale `http://127.0.0.1:*`.
Ce qui n'est pas prouvé est le parcours réel dans une fenêtre, pas le branchement.

**Note du 24 novembre 2026 (E12).** `lib/gantt/files.ts` applique la même borne et les mêmes
refus sur Windows et sur le portail : 5 Mo, extension `.gan`, pas de dossier système, pas de
partage réseau, pas de chemin de périphérique. Le client natif est optionnel : détecté par
`__TAURI__`, il reçoit `gantt_choisir_fichier` et `gantt_enregistrer_fichier` ; sans lui, le
navigateur télécharge. La partie Rust n'est pas livrée : sur ce poste, `cargo check` échoue au
lien (`link.exe` absent, aucun Visual Studio installé) avant d'atteindre le code du client.
La carte E12 reste donc partielle et le dit.

**Note du 24 novembre 2026 (E13).** `recette-editeur.md` sépare les mesures des réserves :
cent cinq tests verts, compilation, construction et contrôle de textes réussis, lecture de
400 tâches sous 4 s. La recette a corrigé quatre défauts — chronologie rendue deux fois, geste
sans effet dans la même rafale, soumission bloquée par la validation native, aide mêlée au nom
accessible. Aucune capture aux trois résolutions et aucun lecteur d'écran réel n'ont été faits :
aucune conformité WCAG complète n'est annoncée. Aucun contrat serveur ne change.

**Extension du 24 novembre 2026 (F01).** La commande `GanttResourceCommand` reçoit deux champs
optionnels : `rates` (taux par profil, nombres positifs) et `absences` (indisponibilités,
bornes incluses). L'opération moteur `ressource` les accepte déjà pour les taux ; les absences
sont remplacées en bloc pour la ressource, une liste vide les retirant toutes. L'ajout est
rétrocompatible, documenté dans `api.md`, couvert par deux cas de plus dans
`jeux-commandes.json` et deux tests de simulation. Aucun autre contrat ne change.

**Note du 24 novembre 2026 (F02).** Le schéma `GanttAllocationCommand` acceptait déjà
l'action `modifier`, mais le moteur ne la traitait pas. Elle remplace désormais `charge`,
`role` et `responsable` de l'affectation désignée, laisse les champs omis en place et refuse
une affectation absente. Aucun format ne change : un cas de plus dans `jeux-commandes.json`,
deux tests de simulation et une note dans `api.md`.

**Écart F09-1.** Le schéma `GanttCalendarCommand` porte `week` et `holidays` ;
l'opération moteur `calendrier` attend `semaine` (sept booléens, lundi en tête) et
`feries`. L'écran de calendrier envoie la forme du moteur. Corriger le contrat
reviendrait à changer un format gelé : le raccord se fera par une couche de traduction
nommée, pas par un renommage silencieux.

**Écart D07-1.** La première version de D07 affirmait qu'aucun taux n'existait dans le
format : c'était faux, les ressources portent `<rate name="standard" value="40"/>`. Le
lecteur a été corrigé, les tests et la section 13 avec lui.

## 3. Propriété des points partagés

Chaque fichier partagé a un seul propriétaire. Un autre agent le lit, ne l'écrit pas.

| Point partagé | Propriétaire | Règle |
| --- | --- | --- |
| `agent/docs/gantt/` | Intégrateur des contrats | Seul à modifier après ce gel ; toute carte y ajoute une section datée, sans réécrire les contrats |
| `services/gantt/` (moteur) | Intégrateur du moteur (lot C) | Interfaces du §2 ; toute signature nouvelle est annoncée ici avant usage |
| `project_planning_schemas.py`, `routers/` | Intégrateur serveur (C12, C13, D11, D14, G09) | C14 enregistre le routeur principal ; l'intégrateur raccorde ensuite les routeurs des cartes |
| `agent/app/main.py` | Intégrateur serveur | Montage dans l'ordre C14, D11, D14, G09, G12 |
| `project_planning_models.py`, `project_planning_migration.py` | Intégrateur des données (B03, B04) | Une seule migration à la fois, sauvegarde avant DDL, aucune colonne retirée |
| `project_planning_archive.py`, `project_archive.py` | Intégrateur des données (B08) | Une seule évolution d'enveloppe à la fois ; l'ancien format reste importable |
| `agent/tests/fixtures/gantt/` | Gardien des preuves (A04, A05, A07, A08) | Témoin immuable, manifeste et empreinte mis à jour ensemble ; jamais un fichier de la distribution amont |
| `agent/web/src/components/gantt/`, `lib/gantt/` | Intégrateur de l'interface (E03) | Montage dans `App.tsx` réservé à E03 ; préserver l'import de dates existant |
| `AGENTS.md` | Fred | Aucune carte ne le modifie |

Attribution des fronts de travail, telle qu'elle s'applique maintenant :

| Front | Cartes | Dépend de |
| --- | --- | --- |
| Moteur | C01, C03 en parallèle, puis C02, C04 → C15 | Ce document, A08 |
| Fichiers `.gan` | D01, D02 → D15 | Ce document, contrats de calcul |
| Interface | E01, E02 en parallèle | Ce document, jeux JSON de B06 |
| Capacités avancées | F01, F08, H01 dès prérequis | C01 à C07, B09 |
| Qualité | I01 à I09 | Tous les lots, dans l'ordre du plan |

## 4. Changer un contrat

Une modification de contrat se demande, ne se décide pas dans un lot. Procédure, dans
cet ordre :

1. **Constat écrit.** Décrire le cas qui échoue, avec un exemple minimal reproductible :
   un instantané JSON, une commande, un archive ou un appel de fonction. Sans exemple, la
   demande est refusée.
2. **Proposition.** Indiquer le champ ou la signature à changer, la valeur actuelle, la
   valeur souhaitée, et ce que les autres lots doivent faire. Préciser si un simple ajout
   suffit ou si une version de format est nécessaire.
3. **Revue de l'intégrateur.** Vérifier la compatibilité : les archives existantes restent
   importables, les commandes déjà écrites restent valides, aucun lot n'est obligé de
   changer en même temps sans préavis.
4. **Bump de version.** Un changement de sens, de nom ou d'unité incrémente la version du
   format (`/1` → `/2`) et le code accepte les deux en lecture pendant une livraison. Un
   ajout de champ optionnel côté réponse ne demande pas de bump, mais interdit de retirer
   l'ancien champ avant l'intégration des deux clients.
5. **Tests croisés.** Ajouter un cas au jeu concerné et le faire passer dans **deux** lots :
   celui qui produit et celui qui consomme. Mettre à jour ce document et la ligne du
   tableau §1 dans le même commit.
6. **Preuve conservée.** Un témoin JSON modifié garde son ancienne version dans
   `agent/tests/fixtures/gantt/` avec son empreinte, sinon la comparaison A08 ne prouve
   plus rien.

Un changement non documenté ici est un défaut : il sera détecté par les tests croisés et
reverti, même s'il fonctionne localement.

### Changements acceptés

**25 novembre 2026 — écriture des baselines `.gan` (D08, D12).** Constat : un `.gan` portant une
baseline se lisait sans perte, mais l'export la laissait de côté et le disait dans `rapport` ;
un aller-retour ne rendait donc pas le fichier d'origine. Proposition : réécrire la baseline
avec les seuls attributs déclarés par le lecteur (`id`, `name`, `date` ; `id`, `start`,
`duration`, `complete` pour ses tâches), identifiants de tâches remappés comme les liens et les
affectations. Revue : aucun contrat de commande ni de JSON ne change, `baselines` est déjà dans
`SCHEMA`, le corpus n'en contient aucune et les archives existantes restent importables ; pas
de bump de version. Une limite est transformée en refus : un attribut hors de cet ensemble, ou
une tâche de baseline absente du planning, fait échouer l'écriture au lieu de perdre une ligne
en silence. Tests croisés : quatre cas d'écriture — réécriture, aller-retour, référence absente,
attribut hors schéma — et un cas de lecture dans `tests/gantt/test_gan_writer.py` et
`tests/gantt/test_gan_baselines_extensions.py`. Témoins : aucune fixture de référence n'en
porte, la comparaison A08 n'est donc pas affectée.

## 5. Exemple de changement acceptable

Cas : la charge d'une affectation doit accepter une valeur décimale plus fine que le
pourcentage entier.

```text
Avant  : load_percent entier, 0 à 1000
Demande: load_percent décimal, 0 à 1000, trois décimales
Effet  : aucun format ne change, seule la validation s'élargit
Tests  : un cas JSON accepté à 62.375 et un cas refusé à 1000.001
```

Cas inacceptable sans bump : renommer `expected_preview_sha256` en `preview`. Deux clients
et les archives de commandes deviennent incompatibles ; il faut une version d'API et une
période de double lecture.

## 6. Tests inter-lots du jalon J1

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest \
  tests/gantt tests/test_gantt_models.py tests/test_project_planning_gantt_migration.py \
  tests/test_gantt_access.py tests/test_project_planning.py \
  tests/test_project_planning_rules.py tests/test_planning_templates.py -q
```

```bash
cd agent
../toolchain/agent-python/Scripts/python.exe -m pytest \
  tests/test_project_planning_archive.py tests/test_archive_portability.py \
  tests/test_project_archive_transaction.py -q
```

| Commande | Attendu au 24 novembre 2026 |
| --- | --- |
| Première commande | 380 tests passent en 30 s |
| Seconde commande | 64 tests passent en 3 min 30 |
| Total suivi | 444 tests à la dernière mesure (380 + 64), aucun échec |

Un lot qui casse un de ces deux chiffres ne peut pas être intégré : soit il a modifié un
contrat sans le dire, soit il a touché un fichier dont il n'est pas propriétaire.

## 7. Intégrations encore à terminer

| Intégration | État | Carte |
| --- | --- | --- |
| Branchement des routes Gantt | Schémas, droits et archive prêts, aucun routeur Gantt | C12, C13, D11, D14 |
| Partage réel | Faculté `partage` posée, opération non écrite | B07, E13 |
| Coûts projetés | Masquage testé sur données fictives, aucun montant dans la projection | C10, F04 |
| Test TypeScript des commandes | Jeux JSON prêts, `node` absent sur ce poste | E02 |
| Migration de la base utilisateur | Installateur prouvé sur bases isolées, jamais exécuté en production | I03 |
| Fichier `.gan` dans l'archive | Identités d'échange conservées, binaire non recopié | D15, I07 |
| Recette visuelle et accessibilité | Aucun écran Gantt monté | E13 |

## 8. Ce que le gel garantit

- Un lot C peut calculer sur des instantanés produits par B05 sans attendre l'API.
- Un lot D peut lire un `.gan` et produire un instantané sans attendre le moteur.
- Un lot E peut se développer sur les jeux JSON de B06 et les drapeaux de B07, avec des
  réponses simulées, sans attendre les routes.
- Un lot F ou H peut préparer colonnes, coûts et outils IA sur les mêmes objets, à
  condition de ne pas modifier les formats du §1.

Ce que le gel n'autorise pas : écrire dans un fichier d'un autre propriétaire, changer une
unité « pour simplifier », ou brancher une route qui contourne `access.py`.
