"""Protection DPAPI des brouillons de texte Notes et Markdown (Windows)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

from kiara_shared.file_lock import locked
from kiara_shared.history_store import atomic
from windows_note_image_recovery import Drafts, Scope, encoded


ROUTE = '/client/project-note-text'
KINDS = ('note', 'markdown')
MAX_TEXT = 13_500_000
MAX_PROTECTED = MAX_TEXT + 65_536
REVISION = re.compile(r'[0-9a-f]{32}')


class DraftConflict(ValueError):
    """The supplied local revision has been replaced by another editor."""


class TextDrafts(Drafts):
    kinds = KINDS

    def _text_path(self, scope, kind):
        if kind not in self.kinds:
            raise ValueError('Type de brouillon inconnu.')
        name = 'text-' + kind + '-' + hashlib.sha256(encoded(scope.parts)).hexdigest()[:32] + '.dpapi'
        return self._operator_directory(scope.operator_id) / name

    def _read_text(self, path, scope, kind):
        try:
            with path.open('rb') as stream:
                raw = stream.read(MAX_PROTECTED + 1)
        except FileNotFoundError:
            return None
        if not raw or len(raw) > MAX_PROTECTED:
            raise ValueError('Brouillon de texte local illisible.')
        plain = self.protect(raw, decrypt=True)
        header_size = int.from_bytes(plain[:4], 'big')
        end = 4 + header_size
        if not 0 < header_size <= 1024 or not 1 <= len(plain) - end <= MAX_TEXT:
            raise ValueError('Brouillon de texte local illisible.')
        header = json.loads(plain[4:end])
        expected = {'version': 1, 'device': self.device, 'scope': scope.parts, 'kind': kind}
        if not isinstance(header, dict) or any(header.get(key) != value for key, value in expected.items()):
            raise ValueError('Périmètre du brouillon local différent.')
        revision = header.get('revision')
        if not isinstance(revision, str) or not REVISION.fullmatch(revision):
            raise ValueError('Version du brouillon local illisible.')
        return revision, plain[end:]

    def read_text(self, scope, kind):
        with locked(self.session):
            self._check_operator(scope)
            return self._read_text(self._text_path(scope, kind), scope, kind)

    def save_text(self, scope, kind, expected_revision, document):
        path = self._text_path(scope, kind)
        if not isinstance(document, bytes) or not 1 <= len(document) <= MAX_TEXT:
            raise ValueError('Brouillon de texte local trop volumineux.')
        value = json.loads(document.decode('utf-8'))
        if not isinstance(value, dict) or type(value.get('format')) is not int or value['format'] != 1:
            raise ValueError('Format du brouillon de texte non reconnu.')
        self.validate_text(scope, kind, value)
        with locked(self.session):
            self._check_operator(scope)
            current = self._read_text(path, scope, kind)
            if current and current[1] == document:
                return current[0]
            if expected_revision != (current[0] if current else None):
                raise DraftConflict('Le brouillon a changé. Relisez sa version locale avant de réessayer.')
            revision = secrets.token_hex(16)
            header = encoded({'version': 1, 'device': self.device, 'scope': scope.parts, 'kind': kind,
                              'revision': revision})
            atomic(path, self.protect(len(header).to_bytes(4, 'big') + header + document))
            return revision

    def validate_text(self, scope, kind, value):
        if kind == 'note':
            if [value.get(field) for field in ('operator_id', 'project_id', 'note_id')] != scope.parts:
                raise PermissionError('Périmètre du brouillon de note différent.')
        elif not isinstance(value.get('text'), str) or not isinstance(value.get('base'), dict):
            raise ValueError('Brouillon Markdown illisible.')


def serve_request(handler, store, context, *, authorize=None):
    if context is None:
        return handler.reply(503, {'detail': 'Ouvrez Projets pour préparer le stockage du texte.'})
    operator_id, can_edit = context
    try:
        query = parse_qs(urlsplit(handler.path).query, strict_parsing=True, max_num_fields=4)
        if set(query) != {'operator', 'project', 'note', 'kind'} or any(len(values) != 1 for values in query.values()):
            raise ValueError()
        scope = Scope(query['operator'][0], query['project'][0], query['note'][0])
        kind = query['kind'][0]
        if kind not in store.kinds:
            raise ValueError()
    except ValueError:
        return handler.reply(400, {'detail': 'Contexte du brouillon texte invalide.'})
    if scope.operator_id != operator_id:
        return handler.reply(409, {'detail': 'La session Projets a changé.'})
    try:
        if authorize:
            authorize(scope)
        if handler.command == 'GET':
            record = store.read_text(scope, kind)
            if record is None:
                return handler.reply(404, {'detail': 'Aucun brouillon de texte local pour cette note.'})
            revision, document = record
            handler.send_response(200)
            handler.send_header('Content-Type', 'application/json; charset=utf-8')
            handler.send_header('Cache-Control', 'no-store')
            handler.send_header('X-Content-Type-Options', 'nosniff')
            handler.send_header('Content-Length', str(len(document)))
            handler.send_header('ETag', f'"{revision}"')
            handler.end_headers()
            handler.wfile.write(document)
            return
        if not can_edit:
            return handler.reply(403, {'detail': 'Cette session Projets est en lecture seule.'})
        match, new = handler.headers.get_all('If-Match', []), handler.headers.get_all('If-None-Match', [])
        if not match and new == ['*']:
            revision = None
        elif len(match) == 1 and not new and re.fullmatch(r'"[0-9a-f]{32}"', match[0]):
            revision = match[0][1:-1]
        else:
            return handler.reply(428, {'detail': 'La version locale du brouillon doit être fournie.'})
        lengths = handler.headers.get_all('Content-Length', [])
        if (len(lengths) != 1 or len(lengths[0]) > 9 or not re.fullmatch(r'[0-9]+', lengths[0])
                or handler.headers.get('Transfer-Encoding') or
                handler.headers.get_content_type() != 'application/json'):
            return handler.reply(400, {'detail': 'Transfert du brouillon de texte invalide.'})
        size = int(lengths[0])
        if not 1 <= size <= MAX_TEXT:
            return handler.reply(413, {'detail': 'Brouillon de texte trop volumineux.'})
        document = handler.rfile.read(size)
        if len(document) != size:
            return handler.reply(400, {'detail': 'Transfert du brouillon de texte interrompu.'})
        revision = store.save_text(scope, kind, revision, document)
        return handler.reply(200, {'revision': revision})
    except DraftConflict as error:
        return handler.reply(409, {'detail': str(error)})
    except PermissionError:
        return handler.reply(403, {'detail': 'Ce brouillon de texte est hors du périmètre de la session.'})
    except (ValueError, KeyError, TypeError, RecursionError):
        return handler.reply(400, {'detail': 'Le brouillon de texte local ne peut pas être traité.'})
    except OSError:
        return handler.reply(503, {'detail': 'Le stockage protégé du texte est indisponible.'})


def main(argv=None):
    parser = argparse.ArgumentParser(description='Exporter un brouillon du profil Windows actif.')
    parser.add_argument('kind', choices=KINDS)
    parser.add_argument('project')
    parser.add_argument('note')
    parser.add_argument('destination', type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        parser.error('La récupération DPAPI est disponible sous Windows.')
    from client import protect, read_relay_profile, relay_profile_path

    try:
        store = TextDrafts(relay_profile_path().parent, read_relay_profile(), protect)
        scope = store.recovery_scope(args.project, args.note)
        record = store.read_text(scope, args.kind)
        if record is None:
            parser.error('Aucun brouillon de texte local pour cette note.')
        if args.destination.suffix.lower() != '.json':
            parser.error('Choisissez un fichier de récupération JSON.')
        with args.destination.open('xb') as target:
            if target.write(record[1]) != len(record[1]):
                raise OSError('Export incomplet.')
            target.flush()
            os.fsync(target.fileno())
    except (OSError, ValueError, TypeError, KeyError):
        parser.error('La récupération du texte a échoué. Les brouillons locaux sont conservés.')
