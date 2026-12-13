"""Component boundaries and stale-artifact refusal in deployment evidence."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'maintenance'))
import build_manifest
from build_manifest import source_names
from deployment_manifest import generate,REQUIRED_CHECKS,WINDOWS_CHECKS


class DeliveryContractsTests(unittest.TestCase):
    def test_server_package_uses_only_the_integrated_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            dist = Path(folder)
            assets = dist / 'assets'
            assets.mkdir()
            for name in ('index.html', 'assets/index.js', 'assets/index.css'):
                (dist / name).write_text('fixture', encoding='utf-8')
            server = set(source_names('server', dist))
        self.assertIn('Start-Interface-Qwen.ps1', server)
        self.assertIn('Install-EG2.ps1', server)
        self.assertIn('maintenance/prepare_eg2_gpu.py', server)
        self.assertIn('maintenance/Resolve-Python.ps1', server)
        self.assertIn('lanceur/agent_service.py', server)
        self.assertIn('lanceur/base-strata.json', server)
        self.assertIn('lanceur/strata_engine.py', server)
        self.assertIn('dependances/strata-recovery.json', server)
        self.assertIn('agent/scripts/agent_backup.py', server)
        self.assertNotIn('agent/scripts/agent_runtime.py', server)
        self.assertNotIn('agent/backend/app/static/index.html', server)

    def test_server_package_excludes_a_tracked_runtime_selector(self):
        selectors = ('lanceur/launcher-runtime.json', 'lanceur/strata-http-runtime.json')
        launcher = 'Start-Interface-Qwen.ps1'
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dist = root / 'frontend'
            sources = (*selectors, launcher, *build_manifest.WEB_CONVERSATION_SOURCES,
                       'frontend/index.html', 'frontend/assets/index.js', 'frontend/assets/index.css')
            for name in sources:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture', encoding='utf-8')
            listed = '\0'.join((*selectors, launcher))
            with patch.object(build_manifest, 'ROOT', root), patch.object(build_manifest, 'command', return_value=listed):
                server = set(source_names('server', dist))
        self.assertIn(launcher, server)
        self.assertTrue(set(selectors).isdisjoint(server))

    def test_component_source_lists_do_not_inherit_server_implementation(self):
        windows=list(source_names('windows'));android=list(source_names('android'))
        self.assertTrue(windows);self.assertTrue(android)
        self.assertFalse(any(name.startswith('lanceur/') for name in windows+android))
        self.assertIn('shared/kiara_shared/version.py',windows)
        self.assertIn('agent/extensions/thunderbird-agent/manifest.json',windows)
        self.assertNotIn('agent/extensions/thunderbird-agent/core.test.cjs',windows)
        self.assertFalse(any(name.startswith('client-qwen/') and name.endswith('.py') for name in android))

    def test_android_manifest_records_gradle_locks_and_native_build_sources(self):
        android = set(source_names('android'))
        for path in (
            'client-android/buildscript-gradle.lockfile', 'client-android/app/gradle.lockfile',
            'client-voice/CMakeLists.txt', 'client-voice/WhisperSource.cmake',
            'client-voice/fred_voice.cpp', 'client-voice/fred_voice_jni.cpp',
            'client-voice/fred_voice.h', 'client-voice/model.json',
            'client-qwen/android-outils/Environnement-Android.ps1', 'client-qwen/wireguard-toolchain.json',
            'client-qwen/wireguard-bridge/bind_loopback.go', 'client-qwen/wireguard-bridge/main.go',
            'client-qwen/wireguard-bridge/go.mod', 'client-qwen/wireguard-bridge/go.sum',
        ):
            with self.subTest(path=path):
                self.assertIn(path, android)
        self.assertNotIn('client-voice/max_worker.py', android)
        self.assertNotIn('client-voice/fred_aec.cpp', android)
        self.assertFalse(any(path.endswith('.so') for path in android))

    def test_manifest_rejects_replaced_artifact(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder);binary=directory/'client.exe';binary.write_bytes(b'new')
            manifest=directory/'build-manifest.json'
            manifest.write_text(json.dumps({'version':2,'component':'windows','source_commit':'a'*40,
                'source_files':{},'artifact':{'name':binary.name,'bytes':3,'sha256':hashlib.sha256(b'old').hexdigest()}}))
            validation=directory/'validation.json';validation.write_text(json.dumps({'passed':True,
                'results':[{'check':name,'passed':True} for name in REQUIRED_CHECKS]}))
            with self.assertRaisesRegex(ValueError,'Artifact no longer matches'):generate([manifest],validation)

    def test_windows_deployment_requires_both_components_and_windows_ui_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            manifests=[]
            for component in ('server', 'windows'):
                binary=directory/component
                binary.write_bytes(b'fixture')
                manifest=directory/f'{component}.json'
                manifest.write_text(json.dumps({'version':2,'component':component,'source_commit':'a'*40,
                    'source_files':{},'artifact':{'name':binary.name,'bytes':7,'sha256':hashlib.sha256(b'fixture').hexdigest()}}))
                manifests.append(manifest)
            validation=directory/'validation.json'
            def write_evidence(checks):
                validation.write_text(json.dumps({'passed':True,'results':[{'check':name,'passed':True} for name in checks]}))
            write_evidence(WINDOWS_CHECKS-{'ui-windows'})
            with self.assertRaisesRegex(ValueError,'ui-windows'):
                generate(manifests,validation,scope='windows')
            write_evidence(WINDOWS_CHECKS)
            self.assertEqual(generate(manifests,validation,scope='windows')['scope'],'windows')
            with self.assertRaisesRegex(ValueError,'requires the server and Windows manifests'):
                generate(manifests[1:],validation,scope='windows')
            with self.assertRaisesRegex(ValueError,'android-lint'):
                generate(manifests,validation)


if __name__=='__main__':unittest.main()
