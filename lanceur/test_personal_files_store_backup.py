"""Synthetic evidence for the personal-files store backup lot.

Every fixture lives under D:\\temp. No real account, no production data and no
secret is read: the service is a real ``PersonalFiles`` instance on a disposable
directory, seeded through its public API, with a clean fake scanner and no ACL
command. Links are only attempted through the same junction probe as the lot 1
tests and skipped when the host refuses them.
"""
import base64
import copy
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import personal_files_store_backup
from personal_files import Denied, PersonalFiles, ScanBlocked
from personal_files_store_backup import StoreBackup
from personal_files_backup import validate_snapshot

ROOT = Path(os.environ.get('KIARA_PERSONAL_TEST_TMP', r'D:\temp'))
OWNER_A = 'a1' * 8
OWNER_B = 'b2' * 8
OWNER_C = 'c3' * 8


class Scanner:
    def __init__(self):
        self.verdict = 'clean'

    def scan(self, path):
        return self.verdict


def no_acl(path):
    return None


def body(value):
    return io.BytesIO(value)


class StoreBackupTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.temp = Path(tempfile.mkdtemp(prefix='kiara-store-backup-', dir=str(ROOT)))
        self.addCleanup(shutil.rmtree, self.temp, True)
        self.home = self.temp
        self.scanner = Scanner()
        self.active = {OWNER_A, OWNER_B}
        self.files = PersonalFiles(self.home, self.owner, scanner=self.scanner,
                                   acl=no_acl, max_versions=5)
        self.store = StoreBackup(self.files)

    def owner(self, identity):
        return identity in self.active

    # ------------------------------------------------------------------ helpers
    def upload(self, owner, name, data, *, replace=None):
        return self.files.upload(owner, None, name, body(data), len(data),
                                 replace=replace is not None,
                                 expected=replace)

    def seed(self, owner=OWNER_A):
        first = self.upload(owner, 'contrat.txt', b'version un')
        second = self.upload(owner, 'contrat.txt', b'version deux', replace=first['version'])
        current = self.upload(owner, 'actif.txt', b'contenu actif')
        self.files.trash(owner, first['id'])
        return {'trashed': first, 'current': second, 'active': current}

    def state(self, owner):
        personal = self.home / 'donnees-clients' / owner / 'fichiers-personnels'
        with closing(sqlite3.connect(str(personal / 'index.sqlite3'), timeout=15)) as db:
            db.row_factory = sqlite3.Row
            files = [dict(row) for row in db.execute('SELECT * FROM files ORDER BY id')]
            versions = []
            for row in db.execute('SELECT * FROM versions ORDER BY id'):
                item = dict(row)
                item['data'] = (personal / 'blobs' / item['file_id'] / item['blob']).read_bytes()
                versions.append(item)
            rejections = db.execute('SELECT COUNT(*) FROM rejections').fetchone()[0]
        return files, versions, rejections

    def staging(self):
        return self.home / 'securite' / 'fichiers-personnels-restauration'

    def test_snapshot_counts_versions_trash_and_excluded_areas(self):
        seeded = self.seed()
        personal = self.home / 'donnees-clients' / OWNER_A / 'fichiers-personnels'
        (personal / 'temp' / 'orphelin.part').write_bytes(b'brouillon')
        self.scanner.verdict = 'infected'
        with self.assertRaises(ScanBlocked):
            self.upload(OWNER_A, 'virus.txt', b'faux test inoffensif')
        self.scanner.verdict = 'clean'

        envelope = self.store.backup_snapshot([OWNER_A, OWNER_B])
        self.assertEqual(set(envelope['owners']), {OWNER_A, OWNER_B})
        validate_snapshot(envelope, {OWNER_A, OWNER_B})
        table = envelope['owners'][OWNER_A]
        self.assertEqual(table['identity'], OWNER_A)
        self.assertEqual(table['counts'], {'active': 1, 'versions': 3, 'trash': 1})
        self.assertEqual(table['bytes'], sum(
            len(raw) for raw in (b'version un', b'version deux', b'contenu actif')))
        self.assertEqual(len(table['fingerprint']), 64)
        self.assertEqual(envelope['owners'][OWNER_B]['counts'],
                         {'active': 0, 'versions': 0, 'trash': 0})
        self.assertEqual(envelope['excluded'], {'temporary': 1, 'blocked': 1, 'links': 0})

        bundle = envelope['bundle']['owners'][OWNER_A]
        self.assertEqual(set(bundle), {'files', 'versions'})
        self.assertEqual(len(bundle['versions']), 3)
        for version in bundle['versions']:
            raw = base64.b64decode(version['data'])
            self.assertEqual(len(raw), version['size'])
            self.assertEqual(hashlib.sha256(raw).hexdigest(), version['sha256'])
        self.assertEqual(next(row['version'] for row in bundle['files']
                              if row['name'] == 'actif.txt'), seeded['active']['version'])

    def test_suspended_account_is_captured_but_keeps_api_denied(self):
        self.upload(OWNER_B, 'prive.txt', b'contenu archive')
        self.active.discard(OWNER_B)
        with self.assertRaises(Denied):
            self.files.list(OWNER_B)
        envelope = self.store.backup_snapshot([OWNER_B])
        self.assertEqual(envelope['owners'][OWNER_B]['counts']['active'], 1)
        bundle = envelope['bundle']['owners'][OWNER_B]
        self.assertEqual(base64.b64decode(bundle['versions'][0]['data']), b'contenu archive')
        self.store.restore_validate(envelope, {OWNER_B})
        with self.assertRaisesRegex(ValueError, 'absent'):
            self.store.restore_validate(envelope, {OWNER_A})

    def test_round_trip_restores_content_versions_and_trash(self):
        seeded = self.seed()
        self.seed(OWNER_B)
        original = self.store.backup_snapshot([OWNER_A, OWNER_B])
        before = {OWNER_A: self.state(OWNER_A), OWNER_B: self.state(OWNER_B)}

        self.upload(OWNER_A, 'nouveau.txt', b'apareil apres sauvegarde')
        self.upload(OWNER_A, 'actif.txt', b'remplace', replace=seeded['active']['version'])
        plan = self.store.restore_prepare(original, {OWNER_A, OWNER_B})
        self.store.restore_apply(plan)
        self.store.restore_commit(plan)

        after = self.store.backup_snapshot([OWNER_A, OWNER_B])
        self.assertEqual(after['owners'], original['owners'])
        self.assertEqual(self.state(OWNER_A)[:2], before[OWNER_A][:2])
        self.assertEqual(self.state(OWNER_B), before[OWNER_B])
        self.assertEqual(self.state(OWNER_A)[2], 0)
        self.assertFalse((self.home / 'donnees-clients' / OWNER_A / 'fichiers-personnels'
                          / '.restauration-fichiers-personnels').exists())
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_altered_envelopes_are_refused_before_staging(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        validate_snapshot(envelope, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['bundle']['owners'][OWNER_A]['versions'][0]['data'] = base64.b64encode(b'x').decode()
        with self.assertRaises(ValueError):
            self.store.restore_validate(altered, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['owners'][OWNER_A]['fingerprint'] = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'Empreinte'):
            self.store.restore_validate(altered, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['bundle']['owners'][OWNER_A]['files'][0]['size'] = 999
        with self.assertRaises(ValueError):
            self.store.restore_validate(altered, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['bundle']['owners'][OWNER_A]['files'][0]['parent'] = 'f' * 32
        with self.assertRaisesRegex(ValueError, 'parent'):
            self.store.restore_validate(altered, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['bundle']['owners'][OWNER_A]['files'].append(
            copy.deepcopy(altered['bundle']['owners'][OWNER_A]['files'][0]))
        with self.assertRaisesRegex(ValueError, 'dupliqué'):
            self.store.restore_validate(altered, {OWNER_A})

        altered = copy.deepcopy(envelope)
        altered['owners'][OWNER_B] = copy.deepcopy(altered['owners'][OWNER_A])
        altered['owners'][OWNER_B]['identity'] = OWNER_B
        altered['bundle']['owners'][OWNER_B] = copy.deepcopy(altered['bundle']['owners'][OWNER_A])
        with self.assertRaisesRegex(ValueError, 'absent'):
            self.store.restore_validate(altered, {OWNER_A})

        with self.assertRaisesRegex(ValueError, 'Identifiant'):
            self.store.restore_validate(envelope, {'../' + OWNER_A})
        self.assertFalse(self.staging().exists())

    def test_tampered_blob_is_refused_by_the_snapshot(self):
        self.seed()
        personal = self.home / 'donnees-clients' / OWNER_A / 'fichiers-personnels'
        with closing(sqlite3.connect(str(personal / 'index.sqlite3'))) as db:
            file_id, blob = db.execute('SELECT file_id, blob FROM versions LIMIT 1').fetchone()
        (personal / 'blobs' / file_id / blob).write_bytes(b'contenu altere')
        with self.assertRaisesRegex(ValueError, 'altéré'):
            self.store.backup_snapshot([OWNER_A])

    def test_declared_volume_bound_is_enforced_on_real_bytes(self):
        self.upload(OWNER_A, 'quatre.bin', b'1234')
        with patch.object(personal_files_store_backup, 'MAX_PERSONAL_BYTES', 3):
            with self.assertRaisesRegex(ValueError, 'volumineux'):
                self.store.backup_snapshot([OWNER_A])

    def test_prepare_cancel_leaves_live_content_untouched(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        before = self.state(OWNER_A)
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        self.assertTrue(self.staging().is_dir())
        self.store.restore_cancel(plan)
        self.assertEqual(self.state(OWNER_A), before)
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_partial_apply_is_rolled_back_by_cancel(self):
        self.seed(OWNER_A)
        self.seed(OWNER_B)
        envelope = self.store.backup_snapshot([OWNER_A, OWNER_B])
        self.upload(OWNER_A, 'apres-a.txt', b'apres a')
        self.upload(OWNER_B, 'apres-b.txt', b'apres b')
        before = {OWNER_A: self.state(OWNER_A), OWNER_B: self.state(OWNER_B)}
        plan = self.store.restore_prepare(envelope, {OWNER_A, OWNER_B})

        real = self.store._apply_owner

        def broken(owner, journal, token_dir):
            if owner == OWNER_B:
                raise OSError('panne simulée pendant la publication')
            return real(owner, journal, token_dir)

        self.store._apply_owner = broken
        with self.assertRaises(OSError):
            self.store.restore_apply(plan)
        self.store.restore_cancel(plan)
        self.assertEqual(self.state(OWNER_A), before[OWNER_A])
        self.assertEqual(self.state(OWNER_B), before[OWNER_B])
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_recovery_rolls_back_without_a_confirmed_global_commit(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        self.upload(OWNER_A, 'apres.txt', b'apres sauvegarde')
        before = self.state(OWNER_A)
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        self.store.restore_apply(plan)
        (self.home / 'securite').mkdir(parents=True, exist_ok=True)
        (self.home / 'securite' / 'restauration.json').write_text(
            json.dumps({'state': 'applying'}), encoding='utf-8')
        result = StoreBackup(self.files).restore_recover()
        self.assertEqual(result['recovered'], 1)
        self.assertEqual(self.state(OWNER_A), before)
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_recovery_rolls_back_a_swap_missing_from_the_journal(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        before = self.state(OWNER_A)
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        token_dir = self.staging() / plan['token']
        live = self.home / 'donnees-clients' / OWNER_A / 'fichiers-personnels'
        previous = token_dir / 'previous' / OWNER_A / 'fichiers-personnels'
        previous.parent.mkdir(parents=True)
        os.rename(live, previous)
        os.rename(token_dir / 'owners' / OWNER_A / 'fichiers-personnels', live)
        # The journal still says "prepared": the directory evidence decides.
        result = StoreBackup(self.files).restore_recover()
        self.assertEqual(result['recovered'], 1)
        self.assertEqual(self.state(OWNER_A), before)
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_recovery_keeps_content_when_the_global_journal_confirms_commit(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        original = self.state(OWNER_A)
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        self.store.restore_apply(plan)
        (self.home / 'securite').mkdir(parents=True, exist_ok=True)
        (self.home / 'securite' / 'restauration.json').write_text(
            json.dumps({'state': 'completed'}), encoding='utf-8')
        result = StoreBackup(self.files).restore_recover()
        self.assertEqual(result['committed'], 1)
        self.assertEqual(self.state(OWNER_A), original)
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_invalid_plans_and_tokens_are_refused(self):
        self.seed()
        envelope = self.store.backup_snapshot([OWNER_A])
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        for bad in ({'format': 1, 'token': '../' + plan['token'], 'owners': [OWNER_A]},
                    {'format': 1, 'token': 'f' * 32, 'owners': [OWNER_A]},
                    {'format': 1, 'token': plan['token'], 'owners': [OWNER_B]},
                    {'token': plan['token'], 'owners': [OWNER_A]}):
            with self.assertRaises(ValueError):
                self.store.restore_apply(bad)
        self.store.restore_cancel(plan)

    def test_links_are_refused_in_a_personal_directory(self):
        base = self.home / 'donnees-clients' / OWNER_C
        base.mkdir(parents=True)
        outside = self.home / 'hors-dossier'
        outside.mkdir()
        link = base / 'fichiers-personnels'
        done = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)],
                              capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest('Jonction indisponible sur ce poste.')
        self.addCleanup(lambda: link.exists() and os.rmdir(link))
        with self.assertRaisesRegex(ValueError, 'liens et jonctions'):
            self.store.backup_snapshot([OWNER_C])
        self.assertFalse(any(outside.iterdir()))


    def test_v3_snapshot_stages_immutable_blobs_without_inline_data(self):
        seeded = self.seed()
        staging = self.temp / 'capture-v3'
        staging.mkdir()
        envelope = self.store.backup_snapshot([OWNER_A], staging=staging)
        self.assertEqual(envelope['format'], 2)
        validate_snapshot(envelope, {OWNER_A})
        versions = envelope['bundle']['owners'][OWNER_A]['versions']
        self.assertEqual(len(versions), 3)
        self.assertTrue(all('data' not in row for row in versions))
        paths = envelope['_paths']
        self.assertEqual(len(paths), 3)
        self.assertEqual(envelope['_root'], staging)
        for name, path in paths.items():
            self.assertTrue(name.startswith('personal-files/' + OWNER_A + '/'))
            self.assertTrue(Path(path).is_file())
            self.assertTrue(str(Path(path)).startswith(str(staging)))
        # Metadata carries no base64 content and no user path.
        document = json.dumps({key: envelope[key]
                               for key in ('format', 'owners', 'bundle', 'excluded')})
        self.assertNotIn('"data"', document)
        self.assertNotIn('version un', document)
        self.assertNotIn('contenu actif', document)

        before = self.state(OWNER_A)
        self.upload(OWNER_A, 'nouveau.txt', b'apareil apres sauvegarde')
        plan = self.store.restore_prepare(envelope, {OWNER_A})
        self.store.restore_apply(plan)
        self.store.restore_commit(plan)
        self.assertEqual(self.state(OWNER_A)[:2], before[:2])
        self.assertFalse((self.home / 'donnees-clients' / OWNER_A / 'fichiers-personnels'
                          / '.restauration-fichiers-personnels').exists())
        self.assertEqual(list(p for p in self.staging().iterdir() if p.is_dir()), [])

    def test_v3_altered_or_injected_blob_paths_are_refused(self):
        self.seed()
        staging = self.temp / 'capture-v3'
        staging.mkdir()
        envelope = self.store.backup_snapshot([OWNER_A], staging=staging)
        altered = copy.deepcopy(envelope)
        first = next(iter(altered['_paths'].values()))
        Path(first).write_bytes(b'contenu altere')
        with self.assertRaisesRegex(ValueError, 'altér'):
            validate_snapshot(altered, {OWNER_A})
        with self.assertRaisesRegex(ValueError, 'altér'):
            self.store.restore_validate(altered, {OWNER_A})

        injected = copy.deepcopy(envelope)
        injected['_paths'] = {name: str(path) for name, path in injected['_paths'].items()}
        with self.assertRaisesRegex(ValueError, 'non authentifié'):
            validate_snapshot(injected, {OWNER_A})
        outside = copy.deepcopy(envelope)
        outside['_paths'] = {name: Path(self.temp / 'hors-dossier' / 'blob')
                             for name in outside['_paths']}
        with self.assertRaises(ValueError):
            validate_snapshot(outside, {OWNER_A})
        self.assertFalse((self.staging()).exists())

    def test_v3_global_ceiling_is_separate_from_the_legacy_bound(self):
        self.upload(OWNER_A, 'quatre.bin', b'1234')
        staging = self.temp / 'capture-v3'
        staging.mkdir()
        with patch.object(personal_files_store_backup, 'MAX_PERSONAL_BYTES', 1):
            envelope = self.store.backup_snapshot([OWNER_A], staging=staging)
        self.assertEqual(envelope['format'], 2)
        shutil.rmtree(staging / 'personal-files')
        with patch.object(personal_files_store_backup, 'MAX_V3_BYTES', 3):
            with self.assertRaisesRegex(ValueError, 'volumineux'):
                self.store.backup_snapshot([OWNER_A], staging=staging)
        self.assertFalse((staging / 'personal-files').exists())
        self.assertEqual(personal_files_store_backup.MAX_PERSONAL_BYTES,
                         256 * 1024 * 1024)

    def test_v3_legacy_json_envelope_still_validates(self):
        self.seed()
        legacy = self.store.backup_snapshot([OWNER_A])
        validate_snapshot(legacy, {OWNER_A})
        self.assertEqual(legacy['format'], 1)
        for row in legacy['bundle']['owners'][OWNER_A]['versions']:
            self.assertIn('data', row)
