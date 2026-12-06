"""Validation of the XProji export root: absolute server path with both folders.

The check is read-only: the root is inspected, never created or modified.
Callers treat ValueError (policy) and OSError (filesystem) as an unusable
configuration.
"""

import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import stat


FOLDERS = ('Achats', 'Pointages')
MAX_LENGTH = 2048
RESERVED_NAMES = frozenset({
    'CON', 'PRN', 'AUX', 'NUL', 'CLOCK$', 'CONIN$', 'CONOUT$',
    *(f'COM{index}' for index in range(10)),
    *(f'LPT{index}' for index in range(10)),
})


def _probe(value: str) -> PureWindowsPath | PurePosixPath:
    windows = PureWindowsPath(value)
    if windows.is_absolute():
        return windows
    posix = PurePosixPath(value)
    if posix.is_absolute():
        return posix
    raise ValueError('Chemin absolu du dossier d’export XProji requis.')


def _segments(path: PureWindowsPath | PurePosixPath) -> tuple[str, ...]:
    return path.parts[1:] if path.anchor else path.parts


def validate_export_root(value: str) -> Path:
    """Return the lexical Path of an existing export root holding Achats and Pointages."""
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_LENGTH:
        raise ValueError('Chemin du dossier d’export XProji requis.')
    if value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError('Le chemin d’export XProji contient des caractères de contrôle.')
    if value.replace('/', '\\').startswith(('\\\\?\\', '\\\\.\\')):
        raise ValueError('Chemin d’export XProji non pris en charge.')
    for segment in _segments(_probe(value)):
        if segment in {'.', '..'}:
            continue
        if (segment != segment.rstrip(' .') or ':' in segment
                or any(char in segment for char in '<>"|?*')
                or segment.split('.')[0].upper() in RESERVED_NAMES):
            raise ValueError('Composant de chemin d’export XProji invalide.')
    root = Path(os.path.normpath(value))
    if not root.is_absolute():
        raise ValueError('Chemin absolu du dossier d’export XProji requis.')
    if not stat.S_ISDIR(os.stat(root).st_mode):
        raise ValueError('Le dossier d’export XProji n’est pas un dossier.')
    if any(not (root / folder).is_dir() for folder in FOLDERS):
        raise ValueError('Le dossier d’export XProji doit contenir Achats et Pointages.')
    return root
