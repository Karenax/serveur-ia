"""Recording control budgets through the gateway with a mocked HTTP connection."""
from email.message import Message
from io import BytesIO
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import agent_gateway


RECORDING = '/api/v1/projects/projet/recordings/enregistrement'
MEETING = '/api/v1/meeting-sessions/seance'
MEETING_ACTIONS = (
    'resume', 'pause', 'finalize', 'cancel', 'browser-capture/reserve', 'browser-capture/release',
    'transcription/retry', 'transcription/batch', 'transcription/batch/cancel',
)
ACTIONS = (('cancel', 200), ('transcribe', 202), ('synthesize', 202))


def fixture(declared=None):
    headers = Message()
    if declared is not None:
        headers['Content-Length'] = str(declared)
    operator = {'id': 'fixture', 'role': 'owner', 'project_ids': None, 'person_id': None}
    bridge = agent_gateway.AgentBridge(19001, b'\x11' * 32, lambda identity: operator)
    store = SimpleNamespace(lock=Lock(), maintenance=False, agent_active=0, agent_bridge=bridge)
    source = Mock()
    source.read.side_effect = AssertionError('la passerelle ne doit pas lire un corps')
    request = SimpleNamespace(command='POST', headers=headers, rfile=source, wfile=BytesIO(),
                              close_connection=False, respond=Mock(), send_response=Mock(),
                              send_header=Mock(), end_headers=Mock())
    return store, request


class RecordingControlGatewayTests(unittest.TestCase):
    def test_long_controls_stop_before_body_and_backend(self):
        for action, _ in ACTIONS:
            with self.subTest(action=action):
                store, request = fixture(1025)
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    agent_gateway.proxy(request, store, f'{RECORDING}/{action}', '', 'fixture', lambda: True)
                self.assertEqual(request.respond.call_args.args[0], 413)
                self.assertTrue(request.close_connection)
                self.assertEqual(store.agent_active, 0)
                request.rfile.read.assert_not_called()
                backend.assert_not_called()

    def test_long_meeting_controls_stop_before_body_and_backend(self):
        for action in MEETING_ACTIONS:
            with self.subTest(action=action):
                store, request = fixture(1025)
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    agent_gateway.proxy(request, store, f'{MEETING}/{action}', '', 'fixture', lambda: True)
                self.assertEqual(request.respond.call_args.args[0], 413)
                self.assertTrue(request.close_connection)
                self.assertEqual(store.agent_active, 0)
                request.rfile.read.assert_not_called()
                backend.assert_not_called()

    def test_controls_without_a_body_are_forwarded(self):
        for action, status in ACTIONS:
            with self.subTest(action=action):
                store, request = fixture()
                path = f'{RECORDING}/{action}'
                with patch.object(agent_gateway.http.client, 'HTTPConnection') as backend:
                    connection = backend.return_value
                    response = connection.getresponse.return_value
                    response.status = status
                    response.getheader.return_value = None
                    response.read1.side_effect = [b'{"id":"enregistrement"}', b'']
                    agent_gateway.proxy(request, store, path, '', 'fixture', lambda: True)
                connection.putrequest.assert_called_once_with('POST', path, skip_accept_encoding=True)
                connection.putheader.assert_any_call('Content-Length', '0')
                connection.send.assert_not_called()
                request.rfile.read.assert_not_called()
                request.send_response.assert_called_once_with(status)
                request.respond.assert_not_called()
                self.assertEqual(store.agent_active, 0)
