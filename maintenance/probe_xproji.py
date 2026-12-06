"""Read and validate the daily XProji extract for an explicit list of affairs."""

import argparse
import csv
import json
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agent'))
from backend.app.services.xproji_csv import select_exports, selected_rows


def probe(root: Path, affairs: list[str], day: date | None = None) -> dict:
    codes = {code.strip().casefold(): code.strip().casefold() for code in affairs if code.strip()}
    if not codes:
        raise ValueError('Indiquer au moins un code affaire sélectionné.')

    files, dates = select_exports(root, day)
    counts = {}
    for kind, path in files.items():
        if kind == 'pointages':
            continue
        found = set()
        count = 0
        for code, _ in selected_rows(path, kind, codes, include_fields=False):
            count += 1
            found.add(code)
        counts[kind] = {'affaires_trouvees': len(found), 'lignes': count}

    hours = Decimal(0)
    time_count = approved = planned = unapproved = 0
    found = set()
    for code, (_, _, _, raw_hours, kind, status) in selected_rows(files['pointages'], 'pointages', codes):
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
        'export': min(dates.values()), 'dates_exports': dates, 'affaires_selectionnees': len(codes),
        **counts,
        'pointages': {
            'affaires_trouvees': len(found), 'lignes': time_count, 'reels_valides': approved,
            'planifies': planned, 'reels_non_valides': unapproved, 'heures_reelles_validees': str(hours),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Racine des six dossiers d’export XProji')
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
