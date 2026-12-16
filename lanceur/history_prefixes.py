"""Durable message prefixes alongside the reversible 4.0.65 history view."""

import json
import time

from kiara_shared.history_compat import join, split


SCHEMA = '''
CREATE TABLE IF NOT EXISTS history_prefixes (
    owner TEXT NOT NULL REFERENCES client_histories(owner) ON DELETE CASCADE,
    conversation TEXT NOT NULL,
    messages TEXT NOT NULL,
    PRIMARY KEY(owner,conversation)
);
CREATE TRIGGER IF NOT EXISTS history_prefixes_cleanup AFTER UPDATE OF history ON client_histories BEGIN
    DELETE FROM history_prefixes WHERE owner=new.owner AND conversation NOT IN (
        SELECT json_extract(value,'$.id') FROM json_each(new.history,'$.conversations')
    );
END;
'''


def encoded(value):
    return json.dumps(value, ensure_ascii=False)


def read(db, owner, raw):
    prefixes = {identity: json.loads(messages) for identity, messages in db.execute(
        'SELECT conversation,messages FROM history_prefixes WHERE owner=?', (owner,))}
    return join(json.loads(raw), prefixes)


def partition(history):
    view, prefixes = split(history)
    return encoded(view), {key: encoded(messages) for key, messages in prefixes.items()}


def replace(db, owner, prefixes):
    db.execute('DELETE FROM history_prefixes WHERE owner=?', (owner,))
    db.executemany('INSERT INTO history_prefixes VALUES(?,?,?)',
                   ((owner, identity, raw) for identity, raw in prefixes.items()))


def store(workspace, db, owner, history, previous, *, extended):
    raw, prefixes = partition(history) if extended else (encoded(history), None)
    old_size = len(previous['history'].encode()) if previous else 0
    new_size = len(raw.encode())
    if prefixes is not None:
        old_size += db.execute('SELECT COALESCE(SUM(length(CAST(messages AS BLOB))),0) FROM history_prefixes WHERE owner=?', (owner,)).fetchone()[0]
        new_size += sum(len(messages.encode()) for messages in prefixes.values())
    workspace.quota(db, owner, max(0, new_size - old_size))
    revision = (previous['revision'] if previous else 0) + 1
    db.execute('INSERT INTO client_histories VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET '
               'history=excluded.history,revision=excluded.revision,updated=excluded.updated',
               (owner, raw, revision, time.time()))
    if prefixes is not None:
        replace(db, owner, prefixes)
    return revision
