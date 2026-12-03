"""Install and verify the pinned Windows Go distribution before it is used."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
GO_ORIGIN = 'https://go.dev/dl/'
CHUNK = 1024 * 1024


def _paths(root):
    client = Path(root) / 'client-qwen'
    spec = json.loads((client / 'wireguard-toolchain.json').read_text(encoding='utf-8'))
    version, sha256 = spec['version'], spec['sha256']
    if not re.fullmatch(r'go1\.\d+\.\d+', version) or not re.fullmatch('[a-f0-9]{64}', sha256):
        raise ValueError('Version ou empreinte de la distribution Go invalide.')
    tools = client / 'wireguard-tools'
    return tools / (version + '.windows-amd64.zip'), tools / 'versions' / version, sha256


def _is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _ordinary_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or _is_link(info):
        raise ValueError(f'Répertoire Go inattendu : {path}')


@contextmanager
def _verified_zip(path, expected):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _is_link(info):
        raise ValueError(f'Archive Go inattendue : {path}')
    with path.open('rb') as source:
        digest = hashlib.sha256()
        for block in iter(lambda: source.read(CHUNK), b''):
            digest.update(block)
        if digest.hexdigest() != expected:
            raise ValueError(f'Empreinte de l’archive Go invalide : {path}')
        source.seek(0)
        with zipfile.ZipFile(source) as packed:
            yield packed


def _members(packed):
    files, directories = {}, set()
    paths = {}
    seen = set()
    for item in packed.infolist():
        # ZipInfo normalizes backslashes on Windows and trims embedded NULs.
        # Inspect the name from the archive before those transformations.
        name = item.orig_filename.removesuffix('/')
        parts = name.split('/')
        if (
            parts[0] != 'go' or re.search(r'[\x00\\:<>"|?*]', name)
            or any(not part or part.endswith((' ', '.')) or PureWindowsPath(part).is_reserved() for part in parts)
            or stat.S_ISLNK(item.external_attr >> 16)
            or item.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or name in seen
        ):
            raise ValueError(f'Entrée Go inattendue : {item.filename}')
        seen.add(name)
        for depth in range(1, len(parts) + 1):
            segment = '/'.join(parts[:depth])
            if paths.setdefault(segment.casefold(), segment) != segment:
                raise ValueError(f'Collision de chemins dans l’archive Go : {segment}')
            if depth < len(parts) or item.is_dir():
                directories.add(segment)
        if not item.is_dir():
            files[name] = item
    if not {'go/bin/go.exe', 'go/VERSION'} <= files.keys() or directories.intersection(files):
        raise ValueError('Structure de l’archive Go invalide.')
    return files, directories


def _verify_tree(target, packed, members=None):
    files, directories = _members(packed) if members is None else members
    _ordinary_directory(target)
    pending = [(target, '')]
    while pending:
        parent, prefix = pending.pop()
        with os.scandir(parent) as entries:
            for entry in entries:
                name = prefix + entry.name
                info = entry.stat(follow_symlinks=False)
                if _is_link(info):
                    raise ValueError(f'Lien inattendu dans le cache Go : {name}')
                if stat.S_ISDIR(info.st_mode) and name in directories:
                    directories.remove(name)
                    pending.append((entry.path, name + '/'))
                    continue
                item = files.pop(name, None)
                if item is None or not stat.S_ISREG(info.st_mode) or info.st_size != item.file_size:
                    raise ValueError(f'Entrée inattendue dans le cache Go : {name}')
                with packed.open(item) as expected, open(entry.path, 'rb') as actual:
                    for block in iter(lambda: expected.read(CHUNK), b''):
                        if actual.read(len(block)) != block:
                            raise ValueError(f'Fichier modifié dans le cache Go : {name}')
                    if actual.read(1):
                        raise ValueError(f'Fichier modifié dans le cache Go : {name}')
    if files or directories:
        missing = min(files.keys() | directories)
        raise ValueError(f'Fichier ou répertoire manquant dans le cache Go : {missing}')


def verify_windows_go(root=ROOT):
    """Return the executable path after an offline check of the entire installed tree."""
    archive, target, sha256 = _paths(root)
    for path in (archive.parent.parent, archive.parent, target.parent):
        _ordinary_directory(path)
    with _verified_zip(archive, sha256) as packed:
        _verify_tree(target, packed)
    return target / 'go/bin/go.exe'


def _prepare_windows_go(root):
    archive, target, sha256 = _paths(root)
    _ordinary_directory(archive.parent.parent)
    archive.parent.mkdir(exist_ok=True)
    _ordinary_directory(archive.parent)
    target.parent.mkdir(exist_ok=True)
    _ordinary_directory(target.parent)
    if not os.path.lexists(archive):
        with tempfile.TemporaryDirectory(prefix='.go-archive-', dir=archive.parent) as temp:
            download = Path(temp) / archive.name
            urllib.request.urlretrieve(GO_ORIGIN + archive.name, download)
            with _verified_zip(download, sha256):
                pass
            if not os.path.lexists(archive):
                download.replace(archive)
    if os.path.lexists(target):
        return verify_windows_go(root)
    with _verified_zip(archive, sha256) as packed:
        members = _members(packed)
        with tempfile.TemporaryDirectory(prefix='.go-install-', dir=target.parent) as temp:
            stage = Path(temp) / 'distribution'
            stage.mkdir()
            packed.extractall(stage)
            _verify_tree(stage, packed, members)
            if stage.resolve().parent != Path(temp).resolve() or target.resolve().parent != target.parent.resolve():
                raise ValueError('Destination de la distribution Go inattendue.')
            try:
                stage.rename(target)
            except FileExistsError:
                return verify_windows_go(root)
    return target / 'go/bin/go.exe'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true', help='Vérifier le cache Go hors ligne.')
    args = parser.parse_args()
    print(verify_windows_go() if args.verify_only else _prepare_windows_go(ROOT))


if __name__ == '__main__':
    main()
