"""Verify and atomically promote a previously signed, qualified Debian package."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'shared'), str(ROOT / 'lanceur')]

from kiara_shared.file_lock import locked
from kiara_shared.history_store import atomic
from kiara_shared.linux_releases import filename, verify
from kiara_shared.releases import version
from signing import public


def fingerprint(stream):
    return hashlib.file_digest(stream, 'sha256').hexdigest()


def promote(deb, metadata, home):
    key = public(home, create=False)
    raw = metadata.read_bytes()
    release = verify(json.loads(raw), key)
    folder = home / 'installateurs' / 'linux'
    folder.mkdir(parents=True, exist_ok=True)
    pointer = folder / 'amd64.json'
    target = folder / filename(release)
    if deb.name != target.name or deb.stat().st_size != release['bytes']:
        raise ValueError('Paquet incompatible avec le manifeste.')
    with locked(pointer):
        if pointer.exists():
            previous = verify(json.loads(pointer.read_bytes()), key)
            if previous != release and (version(release['version']), release['revision']) <= (
                    version(previous['version']), previous['revision']):
                raise ValueError('Une révision supérieure est nécessaire.')
        if target.exists():
            with target.open('rb') as stream:
                if fingerprint(stream) != release['sha256']:
                    raise ValueError('Une autre archive existe déjà pour cette révision.')
        else:
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as pending:
                temporary = Path(pending.name)
            try:
                with deb.open('rb') as source, temporary.open('wb') as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                    output.flush()
                    os.fsync(output.fileno())
                with temporary.open('rb') as stream:
                    if fingerprint(stream) != release['sha256']:
                        raise ValueError('Empreinte du paquet Debian invalide.')
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
        atomic(pointer, raw)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('deb', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--home', type=Path, required=True)
    args = parser.parse_args()
    print(promote(args.deb, args.manifest, args.home))
