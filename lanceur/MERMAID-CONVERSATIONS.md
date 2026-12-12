# Schémas Mermaid dans Conversations

Hermes peut appeler `fred_mermaid` pour dessiner un circuit, un organigramme ou un diagramme de processus demandé par la personne. Un schéma peut accompagner la réponse. Il reste associé à cette réponse quand on rouvre l’historique.

`conversation-diagrams.json` dans `KIARA_DATA_DIR` contient les chemins absolus `node`, `chromium` et `modules`. Pour préparer la version corrigée, copier les deux manifestes de [mermaid-runtime](mermaid-runtime/) dans un nouveau dossier de runtime puis y exécuter `npm ci`. Le verrou sélectionne Mermaid 12.4.1 et Playwright 1.62.1. Tester un schéma avec Chrome local avant de sélectionner ce nouveau `node_modules` dans le profil cible lors de la publication. Le lanceur charge cette configuration au démarrage. Le rendu fonctionne hors ligne avec un profil Chromium temporaire.

L’outil reçoit des étapes et des liens structurés. Kiara construit le diagramme Mermaid, enregistre le SVG sous l’accès demandeur et place une référence dans la réponse. Les réponses et leurs références suivent la récupération habituelle de Conversations. Dans les sources corrigées, la sauvegarde globale conserve également les SVG et leur propriétaire. Pour les anciennes archives, conserver séparément `conversation-diagrams.sqlite3` dans le même dossier de données.
