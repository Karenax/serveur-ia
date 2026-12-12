import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from maintenance.production import launcher_network_compat as compat
from maintenance.production.prepare_launcher_data import private_directory


class LauncherNetworkTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name)
        self.versions = root / "versions"
        self.old = root / "ancien" / "lanceur"
        self.new = root / "nouveau" / "donnees-lanceur"
        self.new.parent.mkdir()
        contents = {name: name.encode() for name in (*compat.HASHES, *compat.MODULES)}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
        for version in compat.VERSIONS:
            for name, data in contents.items():
                file = self.versions / version / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
        for name in compat.HASHES:
            file = self.old.parent / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(contents[name])
        self.enterContext(patch.object(compat, "HASHES", {n: hashes[n] for n in compat.HASHES}))
        self.enterContext(patch.object(compat, "MODULES", {n: hashes[n] for n in compat.MODULES}))

    def test_prepare_online_bridge_then_offline_helpers_in_a_new_data_root(self):
        args = (self.versions, self.old, self.new)
        original = (self.old.parent / compat.FIREWALL).read_bytes()
        plan = compat.verify(*args)
        staging = self.new.parent.parent / "aménagement"
        compat.stage(plan, staging)
        self.assertEqual(len([p for p in staging.rglob("*") if p.is_file()]), 3)
        with self.assertRaises(ValueError):
            compat.verify(*args, require_ready=True)
        compat.install(*args, part="pont")
        self.assertFalse(self.new.exists())
        self.assertTrue((self.new.parent / compat.BRIDGE).is_file())
        self.assertFalse((self.new.parent / compat.LEGACY_BRIDGE).exists())
        with self.assertRaisesRegex(ValueError, "nouvelle racine"):
            compat.install(*args, part="aides")
        private_directory(self.new)
        compat.install(*args, part="aides")
        compat.install(*args, part="pont")
        compat.install(*args, part="aides")
        self.assertTrue(all(f["presente"] for f in compat.verify(*args, require_ready=True)["fichiers"]))
        self.assertEqual((self.new / Path(compat.FIREWALL).name).read_bytes(), compat.ADAPTER.read_bytes())
        self.assertEqual((self.old.parent / compat.FIREWALL).read_bytes(), original)
        if os.name == "nt":
            subprocess.run(["icacls", str(self.new.parent / "client-qwen"), "/grant", "*S-1-5-32-545:(M)"],
                           capture_output=True, check=True)
        else:
            (self.new.parent / "client-qwen").chmod(0o777)
        with self.assertRaisesRegex(ValueError, "écriture"):
            compat.verify(*args, require_ready=True)

    def test_refuses_changed_release_conflicting_file_or_unqualified_dll(self):
        args = (self.versions, self.old, self.new)
        dll = self.old.parent / "client-qwen" / "wintun.dll"
        dll.write_bytes(b"fixture")
        with self.assertRaisesRegex(ValueError, "wintun.dll"):
            compat.verify(*args)
        dll.unlink()
        exe = self.new.parent / compat.BRIDGE
        exe.parent.mkdir()
        exe.write_bytes(b"conserver")
        with self.assertRaisesRegex(ValueError, "Empreinte"):
            compat.install(*args, part="pont")
        self.assertEqual(exe.read_bytes(), b"conserver")
        exe.unlink()
        (self.versions / "4.0.52" / compat.BRIDGE).write_bytes(b"modifie")
        with self.assertRaisesRegex(ValueError, "4.0.52"):
            compat.verify(*args)

    def test_isolated_cli_reaches_release_verification_outside_repository(self):
        # This fixture deliberately has synthetic release hashes. The CLI must
        # resolve its local migration module before checking those releases.
        completed = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(compat.__file__).resolve()), str(self.versions),
             str(self.old), str(self.new), "--installer", "pont"],
            cwd=self.new.parent, capture_output=True, timeout=30)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(b"4.0.52", completed.stderr)
        self.assertNotIn(b"ModuleNotFoundError", completed.stderr)

    @unittest.skipUnless(os.name == "nt", "PowerShell Windows")
    def test_firewall_resolver_accepts_only_distributed_paths_without_touching_firewall(self):
        # Execute only the validation function, never the firewall/elevation code.
        wrong = self.old / "wireguard-bridge-4039.exe"
        wrong.touch()
        incorrect_name = self.old.parent / "client-qwen" / "other.exe"
        incorrect_name.touch()
        script = """
$ErrorActionPreference='Stop'
$tokens=$null; $errors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile($env:KIARA_TEST_FIXTURE_HELPER,[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw 'Syntaxe PowerShell invalide.' }
$resolver=$ast.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and
                      $n.Name -eq 'Resolve-KiaraWireGuardProgram'},$true)
. ([scriptblock]::Create($resolver.Extent.Text))
$homeDir=$env:KIARA_TEST_FIXTURE_ROOT
$dist=Join-Path (Split-Path -Parent $homeDir) 'client-qwen'
foreach ($name in @('wireguard-bridge.exe','wireguard-bridge-4039.exe')) {
    $path=Join-Path $dist $name
    if ((Resolve-KiaraWireGuardProgram $path $homeDir) -ne $path) { throw 'Chemin distribué refusé.' }
}
foreach ($wrong in @((Join-Path $homeDir 'wireguard-bridge-4039.exe'), (Join-Path $dist 'other.exe'))) {
    $denied=$false
    try { Resolve-KiaraWireGuardProgram $wrong $homeDir } catch { $denied=$true }
    if (!$denied) { throw 'Programme hors distribution accepté.' }
}
"""
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       env={**os.environ, "KIARA_TEST_FIXTURE_HELPER": str(compat.ADAPTER),
                            "KIARA_TEST_FIXTURE_ROOT": str(self.old)}, capture_output=True, check=True, timeout=30)
