"""Bounded personal-file transfers through the authenticated desktop relay."""

import re
import urllib.error
from urllib.parse import unquote, urlsplit

PERSONAL_FILES_PREFIX = '/v1/personal-files'
PERSONAL_FILES_ALIASES = ('/api/v1/personal-files', '/agent/v1/personal-files')
# A deposited file is bounded by the private-space quota (20 GiB per access),
# not by a distinct per-file ceiling. JSON commands keep their small bound.
PERSONAL_FILES_MAX_BODY = 20 * 1024 * 1024 * 1024
PERSONAL_FILES_COMMAND_MAX_BODY = 64 * 1024 * 1024
PERSONAL_FILES_UPLOAD_TIMEOUT = 900
PERSONAL_FILES_DOWNLOAD_TIMEOUT = 120
PERSONAL_FILES_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
PERSONAL_FILES_SERIALIZED = ('Content-Length', 'Content-Range', 'Accept-Ranges', 'ETag', 'Last-Modified')


def personal_files_target(path):
    """Map /v1, /api/v1 and /agent/v1 forms to the single server route."""
    if not isinstance(path, str) or not path.startswith('/'):
        return None
    for prefix in (PERSONAL_FILES_PREFIX, *PERSONAL_FILES_ALIASES):
        if path == prefix or path.startswith(prefix + '/'):
            return PERSONAL_FILES_PREFIX + path[len(prefix):]
    return None


def personal_files_body_limit(method, target):
    """Binary deposit is quota-bounded; JSON commands stay small."""
    if method == 'PUT' and target == PERSONAL_FILES_PREFIX + '/content':
        return PERSONAL_FILES_MAX_BODY
    return PERSONAL_FILES_COMMAND_MAX_BODY


def safe_content_disposition(value):
    """Never forward an unchecked download file name to WebView2."""
    if not isinstance(value, str) or len(value) > 1024 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return 'attachment'
    extended = re.search(r"filename\*=UTF-8''([A-Za-z0-9%._~+-]{1,900})", value, re.I)
    if extended and re.fullmatch(r'(?:[A-Za-z0-9._~+-]|%[0-9A-Fa-f]{2})+', extended[1]):
        return "attachment; filename*=UTF-8''" + extended[1]
    plain = re.search(r'filename="([A-Za-z0-9 ._()+,-]{1,180})"', value, re.I)
    if plain and plain[1].strip() not in ('.', '..'):
        return 'attachment; filename="' + plain[1] + '"'
    return 'attachment'


def personal_files_safe_headers(headers):
    """Allowlisted download headers, with forced safe defaults."""
    result = {}
    disposition = headers.get('Content-Disposition')
    if disposition:
        result['Content-Disposition'] = safe_content_disposition(disposition)
    return result


def forward_personal_files(handler, remote):
    """Relay Mes fichiers to the private Agent service with bounded streams."""
    path = urlsplit(handler.path).path
    target = personal_files_target(path)
    if target is None:
        return handler.reply(404, {'error': {'message': 'Route non disponible.'}})
    if handler.command not in PERSONAL_FILES_METHODS:
        return handler.reply(405, {'error': {'message': 'Méthode non disponible pour Mes fichiers.'}})
    decoded = unquote(path)
    if '\\' in decoded or any(part in ('.', '..') for part in decoded.split('/')):
        return handler.reply(403, {'error': {'message': 'Adresse de fichier invalide.'}})
    if not handler.authorized():
        return
    if handler.command != 'GET':
        port = handler.server.server_address[1]
        if handler.headers.get('Origin') not in (f'http://127.0.0.1:{port}', f'http://localhost:{port}'):
            return handler.reply(403, {'error': {'message': 'Commande locale refusée.'}})
    if handler.headers.get('Transfer-Encoding') or len(handler.headers.get_all('Content-Length', [])) > 1:
        return handler.reply(400, {'error': {'message': 'Transfert invalide.'}})
    sizes = handler.headers.get_all('Content-Length', [])
    deposit = handler.command == 'PUT' and target == PERSONAL_FILES_PREFIX + '/content'
    if deposit and not sizes:
        return handler.reply(400, {'error': {'message': 'Taille du fichier attendue.'}})
    try:
        length = int(sizes[0]) if sizes else 0
        if not 0 <= length <= personal_files_body_limit(handler.command, target):
            raise ValueError('Taille invalide')
    except ValueError:
        return handler.reply(413, {'error': {'message': 'Fichier trop volumineux pour Mes fichiers.'}})
    content_type = handler.headers.get('Content-Type', 'application/json')
    if (not isinstance(content_type, str) or not content_type or len(content_type) > 512
            or any(char in content_type for char in '\r\n')):
        return handler.reply(415, {'error': {'message': 'Type de contenu invalide.'}})

    def body():
        remaining = length
        while remaining:
            chunk = handler.rfile.read(min(65536, remaining))
            if not chunk:
                raise OSError('Transfert interrompu')
            remaining -= len(chunk)
            yield chunk

    query = urlsplit(handler.path).query
    request_path = target + ('?' + query if query else '')
    started = False
    content_length = None if handler.command == 'GET' else length
    try:
        try:
            response = remote.open(request_path, body() if length else None, method=handler.command,
                                   content_type=content_type,
                                   content_length=content_length,
                                   timeout=(PERSONAL_FILES_UPLOAD_TIMEOUT if handler.command != 'GET'
                                            else PERSONAL_FILES_DOWNLOAD_TIMEOUT),
                                   range_headers={name: handler.headers[name]
                                                  for name in ('Range', 'If-Range')
                                                  if handler.command == 'GET' and name in handler.headers})
        except urllib.error.HTTPError as error:
            response = error
        with response:
            handler.send_response(response.status if hasattr(response, 'status') else response.code)
            upstream_type = response.headers.get('Content-Type', 'application/json; charset=utf-8')
            if (not isinstance(upstream_type, str) or len(upstream_type) > 512
                    or any(ord(char) < 32 or ord(char) == 127 for char in upstream_type)):
                upstream_type = 'application/octet-stream'
            handler.send_header('Content-Type', upstream_type)
            safe = personal_files_safe_headers(response.headers)
            for name in (*PERSONAL_FILES_SERIALIZED, 'Retry-After', 'X-Kiara-Publication'):
                value = response.headers.get(name)
                if value and not any(ord(char) < 32 or ord(char) == 127 for char in value):
                    handler.send_header(name, value)
            if 'Content-Disposition' in safe:
                handler.send_header('Content-Disposition', safe['Content-Disposition'])
            elif not upstream_type.startswith(('application/json', 'text/')):
                handler.send_header('Content-Disposition', 'attachment')
            handler.send_header('Cache-Control', 'no-store')
            handler.send_header('X-Content-Type-Options', 'nosniff')
            handler.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'")
            handler.send_header('Referrer-Policy', 'no-referrer')
            handler.send_header('Connection', 'close')
            handler.end_headers()
            started = True
            if handler.command == 'GET':
                while chunk := response.read1(65536):
                    handler.wfile.write(chunk)
                    handler.wfile.flush()
            else:
                while chunk := response.read1(65536):
                    handler.wfile.write(chunk)
    except (OSError, ValueError, urllib.error.URLError):
        if not started:
            return handler.reply(503, {'error': {'message': 'Mes fichiers est indisponible. '
                                                           'Vérifiez la connexion puis réessayez.'}})
