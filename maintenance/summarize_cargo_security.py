"""Locate the Rust advisories from OSV in the supported Cargo release graphs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tomllib

from dependency_inventory import ROOT, write_json


LOCK_SOURCE = 'client-tauri/Cargo.lock'
FEATURE = 'tauri/custom-protocol'
EDGES = 'normal,build'
PACKAGE = re.compile(r'^([A-Za-z0-9_-]+) v(\S+)(?:\s|$)')


def targets_for(host):
    if host.endswith('-pc-windows-msvc'):
        return ('x86_64-pc-windows-msvc',)
    if host in ('x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'):
        return ('x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu')
    raise ValueError(f'Hôte Cargo non couvert par les livraisons Kiara ({host}).')


def cargo_output(cargo, arguments, root, env):
    result = subprocess.run([cargo, *arguments], cwd=root, env=env, capture_output=True,
                            encoding='utf-8', errors='replace', timeout=60)
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ValueError(detail[:1600] or f'Cargo a terminé avec le code {result.returncode}.')
    return result.stdout


def summarize(report_bytes, root, cargo, cargo_home=None):
    report = json.loads(report_bytes)
    affected = [row for row in report['affected']
                if row['ecosystem'] == 'crates.io' and LOCK_SOURCE in row['sources']]
    result = {'osv_report_sha256': hashlib.sha256(report_bytes).hexdigest(),
              'feature': FEATURE, 'edges': EDGES, 'targets': {}, 'findings': affected}
    if not affected:
        return result

    env = os.environ.copy()
    cache = cargo_home or root / 'toolchain/cargo-veille'
    if cargo_home or cache.is_dir():
        env['CARGO_HOME'] = str(cache.resolve())
    manifest = root / 'client-tauri/Cargo.toml'
    lock = root / LOCK_SOURCE
    snapshots = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (manifest, lock)}
    result['cargo_lock_sha256'] = snapshots[lock]
    result['cargo_manifest_sha256'] = snapshots[manifest]
    package = tomllib.loads(manifest.read_text(encoding='utf-8'))['package']
    root_package = (package['name'], package['version'])
    for row in affected:
        row['selected'] = {}
    try:
        version = cargo_output(cargo, ['-Vv'], root, env)
        host = re.search(r'^host: (\S+)$', version, re.M)
        if host is None:
            raise ValueError('Hôte Cargo absent de la sortie de version.')
        result['cargo_version'] = version.splitlines()[0]
        result['host'] = host[1]
        targets = targets_for(result['host'])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        result['error'] = str(error)
        return result

    for target in targets:
        try:
            tree = cargo_output(cargo, ['tree', '--manifest-path', str(manifest), '--locked', '--offline',
                                      '--target', target, '--edges', EDGES, '--features', FEATURE,
                                      '--prefix', 'none', '--format', '{p}', '--color', 'never'], root, env)
            lines = [PACKAGE.match(row) for row in tree.splitlines() if row.strip()]
            if any(match is None for match in lines):
                raise ValueError('Sortie du graphe Cargo illisible.')
            packages = {match.groups() for match in lines}
            if root_package not in packages:
                raise ValueError('Le graphe ne contient pas le paquet Kiara demandé.')
            if any(hashlib.sha256(path.read_bytes()).hexdigest() != digest for path, digest in snapshots.items()):
                raise ValueError('Le manifeste ou le verrou a changé pendant la résolution Cargo.')
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            result['targets'][target] = {'checked': False, 'error': str(error)}
            for row in affected:
                row['selected'][target] = None
            continue
        result['targets'][target] = {'checked': True, 'packages': len(packages),
                                     'graph_sha256': hashlib.sha256(tree.encode()).hexdigest()}
        for row in affected:
            row['selected'][target] = (row['package'], row['version']) in packages
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--cargo', default='cargo')
    parser.add_argument('--cargo-home', type=Path)
    args = parser.parse_args()
    if args.report.resolve() == args.output.resolve():
        parser.error('Utiliser un fichier distinct du relevé OSV.')
    result = summarize(args.report.read_bytes(), args.root.resolve(), args.cargo, args.cargo_home)
    write_json(args.output, result)
    if 'error' in result or any(not target['checked'] for target in result['targets'].values()):
        raise SystemExit(1)
