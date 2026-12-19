"""Paths permitted for a local user's explicit document-opening action."""

import os
from pathlib import Path, PureWindowsPath
import stat


OPEN_EXTENSIONS = frozenset({
    '.pdf', '.docx', '.xlsx', '.csv', '.txt', '.md', '.png', '.jpg', '.jpeg',
    '.pptx', '.dwg', '.dxf', '.step', '.stp', '.iges', '.igs', '.sldprt',
})


def _absolute_path(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 2048
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError('Chemin de projet invalide.')
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Chemin de projet invalide.')
    if os.name == 'nt':
        windows = value.replace('/', '\\')
        if windows.startswith(('\\\\?\\', '\\\\.\\')):
            raise ValueError('Chemin de projet invalide.')
        for part in path.parts[1:]:
            reserved = os.path.isreserved(part) if hasattr(os.path, 'isreserved') else PureWindowsPath(part).is_reserved()
            if reserved or part != part.rstrip(' .') or any(char in part for char in ':<>"|?*'):
                raise ValueError('Chemin de projet invalide.')
    return path


def configured_open_path(value, roots):
    """Check the lexical root before touching the filesystem and reject redirected descendants."""
    requested = _absolute_path(value)
    matched = False
    for value in roots:
        try:
            root = _absolute_path(value)
        except ValueError:
            continue
        if not requested.is_relative_to(root):
            continue
        matched = True
        try:
            resolved_root = root.resolve(strict=True)
            if not resolved_root.is_dir():
                continue
            current = resolved_root
            for part in requested.relative_to(root).parts:
                current /= part
                metadata = current.lstat()
                reparse = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
                if (stat.S_ISLNK(metadata.st_mode) or
                        getattr(metadata, 'st_file_attributes', 0) & reparse):
                    raise PermissionError('Un chemin redirigé ne peut pas être ouvert par Kiara.')
            if current.resolve(strict=True) != current:
                raise PermissionError('Un chemin redirigé ne peut pas être ouvert par Kiara.')
            mode = current.stat().st_mode
            if stat.S_ISDIR(mode) or stat.S_ISREG(mode) and current.suffix.lower() in OPEN_EXTENSIONS:
                return current
            raise PermissionError('Ce type de fichier ne peut pas être ouvert par Kiara.')
        except FileNotFoundError:
            continue
    if matched:
        raise FileNotFoundError('Fichier ou dossier introuvable.')
    raise PermissionError('Ce chemin est en dehors des dossiers autorisés sur ce poste.')
