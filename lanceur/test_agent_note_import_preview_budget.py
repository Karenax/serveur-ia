"""Note import preview ingress through the gateway with a mocked HTTP connection."""
from email.message import Message
from io import BytesIO
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import agent_gateway


PREVIEW = '/api/v1/projects/projet/notes/imports/preview'


def fixture(size, source):
    headers = Message()
    headers['Content-Length'] = str(size)
    headers['Content-Type'] = 'multipart/form-data; boundary=fixture'
    operator = {'id': 'fixture', 'role': 'owner', 'project_ids': None, 'person_id': None}
    bridge = agent_gateway.AgentBridge(19001, b'\x11' * 32, lambda identity: operator)
    store = SimpleNamespace(lock=Lock(), maintenance=False, agent_active=0, agent_bridge=bridge)
    request = SimpleNamespace(command='POST', headers=headers, rfile=source, wfile=BytesIO(),
                              close_connection=False, respond=Mock(), send_response=Mock(),
                              send_header=Mock(), end_headers=Mock())
    return store, request


class NoteImportPreviewGatewayTests(unittest.TestCase):
    def test_preview_over_wire_budget_does_not_read_or_open_backend(self):
        source = Mock()
        source.read.side_effect = AssertionError('la passerelle ne doit pas lire un corps trop long')
        store, request = fixture(54 * 1024**2 + 1, source)
        with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
            agent_gateway.proxy(request, store, PREVIEW, '', 'fixture', lambda: True)
        self.assertEqual(request.respond.call_args.args[0], 413)
        self.assertTrue(request.close_connection)
        self.assertEqual(store.agent_active, 0)
        source.read.assert_not_called()
        backend.assert_not_called()

    def test_valid_preview_is_forwarded_unchanged(self):
        multipart = (b'--fixture\r\nContent-Disposition: form-data; name="planned_note_id"\r\n\r\n'
                     b'322a1593-ed03-4735-b099-5247342e5ad1\r\n--fixture\r\n'
                     b'Content-Disposition: form-data; name="paths"\r\n\r\n["projet.txt"]\r\n--fixture\r\n'
                     b'Content-Disposition: form-data; name="files"; filename="projet.txt"\r\n'
                     b'Content-Type: text/plain\r\n\r\nTemoin\r\n--fixture--\r\n')
        store, request = fixture(len(multipart), BytesIO(multipart))
        with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
            connection = backend.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.getheader.return_value = None
            response.read1.side_effect = [b'{"can_apply":true}', b'']
            agent_gateway.proxy(request, store, PREVIEW, '', 'fixture', lambda: True)
        connection.putrequest.assert_called_once_with('POST', PREVIEW, skip_accept_encoding=True)
        connection.send.assert_called_once_with(multipart)
        request.send_response.assert_called_once_with(200)
        request.respond.assert_not_called()
        self.assertEqual(request.wfile.getvalue(), b'{"can_apply":true}')
        self.assertEqual(store.agent_active, 0)
