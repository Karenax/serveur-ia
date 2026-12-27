"""Isolated tests for the single automatic retry and unavailable archives.

No production data, no real archive: the backup capture is always replaced by a
fixture, and every catalogue lives in a temporary home.
"""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backups import BackupManager, HEADER, _recovery_window

PHRASE = 'phrase de récupération de test uniquement 2026 automatique'


def _controller(home):
    return SimpleNamespace(home=str(home),
                           remote=SimpleNamespace(maintenance=False, publication=None))


def _join(manager, timeout=10):
    if manager.thread is not None:
        manager.thread.join(timeout)
    return manager


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='kiara-backup-retry-')
        self.home = Path(self.tmp.name)
        self.manager = BackupManager(_controller(self.home))
        # Keep the normal schedule hours away from the thirty-minute retry.
        ahead = (dt.datetime.now() + dt.timedelta(hours=6)).strftime('%H:%M')
        self.manager.configure({'enabled': True, 'password': PHRASE,
                                'time': ahead, 'frequency': 'daily'})

    def tearDown(self):
        self.manager.close()
        self.tmp.cleanup()

    def _due(self):
        with self.manager.lock:
            self.manager.data['next_due'] = time.time() - 1
            self.manager._save()

    def test_failed_run_arms_one_retry_that_survives_restart_without_moving_schedule(self):
        manager = self.manager
        self._due()
        started = time.time()
        with patch.object(manager, '_create', side_effect=ValueError('private fixture message')):
            self.assertTrue(manager.tick())
            _join(manager)
        self.assertEqual(manager.status()['job']['state'], 'failed')
        state = copy.deepcopy(manager.data['auto_retry'])
        self.assertFalse(state['attempted'])
        self.assertGreaterEqual(state['due'], started + 1800)
        self.assertLess(state['due'], time.time() + 1801)
        scheduled = manager.data['next_due']
        self.assertGreater(scheduled, started + 3600)
        self.assertEqual(manager.data['retry_due'], 0)

        manager.close()
        resumed = BackupManager(_controller(self.home))
        try:
            self.assertEqual(resumed.data['next_due'], scheduled)
            self.assertEqual(resumed.data['auto_retry']['due'], state['due'])
            self.assertFalse(resumed.tick(now=state['due'] - 1))

            with patch.object(resumed, '_create', side_effect=ValueError('second private fixture')):
                self.assertTrue(resumed.tick(now=state['due']))
                _join(resumed)
            # The retry was consumed and cannot arm another one or move the schedule.
            self.assertEqual(resumed.data['auto_retry'], {'due': 0, 'attempted': True})
            self.assertEqual(resumed.data['next_due'], scheduled)
            self.assertFalse(resumed.tick(now=state['due'] + 600))
            self.assertEqual(resumed.data['auto_retry'], {'due': 0, 'attempted': True})
        finally:
            resumed.close()

    def test_retry_success_resets_state_and_keeps_schedule(self):
        manager = self.manager
        with manager.lock:
            manager.data['next_due'] = time.time() + 4 * 3600
            manager.data['auto_retry'] = {'due': time.time() - 1, 'attempted': False}
            scheduled = manager.data['next_due']
            manager._save()
        with patch.object(manager, '_create', return_value={'message': 'Sauvegarde chiffrée créée et vérifiée.'}):
            self.assertTrue(manager.tick())
            _join(manager)
        self.assertEqual(manager.data['auto_retry'], {'due': 0, 'attempted': False})
        self.assertEqual(manager.status()['job']['state'], 'succeeded')
        self.assertEqual(manager.data['next_due'], scheduled)
        self.assertFalse(manager.tick(now=time.time() + 3600))

    def test_reconfiguration_clears_pending_retry(self):
        manager = self.manager
        with manager.lock:
            manager.data['auto_retry'] = {'due': time.time() + 600, 'attempted': True}
            manager._save()
        manager.configure({'enabled': True})
        self.assertEqual(manager.data['auto_retry'], {'due': 0, 'attempted': False})

    def test_start_failure_arms_single_retry_without_loop(self):
        manager = self.manager
        manager.secret_path.write_bytes(b'broken-secret-fixture')
        self._due()
        self.assertFalse(manager.tick())
        due = manager.data['auto_retry']['due']
        self.assertGreater(due, time.time() + 1700)
        self.assertEqual(manager.status()['job']['state'], 'failed')
        self.assertNotIn('broken-secret', json.dumps(manager.status()))

        self.assertFalse(manager.tick(now=due))
        self.assertEqual(manager.data['auto_retry'], {'due': 0, 'attempted': True})
        self.assertTrue(manager.data['job']['retry'])
        self.assertFalse(manager.tick(now=due + 600))
        self.assertEqual(manager.data['auto_retry'], {'due': 0, 'attempted': True})

    def test_interrupted_automatic_job_arms_one_retry_after_restart(self):
        manager = self.manager
        with manager.lock:
            manager.data['job'] = {'state': 'running', 'kind': 'automatic', 'phase': 'verify',
                                   'message': '', 'retry': False}
            manager._save()
        manager.close()
        resumed = BackupManager(_controller(self.home))
        try:
            self.assertEqual(resumed.data['job']['state'], 'failed')
            self.assertEqual(resumed.data['job']['phase'], 'interrupted')
            due = resumed.data['auto_retry']['due']
            self.assertFalse(resumed.data['auto_retry']['attempted'])
            self.assertGreater(due, time.time() + 1700)
        finally:
            resumed.close()
        # A second restart neither duplicates nor re-arms it.
        again = BackupManager(_controller(self.home))
        try:
            self.assertEqual(again.data['auto_retry']['due'], due)
            self.assertFalse(again.data['auto_retry']['attempted'])
        finally:
            again.close()

    def test_scheduled_start_failure_after_a_consumed_retry_arms_one_new_retry(self):
        manager = self.manager
        with manager.lock:
            manager.data['auto_retry'] = {'due': 0, 'attempted': True}
            manager.data['next_due'] = time.time() - 1
            manager._save()
        manager.secret_path.write_bytes(b'broken-secret-fixture')
        self.assertFalse(manager.tick())
        self.assertFalse(manager.data['auto_retry']['attempted'])
        self.assertGreater(manager.data['auto_retry']['due'], time.time() + 1700)

    def test_external_automatic_start_opens_a_fresh_retry_episode(self):
        manager = self.manager
        with manager.lock:
            manager.data['auto_retry'] = {'due': time.time() + 600, 'attempted': True}
            manager._save()
        with patch.object(manager, '_create', side_effect=ValueError('private fixture')):
            manager.start({'password': PHRASE, 'kind': 'automatic'})
            _join(manager)
        self.assertFalse(manager.data['auto_retry']['attempted'])
        self.assertGreater(manager.data['auto_retry']['due'], time.time() + 1700)

    def test_manual_start_keeps_the_pending_retry_budget(self):
        manager = self.manager
        due = time.time() + 600
        with manager.lock:
            manager.data['auto_retry'] = {'due': due, 'attempted': True}
            manager._save()
        with patch.object(manager, '_create', return_value={'message': 'Sauvegarde chiffrée créée et vérifiée.'}):
            manager.start({'password': PHRASE, 'kind': 'manual'})
            _join(manager)
        self.assertEqual(manager.data['auto_retry'], {'due': due, 'attempted': True})

    def test_failed_job_never_keeps_the_result_of_a_previous_success(self):
        manager = self.manager
        with manager.lock:
            manager.data['job'] = {'state': 'succeeded', 'message': 'ok',
                                   'result': {'file': 'ancienne-archive'}}
            manager.data['next_due'] = time.time() - 1
            manager._save()
        manager.secret_path.write_bytes(b'broken-secret-fixture')
        self.assertFalse(manager.tick())
        self.assertEqual(manager.status()['job']['state'], 'failed')
        self.assertNotIn('result', manager.data['job'])

    def test_failure_diagnostic_keeps_phase_type_file_line_without_message(self):
        manager = self.manager
        self._due()

        def failing(password, kind, protected):
            manager._phase('encrypt', 'Chiffrement de l’archive portable.')
            raise ValueError('secret phrase fixture 424242')

        with patch.object(manager, '_create', side_effect=failing):
            self.assertTrue(manager.tick())
            _join(manager)
        diagnostic = manager.data['job']['diagnostic']
        self.assertEqual(set(diagnostic), {'phase', 'type', 'file', 'line'})
        self.assertEqual(diagnostic['phase'], 'encrypt')
        self.assertEqual(diagnostic['type'], 'ValueError')
        self.assertEqual(diagnostic['file'], 'test_backup_recovery_retry.py')
        self.assertIsInstance(diagnostic['line'], int)
        self.assertGreater(diagnostic['line'], 0)
        self.assertNotIn('secret phrase fixture', json.dumps(manager.status()))
        self.assertNotIn('424242', json.dumps(manager.status()))


class UnavailableArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='kiara-backup-missing-')
        self.home = Path(self.tmp.name)
        self.manager = BackupManager(_controller(self.home))
        self.folder = self.manager.directory

    def tearDown(self):
        self.manager.close()
        self.tmp.cleanup()

    def _archive(self, name, content=HEADER + b'fixture'):
        path = self.folder / name
        path.write_bytes(content)
        return path

    @staticmethod
    def _record(path, timestamp, digest):
        return {'id': path.stem.rsplit('-', 1)[1], 'file': str(path.resolve()),
                'timestamp': timestamp, 'created_at': '', 'kind': 'automatic',
                'protected': False, 'version': 3, 'size': 10, 'sha256': digest,
                'verified': True,
                'summary': {'included': [], 'excluded': [], 'counts': {}},
                'secondary': {'status': 'disabled', 'file': '', 'attempts': 0, 'error': ''}}

    def _install(self, paths, now):
        records = [self._record(path, now - 7200 + index * 3600,
                                hashlib.sha256(path.read_bytes()).hexdigest())
                   for index, path in enumerate(paths)]
        with self.manager.lock:
            self.manager.data['catalog'] = records
            self.manager.data['config']['retention'] = {'daily': 0, 'weekly': 0, 'monthly': 0}
            self.manager._save()
        return records

    def test_missing_local_file_is_kept_as_history_but_leaves_active_list_and_retention(self):
        older = self._archive('fred-20261031-030000-' + 'e' * 24 + '.qwenbackup')
        present = self._archive('fred-20261101-030000-' + 'a' * 24 + '.qwenbackup')
        missing = self._archive('fred-20261102-030000-' + 'b' * 24 + '.qwenbackup')
        records = self._install([older, present, missing], time.time())
        missing.unlink()
        self.manager._reconcile()

        self.assertEqual(len(self.manager.data['catalog']), 3)
        kept = {record['id']: record for record in self.manager.data['catalog']}
        self.assertIs(kept[records[2]['id']]['available'], False)
        self.assertIn('missing_since', kept[records[2]['id']])
        self.assertIs(kept[records[1]['id']]['available'], True)
        active = self.manager.status()['catalog']
        self.assertEqual([record['id'] for record in active], [records[1]['id'], records[0]['id']])
        self.assertEqual(self.manager.status()['recovery_window']['local']['state'], 'current')

        # Retention keeps the newest verified point and never touches the missing one.
        with patch('backups.remove_retained_archive', return_value=True) as removal:
            removed = self.manager.prune()
        self.assertEqual(removed, [records[0]['id']])
        self.assertEqual([call.args[1]['id'] for call in removal.call_args_list], [records[0]['id']])
        self.assertTrue(present.is_file())
        self.assertFalse(missing.exists())

    def test_pending_retention_journal_leaves_catalogue_records_untouched(self):
        path = self._archive('fred-20261105-030000-' + 'f' * 24 + '.qwenbackup')
        records = self._install([path], time.time())
        path.unlink()
        (self.manager.directory / 'retention-en-cours.json').write_text('{}', encoding='utf-8')
        self.manager._reconcile()
        self.assertEqual(self.manager.data['catalog'], records)

    def test_unavailable_record_never_feeds_a_recovery_point(self):
        now = time.time()
        window = _recovery_window([{'file': 'fixture', 'timestamp': now, 'verified': True,
                                    'available': False, 'agent': {'file': 'companion'}}],
                                  '', False, now)
        self.assertEqual(window['local']['state'], 'missing')

    def test_readable_folder_is_required_before_marking_a_file_missing(self):
        record_path = self._archive('fred-20261103-030000-' + 'c' * 24 + '.qwenbackup')
        records = self._install([record_path], time.time())
        record_path.unlink()
        with patch('backups.os.scandir', side_effect=PermissionError('private folder')):
            self.manager._reconcile()
        self.assertIsNot(self.manager.data['catalog'][0].get('available'), False)
        self.assertIn(records[0]['id'], [item['id'] for item in self.manager.status()['catalog']])

    def test_removed_folder_on_a_readable_volume_marks_its_archives_unavailable(self):
        folder = self.home / 'copies-distantes'
        folder.mkdir()
        path = folder / ('fred-20261105-030000-' + 'f' * 24 + '.qwenbackup')
        path.write_bytes(HEADER + b'fixture')
        records = self._install([path], time.time())
        shutil.rmtree(folder)
        self.manager._reconcile()
        record = next(item for item in self.manager.data['catalog'] if item['id'] == records[0]['id'])
        self.assertIs(record['available'], False)
        self.assertIn('missing_since', record)
        self.assertEqual(self.manager.status()['catalog'], [])

    def test_offline_volume_leaves_a_vanished_folder_untouched(self):
        folder = self.home / 'copies-distantes'
        folder.mkdir()
        path = folder / ('fred-20261106-030000-' + 'g' * 24 + '.qwenbackup')
        path.write_bytes(HEADER + b'fixture')
        records = self._install([path], time.time())
        path.unlink()

        def offline(target):
            if Path(target) == folder:
                raise FileNotFoundError('volume déconnecté')
            raise PermissionError('volume illisible')

        with patch('backups.os.scandir', side_effect=offline):
            self.manager._reconcile()
        self.assertIsNot(self.manager.data['catalog'][0].get('available'), False)
        self.assertIn(records[0]['id'], [item['id'] for item in self.manager.status()['catalog']])

    def test_missing_agent_companion_marks_the_pair_unavailable(self):
        path = self._archive('fred-20261107-030000-' + 'h' * 24 + '.qwenbackup')
        companion = path.with_suffix('.kiara-agent')
        companion.write_bytes(b'agent-fixture')
        records = self._install([path], time.time())
        with self.manager.lock:
            self.manager.data['catalog'][0]['agent'] = {
                'file': str(companion), 'size': 13,
                'sha256': hashlib.sha256(b'agent-fixture').hexdigest()}
            self.manager._save()
        companion.unlink()
        self.manager._reconcile()
        record = next(item for item in self.manager.data['catalog'] if item['id'] == records[0]['id'])
        self.assertIs(record['available'], False)
        self.assertTrue(path.is_file())
        # Restoring the companion restores the pair to the active list.
        companion.write_bytes(b'agent-fixture')
        self.manager._reconcile()
        self.assertIs(self.manager.data['catalog'][0]['available'], True)
        self.assertIn(records[0]['id'], [item['id'] for item in self.manager.status()['catalog']])

    def test_returning_file_becomes_available_again(self):
        path = self._archive('fred-20261104-030000-' + 'd' * 24 + '.qwenbackup')
        records = self._install([path], time.time())
        content = path.read_bytes()
        path.unlink()
        self.manager._reconcile()
        self.assertIs(self.manager.data['catalog'][0]['available'], False)
        path.write_bytes(content)
        self.manager._reconcile()
        self.assertIs(self.manager.data['catalog'][0]['available'], True)
        self.assertNotIn('missing_since', self.manager.data['catalog'][0])
        self.assertEqual([item['id'] for item in self.manager.status()['catalog']], [records[0]['id']])


if __name__ == '__main__':
    unittest.main()
