"""Short-lived protected results and durable request identities for safe retries."""
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from contextlib import closing, contextmanager


class Receipts:
    def __init__(self, path, protect):
        self.path = Path(path)
        self.protect = protect
        with self.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS turns (request TEXT PRIMARY KEY, conversation TEXT NOT NULL, "
                       "fingerprint TEXT NOT NULL, state TEXT NOT NULL, updated REAL NOT NULL, result BLOB)")
            db.execute("UPDATE turns SET state='interrupted' WHERE state='running'")
            self.prune(db)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            yield db

    def prune(self, db):
        # After recovery expires keep only the request identity, so a delayed retry
        # cannot repeat an approved action. The transcript belongs to Workspace.
        db.execute("UPDATE turns SET result=NULL WHERE updated < ? AND result IS NOT NULL", (time.time() - 86400,))

    def begin(self, body):
        request = body["turn_id"]
        semantic = {k: v for k, v in body.items() if k != "history_revision"}
        digest = hashlib.sha256(json.dumps(semantic, sort_keys=True).encode()).hexdigest()
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            self.prune(db)
            row = db.execute("SELECT fingerprint FROM turns WHERE request=?", (request,)).fetchone()
            if row:
                if row[0] != digest:
                    raise ValueError("Cette demande appartient déjà à un autre tour.")
                return False
            db.execute("INSERT INTO turns VALUES(?,?,?,'running',?,NULL)",
                       (request, body["conversation_id"], digest, time.time()))
        return True

    def finish(self, request, state, result=None):
        blob = self.protect(json.dumps(result, ensure_ascii=False).encode()) if result is not None else None
        with self.db() as db:
            db.execute("UPDATE turns SET state=?,result=?,updated=? WHERE request=? AND state='running'",
                       (state, blob, time.time(), request))

    def lookup(self, request, conversation):
        with self.db() as db:
            row = db.execute("SELECT state,result,updated FROM turns WHERE request=? AND conversation=?",
                             (request, conversation)).fetchone()
        if not row:
            return None
        state, blob, updated = row
        result = json.loads(self.protect(blob, decrypt=True)) if blob and updated >= time.time() - 86400 else {}
        if state == "completed" and not result:
            state = "unavailable"
        return {"request_id": request, "conversation_id": conversation, "status": state, **result}
