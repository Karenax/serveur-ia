"""Selective XProji snapshot: eight dated streams, filtering and refusal cases."""

from types import SimpleNamespace
from collections import defaultdict
from pathlib import Path

import pytest

from backend.app.services import xproji_csv


HEADERS = {kind: ('Affaire', *xproji_csv.FIELDS[kind]) for kind in xproji_csv.STREAMS}


def sample(kind: str, code: str = 'A-100') -> tuple[str, ...]:
    return {
        'achats': (code, 'Fournisseur A', 'Vis M8', 'Confirmée', '2026-12-01'),
        'pointages': (code, 'Alice', 'Montage', '2026-12-04', '3,5', 'Réelle', 'Oui'),
        'affaire': (code, 'Affaire Alpha', '1000', '900', '5000', '3000', '12,5', '4200'),
        'affaire_detail': (code, 'Facture', 'F-1', 'Validée', '2', '120,50', '2026-12-01', 'Oui'),
        'affaire_a_terminaison': (code, 'En cours', '850', '4', '200', '120', '5000', '3000'),
        'budget': (code, 'L1', 'Montage', '10', '1200', '1800', 'EUR', '600'),
        'offre': (code, 'O-1', 'Envoyée', '2026-12-02', '1', 'Vis M8', '250', 'EUR'),
        'ventes': (code, 'C-1', '1', 'Livrée', 'Vis M8', '2026-12-03', '1500', '1500', '0', '0',
                   'EUR'),
    }[kind]


def export(root: Path, kind: str, day: str, rows=None, *, prefix: str | None = None,
           name: str | None = None, header=None) -> Path:
    directory = root / xproji_csv.FOLDERS[kind]
    directory.mkdir(parents=True, exist_ok=True)
    prefix = prefix or xproji_csv.PREFIXES[kind][0]
    path = directory / (name or f'{prefix}_XPL_{day}.csv')
    header = HEADERS[kind] if header is None else header
    rows = [sample(kind)] if rows is None else rows
    lines = [';'.join(header), *(';'.join(row) for row in rows)]
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def complete(root: Path, *, days: dict[str, str] | None = None,
             rows: dict[str, list[tuple[str, ...]]] | None = None,
             skip: tuple[str, ...] = ()) -> None:
    for kind in xproji_csv.STREAMS:
        if kind not in skip:
            export(root, kind, (days or {}).get(kind, '2026-12-05'), (rows or {}).get(kind))


@pytest.fixture
def root(tmp_path):
    complete(tmp_path)
    return tmp_path


def test_snapshot_exposes_all_eight_streams_and_filters_projects(tmp_path):
    rows = {kind: [sample(kind, 'A-100'), sample(kind, 'B-200'), sample(kind, 'Z-999')]
            for kind in xproji_csv.STREAMS}
    complete(tmp_path, rows=rows)

    day, snapshot = xproji_csv.read_snapshot(
        tmp_path, {'p1': 'a-100', 'p2': 'B-200', 'p3': 'C-300'})

    assert day == '2026-12-05'
    assert list(snapshot) == ['p1', 'p2', 'p3']
    assert tuple(snapshot['p1']) == xproji_csv.STREAMS
    assert snapshot['p1']['achats'] == [
        {'supplier': 'Fournisseur A', 'label': 'Vis M8', 'status': 'Confirmée',
         'date': '2026-12-01'},
    ]
    assert snapshot['p1']['affaire'] == [
        {'Intittulé affaire': 'Affaire Alpha', 'Bilan affaire': '1000',
         'Bilan affaire comptabilisé': '900', 'Ventes : total': '5000',
         'Achats : total': '3000', 'Durée pointages': '12,5',
         'Trésorerie affaire': '4200'},
    ]
    assert snapshot['p1']['ventes'] == [
        {'Numéro commande': 'C-1', 'Ligne commande': '1', 'Statut ligne': 'Livrée',
         'Désignation article': 'Vis M8', 'Date commande': '2026-12-03',
         'Montant ligne commande (devise société)': '1500', 'Montant livré': '1500',
         'Montant facturé': '0', 'Montant avoir': '0', 'Devise commande': 'EUR'},
    ]
    assert snapshot['p3'] == {kind: [] for kind in xproji_csv.STREAMS}


def test_time_entries_keep_real_hours_and_mark_pending_validation(tmp_path):
    complete(tmp_path, rows={'pointages': [
        sample('pointages', 'A-100'),
        ('A-100', 'Alice', 'Montage', '2026-12-05', '8', 'Planifiée', 'Oui'),
        ('A-100', 'Bob', 'Montage', '2026-12-04', '2', 'Réelle', 'Non'),
        sample('pointages', 'B-200'),
    ]})

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100', 'p2': 'B-200'})

    assert snapshot['p1']['pointages'] == [
        {'person': 'Alice', 'date': '2026-12-04', 'label': 'Montage', 'hours': 3.5},
        {'person': 'Bob', 'date': '2026-12-04', 'label': 'Montage', 'hours': 2.0, 'validated': False},
    ]
    assert snapshot['p2']['pointages'][0]['person'] == 'Alice'


def enriched_export(root: Path, kind: str, optional: tuple[str, ...],
                    values: dict[str, str], *, code: str = 'A-100',
                    name: str | None = None) -> Path:
    header = ('Affaire', *xproji_csv.FIELDS[kind], *optional)
    row = (code, *sample(kind)[1:], *(values.get(column, '') for column in optional))
    return export(root, kind, '2026-12-05', [row], header=header, name=name)


def test_purchase_optional_business_columns_keep_only_the_selected_affair(tmp_path):
    complete(tmp_path)
    optional = (
        'Numéro commande', 'Ligne commande', 'Date rec. prévue',
        'Quantité commandée', 'Quantité réceptionnée', 'Quantité facturée',
        'Quantité avoir', 'Montant réceptionné', 'Montant facturé', 'Montant avoir',
        'Montant ligne commande (devise société)',
    )
    selected = {column: f'A-{index}' for index, column in enumerate(optional)}
    other = {column: f'B-{index}' for index, column in enumerate(optional)}
    header = ('Affaire', *xproji_csv.FIELDS['achats'], *optional)
    export(tmp_path, 'achats', '2026-12-05', [
        ('A-100', *sample('achats')[1:], *(selected[column] for column in optional)),
        ('B-200', *sample('achats', 'B-200')[1:], *(other[column] for column in optional)),
    ], header=header)

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})

    assert len(snapshot['p1']['achats']) == 1
    record = snapshot['p1']['achats'][0]
    assert record['supplier'] == 'Fournisseur A'
    assert record['label'] == 'Vis M8'
    assert record['payload'] == selected


def test_time_entries_add_lot_code_and_amount_without_extra_personal_data(tmp_path):
    complete(tmp_path)
    optional = ('Code lot', 'Valeur pointage', 'Collaborateur',
                'Région / CE collab', 'Activité collab')
    header = ('Affaire', *xproji_csv.FIELDS['pointages'], *optional)
    export(tmp_path, 'pointages', '2026-12-05', [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3,5', 'Réelle', 'Oui',
         'L1', '448,248', 'TRIG-SECRET', 'REGION-SECRET', 'BU-SECRET'),
    ], header=header)

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})

    assert snapshot['p1']['pointages'] == [{
        'person': 'Alice', 'date': '2026-12-04', 'label': 'Montage', 'hours': 3.5,
        'lot_code': 'L1', 'value': 448.248,
    }]


def test_sales_optional_business_columns_do_not_copy_the_whole_csv(tmp_path):
    complete(tmp_path)
    optional = ('Raison sociale', 'référence client', 'Quantité commandée',
                'Quantité livrée', 'Date liv. prévue', 'Numéro offre')
    header = ('Affaire', *xproji_csv.FIELDS['ventes'], *optional, 'Adresse livraison')
    export(tmp_path, 'ventes', '2026-12-05', [
        ('A-100', *sample('ventes')[1:], 'Client Alpha', 'REF-42', '10', '8',
         '2026-12-20', 'OFF-7', 'ADRESSE-SECRETE'),
    ], header=header)

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})

    record = snapshot['p1']['ventes'][0]
    assert record['Numéro commande'] == 'C-1'
    assert record['Raison sociale'] == 'Client Alpha'
    assert record['référence client'] == 'REF-42'
    assert record['Quantité livrée'] == '8'
    assert record['Date liv. prévue'] == '2026-12-20'
    assert record['Numéro offre'] == 'OFF-7'
    assert 'Adresse livraison' not in record


def test_affair_budget_and_offer_optional_columns_are_explicit(tmp_path):
    complete(tmp_path)
    enriched_export(tmp_path, 'affaire',
                    ('Affaire mère', 'Statut Xboard', 'Ventes : montant livr. en attente fact.'),
                    {'Affaire mère': 'M-1', 'Statut Xboard': 'En cours',
                     'Ventes : montant livr. en attente fact.': '250'})
    enriched_export(tmp_path, 'budget', ('UOM', 'Prix revient', 'Prix vente'),
                    {'UOM': 'U', 'Prix revient': '12', 'Prix vente': '18'})
    enriched_export(tmp_path, 'offre',
                    ('Code client', 'Raison sociale', 'Quantité', 'Prix brut',
                     'Référence offre'),
                    {'Code client': 'CLI-1', 'Raison sociale': 'Client Alpha',
                     'Quantité': '4', 'Prix brut': '20', 'Référence offre': 'REF-OFFRE'})

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})

    assert snapshot['p1']['affaire'][0]['Statut Xboard'] == 'En cours'
    assert snapshot['p1']['budget'][0]['Prix vente'] == '18'
    assert snapshot['p1']['offre'][0]['Référence offre'] == 'REF-OFFRE'
    assert 'Adresse livraison' not in snapshot['p1']['offre'][0]


def test_duplicate_codes_are_rejected(root):
    with pytest.raises(ValueError, match='double'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100', 'p2': 'a-100 '})


def test_empty_selection_is_rejected_without_opening(tmp_path):
    missing = tmp_path / 'absent'
    with pytest.raises(ValueError, match='Aucune affaire'):
        xproji_csv.read_snapshot(missing, {})
    assert not missing.exists()


def test_missing_stream_is_rejected(tmp_path):
    complete(tmp_path, skip=('ventes',))
    with pytest.raises(ValueError, match='Aucun export daté dans Ventes'):
        xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})


def test_each_stream_keeps_its_latest_date_and_root_uses_the_oldest(tmp_path):
    days = {'achats': '2026-12-08', 'pointages': '2026-12-06', 'affaire': '2026-12-07',
            'affaire_detail': '2026-12-05', 'affaire_a_terminaison': '2026-12-09',
            'budget': '2026-12-04', 'offre': '2026-12-04', 'ventes': '2026-12-10'}
    complete(tmp_path, days=days)

    dates = {}
    day, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'}, source_dates=dates)

    assert day == '2026-12-04'
    assert dates == days
    assert snapshot['p1']['ventes'][0]['Numéro commande'] == 'C-1'


def test_latest_dated_export_wins_over_older_files(tmp_path):
    complete(tmp_path)
    export(tmp_path, 'achats', '2026-12-06', [sample('achats', 'B-200')])

    dates = {}
    _, snapshot = xproji_csv.read_snapshot(
        tmp_path, {'p1': 'A-100', 'p2': 'B-200'}, source_dates=dates)

    assert dates['achats'] == '2026-12-06'
    assert snapshot['p1']['achats'] == []
    assert snapshot['p2']['achats'][0]['supplier'] == 'Fournisseur A'


def test_historique_files_are_ignored(root):
    export(root, 'achats', '2026-12-05', [('B-200', 'Secret', 'X', 'Confirmée', '2026-12-01')],
           name='ACHATS_XPL_HISTORIQUE.csv', header=('Affaire', 'Raison sociale'))

    matched = set()
    _, snapshot = xproji_csv.read_snapshot(
        root, {'p1': 'A-100', 'p2': 'B-200'}, matched=matched)

    assert matched == {'p1'}
    assert snapshot['p2']['achats'] == []


def test_projects_present_only_in_new_streams_are_kept(tmp_path):
    rows = {kind: [sample(kind)] for kind in xproji_csv.STREAMS}
    rows['budget'] = [sample('budget'), sample('budget', 'D-400')]
    complete(tmp_path, rows=rows)

    matched = set()
    _, snapshot = xproji_csv.read_snapshot(
        tmp_path, {'p1': 'A-100', 'p4': 'D-400'}, matched=matched)

    assert matched == {'p1', 'p4'}
    assert snapshot['p4']['budget'] == [
        {'Code lot': 'L1', 'Désignation lot': 'Montage', 'Quantité': '10',
         'Montant revient': '1200', 'Montant vente': '1800', 'Devise': 'EUR', 'Marge': '600'},
    ]
    assert [record for kind in xproji_csv.STREAMS if kind != 'budget'
            for record in snapshot['p4'][kind]] == []


def test_budget_accepts_both_prefixes_and_rejects_same_day_duplicates(tmp_path):
    complete(tmp_path, skip=('budget',))
    export(tmp_path, 'budget', '2026-12-05', prefix='BUDGET')

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})
    assert snapshot['p1']['budget'][0]['Code lot'] == 'L1'

    export(tmp_path, 'budget', '2026-12-05', prefix='BUDGET(DETAIL)')
    with pytest.raises(ValueError, match='même date'):
        xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})


def test_missing_column_is_rejected(root):
    export(root, 'achats', '2026-12-05', [('A-100', 'Fournisseur A', 'Confirmée')],
           header=('Affaire', 'Raison sociale', 'Statut ligne'))
    with pytest.raises(ValueError, match='Colonnes requises'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})


def test_matched_reports_projects_present_in_any_stream(root):
    export(root, 'ventes', '2026-12-05', [sample('ventes', 'D-400')])
    matched = {'keep'}
    _, snapshot = xproji_csv.read_snapshot(
        root, {'p1': 'A-100', 'p3': 'C-300', 'p4': 'D-400'}, matched=matched)

    assert matched == {'keep', 'p1', 'p4'}
    assert snapshot['p3'] == {kind: [] for kind in xproji_csv.STREAMS}


def test_unapproved_time_entry_still_counts_as_match(tmp_path):
    complete(tmp_path, rows={'pointages': [
        ('C-300', 'Chloé', 'Usinage', '2026-12-04', '2', 'Réelle', 'Non'),
        ('C-300', 'Chloé', 'Usinage', '2026-12-05', '8', 'Planifiée', 'Oui'),
    ]})
    matched = set()
    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p3': 'C-300'}, matched=matched)

    assert matched == {'p3'}
    assert snapshot['p3']['pointages'] == [
        {'person': 'Chloé', 'date': '2026-12-04', 'label': 'Usinage', 'hours': 2.0, 'validated': False},
    ]


def test_matched_and_source_dates_are_untouched_when_validation_fails(root):
    export(root, 'pointages', '2026-12-05', [
        ('A-100', 'Alice', 'Montage', '2026-12-04', '3', 'Estimée', 'Oui')])
    matched = {'keep'}
    dates = {'achats': '2026-12-01'}
    with pytest.raises(ValueError, match='État du pointage'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'}, matched=matched, source_dates=dates)
    assert matched == {'keep'}
    assert dates == {'achats': '2026-12-01'}


def test_find_matching_projects_returns_date_and_project_ids(tmp_path):
    rows = {kind: [sample(kind)] for kind in xproji_csv.STREAMS}
    rows['offre'] = [sample('offre'), sample('offre', 'B-200')]
    complete(tmp_path, rows=rows)

    dates = {}
    day, matched = xproji_csv.find_matching_projects(
        tmp_path, {'p1': 'A-100', 'p2': 'B-200', 'p3': 'C-300'}, source_dates=dates)

    assert day == '2026-12-05'
    assert matched == {'p1', 'p2'}
    assert dates['offre'] == '2026-12-05'


def test_find_matching_projects_reuses_csv_checks(tmp_path):
    with pytest.raises(ValueError, match='Aucun export'):
        xproji_csv.find_matching_projects(tmp_path, {'p1': 'A-100'})


def test_terminal_a_is_an_alias_in_both_directions_and_any_case(tmp_path):
    rows = {
        'achats': [('A-100-A', 'Fournisseur Alias', 'Vis M8', 'Confirmée', '2026-12-01'),
                   ('b-200', 'Fournisseur Exact', 'Vis M8', 'Confirmée', '2026-12-02')],
        'pointages': [('a-100-a', 'Alice', 'Montage', '2026-12-04', '3,5', 'Réelle', 'Oui'),
                      ('B-200', 'Bob', 'Montage', '2026-12-04', '2', 'Réelle', 'Oui')],
    }
    complete(tmp_path, rows=rows)

    matched = set()
    _, snapshot = xproji_csv.read_snapshot(
        tmp_path, {'p1': 'A-100', 'p2': 'B-200-A'}, matched=matched)

    assert matched == {'p1', 'p2'}
    assert snapshot['p1']['achats'] == [
        {'supplier': 'Fournisseur Alias', 'label': 'Vis M8', 'status': 'Confirmée',
         'date': '2026-12-01'},
    ]
    assert snapshot['p1']['pointages'][0]['hours'] == 3.5
    assert snapshot['p2']['achats'][0]['supplier'] == 'Fournisseur Exact'
    assert snapshot['p2']['achats'][0]['date'] == '2026-12-02'
    assert snapshot['p2']['pointages'][0]['person'] == 'Bob'


def test_alias_applies_to_more_than_two_streams(tmp_path):
    rows = {kind: [sample(kind, 'C-300-A')] for kind in xproji_csv.STREAMS}
    complete(tmp_path, rows=rows)

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p3': 'C-300'})

    assert all(snapshot['p3'][kind] for kind in xproji_csv.STREAMS)
    assert snapshot['p3']['ventes'][0]['Numéro commande'] == 'C-1'
    assert snapshot['p3']['budget'][0]['Montant vente'] == '1800'


def test_exact_rows_win_over_the_alias_per_file_and_project(tmp_path):
    rows = {'achats': [('A-100', 'Exact', 'Vis M8', 'Confirmée', '2026-12-01'),
                       ('A-100-A', 'Alias', 'Vis M8', 'Confirmée', '2026-12-02')],
            'ventes': [('A-100-A', 'C-1', '1', 'Livrée', 'Vis M8', '2026-12-03',
                        '1500', '1500', '0', '0', 'EUR')]}
    complete(tmp_path, rows=rows)

    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p1': 'A-100'})

    assert [record['supplier'] for record in snapshot['p1']['achats']] == ['Exact']
    assert snapshot['p1']['ventes'][0]['Numéro commande'] == 'C-1'


def test_other_suffixes_are_not_treated_as_the_terminal_a_alias(tmp_path):
    rows = {'achats': [('C-300-B', 'Suffixe B', 'X', 'Confirmée', '2026-12-01'),
                       ('C-300-A-B', 'Suffixe AB', 'X', 'Confirmée', '2026-12-01'),
                       ('C-300-A-A', 'Deux A', 'X', 'Confirmée', '2026-12-01')]}
    complete(tmp_path, rows=rows)

    matched = set()
    _, snapshot = xproji_csv.read_snapshot(tmp_path, {'p3': 'C-300'}, matched=matched)

    assert matched == set()
    assert snapshot['p3'] == {kind: [] for kind in xproji_csv.STREAMS}

    _, doubled = xproji_csv.read_snapshot(tmp_path, {'p3': 'C-300-A'})
    assert doubled['p3']['achats'] == []


def test_manual_variant_assignments_each_keep_their_exact_rows(tmp_path):
    rows = {kind: [sample(kind, 'A-100'), sample(kind, 'A-100-A')]
            for kind in xproji_csv.STREAMS}
    complete(tmp_path, rows=rows)

    _, snapshot = xproji_csv.read_snapshot(
        tmp_path, {'p1': 'A-100', 'p2': 'A-100-A'})

    assert len(snapshot['p1']['achats']) == 1
    assert len(snapshot['p2']['achats']) == 1
    assert snapshot['p1']['pointages'][0]['person'] == snapshot['p2']['pointages'][0]['person']


def test_export_changed_during_read_is_rejected(root, monkeypatch):
    real_stat = Path.stat
    calls = defaultdict(int)

    def unstable(self, *args, **kwargs):
        result = real_stat(self, *args, **kwargs)
        if self.name == 'ACHATS_XPL_2026-12-05.csv':
            calls[self.name] += 1
            if calls[self.name] % 2 == 0:
                return SimpleNamespace(st_mtime_ns=result.st_mtime_ns,
                                       st_size=result.st_size + 1)
        return result

    monkeypatch.setattr(Path, 'stat', unstable)
    with pytest.raises(ValueError, match='modifié pendant la lecture'):
        xproji_csv.read_snapshot(root, {'p1': 'A-100'})
