"""Offline regressions for deployment, asset generation and localization."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from deploy.Windows.config import ConfigModel as WindowsDeployConfig
from deploy.Windows.pip import PipManager as WindowsPipManager
from deploy.config import ConfigModel as DeployConfig
from deploy.pip import PipManager
from dev_tools import check_fork_integrity
from dev_tools.button_extract import ModuleExtractor


ROOT = Path(__file__).resolve().parents[1]


class AuditRegressionTest(unittest.TestCase):
    def test_git_default_and_pip_https_verification_are_independent(self):
        self.assertTrue(DeployConfig.SSLVerify)
        self.assertTrue(WindowsDeployConfig.SSLVerify)
        for path in (ROOT / 'config').glob('deploy.template*.yaml'):
            with self.subTest(template=path.name):
                self.assertIn('SSLVerify: true', path.read_text(encoding='utf-8'))

        for manager in (PipManager, WindowsPipManager):
            for mirror in (None, 'https://mirror.example/simple'):
                with self.subTest(manager=manager, mirror=mirror):
                    deploy = Mock(InstallDependencies=True, set_dependency_to_install=['dummy'],
                                  SSLVerify=False, PypiMirror=mirror)
                    manager.pip_install(deploy)
                    command = deploy.execute.call_args[0][0]
                    self.assertIn('install -r', command)
                    self.assertNotIn('--trusted-host', command)

    def test_fork_check_ignores_multiline_configuration_and_redacts_serial(self):
        config = SimpleNamespace(Emulator_Serial='localhost:5555',
                                 Error_OnePushConfig='provider: custom\nurl: private')
        output = io.StringIO()
        with patch.object(check_fork_integrity, 'AlasConfig', return_value=config), contextlib.redirect_stdout(output):
            self.assertEqual(check_fork_integrity.check_config_values(), 0)
            config.Emulator_Serial = '\x08private:5555'
            self.assertEqual(check_fork_integrity.check_config_values(), 1)
        self.assertIn('Emulator_Serial', output.getvalue())
        self.assertNotIn('private', output.getvalue())

    def test_legacy_asset_calibration_is_emitted_once(self):
        module = ModuleExtractor('starsavior')
        with patch('dev_tools.button_extract.os.listdir', return_value=['E_207_1.png', 'test.png']), \
                patch('dev_tools.button_extract.ImageExtractor') as extract:
            extract.return_value.expression = 'TEST = Button(...)'
            content = '\n'.join(module.expression)
        extract.assert_called_once_with(module='starsavior', file='test.png')
        self.assertIn('from module.starsavior.asset_overrides import (', content)
        self.assertEqual(content.count('E_207_1'), 1)

    def test_locales_do_not_expose_generated_key_paths(self):
        for path in sorted((ROOT / 'module/config/i18n').glob('*.json')):
            text = json.loads(path.read_text(encoding='utf-8'))
            placeholders = [
                f'{group}.{entry}.{field}'
                for group, entries in text.items() if isinstance(entries, dict)
                for entry, fields in entries.items() if isinstance(fields, dict)
                for field, value in fields.items() if value == f'{group}.{entry}.{field}'
            ]
            with self.subTest(language=path.stem):
                self.assertEqual(placeholders, [])
