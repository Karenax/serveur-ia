"""Read the daily XProji extract with an explicit selection of affairs only."""

import csv
import hashlib
import io
from datetime import date
from pathlib import Path

from .work_hours import column_key, day_value, decimal_amount


FOLDERS = {
    'achats': 'Achats',
    'pointages': 'Pointages',
    'affaire': 'Affaire',
    'affaire_detail': 'Affaire',
    'affaire_a_terminaison': 'Affaire',
    'budget': 'Budget',
    'offre': 'Offre',
    'ventes': 'Ventes',
}
PREFIXES = {
    'achats': ('ACHATS',),
    'pointages': ('POINTAGES',),
    'affaire': ('AFFAIRE',),
    'affaire_detail': ('AFFAIRE(DETAIL)',),
    'affaire_a_terminaison': ('AFFAIRE_A_TERMINAISON',),
    'budget': ('BUDGET(DETAIL)', 'BUDGET'),
    'offre': ('OFFRE',),
    'ventes': ('VENTES',),
}
STREAMS = tuple(FOLDERS)
FIELDS = {
    'achats': ('Raison sociale', 'Désignation article', 'Statut ligne', 'Date commande'),
    'pointages': ('Nom collab', 'Lot', 'Date pointage', 'Durée pointage', 'Planifié / réel',
                  'Pointage validé'),
    'affaire': ('Intittulé affaire', 'Bilan affaire', 'Bilan affaire comptabilisé',
                'Ventes : total', 'Achats : total', 'Durée pointages', 'Trésorerie affaire'),
    'affaire_detail': ('Type de pièce', 'Numéro pièce', 'Statut', 'Quantité', 'Montant',
                       'Date pièce', 'Facture payée'),
    'affaire_a_terminaison': ('Statut affaire Xproji', 'Bilan affaire à terminaison',
                              'Durée pointages reste à faire', 'Valeur pointages reste à faire',
                              'Achats : montant reste à commander', 'Ventes : total',
                              'Achats : total'),
    'budget': ('Code lot', 'Désignation lot', 'Quantité', 'Montant revient', 'Montant vente',
               'Devise', 'Marge'),
    'offre': ('Numéro offre', 'Statut offre', 'Date offre', 'Ligne offre', 'Désignation article',
              'Montant ligne (devise société)', 'Devise'),
    'ventes': ('Numéro commande', 'Ligne commande', 'Statut ligne', 'Désignation article',
               'Date commande', 'Montant ligne commande (devise société)', 'Montant livré',
               'Montant facturé', 'Montant avoir', 'Devise commande'),
}
OPTIONAL_FIELDS = {
    'achats': (
        'Numéro commande', 'Ligne commande',
        'Date rec. contractuelle', 'Date rec. révisée', 'Date rec. prévue',
        'Quantité commandée', 'Quantité restant à rec.', 'Quantité réceptionnée',
        'Quantité facturée', 'Quantité avoir',
        'Montant réceptionné', 'Montant facturé', 'Montant avoir',
        'Montant ligne commande (devise société)',
    ),
    'pointages': ('Code lot', 'Valeur pointage'),
    'affaire': (
        'Affaire mère', 'Désignation affaire mère', 'Statut Xboard',
        'Ventes : montant livr. en attente fact.',
        'Achats : montant rec. en attente fact.',
    ),
    'affaire_detail': ('Tiers', 'Pièce origine', 'Date pièce origine',
                        'Référence client / fournisseur'),
    'affaire_a_terminaison': ('Statut Xboard', 'Montant commande Xboard',
                               'Valeur pointages', 'Frais de déplacement'),
    'budget': ('UOM', 'Prix revient', 'Prix vente'),
    'offre': ('Code client', 'Raison sociale', 'Quantité', 'Prix brut',
              'Référence offre', 'Date validité offre', 'Date réponse souhaitée'),
    'ventes': (
        'Raison sociale', 'référence client',
        'Quantité commandée', 'Quantité restant à liv.', 'Quantité livrée',
        'Quantité facturée', 'Quantité avoir',
        'Date liv. contractuelle', 'Date liv. revisée', 'Date liv. prévue',
        'Numéro offre',
    ),
}


def base_code(code: str) -> str:
    """Forme de rapprochement : code replié sans un unique suffixe terminal -A."""
    folded = (code or '').strip().casefold()
    return folded[:-2] if folded.endswith('-a') else folded


def export_day(kind: str, name: str) -> str | None:
    name = name.upper()
    if not name.endswith('.CSV'):
        return None
    for prefix in PREFIXES[kind]:
        marker = f'{prefix}_XPL_'
        if name.startswith(marker):
            return day_value(name[len(marker):-len('.CSV')].replace('_', '-'))
    return None


class ExportIssue(ValueError):
    def __init__(self, kind: str, reason: str, detail: str):
        super().__init__(detail)
        self.kind, self.reason = kind, reason


def _daily_export(root: Path, kind: str, day: date | None = None) -> tuple[date, Path]:
    folder = FOLDERS[kind]
    directory = root / folder
    dated = {}
    if not directory.is_dir():
        raise ExportIssue(kind, 'missing', f'Aucun export daté dans {folder}.')
    for path in directory.iterdir():
        if not path.is_file() or path.suffix.casefold() != '.csv':
            continue
        parsed = export_day(kind, path.name)
        if parsed is None:
            continue
        export_date = date.fromisoformat(parsed)
        if export_date in dated:
            raise ExportIssue(kind, 'ambiguous', f'Deux exports {folder} portent la même date.')
        dated[export_date] = path
    requested = day or max(dated, default=None)
    if requested not in dated:
        raise ExportIssue(kind, 'missing', f'Aucun export daté dans {folder}.')
    return requested, dated[requested]


class _DigestReader(io.RawIOBase):
    """Hash the exact bytes as the CSV reader consumes them, including the BOM."""
    def __init__(self, binary):
        self.binary = binary
        self.digest = hashlib.sha256()

    def readable(self):
        return True

    def readinto(self, buffer):
        count = self.binary.readinto(buffer)
        if count:
            self.digest.update(memoryview(buffer)[:count])
        return count


def _selected_records(path: Path, kind: str, codes: dict[str, str], *,
                      include_fields: bool = True, match_details=None, source_hashes=None):
    """Yield selected rows; per file and project, exact codes win over the -A alias."""
    before = path.stat()
    order = list(dict.fromkeys(codes.values()))
    exact = dict(codes)
    bases: dict[str, set[str]] = {}
    for code, project_id in codes.items():
        base = base_code(code)
        if base:
            bases.setdefault(base, set()).add(project_id)
    rows = {project_id: ([], []) for project_id in order}
    with path.open('rb', buffering=0) as binary, io.TextIOWrapper(
        io.BufferedReader(hashed := _DigestReader(binary)), encoding='utf-8-sig', newline=''
    ) as stream:
        reader = csv.reader(stream, delimiter=';', strict=True)
        header = [column.strip().casefold() for column in next(reader, [])]
        required = ('Affaire', *FIELDS[kind])
        if any(header.count(column.casefold()) != 1 for column in required):
            raise ValueError(f'Colonnes requises absentes ou ambiguës dans {path.name}.')
        code_index, *indexes = [header.index(column.casefold()) for column in required]
        optional_indexes = {}
        for column in OPTIONAL_FIELDS.get(kind, ()):
            matches = [index for index, value in enumerate(header)
                       if value == column.casefold()]
            if len(matches) == 1:
                optional_indexes[column] = matches[0]
        for row in reader:
            if not row:
                continue
            if len(row) <= code_index:
                raise ValueError(f'{path.name}, ligne {reader.line_num} : code affaire illisible.')
            code = row[code_index].strip().casefold()
            project_id, bucket = exact.get(code), 0
            if project_id is None:
                base = base_code(code)
                candidates = bases.get(base) if base else None
                if not candidates or len(candidates) != 1:
                    continue
                project_id, bucket = next(iter(candidates)), 1
            if len(row) != len(header):
                raise ValueError(f'{path.name}, ligne {reader.line_num} : nombre de colonnes invalide.')
            values = [row[index].strip() for index in indexes] if include_fields else []
            extras = ({column: row[index].strip() for column, index in optional_indexes.items()}
                      if include_fields else {})
            rows[project_id][bucket].append((values, extras, code))
    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
        raise ValueError(f'Export modifié pendant la lecture : {path.name}.')
    if source_hashes is not None:
        source_hashes[kind] = hashed.digest.hexdigest()
    for project_id in order:
        chosen, alias = rows[project_id]
        selected = chosen or alias
        if match_details is not None and selected:
            match_details[project_id] = {'affair_code': selected[0][2], 'match': 'exact' if chosen else 'alias',
                                         'seen_rows': len(selected)}
        for values, extras, _ in selected:
            yield project_id, values, extras


def selected_rows(path: Path, kind: str, codes: dict[str, str], *, include_fields: bool = True):
    for project_id, values, _ in _selected_records(path, kind, codes,
                                                   include_fields=include_fields):
        yield project_id, values


def _purchase(values: list[str], extras: dict[str, str]) -> dict:
    supplier, label, status, day = values
    normalized = day_value(day) if day else ''
    if normalized is None:
        raise ValueError('Date de commande invalide dans le périmètre sélectionné.')
    record = {'supplier': supplier, 'label': label, 'status': status, 'date': normalized}
    if extras:
        record['payload'] = extras
    return record


def _amount(raw: str) -> float | None:
    if not raw:
        return None
    amount = decimal_amount(raw, money=True)
    if amount is None:
        raise ValueError('Valeur de pointage invalide dans le périmètre sélectionné.')
    return float(amount)


def _time_entry(values: list[str], extras: dict[str, str], *, not_after: str | None = None) -> dict | None:
    person, label, day, raw_hours, kind, status = values
    kind = column_key(kind)
    if kind in {'planifie', 'planifiee'}:
        return None
    if kind not in {'reel', 'reelle'}:
        raise ValueError('État du pointage inconnu dans le périmètre sélectionné.')
    status = column_key(status)
    if status not in ('oui', 'non'):
        raise ValueError('État du pointage inconnu dans le périmètre sélectionné.')
    normalized = day_value(day)
    if normalized is None or (not_after and normalized > not_after):
        raise ValueError('Date de pointage réel invalide dans le périmètre sélectionné.')
    hours = decimal_amount(raw_hours)
    if hours is None or hours < 0:
        raise ValueError('Durée de pointage invalide dans le périmètre sélectionné.')
    record = {'person': person, 'date': normalized, 'label': label, 'hours': float(hours)}
    if status == 'non':
        record['validated'] = False
    if 'Code lot' in extras:
        record['lot_code'] = extras['Code lot']
    if 'Valeur pointage' in extras:
        record['value'] = _amount(extras['Valeur pointage'])
    return record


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


def select_exports(root: Path, day: date | None = None) -> tuple[dict[str, Path], dict[str, str]]:
    root = Path(root)
    dated = {kind: _daily_export(root, kind, day) for kind in STREAMS}
    source_dates = {kind: day.isoformat() for kind, (day, _) in dated.items()}
    return {kind: path for kind, (_, path) in dated.items()}, source_dates


def read_snapshot(root: Path, selections: dict[str, str], *,
                  matched: set[str] | None = None,
                  source_dates: dict[str, str] | None = None,
                  workshop_matches: set[str] | None = None,
                  stream_matches: dict | None = None, source_hashes: dict | None = None,
                  not_after: str | None = None) -> tuple[str, dict[str, dict[str, list[dict]]]]:
    if not selections:
        raise ValueError('Aucune affaire sélectionnée.')
    codes = _codes(selections)
    files, dates = select_exports(root)
    for kind, day in dates.items():
        if not_after and day > not_after:
            raise ExportIssue(kind, 'invalid', 'Un export XProji porte une date dans le futur.')

    snapshot = {project_id: {kind: [] for kind in STREAMS} for project_id in selections}
    seen = set()
    workshop_seen = set()
    matches, hashes = {}, {}
    for kind in STREAMS:
        details = matches[kind] = {}
        columns = FIELDS[kind]
        try:
            for project_id, values, extras in _selected_records(
                files[kind], kind, codes, match_details=details,
                source_hashes=hashes if source_hashes is not None else None
            ):
                seen.add(project_id)
                if kind == 'achats':
                    workshop_seen.add(project_id)
                    record = _purchase(values, extras)
                elif kind == 'pointages':
                    workshop_seen.add(project_id)
                    record = _time_entry(values, extras, not_after=not_after)
                    if record is None:
                        continue
                else:
                    record = dict(zip(columns, values))
                    record.update(extras)
                snapshot[project_id][kind].append(record)
        except (OSError, ValueError, csv.Error) as error:
            raise ExportIssue(kind, 'invalid', str(error)) from error

    if stream_matches is not None:
        stream_matches.update(matches)
    if source_hashes is not None:
        source_hashes.update(hashes)
    if matched is not None:
        matched.update(seen)
    if source_dates is not None:
        source_dates.update(dates)
    if workshop_matches is not None:
        workshop_matches.update(workshop_seen)
    return min(dates.values()), snapshot


def find_matching_projects(root: Path, selections: dict[str, str], *,
                           source_dates: dict[str, str] | None = None) -> tuple[str, set[str]]:
    codes = _codes(selections)
    files, dates = select_exports(root)
    matched = set()
    for kind in STREAMS:
        matched.update(key for key, _ in
                       selected_rows(files[kind], kind, codes, include_fields=False))
    if source_dates is not None:
        source_dates.update(dates)
    return min(dates.values()), matched
