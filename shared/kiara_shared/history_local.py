"""Encrypted overflow and a recoverable mirror for older desktop versions."""

import base64
import hashlib
import json
import secrets
from pathlib import Path

from . import history_store as legacy_store
from .history_compat import join, split


def prefix_path(path):
    return Path(path).with_suffix('.prefixes.dpapi')


def _save(path, protect, value):
    raw = protect(json.dumps(value, ensure_ascii=False).encode())
    legacy_store.atomic(prefix_path(path), raw)
    return raw


def read(path, protect):
    with legacy_store.LOCK, legacy_store.locked(path):
        legacy = legacy_store.read(path, protect)
        try:
            with prefix_path(path).open('rb') as stream:
                raw = stream.read(2 * legacy_store.EXTENDED_HISTORY_BYTES + 1)
        except FileNotFoundError:
            return {**legacy, 'legacy': legacy}
        try:
            if len(raw) > 2 * legacy_store.EXTENDED_HISTORY_BYTES:
                raise ValueError('Préfixes trop volumineux.')
            value = json.loads(protect(raw, decrypt=True))
            prefixes = value['prefixes']
            if not isinstance(prefixes, dict) or any(not isinstance(rows, list) for rows in prefixes.values()):
                raise ValueError('Préfixes invalides.')
            if 'pending' in value:
                mirror = base64.b64decode(value['pending'], validate=True)
                expected = hashlib.sha256(mirror).hexdigest()
                if legacy['revision'] == value['previous']:
                    legacy_store.atomic(path, mirror)
                    legacy = legacy_store.read(path, protect)
                if legacy['revision'] != expected:
                    raise legacy_store.HistoryConflict('Historique modifié pendant une reprise locale. Les deux fichiers chiffrés sont conservés.')
                raw = _save(path, protect, {'prefixes': prefixes})
            if prefixes and legacy['history'] is None:
                raise ValueError('Copie de compatibilité absente.')
            full = join(legacy['history'], prefixes)
            if full is not None:
                legacy_store.validate(full, extended=True)
        except legacy_store.HistoryConflict:
            raise
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise legacy_store.HistoryError('Préfixes de conversation illisibles. Les fichiers chiffrés sont conservés.') from error
        revision = hashlib.sha256(legacy['revision'].encode() + raw).hexdigest() if full is not None and prefixes else legacy['revision']
        return {'history': full, 'revision': revision, 'legacy': legacy}


def write(path, protect, value, revision):
    value = legacy_store.validate(value, extended=True)
    with legacy_store.LOCK, legacy_store.locked(path):
        current = read(path, protect)
        if revision != current['revision']:
            raise legacy_store.HistoryConflict('Historique modifié par une autre fenêtre. Exportez votre travail puis rechargez le client.')
        view, prefixes = split(value)
        if not prefixes and not prefix_path(path).exists():
            saved = legacy_store.write(path, protect, view, current['legacy']['revision'])
            return {**saved, 'legacy': {'history': view, 'revision': saved['revision']}}
        mirror = protect(json.dumps(legacy_store.validate(view), ensure_ascii=False).encode())
        _save(path, protect, {'prefixes': prefixes, 'previous': current['legacy']['revision'],
                             'pending': base64.b64encode(mirror).decode('ascii')})
        legacy_store.atomic(path, mirror)
        return {'saved': True, **read(path, protect)}


def recover(path, protect, value):
    path = Path(path)
    value = legacy_store.validate(value, extended=True)
    with legacy_store.LOCK, legacy_store.locked(path):
        try:
            read(path, protect)
        except legacy_store.HistoryError:
            pass
        else:
            raise legacy_store.HistoryError('L’historique est lisible. Rechargez le client pour éviter de l’écraser.')
        backup = path.with_name(path.stem + '.unreadable-' + secrets.token_hex(6) + path.suffix)
        protected_prefixes = prefix_path(path)
        if protected_prefixes.exists():
            legacy_store.atomic(prefix_path(backup), protected_prefixes.read_bytes())
        if path.exists():
            legacy_store.atomic(backup, path.read_bytes())
        view, prefixes = split(value)
        if protected_prefixes.exists() or prefixes:
            _save(path, protect, {'prefixes': prefixes})
        mirror = protect(json.dumps(legacy_store.validate(view), ensure_ascii=False).encode())
        legacy_store.atomic(path, mirror)
        return {'saved': True, 'revision': read(path, protect)['revision'], 'backup': backup.name}
