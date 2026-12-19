"""Exercise the actual clipboard gateway without opening a network connection."""
from base64 import b64decode
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch

import agent_gateway
from test_agent_note_attachment_budget import fixture


PATHS = ('/api/v1/projects/p/notes/paste-image', '/api/v1/projects/p/notes/n/paste-image',
         '/api/v1/notes/personal/paste-image', '/api/v1/notes/personal/n/paste-image')
BODY_BYTES = 28_322_593
PNG = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
                '/x8AAwMCAO+aezQAAAAASUVORK5CYII=')


class NoteClipboardGatewayTests(unittest.TestCase):
    def test_announced_oversize_stops_before_read_or_backend_on_all_four_routes(self):
        for path in PATHS:
            with self.subTest(path=path):
                source = Mock()
                store, request = fixture(BODY_BYTES + 1, source)
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    agent_gateway.proxy(request, store, path, '', 'fixture', lambda: True)
                self.assertEqual(request.respond.call_args.args[0], 413)
                self.assertTrue(request.close_connection)
                self.assertEqual(store.agent_active, 0)
                source.read.assert_not_called()
                backend.assert_not_called()

    def test_browser_multipart_is_forwarded_unchanged_on_all_four_routes(self):
        for path in PATHS:
            with self.subTest(path=path):
                existing = path.endswith('/n/paste-image')
                command = {'command_id': '322a1593-ed03-4735-b099-5247342e5ad1', 'title': 'Image fictive',
                           'content': {'blocks': []}, 'expected_revision': int(existing),
                           'attachment_ids': [], 'insert_at': 0}
                body = (b'--fixture\r\nContent-Disposition: form-data; name="command"; filename="note.json"\r\n'
                        b'Content-Type: application/json\r\n\r\n' + json.dumps(command).encode('utf-8')
                        + b'\r\n--fixture\r\nContent-Disposition: form-data; name="file"; filename="Image collee.png"\r\n'
                        b'Content-Type: image/png\r\n\r\n' + PNG + b'\r\n--fixture--\r\n')
                store, request = fixture(len(body), BytesIO(body))
                status = 200 if existing else 201
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    connection = backend.return_value
                    response = connection.getresponse.return_value
                    response.status = status
                    response.getheader.return_value = None
                    response.read1.side_effect = [b'{"replayed":false}', b'']
                    agent_gateway.proxy(request, store, path, '', 'fixture', lambda: True)
                connection.putrequest.assert_called_once_with('POST', path, skip_accept_encoding=True)
                connection.send.assert_called_once_with(body)
                request.send_response.assert_called_once_with(status)
                request.respond.assert_not_called()
                self.assertEqual(request.wfile.getvalue(), b'{"replayed":false}')
                self.assertEqual(store.agent_active, 0)
