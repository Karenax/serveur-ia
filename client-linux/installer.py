"""Install into the extracted directory and register a per-user shortcut."""
from contextlib import ExitStack
import base64
import csv
import hashlib
from importlib.metadata import PathDistribution
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile
import venv
from linux_launch import SHARED_WHEEL_REVISIONS


def desktop_string(value):
    return str(value).translate(str.maketrans({'\\': r'\\', '\n': r'\n', '\r': r'\r', '\t': r'\t'}))


def desktop_quote(value):
    # Exec quoting and field codes are interpreted after string escaping.
    argument = str(value).translate(str.maketrans({'\\': r'\\', '"': r'\"', '`': r'\`', '$': r'\$', '%': '%%'}))
    return desktop_string('"' + argument + '"')


def write_shortcut(path: Path, entry: str) -> None:
    # Keep the existing shortcut usable until the new contents are complete.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.kiara-', suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(entry)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def mark_executable(root, name, expected):
    parts = Path(name).parts
    with ExitStack() as files:
        directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
        files.callback(os.close, directory)
        for part in parts[:-1]:
            directory = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            files.callback(os.close, directory)
        descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(descriptor, 'rb') as stream:
            if (not stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
                    or hashlib.file_digest(stream, 'sha256').hexdigest() != expected):
                raise ValueError('Exécutable Linux modifié pendant l’installation.')
            os.fchmod(stream.fileno(), 0o755)


def distribution_name(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def valid_wheel_record(distribution, info, environment):
    try:
        record = info / 'RECORD'
        if not info.is_relative_to(environment) or info.is_symlink() or record.is_symlink() or not record.is_file():
            return False
        checked = set()
        for entry in distribution.files or ():
            if entry.hash is None and entry.suffix == '.pyc':
                continue
            target = entry.locate().resolve()
            if not target.is_relative_to(environment) or not target.is_file():
                return False
            if entry.size is not None and target.stat().st_size != entry.size:
                return False
            if entry.hash is None:
                if target == record:
                    checked.add(record)
                continue
            with target.open('rb') as stream:
                digest = hashlib.file_digest(stream, entry.hash.mode).digest()
            if base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii') != entry.hash.value:
                return False
            checked.add(target)
        return {info / 'METADATA', info / 'INSTALLER', record} <= checked
    except (OSError, RuntimeError, ValueError, TypeError, csv.Error):
        return False


def broken_distributions(environment, expected, *, installed=False):
    environment = environment.resolve()
    variables = {'base': str(environment), 'platbase': str(environment)}
    libraries = {Path(sysconfig.get_path(kind, 'venv', vars=variables.copy())).resolve()
                 for kind in ('purelib', 'platlib')}
    seen, broken = set(), set()
    for library in libraries:
        for info in library.glob('*.*-info'):
            if info.suffix not in ('.dist-info', '.egg-info'):
                continue
            name = distribution_name(info.stem.partition('-')[0])
            if name not in expected:
                continue
            distribution = PathDistribution(info)
            try:
                valid = (valid_wheel_record(distribution, info, environment)
                         and distribution_name(distribution.name or '') == name and distribution.version)
                if installed and expected[name] is not None:
                    valid = valid and distribution.version == expected[name]
            except (OSError, ValueError, TypeError):
                valid = False
            if name in seen or not valid:
                broken.add(name)
            seen.add(name)
    return sorted(broken | (expected.keys() - seen if installed else set()))


def check_client_imports(root, target_python):
    subprocess.run([str(target_python), '-I', '-B', '-c',
        'import sys; sys.path[:0]=sys.argv[1:]; import client, linux_updater, kiara_shared.linux_releases',
        str(root / 'client'), str(root / 'client/voice/conversation-worker')], check=True)


def install_locked_environment(root, manifest, requirements):
    from fcntl import LOCK_EX, flock

    expected = {distribution_name(name): version for name, version in
                re.findall(r'(?m)^[ \t]*([A-Za-z0-9._-]+)[ \t]*==[ \t]*([^ \t\r\n\\;]+)',
                           requirements.decode('utf-8-sig'))}
    expected.setdefault('pip', None)
    if manifest.get('linux_revision') in SHARED_WHEEL_REVISIONS:
        expected['kiara-shared'] = None
    environment = root / '.venv'
    descriptor = os.open(root / '.kiara-install.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'rb') as installation_lock:
        flock(installation_lock.fileno(), LOCK_EX)
        if environment.is_symlink() or (environment.exists() and not environment.is_dir()):
            raise SystemExit('Le dossier .venv doit être propre au paquet Kiara.')
        if manifest.get('linux_revision') in SHARED_WHEEL_REVISIONS:
            from build_shared_wheel import install_wheel, verified_wheel
            wheelhouse = root / 'wheelhouse'
            wheel, sha = verified_wheel(wheelhouse)
            if wheel.name != manifest['shared_wheel'] or sha != manifest['files']['wheelhouse/' + wheel.name]:
                raise ValueError('La wheel kiara-shared ne correspond pas au paquet Linux.')
        with tempfile.TemporaryDirectory(prefix='kiara-lock-') as folder:
            staging = Path(folder)
            lock = staging / 'requirements.lock'
            lock.write_bytes(requirements)
            wheels = staging / 'wheels'
            wheels.mkdir()
            bootstrap = staging / 'bootstrap'
            venv.EnvBuilder(with_pip=True).create(bootstrap)
            pip_flags = ['--require-hashes', '--only-binary=:all:', '-r', str(lock)]
            subprocess.run([str(bootstrap / 'bin/python'), '-I', '-B', '-m', 'pip', '--disable-pip-version-check',
                            'download', '--dest', str(wheels), *pip_flags], check=True)

            # A matching version and its installed RECORD do not identify
            # the locked wheel. Populate a new environment from the checked wheels.
            backup = None
            if environment.exists():
                recovery = Path(tempfile.mkdtemp(prefix='.kiara-venv-reprise-', dir=root))
                backup = recovery / 'ancien'
                environment.rename(backup)
            try:
                venv.EnvBuilder(with_pip=True).create(environment)
                target_python = environment / 'bin/python'
                offline_env = {name: value for name, value in os.environ.items() if not name.startswith('PIP_')}
                offline_env['PIP_CONFIG_FILE'] = os.devnull
                subprocess.run([str(target_python), '-I', '-B', '-m', 'pip', '--disable-pip-version-check',
                                'install', '--force-reinstall', '--no-index', '--no-compile',
                                '--find-links', str(wheels), *pip_flags], env=offline_env, check=True)
                if manifest.get('linux_revision') in SHARED_WHEEL_REVISIONS:
                    install_wheel(target_python, wheelhouse)
                    subprocess.run([str(target_python), '-I', '-B', str(root / 'build_shared_wheel.py'),
                                    '--check-installed', '--output', str(wheelhouse)], check=True)
                if manifest.get('linux_revision') == 6:
                    check_client_imports(root, target_python)
                broken_after = broken_distributions(environment, expected, installed=True)
                if broken_after:
                    raise SystemExit('Dépendances incomplètes ou altérées : ' + ', '.join(broken_after))
            except BaseException:
                if backup is not None:
                    if os.path.lexists(environment):
                        environment.rename(backup.with_name('nouveau-interrompu'))
                    backup.rename(environment)
                elif os.path.lexists(environment):
                    recovery = Path(tempfile.mkdtemp(prefix='.kiara-venv-reprise-', dir=root))
                    environment.rename(recovery / 'nouveau-interrompu')
                raise
            if backup is not None:
                print(f'Environnement reconstruit. Copie précédente conservée dans {backup}.')


def main():
    if not sys.platform.startswith('linux') or not (3,12) <= sys.version_info[:2] <= (3,13):
        raise SystemExit('Installation requise sous Linux avec Python 3.12 ou 3.13.')
    if os.geteuid() == 0:
        raise SystemExit('Lancez cette installation depuis votre session habituelle, sans sudo.')
    root = Path(__file__).resolve().parent
    manifest_path = root/'build-manifest.json'
    if not manifest_path.is_file():
        raise SystemExit(
            'Ce dossier ne contient pas le paquet Kiara complet (build-manifest.json absent).\n'
            'Extrayez l’archive Kiara-linux-amd64-…-tauri.tar.gz, puis lancez\n'
            'python3 installer.py depuis le dossier extrait Kiara-linux-amd64.\n'
            'Copier uniquement le dossier client-linux du dépôt ne suffit pas.')
    if not shutil.which('parec'):
        raise SystemExit('Installez pulseaudio-utils pour le microphone, puis relancez cet installateur.')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('shell')!='tauri' or not all((root/name).is_file() for name in ('kiara','kiara-relay','start-tauri.sh')):
        raise SystemExit('Ce paquet ne contient pas le client Tauri complet. Utilisez une archive Kiara Tauri.')
    expected = {'amd64':('x86_64','amd64'), 'arm64':('aarch64','arm64')}
    if platform.machine().lower() not in expected[manifest['architecture']]:
        raise SystemExit('Ce paquet ne correspond pas au processeur de ce PC.')
    from linux_launch import verify_files
    if verify_files(root) != manifest:
        raise SystemExit('Le manifeste a changé pendant l’installation. Extrayez à nouveau le paquet Kiara.')
    requirements = (root/'requirements.lock').read_bytes()
    if hashlib.sha256(requirements).hexdigest() != manifest['files']['requirements.lock']:
        raise SystemExit('Le verrou des dépendances a changé pendant l’installation.')
    try:
        install_locked_environment(root, manifest, requirements)
    except subprocess.CalledProcessError:
        raise SystemExit('L’installation des dépendances a échoué. Consultez l’erreur pip ci-dessus, puis relancez python3 installer.py.') from None
    for name in ('start.sh', 'client/wireguard-bridge', 'kiara', 'kiara-relay', 'start-tauri.sh'):
        mark_executable(root, name, manifest['files'][name])
    base = Path(os.environ.get('XDG_DATA_HOME',str(Path.home()/'.local/share')))
    if not base.is_absolute():
        raise SystemExit('XDG_DATA_HOME doit être un chemin absolu.')
    shortcuts = base/'applications'
    shortcuts.mkdir(parents=True, exist_ok=True)
    entry = ('[Desktop Entry]\nType=Application\nName=Kiara\nComment=Accès à votre assistant Kiara\n'
             'Exec='+desktop_quote(root/'start-tauri.sh')+'\nIcon='+desktop_string(root/'client/fred-icon.png')+
             '\nTerminal=false\nCategories=Office;Network;\nStartupNotify=true\n')
    write_shortcut(shortcuts/'kiara.desktop', entry)
    print('Kiara est installé. Ouvrez Kiara depuis le menu des applications.')


if __name__ == '__main__':
    main()
