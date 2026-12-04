"""Build Kiara's local wheel using the locked Python build tools."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_NAME = 'kiara-shared.build-manifest.json'


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def package_files(directory):
    return {
        path.relative_to(directory).as_posix(): path
        for path in directory.rglob('*')
        if '__pycache__' not in path.relative_to(directory).parts and path.is_file()
    }


def source_payload(root):
    shared = root / 'shared'
    files = [shared / 'pyproject.toml']
    if (shared / 'README.md').is_file():
        files.append(shared / 'README.md')
    files.extend(path for path in package_files(shared / 'kiara_shared').values()
                 if path.suffix not in ('.pyc', '.pyo'))
    return {path.relative_to(shared).as_posix(): path.read_bytes() for path in sorted(files)}


def package_members(bundle):
    return [name for name in bundle.namelist() if name.startswith('kiara_shared/') and not name.endswith('/')]


def check_wheel_sources(wheel, source_files):
    with ZipFile(wheel) as bundle:
        members = package_members(bundle)
        python_sources = {name for name in source_files if name.startswith('kiara_shared/') and name.endswith('.py')}
        if len(set(members)) != len(members) or not python_sources or not python_sources.issubset(members):
            raise ValueError('Le contenu Python de la wheel ne correspond pas à ses sources.')
        for name in members:
            if hashlib.sha256(bundle.read(name)).hexdigest() != source_files.get(name):
                raise ValueError(f'La wheel diffère de la source déclarée : {name}')


def build_wheel(python, output, *, root=ROOT):
    commit, timestamp = subprocess.check_output(
        ['git', '-C', str(root), 'show', '-s', '--format=%H%n%ct', 'HEAD'],
        text=True,
    ).splitlines()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='build-', dir=output) as directory:
        stage = Path(directory)
        snapshot = stage / 'source'
        source_files = {}
        for relative, content in source_payload(root).items():
            path = snapshot / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            source_files[relative] = hashlib.sha256(content).hexdigest()
        subprocess.run(
            [str(python), '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check',
             'wheel', '--no-build-isolation', '--no-deps', '--no-index',
             '--wheel-dir', str(stage), str(snapshot)],
            check=True,
            env={**os.environ, 'SOURCE_DATE_EPOCH': timestamp},
        )
        wheel, = stage.glob('kiara_shared-*-py3-none-any.whl')
        check_wheel_sources(wheel, source_files)
        artifact = {
            'name': wheel.name,
            'bytes': wheel.stat().st_size,
            'sha256': sha256(wheel),
        }
        manifest = stage / MANIFEST_NAME
        manifest.write_text(json.dumps({
            'format': 1,
            'source_commit': commit,
            'source_date_epoch': int(timestamp),
            'source_files': source_files,
            'artifact': artifact,
        }, indent=2) + '\n', encoding='utf-8')
        wheel.replace(output / wheel.name)
        manifest.replace(output / MANIFEST_NAME)
    return artifact


def verified_wheel(directory, *, source_root=None):
    manifest = json.loads((directory / MANIFEST_NAME).read_text(encoding='utf-8'))
    artifact = manifest['artifact']
    name = artifact['name']
    if manifest['format'] != 1 or Path(name).name != name or not name.endswith('-py3-none-any.whl'):
        raise ValueError('Manifeste de wheel kiara-shared invalide.')
    wheel = (directory / name).resolve(strict=True)
    if wheel.stat().st_size != artifact['bytes'] or sha256(wheel) != artifact['sha256']:
        raise ValueError('La wheel kiara-shared diffère de son manifeste.')
    source_files = manifest.get('source_files')
    if source_root is not None:
        expected = {name: hashlib.sha256(content).hexdigest()
                    for name, content in source_payload(source_root).items()}
        if source_files != expected:
            raise ValueError('La wheel kiara-shared ne correspond pas aux sources actuelles.')
    if source_files is not None:
        check_wheel_sources(wheel, source_files)
    return wheel, artifact['sha256']


def install_wheel(python, directory, *, installer_python=None):
    wheel, expected_hash = verified_wheel(directory)
    with tempfile.TemporaryDirectory(prefix='install-', dir=directory) as staging:
        requirements = Path(staging) / 'requirements.txt'
        requirements.write_text(
            f'kiara-shared @ {wheel.as_uri()} --hash=sha256:{expected_hash}\n',
            encoding='utf-8',
        )
        command = [str(installer_python or python), '-I', '-B', '-m', 'pip',
                   '--isolated', '--disable-pip-version-check']
        if installer_python is not None:
            command.extend(('--python', str(python)))
        subprocess.run(
            [*command, 'install', '--force-reinstall', '--no-index', '--no-deps',
             '--require-hashes', '-r', str(requirements)],
            check=True,
        )


def check_installed_wheel(directory, *, source_root=None):
    from importlib.metadata import distribution
    from importlib.util import find_spec

    wheel, expected_hash = verified_wheel(directory, source_root=source_root)
    package = distribution('kiara-shared')
    provenance = json.loads(package.read_text('direct_url.json') or '{}')
    if provenance.get('dir_info', {}).get('editable'):
        raise ValueError('kiara-shared est installé en mode éditable.')
    archive = provenance.get('archive_info', {})
    installed_hash = archive.get('hashes', {}).get('sha256')
    if installed_hash is None:
        installed_hash = archive.get('hash', '').removeprefix('sha256=')
    if installed_hash != expected_hash:
        raise ValueError('La provenance de kiara-shared installé ne correspond pas à la wheel vérifiée.')
    installed = Path(package.locate_file('kiara_shared')).resolve()
    spec = find_spec('kiara_shared')
    if spec is None or spec.origin is None or Path(spec.origin).resolve() != installed / '__init__.py':
        raise ValueError('Le constructeur ne résout pas la wheel kiara-shared installée.')
    with ZipFile(wheel) as bundle:
        members = {name.removeprefix('kiara_shared/'): name for name in package_members(bundle)}
        files = package_files(installed)
        if files.keys() != members.keys():
            mismatch = ', '.join(sorted(files.keys() ^ members.keys()))
            raise ValueError(f'Fichiers kiara-shared absents ou inattendus après installation : {mismatch}')
        for relative, path in files.items():
            if path.read_bytes() != bundle.read(members[relative]):
                raise ValueError(f'Fichier kiara-shared modifié après installation : {relative}')
        metadata, = (name for name in bundle.namelist() if name.endswith('.dist-info/METADATA'))
        if Path(package.locate_file(metadata)).read_bytes() != bundle.read(metadata):
            raise ValueError('Les métadonnées kiara-shared installées diffèrent de la wheel.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', type=Path)
    parser.add_argument('--installer-python', type=Path, help='Interpréteur avec pip pour une cible sans pip')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--require-current-source', action='store_true',
                        help='Vérifier que la wheel installée correspond au dossier de travail')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--install', action='store_true')
    mode.add_argument('--check-installed', action='store_true')
    args = parser.parse_args()
    if args.require_current_source and not args.check_installed:
        parser.error('--require-current-source nécessite --check-installed')
    if args.check_installed:
        check_installed_wheel(args.output, source_root=ROOT if args.require_current_source else None)
    else:
        if args.python is None:
            parser.error('--python est requis pour construire ou installer la wheel')
        if args.install:
            install_wheel(args.python, args.output, installer_python=args.installer_python)
        else:
            print(json.dumps(build_wheel(args.python, args.output), indent=2))
