"""Exercise the shared calendar upload budget at the gateway without a socket."""
from email.message import Message
from io import BytesIO
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import agent_gateway


PATHS = ('/api/v1/workspace/sources/calendar/preview', '/api/v1/meeting-sessions/fixture/calendar-context')


def _fixture(size, source):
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


class CalendarGatewayTests(unittest.TestCase):
    def test_calendar_rejected_before_body_read_or_backend_connection(self):
        for path in PATHS:
            with self.subTest(path=path):
                source = Mock()
                source.read.side_effect = AssertionError('la passerelle a lu un corps trop long')
                store, request = _fixture(2 * 1024**2 + 1, source)
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    agent_gateway.proxy(request, store, path, '', 'fixture', lambda: True)
                self.assertEqual(request.respond.call_args.args[0], 413)
                source.read.assert_not_called()
                backend.assert_not_called()
                self.assertTrue(request.close_connection)
                self.assertEqual(store.agent_active, 0)

    def test_valid_calendar_ingress_is_forwarded_unchanged(self):
        multipart = (b'--fixture\r\nContent-Disposition: form-data; name="file"; filename="fixture.ics"\r\n'
                     b'Content-Type: text/calendar\r\n\r\nBEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n--fixture--\r\n')
        for path in PATHS:
            with self.subTest(path=path):
                store, request = _fixture(len(multipart), BytesIO(multipart))
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    connection = backend.return_value
                    response = connection.getresponse.return_value
                    response.status = 200
                    response.getheader.return_value = None
                    response.read1.side_effect = [b'{"fixture":true}', b'']
                    agent_gateway.proxy(request, store, path, '', 'fixture', lambda: True)
                connection.putrequest.assert_called_once_with('POST', path, skip_accept_encoding=True)
                connection.send.assert_called_once_with(multipart)
                request.send_response.assert_called_once_with(200)
                request.respond.assert_not_called()
                self.assertEqual(request.wfile.getvalue(), b'{"fixture":true}')
                self.assertEqual(store.agent_active, 0)


if __name__ == '__main__':
    unittest.main()
