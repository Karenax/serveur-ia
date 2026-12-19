# Intégration EG2

Le moteur de production est EG2 derrière `KnowledgeMemoryPort`. Les passages des sources classées sont vectorisés par l’encodeur EG2 local `google/embeddinggemma-2` (768 dimensions), servi par le relais Kiara sur `/v1/embeddings` ; l’endpoint est configurable et vide par défaut. SQLite conserve les passages, leurs vecteurs et leur provenance. Le LLM de génération reçoit ensuite les passages sélectionnés et cite les références P/V. Voir [moteur](20_EG2_ENGINE.md).
