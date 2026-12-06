"""Selective XProji snapshot: projection, filtering and refusal cases."""

from types import SimpleNamespace
from pathlib import Path

import pytest

from backend.app.services import xproji_csv


PURCHASE_HEADER = ('Affaire', 'Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande')
TIME_HEADER = ('Affaire', 'Nom collab', 'Lot', 'Date pointage', 'Durée pointage',
               'Planifié / réel', 'Pointage validé')


def export(root: Path, folder: str, day: str, header, rows) -> Path:
    directory = root / folder
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{folder.upper()}_XPL_{day}.csv'
    lines = [';'.join(header), *(';'.join(row) for row in rows)]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


@pytest.fixture
def root(tmp_path):
    export(tmp_path, 'Achats', '2026-12-05', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
        ('A-100', 'Fournisseur B', 'Écrous', 'En cours', '2026-12-02'),
        ('B-200', 'Fournisseur C', 'Tôle', 'Confirmée', '2026-12-03'),
        ('Z-999', 'Fournisseur X', 'Secret', 'Confirmée', '2026-12-04'),
    ])
    export(tmp_path, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3,5', 'Réelle', 'Oui'),
        ('A-100', 'Alice', 'Montage', '2026-12-05', '8', 'Planifiée', 'Oui'),
        ('A-100', 'Bob', 'Montage', '2026-12-04', '2', 'Réelle', 'Non'),
        ('B-200', 'Chloé', 'Usinage', '2026-12-04', '1', 'Réelle', 'Oui'),
        ('Z-999', 'Émile', 'Autre', '2026-12-04', '7', 'Réelle', 'Oui'),
    ])
    return tmp_path


def test_projects_are_indexed_and_filtered_before_projection(root):
    day, snapshot = xproji_csv.read_snapshot(root, {'p1': 'a-100', 'p2': 'B-200', 'p3': 'C-300'})

    assert day == '2026-12-05'
    assert list(snapshot) == ['p1', 'p2', 'p3']
    assert snapshot['p1']['achats'] == [
        {'supplier': 'Fournisseur A', 'label': 'Vis M8', 'status': 'Confirmée', 'date': '2026-12-01'},
        {'supplier': 'Fournisseur B', 'label': 'Écrous', 'status': 'En cours', 'date': '2026-12-02'},
    ]
    assert snapshot['p2']['achats'] == [
        {'supplier': 'Fournisseur C', 'label': 'Tôle', 'status': 'Confirmée', 'date': '2026-12-03'},
    ]
    assert snapshot['p3'] == {'achats': [], 'pointages': []}


def test_time_entries_keep_only_approved_real_hours(root):
    _, snapshot = xproji_csv.read_snapshot(root, {'p1': 'A-100', 'p2': 'B-200'})

    assert snapshot['p1']['pointages'] == [
        {'person': 'Alice', 'date': '2026-12-04', 'label': 'Montage', 'hours': 3.5},
    ]
    assert snapshot['p2']['pointages'] == [
        {'person': 'Chloé', 'date': '2026-12-04', 'label': 'Usinage', 'hours': 1.0},
    ]


def test_duplicate_codes_are_rejected(root):
    with pytest.raises(ValueError, match='double'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100', 'p2': 'a-100 '})


def test_empty_selection_is_rejected_without_opening(tmp_path):
    missing = tmp_path / 'absent'
    with pytest.raises(ValueError, match='Aucune affaire'):
        xproji_csv.read_snapshot(missing, {})
    assert not missing.exists()


def test_different_export_days_are_rejected(root):
    export(root, 'Pointages', '2026-12-06', TIME_HEADER, [])
    with pytest.raises(ValueError, match='même lot'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})


def test_optional_purchase_text_is_preserved_and_unknown_time_state_is_rejected(root):
    export(root, 'Achats', '2026-12-05', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', '', 'Confirmée', '2026-12-01'),
    ])
    _, result = xproji_csv.read_snapshot(root, {'p1': 'A-100'})
    assert result['p1']['achats'][0]['label'] == ''
    export(root, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3', 'Estimée', 'Oui'),
    ])
    with pytest.raises(ValueError, match='État du pointage'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})


def test_missing_column_is_rejected(root):
    path = root / 'Achats' / 'ACHATS_XPL_2026-12-05.csv'
    path.write_text('Affaire;Raison sociale;Statut ligne;Date commande\n'
                    'A-100;Fournisseur A;Confirmée;2026-12-01\n', encoding='utf-8')
    with pytest.raises(ValueError, match='Colonnes requises'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})


def test_matched_reports_projects_present_in_either_stream(root):
    export(root, 'Achats', '2026-12-05', PURCHASE_HEADER, [
        ('A-100', 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
        ('B-200', 'Fournisseur C', 'Tôle', 'Confirmée', '2026-12-03'),
        ('D-400', 'Fournisseur D', 'Acier', 'Confirmée', '2026-12-03'),
    ])
    matched = {'keep'}
    _, snapshot = xproji_csv.read_snapshot(
        root, {'p1': 'A-100', 'p2': 'B-200', 'p3': 'C-300', 'p4': 'D-400'}, matched=matched)

    assert matched == {'keep', 'p1', 'p2', 'p4'}
    assert snapshot['p3'] == {'achats': [], 'pointages': []}
    assert snapshot['p4']['pointages'] == []


def test_unapproved_time_entry_still_counts_as_match(root):
    export(root, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('C-300', 'Chloé', 'Usinage', '2026-12-04', '2', 'Réelle', 'Non'),
        ('C-300', 'Chloé', 'Usinage', '2026-12-05', '8', 'Planifiée', 'Oui'),
    ])
    matched = set()
    _, snapshot = xproji_csv.read_snapshot(root, {'p3': 'C-300'}, matched=matched)

    assert matched == {'p3'}
    assert snapshot['p3']['pointages'] == []


def test_matched_is_left_untouched_when_validation_fails(root):
    export(root, 'Pointages', '2026-12-05', TIME_HEADER, [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3', 'Estimée', 'Oui'),
    ])
    matched = {'keep'}
    with pytest.raises(ValueError, match='État du pointage'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'}, matched=matched)
    assert matched == {'keep'}


def test_find_matching_projects_returns_day_and_project_ids(root):
    day, matched = xproji_csv.find_matching_projects(
        root, {'p1': 'A-100', 'p2': 'B-200', 'p3': 'C-300'})

    assert day == '2026-12-05'
    assert matched == {'p1', 'p2'}


def test_find_matching_projects_reuses_csv_checks(tmp_path):
    with pytest.raises(ValueError, match='Aucun export'):
        xproji_csv.find_matching_projects(tmp_path, {'p1': 'A-100'})


def test_export_changed_during_read_is_rejected(root, monkeypatch):
    real_stat = Path.stat
    calls = {'count': 0}

    def unstable(self, *args, **kwargs):
        result = real_stat(self, *args, **kwargs)
        if self.suffix == '.csv':
            calls['count'] += 1
            size = result.st_size + (1 if calls['count'] == 2 else 0)
            return SimpleNamespace(st_mtime_ns=result.st_mtime_ns, st_size=size)
        return result

    monkeypatch.setattr(Path, 'stat', unstable)
    with pytest.raises(ValueError, match='modifié pendant la lecture'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})
