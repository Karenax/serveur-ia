"""HTTP surface for Mes fichiers.

The JSON API handles listing and commands; binary HTTP handles deposit and
download. The owner always comes from the authenticated bearer access or from
the existing private browser session. The CSRF guard is the one already applied
by the ingress: the web portal requires its exact origin and the native API
refuses any browser Origin.

Downloads are always served as attachments with ``application/octet-stream``:
Kiara never renders a deposited file in its own origin.
"""

from __future__ import annotations

import json
from urllib.parse import parse_qs, quote, urlsplit

from kiara_shared.http import json_body

ROOT = '/v1/personal-files'
COMMAND = ROOT + '/command'
CONTENT = ROOT + '/content'
DOWNLOAD = CONTENT + '/'

COMMANDS = {
    'folder.create': {'parent', 'name'},
    'rename': {'id', 'name', 'expected'},
    'move': {'id', 'parent', 'expected'},
    'trash': {'id', 'expected'},
    'restore': {'id'},
    'purge': {'id'},
    'trash.empty': set(),
}


def matches(path):
    return path in (ROOT, COMMAND, CONTENT) or path.startswith(DOWNLOAD)


def service(store):
    from personal_files import PersonalFiles
    value = getattr(store, 'personal_files', None)
    if value is None:
        value = PersonalFiles(store.home, store.valid_owner)
        store.personal_files = value
    return value


def handle(handler, store, path=None):
    """Native bearer access: the ingress already resolved the owner."""
    parsed = urlsplit(path or handler.path)
    if not matches(parsed.path):
        handler.close_connection = True
        return handler.respond(404, {'error': {'code': 'not_found', 'message': 'Route non disponible.'}})
    if not handler.authorized():
        # The request body, if any, was never read: do not reuse the socket.
        handler.close_connection = True
        return
    return _dispatch(handler, store, parsed.path, parsed.query,
                     handler.identity, handler.access_valid)


def browser(handler, store, path, identity, active, query=''):
    """Private web portal: identity and Origin were checked by the session."""
    return _dispatch(handler, store, path, query, identity, active)


def _dispatch(handler, store, path, query, owner, guard):
    try:
        files = service(store)
        if path == ROOT and handler.command in ('GET', 'HEAD'):
            values = _query(query, {'folder', 'trash'})
            trash = values.get('trash') in ('1', 'true')
            folder = values.get('folder') or None
            if folder is not None and not folder:
                raise ValueError('Dossier demandé invalide.')
            return handler.respond(200, files.list(owner, folder, trash=trash))
        if path == COMMAND and handler.command == 'POST':
            body = json_body(handler, 16384)
            return _command(handler, files, owner, body)
        if path == CONTENT and handler.command == 'PUT':
            return _upload(handler, files, owner, guard, query)
        if path.startswith(DOWNLOAD) and handler.command in ('GET', 'HEAD'):
            item_id = path[len(DOWNLOAD):]
            if '/' in item_id or not item_id:
                raise ValueError('Fichier demandé invalide.')
            values = _query(query, {'version'})
            record = files.open_version(owner, item_id, values.get('version'))
            return _download(handler, record, guard)
        return handler.respond(405, {'error': {'code': 'method', 'message': 'Action non prise en charge.'}})
    except Exception as error:  # noqa: BLE001 - mapped explicitly below
        return _error(handler, error, store, owner)


def _query(raw, allowed):
    values = parse_qs(raw, keep_blank_values=True, max_num_fields=10)
    if set(values) - allowed or any(len(items) != 1 for items in values.values()):
        raise ValueError('Paramètre de requête inconnu.')
    return {key: items[0] for key, items in values.items()}


def _identity(body):
    if not isinstance(body, dict):
        raise ValueError('Objet JSON attendu.')
    action = body.get('action')
    if action not in COMMANDS:
        raise ValueError('Action inconnue.')
    if set(body) != {'action'} | COMMANDS[action]:
        raise ValueError('Champ de commande inconnu.')
    return action


def _command(handler, files, owner, body):
    action = _identity(body)
    if action == 'folder.create':
        item = files.create_folder(owner, body['parent'], body['name'])
        return handler.respond(201, {'item': item})
    if action == 'rename':
        return handler.respond(200, {'item': files.rename(
            owner, body['id'], body['name'], expected=body.get('expected'))})
    if action == 'move':
        return handler.respond(200, {'item': files.move(
            owner, body['id'], body['parent'], expected=body.get('expected'))})
    if action == 'trash':
        return handler.respond(200, files.trash(owner, body['id'], expected=body.get('expected')))
    if action == 'restore':
        return handler.respond(200, files.restore(owner, body['id']))
    if action == 'purge':
        return handler.respond(200, files.purge(owner, body['id']))
    return handler.respond(200, files.empty_trash(owner))


def _upload(handler, files, owner, guard, query):
    values = _query(query, {'folder', 'name', 'expected', 'replace'})
    name = values.get('name')
    if not isinstance(name, str) or not name:
        raise ValueError('Nom de fichier attendu.')
    replace = values.get('replace') in ('1', 'true')
    folder = values.get('folder') or None
    if handler.headers.get('Transfer-Encoding'):
        raise ValueError('Encodage de transfert refusé ; taille annoncée attendue.')
    lengths = handler.headers.get_all('Content-Length', [])
    if len(lengths) != 1:
        raise ValueError('Taille du fichier attendue.')
    if not lengths[0].isdigit():
        raise ValueError('Taille du fichier invalide.')
    length = int(lengths[0])
    item = files.upload(owner, folder, name, handler.rfile, length,
                        expected=values.get('expected'), replace=replace, guard=guard)
    return handler.respond(200 if replace else 201, {'item': item})


def _download(handler, record, guard):
    handler.send_response(200)
    handler.send_header('Content-Type', 'application/octet-stream')
    handler.send_header('Content-Length', str(record['size']))
    handler.send_header('Content-Disposition', 'attachment; ' + _filename(record['name']))
    handler.send_header('Cache-Control', 'private, no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.send_header('Content-Security-Policy', "default-src 'none'; sandbox")
    handler.send_header('Referrer-Policy', 'no-referrer')
    handler.end_headers()
    if handler.command == 'HEAD':
        return
    with open(record['path'], 'rb') as handle:
        while block := handle.read(256 * 1024):
            if not guard():
                handler.close_connection = True
                return
            handler.wfile.write(block)


def _filename(name):
    ascii_name = ''.join(c if c.isascii() and (c.isalnum() or c in '._- ') else '_'
                         for c in name).strip(' .') or 'fichier'
    return f'filename="{ascii_name}"; filename*=UTF-8\'\'{quote(name, safe="")}'


def _error(handler, error, store, owner):
    # A rejected upload may leave its body unread: close instead of parsing it
    # as a new request on the same connection.
    handler.close_connection = True
    from personal_files import (Busy, CapacityExceeded, Denied, FileMissing, IncompleteTransfer,
                                IntegrityFailure, NameConflict, PayloadTooLarge,
                                QuotaExceeded, ScanBlocked, ScanUnavailable, VersionConflict)
    if isinstance(error, Denied):
        return handler.respond(403, {'error': {'code': 'access_denied', 'message': str(error)}})
    if isinstance(error, FileMissing):
        return handler.respond(404, {'error': {'code': 'not_found', 'message': 'Ce fichier est indisponible.'}})
    if isinstance(error, NameConflict):
        return handler.respond(409, {'error': {'code': 'name_conflict', 'message': str(error)},
                                     'item': error.item})
    if isinstance(error, VersionConflict):
        return handler.respond(409, {'error': {'code': 'version_conflict', 'message': str(error),
                                               'current': error.current}})
    if isinstance(error, QuotaExceeded):
        return handler.respond(413, {'error': {'code': 'quota_exceeded', 'message': str(error),
                                               'usage': error.usage}})
    if isinstance(error, CapacityExceeded):
        return handler.respond(507, {'error': {'code': 'storage_full', 'message': str(error)}})
    if isinstance(error, PayloadTooLarge):
        return handler.respond(413, {'error': {'code': 'file_too_large', 'message': str(error)}})
    if isinstance(error, IncompleteTransfer):
        return handler.respond(400, {'error': {'code': 'incomplete_transfer', 'message': str(error)}})
    if isinstance(error, (ScanBlocked, ScanUnavailable)) and callable(getattr(store, 'audit', None)):
        try:
            event = 'personal_file_scan_blocked' if isinstance(error, ScanBlocked) else 'personal_file_scan_unavailable'
            store.audit(event, owner, reference=error.reference)
        except (OSError, ValueError):
            # The rejected upload is already recorded in the private file index.
            pass
    if isinstance(error, ScanBlocked):
        return handler.respond(422, {'error': {'code': 'scan_blocked', 'message': str(error),
                                               'reference': error.reference}})
    if isinstance(error, ScanUnavailable):
        return handler.respond(503, {'error': {'code': 'scan_unavailable', 'message': str(error),
                                               'reference': error.reference}})
    if isinstance(error, IntegrityFailure):
        return handler.respond(500, {'error': {'code': 'integrity_error', 'message': str(error)}})
    if isinstance(error, Busy):
        return handler.respond(429, {'error': {'code': 'busy', 'message': str(error)}})
    if isinstance(error, (ValueError, KeyError, TypeError, json.JSONDecodeError)):
        return handler.respond(400, {'error': {'code': 'invalid_request', 'message': str(error)}})
    return handler.respond(503, {'error': {'code': 'unavailable',
                                            'message': 'Mes fichiers est momentanément indisponible.'}})
