"""Authenticated delivery of signed desktop installers."""
from contextlib import contextmanager
from kiara_shared import linux_releases
from kiara_shared.releases import DESKTOP_DOWNLOAD, DESKTOP_RELEASE


BROWSER_PACKAGE = 'browser-1260.tar.xz'
BROWSER_DOWNLOAD = '/v1/client/browser/1260/download'

ROUTES = frozenset((DESKTOP_RELEASE, DESKTOP_DOWNLOAD, linux_releases.RELEASE, linux_releases.DOWNLOAD,
                    '/v1/client/kiara4/release', '/v1/client/kiara4/download', BROWSER_DOWNLOAD))


def handle(handler, store):
    if not handler.authorized():
        return
    if handler.path in (linux_releases.RELEASE, linux_releases.DOWNLOAD):
        return linux_download(handler, store.home)
    if handler.path == BROWSER_DOWNLOAD:
        return browser_download(handler, store.home)
    from releases import DESKTOP_INSTALLER, windows_installer
    if handler.path.endswith('/release'):
        try:
            release, _ = windows_installer(store.home)
            return handler.respond(200, release)
        except ValueError as error:
            return handler.respond(503, {'error': {'message': str(error)}})
    try:
        stream = (store.home / 'installateurs' / DESKTOP_INSTALLER).open('rb')
    except OSError:
        return handler.respond(503, {'error': {'message': 'Installateur Kiara 4 indisponible.'}})
    with stream:
        try:
            release, _ = windows_installer(store.home, stream=stream)
        except ValueError as error:
            return handler.respond(503, {'error': {'message': str(error)}})
        send_installer(handler, stream, release)


@contextmanager
def linux_installer(home):
    from core import read_json
    from releases import _verify_installer
    from signing import public
    folder = home / 'installateurs' / 'linux'
    release = linux_releases.verify(read_json(folder / 'amd64.json', {}), public(home, create=False))
    source = folder / linux_releases.filename(release)
    with source.open('rb') as stream:
        _verify_installer(stream, source, release)
        yield stream, release


def linux_download(handler, home):
    try:
        with linux_installer(home) as (stream, release):
            if handler.path == linux_releases.RELEASE:
                return handler.respond(200, release)
            return send_installer(handler, stream, release)
    except (OSError, ValueError):
        return handler.respond(503, {'error': {'message': 'Publication Linux indisponible.'}})


def browser_download(handler, home):
    source = home / 'installateurs' / BROWSER_PACKAGE
    try:
        stream = source.open('rb')
    except OSError:
        return handler.respond(503, {'error': {'message': 'Navigateur Kiara indisponible.'}})
    with stream:
        send_installer(handler, stream, {'bytes': source.stat().st_size})


def send_installer(handler, stream, release):
    handler.send_response(200)
    handler.send_header('Content-Type', 'application/octet-stream')
    handler.send_header('Content-Length', str(release['bytes']))
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    handler.end_headers()
    try:
        while chunk := stream.read(256 * 1024):
            if not handler.access_valid():
                return
            handler.wfile.write(chunk)
    except (ConnectionError, TimeoutError):
        return
