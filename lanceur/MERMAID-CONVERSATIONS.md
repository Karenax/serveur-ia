# Schémas Mermaid dans Conversations

Hermes peut appeler `fred_mermaid` pour dessiner un circuit, un organigramme ou un diagramme de processus demandé par la personne. Un schéma peut accompagner la réponse. Il reste associé à cette réponse quand on rouvre l’historique.

En production depuis Kiara 4.0.39, `conversation-diagrams.json` dans `KIARA_DATA_DIR` contient les chemins absolus `node`, `chromium` et `modules`. Ce dernier pointe vers le dossier `node_modules` avec Mermaid 11.15.0 et Playwright 1.62.1. Copier les deux manifestes de [`mermaid-runtime`](mermaid-runtime/) dans le dossier d’installation du runtime puis exécuter `npm ci` dans ce dossier. Le serveur Fred utilise `D:\Kiara\runtimes\mermaid-11.15.0\node_modules` et Chrome local. Le lanceur charge cette configuration au démarrage et Hermes expose alors l’outil. Le rendu fonctionne sans réseau avec un profil Chromium temporaire dans le dossier de données Kiara.

L’outil reçoit des étapes et des liens structurés. Kiara construit le diagramme Mermaid, enregistre le SVG sous l’accès demandeur et place une référence dans la réponse. Les réponses et leurs références suivent la récupération habituelle de Conversations. Pour conserver également les SVG lors d’une restauration 4.0.39, conserver séparément `conversation-diagrams.sqlite3` dans le même dossier de données.
