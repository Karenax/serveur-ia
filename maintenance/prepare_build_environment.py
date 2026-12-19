"""Prepare the isolated Windows builder; application runtimes stay build-tool free."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from build_shared_wheel import build_wheel, install_wheel
from verrous_runtime import verified_lock

ROOT=Path(__file__).resolve().parents[1]


def main(*, uv=None, base_python=None):
    lock = verified_lock('construction-windows')
    if uv is None:
        hermes_uv = Path(os.environ['LOCALAPPDATA'])/'hermes/bin/uv.exe'
        uv = hermes_uv if hermes_uv.is_file() else shutil.which('uv')
    if uv is None:
        raise FileNotFoundError('uv introuvable. Fournir son chemin avec --uv.')

    target = ROOT/'toolchain/build-python'
    python = target/'Scripts/python.exe'
    command = [str(uv), '--no-config']
    if not python.is_file():
        bootstrap = Path(base_python or os.environ.get('KIARA_RUNTIME_PYTHON')
                         or ROOT/'Strata-src/.venv/Scripts/python.exe').expanduser().resolve()
        subprocess.run([*command, 'venv', '--no-python-downloads', '--python',
                        str(bootstrap), str(target)], check=True)
    install = [*command, 'pip', 'install', '--python', str(python)]
    subprocess.run([*install, '--require-hashes', '--require-build-hashes',
                    '--build-constraints', str(lock), '-r', str(lock)], check=True)
    wheelhouse = target/'local-wheels'
    build_wheel(python, wheelhouse)
    install_wheel(python, wheelhouse)
    subprocess.run([*command, 'pip', 'check', '--python', str(python)], check=True)
    print('Builder ready:', python)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--uv', type=Path, help='Chemin explicite vers uv.exe')
    parser.add_argument('--base-python', type=Path, help='Interpréteur pour un venv neuf')
    args = parser.parse_args()
    main(uv=args.uv, base_python=args.base_python)
