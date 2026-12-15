# Voix temps réel : fonctionnement, limites et adaptation à Agent

> Les chemins de journaux et de captures indiqués en texte simple identifient les traces de la recette d’origine. Ces fichiers ne sont pas fournis dans le dépôt.

## Priorité IA réelle et attente automatique corrigée — 16 octobre 2026

Le premier contrôle court conserve son échec : les deux automatiques expirent
après2s, avant la réponse normale du leader. L’ordre leader/question seul ne
prouve pas la priorité, car les concurrents ont disparu. La limite produit est
donc corrigée : les automatiques utilisent le budget standard30s du planificateur,
sans modifier l’ordre des priorités ni préempter un calcul distant engagé.

Le nouveau contrôle utilise les vrais modules `inference_scheduler`, `ai_client`
et le même budget importé de `session_proactive`. Les trois tickets sont observés
avant libération du leader, la question est arrivée en dernier, et l’ordre réel
de dispatch est leader → question → proactif → enrichissement. Les quatre appels
au LLM réseau répondent avec du contenu. Le Job est naturellement vide avant
fermeture, les threads sortent, les handles sont fermés et les sources sont stables.
Le témoin du transport ne remplace ni octets ni réponses. Ce résultat qualifie
le composant d’ordonnancement ; il ne représente pas un clic Ask du navigateur,
une mesure P95 visible ou un remplacement du résultat de l’heure T12.

Les règles d’opt-in, une action automatique par tick, déduplication, stabilité,
protection du texte humain et annulation sont conservées. Le ciblé initial est
104réussis/2échecs sur les anciennes attentes2s/60s ; les deux attentes deviennent
30s et génération+attente+tick, assertions maintenues, puis retest2/2réussi.
Les104autres cas ne sont pas rejoués. Six tests purs du verdict et Ruff passent.

Après trois sauvegardes SQL avec integrity_check et restauration sur copies,
un seul redémarrage Agent8001 active le budget30s confirmé par HTTP. Toutes les
tables non volatiles Brain/ERP comparées restent exactes, dont6/17protégées.
Aucun micro, GPU, LLM local ou donnée métier fictive n’est créé par ce contrôle.
Le direct industriel et la recette matérielle restent distincts ; L12 reste ouvert.


## Séparation du statut direct et de la transcription complète

Le15octobre2026, la transcription complète d'un enregistrement préfère medium
CPU installé. Le statut du direct interroge explicitement ses propres chemins :
small, beam1, contexte500ms et mêmes drapeaux de qualification. Ni le moteur
de capture ni le batch par fragments conservés ne changent de modèle par ce choix.
Le parcours complet avec diarisation et CR est exercé séparément ; voir le
domaine23. Aucun résultat complet n'est reporté comme qualification du direct.


## Réunions : raccord GPU vérifié et secours structuré corrigé — 15 octobre 2026

Le parcours réel sur fichier audio a réussi avec Whisper medium CUDA dans
les deux workers canoniques, successivement, puis avec le CR réseau et sa
publication privée sans doublon. L'essai autorisé termine en 34,41 s au
contrôleur, processus fermés ; le GPU reste désactivé en production. Les six
attentes numériques/unités sont retrouvées dans ce seul échantillon de trois
phrases. Aucune capture physique, cadence à deux pistes, latence visible,
endurance ou précision générale n'est déduite de ce résultat : L03/L12 restent
ouverts. Les données fictives restent hors des bases actives.

La bascule des améliorations manuelles structurées est également corrigée et
activée : une panne de transport après connexion peut utiliser le secours
configuré en conservant le schéma et les sources, sans transmettre la clé
réseau. Les demandes automatiques continuent d'interdire ce chargement.
146 tests ciblés passent ; leurs transports sont simulés. Ce correctif ne
prouve pas une nouvelle génération réelle avec le modèle de secours local.

### Portée de la recette GPU dans le produit

L'accord 99a5c9bc couvre un seul essai de cinq minutes maximum ; il est
consommé. Les anciens accords n'ont pas été réutilisés. Le paquet préparé
épingle les sources canoniques, les poids et les bibliothèques ; leurs
empreintes ne changent pas pendant l'essai. Aucun téléchargement, microphone,
pilote, modèle LLM local ou paramètre de production n'est impliqué.

Les trois WAV fictifs clean-02, clean-03 et clean-09 représentent 20,25 s avec
les séparations ajoutées. La transcription complète et sa diarisation réelles
terminent en 9,47 s dans la fixture. Après fermeture du worker complet, le
résident original transcrit les trois phrases entières : CUDA 0,
int8_float16, quatre threads CPU, un worker, faster-whisper 1.2.1 et
CTranslate2 4.8.2, propriétés natives observées avant acceptation. La synthèse
réseau et la publication privée terminent en 23,82 s ; le contrôleur, ses
vérifications et sa fermeture terminent en 34,41 s.

Les six motifs annotés tension/courant/puissance/éclairement/tolérance/longueur
sont retrouvés sur les deux chemins. Cette vérification de trois phrases
entières ne remplace pas le corpus industriel complet, les fenêtres à 5 s,
les négations, engagements, interlocuteurs multiples ou leur relecture.
Les trois listes décisions/actions/points ouverts sont vides pour ces faits.

Le maximum GPU total échantillonné est 1293 Mio, sans réservation garantie ;
le pic de mémoire engagée du Job est 2 610 663 424 octets, sous sa borne de
4 Gio (ce n'est pas une mesure de RAM physique). Les chemins réellement
observés de cuBLAS, cuBLASLt et cuDNN correspondent aux empreintes préparées.
Le Job est vide et les handles fermés après l'essai ; les deux bases privées
passent quick_check. Le lecteur du résident est joint. Le protocole de
fermeture original peut terminer ses sous-processus ; aucune fin gracieuse
exit 0 de chaque sous-processus n'est revendiquée.

Audit et limites (`../logs/foresight-runtime/GPU-product-and-fallback-delivery-ROOT-e0176bcfd58e41e7b6c9d02eb527f9b3.json`).

## CR audio importé : parcours réel vérifié et correctif activé — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#cr-audio-importé--parcours-réel-vérifié-et-correctif-activé--15-octobre-2026)

## Raccord audio dans le produit — 15 octobre 2026

Le code canonique d'Agent prend maintenant en charge un profil CUDA optionnel
commun au direct et à la transcription d'un enregistrement complet. Il vérifie
le profil demandé, les versions et les propriétés natives du modèle avant
d'accepter son chargement. Le chemin des DLL est transmis au seul processus
audio ; les lecteurs et les handles sont fermés à la fin du traitement.
Le mode CPU reste la configuration par défaut, la diarisation reste sur CPU
et les lots groupés restent réservés au CPU (unités individuelles sous CUDA).

**155 tests ciblés et deux sous-tests passent**, ainsi que Ruff. Ils couvrent
les deux entrées audio, les séances, le CR, l'arbitrage CPU et la fermeture.
Les modèles et transports de ces tests sont simulés. La grande suite Python
historique ci-dessous n'a pas été relancée sur ces modifications. Les deux
premiers lancements ciblés interrompus par les droits des dossiers temporaires
restent exclus des résultats favorables.

Au point de contrôle de ces tests ciblés, aucun modèle ni microphone
n'avait été ouvert. Le parcours réel restait alors à vérifier ; la recette
CPU et réseau rapportée ci-dessus complète cette preuve pour l'audio importé.
À cet instantané, le profil CUDA restait désactivé et le raccord produit non qualifié ; la recette ultérieure est décrite en tête. L03 et L12 restent
ouverts. Les preuves privées antérieures décrites ci-dessous restent celles
de leurs instantanés ; leur raccord préparatoire est désormais intégré au code,
sans nouvelle qualification matérielle.

### Paramétrage du profil CUDA optionnel

Dans l'environnement du processus Agent, utiliser `PB_SPEECH_DEVICE=cuda`,
`PB_SPEECH_MODELS_DIR=C:\Agent\.models\audio-medium`, `PB_SPEECH_THREADS=4`
et `PB_SPEECH_CUDA_DLL_DIRS`, une liste JSON de chemins absolus existants
vers les dossiers cuBLAS 12 et cuDNN 9. Ce paramétrage n'a pas été appliqué.
Les versions attendues sont faster-whisper 1.2.1 et CTranslate2 4.8.2 ;
Whisper medium est chargé localement sur CUDA 0 en int8_float16, un worker.
Le direct conserve beam 1 ; l'enregistrement complet conserve beam 5.
Un profil invalide ou un modèle chargé différent provoque un refus explicite,
sans repli CPU silencieux. Les identités de fichiers du profil ne remplacent
pas la preuve des DLL effectivement chargées lors d'une recette matérielle.
Le mode local du modèle ne constitue pas une preuve d'isolation réseau OS.

Le module partagé est `scripts/speech_runtime.py`, utilisé par
`app/services/live_speech.py`, `app/services/meeting_audio.py` et les deux
workers `scripts/transcribe_live.py` et `scripts/transcribe_meeting.py`.
Agent reste le seul serveur du projet sur 8001 ; aucun service supplémentaire.

## Régressions consignées — 15 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#régressions-consignées--15-octobre-2026)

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

## Reçus audio corrigés dans les sources ; rechargement en attente — 15 octobre 2026

[Bilan détaillé de cette étape](23_MEETING_AUDIO.md#reçus-audio-corrigés-dans-les-sources--rechargement-en-attente--15-octobre-2026)

## Stop natif : arrêt et historique vérifiés — 14 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#stop-natif--arrêt-et-historique-vérifiés--14-octobre-2026)

## Historique — correctif Stop activé et préparation GPU, état avant la recette native du 14 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#historique--correctif-stop-activé-et-préparation-gpu-état-avant-la-recette-native-du-14-octobre-2026)

## Assistant réseau V5R4 — priorité et annulation observées, 14 octobre 2026

[Bilan détaillé de cette étape](23_MEETING_AUDIO.md#assistant-réseau-v5r4--priorité-et-annulation-observées-14-octobre-2026)

## Direct deux pistes CPU — débit insuffisant constaté, 14 octobre 2026

L’essai réel medium CPU4 a traité les 16 fragments fictifs des deux pistes. Une paire de fragments arrive toutes les 5 s, mais les paires complètes à chaud demandent 10,45 à 11,70 s : la file augmente. Ce profil échoue au débit de cette cohorte. La recette termine aussi en refus de contrôle, sortie 1. **Direct, précision industrielle, P95, T12 et L12 restent ouverts.**

Résultat et preuves (`../logs/foresight-runtime/DIRECT-V2-actual-objective-status-ROOT-20261014.json`). 28 tests purs réussis ; aucune nouvelle suite globale.

Le prochain profil de transcription doit tenir la cadence avant une nouvelle mesure intégrée SQL et Studio. Ces horloges ne clôturent aucun seuil d’affichage.


## Recette assistant V5R2 — résultat partiel, 14 octobre 2026

La recette courte V5R2 a réellement ouvert l’assistant sur une copie fictive et obtenu une réponse réseau sourcée conservant 1250 W, les réserves et les négations. La paire concurrente n’a pas démarré ; annulation et services de fond non exécutés. Le thread de fermeture a été refusé : sortie1, cleanup non qualifié. Les ressources privées sont fermées et les données protégées conservées. **G_ASSISTANT, P95, T12 et L12 restent ouverts.**

Résultat ROOT (`../logs/foresight-runtime/G-ASSISTANT-V5R2-actual-objective-status-ROOT-20261014.json`) ; audit indépendant (`../logs/foresight-runtime/G-ASSISTANT-V5R2-partial-actual-independent-audit-remaining-20261014.json`).

Le premier delta backend ne vaut ni une carte utile visible ni un P95. Priorité de deux vrais demandeurs et annulation via le bouton produit restent à observer ; arrêt du calcul distant inconnu.


## Avancement et portes restantes — 14 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#avancement-et-portes-restantes--14-octobre-2026)

## Transport L03 réel : refus avant modèle — 14 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#transport-l03-réel--refus-avant-modèle--14-octobre-2026)

## Consolidation transactionnelle sur copie — 14 octobre 2026

[Bilan détaillé de cette étape](38_FORESIGHT_DELIVERY.md#consolidation-transactionnelle-sur-copie--14-octobre-2026)

## Reprise et essai de consolidation — 14 octobre 2026

L'objectif complet L00–L12 est repris. Les mentions de pause du 13 octobre
ci-dessous décrivent l'état antérieur. L'essai privé medium CPU est réellement
terminé : trois réponses séparées et une réponse regroupée, sources/PCM/options
vérifiés, processus et Job fermés, 32,433 s avec publication. Les trois phrases
fictives gardent leurs six valeurs attendues, dont 1250 W ; le modèle medium
reconnaît cette puissance aussi dans le contrôle individuel. La précision
observée ne peut donc pas être attribuée au regroupement.

Les encodages mesurés passent de trois à un et le calcul de 18,000 à 7,580 s
sur cette comparaison unique. Ordre/cache/charge extérieure limitent ce résultat.
Ce profil n'est pas activé dans Agent. Le worker produit ne transmet pas encore
les mots natifs nécessaires à la provenance de segments traversant plusieurs
fragments. Le contrat candidat prévoit une opération batch distincte, avec
conservation des corrections, des sources et de la commande durable.

Le nouveau contrôle de géométrie visuelle passe quatre tests purs ; son
pilotage réel reste à raccorder. **Qualité industrielle générale, débit
multipiste, délai visible/P95, T12 et L12 restent non qualifiés.**
Essai réel (`../logs/foresight-runtime/medium-consolidation-success-root-20261014.json`) ;
contrat de consolidation (`../.ui-preview/pilots/l03-grouped-pcm-contract-20261014-73d64b8cd8d4/CONTRACT.md`) ;
QA pure visuelle (`../logs/foresight-runtime/ui-visible-geometry-v2r1-root-pure-qa-20261014.json`).


Analyse du **2 octobre 2026**. Statut : **analyse et architecture proposée**.
Décision utilisateur : la voie vocale par API cloud payante est écartée.
Une éventuelle réalisation Agent privilégiera une chaîne locale ; aucun achat,
appel Realtime cloud ou installation de moteur vocal supplémentaire n’est réalisé.
Aucun assistant vocal temps réel, fournisseur cloud ou nouveau service n’est
activé par ce document. Le serveur Agent reste unique sur :8001.

**Complément du 11 octobre 2026.** Le Studio ajoute une capture de réunion
directe durable, navigateur et Windows micro/système, avec transcription locale
provisoire avant l'arrêt et consolidation/relecture ensuite. Ce parcours est
distinct du dialogue vocal/TTS étudié ici ; il conserve le moteur batch hérité.
La qualité et la latence industrielles du direct ne sont pas qualifiées par
la seule disponibilité du runtime. Scopes, notes versionnées et publication
humaine n'entraînent aucune tâche automatique. Voir
[le parcours audio et ses limites](23_MEETING_AUDIO.md),
[Notes canoniques](34_XPILOT_DOCUMENTS_NOTES_SIGNATURES.md) et
[l'état de livraison](38_FORESIGHT_DELIVERY.md).

**Complément du 13 octobre 2026 après publication des indicateurs.** La QA
frontend actuelle passe 916 tests. La comparaison CPU d'une même phrase en
int8_float32 et float32 conserve l'erreur 1250 W → 2250 W. Le nouveau raccord
isolé des preuves UI/CUA passe quatre tests purs ; sa calibration réelle et
le P95 restent à vérifier. Aucun nouveau dialogue vocal n'est activé.
Les recettes antérieures restent conservées dans
[l'état de livraison courant](38_FORESIGHT_DELIVERY.md).


## Bilan des essais courts — 13 octobre 2026

La recette d'interface de 60 secondes a livré quatre textes fictifs et conservé
leurs exports jusqu'au terminal ; le serveur de test est fermé. Le panneau
Transcription était initialement hors du champ visible : cette calibration
reste partielle et ne qualifie aucun délai d'affichage/P95. Le comparatif CPU
medium n'a produit aucune transcription : V1 a échoué au chargement ; V2 a été
refusée avant démarrage faute de mémoire physique disponible selon son seuil
de 9 GiB. Les protections et le profil de production restent inchangés.
**T12 et L12 restent ouverts ; le suivi automatique est actuellement en pause.**

[Bilan et preuves](../docs/38_FORESIGHT_DELIVERY.md) ;
interprétation CPU (`../logs/foresight-runtime/t12-medium-consolidation-root-interpretation-20261013.json`).

Cette étude complète le [parcours réunion audio existant](23_MEETING_AUDIO.md)
et la [refonte de l’interface](24_UI_UX_REDESIGN.md). Elle examine OpenDots au
commit `b01ac1f6a903e5e56c119d960901353ac0a3d171`. Le fichier serveur vocal de
la branche par défaut avait la même empreinte Git lors de la vérification.
Les contraintes OpenAI ont été vérifiées dans sa documentation officielle à la
date de l’analyse ; disponibilité, tarifs et politiques peuvent évoluer.

## 1. Deux besoins vocaux différents

**Dialoguer avec Agent.** L’utilisateur demande, par exemple : « Quels sont les
points ouverts du CDC de ce projet ? » L’assistant doit comprendre la question,
consulter les bonnes sources et expliquer la réponse à voix haute. Il doit être
possible de l’interrompre, de poursuivre en texte et de voir les preuves.

**Prendre un compte rendu de réunion.** Plusieurs personnes parlent, parfois en
même temps. Il faut conserver l’audio, identifier les interventions, corriger
le texte et les noms, puis valider décisions et actions. La priorité est la
fidélité du compte rendu et sa provenance. Une réponse automatique de
l’assistant après chaque prise de parole ne convient pas à ce parcours.

| Aspect | Conversation vocale OpenDots | Réunion audio héritée d’Agent (batch) |
|---|---|---|
| Entrée | Microphone envoyé en continu pendant l’appel | Fichier importé ou enregistrement micro, envoyé après arrêt |
| Traitement | Compréhension et réponse audio par un modèle Realtime | Transcription Faster-Whisper puis attribution aux voix Sherpa |
| Participants affichés | Utilisateur et assistant | Interlocuteurs regroupés par voix, noms corrigés humainement |
| Sortie | Réponse parlée, sous-titres et reçu d’appel | Transcription révisée, brouillon LLM puis CR validé |
| Original audio | Pas de fichier audio conservé par le code vocal étudié | Original conservé avec la source du projet |
| Publication métier | Résumé ajouté au fil de conversation | Publication explicite dans Revues et connaissance sourcée |

Les légendes « You » et « Dot » ne constituent donc pas une diarisation de
réunion. La diarisation regroupe les passages qui semblent appartenir à la même
voix ; elle ne reconnaît pas automatiquement l’identité réelle d’une personne.
Sources : [interface d’appel OpenDots](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/CallView.tsx),
[client vocal](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/useVoice.ts),
[réunions Agent](23_MEETING_AUDIO.md).

## 2. Comment fonctionne un appel OpenDots

### Connexion et circulation de l’audio

1. Un clic de l’utilisateur déclenche la permission microphone du navigateur.
   Le client crée une `RTCPeerConnection`, ajoute les pistes audio et ouvre le
   canal d’événements `oai-events`.
2. Le navigateur produit une offre SDP décrivant la connexion et la transmet
   à la route OpenDots `/api/voice/calls`, avec l’identifiant de conversation.
3. Le serveur vérifie le fil, la configuration et l’état de pause, puis crée
   un reçu local. Il transmet le SDP et la configuration de session à
   `https://api.openai.com/v1/realtime/calls` avec `VOICE_API_KEY`.
4. OpenAI retourne un SDP de réponse et un identifiant de session contrôlable.
   Le serveur retourne au navigateur le SDP et l’identifiant local de l’appel.
5. Le navigateur applique la réponse. Les pistes WebRTC transportent l’audio
   vers le fournisseur et la voix de réponse vers le haut-parleur. Le canal
   d’événements porte les états, transcriptions et demandes d’outils.

La clé fournisseur reste côté serveur. **Le code étudié utilise la négociation
SDP relayée par le serveur, sans délivrer de token éphémère au navigateur.**
La documentation OpenAI décrit aussi une autre approche, avec token éphémère ;
il faut distinguer cette possibilité API de l’implémentation réelle d’OpenDots.
Sources : [client](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/useVoice.ts),
[serveur](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts),
[WebRTC officiel OpenAI](https://developers.openai.com/api/docs/guides/realtime-webrtc).

### Compréhension, sous-titres et prise de parole

`VOICE_MODEL` choisit le modèle vocal ; l’essai publié du dépôt utilise
`gpt-realtime-2.1`. `VOICE_NAME` choisit la voix, avec `marin` par défaut.
Le modèle Realtime reçoit directement l’audio. En parallèle,
`gpt-4o-mini-transcribe` transcrit l’entrée pour afficher le texte utilisateur ;
le texte de la réponse provient des événements audio de l’assistant.
Il ne s’agit pas d’une chaîne où ce seul texte transcrit serait obligatoirement
l’entrée du modèle vocal. Sources : [configuration d’appel](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts),
[évaluation audio officielle](https://developers.openai.com/cookbook/examples/realtime_eval_guide).

OpenDots configure `semantic_vad` : le fournisseur tente de déterminer si la
phrase est terminée, puis déclenche une réponse. `interrupt_response: true`
permet de reprendre la parole pendant que l’assistant parle. Avec WebRTC,
le fournisseur gère la partie d’audio générée qui n’a pas encore été jouée.
La détection dépend du signal et du contenu : un silence, une hésitation ou
du bruit peuvent modifier la prise de tour. Sources : [VAD officiel](https://developers.openai.com/api/docs/guides/realtime-vad),
[interruptions Realtime](https://developers.openai.com/api/docs/guides/realtime-conversations).

### Délégation des travaux longs

Le modèle vocal reçoit une consigne de réponses courtes et un seul outil,
`ask_compute`. Pour rechercher ou raisonner avec des preuves, il formule une
demande de calcul. Le navigateur la relaie à `/api/voice/calls/{id}/compute`.
Le serveur lance l’agent spécialiste dans le même fil Intelligence, puis le
résultat est renvoyé comme sortie d’outil au modèle vocal.

Le moteur de calcul utilise le fournisseur `OPENAI_MODEL` / `OPENAI_BASE_URL`
et les outils permis au spécialiste. Un calcul peut donc utiliser un fournisseur
différent de la voix. Les capacités éventuelles de navigation, fichiers ou shell
concernent le système isolé d’OpenDots et ses permissions, pas automatiquement
le poste de l’utilisateur. Sources : [pont vocal](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts),
[agent spécialiste](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/dot-agent.ts),
[exécution dans le fil](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/headless.ts).

**Interrompre la parole ne signifie pas annuler le calcul.** Dans ce code,
un événement de début de parole n’annule pas la requête `ask_compute` déjà
lancée. Le calcul s’arrête notamment à la fin de l’appel, à l’expiration ou
sur sa propre limite de temps. Cette distinction doit être visible dans Agent.
Source : [gestion client et retour d’outil](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/useVoice.ts).

## 3. Limites codées et limites du fournisseur

| Limite vérifiée | Portée | Effet pratique |
|---|---|---|
| Un seul appel dans la map du service | OpenDots, toute l’instance | Ne suffit pas à une utilisation simultanée par plusieurs collaborateurs |
| 20 s pour initialiser ; expiration si non activé sous 30 s | OpenDots | Un réseau lent ou une découverte d’historique lente peut empêcher l’appel |
| 15 min, timers côté client et serveur | OpenDots | Appel clos ; nouvelle session nécessaire pour continuer |
| Six demandes `ask_compute` distinctes | OpenDots | Limite les recherches répétées ; les doublons de même identifiant sont dédupliqués |
| 90 s par calcul | OpenDots | Les analyses longues doivent passer par une file durable |
| 12 derniers messages, bornés à 12 000 caractères | Contexte initial OpenDots | Ne transmet pas tout l’historique ni toute la connaissance du projet |
| Demande de calcul ≤ 4 000 caractères ; contexte d’appel ≤ 12 000 | API OpenDots | Le calcul reçoit un contexte partiel |
| Reçu final ≤ 20 000 caractères | Client et API OpenDots | Le client conserve les premiers caractères ; une fin dépassant la borne est écartée |
| 45 s pour synchroniser le reçu ; 5 s pour raccrocher le fournisseur | OpenDots | Un reçu local peut exister avec une erreur de synchronisation ou de raccrochage |
| 60 min maximum de session | API Realtime, documentation actuelle | Ce plafond ne remplace pas la borne OpenDots de 15 min |

Sources : [limites du service](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts),
[contrats HTTP](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/workspace-routes.ts),
[contexte initial](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/platform.ts),
[client](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/useVoice.ts),
[cycle de session API](https://developers.openai.com/api/docs/guides/realtime-conversations).

Les quotas API dépendent aussi du modèle et du niveau d’usage du compte.
Une configuration de clé présente ne prouve ni l’accès au modèle, ni un appel
réussi. Aucune latence chiffrée sur notre poste ne peut être déduite d’une vidéo
accélérée. Sources : [modèle vocal officiel](https://developers.openai.com/api/docs/models/gpt-realtime-2.1),
[notes de démonstration](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/docs/demos/README.md).

## 4. Sauvegarde, preuve et reprise

Pendant l’appel, le client accumule les textes reçus dans un tableau en mémoire.
Il envoie le texte à la clôture, ou tente un envoi `keepalive` lors du démontage
du composant. Il ne stocke pas l’audio original. Le serveur conserve un reçu
SQLite avec fil, dates, statut, texte et erreur ; il demande ensuite un court
résumé au même fil CopilotKit Intelligence. Une réponse tardive peut remplir
un reçu vide sans modifier son statut final. Sources : [client](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/client/useVoice.ts),
[stockage](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/workspace.ts),
[synchronisation](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts).

**Inférences issues du code, incidents non reproduits ici :**

- Une fermeture brutale du navigateur peut perdre un texte encore non envoyé.
  `keepalive` est une tentative de clôture, pas une sauvegarde incrémentale.
- Les textes sont ajoutés dans l’ordre d’arrivée des événements ; le client ne
  reconstruit pas les tours par `item_id`. Le fournisseur précise que l’ordre de
  fin de transcription entre tours n’est pas garanti. Une chronologie fiable
  demande des identifiants, horodatages et une réconciliation.
- Le reçu n’est pas une preuve de ce que chaque personne a dit ou de toute la
  réponse réellement entendue, notamment lors d’une interruption.
- Le contrôle des appels actifs et leurs identifiants fournisseur se trouvent
  dans une map en mémoire. La récupération après redémarrage doit être durcie :
  le cycle d’arrêt étudié ne relie pas explicitement le service vocal à une
  clôture de tous les appels.

Sources complémentaires : [ordre des transcriptions](https://developers.openai.com/api/docs/guides/realtime-transcription),
[arrêt du serveur](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/index.ts),
[cycle de plateforme](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/platform.ts).

SQLite conserve les pages et reçus ; Intelligence conserve l’historique des
conversations. Une copie SQLite seule ne sauvegarde donc pas tout OpenDots.
Agent conservera ses données canoniques dans ses moteurs existants, avec les
sauvegardes du [parcours réunion](23_MEETING_AUDIO.md), sans ajouter ce deuxième
stockage de conversation par simple reprise du composant vocal.
Source : [sauvegardes OpenDots](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/docs/SETUP.md).

## 5. Réseau, confidentialité et coût

### Ce qui reste local et ce qui sort

Le frontend et le serveur OpenDots peuvent être hébergés localement, mais
l’adaptateur vocal étudié appelle **OpenAI cloud**. `OPENAI_BASE_URL` ne change
que le calcul ; il ne redirige pas la voix. Être compatible avec
`/chat/completions` ne signifie pas supporter WebRTC et l’API Realtime.
Audio et contexte sont transmis au fournisseur vocal, et l’historique passe
par le service Intelligence configuré. L’hébergement local de l’application
ne suffit donc pas à un parcours entièrement hors ligne. Source :
[configuration officielle du dépôt](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/docs/SETUP.md).

OpenAI indique que les données API ne servent pas à entraîner ses modèles par
défaut, sauf partage volontaire. Pour `/v1/realtime`, la documentation annonce
des journaux de surveillance pouvant être conservés jusqu’à 30 jours, avec
exceptions ; les contrôles Modified Abuse Monitoring / Zero Data Retention
dépendent d’une approbation et de leurs conditions. Ces paramètres ne couvrent
pas automatiquement un autre fournisseur ou le stockage Intelligence.
Ils ne constituent pas à eux seuls une garantie de conformité pour une réunion
client. Source : [contrôles de données OpenAI](https://developers.openai.com/api/docs/guides/your-data).

OpenDots fixe `api.openai.com` : choisir une région européenne demanderait une
adaptation et la vérification de l’éligibilité réelle du compte et des services.
Le dépôt est mono-propriétaire et ne revendique pas un audit de sécurité.
Sources : [code vocal](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/src/server/voice.ts),
[limites de sécurité](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/SECURITY.md).

Pour Agent, la transcription et la diarisation actuelles utilisent les modèles
locaux sans envoyer l’audio à un service de transcription. La synthèse utilise
le fournisseur LLM configuré : son caractère local ou distant dépend de ce
réglage. Source : [paramétrage des réunions](23_MEETING_AUDIO.md).

### Tarifs vérifiés, pas de coût par réunion mesuré

Au 2 octobre 2026, les tarifs affichés pour `gpt-realtime-2.1` sont :

| Modalité | Entrée / million de tokens | Entrée en cache | Sortie / million de tokens |
|---|---:|---:|---:|
| Audio | 32 $ | 0,40 $ | 64 $ |
| Texte | 4 $ | 0,40 $ | 24 $ |

La transcription `gpt-4o-mini-transcribe` est également facturée ; la page
indique une estimation de 0,003 $/minute. Le calcul délégué, les services et
l’infrastructure suivent leur propre facturation. Source :
[tarifs officiels OpenAI](https://developers.openai.com/api/docs/pricing).

Un appel de 15 minutes n’a pas un coût fixe déductible de ces seuls tarifs :
le volume de parole, les réponses, le contexte, le cache et les calculs comptent.
Le code vocal étudié n’enregistre pas un suivi complet de consommation.
Un prototype Agent devra mesurer le coût réel et fournir une limite de durée
et de dépense configurée, sans promettre un montant avant essai.

## 6. Adaptation proposée pour Agent

### Assistant vocal contextuel

Parcours proposé dans le panneau Assistant de la [nouvelle interface](24_UI_UX_REDESIGN.md) :

1. Afficher le projet interrogé et le mode local/cloud avant connexion.
2. Écouter la question, afficher les sous-titres et permettre l’interruption.
3. Interroger les API de connaissance, mails, CDC ou réunions du même serveur
   FastAPI, avec des outils explicitement autorisés pour ce projet.
4. Expliquer une réponse courte et ouvrir les sources dans le panneau de détail.
5. Créer un brouillon pour une action métier ; sa publication reste validée
   dans l’interface. Une parole ambiguë ne change pas une donnée de référence.

La séparation OpenDots entre voix rapide et calcul spécialisé est à reprendre.
Les travaux longs restent dans les files durables d’Agent, avec progression
et annulation réelles ; ils ne dépendent pas de la durée de l’appel. Un
changement de question doit pouvoir annuler ou écarter un résultat devenu
obsolète. L’autorisation se vérifie dans FastAPI, pas seulement dans le prompt.

Deux architectures ont été examinées ; la voie locale est retenue pour une
éventuelle réalisation, après la décision utilisateur :

- **Cloud vocal + calcul Agent — écarté** : connexion Realtime et voix naturelle,
  outils de calcul reliés au moteur existant. Cela demande un fournisseur vocal
  et une configuration explicite de confidentialité, quotas et dépenses.
- **Chaîne locale** : ASR continu, LLM configuré, puis synthèse vocale locale.
  La maîtrise des données est meilleure si tous ces moteurs sont locaux, mais
  la latence et la prise de tour résultent de plusieurs traitements à coordonner.
  Sherpa propose de l’ASR français continu et du TTS ; leurs modèles doivent
  être sélectionnés et testés, avec leurs licences et performances propres.
  Sources : [ASR français Sherpa](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html),
  [TTS Sherpa](https://k2-fsa.github.io/sherpa/onnx/tts/index.html).

### Réunion avec texte en direct

Une évolution distincte peut afficher des sous-titres pendant l’enregistrement :
audio sauvegardé par parties, transcription provisoire, puis traitement complet
et réconciliation à la fin. Les identifiants de voix en direct resteraient
provisoires. La relecture, les citations et la publication du CR conserveraient
les règles du [moteur réunion actuel](23_MEETING_AUDIO.md).

Cette évolution n’est pas obtenue en ajoutant un bouton d’appel : le script
actuel décode le fichier complet, lance `OfflineSpeakerDiarization`, puis
Faster-Whisper. Il faut concevoir transport, sauvegarde progressive, reprise,
gestion des doublons et révisions. Une fenêtre de transcription plus courte
réduit l’attente mais laisse moins de contexte au modèle ; le compromis doit
être mesuré sur nos enregistrements.

## 7. Vérifications réalisées et travail restant

**Réalisé pour cette étude :** lecture du code OpenDots, comparaison du fichier
serveur courant au commit épinglé, lecture des onze tests serveur vocaux et
des notes de démonstration, vérification des sources officielles API, tarifs,
données et alternatives locales. Les tests OpenDots ont été consultés, pas
exécutés ; leurs services sont simulés.

Le dépôt indique des essais réels d’audio, sous-titres, commandes de micro et
haut-parleur, raccrochage et persistance au 30 septembre 2026. Il précise que
la délégation déclenchée oralement et le comportement complet d’interruption
nécessitent encore des vérifications live. Sources :
[tests serveur](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/tests/voice.test.ts),
[périmètre des essais](https://github.com/CopilotKit/OpenDots/blob/b01ac1f6a903e5e56c119d960901353ac0a3d171/docs/demos/README.md).

**Non réalisé dans Agent :** aucun appel Realtime, essai matériel de conversation
vocale en français, mesure de latence, benchmark local ASR/TTS ou facture vocale.
L’essai antérieur du parcours réunion avec voix fictives ne valide pas ces
nouveaux usages.

Avant livraison d’un moteur temps réel, vérifier :

- Français technique : noms, codes projet, dimensions, unités, négations et dates.
- Micro casque et salle, distance, bruit, écho et interventions qui se recouvrent.
- Délai de sous-titre, de première réponse audio et de retour d’outil, avec
  distribution des mesures ; aucune promesse tirée d’une vidéo accélérée.
- Interruption de parole, annulation de calcul et résultat tardif ; permissions
  et validation métier identiques à celles du parcours texte.
- Déconnexion, fermeture d’onglet, expiration et redémarrage serveur ; audio et
  texte récupérables, état final explicite, fournisseur réellement raccroché.
- Consommation réelle, plafonds de dépenses, visibilité local/cloud et absence
  de données de réunion transmises sans le mode choisi.

La documentation officielle recommande des essais représentatifs plutôt qu’un
choix de latence fondé uniquement sur de l’audio synthétique. Sources :
[évaluation Realtime](https://developers.openai.com/cookbook/examples/realtime_eval_guide),
[compromis de transcription](https://developers.openai.com/api/docs/guides/realtime-transcription).

### Transcription corrigée et assistant reliés — 16 octobre 2026

Ask séance privilégie désormais la transcription complète relue et sa preuve de
même révision. Le lien de citation conserve segment, révision et instant audio.
Une correction sauvegardée retire immédiatement l'ancienne preuve du contexte ;
en attendant relecture, le direct ancien n'est pas réintroduit comme vérité.
L'original et les segments directs restent conservés. Les droits Brain courants
sont contrôlés avant préparation, les notes gardent leur révision propre.

Le contrôle HTTP privé sur le vrai LLM réseau répond 1250 W, avec citation de la
preuve corrigée, malgré le provisoire fictif 2250 W. Une modification ultérieure
1500 W non relue rend la réponse obsolète. Le fichier audio servi conserve son
empreinte. Les bases privées restent intègres ; aucune publication métier.
Ce contrôle réutilise le WAV et le résultat medium CPU déjà acquis : ce n'est
ni une nouvelle transcription, ni une recette matérielle ou une mesure P95.

Correction activée après sauvegardes Brain/ERP/EG2 et restauration sur copies ;
toutes les lignes non volatiles comparées restent exactes. Le dernier ciblé
droits/contexte passe 21 cas, dont les 11 cas du nouveau fichier ; les 107 cas
de régression antérieurs et trois compléments sont conservés séparément.
Les ensembles se recouvrent. Ruff passe ; aucune campagne globale répétée.

### Réunion conservée : transcription complète et CR accessibles directement — 16 octobre 2026

Dans le Studio, les onglets Transcription et Synthèse ouvrent maintenant la
relecture complète et le compte rendu sans seconde barre d'onglets audio.
Le lecteur audio demeure disponible. Après création de l'enregistrement lié,
les anciens passages directs restent dans « Historique du direct (texte provisoire) »,
replié par défaut sous la transcription complète. Le direct courant reste déplié.
Les instantanés de source précédant une correction portent un titre historique explicite.

Les changements d'onglet conservent les saisies. Sauvegarder ou valider une
correction de transcription conserve aussi un brouillon de CR humain non publié.
S'il est devenu périmé, ce brouillon reste visible et sa publication est bloquée
jusqu'à remise à jour. Aucune synthèse ni publication n'est déclenchée en ouvrant
une vue ou en validant la transcription.

Vérification ciblée : le premier ensemble conserve 157 réussites et un échec
d'assertion sur la visibilité du CR périmé ; les deux essais intermédiaires sont
conservés. Le test intégré Studio + panneau audio vérifie ensuite le vrai parcours,
la conservation du brouillon après validation et le blocage de publication.
Sur la version finale du panneau audio, ses 15 tests et ce test intégré passent
(16/16). Les ensembles se recouvrent ; aucune nouvelle suite globale 943 ou backend
n'est revendiquée. TypeScript et Vite passent. Les trois assets servis sur Agent
8001 correspondent aux empreintes compilées ; le HTML correspond au texte lu par
mp_index(), après sa normalisation existante des fins de ligne. L'échec initial
du comparateur binaire HTML est conservé ; aucun second déploiement n'est effectué.

Activation statique après sauvegarde complète de web/dist, anciens assets conservés,
sans redémarrage du backend ni modification SQL. Aucun onglet utilisateur rechargé,
microphone, modèle ou GPU. La validation DOM ne remplace ni la recette matérielle
ni une mesure P95 visible ; L12 reste ouvert.

### L01/L04 qualifiés et reprise Notes sans abandon définitif — 16 octobre 2026

`note_evidence_bridge.process_pending` reprend pending/failed/waiting_project
et les anciens exhausted. Le compteur d'échecs est conservé, sans seuil d'abandon20.
Le backoff (60s exponentiel, au plus une tentative par heure après stabilisation)
et le lot de100événements sont conservés. Aucun reset de file, nouvelle version
ou nouvelle identité de source n'est créé par la correction.

Neuf tests ciblés de projection, cinq de versions/citations et un parcours HTTP
global/projet/staging/rejeu passent. Les contrats historiques applicables sont
réutilisés après contrôle d'identité de leurs sources ; aucune suite globale rejouée.
Les compteurs se recouvrent. Ruff passe. Le fonds Notes courant (une note) est vérifié
en lecture seule jusqu'aux deux passages EG2, avec empreintes de contenu/profil.
Activation après sauvegarde Brain/ERP/EG2 et restauration privée ; lignes comparées
non volatiles exactes. Aucune capture, GPU ou génération.

L01/L04 sont clos selon leurs livrables et sorties du plan. Les essais matériels,
le direct industriel et la qualification globale L12 ne sont pas assimilés à ces
contrats logiciels. Détails : `docs/41_FORESIGHT_L01_L04_QUALIFICATION.md`.

### L10 qualifié ; PDF direct des comptes rendus — 16 octobre 2026

Une route GET `/api/v1/projects/{project_id}/meetings/{meeting_id}/pdf` produit
le CR et ses actions avec le moteur ReportLab/Vera existant. Lecture seule,
droits projet vérifiés, texte échappé, réponse privée non mise en cache.
Le téléchargement réutilise AsyncDownloadLink et son indicateur de préparation.
Les CR projet et globaux proposent le lien ; Markdown et PDF RLP restent conservés.

La publication, le rejeu, la provenance et la création explicite d’une Task sont
vérifiés sur bases privées. Le CR reste unique, aucune tâche n’est créée avant
la commande et une seconde conversion est refusée. Trois tests backend,48frontend,
23contrôles d’accès, TypeScript, Vite et Ruff passent. Les ensembles se recouvrent.
Les deux pages de PDF fictif sont rendues et inspectées sans défaut de lisibilité.

Le parcours audio/LLM réel existant est réutilisé après comparaison AST des fonctions
concernées ; pas de nouvelle transcription, modèle ni microphone. Sauvegardes et
restaurations privées des trois bases vérifiées avant activation ; toutes les lignes
non volatiles comparées Brain/ERP sont exactes. Le service8001 et les assets sont
contrôlés. L10 est clos ; L12 reste ouvert. Détail : domaine42.

### L00/L08 qualifiés — 16 octobre 2026

Le dossier39 et le contrat versionné couvrent9écrans et25fonctions. Trois supports
publics officiels sont archivés avec dimensions/empreintes ; les interactions non
montrées sont des spécifications Agent. Pas de parité Mac privée ni ±2px revendiquée.
Le corpus fictif commun est conservé hors production.

Le parcours Sources privé vérifie dossier choisi, réimport/version, labels,
original ancien, absence de fichier sans purge, PDF illisible conservé, import
HTTPS public et lecture de la copie, puis événement ICS choisi/rejoué sans changer
la date de séance. Drive est refusé avant réseau. Le statut indexé est francisé.
Les61contrats backend sur sources inchangées sont réutilisés ;30tests UI actuels,
TypeScript et Vite passent. Ce n’est ni une nouvelle coupure physique ni une suite
globale répétée. Activation statique, assets HTTP exacts et ancien build sauvegardé ;
aucune écriture métier canonique, modèle ou microphone. Voir domaine43.

### L05/L07 qualifiés ; déduplication des questions en recouvrement — 16 octobre 2026

Le proactif regroupe les textes normalisés identiques lorsque leurs intervalles
audio se chevauchent dans la même séance. Les chiffres/mots restent distincts,
sans fenêtre de temps ajoutée. Les segments sont conservés ; un événement
assistant.proactive-duplicate trace question_token et duplicate_of sans nouveau
contenu privé dans le flux SSE. Répétition ultérieure et autre séance restent admises.

Le ciblé affecté47 et le complément inter-séances1 passent ; les deux doublons
échouaient avant correctif. Scopes/historique/contexte relu et saisie UI sont
réutilisés sur leurs sources/fonctions vérifiées avec leurs JUnit107/21/92, sans
cumul ni nouvelle suite globale. Les réponses utiles réelles et l’arbitrage réseau
restent leurs reçus datés ; aucune nouvelle génération n’est lancée.

La lecture LM Studio actuelle constate le génératif primaire chargé et aucun
génératif local chargé. Correction activée après sauvegarde/restauration privée
des trois bases ; lignes comparées non volatiles Brain/ERP exactes. Ruff passe.
L05/L07 sont clos ; qualité industrielle du direct, P95 visible et L12 restent
distincts et ouverts. Détail : docs/44_FORESIGHT_L05_L07_QUALIFICATION.md.

### Précision de comparaison des questions — 16 octobre 2026

La déduplication ignore les espaces et la casse, avec normalisation Unicode,
mais conserve chaque signe de ponctuation. Elle distingue les références
AIRB…-A et AIRB…/A, ainsi que1,5 et1/5. Les deux cas échouaient avant précision ;
les sept cas de déduplication passent sur la version finale. Les autres43cas
du ciblé47 restent leurs preuves acquises, sans nouvelle exécution ni cumul.
La portée inter-séances et les répétitions ultérieures restent conservées.

Correction activée, sans nouvelle génération ni capture. Les sauvegardes SQL
récentes intactes et leurs restaurations déjà qualifiées sont réutilisées après
comparaison exacte des données non volatiles Brain/ERP avant et après redémarrage.
Ruff passe. L05/L07 restent qualifiés ; L12 reste ouvert.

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

### L06 — Studio commun, responsive et lecture au bon repère — 16 octobre 2026

Le projet conserve ses revues et anciens comptes rendus, avec une entrée vers le même
Studio que Réunions. Le projet reste filtré dans `/app/meetings?project=…`, y compris
après rechargement. Les changements passent par la garde de navigation existante.

Les panneaux sont égaux lorsqu’ils tiennent côte à côte, sinon empilés et défilables.
L’intervalle fractionnaire entre670et671pixels est couvert. Les fenêtres1280,800,
671,670et320pixels sont contrôlées dans le navigateur ; le viewport initial est rétabli.

Le lecteur des fragments est dans Transcription, avec son historique, et non caché
dans Préparation. Le seek attend les métadonnées et garde le dernier repère demandé.
L’API audio prend en charge une plage d’octets avec206/Content-Range et signale416
hors fichier. Droits et empreinte des originaux sont vérifiés avant réponse partielle.
Sur un WAV de silence fictif, le navigateur décode10s et démarre réellement à2s.

59contrôles de navigation/projet et95contrôles du Studio passent. Les15nouveaux cas
HTTP passent ; les25contrats de séance restent couverts par17réussites acquises et
8cas rejoués après correction de leurs chemins temporaires Windows, sans nouveau
total global. TypeScript, Vite et Ruff passent. Les échecs initiaux sont conservés.

Les parcours réels sur copies privées vérifient création, brouillons riches et Markdown,
conversion explicite, correction de transcription sans changer le timecode et accès
à la même note depuis le projet. Les fonctions métier héritées sont conservées.
L06 est clos selon ses critères d’interface ; le plan permet l’audio importé avant L03.
Aucun nouvel essai matériel, ASR, GPU ou LLM : L02/L03/L09/L11/L12 restent ouverts.
Sauvegardes et conservation SQL vérifiées avant activation8001. Détail : domaine47.

### Direct CPU : medium disponible en essai — 16 octobre 2026

Le reçu runtime manquant est rétabli après un véritable parcours de3WAV fictifs
jusqu’aux segments SQL, aux événements et aux acquittements rejoués sans doublon.
Small produit une erreur2250W au lieu de1250W ; medium retrouve les6valeurs
annotées. Le medium complet déjà installé devient le défaut CPU du direct,
avec les réglages explicites conservés, sans téléchargement ni activation GPU.
Le décodeur ne change pas ; la sélection seule est différente du pilote vérifié.

Le résultat est plus précis sur ce corpus mais plus lent : environ6,8–7,2s par
fragment chaud,27,4s pour l’essai ; la cible de latence du direct reste non atteinte.
Disponible en essai ne signifie ni qualité industrielle ni latence qualifiée.
81contrôles ciblés et Ruff passent. Sauvegardes et conservation SQL vérifiées,
backend8001 activé, API : medium prêt en essai et non chargé au repos. Aucun
microphone, GPU, LLM ou réglage de génération utilisé dans ces essais CPU.
L02/L03/L11/L12 restent ouverts ;9lots restent clos. Domaine51 pour les limites,
preuves et modalités de retour : `docs/51_FORESIGHT_DIRECT_CPU.md`.

