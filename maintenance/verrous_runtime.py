"""Create runtime locks from installed packages and PyPI hashes, or check them offline."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
from datetime import date
import re
import subprocess
import sys
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'dependances/verrous'
HERMES_PYAV_LOCK = 'hermes-fred-pyav-18.1.1.requirements.txt'
HERMES_PYAV_RUNTIME_LOCK = Path('toolchain/hermes-security-runtime/.kiara-pyav-18.1.1/requirements.txt')
FIXED_ENVIRONMENTS = {
    'eg2': 'toolchain/eg2-python/Scripts/python.exe',
    'voix-serveur': 'toolchain/phonon-server-python/Scripts/python.exe',
    'conversation-windows': 'toolchain/conversation-client-python/Scripts/python.exe',
    'construction-windows': 'toolchain/build-python/Scripts/python.exe',
}
PROFILES = ('strata', 'eg2', 'eg2-gpu', 'voix-serveur', 'conversation-windows',
            'hermes-fred', 'construction-windows')


def environment(name):
    if name == 'strata' and os.environ.get('KIARA_RUNTIME_PYTHON'):
        return Path(os.environ['KIARA_RUNTIME_PYTHON']).expanduser().resolve()
    if name in FIXED_ENVIRONMENTS:
        return ROOT / FIXED_ENVIRONMENTS[name]
    for directory in (ROOT / 'client-qwen', ROOT / 'lanceur'):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    if name == 'strata':
        from core import HOME, PYTHON, read_strata_http_runtime, resolve_strata_http_runtime
        pointer = read_strata_http_runtime(HOME)
        if pointer is None:
            return PYTHON
        python, _ = resolve_strata_http_runtime(pointer)
        return python
    if name == 'eg2-gpu':
        from eg2_runtime import configuration
        return ROOT / configuration().get('python', 'toolchain/eg2-gpu-benchmark-python-20261104/Scripts/python.exe')
    if name == 'hermes-fred':
        from hermes_service import installation
        return installation()['python']
    raise KeyError(name)


def environments():
    return {name: environment(name) for name in PROFILES}


def normalize_package(name):
    return re.sub(r'[-_.]+', '-', name.lower())


def inventory(python):
    # Some development venvs inherit a tooling site-packages directory. Resolve
    # each name through Python's import priority instead of retaining the last
    # duplicate distribution enumerated from the fallback directory.
    code="import importlib.metadata as m,json;names=dict.fromkeys(d.metadata['Name'] for d in m.distributions());print(json.dumps({n:m.version(n) for n in names}))"
    installed = json.loads(subprocess.check_output([str(python),'-B','-c',code],text=True))
    return {normalize_package(name): version for name, version in installed.items()}

def public_hashes(item):
    name,version=item
    if name in {'hermes-agent','artifact-tool-v2','kiara-shared'}:
        return item,{'local_or_tooling':True}
    with urllib.request.urlopen('https://pypi.org/pypi/'+name+'/'+version+'/json',timeout=30) as response:
        metadata=json.load(response)
    hashes=sorted({f['digests']['sha256'] for f in metadata['urls'] if not f.get('yanked')})
    if not hashes:raise ValueError('Aucune distribution publique non retirée : '+name)
    return item,{'hashes':hashes}

def create():
    OUT.mkdir(parents=True,exist_ok=True)
    definitions = json.loads((OUT/'profils.json').read_text(encoding='utf-8-sig'))
    installed={name:inventory(python) for name,python in environments().items()}
    pairs=sorted({pair for packages in installed.values() for pair in packages.items()})
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        artifacts=dict(pool.map(public_hashes,pairs))
    manifest={'format':1,'environments':{},'local_exclusions':definitions['local_exclusions'],
              'local_artifacts':local_artifacts(definitions)}
    for name,packages in installed.items():
        lines=['# Versions installées et vérifiées le '+date.today().isoformat()+'.',
               '# Installation dans un environnement neuf : pip install --require-hashes -r ce-fichier.']
        public={}
        for package,version in sorted(packages.items()):
            record=artifacts[(package,version)]
            if record.get('local_or_tooling'):
                lines.append('# '+package+'=='+version+' : source locale / outil hors application.')
                continue
            public[package]=version
            lines.append(package+'=='+version+' \\\n'+' \\\n'.join('    --hash=sha256:'+value for value in record['hashes']))
        path=OUT/(name+'.requirements.txt')
        path.write_text('\n'.join(lines)+'\n', encoding='utf-8', newline='\n')
        manifest['environments'][name]={'packages':public,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Verrous et empreintes publiques générés pour '+str(len(installed))+' environnements.')

def verified_lock(name, *, manifest=None):
    if manifest is None:
        manifest = json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    path = OUT/(name+'.requirements.txt')
    expected = manifest['environments'][name]['sha256']
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != expected:
        raise ValueError(f'Empreinte inattendue pour {path.name}.')
    return path


def verified_hermes_pyav_lock(manifest):
    lock = OUT / HERMES_PYAV_LOCK
    expected = manifest['runtime_variants'][HERMES_PYAV_LOCK]
    contents = lock.read_bytes()
    if hashlib.sha256(contents).hexdigest() != expected:
        raise ValueError(f'Empreinte inattendue pour {lock.name}.')
    packages = dict(re.findall(r'^([a-z0-9_.-]+)==([^\s;]+)', contents.decode('utf-8'), re.M))
    return lock, packages


def verify_hermes_pointer(lock, manifest):
    baseline = manifest['environments']['hermes-fred']
    pointer = ROOT/'toolchain/hermes-security-runtime/runtime.json'
    data = json.loads(pointer.read_text(encoding='utf-8-sig'))
    selected = (ROOT / data['runtime_lock']).resolve()
    if selected == lock.resolve():
        if data['runtime_lock_sha256'] != baseline['sha256']:
            raise ValueError('Empreinte du verrou Hermes incohérente dans runtime.json.')
        return baseline['packages']
    if selected != (ROOT / HERMES_PYAV_RUNTIME_LOCK).resolve():
        raise ValueError('Le pointeur Hermes ne référence aucun verrou approuvé.')
    expected = manifest['runtime_variants'][HERMES_PYAV_LOCK]
    if data['runtime_lock_sha256'] != expected or hashlib.sha256(selected.read_bytes()).hexdigest() != expected:
        raise ValueError('Empreinte du verrou PyAV Hermes incohérente.')
    _, packages = verified_hermes_pyav_lock(manifest)
    return packages


def local_artifacts(manifest):
    artifacts = manifest.get('local_artifacts', {})
    if not isinstance(artifacts, dict) or set(artifacts) - {'kiara-shared'}:
        raise ValueError('Déclaration des artefacts Python locaux invalide.')
    if artifacts.keys() & set(manifest['local_exclusions']):
        raise ValueError('Un artefact Python contrôlé figure aussi dans les exclusions.')
    if not artifacts:
        return artifacts
    shared = artifacts['kiara-shared']
    if (not isinstance(shared, dict) or shared.keys() != {'version', 'manifest', 'wheelhouses'}
            or not isinstance(shared['version'], str) or not re.fullmatch(r'\d+\.\d+\.\d+', shared['version'])
            or shared['manifest'] != 'kiara-shared.build-manifest.json'):
        raise ValueError('Déclaration de la wheel kiara-shared invalide.')
    wheelhouses = shared['wheelhouses']
    if (not isinstance(wheelhouses, dict)
            or wheelhouses.keys() != {'strata', 'eg2', 'eg2-gpu', 'construction-windows'}
            or any(not isinstance(wheelhouses[name], str) or not wheelhouses[name]
                   or Path(wheelhouses[name]).drive or Path(wheelhouses[name]).root
                   or '..' in Path(wheelhouses[name]).parts
                   for name in ('strata', 'construction-windows'))
            or any(wheelhouses[name] is not None for name in ('eg2', 'eg2-gpu'))):
        raise ValueError('Wheelhouses des profils kiara-shared invalides.')
    return artifacts


def verify_shared_installation(profile, python, artifact, fallback):
    wheel_profile = 'strata' if profile == 'lanceur' else profile
    relative = artifact['wheelhouses'][wheel_profile]
    # The Strata HTTP pointer resolves to <runtime>/python/python.exe.
    bundled = relative is None or (profile == 'strata' and python.parent.name.lower() == 'python')
    canonical = python.parent.parent / 'local-wheels' if bundled else ROOT / relative
    alternatives = [canonical, fallback]
    if profile == 'strata':
        alternatives.append(ROOT / relative)
    wheelhouse = next((path for path in alternatives if path and (path / artifact['manifest']).is_file()), None)
    if wheelhouse is None or not (wheelhouse / artifact['manifest']).is_file():
        locations = f'{canonical}' if fallback is None else f'{canonical} et {fallback}'
        raise FileNotFoundError(
            f'Manifeste {artifact["manifest"]} absent pour {profile} ({locations}). '
            'Indiquez le répertoire de la wheel vérifiée avec --shared-wheel.'
        )
    result = subprocess.run(
        [str(python), '-I', '-B', '-X', 'utf8', str(ROOT/'maintenance/build_shared_wheel.py'),
         '--check-installed', '--output', str(wheelhouse)],
        capture_output=True, encoding='utf-8', timeout=60,
    )
    if result.returncode:
        messages = result.stderr.strip().splitlines() or result.stdout.strip().splitlines()
        details = messages[-1] if messages else f'Code de sortie {result.returncode}.'
        raise ValueError(f'Contrôle de kiara-shared pour {profile} ({wheelhouse}) : {details}')
    return str(wheelhouse)


def configured_launcher_python():
    data_directory = Path(os.environ.get('KIARA_DATA_DIR') or (ROOT / 'lanceur'))
    pointer = data_directory / 'launcher-runtime.json'
    try:
        selection = json.loads(pointer.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return None
    if not isinstance(selection, dict) or type(selection.get('format')) is not int or selection['format'] != 1:
        raise ValueError('Configuration du Python du lanceur invalide.')
    relative = selection.get('python')
    expected = selection.get('sha256')
    if (not isinstance(relative, str) or not relative or PureWindowsPath(relative).anchor
            or any(char in relative for char in ':*?') or not isinstance(expected, str)
            or not re.fullmatch(r'[0-9a-f]{64}', expected, re.IGNORECASE)):
        raise ValueError('Configuration du Python du lanceur invalide.')
    toolchain = (ROOT / 'toolchain').resolve()
    python = (ROOT / relative).resolve()
    if not python.is_relative_to(toolchain) or python.name.casefold() != 'python.exe' or not python.is_file():
        raise ValueError('Python du lanceur introuvable dans toolchain.')
    with python.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected.lower():
        raise ValueError('Empreinte du Python du lanceur inattendue.')
    return python


def check(profile=None, *, shared_wheel=None, candidate_python=None):
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    artifacts = local_artifacts(manifest)
    results=[]
    targets = [(name, name) for name in ((profile,) if profile else PROFILES)]
    if profile is None:
        targets.append(('lanceur', 'strata'))
    for runtime, name in targets:
        try:
            if runtime == 'lanceur':
                python = configured_launcher_python()
                if python is None:
                    continue
            locked=manifest['environments'][name]
            path=verified_lock(name, manifest=manifest)
            packages = locked['packages']
            if name == 'hermes-fred':
                packages = verify_hermes_pointer(path, manifest)
            if runtime != 'lanceur':
                python = candidate_python.resolve(strict=True) if candidate_python is not None else environment(name)
            actual = inventory(python)
            required = {pkg: artifact for pkg, artifact in artifacts.items() if name in artifact['wheelhouses']}
            expected = {normalize_package(pkg): version for pkg, version in packages.items()}
            expected.update({pkg: artifact['version'] for pkg, artifact in required.items()})
            wrong = {pkg: {'expected': version, 'installed': actual.get(pkg)}
                     for pkg, version in expected.items() if actual.get(pkg) != version}
            extra = set(actual) - expected.keys() - set(manifest['local_exclusions'])
            result = {'runtime': runtime, 'python': str(python), 'passed': not (wrong or extra),
                      'mismatch': wrong, 'extra': sorted(extra)}
            if runtime != name:
                result['lock_profile'] = name
            if required and 'kiara-shared' not in wrong:
                try:
                    wheelhouse = verify_shared_installation(runtime, python, required['kiara-shared'], shared_wheel)
                    result['local_artifacts'] = {'kiara-shared': {'passed': True, 'wheelhouse': wheelhouse}}
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    result['local_artifacts'] = {'kiara-shared': {'passed': False, 'error': str(error)}}
                    result['passed'] = False
            results.append(result)
        except (ImportError,OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
            results.append({'runtime': runtime, 'passed': False, 'error': str(error)})
    print(json.dumps({'passed':all(value['passed'] for value in results),'environments':results},ensure_ascii=False,indent=2))
    if any(not value['passed'] for value in results):raise SystemExit(1)

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('create', 'check'))
    parser.add_argument('--profile', choices=PROFILES)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--shared-wheel', type=Path, help='Répertoire de la wheel kiara-shared vérifiée')
    parser.add_argument('--python', type=Path, help='Interpréteur de recette à contrôler pour le profil sélectionné')
    args = parser.parse_args()
    if args.phase == 'check':
        if args.output:
            parser.error('--output est disponible avec create')
        if args.python is not None and args.profile is None:
            parser.error('--python nécessite --profile')
        check(args.profile, shared_wheel=args.shared_wheel, candidate_python=args.python)
    else:
        if args.shared_wheel is not None:
            parser.error('--shared-wheel est disponible avec check')
        if args.python is not None:
            parser.error('--python est disponible avec check')
        import shutil
        from compile_runtime_locks import compile_profiles

        uv = shutil.which('uv')
        if not args.output or not uv:
            parser.error('create requiert uv et --output <dossier-de-recette>')
        compile_profiles(args.output, (args.profile,) if args.profile else PROFILES, uv)
