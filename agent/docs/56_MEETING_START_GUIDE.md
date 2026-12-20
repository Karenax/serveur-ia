# Lancer une réunion et obtenir son compte rendu

Dans Agent sur le port 8001, ouvrir **Réunions**, puis **Nouvelle séance**.
Choisir le projet de la séance ; une séance sans projet peut être enregistrée,
puis rattachée depuis sa préparation avant de publier son compte rendu.

Pour corriger le rattachement, ouvrir la fiche de la réunion et sélectionner
**Changer de projet**. Choisir le nouveau projet et confirmer le changement.
Enregistrer les modifications en cours avant de changer de projet.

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

## Relire et produire le compte rendu

Ouvrir **Transcription**. Le texte du direct est **provisoire**. Après arrêt,
la transcription complète peut être lancée avec **Transcrire et séparer les
voix** dans la partie audio. Si des fragments restent en attente, le Studio
propose aussi **Transcrire l’audio conservé**. Ces traitements utilisent les
fichiers sauvegardés et n’ouvrent pas de microphone.

Corriger le texte et les noms d’interlocuteurs ; ne pas attribuer une identité
sur la seule proposition du moteur. Utiliser **Enregistrer les corrections**,
puis **Valider la transcription**. Dans **Compte rendu**, cliquer **Préparer le compte rendu**,
relire son contenu et ses sources, puis **Valider et enregistrer le compte rendu**.
La publication doit correspondre à la révision de transcription validée.
La création de tâches à partir des actions reste une commande explicite.

## Conserver et récupérer un brouillon

Le brouillon de réunion est conservé par le navigateur de l’édition utilisée,
pour votre accès Kiara. Il est proposé à la réouverture de la séance, y compris
dans un autre onglet de la même adresse, et signalé comme brouillon retrouvé.
Si la version enregistrée a changé entre-temps, l’enregistrement attend la
comparaison proposée. Enregistrez la note ou exportez la saisie Markdown avant
de fermer. Le Bureau Windows range ses brouillons sous sa propre adresse
locale, séparée du portail HTTPS : un brouillon saisi dans l’une des deux
éditions n’apparaît pas dans l’autre.

### Reprendre un ancien brouillon du portail

Les anciens brouillons du portail ne portaient aucune indication d’auteur.
Ils restent dans le profil navigateur d’origine, hors du Studio. Le
détenteur de ce profil peut en conserver une copie avant toute réinitialisation
du navigateur. Sur un profil partagé, établir d’abord qui a écrit le brouillon.

1. Depuis le profil concerné, ouvrir la page de connexion de l’adresse HTTPS
   habituelle de Kiara. Dans les outils de développement du navigateur,
   ouvrir **Application → Stockage local**, puis choisir cette adresse.
2. Repérer agent.meeting-note.v1.<id-de-séance> pour le brouillon riche et
   agent.notes.markdown.v1.<id-de-séance> pour l’ancien Markdown. Ces entrées
   anciennes portent ces clés directement ; les brouillons actuels sont préfixés
   par kiara.studio.<votre accès>/ et ne sont pas concernés. Copier la valeur
   complète de l’entrée voulue dans un fichier privé protégé. Conserver cette copie
   intégrale, y compris si seule une partie du texte sera reprise.
3. Une fois l’auteur et la séance confirmés, ouvrir la séance avec l’accès
   autorisé. Reporter le titre et le texte du brouillon riche à partir du champ
   content, ou reprendre le champ text de l’ancien Markdown dans le mode
   **MD** (nom accessible **Éditer en Markdown**). Comparer à la version
   actuelle avant d’enregistrer. L’ancienne
   commande éventuelle du champ command reste dans la copie de récupération.

Pour vérifier ce parcours en recette, placer une entrée historique fictive dans
le stockage local, ouvrir la séance avec deux accès distincts et vérifier que
l’entrée demeure lisible dans le profil sans apparaître dans les deux Studios.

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
