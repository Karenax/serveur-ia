"""Prepare an offline, verified copy. Publication and changing startup scripts are separate."""
import argparse
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

if __package__:
    from .launcher_catalog_paths import relocate_catalog_file
else:
    # -I removes the script directory from sys.path. Load the adjacent helper directly.
    from runpy import run_path
    relocate_catalog_file = run_path(str(Path(__file__).with_name('launcher_catalog_paths.py')))['relocate_catalog_file']


SOURCE_DIRS = {'__pycache__', 'web', 'mermaid-runtime', '.pytest_cache'}
EPHEMERAL = {'interface.pid.json', 'publication-window.lock', 'publication-window.json'}
RECEIPT = 'migration-lanceur.json'
SEED_MANIFEST = 'amorcage-lanceur.json'
HERMES_PROCESS_FILES = {'fred-gateway.pid.json', 'fred-runtime.json', 'gateway.pid',
                        'gateway.lock', 'gateway_state.json', 'processes.json'}
HERMES_DESKTOP_FILES = {
    'bot-desktop/launcher.pid', 'bot-desktop/env', 'bot-desktop/rfb.sock',
    'bot-desktop/lease.json', 'bot-desktop/lease.lock', 'bot-desktop/browser-profile/DevToolsActivePort',
    'bot-desktop/browser-profile/SingletonLock', 'bot-desktop/browser-profile/SingletonCookie',
    'bot-desktop/browser-profile/SingletonSocket',
}


def hermes_ephemeral(relative):
    parts = relative.parts
    if not parts or parts[0] != 'hermes-fred':
        return False
    local = parts[3:] if len(parts) >= 3 and parts[1] == 'profiles' else parts[1:]
    return ('/'.join(local) in HERMES_DESKTOP_FILES or
            len(local) == 1 and (local[0] in HERMES_PROCESS_FILES or
                                 local[0].startswith('.gateway_state_') and local[0].endswith('.tmp')))


def metadata(path):
    if not path.exists():
        return None
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f'Fichier de contrôle redirigé ou invalide ({path.name}).')
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError(f'Fichier de contrôle invalide ({path.name}).')
    return value


def inactive_rollbacks(root):
    pointer = metadata(root / 'retour-client.json')
    active = (pointer or {}).get('folder', 'clients-retour')
    if not isinstance(active, str) or Path(active).name != active or not (
            active == 'clients-retour' or active.startswith('clients-retour-')):
        raise ValueError('Référence du retour client invalide.')
    if pointer is not None and not (root / active).is_dir():
        raise ValueError('Le dossier du retour client actif est absent.')
    return {p.name for p in root.glob('clients-retour*')
            if p.is_dir() and p.name != active and
            (p.name == 'clients-retour' or p.name.startswith('clients-retour-'))}


def inventory(root, inactive=(), *, hashes=True):
    paths = {}
    def unreadable(error):
        raise error
    for directory, children, files in root.walk(on_error=unreadable):
        relative = directory.relative_to(root)
        if relative.parts and relative.parts[0] == 'hermes-fred':
            files = [name for name in files if not hermes_ephemeral(relative / name)]
        if directory == root:
            children[:] = [name for name in children if name not in SOURCE_DIRS and name not in inactive]
            files = [name for name in files if name not in EPHEMERAL and
                     Path(name).suffix.lower() not in {'.py', '.pyc', '.ps1', '.js', '.cjs', '.md'}]
        if directory == root / 'hermes-fred':
            link = directory / 'installs'
            if link.is_junction() or link.is_symlink():
                # Hermes prepare_runtime recreates this alias from its verified runtime selection.
                children[:] = [name for name in children if name != 'installs']
                files = [name for name in files if name != 'installs']
        for name in (*children, *files):
            path = directory / name
            key = path.relative_to(root)
            try:
                resolved = path.resolve(strict=True)
            except FileNotFoundError as error:
                if not hashes:
                    raise ValueError(f'Entrée retirée pendant la lecture de l’inventaire. Chemin relatif : - {key.as_posix()}') from error
                raise
            if resolved != path:
                raise ValueError(f'Chemin redirigé à traiter séparément ({key}).')
            if path.is_dir():
                paths[key] = None
            elif not hashes:
                paths[key] = ''
            else:
                with path.open('rb') as stream:
                    paths[key] = hashlib.file_digest(stream, 'sha256').hexdigest()
    return paths


def rebase(value, old, destination, excluded):
    if isinstance(value, dict):
        return {key: rebase(item, old, destination, excluded) for key, item in value.items()}
    if isinstance(value, list):
        return [rebase(item, old, destination, excluded) for item in value]
    if isinstance(value, str) and len(value) < 32768 and '\x00' not in value:
        p = Path(os.path.normpath(value))
        if p.is_absolute() and p.is_relative_to(old):
            relative = p.relative_to(old)
            if not relative.parts or Path(relative.parts[0]) not in excluded:
                return str(destination / relative)
    return value


def launcher_config(name):
    return ((len(name.parts) == 1 and name.suffix.lower() == '.json')
            or (len(name.parts) == 3 and name.parts[0] == 'sessions'
                and name.name in {'state.json', 'strata.json'}))


def ensure_hermes_offline(source):
    root = source / 'hermes-fred'
    if not root.is_dir():
        return
    import psutil
    if root.resolve(strict=True) != root:
        raise ValueError('La racine Hermes est redirigée.')
    homes = [root]
    profiles = root / 'profiles'
    if profiles.is_dir():
        if profiles.resolve(strict=True) != profiles:
            raise ValueError('Le répertoire des profils Hermes est redirigé.')
        homes.extend(p for p in profiles.iterdir() if p.is_dir())

    def check(pid, stamp, native, marker):
        if type(pid) is not int or pid <= 0:
            raise ValueError(f'PID Hermes invalide ({marker.relative_to(source)}).')
        try:
            created = psutil.Process(pid).create_time()
        except psutil.NoSuchProcess:
            return
        if stamp is None:
            raise ValueError(f'Processus Hermes présent, création inconnue ({marker.relative_to(source)}).')
        if type(stamp) not in (int, float) or not math.isfinite(stamp):
            raise ValueError(f'Création de processus Hermes invalide ({marker.relative_to(source)}).')
        if not native:
            matches = abs(created - stamp) < 0.01
        else:
            if sys.platform.startswith('linux'):
                stat = Path(f'/proc/{pid}/stat')
                try:
                    fingerprint = int(stat.read_text().rsplit(')', 1)[1].split()[19])
                except FileNotFoundError:
                    return
            else:
                # Same centiseconds and drift allowance as gateway.status.
                fingerprint = round(created * 100)
            matches = abs(fingerprint - stamp) <= 200
        if matches:
            raise ValueError(f'Un processus Hermes utilise encore la source ({marker.relative_to(source)}, PID {pid}).')

    for home in homes:
        if home.resolve(strict=True) != home:
            raise ValueError('Un profil Hermes est redirigé.')
        supervisor = home / 'fred-gateway.pid.json'
        record = metadata(supervisor)
        if record is not None:
            entries = record.get('processes')
            if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
                raise ValueError(f'Registre de supervision Hermes invalide ({supervisor.relative_to(source)}).')
            for item in entries:
                check(item.get('pid'), item.get('created'), False, supervisor)
        for name in ('gateway.pid', 'gateway.lock', 'processes.json'):
            marker = home / name
            if not marker.exists():
                continue
            if marker.resolve(strict=True) != marker or not marker.is_file():
                raise ValueError(f'Marqueur Hermes redirigé ({marker.relative_to(source)}).')
            raw = marker.read_text(encoding='utf-8-sig').strip()
            if not raw and name == 'gateway.lock':
                continue
            try:
                value = json.loads(raw)
            except ValueError as error:
                raise ValueError(f'Marqueur natif Hermes illisible ({marker.relative_to(source)}).') from error
            if name == 'processes.json':
                if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
                    raise ValueError('Registre des processus de tâche Hermes invalide.')
                for item in value:
                    if item.get('pid_scope', 'host') == 'host' and item.get('pid'):
                        check(item['pid'], item.get('host_start_time'), True, marker)
            elif isinstance(value, dict):
                check(value.get('pid'), value.get('start_time'), True, marker)
            else:
                # Older native gateways recorded only the PID.
                check(value, None, True, marker)
        desktop = home / 'bot-desktop/launcher.pid'
        if desktop.exists():
            if desktop.resolve(strict=True) != desktop or not desktop.is_file():
                raise ValueError(f'Marqueur du bureau Hermes redirigé ({desktop.relative_to(source)}).')
            parts = desktop.read_text(encoding='ascii').split()
            if len(parts) not in (1, 2):
                raise ValueError('Marqueur du bureau Hermes invalide.')
            stamp = float(parts[1]) if len(parts) == 2 else None
            check(int(parts[0]), stamp or None, False, desktop)


def ensure_offline(source):
    ensure_hermes_offline(source)
    marker = metadata(source / 'interface.pid.json')
    identities = []
    if marker is not None:
        identities.append(marker)
    session = metadata(source / 'session.json')
    if session:
        if session.get('worker'):
            identities.append(session['worker'])
        directory = Path(session.get('directory') or '.')
        if directory.parent == source / 'sessions' and directory.resolve() == directory:
            run = metadata(directory / 'state.json')
            if run:
                identities.extend(run[key] for key in ('supervisor', 'server') if run.get(key))
    for identity in identities:
        import psutil
        try:
            process = psutil.Process(int(identity['pid']))
            if abs(process.create_time() - float(identity['created'])) < 1:
                raise ValueError('Le lanceur ou un processus de la session utilise encore cette racine.')
        except psutil.NoSuchProcess:
            pass


def migration_paths(source, destination):
    source = source.absolute()
    if not source.is_dir() or source.resolve(strict=True) != source:
        raise ValueError('Utilisez la racine historique du lanceur sans redirection.')
    destination = destination.absolute()
    if (destination.exists() or destination.resolve() != destination or destination.is_relative_to(source)
            or source.is_relative_to(destination)):
        raise ValueError('Utilisez une destination neuve, distincte et sans redirection.')
    return source, destination


def private_directory(path, *, staging=False):
    path.mkdir(mode=0o700, exist_ok=True)
    if os.name == 'nt':
        import ctypes
        if staging and ctypes.windll.shell32.IsUserAnAdmin():
            subprocess.run(['icacls', str(path), '/setowner', '*S-1-5-32-544'],
                           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            subprocess.run(['icacls', str(path), '/inheritance:r', '/grant:r',
                            '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F',
                            '*S-1-3-4:(OI)(CI)(RA)'],
                           check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            return
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'lanceur'))
        from wg_crypto import private_directory as protect
        protect(path)


def seed_path(source, destination, cache):
    cache = cache.absolute()
    if (cache.parent != destination.parent or cache in (source, destination)
            or cache.resolve() != cache or cache.is_relative_to(source) or source.is_relative_to(cache)):
        raise ValueError('Utilisez pour l’amorçage un répertoire privé voisin de la destination.')
    return cache


def stable_file(name):
    folder = name.parts[0]
    return ((len(name.parts) == 2 and
             (folder in ('clients', 'clients-retour', 'installateurs') or folder.startswith('clients-retour-'))
             and name.suffix.lower() == '.exe')
            or (folder == 'sauvegardes' and name.suffix.lower() in {'.qwenbackup', '.kiara-agent'}))


def prime(source, destination, cache):
    source, destination = migration_paths(source, destination)
    cache = seed_path(source, destination, cache)
    if cache.exists():
        raise ValueError('Le dossier d’amorçage doit être neuf.')
    inactive = inactive_rollbacks(source)
    with tempfile.TemporaryDirectory(dir=cache.parent, prefix='kiara-preparation-') as tmp:
        stage = Path(tmp) / 'amorcage'
        private_directory(stage, staging=True)
        files = {}
        for folder in source.iterdir():
            if (folder.name in inactive or folder.name not in ('clients', 'clients-retour', 'installateurs', 'sauvegardes')
                    and not folder.name.startswith('clients-retour-')):
                continue
            if folder.resolve(strict=True) != folder or not folder.is_dir():
                raise ValueError('Dossier d’amorçage source redirigé ou invalide.')
            for directory, children, names in folder.walk():
                children[:] = [child for child in children if folder.name == 'sauvegardes'
                               and (directory / child).resolve() == directory / child]
                for entry in names:
                    path = directory / entry
                    relative = path.relative_to(source)
                    if not stable_file(relative):
                        continue
                    copy = stage / relative
                    try:
                        if path.resolve(strict=True) != path or not path.is_file():
                            raise ValueError('Fichier d’amorçage source redirigé ou invalide.')
                        copy.parent.mkdir(parents=True, exist_ok=True)
                        digest = hashlib.sha256()
                        with path.open('rb') as src, copy.open('xb') as out:
                            for block in iter(lambda: src.read(1024 * 1024), b''):
                                out.write(block)
                                digest.update(block)
                        files[relative.as_posix()] = digest.hexdigest()
                    except (FileNotFoundError, PermissionError):
                        # A publication or rotation can replace an open artifact.
                        # The offline copy will use the authoritative current file.
                        copy.unlink(missing_ok=True)
        manifest = {'format': 1, 'source': str(source), 'destination': str(destination), 'files': files}
        (stage / SEED_MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')
        stage.rename(cache)
        return {'fichiers_amorces': len(files), 'cache': str(cache)}


def copy_permissions(source, stage, inventory_paths, work, *, probe=False):
    if __package__:
        from .launcher_owners import restore_owners
    else:
        # python -I omits the script directory. Load the adjacent trusted helper
        # directly so elevated invocations do not depend on PATH or the working directory.
        from importlib.util import module_from_spec, spec_from_file_location
        helper_path = Path(__file__).resolve().with_name('launcher_owners.py')
        spec = spec_from_file_location('kiara_launcher_owners', helper_path)
        if spec is None or spec.loader is None:
            raise ImportError(f'Module de restitution NTFS inaccessible ({helper_path}).')
        owners = module_from_spec(spec)
        spec.loader.exec_module(owners)
        restore_owners = owners.restore_owners
    names = [*sorted(inventory_paths, key=lambda p: len(p.parts)), Path('.')]
    restored = restore_owners(source, stage, names, work / 'temoin-systeme' if probe else None)
    paths = work / 'permissions.json'
    template = work / 'permissions-racine'
    private_directory(template)
    paths.write_text(json.dumps(list(map(str, names))), encoding='utf-8')
    helper = Path(__file__).with_name('Copy-LauncherAccess.ps1')
    subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                    '-File', str(helper), '-Source', str(source), '-Destination', str(stage),
                    '-Inventory', str(paths), '-RootTemplate', str(template)], check=True)
    return {**restored, 'dacl_verifiees': len(names)}


def inventory_changes(before, after, old_inactive, new_inactive):
    added = sorted(after.keys() - before.keys())
    removed = sorted(before.keys() - after.keys())
    replaced = sorted(p for p in before.keys() & after.keys() if before[p] != after[p])
    exclusions = sorted(Path(s) for s in old_inactive ^ new_inactive)
    if not any((added, removed, replaced, exclusions)):
        return ''
    groups = [('+', added), ('-', removed), ('~', replaced), ('retour', exclusions)]
    samples = []
    for i in range(8):
        samples.extend(f'{mark} {paths[i].as_posix()}' for mark, paths in groups if i < len(paths))
        if len(samples) >= 8:
            break
    counts = f'{len(added)} ajouté(s), {len(removed)} retiré(s), {len(replaced)} type(s) modifié(s)'
    if exclusions:
        counts += f', {len(exclusions)} exclusion(s) de retour modifiée(s)'
    return f'{counts}. Chemins relatifs : ' + ' | '.join(samples[:8])


def qualify_permissions(source, destination, qualification):
    if os.name != 'nt':
        raise ValueError('La qualification des permissions NTFS nécessite Windows.')
    source, destination = migration_paths(source, destination)
    qualification = seed_path(source, destination, qualification)
    if qualification.exists():
        raise ValueError('Le dossier dédié à la qualification doit être neuf.')
    inactive = inactive_rollbacks(source)
    expected = inventory(source, inactive, hashes=False)
    if Path('espaces-prives/espaces.sqlite3') not in expected or Path(RECEIPT) in expected:
        raise ValueError('Racine historique du lanceur attendue.')
    private_directory(qualification, staging=True)
    stage = qualification / 'temoins'
    private_directory(stage, staging=True)
    for name, kind in expected.items():
        if kind is None:
            (stage / name).mkdir(parents=True, exist_ok=True)
        else:
            (stage / name).parent.mkdir(parents=True, exist_ok=True)
            (stage / name).touch(exist_ok=False)
    def changes():
        now_inactive = inactive_rollbacks(source)
        current = inventory(source, now_inactive, hashes=False)
        return inventory_changes(expected, current, inactive, now_inactive)

    try:
        result = copy_permissions(source, stage, expected, qualification, probe=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        difference = changes()
        if difference:
            raise ValueError(f'La qualification a été interrompue. {difference}') from error
        raise
    difference = changes()
    if difference:
        raise ValueError(f'L’inventaire source a changé pendant la qualification en ligne. {difference}')
    return {'statut': 'permissions_verifiees', 'repertoire_temoin': str(stage),
            'fichiers_vides': sum(v is not None for v in expected.values()),
            'dossiers': 1 + sum(v is None for v in expected.values()), **result}


def prepare(source, destination, cache=None):
    source, destination = migration_paths(source, destination)
    ensure_offline(source)
    seeded = {}
    if cache is not None:
        cache = seed_path(source, destination, cache)
        manifest = metadata(cache / SEED_MANIFEST) or {}
        if (manifest.get('format') != 1 or manifest.get('source') != str(source)
                or manifest.get('destination') != str(destination) or not isinstance(manifest.get('files'), dict)):
            raise ValueError('Cet amorçage ne correspond pas à la migration.')
        seeded = manifest['files']
    inactive = inactive_rollbacks(source)
    expected = inventory(source, inactive)
    if Path('espaces-prives/espaces.sqlite3') not in expected or Path(RECEIPT) in expected:
        raise ValueError('Racine historique du lanceur attendue.')
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix='kiara-migration-') as tmp:
        private_directory(Path(tmp), staging=True)
        stage = Path(tmp) / 'donnees'
        private_directory(stage, staging=True)
        reused = set()
        for name, digest in expected.items():
            path = stage / name
            if digest is None:
                path.mkdir(exist_ok=True, parents=True)
                continue
            path.parent.mkdir(exist_ok=True, parents=True)
            if cache is not None and stable_file(name) and seeded.get(name.as_posix()) == digest:
                cached = cache / name
                if cached.is_file() and cached.resolve(strict=True) == cached and cached.stat().st_nlink == 1:
                    os.replace(cached, path)
                    reused.add(name)
                    continue
            shutil.copyfile(source / name, path)
        observed = inventory(stage)
        for name in tuple(reused):
            if observed.get(name) != expected[name]:
                shutil.copyfile(source / name, stage / name)
                with (stage / name).open('rb') as stream:
                    observed[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
                reused.remove(name)
        if observed != expected:
            raise ValueError('La source ou la copie a changé pendant la préparation.')
        rebased = []
        excluded = {Path(p.name) for p in source.iterdir() if Path(p.name) not in expected}
        for name, digest in expected.items():
            path = stage / name
            if digest is None:
                continue
            with path.open('rb') as stream:
                sqlite = stream.read(16) == b'SQLite format 3\x00'
            if sqlite:
                with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
                    if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                        raise ValueError(f'Base SQLite incohérente ({name}).')
            if launcher_config(name):
                value = json.loads(path.read_text(encoding='utf-8-sig'))
                updated = rebase(value, source, destination, excluded)
                if updated != value:
                    path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding='utf-8')
                    rebased.append(str(name))
            elif relocate_catalog_file(name, path, lambda value: rebase(value, source, destination, excluded)):
                rebased.append(str(name))
        receipt = {'format': 1, 'fichiers_verifies': sum(v is not None for v in expected.values()),
                   'fichiers_amorcage_reutilises': len(reused),
                   'configurations_relocalisees': rebased, 'anciens_retours_conserves_a_la_source': sorted(inactive)}
        (stage / RECEIPT).write_text(json.dumps(receipt), encoding='utf-8')
        if os.name == 'nt':
            copy_permissions(source, stage, expected, Path(tmp))
        ensure_offline(source)
        if inventory(source, inactive) != expected:
            raise ValueError('La source a changé pendant la préparation.')
        stage.rename(destination)
        return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--amorcer', type=Path, metavar='CACHE', help='Précopier les fichiers stables pendant le service')
    mode.add_argument('--depuis-amorcage', type=Path, metavar='CACHE', help='Réutiliser les fichiers précopiés hors ligne')
    mode.add_argument('--qualifier-permissions', type=Path, metavar='REPERTOIRE',
                      help='Vérifier en service les propriétaires et DACL sur des témoins sans données')
    args = parser.parse_args()
    if args.qualifier_permissions:
        result = qualify_permissions(args.source, args.destination, args.qualifier_permissions)
    elif args.amorcer:
        result = prime(args.source, args.destination, args.amorcer)
    else:
        result = prepare(args.source, args.destination, args.depuis_amorcage)
    print(json.dumps(result, ensure_ascii=False))
