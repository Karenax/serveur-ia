"""Verify the runtime helper and its data exchange without changing Windows networking."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Only load these four file/argument functions. The privileged script body never runs.
RETURN_RESULT = r"""
$ErrorActionPreference = 'Stop'
$file = $env:KIARA_TEST_LAN_HELPER
$tokens = $errors = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($file, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw $errors[0] }
$names = 'Get-LanResultPath','Read-LanRequest','Save-Result','Get-LanElevationArguments'
foreach ($name in $names) {
    $definition = $ast.Find({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name}, $false)
    . ([ScriptBlock]::Create($definition.Extent.Text))
}
$RequestId = $env:KIARA_TEST_LAN_REQUEST
$Action = 'Couper'
$DataDirectory = $env:KIARA_TEST_LAN_DATA
$taskResult = Get-LanResultPath $DataDirectory
$forward = Get-LanElevationArguments $file $taskResult
foreach ($pair in @(@('-File',('"'+$file+'"')), @('-DataDirectory',('"'+$DataDirectory+'"')), @('-RequestId',$RequestId), @('-Action',$Action))) {
    $index = [Array]::IndexOf($forward, $pair[0])
    if ($index -lt 0 -or $forward[$index + 1] -cne $pair[1]) { throw "Parametre perdu: $($pair[0])" }
}
Save-Result $env:KIARA_TEST_LAN_STATE 'Retour du dossier actif.'
"""


@unittest.skipUnless(os.name == 'nt', 'Aide LAN Windows')
class LocalNetworkPathsTests(unittest.TestCase):
    def test_configured_production_and_default_development_receive_their_own_result(self):
        source = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            runtime = root / 'version fictive' / 'lanceur'
            runtime.mkdir(parents=True)
            for name in ('core.py', 'local_network.py', 'Configurer-Reseau-Kiara.ps1'):
                shutil.copyfile(source / name, runtime / name)
            development = runtime.parent / '.kiara-dev' / 'lanceur'
            production = root / 'production configurée' / 'données'
            for configured, expected, outcome in ((False, development, 'done'), (True, production, 'failed')):
                with self.subTest(configured=configured), patch.dict(os.environ):
                    if configured:
                        os.environ['KIARA_DATA_DIR'] = str(production)
                    else:
                        os.environ.pop('KIARA_DATA_DIR', None)
                    core = load_module('core', runtime / 'core.py')
                    with patch.dict(sys.modules, {'core': core}):
                        lan = load_module('isolated_local_network', runtime / 'local_network.py')
                    network = lan.LocalNetwork(lambda: (8080, 'qwen-test', ''))
                    self.assertEqual(network.home, expected)
                    current = {'mapping': True, 'listening': True, 'firewall': True, 'conflict': False}
                    with patch.object(lan, 'system_state', return_value=current), patch.object(lan, 'health', return_value={}):
                        with patch.object(lan.subprocess, 'Popen') as launch:
                            launch.return_value.poll.return_value = None
                            network.configure(False)
                            command = launch.call_args.args[0]
                        helper = Path(command[command.index('-File') + 1])
                        request = command[command.index('-RequestId') + 1]
                        data = command[command.index('-DataDirectory') + 1]
                        self.assertEqual(helper, runtime / 'Configurer-Reseau-Kiara.ps1')
                        self.assertEqual(Path(data), expected)
                        self.assertEqual(command[command.index('-Action') + 1], 'Couper')
                        self.assertEqual(core.read_json(network.result_path)['request_id'], request)
                        self.assertTrue(network.status()['pending'])
                        process = subprocess.run(
                            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', RETURN_RESULT],
                            env={**os.environ, 'KIARA_TEST_LAN_HELPER': str(helper), 'KIARA_TEST_LAN_DATA': data,
                                 'KIARA_TEST_LAN_REQUEST': request, 'KIARA_TEST_LAN_STATE': outcome},
                            capture_output=True, timeout=20,
                        )
                        self.assertEqual(process.returncode, 0, process.stderr.decode(errors='replace'))
                        self.assertEqual(core.read_json(network.result_path)['state'], outcome)
                        current['mapping'] = current['firewall'] = outcome != 'done'
                        # A fresh launcher must pick up the persisted response for this profile.
                        status = lan.LocalNetwork(network.backend).status()
                        self.assertFalse(status['pending'])
                        if outcome == 'done':
                            self.assertEqual(status['state'], 'disabled')
                        else:
                            self.assertEqual(status['error'], 'Retour du dossier actif.')
            development_result = development / 'qwen-lan-action.json'
            self.assertTrue(development_result.is_file())
            self.assertEqual(json.loads(development_result.read_text(encoding='utf-8-sig'))['state'], 'done')
            self.assertFalse((runtime / 'qwen-lan-action.json').exists())
