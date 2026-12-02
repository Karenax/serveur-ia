"""Windows meeting text keeps human notes apart from capture command receipts."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
from urllib.parse import parse_qs, urlsplit

from kiara_shared.file_lock import locked
from kiara_shared.history_store import atomic
from windows_note_image_recovery import Scope, encoded
from windows_note_text import TextDrafts, serve_request

ROUTE = '/client/meeting-note-text'
CONTEXT_ROUTE = '/client/meeting-note-context'
SESSION = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')


class MeetingTextDrafts(TextDrafts):
    kinds = ('meeting-note', 'meeting-markdown')

    def _lease_path(self, scope):
        name = 'lease-' + hashlib.sha256(encoded(scope.note_id)).hexdigest()[:32] + '.dpapi'
        return self._operator_directory(scope.operator_id) / name

    def remember_verified_scope(self, operator_id, sid, project_id):
        scope = Scope(operator_id, 'personal', sid)
        actual = Scope(operator_id, 'personal' if project_id is None else project_id, sid)
        stamp = {'format': 1, 'device': self.device, 'operator_id': operator_id,
                 'session_id': sid, 'project_id': project_id}
        with locked(self.session):
            self._check_operator(actual)
            atomic(self._lease_path(scope), self.protect(encoded(stamp)))

    def read_for_recovery(self, operator_id, sid, kind):
        if not isinstance(sid, str) or not SESSION.fullmatch(sid):
            raise ValueError('Séance locale invalide.')
        scope = Scope(operator_id, 'personal', sid)
        with locked(self.session):
            self._check_operator(scope)
            with self._lease_path(scope).open('rb') as stream:
                raw = stream.read(8193)
            if not raw or len(raw) > 8192:
                raise ValueError('L’attestation locale est illisible.')
            lease = json.loads(self.protect(raw, decrypt=True))
            values = {'format': 1, 'device': self.device, 'operator_id': operator_id, 'session_id': sid}
            if (not isinstance(lease, dict) or set(lease) != {*values, 'project_id'}
                    or any(lease[key] != value for key, value in values.items())):
                raise PermissionError('L’attestation locale appartient à un autre périmètre.')
            project = lease['project_id']
            if project is None and self._active_context()[1] is not None:
                raise PermissionError('Séance privée hors du périmètre de la session.')
            self._check_operator(Scope(operator_id, 'personal' if project is None else project, sid))
            return self._read_text(self._text_path(scope, kind), scope, kind)

    def validate_text(self, scope, kind, value):
        if kind == 'meeting-markdown':
            return super().validate_text(scope, kind, value)
        if (value.get('session_id') != scope.note_id or not isinstance(value.get('title'), str)
                or not isinstance(value.get('content'), dict) or type(value.get('revision')) is not int):
            raise ValueError('Brouillon de séance incompatible.')
        command = value.get('command')
        if command is not None and (not isinstance(command, dict)
                or not isinstance(command.get('command_id'), str) or not SESSION.fullmatch(command['command_id'])
                or type(command.get('expected_revision')) is not int or not isinstance(command.get('title'), str)
                or not isinstance(command.get('content'), dict) or set(command) - {
                    'command_id', 'expected_revision', 'title', 'content', 'expected_note_revision', 'expected_note_version_id'}):
            raise ValueError('Commande de note de séance incompatible.')


class MeetingDraftAccess:
    def __init__(self, store, remote):
        self.store = store
        self.remote = remote
        self.authorized = {}

    def reset(self):
        self.authorized.clear()

    def attest(self, operator_id, sid):
        if not isinstance(sid, str) or not SESSION.fullmatch(sid):
            raise ValueError('Séance locale invalide.')
        key = (operator_id, sid)
        data = self.authorized.get(key)
        if data is None:
            try:
                with self.remote.open(f'/v1/business/api/v1/meeting-sessions/{sid}/draft-scope', timeout=6) as response:
                    raw = response.read(4097)
            except urllib.error.HTTPError as error:
                try:
                    if error.code in (401, 403, 404):
                        raise PermissionError('Séance locale non autorisée.') from error
                    raise OSError('Attestation de séance indisponible.') from error
                finally:
                    error.close()
            if len(raw) > 4096:
                raise ValueError('Attestation de séance invalide.')
            data = json.loads(raw)
            if (not isinstance(data, dict) or set(data) != {'session_id', 'operator_id', 'project_id', 'legacy_owner'}
                    or data['session_id'] != sid or data['operator_id'] != operator_id
                    or type(data['legacy_owner']) is not bool):
                raise PermissionError('Séance locale non autorisée.')
            scoped_project = data['project_id']
            self.store.remember_verified_scope(operator_id, sid, scoped_project)
            # Bound the number of leases in an opened relay. A new successful Agent
            # session discards the previous snapshot, including on account changes.
            if len(self.authorized) >= 64:
                self.authorized.pop(next(iter(self.authorized)))
            self.authorized[key] = data
        project_id = data.get('project_id')
        verified = self.store.recovery_scope(project_id or 'personal', sid)
        if verified.operator_id != operator_id:
            raise PermissionError('L’opérateur local a changé.')
        return data

    def request(self, handler, store, context):
        if context is None:
            return handler.reply(503, {'detail': 'Ouvrez Projets pour préparer ces brouillons de séance.'})
        operator_id, _ = context
        try:
            path = urlsplit(handler.path)
            if path.path == CONTEXT_ROUTE:
                query = parse_qs(path.query, max_num_fields=1, strict_parsing=True)
                if set(query) != {'session'} or len(query['session']) != 1:
                    raise ValueError()
                data = self.attest(operator_id, query['session'][0])
                return handler.reply(200, {
                    'session_id': data['session_id'], 'operator_id': operator_id,
                    'legacy_owner': data['legacy_owner'], 'project_id': data['project_id'], 'can_edit': context[1],
                })

            def require_meeting(scope):
                # "personal" here is a stable storage namespace, never an ACL.
                # Session ownership and current project grants come from Agent.
                if scope.project_id != 'personal':
                    raise PermissionError('Contexte local de séance invalide.')
                self.attest(operator_id, scope.note_id)

            return serve_request(handler, store, context, authorize=require_meeting)
        except PermissionError:
            return handler.reply(403, {'detail': 'Cette séance est hors du périmètre de la session.'})
        except (ValueError, KeyError, TypeError):
            return handler.reply(400, {'detail': 'Contexte du brouillon de séance invalide.'})
        except OSError:
            return handler.reply(503, {'detail': 'Vérifiez l’accès à la séance avant la reprise de son brouillon.'})
