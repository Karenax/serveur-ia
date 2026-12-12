import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import venv
from zipfile import ZipFile

from maintenance import verify_server_runtime as runtime


class QualifiedRuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / 'candidate'
        self.root.mkdir()
        sources = {}
        for name in (*runtime.ENTRYPOINTS, 'agent/app/__init__.py', 'agent/backend/__init__.py',
                     'shared/kiara_shared/__init__.py', 'agent/web/dist/index.html', runtime.WHEEL_CHECKER):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = (Path(runtime.__file__).with_name('build_shared_wheel.py').read_bytes()
                    if name == runtime.WHEEL_CHECKER else b'# fixture\n')
            path.write_bytes(data)
            sources[name] = runtime.digest(path)
        self.manifest = {'version': 2, 'component': 'server', 'source_files': sources}
        self.manifest_file = self.base / 'manifest.json'

    def test_testlike_files_caches_and_duplicate_paths_are_not_ignored(self):
        for name in ('agent/app/tests/extra.py', 'agent/app/verify_extra.py', 'agent/app/__pycache__/extra.pyc',
                     'agent/shadow.pyd', 'lanceur/decode.pth', 'agent/plugin/__init__.py'):
            with self.subTest(name=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                with self.assertRaisesRegex(ValueError, 'absent de la recette'):
                    runtime.verify(self.root, self.manifest)
                path.unlink()
        for name in ('agent/app/../file.py', 'a:folder/test.py', 'agent/APP/main.py'):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, 'manifeste invalide'):
                    runtime.file_map({**self.manifest['source_files'], name: '0' * 64})

    def test_redirected_candidate_root_is_rejected(self):
        link = self.base / 'redirect'
        if os.name == 'nt':
            subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(link), str(self.root)], check=True,
                           stdout=subprocess.DEVNULL)
            self.addCleanup(os.rmdir, link)
        else:
            link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'redirigé'):
            runtime.verify(link, self.manifest)

    def test_proof_and_installed_wheel_are_bound_to_actual_interpreters(self):
        envroot = self.base / 'python'
        venv.EnvBuilder(with_pip=False, symlinks=False).create(envroot)
        python = envroot / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        packages = Path(subprocess.check_output([str(python), '-I', '-c',
            'import sysconfig;print(sysconfig.get_path("purelib"))'], text=True).strip())
        distribution = 'kiara_shared-0.1.0.dist-info'
        wheel_dir = self.root / runtime.WHEELS
        wheel_dir.mkdir(parents=True)
        wheel = wheel_dir / 'kiara_shared-0.1.0-py3-none-any.whl'
        sources = {}
        with ZipFile(wheel, 'w') as archive:
            for path in (self.root / 'shared/kiara_shared').glob('*.py'):
                name = 'kiara_shared/' + path.name
                archive.write(path, name)
                target = packages / name
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(path, target)
                sources[name] = runtime.digest(path)
            metadata = 'Metadata-Version: 2.1\nName: kiara-shared\nVersion: 0.1.0\n'
            (packages / distribution).mkdir()
            (packages / distribution / 'METADATA').write_text(metadata, encoding='utf-8', newline='\n')
            archive.writestr(distribution + '/METADATA', metadata)
        wheel_sha = runtime.digest(wheel)
        (packages / distribution / 'direct_url.json').write_text(json.dumps({'archive_info': {'hashes': {'sha256': wheel_sha}}}))
        description = self.root / runtime.WHEEL_MANIFEST
        description.write_text(json.dumps({'format': 1, 'source_files': sources,
            'artifact': {'name': wheel.name, 'bytes': wheel.stat().st_size, 'sha256': wheel_sha}}))
        self.manifest['shared_wheel'] = {runtime.WHEEL_MANIFEST: runtime.digest(description),
                                          runtime.WHEELS + wheel.name: wheel_sha}
        self.manifest_file.write_text(json.dumps(self.manifest))
        self.data = self.base / 'data'
        self.data.mkdir()
        (self.data / 'project-service.json').write_text(json.dumps({'python': str(python)}))
        cache = Path(py_compile.compile(str(packages / 'kiara_shared/__init__.py'), doraise=True))
        server_cache = Path(py_compile.compile(str(self.root / 'lanceur/app.py'), doraise=True))
        env = {'KIARA_RUNTIME_PYTHON': str(python), 'KIARA_PROJECT_PYTHON': str(python), 'PYTHONPATH': ''}
        with patch.dict(os.environ, env):
            receipt = runtime.attest(self.root, self.manifest_file, self.data)
            proof = self.base / 'surface.json'
            recipe = [str(python), '-I', '-c', 'import pathlib,sys;pathlib.Path(sys.argv[1]).write_text(sys.argv[2])',
                      str(proof), json.dumps({'version': '4.0.54', 'surface': 'web'})]
            runtime.qualify(self.root, self.manifest_file, self.data, proof, recipe)
            self.assertEqual(receipt, runtime.attest(self.root, self.manifest_file, self.data, [proof]))
            with self.assertRaisesRegex(ValueError, 'nouveau fichier'):
                runtime.qualify(self.root, self.manifest_file, self.data, proof, recipe)
            self.manifest_file.write_text(json.dumps({**self.manifest, 'build': 'autre'}))
            with self.assertRaisesRegex(ValueError, 'preuve'):
                runtime.attest(self.root, self.manifest_file, self.data, [proof])
            original_server_cache = server_cache.read_bytes()
            server_cache.write_bytes(original_server_cache[:16] + b'cache invalide')
            with self.assertRaises(subprocess.CalledProcessError):
                runtime.attest(self.root, self.manifest_file, self.data)
            server_cache.write_bytes(original_server_cache)
            original = cache.read_bytes()
            cache.write_bytes(original[:16] + b'cache invalide')
            with self.assertRaises(subprocess.CalledProcessError):
                runtime.attest(self.root, self.manifest_file, self.data)
            cache.write_bytes(original)
            (packages / 'kiara_shared/agent_auth.py').write_bytes(b'# autre')
            with self.assertRaises(subprocess.CalledProcessError):
                runtime.attest(self.root, self.manifest_file, self.data)
            with wheel.open('ab') as stream:
                stream.write(b'autre')
            with self.assertRaisesRegex(ValueError, 'wheel différent'):
                runtime.attest(self.root, self.manifest_file, self.data)


if __name__ == '__main__':
    unittest.main()
