"""Installation à la demande du navigateur intégré pour l'installeur léger.

L'installeur Windows peut être livré sans dossier ``browser``. Le paquet du
navigateur est alors téléchargé une seule fois par utilisateur, vérifié
strictement (taille et SHA256 épinglés) puis extrait dans un cache persistant.
Aucun repli n'existe : un paquet absent, incomplet ou différent est refusé.
"""
import hashlib
import lzma
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
from file_lock import locked

# Remplis par la commande de publication : taille exacte et empreinte du paquet.
BROWSER_BYTES = 145499460
BROWSER_SHA256 = "583bc9e5b1fdde8de17ec0d43f0c55c65faca646e3b8b278bc8670538c5af1c0"
BROWSER_ROUTE = "/v1/client/browser/1260/download"
# Le paquet n'a pas de répertoire parent : ces fichiers sont à sa racine.
COMPONENTS = ("node/node.exe", "node_modules/playwright-core/package.json",
              "kiara_browser.cjs", "chromium/chrome-headless-shell.exe")
CHUNK = 1024 * 1024
DRIVE = re.compile(r"^[A-Za-z]:")


class BrowserRuntimeError(ValueError):
    """Échec du navigateur intégré, toujours signalé en français."""


def cache_directory(digest=None, local_app_data=None):
    """Dossier du cache commun à l'utilisateur Windows, indexé par empreinte."""
    digest = BROWSER_SHA256 if digest is None else digest
    base = local_app_data or os.environ.get("LOCALAPPDATA")
    if not base:
        raise BrowserRuntimeError("Le dossier local de Windows est introuvable.")
    return Path(base) / "Kiara" / "Navigateur" / digest / "browser"


def complete(directory):
    """Un cache n'est utilisable que s'il contient tous les composants attendus."""
    directory = Path(directory)
    return all(directory.joinpath(*item.split("/")).is_file()
               for item in COMPONENTS)


def ensure(remote, *, digest=None, size=None, local_app_data=None):
    """Renvoie le cache installé, en le téléchargeant à la première ouverture."""
    digest = BROWSER_SHA256 if digest is None else digest
    size = BROWSER_BYTES if size is None else size
    if not digest or not size:
        raise BrowserRuntimeError("Le navigateur intégré n’est pas configuré pour cette "
                                  "version de Kiara.")
    root = cache_directory(digest, local_app_data)
    if complete(root):
        return root
    root.parent.mkdir(parents=True, exist_ok=True)
    with locked(root.parent / "installation"):
        if complete(root):
            return root
        # Un dossier incomplet n'est jamais réutilisé : il est remplacé.
        _discard(root)
        _install(remote, root, digest, size)
    return root


def _install(remote, root, digest, size):
    opener = getattr(remote, "open", None)
    if not callable(opener):
        raise BrowserRuntimeError("Le navigateur intégré n’est pas disponible sur ce poste.")
    temporary = Path(tempfile.mkdtemp(prefix="browser-", dir=root.parent))
    try:
        archive = temporary / "browser.tar.xz"
        _download(opener, archive, digest, size)
        payload = temporary / "payload"
        payload.mkdir()
        _extract(archive, payload)
        if not complete(payload):
            raise BrowserRuntimeError("Le paquet du navigateur est incomplet.")
        os.replace(payload, root)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def _download(opener, target, digest, size):
    hasher = hashlib.sha256()
    total = 0
    try:
        with opener(BROWSER_ROUTE) as response, target.open("wb") as stream:
            while True:
                block = response.read(CHUNK)
                if not block:
                    break
                total += len(block)
                if total > size:
                    raise BrowserRuntimeError("Le paquet du navigateur ne correspond pas "
                                              "au paquet attendu.")
                hasher.update(block)
                stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
    except BrowserRuntimeError:
        raise
    except (OSError, ValueError):
        raise BrowserRuntimeError("Le navigateur intégré n’a pas pu être téléchargé. "
                                  "Vérifiez la connexion à Kiara.") from None
    if total != size:
        raise BrowserRuntimeError("Le paquet du navigateur ne correspond pas au paquet "
                                  "attendu.")
    if hasher.hexdigest() != digest:
        raise BrowserRuntimeError("Le paquet du navigateur ne correspond pas au paquet "
                                  "attendu.")


def _parts(name):
    """Découpe un nom d'archive en refusant tout chemin absolu ou remontant."""
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise BrowserRuntimeError("Le paquet du navigateur contient un chemin interdit.")
    text = name.rstrip("/")
    parts = text.split("/")
    if (text.startswith("/") or any(part in ("", ".", "..") for part in parts)
            or DRIVE.match(parts[0])):
        raise BrowserRuntimeError("Le paquet du navigateur contient un chemin interdit.")
    return parts


def _validate(members):
    if not members:
        raise BrowserRuntimeError("Le paquet du navigateur est vide.")
    for member in members:
        _parts(member.name)
        if member.issym() or member.islnk():
            raise BrowserRuntimeError("Le paquet du navigateur contient un lien interdit.")
        if not (member.isfile() or member.isdir()):
            raise BrowserRuntimeError("Le paquet du navigateur contient une entrée non "
                                      "prise en charge.")
    files = {member.name.rstrip("/") for member in members if member.isfile()}
    for item in COMPONENTS:
        if item not in files:
            raise BrowserRuntimeError("Le paquet du navigateur est incomplet.")


def _target(destination, parts):
    target = destination.joinpath(*parts)
    try:
        target.resolve().relative_to(destination.resolve())
    except ValueError:
        raise BrowserRuntimeError("Le paquet du navigateur contient un chemin interdit.") \
            from None
    return target


def _extract(archive, destination):
    """Valide tout l'archive, puis n'écrit que des fichiers réguliers."""
    try:
        with tarfile.open(archive, "r:xz") as source:
            members = source.getmembers()
            _validate(members)
            for member in members:
                parts = _parts(member.name)
                target = _target(destination, parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                stream = source.extractfile(member)
                if stream is None:
                    raise BrowserRuntimeError("Le paquet du navigateur est incomplet.")
                with stream, target.open("xb") as output:
                    shutil.copyfileobj(stream, output, CHUNK)
    except BrowserRuntimeError:
        raise
    except (OSError, tarfile.TarError, EOFError, ValueError, lzma.LZMAError):
        raise BrowserRuntimeError("Le paquet du navigateur ne peut pas être installé.") \
            from None


def _discard(path):
    """Retire un vestige incomplet sans jamais le présenter comme utilisable."""
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()
    except OSError:
        raise BrowserRuntimeError("Le cache du navigateur ne peut pas être préparé.") \
            from None
