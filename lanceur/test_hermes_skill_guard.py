"""Verify the Kiara policy installed in the native Hermes gateway."""

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from hermes_service import GATEWAY_BOOTSTRAP
from hermes_skill_guard import PATCH_SOURCE


class SkillGuardTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path('skill-fixture')
        self.verdict = object()
        self.manager = SimpleNamespace(
            scan_skill=Mock(return_value=self.verdict),
            should_allow_install=Mock(return_value=(True, 'ok')),
            format_scan_report=Mock(return_value='rapport fictif'),
        )
        tools = ModuleType('tools')
        tools.skill_manager_tool = self.manager
        namespace = {}
        exec(PATCH_SOURCE, namespace)
        with patch.dict(sys.modules, {'tools': tools}):
            namespace['_fred_install_skill_guard']()

    def test_allowed_skill_runs_native_scan_and_keeps_native_policy(self):
        self.assertIsNone(self.manager._security_scan_skill(self.directory))
        self.manager.scan_skill.assert_called_once_with(self.directory, source='agent-created')
        self.manager.should_allow_install.assert_called_once_with(self.verdict)

    def test_refused_or_unconfirmed_skill_keeps_native_diagnostic(self):
        for allowed in (False, None):
            with self.subTest(allowed=allowed):
                self.manager.should_allow_install.return_value = (allowed, 'refus fictif')
                message = self.manager._security_scan_skill(self.directory)
                self.assertIn('refus fictif', message)
                self.assertIn('rapport fictif', message)

    def test_unavailable_scanner_refuses_write_without_exposing_exception(self):
        self.manager.scan_skill.side_effect = OSError('détail privé fictif')
        with self.assertLogs('kiara.hermes.skills', level='WARNING') as diagnostics:
            message = self.manager._security_scan_skill(self.directory)
        self.assertIn('Modification de la skill refusée', message)
        self.assertNotIn('détail privé fictif', message + '\n'.join(diagnostics.output))
        self.manager.should_allow_install.assert_not_called()

    def test_gateway_installs_skill_guard_before_native_startup(self):
        compile(GATEWAY_BOOTSTRAP, '<passerelle Hermes>', 'exec')
        self.assertLess(GATEWAY_BOOTSTRAP.index('\n_fred_install_skill_guard()'),
                        GATEWAY_BOOTSTRAP.index('\nrunpy.run_module('))
