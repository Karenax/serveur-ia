"""Installation and launcher boundaries use isolated fictional packages."""
import base64
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('kiara_linux_installer',ROOT/'installer.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)
launch_spec=importlib.util.spec_from_file_location('kiara_linux_launch',ROOT/'linux_launch.py')
launcher=importlib.util.module_from_spec(launch_spec);launch_spec.loader.exec_module(launcher)


class PackageIntegrityTests(unittest.TestCase):
    def test_revision6_uses_shared_wheel_and_requires_updater(self):
        files = {name: 'a'*64 for name in launcher.MANAGED_DESKTOP_FILES}
        files['client/desktop-pilot/assets/index-test.js'] = 'b'*64
        manifest={'shared_wheel':'kiara_shared-1.0-py3-none-any.whl','linux_revision':6,'files':files}
        self.assertIn(6, installer.SHARED_WHEEL_REVISIONS)
        self.assertEqual(installer.SHARED_WHEEL_REVISIONS, launcher.SHARED_WHEEL_REVISIONS)
        self.assertIn('client/linux_updater.py', launcher.required_files(manifest))

    def test_existing_relay_and_split_relay_have_distinct_file_contracts(self):
        manifest = {'shared_wheel': 'kiara_shared-1.0-py3-none-any.whl'}
        older = launcher.required_files({**manifest, 'linux_revision': 3})
        current = launcher.required_files({**manifest, 'linux_revision': 4})
        self.assertNotIn('client/personal_files_proxy.py', older)
        self.assertEqual(current, older | {'client/personal_files_proxy.py'})
        self.assertNotIn('client/desktop-pilot/index.html', older | current)

    def test_revision5_requires_the_shared_bureau_and_gantt(self):
        files = {name: 'a'*64 for name in launcher.MANAGED_DESKTOP_FILES}
        files['client/desktop-pilot/assets/index-test.js'] = 'b'*64
        manifest = {'shared_wheel': 'kiara_shared-1.0-py3-none-any.whl',
                    'linux_revision': 5, 'files': files}
        required = launcher.required_files(manifest)
        for name in ('client/desktop-pilot/index.html', 'client/project-followup.js',
                     'client/project-companion.js', 'client/linux_features.js',
                     'client/gantt-local/gantt-local.js', 'client/gantt-local/gantt-local.css'):
            with self.subTest(name=name):
                self.assertIn(name, required)
        without_assets = {name: value for name, value in files.items()
                          if not name.startswith('client/desktop-pilot/assets/')}
        with self.assertRaisesRegex(ValueError, 'Bundle du Bureau'):
            launcher.required_files({**manifest, 'files': without_assets})

    def make_package(self, root):
        names=launcher.REQUIRED_FILES
        files={}
        for name in names:
            path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
            data=('fictif:'+name).encode();path.write_bytes(data);files[name]=hashlib.sha256(data).hexdigest()
        return files

    def test_missing_critical_manifest_entries_are_rejected_without_touching_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);files=self.make_package(root)
            for name in ('kiara','kiara-relay','requirements.lock','client/draft_store.py','client/portal_origin_state.py',
                         'client/voice/conversation-worker/linux_audio.py','client/voice/wakeword/encoder.onnx',
                         'client/vendor/markdown-it.min.js'):
                manifest={'format':1,'component':'linux','shell':'tauri','files':{k:v for k,v in files.items() if k!=name}}
                (root/'build-manifest.json').write_text(json.dumps(manifest),encoding='utf8')
                with self.subTest(name=name),self.assertRaises(ValueError):launcher.verify_files(root)
                self.assertEqual((root/name).read_bytes(),('fictif:'+name).encode())

    def test_valid_package_and_changed_digest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);files=self.make_package(root)
            (root/'build-manifest.json').write_text(json.dumps({'format':1,'component':'linux','shell':'tauri','files':files}),encoding='utf8')
            launcher.verify_files(root)
            target=root/'client/draft_store.py';target.write_bytes(b'change fictif')
            with self.assertRaises(ValueError):launcher.verify_files(root)
            self.assertEqual(target.read_bytes(),b'change fictif')

    def test_invalid_manifest_and_noncanonical_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);files=self.make_package(root)
            base={'format':1,'component':'linux','shell':'tauri','files':files}
            invalid=[{**base,'format':True},{**base,'shell':'unknown'},
                     {**base,'files':{**files,'client/../client/other.py':'0'*64}},
                     {**base,'files':{**files,'client//other.py':'0'*64}},
                     {**base,'files':{**files,'client/client.py':'invalid'}}]
            for manifest in invalid:
                (root/'build-manifest.json').write_text(json.dumps(manifest),encoding='utf8')
                with self.subTest(manifest=manifest),self.assertRaises(ValueError):launcher.verify_files(root)

    def test_symlinked_parent_is_rejected_even_inside_package(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);files=self.make_package(root)
            (root/'build-manifest.json').write_text(json.dumps({'format':1,'component':'linux','shell':'tauri','files':files}),encoding='utf8')
            (root/'client').rename(root/'client-original')
            try:(root/'client').symlink_to(root/'client-original',target_is_directory=True)
            except (OSError,NotImplementedError):self.skipTest('Création de lien symbolique indisponible sur ce poste.')
            with self.assertRaisesRegex(ValueError,'Lien inattendu'):launcher.verify_files(root)
            self.assertTrue((root/'client').is_symlink())
            self.assertTrue((root/'client-original/client.py').is_file())


class TauriOnlyTests(unittest.TestCase):
    def test_shortcut_escapes_entry_values_and_exec_arguments(self):
        self.assertEqual(installer.desktop_string('a\nb\\c'), r'a\nb\\c')
        self.assertEqual(installer.desktop_quote('a b%$\\c'), r'"a b%%\\$\\\\c"')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Installation Linux requise')
    def test_chmod_only_marks_the_verified_package_file(self):
        import hashlib
        import stat

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root/'kiara'
            binary.write_bytes(b'fixture')
            binary.chmod(0o600)
            expected = hashlib.sha256(b'fixture').hexdigest()
            with self.assertRaises(ValueError):
                installer.mark_executable(root, 'kiara', '0' * 64)
            self.assertEqual(stat.S_IMODE(binary.stat().st_mode), 0o600)
            installer.mark_executable(root, 'kiara', expected)
            (root/'alias').symlink_to(binary)
            with self.assertRaises(OSError):
                installer.mark_executable(root, 'alias', expected)
            self.assertEqual(stat.S_IMODE(binary.stat().st_mode), 0o755)

    def test_shortcut_keeps_previous_target_if_replacement_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            shortcut = Path(directory) / 'kiara.desktop'
            shortcut.write_text('Exec=previous', encoding='utf-8')
            with patch.object(Path, 'replace', side_effect=PermissionError('fixture')):
                with self.assertRaises(PermissionError):
                    installer.write_shortcut(shortcut, 'Exec=candidate')
            self.assertEqual(shortcut.read_text(encoding='utf-8'), 'Exec=previous')
            self.assertEqual(list(shortcut.parent.iterdir()), [shortcut])
            installer.write_shortcut(shortcut, 'Exec=candidate')
            self.assertEqual(shortcut.read_text(encoding='utf-8'), 'Exec=candidate')

    def test_incomplete_or_old_package_is_rejected_before_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'build-manifest.json').write_text(json.dumps({'architecture':'amd64'}),encoding='utf8')
            with patch.object(installer,'__file__',str(root/'installer.py')), \
                 patch.object(installer.sys,'platform','linux'),patch.object(installer.sys,'version_info',(3,12)), \
                 patch.object(installer.os,'geteuid',return_value=1000,create=True), \
                 patch.object(installer.shutil,'which',return_value='/fake/parec'), \
                 patch.object(installer.venv.EnvBuilder,'create') as create:
                with self.assertRaisesRegex(SystemExit,'Tauri complet'):installer.main()
                create.assert_not_called()
            self.assertFalse((root/'.venv').exists())

    def test_requirements_have_no_removed_desktop_engine(self):
        lines=(ROOT/'requirements.txt').read_text(encoding='utf8').lower().splitlines()
        self.assertFalse(any('pyside' in line or 'pywebview' in line or 'proxy_tools' in line for line in lines))

    def test_lock_contains_the_exact_direct_dependencies_with_hashes(self):
        requirements = [line.strip().lower() for line in (ROOT/'requirements.txt').read_text(encoding='utf8').splitlines()
                        if line.strip() and not line.lstrip().startswith('#')]
        lock = (ROOT/'requirements.lock').read_text(encoding='utf8').lower().replace('\\\n', ' ')
        entries = [line.strip() for line in lock.splitlines() if line.strip() and not line.lstrip().startswith('#')]
        for requirement in requirements:
            matching = [line for line in entries if line.startswith(requirement+' ')]
            self.assertEqual(len(matching), 1, requirement)
            self.assertRegex(matching[0], r'--hash=sha256:[0-9a-f]{64}')
        for line in entries:
            self.assertRegex(line, r'^[a-z0-9_.-]+==[a-z0-9_.-]+\s+--hash=sha256:[0-9a-f]{64}')

    @unittest.skipUnless(sys.platform.startswith('linux'),'Shell Linux requis')
    def test_start_dispatches_only_to_tauri_or_headless_diagnostics(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);shutil.copyfile(ROOT/'start.sh',root/'start.sh')
            (root/'.venv/bin').mkdir(parents=True)
            (root/'.venv/bin/python').write_text('#!/bin/sh\nprintf "python:%s\\n" "$*"\n',encoding='utf8')
            (root/'start-tauri.sh').write_text('#!/bin/sh\nprintf "tauri:%s\\n" "$*"\n',encoding='utf8')
            for executable in (root/'start.sh',root/'start-tauri.sh',root/'.venv/bin/python'):executable.chmod(0o755)
            def run(*args):return subprocess.check_output([str(root/'start.sh'),*args],text=True).strip()
            self.assertEqual(run('--profile','fiction'),'tauri:--profile fiction')
            self.assertIn('linux_launch.py --self-test',run('--self-test'))
            self.assertIn('linux_launch.py --audio-self-test',run('--audio-self-test'))



@unittest.skipUnless(sys.platform.startswith('linux'), 'Installation Linux requise')
class LockedEnvironmentTests(unittest.TestCase):
    def test_import_check_rejects_missing_shared_wheel_before_ready(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary); (root/'client').mkdir()
            (root/'client/client.py').write_text('import kiara_shared.linux_releases\n')
            (root/'client/linux_updater.py').write_text('import kiara_shared.linux_releases\n')
            environment=root/'.venv'
            installer.venv.EnvBuilder(with_pip=False).create(environment)
            python=environment/'bin/python'
            with self.assertRaises(subprocess.CalledProcessError):
                installer.check_client_imports(root,python)
            package=root/'client/kiara_shared';package.mkdir()
            (package/'__init__.py').write_text('')
            (package/'linux_releases.py').write_text('')
            installer.check_client_imports(root,python)

    def write_fixture_wheel(self, folder, payload):
        folder.mkdir(parents=True)
        distribution = 'kiara_install_fixture-1.0.dist-info'
        entries = {
            'kiara_install_fixture.py': payload,
            f'{distribution}/METADATA': b'Metadata-Version: 2.1\nName: kiara-install-fixture\nVersion: 1.0\n\n',
            f'{distribution}/WHEEL': b'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n',
        }
        records = []
        for name, data in entries.items():
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
            records.append(f'{name},sha256={digest},{len(data)}\n')
        record = f'{distribution}/RECORD'
        entries[record] = (''.join(records) + f'{record},,\n').encode()
        wheel = folder / 'kiara_install_fixture-1.0-py3-none-any.whl'
        with zipfile.ZipFile(wheel, 'w') as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        return wheel

    def requirements_for(self, wheel):
        return f'kiara-install-fixture==1.0 --hash=sha256:{hashlib.sha256(wheel.read_bytes()).hexdigest()}\n'.encode()

    def install_fixture(self, environment, wheel):
        installer.venv.EnvBuilder(with_pip=True).create(environment)
        subprocess.run(
            [str(environment / 'bin/python'), '-I', '-B', '-m', 'pip', '--disable-pip-version-check',
             'install', '--no-index', str(wheel)],
            env={**os.environ, 'PIP_CONFIG_FILE': os.devnull}, check=True, stdout=subprocess.DEVNULL,
        )

    def wheel_source(self, warehouse):
        return patch.dict(os.environ, {'PIP_CONFIG_FILE': os.devnull, 'PIP_NO_INDEX': '1',
                                       'PIP_FIND_LINKS': str(warehouse)})

    def test_existing_same_version_is_replaced_with_the_locked_wheel(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / 'package'
            root.mkdir()
            environment = root / '.venv'
            previous_wheel = self.write_fixture_wheel(base / 'previous', b'VALUE = "previous version payload"\n')
            locked_bytes = b'VALUE = "locked payload"\n'
            locked_wheel = self.write_fixture_wheel(base / 'verified', locked_bytes)
            self.install_fixture(environment, previous_wheel)
            previous_inode = environment.stat().st_ino
            expected = {'kiara-install-fixture': '1.0', 'pip': None}
            self.assertEqual(installer.broken_distributions(environment, expected, installed=True), [])

            with self.wheel_source(locked_wheel.parent):
                installer.install_locked_environment(root, {}, self.requirements_for(locked_wheel))

            installed = next(environment.glob('lib/python*/site-packages/kiara_install_fixture.py'))
            self.assertEqual(installed.read_bytes(), locked_bytes)
            self.assertFalse(any(installed.parent.glob('__pycache__/kiara_install_fixture.*.pyc')))
            self.assertNotEqual(environment.stat().st_ino, previous_inode)
            [backup] = root.glob('.kiara-venv-reprise-*/ancien')
            self.assertEqual(backup.stat().st_ino, previous_inode)

    def test_preflight_failure_and_failed_reinstall_keep_previous_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / 'package'
            environment = root / '.venv'
            environment.mkdir(parents=True)
            marker = environment / 'previous.txt'
            marker.write_bytes(b'previous user environment')
            previous_inode = environment.stat().st_ino
            wheel = self.write_fixture_wheel(base / 'verified', b'VALUE = "locked payload"\n')
            bad_requirements = f'kiara-install-fixture==1.0 --hash=sha256:{"0" * 64}\n'.encode()
            with self.wheel_source(wheel.parent), self.assertRaises(subprocess.CalledProcessError):
                installer.install_locked_environment(root, {}, bad_requirements)
            self.assertEqual(environment.stat().st_ino, previous_inode)
            self.assertEqual(marker.read_bytes(), b'previous user environment')
            self.assertEqual(list(root.glob('.kiara-venv-reprise-*')), [])

            original_run = subprocess.run
            def reject_install(command, **kwargs):
                if 'install' in command and '--find-links' in command:
                    self.assertNotEqual(environment.stat().st_ino, previous_inode)
                    self.assertFalse(marker.exists())
                    self.assertEqual(kwargs['env']['PIP_CONFIG_FILE'], os.devnull)
                    self.assertNotIn('PIP_FIND_LINKS', kwargs['env'])
                    raise subprocess.CalledProcessError(1, command)
                return original_run(command, **kwargs)

            with self.wheel_source(wheel.parent), patch.object(installer.subprocess, 'run', side_effect=reject_install):
                with self.assertRaises(subprocess.CalledProcessError):
                    installer.install_locked_environment(root, {}, self.requirements_for(wheel))
            self.assertEqual(environment.stat().st_ino, previous_inode)
            self.assertEqual(marker.read_bytes(), b'previous user environment')
            self.assertEqual(list(root.glob('.kiara-venv-reprise-*/ancien')), [])
            self.assertEqual(len(list(root.glob('.kiara-venv-reprise-*/nouveau-interrompu'))), 1)


if __name__=='__main__':unittest.main()
