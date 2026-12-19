# Livrables du chantier Gantt

Ce répertoire reçoit les livrables du [plan de réalisation du moteur Gantt](../PLAN-GANTT-KIARA.md).
Chaque fichier appartient à une carte ; une carte n'est écrite ici que si son contenu peut
être prouvé maintenant.

| Fichier | Carte | État | Portée |
| --- | --- | --- | --- |
| [reference.md](reference.md) | GAN-A01 | Atteint sur le fond | Distribution figée, installée et observée : menus, raccourcis, boîtes, profils `.gan` |
| [provenance.md](provenance.md) | GAN-A02 | Atteint sur le fond | Règles de provenance, de licence et de fixtures |
| [parite.md](parite.md) | GAN-A03 | Structure | Matrice de parité, aucune ligne validée |
| [regles-calcul.md](regles-calcul.md) | GAN-A05 | Mesuré sur 33 cas | Liens, contraintes, décalages, calendriers, jalons et instabilité du recalcul |
| [regles-ressources.md](regles-ressources.md) | GAN-A06 | Format établi | Ressources, rôles, affectations, absences et coûts ; calculs non mesurables |
| [formats-et-collaboration.md](formats-et-collaboration.md) | GAN-A07 | Écriture mesurée, lecture non prouvée | Cinq exports, impression, importeurs déclarés, WebDAV, Cloud, FTP, écarts A07-1…A07-7 |
| [recette-reference.md](recette-reference.md) | GAN-A08 | Outillé et prouvé sur la référence | Projection comparable, identité par clé ou par nom, écarts localisés, collecte hors production |
| [contrat-calcul.md](contrat-calcul.md) | GAN-B02, B05 | Contrat écrit, lecture outillée | Instantané, résultat, alertes, bornes, ordre stable, adaptateur de lecture et projections ciblées |
| [modele-donnees.md](modele-donnees.md) | GAN-B03 | Tables déclarées et installables | Sept tables additives, contraintes d'intégrité, migration et identité d'échange |
| [api.md](api.md) | GAN-B06 | Schémas écrits, simulation et application branchées (C12, C13) | Neuf commandes typées, aperçu et condensat, erreurs, bornes, jeux JSON |
| [droits.md](droits.md) | GAN-B07 | Habilitations appliquées, routes de simulation et d'application branchées | Matrice des trois rôles, portée projet, jetons d'aperçu signés, masquage financier |
| [archive.md](archive.md) | GAN-B08 | Aller-retour prouvé sur bases isolées | Enveloppe version 10, section Gantt signée, fermeture, remappage, compatibilité |
| [contrats-valides.md](contrats-valides.md) | GAN-B09 | Gelé pour J1, relecture indépendante à faire | Versions, interfaces du moteur, propriétaires des fichiers, procédure de changement |
| [raccords-kiara.md](raccords-kiara.md) | GAN-B01 | Atteint | Écrivains, révision et autorité des dates dans Kiara |
| [resultats-moteur.md](resultats-moteur.md) | GAN-C15 | Qualifié sur le corpus disponible | Parité sur trente scénarios, trois cas expliqués, budgets mesurés, limites |
| [format-gan.md](format-gan.md) | GAN-D01 à D14 | Lecture complète du .gan, rapprochement, écriture, aller-retour prouvé, import et export serveur | Enveloppe, encodages, unités, limites, refus, portées, hiérarchie, liens et jours ouvrés |
| [compatibilite-gan.md](compatibilite-gan.md) | GAN-D14, D15 | Écrit et vérifié sur le corpus | Profils par version, import et export, ajout d'une fixture, explication des écarts, points de montage, réserves |
| [ux.md](ux.md) | GAN-E01 | Conception écrite, recette visuelle faite en E13 | Parcours, disposition 1280×720, vocabulaire, interactions, états, deux maquettes |
| [recette-editeur.md](recette-editeur.md) | GAN-E13 | Recette automatisée verte, visuelle faite, arbre accessible relevé | Mesures, accessibilité vérifiée, trois résolutions, anomalies traitées et ouvertes, limites |
| [outils-observation.md](outils-observation.md) | Intégration | Atteint | Installation du JRE, lancement, capture et séquences d'actions |
| [preuves/inventaire-3.3.3330.txt](preuves/inventaire-3.3.3330.txt) | GAN-A01 | Preuve | Relevé reproductible de l'archive de référence |
| [../../tests/fixtures/gantt/native/manifeste.md](../../tests/fixtures/gantt/native/manifeste.md) | GAN-A04 | Partiel | Deux fichiers produits par la référence, manifeste et scénarios restants |
| [../../tests/fixtures/gantt/scheduling/manifeste.md](../../tests/fixtures/gantt/scheduling/manifeste.md) | GAN-A05 | Preuve | Trente-trois cas de planification, entrée et sortie, plus répétitions de stabilité |
| [../../tests/fixtures/gantt/resources/manifeste.md](../../tests/fixtures/gantt/resources/manifeste.md) | GAN-A06 | Preuve | Cinq cas de ressources, d'affectations, d'absences et de coûts |
| [../../tests/fixtures/gantt/exchange/manifeste.md](../../tests/fixtures/gantt/exchange/manifeste.md) | GAN-A07 | Preuve | Onze fichiers exportés par la référence et leurs empreintes, vérifiés par `sha256sum -c` |
| [../../tests/gantt/reference/](../../tests/gantt/reference/) | GAN-A08 | Outil exécutable | Projection, comparaison localisée, collecte en deux temps et dix-huit tests sans dépendance |
| [../../tests/gantt/contrat/](../../tests/gantt/contrat/) | GAN-B02 | Preuve | Instantané témoin et vingt-six tests du contrat, dont la comparabilité avec la référence |
| [../../tests/test_gantt_models.py](../../tests/test_gantt_models.py) | GAN-B03 | Preuve | Douze refus d'intégrité vérifiés sur SQLite en mémoire |
| [../../tests/test_project_planning_gantt_migration.py](../../tests/test_project_planning_gantt_migration.py) | GAN-B04 | Preuve | Huit tests d'installation additive, idempotente et sauvegardée |
| [../../tests/gantt/test_projection.py](../../tests/gantt/test_projection.py) | GAN-B05 | Preuve | Dix tests de lecture : projet vide, ordre stable, budget de requêtes, isolation |
| [../../tests/gantt/api/jeux-commandes.json](../../tests/gantt/api/jeux-commandes.json) | GAN-B06 | Preuve | Vingt-trois cas JSON, testés côté Python, lisibles par le client TypeScript |
| [../../tests/test_gantt_access.py](../../tests/test_gantt_access.py) | GAN-B07 | Preuve | Trente et un tests : rôles, portée, drapeaux, jetons, masquage des coûts, références |
| [../../tests/test_project_planning_archive.py](../../tests/test_project_planning_archive.py) | GAN-B08 | Preuve | Onze cas Gantt : aller-retour sur deux bases, huit refus, absence par ressource |
| [../../tests/gantt/test_calendar.py](../../tests/gantt/test_calendar.py) | GAN-C01 | Preuve | Seize tests : semaine type, fériés, récurrences, année bissextile, bornes, fuseaux |
| [../../tests/gantt/test_graph.py](../../tests/gantt/test_graph.py) | GAN-C03 | Preuve | Treize tests : index immuable, ordre stable, cycles direct, indirect et hérité, graphe profond |
| [../../tests/gantt/test_intervals.py](../../tests/gantt/test_intervals.py) | GAN-C02 | Preuve | Quinze tests : fins inclusive et exclusive, jalon, zéro jour, début non ouvré, fuseaux |
| [../../tests/gantt/test_dependencies.py](../../tests/gantt/test_dependencies.py) | GAN-C04 | Preuve | Onze tests : quatre types, décalages signés, week-end, jalons, liens souples |
| [../../tests/gantt/test_constraints.py](../../tests/gantt/test_constraints.py) | GAN-C05 | Preuve | Treize tests : date imposée, codes sans effet, date figée, engagement, priorité |
| [../../tests/gantt/test_summaries.py](../../tests/gantt/test_summaries.py) | GAN-C06 | Preuve | Treize tests : deux niveaux, groupe vide, jalons, progression, enfant archivé |
| [../../tests/gantt/test_scheduler.py](../../tests/gantt/test_scheduler.py) | GAN-C07 | Preuve | Dix-sept tests : chaîne, diamant, groupes, arrêt sur cycle, idempotence |
| [../../tests/gantt/test_critical_path.py](../../tests/gantt/test_critical_path.py) | GAN-C08 | Preuve | Quatorze tests : chaîne, branche parallèle, ex æquo, jalon, exclusions, types de lien |
| [../../tests/gantt/test_resource_load.py](../../tests/gantt/test_resource_load.py) | GAN-C09 | Preuve | Quatorze tests : simultanéité, temps partiel, absence, semaines, rôles, surcharges |
| [../../tests/gantt/test_costs.py](../../tests/gantt/test_costs.py) | GAN-C10 | Preuve | Dix-huit tests : deux taux, quotité, coût saisi, groupes, arrondis, droits |
| [../../tests/gantt/test_explain.py](../../tests/gantt/test_explain.py) | GAN-C11 | Preuve | Quatorze tests : causes, calendrier, groupe, marge, comparaison de plans, alertes |
| [../../tests/test_gantt_simulation.py](../../tests/test_gantt_simulation.py) | GAN-C12 | Preuve | Seize tests, hors commande J1 : opérations, diff, condensat, jeton, route, droits |
| [../../tests/test_gantt_apply.py](../../tests/test_gantt_apply.py) | GAN-C13, D11 | Preuve | Dix-neuf tests : transaction, rejeu, jalons, concurrence, échec au milieu, route, création de tâche persistée, groupe et jalon et lien, ressource avec affectation et absence, refus d'un parent inconnu, calendrier écrit puis lot sans calendrier qui n'écrit rien, import `.gan` appliqué de bout en bout |
| [../../tests/test_gantt_legacy_paths.py](../../tests/test_gantt_legacy_paths.py) | GAN-C14 | Preuve | Six tests, hors commande J1 : état relu, tâche créée ailleurs, aperçu périmé, effets, route |
| [../../tests/gantt/test_parity.py](../../tests/gantt/test_parity.py) | GAN-C15 | Preuve | Trente-quatre tests : trente scénarios exacts, trois cas expliqués, corpus complet |
| [../../tests/gantt/test_properties.py](../../tests/gantt/test_properties.py) | GAN-C15 | Preuve | Sept tests : graines, idempotence, bornes 2 000 tâches, cycle, isolement |
| [../../tests/gantt/test_gan_profiles.py](../../tests/gantt/test_gan_profiles.py) | GAN-D01 | Preuve | Onze tests : 84 fichiers classés, BOM, encodage déclaré, racine inconnue, empreinte stable |
| [../../tests/gantt/test_gan_xml.py](../../tests/gantt/test_gan_xml.py) | GAN-D02 | Preuve | Dix-huit tests : BOM, ISO-8859-1, URI inertes, troncature localisée, cinq limites, DOCTYPE et entités refusés |
| [../../tests/gantt/test_gan_project.py](../../tests/gantt/test_gan_project.py) | GAN-D03 | Preuve | Douze tests : accents, URL, date d'affichage distincte, vues et colonnes, portées disjointes, valeur brute gardée |
| [../../tests/gantt/test_gan_tasks.py](../../tests/gantt/test_gan_tasks.py) | GAN-D04 | Preuve | Dix-neuf tests : groupe imbriqué, jalon, homonymes, quatre types de lien, décalage négatif, notes, champs et refus localisés |
| [../../tests/gantt/test_gan_calendars.py](../../tests/gantt/test_gan_calendars.py) | GAN-D05 | Preuve | Dix-sept tests : semaine type, férié appliqué ou ignoré selon l'emplacement, mois en base un, jour ajouté, refus localisés, tout le corpus |
| [../../tests/gantt/test_gan_links.py](../../tests/gantt/test_gan_links.py) | GAN-D06 | Preuve | Onze tests : orientation source vers cible, quatre types, référence lue plus tard, lien cassé, soi-même, doublon, cycle |
| [resultats-gan.md](resultats-gan.md) | GAN-D13 | Mesuré sur le corpus | 84 fichiers, 177 tâches, 65 liens, 20 ressources, 18 affectations, cinq écarts assumés |
| [../../tests/test_gantt_export_api.py](../../tests/test_gantt_export_api.py) | GAN-D14 | Preuve | Douze tests : métadonnées, déterminisme, tâches et liens, ressources, calendrier, rapport, sérialisation, relecture, route déclarée, `uid` écrit et relu, jalon écrit comme jalon, réimport apparié par `uid` malgré un renommage |
| [../../tests/test_gantt_full_import.py](../../tests/test_gantt_full_import.py) | GAN-D11 | Preuve | Dix tests : aperçu, créations et lien, appariement, calendrier du fichier repris en tête du lot, dates seules, fichier vide ou trop gros, borne d'opérations, sérialisation, routes déclarées |
| [../../tests/gantt/test_gan_roundtrip.py](../../tests/gantt/test_gan_roundtrip.py) | GAN-D13 | Preuve | Six tests : 84 fixtures identiques, idempotence, réimport sans doublon, modification, version historique, égalité sémantique |
| [../../tests/gantt/test_gan_writer.py](../../tests/gantt/test_gan_writer.py) | GAN-D12 | Preuve | Dix tests : en-tête et encodage, déterminisme, aller-retour simple, renumérotation, référence refusée, groupes, calendrier, ressources et taux, rapport d'extension, sérialisation |
| [../../tests/gantt/test_gan_mapping.py](../../tests/gantt/test_gan_mapping.py) | GAN-D10 | Preuve | Treize tests : renommage à UID conservé, réimport identique, remplacement, UID d'un autre projet, homonymes, quatre modes, diff, doublons, références |
| [../../tests/gantt/test_gan_reader.py](../../tests/gantt/test_gan_reader.py) | GAN-D09 | Preuve | Neuf tests : corpus entier, rapport stable, constats triés, plusieurs erreurs localisées, fichier illisible, section illisible, extension, sérialisation |
| [../../web/src/lib/gantt/api.test.ts](../../web/src/lib/gantt/api.test.ts) | GAN-E02 | Preuve | Quatorze tests : chemins et portail, simulation, application, conflit de révision, refus de droits, annulation, import multipart, export et ses en-têtes, contrat B06, jeux simulés |
| [../../web/src/components/gantt/GanttWorkspace.test.tsx](../../web/src/components/gantt/GanttWorkspace.test.tsx) | GAN-E03 | Preuve | Six tests : hiérarchie et bandeau, vue inactive sans requête, état vide, consultation seule, erreur et nouvel essai, réponse du projet précédent ignorée |
| [../../web/src/components/gantt/TaskTreeTable.test.tsx](../../web/src/components/gantt/TaskTreeTable.test.tsx) | GAN-E04 | Preuve | Sept tests : trois niveaux, homonymes, focus conservé au rafraîchissement, clavier, tri des frères sans casser la hiérarchie, colonnes masquées et largeur au clavier, état vide |
| [../../web/src/components/gantt/Timeline.test.tsx](../../web/src/components/gantt/Timeline.test.tsx) | GAN-E05 | Preuve | Sept tests : jours civils, semaines civiles et relatives, position stable au zoom, barres et losange du même jour, zoom et aujourd'hui, jours chômés, repli |
| [../../web/src/components/gantt/DependencyEditor.test.tsx](../../web/src/components/gantt/DependencyEditor.test.tsx) | GAN-E06 | Preuve | Neuf tests : création fin-début, quatre types et décalage signé, lien sur soi-même, cycle nommé, borne du décalage, modification et retrait, Échap, arêtes orientées, liens masqués |
| [../../web/src/components/gantt/TaskEditor.test.tsx](../../web/src/components/gantt/TaskEditor.test.tsx) | GAN-E07 | Preuve | Onze tests : validation des champs, préremplissage, création, focus sur le champ fautif, contrainte sans date, conversion en jalon, duplication, tâche récapitulative, Échap |
| [../../web/src/components/gantt/PlanPreview.test.tsx](../../web/src/components/gantt/PlanPreview.test.tsx) | GAN-E08 | Preuve | Sept tests : opérations de déplacement et de durée, geste sans effet, description, changements et raisons, alerte bloquante, conflit conservé, Échap et focus rendu |
| [../../web/src/components/gantt/TaskTreeActions.test.tsx](../../web/src/components/gantt/TaskTreeActions.test.tsx) | GAN-E09 | Preuve | Neuf tests : monter et descendre entre frères, indenter et désindenter, copie d'un groupe et remappage des liens internes, liens externes signalés, collage, retrait confirmé, lecture seule |
| [../../web/src/components/gantt/ViewOptions.test.tsx](../../web/src/components/gantt/ViewOptions.test.tsx) | GAN-E10 | Preuve | Neuf tests : recherche sans accents, avancement, responsable, échéance, retard, chemin critique, date à atteindre, préférences par projet et opérateur, tâche cachée approchée |
| [../../web/src/components/gantt/GanExchange.test.tsx](../../web/src/components/gantt/GanExchange.test.tsx) | GAN-E11 | Preuve | Cinq tests : lecture du fichier et sélection des opérations, changement de mode, décision requise, refus serveur, métadonnées d'export, conflit de révision |
| [../../web/src/lib/gantt/files.test.ts](../../web/src/lib/gantt/files.test.ts) | GAN-E12 | Preuve | Huit tests : extension et borne de 5 Mo, nom de fichier, chemins système et partages refusés, nom d'export, téléchargement et absence de téléchargement, client natif absent ou présent |
| [../../web/src/components/gantt/GanttRecette.test.tsx](../../web/src/components/gantt/GanttRecette.test.tsx) | GAN-E13 | Preuve | Quatre tests : 400 tâches sous 4 s, commandes et clavier, scénario créer-relier-déplacer-annuler-exporter, lecture seule sans écriture |
| [../../tests/gantt/test_gan_baselines_extensions.py](../../tests/gantt/test_gan_baselines_extensions.py) | GAN-D08 | Preuve | Treize tests : baseline qui garde ses dates, référence inconnue, extension opaque, référence invalide, portée inconnue, schéma du corpus |
| [../../tests/gantt/test_gan_resources.py](../../tests/gantt/test_gan_resources.py) | GAN-D07 | Preuve | Treize tests : homonymes à rôles distincts, charge à 50 %, contact, taux lu et masqué, référence absente, absence, rapprochement multiple |
| [../../web/src/components/gantt/ResourceEditor.test.tsx](../../web/src/components/gantt/ResourceEditor.test.tsx) | GAN-F01 | Preuve | Sept tests : création avec taux et indisponibilités, préremplissage et enregistrement, homonymes distingués par clé, nom vide, taux négatif et absence inversée refusés, archivage qui conserve les affectations, retrait confirmé, lien au référentiel |
| [../../web/src/components/gantt/AssignmentEditor.test.tsx](../../web/src/components/gantt/AssignmentEditor.test.tsx) | GAN-F02 | Preuve | Sept tests : liste des personnes et charge cumulée, affectation avec charge et rôle, modification du taux, coordination unique, refus d'une personne absente et d'une charge hors bornes, retrait confirmé, lecture seule |
| [../../web/src/components/gantt/ResourceTimeline.test.tsx](../../web/src/components/gantt/ResourceTimeline.test.tsx) | GAN-F03 | Preuve | Sept tests : recouvrement à 150 % avec les deux tâches nommées, absence qui retire la capacité, bascule jour et semaine, regroupement par rôle, planning sans ressource, planning sans affectation, ouverture d'une tâche contributrice |
| [../../web/src/components/gantt/TaskCosts.test.tsx](../../web/src/components/gantt/TaskCosts.test.tsx) | GAN-F04 | Preuve | Sept tests : coût calculé de deux affectations et total, montant saisi prioritaire, groupe non saisi égal à la somme de ses enfants, taux indéterminé signalé, arrondi au centime, jalon sans travail facturé, montants masqués sans la faculté des coûts |
| [../../tests/gantt/test_custom_fields.py](../../tests/gantt/test_custom_fields.py) | GAN-F05 | Preuve | Quinze tests : quatre types et ordre, conversion par type, défauts et valeurs absentes, valeur invalide localisée, booléen ambigu, propriété inconnue, renommage à clé conservée, archivage, clé en double, type inconnu, défaut incompatible, ordre déplacé, visibilité indépendante, configuration vide |
| [../../web/src/components/gantt/CustomColumns.test.tsx](../../web/src/components/gantt/CustomColumns.test.tsx) | GAN-F05 | Preuve | Huit tests : liste avec clé et type, ajout avec clé proposée, clé déjà prise, renommage à clé conservée, visibilité et archivage, vérification de valeur par type, déplacement dans l'ordre, lecture seule |
| [../../tests/gantt/test_calculated_fields.py](../../tests/gantt/test_calculated_fields.py) | GAN-F06 | Preuve | Dix-sept tests : priorités, champs de projection et propriétés, valeur absente sans zéro, six fonctions, division par zéro, champ et fonction inconnus, arité, expression incomplète et caractère localisé, longueur et profondeur bornées, ordre des dépendances, cycle, auto-référence, colonne inconnue |
| [../../web/src/components/gantt/FormulaEditor.test.tsx](../../web/src/components/gantt/FormulaEditor.test.tsx) | GAN-F06 | Preuve | Huit tests : calcul sur les lignes, valeur manquante affichée « — », ajout vérifié, champ inconnu nommé, nom vide et focus, champs de coût réservés, cycle nommé, division par zéro refusée |
| [../../tests/gantt/test_gantt_baseline.py](../../tests/gantt/test_gantt_baseline.py) | GAN-F07 | Preuve | Dix tests : tâche inchangée, déplacement en jours, ajout et retrait nommés, baseline incomplète sans faux écart, deux baselines indépendantes, baseline lue en dictionnaire, date invalide, identifiant absent, usage sans modification, sérialisation |
| [../../web/src/components/gantt/BaselineOverlay.test.tsx](../../web/src/components/gantt/BaselineOverlay.test.tsx) | GAN-F07 | Preuve | Sept tests : comptes de statuts, écart signé lisible, résumé et détail, baseline incomplète signalée, bascule entre références avec consultations, absence de référence, ouverture de la tâche comparée |
| [../../web/src/components/gantt/PertGraph.test.tsx](../../web/src/components/gantt/PertGraph.test.tsx) | GAN-F08 | Preuve | Dix tests : diamant critique, branche avec marge, niveaux après prédécesseurs, sélection au bouton et table équivalente, ouverture depuis la table, projet sans lien, cycle nommé, projet vide, chaîne critique sans marge, chemin critique vide |
| [../../web/src/components/gantt/CalendarEditor.test.tsx](../../web/src/components/gantt/CalendarEditor.test.tsx) | GAN-F09 | Preuve | Onze tests : jours ouvrés selon semaine et fériés, samedi travaillé avec incidence, ajout d'un férié, refus du doublon, retrait d'un férié, enregistrement désactivé sans changement, période inconnue expliquée, lecture seule, incidence nulle, réglages de repères et de colonnes, refus d'une période fixe incomplète et d'une liste de colonnes vide |
| [../../tests/gantt/test_gantt_undo.py](../../tests/gantt/test_gantt_undo.py) | GAN-F10 | Preuve | Dix-sept tests : création annulée par suppression, modification restaurée, tâche retirée depuis refusée, état antérieur absent, suppression non reversible, affectation recréée ou déjà retirée, affectation modifiée restaurée, lien inversé, action inconnue refusée, double annulation, journal trié et causalité, événement sans identifiant, brouillon horodaté, brouillon périmé ou repris, opérateur absent |
| [../../web/src/components/gantt/PlanningHistory.test.tsx](../../web/src/components/gantt/PlanningHistory.test.tsx) | GAN-F10 | Preuve | Huit tests : journal trié avec acteur et causalité, contre-opération préparée sans application, refus expliqué, écriture déjà annulée désactivée, brouillon repris, brouillon périmé non rejoué, historique et brouillon vides, lecture seule |
| [../../tests/gantt/test_gantt_csv.py](../../tests/gantt/test_gantt_csv.py) | GAN-G01 | Preuve | Quinze tests : aller-retour point-virgule, délimiteur déduit, note multiligne conservée, BOM ignoré, date française convertie, date invalide localisée, ligne incohérente refusée, formule neutralisée, valeur ambigue intacte, profil à colonnes choisies, encodage et délimiteur refusés, contenu vide, en-tête incomplet, latin-1 lisible |
| [../../web/src/components/gantt/CsvExchange.test.tsx](../../web/src/components/gantt/CsvExchange.test.tsx) | GAN-G01 | Preuve | Six tests : analyse au délimiteur choisi, date française convertie puis lignes retenues, ligne incohérente refusée, contenu vide, neutralisation à l'export, lecture seule |
| [../../tests/gantt/test_gantt_spreadsheet.py](../../tests/gantt/test_gantt_spreadsheet.py) | GAN-G02 | Preuve | Douze tests : aller-retour avec accents et dates, valeurs typées (nombre, booléen, date), feuilles nommées et choisies, CSV renommé refusé, archive sans classeur refusée, formule non évaluée signalée, formule neutralisée à l'écriture, date et heure ramenées à la date, en-tête incomplet, trop de lignes, contenu vide, classeur relu par openpyxl |
| [../../web/src/components/gantt/SpreadsheetExchange.test.tsx](../../web/src/components/gantt/SpreadsheetExchange.test.tsx) | GAN-G02 | Preuve | Cinq tests : colonnes et limites annoncées, classeur préparé avec la feuille nommée, refus d'un classeur sans ligne, refus d'une feuille sans nom, lecture seule |
| [../../tests/gantt/test_gantt_msproject.py](../../tests/gantt/test_gantt_msproject.py) | GAN-G03 | Preuve | Quatorze tests : durée MSPDI convertie en jours, jalon reconnu, prédécesseurs lus, durée hors format refusée localement, date illisible signalée, tâche sans UID refusée, racine inattendue, XML illisible, contenu non XML, MPP et MPX refusés en nommant le format, extension MSPDI acceptée, écriture relue, champs non représentés annoncés, tâche sans durée écrite en jalon |
| [../../web/src/components/gantt/MsProjectExchange.test.tsx](../../web/src/components/gantt/MsProjectExchange.test.tsx) | GAN-G03 | Preuve | Cinq tests : conversions et champs non représentés annoncés, MSPDI préparé, format binaire refusé en le nommant, export sans tâche impossible, lecture seule |
| [../../tests/gantt/test_gantt_ical.py](../../tests/gantt/test_gantt_ical.py) | GAN-G04 | Preuve | Treize tests : événement simple, ligne pliée dépliée, récurrence hebdomadaire par COUNT, récurrence bornée par UNTIL, exception EXDATE retirée, événement horodaté ramené à sa date, doublon signalé ou remplacé, politique inconnue refusée, contenu sans en-tête, événement sans début localisé, récurrence non prise en charge nommée, jours déjà fériés signalés |
| [../../web/src/components/gantt/CalendarImport.test.tsx](../../web/src/components/gantt/CalendarImport.test.tsx) | GAN-G04 | Preuve | Six tests : événement simple et jours retenus, récurrence hebdomadaire développée, doublon signalé puis remplacé, contenu sans en-tête, jours déjà fériés annoncés, lecture seule |
| [../../tests/gantt/test_gantt_report_projection.py](../../tests/gantt/test_gantt_report_projection.py) | GAN-G05 | Preuve | Treize tests : sélection par période, sélection par tâche avec absente signalée, période sans ligne rendue explicite, colonnes de coût masquées sans droit, colonne inconnue refusée, colonne réservée refusée, période inversée refusée, rendu inconnu refusé, champ de sélection inconnu refusé, deux rendus de la même révision identiques, totaux sans double compte, rapport sérialisable, titre transmis |
| [../../web/src/lib/gantt/reportProjection.test.ts](../../web/src/lib/gantt/reportProjection.test.ts) | GAN-G05 | Preuve | Neuf tests : sélection de départ complète, colonnes de coût masquées sans droit, sélection vide ou inconnue ou réservée refusée, période inversée ou illisible refusée, titre de repli, comparaison par révision et empreinte, période en français, rapport vide expliqué, totaux et cellules formatés |
| [../../tests/gantt/test_gantt_images.py](../../tests/gantt/test_gantt_images.py) | GAN-G06 | Preuve | Treize tests : PNG à la largeur demandée, JPEG sur fond opaque, deux rendus identiques, grand planning découpé en pages numérotées, trop de pages refusé avec le remède, échelle réduite et dite, rapport sans ligne explicite, colonnes de dates exigées, PERT refusé, profil hors limites refusé, charge dessinée depuis le moteur, archive d'impression avec manifeste, traçabilité dans le dictionnaire |
| [../../web/src/components/gantt/ChartExport.test.tsx](../../web/src/components/gantt/ChartExport.test.tsx) | GAN-G06 | Preuve | Onze tests : aperçu PNG à la largeur par défaut, largeur choisie suivie, fond opaque annoncé en JPEG, échelle réduite plutôt que hors cadre, diagramme trop étroit signalé, découpe en pages, charge refusée sans données, charge dessinée avec les données, profil transmis avec la mention de l'exporteur serveur, impression isolant la planche, lecture seule sans droit d'export |
| [../../tests/gantt/test_gantt_html.py](../../tests/gantt/test_gantt_html.py) | GAN-G07 | Preuve | Quatorze tests : HTML français autonome, titre et révision en tête, nom de tâche jamais rendu comme balisage, sections choisies seules écrites, deux générations aux mêmes octets, diagramme SVG en ligne avec échelle, ressources tabulées, ressource absente dite, calendrier absent non affirmé, jours travaillés et fériés nommés, rapport vide lisible, section ou thème inconnu refusé, thème sombre à palette distincte, dictionnaire sans le document |
| [../../web/src/components/gantt/HtmlReportOptions.test.tsx](../../web/src/components/gantt/HtmlReportOptions.test.tsx) | GAN-G07 | Preuve | Huit tests : toutes les sections en thème clair, cinq sections décrites, section retirée et résumé à jour, rapport sans section refusé, changement de thème sans perte, sections transmises avec la mention de l'exporteur serveur, résumé dans l'ordre du document, lecture seule sans droit d'export |
| [../../tests/gantt/test_gantt_pdf.py](../../tests/gantt/test_gantt_pdf.py) | GAN-G08 | Preuve | Onze tests : en-tête PDF et fin de fichier, deux générations aux mêmes octets avec date figée, texte extractible par pypdf avec noms de tâche, paysage changeant la page, grand planning paginé, pagination désactivable et dite, sections choisies seules, section ou format ou orientation ou échelle ou marge inconnus refusés, rapport vide lisible, ressources et calendrier nommés, dictionnaire sans les octets |
| [../../web/src/components/gantt/PdfReportOptions.test.tsx](../../web/src/components/gantt/PdfReportOptions.test.tsx) | GAN-G08 | Preuve | Huit tests : trois sections en A4 portrait, papier et orientation suivis, échelle du diagramme suivie, pagination retirée signalée, PDF sans section refusé, options transmises avec la mention de l'exporteur serveur, résumé d'une ligne, lecture seule sans droit d'export |
| [../../tests/test_gantt_report_jobs.py](../../tests/test_gantt_report_jobs.py) | GAN-G09 | Preuve | Dix-neuf tests : les six formats produisent un fichier nommé et téléchargeable, CSV du travail relu, export différé puis exécuté, annulation d'un travail en attente et reprise, refus d'annuler ou de rejouer un travail terminé, échec à code stable et rejouable, expiration du fichier, travail interrompu soldé en échec puis repris, nombre de travaux borné, format inconnu et identifiant invalide refusés, instantané trop gros refusé, journal avec état, messages et empreinte, travail téléchargeable signalé, six routes déclarées |
| [../../web/src/components/gantt/SharedFileActions.test.tsx](../../web/src/components/gantt/SharedFileActions.test.tsx) | GAN-G10 | Preuve | Dix tests : rien à enregistrer sans fichier, emplacement et état affichés, partage UNC et disque cloud et dossier local reconnus, fichier modifié hors Kiara refusé puis accepté après confirmation, copie séparée proposée, partage en lecture seule nommé, absence de droit d'écriture respectée, client bureau non joint dit, fichier récent ouvert avec son emplacement, absence de fichier récent dite |
| [../../tests/test_gantt_remote_exchange.py](../../tests/test_gantt_remote_exchange.py) | GAN-G11 | Preuve | Onze tests sur un faux serveur WebDAV réel : liste `PROPFIND`, publication avec `ETag` observé, conflit `412` nommé sans remplacement, fichier verrouillé `423`, session expirée `401`, fichier absent et création refusée sous `If-Match`, lecture avec empreinte, contenu vide refusé, adresse non HTTP refusée, matrice distinguant équivalent et direct, réponse illisible signalée |
| [../../tests/test_gantt_format_import_api.py](../../tests/test_gantt_format_import_api.py) | GAN-G12 | Preuve | Onze tests : CSV traduit en opérations du contrat, opérations acceptées par la simulation, ligne sans nom et durée illisible refusées, classeur traduit avec ses préfixes, MSPDI traduit et ses limites dites, iCalendar en lecture seule avec son motif, format ou contenu vide refusé, limite d'opérations nommée, proposition sérialisable, routes d'aperçu déclarées, formats annoncés cohérents avec les lecteurs |
| [../../../client-qwen/test_gantt_local.py](../../../client-qwen/test_gantt_local.py) | GAN-G13 | Preuve | Treize tests : document neuf écrit et relu, création puis modification avec fin calculée, jours ouvrés du calendrier, jour férié qui décale la fin, lien posé et boucle refusée, clé doublon ou tâche inconnue refusées, opération inconnue refusée sans rien changer, copie de secours à l'enregistrement, modification externe qui bloque puis se confirme, enregistrement sous un autre fichier, reprise du principal ou du secours, document illisible ou d'un autre format refusé, document qui se dit non ordonnancé |
| [../../web/src/components/gantt/LocalProjectTransfer.test.tsx](../../web/src/components/gantt/LocalProjectTransfer.test.tsx) | GAN-G14 | Preuve | Onze tests : identité du fichier local affichée, transfert refusé sans fichier, aperçu obligatoire, aperçu d'un autre projet invalidé, aperçu invalidé sans droit d'écriture, application sans conflit, une issue par conflit, issues limitées à celles prévues, avertissements affichés, brouillon récupérable, changement de projet par la liste |
| [outils-ia.md](outils-ia.md) | GAN-H01 | Contrat | Quatre outils — lire, chercher, simuler, proposer — avec enveloppe commune, codes de refus et budgets : 50 lignes par page, 8 000 octets par réponse, 200 opérations, 3 variantes |
| [../../tests/test_gantt_assistant_read.py](../../tests/test_gantt_assistant_read.py) | GAN-H02 | Preuve | Quatorze tests : révision et portée citées, autre projet refusé sans citer de tâche, coûts absents sans faculté, jalons lus seuls, filtres texte et date, pagination, réponse coupée au budget, charge lue, section ou page invalides refusées, recherche par clé, homonymie signalée, recherche hors projet ou introuvable, terme vide ou trop long, source citable |
| [../../tests/test_gantt_assistant_simulation.py](../../tests/test_gantt_assistant_simulation.py) | GAN-H03 | Preuve | Douze tests : cible résolue par clé, précision demandée sur homonymie, autre projet refusé, révision et instantané inchangés, échéances avant/après avec écart, cascade par le moteur, deux variantes comparées, variante sans effet dite, charge d'arrivée, projet étranger et liste vide refusés, limites de variantes et d'opérations, sérialisation |
| [../../tests/test_gantt_assistant_proposals.py](../../tests/test_gantt_assistant_proposals.py) | GAN-H04 | Preuve | Treize tests : reçu lié au projet et à l'opérateur, relecture dans son contexte, autre opérateur refusé, autre projet et autre conversation refusés, révision périmée, expiration dite, reçu falsifié, reçu illisible, approbation sans double application, approbation périmée refusée, refus tracé, proposition incomplète refusée, sérialisation |
| [../../web/src/components/gantt/AssistantPlanReview.test.tsx](../../web/src/components/gantt/AssistantPlanReview.test.tsx) | GAN-H05 | Preuve | Onze tests : intention et révision, lignes et raisons, date citée et date déduite distinguées, accès à la tâche, acceptation, refus, application bloquée sans droit, proposition périmée redemandée, confirmation visible après application, reprise après rechargement, écran lisible sans proposition |
| [../../tests/test_gantt_assistant_evidence.py](../../tests/test_gantt_assistant_evidence.py) | GAN-H06 | Preuve | Dix tests : preuve autorisée citée avec provenance, source non autorisée écartée, date absente de l'extrait à confirmer, contradiction entre deux dates, résumé qui distingue confirmées et à confirmer, source vide ignorée, genre inconnu refusé, tâche vide refusée, citation délimitée sans balisage, dossier sérialisé |
| [../../tests/test_gantt_resource_scenarios.py](../../tests/test_gantt_resource_scenarios.py) | GAN-H07 | Preuve | Neuf tests : deux options pour une surcharge, options calculées par le moteur et origine dite, planning sans surcharge, ressource absente exclue, ressource inconnue, autre projet refusé, décision humaine tracée, décision sans opérateur ou sur option indisponible refusée, sérialisation de l'impact |
| [../../tests/test_gantt_assistant_scope.py](../../tests/test_gantt_assistant_scope.py) | GAN-H08 | Preuve | Huit tests adverses : injection laissée en donnée, autre projet non lu ni cherché, proposition d'un projet inapplicable dans un autre, révocation refusée, citation délimitée, demande excessive refusée par le budget, aucun outil de lecture qui écrive, journal sans mélange entre deux propositions |
| [recette-ia.md](recette-ia.md) | GAN-H09 | Recette | Neuf gestes vérifiés automatiquement, sept gestes à jouer sur un projet pilote, mesures attendues et limites dites : registre du lanceur non raccordé, aucun rejeu Qwen ni Hermes |
| [recette-hors-ligne.md](recette-hors-ligne.md) | GAN-G14 | Recette | Procédure en six points — réseau coupé, fermeture brutale, modification externe, réouverture dans GanttProject, conflit de transfert, droit retiré — et limites dites : aucun fichier local vu par le portail, aucun conflit de calendrier réel, dates locales non ordonnancées |
| [../../web/src/lib/gantt/viewPreferences.test.ts](../../web/src/lib/gantt/viewPreferences.test.ts) | GAN-E10, F09 | Preuve | Dix tests : vue relue par projet et par opérateur, vue partielle complétée, vue illisible neutralisée, réglages relus à l'identique, rangés à part de la vue, clé inconnue écartée, type changé remplacé par le défaut, valeur refusée par le contrôle, listes non partagées avec le défaut, stockage qui refuse l'écriture |
| [../../web/src/lib/gantt/localSession.test.ts](../../web/src/lib/gantt/localSession.test.ts) | GAN-G13 | Preuve | Neuf tests : session neuve sans ordonnancement, version qui n'avance qu'à l'enregistrement, conflit refusé sans accord puis autorisé en écrasement ou en copie, session fermée refusée, session modifiée autorisée, reprise du principal, reprise de la copie de secours, rien de récupérable dit, libellés d'état sans jargon |
| [recette-echanges.md](recette-echanges.md) | GAN-G12 | Recette | Matrice des sept formats avec lecteur, écrivain et preuve ; ce que chaque format ne porte pas ; parcours d'accès et droit requis ; limites dites sur WebDAV, GanttProject Cloud, `.mpp`, iCalendar et la conservation du fichier source |
| [../../web/src/components/gantt/RemoteProjectActions.test.tsx](../../web/src/components/gantt/RemoteProjectActions.test.tsx) | GAN-G11 | Preuve | Dix tests : fichiers listés avec ou sans version, rien à ouvrir ni publier sans choix, version observée transmise, copie publiée séparément, conflit expliqué, session expirée avec reconnexion et publication bloquée, verrou nommé, droit de partage respecté, matrice sans échange direct revendiqué, liste lancée à la demande |
| [recette-fichiers.md](recette-fichiers.md) | GAN-G10 | Recette | Procédure manuelle en huit points — dossier au nom accentué, partage, lecture seule, deux sessions, modification hors Kiara, coupure en écriture, récupération de l'original, fichier supprimé — module Rust lié et testé depuis le 25 novembre 2026 (8 tests `cargo test`), aucun partage réel monté |

| [qualification.md](qualification.md) | GAN-I01 | Recette | Suite locale rapide et suite exhaustive chiffrées, cas limites — grand fichier, grand graphe, saturation, panne —, constat du cycle du témoin A08 et échecs préexistants nommés |
| [../../tests/test_gantt_integration.py](../../tests/test_gantt_integration.py) | GAN-I01 | Preuve | Dix tests de bout en bout : témoin refusé pour cycle, contrat calculé, simulation sans effet, export `.gan` relu, rapports, import qui ne rejoue que les tâches |
| [performance.md](performance.md) | GAN-I02 | Mesure | p50/p95/max de six opérations sur 50, 200 et 500 tâches, bornes publiées avec leurs messages, saturation et nettoyage, limites dites |
| [../../tests/gantt/mesure_performance.py](../../tests/gantt/mesure_performance.py) | GAN-I02 | Outil | Six opérations, trois tailles, sept mesures, une ligne JSON par mesure, aucune écriture hors temporaire |
| [../../tests/test_gantt_performance.py](../../tests/test_gantt_performance.py) | GAN-I02 | Preuve | Six tests : plafonds p95 du calcul, de la simulation, du PDF et du CSV, refus de saturation chiffré, empreinte de la révision conservée |
| [migration-et-retour.md](migration-et-retour.md) | GAN-I03 | Recette | Ordre sauvegarde, migration, écritures post-bascule, export, retour, rejeu ; mesures et ce que l'ancien binaire peut lire |
| [../../tests/test_gantt_migration_retour.py](../../tests/test_gantt_migration_retour.py) | GAN-I03 | Preuve | Cinq tests sur copies : sauvegarde mesurée, restauration comparée par comptes, identités et empreintes, échec de sauvegarde sans écriture, reprise partielle, migration non rejouée |
| [reprise-projets-pilotes.md](reprise-projets-pilotes.md) | GAN-I04 | Méthode | Inventaire du corpus, deux profils représentatifs, aperçus d'import, écarts I04-1 à I04-5, validation métier restant à faire |
| [../../../maintenance/inventaire_gantt.py](../../../maintenance/inventaire_gantt.py) | GAN-I04 | Outil | Inventaire en lecture seule d'un fichier, d'un motif ou d'un motif récursif : profil, cardinalités, empreinte SHA-256, constats à traiter, rapport JSON |
| [../../../maintenance/tests/test_inventaire_gantt.py](../../../maintenance/tests/test_inventaire_gantt.py) | GAN-I04 | Preuve | Cinq tests : lecture sans modification, profil et constats, totaux, motif récursif et rapport JSON, chemin absent signalé |
| [qualification-plateformes.md](qualification-plateformes.md) | GAN-I05 | Recette | Sources, tests de maintenance, portail et Tauri : commandes, résultats, durées, journaux ; échec préexistant nommé, Linux non qualifié avec la liste des preuves à obtenir |
| [guide-planning.md](guide-planning.md) | GAN-I06 | Guide | Libellés réels, quatre modes d'import, calendrier, aperçu et application, historique, références, conflits, hors ligne, exports, assistant, exercice complet sur projet fictif |
| [livraison.md](livraison.md) | GAN-I07 | Recette | Versions coordonnées, artéfacts et empreintes réconciliés, migration et routeurs inclus, packaging par cible, audit de dépendances, critères de promotion |
| [suivi-deploiement.md](suivi-deploiement.md) | GAN-I08 | Procédure | Préalables, activation en sept étapes, observations et seuils, comparaison à la recette, retour arrière, promotion par groupes, tableau de suivi à signer |
| [parite.md](parite.md) | GAN-I09 | Matrice | État Kiara renseigné ligne par ligne, résultats attestés avec preuve, écarts maintenus avec propriétaire — I04-1, I04-2, I04-3 et I04-6 fermés par l'import complet —, « parité complète » réservée |

## Où en est le chantier

Le lot A est engagé et la référence **tourne** sur ce poste depuis le 24 novembre 2026 :
JRE portable installé, application lancée, menus et boîtes relevés, deux fichiers `.gan`
écrits par l'application elle-même, trente-trois cas de planification, cinq cas de
ressources, onze témoins d'export et un protocole de comparaison exécuté.

1. **A01 est couvert sur le fond.** Version triple-vérifiée (archive, `VERSION`, À propos),
   huit modules inventoriés, six menus avec libellés, raccourcis et états grisés, deux
   profils de fichier isolés. Il manque la relecture par une seconde personne.
2. **Le corpus natif existe mais reste embryonnaire.** Deux scénarios sur les quatorze de
   la carte A04. Les autres demandent des séquences scriptées, désormais outillées.
3. **A05 est mesuré sur son cœur.** Les quatre liens, les contraintes de date, les décalages,
   les jours ouvrés et fériés, les jalons, les groupes, les chaînes et les cycles sont établis
   par mesure sur des fichiers relus, et l'instabilité du recalcul est prouvée par répétition.
   Restent trois écarts : les libellés de l'écran de contrainte, les codes sans effet, les
   options « Début du projet ».
4. **A06 est mesuré sur son format seulement.** Ressources, rôles, affectations, absences et
   coût manuel sont vérifiés par aller-retour. Les valeurs calculées ne sont écrites nulle
   part : elles demandent une observation d'écran, impossible ici, et bloquent la recette.
5. **A07 est mesurée en écriture.** Les cinq exports ont été exécutés sur un même projet et
   leurs fichiers conservés comme témoins ; l'impression, WebDAV, le FTP et le Cloud sont
   observés à l'écran. La **lecture** reste sans preuve : le réimport du CSV produit par
   l'application elle-même échoue, et aucun autre importeur n'a été essayé.
6. **A08 existe et tourne.** La projection comparable est implémentée en Python standard,
   la collecte hors production est un outil à deux temps, et les dix-huit tests passent :
   deux collectes du même scénario donnent la même projection, une date, une dépendance
   ou une allocation altérée produit un écart localisé. Une recollecte réelle du cas à
   recalculer a reproduit le témoin déposé octet pour octet.
7. **B02 est écrit, le moteur ne l'est pas.** Le contrat de calcul existe en code
   ([domain.py](../../backend/app/services/gantt/domain.py)) : instantané, résultat, alertes,
   bornes et projection comparable, vérifiés par vingt-six tests. Aucune date n'est encore
   calculée. L'autre actif applicatif est l'import de dates présent dans l'arbre de travail,
   non commité, dont les lectures de format sont à aligner sur [regles-calcul.md](regles-calcul.md).
8. **B03 et B04 sont faites.** Sept tables additives portent le graphe, les calendriers,
   les ressources, les affectations, les absences et l'identité d'échange, avec des clés
   composites qui refusent une arête ou un parent interprojet. L'installateur valide avant
   d'écrire, sauvegarde avant le DDL, reprend une installation partielle et reste rejouable :
   vingt tests le prouvent, et la suite de planification existante passe toujours.
9. **B05 lit la base sans la modifier.** Un adaptateur remplit l'instantané du contrat en
   douze requêtes au plus, dérive la durée ouvrée, traite les jalons métier et les groupes,
   et rend trois projections ciblées depuis la même révision. Dix tests couvrent le projet
   sans lignes Gantt, l'ordre stable, le budget constant et l'isolation entre projets.
10. **B06 décrit les commandes sans encore les exposer.** Neuf commandes typées portent révision
    attendue, identifiant de demande, condensat d'aperçu et version de moteur ; les champs de
    droit en sont exclus par construction. Vingt-sept tests valident les vingt-trois cas JSON,
    communs au client TypeScript quand node sera disponible.
11. **B07 applique les droits existants.** Six facultés dérivent des trois rôles du service
    Projets, la portée projet passe avant le rôle (404 plutôt que 403), et un aperçu rend un
    jeton signé qui lie projet, opérateur, révision, condensat et moteur. Un éditeur devenu
    lecteur entre la simulation et l'application reçoit 403 : le jeton ne rend aucun droit.
    Les montants sont retirés en profondeur à qui n'a pas la faculté des coûts, sans inventer
    de zéro et sans toucher à `budget_hours`. Trente et un tests couvrent la matrice, les six
    refus du jeton et le changement de rôle.
12. **B08 sauvegarde le Gantt sans changer les anciennes archives.** Une archive qui contient
    des lignes Gantt passe en version 10 et porte une section signée `agent-project-gantt/1`
    avec les sept tables, absences comprises via leur ressource. La section est validée avant
    toute écriture : empreinte, égalité avec les tables, projet unique, relations fermées,
    semaine type, jours fériés, charges, liens et identités externes. Les UUID sont remappés,
    les identifiants GanttProject conservés. Onze cas couvrent l'aller-retour, huit refus,
    l'isolation par ressource et la version inchangée sans Gantt.
13. **B09 gèle les contrats.** Un document unique réunit les huit contrats en vigueur avec
    leur version, leur fichier et leurs preuves, fige les sept modules attendus du moteur
    avec leurs signatures, attribue chaque fichier partagé à un propriétaire et décrit la
    procédure de changement en six étapes. Le jalon J1 se vérifie par deux commandes :
    245 tests verts, aucun échec.
14. **C01 calcule les jours ouvrés.** Un `CalendrierTravail` immuable réunit la semaine type,
    les fériés datés, les samedis ajoutés, les récurrences annuelles et les jours neutres, avec
    des bornes déclarées et un refus net d'un calendrier sans jour ouvré. Seize tests
    couvrent le vendredi qui devient lundi, le samedi exceptionnel, le férié, l'année
    bissextile, la fin d'année, le calendrier bloqué et l'indépendance au fuseau de la
    machine : le module ne lit ni l'horloge ni le fuseau.
15. **C03 donne un graphe stable et des chemins d'erreur.** L'index est immuable ; l'ordre de
    calcul est constant sur données permutées, prédécesseurs d'abord, groupes et clés en
    départage, sans récursion : deux mille tâches passent. Les nœuds absents, arêtes
    répétées et relations à soi-même restent des diagnostics ; un cycle direct, indirect ou
    hérité (contenance plus lien) donne son chemin affichable et bloque l'ordre avec le
    chemin dans le refus. Treize tests couvrent ces cas, y compris deux cycles simultanés.
16. **C02 convertit dates, durées et jalons.** Une tâche d'un jour qui commence un vendredi
    s'affiche le vendredi et finit au calcul le lundi. Un début non ouvré est décalé, la
    date saisie restant conservée et l'écart signalé ; un jalon garde sa date, même un
    samedi. Un jalon de durée non nulle, jamais mesuré sur la référence, est traité comme un
    jalon de durée zéro avec un message explicite. Une tâche sans date n'a pas d'intervalle
    et reste visible. Quinze tests couvrent les conversions, la sérialisation ISO et quatre
    fuseaux.
17. **C04 convertit les quatre liens en bornes.** Début-début, fin-début, fin-fin et début-fin
    donnent chacun une borne de début datée, décalage signé en jours ouvrés, week-end et
    samedi travaillé compris : trois jours depuis un vendredi donnent le mardi, deux jours en
    arrière le mercredi. Un jalon des deux côtés garde sa date. Plusieurs prédécesseurs :
    le plus tardif des liens forts gagne, un lien souple ne fait que proposer une date, car
    la référence l'applique parfois et l'ignore parfois. Onze tests couvrent ces cas et les
    bornes invalides.
18. **C05 distingue contrainte, date figée et engagement.** Seul le code 1 déplace un début,
    dans les deux sens et même contre un lien fort ; les codes 0, 2 et 3 sont conservés mais
    signalés sans effet, conformément à la mesure. Une date imposée antérieure à la borne
    des liens, une date figée contredite par un lien et un engagement différent du calcul
    produisent chacun une contradiction nommée, avec la tâche, la date et la règle. La
    priorité ne déplace jamais une date : elle reste un critère d'affichage.
19. **C06 calcule les enveloppes de groupes.** Un groupe prend le plus tôt des débuts, le plus
    tardif des fins exclusives et la plus tardive des fins affichées, à profondeur
    quelconque : trois cents niveaux passent sans récursion. Un groupe vide n'a aucune date
    inventée. La progression est une moyenne pondérée par la durée ouvrée, à défaut une
    moyenne simple ; les enfants archivés sont exclus par une liste explicite, le contrat ne
    portant pas encore cet état. Un groupe de jalons s'étend du premier au dernier. Le groupe
    daté sert ensuite de prédécesseur aux liens, ce qui reproduit m20-groupe-pred.
20. **C07 ordonnance l'ensemble.** Le calcul suit un ordre unique : enfants avant groupe,
    prédécesseurs avant successeur, clés en départage. Chaîne, diamant, branches indépendantes
    et lien de groupe se propagent correctement ; une tâche sans date et sans borne reste
    sans date, un lien depuis une tâche non datée ne place rien et produit un diagnostic. Un
    cycle, une boucle de groupes ou une valeur illisible arrête le calcul avec le chemin
    fautif et sans plan partiel ; les contradictions de contrainte et les propositions
    souples deviennent des diagnostics. Un second calcul sur le plan rend exactement la même
    projection, et deux entrées permutées donnent le même document.
21. **C08 mesure marges et chemin critique.** La fin de projet est la plus tardive des fins
    exclusives, et une tâche terminale peut glisser jusqu'à elle. Chaque lien fort transmet
    une borne tardive selon son type : début-début et fin-début depuis le début tardif,
    fin-fin et début-fin depuis la fin tardive. Un lien souple ne transmet rien et le
    signale. La marge totale compte les jours ouvrés entre fin précoce et fin tardive ; la
    marge libre ne regarde que les successeurs fin-début forts, faute de mesure pour les
    autres types. Une branche plus courte garde sa marge, deux branches égales restent
    toutes deux critiques, et allonger une branche déplace la criticité sans changer les
    dates précoces. Groupes et tâches non datées sont exclus avec un avertissement nommé ;
    quatorze tests couvrent ces cas, les quatre types de lien et la sérialisation.
22. **C09 calcule la charge des ressources.** Une affectation de charge `p` vaut `p / 100`
    jour-ressource sur chaque jour ouvré de sa tâche. La capacité d'une personne est d'un
    jour-ressource par jour ouvré, réduite à zéro pendant une absence : celle-ci ne déplace
    aucune date, conformément à A06, mais la charge du jour devient un dépassement. Le
    relevé donne jour par jour la charge, la capacité, l'utilisation et le dépassement, puis
    les agrège par semaine ISO et par rôle, le rôle de l'affectation primant sur le rôle
    actuel de la ressource. Une affectation sur un groupe, un jalon, une tâche non datée ou
    une ressource inconnue est signalée et n'ajoute rien. Quatorze tests couvrent deux
    tâches simultanées, le temps partiel, l'absence, deux semaines, les rôles, la charge
    nulle et les cas d'erreur.
23. **C10 chiffre les coûts.** Le coût d'une affectation vaut quotité × jours ouvrés de la
    tâche × heures par jour × taux horaire, avec huit heures par jour par défaut : la
    référence ne publie ni unité ni précision (écart A06-4), la constante est donc explicite
    et réglable. Le taux retenu est celui nommé `standard`, sinon l'unique taux connu ;
    plusieurs taux sans `standard` rendent le calcul indéterminé, signalé et compté pour
    zéro plutôt que deviné. Un coût saisi remplace le calculé ; sur un groupe il remplace la
    somme des enfants, qui n'est jamais comptée deux fois, et un groupe non saisi vaut cette
    somme. Les montants passent en `Decimal`, arrondis à deux décimales au plus proche. La
    présentation dépend des droits : sans la faculté des coûts, `vers_dict` retire montants
    et devise au lieu de les mettre à zéro. Dix-huit tests couvrent deux taux, la quotité, le
    coût saisi, les groupes à deux niveaux, un jalon, les arrondis et les cas d'erreur.
24. **C11 explique chaque date.** Une tâche datée porte la cause de son début — contrainte
    code 1, lien fort avec la référence du prédécesseur, calendrier, saisie ou enveloppe de
    groupe —, la durée de sa fin et, si l'analyse de C08 est fournie, sa criticité ou sa
    marge. Une tâche sans date n'a qu'une cause, `SANS_DATE` : rien n'est inventé. La
    comparaison de deux plans rend les mêmes codes pour chaque champ déplacé, avec les dates
    avant et après : une branche qui glisse porte la référence de son prédécesseur, et la
    tâche stable n'apparaît que si l'appelant demande le relevé complet. Chaque explication
    se rend au format `Alerte` du contrat, ce qui la rend directement exploitable par l'API
    et l'IA. Quatorze tests couvrent ces causes, la comparaison, le tri et les erreurs.
25. **C12 simule sans rien écrire.** La simulation reçoit l'instantané du contrat et sa
    révision, applique en mémoire des opérations typées — créer, modifier ou déplacer une
    tâche, ressource, affectation, lien, calendrier — puis recalcule. Elle rend le diff,
    avec les causes de C11, les diagnostics et un condensat qui couvre révision, version du
    moteur, projection, changements et diagnostics. Deux cents opérations au plus, cinq
    cents changements détaillés et la limite du contrat pour la taille du résultat : au-delà,
    elle refuse plutôt que de rendre un diff partiel. L'annulation reste une commande
    d'application. La route `POST /gantt/simulate` vérifie les droits, la révision attendue,
    ne lit ni n'écrit la base et émet un jeton d'aperçu `kga1` lié au projet, à l'opérateur,
    à la révision, au condensat et au moteur, valable quinze minutes. Seize tests couvrent
    les opérations, le diff, la stabilité du condensat, l'immutabilité, la route, les droits
    et l'expiration du jeton.
26. **C13 applique un lot dans la transaction du planning.** L'application rejoue la
    simulation, compare son condensat et la version du moteur à l'aperçu, puis prend le
    verrou d'écriture : révision vérifiée et incrément atomique par `begin_change`, une
    seule transaction. Une demande déjà appliquée avec le même identifiant rend le résultat
    enregistré sans réécrire ; un identifiant réutilisé avec un autre contenu est refusé. Les
    dates des tâches connues passent dans `TaskPlan` et `PlanningTaskDetail`, les jalons liés
    sont datés par `milestones.apply_dates`, qui préserve visas et preuves et ajoute la
    sienne. Le journal `PlanningChange` garde l'avant, l'après, la demande et le condensat.
    Une création de tâche inconnue du projet est refusée explicitement, en attendant les
    identités stables du lot D. Douze tests couvrent l'écriture, le rejeu, le conflit
    d'identifiant, l'aperçu périmé, la révision dépassée, la lecture seule, l'échec au
    milieu du lot, deux éditeurs concurrents, la création refusée et la route d'application.
27. **C14 raccorde les chemins historiques.** `legacy.py` relit les tables existantes —
    tâches et `TaskPlan`, jalons, calendrier, liens, ressources, affectations, absences — et
    les convertit en instantané du contrat ; une tâche créée depuis une réunion apparaît donc
    dans le diagramme dès qu'elle a des dates. La durée se déduit de la fin affichée et du
    calendrier, la priorité historique se traduit dans le vocabulaire du contrat. Chaque
    commande déclare son effet : `calcule` pour la simulation et l'application, `invalide`
    pour les éditions historiques et la promotion d'une action de réunion. La révision reste
    celle de `planning_revision`, donc toute écriture historique périme un aperçu antérieur.
    La route `GET /gantt/state` expose le même état aux anciens écrans et aux éditions Gantt.
    Six tests couvrent la relecture, la tâche créée ailleurs, l'aperçu périmé, la table des
    effets, le projet inconnu et la route.
28. **C15 qualifie le moteur et fixe ses limites.** Trente scénarios du corpus A05 rendent
    exactement les dates de la référence ; trois cas sont expliqués : le cycle est refusé
    plutôt que conservé, le lien souple ne transmet rien et la durée de groupe prédécesseur
    diverge d'un jour, écart ouvert. Les graphes générés à graine fixe vérifient déterminisme,
    idempotence, isolement et bornes : deux mille tâches se calculent en 42 ms pour une
    projection de 517 ko, très en dessous des limites du contrat. Le rapport
    [resultats-moteur.md](resultats-moteur.md) porte les mesures, les résolutions et les
    écarts C15-1 à C15-4.
29. **D01 classe les fichiers `.gan` par profil.** Quatre profils sont déclarés —
    `ganttproject-3`, `ganttproject-2`, `ganttproject-sans-version`, `inconnu` — et la
    classification lit l'enveloppe en binaire, sans parseur XML ni réécriture : BOM,
    encodage déclaré, racine, version, locale et sections présentes dans l'ordre du fichier.
    Les 84 `.gan` du corpus sortent en `ganttproject-3`, version 3.3.3330, UTF-8 sans BOM,
    sans aucun diagnostic ; une racine étrangère, une version non couverte ou un fichier
    vide rendent `inconnu` avec la cause nommée. Le format observé et le devenir de chaque
    champ sont écrits dans [format-gan.md](format-gan.md).
30. **D02 lit le XML dans des limites opposables.** Le module `gan/xml_input.py` rend un
    `Document` gelé — racine, profil, éléments, profondeur, octets, empreinte — en
    vérifiant octets, profondeur, nombre d'éléments, longueur des textes et nombre
    d'attributs. Aucun `DOCTYPE`, aucune déclaration d'entité et aucune référence nommée
    hors entités XML ne passe : le chargement externe et l'expansion d'entité sont fermés
    avant analyse. Les URI restent des données, les espaces significatifs sont préservés et
    un XML tronqué rend un refus avec ligne et colonne.
31. **D03 lit les métadonnées et sépare les portées.** `gan/read_project.py` rend nom,
    organisation, description, lien, locale et version comme **partageables**, et date
    d'affichage, index de vue, séparateurs, vues, colonnes, options et zoom comme
    **préférences locales**. Les attributs bruts de la racine et de chaque colonne sont
    conservés pour une réexportation équivalente. Sur `m2-fs-base-entree`, la date
    d'affichage `2026-11-24` diffère de la première date planifiée `2026-11-20` : la
    confondre avec la date du projet décalerait la chronologie.
32. **D04 lit les tâches dans l'ordre du fichier.** Identifiants et UID, hiérarchie et niveau,
    dates, durée, avancement, contraintes, notes, couleur, état déplié, marqueur de réunion,
    champs personnalisés et liens sont typés : une date ISO, un entier positif, un avancement
    de 0 à 100, un type de lien de 1 à 4, une dureté `Strong` ou `Rubber`. Un groupe est une
    tâche sans durée dont les enfants portent le niveau ; un jalon est une tâche de durée
    nulle. Chaque refus nomme le chemin fautif — `tasks/task[2]/depend[0]/type` — et deux
    tâches homonymes restent distinctes par leur identifiant.
33. **D05 relit le calendrier sans le réinventer.** La semaine type vient de
    `<default-week>` (`0` travaillé, `1` chômé) et le temps de travail passe par
    `CalendrierTravail` : les jours ouvrés relus sont ceux du moteur. Deux emplacements de
    fériés coexistent et un seul compte : `<calendars><date …/>` est appliqué, tandis que
    `<calendars><day-types><days>` est ignoré par la référence (écart A05-m11) — conservé,
    signalé, `pret_pour_recalcul` faux. Le mois se lit en base un : `month="10"` tombe en
    octobre. Sur la semaine du 23 novembre 2026, `m16` rend quatre jours ouvrés, `m11` en
    rend cinq. Un calendrier absent retombe sur le lundi-vendredi avec un avertissement, et
    une semaine sans jour travaillé est refusée plutôt que calculée.
34. **D06 résout les liens dans le bon sens.** Un `depend` est écrit dans la tâche
    prédécesseur et son `id` désigne le successeur (mesure A05) : le lecteur rend `source`
    = porteur, `cible` = tâche visée, avec `type`, `nature`, `difference`, `durete` et
    `souple`. Les références sont résolues après lecture de toutes les tâches, donc une
    arête vers une tâche écrite plus loin existe. Un lien cassé, une relation d'une tâche à
    elle-même, un doublon ou un cycle restent dans `liens` et sortent dans `ecarts` avec la
    tâche et l'identifiant concernés ; `resolus` ne garde que les arêtes utilisables. Les
    cycles sont détectés sans récursion et rendus une seule fois.
35. **D07 lit les ressources sans confondre les homonymes.** L'identité est l'`id` : deux
    « Camille Roy » gardent leurs rôles distincts, leur contact et leur téléphone. La charge
    d'une affectation est un pourcentage décimal, le rôle vient de l'affectation, et une
    référence absente comme une charge hors de 0 à 100 sortent dans `ecarts` avec la
    ressource et la tâche concernées. Chaque ressource du corpus porte un taux `standard`
    (40 et 55) : il devient `taux`, tous les taux restent dans `taux_detail`, et
    `sans_financier()` les retire pour l'aperçu. `rapprocher` rend les fiches candidates,
    multiples comprises, sans choisir.

36. **D08 préserve baselines et extensions.** Une baseline importée garde ses dates propres
    même après déplacement de la tâche courante ; son absence du corpus est un écart nommé,
    pas une erreur. Tout élément hors schéma est conservé passivement (`opaque=True`) : une
    `<task>` cachée dans une extension ne crée aucune tâche, une référence `task-id` vers un
    absent est expliquée, une extension à la racine est signalée. `SCHEMA` couvre exactement
    le corpus observé.

37. **D09 assemble le document et son rapport.** Toutes les sections lues sont réunies dans
    un `DocumentImporte` avec cardinalités, période, version de profil et dates sauvegardées.
    Une section illisible devient un constat localisé au lieu d'un échec global : le même
    aperçu montre plusieurs erreurs, triées par sévérité, emplacement et règle, donc stables
    d'une lecture à l'autre. `recalcul_effectue` reste faux, et rien n'est écrit.

38. **D10 rapproche sans jamais fusionner par le nom.** Quatre modes explicites —
    `nouveau`, `sous_planning`, `fusion`, `dates_seules` — et un appariement par UID : un
    renommage reste un appariement, un réimport identique ne crée aucun doublon, un UID venu
    d'un autre projet devient candidat avec sa raison, deux homonymes restent deux candidats.
    En `fusion`, un objet connu absent est une suppression proposée, signalée par
    `decision_requise`. `dates_seules` ne crée ni ne supprime rien et le diff depuis la
    dernière importation est listé UID par UID.

39. **D12 écrit le profil cible.** Le writer sérialise un document importé en `.gan`
    UTF-8 sans BOM, avec l'ordre des sections et des attributs du profil observé, des
    identifiants renumérotés et remappés dans les liens, affectations et champs. Chaque
    référence est vérifiée : un lien ou une affectation qui ne se résout pas refuse
    l'écriture. Deux appels rendent la même chaîne, et ce qui n'est pas réécrit — extensions
    opaques, baselines — est nommé dans le rapport.

40. **D13 prouve l'aller-retour sur tout le corpus.** Les 84 fixtures relues après écriture
    rendent le même état métier : tâches, dates, liens, calendrier, ressources, taux,
    affectations, absences. Deux exports de la même révision sont identiques, l'écriture est
    idempotente et un réimport ne crée aucun doublon. Cinq différences sont assumées —
    renumérotation, extensions et baselines non réécrites, ordre normalisé, fériés ignorés
    réécrits au même endroit — et réunies dans [resultats-gan.md](resultats-gan.md). Reste
    l'ouverture réelle par GanttProject et le profil 2.x, non prouvés.

41. **D11 branche l'import complet.** Un `.gan` téléversé devient un aperçu borné — taille du
    fichier et 200 opérations — qui rend le rapprochement, les constats et `decision_requise`.
    L'aperçu traduit désormais tout ce que le fichier porte : tâches typées (groupe, jalon),
    liens, ressources avec leurs absences, affectations ; le mode dates seules ne touche que
    les dates. L'application réutilise la transaction de C13 et persiste la structure par
    `apply_structure.persister` : tâches, jalons, liens, ressources, affectations, absences.
    Le calendrier du fichier suit la même transaction : l'aperçu ajoute une opération
    `calendrier` quand la semaine type ou les fériés diffèrent du calendrier standard, et
    `apply_structure.enregistrer_calendrier` écrit `PlanningCalendar` avant les dates.
    Une tâche que le lot ne crée pas et que le projet ignore reste refusée en 422, et la
    conservation du document source reste refusée tant qu'aucun stockage n'est branché.

42. **D14 exporte une révision déterminée.** `POST /exports/gan` exige `require_exports`,
    vérifie la révision, puis rend le `.gan` avec nom porteur de révision, empreinte, taille,
    profil et nombre d'avertissements en en-têtes. Le contenu est déterministe, et ce que le
    format ne porte pas — coût manuel, devise, priorité, contrainte non mesurée — sort dans le
    rapport de compatibilité au lieu d'être inventé.

43. **D15 explique la compatibilité à l'utilisateur.** `compatibilite-gan.md` dit, par
    version, ce qui est importé, exporté, préservé ou refusé ; comment ajouter une fixture
    au corpus sans dépendre de la distribution amont ; comment expliquer un écart sans le
    masquer ; quels points de montage brancher. Le profil 3.3.3330 est mesuré sur les
    84 fichiers, 2.x et l'absence de version restent à relire faute de fixture, et
    l'ouverture réelle par GanttProject n'est pas automatisée.

44. **E01 fixe les parcours de l'éditeur.** `ux.md` décrit les huit parcours — ouvrir,
    créer, éditer, relier, recalculer, comprendre une date, importer, exporter —, la place
    de la vue Diagramme dans Planification, la disposition à 1280×720 avec deux maquettes,
    le vocabulaire métier, les interactions souris et clavier, les états vides, d'erreur et
    de conflit, et le rapprochement avec l'ancien écran. La recette visuelle réelle reste
    en E13.

45. **E02 branche le client d'API et les jeux simulés.** `lib/gantt/api.ts` réutilise le client HTTP
    existant et laisse `agentPath` ajouter le préfixe de portail : le même chemin sert sur Windows
    et sur le portail privé. Les erreurs sont typées — conflit de révision récupérable, refus de
    droits nommé —, l'export lit ses métadonnées en en-têtes, l'import envoie le fichier borné en
    multipart. `types.ts` reprend le contrat B06, `fixtures.ts` fournit un petit planning, un
    planning de 400 tâches et un scénario de conflit. Quatorze tests Vitest couvrent le tout ;
    `node` est désormais installé dans `toolchain/node`.

46. **E03 monte la vue Diagramme.** L'onglet rejoint Planification, chargé à la demande par
    `retryableLazy` et protégé par la limite de vue existante. `GanttWorkspace` lit l'état et
    les capacités, annule sa requête au changement de projet, affiche le bandeau début, fin et
    révision, l'état vide et la consultation seule, et n'interroge pas le serveur quand la vue
    est inactive. `project-gantt.css` reprend les variables du planning. Le test de navigation
    accepte le troisième onglet en gardant les outils dans leur menu.

47. **E04 construit la table hiérarchique.** `TaskTreeTable` affiche groupes, tâches, jalons,
    identifiants, dates, durée, avancement et responsables. Le repli, le tri et les colonnes
    s'appliquent à l'affichage : le tri porte sur les frères et ne change ni la hiérarchie ni
    l'ordre transmis au moteur. Les lignes sont identifiées par la clé de la tâche, ce qui
    conserve le focus au rafraîchissement ; deux homonymes restent deux lignes distinctes.
    Le clavier parcourt, replie, déplie et ouvre ; les largeurs et l'ordre des colonnes se
    règlent aussi au clavier. Sept tests couvrent la table.

48. **E05 construit la chronologie.** `timeScale.ts` compte en jours civils UTC, numérote les
    semaines ISO et les semaines relatives au projet, et regroupe jours, semaines, mois et
    années. `Timeline` place une barre par tâche, une enveloppe par groupe, un losange par
    jalon du même jour, hachure les jours chômés et marque aujourd'hui. Le zoom va du jour à
    l'année sans déplacer les dates, et la chronologie reprend les lignes visibles de la
    table, repli compris. Sept tests couvrent l'échelle et le rendu.

49. **E06 affiche et édite les dépendances.** `DependenciesLayer` relie les barres du
    prédécesseur au successeur, oriente la flèche, distingue les quatre types, le décalage et
    la fermeté, et compte les liens qu'un groupe replié masque au lieu de tracer une flèche
    vers une ligne absente. `DependencyEditor` crée, modifie et retire un lien, refuse un lien
    sur soi-même et un cycle en nommant le chemin, borne le décalage et ramène le focus au
    champ fautif. Le workspace tient un brouillon de liens et le dit ; l'écriture reste en E08.

50. **E07 construit l'édition métier des tâches.** `TaskEditor` couvre les champs que le
    contrat B06 accepte : titre, durée, début, contrainte, priorité, responsable. Il valide
    avant tout appel, ramène le focus au champ fautif, convertit une tâche en jalon à durée
    nulle et duplique sans toucher la source. Une tâche récapitulative refuse l'édition de sa
    durée et le dit. Les champs hors contrat — avancement libre, notes, styles — ne sont pas
    inventés : le formulaire indique où ils se saisissent et qu'ils restent conservés à
    l'import. Le workspace tient le brouillon et l'annonce.

51. **E08 ajoute les gestes et l'aperçu commun.** Un déplacement ou un redimensionnement ne
    touche pas la tâche : il produit une projection locale, puis une opération `tache_modifier`
    — `tache_deplacer` reste réservé au changement de parent. Le workspace simule, montre les
    dates avant et après avec leurs raisons, et n'applique qu'avec le condensat du serveur.
    Une alerte bloquante désactive Appliquer, un conflit de révision conserve le geste et
    propose Actualiser, Échap rend le focus au déclencheur. Sept tests couvrent les opérations
    et l'aperçu.

52. **E09 organise et copie la structure.** `taskTree.ts` monte, descend, indente et
    désindente une tâche parmi ses frères, et copie une sélection avec ses descendants. Une
    copie remappe ses liens internes et nomme les liens qui sortent de la sélection au lieu de
    les recréer ; le collage produit des créations et des liens pour le moteur. Le retrait
    n'agit que sur le brouillon, et le dit : le contrat ne porte pas encore de suppression de
    tâche. Neuf tests couvrent les fonctions et la barre d'actions.

53. **E10 fournit la vue, la recherche et la navigation.** `viewPreferences.ts` filtre sans
    toucher aux tâches : recherche sans casse ni accents, avancement, responsable, échéance,
    retard, chemin critique quand le calcul existe, date à atteindre. Un groupe reste visible
    dès qu'un descendant est retenu. La dernière vue se mémorise par projet et opérateur ;
    quand un filtre ne rend rien, l'écran propose d'approcher la tâche cherchée et rétablit
    la sélection. Un lien `?tache=` ouvre directement la tâche. Neuf tests couvrent les
    filtres, les préférences et les options.

54. **E11 intègre les parcours .gan.** L'assistant d'import envoie le fichier borné au
    serveur, montre la taille, l'empreinte, le mode, les compteurs, les constats et les
    rapprochements, puis laisse choisir les opérations à retenir ; il ne décide pas du mode à
    la place de l'utilisateur et ne prétend pas connaître le projet d'origine, que le contrat
    d'aperçu ne rend pas. Le dialogue d'export demande une révision et un profil, affiche nom,
    taille, empreinte et avertissements, et n'invente aucun fichier en cas de conflit. Cinq
    tests couvrent les deux parcours.

55. **E12 prépare les fichiers Windows et le portail.** `files.ts` borne un `.gan` à 5 Mo,
    refuse les dossiers système, les partages réseau et les chemins de périphérique, nomme
    l'export sans caractère interdit et télécharge par le navigateur. Le client natif est
    détecté s'il expose `__TAURI__` ; sinon le repli web s'applique sans branche dans les
    composants. Huit tests couvrent les bornes, les chemins, l'export et les deux modes.
    Le module Rust `gantt_files.rs` reste à écrire à ce moment-là : le client Tauri ne se liait
    pas sur ce poste faute de linker MSVC. *Correction du 25 novembre 2026 : `maintenance/tauri-dev-env.ps1`
    fournit l'environnement MSVC, le module est écrit, déclaré dans `main.rs`, lié, et ses huit
    tests s'exécutent (`qualification-plateformes.md`).*

56. **E13 recette l'éditeur.** Cent cinq tests verts sur treize fichiers, compilation et
    construction réussies, contrôle de textes sans alerte sur `gantt/`, lecture de 400 tâches
    sous 4 s et scénario créer, relier, déplacer, comparer, annuler, exporter joué de bout en
    bout. La recette a trouvé et fait corriger une chronologie rendue deux fois, un geste sans
    effet dans la même rafale, une soumission bloquée par la validation native et une aide
    mêlée au nom accessible. Restent ouverts : captures aux trois résolutions, lecteur
    d'écran réel, multi-sélection, suppression de tâche et partie native Windows.

57. **F01 ouvre les ressources.** `ResourceEditor` crée et modifie une ressource : nom,
    rôle, courriel, téléphone, taux par profil, indisponibilités, actif ou archivé. Une
    ressource externe garde son identité par sa clé, même homonyme d'une personne du
    référentiel, et le sélecteur montre la clé à côté du nom. Le retrait demande
    confirmation et rappelle que les affectations partent avec lui ; l'archivage les
    conserve. Sept tests couvrent la création, le préremplissage, les refus, l'archivage,
    le retrait et la liaison au référentiel. Le contrat B06 ne portait ni taux ni
    indisponibilités : la commande `ressource` les accepte désormais, avec deux cas ajoutés
    au jeu simulé et deux tests de simulation.

58. **F02 édite les affectations.** `AssignmentEditor` liste les personnes d'une tâche avec
    leur charge, leur rôle et la coordination, affiche la charge cumulée et rappelle le
    responsable de la tâche sans le confondre avec la coordination. Affecter, changer le
    taux, déplacer la coordination et retirer produisent des opérations `affectation`
    simulées avant application ; la coordination reste unique et le retrait demande
    confirmation. Sept tests. Le moteur ignorait l'action `modifier` que le schéma
    acceptait : elle remplace charge, rôle et marqueur, et refuse une affectation absente ;
    un cas de contrat de plus, deux tests de simulation et une note d'API.

59. **F03 construit le diagramme de charge.** `ResourceTimeline` répartit la charge par
    ressource ou par rôle, par semaine ou par jour, avec charge, capacité et dépassement,
    et rend la même information en table pour qui ne voit pas les barres. `resourceLoad.ts`
    reprend la règle du moteur : une affectation apporte sa quotité par jour ouvré, une
    absence met la capacité à zéro, un jour hors calendrier ne crée jamais de dépassement.
    Une période ouverte nomme les tâches qui composent le total et permet de les ouvrir.
    Sept tests couvrent le recouvrement à 150 %, l'absence, les deux granularités, le
    regroupement par rôle, les états vides et la navigation vers la tâche.

60. **F04 rend les coûts utilisables.** `TaskCosts` présente, par tâche, le coût calculé,
    le montant saisi et le montant retenu avec sa règle d'origine, puis le total du projet
    avec sa part calculée et sa part saisie. `taskCosts.ts` reprend la règle du moteur :
    quotité × jours ouvrés × huit heures × taux horaire, taux `standard` d'abord, plusieurs
    taux sans `standard` signalés et comptés pour zéro plutôt que devinés, arrondi au
    centime. Un coût saisi remplace le calculé, un groupe non saisi vaut la somme de ses
    enfants et n'est jamais compté deux fois. Sans la faculté des coûts, aucun montant n'est
    rendu. Sept tests couvrent le calcul, la priorité du saisi, la somme de groupe, le taux
    indéterminé, l'arrondi, le jalon et le masquage.

61. **F05 gère les propriétés personnalisées.** `custom_fields.py` porte la règle : quatre
    types (texte, nombre, date, oui ou non), une clé stable qui sert à l'échange et un
    libellé renommable, un défaut appliqué quand la valeur manque, une valeur convertie selon
    le type et refusée en nommant la propriété. L'ordre, la visibilité et l'archivage sont
    indépendants ; une propriété archivée garde les valeurs acquises. `CustomColumns` édite
    cette configuration, vérifie une valeur par type, affiche la correspondance d'export et
    déplace les colonnes. Quinze tests serveur et huit tests d'écran. Limite dite à l'écran :
    le contrat B06 ne transporte pas encore la configuration, elle reste locale.

62. **F06 ajoute les colonnes calculées.** `calculated_fields.py` définit une grammaire
    étroite : nombres, champs de la projection, quatre opérations, parenthèses et six
    fonctions (`min`, `max`, `abs`, `round`, `plafond`, `si`). Un caractère refusé est
    localisé, un champ ou une fonction inconnue est nommé, la longueur, le nombre de nœuds et
    la profondeur sont bornés. Les dépendances entre colonnes sont ordonnées et un cycle est
    nommé ; une colonne ne peut pas se lire elle-même. Une donnée absente rend l'absence, pas
    zéro, et une division par zéro est un diagnostic. `FormulaEditor` vérifie l'expression,
    montre le résultat sur les lignes affichées et réserve les champs de coût à la faculté
    correspondante. Dix-sept tests serveur et huit tests d'écran.

63. **F07 compare les versions de référence.** `baseline_projection.py` lit une baseline
    D08 ou son dictionnaire, compare tâche par tâche et rend un écart signé en jours, sans
    jamais modifier la référence. Une baseline incomplète — dates absentes, lecture
    historique — produit un avertissement et un écart inconnu plutôt qu'un faux décalage.
    L'usage est tenu à part : nombre de consultations et dernière date. `BaselineOverlay`
    choisit la référence, montre le résumé, la table des écarts et les avertissements, et
    ouvre la tâche comparée. Dix tests serveur, sept tests d'écran. Limite dite : le serveur
    ne rend pas encore les baselines enregistrées, la référence figée à l'écran reste locale.

64. **F08 montre le chemin critique et le réseau.** `criticalPath.ts` calcule en jours les
    débuts au plus tôt et les marges par un tri topologique : un cycle est nommé, la marge
    nulle désigne la branche critique, et les dates du planning ne sont pas réécrites.
    `CriticalPathView` nomme la chaîne sans marge, `PertGraph` place chaque tâche après ses
    prédécesseurs, marque les branches critiques, offre une sélection au bouton, un zoom
    compact ou confort et la même information en table. Dix tests couvrent le diamant, la
    branche à marge, les niveaux, la sélection, le projet sans lien, le cycle et les états
    vides.

65. **F09 règle calendriers et affichage.** `calendar.ts` porte la règle des jours ouvrés
    (semaine type et fériés) et une incidence explicite : nombre de jours ouvrés avant et
    après, écart, fin estimée, avec la mention qu'il s'agit d'une estimation avant
    ordonnancement complet. `CalendarEditor` édite la semaine type et les fériés en brouillon,
    montre l'incidence avant d'enregistrer et n'active l'enregistrement qu'en cas de
    changement. `ChartSettings` règle les repères, le contraste, les colonnes affichées et la
    période, avec refus d'une période fixe incomplète ou d'une liste de colonnes vide. Onze
    tests. Le calendrier part à l'aperçu sous la forme attendue par le moteur (`semaine`,
    `feries`) : l'écart entre cette forme et les champs `week`/`holidays` du schéma B06 est
    noté dans `contrats-valides.md`.

66. **F10 raccorde historique, annulation et brouillon.** `undo.py` construit une
    contre-opération à partir des opérations enregistrées, puis la vérifie sur l'état courant :
    une tâche retirée depuis, une affectation recréée entre-temps, un état antérieur absent ou
    un événement déjà annulé sont refusés avec un motif, jamais appliqués de force. Un
    brouillon garde son opérateur, sa révision et son horodatage ; une autre révision le rend
    périmé plutôt que rejouable. `PlanningHistory` liste le journal du plus récent au plus
    ancien avec acteur et causalité, prépare les contre-opérations, affiche les refus et
    reprend un brouillon à révision égale. Dix-sept tests serveur, huit tests d'écran. Le
    journal affiché reste celui des écritures faites depuis cet écran : aucune route
    d'historique durable n'existe encore.

67. **G01 ouvre l'échange CSV.** `exchange/csv.py` porte les profils observés : délimiteur,
    guillemet, encodage, format de date et colonnes. Une note multiligne entre guillemets reste
    une valeur, une ligne au nombre de colonnes incohérent est refusée avec son numéro, une
    date invalide est localisée. À l'export, une valeur commençant par `=`, `+`, `-` ou `@`
    est neutralisée pour qu'un tableur ne l'exécute pas. `CsvExchange` montre le profil,
    l'aperçu de correspondance, les refus et l'extrait exporté. Quinze tests serveur, six
    tests d'écran. Limite dite : le contrat n'accepte pas encore un import CSV direct, les
    lignes retenues ne sont pas écrites.

68. **G02 fournit l'échange tableur.** `exchange/spreadsheet.py` s'appuie sur `openpyxl`, déjà
    embarqué par Kiara. Un classeur est reconnu à sa structure : un CSV renommé en `.xlsx` est
    refusé, comme le tableur le refuserait. Les valeurs sont typées — date en ISO, nombre en
    flottant, booléen —, une date avec heure est ramenée à sa date en le disant, une formule
    sans valeur calculée est signalée au lieu d'être devinée. À l'écriture, une valeur
    commençant par un des caractères de formule est écrite comme texte. `SpreadsheetExchange`
    nomme la feuille, montre les colonnes et les limites (32 feuilles, 100 000 lignes,
    32 767 caractères). Douze tests serveur, cinq tests d'écran. Limite dite : le contrat
    n'accepte pas encore un classeur direct, la préparation ne l'écrit pas.

69. **G03 cadre Microsoft Project.** `msproject/mspdi.py` lit et écrit MSPDI, le XML publié
    par Microsoft Project : UID, nom, début, durée ISO, jalon, parent et prédécesseurs. Les
    durées sont converties à huit heures par jour, la même constante que les coûts ; un jalon
    sans durée est écrit comme jalon. Les formats binaires `.mpp` et `.mpx` sont refusés en le
    disant : les décoder demanderait une bibliothèque propriétaire, et prétendre le contraire
    serait une fausse preuve. Les champs que MSPDI ne porte pas — propriétés personnalisées,
    baselines, absences, taux — sont annoncés au lieu d'être perdus en silence. `MsProjectExchange`
    affiche le format, les conversions, les champs conservés côté Kiara et le refus des formats
    binaires. Quatorze tests serveur, cinq tests d'écran.

70. **G04 importe les calendriers iCalendar.** `exchange/ical.py` déplie les lignes RFC 5545,
    lit `VEVENT` avec `DTSTART`/`DTEND`, développe `RRULE` en `WEEKLY` avec `BYDAY`, `COUNT`
    ou `UNTIL`, retire les `EXDATE` et ramène un événement horodaté à sa date en le disant.
    Une récurrence non prise en charge est nommée, un événement sans début est refusé avec son
    UID, et la politique de doublon (signaler, remplacer, ignorer) s'applique dans le fichier.
    `CalendarImport` montre les événements, les jours concernés et ceux déjà fériés avant de
    retenir quoi que ce soit. Treize tests serveur, six tests d'écran. Limite dite : le contrat
    n'accepte pas encore un import iCalendar direct.

71. **G05 projette les rapports une seule fois.** `gantt/reports/projection.py` définit la
    sélection commune — période, tâches, colonnes, rendu, légende, titre — et rend les lignes, les
    totaux et une empreinte du contenu. Une colonne de coût sans droit disparaît au lieu d'être mise
    à zéro, une tâche demandée mais absente est signalée, une période sans ligne produit un rapport
    vide explicite et non une erreur. `reports/projection.py` compte aussi les colonnes réservées au
    serveur, refusées nommément. `lib/gantt/reportProjection.ts` porte la même règle côté écran :
    validation avant envoi, colonnes filtrées par les droits, totaux alignés sur les colonnes et
    comparaison de deux rendus par la révision et l'empreinte renvoyées par le serveur, sans
    recalculer de hachage client. Treize tests serveur, neuf tests client.

72. **G06 produit les images et prépare l'impression.** `gantt/reports/images.py` dessine le
    diagramme et la charge avec Pillow depuis la projection de G05 : format PNG ou JPEG, largeur,
    échelle, fond, légende, hauteur de page et nombre de pages. Une plage trop longue est découpée
    en pages numérotées portant titre, période, révision et empreinte ; au-delà de vingt pages le
    refus nomme le remède. Une plage trop large réduit l'échelle et le dit. Deux rendus de la même
    révision donnent les mêmes octets, ce que la référence n'obtient pas pour le PDF ni le HTML
    (écart A07-7). L'archive d'impression reproduit la sortie de la référence — des pages PNG dans
    un ZIP — avec un manifeste et des dates figées. Le rendu PERT est refusé nommément : A07 le
    relève comme greffon déclaré, sans export d'image mesuré. `ChartExport` reprend la même
    géométrie pour l'aperçu, règle format, largeur, échelle, fond et légende, et imprime l'aperçu
    par la boîte du système. Limite dite : le fichier est écrit par l'exporteur du serveur, aucune
    route ne le renvoie encore ; le dossier de preuve `toolchain/preuve-g06/` contient un PNG de
    planning, un PNG de charge, l'archive d'impression et une image écrite dans un dossier dont le
    nom porte accents, espace et esperluette. Treize tests serveur, onze tests d'écran.

73. **G07 écrit le rapport HTML.** `gantt/reports/html.py` produit un fichier unique de cinq
    sections — synthèse, tâches, ressources, calendrier, diagramme — avec styles et diagramme SVG
    en ligne, donc sans aucune dépendance distante : `verifier_autonomie` le contrôle et la recette
    l'a vérifié sur deux documents. Tout texte du planning est échappé, y compris les noms de tâche
    qui pourraient ressembler à du balisage, et aucun lien fourni par l'utilisateur n'est rendu.
    Deux générations donnent les mêmes octets, ce que la référence n'obtient pas (écart A07-7). Une
    section absente n'est pas une section vide : un calendrier non fourni est nommé au lieu d'être
    supposé. `HtmlReportOptions` choisit sections et thème et annonce ce que le fichier contiendra.
    Limite dite : le document est écrit par l'exporteur du serveur, aucune route ne le renvoie
    encore, et le rendu n'a pas été ouvert dans un navigateur sur ce poste — la structure a été
    vérifiée par analyse du document, pas à l'œil. Preuves : `toolchain/preuve-g07/rapport.html` et
    `rapport-sombre.html`. Quatorze tests serveur, huit tests d'écran.

74. **G08 écrit les rapports PDF.** `gantt/reports/pdf.py` met en page la même projection avec
    sections choisies, papier A4, A3 ou Lettre, orientation, marge, échelle du diagramme et
    pagination. Le texte reste du texte : `pypdf` relit les noms de tâche, les titres de section et
    les jours fériés depuis le fichier produit. `rl_config.invariant` fige producteur et date, donc
    deux générations de la même révision donnent les mêmes octets, ce que la référence n'obtient pas
    (écart A07-7) ; les métadonnées nomment le document, sa révision et son empreinte. Le diagramme
    prend la largeur de la page et se resserre avec des repères de semaine quand la plage s'allonge ;
    une réduction est écrite sur la page, jamais silencieuse. `PdfReportOptions` règle papier,
    orientation, échelle et pagination et le dit quand la pagination est retirée. Limite dite : le
    PDF est écrit par l'exporteur du serveur, aucune route ne le renvoie encore. Preuves :
    `toolchain/preuve-g08/synthese.pdf`, `planche-large.pdf`, `rapport-long.pdf` (5 pages) et leurs
    rendus PNG à 90 dpi, obtenus par `pypdfium2` installé dans l'atelier pour la recette seulement.
    Onze tests serveur, huit tests d'écran.

75. **G09 branche les exporteurs sur une file de travaux.** `gantt/reports/jobs.py` écrit
    chaque demande sur disque avant de l'exécuter : l'état passe de `en_attente` à `en_cours` puis
    `termine` ou `echec`, avec un code stable (`contrat`, `generation`, `interrompu`) pour qu'un lot
    classe les échecs sans lire la prose. Les six formats de G01, G02, G03, G06, G07 et G08 sortent
    de la même file, avec la révision fixée dans l'instantané conservé : une reprise rejoue la même
    révision, jamais celle du jour. Un travail en attente s'annule, un travail en échec, annulé ou
    interrompu se reprend, un fichier expire après une heure et un travail interrompu au-delà est
    soldé en échec au lieu de rester `en_cours`. Les limites sont dites : instantané de 4 Mo, fichier
    de 12 Mo, 200 travaux conservés. `project_gantt_format_exports.py` expose création, liste, suivi,
    annulation, reprise, téléchargement et purge sous le droit d'export, avec l'empreinte et la
    révision en en-têtes. `maintenance/export_gantt.py` donne le parcours d'automatisation : une
    ligne JSON par travail (`etat`, `fichier`, `empreinte`, `code`), code de sortie 0 ou 1, lot par
    dossier. Limite dite : l'exécution est synchrone, aucun fil n'est lancé, car les exporteurs
    connus rendent en moins d'une seconde sur le corpus — ajouter un fil créerait un mode d'échec
    sans bénéfice mesuré, et l'état durable suffira le jour où un export dépassera la limite.
    Dix-neuf tests serveur.

76. **G10 couvre les fichiers locaux et les partages.** `client-tauri/src/gantt_files.rs`
    décide au lieu d'ouvrir une boîte de dialogue : emplacement déduit du chemin (dossier local,
    partage UNC, disque cloud monté), état d'un fichier comparé à l'empreinte retenue à
    l'ouverture, écriture dans un temporaire du même dossier puis remplacement, copie de secours
    `.gan.avant` quand elle est demandée, refus nommés — `fichier_modifie`, `fichier_absent`,
    `lecture_seule`, `contenu_vide` — que l'écran reprend mot pour mot. `SharedFileActions` affiche
    l'emplacement, l'état depuis l'ouverture et l'autorisation d'écriture, refuse l'écrasement d'un
    fichier modifié hors Kiara sans confirmation, propose toujours une copie séparée, et liste les
    fichiers récents avec leur emplacement. Limite dite alors : le module n'était pas lié au client,
    ses huit tests Rust ne s'exécutaient pas. *Correction du 25 novembre 2026 : le module est lié et
    ses huit tests passent avec `cargo test` (20 tests au total, `qualification-plateformes.md`) ;
    la recette manuelle en huit points reste à jouer sur un poste partage monté (`recette-fichiers.md`).*
    Dix tests d'écran.

77. **G11 couvre WebDAV et les parcours cloud.** `exchange/remote_files.py` sépare les décisions
    du réseau : un `Transport` de trois appels (`PROPFIND`, `GET`, `PUT`), que `TransportHttp`
    remplit avec `urllib` et qu'un faux serveur remplit en recette. La publication porte l'`ETag`
    lu ; si le fichier a changé, le serveur répond `412` et Kiara ne remplace rien (`ConflitDistant`
    au code `conflit`). Un verrou (`423`), une session expirée (`401`), un dossier absent (`409`),
    un quota (`507`) portent des codes nommés que l'écran traduit en actions : se reconnecter,
    recharger, publier une copie. Aucune donnée d'authentification n'est conservée ici : le
    transport reçoit des en-têtes déjà construits par les dispositifs Kiara. La matrice de parcours
    dit ce qui est direct et ce qui passe par un fichier : WebDAV et GanttProject Cloud sont
    équivalents par fichier, seul le partage Kiara est direct, FTP reste non couvert.
    `RemoteProjectActions` affiche les versions, propose lire, publier et copier, et rend la matrice
    lisible. Limite dite : aucune connexion distante n'est configurée dans cette fenêtre, donc
    l'écran branché sur le portail n'appelle encore aucun serveur ; la preuve réseau est le faux
    serveur des tests. Onze tests serveur, dix tests d'écran.

78. **G12 ferme la couverture d'échange.** `exchange/format_imports.py` traduit un CSV, un
    classeur, un MSPDI ou un iCalendar en opérations `tache_creer` recevables par la simulation de
    C12 et donc par l'application de C13 : un import d'échange suit la même transaction qu'un
    import `.gan`, avec aperçu, jeton et diff. Les clés proposées sont préfixées par leur format,
    une ligne sans nom ou à durée illisible est refusée en la nommant, et la limite de deux cents
    opérations est dite avant d'être atteinte. L'iCalendar reste en lecture seule avec son motif :
    le contrat n'a pas encore d'opération de calendrier, et faire croire à une écriture serait une
    fausse preuve. `project_gantt_format_imports.py` n'expose que l'aperçu (`/formats` et
    `/preview`) : aucune écriture ne contourne le jeton de prévisualisation. La matrice
    `recette-echanges.md` donne, pour chaque format, son lecteur, son écrivain, sa preuve, ce qu'il
    ne porte pas et le droit requis ; `parite.md` remplace les « absent » par le livrable côté
    Kiara. Limite dite : le fichier source n'est pas conservé à l'import, la case de conservation
    n'étant pas branchée. Onze tests serveur.

79. **G13 ouvre une session locale hors ligne.** `client-qwen/gantt_local.py` tient un document
    au format du contrat B02 dans le profil local du relais : créer, ouvrir, appliquer des
    opérations de type B06, enregistrer. L'écriture passe par un temporaire puis un remplacement,
    et laisse une copie `.avant` ; la reprise retrouve le document principal ou, s'il est illisible,
    la copie de secours. Une modification externe est détectée par l'empreinte retenue à
    l'ouverture et bloque l'enregistrement jusqu'à confirmation. Les dates de fin se calculent sur
    les jours ouvrés du calendrier du document, fériés compris. Limite dite, et non masquée : la
    session locale n'ordonnance pas les liens, ne calcule ni chaîne critique ni coûts, et marque le
    document `ordonnance: false` pour qu'aucun écran ne présente ces dates comme un ordonnancement
    complet ; les tests du moteur ne sont donc pas rejoués hors ligne, et la recette qui compare
    dates locales et dates serveur reste à faire quand le cœur de calcul sera empaqueté avec le
    relais. `lib/gantt/localSession.ts` porte l'état de cette session côté écran. Treize tests
    serveur, neuf tests client.

80. **G14 rattache un fichier local à un projet partagé.** `LocalProjectTransfer` rend le
    transfert explicite : on choisit le projet, on demande un aperçu, on lit les conflits de version,
    de tâche et de calendrier, et chaque conflit reçoit une issue parmi celles que le conflit
    autorise. `apercuValide` refuse d'appliquer un aperçu préparé pour un autre projet ou privé du
    droit d'écriture : réduire les droits ou changer de projet invalide l'aperçu au lieu de laisser
    passer un transfert préparé dans un autre contexte. Le formulaire conserve l'identité externe, la
    version locale et l'empreinte, et laisse la récupération du brouillon local accessible quand un
    transfert échoue. Limite dite : le portail ne voit aucun fichier local dans cette fenêtre, donc
    aucun transfert réel n'a été joué, et aucun conflit de calendrier n'a été produit par le serveur
    — le genre est déclaré, pas encore éprouvé. `recette-hors-ligne.md` donne les six vérifications à
    jouer sur un poste outillé. Onze tests d'écran.

81. **H01 fixe le contrat des outils IA.** `outils-ia.md` définit quatre outils — `planning_lire`,
    `planning_chercher`, `planning_simuler`, `planning_proposer` — avec une enveloppe commune qui
    porte projet, révision, portée, pagination, troncature et refus typé. Aucun outil n'écrit : une
    mutation passe par une proposition approuvée puis par l'application de C13. Les budgets sont
    écrits : cinquante lignes par page, huit mille octets par réponse, deux cents opérations, trois
    variantes, vingt propositions. Cinq codes de refus — `permission`, `hors_projet`,
    `revision_perimee`, `objet_ambigu`, `budget` — disent quoi répondre au lieu de laisser le modèle
    deviner. Le document donne aussi six situations de recette, dont l'homonymie et la révision
    périmée.

82. **H02 donne accès aux données de planning.** `assistant_read.py` lit calendrier, tâches,
    jalons, liens, charge et ressources par sections choisies, avec filtres texte, responsable et
    dates, pagination de cinquante lignes et coupure au budget d'octets qui se déclare (`tronque`).
    `chercher` résout une tâche par clé ou par terme et rend `objet_ambigu` avec les candidats quand
    deux tâches portent le même nom. Un autre projet est refusé sans qu'aucun nom de tâche
    n'apparaisse, et les coûts disparaissent sans la faculté au lieu d'être mis à zéro. `source`
    rend la révision citable pour que chaque date reste attribuable. Quatorze tests.

83. **H03 simule les changements.** `assistant_simulation.py` résout d'abord la cible, puis calcule
    une ou plusieurs variantes sur une copie : échéances avant et après avec écart en jours, charge
    d'arrivée, risques et diagnostics du moteur. L'instantané reçu n'est pas modifié — l'empreinte
    avant et après est comparée — et la révision reste celle du planning. Une variante sans effet le
    dit (`revisee: false`) au lieu de faire croire à un changement. Le moteur gagne un point d'entrée
    public `etat_apres` pour lire l'état d'arrivée sans publier de révision. Douze tests.

84. **H04 prépare des propositions applicables.** `assistant_proposals.py` signe un reçu opaque
    lié au projet, à l'opérateur, à la conversation, à la révision et au condensat de simulation.
    La relecture refuse un reçu falsifié, un autre opérateur, un autre projet, une autre
    conversation, une révision dépassée et un reçu expiré, chacun avec son code. L'approbation
    s'appuie sur un identifiant de requête stable : la rejouer retrouve le résultat enregistré au
    lieu d'appliquer deux fois. Le refus est tracé avec son motif, sans opérations. Treize tests.

85. **H05 affiche les propositions dans le Gantt.** `AssistantPlanReview` montre l'intention, la
    révision, les lignes et dates affectées avec leur raison, l'accès direct à la tâche et les
    preuves quand il y en a. Une date déduite est annoncée comme à confirmer. L'acceptation est
    bloquée sans droit d'écriture, une proposition périmée propose d'en redemander une, et la
    confirmation garde la révision du service visible au lieu de celle du texte. Onze tests.

86. **H06 relie les sources du projet aux suggestions.** `assistant_evidence.py` ne cite que les
    sources autorisées : une source non autorisée est écartée et son identifiant listé. Une date
    présente dans l'extrait est explicite et confirmée ; une date absente reste déduite et à
    confirmer. Deux dates explicites différentes produisent une contradiction visible avec les deux
    sources, jamais une moyenne silencieuse. Une citation est encadrée et son balisage neutralisé.
    Dix tests.

87. **H07 propose des ajustements de charge.** `resource_scenarios.py` part d'une surcharge
    constatée par le moteur et rend deux options calculées : décaler la tâche qui pèse le plus, ou
    la réaffecter à une ressource disponible. Chaque option porte son impact — charge, capacité,
    dépassement, échéances modifiées — et son origine (`kiara`), pour ne pas confondre l'aide avec la
    charge observée du profil. Une ressource absente sur les jours de surcharge est exclue. La
    décision humaine est enregistrée avec son auteur et son motif. Neuf tests.

88. **H08 vérifie la portée des contenus et des outils.** `test_gantt_assistant_scope.py` rejoue
    des scénarios adverses : une injection laissée dans un nom de tâche reste dans `donnees` et
    n'apparaît ni dans les avertissements ni dans les refus ; un projet ne se lit pas depuis un
    autre ; une proposition d'un projet ne s'applique pas dans un autre ; un opérateur révoqué ne
    peut pas utiliser le reçu d'un autre ; une citation est délimitée ; une demande excessive est
    refusée par le budget ; les modules de lecture et de simulation n'exposent aucune fonction
    d'écriture ; le journal ne mélange pas deux propositions. Huit tests.

89. **H09 recette l'assistant.** `recette-ia.md` sépare neuf gestes vérifiés automatiquement de sept
    gestes à jouer sur un projet pilote — chemin critique, glissement expliqué, nouvelle contrainte,
    réaffectation, modification groupée, conflit, retour à la référence — et fixe les mesures
    attendues : toutes les dates citées viennent du service, aucune application sans aperçu, aucun
    doublon au rejeu. Limite dite, et non masquée : le registre d'outils du lanceur n'est pas
    raccordé, aucun assistant réel n'appelle encore ces modules, et aucun rejeu avec Qwen local ni
    avec la voie Hermes n'a été fait.

90. **I01 assemble la régression inter-lots.** `qualification.md` sépare la suite locale rapide
    (555 tests serveur en 9,3 s, 314 tests d'interface en 51 s) de la suite exhaustive (933 tests
    en 164 s) et fixe les cas limites : grand fichier, grand graphe, saturation, panne. Constat
    ouvert et documenté : le témoin A08 porte un lien `t-groupe → t-lot` qui forme un cycle avec la
    hiérarchie ; `temoin_calculable()` retire les liens et un test atteste le refus « cycle » du
    moteur. Échec de collecte préexistant hors Gantt (`test_kiara_auth.py`, module `kiara_shared`).

91. **I02 mesure la charge et les protections.** `performance.md` et
    `tests/gantt/mesure_performance.py` mesurent sept fois six opérations sur 50, 200 et 500
    tâches : calcul 14,3 ms p95 à 500 tâches, simulation 46,3 ms, rapport PDF 167 ms, import `.gan`
    28 ms. Les bornes sont publiées avec leur message — 2 000 tâches, 200 opérations, 8 Mio — et
    `tests/test_gantt_performance.py` tient six tests à plafonds larges, dont deux sur la
    saturation : refus chiffré, empreinte de la révision conservée.

92. **I03 rejoue la migration et le retour.** `migration-et-retour.md` et
    `tests/test_gantt_migration_retour.py` suivent l'ordre réel sur des copies : sauvegarde mesurée
    (1,3 ms), migration (61,8 ms, 32 768 → 188 416 octets), écritures post-bascule exportées, retour
    (1,1 ms). Après restauration, comptes, identités et empreintes sont comparés, les tables Gantt
    ont disparu et le rejeu des écritures reproduit l'état d'après bascule. Deux interruptions ont
    leur chemin de reprise. Cinq tests.

93. **I04 prépare les plannings du pilote.** `reprise-projets-pilotes.md` et
    `maintenance/inventaire_gantt.py` (lecture seule, cinq tests) inventorient les copies avant
    import : 84 fichiers, 244 881 octets, un seul profil (`3.3.3330`), 177 tâches, 65 liens, quatre
    constats volontaires. Deux profils représentatifs servent de répétition, et six écarts d'import
    sont nommés (I04-1 à I04-6). Les quatre premiers sont levés depuis : l'aperçu traduit liens,
    jalons typés, ressources, absences et affectations, et l'application les persiste ; l'écart
    I04-6 est donc fermé par un test de bout en bout qui importe `r1-ressources-entree.gan` et
    vérifie les lignes écrites. Aucune copie pilote n'est disponible : la validation métier
    reste à faire.

94. **I05 qualifie les plateformes.** `qualification-plateformes.md` : sources (1 275 fichiers
    Python, 143 JavaScript), portail (types, quatre écrans, build, budget) et client Tauri réussis ;
    le rapport agrégé porte `passed: false` à cause d'un échec préexistant (`sqlalchemy` absent de
    l'environnement `Strata-src/.venv`). Le client Tauri se lie désormais : `cargo test` exécute
    vingt tests, dont les huit de `gantt_files.rs`, ce qui lève la limite dite en E12 et G10. Linux
    reste non qualifié, avec la liste des preuves à obtenir.

95. **I06 documente les usages.** `guide-planning.md` suit les libellés réels des écrans : quatre
    modes d'import, calendrier, aperçu et application, historique, références, conflits, édition
    hors ligne, exports, assistant, puis un exercice complet sur projet fictif dont la dernière
    étape vérifie la réouverture dans GanttProject. `GUIDE-ASSISTANT-KIARA.md` gagne une section
    « Planifier un projet », et `compatibilite-gan.md` distingue désormais ce qui est **lu** de ce
    qui est **rejoué** par l'import.

96. **I07 contrôle les livrables.** `livraison.md` et la filière existante :
    `kiara-server-sources.zip` de 3 733 647 octets, manifeste de 1 065 fichiers sources dont 460 du
    portail, empreinte du zip réconciliée avec le manifeste, migration et cinq routeurs présents,
    notices embarquées. L'audit de dépendances vérifie 219 versions et s'arrête sur une alerte
    `opentelemetry-api` 1.45.1, nommée comme bloquante pour la promotion. Aucun installateur
    Windows ni paquet Linux produit.

97. **I08 décrit le déploiement pilote.** `suivi-deploiement.md` pose les préalables, l'activation
    en sept étapes, les observations et leurs seuils d'alerte, la comparaison à la recette, le
    retour arrière, la promotion par groupes et le tableau de suivi à signer. Aucun déploiement,
    aucune activation, aucune publication n'a été effectuée : les cases restent vides.

98. **I09 clôt la couverture et borne le discours.** `parite.md` renseigne chaque « état Kiara »,
    ajoute les résultats attestés et les écarts avec leur propriétaire ; `CONTEXTE-PROJET.md` et
    `ARCHITECTURE-ACTUELLE.md` décrivent le chantier livré, ses responsabilités et ce qui reste
    ouvert. La formule « parité complète » n'est employée nulle part.

99. **I04-4 lève le dernier écart d'import : le calendrier.** L'aperçu `.gan` compare la semaine
    type et les fériés lus au calendrier standard et ajoute une opération `calendrier` en tête du
    lot — jamais en mode dates seules. `apply_structure.enregistrer_calendrier` écrit la ligne
    `PlanningCalendar` dans la même transaction que la structure, avec la révision du lot, et
    n'écrit rien quand le calendrier ne change pas. La simulation acceptait déjà l'opération : le
    recalcul des dates part donc du calendrier du fichier. Deux tests d'application et un test
    d'aperçu ferment l'écart ; les suites Gantt passent à 933 tests serveur et 314 tests
    d'interface. Restent ouverts, sans développement possible ici, les baselines (D08, D12) et les
    preuves de terrain listées dans `parite.md`.

100. **Les réglages du diagramme survivent à la fermeture.** Le filtre de la vue était déjà
    mémorisé par projet et par opérateur ; les réglages du diagramme — repères, contraste,
    colonnes affichées, période — repartaient des défauts à chaque ouverture. `viewPreferences`
    gagne un rangement générique par section, qui écarte une clé inconnue, un type changé ou une
    valeur invraisemblable avant de rendre les défauts, et ne partage jamais ses listes.
    `ChartSettings` expose `reglagesValides`, `GanttWorkspace` relit et enregistre, et l'avis
    dit désormais « mémorisés pour ce projet ». Dix tests unitaires et deux tests d'écran
    couvrent la relecture, l'isolement par projet et le remontage ; la suite d'interface passe à
    306 tests en 37 fichiers. Ce qui reste : le choix des colonnes calculées et la référence
    affichée, et un rangement par poste, pas par compte, puisque le navigateur est seul à le
    garder.

101. **E12 et G10 branchent les dialogues natifs.** Le client Tauri savait écrire un `.gan` mais
    aucune commande n'appelait ce module : l'écran retombait toujours sur le téléchargement web.
    `gantt_commands.rs` ajoute les deux commandes que `lib/gantt/files.ts` appelait déjà par leur
    nom — `gantt_choisir_fichier`, qui ouvre le dialogue du système et décrit nom, taille et
    chemin, et `gantt_enregistrer_fichier`, qui écrit l'export en gardant la version précédente
    sous `.gan.avant`. Le greffon de dialogue est initialisé, `withGlobalTauri` rend
    `window.__TAURI__` visible, `build.rs` déclare les deux commandes à la liste de contrôle
    d'accès et `capabilities/gantt-files.json` les autorise pour l'origine locale
    `http://127.0.0.1:*`, seul cas où le client charge une page hors de son propre protocole.
    `cargo test --locked` passe 24 tests, dont les 4 du nouveau module, et la compilation résout
    la capacité : une permission inconnue ferait échouer le bâtiment. Ce qui n'est pas prouvé est
    le parcours réel — fenêtre ouverte, fichier choisi, fichier écrit — faute de fenêtre sur ce
    poste ; c'est écrit dans `qualification-plateformes.md` et `parite.md`.

102. **L'empaqueteur Windows est joué.** `Build-Installer.ps1` échouait avant toute compilation :
    il passait `--target x86_64-pc-windows-msvc` alors que le `rustup` du dépôt ne connaît aucun
    jeu de cibles, et la ligne de commande s'arrêtait sur « Target does not exist ». Le triple
    visé est celui de l'hôte : l'option tombe, le chemin de sortie du mode distribution aussi.
    Le script produit alors `Kiara Prototype_0.1.0_x64-setup.exe` en NSIS — 118 201 847 octets,
    empreinte `46dc7471…` — avec le relais en sidecar, les crochets d'installation et le français
    comme langue. Ce qui n'est pas fait : le profil est `debug`, l'installateur n'est pas signé,
    et le mode distribution réclame le composant de capture WASAPI (`Build-AgentCapture.ps1`),
    absent de ce poste. Un installateur n'est pas une installation : aucun poste n'a été équipé,
    et `suivi-deploiement.md` reste vide de ce côté.

103. **Le registre du lanceur expose le planning.** Les services H02 à H04 existaient, appelés
    seulement par leurs tests : aucun assistant réel ne pouvait lire ni proposer quoi que ce
    soit. Six routes `…/gantt/assistant/{read,search,simulate,propose,approve,refuse}` prennent
    le planning en base — jamais un instantané fourni par le modèle — et appliquent les droits du
    Gantt : lecture pour lire et chercher, simulation pour simuler et proposer, écriture pour
    approuver. Le condensat d'une proposition est recalculé par le moteur, l'approbation rejoue
    la transaction de C13, et un reçu déjà appliqué se relit au lieu de réécrire. Côté lanceur,
    quatre outils `fred_planning_*` passent par le pont signé du service Projets. Les deux routes
    de lecture sont déclarées dans la garde d'accès, donc un lecteur peut interroger un planning.
    Au passage, deux défauts trouvés par ces tests sont corrigés : appliquer un lot refusait tout
    projet portant un jalon sans ligne de plan, et un jalon de ce genre ne recevait jamais sa
    date. Onze tests serveur et deux tests du registre ; limite dite — aucun modèle réel n'a
    encore été branché sur ces outils.

104. **Une proposition s'ouvre dans l'écran du planning.** Le reçu signé voyage seul dans un
    lien `?proposition=…` ; `lib/gantt/assistantProposition.ts` le lit sans jamais transporter
    de dates, `POST …/gantt/assistant/revue` le relit et recalcule les lignes avec le moteur —
    date avant, date après, raison lue dans l'opération. La revue de H05, jusqu'ici rendue avec
    une proposition vide, affiche ces lignes ; **Accepter et appliquer** passe par
    `…/assistant/approve` et rafraîchit la révision, **Refuser** par `…/assistant/refuse`. Un
    reçu d'un autre compte, expiré ou périmé est refusé avec son motif, et un reçu déjà appliqué
    se rejoue sans réécrire. Six tests sur la lecture du reçu et deux sur l'écran ; le chat ne
    rend toujours pas de carte, faute de modèle branché, et `parite.md` le dit.

105. **Le témoin A08 est tranché.** Le constat durait depuis I01 : le témoin de contrat portait un
    lien `t-groupe → t-lot`, un groupe vers son propre enfant, que le moteur refuse comme un
    cycle. La décision manquait ; elle est maintenant motivée. Les 84 fichiers `.gan` du corpus,
    relus par notre lecteur, contiennent deux groupes et **aucun** lien d'un groupe vers son
    enfant : ce lien venait du témoin écrit à la main, pas de la référence. Le témoin garde un
    lien entre tâches sœurs et se calcule désormais tel quel ; le refus du moteur reste attesté
    par un cas construit dans le test. `recette_domaine.py` attend un lien et passe ses 26 tests,
    `test_gantt_integration.py` ses 10, et la documentation — `qualification.md`, cet article —
    dit la preuve plutôt que le doute.

106. **L'alerte de dépendance est levée par mise à jour.** `opentelemetry-api` 1.45.1 portait
    `GHSA-mf5v-w3w3-f6cg` / `CVE-2026-126360`, un déni de service à l'analyse de `traceparent`,
    corrigé en 1.45.2, et bloquait la promotion depuis I07. Le verrou Hermes portait déjà 1.45.2 :
    l'environnement, lui, était resté en 1.45.1. Il a été remis au niveau du verrou, et les
    exigences du serveur et de la voix passent à 1.45.2. L'audit OSV est rejoué :
    **`passed: true`**, 219 versions vérifiées sur sept environnements, aucune affectée, aucune
    erreur. C'est une correction, pas une acceptation écrite : `parite.md` ferme la ligne,
    `livraison.md` porte le relevé et `suivi-deploiement.md` coche le préalable.

107. **Les réglages d'écran ne perdent plus rien au rechargement.** Il restait deux trous après
    F09 : le choix des colonnes calculées et la référence affichée repartaient à zéro. Les deux
    sont désormais rangés comme le reste — par projet et par compte, dans le navigateur, sans
    passer par le serveur. Les colonnes gardent leur nom et leur expression ; une expression qui
    ne s'analyse plus est écartée au lieu d'apparaître en erreur permanente. Les références
    figées survivent aussi, avec celle qui s'affiche : douze au plus, dates et durées vérifiées
    une à une, et la plus récente reprend la main si celle qui était choisie a disparu. Le
    formulaire et la relecture acceptent les mêmes noms de colonne, pour qu'aucune saisie
    acceptée ne s'efface ensuite. Vérifié : 327 tests d'interface en 38 fichiers, dont deux
    nouveaux qui figent une référence et déclarent une colonne, remontent l'écran et retrouvent
    les deux choix ; `tsc -b` propre, `ux:check` sans blocage.

108. **Les baselines traversent l'export au lieu d'être refusées.** C'était le dernier refus du
    writer `.gan` : un fichier qui portait une baseline la perdait à l'écriture, et le rapport
    le disait. La décision manquait depuis D08/D12 — écrire une structure que le corpus ne
    montre pas. Elle est prise sur ce que le lecteur sait déjà : la section est réécrite avec
    les attributs déclarés (`id`, `name`, `date` ; `id`, `start`, `duration`, `complete` pour
    ses tâches), identifiants de tâches remappés comme les liens et les affectations. La
    limite devient un contrôle : le lecteur nomme désormais tout attribut hors de cet ensemble
    (`ATTRIBUT_HORS_SCHEMA`, champ `attributs_hors_schema`), et le writer refuse une baseline
    qu'il ne saurait pas rendre telle quelle, comme il refuse déjà un `depend` non résolu.
    L'import, lui, signale les baselines lues dans l'aperçu et dit qu'il ne les applique pas :
    c'est le I04-5 qui reste ouvert, avec sa décision propre. L'extension de contrat est
    enregistrée dans [contrats-valides.md](contrats-valides.md) §4, sans bump de version.
    Vérifié : 939 tests serveur du périmètre Gantt, dont six nouveaux — réécriture avec
    renumérotation, aller-retour complet d'une baseline, référence absente refusée, attribut
    hors schéma nommé puis refusé, avertissement d'aperçu, corpus d'export inchangé.

109. **Le planning local calcule avec le moteur du serveur.** C'était le trou de G13 : le
    relais tenait le document hors ligne, les opérations, l'écriture atomique et la reprise,
    mais ne savait calculer qu'une fin de tâche à partir de sa durée — les liens, les
    contraintes et les enveloppes de groupes manquaient. Le relais embarque désormais le
    moteur plutôt que d'en tenir une copie : `client-qwen/gantt_moteur.py` le trouve (archive
    PyInstaller, `KIARA_MOTEUR_GANTT`, ou arbre de développement), traduit le document local
    vers le contrat B02 et rend dates et diagnostics. `gantt_local` ordonnance donc à chaque
    application d'opérations, expose `simuler` pour montrer les dates sans écrire, et retombe
    sur les durées seules avec `ordonnance: false` et un diagnostic `MOTEUR_ABSENT` quand le
    moteur manque — l'écran ne peut pas confondre les deux. L'archive du relais embarque les
    modules (`kiara-relay.spec`). Vérifié : 19 tests du client, dont le chaînage d'un
    successeur sans date, un férié qui décale, le repli nommé, la simulation sans écriture, et
    l'égalité des dates et motifs avec la simulation du serveur sur le même document ; une
    sonde PyInstaller gelée, lancée hors de l'arbre du dépôt, rend `disponible: true`,
    `kiara-gantt/1` et les dates attendues. Restent les routes `/gantt/local/*` du relais et
    l'écran de session locale, notés dans `parite.md`.

110. **L'installateur de distribution est produit.** Le mode distribution de
    `Build-Installer.ps1` exigeait deux choses absentes du poste : une version et le composant
    de capture WASAPI. Les deux sont maintenant là. Le composant se compile avec un
    environnement Windows Python 3.13 dédié, créé par `uv` aux versions verrouillées de
    `agent/requirements-audio.txt` (PyInstaller 6.22.3, `av` 16.1.0, `numpy` 2.5.4,
    `PyAudioWPatch` 0.2.12.9) ; le script refuse un binaire dont l'inventaire WASAPI est vide,
    et celui retenu répond `installed: true`. Le relais, reconstruit auparavant, embarque le
    moteur de calcul : `xref-relais.html` liste les onze modules `app.services.gantt.*`.
    L'installateur sorti est `Kiara_0.1.0_x64-setup.exe`, profil **release**, 171 597 735
    octets, SHA-256 `16b62ed514268e4ea9506682edd0bedadf5908886ba4f038cf93949a391c43d5`,
    avec les trois binaires empreintés avant empaquetage. Il a été reconstruit après les routes
    locales du planning, pour que le relais livré les porte. Les preuves de livraison sont
    refaites sur le dernier commit : `kiara-server-sources.zip` 3 755 031 octets, son empreinte
    réconciliée avec `artifact.sha256` du manifeste, 1 070 fichiers sources. **Il reste la
    signature Authenticode** : sans certificat d'éditeur, le script refuse de signer. C'est le
    dernier écart de promotion, nommé dans `livraison.md` et `parite.md`.

111. **Le relais sert enfin la session hors ligne.** Le calcul était embarqué, mais rien ne
    l'appelait : `gantt_local` et `gantt_moteur` restaient des modules sans porte d'entrée. Les
    six routes `POST /client/gantt/local/{creer,ouvrir,fermer,appliquer,simuler,enregistrer}`
    et `GET /client/gantt/local/etat` sont branchées sur l'origine locale du relais, derrière
    la même authentification que les autres routes `/client/*` : aucune clé, aucun port, aucune
    surface nouvelle. Toute la logique est dans `gantt_routes.py`, hors du serveur HTTP, pour
    être éprouvée sans socket : nom de fichier refusé s'il porte un chemin, un `..` ou un
    caractère de contrôle ; dossier des plannings dérivé du profil connecté, donc un par
    compte ; deux cents opérations au plus ; échec nommé avec son code, `409` quand le fichier
    a changé dehors ou quand la session n'est pas ouverte. Le relais embarqué est reconstruit —
    `xref-relais.html` liste `gantt_local`, `gantt_moteur` et `gantt_routes` — et une sonde
    PyInstaller gelée, lancée hors du dépôt, joue les cinq appels et rend les codes attendus
    (200, 200, 200, 200, 400 sur un nom qui sort du dossier) avec les dates ordonnancées.
    Reste l'écran de session locale : son origine demande un choix — relais ou portail — que
    `parite.md` laisse ouvert plutôt que de le trancher dans le code.

112. **Les trois résolutions de l'éditeur sont capturées.** E13 n'avait aucune capture : elle
    demandait un serveur et un navigateur piloté. La page `agent/web/recette-e13.html` monte
    l'éditeur seul sur le planning fictif du dépôt, avec les deux routes de l'éditeur
    répondant dans `fetch` : rien ne sort, aucune donnée réelle n'est lue, et la page n'est pas
    une entrée de construction (`vite build` ne produit toujours que `index.html`). La colonne
    latérale de 258 px est représentée par un aplat neutre, pour que la largeur de travail soit
    la vraie. Mesures : aucune largeur ne déborde en 720p, 1080p ni 1440p ; sept lignes de
    table ; chronologie présente aux trois tailles. Trois constats sont écrits dans
    `recette-editeur.md` §4.3 — en 720p la barre d'actions repousse la chronologie sous la
    ligne de flottaison (P2), et deux détails de la rangée de zoom en 1440p restent à confirmer
    dans l'écran complet avant correction (P3). Le lecteur d'écran réel n'a pas été joué : le
    serveur Playwright MCP n'est pas configuré sur ce poste, et NVDA n'y est pas installé,
    ce qui est dit plutôt que supposé. L'arbre accessible a en revanche été relevé par le
    protocole DevTools : 487 nœuds, `treegrid` nommé « Tâches du planning » avec sa légende,
    ses quinze lignes, sept en-têtes et quarante-neuf cellules, aucun élément interactif sans
    nom accessible, aucune erreur de page. Ce relevé a corrigé la page de capture elle-même,
    qui n'importait pas la feuille du portail et laissait donc voir une légende prévue
    invisible, sans titre de page ; les trois captures sont refaites après correction.

113. **Les outils du planning sont joués par un modèle réel.** H05 demandait un échange
    complet, jamais fait : les quatre schémas `fred_planning_*` étaient déclarés, appelés
    par des routes testées, mais aucun modèle ne les avait utilisés. Le modèle local du
    poste a reçu ces schémas tels quels et ses appels sont passés par `FredTools.dispatch`
    — la porte MCP réelle — puis par les routes du serveur montées sur une base SQLite
    temporaire. Deux conversations : lecture des tâches et des jalons puis recherche puis
    simulation d'un allongement de cinq jours, et préparation d'une proposition laissée à
    la décision de la personne. Les six appels d'outils répondent 200, les dates citées
    viennent du moteur (Étude au 03/12, Rédaction au 11/12, Recette au 16/12), et la base
    est identique avant et après : révision 0, trois tâches, deux liens, aucun changement.
    La mesure a corrigé un vrai défaut : le modèle inventait d'abord
    `{"type": "allongement", ...}`, refusé par la route, parce que les schémas déclaraient
    un objet libre et que seul le contrat connaissait l'enveloppe `{type, valeurs}`. Les
    deux outils d'écriture nomment désormais les sept codes d'opération et leurs champs,
    et chaque propriété porte sa description — dont `intention`, obligatoire, que le
    modèle omettait. Après correction, aucune reprise ni appel refusé. Un test fige le
    schéma (`test_planning_write_tools_describe_the_operation_contract`), 22 tests du
    registre passent, et `recette-ia.md` porte la mesure et ses limites.

114. **L'écran du planning hors ligne est monté.** C'était le dernier reste technique de
    G13 : les routes locales existaient, rien ne les affichait, et l'origine de l'écran
    demandait un choix. Il est tranché en faveur du relais, puisque c'est lui qui tient la
    session et qui porte le moteur : la page est servie sur son origine locale, sous nonce,
    avec la même porte que les autres routes `/client/*`, et s'ouvre par le bouton
    « Planning hors ligne » de l'en-tête du projet. L'écran liste et ouvre les plannings du
    poste, en crée, affiche les tâches avec les dates du moteur, change une durée en
    montrant les dates proposées avant de l'appliquer, ajoute, relie et supprime une tâche,
    et enregistre en gardant ou non la version précédente. Deux routes et un champ
    s'ajoutent au passage : `GET /client/gantt/local/liste`, qui ne rend que des noms de
    fichiers du dossier du compte, et `liste` dans le récapitulatif, borné à cinq cents
    lignes. Recette navigateur sur la page et les routes réelles : onze champs nommés,
    trois tâches datées par le moteur, durée simulée puis appliquée, tâche créée, lien créé,
    tâche supprimée après confirmation, enregistrement confirmé, aucune erreur de console et
    aucun débordement en 1280 × 720, 1920 × 1080 et 2560 × 1440. Vérifié : 37 tests du
    client (19 session, 13 routes, 5 page), 10 tests d'écran en jsdom, `ux:check` sans
    avertissement, et l'auto-test du relais assemble désormais la page pour vérifier que
    ses trois ressources sont empaquetées.

## Prochaine étape utile

Le lot E est livré au niveau automatisable : E01 à E13, avec les limites dites dans
`recette-editeur.md`. Le lot F a commencé par **F01** : ressources, rôles, contacts,
taux, indisponibilités et archivage, puis **F02** : affectations multiples, taux d'effort
et coordination sur une tâche, puis **F03** : charge par ressource et par rôle, surcharge,
absence et vue tabulaire équivalente, puis **F04** : coût calculé, montant saisi prioritaire
et masquage sans la faculté des coûts, puis **F05** : propriétés personnalisées typées, ordre,
visibilité, archivage et conversion d'échange, puis **F06** : colonnes calculées, grammaire
bornée, dépendances et diagnostics, puis **F07** : comparer une version de référence au
planning courant, écart en jours et baseline incomplète signalée, puis **F08** : chemin
critique, marges et réseau PERT avec alternative textuelle, puis **F09** : calendrier, jours
fériés, incidence estimée, repères et réglages d'affichage, puis **F10** : historique,
contre-opérations vérifiées et reprise du brouillon. Le **lot F est livré**. Le lot G
commence par **G01**, livré : profils CSV, refus localisés, neutralisation des formules, puis
**G02**, livré : classeurs `.xlsx` typés, limites nommées et CSV renommé refusé, puis **G03**,
livré pour MSPDI : les formats binaires `.mpp` et `.mpx` sont refusés nommément, puis **G04**,
livré : iCalendar, récurrences hebdomadaires, exceptions et politique de doublon, puis **G05**,
livré : projection commune des rapports, colonnes filtrées par les droits et empreinte partagée par
les exporteurs, puis **G06**, livré : images PNG et JPEG, découpe en pages et impression par la
boîte du système, le rendu PERT restant refusé faute d'export mesuré en A07, puis **G07**,
livré : rapport HTML autonome de cinq sections, texte échappé et reproduction à l'octet près,
puis **G08**, livré : PDF à sections choisies, pagination, échelle et diagramme vectoriel,
texte extractible et fichier reproductible, puis **G09**, livré : file de travaux durable,
annulation, reprise, expiration, routeur d'exports et parcours d'automatisation, puis
**G10**, livré pour la partie vérifiable : décisions de fichier local, partage et disque
cloud dans le client Rust, écran des fichiers et de leurs conflits, recette manuelle
écrite ; le module Rust n'était alors pas lié au client, il l'est depuis le 25 novembre 2026,
puis **G11**, livré :
publication WebDAV avec version observée, refus nommés, matrice de parcours et écran des
fichiers distants, puis **G12**, livré : imports d'échange traduits en opérations du contrat,
route d'aperçu unique, matrice des formats et recette des échanges, puis **G13**, livré pour la
partie vérifiable : session locale, écriture atomique, copie de secours, reprise et détection
d'une modification externe. Le cœur de calcul est empaqueté dans le relais depuis le
25 novembre 2026 : le document hors ligne est ordonnancé hors réseau et le dit quand le
moteur manque, puis **G14**, livré : aperçu de transfert, conflits
et issues, invalidation quand le projet ou les droits changent, brouillon récupérable. Le
**lot G est livré** au niveau automatisable, avec ses limites écrites. Le **lot H est
livré** côté contrat et services : outils de lecture, de recherche, de simulation et de
proposition, preuves, scénarios de charge, écran de revue et recette. Le
registre d'outils du lanceur est raccordé depuis : quatre outils `fred_planning_*` appelés par
des routes qui prennent le planning en base et les droits du Gantt, et joués par le modèle
local du poste depuis le 25 novembre 2026. Limite dite : aucune conversation ne rend encore
de carte de proposition, l'écran de revue s'ouvre par un lien.
Le **lot I est livré** : régression inter-lots (939 tests serveur, 327 tests d'interface),
charge mesurée, migration et retour rejoués, inventaire et reprise des plannings préparés,
plateformes qualifiées là où c'était possible, guide écrit, livrables empreintés et contrôle
de déploiement posé. Ce qui reste se partage entre preuves à obtenir et une pièce technique :
aucun planning réel du pilote, aucun parcours Linux, aucun parcours authentifié sur le
portail, aucun parcours natif réel joué (G10), et un installateur de distribution produit mais
**non signé**. Les captures E13 sont faites aux trois résolutions, le registre d'outils de
l'assistant est joué avec un modèle réel, les routes locales `/client/gantt/local/*` du
relais sont servies et l'écran du planning hors ligne est monté et recetté au navigateur.
L’audit du 25 novembre a relevé des écarts entre les composants testés et leur parcours dans Kiara. Les corrections du 26 novembre couvrent les écritures du diagramme, les imports et rapports, le retour d’un fichier local et le raccord WebDAV côté serveur. Les limites fonctionnelles et les recettes de plateforme restent à suivre avant l’activation du pilote. [Guide du planning](guide-planning.md)

État des livrables au 25 novembre 2026, après les articles 112 à 114 : sources et manifeste
au commit `171b037` (`kiara-server-sources.zip` 3 757 897 o, SHA-256 `e3a62dfc…`,
`build-manifest.json` 132 110 o, SHA-256 `53397d0d…`, 1 071 fichiers), relais au commit
`8d9d201` (115 866 467 o, SHA-256 `522890eb…`, auto-test du binaire gelé qui assemble la
page du planning hors ligne), installateur NSIS au même commit (171 607 163 o, SHA-256
`80ee2726…`, **non signé**). Les commandes qui les reproduisent sont dans
[livraison.md](livraison.md) ; les relevés de tests à jour sont dans
[qualification.md](qualification.md) (939 serveur, 327 interface, 37 client, 10 écran,
67 lanceur).

## Instantanés de l’éditeur et des rapports

Le point d’entrée `GET /gantt/state` lit la révision ERP par
[`legacy.instantane_pour_operateur`](../../backend/app/services/gantt/legacy.py)
et masque les taux et coûts saisis hors du rôle propriétaire. Le portail remet
cet instantané et sa révision à `POST /gantt/reports`. Le travail conserve le
contenu de la demande afin qu’un export différé puisse rendre la révision choisie
après une modification du projet.

Les rapports tabulaires recalculent les dates avec l’ordonnanceur de l’éditeur.
La période, les colonnes et la légende relèvent du rapport. Les tableaux HTML et
PDF calculent les coûts retenus avec le moteur du planning quand le propriétaire
les demande. Le rôle courant est contrôlé à la lecture, au téléchargement et à
la reprise d’un travail contenant ces coûts. Le chemin critique est disponible
dans l’état de l’éditeur. Les formats d’échange appliquent leurs propres limites
de restitution.

[`projection.charger`](../../backend/app/services/gantt/projection.py) reste la
lecture de référence testée pour GAN-B05. Elle privilégie les dates des détails,
ajoute les exclusions historiques au calendrier et présente le jalon
contractuel comme une contrainte. L’éditeur utilise les dates de `TaskPlan`,
écarte les tâches archivées et retient la date prévisionnelle du jalon avant sa
date contractuelle. Une évolution du contrat ERP doit couvrir cette différence
avec les tests du parcours réellement appelé.

## Conventions

- Les références de code s'écrivent `chemin:ligne` depuis la racine du dépôt.
- Un écart porte une référence `A01-1`, `B01-3`, etc. et un traitement nommé.
- Aucun fichier de la distribution amont n'entre dans ce répertoire ni dans les fixtures :
  les captures et l'archive restent sous `toolchain/`, citées par empreinte.
