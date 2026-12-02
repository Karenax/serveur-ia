"""Prototype de reprise locale des images en attente sous Windows."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import zipfile

from kiara_shared.file_lock import locked
from kiara_shared.history_store import atomic
from kiara_shared.profiles import validate_profile


MEDIA = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp'}
MAX_IMAGE = 25 * 1024**2
MAX_HEADER = 2_100_000
MAX_PROTECTED = MAX_IMAGE + MAX_HEADER + 65536
KEY = re.compile(r'[A-Za-z0-9_.:@-]{1,128}')


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


@dataclass(frozen=True)
class Scope:
    operator_id: str
    project_id: str
    note_id: str

    def __post_init__(self):
        if not all(isinstance(part, str) and KEY.fullmatch(part) for part in self.parts):
            raise ValueError('Contexte du collage invalide.')

    @property
    def parts(self):
        return [self.operator_id, self.project_id, self.note_id]


class Drafts:
    """A local writer receives the operator from an authenticated Agent session."""

    def __init__(self, state_root, profile, protect):
        validate_profile(profile)
        device_id = profile['token'].split('_', 2)[1]
        issuer = profile['wireguard']['server_public_key']
        self.device = hashlib.sha256(encoded([issuer, device_id])).hexdigest()
        self.directory = Path(state_root) / 'note-images-v1' / self.device[:32]
        self.session = self.directory / 'operator.dpapi'
        self.protect = protect

    def bind_authenticated_operator(self, operator_id, projects=None):
        # Only the relay's authenticated Agent session may call this entry point.
        Scope(operator_id, 'personal', 'new')
        if projects is not None:
            if not isinstance(projects, list) or len(projects) > 1000:
                raise ValueError('Portée des projets locale invalide.')
            for project_id in projects:
                Scope(operator_id, project_id, 'new')
        state = {'device': self.device, 'operator': operator_id, 'projects': projects}
        with locked(self.session):
            atomic(self.session, self.protect(encoded(state)))

    def _active_context(self):
        with self.session.open('rb') as stream:
            raw = stream.read(160_001)
        if len(raw) > 160_000:
            raise ValueError('Contexte local des collages illisible.')
        state = json.loads(self.protect(raw, decrypt=True))
        if not isinstance(state, dict) or state.get('device') != self.device:
            raise ValueError('Profil local des collages différent.')
        return Scope(state.get('operator'), 'personal', 'new').operator_id, state.get('projects')

    def _operator_directory(self, operator_id):
        return self.directory / ('op-' + hashlib.sha256(encoded(operator_id)).hexdigest()[:32])

    def _filename(self, scope):
        return self._operator_directory(scope.operator_id) / ('image-' + hashlib.sha256(encoded(scope.parts)).hexdigest()[:32] + '.dpapi')

    def _record(self, path, operator):
        with path.open('rb') as stream:
            protected = stream.read(MAX_PROTECTED + 1)
        if len(protected) > MAX_PROTECTED:
            raise ValueError('Collage local trop volumineux.')
        raw = self.protect(protected, decrypt=True)
        size = int.from_bytes(raw[:4], 'big')
        end = 4 + size
        if not 0 < size <= MAX_HEADER or not 1 <= len(raw) - end <= MAX_IMAGE:
            raise ValueError('Collage local illisible.')
        metadata = json.loads(raw[4:end])
        if not isinstance(metadata, dict) or metadata.get('version') != 1 or metadata.get('device') != self.device:
            raise ValueError('Profil local du collage différent.')
        scope = Scope(*metadata['scope'])
        if scope.operator_id != operator or self._filename(scope) != path:
            raise ValueError('Périmètre local du collage différent.')
        if metadata.get('media_type') not in MEDIA or not isinstance(metadata.get('command'), dict):
            raise ValueError('Collage local illisible.')
        return metadata, raw[end:]

    def _check_operator(self, scope):
        operator_id, projects = self._active_context()
        if operator_id != scope.operator_id:
            raise PermissionError('L’opérateur local a changé.')
        if projects is not None and scope.project_id != 'personal' and scope.project_id not in projects:
            raise PermissionError('Ce projet est hors du périmètre de la session.')

    def save(self, scope, command, media_type, contents, *, filename=None, last_modified=0):
        if (not isinstance(command, dict) or not isinstance(command.get('command_id'), str)
                or not KEY.fullmatch(command['command_id']) or media_type not in MEDIA
                or not isinstance(contents, bytes) or not 1 <= len(contents) <= MAX_IMAGE):
            raise ValueError('Collage local invalide.')
        filename = image_filename(media_type) if filename is None else filename
        if not isinstance(filename, str) or not re.fullmatch(r'[^\\/\x00-\x1f]{1,255}', filename):
            raise ValueError('Nom du collage invalide.')
        if type(last_modified) is not int or not 0 <= last_modified <= (1 << 53) - 1:
            raise ValueError('Horodatage du collage invalide.')
        metadata = {'version': 1, 'device': self.device, 'scope': scope.parts, 'media_type': media_type,
                    'command': command, 'filename': filename, 'last_modified': last_modified}
        header = encoded(metadata)
        if len(header) > MAX_HEADER:
            raise ValueError('Commande du collage trop volumineuse.')
        path = self._filename(scope)
        with locked(self.session):
            self._check_operator(scope)
            try:
                previous, previous_image = self._record(path, scope.operator_id)
            except FileNotFoundError:
                raw = len(header).to_bytes(4, 'big') + header + contents
                atomic(path, self.protect(raw))
            else:
                if previous != metadata or previous_image != contents:
                    raise FileExistsError('Reprenez d’abord le collage local en attente.')

    def read(self, scope):
        with locked(self.session):
            self._check_operator(scope)
            try:
                return self._record(self._filename(scope), scope.operator_id)
            except FileNotFoundError:
                return None

    def clear(self, scope, command_id):
        if not isinstance(command_id, str) or not KEY.fullmatch(command_id):
            raise ValueError('Identifiant du collage invalide.')
        with locked(self.session):
            self._check_operator(scope)
            path = self._filename(scope)
            try:
                metadata, _ = self._record(path, scope.operator_id)
            except FileNotFoundError:
                return
            if metadata['command'].get('command_id') == command_id:
                path.unlink()

    def recovery_index(self):
        """List the active operator's notes and report unreadable files without exposing their details."""
        if not self.session.is_file():
            return [], 0
        scopes, unreadable = [], 0
        with locked(self.session):
            operator, projects = self._active_context()
            for path in sorted(self._operator_directory(operator).glob('image-*.dpapi')):
                try:
                    metadata, _ = self._record(path, operator)
                except (OSError, ValueError, TypeError, KeyError):
                    unreadable += 1
                else:
                    scope = Scope(*metadata['scope'])
                    if projects is None or scope.project_id == 'personal' or scope.project_id in projects:
                        scopes.append(scope)
        return scopes, unreadable

    def recovery_scope(self, project_id, note_id):
        with locked(self.session):
            operator, _ = self._active_context()
            scope = Scope(operator, project_id, note_id)
            self._check_operator(scope)
            return scope

    def export(self, scope, destination):
        record = self.read(scope)
        if record is None:
            raise FileNotFoundError('Aucun collage en attente pour cette note.')
        metadata, raw = record
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('commande.json', encoded(metadata['command']))
            archive.writestr('contexte.json', encoded(dict(zip(('operator_id', 'project_id', 'note_id'), scope.parts))))
            archive.writestr('image.' + MEDIA[metadata['media_type']], raw)
        destination = Path(destination)
        if destination.suffix.lower() != '.zip':
            raise ValueError('Choisissez un fichier de récupération ZIP.')
        # Only the explicitly selected destination receives clear data, without replacement.
        with destination.open('xb') as target:
            payload = stream.getvalue()
            if target.write(payload) != len(payload):
                raise OSError('Export incomplet.')
            target.flush()
            os.fsync(target.fileno())


def image_filename(media_type):
    return 'Image collée.' + MEDIA[media_type]


def encode_record(record):
    metadata, contents = record
    header = encoded({'payload': metadata['command'], 'type': metadata['media_type'],
                      'name': metadata.get('filename', image_filename(metadata['media_type'])),
                      'lastModified': metadata.get('last_modified', 0)})
    return len(header).to_bytes(4, 'big') + header + contents


def decode_record(raw):
    size = int.from_bytes(raw[:4], 'big')
    end = 4 + size
    if not 0 < size <= MAX_HEADER or not 1 <= len(raw) - end <= MAX_IMAGE:
        raise ValueError('Collage local illisible.')
    header = json.loads(raw[4:end])
    if not isinstance(header, dict) or set(header) != {'payload', 'type', 'name', 'lastModified'}:
        raise ValueError('Commande du collage invalide.')
    return header, raw[end:]


ROUTE = '/client/project-note-image'


def serve_request(handler, store, context):
    from urllib.parse import parse_qs, urlsplit

    if context is None:
        return handler.reply(503, {'detail': 'Ouvrez Projets pour préparer le stockage des images.'})
    operator_id, can_edit = context
    try:
        query = parse_qs(urlsplit(handler.path).query, strict_parsing=True, max_num_fields=4)
        expected = {'operator', 'project', 'note'}
        if handler.command == 'DELETE':
            expected.add('command')
        if set(query) != expected or any(len(values) != 1 for values in query.values()):
            raise ValueError()
        scope = Scope(query['operator'][0], query['project'][0], query['note'][0])
    except ValueError:
        return handler.reply(400, {'detail': 'Contexte du collage invalide.'})
    if scope.operator_id != operator_id:
        return handler.reply(409, {'detail': 'La session Projets a changé.'})
    if handler.command != 'GET' and not can_edit:
        return handler.reply(403, {'detail': 'Cette session Projets est en lecture seule.'})
    try:
        if handler.command == 'GET':
            record = store.read(scope)
            if record is None:
                return handler.reply(404, {'detail': 'Aucun collage local pour cette note.'})
            raw = encode_record(record)
            handler.send_response(200)
            handler.send_header('Content-Type', 'application/octet-stream')
            handler.send_header('Content-Length', str(len(raw)))
            handler.send_header('Cache-Control', 'no-store')
            handler.send_header('X-Content-Type-Options', 'nosniff')
            handler.end_headers()
            handler.wfile.write(raw)
            return
        if handler.command == 'POST':
            lengths = handler.headers.get_all('Content-Length', [])
            if (handler.headers.get('Transfer-Encoding') or len(lengths) != 1 or not lengths[0].isascii()
                    or not lengths[0].isdecimal() or len(lengths[0]) > 9
                    or handler.headers.get('Content-Type') != 'application/octet-stream'):
                return handler.reply(400, {'detail': 'Transfert du collage invalide.'})
            size = int(lengths[0])
            if not 1 <= size <= 4 + MAX_HEADER + MAX_IMAGE:
                return handler.reply(413, {'detail': 'Collage trop volumineux.'})
            data = handler.rfile.read(size)
            if len(data) != size:
                return handler.reply(400, {'detail': 'Transfert du collage interrompu.'})
            header, raw = decode_record(data)
            store.save(scope, header['payload'], header['type'], raw, filename=header['name'],
                       last_modified=header['lastModified'])
        else:
            store.clear(scope, query['command'][0])
        return handler.reply(200, {'saved': True})
    except FileExistsError:
        return handler.reply(409, {'detail': 'Reprenez d’abord le collage local en attente.'})
    except PermissionError:
        return handler.reply(403, {'detail': 'Ce collage est hors du périmètre de la session.'})
    except (ValueError, KeyError, TypeError):
        return handler.reply(400, {'detail': 'Le collage local ne peut pas être traité.'})
    except OSError:
        return handler.reply(503, {'detail': 'Le stockage protégé des images est indisponible.'})


def main(argv=None):
    parser = argparse.ArgumentParser(description='Récupérer les images en attente du profil Windows actif.')
    commands = parser.add_subparsers(dest='operation', required=True)
    commands.add_parser('liste', help='Afficher les notes avec une image en attente.')
    export = commands.add_parser('exporter', help='Récupérer l’image originale et la commande de la note.')
    export.add_argument('projet')
    export.add_argument('note')
    export.add_argument('destination', type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        parser.error('La récupération DPAPI est disponible sous Windows.')
    from client import protect, read_relay_profile, relay_profile_path

    try:
        store = Drafts(relay_profile_path().parent, read_relay_profile(), protect)
        if args.operation == 'liste':
            found, unreadable = store.recovery_index()
            for scope in found:
                print(f'{scope.project_id}  {scope.note_id}')
            if unreadable:
                print(f'Collages à vérifier : {unreadable}. Les fichiers sont conservés.', file=sys.stderr)
            return
        store.export(store.recovery_scope(args.projet, args.note), args.destination)
    except (OSError, ValueError, TypeError, KeyError):
        parser.error('La récupération a échoué. Les brouillons locaux sont conservés.')


if __name__ == '__main__':
    main()
