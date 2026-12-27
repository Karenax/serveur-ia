"""Build a signed Kiara .deb for Ubuntu 24.04 / Debian 13 (amd64).

The package ships the signed release archive, its sidecars and the approved
public key. It installs no per-user state: the first menu launch prepares the
user installation in a terminal, after checking the signature again.

The menu entry is fr.kiara.desktop and shows the version: upgrading from the
former kiara.desktop entry leaves the new one visible, while the launcher
turns the per-user shortcut written by installer.py into a hidden entry.
"""

import argparse
import hashlib
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
import tarfile

if __package__:
    from .verify_linux_release import release_identity, verify_release
else:
    from verify_linux_release import release_identity, verify_release

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = 'kiara-client'
MAINTAINER = 'Kiara <kiara@localhost>'
SIDECARS = ('.manifest.json', '.manifest.json.sig', '.sha256', '.sha256.sig')
SHARE = '/usr/share/kiara-client'
ARCHITECTURES = {'amd64': 'x86_64', 'arm64': 'aarch64'}
DEPENDS = (
    'python3 (>=3.12)', 'python3 (<<3.14)', 'python3-venv', 'python3-tk', 'gnome-keyring',
    'pulseaudio-utils', 'gstreamer1.0-pulseaudio', 'libegl1', 'libopengl0', 'libxcb-cursor0',
    'libnss3', 'libasound2t64 | libasound2', 'libgtk-3-0t64 | libgtk-3-0',
    'libwebkit2gtk-4.1-0', 'openssl', 'pkexec', 'xterm | x-terminal-emulator',
)
TEMPLATES = ('kiara', 'first-start', 'kiara.desktop', 'refresh-shortcut', 'update-helper')
# The package entry keeps a distinct ID so a leftover per-user kiara.desktop
# from older installations cannot mask it in the application menu.
DESKTOP_NAME = 'fr.kiara.desktop'
VERSION_PLACEHOLDER = '@KIARA_VERSION@'


def linux_text(source):
    return source.read_bytes().replace(b'\r\n', b'\n')


def desktop_text(template, version):
    """Render the menu entry, refusing an unreplaced version placeholder."""
    if not re.fullmatch(r'[A-Za-z0-9._-]+', version):
        raise ValueError(f'Version non portable pour le menu : {version!r}')
    text = linux_text(template).decode('utf-8')
    if VERSION_PLACEHOLDER not in text:
        raise ValueError('Le modèle du menu ne contient pas ' + VERSION_PLACEHOLDER + '.')
    text = text.replace(VERSION_PLACEHOLDER, version)
    if VERSION_PLACEHOLDER in text:
        raise ValueError('Version non remplacée dans le modèle du menu.')
    return text.encode('utf-8')


def write_file(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def validate_release_archive(archive):
    """Keep the first-start extraction predictable: one top folder, no escape."""
    with tarfile.open(archive, 'r:gz') as bundle:
        names = [member.name for member in bundle.getmembers()]
    if not names:
        raise ValueError('Archive Kiara Linux vide.')
    tops = set()
    for name in names:
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or not relative.parts:
            raise ValueError('Chemin inattendu dans l’archive Kiara Linux : ' + name)
        tops.add(relative.parts[0])
    if len(tops) != 1:
        raise ValueError('L’archive Kiara Linux doit contenir un seul dossier racine.')
    top = tops.pop()
    required = {f'{top}/{name}' for name in ('installer.py', 'start-tauri.sh', 'build-manifest.json', 'kiara')}
    missing = sorted(required - set(names))
    if missing:
        raise ValueError('Archive Kiara Linux incomplète : ' + ', '.join(missing))


def install_conf(version, revision, architecture, archive):
    values = {
        'KIARA_VERSION': version,
        'KIARA_DEBIAN_REVISION': revision,
        'KIARA_ARCH': architecture,
        'KIARA_ARCHIVE': archive.name,
        'KIARA_DIR_NAME': f'{version}-r{revision}',
    }
    for key, value in values.items():
        if not re.fullmatch(r'[A-Za-z0-9._-]+', value):
            raise ValueError(f'Valeur non portable pour {key} : {value!r}')
    return ''.join(f"{key}='{value}'\n" for key, value in values.items()).encode('ascii')


def control_text(version, revision, architecture, installed_size):
    description = (
        " Client Tauri de Kiara pour Ubuntu 24.04 et Debian 13.\n"
        " L'archive de publication signée est vérifiée au premier lancement,\n"
        " puis installée dans le dossier personnel de l'utilisateur.\n"
    )
    return (
        f'Package: {PACKAGE}\n'
        f'Version: {version}-{revision}\n'
        f'Architecture: {architecture}\n'
        f'Maintainer: {MAINTAINER}\n'
        'Section: office\n'
        'Priority: optional\n'
        f'Installed-Size: {installed_size}\n'
        f'Depends: {", ".join(DEPENDS)}\n'
        'Description: Kiara, client de bureau pour Linux\n'
        + description
    ).encode('utf-8')


def installed_size(root):
    total = sum(path.stat().st_size for path in root.rglob('*') if path.is_file())
    return max(1, math.ceil(total / 1024))


def build(archive, public_key, output, *, revision='3', icon=None, dpkg_deb='dpkg-deb'):
    archive = Path(archive).resolve(strict=True)
    public_key = Path(public_key).resolve(strict=True)
    revision = str(revision)
    if not re.fullmatch(r'[0-9]{1,4}', revision):
        raise ValueError('Révision Debian invalide.')
    architecture, version = release_identity(archive)
    if architecture not in ARCHITECTURES:
        raise ValueError('Architecture Linux non prise en charge : ' + architecture)
    for suffix in SIDECARS:
        if not archive.with_name(archive.name + suffix).is_file():
            raise ValueError('Fichier de publication manquant : ' + archive.name + suffix)

    # Refuse anything that the first start would reject, before staging the package.
    verify_release(archive, public_key, version, architecture)
    validate_release_archive(archive)

    icon = Path(icon).resolve(strict=True) if icon else ROOT / 'client-qwen/fred-icon.png'
    if icon.read_bytes()[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Icône PNG attendue pour le menu des applications.')

    executable = shutil.which(dpkg_deb)
    if not executable:
        raise ValueError('dpkg-deb est requis : construire le paquet sous Linux.')

    destination = Path(output).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    filename = f'{PACKAGE}_{version}-{revision}_{architecture}.deb'

    template_root = ROOT / 'client-linux/deb'
    # Stage under the system temporary directory: dpkg-deb needs a real Linux
    # filesystem for its permission checks. The .deb is then moved or copied.
    with tempfile.TemporaryDirectory(prefix='kiara-deb-') as temporary:
        root = Path(temporary) / 'root'
        for relative in ('DEBIAN', 'usr/bin', 'usr/lib/kiara-client', SHARE.lstrip('/'),
                         'usr/share/applications', 'usr/share/pixmaps'):
            (root / relative).mkdir(parents=True, exist_ok=True)

        write_file(root / 'usr/bin/kiara', linux_text(template_root / 'kiara'), 0o755)
        write_file(root / 'usr/lib/kiara-client/first-start', linux_text(template_root / 'first-start'), 0o755)
        write_file(root / 'usr/lib/kiara-client/refresh-shortcut',
                   linux_text(template_root / 'refresh-shortcut'), 0o755)
        write_file(root / 'usr/lib/kiara-client/update-helper',
                   linux_text(template_root / 'update-helper'), 0o755)
        write_file(root / 'usr/share/applications' / DESKTOP_NAME,
                   desktop_text(template_root / 'kiara.desktop', version))
        write_file(root / 'usr/share/pixmaps/kiara.png', icon.read_bytes())
        write_file(root / SHARE.lstrip('/') / 'install.conf',
                   install_conf(version, revision, architecture, archive))

        share = root / SHARE.lstrip('/')
        for source in (archive, *(archive.with_name(archive.name + suffix) for suffix in SIDECARS),
                       public_key, ROOT / 'maintenance/verify_linux_release.py'):
            write_file(share / source.name, source.read_bytes())

        write_file(root / 'DEBIAN/control', control_text(version, revision, architecture,
                                                         installed_size(root)))

        # dpkg rejects loose control-directory permissions; set them explicitly
        # because some host filesystems ignore the process umask.
        for directory in (root, *(path for path in root.rglob('*') if path.is_dir())):
            directory.chmod(0o755)

        pending = Path(temporary) / filename
        subprocess.run([executable, '--build', '--root-owner-group', str(root), str(pending)], check=True)
        target = destination / filename
        try:
            os.replace(pending, target)
        except OSError:
            # The delivery folder may be another filesystem (network or mount).
            staged = destination / f'.{filename}.tmp'
            try:
                shutil.copyfile(pending, staged)
                staged.chmod(0o644)
                os.replace(staged, target)
            finally:
                staged.unlink(missing_ok=True)
    deb = destination / filename
    print(deb)
    return deb


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True, help='archive signée Kiara-linux-…-tauri.tar.gz')
    parser.add_argument('--public-key', type=Path, required=True, help='clé de publication approuvée (PEM)')
    parser.add_argument('--output', type=Path, default=ROOT / 'client-linux/dist', help='dossier du .deb produit')
    parser.add_argument('--debian-revision', default='3', help='révision Debian (3 par défaut)')
    parser.add_argument('--icon', type=Path, help='icône PNG du menu (client-qwen/fred-icon.png par défaut)')
    parser.add_argument('--dpkg-deb', default='dpkg-deb', help='exécutable dpkg-deb')
    args = parser.parse_args(argv)
    try:
        build(args.archive, args.public_key, args.output, revision=args.debian_revision,
              icon=args.icon, dpkg_deb=args.dpkg_deb)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'Construction du paquet Kiara refusée. {error}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
