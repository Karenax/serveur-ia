import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from maintenance.production import prepare_launcher_data as migration
from maintenance.production.launcher_catalog_paths import BACKUPS, RETENTION, relocate_catalog_file


class CatalogMigrationTests(unittest.TestCase):
    def test_normal_preparation_keeps_retention_pair_and_nas_references(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            source, destination = root / 'source', root / 'destination'
            db_name = Path('espaces-prives/espaces.sqlite3')
            (source / db_name.parent).mkdir(parents=True)
            db = sqlite3.connect(source / db_name)
            db.execute('create table document (id integer primary key)')
            db.commit()
            db.close()
            local = str(source / 'sauvegardes' / 'copie.qwenbackup')
            companion = str(source / 'sauvegardes' / 'copie.kiara-agent')
            external = r'\\serveur-fictif\archives'
            record = {'file': local, 'summary': {'file': local, 'agent': {'file': companion},
                      'commentaire': local}, 'agent': {'file': companion}, 'sha256': 'x',
                      'secondary': {'file': external + r'\copie.qwenbackup', 'destination': external}}
            config = {'destination': str(source / 'sauvegardes'), 'secondary_destination': external}
            identity = '0123456789abcdef'
            client = Path('donnees-clients') / identity / 'dossier.json'
            history = client.parent / 'conversations' / 'exemple.json'
            structures = {BACKUPS: {'version': 1, 'config': config, 'catalog': [record], 'last_error': local},
                          RETENTION: {'version': 1, 'token': 'a' * 32, 'record': record},
                          client: {'version': 1, 'id': identity, 'transaction_database': str(source / db_name)},
                          history: {'texte': local}}
            for name, value in structures.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(value), encoding='utf-8')
            with patch.object(migration, 'copy_permissions', return_value={}), patch.object(
                    migration, 'private_directory', side_effect=lambda path, **kwargs: path.mkdir(exist_ok=True)):
                receipt = migration.prepare(source, destination)
            read = lambda name: json.loads((destination / name).read_text(encoding='utf-8'))
            new = read(BACKUPS)
            saved = new['catalog'][0]
            self.assertEqual(saved, read(RETENTION)['record'])
            self.assertEqual(saved['file'], str(destination / 'sauvegardes' / 'copie.qwenbackup'))
            self.assertEqual(saved['summary']['file'], saved['file'])
            self.assertEqual(saved['agent']['file'], str(destination / 'sauvegardes' / 'copie.kiara-agent'))
            self.assertEqual(saved['summary']['agent'], saved['agent'])
            self.assertEqual(saved['secondary'], record['secondary'])
            self.assertEqual(new['config'], {**config, 'destination': str(destination / 'sauvegardes')})
            self.assertEqual(new['last_error'], local)
            self.assertEqual(saved['summary']['commentaire'], local)
            self.assertEqual(read(client)['transaction_database'], str(destination / db_name))
            self.assertEqual(read(history), structures[history])
            self.assertEqual(set(receipt['configurations_relocalisees']), set(map(str, (BACKUPS, RETENTION, client))))
            self.assertEqual(json.loads((source / BACKUPS).read_text()), structures[BACKUPS])
            self.assertFalse(relocate_catalog_file(BACKUPS, destination / BACKUPS,
                lambda v: migration.rebase(v, source, destination, set())))

    def test_preparation_cli_loads_adjacent_helper_in_isolated_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([sys.executable, '-I', '-B', migration.__file__, '--help'],
                                    cwd=directory, capture_output=True, check=True)
            self.assertIn(b'--depuis-amorcage', result.stdout)

    def test_primary_on_nas_and_secondary_under_the_relocated_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, destination = root / 'source', root / 'destination'
            external = r'\\serveur-fictif\archives'
            local = str(source / 'copies' / 'copie.qwenbackup')
            primary = external + r'\copie.qwenbackup'
            file = root / 'catalogue.json'
            file.write_text(json.dumps({'version': 1, 'config': {
                'destination': external, 'secondary_destination': str(source / 'copies')},
                'catalog': [{'file': primary, 'secondary': {'file': local, 'destination': str(source / 'copies')}}]}),
                encoding='utf-8')
            self.assertTrue(relocate_catalog_file(BACKUPS, file,
                lambda value: migration.rebase(value, source, destination, set())))
            updated = json.loads(file.read_text(encoding='utf-8'))
            self.assertEqual(updated['config'], {'destination': external, 'secondary_destination': str(destination / 'copies')})
            self.assertEqual(updated['catalog'], [{'file': primary, 'secondary': {
                'file': str(destination / 'copies' / 'copie.qwenbackup'), 'destination': str(destination / 'copies')}}])
