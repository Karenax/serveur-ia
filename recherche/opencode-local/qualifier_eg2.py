"""Vérifie le classement EG2 de données fictives par la passerelle HTTPS de Fred."""
import json
import math
from qualifier_bureau import client


def verify():
    profile = client.read_relay_profile()
    if profile.get("client_name", "").casefold() != "fred":
        raise ValueError("Profil Fred requis")
    remote = client.Remote(profile, endpoint=client.HTTPS_ENDPOINT)
    texts = ["Qui a approuvé la révision du devis de charpente ?",
             "Le devis révisé pour la charpente du projet a été approuvé par le responsable des travaux.",
             "Le potager contient des rangées de courges et de tomates."]
    try:
        body = {"model": "google/embeddinggemma-2", "input": texts, "dimensions": 768}
        with remote.open("/v1/embeddings", json.dumps(body).encode()) as response:
            data = sorted(json.load(response)["data"], key=lambda row: row["index"])
        assert [row["index"] for row in data] == [0, 1, 2]
        vectors = []
        for row in data:
            values = row["embedding"]
            assert len(values) == 768 and all(math.isfinite(v) for v in values)
            norm = math.sqrt(sum(v*v for v in values))
            vectors.append([v/norm for v in values])
        scores = [sum(a*b for a,b in zip(vectors[0], row)) for row in vectors[1:]]
        assert scores[0] > scores[1], scores
        print(f"EG2 HTTPS, 3 vecteurs de 768 valeurs. Passage attendu {scores[0]:.3f}, distracteur {scores[1]:.3f}.")
    finally:
        remote.close()


if __name__ == "__main__":
    verify()
