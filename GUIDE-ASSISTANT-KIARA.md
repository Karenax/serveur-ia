# Utiliser l’assistant Kiara

Ce guide décrit le Bureau Windows et le portail privé de **Kiara 4.0.70**.
Les nouveautés de cette version apparaissent après la mise à jour.
Les indications Android ci-dessous concernent les versions antérieures à la
qualification finale de l’interface commune. Une mise à jour Android s’installe
par-dessus l’application existante pour conserver le profil et les conversations.

Les tâches, comptes rendus programmés et synthèses automatiques ont été retirés
du serveur et du client Windows. Les rappels et **Faire le point** restent
disponibles. L’APK Android publié le 26 octobre peut encore afficher les anciennes
actions : elles ne sont plus prises en charge par le serveur. Leurs retraits
d’interface sont dans les sources Android, en attente d’un nouvel APK.

## Ouvrir Projets et Conversations dans Kiara

Télécharger **Kiara pour Windows** depuis la console serveur. Le code de
connexion est disponible dans **Clients & accès**. Ouvrir **Projets** pour voir
le portefeuille autorisé et la fiche à cinq rubriques. Utiliser **Conversations**
pour retrouver l’historique, reprendre un brouillon ou choisir un projet avant
d’envoyer un message. Le mode éphémère permet un échange sans conservation dans
l’historique.

À partir de la 4.0.44, ouvre l’application **Projet** et choisis **Nouveau projet**
à côté du sélecteur lorsque tu consultes une fiche. Le bouton est également
disponible dans le portefeuille si ton compte a le droit de créer des projets.

- **Mails.** Les nouveaux messages Thunderbird arrivent via la liaison du poste associé. Classer les propositions dans **À classer**. Après un rejet, retrouver le message dans **Options → Dossier → Mails rejetés**. Depuis un mail classé, **Détails du mail → Préparer une réponse** crée un brouillon dans Thunderbird.
- **Réunions.** Capturer le microphone ou la sortie système dans le Studio, arrêter la capture, puis relire la transcription et le compte rendu avant de publier.
- **Assistant.** Choisir un projet et ouvrir les citations pour consulter les sources. **Arrêter la réponse** interrompt la demande dès la recherche des sources.
- **Créer une image.** Dans une conversation personnelle, ouvrir **Créer une image** et saisir la description. Le panneau affiche l’état de la demande et permet d’ouvrir l’aperçu ou de télécharger le PNG.
- **Schémas.** Demander à Hermes un circuit, un organigramme ou un diagramme de processus. Indiquer les étapes et les branches à représenter. Le schéma s’affiche dans la réponse et reste visible à la réouverture de la conversation.
- **Réflexion.** Choisir un niveau parmi ceux proposés par le modèle depuis **Réflexion**. Le choix s’applique au prochain envoi.

[Architecture et validations de Kiara](ARCHITECTURE-ACTUELLE.md#projets-et-conversations)

## Retrouver une application ou un projet

Après connexion au portail, le Bureau affiche les applications, les projets
récents et les favoris. Depuis Conversations, sélectionne **Bureau** pour revenir.
**Ctrl+Espace** ouvre le lanceur. Utilise **Tab** pour parcourir les commandes
et **Échap** pour fermer un menu ou revenir à la fenêtre précédente.

Dans le portefeuille, repère un projet par son code et son avancement.
Quand tu reviens dans une rubrique, Kiara reprend la dernière vue consultée.

| Rubrique | Où aller |
| --- | --- |
| Synthèse | Consulte le pilotage et l’équipe. |
| Planning | Ouvre les tâches, le Gantt, les jalons et les écarts. **Plus** regroupe la charge, les modèles et l’historique. |
| Documents | Retrouve les livrables et le cahier des charges. |
| Échanges | Consulte les réunions, les notes et les courriels. |
| Gestion | Suis les achats, le pointage, la nomenclature, les ventes et les finances. |

Dans **Gestion → Nomenclature**, si une quantité ne s’enregistre pas, la saisie
reste disponible. Vérifie le message et réessaie. Pour un changement d’état,
attends la confirmation avant de considérer la modification comme acquise.
Dans les propriétés du Gantt, **Retour à Général** permet de quitter les
ressources ou les champs personnalisés sans fermer les propriétés.

## Naviguer avec Kiara sur Windows

Dans le Bureau 4.0.81, appuyez sur **Ctrl + Maj + B** pour ouvrir **Navigateur** à côté de Conversations. La première ouverture télécharge 145,5 Mo depuis Kiara. Les ouvertures suivantes réutilisent le moteur installé sur votre compte Windows. Votre profil Chrome personnel reste séparé.

Choisissez la connexion dans le navigateur.

- **Directe (ce PC)** utilise la connexion Internet de votre poste.
- **WireGuard (serveur Kiara)** fait passer la navigation et la résolution des noms par le serveur. Le Bureau peut rester connecté en HTTPS via Cloudflare. Si le tunnel est indisponible, rétablissez-le ou choisissez vous-même la connexion directe.

Un changement de connexion ferme les onglets et interrompt le partage. Enregistrez d’abord les formulaires en cours.

Si la première ouverture indique que le tunnel est indisponible ou incompatible, vérifiez que **WireGuard (serveur Kiara)** reste sélectionné et rouvrez le navigateur. Si le message persiste, vérifiez la connexion au serveur. Pour conserver la sortie Internet du serveur, laissez le navigateur en mode WireGuard.

Pour demander à Kiara de lire la page active, choisissez **Autoriser Kiara**, puis envoyez votre demande dans Conversations. Kiara peut lire et faire défiler la page. Elle demande votre confirmation avant de cliquer, de remplir un champ, de naviguer ou de transmettre une capture au modèle. **Reprendre la main** coupe le partage. **Arrêter** ferme aussi le navigateur.

## Explorer ses fichiers

Depuis le Bureau, choisis **Mes fichiers**
dans la barre d’applications ou dans le lanceur (**Ctrl+Espace**). À gauche,
déplie les dossiers avec les chevrons. Sélectionne un dossier pour voir son contenu
à droite. Le chemin en haut de la fenêtre permet de remonter d’un niveau ou de
revenir à un dossier précédent. **Filtrer par nom** cherche dans le dossier ouvert.

Dans le Bureau Pilote, si le dossier **Exemple explorateur** est présent,
ouvre **Contrats** et essaie de retrouver **Lire-moi.txt** avec le filtre.

Utilise **Nouveau dossier** pour organiser ton espace et **Déposer un fichier**
pour y ajouter un fichier. Depuis sa ligne, tu peux le renommer, le déplacer ou le
mettre à la corbeille. Sélectionne **Corbeille** à gauche pour restaurer un fichier.
Le téléchargement est disponible après le contrôle antivirus. Un fichier bloqué
reste indisponible.

Pour un gros fichier, ouvre **Réglages → Connexion au serveur** dans le Bureau Windows.
Choisis **WireGuard · VPN**, clique sur **Automatique**, puis sur **Appliquer la connexion**.
Une fois connecté, retourne dans **Mes fichiers** et sélectionne le fichier entier.
Depuis la 4.0.80, le dépôt peut dépasser cinq minutes. En HTTPS, Cloudflare peut
refuser le fichier dès le début du transfert. Le quota personnel reste de 20 Gio.

[Plan de Mes fichiers et périmètre de recette](analyses/2026-12-06-plan-integration-fichiers-personnels-kiara.md)

## Retrouver les réglages

Ouvre **Réglages** depuis le menu de Kiara. Sous **Voix et dictée**, choisis
**Conversation vocale** ou **Dictée**. Kiara Windows ouvre le panneau dédié de
cet appareil. Tu peux aussi ouvrir les réglages de dictée depuis les options du
composeur. En cas de panne du portail, ouvre les réglages depuis Conversations
pour accéder à la connexion et aux commandes locales.

La cloche ouvre les notifications reçues. Pour modifier les alertes, ouvre
**Réglages → Notifications** ou choisis **Régler les notifications** dans la
boîte. Les traitements sont dans **Activité → Analyses**. **Accès rapide**
retrouve une rubrique, un projet ou un réglage par son nom.

Pour choisir les dossiers Thunderbird ou la fréquence, ouvre
**Réglages → Mails et Thunderbird**. Cette rubrique donne aussi accès à
l’installation de la liaison. Pour retrouver un compte rendu, ouvre **Réunions**
et filtre par projet.

## Prendre des notes dans Kiara

Ouvre **Notes**, choisis un carnet puis **Nouvelle note**. **Personnel** affiche
tes notes privées. Les projets auxquels tu as accès apparaissent dès qu’ils
contiennent une note. Pour écrire dans un projet qui n’a pas encore de carnet,
choisis **Choisir un autre projet…**. Depuis une fiche projet, utilise
**Ouvrir le carnet du projet**.

Le bouton d’enregistrement et son état sont à côté du titre. **Actions de la note**
donne accès à l’historique, à l’export du brouillon et à la copie vers un projet.
Dans une réunion, **Notes de séance** désigne la note associée à cette séance.

L’éditeur conserve les tableaux, les cases à cocher et la couleur du texte.
Colle une image avec **Ctrl+V** dans le document, y compris dans une note neuve.
Si l’envoi s’interrompt, rouvre la note sur le même appareil et choisis
**Reprendre le collage**. Pour partager une note personnelle, utilise **Copier
vers un projet**. Le projet reçoit une copie et l’original reste privé.

## Choisir son espace

Ouvrir **Mémoire et rappels** dans les options du composeur, puis choisir
**Personnel** ou un projet. Les souvenirs,
rappels et commandes concernent cet espace. Pour une demande dans le chat ou en
parlant, choisir le projet de la conversation avant l’envoi. Les données de deux
accès personnels restent séparées, même si leurs appareils appartiennent à la
même personne.

## Retenir, corriger ou oublier

Demander « Retiens que je préfère les réponses courtes » ou « Qu’as-tu retenu ? ».
Pour corriger ou oublier, désigner précisément le souvenir ; Kiara doit demander
une précision si plusieurs cibles conviennent. La confirmation suit
l’enregistrement, pas une simple promesse dans la réponse.

La rubrique **Souvenirs** permet aussi de consulter, modifier et oublier une
information directement. Pour appliquer une préférence à tous ses projets,
choisir **Personnel**, le type **Préférence**, puis cocher **Appliquer cette
préférence à tous mes projets**. Ce choix n’ouvre pas l’historique personnel aux
autres projets.

Oublier un souvenir ne supprime pas la discussion source ni les anciennes
sauvegardes chiffrées. Kiara masque les anciens passages correspondants dans son
contexte ; ce filtrage ne garantit pas l’effacement de toute paraphrase. Les
anciens fichiers de mémoire Hermes, s’il en existe, restent proposés à la
consultation pour une reprise manuelle.

## Créer une note en parlant

Ouvrir **Vocal** avec **Qwen local**, puis démarrer la conversation. Dans un
projet, demander « Crée une note avec ces points ». La note rejoint les documents
du projet.

Les commandes écrites et orales utilisent les mêmes données et droits. Une
opération déjà enregistrée ne peut pas être annulée simplement en raccrochant.
Les conversations écrites passent par Hermes ; le vocal utilise directement
Qwen local avec les commandes Kiara contrôlées.

## Programmer un rappel

Demander « Rappelle-moi demain à 18 heures de reprendre ce dossier » ou ouvrir
**Nouveau rappel**. Vérifier date, heure, fuseau et répétition :
une fois, chaque jour, chaque semaine ou du lundi au vendredi.

**Me rappeler** fonctionne sans modèle et sans projet obligatoire. Les rappels
à venir peuvent être modifiés ou annulés. Le serveur doit fonctionner pour
traiter l’échéance. Un rappel manqué est signalé une fois. Les répétitions suivent
le calendrier local et le fuseau choisi.

Les alertes se retrouvent dans **Notifications**. Leur ouverture affiche le
rappel et son heure prévue. Sur Android, l’option **Relever les alertes même
lorsque Kiara est fermée** active des relevés facultatifs, avec autorisation des
notifications. Android gère leur exécution, avec un intervalle minimal de quinze
minutes : une heure précise n’est pas garantie. Sans réseau, téléphone éteint ou
application forcée à l’arrêt, retrouver les événements à la prochaine connexion.

## Reprendre un projet

Choisir un projet dans **Mémoire et rappels** depuis les options du composeur. **Faire le point** retrouve ses
décisions confirmées, souvenirs, documents et discussions récentes.
Vérifier les sources et distinguer une décision confirmée d’une proposition.

## Joindre une image au vocal

Dans **Vocal**, utiliser **Choisir une image**, **Prendre une photo** sur Android
ou **Choisir une capture** sur Windows. Sur Windows, sélectionner une région du
bureau ; Échap annule la sélection. Vérifier la prévisualisation avant de poser
la prochaine question. **Retirer l’image** permet de poursuivre sans elle.

L’image est jointe à ce tour et conservée dans la discussion. Elle ne devient pas
automatiquement un souvenir. Raccrocher ou changer de conversation empêche une
ancienne capture de rejoindre la question suivante. Le modèle doit accepter les
images ; la reconnaissance visuelle peut allonger le temps de réponse.

## Essayer « Bonjour Kiara »

Dans les réglages vocaux, cocher **Attendre « Bonjour Kiara » sur cet appareil**.
La détection est locale et garde le microphone actif jusqu’à l’appel ou à l’arrêt.
Elle est distincte de la conversation. Après un appel, réactiver l’attente si
nécessaire. Le bouton de démarrage manuel reste disponible.

Cette fonction est **expérimentale**, désactivée initialement et limitée à
l’application visible. Le nom « Kiara » seul n’est pas la phrase prévue. Le
passage en arrière-plan arrête la détection ; l’activation Android verrouillé
n’est pas fournie. Les essais synthétiques ne remplacent pas une vérification
avec sa voix, son microphone et le bruit de la pièce.

## Planifier un projet

Ouvrir le planning depuis la fiche du projet. La barre d’actions donne **Fichier**
pour importer ou exporter un `.gan`, **Calendrier** pour la semaine type et les
fériés, **Historique** pour revenir sur une écriture, **Références** pour comparer
à un état enregistré et **Assistant** pour préparer une modification.

Un import ou une modification n’écrit rien avant **Appliquer** : l’**Aperçu du
planning** montre les dates avant et après, les tâches décalées et la révision.
Une révision périmée est refusée avec la révision attendue ; recharger l’écran
puis relire l’aperçu.

Choisir **Dates seules** pour ajuster les tâches rapprochées, ou **Complet**
pour reprendre aussi la hiérarchie, les jalons, les liens, les ressources, les
affectations et le calendrier. Vérifier l’aperçu avant d’appliquer. Le mode
**Nouveau planning** convient à un import dans un projet de travail vide.

**Transfert local** permet de rattacher un fichier édité hors ligne. Kiara
signale les conflits avant écriture. Pour remettre le planning à quelqu’un qui
travaille dans GanttProject, exporter le `.gan` de la révision voulue.
**Annuler la dernière modification** affiche l’aperçu de retour quand l’édition
est réversible. Une restauration d’un import complet passe par la sauvegarde.

Le guide pas à pas, avec un exercice complet sur projet fictif, est dans
[le guide du planning](agent/docs/gantt/guide-planning.md).

## Vérifications et limites

Les vérifications de la 4.0.8 sont documentées dans la
[bascule Windows et web privé](audits/2026-11-15-fusion-kiara/BASCULE.md).
Les essais de l’introduction des outils de l’assistant sont dans le
[rapport historique](maintenance/2026-10-25-assistant-integration/README.md).
Les essais physiques micro/caméra, veille et batterie Android restent à réaliser.
Les temps de réponse peuvent rester longs ; aucune amélioration générale de
latence n’est annoncée. Le [plan de suivi](analyses/plans/PLAN-INTEGRATION-ASSISTANT-KIARA.md)
conserve les compléments et validations encore nécessaires.
