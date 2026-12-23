"""Offline regressions for Lostsword boot and reward popups."""

from datetime import datetime, timedelta
from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, call, patch

from lxml import etree
import numpy as np

from module.base.timer import Timer
from module.base.utils import load_image
from module.config.server import set_server, to_package
from module.config.config import TaskEnd
from module.device.method.utils import HierarchyButton
from module.exception import GameStuckError, RequestHumanTakeover

set_server('lostsword')

from module.lostsword.assets import (BOOT_DOWNLOAD_DIALOG, BOOT_MAINTENANCE,
                                     BOOT_PRESTO_CONFIRM, BOOT_PRESTO_ERROR,
                                     BOOT_UPDATE_NOTICE, LOGIN_CHECK,
                                     MAIN_BTN_BATTLE, REWARD_POPUP_TITLE)
from module.lostsword.page import REWARD_POPUP_CLOSE
from module.lostsword import lostsword_ui as boot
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

    def _store_task(self, title='Lost Sword', developer='Wemade Connect', action='更新'):
        task = LostswordUI.__new__(LostswordUI)
        task.interval_timer = {}
        task.device = Mock(has_cached_image=True)
        task.device.app_current.return_value = boot.PLAY_STORE
        task.device.xpath_to_button.side_effect = lambda path: HierarchyButton(task.device.hierarchy, path)
        self._set_store(task, title=title, developer=developer, action=action)
        return task

    @staticmethod
    def _set_store(task, title='Lost Sword', developer='Wemade Connect', action='更新'):
        task.device.hierarchy = etree.fromstring(f'''
            <hierarchy><node text="{developer}"/><node text="{title}"/>
              <node package="com.android.vending" clickable="true" enabled="true" bounds="[72,421][329,493]">
                <node content-desc="{action}"><node text="{action}"/></node>
              </node>
            </hierarchy>'''.encode())
        task.device.dump_hierarchy.return_value = task.device.hierarchy

    def test_boot_dialogs_are_mutually_exclusive(self):
        update = load_image(FIXTURES / 'boot_update_notice.png')
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        presto = load_image(FIXTURES / 'boot_presto_error.png')

        self.assertTrue(BOOT_UPDATE_NOTICE.match(update, offset=(20, 20)))
        self.assertFalse(BOOT_DOWNLOAD_DIALOG.match(update, offset=(20, 20)))
        self.assertFalse(BOOT_PRESTO_ERROR.match(update, offset=(8, 8)))

        self.assertTrue(BOOT_DOWNLOAD_DIALOG.match(download, offset=(20, 20)))
        self.assertFalse(BOOT_UPDATE_NOTICE.match(download, offset=(20, 20)))
        self.assertFalse(BOOT_PRESTO_ERROR.match(download, offset=(8, 8)))

        self.assertTrue(BOOT_PRESTO_ERROR.match(presto, offset=(8, 8)))
        self.assertFalse(BOOT_UPDATE_NOTICE.match(presto, offset=(20, 20)))
        self.assertFalse(BOOT_DOWNLOAD_DIALOG.match(presto, offset=(20, 20)))

    def test_download_confirmation_clicks_confirm_and_survives_long_download(self):
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        blank = np.zeros_like(download)
        title = load_image(LOGIN_CHECK.file)
        lobby = load_image(MAIN_BTN_BATTLE.file)
        # 4 blank frames * 110s = 440s > BOOT_TIMEOUT(300s), should not time out during download.
        task = self._boot_task(download, [blank, blank, blank, blank, title, lobby], seconds_per_frame=110)

        self.assertTrue(task.handle_app_boot())

        # Right-hand 确认 button center is (770, 485); never clicks left-hand 取消.
        task.device.adb_shell.assert_called_once_with(['input', 'tap', '770', '485'])
        task.device.click.assert_called_once_with(LOGIN_CHECK)

    def test_persistent_download_dialog_raises_fast(self):
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        task = self._boot_task(download, [download] * 5, seconds_per_frame=20)

        with self.assertRaisesRegex(GameStuckError, 'Resource download dialog did not close'):
            task.handle_app_boot()

        # Should tap at t=0, 20, 40, 60 and fail at t=80 (count=3, << LOSTSWORD_DOWNLOAD_TIMEOUT).
        self.assertEqual(task.device.adb_shell.call_count, 4)

    def test_download_timeout_raises_game_stuck(self):
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        blank = np.zeros_like(download)
        task = self._boot_task(download, [blank, blank, blank], seconds_per_frame=4000)

        with self.assertRaisesRegex(GameStuckError, '资源下载超时'):
            task.handle_app_boot()

        task.device.adb_shell.assert_called_once_with(['input', 'tap', '770', '485'])

    @patch.object(Timer, 'wait')
    def test_update_install_download_and_enter(self, _):
        package = to_package('lostsword')
        update = load_image(FIXTURES / 'boot_update_notice.png')
        download = load_image(FIXTURES / 'boot_download_confirm.png')
        title = load_image(LOGIN_CHECK.file)
        lobby = load_image(MAIN_BTN_BATTLE.file)

        task = self._boot_task(update, [download, title, lobby], seconds_per_frame=2)
        self._set_store(task)
        task.device.xpath_to_button.side_effect = lambda path: HierarchyButton(task.device.hierarchy, path)
        task.device.app_current.side_effect = [package, boot.PLAY_STORE, boot.PLAY_STORE, package]
        old = f'package:{package} versionCode:162901'
        new = f'package:{package} versionCode:163000'
        task.device.adb_shell.side_effect = [old, '', old, '', new, '']

        self.assertTrue(task.handle_app_boot())

        self.assertEqual(
            [c for c in task.device.adb_shell.call_args_list if c[0][0][:2] == ['input', 'tap']],
            [call(['input', 'tap', '640', '488']),
             call(['input', 'tap', '200', '457']),
             call(['input', 'tap', '770', '485'])],
        )
        task.device.app_start.assert_called_once_with()
        task.device.click.assert_called_once_with(LOGIN_CHECK)

    @patch.object(Timer, 'wait')
    def test_update_play_keeps_focus_after_install(self, _):
        package = to_package('lostsword')
        task = self._store_task()
        task._client_version = Mock(return_value=2)
        task.device.app_current.side_effect = [boot.PLAY_STORE, package]
        with patch.object(Timer, 'reached', side_effect=[False, True, False]):
            task._update_client(1)
        self.assertEqual(task.device.app_start.call_count, 2)

    @patch.object(Timer, 'wait')
    def test_update_wrong_game_or_store_does_not_click(self, _):
        task = self._store_task()
        task._client_version = Mock(return_value=1)
        for title, dev, pkg in [
            ('Other Game', 'Wemade Connect', boot.PLAY_STORE),
            ('Lost Sword', 'Other Dev', boot.PLAY_STORE),
            ('Lost Sword', 'Wemade Connect', 'other.app'),
        ]:
            self._set_store(task, title=title, developer=dev)
            task.device.app_current.return_value = pkg
            with patch.object(Timer, 'reached', side_effect=[False, True]):
                with self.assertRaises(RequestHumanTakeover):
                    task._update_client(1)
        task.device.adb_shell.assert_not_called()

    @patch.object(Timer, 'wait')
    def test_update_pending_install_never_cancels(self, _):
        task = self._store_task(action='取消')
        task._client_version = Mock(return_value=1)
        with patch.object(boot, 'LOSTSWORD_STORE_TIMEOUT', -1):
            with self.assertRaises(GameStuckError):
                task._update_client(1)
        task.device.adb_shell.assert_not_called()
        task.device.app_start.assert_not_called()

    def test_update_notice_after_install_does_not_loop(self):
        package = to_package('lostsword')
        update = load_image(FIXTURES / 'boot_update_notice.png')
        task = self._boot_task(update, [update], seconds_per_frame=1)
        task.device.app_current.return_value = package
        task._client_version = Mock(return_value=1)
        task._update_client = Mock()
        with self.assertRaises(RequestHumanTakeover):
            task.handle_app_boot()
        task._update_client.assert_called_once_with(1)

    def test_app_start_running_on_boot_dialog_enters_boot_directly(self):
        for fixture in ('boot_update_notice.png', 'boot_download_confirm.png'):
            img = load_image(FIXTURES / fixture)
            task = LostswordUI.__new__(LostswordUI)
            task.interval_timer = {}
            task.device = Mock(image=img, has_cached_image=True)
            task.device.app_is_running.return_value = True
            task.handle_app_boot = Mock()
            task.ui_any_page_appear = Mock(return_value=False)

            task.app_start()

            task.device.app_stop.assert_not_called()
            task.device.app_start.assert_not_called()
            task.handle_app_boot.assert_called_once_with()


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
