"""Read and validate the daily XProji extract for an explicit list of affairs."""

import argparse
import csv
import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


FIELDS = {
    'Achats': ('Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande'),
    'Pointages': ('Nom collab', 'Lot', 'Date pointage', 'Durée pointage', 'Planifié / réel', 'Pointage validé'),
}


def daily_export(root: Path, folder: str, day: date | None) -> tuple[date, Path]:
    dated = {}
    prefix = f'{folder.upper()}_XPL_'
    for path in (root / folder).glob(f'{prefix}*.csv'):
        try:
            export_day = date.fromisoformat(path.stem.removeprefix(prefix).replace('_', '-'))
        except ValueError:
            continue
        dated[export_day] = path
    requested = day or max(dated, default=None)
    if requested not in dated:
        raise ValueError(f'Aucun export daté correspondant dans {folder}.')
    return requested, dated[requested]


def selected_rows(path: Path, fields: tuple[str, ...], codes: set[str]):
    before = path.stat()
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=';', strict=True)
        header = [column.strip().casefold() for column in next(reader, [])]
        required = ('Affaire', *fields)
        if any(header.count(column.casefold()) != 1 for column in required):
            raise ValueError(f'Colonnes requises absentes ou ambiguës dans {path.name}.')
        code_index, *indexes = [header.index(column.casefold()) for column in required]
        for row in reader:
            if not row:
                continue
            if len(row) <= code_index:
                raise ValueError(f'{path.name}, ligne {reader.line_num} : code affaire illisible.')
            code = row[code_index].strip().casefold()
            if code not in codes:
                continue
            if len(row) != len(header):
                raise ValueError(f'{path.name}, ligne {reader.line_num} : nombre de colonnes invalide.')
            yield code, [row[index].strip() for index in indexes]
    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise ValueError(f'Export modifié pendant la lecture : {path.name}.')


def probe(root: Path, affairs: list[str], day: date | None = None) -> dict:
    codes = {code.strip().casefold() for code in affairs if code.strip()}
    if not codes:
        raise ValueError('Indiquer au moins un code affaire sélectionné.')

    purchases_day, purchases = daily_export(root, 'Achats', day)
    time_day, time_entries = daily_export(root, 'Pointages', day)
    if purchases_day != time_day:
        raise ValueError('Les deux exports datés ne correspondent pas au même jour.')

    purchase_count = 0
    hours = Decimal(0)
    time_count = approved = planned = unapproved = 0
    found = set()
    for code, _ in selected_rows(purchases, FIELDS['Achats'], codes):
        found.add(code)
        purchase_count += 1
    matched_purchases = len(found)
    found.clear()
    for code, (_, _, _, raw_hours, kind, status) in selected_rows(time_entries, FIELDS['Pointages'], codes):
        found.add(code)
        time_count += 1
        try:
            duration = Decimal(raw_hours.replace(',', '.'))
        except InvalidOperation as error:
            raise ValueError('Durée de pointage invalide dans le périmètre sélectionné.') from error
        if not duration.is_finite() or duration < 0:
            raise ValueError('Durée de pointage invalide dans le périmètre sélectionné.')
        if kind.casefold() == 'planifiée':
            planned += 1
        elif kind.casefold() != 'réelle' or status.casefold() not in {'oui', 'non'}:
            raise ValueError('État du pointage inconnu dans le périmètre sélectionné.')
        elif status.casefold() == 'oui':
            approved += 1
            hours += duration
        else:
            unapproved += 1
    return {
        'export': purchases_day.isoformat(), 'affaires_selectionnees': len(codes),
        'achats': {'affaires_trouvees': matched_purchases, 'lignes': purchase_count},
        'pointages': {
            'affaires_trouvees': len(found), 'lignes': time_count, 'reels_valides': approved,
            'planifies': planned, 'reels_non_valides': unapproved, 'heures_reelles_validees': str(hours),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Dossier contenant Achats et Pointages')
    parser.add_argument('--affaire', action='append', required=True, help='Code validé, option répétable')
    parser.add_argument('--date', type=date.fromisoformat, help='Date du lot, AAAA-MM-JJ')
    args = parser.parse_args()
    try:
        result = probe(args.root, args.affaire, args.date)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
