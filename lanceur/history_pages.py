"""Revision-bound Conversations pages and incremental sync for the private clients."""

import hashlib
import json
import secrets
import time

from server_state import generation
from workspace_types import Conflict, Denied, HISTORY_RESET_ID
from history_prefixes import read as read_full_history


ROUTE = '/v1/history/pages'
PAGE_MESSAGES = 40
PAGE_BYTES = 512 * 1024
UPLOAD_BYTES = 65 * 1024 * 1024
TABLES = ('history_page_upload_parts', 'history_page_uploads', 'history_page_messages',
          'history_page_conversations', 'history_page_state')


def install(db):
    db.execute('''CREATE TABLE IF NOT EXISTS history_page_state (
        owner TEXT PRIMARY KEY REFERENCES client_histories(owner) ON DELETE CASCADE,
        revision INTEGER NOT NULL, updated REAL NOT NULL, current_id TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS history_page_conversations (
        owner TEXT NOT NULL REFERENCES history_page_state(owner) ON DELETE CASCADE,
        id TEXT NOT NULL, position INTEGER NOT NULL, details TEXT NOT NULL,
        fingerprint TEXT NOT NULL, message_count INTEGER NOT NULL, PRIMARY KEY(owner,id))''')
    db.execute('''CREATE TABLE IF NOT EXISTS history_page_messages (
        owner TEXT NOT NULL, conversation TEXT NOT NULL, position INTEGER NOT NULL,
        message TEXT NOT NULL, PRIMARY KEY(owner,conversation,position),
        FOREIGN KEY(owner,conversation) REFERENCES history_page_conversations(owner,id) ON DELETE CASCADE)''')
    db.execute('''CREATE TABLE IF NOT EXISTS history_page_uploads (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, expires REAL NOT NULL, manifest TEXT NOT NULL)''')
    db.execute('''CREATE TABLE IF NOT EXISTS history_page_upload_parts (
        upload TEXT NOT NULL REFERENCES history_page_uploads(id) ON DELETE CASCADE,
        position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(upload,position))''')


def fingerprint(conversation):
    return hashlib.sha256(json.dumps(conversation, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def refresh(db, owner):
    legacy = db.execute('SELECT revision,updated FROM client_histories WHERE owner=?', (owner,)).fetchone()
    if legacy is None:
        return None
    stored = db.execute('SELECT revision,updated,current_id FROM history_page_state WHERE owner=?', (owner,)).fetchone()
    if stored is not None and (stored['revision'], stored['updated']) == tuple(legacy):
        return stored
    history = read_full_history(db, owner, db.execute('SELECT history FROM client_histories WHERE owner=?', (owner,)).fetchone()[0])
    db.execute('INSERT INTO history_page_state VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET '
               'revision=excluded.revision,updated=excluded.updated,current_id=excluded.current_id',
               (owner, *legacy, history['currentId']))
    previous = {row['id']: (row['fingerprint'], row['position']) for row in db.execute(
        'SELECT id,fingerprint,position FROM history_page_conversations WHERE owner=?', (owner,))}
    for position, row in enumerate(history['conversations']):
        digest = fingerprint(row)
        old_digest, old_position = previous.pop(row['id'], (None, None))
        if digest == old_digest:
            if position != old_position:
                db.execute('UPDATE history_page_conversations SET position=? WHERE owner=? AND id=?',
                           (position, owner, row['id']))
            continue
        details = {key: value for key, value in row.items() if key != 'messages'}
        db.execute('DELETE FROM history_page_conversations WHERE owner=? AND id=?', (owner, row['id']))
        db.execute('INSERT INTO history_page_conversations VALUES(?,?,?,?,?,?)',
                   (owner, row['id'], position, json.dumps(details, ensure_ascii=False), digest, len(row['messages'])))
        db.executemany('INSERT INTO history_page_messages VALUES(?,?,?,?)',
                       ((owner, row['id'], index, json.dumps(message, ensure_ascii=False))
                        for index, message in enumerate(row['messages'])))
    db.executemany('DELETE FROM history_page_conversations WHERE owner=? AND id=?',
                   ((owner, identity) for identity in previous))
    return {'revision': legacy['revision'], 'updated': legacy['updated'], 'current_id': history['currentId']}


def dispatch(workspace, owner, value):
    if not isinstance(value, dict):
        raise ValueError('Demande d’historique invalide.')
    action = value.get('action')
    if action not in ('index', 'page', 'save', 'begin', 'part', 'commit'):
        raise ValueError('Action d’historique inconnue.')
    if workspace.maintenance:
        raise Denied('Serveur en maintenance ; copie locale conservée.')
    marker = generation(workspace.home)
    with workspace.db(owner) as db:
        install(db)
        state = refresh(db, owner)
        revision = state['revision'] if state else 0
        if action == 'index':
            rows = db.execute('SELECT details,fingerprint,message_count FROM history_page_conversations '
                              'WHERE owner=? ORDER BY position', (owner,))
            return {'revision': revision, 'reset_id': HISTORY_RESET_ID, 'generation': marker['id'],
                    'restored': marker['restored'], 'currentId': state['current_id'] if state else None,
                    'conversations': [{'details': json.loads(row['details']), 'hash': row['fingerprint'],
                                       'count': row['message_count']} for row in rows]}
        if type(value.get('revision')) is not int or value['revision'] != revision or value.get('generation') != marker['id']:
            raise Conflict('Historique modifié sur le serveur. Rechargez les conversations avant de réessayer.')
        if action == 'page':
            return read_page(db, owner, value)
        if action in ('begin', 'part', 'commit'):
            value = upload(db, owner, value, action)
            if action != 'commit':
                return value
        history = apply_changes(db, owner, value)
    return workspace.history_write(owner, {'history': history, 'revision': revision,
                                           'reset_id': value.get('reset_id'), 'generation': marker['id']},extended=True)


def read_page(db, owner, value):
    identity, offset = value.get('id'), value.get('offset')
    if not isinstance(identity, str) or type(offset) is not int or offset < 0:
        raise ValueError('Page de conversation invalide.')
    row = db.execute('SELECT message_count FROM history_page_conversations WHERE owner=? AND id=?', (owner, identity)).fetchone()
    if row is None:
        raise Denied('Conversation indisponible.')
    if offset > row['message_count']:
        raise ValueError('Page de conversation invalide.')
    messages = []
    size = 0
    for record in db.execute('SELECT message FROM history_page_messages WHERE owner=? AND conversation=? AND position>=? '
                             'ORDER BY position LIMIT ?', (owner, identity, offset, PAGE_MESSAGES)):
        raw = record['message']
        size += len(raw.encode())
        if messages and size > PAGE_BYTES:
            break
        messages.append(json.loads(raw))
    following = offset + len(messages)
    return {'messages': messages, 'next': following if following < row['message_count'] else None}


def apply_changes(db, owner, value):
    order, changed = value.get('order'), value.get('changed')
    if (not isinstance(order, list) or not 1 <= len(order) <= 200
            or any(not isinstance(item, str) or not 1 <= len(item) <= 80 for item in order)
            or len(set(order)) != len(order) or not isinstance(changed, dict) or set(changed) - set(order)):
        raise ValueError('Liste de conversations invalide.')
    rows = {row['id']: row['details'] for row in db.execute(
        'SELECT id,details FROM history_page_conversations WHERE owner=?', (owner,))}
    history = []
    for identity in order:
        if identity in changed:
            row = changed[identity]
            if not isinstance(row, dict) or row.get('id') != identity:
                raise ValueError('Conversation modifiée invalide.')
            history.append(row)
        elif identity in rows:
            messages = db.execute('SELECT message FROM history_page_messages WHERE owner=? AND conversation=? ORDER BY position',
                                  (owner, identity))
            history.append({**json.loads(rows[identity]), 'messages': [json.loads(row[0]) for row in messages]})
        else:
            raise ValueError('Conversation manquante dans la synchronisation.')
    return {'currentId': value.get('currentId'), 'conversations': history}


def upload(db, owner, value, action):
    now = time.time()
    db.execute('DELETE FROM history_page_uploads WHERE expires<?', (now,))
    if action == 'begin':
        parts = value.get('parts')
        manifest = {key: value.get(key) for key in ('order', 'currentId', 'revision', 'generation', 'reset_id')}
        manifest['parts'] = parts
        raw = json.dumps(manifest, ensure_ascii=False)
        if type(parts) is not int or not 1 <= parts <= 1200 or len(raw.encode()) > 60_000:
            raise ValueError('Transfert d’historique invalide.')
        if db.execute('SELECT COUNT(*) FROM history_page_uploads WHERE owner=?', (owner,)).fetchone()[0] >= 2:
            raise Conflict('Un transfert d’historique est déjà en cours. Réessayez après sa fin.')
        identity = secrets.token_hex(16)
        db.execute('INSERT INTO history_page_uploads VALUES(?,?,?,?)', (identity, owner, now + 300, raw))
        return {'upload': identity}
    identity = value.get('upload')
    if not isinstance(identity, str) or len(identity) != 32:
        raise ValueError('Identifiant de transfert invalide.')
    row = db.execute('SELECT manifest FROM history_page_uploads WHERE id=? AND owner=?', (identity, owner)).fetchone()
    if row is None:
        raise Conflict('Transfert d’historique expiré. Réessayez la synchronisation.')
    manifest = json.loads(row['manifest'])
    if any(value[key] != manifest[key] for key in ('revision', 'generation')):
        raise Conflict('L’historique a changé pendant le transfert.')
    if action == 'part':
        position, fragment = value.get('position'), value.get('fragment')
        if type(position) is not int or not 0 <= position < manifest['parts'] or not isinstance(fragment, str) or not fragment:
            raise ValueError('Fragment d’historique invalide.')
        size = len(fragment.encode())
        previous = db.execute('SELECT payload FROM history_page_upload_parts WHERE upload=? AND position=?',
                              (identity, position)).fetchone()
        if previous is not None:
            if previous[0] != fragment:
                raise Conflict('Ce fragment a déjà été enregistré avec un contenu différent.')
            return {'received': position}
        total, own = db.execute('SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0), '
                               'COALESCE(SUM(CASE WHEN upload=? THEN length(CAST(payload AS BLOB)) ELSE 0 END),0) '
                               'FROM history_page_upload_parts', (identity,)).fetchone()
        if size > PAGE_BYTES or own + size > UPLOAD_BYTES or total + size > 128 * 1024 * 1024:
            raise ValueError('Capacité de transfert des historiques atteinte.')
        db.execute('INSERT INTO history_page_upload_parts VALUES(?,?,?)', (identity, position, fragment))
        db.execute('UPDATE history_page_uploads SET expires=? WHERE id=?', (now + 300, identity))
        return {'received': position}
    rows = db.execute('SELECT payload FROM history_page_upload_parts WHERE upload=? ORDER BY position', (identity,)).fetchall()
    if len(rows) != manifest['parts']:
        raise Conflict('Le transfert d’historique est incomplet.')
    manifest['changed'] = json.loads(''.join(row[0] for row in rows))
    db.execute('DELETE FROM history_page_uploads WHERE id=?', (identity,))
    return manifest
