# Kiara — Plan de correction des limites des appels LLM

16 décembre 2026 · [Correctif 4.0.66 en service](../../audits/2026-11-15-fusion-kiara/BASCULE.md#correctif-kiara-4066) · Retour en 4.0.65 · Serveur, Bureau Windows et portail privé

## État des sources au 16 décembre

| Lot | Corrections vérifiées en isolation | Travaux ouverts |
|---|---|---|
| 0 | Fin explicite dans les flux de chat et la commande vocale. Motif sauvegardé par Hermes. Refus des résultats structurés tronqués. Le dernier appel local expose des mesures techniques à l’administration. | Cartographie des clients installés et mesure de la sélection pour chaque circuit. |
| 1 | Capacité locale issue du modèle chargé. Compression native mesurée à 501 495 tokens réels sur Qwen4, avec un seuil de 500 000 et restitution du repère ancien. Essais de génération réelle sur Qwen4, SmolLM2 sur CPU et retour à Qwen4. | Le compresseur Hermes conserve son estimateur. Le comptage multimodal supplémentaire est retiré du plan. |
| 2 | Priorité réelle du dialogue sur Qwen4. Suppression du quota horaire du suivi et attribution des créneaux à l’affaire admissible servie le moins récemment. Renouvellement sur progression et récupération après bail expiré. Suppression du délai global redondant de l’API externe et du plafond Kiara de 24 appels locaux. Détection des résultats d’outil répétés. | Recette de durée extrême sur chaque transport et aux limites des fournisseurs. |
| 3 | Inventaire par pages, lecture reprise par section, citations vérifiées, rappel de réponses et de souvenirs par pertinence. Qwen4 a couvert 11 sections dans le bilan, puis expliqué l’avenant et son exception dans Conversations via les services natifs. | Étendre l’accès aux passages écartés et achever la recette des réponses ambiguës et des révocations en cours de lecture. |
| 4 | Recettes Qwen4 des courriels, réunions, exigences, CDC, jalons, connaissances, contexte vocal, pièces personnelles, Correcteur, assistant Projets et Responses. Interruption et relance de Phonon. Affichage et synchronisation paginés pour Conversations. Réexport audio après restauration dans la même base. Conservation de 1 051 messages sur plus de 9 Mio après une écriture en 4.0.65. | Rejouer le même aller-retour sur le nouveau paquet et achever les scénarios aux limites des budgets physiques. |
| 5 | Reprise Hermes réelle dans WebView2 et le portail authentifié. Progression du suivi et préservation du bilan précédent. MSI unifié et paquet serveur 4.0.66 vérifiés. Retour isolé 4.0.66 → 4.0.65 → 4.0.66 sur les composants exacts, avec conservation du profil et de l’historique. Les 24 vues, 16 accès historiques, le menu Plus et le cadran ont passé la recette Windows et portail. | Construire le paquet NSIS du canal de distribution, puis vérifier le déploiement selon la procédure de promotion. |

L’inventaire de suivi conserve des pages de 48 entrées avec une limite de 64 pages par type. Une limite atteinte est signalée dans la couverture. Les sections sont dimensionnées autour de 12 000 caractères avec un recouvrement de 220 caractères. Le transport privé de suivi accepte 128 Kio par requête et l’extraction dispose de 1 024 tokens de sortie. Au-delà du budget estimé d’un courriel, le classifieur signale les omissions dans le contexte envoyé au modèle ou laisse l’appelant appliquer son repli habituel.

La recette utilise des comptes et des dossiers fictifs. L’appel comparatif a transmis une pièce de 100 076 caractères, soit 20 846 tokens d’entrée. L’appel de référence et le candidat retrouvent les deux dates. Le candidat a aussi fourni la citation demandée. Le bilan complet a ensuite lu une pièce de 107 953 caractères et deux autres sources. Il a confirmé 11 lectures sur 11, cité l’avenant du 21, relevé l’exception du 18 sous réserve de signature et laissé le planning intact. Conversations a retrouvé les mêmes éléments par le service Projets et le runtime Hermes natifs. Les premiers fragments de la comparaison ont été observés à 4,64 s et 0,22 s, sur un moteur dont le cache pouvait déjà être chaud au second essai.

Une demande interactive a interrompu une extraction de suivi sur le moteur Qwen4 réel. Le chat prioritaire a fini en 1,08 s. L’extraction relancée a fini ensuite. Deux affaires fictives ont alterné sur six créneaux, tous achevés sur Qwen4. La console locale a confirmé EmbeddingGemma 2 prêt sur la Quadro P2200. Un profil de recette isolé a ensuite exécuté Hermes natif via le Bureau 4.0.65 en mode diagnostic WebView2 et le portail HTTPS authentifié local. Arrêt, rechargement, reprise au clavier et conservation du brouillon ont été vérifiés sur les deux surfaces aux résolutions 720p, 1080p et 1440p. Le candidat de distribution et le point de retour restent à qualifier.

La génération locale directe est allée jusqu’à une fin normale après 75 000 tokens en 347,5 s. La réponse enregistrée du témoin Hermes retrouve le code du premier message avec 324 015 tokens effectivement reçus par Qwen4. Le candidat le retrouve aussi avec 324 683 tokens. Le premier essai avait vérifié le mauvais événement du flux. Le rappel ciblé est sélectionné dans le texte autorisé de la conversation et applique les règles d’oubli existantes. L’archive audio présente un échec au second export d’un projet restauré. L’échec a été reproduit avec le module de synthèse de référence en profil de test isolé.

Le compresseur du runtime Hermes épinglé a déclenché une compression réelle sur Qwen4 avec 283 076 tokens et l’ancien seuil de 262 144 tokens. Les 54 messages ont produit six messages et 40 049 tokens. Le tour suivant a restitué exactement le repère ancien à partir du contexte comprimé et du rappel de l’original autorisé. Un second essai à seuil abaissé a observé l’événement de compression dans la passerelle sur une session effectivement persistée. Le rappel tient aussi compte du cas où Hermes ne stocke pas le préfixe transmis au premier tour. Une compaction native vérifiée évite la retransmission de ce préfixe.

Le lanceur configure désormais un plafond de 500 000 tokens et un seuil de 98,5 % du budget d’entrée sur Qwen local lorsque la fenêtre chargée atteint 524 288 tokens. Le compresseur épinglé renvoie un seuil de 500 000 sans réserve fixe de sortie et avec une réserve de 16 384 tokens. Avec une réserve de 32 768 tokens, le seuil descend à 484 147. Les autres routes gardent leur réglage. Qwen4 a mesuré 501 495 tokens d’entrée sur un transcript fictif de 49 messages. Le compresseur Hermes isolé a résumé ce même transcript sur Qwen4 en 38,6 s et ramené l’historique à cinq messages. Après ajout du rappel autorisé, Qwen4 a restitué exactement la balise ancienne à partir de 50 251 tokens d’entrée et terminé normalement.

La recette isolée Qwen4 → SmolLM2 sur CPU → Qwen4 a obtenu trois réponses réelles. Les fenêtres sont passées de 524 288 à 8 192 puis à 524 288 tokens, et les seuils Hermes de 500 000 à 6 963 puis à 500 000.

Conversations affiche les 40 messages les plus récents et permet d’afficher les précédents par groupes de 40. Une conversation fictive de 65 messages, le focus clavier, l’ancrage, la reprise et le brouillon ont été vérifiés dans WebView2 et sur le portail HTTPS authentifié, en 720p, 1080p et 1440p. La synchronisation lit l’index par révision, récupère les messages par pages et envoie les conversations modifiées par fragments suivis d’une validation atomique. Le format étendu lève le plafond de 1 000 messages par conversation et porte la limite de validation d’un historique à 64 Mio, sous réserve du quota du compte. La 4.0.65 continue de lire et modifier une vue limitée aux messages récents. Les messages plus anciens sont conservés dans la base du serveur et dans un complément chiffré côté Windows. Sur le même profil isolé et avec les sources exactes de la 4.0.65, une écriture pendant le retour a été suivie d’une relecture des 1 051 messages et de plus de 9 Mio dans la version courante.

Recettes secondaires sur Qwen4 avec des données fictives. Le courriel de 7 900 caractères a été classé dans l’affaire attendue parmi 112. Les 43 propositions de jalons ont été acceptées avec leurs preuves, les exigences ont couvert un texte de 64 071 caractères et le CDC a conservé une preuve interpages. Les essais suivants ont également terminé avec un résultat exploitable : synthèse de réunion, rapprochement de connaissances, contexte vocal avec rappel ancien, lecture du dernier de quatre fichiers personnels, correction de 11 811 caractères et Responses.

L’assistant Projets a retrouvé la preuve tardive en HTTP et en flux, avec 23 citations. Phonon a interrompu le flux audio en 94 ms et synthétisé le suivant. Une révocation pendant une réponse Qwen4 a arrêté le flux en 63 ms et interdit l’accès après l’arrêt.

L’archive audio restaurée dans la même base se réexporte avec l’enregistrement de l’affaire cible. L’affaire d’origine conserve son propre enregistrement et se réexporte également. La source audio commune doit rester attestée par les enregistrements autorisés, et le périmètre d’un élément dérivé doit rester commun à toutes ses preuves.

La recette de retour de référence a vérifié la signature Ed25519, le SHA-256 et les trois composants de chaque installateur. Le même profil chiffré et le même historique ont été relus et complétés par les exécutables natifs 4.0.65, 4.0.64 et de nouveau 4.0.65 sur un relais et un tunnel WireGuard isolés. Le même aller-retour sur les sources serveur vérifiées a porté les révisions d’historique de 1 à 3.

Le MSI 4.0.66 du Bureau unifié (`installation-kiara/versions/4.0.66-recette/windows/Kiara_4.0.66_x64_fr-FR.msi`) et le paquet des sources serveur (`installation-kiara/versions/4.0.66-recette/serveur/kiara-server-sources.zip`), tous deux paquets de recette locaux ignorés par Git, disposent de manifestes Ed25519 vérifiés. Les trois binaires extraits du MSI correspondent aux empreintes attendues. Les sources exactes ont relu et modifié le même historique dans le cycle 4.0.66 → 4.0.65 → 4.0.66, avec des révisions de 1 à 3. Les binaires exacts du MSI et de l’installateur 4.0.65 ont aussi reproduit le même cycle dans WebView2, par WireGuard, sur un profil Windows chiffré isolé. Chaque passage a ajouté un message à l’historique conservé. La protection Windows a refusé l’ouverture de l’archive `nsis-tauri-utils-0.6.1.zip`. La construction de l’installateur NSIS du canal habituel reste bloquée.

Ces artefacts précèdent l’historique étendu. Après vérification des mises à jour de signatures, Microsoft Defender a de nouveau bloqué une copie fraîche de la dépendance NSIS officielle et a enregistré l’alerte `Trojan:Win32/Suschil!rfn`. La reconstruction et la qualification de l’installateur actuel restent ouvertes.

Le vérificateur de promotion a ouvert les 24 vues de Projet et les 16 anciennes adresses sur les binaires Windows extraits du MSI et le portail HTTPS issu du paquet serveur. Le menu Plus en côte à côte, le retour du focus au clavier et le cadran aux 14 sélecteurs ont passé la recette. Les contrôles de disposition ont été exécutés en 720p, 1080p et 1440p. L’audio et les historiques de recette sont fictifs.

Le correctif 4.0.66 est ensuite entré en service sur le serveur et le portail. L’index paginé et le portefeuille ont répondu avec le profil authentifié. Le portail de production a passé les contrôles des 24 vues, des 16 anciennes adresses, du menu Plus et du cadran aux trois résolutions. Le retour en 4.0.65 a été exercé pendant la bascule. [Journal et procédure de retour](../../audits/2026-11-15-fusion-kiara/BASCULE.md#correctif-kiara-4066)

## Résultat attendu

Une personne doit pouvoir poursuivre une longue conversation, demander une analyse de dossier et savoir ce que Kiara a réellement lu. Si une réponse s'interrompt, elle doit pouvoir la reprendre sans perdre son travail ni déclencher deux fois la même action.

La 4.0.65 laisse déjà Hermes générer localement jusqu'à la fin naturelle ou l'épuisement du contexte. Elle a retiré le délai total des tours Hermes. Conserver ces acquis. Les travaux ci-dessous concernent aussi les chemins qui contournent Hermes, les opérations en arrière-plan et le traitement des résultats.

**Premier cas à réussir.** Une commande annonce une livraison le 18. Au milieu d'une pièce de 100 000 caractères, un avenant la reporte au 21. Une réponse ultérieure du responsable précise une exception. Kiara doit retrouver l'avenant, citer le passage, discuter l'exception et signaler l'incertitude restante. Une interruption ou un changement de priorité ne doit ni effacer le bilan précédent ni modifier le planning.

## Ordre de réalisation

| Lot | Priorité | Dépend de | Condition de sortie |
|---|---|---|---|
| 0. Mesurer les appels et leur fin | P0 | Aucune | Distinguer une fin normale, un manque de place et une interruption sur chaque circuit |
| 1. Aligner le contexte | P0 | 0 | Le moteur, le catalogue, Hermes et le compteur utilisent la même capacité après un changement de modèle |
| 2. Libérer la génération et le temps de calcul | P0 | 0 et 1 | Un appel qui progresse dépasse les anciens seuils, reste annulable et cède la priorité au dialogue |
| 3. Lire le dossier et dialoguer | P0 | 1 et 2 | Le cas de l'avenant réussit dans le bilan puis dans Conversations |
| 4. Étendre la correction aux autres usages | P1 | 1 et 2 | Chaque fonction du tableau a une recette couvrant son ancien seuil |
| 5. Reprendre et publier | P1 | 3 et 4 | Reprise sans doublon, contrôles d'accès, intégrité de l'historique et retour vérifié |

Les lots 3 et 4 peuvent avancer en parallèle. Ajouter les tests du comportement actuel avant de modifier chaque chemin. Cocher un lot après vérification sur les artefacts correspondants. Les valeurs relevées ci-dessous servent à reproduire les défauts. Elles ne constituent pas les nouveaux réglages.

## Lot 0 — Identifier les coupures avant de modifier les limites

- [ ] Cartographier pour chaque appel le client, la route, la passerelle, le moteur et le consommateur final. Distinguer Hermes local, fournisseur distant via Hermes, API directe, Responses, vocal, Correcteur, pièces personnelles, Projets et traitements de fond. Vérifier la route réellement empruntée par chaque client livré.
- [ ] Mesurer les tokens avant et après sélection, la capacité annoncée, les omissions et leur motif, l'attente, le premier fragment, la dernière progression utile et la cause de fin. Utiliser les compteurs existants et des identifiants techniques éphémères. Exclure les contenus, raisonnements, noms de fichiers, clés et données personnelles des journaux.
- [ ] Propager la cause de fin du moteur jusqu'au stockage et à l'interface. Traiter séparément `stop`, `length`, appel d'outil, annulation, perte d'accès, blocage, erreur fournisseur et flux incomplet. Une balise `[DONE]` seule ne prouve pas que le texte est complet. Respecter les conventions propres à chaque fournisseur.
- [ ] Corriger les chemins qui renvoient systématiquement `stop` ou acceptent toute fin comme un succès. Pour les données structurées, vérifier aussi le schéma et les références aux preuves. Interdire toute validation métier sur un résultat partiel.

**Recette.** Rejouer chaque cause avec et sans flux, y compris un texte non vide suivi de `length`, un flux coupé après le dernier fragment et un JSON incomplet. Contrôler le statut enregistré, le message affiché et l'absence de modification métier.

Points d'entrée — [adaptateur de chat](../../lanceur/gateway_chat_adapters.py), [tours Hermes](../../lanceur/hermes_conversations.py), [flux Agent](../../agent/app/services/ai_stream.py), [client IA](../../agent/app/services/ai_client.py).

| Usages | Chemin dans le candidat |
|---|---|
| Conversations Windows | WebView2, relais `client.py`, passerelle `/v1/chat/completions`, Hermes puis fournisseur autorisé. Le modèle local passe par l’adaptateur privé Hermes et Strata. |
| Conversations portail | Session HTTPS du Bureau, passerelle web, même service de tours et historique que le Bureau. |
| API Chat Completions | Passerelle `/v1/chat/completions`, requête standard sans identité de tour, puis Strata ou sous-processus du fournisseur explicitement sélectionné. |
| API Responses | Passerelle `/v1/responses`, ordonnanceur local puis Strata, avec événements Responses transmis à l’appelant. |
| Voix, Correcteur, pièces personnelles | Routes directes de chat avec champ vocal, demande de transformation ou références du compte. Préparation spécifique puis Strata. |
| Assistant Projets, réunions, CDC, jalons, connaissances et classement | Services Agent, routage IA de l’affaire ou de l’installation et réponse au consommateur métier. Le résultat structuré est validé avant publication. |
| Suivi des affaires | Travailleur de suivi, `/v1/project-progress/completions` privé, ordonnanceur local puis Strata. Les reçus sont rattachés à la révision relue. |

## Lot 1 — Utiliser la capacité du modèle actif

La production auditée annonçait 524 288 tokens et `n_predict = -1`. Les cinq configurations Hermes déclaraient 262 144 tokens. Ce réglage influe sur la compression de l'historique. Le seuil exact dépend de la réserve de sortie, du profil et de la version d'Hermes.

- [ ] Résoudre la capacité du modèle effectivement chargé depuis le moteur. Comparer les informations de santé, les propriétés du moteur et le catalogue. En cas de divergence, vérifier le modèle et le créneau actifs avant de corriger les profils. Distinguer le contexte natif utilisé pour configurer le moteur de la fenêtre disponible en exécution.
- [ ] Remplacer la valeur fixe de la [configuration Hermes](../../lanceur/hermes_accounts.py) dans la configuration centrale, les profils existants et futurs et les sessions déjà ouvertes. Invalider les valeurs en cache lors du chargement, de la bascule ou du retour. Préserver les réglages distants propres à chaque fournisseur. Si la capacité reste inconnue, l'indiquer et reconsulter le moteur avant une grosse demande.
- [ ] Compter avec le gabarit et le tokenizer du modèle, en incluant instructions, historique, outils, images, documents et question. Calculer la place disponible pour raisonner et répondre. Adapter la quantité de contexte à la demande. Éviter de remplir systématiquement toute la fenêtre ou de remplacer 262 144 par une nouvelle constante.
- [ ] Mesurer le déclenchement réel de la compression automatique. La différer quand l'échange tient encore avec sa réponse attendue. Conserver la question actuelle, les corrections de l'utilisateur, les décisions et les références aux originaux. Rendre les passages condensés récupérables sous contrôle des droits.

**Recette.** Comparer le comptage et les valeurs effectives dans le [catalogue](../../lanceur/hermes_models.py), le [lanceur](../../lanceur/core.py) et le processus Hermes. Tester un historique franchissant 262 144 tokens sur le grand modèle, puis un modèle plus petit, un redémarrage, un changement à chaud et un moteur indisponible. Vérifier la récupération d'un fait ancien après compression et l'oubli effectif d'un souvenir supprimé.

## Lot 2 — Séparer progression, attente et inactivité

| Circuit | Situation relevée | Correction |
|---|---|---|
| [Hermes local](../../lanceur/hermes_inference.py) | Sortie libre, 12 tours agent et 24 appels modèle | Préserver la sortie libre. Détecter les répétitions d'outil sans nouvelle information. Autoriser les étapes distinctes utiles, avec une reprise explicite si une protection intervient |
| [Ordonnanceur](../../lanceur/scheduler.py) et [passerelle](../../lanceur/remote.py) | Hors Hermes, 900 s en file et 900 s de durée active | Étendre la surveillance par progression aux appels locaux. Séparer attente annulable, indisponibilité, préremplissage, génération et calcul d'outil |
| [Responses](../../lanceur/gateway_responses.py) et [API externe directe](../../lanceur/external_api.py) | Échéance absolue de 900 s, y compris dans le sous-processus externe | Retirer les échéances internes redondantes. Respecter les limites explicites du consommateur, les contrats fournisseur et les autorisations de coût. Ne jamais basculer du local vers le cloud pour contourner une limite |
| [Suivi](../../agent/backend/app/services/project_autonomy.py) et analyses partagées | 900 s par heure, réservation sur le reliquat, extraction de 15 s côté passerelle et 18 s côté service | Remplacer le quota horaire bloquant par un partage équitable entre affaires. Suspendre aux points de reprise quand une personne écrit. Renouveler les réservations sur progression, libérer celles des processus disparus |
| [Agent](../../agent/app/services/inference_scheduler.py), [relais](../../client-qwen/client.py), [passerelle métier](../../lanceur/agent_gateway.py) | Attente de 900 s, réglages réseau de 600 ou 900 s selon la route | Examiner séparément attente, connexion et lecture. Conserver les délais de panne et les files bornées. Préférer un flux progressif pour les traitements longs |

- [ ] Unifier l'expression de la sortie libre. Le moteur local Strata accepte `-1`. Traduire cette intention selon l'API cible. Respecter un plafond positif demandé explicitement par un client API. Distinguer un défaut injecté par une bibliothèque d'une consigne utilisateur.
- [ ] Conserver le bouton Arrêter, la révocation immédiate et la détection des blocages. Le contrôle GPU existant à 120 s sans progression doit reconnaître un préremplissage actif. Un simple battement réseau ne doit pas masquer un moteur figé. Vérifier les appels sans flux où aucun token ne remonte avant la fin.

**Recette.** Avec horloge simulée, dépasser 900 s en file puis en calcul, franchir 4 096 et 16 384 tokens et interrompre manuellement à chaque phase. Simuler un moteur figé qui continue d'émettre des battements, une boucle d'outils et un calcul long qui progresse. Déclencher un chat pendant plusieurs bilans puis vérifier leur reprise équitable. Confirmer sur le moteur local avec des données fictives.

## Lot 3 — Donner au modèle les éléments nécessaires au suivi

Conserver le mode **Observation et propositions**, les choix explicites de chaque projet et la validation humaine des changements de planning. Coordonner avec le [plan de proactivité](PLAN-KIARA-PROACTIVE-PAR-PROJET.md). Les règles de fréquence des notifications restent indépendantes de la quantité d'informations analysées.

### Lire les sources

- [ ] Remplacer dans la [sélection des preuves](../../agent/backend/app/services/project_autonomy_inputs.py) les 96 candidats, 24 pièces et 24 jalons par un inventaire paginé des sources autorisées. Conserver un état de couverture par révision pour reprendre les lectures et retraiter les éléments modifiés.
- [ ] Remplacer la sélection des 1 200 premiers et derniers caractères par une lecture couvrant aussi le milieu. Si le dossier tient, transmettre les pièces utiles entières. Sinon parcourir les sections avec leurs repères de page, rapprocher les contradictions entre lots et permettre au modèle de rouvrir l'original. Signaler les pièces absentes, illisibles ou restant à parcourir.
- [ ] Revoir les trois citations de 220 caractères par pièce, les cinq éléments par section, la génération de 640 tokens et le tampon de 64 Kio. Séparer la longueur de la citation affichée de celle du passage lu. Conserver la vérification des citations, des unités, des dates et du rattachement à l'affaire.

### Construire le bilan et poursuivre la discussion

- [ ] Dans le [bilan](../../agent/backend/app/services/project_brief.py), remplacer les six échéances, dix observations et douze extraits par une sélection justifiée par la question, les changements et les risques. Retirer conjointement le rognage à 18 500 octets et le rejet à 24 Kio côté service et passerelle. Prévoir un transport borné par lots pour les gros volumes.
- [ ] Garder le raisonnement élevé pour l'analyse. Lever les obligations de deux ou trois phrases et d'une seule question, ainsi que le rejet automatique des titres et listes. Laisser Kiara expliquer une conclusion, demander une précision utile ou s'abstenir. Garder les contrôles sur les faits et les actions. Une réponse libre ne vaut jamais confirmation.
- [ ] Pour la [recherche](../../lanceur/agent_gateway.py), exploiter toute la demande, y compris au-delà du caractère 500. Compléter les six premiers résultats selon leur pertinence. Dans le [contexte de suivi](../../agent/backend/app/routers/project_autonomy.py), rendre accessibles les extraits au-delà des huit premiers et les réponses au-delà des six dernières, avec le texte complet au-delà des 400 premiers caractères.
- [ ] Dans [Conversations](../../lanceur/workspace.py), remplacer les coupes à 4 000 caractères de préférences et 12 000 de mémoires par un rappel pertinent et extensible. Respecter les oublis, le périmètre du projet et les autorisations à chaque relecture. Pour le [classement des réponses](../../agent/backend/app/services/project_autonomy_dialog.py), garder les réserves et rattacher chaque décision au passage exact. Si l'association reste ambiguë, poursuivre le dialogue.

**Recette.** Rejouer le cas de l'avenant avec une pièce classée après la 96e, un jalon après le 24e et une réserve après le caractère 400 d'une ancienne réponse. Vérifier la citation et la mise à jour après correction. Révoquer ensuite la pièce et vérifier que le bilan dérivé et le rappel cessent de la divulguer. Aucun doublon de question ou de notification après reprise.

## Lot 4 — Traiter les autres circuits

Pour chaque ligne, bâtir un cas qui dépasse le seuil relevé. Comparer les sources effectivement lues, la sortie, le statut de fin et le résultat sauvegardé. Les chiffres de sortie sont les budgets initiaux en tokens. Certains appels doublent le budget sur réponse vide. Remplacer cette relance aveugle par un traitement du motif de fin.

| Fonction et sources | Limites relevées | Travail et preuve attendue |
|---|---|---|
| [Assistant Projets](../../agent/app/routers/core.py), [historique](../../agent/app/schemas.py), [flux](../../agent/web/src/lib/assistantStream.ts) | 1 000 en mode classique, 4 096 et réflexion faible en flux. Question de 2 000 caractères, 12 messages, 4 000 caractères par message côté client et 12 000 au total. Huit résultats par catégorie, réponse de 100 000 caractères | Vérifier les consommateurs encore actifs, dont le [client Linux](../../client-qwen/project-conversation.js). Aligner les routes maintenues ou retirer les chemins inutilisés après vérification. Tester une référence au 13e message précédent. Le chat Windows principal passe déjà par Hermes |
| [Réunions](../../agent/app/services/meeting_audio.py), [assistant](../../agent/app/services/scoped_assistant.py), [notes](../../agent/app/services/session_enhancements.py) | 1 200, 1 800 et 3 500. Lots de 10 000 caractères, regroupement à 14 000, contexte de 20 000 et 3 000 par extrait | Adapter les lots et la synthèse au contenu. Retrouver une décision à cheval sur deux segments et sa correction tardive, avec intervenant et horodatage |
| [Courriels](../../agent/app/services/ai_client.py) | 4 000, corps coupé à 6 000 caractères, 100 projets candidats, six éléments extraits | Couvrir le fil utile et la fin du message, élargir la recherche aux affaires autorisées. Tester une négation dans la signature tardive et une affaire hors des 100 premières |
| [Exigences](../../agent/backend/app/routers/ai.py) et [cahier des charges](../../agent/backend/app/services/cdc_generation.py) | 4 000, texte de 60 000 caractères. CDC de deux pages par défaut, de une à dix par lot, plafond configurable de 32 000 | Dimensionner selon la densité réelle et respecter les choix explicites. Valider chaque exigence, réunir les passages interpages et dédupliquer après reprise |
| [Jalons](../../agent/backend/app/services/milestones.py) et [connaissances](../../agent/backend/app/services/project_knowledge_analysis.py) | 2 048 à 6 000 puis jusqu'à 9 000 en reprise, délais de 120 ou 240 s. Connaissances à 2 500, lots de 6 500 caractères et délai de 110 s | Conserver la couverture des lots et la validation des dates. Tester une longue série de jalons et deux preuves contradictoires. Signaler un repli heuristique |
| [Voix](../../lanceur/voice_context.py) et [recherche vocale](../../lanceur/voice_web_plan.py) | Réserve de sortie jusqu'à 100 000, repli à 262 144 si capacité inconnue. Recherche sur trois messages raccourcis et 40 s | Ajuster la réserve, conserver les références visuelles et l'historique utile. Vérifier une relance orale sur un échange ancien et l'interruption immédiate de la lecture |
| [Pièces jointes](../../shared/kiara_shared/attachments.py), [fichiers personnels](../../lanceur/personal_file_chat.py), [outils Hermes](../../lanceur/hermes_tools.py) | Quatre fichiers, 2 Mio par pièce, 50 000 caractères par fichier classique ou cumulés pour les fichiers personnels, lecture d'outil à 24 000 | Distinguer quota de transfert et lecture. Paginer les contenus autorisés, signaler toute omission, garder les fichiers personnels en local et limités au tour demandé. Vérifier la dernière page du dernier fichier |
| [Saisie](../../client-qwen/chat.html), [Correcteur](../../lanceur/text_transform.py) et [historique](../../shared/kiara_shared/history_store.py) | 100 000 caractères à la saisie et au Correcteur, 1 000 messages par discussion, 9 Mio d'historique global | Prévoir envoi progressif, pagination et stockage par conversation. Tester une reprise après redémarrage, un historique ancien et une saturation du quota sans perte de la réponse |

## Lot 5 — Reprise, protections et publication

### Rendre les interruptions compréhensibles

- [ ] Montrer ce qui est terminé, ce qui reste à lire et la cause d'une interruption. Proposer la poursuite depuis le dernier passage vérifié. Respecter un arrêt volontaire. Sur dépassement de contexte, conserver les éléments utiles et recalculer la place avant reprise.
- [ ] Réutiliser les identifiants de demande et de révision. Ne jamais rejouer une action métier déjà exécutée. Revalider les accès et les versions avant reprise. Si une source a changé, invalider seulement les éléments qui en dépendent. Conserver le dernier bilan complet autorisé.
- [ ] Distinguer les limites de transport et de stockage de celles du modèle. Examiner les 1 000 messages publics, 2 000 messages internes, corps de 10 Mio, événements de 2 Mio, sortie de 4 Mio, réponses tamponnées de 8 ou 16 Mio et trace de réflexion de 200 000 caractères. Fragmenter ou paginer si nécessaire. Ne pas étendre la conservation de la réflexion interne pour augmenter la génération.
- [ ] Maintenir la séparation des comptes, la concurrence maîtrisée, les quotas physiques, la validation des outils et les délais de connexion. Tester les refus d'accès, la déconnexion, le redémarrage, la pression mémoire et la révocation en cours de lecture.

### Valider puis déployer

1. **Tests isolés.** Couvrir le plan avec les suites du lanceur, du service Projets et des clients concernés. Vérifier la compatibilité des versions Hermes de recette et de production, notamment les modules d'approbation et Copilot. Identifier séparément les tests impossibles à exécuter. Ne pas solliciter un fournisseur payant pour la recette.
2. **Recette réelle.** Comparer une exécution de référence et le candidat sur les mêmes données fictives. Relever couverture des sources, exactitude des citations, délai avant le premier fragment, temps d'attente, mémoire, interruptions et doublons. Compléter les simulations par un essai long réel sur Qwen4. Vérifier que le GPU reste disponible pour les échanges prioritaires et qu'EG2 reste sur la Quadro P2200.
3. **Interfaces.** Vérifier les parcours modifiés sur Windows et le portail authentifié en 720p, 1080p et 1440p, au clavier et après reconnexion. Contrôler les erreurs, le focus, les états d'attente et la reprise.
4. **Publication ultérieure.** Suivre la [procédure de promotion](../../audits/2026-11-15-fusion-kiara/BASCULE.md#promotion-du-bureau-pilote-en-production) sur les artefacts exacts. Contrôler les 24 vues, les 16 accès historiques, Plus et le cadran avant et après bascule. Conserver un point de retour vérifié, avec lecture compatible des historiques et profils. Ne pas modifier le Bureau Pilote installé sans demande explicite.
5. **Décision de retour.** Suspendre la promotion ou revenir à la version précédente en cas de fuite entre affaires, perte d'historique, action dupliquée, annulation inopérante, résultat tronqué présenté comme complet ou blocage durable du chat. Résumer les contrôles dans le journal de bascule et retirer les sorties de recette jetables.

**Clôture.** Pour chaque seuil encore présent, documenter son unité, son périmètre, sa justification, l'effet visible et le test qui le couvre. Mettre à jour le [guide du suivi](../../agent/docs/61_PROJECT_AUTONOMY.md), le [plan Hermes](PLAN-INTEGRATION-HERMES-FRED.md) et l'[architecture](../../ARCHITECTURE-ACTUELLE.md) d'après les résultats observés.
