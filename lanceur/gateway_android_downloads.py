"""Authenticated delivery of the published Android APK and its release metadata."""
import os


ROUTES = frozenset(('/v1/client/android/release', '/v1/client/android/download'))


def handle(handler):
    if not handler.authorized():
        return
    from android_releases import status as android_status
    try:
        release, source = android_status()
    except ValueError as error:
        return handler.respond(503, {'error': {'message': str(error)}})
    if handler.path.endswith('/release'):
        return handler.respond(200, release)
    with source.open('rb') as stream:
        handler.send_response(200)
        handler.send_header('Content-Type', 'application/vnd.android.package-archive')
        handler.send_header('Content-Length', str(os.fstat(stream.fileno()).st_size))
        handler.send_header('Cache-Control', 'no-store')
        handler.send_header('X-Content-Type-Options', 'nosniff')
        handler.send_header('Connection', 'close')
        handler.end_headers()
        while chunk := stream.read(65536):
            if not handler.access_valid():
                return
            handler.wfile.write(chunk)
