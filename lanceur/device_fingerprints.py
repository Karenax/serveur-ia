"""Server-bound access fingerprints and portable rollback of the registry."""

import base64
import hmac
import json
import re
import secrets
import time

from wg_crypto import protect

FIELD = 'device_fingerprints'
PILOT_ENV = 'KIARA_DEVICE_FINGERPRINTS_PILOT'
PILOT_SECONDS = 24 * 3600
_HEX = re.compile(r'[0-9a-f]{64}')
_ID = re.compile(r'[0-9a-f]{16}')
_CONTEXT = b'kiara/device-fingerprint/v2\0'
_ROLLBACK_LIMIT = 2 * 1024 * 1024


def _seal(raw):
    return base64.b64encode(protect(raw)).decode('ascii')


def _seal_rollback(values):
    sealed = _seal(json.dumps(values, separators=(',', ':')).encode('ascii'))
    if len(sealed) > _ROLLBACK_LIMIT:
        raise ValueError('Le registre de retour des empreintes est trop volumineux.')
    return sealed


def _unseal(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Coffre des empreintes d’appareil invalide.')
    return protect(base64.b64decode(value, validate=True), decrypt=True)


def _records(data):
    return data['clients'] + data.get('deleted_clients', [])


class DeviceFingerprints:
    def __init__(self, data):
        self.data = data
        self.policy = data.get(FIELD, {'version': 1})
        if not isinstance(self.policy, dict) or type(self.policy.get('version')) is not int:
            raise ValueError('Version des empreintes d’appareil invalide.')
        self.version = self.policy['version']
        if self.version == 1:
            until = self.policy.get('pilot_until', 0)
            if set(self.policy) - {'version', 'pilot_until'} or type(until) is not int or until < 0:
                raise ValueError('Fenêtre pilote des empreintes invalide.')
        elif self.version != 2 or set(self.policy) not in ({'version', 'key', 'rollback'}, {'version', 'rollback'}):
            raise ValueError('Version des empreintes d’appareil invalide.')
        self._key = None

    def key(self):
        if self._key is None:
            key = _unseal(self.policy.get('key'), 2048)
            if len(key) != 32:
                raise ValueError('Clé des empreintes d’appareil invalide.')
            self._key = key
        return self._key

    @staticmethod
    def _hmac(key, identity, digest):
        if not isinstance(identity, str) or not isinstance(digest, str) or not _ID.fullmatch(identity) or not _HEX.fullmatch(digest):
            raise ValueError('Empreinte d’appareil invalide.')
        return hmac.digest(key, _CONTEXT + identity.encode('ascii') + bytes.fromhex(digest), 'sha256').hex()

    def matches(self, record, digest):
        if not isinstance(digest, str) or not _HEX.fullmatch(digest):
            return False
        expected = self._hmac(self.key(), record['id'], digest) if self.version == 2 else digest
        recorded = record.get('hash')
        return isinstance(recorded, str) and bool(_HEX.fullmatch(recorded)) and hmac.compare_digest(recorded, expected)

    def _legacy_digests(self, *, verify=True):
        values = json.loads(_unseal(self.policy['rollback'], _ROLLBACK_LIMIT))
        records = {record['id']: record for record in _records(self.data)}
        if not isinstance(values, dict) or set(values) != set(records):
            raise ValueError('Les empreintes de retour ne correspondent pas au registre.')
        for identity, digest in values.items():
            if not isinstance(digest, str) or not _HEX.fullmatch(digest):
                raise ValueError('Empreinte de retour invalide.')
            if verify and not self.matches(records[identity], digest):
                raise ValueError('L’intégrité des empreintes d’appareil ne peut pas être vérifiée.')
        return values

    def portable(self, *, verify=True):
        """Produce V1 data for an encrypted backup or a deliberate server rollback."""
        result = {key: value for key, value in self.data.items() if key != FIELD}
        if self.version == 1:
            return result
        values = self._legacy_digests(verify=verify)
        for name in ('clients', 'deleted_clients'):
            if name in result:
                result[name] = [{**record, 'hash': values[record['id']]} for record in result[name]]
        return result

    @classmethod
    def protect_registry(cls, data, *, key=None):
        """Build the complete new generation before the caller writes it atomically."""
        key = key if key is not None else secrets.token_bytes(32)
        result = {name: value for name, value in data.items() if name != FIELD}
        values = {}
        for name in ('clients', 'deleted_clients'):
            if name not in result:
                continue
            result[name] = []
            for record in data[name]:
                identity, digest = record['id'], record['hash']
                if identity in values:
                    raise ValueError('Identifiant d’appareil dupliqué.')
                values[identity] = digest
                result[name].append({**record, 'hash': cls._hmac(key, identity, digest)})
        result[FIELD] = {'version': 2, 'key': _seal(key),
                         'rollback': _seal_rollback(values)}
        return result

    def issued_hash(self, identity, digest):
        if self.version == 1:
            return digest
        values = self._legacy_digests()
        values[identity] = digest
        self.policy['rollback'] = _seal_rollback(values)
        return self._hmac(self.key(), identity, digest)

    def armed(self):
        return self.version == 1 and time.time() < self.policy.get('pilot_until', 0)
