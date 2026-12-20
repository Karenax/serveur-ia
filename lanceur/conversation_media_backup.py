"""Portable conversation media. Restore data through the application's own schemas."""
import base64
from contextlib import closing
import json
import math
import sqlite3
import struct
from uuid import UUID
import xml.etree.ElementTree as ET

from conversation_diagrams import DIAGRAM_SCHEMA
from conversation_images import (IMAGE_SCHEMA, MEDIA_BUDGET, PNG_LIMIT, encode_settings,
                                 migrate_schema, normalize_settings)


def _finite_timestamp(value):
    """Real column value: no OverflowError on huge ints, no NaN/inf."""
    if type(value) is float:
        return math.isfinite(value)
    return type(value) is int and abs(value) <= 2**53


STORES = {
    'images': ('conversation-images.sqlite3', 'image_jobs', IMAGE_SCHEMA,
               'id,owner,conversation,request,prompt,seed,created,started,state,settings,png'),
    'diagrams': ('conversation-diagrams.sqlite3', 'diagrams', DIAGRAM_SCHEMA, 'id,owner,title,alt,svg'),
}
MAX_MEDIA_BYTES = MEDIA_BUDGET  # Overall encrypted-backup format limit.


def _validate_row(kind, row, owners):
    if not isinstance(row, list) or len(row) < 2 or row[1] not in owners:
        raise ValueError('Média de conversation sans propriétaire valide.')
    if kind == 'images':
        # Older archives carry the ten original columns; settings was added after.
        if len(row) == 10:
            row = [*row[:9], '{}', row[9]]
        if len(row) != 11:
            raise ValueError('Média de conversation invalide.')
    elif len(row) != 5:
        raise ValueError('Média de conversation invalide.')
    identity = UUID(row[0])
    limit = PNG_LIMIT if kind == 'images' else 256 * 1024
    if isinstance(row[-1], str) and len(row[-1]) > 4 * ((limit + 2) // 3):
        raise ValueError('Média de conversation trop volumineux.')
    data = base64.b64decode(row[-1], validate=True) if isinstance(row[-1], str) else None
    if kind == 'images':
        _, _, conversation, request, prompt, seed, created, started, state, settings, encoded = row
        if (str(identity) != row[0] or str(UUID(request)) != request
                or not isinstance(conversation, str) or not 1 <= len(conversation) <= 80
                or not isinstance(prompt, str) or not 1 <= len(prompt) <= 1200
                or '\0' in prompt
                or type(seed) is not int or not 0 <= seed < 2**32
                or not _finite_timestamp(created) or not (started is None or _finite_timestamp(started))
                or state not in ('ready', 'failed', 'queued', 'running')
                or (encoded is not None) != (state == 'ready')):
            raise ValueError('Demande de génération sauvegardée invalide.')
        try:
            raw = json.loads(settings) if isinstance(settings, str) else None
        except ValueError as error:
            raise ValueError('Réglages de génération sauvegardés invalides.') from error
        if not isinstance(raw, dict):
            raise ValueError('Réglages de génération sauvegardés invalides.')
        try:
            settings = normalize_settings(raw)
        except ValueError as error:
            raise ValueError('Réglages de génération sauvegardés invalides.') from error
        # The effective seed column is authoritative; a fixed seed must match it.
        if settings['seed'] is not None and settings['seed'] != seed:
            raise ValueError('Graine de génération sauvegardée incohérente.')
        if state == 'ready' and (not data or not 33 <= len(data) <= PNG_LIMIT
                or data[:8] != b'\x89PNG\r\n\x1a\n' or data[12:16] != b'IHDR'
                or struct.unpack('>II', data[16:24]) != (settings['width'], settings['height'])):
            raise ValueError('Image PNG sauvegardée invalide.')
        # Keep an old row's empty settings marker; readers apply the defaults.
        return [*row[:9], encode_settings(settings) if raw else '{}', data]
    if (identity.hex != row[0] or not all(isinstance(s, str) for s in row[2:4])
            or not data or len(data) > 256 * 1024 or not data.startswith(b'<svg ')
            or b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper()):
        raise ValueError('Schéma SVG sauvegardé invalide.')
    root = ET.fromstring(data)
    if root.tag.rsplit('}', 1)[-1] != 'svg':
        raise ValueError('Schéma SVG sauvegardé invalide.')
    for node in root.iter():
        if node.tag.rsplit('}', 1)[-1].lower() in {'script','foreignobject','image','a','iframe','object','embed'}:
            raise ValueError('Élément du schéma SVG invalide.')
        for name, value in node.attrib.items():
            attr = name.rsplit('}', 1)[-1].lower()
            if attr.startswith('on') or (attr == 'href' and not value.startswith('#')):
                raise ValueError('Attribut du schéma SVG invalide.')
    return [*row[:-1], data]


def validated_rows(snapshot, owners):
    if not isinstance(snapshot, dict) or set(snapshot) != set(STORES):
        raise ValueError('Inventaire des médias de conversation invalide.')
    for kind, rows in snapshot.items():
        if not isinstance(rows, list):
            raise ValueError('Inventaire des médias de conversation invalide.')
        ids, requests = set(), set()
        for row in rows:
            try:
                values = _validate_row(kind, row, owners)
            except (TypeError, AttributeError, ET.ParseError) as error:
                raise ValueError('Média de conversation invalide.') from error
            if values[0] in ids or (kind == 'images' and (values[1], values[3]) in requests):
                raise ValueError('Média de conversation dupliqué.')
            ids.add(values[0])
            if kind == 'images':
                requests.add((values[1], values[3]))
            yield kind, values


def _capture_columns(db, table, columns):
    available = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
    # An old database has no settings column yet; read it as the default object.
    return columns.replace('settings', "'{}'") if 'settings' not in available else columns


def capture(home, owners):
    result = {kind: [] for kind in STORES}
    encoded_bytes = 0
    for kind, (name, table, _, columns) in STORES.items():
        path = home / name
        if not path.exists():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
            selected = _capture_columns(db, table, columns)
            for *fields, raw in db.execute(f'SELECT {selected} FROM {table} ORDER BY id'):
                encoded_bytes += 4 * ((len(raw or b'') + 2) // 3)
                if encoded_bytes > MAX_MEDIA_BYTES:
                    raise ValueError('Les médias dépassent la capacité de la sauvegarde globale.')
                result[kind].append([*fields, base64.b64encode(raw).decode('ascii') if raw is not None else None])
    for _ in validated_rows(result, owners):
        pass
    return result


def restore(home, snapshot, owners):
    # Validate all rows before replacing either store. The global recovery journal
    # covers interruptions between commits. Jobs in flight are never resubmitted.
    for _ in validated_rows(snapshot, owners):
        pass
    for kind, (name, table, schema, columns) in STORES.items():
        path = home / name
        if not snapshot[kind] and not path.exists():
            continue
        placeholders = ','.join('?' for _ in columns.split(','))
        with closing(sqlite3.connect(path, timeout=15)) as db, db:
            migrate_schema(db) if kind == 'images' else db.executescript(schema)
            db.execute('BEGIN IMMEDIATE')
            db.execute(f'DELETE FROM {table}')
            for row in snapshot[kind]:
                values = _validate_row(kind, row, owners)
                if kind == 'images' and values[8] in ('queued', 'running'):
                    values[8] = 'failed'
                db.execute(f'INSERT INTO {table} ({columns}) VALUES ({placeholders})', values)
