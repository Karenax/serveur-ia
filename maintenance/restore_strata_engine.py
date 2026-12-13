"""Restore a pinned Kiara Strata engine or verify an existing installation."""
import argparse
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
RECOVERY = ROOT / 'dependances/strata-recovery.json'
sys.path.insert(0, str(ROOT / 'lanceur'))
from strata_engine import pinned_engines, sha256, verify_component_manifest, verify_installed as verify_bundle


def verify_installed(directory):
    return verify_bundle(directory, RECOVERY)


def restore(archive, destination):
    size = archive.stat().st_size
    candidates = [engine for engine in pinned_engines(RECOVERY) if engine['bytes'] == size]
    archive_digest = sha256(archive) if candidates else None
    spec = next((engine for engine in candidates if engine['sha256'] == archive_digest), None)
    if spec is None:
        raise ValueError(f'Archive Strata inattendue. Sources approuvées dans {RECOVERY}')
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f'Le dossier de restauration existe déjà : {destination}')

    manifest_path = ROOT / spec['component_manifest']
    manifest_bytes = manifest_path.read_bytes()
    expected = verify_component_manifest(manifest_bytes, spec)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='strata-restore-', dir=destination.parent) as temp:
        stage = Path(temp) / 'engine'
        stage.mkdir()
        restored = set()
        with tarfile.open(archive, 'r:gz') as bundle:
            for member in bundle:
                member_path = PurePosixPath(member.name)
                name = member_path.as_posix()
                if name not in expected:
                    name = member_path.name
                if name not in expected:
                    continue
                entry = expected[name]
                if name in restored or not member.isfile() or member.size != entry['bytes']:
                    raise ValueError(f'Entrée Strata inattendue : {member.name}')
                output = stage / name
                output.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source, output.open('xb') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                if sha256(output) != entry['sha256']:
                    raise ValueError(f'Empreinte invalide dans le moteur Strata : {name}')
                restored.add(name)
        missing = expected.keys() - restored
        if missing:
            raise ValueError(f'Fichiers Strata manquants : {", ".join(sorted(missing))}')
        (stage / 'engine-component.json').write_bytes(manifest_bytes)
        stage.rename(destination)

    return {
        'engine': spec['version'],
        'build_id': spec['build_id'],
        'archive_sha256': archive_digest,
        'manifest_sha256': spec['component_manifest_sha256'],
        'destination': str(destination),
        'files_verified': sorted(restored),
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--archive', type=Path)
    mode.add_argument('--installed', type=Path)
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    if args.installed is not None:
        if args.destination is not None:
            parser.error('--destination est réservé à --archive')
        result = verify_installed(args.installed)
    else:
        if args.destination is None:
            parser.error('--archive exige --destination')
        result = restore(args.archive, args.destination)
    print(json.dumps(result, indent=2))
