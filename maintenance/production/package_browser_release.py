"""Assembler le lot serveur 4.0.81 depuis le runtime actif 4.0.80-sans-hermes.

Script ciblé, sans argument. Il reprend du runtime actif le contenu et la liste
des modules Projets, Basalt, EG2, de la console et du démarrage (agent/app,
agent/backend, agent/scripts, agent/extensions, lanceur hors releases.py et
gateway_desktop_downloads.py, maintenance/basalt, maintenance/maya,
Start-Interface-Qwen.ps1), puis applique la génération standard de
``package_server`` : portail compilé du lot, wheel et sources partagées du
checkout vérifiées, interface agent/web et vérificateurs maintenance actuels.

Le ZIP, sa SBOM et ``build-manifest-serveur.json`` sont écrits dans
``installation-kiara/lots/4.0.81``. Aucun fichier du runtime, du checkout ni de
la production n'est modifié, et aucune construction n'est lancée par ce module
tant que ``main`` n'est pas appelé.
"""
import json
import stat
import subprocess
import tempfile
from pathlib import Path
import sys
import zipfile

MAINTENANCE = Path(__file__).resolve().parents[1]
ROOT = MAINTENANCE.parent
if str(MAINTENANCE) not in sys.path:
    sys.path.insert(0, str(MAINTENANCE))

from build_manifest import ROOT as PROJECT_ROOT, digest, generate, source_names, source_path
from build_shared_wheel import MANIFEST_NAME, verified_wheel
from dependency_inventory import RUNTIMES
from package_server import WHEEL_PREFIX
from verify_server_runtime import verify as verify_runtime

LOT = PROJECT_ROOT / 'installation-kiara/lots/4.0.81'
RUNTIME = PROJECT_ROOT / 'installation-kiara/versions/4.0.80-sans-hermes'
BASELINE = PROJECT_ROOT / 'installation-kiara/lots/4.0.80/build-manifest-serveur.json'
WEB_DIST = LOT / 'dist-web'
WHEEL_FOLDER = PROJECT_ROOT / 'toolchain/build-python/local-wheels'
INVENTORY_PYTHON = PROJECT_ROOT / 'toolchain/build-python/Scripts/python.exe'
ARTIFACT_NAME = 'kiara-server-sources.zip'
MANIFEST_NAME_OUT = 'build-manifest-serveur.json'

# Contenu repris du runtime actif, prioritaire sur le checkout.
OVERLAY_SCOPES = ('agent/app', 'agent/backend', 'agent/scripts', 'agent/extensions',
                  'maintenance/basalt', 'maintenance/maya', 'lanceur')
RUNTIME_FILES = ('Start-Interface-Qwen.ps1',)
# Fichiers du checkout qui restent prioritaires à l'intérieur des scopes repris.
CHECKOUT_FILES = ('lanceur/releases.py', 'lanceur/gateway_desktop_downloads.py')
# Documentation et verrous ajoutés par package_server.
STANDARD_FILES = ('RECONSTRUIRE-FRED.md', 'ARCHITECTURE-ACTUELLE.md',
                  'dependances/verrous/manifest.json')
# Jamais embarqués : caches, binaires et paquets d'installation.
FORBIDDEN_SUFFIXES = {'.pyc', '.pyo', '.pyd', '.so', '.exe', '.msi', '.msix',
                      '.7z', '.tar', '.xz', '.whl'}
MODULE_ROOTS = ('lanceur', 'agent/app', 'agent/backend', 'agent/scripts', 'shared/kiara_shared')


def plain_file(path):
    """Refuser tout lien ou point de reparse avant lecture."""
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f'Lien ou reparse point inattendu ({path}).')
    if not path.is_file():
        raise ValueError(f'Fichier attendu ({path}).')
    return path


def in_overlay_scope(name):
    return name in RUNTIME_FILES or any(name.startswith(scope + '/') for scope in OVERLAY_SCOPES)


def baseline_files():
    manifest = json.loads(BASELINE.read_text(encoding='utf-8-sig'))
    if manifest.get('component') != 'server' or manifest.get('version') != 2:
        raise ValueError('Manifeste serveur 4.0.80 attendu comme référence.')
    return set(manifest['source_files']), manifest


def runtime_files(baseline):
    """Liste et contenu du runtime actif pour les modules repris."""
    selected = {}
    for scope in OVERLAY_SCOPES:
        folder = RUNTIME / scope
        if not folder.is_dir():
            raise ValueError(f'Dossier du runtime actif absent ({scope}).')
        for path in sorted(folder.rglob('*')):
            relative = path.relative_to(RUNTIME).as_posix()
            if '__pycache__' in relative.split('/'):
                continue
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError(f'Lien ou reparse point inattendu dans le runtime actif ({relative}).')
            if path.is_dir():
                continue
            plain_file(path)
            suffix = path.suffix.lower()
            if suffix in FORBIDDEN_SUFFIXES:
                raise ValueError(f'Fichier interdit dans le runtime actif ({relative}).')
            if relative in baseline or suffix == '.py':
                if relative in CHECKOUT_FILES:
                    continue
                selected[relative] = path
    for name in RUNTIME_FILES:
        if name not in selected:
            selected[name] = plain_file(RUNTIME / name)
    return selected


def checkout_files():
    """Génération standard de package_server, hors scopes repris du runtime."""
    selected = {}
    for name in source_names('server', WEB_DIST):
        if in_overlay_scope(name) and name not in CHECKOUT_FILES:
            continue
        selected[name] = plain_file(source_path(name, WEB_DIST))
    return selected


def assembly():
    """Plan d'assemblage complet, sans aucune écriture."""
    baseline, reference = baseline_files()
    runtime = runtime_files(baseline)
    checkout = checkout_files()
    duplicate = sorted(set(runtime) & set(checkout))
    if duplicate:
        raise ValueError('Fichier assemblé deux fois : ' + ', '.join(duplicate))
    files = {**checkout, **runtime}
    locks = tuple(profile + '.requirements.txt' for profile in RUNTIMES['server'])
    standard = {}
    for name in (*STANDARD_FILES, *('dependances/verrous/' + lock for lock in locks)):
        standard[name] = plain_file(PROJECT_ROOT / name)
    duplicate = sorted(set(files) & set(standard))
    if duplicate:
        raise ValueError('Fichier standard déjà assemblé : ' + ', '.join(duplicate))
    dropped = sorted(name for name in source_names('server', WEB_DIST)
                     if in_overlay_scope(name) and name not in files)
    absent = sorted(name for name in baseline if in_overlay_scope(name) and name not in files)
    overrides = sorted(name for name, path in runtime.items()
                       if (PROJECT_ROOT / name).is_file() and digest(path) != digest(PROJECT_ROOT / name))
    return files, standard, runtime, overrides, dropped, absent, reference


def report(files, standard, runtime, overrides, dropped, absent, artifact,
           wheel, wheel_hash, sbom):
    """Manifeste standard, empreintes prises sur les octets réellement assemblés."""
    data = generate(artifact, 'server', web_dist=WEB_DIST)
    data['source_files'] = {name: digest(path) for name, path in sorted(files.items())}
    data['artifact']['kind'] = 'sources-with-agent-web'
    data['shared_wheel'] = {WHEEL_PREFIX + wheel.name: wheel_hash,
                            WHEEL_PREFIX + MANIFEST_NAME: digest(WHEEL_FOLDER / MANIFEST_NAME)}
    data['sbom'] = {'file': sbom.name, 'sha256': digest(sbom)}
    data['assembly'] = {
        'runtime': RUNTIME.relative_to(PROJECT_ROOT).as_posix(),
        'runtime_scopes': list(OVERLAY_SCOPES),
        'runtime_files': len(runtime),
        'runtime_overrides': overrides,
        'checkout_files': sorted(CHECKOUT_FILES),
        'checkout_only_modules_dropped': dropped,
        'reference_absent_from_runtime': absent,
        'web_dist': WEB_DIST.relative_to(PROJECT_ROOT).as_posix(),
        'shared_wheel': WHEEL_FOLDER.relative_to(PROJECT_ROOT).as_posix(),
        'standard_files': sorted(standard),
        'installers': 'binaires .exe/.msi/.zip exclus ; catalogue lanceur/installateurs conservé car lu par le runtime',
    }
    data['derived_from'] = {
        'manifest': BASELINE.relative_to(PROJECT_ROOT).as_posix(),
        'manifest_sha256': digest(BASELINE),
        'version': BASELINE.parent.name,
        'runtime': RUNTIME.relative_to(PROJECT_ROOT).as_posix(),
    }
    return data


def check_archive(artifact, manifest, runtime):
    """Contrôle ciblé : aucun pyc, aucun module manquant ou supplémentaire."""
    with zipfile.ZipFile(artifact) as packed:
        names = packed.namelist()
    if len(names) != len(set(names)):
        raise ValueError('Entrée dupliquée dans le paquet serveur.')
    for name in names:
        if name.lower().endswith(('.pyc', '.pyo')):
            raise ValueError(f'Cache Python dans le paquet ({name}).')
        if name.startswith('lanceur/installateurs/') and not name.endswith('.json'):
            raise ValueError(f'Programme d’installation dans le paquet ({name}).')
    expected = {name for name in (*runtime, *CHECKOUT_FILES) if name.lower().endswith('.py')}
    packed_py = {name for name in names
                 if name.lower().endswith('.py') and in_overlay_scope(name)}
    missing = sorted(expected - packed_py)
    extra = sorted(packed_py - expected)
    if missing or extra:
        raise ValueError('Modules Python incohérents : ' + ', '.join(missing + extra))
    with tempfile.TemporaryDirectory(prefix='kiara-4081-serveur-') as staging:
        with zipfile.ZipFile(artifact) as packed:
            packed.extractall(staging)
        verify_runtime(Path(staging), manifest)
    return len(names)


def main():
    for name in (ARTIFACT_NAME, MANIFEST_NAME_OUT, ARTIFACT_NAME + '.cdx.json'):
        if (LOT / name).exists():
            raise SystemExit(f'Lot 4.0.81 déjà construit ({name}) : retirer le candidat existant avant de reconstruire.')
    if not WEB_DIST.is_dir() or not WHEEL_FOLDER.is_dir() or not INVENTORY_PYTHON.is_file():
        raise SystemExit('Portail du lot, wheel locale ou interpréteur d’inventaire absent.')
    files, standard, runtime, overrides, dropped, absent, _reference = assembly()
    wheel, wheel_hash = verified_wheel(WHEEL_FOLDER, source_root=PROJECT_ROOT)
    LOT.mkdir(parents=True, exist_ok=True)
    artifact = LOT / ARTIFACT_NAME
    with zipfile.ZipFile(artifact, 'w', compression=zipfile.ZIP_DEFLATED) as packed:
        for name in sorted(files):
            packed.write(files[name], name)
        for name in sorted(standard):
            packed.write(standard[name], name)
        packed.write(wheel, WHEEL_PREFIX + wheel.name)
        packed.write(WHEEL_FOLDER / MANIFEST_NAME, WHEEL_PREFIX + MANIFEST_NAME)
    sbom = artifact.with_name(artifact.name + '.cdx.json')
    subprocess.run([str(INVENTORY_PYTHON), '-B', str(PROJECT_ROOT / 'maintenance/dependency_inventory.py'),
                    '--scope', 'server', '--output', str(sbom), '--artifact', str(artifact)], check=True)
    data = report(files, standard, runtime, overrides, dropped, absent, artifact,
                  wheel, wheel_hash, sbom)
    total = check_archive(artifact, data, runtime)
    (LOT / MANIFEST_NAME_OUT).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                                         encoding='utf-8')
    print(f'{artifact} : {total} fichiers, {len(runtime)} repris du runtime {RUNTIME.name}')


if __name__ == '__main__':
    main()
