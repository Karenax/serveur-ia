"""Resolve the reviewed runtime profiles without reading installed environments."""
import argparse
from codecs import BOM_UTF8
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

from verrous_runtime import OUT, PROFILES, ROOT, local_artifacts


PIN_VERSION = r'[0-9][A-Za-z0-9_.!+-]*'
REQUIREMENT_NAME = re.compile(r'^[ \t]*([A-Za-z0-9][A-Za-z0-9_.-]*)(?=[ \t]*(?:[\[<>=!~@;#]|$))')
EXACT_PIN = re.compile(rf'[ \t]*[A-Za-z0-9_.-]+[ \t]*==[ \t]*({PIN_VERSION})[ \t]*(?:#.*)?')


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('Clé dupliquée dans les profils Python.')
    return result


def load_profiles():
    definitions = json.loads((OUT/'profils.json').read_text(encoding='utf-8-sig'),
                             object_pairs_hook=unique_keys)
    if definitions['format'] != 2 or set(definitions['profiles']) != set(PROFILES):
        raise ValueError('Définition incomplète des profils Python.')
    private = set(definitions['local_exclusions']) | local_artifacts(definitions).keys()
    common = definitions['common_pins']
    if not isinstance(common, dict) or any(
        not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', package) or not isinstance(version, str) or not re.fullmatch(PIN_VERSION, version)
        for package, version in common.items()
    ):
        raise ValueError('Déclaration des pins communes invalide.')
    for name, profile in definitions['profiles'].items():
        shared = profile.pop('use_common_pins', [])
        if not isinstance(shared, list) or not all(isinstance(package, str) for package in shared):
            raise ValueError(f'Liste des pins communes invalide pour {name}.')
        pins = profile['pins']
        declared = {re.sub(r'[-_.]+', '-', package.lower()) for package in pins}
        if len(declared) != len(pins):
            raise ValueError(f'Pins locales dupliquées pour {name}.')
        for package in shared:
            if package not in common:
                raise ValueError(f'Pin commune inconnue pour {name} ({package}).')
            if package in declared:
                raise ValueError(f'Pin déclarée deux fois pour {name} ({package}).')
            pins[package] = common[package]
            declared.add(package)
        if declared & private:
            raise ValueError(f'Paquet local déclaré dans le verrou public de {name} : {", ".join(sorted(declared & private))}.')
    return definitions


def sync_source_pins(*, write=False):
    definitions = load_profiles()
    common = definitions['common_pins']
    sources = definitions.get('requirement_sources')
    if not isinstance(sources, dict) or not sources:
        raise ValueError('Déclaration des fichiers sources de dépendances manquante.')

    root = ROOT.resolve()
    shared_path = root/'shared/pyproject.toml'
    shared_project = tomllib.loads(shared_path.read_text(encoding='utf-8-sig'))['project']
    shared_dependency = f'cryptography=={common["cryptography"]}'
    cryptography_dependencies = [requirement for requirement in shared_project.get('dependencies', [])
                                 if (match := REQUIREMENT_NAME.match(requirement))
                                 and match[1].lower() == 'cryptography']
    if cryptography_dependencies != [shared_dependency]:
        raise ValueError(f'La dépendance dans shared/pyproject.toml doit être {shared_dependency}.')
    planned = {}
    seen = set()
    for relative, packages in sources.items():
        path = (root/relative).resolve()
        if not path.is_relative_to(root) or path in seen or '..' in Path(relative).parts:
            raise ValueError(f'Chemin source invalide ou dupliqué ({relative}).')
        seen.add(path)
        if not isinstance(packages, list) or not packages or any(
            not isinstance(package, str) or package not in common for package in packages
        ) or len(set(packages)) != len(packages):
            raise ValueError(f'Références de pins communes invalides dans {relative}.')

        original_bytes = path.read_bytes()
        original = original_bytes.decode('utf-8-sig')
        lines = original.splitlines(keepends=True)
        locations = {}
        for index, line in enumerate(lines):
            match = REQUIREMENT_NAME.match(line.rstrip('\r\n'))
            if match:
                package = re.sub(r'[-_.]+', '-', match[1].lower())
                locations.setdefault(package, []).append(index)
        for package in packages:
            matches = locations.get(package, ())
            if len(matches) != 1:
                raise ValueError(f'Pin commune absente ou ambiguë dans {relative} ({package}).')
            index = matches[0]
            line = lines[index]
            match = EXACT_PIN.fullmatch(line.rstrip('\r\n'))
            if not match:
                raise ValueError(f'Pin commune non exacte dans {relative} ({package}).')
            lines[index] = line[:match.start(1)] + common[package] + line[match.end(1):]
        updated = ''.join(lines)
        if updated != original:
            encoding = 'utf-8-sig' if original_bytes.startswith(BOM_UTF8) else 'utf-8'
            planned[path] = (original_bytes, updated.encode(encoding))

    if planned and not write:
        names = ', '.join(path.relative_to(root).as_posix() for path in planned)
        raise ValueError(f'Pins communes à synchroniser avec --sync-sources write ({names}).')
    if planned:
        with tempfile.TemporaryDirectory(prefix='common-pins-', dir=root) as folder:
            staged = {}
            for index, (path, (original, updated)) in enumerate(planned.items()):
                candidate = Path(folder)/str(index)
                candidate.write_bytes(updated)
                staged[path] = (candidate, original)
            applied = []
            for path, (candidate, original) in staged.items():
                relative = path.relative_to(root).as_posix()
                try:
                    if path.read_bytes() != original:
                        raise OSError('Le fichier a changé depuis sa lecture.')
                    candidate.replace(path)
                except OSError as error:
                    completed = ', '.join(applied) or 'aucun'
                    raise OSError(f'Synchronisation interrompue pour {relative}. '
                                  f'Fichiers actualisés ({completed}). {error}') from error
                applied.append(relative)
    return len(sources)


def compile_profiles(output, names, uv):
    definitions = load_profiles()
    manifest_path = output/'manifest.json'
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    else:
        manifest = {'format': 1, 'environments': {}}
    manifest['local_exclusions'] = definitions['local_exclusions']
    manifest['local_artifacts'] = local_artifacts(definitions)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='runtime-locks-', dir=output) as temp:
        stage = Path(temp)
        for name in names:
            profile = definitions['profiles'][name]
            pins = profile['pins']
            refs = profile.get('source_urls', {})
            source = stage/(name+'.in')
            source.write_text(''.join(f'{pkg} @ {refs[pkg]}\n' if pkg in refs else f'{pkg}=={version}\n'
                                     for pkg, version in sorted(pins.items())), encoding='utf-8', newline='\n')
            lock = stage/(name+'.requirements.txt')
            subprocess.run(
                [str(uv), '--no-config', '--no-python-downloads', '--quiet', 'pip', 'compile', str(source),
                 '--python-version', profile['python'],
                 '--python-platform', profile['platform'], '--generate-hashes', '--no-header', '--no-annotate',
                 '--output-file', str(lock)],
                check=True, timeout=300,
            )
            contents = lock.read_text(encoding='utf-8')
            packages = dict(re.findall(r'^([a-z0-9_.-]+)==([^\s;]+)', contents, re.M))
            for pkg in refs:
                if not re.search(r'^'+re.escape(pkg)+r'\s+@\s+', contents, re.M):
                    raise ValueError(f'La source directe de {pkg} a disparu du verrou {name}.')
                packages[pkg] = pins[pkg]
            expected = {re.sub(r'[-_.]+', '-', key.lower()): version for key, version in pins.items()}
            if packages != expected or '--hash=sha256:' not in contents:
                raise ValueError(f'Le verrou {name} diffère des versions approuvées.')
            lock.write_text(contents, encoding='utf-8', newline='\n')
            manifest['environments'][name] = {'packages': dict(sorted(pins.items())),
                                             'sha256': hashlib.sha256(lock.read_bytes()).hexdigest()}
        next_pointer = None
        pointer = ROOT/'toolchain/hermes-security-runtime/runtime.json'
        if output.resolve() == OUT.resolve() and 'hermes-fred' in names and pointer.is_file():
            original_pointer = pointer.read_bytes()
            active_pointer = json.loads(original_pointer)
            canonical_lock = OUT / 'hermes-fred.requirements.txt'
            if (ROOT / active_pointer['runtime_lock']).resolve() == canonical_lock.resolve():
                next_pointer = {**active_pointer,
                                'runtime_lock_sha256': manifest['environments']['hermes-fred']['sha256']}
        next_manifest = stage/'manifest.json'
        next_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n',
                                 encoding='utf-8', newline='\n')
        if next_pointer is not None:
            next_pointer_path = stage/'runtime.json'
            next_pointer_path.write_text(json.dumps(next_pointer, ensure_ascii=False, indent=4)+'\n', encoding='utf-8')
            if pointer.read_bytes() != original_pointer:
                raise ValueError('Le pointeur Hermes a changé pendant la génération du verrou.')
        for name in names:
            filename = name+'.requirements.txt'
            (stage/filename).replace(output/filename)
        next_manifest.replace(manifest_path)
        if next_pointer is not None:
            if pointer.read_bytes() != original_pointer:
                raise ValueError('Le pointeur Hermes a changé pendant la publication du verrou.')
            next_pointer_path.replace(pointer)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--output', type=Path)
    target.add_argument('--sync-sources', choices=('check', 'write'))
    parser.add_argument('--profile', action='append', choices=PROFILES)
    parser.add_argument('--uv', type=Path)
    args = parser.parse_args()
    if args.sync_sources:
        if args.profile or args.uv:
            parser.error('--profile et --uv sont réservés à la compilation de verrous.')
        try:
            count = sync_source_pins(write=args.sync_sources == 'write')
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f'{count} fichiers sources de dépendances concordent avec les pins communes.')
    else:
        uv = args.uv or shutil.which('uv')
        if not uv:
            parser.error('uv introuvable. Fournir son chemin avec --uv.')
        compile_profiles(args.output, tuple(dict.fromkeys(args.profile or PROFILES)), uv)
