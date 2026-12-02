"""Verify a Kiara Linux archive before extraction with an approved Ed25519 key."""

import argparse
import base64
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import tempfile
from pathlib import Path


VERSION_PATTERN = r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}'
PACKAGE_NAME = re.compile(rf'Kiara-linux-(amd64|arm64)-({VERSION_PATTERN})-tauri\.tar\.gz')
SHA256 = re.compile(r'[0-9a-f]{64}')
FORMAT = 'kiara-linux-release-v1'
MAX_METADATA_BYTES = 4096
MAX_ARCHIVE_BYTES = 8 * 1024**3
SIGNATURE_BYTES = 64
ED25519_SPKI_PREFIX = bytes.fromhex('302a300506032b6570032100')


def release_identity(archive):
    match = PACKAGE_NAME.fullmatch(archive.name)
    if not match:
        raise ValueError('Archive Kiara Linux versionnée attendue.')
    return match.groups()


def sidecar(archive, suffix):
    return archive.with_name(archive.name + suffix)


def open_regular(path):
    def opener(name, flags):
        return os.open(name, flags | getattr(os, 'O_NONBLOCK', 0))

    stream = open(path, 'rb', opener=opener)
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        stream.close()
        raise ValueError('Un fichier ordinaire est attendu.')
    return stream


def read_bounded(path, limit):
    with open_regular(path) as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError('Taille du fichier de vérification invalide.')
    return raw


def archive_fingerprint(archive, expected_size=None):
    with open_regular(archive) as stream:
        size = os.fstat(stream.fileno()).st_size
        if not 0 < size <= MAX_ARCHIVE_BYTES or (expected_size is not None and size != expected_size):
            raise ValueError('Taille de l’archive incompatible avec la publication.')
        remaining = size
        digest = hashlib.sha256()
        while remaining:
            block = stream.read(min(remaining, 1024 * 1024))
            if not block:
                raise ValueError('L’archive a changé pendant le contrôle.')
            digest.update(block)
            remaining -= len(block)
        if stream.read(1):
            raise ValueError('L’archive a changé pendant le contrôle.')
    return size, digest.hexdigest()


def sha256_payload(archive, digest):
    return f'{digest}  {archive.name}\n'.encode('ascii')


def manifest_payload(archive, size, digest):
    architecture, version = release_identity(archive)
    value = {
        'format': FORMAT,
        'archive': archive.name,
        'platform': f'linux-{architecture}-tauri',
        'version': version,
        'bytes': size,
        'sha256': digest,
    }
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')


def public_key_der(path):
    lines = read_bounded(path, MAX_METADATA_BYTES).splitlines()
    if len(lines) < 3 or lines[0] != b'-----BEGIN PUBLIC KEY-----' or lines[-1] != b'-----END PUBLIC KEY-----':
        raise ValueError('Clé publique Ed25519 au format PEM attendue.')
    der = base64.b64decode(b''.join(lines[1:-1]), validate=True)
    if len(der) != len(ED25519_SPKI_PREFIX) + 32 or not der.startswith(ED25519_SPKI_PREFIX):
        raise ValueError('Clé publique Ed25519 au format PEM attendue.')
    return der


def verify_ed25519(raw, signature, der):
    if len(signature) != SIGNATURE_BYTES:
        raise ValueError('Taille de signature Ed25519 invalide.')
    with tempfile.TemporaryDirectory(prefix='kiara-linux-verification-') as name:
        directory = Path(name)
        payload, signed, key = (directory / n for n in ('payload', 'signature', 'key.der'))
        payload.write_bytes(raw)
        signed.write_bytes(signature)
        key.write_bytes(der)
        try:
            subprocess.run(
                ['openssl', 'pkeyutl', '-verify', '-rawin', '-pubin', '-keyform', 'DER',
                 '-inkey', str(key), '-in', str(payload), '-sigfile', str(signed)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
        except subprocess.CalledProcessError:
            raise ValueError('Signature Ed25519 invalide.') from None
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError('Vérification Ed25519 indisponible. OpenSSL 3 est requis.') from None


def verify_release(archive, public_key, expected_version, architecture, *, legacy=False):
    if release_identity(archive) != (architecture, expected_version):
        raise ValueError('Le nom de l’archive diffère de la version ou de la plateforme attendue.')
    suffix = '.sha256' if legacy else '.manifest.json'
    raw = read_bounded(sidecar(archive, suffix), MAX_METADATA_BYTES)
    signature = read_bounded(sidecar(archive, suffix + '.sig'), SIGNATURE_BYTES)
    verify_ed25519(raw, signature, public_key_der(public_key))

    if legacy:
        digest = raw[:64].decode('ascii')
        if not SHA256.fullmatch(digest) or raw != sha256_payload(archive, digest):
            raise ValueError('Somme signée incompatible avec le nom de l’archive.')
        size = None
    else:
        try:
            manifest = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError('Manifeste de publication JSON invalide.') from None
        if not isinstance(manifest, dict):
            raise ValueError('Manifeste de publication invalide.')
        size, digest = manifest.get('bytes'), manifest.get('sha256')
        if (type(size) is not int or not 0 < size <= MAX_ARCHIVE_BYTES
                or not isinstance(digest, str) or not SHA256.fullmatch(digest)
                or raw != manifest_payload(archive, size, digest)):
            raise ValueError('Manifeste incompatible avec le format, la version ou la plateforme attendue.')
    if archive_fingerprint(archive, size)[1] != digest:
        raise ValueError('Empreinte SHA-256 de l’archive invalide.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--public-key', type=Path, required=True, help='clé de publication approuvée au format PEM')
    parser.add_argument('--version', required=True, help='version attendue, obtenue indépendamment du téléchargement')
    parser.add_argument('--platform', choices=('amd64', 'arm64'), help='architecture attendue, locale par défaut')
    parser.add_argument('--legacy', action='store_true', help='vérifier une ancienne publication sans manifeste')
    args = parser.parse_args(argv)
    architecture = args.platform or {
        'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64',
    }.get(platform.machine().lower())
    if not architecture:
        parser.error('Architecture locale non prise en charge.')
    try:
        verify_release(args.archive, args.public_key, args.version, architecture, legacy=args.legacy)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Archive Kiara Linux refusée. {error}\n')
    print(f'Archive Kiara Linux vérifiée ({args.version}, {architecture}).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

