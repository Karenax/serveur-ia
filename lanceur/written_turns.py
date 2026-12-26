"""Resume text-only gateway turns using the authenticated account's saved conversation."""
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from server_state import generation
import time

from kiara_shared.history_store import is_agent_project_id
from kiara_shared.request_ids import validate_request_id
from workspace_types import Conflict, Denied


def validate_ids(request, conversation):
    validate_request_id(request)
    if not isinstance(conversation, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', conversation):
        raise ValueError('Identifiant de conversation invalide.')


def saved_thread(db, owner, conversation):
    row = db.execute("""SELECT c.value FROM client_histories h, json_each(h.history,'$.conversations') c
                        WHERE h.owner=? AND json_extract(c.value,'$.id')=?""", (owner, conversation)).fetchone()
    return json.loads(row[0]) if row else {}


def ensure_scope(workspace, owner, thread):
    project, document = thread.get('project_id'), thread.get('document_id')
    if is_agent_project_id(project):
        catalogue = workspace.agent_catalogue(owner) if workspace.agent_catalogue else {}
        if not any(row['id'] == project for row in catalogue.get('projects', [])):
            raise Denied('Projet indisponible.')
    with workspace.db() as db:
        if project and not is_agent_project_id(project):
            workspace.own(db, 'projects', project, owner)
        if document:
            workspace.own(db, 'documents', document, owner)


class WrittenTurns:
    def __init__(self, workspace):
        self.workspace = workspace
        self.path = Path(workspace.home) / 'reprises-ecrites.sqlite3'
        with self.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS gateway_written_turns(
                owner TEXT NOT NULL, conversation TEXT NOT NULL, request TEXT NOT NULL,
                parent TEXT, instance TEXT NOT NULL, state TEXT NOT NULL, result TEXT, updated REAL NOT NULL, generation TEXT NOT NULL,
                PRIMARY KEY(owner,request), UNIQUE(owner,conversation,parent))""")

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def begin(self, owner, conversation, request, parent, project, document):
        validate_ids(request, conversation)
        if parent is not None:
            validate_request_id(parent)
        with self.workspace.db() as workspace_db, self.db() as db:
            epoch = generation(self.workspace.home)['id']
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM gateway_written_turns WHERE generation!=?', (epoch,))
            db.execute('DELETE FROM gateway_written_turns WHERE updated<?', (time.time()-30*86400,))
            thread = saved_thread(workspace_db, owner, conversation)
            rows = thread.get('messages', [])
            if any(row.get('turn_id') == request and row['role'] == 'assistant'
                   and (row.get('content') or row.get('interrupted')) for row in rows):
                raise Conflict('Cette réponse figure déjà dans le fil.')
            if parent is not None:
                if rows and rows[-1].get('role') == 'assistant' and rows[-1].get('turn_id') == request:
                    rows = rows[:-1]
                prior = rows[-2] if len(rows) >= 2 else {}
                question = next((message for message in reversed(rows[:-2]) if message['role'] == 'user'), {})
                if any(item.get('kind') == 'personal' for item in question.get('attachments', [])):
                    raise Conflict('Les pièces personnelles nécessitent une nouvelle demande.')
                if (parent == request or prior.get('role') != 'assistant' or not prior.get('interrupted')
                        or prior.get('turn_id') != parent or rows[-1].get('role') != 'user'
                        or rows[-1].get('turn_id') != request or thread.get('project_id') != project
                        or thread.get('document_id') != document):
                    raise Conflict('Le fil sauvegardé ne contient plus cette réponse interrompue.')
                state = db.execute('SELECT state,instance,result,conversation FROM gateway_written_turns WHERE owner=? AND request=?',
                                   (owner, parent)).fetchone()
                if state and (state['conversation'] != conversation or state['state'] == 'completed' and state['result'] or
                              state['state'] == 'running' and state['instance'] == self.workspace.instance):
                    raise Conflict('Vérifiez la réponse précédente avant de la reprendre.')
            inserted = db.execute("""INSERT OR IGNORE INTO gateway_written_turns VALUES(?,?,?,?,?,'running',NULL,?,?)""",
                                  (owner, conversation, request, parent, self.workspace.instance, time.time(), epoch))
            if inserted.rowcount != 1:
                raise Conflict('Cette réponse a déjà été demandée. Rouvrez le fil.')

    def finish(self, owner, request, state, result):
        with self.db() as db:
            db.execute("""UPDATE gateway_written_turns SET state=?,result=?,updated=?
                          WHERE owner=? AND request=? AND instance=? AND state='running'""",
                       (state, result, time.time(), owner, request, self.workspace.instance))
            if result is not None:
                # The canonical history keeps the transcript. The recovery cache is bounded per account.
                db.execute('''UPDATE gateway_written_turns SET result=NULL
                              WHERE owner=? AND request IN (
                                SELECT request FROM (SELECT request, SUM(length(CAST(result AS BLOB))) OVER
                                  (ORDER BY updated DESC, request DESC) AS bytes
                                  FROM gateway_written_turns WHERE owner=? AND result IS NOT NULL)
                                WHERE bytes>8388608)''', (owner, owner))

    def reconcile(self, owner, request, conversation):
        validate_ids(request, conversation)
        value = {'request_id': request, 'conversation_id': conversation, 'status': 'unknown'}
        with self.workspace.db() as db:
            thread = saved_thread(db, owner, conversation)
        with self.db() as db:
            row = db.execute('SELECT * FROM gateway_written_turns WHERE owner=? AND conversation=? AND request=? AND generation=?',
                             (owner, conversation, request, generation(self.workspace.home)['id'])).fetchone()
        if not thread:
            return value
        ensure_scope(self.workspace, owner, thread)
        messages = [m for m in thread['messages'] if m.get('turn_id') == request]
        if not messages:
            return value
        if row:
            value['status'] = 'interrupted' if row['state'] == 'running' and row['instance'] != self.workspace.instance else row['state']
            if value['status'] == 'completed' and row['result'] and row['updated'] >= time.time()-30*86400 and not (thread.get('project_id') or thread.get('document_id')):
                return dict(value, **json.loads(row['result']))
            if value['status'] == 'running':
                return value
        answer = messages[-1]
        if answer['role'] == 'assistant' and answer['content'] and not answer.get('interrupted'):
            return dict(value, status='completed', text=answer['content'], reasoning_content=answer.get('reasoning_content',''))
        return dict(value, status='interrupted')
