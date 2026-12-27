"""Sign the final Debian installer for the authenticated Kiara update channel."""
import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'shared'), str(ROOT / 'lanceur')]

from kiara_shared.linux_releases import canonical, filename, verify
from signing import private, public


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('deb', type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--revision', type=int, required=True)
    parser.add_argument('--signing-home', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.deb.open('rb') as stream:
        manifest = dict(version=args.version, revision=args.revision, platform='linux-amd64-deb',
                        bytes=stream.seek(0, 2))
        stream.seek(0)
        manifest['sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
    if args.deb.name != filename(manifest):
        parser.error('Nom du paquet incompatible avec la version ou la révision.')
    key = private(args.signing_home, create=False)
    manifest['signature'] = base64.b64encode(key.sign(canonical(manifest))).decode('ascii')
    verify(manifest, public(args.signing_home, create=False))
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(manifest, output, indent=2)
        output.write('\n')


if __name__ == '__main__':
    main()
