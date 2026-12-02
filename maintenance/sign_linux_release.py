"""Sign a Kiara Linux release manifest and its compatible SHA-256 checksum."""

import argparse
import sys
from pathlib import Path

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

if __package__:
    from .verify_linux_release import (
        archive_fingerprint, manifest_payload, read_bounded, release_identity, sha256_payload, sidecar,
    )
else:
    from verify_linux_release import (
        archive_fingerprint, manifest_payload, read_bounded, release_identity, sha256_payload, sidecar,
    )


ROOT = Path(__file__).resolve().parents[1]


def release_checksum(archive):
    release_identity(archive)
    return sha256_payload(archive, archive_fingerprint(archive)[1])


def sign_release(archive, key, *, public_key_out=None):
    release_identity(archive)
    size, digest = archive_fingerprint(archive)
    expected = sha256_payload(archive, digest)
    checksum = sidecar(archive, '.sha256')
    if read_bounded(checksum, len(expected) + 1) != expected:
        raise ValueError('Le contrôle SHA-256 produit par la construction diffère de l’archive.')

    manifest = manifest_payload(archive, size, digest)
    signature = sidecar(archive, '.sha256.sig')
    outputs = [
        (signature, key.sign(expected)),
        (sidecar(archive, '.manifest.json'), manifest),
        (sidecar(archive, '.manifest.json.sig'), key.sign(manifest)),
    ]
    if public_key_out is not None:
        outputs.append((public_key_out, key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)))

    created = []
    try:
        for path, content in outputs:
            with path.open('xb') as stream:
                created.append(path)
                stream.write(content)
    except OSError:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
    return signature


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--signing-home', type=Path, required=True)
    parser.add_argument('--public-key-out', type=Path)
    args = parser.parse_args(argv)
    sys.path[:0] = [str(ROOT / 'lanceur'), str(ROOT / 'shared')]
    from signing import private

    try:
        key = private(args.signing_home, create=False)
        signature = sign_release(args.archive, key, public_key_out=args.public_key_out)
    except (OSError, ValueError):
        parser.exit(1, 'Signature Linux refusée. Vérifiez le paquet, sa somme, les sorties et la clé de publication existante.\n')
    print(signature)
    print(sidecar(args.archive, '.manifest.json'))
    print(sidecar(args.archive, '.manifest.json.sig'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

