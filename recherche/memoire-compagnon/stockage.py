"""Stockage du compagnon de mémoire — prototype autonome.

La vérité canonique reste le Workspace Kiara isolé (SQLite, souvenirs
personnels via memory_service). OpenViking 0.5.1 est utilisé en processus
local, avec une configuration explicite générée sous la racine du banc, comme
index vectoriel reconstructible. Aucune donnée réelle n'est lue ni écrite.

Chaque clé est indexée sous un fichier ``<clé>-<révision>.md``. Une table
annexe conserve le mapping clé -> souvenir, la révision indexée et la file de
rattrapage ; la recherche relit toujours le texte natif et ignore tout fichier
dont l'URI ne correspond plus à la révision courante.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

LAB = Path("D:/temp/kiara-compagnon-lab")
EMBED_BASE = "http://127.0.0.1:29361/v1"
EMBED_MODEL = "eg"
EMBED_DIM = 768
IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS compagnon_cles (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    memory TEXT NOT NULL,
    revision TEXT NOT NULL,
    uri TEXT NOT NULL DEFAULT '',
    a_indexer INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (owner, cle)
);
CREATE TABLE IF NOT EXISTS compagnon_fichiers (
    owner TEXT NOT NULL,
    cle TEXT NOT NULL,
    uri TEXT NOT NULL,
    PRIMARY KEY (owner, uri)
);
"""


class Stockage:
    def __init__(self, root: Path):
        self.root = self._racine(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = self.root / "ov.conf"
        self.data_dir = self.root / "ov-data"
        self._ecrire_config()
        self._loop = None
        self._service = None
        self._contextes = {}
        self._classes = None

        # Importer le lanceur et les modules partagés depuis le projet.
        projet = Path(__file__).resolve().parents[2]
        sys.path[:0] = [str(projet / "lanceur"), str(projet / "shared")]
        import workspace as workspace_module

        self._workspace_module = workspace_module
        self.workspace = workspace_module.Workspace(str(self.root / "home"))
        with self.workspace.db() as db:
            db.executescript(_SCHEMA)
        try:
            self.synchroniser()
        except Exception:
            pass

    # ------------------------------------------------------------------ outils

    @staticmethod
    def _racine(root):
        chemin = Path(root).expanduser().resolve()
        lab = LAB.resolve()
        try:
            chemin.relative_to(lab)
        except ValueError:
            raise ValueError("Racine hors de D:/temp/kiara-compagnon-lab.")
        return chemin

    @staticmethod
    def _owner(value):
        if not isinstance(value, str) or not IDENT.fullmatch(value):
            raise ValueError("Identifiant de propriétaire invalide.")
        return value

    @staticmethod
    def _cle(value):
        if not isinstance(value, str) or not IDENT.fullmatch(value):
            raise ValueError("Identifiant de clé invalide.")
        return value

    def _ecrire_config(self):
        config = {
            "storage": {
                "workspace": self.data_dir.as_posix(),
                "vectordb": {"name": "context", "backend": "local"},
                "agfs": {"backend": "local"},
            },
            "embedding": {
                "max_concurrent": 2,
                "max_retries": 1,
                "dense": {
                    "provider": "openai",
                    "api_key": "banc-local-isole",
                    "api_base": EMBED_BASE,
                    "model": EMBED_MODEL,
                    "dimension": EMBED_DIM,
                    "encoding_format": "float",
                    "input": "text",
                    "batch_size": 8,
                },
            },
            "retrieval": {"enable_intent": False},
            "vlm": {
                "provider": "openai",
                "api_key": "aucun-llm",
                "api_base": "http://127.0.0.1:1/v1",
                "model": "aucun-llm",
                "max_retries": 0,
                "timeout": 2.0,
            },
            "log": {"level": "ERROR", "output": (self.root / "ov.log").as_posix()},
        }
        self.config.write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")

    def _run(self, coroutine):
        if self._loop is None:
            raise RuntimeError("index OpenViking indisponible")
        return self._loop.run_until_complete(coroutine)

    def _ouvrir(self):
        if self._service is not None:
            return self._service
        try:
            os.environ["OPENVIKING_CONFIG_FILE"] = str(self.config)
            from openviking.service.core import OpenVikingService
            from openviking.server.identity import RequestContext, Role
            from openviking_cli.session.user_id import UserIdentifier

            self._loop = asyncio.new_event_loop()
            self._service = OpenVikingService(
                path=str(self.data_dir), user=UserIdentifier("default", "compagnon"))
            self._run(self._service.initialize())
            self._classes = (RequestContext, Role, UserIdentifier)
        except Exception:
            if self._loop is not None:
                self._loop.close()
            self._loop = None
            self._service = None
            return None
        return self._service

    def _contexte(self, owner):
        service = self._ouvrir()
        if service is None:
            return None
        contexte = self._contextes.get(owner)
        if contexte is None:
            request_context, role, user = self._classes
            contexte = request_context(user=user("default", owner), role=role.ROOT)
            try:
                self._run(service.initialize_user_directories(contexte))
            except Exception:
                pass
            self._contextes[owner] = contexte
        return contexte

    @staticmethod
    def _uri(owner, cle, revision):
        return f"viking://user/{owner}/memories/{cle}-{revision}.md"

    # ------------------------------------------------------------- écriture

    def ecrire(self, owner, cle, texte):
        o, c = self._owner(owner), self._cle(cle)
        if not isinstance(texte, str) or not texte.strip() or "\x00" in texte:
            raise ValueError("Texte invalide.")
        from memory_service import memories, mutate_memory

        with self.workspace.db() as db:
            row = db.execute(
                "SELECT memory FROM compagnon_cles WHERE owner=? AND cle=?", (o, c)
            ).fetchone()
            ancien = next(
                (m for m in memories(db, o, None) if row and m["id"] == row[0]), None)
            if ancien is None:
                resultat = mutate_memory(
                    self.workspace, db, o, None, "memory_add", {"text": texte})
            else:
                resultat = mutate_memory(
                    self.workspace, db, o, None, "memory_update",
                    {"id": ancien["id"], "revision": ancien["revision"], "text": texte})
            db.execute(
                "INSERT INTO compagnon_cles(owner,cle,memory,revision,uri,a_indexer)"
                " VALUES(?,?,?,?,'',1) ON CONFLICT(owner,cle) DO UPDATE SET"
                " memory=excluded.memory,revision=excluded.revision,"
                " uri='',a_indexer=1",
                (o, c, resultat["id"], resultat["revision"]))
        self._indexer(o, c)

    def oublier(self, owner, cle):
        o, c = self._owner(owner), self._cle(cle)
        from memory_service import memories, mutate_memory

        with self.workspace.db() as db:
            row = db.execute(
                "SELECT memory FROM compagnon_cles WHERE owner=? AND cle=?", (o, c)
            ).fetchone()
            if row is None:
                return
            ancien = next(
                (m for m in memories(db, o, None) if m["id"] == row[0]), None)
            if ancien is not None:
                mutate_memory(
                    self.workspace, db, o, None, "memory_forget",
                    {"id": ancien["id"], "revision": ancien["revision"]})
            db.execute("DELETE FROM compagnon_cles WHERE owner=? AND cle=?", (o, c))
            uris = [r[0] for r in db.execute(
                "SELECT uri FROM compagnon_fichiers WHERE owner=? AND cle=?", (o, c))]
        for uri in uris:
            self._retirer(o, uri)

    # --------------------------------------------------------------- lecture

    def lire(self, owner, cle):
        o, c = self._owner(owner), self._cle(cle)
        with self.workspace.db() as db:
            row = db.execute(
                "SELECT m.text FROM compagnon_cles c"
                " JOIN personal_memories m ON m.id=c.memory AND m.owner=c.owner"
                " WHERE c.owner=? AND c.cle=?", (o, c)).fetchone()
        return row[0] if row else None

    def chercher(self, owner, question):
        o = self._owner(owner)
        if not isinstance(question, str) or not question.strip():
            return []
        with self.workspace.db() as db:
            if db.execute(
                    "SELECT 1 FROM compagnon_cles WHERE owner=? LIMIT 1", (o,)).fetchone() is None:
                return []

        uris, panne = [], True
        service = self._ouvrir()
        contexte = self._contexte(o) if service is not None else None
        if service is not None and contexte is not None:
            try:
                resultat = self._run(service.search.find(
                    question, contexte,
                    target_uri=f"viking://user/{o}/memories", limit=15, level=[2]))
                uris = [item.uri for item in resultat.memories]
                panne = False
            except Exception:
                panne = True

        if panne or not uris:
            return self._chercher_mots(o, question)

        trouves, vus = [], set()
        with self.workspace.db() as db:
            for uri in uris:
                # Le fichier n'est retenu que s'il correspond à la révision courante.
                row = db.execute(
                    "SELECT c.cle, m.text FROM compagnon_cles c"
                    " JOIN personal_memories m ON m.id=c.memory AND m.owner=c.owner"
                    " WHERE c.owner=? AND c.uri=?", (o, uri)).fetchone()
                if row is None:
                    nom = uri.rsplit("/", 1)[-1]
                    if nom.endswith(".md"):
                        nom = nom[:-3]
                    if "-" in nom:
                        cle, revision = nom.rsplit("-", 1)
                        row = db.execute(
                            "SELECT c.cle, m.text FROM compagnon_cles c"
                            " JOIN personal_memories m ON m.id=c.memory AND m.owner=c.owner"
                            " WHERE c.owner=? AND c.cle=? AND c.revision=?",
                            (o, cle, revision)).fetchone()
                if row is None or row[0] in vus:
                    continue
                vus.add(row[0])
                trouves.append((row[0], row[1]))
                if len(trouves) >= 3:
                    break
        return trouves

    def _chercher_mots(self, owner, question):
        """Repli lexical local quand l'index vectoriel est indisponible."""
        mots = set(self._workspace_module.search_words(question, limit=None))
        trouves = []
        with self.workspace.db() as db:
            rows = db.execute(
                "SELECT c.cle, m.text FROM compagnon_cles c"
                " JOIN personal_memories m ON m.id=c.memory AND m.owner=c.owner"
                " WHERE c.owner=?", (owner,)).fetchall()
        for cle, texte in rows:
            score = len(mots & set(self._workspace_module.search_words(texte, limit=None)))
            if score:
                trouves.append((score, cle, texte))
        trouves.sort(key=lambda item: (-item[0], item[1]))
        return [(cle, texte) for _, cle, texte in trouves[:3]]

    # ------------------------------------------------------------- indexation

    def _indexer(self, owner, cle):
        with self.workspace.db() as db:
            row = db.execute(
                "SELECT memory, revision FROM compagnon_cles WHERE owner=? AND cle=?",
                (owner, cle)).fetchone()
            if row is None or not row[1]:
                return
            texte = db.execute(
                "SELECT text FROM personal_memories WHERE id=? AND owner=?",
                (row[0], owner)).fetchone()
        if texte is None:
            return

        service = self._ouvrir()
        contexte = self._contexte(owner) if service is not None else None
        if service is None or contexte is None:
            return

        uri = self._uri(owner, cle, row[1])
        try:
            self._run(service.fs.write(
                uri, f"# {cle}\n{texte[0]}\n", contexte,
                wait=True, processing_mode="vectors_only"))
        except Exception:
            return  # conserve la file de rattrapage (a_indexer=1)

        with self.workspace.db() as db:
            db.execute(
                "UPDATE compagnon_cles SET uri=?,a_indexer=0 WHERE owner=? AND cle=?",
                (uri, owner, cle))
            db.execute(
                "INSERT OR IGNORE INTO compagnon_fichiers(owner,cle,uri) VALUES(?,?,?)",
                (owner, cle, uri))
        self._nettoyer(owner, cle)

    def _nettoyer(self, owner, cle):
        with self.workspace.db() as db:
            row = db.execute(
                "SELECT uri FROM compagnon_cles WHERE owner=? AND cle=?",
                (owner, cle)).fetchone()
            courante = row[0] if row else ""
            uris = [r[0] for r in db.execute(
                "SELECT uri FROM compagnon_fichiers WHERE owner=? AND cle=?", (owner, cle))
                if r[0] != courante]
        for uri in uris:
            self._retirer(owner, uri)

    def _retirer(self, owner, uri):
        service = self._ouvrir()
        contexte = self._contexte(owner) if service is not None else None
        if service is None or contexte is None:
            return
        try:
            self._run(service.fs.rm(uri, contexte, wait=True))
        except Exception:
            return
        with self.workspace.db() as db:
            db.execute("DELETE FROM compagnon_fichiers WHERE owner=? AND uri=?",
                       (owner, uri))

    def synchroniser(self):
        with self.workspace.db() as db:
            a_indexer = db.execute(
                "SELECT owner, cle FROM compagnon_cles WHERE a_indexer=1").fetchall()
        for owner, cle in a_indexer:
            self._indexer(owner, cle)

        with self.workspace.db() as db:
            obsoletes = db.execute(
                "SELECT f.owner, f.uri FROM compagnon_fichiers f"
                " LEFT JOIN compagnon_cles c ON c.owner=f.owner AND c.cle=f.cle"
                " WHERE c.uri IS NULL OR c.uri<>f.uri").fetchall()
        for owner, uri in obsoletes:
            self._retirer(owner, uri)

    def fermer(self):
        if self._service is not None:
            try:
                self._run(self._service.close())
            except Exception:
                pass
        self._service = None
        if self._loop is not None:
            self._loop.close()
            self._loop = None
        self._contextes.clear()
