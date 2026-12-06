"""Read the daily XProji extract with an explicit selection of affairs only."""

import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path


FIELDS = {
    'achats': ('Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande'),
    'pointages': ('Nom collab', 'Lot', 'Date pointage', 'Durée pointage', 'Planifié / réel',
                  'Pointage validé'),
}
FOLDERS = {'achats': 'Achats', 'pointages': 'Pointages'}


def _daily_export(root: Path, kind: str) -> tuple[date, Path]:
    folder = FOLDERS[kind]
    prefix = f'{folder.upper()}_XPL_'
    dated = {}
    for path in (root / folder).glob(f'{prefix}*.csv'):
        try:
            day = date.fromisoformat(path.stem.removeprefix(prefix).replace('_', '-'))
        except ValueError:
            continue
        if day in dated:
            raise ValueError(f'Deux exports {folder} portent la même date.')
        dated[day] = path
    if not dated:
        raise ValueError(f'Aucun export daté dans {folder}.')
    latest = max(dated)
    return latest, dated[latest]


def _selected_rows(path: Path, kind: str, codes: dict[str, str], *, include_fields: bool = True):
    before = path.stat()
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, delimiter=';', strict=True)
        header = [column.strip().casefold() for column in next(reader, [])]
        required = ('Affaire', *FIELDS[kind])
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
            yield codes[code], [row[index].strip() for index in indexes] if include_fields else []
    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise ValueError(f'Export modifié pendant la lecture : {path.name}.')


def _purchase(values: list[str]) -> dict:
    supplier, label, status, day = values
    if day:
        date.fromisoformat(day)
    return {'supplier': supplier, 'label': label, 'status': status, 'date': day}


def _time_entry(values: list[str]) -> dict | None:
    person, label, day, raw_hours, kind, status = values
    kind = kind.casefold()
    if kind == 'planifiée':
        return None
    if kind != 'réelle':
        raise ValueError('État du pointage inconnu dans le périmètre sélectionné.')
    status = status.casefold()
    if status == 'non':
        return None
    if status != 'oui':
        raise ValueError('État du pointage inconnu dans le périmètre sélectionné.')
    date.fromisoformat(day)
    try:
        hours = Decimal(raw_hours.replace(',', '.'))
    except InvalidOperation as error:
        raise ValueError('Durée de pointage invalide dans le périmètre sélectionné.') from error
    if not hours.is_finite() or hours < 0 or not isfinite(float(hours)):
        raise ValueError('Durée de pointage invalide dans le périmètre sélectionné.')
    return {'person': person, 'date': day, 'label': label, 'hours': float(hours)}


def _codes(selections: dict[str, str]) -> dict[str, str]:
    codes = {}
    for project_id, raw_code in selections.items():
        code = (raw_code or '').strip().casefold()
        if not code:
            raise ValueError('Code affaire sélectionné vide.')
        if code in codes:
            raise ValueError('Codes affaire sélectionnés en double.')
        codes[code] = project_id
    return codes


def _lot(root: Path) -> tuple[date, Path, Path]:
    root = Path(root)
    purchases_day, purchases = _daily_export(root, 'achats')
    time_day, time_entries = _daily_export(root, 'pointages')
    if purchases_day != time_day:
        raise ValueError('Les exports Achats et Pointages ne correspondent pas au même lot.')

    return purchases_day, purchases, time_entries


def read_snapshot(root: Path, selections: dict[str, str], *,
                  matched: set[str] | None = None) -> tuple[str, dict[str, dict[str, list[dict]]]]:
    if not selections:
        raise ValueError('Aucune affaire sélectionnée.')
    codes = _codes(selections)
    day, purchases, time_entries = _lot(root)

    snapshot = {project_id: {'achats': [], 'pointages': []} for project_id in selections}
    seen = set()
    for project_id, values in _selected_rows(purchases, 'achats', codes):
        seen.add(project_id)
        snapshot[project_id]['achats'].append(_purchase(values))
    for project_id, values in _selected_rows(time_entries, 'pointages', codes):
        seen.add(project_id)
        entry = _time_entry(values)
        if entry is not None:
            snapshot[project_id]['pointages'].append(entry)

    if matched is not None:
        matched.update(seen)
    return day.isoformat(), snapshot


def find_matching_projects(root: Path, selections: dict[str, str]) -> tuple[str, set[str]]:
    codes = _codes(selections)
    day, purchases, time_entries = _lot(root)
    matched = {key for key, _ in _selected_rows(purchases, 'achats', codes, include_fields=False)}
    matched.update(key for key, _ in _selected_rows(time_entries, 'pointages', codes, include_fields=False))
    return day.isoformat(), matched
