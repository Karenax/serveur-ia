"""Inventaire générique en lecture seule d'un dossier de projet.

Le module ne dépend ni de la base, ni d'un routeur, ni d'un nom d'affaire :
il classe chaque fichier par sa seule extension et rapporte les erreurs au
lieu de les masquer. Aucun lien, jonction ou point d'analyse n'est suivi.

Lorsqu'un dossier est une enveloppe de copie (un unique sous-dossier porte le
même nom que la racine, sans tenir compte de la casse), ce sous-dossier devient
le périmètre. Le reste de la racine est signalé ``outside`` sans être parcouru,
afin de ne pas ingérer les analyses voisines.

Les documents sont empreintés en flux. Seuls les binaires de documents sont
dédoublonnés : la première occurrence reste ``document``, les copies gardent
leur propre chemin et pointent vers elle par ``duplicate_of``.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path, PurePosixPath
import stat

__all__ = ["InventoryError", "inventory", "safe_file"]

_CHUNK_BYTES = 1024 * 1024

DOCUMENT_EXTENSIONS = frozenset({
    ".pdf",
    ".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm",
    ".gan",
    ".txt", ".csv", ".tsv", ".md", ".html", ".htm", ".eml", ".rtf", ".json",
    ".odt", ".ods",
    ".doc", ".xls", ".ppt",
})

# Les documents textuels restent empreintés mais ne sont jamais dédoublonnés.
_TEXT_DOCUMENT_EXTENSIONS = frozenset({
    ".txt", ".csv", ".tsv", ".md", ".html", ".htm", ".eml", ".rtf", ".json",
})

CAD_EXTENSIONS = frozenset({
    # CATIA 2D/3D
    ".catpart", ".catproduct", ".catdrawing", ".catshape", ".cgr",
    ".model", ".dlv", ".session", ".3dxml",
    # Échange et CAO mécanique
    ".dxf", ".dwg", ".dxb", ".dwf", ".dwfx", ".step", ".stp", ".iges", ".igs",
    ".sldprt", ".sldasm", ".slddrw", ".ipt", ".iam", ".idw",
    ".prt", ".asm", ".par", ".psm", ".dft",
    ".stl", ".obj", ".3mf", ".ply",
})

MEDIA_EXTENSIONS = frozenset({
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".heic", ".svg", ".ico",
    ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".wmv", ".webm", ".mpg", ".mpeg",
    ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma",
})

ARCHIVE_EXTENSIONS = frozenset({
    ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst",
    ".cab", ".iso",
})

_TEMPORARY_EXTENSIONS = frozenset({".tmp", ".temp", ".$$$"})
_TEMPORARY_PREFIXES = ("~$", "~wrl")


class InventoryError(ValueError):
    """Racine, chemin relatif ou entrée hors du périmètre autorisé."""


def _is_reparse(info) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _checked_root(root) -> Path:
    """Return an absolute, existing, non-redirected directory."""
    try:
        path = Path(root)
    except TypeError as exc:
        raise InventoryError("Racine d'inventaire invalide") from exc
    path = Path(os.path.normpath(os.path.abspath(path)))
    try:
        info = path.lstat()
    except OSError as exc:
        raise InventoryError(f"Racine d'inventaire inaccessible : {path}") from exc
    if _is_reparse(info) or not stat.S_ISDIR(info.st_mode):
        raise InventoryError(f"Racine d'inventaire non prise en charge : {path}")
    return path


def _children(directory: Path):
    """Sorted directory entries, or the OSError that prevented listing."""
    try:
        with os.scandir(directory) as scan:
            return sorted(scan, key=lambda item: (item.name.casefold(), item.name))
    except OSError as exc:
        return exc


def _relative(base: Path, path: Path) -> str:
    return path.relative_to(base).as_posix()


def _entry(relative, size, kind, *, sha256="", duplicate_of="", reason="", mtime_ns=0):
    return {
        "path": relative,
        "size": size,
        "kind": kind,
        "sha256": sha256,
        "duplicate_of": duplicate_of,
        "reason": reason,
        "mtime_ns": mtime_ns,
    }


def _classify(name: str) -> str:
    """Kind from the file name alone; never from its parent folders."""
    folded = name.casefold()
    suffix = PurePosixPath(folded).suffix
    if folded.startswith(_TEMPORARY_PREFIXES) or suffix in _TEMPORARY_EXTENSIONS:
        return "temporary"
    if suffix in DOCUMENT_EXTENSIONS:
        return "document"
    if suffix in CAD_EXTENSIONS:
        return "cad"
    if suffix in MEDIA_EXTENSIONS:
        return "media"
    if suffix in ARCHIVE_EXTENSIONS:
        return "archive"
    return "unsupported"


def _identity(info):
    """Device and inode pair, or ``None`` when the platform reports no identity.

    ``DirEntry.stat()`` renvoie ``st_ino`` et ``st_dev`` à zéro sur Windows
    pour certains systèmes de fichiers : ce n'est pas une identité et elle ne
    doit jamais être comparée à une identité réelle. ``Path.lstat()`` et
    ``os.fstat()`` fournissent, eux, les valeurs effectives.
    """
    try:
        inode = int(getattr(info, "st_ino", 0) or 0)
        device = int(getattr(info, "st_dev", 0) or 0)
    except (TypeError, ValueError):
        return None
    if inode == 0:
        return None
    return (device, inode)


def _matches_observed(observed, reference) -> bool:
    """True when ``observed`` still describes the file recorded in ``reference``.

    La taille et la date sont comparées quand elles sont disponibles des deux
    côtés ; les identités ne le sont que si le système en fournit de vraies.
    """
    if observed.st_size != reference.st_size:
        return False
    left_mtime = getattr(observed, "st_mtime_ns", None)
    right_mtime = getattr(reference, "st_mtime_ns", None)
    if left_mtime is not None and right_mtime is not None and left_mtime != right_mtime:
        return False
    left = _identity(observed)
    right = _identity(reference)
    if left is not None and right is not None and left != right:
        return False
    return True


def _open_readonly(path: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.open(path, flags)


def _sha256(path: Path, expected) -> str:
    """Stream the digest and refuse a file replaced since it was observed.

    L'état réel est relu par ``lstat()`` avant toute ouverture : la seule
    observation de ``DirEntry`` ne suffit pas sur Windows. Le descripteur est
    ensuite comparé à cette relecture, taille, date et identité comprises.
    """
    try:
        before = path.lstat()
    except OSError as exc:
        raise InventoryError("Fichier remplacé pendant l'inventaire") from exc
    if (
        _is_reparse(before)
        or not stat.S_ISREG(before.st_mode)
        or not _matches_observed(before, expected)
    ):
        raise InventoryError("Fichier remplacé pendant l'inventaire")
    digest = hashlib.sha256()
    descriptor = _open_readonly(path)
    try:
        current = os.fstat(descriptor)
        if (
            _is_reparse(current)
            or not stat.S_ISREG(current.st_mode)
            or not _matches_observed(current, before)
        ):
            raise InventoryError("Fichier remplacé pendant l'inventaire")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            while True:
                chunk = handle.read(_CHUNK_BYTES)
                if not chunk:
                    break
                digest.update(chunk)
    finally:
        os.close(descriptor)
    return digest.hexdigest()


def _file_entry(path: Path, relative: str, info, seen: dict):
    kind = _classify(path.name)
    if kind != "document":
        return _entry(relative, info.st_size, kind, mtime_ns=info.st_mtime_ns)
    try:
        sha256 = _sha256(path, info)
    except (OSError, InventoryError) as exc:
        return _entry(
            relative,
            info.st_size,
            "error",
            reason=f"Document illisible : {getattr(exc, 'strerror', None) or exc}",
            mtime_ns=info.st_mtime_ns,
        )
    duplicate_of = ""
    if path.suffix.casefold() not in _TEXT_DOCUMENT_EXTENSIONS:
        canonical = seen.get(sha256)
        if canonical is None:
            seen[sha256] = relative
        else:
            duplicate_of = canonical
    if duplicate_of:
        return _entry(
            relative,
            info.st_size,
            "duplicate",
            sha256=sha256,
            duplicate_of=duplicate_of,
            reason=f"{relative} : copie identique de {duplicate_of}",
            mtime_ns=info.st_mtime_ns,
        )
    return _entry(relative, info.st_size, "document", sha256=sha256, mtime_ns=info.st_mtime_ns)


def _unique_envelope(base: Path):
    """The only immediate sub-directory named like the root, if there is one."""
    items = _children(base)
    if isinstance(items, OSError):
        return None
    candidates = []
    for entry in items:
        if entry.name.casefold() != base.name.casefold():
            continue
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if _is_reparse(info) or not stat.S_ISDIR(info.st_mode):
            continue
        candidates.append(Path(entry.path))
    return candidates[0] if len(candidates) == 1 else None


def _walk(base: Path, start: Path, outside_names=frozenset(), seen=None):
    seen = {} if seen is None else seen
    items = _children(start)
    if isinstance(items, OSError):
        reason = f"Dossier illisible : {getattr(items, 'strerror', None) or items}"
        yield _entry(_relative(base, start), 0, "error", reason=reason)
        return
    stack = [(start, iter(items))]
    while stack:
        directory, iterator = stack[-1]
        try:
            entry = next(iterator)
        except StopIteration:
            stack.pop()
            continue
        path = Path(entry.path)
        relative = _relative(base, path)
        outside = directory == start and entry.name in outside_names
        try:
            info = entry.stat(follow_symlinks=False)
        except OSError as exc:
            if outside:
                yield _entry(relative, 0, "outside", reason="Hors du périmètre de l'enveloppe")
            else:
                reason = f"État indisponible : {getattr(exc, 'strerror', None) or exc}"
                yield _entry(relative, 0, "error", reason=reason)
            continue
        if outside:
            yield _entry(
                relative,
                0,
                "outside",
                reason="Hors du périmètre de l'enveloppe",
                mtime_ns=info.st_mtime_ns,
            )
            continue
        if _is_reparse(info):
            yield _entry(
                relative,
                0,
                "error",
                reason="Lien ou point d'analyse non suivi",
                mtime_ns=info.st_mtime_ns,
            )
            continue
        if stat.S_ISDIR(info.st_mode):
            children = _children(path)
            if isinstance(children, OSError):
                reason = f"Dossier illisible : {getattr(children, 'strerror', None) or children}"
                yield _entry(relative, 0, "error", reason=reason, mtime_ns=info.st_mtime_ns)
            else:
                stack.append((path, iter(children)))
            continue
        if not stat.S_ISREG(info.st_mode):
            yield _entry(
                relative,
                0,
                "error",
                reason="Type d'entrée non pris en charge",
                mtime_ns=info.st_mtime_ns,
            )
            continue
        yield _file_entry(path, relative, info, seen)


def inventory(root):
    """Yield one dict per file under ``root``, deterministically and read-only.

    Directory paths follow a sorted depth-first order. Directories themselves
    are not reported, except an ``outside`` boundary or an ``error`` entry.
    """
    base = _checked_root(root)
    envelope = _unique_envelope(base)
    if envelope is None:
        yield from _walk(base, base)
        return
    outside_items = _children(base)
    outside = frozenset(
        item.name
        for item in outside_items
        if item.name.casefold() != envelope.name.casefold()
    ) if not isinstance(outside_items, OSError) else frozenset()
    # The single walk reports the rest of the root as outside and descends the
    # envelope only, in the sorted order of the root listing.
    yield from _walk(base, base, outside)


def safe_file(root, relative) -> Path:
    """Revalidate a relative file path inside ``root`` before any read."""
    base = _checked_root(root)
    text = "" if relative is None else str(relative)
    if not text:
        raise InventoryError("Chemin relatif vide")
    candidate = PurePosixPath(text.replace("\\", "/"))
    if candidate.anchor or candidate.is_absolute():
        raise InventoryError(f"Chemin relatif attendu : {text}")
    if not candidate.parts:
        raise InventoryError(f"Chemin relatif vide : {text}")
    if any(part in ("", ".", "..") or ":" in part for part in candidate.parts):
        raise InventoryError(f"Chemin hors du périmètre : {text}")
    path = base
    for part in candidate.parts:
        path = path / part
        try:
            info = path.lstat()
        except OSError as exc:
            raise InventoryError(f"Chemin introuvable : {text}") from exc
        if _is_reparse(info):
            raise InventoryError(f"Chemin redirigé refusé : {text}")
    if not stat.S_ISREG(info.st_mode):
        raise InventoryError(f"Fichier attendu : {text}")
    resolved_base = os.path.normcase(os.path.realpath(base))
    resolved = os.path.normcase(os.path.realpath(path))
    try:
        common = os.path.commonpath((resolved_base, resolved))
    except ValueError as exc:
        raise InventoryError(f"Chemin hors du périmètre : {text}") from exc
    if common != resolved_base:
        raise InventoryError(f"Chemin hors du périmètre : {text}")
    return path
