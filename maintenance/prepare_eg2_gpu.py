"""Prepare an autonomous Kiara runtime from its reviewed wheel lock."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from build_shared_wheel import MANIFEST_NAME, build_wheel, install_wheel, verified_wheel
from verrous_runtime import ROOT, verified_lock


TARGETS = {
    'eg2': ROOT / 'toolchain/eg2-python',
    'eg2-gpu': ROOT / 'toolchain/eg2-gpu-python',
    'voix-serveur': ROOT / 'toolchain/phonon-standalone-python',
}


def standalone_python(interpreter):
    probe = 'import json,sys; print(json.dumps([sys._base_executable, sys.prefix == sys.base_prefix, sys.version_info[:2]]))'
    raw = subprocess.check_output([str(interpreter), '-I', '-B', '-c', probe], encoding='utf-8', timeout=20)
    base = Path(json.loads(raw)[0]).resolve(strict=True)
    raw = subprocess.check_output([str(base), '-I', '-B', '-c', probe], encoding='utf-8', timeout=20)
    _, autonomous, version = json.loads(raw)
    if not autonomous or version != [3, 12]:
        raise ValueError(f'Utiliser un CPython 3.12 autonome pour EG2 ou Phonon : {base}')
    return base


def prepare_runtime(command, profile, destination, base, lock, shared_wheel, links=None):
    python = destination / 'Scripts/python.exe'
    inherited = destination / 'Lib/site-packages/eg2_dependencies.pth'
    if inherited.exists():
        raise ValueError(f'Utiliser un dossier neuf pour dissocier EG2 du venv CPU : {destination}')
    if destination.exists() and not python.is_file():
        raise ValueError(f'Environnement de destination invalide : {destination}')
    if not python.is_file():
        relocatable = ['--relocatable'] if profile == 'eg2' else []
        subprocess.run([*command, 'venv', '--no-python-downloads', '--python',
                        str(base), *relocatable, str(destination)], check=True)
    local_links = ['--find-links', str(links)] if links is not None else []
    subprocess.run([*command, 'pip', 'sync', '--python', str(python), '--require-hashes',
                    '--only-binary=:all:', *local_links, str(lock)], check=True)
    if profile in ('eg2', 'eg2-gpu') and shared_wheel is None:
        shared_wheel = destination / 'local-wheels'
        build_wheel(python, shared_wheel)
    if shared_wheel is not None:
        install_wheel(python, shared_wheel)
        if profile == 'eg2' and shared_wheel.resolve() != destination / 'local-wheels':
            wheel, _ = verified_wheel(shared_wheel)
            bundled = destination / 'local-wheels'
            bundled.mkdir()
            shutil.copyfile(wheel, bundled / wheel.name)
            shutil.copyfile(shared_wheel / MANIFEST_NAME, bundled / MANIFEST_NAME)
    subprocess.run([*command, 'pip', 'check', '--python', str(python)], check=True)


def check_cpu_destination(destination):
    if os.path.lexists(destination) and (not destination.is_dir() or destination.resolve() != destination):
        raise ValueError(f'Dossier EG2 invalide ou redirigé : {destination}')
    if destination != TARGETS['eg2']:
        return
    for name in ('.eg2-runtime-change.json', '.eg2-secours-08.json'):
        if (destination.parent / name).exists():
            raise ValueError('Terminer la transaction EG2 en cours avant de réinstaller le runtime CPU.')
    if destination.exists():
        with socket.socket() as connection:
            connection.settimeout(1)
            if connection.connect_ex(('127.0.0.1', 8765)) == 0:
                raise ValueError('Arrêter le lanceur pour remplacer EG2, ou préparer un candidat avec --destination.')


def prepare_cpu(command, destination, base, lock, wheel, links):
    check_cpu_destination(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.eg2-install-', dir=destination.parent) as folder:
        candidate = Path(folder) / 'runtime'
        prepare_runtime(command, 'eg2', candidate, base, lock, wheel, links)
        python = candidate / 'Scripts/python.exe'
        subprocess.run([str(python), '-I', '-B', str(ROOT / 'maintenance/build_shared_wheel.py'),
                        '--check-installed', '--output', str(candidate / 'local-wheels')], check=True)
        subprocess.run([str(python), '-B', str(ROOT / 'lanceur/embedding_worker.py'), '--help'],
                       stdout=subprocess.DEVNULL, check=True)
        lock_name = '.eg2-runtime-change.lock' if destination == TARGETS['eg2'] else f'.{destination.name}-install.lock'
        guard = destination.parent / lock_name
        with guard.open('x'):
            pass
        try:
            check_cpu_destination(destination)
            previous = None
            if destination.exists():
                previous = destination.with_name(destination.name + '-avant-reinstallation-' + uuid4().hex[:8])
                destination.rename(previous)
            placed = False
            try:
                candidate.rename(destination)
                placed = True
                subprocess.run([str(destination / 'Scripts/python.exe'), '-I', '-B', '-m', 'pip', '--version'],
                               stdout=subprocess.DEVNULL, check=True, timeout=30)
            except (OSError, subprocess.SubprocessError):
                if placed:
                    destination.rename(candidate)
                if previous is not None:
                    previous.rename(destination)
                raise
            if previous is not None:
                print(f'Runtime précédent conservé dans {previous}')
        finally:
            guard.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=tuple(TARGETS), default='eg2-gpu')
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--base-python', type=Path, default=Path(sys.executable))
    parser.add_argument('--uv', type=Path)
    parser.add_argument('--shared-wheel', type=Path)
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--find-links', type=Path)
    args = parser.parse_args()
    lock = verified_lock(args.profile)
    selected = args.destination or TARGETS[args.profile]
    if not selected.name:
        parser.error('Indiquer un dossier de runtime, pas la racine du volume.')
    destination = selected.parent.resolve() / selected.name
    uv = args.uv or shutil.which('uv')
    if not uv:
        raise FileNotFoundError('uv introuvable. Fournir son chemin avec --uv.')
    command = [str(uv), '--no-config']
    if args.offline:
        command.append('--offline')
    base = standalone_python(args.base_python)
    if args.profile == 'eg2':
        prepare_cpu(command, destination, base, lock, args.shared_wheel, args.find_links)
    else:
        prepare_runtime(command, args.profile, destination.resolve(), base, lock, args.shared_wheel, args.find_links)
    print(f'{args.profile} prêt : {destination / "Scripts/python.exe"}')


if __name__ == '__main__':
    main()
