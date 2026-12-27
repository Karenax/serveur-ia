"""Signed update channel for the Kiara Debian package."""
import base64
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .releases import version


RELEASE = '/v1/business/client/linux/amd64/release'
DOWNLOAD = '/v1/business/client/linux/amd64/download'
FIELDS = ('version', 'revision', 'platform', 'bytes', 'sha256')
MAX_BYTES = 2 * 1024**3


def canonical(release):
    version(release.get('version'))
    if (release.get('platform') != 'linux-amd64-deb'
            or type(release.get('revision')) is not int or not 1 <= release['revision'] <= 9999
            or type(release.get('bytes')) is not int or not 1 <= release['bytes'] <= MAX_BYTES
            or not isinstance(release.get('sha256'), str)
            or not re.fullmatch('[0-9a-f]{64}', release['sha256'])):
        raise ValueError('Publication Debian invalide.')
    return json.dumps({key: release[key] for key in FIELDS}, sort_keys=True,
                      separators=(',', ':')).encode('ascii')


def verify(release, pinned):
    if not isinstance(release, dict) or set(release) != {*FIELDS, 'signature'}:
        raise ValueError('Manifeste Debian invalide.')
    payload = canonical(release)
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(pinned, validate=True))
        key.verify(base64.b64decode(release['signature'], validate=True), payload)
    except (ValueError, TypeError, InvalidSignature) as error:
        raise ValueError('Signature de la mise à jour Linux invalide.') from error
    return release


def filename(release):
    canonical(release)
    return f"kiara-client_{release['version']}-{release['revision']}_amd64.deb"
