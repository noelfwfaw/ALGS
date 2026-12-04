"""Offline regressions for deployment, asset generation and localization."""

import contextlib
import io
import json
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import inflection
import yaml

from algs import AlGS

from deploy.Windows.config import ConfigModel as WindowsDeployConfig
from deploy.Windows.pip import PipManager as WindowsPipManager
from deploy.config import ConfigModel as DeployConfig
from deploy.pip import PipManager
from dev_tools import check_fork_integrity, spec_build
from dev_tools.button_extract import ModuleExtractor
from module.config.config_manual import ManualConfig


ROOT = Path(__file__).resolve().parents[1]


class AuditRegressionTest(unittest.TestCase):
    def test_game_tasks_have_entry_points_and_one_launch_mode(self):
        groups = yaml.safe_load((ROOT / 'module/config/argument/task.yaml').read_text('utf-8'))
        scheduled, tools = [], []
        for group in groups.values():
            for name, args in group['tasks'].items():
                if name == 'Alas':  # Framework settings page.
                    continue
                with self.subTest(task=name):
                    self.assertTrue(callable(getattr(AlGS, inflection.underscore(name), None)))
                (scheduled if 'Scheduler' in args else tools).append(name)

        priority = [name.strip() for name in ManualConfig.SCHEDULER_PRIORITY.split('>')]
        self.assertCountEqual(scheduled, priority)
        self.assertCountEqual(tools, ManualConfig.TOOL_TASKS.split())
        self.assertEqual(len(set(scheduled + tools)), len(scheduled) + len(tools))

    def test_spec_generator_keeps_registered_task_package_and_launch_mode(self):
        for game, name, folder in (
            ('chaoszero', 'ChaoszeroRogue', 'rogue'),
            ('starsavior', 'Starsavior2', 'reroll'),
        ):
            with self.subTest(task=name):
                expected = ROOT / 'module' / game / folder / 'task.py'
                self.assertEqual(Path(spec_build.task_source_path(str(ROOT), game, name)), expected)
                self.assertTrue(expected.is_file())

        with TemporaryDirectory() as scratch:
            for path in ('algs.py', 'module/config/config_manual.py', 'module/config/argument/task.yaml'):
                target = Path(scratch) / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / path).read_bytes())
            manual = Path(scratch) / 'module/config/config_manual.py'
            before = manual.read_bytes()
            spec_build.add_entry({'game': 'chaoszero', 'task': 'ChaoszeroRogue'}, scratch)
            spec_build.add_entry({'game': 'starsavior', 'task': 'Starsavior2'}, scratch)
            self.assertEqual(manual.read_bytes(), before)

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

    def test_archived_tasks_are_hidden_from_menu_and_scheduler_but_preserved(self):
        from module.config.config import AlasConfig

        archived = set(ManualConfig.ARCHIVED_TASKS.split())
        self.assertIn('Hazeworldevent', archived)

        groups = yaml.safe_load((ROOT / 'module/config/argument/task.yaml').read_text('utf-8'))
        registered = {
            name
            for group in groups.values()
            for name in group['tasks']
        }
        menu = json.loads((ROOT / 'module/config/argument/menu.json').read_text('utf-8'))
        visible = {
            task
            for group in menu.values()
            for task in group.get('tasks', [])
        }
        args = json.loads((ROOT / 'module/config/argument/args.json').read_text('utf-8'))
        zh_tasks = json.loads((ROOT / 'module/config/i18n/zh-CN.json').read_text('utf-8')).get('Task', {})

        for task in archived:
            with self.subTest(archived_task=task):
                self.assertIn(task, registered)
                self.assertIn(task, args)
                self.assertTrue(callable(getattr(AlGS, inflection.underscore(task), None)))
                self.assertIn(task, zh_tasks)
                self.assertNotIn(task, visible)

        config = AlasConfig.__new__(AlasConfig)
        config.data = {
            'Hazeworldevent': {
                'Scheduler': {
                    'Enable': True,
                    'Command': 'Hazeworldevent',
                    'NextRun': datetime(2020, 1, 1, 0, 0),
                },
            },
            'HazeworldMail': {
                'Scheduler': {
                    'Enable': True,
                    'Command': 'HazeworldMail',
                    'NextRun': datetime(2020, 1, 1, 0, 0),
                },
            },
        }
        old_hoarding = AlasConfig.is_hoarding_task
        AlasConfig.is_hoarding_task = False
        try:
            config.get_next_task()
        finally:
            AlasConfig.is_hoarding_task = old_hoarding

        self.assertEqual([f.command for f in config.pending_task], ['HazeworldMail'])
        self.assertEqual(config.waiting_task, [])
