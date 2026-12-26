"""Jeu de recette Workspace persistant uniquement pendant l'essai."""
from pathlib import Path
import secrets
import sys

sys.path.append(str(Path(__file__).resolve().parents[2] / "lanceur"))
from workspace import Denied, HISTORY_RESET_ID, Workspace
from assistant_commands import execute
from command_journal import request_key


class Corpus:
    def __init__(self, path):
        self.store = Workspace(path)
        self.owner = "recette-a"
        self.conversation = secrets.token_hex(16)
        self.source = None
        for owner, decision in [(self.owner, "ORME-714"), ("recette-b", "FRENE-509")]:
            project = self.store.action(owner, {"action": "project_create", "title": "Affaire de recette"})["id"]
            doc = {"project": project, "title": "REC-17", "text": "Décision en attente"}
            document = self.store.action(owner, {"action": "document_create", **doc})["id"]
            for revision, text in [(1, "Décision en revue"), (2, "Décision approuvée : " + decision)]:
                self.store.action(owner, {**doc, "action": "document_save", "id": document,
                                          "revision": revision, "text": text})
            if owner == self.owner:
                self.project = project

    def search(self, query):
        results = self.store.action(self.owner, {"action": "search", "project": self.project, "query": query})
        if results["sources"]:
            self.source = results["sources"][0]
        return results["sources"]

    def verify_history(self, question, answer):
        if self.source is None:
            raise RuntimeError("Aucune recherche Workspace")
        source_id = self.source["source_id"]
        rows = [{"role": "user", "content": question},
                {"role": "assistant", "content": answer + "\nSource Workspace : " + source_id}]
        self.store.action(self.owner, {"action": "conversation_save", "project": self.project,
                          "id": self.conversation, "title": "Recette", "messages": rows, "reset_id": HISTORY_RESET_ID})
        # Le client perd l'accusé après le commit. Il conserve la même clé au redémarrage.
        key = request_key()
        operation = {"operation": "memory_add", "category": "decision", "text": "Décision de recette ORME-714"}
        execute(self.store, self.owner, operation, project=self.project, request_key=key)
        reopened = Workspace(self.store.home)
        try:
            receipt = execute(reopened, self.owner, operation, project=self.project, request_key=key)
            decisions = execute(reopened, self.owner, {"operation": "memory_list"}, project=self.project)["memories"]
            if [entry["id"] for entry in decisions] != [receipt["id"]]:
                raise RuntimeError("Écriture perdue ou doublée après reprise")
            get = {"action": "conversation_get", "id": self.conversation}
            restored = reopened.action(self.owner, get)["messages"]
            saved_source = restored[-1]["content"].rsplit("\nSource Workspace : ", 1)[-1]
            lookup = {"action": "source_get", "source_id": saved_source}
            ref = reopened.action(self.owner, lookup)
            if restored != rows or saved_source != source_id or ref["revision"] != 3:
                raise RuntimeError("Tour ou révision perdus lors de la reprise")
            for other in ("recette-b", "recette-vide"):
                for action in (get, lookup, {"action": "search", "project": self.project, "query": "décision"}):
                    try:
                        reopened.action(other, action)
                    except Denied:
                        continue
                    raise RuntimeError("Lecture intercompte autorisée")
        finally:
            reopened.shutdown()
