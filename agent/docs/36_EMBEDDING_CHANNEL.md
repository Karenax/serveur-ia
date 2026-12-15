# EmbeddingGemma 2 — moteur unique

> Les chemins de journaux et de captures indiqués en texte simple identifient les traces de la recette d’origine. Ces fichiers ne sont pas fournis dans le dépôt.

## Kiara — retrait du moteur multimodal local

Le moteur multimodal LiteRT sur CPU est obsolète dans Kiara. L’index, les
commandes et le moteur locaux ont été retirés du parcours de recherche.
La recherche sémantique utilise EG2 sur la P2200. Les sections historiques
ci-dessous décrivent les essais antérieurs au retrait.

## File EG2 et attente prolongée — 4 novembre 2026

Cette section actualise la politique de reprise courte décrite plus bas.
Les appels EG2 de production, recherche et diagnostic réutilisent la file IA
par adresse de serveur. Une seule inférence d'Agent est envoyée à la fois sur
cette adresse, y compris avec plusieurs boucles asyncio ou threads. Les clients
externes et l'indexation interne du serveur ne sont pas contrôlés par cette file.
Une annulation ou expiration retire son ticket et libère toute réservation.

Réglages activés : 600 s pour le LLM et la mémoire, lots EG2 de deux textes.
Maximum 600 s par lot d'embeddings, file et reprises comprises. Les réponses
429 et 503 provoquent une reprise du même lot et du même modèle : jusqu'à 20
tentatives dans ce budget, délai croissant jusqu'à 30 s par défaut ; un
`Retry-After` numérique est borné à 0,25–60 s. Aucun basculement d'encodeur.
La recherche abandonne son ancien plafond de 20 s ; le témoin EG2 attend aussi
dans la file avec son délai configuré. Les API Brain/diagnostic acceptent 600 s.

Selon l'état communiqué par l'utilisateur, EG2 est sur CPU, deux threads,
float32, et accepte une requête à la fois tous clients confondus. Ce matériel
n'a pas été mesuré par Agent. Le test réel d'un lot de huit passages de mail
(11 288 caractères) échoue à 30,06 s ; les mêmes textes par deux réussissent
en 11,00 / 14,48 / 6,64 / 4,89 s. Augmenter le délai d'Agent ne modifie pas cette
coupure observée dans le relais : les lots de deux restent la configuration
opérationnelle. `mail-batch-diagnosis.json` conserve la preuve dans les logs Kiara.

Validation : 136 tests ciblés conformes, dont concurrence entre canaux, exclusion
mutuelle avec un appel synchrone, annulation, expiration et reprise 429/503.
Deux tests PCM sans rapport avec EG2 exclus après un FileNotFoundError lors de
la création d'un WAV temporaire ; cette erreur n'a pas été corrigée ici.
La suite globale n'est pas qualifiée par cette évolution. Sources, classements,
validations et index existant sont conservés ; sauvegarde avant les réglages.
La reprise réelle termine avec `running=false`, six mails indexés et zéro échec
restant. La preuve finale figure dans
`logs/kiara-config-20261104-100510/queue-final-qualification.json`.

## Préparations L09 et T16 : état actualisé — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#préparations-l09-et-t16--état-actualisé--15-octobre-2026)

## Régressions consignées — 15 octobre 2026

[Bilan détaillé de cette étape](24_UI_UX_REDESIGN.md#régressions-consignées--15-octobre-2026)

## Recettes privées : revues indépendantes terminées — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#recettes-privées--revues-indépendantes-terminées--15-octobre-2026)

## État courant : activation vérifiée, recette réelle encore ouverte — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#état-courant--activation-vérifiée-recette-réelle-encore-ouverte--15-octobre-2026)

## Sauvegarde réelle et journal audio R4 publié — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#sauvegarde-réelle-et-journal-audio-r4-publié--15-octobre-2026)

## Journal audio et sauvegarde : vérifications privées réussies — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#journal-audio-et-sauvegarde--vérifications-privées-réussies--15-octobre-2026)

## Recettes privées audio et interface ; régressions avant activation — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#recettes-privées-audio-et-interface--régressions-avant-activation--15-octobre-2026)

## Recherche par modalité intégrée dans les sources ; activation en attente — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#recherche-par-modalité-intégrée-dans-les-sources--activation-en-attente--15-octobre-2026)

## Dessins CAO : PNG et texte PDF traités sur CPU, qualité visuelle encore refusée — 15 octobre 2026

L’essai privé V1R2 a réellement utilisé LiteRT-LM 0.18.0 et EG2 complet sur CPU4/768 pour huit vecteurs de rendus PNG et de texte PDF issus de dessins CAO ; les huit originaux DXF/SVG sont conservés et leur extraction reste non prise en charge. La recette toutes modalités reste refusée : deux citations texte sur deux passent au rang1, mais les deux recherches visuelles renvoient un PDF en premier et échouent au critère image. Les deux contrôles négatifs sont vides, sans fuite de projet/version ; les 16 sources et 16 versions sont conservées au rejeu. Aucune lecture CAO native, activation canonique, P95 ou clôture L09/L12 n’est qualifiée.

Piste future non testée : un filtre Images/Textes choisi explicitement par l’utilisateur dans la Bibliothèque de sources, recherchant toutes les sources autorisées du projet selon cette modalité. Il ne change ni les annotations, ni les questions ou critères de l’essai conservé et ne valide pas rétroactivement les deux images ; la cause initiale V1R1 reste inconnue.

Résultat réel et limites (`../logs/foresight-runtime/CAD-V1R2-progress-ROOT-20261015-b53d0468cd4c4816a558029f07261d94.json`).


EG2 reste le moteur mémoire de production. La configuration `memory` et les
routes `/v1/settings/embedding-channel` concernent le même profil texte et
`storage/eg2/index.db` ; ces diagnostics ne créent pas d'index alternatif pour
ce profil.

## Profil multimodal local séparé — 11 octobre 2026

Le Studio complète le profil texte par l'encodeur EG2 complet dans un runtime
LiteRT isolé. Son profil SHA exact et `storage/multimodal/index.db` sont distincts
du profil/index texte ; ils ne les remplacent pas et ne permettent pas de
mélanger arbitrairement leurs vecteurs. Texte, PNG/JPEG et fenêtres audio WAV
16 kHz sont des projections dérivées, sans nouveau référentiel canonique.
Sources, Notes ERP et décisions restent l'autorité ; droits, version, empreinte
et localisateurs sont revérifiés au rappel. Le mode local de l'assistant peut
combiner SQL et cet index ; un repli SQL est annoncé, sans recherche complète
prétendue. Aucun OCR ou interprétation CAO n'est garanti par cet encodeur.
Profil, quotas, reprise et preuves : [moteur EG2](20_EG2_ENGINE.md) et
[livraison et limites](38_FORESIGHT_DELIVERY.md).

## Essais historiques du profil texte

Les essais antérieurs sont archivés hors du projet dans `C:/AgentBench`. La qualification sur six dossiers fictifs longs donnait 22/24 réponses satisfaisantes, dont 20 complètes, et six abstentions correctes pour six questions sans preuve. Deux limites observées : une question FAT/SAT ne retrouvait que le FAT ; une question de support retrouvait le mauvais contexte. Ces résultats ne garantissent pas la complétude sur tous les projets réels.

Le déploiement de production utilise un découpage adapté aux documents longs, le filtre de projet et la provenance canonique. Les chiffres d’indexation de laboratoire ne préjugent pas de la durée des 897 sources réelles. RAM/VRAM du serveur distant non mesurées. Voir [moteur EG2](20_EG2_ENGINE.md).

### Indexation visuelle des pages PDF — 16 octobre 2026

Chaque page PDF est ajoutée aux entrées image, avec numéro physique, SourceArtifact,
version et empreinte de l’original. Le texte natif reste une entrée distincte.
La conversion différée utilise PDFium dans un processus sans modèle ; profil de rendu
et cache PNG sont vérifiés avant encodage. Un cache incompatible est conservé et refusé ;
une tentative interrompue sans reçu est conservée et peut être reprise dans un autre fichier.

Les nouveaux imports distinguent ocr_required, partially_extracted et empty.
L’indexation visuelle ne produit aucun texte OCR et les métadonnées historiques ne sont
pas réécrites. Aucune reconstruction de l’index canonique n’a été lancée.

77 contrats backend existants et les5nouveaux cas PDF passent ; les4échecs PDF initiaux
restent conservés et ont conduit à la correction des chemins longs Windows. Les30tests
frontend, TypeScript, Vite et Ruff passent. Les nouveaux cas rendent réellement les PDF,
mais simulent l’encodeur ; les preuves antérieures de l’encodeur réel sont réutilisées.
Activation et comparaison exacte des lignes non volatiles Brain/ERP vérifiées.
L09 et L12 restent ouverts. Voir docs/45_FORESIGHT_PDF_PAGES.md.

### Images et audio avec le LLM réseau — 16 octobre 2026

La préparation multimodale locale et les recherches explicitement choisies Images/Audio
fonctionnent aussi en mode réseau. Le mode et le modèle de génération ne sont pas modifiés.
Dans Réglages > Mémoire > Recherche locale dans les images et l’audio, choisir le projet
et « Vérifier et compléter ce projet » ; dans Sources, choisir ensuite Images ou Audio.
La recherche générale/texte conserve EG2 réseau. Les démarrages réseau n’activent pas
automatiquement l’indexeur local ; la construction ou la reprise restent explicites.

10contrôles backend ciblés,26frontend, TypeScript, Vite et Ruff passent, avec moteurs
simulés dans ces contrôles. Backend8001 et assets activés, sauvegardes vérifiées et
données non volatiles Brain/ERP comparées exactes. Aucun modèle, GPU ni microphone
lancé dans ce raccordement. Les anciennes preuves réelles de l’encodeur restent acquises.
L09 et L12 restent ouverts ; voir domaine45.

### Relations complètes et compteurs mesurés — 16 octobre 2026

La vue des relations propose les pages précédentes/suivantes au lieu de bloquer
l’exploration après200sources. Toutes les citations enregistrées des sources de
chaque page sont conservées, avec les mêmes droits. Les sources indexées sont
comptées dans les index réellement compatibles et actuels ; un reçu de traitement
ne suffit plus. Index illisible signifie mesure indisponible.

Statistiques ajoute les fragments par piste, l’audio direct en attente et l’âge du
plus ancien fragment. Ces mesures ne sont ni une latence d’affichage ni une note
de qualité. Réponses jugées utiles et tokens restent indisponibles sans mesure.
Activation8001 et parcours HTTP du graphe complet vérifiés ; données non volatiles
Brain/ERP comparées exactes. Détail et preuves dans docs/46_FORESIGHT_INSIGHTS.md.
L09, L11 et L12 restent ouverts ; aucun microphone ou modèle n’a été lancé.
## Relais Kiara authentifié — 4 novembre 2026

Le canal EG2 accepte une clé Bearer. Lorsque les bases API LLM et embeddings
correspondent exactement (schéma, hôte, port, chemin ; suffixe `/v1` facultatif),
il réutilise la clé IA stockée avec DPAPI. Aucun secret n'entre dans le profil
vectoriel ni dans la représentation du canal. Une rotation de clé ne nécessite
donc pas de reconstruction. Aucun transfert de clé vers un autre serveur ni
suivi de redirection HTTP n'est autorisé par ce canal.

Paramètres Kiara : serveur `http://127.0.0.1:17841`, modèle LLM `fred-qwen`,
embeddings `google/embeddinggemma-2`, 768 dimensions, lots de huit au maximum.
Les diagnostics `/v1/settings/embedding-channel/test`, le test mémoire et le
témoin de connexion utilisent cette authentification. Le relais local doit
rester ouvert ; le calcul est effectué sur le serveur Kiara.

La migration doit attendre un calcul réel réussi : un HTTP 503 signifie que
l'encodeur est indisponible ou occupé. Le serveur et le nom de modèle font
partie du profil technique EG2, mais changer d'accès ne change pas forcément
l'espace vectoriel. Vérifier la compatibilité avant de décider une reconstruction.

Le 4 novembre, 263 passages identiques de 11 sources ont été calculés via Kiara
et comparés aux vecteurs existants : cosinus minimal 0,999354, médian 0,999828,
écart maximal par composante 0,004738. Les vecteurs sont très proches mais ne
sont pas numériquement identiques ; la cause précise de cet écart n'est pas
établie. Ce contrôle échantillonné justifie ici la réutilisation, sans promettre
une identité de classement pour toute requête.

Les 20 322 vecteurs de 1 070 sources ont été conservés à l'identique dans
`storage/eg2/kiara-compatible-20261104/index.db` : seule l'identité du profil
et ses références ont été adaptées après vérification de chaque empreinte
canonique. Les références des 1 070 projections ont été alignées. Les tables
projets, sources, artefacts, connaissances, propositions, décisions humaines et
provenances sont identiques avant/après. Base sauvegardée ; index original
`storage/eg2/index.db` conservé. Preuve :
`logs/kiara-config-20261104-100510/reuse-result.json`.

La reconstruction complète initialement commencée a été arrêtée ; son index
partiel `storage/eg2/kiara-20261104/index.db` n'est pas actif. Pour un futur
changement d'encodeur incompatible, reconstruire depuis le canon après sauvegarde.
Le relais renvoie HTTP 429 lorsque EG2 est déjà occupé. Le canal reprend alors
le même lot jusqu'à cinq tentatives, en respectant un `Retry-After` numérique
borné entre 0,25 et 5 secondes (2 secondes par défaut). Le modèle reste identique ;
si le relais demeure occupé, l'échec est explicite. Éviter les reconstructions
concurrentes.

Validation du raccordement : 82 tests Python ciblés réussis et Ruff conforme,
dont une recherche HTTP authentifiée sur index privé dont les octets restent
identiques. La recherche unifiée transmet aussi les réglages IA au canal.
La suite globale exploratoire a été interrompue après plusieurs échecs ; aucune
qualification globale n'est annoncée. Le test LLM réel depuis Agent répond OK ;
un vrai vecteur Kiara de 768 dimensions a été reçu. Les contrôles locaux de profil
reconnaissent l'index réutilisé. Le premier essai de recherche pendant la reprise
automatique des documents en attente utilisait le secours lexical ; le chemin
spécifique de transmission de clé a ensuite été corrigé et testé. Après la fin
d'un lot automatique, le contrôle HTTP réel de recherche sur Agent 8001 renvoie
`semantic_status=ok`, trois résultats demandés et 1 079 sources indexées ; neuf
sources avec texte restent à indexer. Ce résultat valide le raccordement et
l'utilisation de l'index conservé, sans promettre la pertinence de toute requête.
Preuve : `logs/kiara-config-20261104-100510/search-final.json`.

## Pièces jointes — reprise du 4 novembre 2026

Les preuves extraites des pièces jointes rejoignent les passages du mail
dans son seul projet. `attachment_status` est exclu du texte et de son
empreinte : un format non pris en charge ne rend pas le corps déjà indexé
périmé. Les passages inchangés sont réutilisés par Source et profil.
`embedding_cache` conserve chaque lot réussi par profil/empreinte du texte,
sans texte ni affectation de projet ; seules les lignes `passages`, toujours
vérifiées contre le canon, participent aux résultats. Le remplacement des
passages de la Source attend le calcul de tous ses nouveaux vecteurs.

La reprise utilise `batch_size=8`, après un test entièrement synthétique
de huit passages/9 072 caractères en 5,33 s sur le relais configuré. Cette
mesure ne garantit pas la durée d’un document réel. Le modèle, le serveur
et le profil restent les mêmes ; revenir à deux en cas de coupures du relais.
Voir [les états et limites d’extraction](04_INGESTION_PIPELINES.md).
