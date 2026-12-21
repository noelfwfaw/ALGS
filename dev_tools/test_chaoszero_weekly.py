"""Offline tests for the Chaos Zero weekly Challenge task (模擬 → 戰鬥訓練 → 挑戰)."""

import datetime
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

FIXTURE_DIR = 'dev_tools/fixtures/chaoszero/weekly'
SHOT_DIR = 'screenshots/chaoszero'


def _frame_with(filename, area):
    """Put one cropped fixture back at its original coordinates on a blank frame."""
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    patch_image = load_image(os.path.join(FIXTURE_DIR, filename))
    x1, y1, x2, y2 = area
    canvas[y1:y2, x1:x2] = patch_image
    return canvas


def _new_task():
    from module.chaoszero.weekly import ChaoszeroWeekly

    task = ChaoszeroWeekly.__new__(ChaoszeroWeekly)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.device.screenshot = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.device.adb_shell = Mock()
    task.interval_timer = {}
    task.config = SimpleNamespace(
        ChaoszeroWeekly_Dungeon='嚎叫浪子',
        ChaoszeroWeekly_Difficulty=10,
        task_delay=Mock(),
    )
    return task


class ChaoszeroWeeklyConfigTests(unittest.TestCase):
    def test_task_registered_in_config_menu_and_scheduler(self):
        args = json.loads(Path('module/config/argument/args.json').read_text(encoding='utf-8'))
        self.assertIn('ChaoszeroWeekly', args)
        group = args['ChaoszeroWeekly']['ChaoszeroWeekly']
        self.assertEqual(set(group), {'Dungeon', 'Difficulty'})
        self.assertEqual(group['Dungeon'], {
            'type': 'select',
            'value': '嚎叫浪子',
            'option': ['嚎叫浪子', '面對的恐懼'],
        })
        self.assertEqual(group['Difficulty'], {
            'type': 'select',
            'value': 10,
            'option': [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        })
        self.assertEqual(args['ChaoszeroWeekly']['Scheduler']['Command']['value'], 'ChaoszeroWeekly')

        task_yaml = Path('module/config/argument/task.yaml').read_text(encoding='utf-8')
        self.assertIn('ChaoszeroWeekly:\n      - Scheduler\n      - ChaoszeroWeekly', task_yaml)

        from module.config.config_manual import ManualConfig
        self.assertIn('ChaoszeroWeekly', ManualConfig.SCHEDULER_PRIORITY)

        algs_source = Path('algs.py').read_text(encoding='utf-8')
        self.assertIn('def chaoszero_weekly(self):', algs_source)

    def test_i18n_entries_exist_in_all_languages(self):
        for lang in ('zh-CN', 'zh-TW', 'en-US', 'ja-JP'):
            data = json.loads(Path(f'module/config/i18n/{lang}.json').read_text(encoding='utf-8'))
            self.assertIn('ChaoszeroWeekly', data['Task'], lang)
            self.assertTrue(data['Task']['ChaoszeroWeekly']['name'], lang)
            self.assertTrue(data['Task']['ChaoszeroWeekly']['help'], lang)
            group = data['ChaoszeroWeekly']
            self.assertEqual(set(group), {'_info', 'Dungeon', 'Difficulty'}, lang)
            self.assertEqual(group['Dungeon']['嚎叫浪子'], '嚎叫浪子', lang)
            self.assertEqual(group['Dungeon']['面對的恐懼'], '面對的恐懼', lang)
            self.assertIn('10', group['Difficulty'], lang)


class ChaoszeroWeeklyReadTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')

    def test_parse_fraction(self):
        from module.chaoszero.weekly import ChaoszeroWeekly

        self.assertEqual(ChaoszeroWeekly.weekly_parse_fraction('3/3'), (3, 3))
        self.assertEqual(ChaoszeroWeekly.weekly_parse_fraction('2/3'), (2, 3))
        self.assertEqual(ChaoszeroWeekly.weekly_parse_fraction('0/3'), (0, 3))
        self.assertEqual(ChaoszeroWeekly.weekly_parse_fraction(' 3 / 3 '), (3, 3))
        self.assertIsNone(ChaoszeroWeekly.weekly_parse_fraction('33'))
        self.assertIsNone(ChaoszeroWeekly.weekly_parse_fraction('4/3'))
        self.assertIsNone(ChaoszeroWeekly.weekly_parse_fraction(''))

    def test_tab_badge_requires_white_pill_and_reads_attempts(self):
        from module.chaoszero.weekly import WEEKLY_TAB_PILL

        task = _new_task()
        task.device.image = _frame_with('tab_badge_3_3.png', WEEKLY_TAB_PILL)
        self.assertTrue(task.weekly_tab_selected())
        self.assertEqual(task.weekly_read_tab_attempts(), (3, 3))

        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertFalse(task.weekly_tab_selected())
        self.assertIsNone(task.weekly_read_tab_attempts())

    def test_team_attempts_and_dungeon_name_ocr(self):
        from module.chaoszero.weekly import WEEKLY_ATTEMPTS_AREA, WEEKLY_TEAM_NAME_AREA

        task = _new_task()
        task.device.image = _frame_with('attempts_3_3.png', WEEKLY_ATTEMPTS_AREA)
        self.assertEqual(task.weekly_read_team_attempts(), (3, 3))
        task.device.image = _frame_with('attempts_2_3.png', WEEKLY_ATTEMPTS_AREA)
        self.assertEqual(task.weekly_read_team_attempts(), (2, 3))

        task.device.image = _frame_with('name_haojiao.png', WEEKLY_TEAM_NAME_AREA)
        self.assertEqual(task.weekly_read_team_dungeon(), '嚎叫浪子')
        task.device.image = _frame_with('name_miandui.png', WEEKLY_TEAM_NAME_AREA)
        self.assertEqual(task.weekly_read_team_dungeon(), '面對的恐懼')

    def test_difficulty_ocr_reads_10_and_6_and_rejects_blank(self):
        task = _new_task()
        task.device.image = _frame_with('diff_10.png', (1030, 170, 1100, 245))
        self.assertEqual(task.weekly_selected_difficulty(), 10)
        task.device.image = _frame_with('diff_6.png', (1030, 170, 1100, 245))
        self.assertEqual(task.weekly_selected_difficulty(), 6)
        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.assertIsNone(task.weekly_selected_difficulty())

    def test_countdown_ocr(self):
        from module.chaoszero.weekly import WEEKLY_COUNTDOWN_AREA

        task = _new_task()
        task.device.image = _frame_with('countdown_6d5h.png', WEEKLY_COUNTDOWN_AREA)
        self.assertEqual(task.weekly_read_countdown(),
                         datetime.timedelta(days=6, hours=5))

    def test_reset_target_uses_countdown_or_monday_fallback(self):
        task = _new_task()
        now = datetime.datetime(2026, 12, 21, 20, 2, 28)
        task.weekly_read_countdown = Mock(return_value=datetime.timedelta(days=6, hours=5))
        self.assertEqual(task.weekly_reset_target(now=now),
                         now + datetime.timedelta(days=6, hours=6, minutes=5))

        task.weekly_read_countdown = Mock(return_value=None)
        self.assertEqual(task.weekly_reset_target(now=now),
                         datetime.datetime(2026, 12, 28, 5, 0))
        # Sunday evening -> next Monday 05:00.
        self.assertEqual(task.weekly_reset_target(now=datetime.datetime(2026, 12, 27, 23, 0)),
                         datetime.datetime(2026, 12, 28, 5, 0))
        # Monday after 05:00 -> a full week later.
        self.assertEqual(task.weekly_reset_target(now=datetime.datetime(2026, 12, 21, 6, 0)),
                         datetime.datetime(2026, 12, 28, 5, 0))


class ChaoszeroWeeklyActionTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')

    def test_set_difficulty_clamps_click_step_and_rechecks(self):
        from module.chaoszero import weekly

        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_still = Mock(return_value=True)
        task.tap_point = Mock()
        task.weekly_selected_difficulty = Mock(side_effect=[10, 7, 6])
        with patch.object(weekly, 'WEEKLY_DIFFICULTY_PRESS', 0):
            self.assertTrue(task.weekly_set_difficulty(6))
        self.assertEqual(task.tap_point.call_args_list, [
            call(878, 207, name='CHAOSZERO_WEEKLY_DIFFICULTY_6'),
            call(1002, 207, name='CHAOSZERO_WEEKLY_DIFFICULTY_6'),
        ])

    def test_set_difficulty_returns_immediately_when_already_selected(self):
        task = _new_task()
        task.ui_additional = Mock(return_value=False)
        task.wait_until_still = Mock(return_value=True)
        task.tap_point = Mock()
        task.weekly_selected_difficulty = Mock(return_value=10)
        self.assertTrue(task.weekly_set_difficulty(10))
        task.tap_point.assert_not_called()

    def test_run_with_zero_attempts_schedules_next_week_without_entering(self):
        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 5)
        task.ui_page_appear = Mock(return_value=True)
        task.sim_open = Mock(return_value=True)
        task.sim_quit = Mock()
        task.weekly_switch_challenge = Mock(return_value=(0, 3))
        task.weekly_reset_target = Mock(return_value=reset_at)
        task.weekly_enter_dungeon = Mock()
        task.weekly_configure = Mock()
        task.sim_fight_once = Mock()
        task.run()
        task.weekly_enter_dungeon.assert_not_called()
        task.sim_fight_once.assert_not_called()
        task.config.task_delay.assert_called_once_with(target=reset_at)
        task.sim_quit.assert_called_once_with()

    def test_run_uses_all_three_attempts_then_schedules_next_week(self):
        task = _new_task()
        reset_at = datetime.datetime(2026, 12, 28, 2, 5)
        task.ui_page_appear = Mock(return_value=True)
        task.sim_open = Mock(return_value=True)
        task.sim_quit = Mock()
        task.weekly_switch_challenge = Mock(return_value=(3, 3))
        task.weekly_reset_target = Mock(return_value=reset_at)
        task.weekly_enter_dungeon = Mock(return_value=True)
        task.weekly_configure = Mock(return_value=True)
        task.weekly_read_team_attempts = Mock(side_effect=[
            (3, 3), (2, 3), (1, 3), (0, 3), (0, 3),
        ])
        task.sim_fight_once = Mock(return_value=True)
        task.run()
        self.assertEqual(task.sim_fight_once.call_count, 3)
        task.config.task_delay.assert_called_once_with(target=reset_at)
        task.sim_quit.assert_called_once_with()

    def test_run_difficulty_not_confirmed_skips_battle(self):
        task = _new_task()
        task.ui_page_appear = Mock(return_value=True)
        task.sim_open = Mock(return_value=True)
        task.sim_quit = Mock()
        task.weekly_switch_challenge = Mock(return_value=(2, 3))
        task.weekly_reset_target = Mock(return_value=datetime.datetime(2026, 12, 28, 2, 5))
        task.weekly_enter_dungeon = Mock(return_value=True)
        task.weekly_configure = Mock(return_value=False)
        task.sim_fight_once = Mock()
        task.run()
        task.sim_fight_once.assert_not_called()
        task.config.task_delay.assert_called_once_with(minute=15)

    def test_run_unreadable_team_attempts_never_presses_enter(self):
        task = _new_task()
        task.ui_page_appear = Mock(return_value=True)
        task.sim_open = Mock(return_value=True)
        task.sim_quit = Mock()
        task.weekly_switch_challenge = Mock(return_value=(3, 3))
        task.weekly_reset_target = Mock(return_value=datetime.datetime(2026, 12, 28, 2, 5))
        task.weekly_enter_dungeon = Mock(return_value=True)
        task.weekly_configure = Mock(return_value=True)
        task.weekly_read_team_attempts = Mock(return_value=None)
        task.sim_fight_once = Mock()
        task.run()
        task.sim_fight_once.assert_not_called()
        task.config.task_delay.assert_called_once_with(minute=15)

    def test_run_stops_early_and_retries_when_battle_does_not_start(self):
        task = _new_task()
        task.ui_page_appear = Mock(return_value=True)
        task.sim_open = Mock(return_value=True)
        task.sim_quit = Mock()
        task.weekly_switch_challenge = Mock(return_value=(3, 3))
        task.weekly_reset_target = Mock(return_value=datetime.datetime(2026, 12, 28, 2, 5))
        task.weekly_enter_dungeon = Mock(return_value=True)
        task.weekly_configure = Mock(return_value=True)
        task.weekly_read_team_attempts = Mock(return_value=(3, 3))
        task.sim_fight_once = Mock(return_value=False)
        task.run()
        task.sim_fight_once.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(minute=15)


class ChaoszeroWeeklyScreenshotTests(unittest.TestCase):
    """Checks against the real 2026-12-21 screenshots (archived locally)."""

    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        for btn in (assets.SIM_PAGE, assets.TRAINING_TITLE, assets.TEAM_TITLE,
                    assets.TEAM_ENTER, assets.DIALOG_ENTER, assets.DIALOG_HIGHER_ENTER,
                    assets.RESULT_CONFIRM):
            self.addCleanup(btn.clear_offset)

    def _shot(self, name):
        path = os.path.join(SHOT_DIR, name)
        if not os.path.exists(path):
            self.skipTest(f'{path} not archived')
        return load_image(path)

    def test_page_assets_match_new_screenshots(self):
        from module.chaoszero import assets

        training = self._shot('training_challenge_20261221.png')
        self.assertTrue(assets.TRAINING_TITLE.match(training, offset=(20, 20)))
        self.assertFalse(assets.SIM_PAGE.match(training, offset=(20, 20)))
        self.assertFalse(assets.TEAM_TITLE.match(training, offset=(20, 20)))

        team = self._shot('team_miandui_d6_20261221.png')
        self.assertTrue(assets.TEAM_TITLE.match(team, offset=(20, 20)))
        self.assertTrue(assets.TEAM_ENTER.match(team, offset=(20, 20)))
        self.assertFalse(assets.DIALOG_ENTER.match(team, offset=(20, 20)))
        self.assertFalse(assets.DIALOG_HIGHER_ENTER.match(team, offset=(20, 20)))

        dialog = self._shot('team_confirm_dialog_20261221.png')
        self.assertTrue(assets.DIALOG_HIGHER_ENTER.match(dialog, offset=(20, 20)))
        # The old dialog asset sits ~60px lower and must not fire on this one.
        self.assertFalse(assets.DIALOG_ENTER.match(dialog, offset=(20, 20)))
        x1, y1, x2, y2 = assets.DIALOG_HIGHER_ENTER.button
        self.assertTrue(x1 >= 647 and x2 <= 1036 and y1 >= 510 and y2 <= 565)

        result = self._shot('result_20261221.png')
        self.assertTrue(assets.RESULT_CONFIRM.match(result, offset=(20, 20)))

    def test_fight_once_presses_the_higher_difficulty_dialog(self):
        task = _new_task()
        task.device.click = Mock()
        team = self._shot('team_miandui_d6_20261221.png')
        dialog = self._shot('team_confirm_dialog_20261221.png')
        result = self._shot('result_20261221.png')
        frames = [team, team, team, dialog, result, result, team, team, team, team]
        task.device.image = team
        task.device.screenshot = Mock(side_effect=lambda: setattr(
            task.device, 'image', frames.pop(0) if frames else team))
        self.assertTrue(task.sim_fight_once())
        from module.chaoszero import assets
        clicked = [c[0][0] for c in task.device.click.call_args_list]
        self.assertIn(assets.DIALOG_HIGHER_ENTER, clicked)
        self.assertIn(assets.TEAM_ENTER, clicked)
        self.assertIn(assets.RESULT_CONFIRM, clicked)

    def test_full_screenshots_read_expected_values(self):
        task = _new_task()
        task.device.image = self._shot('training_challenge_20261221.png')
        self.assertEqual(task.weekly_read_tab_attempts(), (3, 3))
        self.assertEqual(task.weekly_read_countdown(), datetime.timedelta(days=6, hours=5))

        task.device.image = self._shot('team_haojiao_d10_20261221.png')
        self.assertEqual(task.weekly_selected_difficulty(), 10)
        self.assertEqual(task.weekly_read_team_attempts(), (3, 3))
        self.assertEqual(task.weekly_read_team_dungeon(), '嚎叫浪子')

        task.device.image = self._shot('team_miandui_d6_20261221.png')
        self.assertEqual(task.weekly_selected_difficulty(), 6)
        self.assertEqual(task.weekly_read_team_attempts(), (2, 3))
        self.assertEqual(task.weekly_read_team_dungeon(), '面對的恐懼')


if __name__ == '__main__':
    unittest.main()
