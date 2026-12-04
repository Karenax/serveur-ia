"""Verify the exact voice tree before the Windows packager consumes it."""
import argparse
import hashlib
import json
from pathlib import Path


INDEX = 'native-manifest.json'


def verify(root):
    root = root.resolve(strict=True)
    manifest_path = root/INDEX
    if manifest_path.is_symlink() or manifest_path.is_junction():
        raise ValueError('Lien inattendu pour le manifeste vocal.')
    expected = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
    files = {}
    for path in root.rglob('*'):
        if path.is_symlink() or path.is_junction():
            raise ValueError(f'Lien inattendu dans les ressources vocales : {path.relative_to(root)}')
        if path.is_file() and path != manifest_path:
            files[path.relative_to(root).as_posix()] = path
    if not expected or files.keys() != expected.keys():
        difference = sorted(files.keys() ^ expected.keys())
        raise ValueError(f'Inventaire vocal incomplet ({len(difference)} écarts) : {", ".join(difference[:6])}')
    wrong = []
    for name in sorted(files):
        path = files[name]
        with path.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if path.stat().st_size != expected[name]['bytes'] or actual != expected[name]['sha256']:
            wrong.append(name)
    if wrong:
        raise ValueError(f'{len(wrong)} fichiers vocaux non conformes : {", ".join(wrong[:6])}')
    return len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    print(f'{verify(args.directory)} fichiers vocaux vérifiés.')
