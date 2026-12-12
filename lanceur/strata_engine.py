"""Verify native Strata distributions against the Kiara recovery catalogue."""

import hashlib
import json
from pathlib import Path


RECOVERY = Path(__file__).resolve().parents[1] / 'dependances/strata-recovery.json'


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def pinned_engines(catalogue):
    recovery = json.loads(catalogue.read_text(encoding='utf-8'))
    return [recovery['engine'], *recovery.get('historical_engines', [])]


def verify_component_manifest(contents, spec):
    digest = hashlib.sha256(contents).hexdigest()
    if digest != spec['component_manifest_sha256']:
        raise ValueError('Empreinte invalide du manifeste du moteur Strata.')
    manifest = json.loads(contents)
    if (manifest['version'], manifest['build_id']) != (spec['version'], spec['build_id']):
        raise ValueError('Le manifeste du moteur Strata ne correspond pas à la version épinglée.')
    return {entry['path']: entry for entry in manifest['files']}


def verify_installed(directory, catalogue=RECOVERY, *, expected_version=None):
    directory = directory.resolve(strict=True)
    manifest_path = directory / 'engine-component.json'
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError(f'Manifeste Strata absent ou invalide : {manifest_path}')
    manifest_bytes = manifest_path.read_bytes()
    manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
    recovery = json.loads(catalogue.read_text(encoding='utf-8'))
    specs = [recovery['engine'], *recovery.get('historical_engines', []), *recovery.get('installed_manifests', [])]
    spec = next((engine for engine in specs
                 if engine['component_manifest_sha256'] == manifest_digest), None)
    if spec is None:
        raise ValueError(f'Manifeste Strata inattendu. Sources approuvées dans {catalogue}')
    if expected_version is not None and spec['version'] != expected_version:
        raise ValueError(f'Le moteur Strata ne correspond pas à la version attendue {expected_version}.')
    expected = verify_component_manifest(manifest_bytes, spec)
    for name, entry in expected.items():
        path = directory / name
        if not path.is_relative_to(directory) or path.resolve() != path or not path.is_file() or path.stat().st_size != entry['bytes']:
            raise ValueError(f'Fichier Strata absent ou de taille inattendue : {name}')
        if sha256(path) != entry['sha256']:
            raise ValueError(f'Empreinte invalide dans le moteur Strata : {name}')
    for path in directory.iterdir():
        if path.suffix.casefold() in {'.dll', '.exe'} and path.name not in expected:
            raise ValueError(f'Composant natif hors manifeste : {path.name}')
    return {
        'engine': spec['version'],
        'build_id': spec['build_id'],
        'manifest_sha256': manifest_digest,
        'directory': str(directory),
        'files_verified': [expected[name] for name in sorted(expected)],
    }
