"""Focal tests for the XProji export root validation (no real drive or UNC access)."""

import os
from pathlib import Path

import pytest

from backend.app.services.xproji_folder import FOLDERS, validate_export_root


@pytest.fixture
def root(tmp_path):
    for folder in ('Achats', 'Affaire', 'Budget', 'Offre', 'Pointages', 'Ventes'):
        (tmp_path / folder).mkdir()
    return tmp_path


def test_accepts_root_with_all_folders(root):
    before = sorted(path.name for path in root.iterdir())

    result = validate_export_root(str(root))

    assert isinstance(result, Path) and result.is_absolute()
    assert result == Path(os.path.normpath(str(root)))
    assert before == sorted(path.name for path in root.iterdir())


def test_trailing_separator_and_dot_segments_are_normalized(root):
    value = str(root) + os.sep + '.' + os.sep + 'Achats' + os.sep + '..'

    assert validate_export_root(value) == Path(os.path.normpath(value))
    assert validate_export_root(str(root) + os.sep) == Path(os.path.normpath(str(root)))


@pytest.mark.parametrize('value', ['', '   ', 'Achats', '.', 'Achats/Pointages', 'C:temp'])
def test_relative_or_empty_paths_are_refused(value):
    with pytest.raises(ValueError):
        validate_export_root(value)


def test_rooted_path_without_drive_is_refused():
    with pytest.raises(ValueError):
        validate_export_root('\\export')


@pytest.mark.parametrize('value', [None, 42, Path('/tmp')])
def test_non_string_is_refused(value):
    with pytest.raises(ValueError):
        validate_export_root(value)


@pytest.mark.parametrize('missing', FOLDERS)
def test_every_export_folder_is_required(tmp_path, missing):
    for folder in set(FOLDERS) - {missing}:
        (tmp_path / folder).mkdir()

    with pytest.raises(ValueError, match=missing):
        validate_export_root(str(tmp_path))


def test_file_in_place_of_folder_is_refused(tmp_path):
    (tmp_path / 'Achats').mkdir()
    (tmp_path / 'Pointages').write_text('x', encoding='utf-8')

    with pytest.raises(ValueError):
        validate_export_root(str(tmp_path))


def test_non_directory_root_is_refused(tmp_path):
    path = tmp_path / 'export.txt'
    path.write_text('x', encoding='utf-8')

    with pytest.raises(ValueError):
        validate_export_root(str(path))


@pytest.mark.parametrize('char', ['\x00', '\n', '\x1f', '\x7f'])
def test_control_characters_are_refused(root, char):
    with pytest.raises(ValueError):
        validate_export_root(str(root) + char)


@pytest.mark.parametrize('value', [
    'C:\\export\\CON', 'C:\\export\\nul', 'C:\\export\\Aux.txt',
    'C:\\export\\COM1', 'C:\\export\\lpt9\\Achats', '\\\\serveur\\partage\\PRN',
])
def test_windows_device_names_are_refused(value):
    with pytest.raises(ValueError):
        validate_export_root(value)


@pytest.mark.parametrize('value', [
    'C:\\export\\a|b', 'C:\\export.\\Achats', 'C:\\export \\Achats',
    '\\\\?\\C:\\export', '\\\\.\\C:\\export',
])
def test_invalid_windows_components_are_refused(value):
    with pytest.raises(ValueError):
        validate_export_root(value)
