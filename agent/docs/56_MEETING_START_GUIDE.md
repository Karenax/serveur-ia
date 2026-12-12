# Lancer une réunion et obtenir son compte rendu

Dans Agent sur le port 8001, ouvrir **Réunions**, puis **Nouvelle séance**.
Choisir le projet de la séance ; une séance sans projet peut être enregistrée,
puis rattachée depuis sa préparation pour lancer le traitement de l’enregistrement.

Pour corriger le rattachement, ouvrir la fiche de la réunion et sélectionner
**Changer de projet**. Choisir le nouveau projet et confirmer le changement.
Attendre la fin de l’enregistrement et enregistrer les modifications en cours.

## Enregistrer

1. Choisir la source audio : **En salle · microphone**, **À distance · son du PC**
   ou **À distance · son du PC + ma voix**.
2. Ouvrir **Périphériques** pour choisir explicitement le microphone et la
   sortie sonore utilisés. Le son du PC correspond au mix de cette sortie :
   les autres applications qui y diffusent du son peuvent aussi être captées.
3. Cliquer **Démarrer la réunion**. Vérifier l’état d’enregistrement et le
   compteur. Le microphone s’ouvre seulement au démarrage demandé.
4. Utiliser **Pause**, puis **Reprendre** si nécessaire. Pour finir, cliquer
   **Arrêter et conserver** et attendre la confirmation de conservation.

L’audio natif est conservé en Ogg/Opus compressé. Changer de page ne remplace
pas l’arrêt : le contrôle global de la capture reste disponible. En cas de
retrait de périphérique, l’interruption est signalée et les fragments déjà
sauvegardés restent conservés.

## Relire la transcription et le compte rendu

Après **Arrêter et conserver**, la vue **Transcription** affiche le texte dès
qu’il est disponible. Pour une séance rattachée à un projet, Kiara transcrit
l’enregistrement, sépare les voix et prépare un brouillon dans **Compte rendu**.
Le traitement se poursuit en arrière-plan, y compris pour un audio importé.
Si la transcription échoue, cliquer sur **Reprendre la transcription**. Si
seul le brouillon échoue, choisir **Reprendre le compte rendu**. Le texte du
direct reste consultable dans **Passages transcrits pendant la capture**.

Ouvrir **Corriger la transcription** pour modifier le texte et les noms
d’interlocuteurs après écoute des passages concernés.
Utiliser **Enregistrer les corrections**, puis **Valider la transcription**.
Après une correction du texte ou des interlocuteurs, choisir **Refaire le compte rendu**
dans **Compte rendu**.
Relire le brouillon et ses sources dans **Compte rendu**, puis cliquer sur
**Valider et enregistrer le compte rendu**. Le compte rendu publié reste lisible
dans la même vue. Les propositions d’enrichissement se trouvent dans **Notes**.
La création de tâches à partir des actions reste une commande explicite.

## Limites acceptées

Le 22 octobre 2026, l’utilisateur a accepté la livraison avec transcription
directe provisoire, relecture humaine obligatoire et limites documentées.
Le bruit peut déformer un terme technique ; des paroles simultanées peuvent
faire perdre une négation ou une réserve. Vérifier particulièrement les valeurs,
unités, engagements et refus avant publication. Le délai du direct dépend du
profil et du poste ; les résultats mesurés figurent dans
[Direct CPU](51_FORESIGHT_DIRECT_CPU.md).

**Réglages → Autres réglages → Réunions et transcription** présente les moteurs
et le calcul du direct. Le CPU reste le choix conservé ; le GPU est une option
en essai. La disponibilité d’un moteur ne garantit pas une transcription exacte.
La capture et la transcription sont distinctes de la génération du compte rendu.

La chaîne capture → STT CPU → EG2 → Gemma a été vérifiée hors ligne sur des
phrases fictives avec coupure réelle. Au retour du serveur réseau, le modèle
de génération local est déchargé. Les imports Google Drive sont exclus de la
livraison à la demande de l’utilisateur ; le test physique de disque plein est
également exclu. La gestion des erreurs et la conservation des fragments restent actives.

## Récupérer un brouillon créé avant la séparation des comptes

Les nouveaux brouillons de réunion restent associés au compte connecté sur cet appareil. Après reconnexion, ouvrez la même séance pour reprendre votre saisie.

Sur un ancien profil partagé, l’auteur d’un brouillon local peut être inconnu. Pour récupérer ce travail, le responsable du poste conserve une copie du profil navigateur fermé et la consulte hors ligne, avec les personnes habilitées à lire les anciennes données du poste. Dans les outils de développement du navigateur, la vue **Application → Stockage local** de l’origine Kiara contient les anciennes entrées `agent.meeting-note.v1.<séance>`, `agent.meeting-publication.v1.<séance>` et `agent.notes.markdown.v1.<séance>`. Les champs `content`, `summary` et `text` permettent de retrouver les textes à relire. Après vérification de la séance et de l’auteur, remettez à celui-ci le seul texte identifié. Il peut l’intégrer et l’enregistrer depuis son propre compte. Les anciennes commandes, réservations audio et fragments restent dans la copie d’origine pour le diagnostic.
