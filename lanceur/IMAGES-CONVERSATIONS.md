# Création d’images dans Conversations

Depuis Kiara 4.0.39, le bouton **Créer une image** s’affiche dans les conversations personnelles du client Windows et du portail privé quand le serveur annonce cette capacité. Les images sont rattachées à l’accès Kiara et à la conversation qui les a demandées. Depuis le bouton, on peut rouvrir l’aperçu ou télécharger le PNG.

En production, `conversation-images.json` dans `KIARA_DATA_DIR` contient `{"comfy_port": 18190}`. La tâche Windows `Kiara-ComfyUI` démarre ComfyUI 0.47.0 (`8c0b9b2e2c908dc4c708eae46b65b08ee90a9d6a`) à l’ouverture de session, sur `127.0.0.1:18190`. Le runtime Windows utilise CPython 3.12.16 et PyTorch 2.10.0+cu128. Sur le poste Fred, la tâche exécute `python\pythonw.exe` avec `start-kiara.py` depuis `D:\Kiara\runtimes\comfyui-0.47.0`. Le script est archivé avec les preuves de la 4.0.39. Le pilote utilise sa propre instance sur le port 18189.

Placer `v1-5-pruned-emaonly-fp16.safetensors` dans `models/checkpoints`. Son SHA-256 est `e9476a13728cd75d8279f6ec8bad753a66a1957ca375a1464dc63b37db6e3916`. Le workflow génère un PNG de 512 × 512 avec 40 étapes Euler. Le moteur tourne en basse VRAM sur la RTX 4080, avec une réserve de 1,25 Gio et le VAE sur CPU. Les extensions, les accès externes et les métadonnées des PNG sont désactivés.

La file et les PNG de Kiara sont stockés dans `conversation-images.sqlite3`, dans le dossier de données Kiara. Un seul rendu est transmis au moteur à la fois. Après une réponse réseau perdue, Kiara vérifie le travail déjà transmis avant de poursuivre. Kiara demande à ComfyUI de libérer la mémoire GPU à la fin de la file. Les 50 résultats récents par accès sont conservés et les résultats de plus de 30 jours sont purgés au prochain traitement de cet accès. Le dossier de sortie de ComfyUI est distinct de la base Kiara. En 4.0.39, la conservation de la base d’images lors d’une restauration nécessite une copie distincte de la sauvegarde Kiara.

L’API de conversation de Kiara applique les droits existants sur les demandes et les PNG. Les changements de modèle, workflow et résolution se font dans les sources serveur de l’intégration.
