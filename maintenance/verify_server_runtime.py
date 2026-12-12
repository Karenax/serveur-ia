"""Compare the release tree and the two runtime imports to the server qualified in acceptance."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import tempfile


MODULE_ROOTS = ('lanceur', 'agent/app', 'agent/backend', 'agent/scripts', 'shared/kiara_shared')
ENTRYPOINTS = ('lanceur/app.py', 'agent/app/main.py', 'agent/backend/app/__init__.py',
               'agent/scripts/extract_document_worker.py', 'shared/kiara_shared/agent_auth.py')
WHEELS = 'dependances/kiara-shared/'
WHEEL_MANIFEST = WHEELS + 'kiara-shared.build-manifest.json'
IMPORT_SUFFIXES = {'.py', '.pyw', '.pyc', '.pyo', '.pyd', '.so', '.pth'}
WHEEL_CHECKER = 'maintenance/build_shared_wheel.py'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def checked_path(path):
    path = Path(path).absolute()
    if '..' in path.parts:
        raise ValueError(f'Chemin non canonique ({path}).')
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f'Chemin redirigé ({part}).')
    return path


def file_map(value):
    if not isinstance(value, dict) or not value:
        raise ValueError('Inventaire de fichiers absent.')
    names = set()
    for name, sha in value.items():
        relative = PurePosixPath(name)
        windows = PureWindowsPath(name)
        if (not relative.parts or relative.as_posix() != name or relative.is_absolute() or windows.drive
                or '\\' in name or ':' in name or '..' in relative.parts or name.casefold() in names
                or any(part.endswith((' ', '.')) for part in relative.parts)
                or not isinstance(sha, str) or not re.fullmatch('[a-f0-9]{64}', sha)):
            raise ValueError(f'Entrée de manifeste invalide ({name}).')
        names.add(name.casefold())
    return value


def plain_tree(folder):
    for entry in folder.iterdir():
        checked_path(entry)
        if entry.is_dir():
            yield from plain_tree(entry)
        elif entry.is_file():
            yield entry
        else:
            raise ValueError(f'Entrée de paquet inhabituelle ({entry}).')


def verify(root, manifest, *, check_caches_with_interpreters=False):
    root = checked_path(root)
    if manifest.get('component') != 'server' or manifest.get('version') != 2:
        raise ValueError('Manifeste de construction serveur attendu.')
    qualified = file_map(manifest['source_files'])
    if not all(name in qualified for name in ENTRYPOINTS):
        raise ValueError('Le manifeste ne couvre pas les points d’entrée de Kiara.')
    expected = {name for name in qualified if name.endswith('.py')
                and any(name.startswith(prefix + '/') for prefix in MODULE_ROOTS)}
    for name, sha in qualified.items():
        if digest(checked_path(root / name)) != sha:
            raise ValueError(f'Fichier différent de la recette ({name}).')
    for prefix in MODULE_ROOTS:
        for path in plain_tree(checked_path(root / prefix)):
            name = path.relative_to(root).as_posix()
            if check_caches_with_interpreters and path.suffix == '.pyc' and path.parent.name == '__pycache__':
                source = Path(importlib.util.source_from_cache(str(path)))
                if source.relative_to(root).as_posix() in expected:
                    continue
            if path.suffix.lower() in IMPORT_SUFFIXES and name not in qualified:
                raise ValueError(f'Module absent de la recette ({name}).')
    for prefix in ('', 'agent', 'shared'):
        for path in (root / prefix).iterdir():
            if path.suffix.lower() in IMPORT_SUFFIXES and path.relative_to(root).as_posix() not in qualified:
                raise ValueError(f'Module absent de la recette ({path}).')
            if path.is_dir():
                for init in ('__init__.py', '__init__.pyc', '__init__.pyd'):
                    entry = path / init
                    if entry.is_file() and entry.relative_to(root).as_posix() not in qualified:
                        raise ValueError(f'Paquet absent de la recette ({entry}).')
    return len(expected)


def wheel_files(root, manifest):
    hashes = file_map(manifest.get('shared_wheel'))
    wheels = [name for name in hashes if re.fullmatch(r'dependances/kiara-shared/kiara_shared-[\w.]+-py3-none-any\.whl', name)]
    if len(wheels) != 1 or set(hashes) != {wheels[0], WHEEL_MANIFEST} or WHEEL_CHECKER not in manifest['source_files']:
        raise ValueError('La wheel Kiara et son vérificateur doivent figurer au manifeste qualifié.')
    folder = checked_path(root / WHEELS)
    if {p.relative_to(root).as_posix() for p in plain_tree(folder)} != set(hashes):
        raise ValueError('Contenu du dossier de wheel Kiara différent du lot qualifié.')
    for name, sha in hashes.items():
        if digest(root / name) != sha:
            raise ValueError(f'Fichier de wheel différent de la recette ({name}).')
    description = json.loads((root / WHEEL_MANIFEST).read_text('utf-8-sig'))
    sources = {name.removeprefix('shared/'): sha for name, sha in manifest['source_files'].items()
               if name.startswith('shared/kiara_shared/') and name.endswith('.py')}
    archived = {name: sha for name, sha in file_map(description['source_files']).items()
                if name.startswith('kiara_shared/') and name.endswith('.py')}
    if sources != archived or description['artifact']['name'] != Path(wheels[0]).name:
        raise ValueError('Les sources Kiara partagées diffèrent de celles de la wheel qualifiée.')
    return root / wheels[0]


def selected_pythons(root, data):
    launcher = os.environ.get('KIARA_RUNTIME_PYTHON')
    if not launcher:
        pointer = data / 'launcher-runtime.json'
        if pointer.exists():
            config = json.loads(checked_path(pointer).read_text('utf-8-sig'))
            relative = config.get('python')
            if not isinstance(relative, str) or config.get('format') != 1:
                raise ValueError('Configuration du Python du lanceur invalide.')
            launcher = checked_path(root / relative)
            if (not launcher.is_relative_to(root / 'toolchain') or launcher.name.lower() != 'python.exe'
                    or digest(launcher) != config.get('sha256')):
                raise ValueError('Le Python du lanceur diffère de sa configuration.')
        else:
            launcher = root / 'Strata-src/.venv/Scripts/python.exe'
    agent = os.environ.get('KIARA_PROJECT_PYTHON') or os.environ.get('KIARA_AGENT_PYTHON')
    if not agent:
        config = data / 'project-service.json'
        if not config.exists():
            config = data / 'agent-service.json'
        agent = json.loads(checked_path(config).read_text('utf-8-sig')).get('python')
    if not agent or not all(Path(p).is_absolute() for p in (launcher, agent)):
        raise ValueError('Sélectionnez les interpréteurs du lanceur et du service Projets.')
    return {'lanceur': checked_path(launcher), 'projets': checked_path(agent)}


def verify_cache(path, compiled):
    import py_compile

    source = Path(importlib.util.source_from_cache(str(path)))
    if not source.is_file():
        raise ValueError(f'Cache Python sans source ({path}).')
    options = [opt for opt in ('', '1', '2')
               if Path(importlib.util.cache_from_source(str(source), optimization=opt)) == path]
    if not options:
        raise ValueError(f'Cache Python inattendu ({path}).')
    py_compile.compile(str(source), cfile=str(compiled), optimize=int(options[0] or 0), doraise=True)
    content = path.read_bytes()
    if content[:4] != importlib.util.MAGIC_NUMBER or compiled.read_bytes()[16:] != content[16:]:
        raise ValueError(f'Cache Python différent de sa source qualifiée ({path}).')


def verify_installed(root, role):
    # This function is executed by each selected interpreter in its real import context.
    from importlib.metadata import distribution

    if sys.pycache_prefix:
        raise ValueError('Le cache Python externe doit être désactivé pour ce runtime qualifié.')
    package = distribution('kiara-shared')
    installed = checked_path(package.locate_file('kiara_shared'))
    spec = importlib.util.find_spec('kiara_shared')
    if not spec or not spec.origin or Path(spec.origin) != installed / '__init__.py':
        raise ValueError('Le Python utilisé ne résout pas la wheel Kiara sélectionnée.')
    if role == 'projets':
        for name in ('app', 'backend'):
            spec = importlib.util.find_spec(name)
            if not spec or tuple(map(Path, spec.submodule_search_locations or ())) != (root / 'agent' / name,):
                raise ValueError(f'Le service Projets importe {name} hors du candidat.')
    checker = Path(__file__).with_name('build_shared_wheel.py')
    checker_globals = {'__name__': 'kiara_qualified_wheel_check', '__file__': str(checker)}
    exec(compile(checker.read_bytes(), str(checker), 'exec'), checker_globals)
    checker_globals['check_installed_wheel'](root / WHEELS)
    # pip can precompile the installed package. Never load a candidate pyc to validate it.
    with tempfile.TemporaryDirectory() as temp:
        compiled = Path(temp) / 'expected.pyc'
        for path in plain_tree(installed):
            if path.suffix.lower() != '.pyc':
                if '__pycache__' in path.relative_to(installed).parts:
                    raise ValueError(f'Fichier supplémentaire dans le cache Kiara ({path}).')
                continue
            verify_cache(path, compiled)
        roots = ('lanceur', 'shared/kiara_shared') if role == 'lanceur' else ('agent/app', 'agent/backend', 'agent/scripts')
        for prefix in roots:
            for path in (root / prefix).rglob('*.pyc'):
                verify_cache(checked_path(path), compiled)


def attest(root, manifest_file, data, proofs=()):
    root = checked_path(root)
    raw = checked_path(manifest_file).read_bytes()
    manifest = json.loads(raw.decode('utf-8-sig'))
    verify(root, manifest, check_caches_with_interpreters=True)
    portal = 'agent/web/dist/'
    expected_portal = {name for name in manifest['source_files'] if name.startswith(portal)}
    if (portal + 'index.html' not in expected_portal
            or {p.relative_to(root).as_posix() for p in plain_tree(checked_path(root / portal))} != expected_portal):
        raise ValueError('Le portail servi contient des fichiers différents du paquet qualifié.')
    wheel = wheel_files(root, manifest)
    interpreters = selected_pythons(root, data)
    receipt = {'manifeste_sha256': hashlib.sha256(raw).hexdigest(),
               'wheel_sha256': manifest['shared_wheel'][WHEELS + wheel.name],
               **{f'python_{role}_sha256': digest(path) for role, path in interpreters.items()}}
    for proof in proofs:
        value = json.loads(checked_path(proof).read_text('utf-8-sig'))
        if value.get('serveur_qualifie') != receipt:
            raise ValueError(f'La preuve {proof.name} ne correspond pas au serveur et aux Python qualifiés.')
    for role, python in interpreters.items():
        # -c gives the launcher script directory (or the Uvicorn cwd) first priority.
        # Keep the launcher's normal PYTHONPATH. Projets sets its own path in AgentService.
        folder = root / ('lanceur' if role == 'lanceur' else 'agent')
        env = dict(os.environ)
        if role == 'projets':
            env['PYTHONPATH'] = str(folder)
        code = ("import runpy,sys; runpy.run_path(sys.argv[1])['verify_installed']"
                "(__import__('pathlib').Path(sys.argv[2]),sys.argv[3])")
        subprocess.run([str(python), '-B', '-c', code, str(Path(__file__).resolve()), str(root), role],
                       cwd=folder, env=env, timeout=90, check=True, stdin=subprocess.DEVNULL)
    return receipt


def qualify(root, manifest_file, data, proof, command):
    if os.path.lexists(proof):
        raise ValueError('Choisissez un nouveau fichier de preuve pour cette recette.')
    receipt = attest(root, manifest_file, data)
    subprocess.run(command, check=True)
    if attest(root, manifest_file, data) != receipt:
        raise ValueError('Le runtime a changé pendant la recette.')
    path = checked_path(proof)
    result = json.loads(path.read_text('utf-8-sig'))
    if result.get('surface') not in ('web', 'webview2') or 'serveur_qualifie' in result:
        raise ValueError('La recette doit produire sa nouvelle preuve de navigation.')
    result['serveur_qualifie'] = receipt
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8',
                                     prefix='.kiara-recette-', delete=False) as out:
        staging = Path(out.name)
    try:
        staging.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runtime', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--proof', type=Path, action='append', default=[])
    parser.add_argument('--qualify', type=Path, metavar='NEW_NAVIGATION_PROOF')
    parser.add_argument('--recipe', nargs=argparse.REMAINDER, metavar='COMMAND')
    args = parser.parse_args()
    if args.qualify or args.recipe:
        if not (args.qualify and args.recipe) or args.proof:
            parser.error('--qualify nécessite --recipe et un nouveau fichier de preuve.')
        qualify(args.runtime, args.manifest, args.data, args.qualify, args.recipe)
    else:
        print(json.dumps(attest(args.runtime, args.manifest, args.data, args.proof)))
