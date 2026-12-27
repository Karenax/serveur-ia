"""Authenticated Linux Debian update, installed only through the system helper."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from kiara_shared import linux_releases
from kiara_shared.releases import version

CONF = Path('/usr/share/kiara-client/install.conf')
HELPER = '/usr/lib/kiara-client/update-helper'
RUNTIME_ROOT = Path(__file__).resolve().parent.parent


def installed(current):
    try:
        text = CONF.read_text(encoding='ascii')
        values = dict(re.findall(r"^(KIARA_VERSION|KIARA_DEBIAN_REVISION|KIARA_ARCH)='([^']+)'$", text, re.M))
        if values['KIARA_VERSION'] != current or values['KIARA_ARCH'] != 'amd64':
            raise ValueError()
        revision = values['KIARA_DEBIAN_REVISION']
        if not re.fullmatch(r'[1-9][0-9]{0,3}', revision):
            raise ValueError()
        if RUNTIME_ROOT.name != f'{current}-r{revision}':
            raise ValueError()
        return version(current), int(revision)
    except (OSError, KeyError, ValueError, UnicodeError):
        raise ValueError('Ouvrez la version Debian installée de Kiara avant de rechercher une mise à jour.') from None


def check(remote):
    current = installed(remote.version)
    with remote.open(linux_releases.RELEASE) as response:
        raw = response.read(16385)
    if len(raw) > 16384:
        raise ValueError('Manifeste de mise à jour trop volumineux.')
    release = linux_releases.verify(json.loads(raw), remote.profile['update_public_key'])
    newer = (version(release['version']), release['revision']) > current
    return {**release, 'available': newer, 'current': f'{remote.version}-{current[1]}',
            'display_version': f"{release['version']}-{release['revision']}"}


def install(remote):
    release = check(remote)
    if not release['available']:
        raise ValueError('Kiara est déjà à jour.')
    manifest = {k: release[k] for k in (*linux_releases.FIELDS, 'signature')}
    with tempfile.TemporaryDirectory(prefix='kiara-update-') as folder:
        path = Path(folder)
        if shutil.disk_usage(path).free < manifest['bytes'] * 2:
            raise ValueError('Espace temporaire insuffisant pour préparer la mise à jour.')
        package = path/linux_releases.filename(manifest)
        digest = hashlib.sha256()
        total = 0
        with remote.open(linux_releases.DOWNLOAD) as response, package.open('xb') as output:
            while block := response.read(1024 * 1024):
                total += len(block)
                if total > manifest['bytes']:
                    raise ValueError('Téléchargement trop volumineux.')
                output.write(block)
                digest.update(block)
        if total != manifest['bytes'] or digest.hexdigest() != manifest['sha256']:
            raise ValueError('Le paquet reçu est incomplet ou modifié.')
        manifest_path = path/'release.json'
        manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
        try:
            result = subprocess.run(['pkexec', HELPER, str(package), str(manifest_path)], capture_output=True, timeout=1800)
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError('Impossible de lancer le gestionnaire de paquets. Réessayez.') from None
        if result.returncode:
            raise ValueError('Installation interrompue ou refusée. Vos données restent disponibles ; réessayez.')
    return release


class DesktopRestart:
    """Ask the desktop to save and restart after the system confirms installation."""

    def __init__(self, commands, events):
        self.commands, self.events = commands, events

    def stage(self, remote):
        remote.update_state={'busy':True,'available':False,
                             'message':'Installation confirmée. Enregistrement avant redémarrage…'}
        try:
            self.events.write(b'KIARA_RELAY_LINUX_UPDATED\n')
            self.events.flush()
        except (OSError, ValueError):
            raise ValueError('Installation confirmée. Fermez Kiara puis relancez-le depuis le menu.') from None

    def wait(self, remote):
        while command := self.commands.read(1):
            if command == b'u':
                break
            if command == b'c':
                with remote.activity_lock:
                    remote.applying_update=False
                    remote.update_state={'busy':False,'available':False,'error':True,
                        'message':'Installation confirmée, mais le redémarrage est interrompu. Enregistrez votre travail, puis fermez et relancez Kiara depuis le menu.'}
            elif command != b'u':
                break
