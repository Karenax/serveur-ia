# Matrice de parité GanttProject → Kiara

Carte **GAN-A03** · Rédigé le 24 novembre 2026.

**Statut : structure renseignée, couverture partielle.** Les prérequis d'une matrice
comparable sont l'inventaire des menus (GAN-A01) et le corpus natif (GAN-A04). Le premier est
fait ; le second reste embryonnaire. Les lignes ci-dessous sont donc des **emplacements
nommés** : elles fixent la famille, le propriétaire et la preuve attendue. Quatre statuts
seulement sont autorisés :

| Statut | Sens |
| --- | --- |
| `déclaré` | Le module existe dans la distribution, prouvé par `plugin.xml` ou l'arborescence. Ne dit rien du comportement. |
| `à observer` | Aucune preuve encore. |
| `mesuré` | Une règle de comportement est établie par mesure sur la distribution, fichier en entrée et en sortie à l'appui. Ne vaut pas validation par la carte destinataire. |
| `écart ouvert` | Une limite connue et documentée, avec un traitement nommé. |

Une ligne ne peut passer à `vérifié` que par la recette de sa carte. **Un écart ne compte
jamais comme une réussite**, et aucun niveau global de couverture n'est annoncé tant que
les cartes A04 à A07 ne sont pas acceptées. Un statut `mesuré` dit seulement comment la
référence se comporte, pas si Kiara sait le faire.

Depuis le 24 novembre 2026, l'inventaire de la référence existe ([reference.md](reference.md))
et trente-huit cas sont mesurés, en planification ([regles-calcul.md](regles-calcul.md)) et
en ressources ([regles-ressources.md](regles-ressources.md)). Les lignes qui portaient sur la
**présence** d'une commande citent l'inventaire ; celles qui portent sur un **comportement**
citent désormais un cas mesuré quand il existe.

Les **formats d'échange** ont leur propre mesure, avec onze témoins de fichiers réellement
produits et leurs empreintes ([formats-et-collaboration.md](formats-et-collaboration.md),
[exchange/](../../tests/fixtures/gantt/exchange/manifeste.md)). Cette mesure couvre l'écriture
et l'interface ; **la lecture reste sans témoin**, et deux lignes ci-dessous en portent la
trace.

La colonne « état Kiara » décrit ce qui existe aujourd'hui dans le dépôt, pas ce que le
plan prévoit. Elle est renseignée au 25 novembre 2026, après les lots B à I.

**La formule « parité complète » n'est employée nulle part dans ce dépôt.** Chaque ligne
porte soit un résultat attesté avec sa preuve, soit un écart avec son traitement et son
propriétaire. Une couverture globale n'est pas annoncée : elle demanderait la recette
des trois plateformes et la reprise de plannings réels, qui n'ont pas eu lieu
([qualification-plateformes.md](qualification-plateformes.md),
[reprise-projets-pilotes.md](reprise-projets-pilotes.md)).

## Vie d'un document

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Nouveau projet vide | menu Projet › Nouveau, `Ctrl-N` | menu et projet vide observés | D09 | projet Kiara, planning ouvert depuis la fiche | déclaré |
| Ouvrir un `.gan` | `plugins/base/ganttproject` déclare `importer` | trente-huit fichiers d'entrée ouverts et réécrits sans erreur ([scheduling](../../tests/fixtures/gantt/scheduling/manifeste.md), [resources](../../tests/fixtures/gantt/resources/manifeste.md)) | D02–D09 | lecteur `.gan` complet, import en quatre modes : structure, liens, ressources et calendrier persistés, export qui réécrit les baselines ; l'import les signale sans les appliquer (I04-5) | mesuré |
| Enregistrer sous / réouvrir | menu Projet › Enregistrer sous, `Ctrl-Maj-S` | boîte « Mes projets » observée | D12 | export `.gan` et écran `Fichier` ; pas de « Enregistrer sous » local | déclaré |
| Insertion et fusion de projets | `importer` | plugin.xml | D10 | import `Complet`, `Sous-planning`, rapprochement par clé ou par nom (D11) | à observer |
| Récupération après incident | — | aucune | F10 | journal immuable, contre-opérations, brouillons (F10) | à observer |

## Tâches, jalons, calendriers

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Tâche, groupe, jalon | `duration`, hiérarchie, `meeting` | groupes et jalons mesurés (`m20`, `m6`, `m9`) : un jalon vaut `meeting="true"` et `duration="0"` | D04 | moteur (C06) et éditeur ; un jalon importé arrive comme tâche de durée nulle (I04-2) | mesuré |
| Quatre types de lien | `<depend type difference hardness/>` | quatre types, décalages positif et négatif, sens du lien et effet des contraintes souples mesurés (`m19`, `m2`, `m8`, `m18`, `m5`, `m10`, `m7`) | C04, D06 | moteur et éditeur de liens ; import `.gan` non rejoué (I04-1) | mesuré |
| Contraintes de date | `thirdDate`, `thirdDate-constraint` | seul le code `1` déplace la tâche, et il l'emporte sur un lien fort (`m24` à `m34`) ; libellés d'interface non relevés | C05 | contraintes calculées et éditées ; codes sans effet refusés | mesuré |
| Semaine type et exceptions | `<default-week>`, `<calendars > date>` | samedi travaillé et jour férié mesurés (`m22`, `m16`, `m17`) ; férié lu uniquement sous `<calendars>`, mois en base un | C01, D05, F09 | calendrier du fichier rejoué à l'import (semaine type et fériés), éditeur d'écran | mesuré |
| 70 calendriers territoriaux | `app.localization` | inventaire | D01, D05 | aucun calendrier territorial prérempli | déclaré |
| Ordonnancement et propagation | module principal | égalité imposée plutôt que plancher, propagation en chaîne et par groupe, ordre du fichier sans effet (`m4`, `m13`, `m20`, `m23`) | C07 | moteur : propagation, groupes, cycles refusés, idempotence | mesuré |
| Chemin critique et marges | module principal | aucune | C08, F08 | chemin critique, marges, écran PERT et table équivalente | à observer |

## Ressources, coûts, colonnes

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Ressources, rôles, taux | `<resource>`, `<role>`, `<rate>` | aller-retour sans perte de `name`, `function`, `contacts`, `phone` et `rate` (`r1`) | D07, F01 | ressources, rôles et taux ; import non rejoué (I04-3) | mesuré |
| Absences et disponibilités | `<vacation>`, `<vacations>` | absence conservée et sans effet sur les dates des tâches (`r2`) | C09, F01 | absences calculées et éditées ; import non rejoué (I04-3) | mesuré |
| Charge et surcharge | module principal | affectations multiples conservées sans correction ; aucune charge calculée écrite (`r3`) | C09, F03 | charge et surcharge calculées, écran de charge par ressource | à observer |
| Coûts saisis et calculés | `cost-manual-value`, `cost-calculated` | coût saisi conservé, `cost-calculated="true"` perdu à l'enregistrement (`r4`, `r5`, `r1`) | C10, F04 | coûts calculés, coût saisi prioritaire, masquage sans le droit | mesuré |
| Colonnes personnalisées | `<taskproperties>`, `type="custom"` | échantillon amont | F05, D03 | champs personnalisés typés ; configuration non persistée | à observer |
| Colonnes calculées | `simple-select`, expressions | échantillon amont | F06 | grammaire restreinte, erreurs nommées ; écart A03-2 maintenu | écart ouvert A03-2 |
| Diagramme PERT | `org.ganttproject.chart.pert` | plugin.xml | F08 | écran PERT et table, sélection au bouton | déclaré |

## Versions de référence et historique

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Baselines | à observer | aucune | D08, F07 | références avec empreinte, comparaison d'écarts ; écriture `.gan` non branchée | à observer |
| Comparaison de deux révisions | aucune preuve | aucune | F07 | comparaison de deux références, écart signé, référence incomplète dite telle | à observer |
| Journal des changements | — | — | F10 | journal immuable, causalité, brouillons horodatés | non applicable à la référence |

## Formats externes, rapports, impression

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Microsoft Project | `impex.msproject2` : `importer` + `exporter` | MPX **écrit et conservé** : en-tête ANSI, séparateur `;`, champs et valeurs **en français**, IDs à partir de 1, ligne de synthèse ; import sans témoin (écart A07-4) | G03 | lecture et écriture MSPDI ; prédécesseurs non convertis en liens | mesuré en écriture, écart ouvert A07-1 |
| iCalendar | `impex.ical` : `importer` seul | aucun exporteur `.ics` dans la distribution ; import déclaré, non essayé | G04 | `exchange/ical.py`, lecture seule du calendrier | déclaré ; aucun exporteur déclaré |
| HTML | `impex.htmlpdf` : `exporter` | quatre pages plus deux images liées en relatif, `charset=UTF-8` déclaré, contenu ASCII ; thème `Samara` | G07 | `reports/html.py`, autonome, reproductible, options à l'écran | mesuré, écart ouvert A07-7 |
| PDF | `impex.htmlpdf` : `exporter` | PDF 1.4 de quatre pages, thème `Sortavala`, options A4, portrait, notes, police 12 | G08 | `reports/pdf.py`, pagination, diagramme à l'échelle, texte extractible | mesuré, écart ouvert A07-7 |
| Images et impression | `ExporterToImage` ; Projet › Imprimer (`Ctrl-P`) | PNG 1494 × 135 ; impression exportée en **archive ZIP d'une page PNG**, identique à l'image de l'export HTML | G06 | `reports/images.py`, PNG et JPEG paginés, légende | mesuré |
| CSV et tableur | `ExporterToCSV` + préférences « Export en texte CSV » | seize colonnes, UTF-8 sans BOM, durée en jours ouvrés, fin **inclusive**, IDs à partir de 0 ; deux exports identiques ; **réimport du même CSV en échec** | G01, G02 | `exchange/csv.py` et `exchange/spreadsheet.py`, neutralisation des formules | mesuré en écriture, écart ouvert A07-4 |
| Export automatisé | `app/ganttproject.bat` | aucun mode sans interface : six arguments positionnels seulement, aucune option d'export | G09 | `reports/jobs.py` et `maintenance/export_gantt.py`, exécution synchrone dans la requête | écart ouvert A07-6 |

## Partage et collaboration

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Dossier local, partage réseau | hors application | aucune notion dans l'application : un `.gan` sur partage réseau se comporte comme un fichier local, sans verrou | G10 | `gantt_files.rs` (8 tests) et `gantt_commands.rs` (4 tests) ; dialogue natif et écriture enregistrés, capacité `gantt-files` résolue à la compilation | mesuré en test ; parcours réel non exécuté |
| WebDAV | classes `document.webdav` ; préférences « Serveurs WebDAV » | page de réglages observée : URL, utilisateur, mot de passe, verrou de 1 minute, libération à la fermeture ; **aucun serveur configuré, aucun aller-retour essayé** | G11 | `exchange/remote_files.py`, faux serveur en test ; aucun serveur réel | déclaré ; réglages mesurés, écart A03-1 corrigé |
| GanttProject Cloud | client `gpcloud` déclaré dans `ganttproject.l4j.ini` | bandeau `Cloud : Déconnecté`, option `-Dgpcloud=prod`, aucune entrée de menu ; sans compte, parcours non qualifiable | G11 | hors périmètre | écart ouvert A07-6 |
| Publication FTP | préférences « Paramètres du serveur FTP » ; case « Publier les fichiers par FTP » à l'étape 2 des exports | deux pages de réglages observées, aucun serveur essayé | G11 | absent : FTP non couvert | déclaré |
| Insertion d'un projet dans un autre | menu Projet | menu relevé : Nouveau, Ouvrir, Enregistrer, Enregistrer sous, Paramètres, Importer, Exporter, Imprimer, Quitter — **aucune insertion** | G10 | absent : aucun import de projet dans un autre | écart ouvert A07-6 |
| Édition hors ligne | — | — | G13 | session locale ordonnancée par le moteur embarqué, sept routes locales, écran sur l'origine du relais (ouvrir, créer, durer, relier, supprimer, enregistrer) et transfert explicite (G14) | mesuré en recette navigateur, parcours dans l'application installée non joué |

## Assistant

| Fonction | Accès dans la référence | Preuve actuelle | Carte | État Kiara | Statut |
| --- | --- | --- | --- | --- | --- |
| Explication d'une date | sans équivalent | — | H02, H03 | lecture tracée, causes du moteur, sources appelées par l'appelant | à observer |
| Simulation de scénario | sans équivalent | — | H03 | simulation d'opérations, diff et condensat | à observer |
| Proposition applicable | sans équivalent | — | H04, H05 | propositions signées, rejeu refusé, preuves rattachées ; jouée le 25 novembre 2026 avec le modèle local, quatre conversations d'outils dont une proposition, sans écriture ([recette-ia.md](recette-ia.md)) | mesuré en conversation, acceptation dans l'écran non jouée |

## Écarts ouverts

| Référence | Écart | Traitement |
| --- | --- | --- |
| A03-1 | **Corrigé le 24 novembre 2026** : l'écart affirmait « aucun module livré » pour WebDAV. WebDAV est livré et configurable (URL, identifiants, verrou), et le Cloud déclaré. Ce qui manque est un serveur configuré, pas un module | Retenu comme parcours fichier et partage Kiara (GAN-G11) ; l'interopérabilité WebDAV reste non revendiquée faute d'aller-retour prouvé |
| A03-2 | Les colonnes calculées de la référence utilisent une grammaire propre | Grammaire Kiara restreinte et documentée (GAN-F06) ; expression inconnue signalée, jamais exécutée |
| A03-3 | Aucune ligne `vérifié` : la matrice est un cadre, pas un résultat | À remplir par A04–A08 puis D13, G12, H09 ; le juge est désormais [recette-reference.md](recette-reference.md) |
| A03-4 | `cost-calculated="true"` n'est pas conservé par la référence | Ne pas fonder le mode de coût sur ce drapeau (GAN-C10, F04) ; le stocker dans nos propres tables si le métier en a besoin |
| A03-5 | Les valeurs calculées de la référence (coût, charge, surcharge) ne sont écrites dans aucun fichier | Les relever à l'écran dans une observation datée, ou les recalculer dans Kiara et comparer |
| A03-6 | **Aucun importeur n'a de témoin** : le seul essai, CSV sur CSV, échoue avec `this.myReader` nul (voir A07-4). Six lignes de cette matrice décrivent donc un sens lecture non prouvé | Ne pas fonder d'aller-retour sur MPX, CSV, iCalendar ni texte ; tout échange automatisé passe par le `.gan` |

## Résultats attestés au 25 novembre 2026

Ce qui a été exécuté, et où le lire. Une ligne ne cite que des commandes réellement
passées.

| Résultat | Preuve |
| --- | --- |
| moteur : 939 tests serveur du périmètre Gantt | [qualification.md](qualification.md) |
| interface : 327 tests, 38 fichiers, `tsc -b` sans erreur | [qualification.md](qualification.md) |
| client du relais : 37 tests Python et 10 tests d'écran pour la session et l'écran hors ligne | [recette-hors-ligne.md](recette-hors-ligne.md) |
| écran hors ligne : recette navigateur, trois résolutions, aucun débordement | [recette-hors-ligne.md](recette-hors-ligne.md) |
| assistant : deux conversations jouées avec le modèle local, six appels d'outils, base inchangée | [recette-ia.md](recette-ia.md) |
| éditeur : arbre accessible relevé, aucun élément interactif sans nom | [recette-editeur.md](recette-editeur.md) §4 |
| lanceur : 67 tests, dont le schéma des opérations du planning figé | [outils-ia.md](outils-ia.md) |
| charge : calcul 500 tâches en 14 ms p95, PDF 167 ms | [performance.md](performance.md) |
| migration et retour : 5 tests, sauvegarde et restauration comparées | [migration-et-retour.md](migration-et-retour.md) |
| `.gan` : 84 fichiers inventoriés, un seul profil (`3.3.3330`) | [reprise-projets-pilotes.md](reprise-projets-pilotes.md) |
| portail : build, budget, types, quatre écrans de référence | [qualification-plateformes.md](qualification-plateformes.md) |
| client Tauri : 24 tests Rust, dont 8 pour `gantt_files` et 4 pour `gantt_commands` | [qualification-plateformes.md](qualification-plateformes.md) |
| livraison : sources et portail empreintés, 1 065 fichiers au manifeste | [livraison.md](livraison.md) |
| déploiement : non fait, aucun parcours pilote | [suivi-deploiement.md](suivi-deploiement.md) |

## Écarts maintenus et propriétaires

| Écart | Traitement | Propriétaire |
| --- | --- | --- |
| I04-1 liens non rejoués — **levé** | l'aperçu produit des opérations `lien` et l'application les persiste | fermé |
| I04-2 jalons importés comme tâches — **levé** | le type groupe ou jalon est posé à la création | fermé |
| I04-3 ressources et affectations non rejouées — **levé** | ressources, absences et affectations sont traduites et persistées | fermé |
| I04-4 calendrier non rejoué — **levé** | l'aperçu produit une opération `calendrier`, l'application écrit la semaine type et les fériés | fermé |
| I04-5 baselines non importées | l'aperçu nomme les baselines lues et dit qu'elles ne sont pas reprises ; l'export les réécrit, l'aller-retour les conserve ; les appliquer au moteur reste à décider | chantier Gantt |
| I04-6 import `.gan` appliqué en dates seulement — **levé** | l'application persiste la structure ; le garde refuse seulement ce que le lot ne crée pas | fermé |
| G09 exports synchrones | file de travaux à venir, documentée dans la réponse | chantier Gantt |
| G13 session locale — **écran livré** | le relais embarque le moteur du serveur (`gantt_moteur.py`), l'ordonnance hors ligne avec liens, contraintes et fériés et simule sans écrire ; `gantt_local` retombe sur les durées seules en le disant quand le moteur manque ; sept routes `/client/gantt/local/*` servent la session sur l'origine locale du relais, derrière la même porte d'authentification, avec des noms de fichier sans chemin et un dossier par compte ; l'origine est tranchée en faveur du relais, et l'écran `planning_local` s'y sert sous nonce, ouvert par le bouton « Planning hors ligne » du projet. Recette navigateur aux trois résolutions, sans débordement. Reste à jouer le parcours dans l'application installée | fermé pour la partie vérifiable ; parcours installé non joué |
| G10 dialogues natifs branchés, parcours réel non joué | commandes enregistrées, greffon de dialogue initialisé, capacité `gantt-files` résolue ; ouvrir une fenêtre et choisir un fichier reste à faire sur un poste | recette |
| E13 lecteur d'écran | captures faites aux trois résolutions le 25 novembre 2026, sans débordement horizontal, et arbre accessible relevé par le protocole DevTools : 487 nœuds, `treegrid` nommé avec sa légende et ses sept en-têtes, aucun élément interactif sans nom accessible, aucune erreur de page ; le lecteur d'écran lui-même n'a pas été joué, faute de NVDA sur le poste ([recette-editeur.md](recette-editeur.md) §4) | recette |
| réglages d'écran gardés dans le navigateur (F05–G10) | repères, colonnes et période du diagramme, colonnes calculées et références figées avec celle qui s'affiche : tout est mémorisé par projet et par compte, sans passer par le serveur ; une valeur qui ne décrit plus un réglage possible est écartée à la relecture | chantier Gantt |
| registre d'outils de l'assistant — **levé** | quatre outils `fred_planning_*` déclarés, appelés par des routes qui prennent le planning en base et les droits du Gantt | fermé ; reste à jouer avec un modèle réel |
| proposition de l'assistant sans carte dans le chat (H05) — **réduit** | le reçu s'ouvre par un lien dans l'écran du planning : revue ligne à ligne, acceptation, refus, rejeu dit. Le registre d'outils est désormais joué avec un modèle réel : lecture, recherche, simulation et proposition, sans écriture. Il reste que la carte n'est pas rendue dans la conversation : l'écran de revue s'ouvre par un lien | chantier assistant |
| baselines non réécrites à l'export (D08, D12) — **levé** | la section `baselines` est réécrite avec les identifiants remappés ; un attribut hors schéma ou une tâche absente refuse l'écriture plutôt que de perdre une ligne ; extension enregistrée dans `contrats-valides.md` | fermé |
| alerte `opentelemetry-api` 1.45.1 — **levée** | montée en 1.45.2 dans `hermes-fred` et dans les exigences serveur et voix ; audit à 219 versions, aucune affectée | fermé |
| installateur de distribution produit, signature manquante | NSIS `Kiara_0.1.0` en profil release, reconstruit au commit `8d9d201` avec le composant de capture WASAPI et le relais porteur de l'écran du planning hors ligne, 171 607 163 o, SHA-256 `80ee2726…` ; il reste à signer le paquet et les trois binaires avec le certificat de l'éditeur | exploitation |
| Linux non qualifié | preuves à obtenir sur un poste | recette |
| aucun planning pilote repris | copies à fournir par le référent | référent métier |

## Ce que la matrice ne doit pas laisser croire

- La présence d'un module (`déclaré`) ne prouve pas un comportement : les formats
  d'échange étaient « déclarés » jusqu'à la mesure A07, qui les a établis **en écriture
  seulement**. Lire un fichier produit par la référence reste non prouvé.
- `mesuré` décrit la référence, pas Kiara : ces lignes disent comment GanttProject se
  comporte, et plusieurs de nos constats sont des écarts à l'import (sens du lien, égalité
  imposée, coût calculé non conservé).
- Les colonnes « état Kiara » d'avant le lot C décrivaient des identités et un journal sans
  moteur. Depuis le lot C le moteur calcule les dates, et la colonne le dit ligne par ligne ;
  aucune de ces lignes ne vaut pour autant qualification d'une plateforme.
