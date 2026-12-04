"""Build a dependency inventory from verified pins and scan public versions using OSV."""
import argparse
from collections import defaultdict
import hashlib
import itertools
import json
from pathlib import Path
import re
import tomllib
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from verrous_runtime import ROOT, OUT, normalize_package, verified_hermes_pyav_lock, verified_lock


PYTHON_REQUIREMENTS = {
    'server': ('agent/requirements.txt', 'agent/requirements-audio.txt', 'agent/requirements-pdf.txt'),
    'windows': ('agent/requirements-audio.txt', 'client-voice/requirements-max-asr.txt',
                'client-voice/requirements-max-tts.txt', 'client-voice/requirements-max-build.txt',
                'client-voice/requirements-max-realtime.lock'),
    'linux': ('client-linux/requirements.lock',),
    'dev': ('client-qwen/requirements-dev.txt',
            'dependances/Strata-src-nouveaux/strata-bootstrap.lock',
            'dependances/Strata-src-nouveaux/strata-cuda.lock'),
}
RUNTIMES = {
    'server': ('strata', 'eg2', 'eg2-gpu', 'voix-serveur', 'hermes-fred'),
    'windows': ('construction-windows', 'conversation-windows'),
}
PURL_TYPES = {'PyPI': 'pypi', 'npm': 'npm', 'crates.io': 'cargo', 'Go': 'golang', 'Maven': 'maven'}


def inventory(scope):
    records = defaultdict(set)

    def add(ecosystem, name, version, path):
        if ecosystem == 'PyPI':
            name = normalize_package(name)
        records[(ecosystem, name, version)].add(Path(path).relative_to(ROOT).as_posix())

    manifest = json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    selected = {'server', 'windows', 'linux', 'android', 'dev'} if scope == 'all' else {scope}
    for target in sorted(selected):
        for profile in RUNTIMES.get(target, ()):
            lock = verified_lock(profile, manifest=manifest)
            for name, version in manifest['environments'][profile]['packages'].items():
                add('PyPI', name, version, lock)
            if profile == 'hermes-fred':
                variant_lock, variant_packages = verified_hermes_pyav_lock(manifest)
                for name, version in variant_packages.items():
                    add('PyPI', name, version, variant_lock)
        for requirement in PYTHON_REQUIREMENTS.get(target, ()):
            lock = ROOT/requirement
            text = lock.read_text(encoding='utf-8')
            for name, version in re.findall(r'^([a-zA-Z0-9._-]+)==([^\s;]+)', text, re.M):
                add('PyPI', name, version, lock)

    if 'windows' in selected:
        lock = ROOT / 'client-voice/max-torch-wheels.json'
        variants = json.loads(lock.read_text(encoding='utf-8'))
        for wheels in variants.values():
            for name, wheel in wheels.items():
                filename = Path(unquote(urlsplit(wheel['url']).path)).name
                match = re.fullmatch(rf'{re.escape(name)}-([^-]+)-[^-]+-[^-]+-[^-]+\.whl', filename)
                if match is None or re.fullmatch(r'[0-9a-f]{64}', wheel['sha256']) is None:
                    raise ValueError(f'Wheel Max Windows non verrouillée : {filename}')
                add('PyPI', name, match[1].split('+', 1)[0], lock)

    if selected & {'server', 'windows'}:
        from yaml import safe_load
        lock = ROOT/'agent/web/pnpm-lock.yaml'
        pnpm = safe_load(lock.read_text(encoding='utf-8'))
        for pin in pnpm['packages']:
            name, version = pin.rsplit('@', 1)
            add('npm', name, version, lock)
    if scope == 'all':
        lock = ROOT/'client-qwen/package-lock.json'
        data = json.loads(lock.read_text(encoding='utf-8'))
        for relative, row in data['packages'].items():
            if relative and 'version' in row:
                add('npm', row.get('name') or relative.rsplit('node_modules/', 1)[-1], row['version'], lock)
    if selected & {'windows', 'linux'}:
        lock = ROOT/'client-tauri/Cargo.lock'
        with lock.open('rb') as stream:
            for row in tomllib.load(stream)['package']:
                if row.get('source', '').startswith('registry+'):
                    add('crates.io', row['name'], row['version'], lock)
    if selected & {'windows', 'linux', 'android'}:
        lock = ROOT/'client-qwen/wireguard-bridge/go.sum'
        for line in lock.read_text(encoding='utf-8').splitlines():
            if line.strip():
                name, version, _ = line.split()
                if not version.endswith('/go.mod'):
                    add('Go', name, version, lock)
    if 'android' in selected:
        lock = ROOT/'client-android/gradle/verification-metadata.xml'
        for row in ET.parse(lock).findall('.//{*}component'):
            add('Maven', row.attrib['group']+':'+row.attrib['name'], row.attrib['version'], lock)
    return dict(sorted(records.items()))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def cyclone_dx(records, scope, artifact, installer_inputs):
    components = []
    for (ecosystem, name, version), paths in records.items():
        identifier = name.replace(':', '/', 1) if ecosystem == 'Maven' else name
        purl = f'pkg:{PURL_TYPES[ecosystem]}/{quote(identifier, safe="/")}@{quote(version, safe="")}'
        components.append({'type': 'library', 'name': name, 'version': version, 'purl': purl, 'bom-ref': purl,
                           'properties': [{'name': 'kiara:lockfile', 'value': source} for source in sorted(paths)]})
    target = {'type': 'application', 'name': 'Kiara ' + scope}
    coverage = 'resolved lockfile inventory'
    if artifact:
        sha = digest(artifact)
        target.update(name=artifact.name, hashes=[{'alg': 'SHA-256', 'content': sha}], **{'bom-ref': 'sha256:'+sha})
    if installer_inputs:
        if not artifact:
            raise ValueError('Le manifeste de l’installateur doit être associé à son artefact.')
        manifest = json.loads(installer_inputs.read_text(encoding='utf-8'))
        if manifest.get('format') != 1 or manifest['installer'] != artifact.name or manifest['installer_sha256'] != sha:
            raise ValueError('Le manifeste des composants ne correspond pas à l’installateur.')
        for record in manifest['inputs']:
            sha = record['bundled_sha256']
            if re.fullmatch(r'[0-9a-f]{64}', sha) is None:
                raise ValueError('Empreinte de composant Windows invalide.')
            components.append({'type': 'file', 'name': record['name'], 'bom-ref': record['name']+':'+sha,
                               'hashes': [{'alg': 'SHA-256', 'content': sha}]})
        coverage += ' and verified NSIS sidecar inputs'
    return {'bomFormat': 'CycloneDX', 'specVersion': '1.6', 'version': 1,
            'metadata': {'component': target, 'properties': [{'name': 'kiara:coverage', 'value': coverage}]},
            'components': components}


def scan_osv(records):
    affected = []
    for block in itertools.batched(records, 100):
        pending = [(key, None) for key in block]
        while pending:
            queries = [{'package': {'ecosystem': ecosystem, 'name': name}, 'version': version,
                        **({'page_token': token} if token else {})}
                       for (ecosystem, name, version), token in pending]
            request = Request('https://api.osv.dev/v1/querybatch',
                              data=json.dumps({'queries': queries}).encode(),
                              headers={'Content-Type': 'application/json'})
            with urlopen(request, timeout=30) as reply:
                results = json.load(reply)['results']
            if len(results) != len(pending):
                raise ValueError('Réponse OSV incomplète.')
            next_page = []
            for (key, _), result in zip(pending, results, strict=True):
                if result.get('vulns'):
                    ecosystem, name, version = key
                    affected.append({'ecosystem': ecosystem, 'package': name, 'version': version,
                                     'sources': sorted(records[key]), 'ids': [v['id'] for v in result['vulns']]})
                if result.get('next_page_token'):
                    next_page.append((key, result['next_page_token']))
            pending = next_page
    return {'passed': not affected, 'checked_versions': len(records), 'affected': affected}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=('all', 'server', 'windows', 'linux', 'android'), default='all')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--artifact', type=Path)
    parser.add_argument('--installer-inputs', type=Path)
    parser.add_argument('--scan-report', type=Path)
    args = parser.parse_args()
    packages = inventory(args.scope)
    write_json(args.output, cyclone_dx(packages, args.scope, args.artifact, args.installer_inputs))
    print(f'{len(packages)} versions inventoriées : {args.output}')
    if args.scan_report:
        report = scan_osv(packages)
        write_json(args.scan_report, report)
        print(f'{len(report["affected"])} entrées signalées par OSV : {args.scan_report}')
        if not report['passed']:
            raise SystemExit(1)
