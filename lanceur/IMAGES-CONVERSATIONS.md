# Création d’images dans Conversations

Depuis Kiara 4.0.39, le bouton **Créer une image** s’affiche dans les conversations personnelles du client Windows et du portail privé quand le serveur annonce cette capacité. Les images sont rattachées à l’accès Kiara et à la conversation qui les a demandées. Depuis le bouton, on peut rouvrir l’aperçu ou télécharger le PNG.

Depuis la 4.0.72, la barre haute de Conversations réunit les trois onglets **Conversations**, **Correcteur** et **Créer une image**. La vue image propose un formulaire de réglages, un aperçu téléchargeable et l’historique de génération de la conversation personnelle sélectionnée. L’interface récupère les valeurs et choix autorisés auprès du serveur et accepte aussi le contrat de création d’image antérieur à ces réglages. Le rendu conserve une image par tâche dans la file sérialisée.

En production, `conversation-images.json` dans `KIARA_DATA_DIR` contient `{"comfy_port": 18190}`. La tâche Windows `Kiara-ComfyUI` démarre ComfyUI 0.47.0 (`8c0b9b2e2c908dc4c708eae46b65b08ee90a9d6a`) à l’ouverture de session, sur `127.0.0.1:18190`. Le runtime Windows utilise CPython 3.12.16 et PyTorch 2.10.0+cu128. Sur le poste Fred, la tâche exécute `python\pythonw.exe` avec `start-kiara.py` depuis `D:\Serveur IA\runtimes\comfyui-0.47.0`. Le script est archivé avec les preuves de la 4.0.39. Le pilote utilise sa propre instance sur le port 18189.

Le workflow corrigé Qwen Image 2.1 utilise `models/diffusion_models/qwen_image_2.1_int8_convrot.safetensors`, `models/text_encoders/qwen3vl_8b_int8_convrot.safetensors` et `models/vae/qwen_image_2.1_vae_bf16.safetensors`. Il produit par défaut un PNG de 512 × 512 avec 25 étapes Euler, CFG 1, ordonnanceur simple. Le moteur tourne en basse VRAM sur la RTX 4080, avec une réserve de 1,25 Gio et le VAE sur CPU. Les extensions, les accès externes et les métadonnées des PNG sont désactivés.

## Paramètres de génération

L’API `POST /v1/conversation-images` accepte, pour `action: "create"`, un objet facultatif `settings` en plus de `prompt` et `request`. Toute valeur absente reprend sa valeur par défaut. `list` et `create` renvoient `parameters` avec le modèle (`Qwen Image 2.1`), ses valeurs par défaut, les échantillonneurs et ordonnanceurs installés, ainsi que les choix de cache. Chaque tâche renvoie aussi ses `settings` normalisés et la `seed` réellement utilisée : `settings.seed` vaut `null` quand une graine aléatoire est demandée, tandis que `seed` contient l’entier effectif.

| Paramètre | Valeurs admises |
| --- | --- |
| `negative_prompt` | Texte de 0 à 1 200 caractères, sans octet NUL |
| `width`, `height` | Entiers de 256 à 2 048, multiples de 32, produit au plus 2 048 × 2 048 |
| `steps` | Entier de 1 à 100 |
| `cfg` | Nombre fini de 1 à 20 |
| `denoise` | Nombre fini de 0,05 à 1 |
| `seed` | `null` (aléatoire) ou entier de 0 à 4 294 967 295 |
| `sampler_name` | Liste native renvoyée par `/object_info/KSampler` |
| `scheduler` | Liste native renvoyée par `/object_info/KSampler` |
| `cache_device` | `auto`, `gpu`, `cpu`, `off` |
| `cache_dtype` | `default`, `int8`, `int4` |

La liste native reste la référence : elle est lue sur le moteur installé, puis reprise localement si le moteur ne répond pas. Les images carrées gardent le latent du texte encodeur ; les dimensions non carrées passent par `EmptyLatentImage` aux largeur et hauteur demandées. Le nœud `QwenImage21Cache` n’est ajouté que si l’emplacement ou la précision du cache diffèrent des valeurs par défaut. Le PNG est contrôlé à la largeur et à la hauteur exactes demandées, dans la limite de 20 Mio.

Le corps de requête reste limité à 8 192 octets : l’interface vérifie la taille avant l’envoi. Aucun workflow arbitraire n’est accepté. Rejouer la même `request` avec les mêmes réglages normalisés, la même conversation et le même prompt renvoie la tâche existante sans doubler la file ; toute différence est refusée.

## Version 4.0.73, historique et retour

La vue de création d’images est servie en production depuis la 4.0.72, publiée le 20 décembre 2026 à 19 h 53. La 4.0.73, publiée le même jour à 20 h 31, en corrige les sauts d’interface (commit `056f0e1`) : la barre de progression reste indéterminée et stable, sans interrogation superflue ni pourcentage fictif, et le bouton PNG ouvre le dialogue natif **Enregistrer sous** côté Windows, avec un repli par sélecteur de fichier et blob sur le portail ; l’annulation et l’erreur d’écriture sont gérées. Le fichier écrit en recette WebView2 faisait 1 496 octets pour un PNG 512 × 512 de SHA-256 `0EE480150129F6A02031E81388E0A3E36069EC2A815A7982554B2DF3345A3DE7`, identique à la source ; le dialogue lui-même n’était pas visible dans les captures. Le point de retour immédiat est la 4.0.72.

Les 17 tests d’image et les 39 tests d’intégration du stockage réussissent. Un rendu réel isolé en 2048 × 1024 à 4 étapes avait réussi avant la publication. Le premier rendu réel en production a depuis abouti : la base de production, lue en lecture seule, montre une tâche 4.0.72 terminée `ready`, avec un PNG 768 × 512 d’en-tête décodé, 25 étapes, CFG 1 et 632 231 octets.

Le retour s’appuie sur la 4.0.72, avec son canal et son installateur. Les données restent intactes. Les archives d’images dont un rendu dépasse 512 px de côté ou dont un PNG dépasse 2 Mio doivent être lues ou restaurées avec la 4.0.72 ou une version ultérieure : la limite antérieure était de 512 × 512 et de 2 Mio par PNG.

## Sauvegarde et conservation

Les paramètres sont conservés dans une colonne `settings` ajoutée de façon additive à `conversation-images.sqlite3` ; les tâches antérieures utilisent `{}` et reprennent les valeurs par défaut. La sauvegarde globale accepte les anciennes lignes à 10 champs comme les nouvelles à 11, le PNG restant le dernier champ exporté. Une base ancienne est migrée à la capture et à la restauration.

Pour ne pas dépasser la capacité de 400 Mio des médias de la sauvegarde chiffrée, une nouvelle image n’est mise en file que si le total stocké et les rendus en attente tiennent sous une limite d’admission de 280 Mio. Cette marge couvre le plafond de 300 Mio appliqué au JSON `conversation_media` de FREDBACKUP3, son conteneur et les paramètres. Chaque rendu en attente réserve le plafond encodé de son PNG selon ses dimensions (environ 1,4 Mio pour 512 × 512, jusqu’à 26,7 Mio pour le PNG de 20 Mio). Les médias historiques restent lisibles jusqu’à 400 Mio, et les images déjà présentes ne sont retirées que par les règles existantes de conservation (50 résultats par accès, 30 jours).

Depuis la production 4.0.71, les demandes explicites de création d’image saisies dans une conversation personnelle (par exemple « Génère-moi une image de chevalier médiéval sur sa monture ») alimentent la même file. Le composeur confirme la réception et **Créer une image** permet de suivre le rendu et de consulter le résultat.

La file et les PNG de Kiara sont stockés dans `conversation-images.sqlite3`, dans le dossier de données Kiara. Un seul rendu est transmis au moteur à la fois. Après une réponse réseau perdue, Kiara vérifie le travail déjà transmis avant de poursuivre. Kiara demande à ComfyUI de libérer la mémoire GPU à la fin de la file. La file conserve au plus 50 résultats terminés par accès. Le worker vérifie aussi la limite de 30 jours toutes les cinq minutes. Il retire le PNG de sortie ComfyUI après avoir retrouvé les mêmes octets dans le magasin Kiara. Pour un moteur lancé avec des chemins relatifs, renseigner la clé absolue `comfy_output_dir` dans `conversation-images.json`. Les fichiers anciens dont Kiara a déjà perdu toute trace exigent un inventaire distinct.

Dans les sources corrigées, la sauvegarde globale inclut les images et leur propriétaire. Une restauration conserve les résultats terminés et marque en échec les générations qui attendaient ou étaient en cours au moment de la capture. Pour les anciennes archives dépourvues de ces médias, conserver la copie séparée de `conversation-images.sqlite3`.

L’API de conversation de Kiara applique les droits existants sur les demandes et les PNG. Les paramètres de génération sont exposés par `parameters` ; les chemins de modèles et de workflow restent fixés dans les sources serveur.
