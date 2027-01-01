"""Build a credential-free Linux client archive, including a native Go bridge."""
import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import posixpath
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from urllib.parse import urlsplit

if __package__:
    from .build_shared_wheel import MANIFEST_NAME, verified_wheel
    from .prepare_go import verify_windows_go
else:
    from build_shared_wheel import MANIFEST_NAME, verified_wheel
    from prepare_go import verify_windows_go

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('kiara_linux_package_contract', ROOT/'client-linux/linux_launch.py')
_contract = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_contract)
MODULES, ASSETS = _contract.CLIENT_MODULES, _contract.CLIENT_ASSETS
TEXT_ASSET_SUFFIXES = {'.css', '.html', '.js', '.mjs', '.txt'}


def glib_lock_policy(lock_bytes, *, effective):
    packages = tomllib.loads(lock_bytes.decode('utf-8')).get('package', [])
    crates = [package for package in packages if package.get('name') == 'glib']
    if len(crates) != 1:
        raise ValueError('Le verrou Cargo doit identifier une seule crate GLib.')
    crate = crates[0]
    for filename in ('glib-linux.json', 'glib-linux-upstream.json'):
        spec = json.loads((ROOT / 'dependances' / filename).read_text(encoding='utf-8'))
        if crate.get('version') != spec['version']:
            continue
        identity = (crate.get('source'), crate.get('checksum'))
        if effective and 'patch' in spec:
            expected = (None, None)
        else:
            expected = (spec.get('source', 'registry+https://github.com/rust-lang/crates.io-index'),
                        spec['archive_sha256'])
        if identity == expected:
            return spec
        break
    raise ValueError('Provenance GLib incompatible avec le verrou Cargo.')


def copy_linux_text(source, target):
    """Use LF for copied text without changing the source or any other bytes."""
    target.write_bytes(source.read_bytes().replace(b'\r\n', b'\n'))


def validate_tauri_binary(path, architecture, tauri_version):
    if not tauri_version or not re.fullmatch(r'\d{1,4}\.\d{1,4}\.\d{1,4}', tauri_version):
        raise ValueError('Une version Tauri à trois nombres est nécessaire.')
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError('Binaire Tauri Linux ELF attendu.')
    data = path.read_bytes()
    if len(data) < 20 or data[:6] != b'\x7fELF\x02\x01' or int.from_bytes(data[18:20], 'little') != {'amd64':62, 'arm64':183}[architecture]:
        raise ValueError('Binaire Tauri Linux ELF attendu.')
    versions = re.findall(rb'KIARA_TAURI_VERSION=(\d{1,4}\.\d{1,4}\.\d{1,4})\x00', data)
    if len(versions) != 1 or versions[0].decode('ascii') != tauri_version:
        raise ValueError('Version du binaire Tauri absente, ambiguë ou différente : reconstruisez le binaire avec la version demandée.')
    return path


def validate_desktop_dist(directory):
    """Contrôle la distribution Vite exacte du Bureau avant empaquetage."""
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError('Distribution du Bureau attendue : dossier Vite compilé.')
    index = directory / 'index.html'
    if not index.is_file() or index.stat().st_size == 0:
        raise ValueError('Distribution du Bureau incomplète : index.html absent ou vide.')
    try:
        markup = index.read_text(encoding='utf-8')
    except UnicodeDecodeError as error:
        raise ValueError('Distribution du Bureau invalide : index.html illisible.') from error
    if '<div id="root"' not in markup:
        raise ValueError('Distribution du Bureau incomplète : racine de l’application absente.')
    local = []
    for raw in re.findall(r'(?:src|href)="([^"]+)"', markup):
        parts = urlsplit(raw.strip())
        if parts.scheme or parts.netloc or not parts.path or parts.path.startswith('//'):
            continue
        path = parts.path
        if path.startswith('/bureau-pilote/'):
            path = path[len('/bureau-pilote/'):]
        else:
            raise ValueError('Distribution du Bureau invalide : compiler Vite avec --base /bureau-pilote/.')
        path = posixpath.normpath(path)
        if path.startswith('..') or path.startswith('/'):
            raise ValueError('Distribution du Bureau invalide : ressource hors du bundle.')
        local.append(path)
        if not (directory / path).is_file():
            raise ValueError('Distribution du Bureau incomplète : ressource absente '+path)
    if not any(path.startswith('assets/') and path.endswith('.js') for path in local):
        raise ValueError('Distribution du Bureau incomplète : script Vite absent de l’index.')
    if not any(path.startswith('assets/') and path.endswith('.css') for path in local):
        raise ValueError('Distribution du Bureau incomplète : feuille de style Vite absente de l’index.')
    forbidden = {'.env', '.pem', '.key', '.p12', '.pfx', '.dpapi'}
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ValueError('Distribution du Bureau invalide : lien symbolique inattendu.')
        if not path.is_file():
            continue
        if path.suffix.lower() in forbidden or path.name.lower().startswith(('.env', 'credentials', 'secret')):
            raise ValueError('Distribution du Bureau invalide : donnée sensible refusée '+path.name)
    return directory


def copy_desktop_dist(source, target):
    source = validate_desktop_dist(source)
    target.mkdir(parents=True)
    for path in sorted(source.rglob('*'), key=lambda item: item.relative_to(source).as_posix()):
        if path.is_dir():
            continue
        destination = target / path.relative_to(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() in TEXT_ASSET_SUFFIXES | {'.svg', '.json', '.xml', '.map'}:
            copy_linux_text(path, destination)
        else:
            shutil.copyfile(path, destination)


def validate_linux_requirements(directory):
    """Refuse to package a lock that no longer matches the direct requirements."""
    directory = Path(directory)
    direct = [line.strip().lower() for line in (directory/'requirements.txt').read_text(encoding='utf-8').splitlines()
              if line.strip() and not line.lstrip().startswith('#')]
    text = (directory/'requirements.lock').read_text(encoding='utf-8').lower().replace('\\\n', ' ')
    locked = [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    if not direct or any(not re.fullmatch(r'[a-z0-9_.-]+==[a-z0-9_.-]+', item) for item in direct):
        raise ValueError('Dépendances Linux directes invalides.')
    for item in direct:
        matches = [entry for entry in locked if entry.startswith(item+' ')]
        if len(matches) != 1 or not re.search(r'--hash=sha256:[0-9a-f]{64}(?:\s|$)', matches[0]):
            raise ValueError('Verrou Linux incompatible avec les dépendances directes : '+item)


def build(output, architecture, tauri_binary=None, tauri_version=None, shared_wheel=None, gantt_dist=None,
          desktop_dist=None):
    if tauri_binary is None:
        raise ValueError('Le binaire Tauri Linux et sa version sont nécessaires pour construire le client.')
    tauri_binary = validate_tauri_binary(tauri_binary, architecture, tauri_version)
    evidence_path = tauri_binary.with_name('tauri-build.json')
    if not evidence_path.is_file():
        raise ValueError('Manifeste de construction Tauri Linux absent.')
    evidence_bytes = evidence_path.read_bytes()
    evidence = json.loads(evidence_bytes)
    native_lock = tauri_binary.with_name('Cargo.lock')
    if not native_lock.is_file():
        raise ValueError('Verrou Cargo de la construction Tauri Linux absent.')
    lock_bytes = native_lock.read_bytes()
    glib = glib_lock_policy(lock_bytes, effective=True)
    with tauri_binary.open('rb') as binary:
        digest = hashlib.file_digest(binary, 'sha256').hexdigest()
    if (not isinstance(evidence, dict) or type(evidence.get('format')) is not int
            or evidence['format'] != 1 or evidence.get('artifact') != tauri_binary.name
            or evidence.get('architecture') != architecture or evidence.get('version') != tauri_version
            or evidence.get('sha256') != digest or evidence.get('glib') != glib
            or evidence.get('cargo_lock_sha256') != hashlib.sha256(lock_bytes).hexdigest()):
        raise ValueError('Manifeste de construction Tauri Linux incompatible avec le binaire ou son verrou.')
    if desktop_dist is None:
        raise ValueError('La distribution compilée du Bureau (--desktop-dist) est nécessaire pour ce paquet Linux.')
    desktop_source = validate_desktop_dist(desktop_dist)
    if gantt_dist is None:
        raise ValueError('Le planning autonome compilé (--gantt-dist) est nécessaire pour ce paquet Linux.')
    validate_linux_requirements(ROOT/'client-linux')
    wheelhouse = shared_wheel or ROOT/'toolchain/build-python/local-wheels'
    wheel, expected_wheel_sha = verified_wheel(wheelhouse, source_root=ROOT)
    sys.path.insert(0,str(ROOT/'shared'))
    from kiara_shared.version import VERSION
    client = ROOT/'client-qwen'
    spec = json.loads((client/'wireguard-toolchain.json').read_text(encoding='utf-8'))
    go = verify_windows_go(ROOT) if os.name=='nt' else Path(shutil.which('go') or '/missing-go')
    if not go.is_file():
        raise ValueError('Préparez le Go épinglé avec maintenance/prepare_go.py (ou installez cette version sous Linux).')
    environment = {**os.environ, 'GOTOOLCHAIN':'local', 'GOPROXY':'off', 'GOMAXPROCS':'2',
                   'GOPATH':str(client/'wireguard-tools/workspace'),
                   'GOCACHE':str(client/'wireguard-tools/cache'), 'CGO_ENABLED':'0'}
    if os.name == 'nt':
        environment['GOROOT'] = str(go.parents[1])
    version = subprocess.check_output([str(go),'version'],env=environment,text=True).strip()
    if spec['version'] not in version.split():
        raise ValueError('La version Go diffère de la version épinglée.')
    subprocess.run([str(go),'mod','verify'],cwd=client/'wireguard-bridge',env=environment,check=True)
    output = Path(output).resolve()
    output.mkdir(parents=True,exist_ok=True)
    archive = output/f'Kiara-linux-{architecture}-{tauri_version}-tauri.tar.gz'
    with tempfile.TemporaryDirectory(prefix='kiara-linux-') as temporary:
        staging = Path(temporary)/f'Kiara-linux-{architecture}'
        (staging/'client/vendor').mkdir(parents=True)
        (staging/'wheelhouse').mkdir()
        shutil.copyfile(wheel, staging/'wheelhouse'/wheel.name)
        shutil.copyfile(wheelhouse/MANIFEST_NAME, staging/'wheelhouse'/MANIFEST_NAME)
        copy_linux_text(ROOT/'maintenance/build_shared_wheel.py', staging/'build_shared_wheel.py')
        for name in (*MODULES, *_contract.GANTT_MODULES):
            copy_linux_text(client/(name+'.py'), staging/'client'/(name+'.py'))
        gantt_backend = Path(_contract.GANTT_BACKEND)
        for source in sorted((ROOT/gantt_backend).rglob('*.py')):
            relative = source.relative_to(ROOT)
            if 'tests' in relative.parts or source.name.startswith('test_'):
                continue
            target = staging/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_linux_text(source, target)
        for relative in ('agent/backend/app/__init__.py', 'agent/backend/app/services/__init__.py'):
            source = ROOT/relative
            if source.is_file():
                copy_linux_text(source, staging/relative)
        # The shared API imports screen_capture; Linux supplies the portal backend.
        copy_linux_text(client/'linux_screen_capture.py', staging/'client/screen_capture.py')
        for name in (*ASSETS, *_contract.GANTT_ASSETS):
            source = ROOT/'shared/web/project-reply.js' if name == 'project-reply.js' else client/name
            target = staging/'client'/name
            if source.suffix in TEXT_ASSET_SUFFIXES:
                copy_linux_text(source, target)
            else:
                shutil.copyfile(source, target)
        for name in _contract.MANAGED_DESKTOP_ASSETS:
            copy_linux_text(client/name, staging/'client'/name)
        copy_desktop_dist(desktop_source, staging/'client/desktop-pilot')
        target = staging/'client/gantt-local'
        target.mkdir()
        for name in ('gantt-local.js', 'gantt-local.css'):
            source = Path(gantt_dist)/name
            if not source.is_file() or source.stat().st_size == 0:
                raise ValueError(f'Ressource Gantt compilée absente : {name}')
            shutil.copyfile(source, target/name)
        copy_linux_text(ROOT/'client-tauri/src/recovery_init.js', staging/'client/recovery_init.js')
        voice = staging/'client/voice'
        (voice/'conversation-worker').mkdir(parents=True)
        copy_linux_text(client/'voice/conversation-models.json', voice/'conversation-models.json')
        # Linux keeps its own Parakeet catalogue, embedded beside the shared one.
        copy_linux_text(client/'voice/conversation-models-linux.json', voice/'conversation-models-linux.json')
        for name in ('conversation_worker','aec_capture','linux_audio','recognition','turn_features','max_recognition','wakeword_recognition'):
            copy_linux_text(ROOT/'client-voice'/(name+'.py'), voice/'conversation-worker'/(name+'.py'))
        # The keyword spotter is bundled, with exactly the existing pinned resources.
        wake_spec = json.loads((client/'voice/wakeword/manifest.json').read_text(encoding='utf-8'))
        (voice/'wakeword').mkdir()
        for item in wake_spec['files']:
            source = client/'voice/wakeword'/item['name']
            if source.stat().st_size != item['bytes'] or hashlib.sha256(source.read_bytes()).hexdigest() != item['sha256']:
                raise ValueError('Ressource du mot d’appel absente ou corrompue : '+item['name'])
            shutil.copyfile(source,voice/'wakeword'/item['name'])
        for name in ('manifest.json','KOTLIN-APACHE-2.0.txt','ONNXRUNTIME-MIT.txt','SHERPA-APACHE-2.0.txt'):
            shutil.copyfile(client/'voice/wakeword'/name,voice/'wakeword'/name)
        for path in (client/'vendor').iterdir():
            if path.is_file() and path.suffix in ('.js','.txt'):
                copy_linux_text(path, staging/'client/vendor'/path.name)
        for name in ('start.sh','installer.py','linux_launch.py','requirements.txt','requirements.lock','README.md'):
            copy_linux_text(ROOT/'client-linux'/name, staging/name)
        shutil.copyfile(tauri_binary, staging/'kiara')
        with (staging/'kiara').open('rb') as binary:
            if hashlib.file_digest(binary, 'sha256').hexdigest() != evidence['sha256']:
                raise ValueError('Le binaire Tauri a été modifié pendant la création du paquet Linux.')
        (staging/'tauri-build.json').write_bytes(evidence_bytes)
        (staging/'tauri-Cargo.lock').write_bytes(lock_bytes)
        for source_name, name in (('start-tauri.sh', 'start-tauri.sh'), ('kiara-relay.sh', 'kiara-relay')):
            copy_linux_text(ROOT/'client-linux'/source_name, staging/name)
        subprocess.run([str(go),'build','-p','2','-trimpath','-ldflags','-s -w',
                        '-o',str(staging/'client/wireguard-bridge'),'.'],
                       cwd=client/'wireguard-bridge',env={**environment,'GOOS':'linux','GOARCH':architecture},check=True)
        files = {path.relative_to(staging).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in sorted(staging.rglob('*'), key=lambda path: path.relative_to(staging).as_posix())
                 if path.is_file()}
        manifest = {'format':1,'component':'linux','version':tauri_version or VERSION,'linux_revision':6,'architecture':architecture,
                    'go':version,'native_linux_validated':False,'files':files}
        manifest.update(shell='tauri', relay_version=VERSION, shared_wheel=wheel.name)
        if not _contract.required_files(manifest) <= files.keys() or files['wheelhouse/' + wheel.name] != expected_wheel_sha:
            raise ValueError('Le paquet Linux ne contient pas tous les fichiers requis ou sa wheel a changé.')
        (staging/'build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
        # Publish only a complete archive with stable metadata on every host.
        pending = archive.with_suffix('.tmp')
        entries = sorted(staging.rglob('*'), key=lambda path: path.relative_to(staging).as_posix())
        try:
            with (pending.open('wb') as raw,
                  gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as compressed,
                  tarfile.open(fileobj=compressed, mode='w', format=tarfile.PAX_FORMAT) as packed):
                for path in (staging, *entries):
                    info = packed.gettarinfo(str(path),arcname=path.relative_to(staging.parent).as_posix())
                    info.uid=info.gid=0;info.uname=info.gname=''
                    info.mtime = 0
                    info.mode=0o755 if path.is_dir() or path.name in ('start.sh','start-tauri.sh','kiara','kiara-relay','wireguard-bridge') else 0o644
                    if path.is_file():
                        with path.open('rb') as stream:
                            packed.addfile(info,stream)
                    else:
                        packed.addfile(info)
            os.replace(pending,archive)
        finally:
            pending.unlink(missing_ok=True)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(archive.suffix+'.sha256').write_text(digest+'  '+archive.name+'\n',encoding='ascii',newline='\n')
    print(archive)
    return archive


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'client-linux/dist')
    parser.add_argument('--architecture',choices=('amd64','arm64'),default='amd64')
    parser.add_argument('--tauri-binary',type=Path,required=True,help='Binaire Tauri Linux compilé pour cette architecture')
    parser.add_argument('--tauri-version',required=True,help='Version à trois nombres du binaire Tauri')
    parser.add_argument('--shared-wheel', type=Path, help='Dossier contenant la wheel locale et son manifeste')
    parser.add_argument('--gantt-dist', type=Path, help='Dossier du planning autonome compilé avec Vite')
    parser.add_argument('--desktop-dist', type=Path, required=True,
                        help='Distribution Vite du Bureau (index.html et assets) à embarquer')
    # Keep accepting the option used by older release instructions.
    parser.add_argument('--require-tauri-provenance', action='store_true', help=argparse.SUPPRESS)
    options=parser.parse_args()
    build(options.output,options.architecture,options.tauri_binary,options.tauri_version,options.shared_wheel,
          options.gantt_dist, options.desktop_dist)
