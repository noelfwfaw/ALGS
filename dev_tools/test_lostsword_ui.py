"""Offline regressions for Lostsword boot and reward popups."""

from datetime import datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, patch

from module.base.utils import load_image
from module.config.server import set_server
from module.config.config import TaskEnd
from module.exception import GameStuckError

set_server('lostsword')

from module.lostsword.assets import BOOT_MAINTENANCE, BOOT_PRESTO_CONFIRM, MAIN_BTN_BATTLE, REWARD_POPUP_TITLE
from module.lostsword.page import REWARD_POPUP_CLOSE
from module.lostsword.lostsword_ui import LostswordUI

FIXTURES = Path(__file__).resolve().parent / 'fixtures/lostsword'


class LostswordBootTest(unittest.TestCase):
    def _boot_task(self, first, following, seconds_per_frame):
        task = LostswordUI.__new__(LostswordUI)
        task.device = Mock(image=first, has_cached_image=True)
        task.interval_timer = {}
        frames = iter(following)
        now = 1000

        def screenshot():
            nonlocal now
            task.device.image = next(frames)
            now += seconds_per_frame

        task.device.screenshot.side_effect = screenshot
        clock = patch('module.base.timer.time', side_effect=lambda: now)
        clock.start()
        self.addCleanup(clock.stop)
        return task

    def test_maintenance_only_delays_due_enabled_lostsword_tasks(self):
        task = self._boot_task(load_image(BOOT_MAINTENANCE.file), [], 1)
        task.config = MagicMock()
        now = datetime.now()
        task.config.data = {
            'LostswordTreasure': {'Scheduler': {'Enable': True, 'NextRun': str(now)}},
            'LostswordShop': {'Scheduler': {'Enable': True, 'NextRun': now + timedelta(hours=2)}},
            'LostswordMail': {'Scheduler': {'Enable': False, 'NextRun': now}},
            'BrowndustMail': {'Scheduler': {'Enable': True, 'NextRun': now}},
        }
        task.config.task_stop.side_effect = TaskEnd
        with self.assertRaises(TaskEnd):
            task.handle_app_boot()
        task.config.task_delay.assert_called_once()
        args = task.config.task_delay.call_args[1]
        self.assertEqual(args['task'], 'LostswordTreasure')
        self.assertAlmostEqual((args['target'] - now).total_seconds(), 1800, delta=3)
        task.device.click.assert_not_called()

    def test_presto_confirmation_is_followed_by_a_fresh_lobby_frame(self):
        error = load_image(FIXTURES / 'boot_presto_error.png')
        lobby = load_image(MAIN_BTN_BATTLE.file)
        task = self._boot_task(error, [lobby], seconds_per_frame=1)

        self.assertTrue(task.handle_app_boot())

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '640', '615'])
        task.device.screenshot.assert_called_once_with()

    def test_persistent_presto_error_confirms_once_and_raises_for_restart(self):
        error = load_image(FIXTURES / 'boot_presto_error.png')
        task = self._boot_task(error, [error] * 4, seconds_per_frame=2)

        with self.assertRaisesRegex(GameStuckError, 'PRESTO_INITIALIZE_FAILED'):
            task.handle_app_boot()

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '640', '615'])
        self.assertEqual(task.device.screenshot.call_count, 4)
        self.assertEqual(task.device.stuck_record_clear.call_count, 5)

    def test_presto_error_text_alone_is_never_clicked(self):
        error = load_image(FIXTURES / 'boot_presto_error.png')
        x1, y1, x2, y2 = BOOT_PRESTO_CONFIRM.area
        error[y1:y2, x1:x2] = 0
        task = self._boot_task(error, [error] * 3, seconds_per_frame=110)

        with self.assertRaisesRegex(GameStuckError, 'PRESTO_INITIALIZE_FAILED'):
            task.handle_app_boot()

        task.device.adb_shell.assert_not_called()
        task.device.click.assert_not_called()

    def test_resource_download_confirmation_is_never_clicked(self):
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        task = self._boot_task(download, [download] * 3, seconds_per_frame=110)

        with self.assertRaisesRegex(GameStuckError, 'Game did not reach page_main'):
            task.handle_app_boot()

        task.device.adb_shell.assert_not_called()
        task.device.click.assert_not_called()


class LostswordRewardPopupTest(unittest.TestCase):
    def setUp(self):
        self.task = LostswordUI.__new__(LostswordUI)
        self.task.device = Mock()
        loop = patch.object(LostswordUI, 'loop', return_value=iter((None, None)))
        loop.start()
        self.addCleanup(loop.stop)

    def test_confirmed_close_removes_only_popup_button_record(self):
        # Two frames, two appear() calls each: click frame, then "is gone" frame.
        with patch.object(self.task, 'appear', side_effect=(True, False, False)), \
                patch.object(self.task, 'wait_until_disappear', return_value=True) as wait:
            self.assertTrue(self.task.handle_reward_popup())

        self.task.device.click.assert_called_once_with(REWARD_POPUP_CLOSE)
        wait.assert_called_once_with(
            REWARD_POPUP_TITLE, offset=30, timeout=3, settle=self.task.SETTLE_FRAMES)
        self.task.device.click_record_remove.assert_called_once_with(REWARD_POPUP_CLOSE)
        self.task.device.click_record_clear.assert_not_called()

    def test_popup_still_present_keeps_click_record(self):
        # Same frame shape; the "is gone" frame is followed by a positive
        # wait_until_disappear, so the record must survive.
        with patch.object(self.task, 'appear', side_effect=(True, False, False)), \
                patch.object(self.task, 'wait_until_disappear', return_value=False):
            self.assertFalse(self.task.handle_reward_popup())

        self.task.device.click_record_remove.assert_not_called()
        self.task.device.click_record_clear.assert_not_called()

    def test_outer_timeout_keeps_click_record(self):
        timer = Mock()
        timer.start.return_value = timer
        timer.reached.return_value = True
        with patch('module.lostsword.lostsword_ui.Timer', return_value=timer), \
                patch.object(self.task, 'appear', side_effect=(False, True)):
            self.assertFalse(self.task.handle_reward_popup(timeout=0))

        self.task.device.click_record_remove.assert_not_called()
        self.task.device.click_record_clear.assert_not_called()


class LostswordSessionAndFriendTest(unittest.TestCase):
    def test_session_claim_skips_scheduled_task_and_pass(self):
        ui = LostswordUI.__new__(LostswordUI)
        ui.device = Mock()
        ui.config = MagicMock()
        ui.config.data = {
            'LostswordTask': {'LostswordTask': {'Claim': True}, 'Scheduler': {'Enable': True}},
            'LostswordPass': {'Scheduler': {'Enable': True}},
        }
        with patch('module.lostsword.task.LostswordTask') as task_cls, \
                patch('module.lostsword.battle_pass.LostswordBattlePass') as pass_cls:
            self.assertTrue(ui.handle_session_claim())
            task_cls.assert_not_called()
            pass_cls.assert_not_called()

        # When neither task is scheduled, session claim runs both backups.
        ui.config.data['LostswordTask']['Scheduler']['Enable'] = False
        ui.config.data['LostswordPass']['Scheduler']['Enable'] = False
        with patch('module.lostsword.task.LostswordTask') as task_cls, \
                patch('module.lostsword.battle_pass.LostswordBattlePass') as pass_cls:
            self.assertTrue(ui.handle_session_claim())
            task_cls.return_value.task_claim.assert_called_once_with()
            pass_cls.return_value.pass_claim.assert_called_once_with()

    def test_friend_claim_stops_after_first_reward_popup(self):
        from module.lostsword.friend import LostswordFriend

        friend = LostswordFriend.__new__(LostswordFriend)
        friend.device = Mock()
        friend.interval_clear = Mock()
        friend.appear_then_click = Mock(return_value=True)
        friend.wait_until_appear = Mock(return_value=True)
        friend.handle_reward_popup = Mock(return_value=True)
        friend.ui_ensure = Mock()
        friend.wait_until_still = Mock()

        self.assertEqual(friend.friend_claim_all(), 1)
        self.assertEqual(friend.appear_then_click.call_count, 1)


if __name__ == '__main__':
    unittest.main()
