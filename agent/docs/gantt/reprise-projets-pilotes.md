# Reprise des plannings existants du pilote (GAN-I04)

Préparer l'arrivée des plannings réels : inventorier les copies, relever les versions,
choisir deux profils représentatifs, rapprocher personnes et jalons, importer sur un
environnement de recette, expliquer les écarts et faire valider les dates par un
référent métier.

## Inventaire des copies disponibles

Constat au 25 novembre 2026 : **aucune copie de planning réel n'est présente dans le
dépôt**. Le seul corpus `.gan` disponible est celui des fixtures de recette, produit par
la distribution de référence.

| Source | Fichiers | Version | Octets | Ce que c'est |
| --- | --- | --- | --- | --- |
| `agent/tests/fixtures/gantt/` | 84 | GanttProject 3.3.3330 | 244 881 | Cas de recette : ordonnancement, ressources, échanges, natif |
| plannings du pilote | 0 | — | — | à fournir par l'opérateur référent |

Totaux du corpus, calculés par `maintenance/inventaire_gantt.py` :

```json
{"fichiers": 84, "octets": 244881, "profils": ["3.3.3330"],
 "totaux": {"taches": 177, "liens": 65, "jalons": 4, "ressources": 20,
            "affectations": 18, "absences": 2, "baselines": 0, "extensions": 0,
            "constats": 172},
 "fichiers_avec_constat_a_traiter": 4}
```

Quatre fichiers portent un constat à traiter, tous volontaires : trois décrivent un
cycle (`CYCLE`) et un un jour férié ignoré par la référence (`FERIE_IGNORE`). Ce sont
les cas limites de la recette, pas des fichiers de production.

## Méthode d'inventaire, reproductible

```bash
cd "D:/Serveur IA"
python maintenance/inventaire_gantt.py --json toolchain/preuve-i04/inventaire.json "D:/copies/*.gan"
```

Le script ouvre chaque fichier avec le lecteur de production, ne le modifie pas, et
écrit une ligne par fichier avec sa famille, sa version, ses cardinalités, son empreinte
SHA-256 et ses constats. Le test `maintenance/tests/test_inventaire_gantt.py` vérifie
qu'un fichier inventorié garde sa taille, son empreinte et sa date de modification.

Sur les copies du pilote, l'inventaire doit répondre avant tout import :

| Question | Où lire la réponse |
| --- | --- |
| de quelle version vient le fichier ? | champ `profil` et `famille` de chaque ligne |
| combien de tâches, jalons, liens, ressources ? | `cardinalites` |
| le fichier porte-t-il des constats bloquants ? | `constats_a_traiter` |
| est-ce bien la copie annoncée ? | `sha256` |

## Deux profils représentatifs retenus

Faute de copies pilotes, deux profils du corpus servent de répétition générale. Ils
couvrent les deux formes de planning que le pilote annonce.

| Profil | Fichier | Contenu | Ce qu'il éprouve |
| --- | --- | --- | --- |
| A — projet en chaîne | `scheduling/m13-chaine-3-entree.gan` | 3 tâches, 2 liens, 2 993 octets | enchaînement, dates calculées, import complet |
| B — projet avec personnes | `resources/r1-ressources-entree.gan` | 2 tâches, 2 ressources, 2 affectations, 3 394 octets | rapprochement des personnes, charge, absence de jalon |

## Simulation d'import, avant et après

Aperçu produit par `import_service.apercu_import(contenu, mode="nouveau")` le
25 novembre 2026 :

| Profil | Octets | Tâches | Liens | Jalons | Ressources | Affectations | Opérations | Décision requise |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 2 993 | 3 | 2 | 0 | 0 | 0 | 3 `tache_creer` | non |
| B | 3 394 | 2 | 0 | 0 | 2 | 2 | 2 `tache_creer` | non |

Les deux aperçus ne portent aucun constat bloquant : deux informations par fichier
(`BASELINE_ABSENTE`, `PROFIL`). Le profil lu est `ganttproject-3 3.3.3330` dans les
deux cas.

## Écarts à expliquer au référent avant import

| Écart | Constat mesuré | Traitement |
| --- | --- | --- |
| I04-1 liens non rejoués — **levé** | un `.gan` de 2 liens produit maintenant 2 opérations `lien`, persistées | aucun geste : les liens arrivent avec le fichier |
| I04-2 jalons créés comme tâches — **levé** | le type est posé : un jalon est créé comme jalon, un groupe comme groupe | aucun geste |
| I04-3 ressources et affectations non rejouées — **levé** | les ressources, absences et affectations sont traduites puis persistées | vérifier les homonymes : un nom déjà pris fait refuser le lot |
| I04-4 calendrier non rejoué | le calendrier est lu et compté, jamais appliqué : le contrat n'a pas d'opération de calendrier | recopier semaine type et fériés dans l'éditeur de calendrier avant d'appliquer |
| I04-5 baselines ignorées | `baselines: 0` sur tout le corpus, l'information `BASELINE_ABSENTE` est systématique | aucune action ; prévenir si un fichier pilote en contient |
| I04-6 application des créations impossible — **levé** | l'application persiste désormais tâches, jalons, liens, ressources, affectations et absences, et refuse seulement ce qui n'est ni créé par le lot ni connu du projet | repérer les refus : parent absent, homonyme, clé trop longue — le message les nomme |

Ces écarts sont verrouillés par `test_l_import_gan_ne_produit_que_des_operations_de_taches`
dans `agent/tests/test_gantt_integration.py` : une évolution de l'import fera échouer ce
test et forcera la mise à jour de cette page.

## Ce qu'un import peut réellement écrire

Un import `.gan` écrit désormais la structure : tâches, groupes, jalons, liens,
ressources avec leurs absences, affectations. Le mode **Dates seules** reste le plus
prudent — il ne touche ni la structure ni les personnes — et **Complet**, **Nouveau
planning** ou **Sous-planning** créent ce qui manque. Ce qui n'est pas rejoué : le
calendrier du fichier (aucune opération de calendrier au contrat), les baselines, et le
document source, dont la conservation reste refusée.

Refus possibles, tous nommés : parent absent du projet, ressource homonyme, clé de plus
de 36 caractères, tâche citée que le lot ne crée pas.

## Réexport

Après import, le réexport `.gan` reprend l'instantané Kiara. L'aller-retour
écriture → relecture est prouvé sur le corpus par les tests de
`agent/tests/gantt/test_gan_roundtrip.py` et par `agent/tests/test_gantt_export_api.py`.
Le réexport ne restitue que ce que Kiara porte : les liens et les ressources doivent
donc avoir été recréés, sinon ils manquent au fichier produit.

## Validation par le référent métier

À faire avec l'opérateur, sur les copies pilotes, dans cet ordre :

1. lire l'inventaire et confirmer les versions ;
2. ouvrir la même copie dans GanttProject et noter dates, jalons, personnes ;
3. lancer l'aperçu d'import et comparer les nombres de la page avec l'écran ;
4. traiter les écarts I04-1 à I04-5 avant d'appliquer ;
5. après import, comparer les dates de livraison et l'historique ;
6. signer la ligne du projet dans `suivi-deploiement.md`.

Tant que l'étape 1 n'a pas eu lieu, cette page décrit une méthode éprouvée sur fixtures,
pas une reprise réelle : aucun planning du pilote n'a encore été repris.

## Limites

- Aucune copie pilote disponible : les chiffres viennent du corpus de recette.
- Les deux profils retenus sont des fixtures de 2 et 3 tâches, pas des projets de
  plusieurs dizaines de tâches.
- Aucun rapprochement de personnes réelles n'a été fait ; aucune personne du corpus
  n'existe dans un annuaire Kiara.
- La relecture métier des dates n'a pas eu lieu.
