"""Rebase only path fields consumed by the launcher in its staged private data."""
import json
from pathlib import Path
import re


BACKUPS = Path('sauvegardes/catalogue.json')
RETENTION = Path('sauvegardes/retention-en-cours.json')


def relocate_catalog_file(name, path, relocate):
    client = (len(name.parts) == 3 and name.parts[0] == 'donnees-clients'
              and re.fullmatch('[0-9a-f]{16}', name.parts[1]) and name.name == 'dossier.json')
    if not client and name not in (BACKUPS, RETENTION):
        return False
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError(f'Format de catalogue inconnu ({name.name}).')
    changed = False

    def fields(container, *keys):
        nonlocal changed
        if not isinstance(container, dict):
            return
        for key in keys:
            value = container.get(key)
            if isinstance(value, str) and value:
                updated = relocate(value)
                if updated != value:
                    changed = True
                    container[key] = updated

    def record_paths(record):
        if not isinstance(record, dict):
            raise ValueError('Entrée de sauvegarde invalide.')
        fields(record, 'file')
        fields(record.get('agent'), 'file')
        fields(record.get('secondary'), 'file', 'destination')
        summary = record.get('summary')
        fields(summary, 'file')
        if isinstance(summary, dict):
            fields(summary.get('agent'), 'file')

    if client:
        if data.get('id') != name.parts[1]:
            raise ValueError('Le manifeste de stockage ne correspond pas au dossier client.')
        fields(data, 'transaction_database')
    elif name == BACKUPS:
        fields(data.get('config'), 'destination', 'secondary_destination')
        for record in data.get('catalog', []):
            record_paths(record)
    else:
        # Retention recovery compares the entire journal entry to the catalogue.
        record_paths(data['record'])
    if changed:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return changed
