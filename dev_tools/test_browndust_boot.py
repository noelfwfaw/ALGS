"""Offline checks for the Brown Dust II client and resource update flow."""
import unittest
from unittest.mock import Mock, call, patch

import numpy as np
from lxml import etree

from module.base.timer import Timer
from module.base.utils import load_image
from module.config import server
from module.device.method.utils import HierarchyButton
from module.exception import GameStuckError, RequestHumanTakeover


class BrowndustBootTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')
        from module.browndust import browndust_ui as boot
        self.boot = boot
        self.ui = boot.BrowndustUI.__new__(boot.BrowndustUI)
        self.ui.interval_timer = {}
        self.device = self.ui.device = Mock(has_cached_image=True)
        self.package = server.to_package('browndust')
        self.device.app_current.return_value = boot.PLAY_STORE
        self.device.xpath_to_button.side_effect = lambda path: HierarchyButton(self.device.hierarchy, path)
        self.store()

    def store(self, title='棕色尘埃2- 冒汗心跳的RPG', action='更新'):
        self.device.hierarchy = etree.fromstring(f'''
            <hierarchy><node text="NEOWIZ"/><node text="{title}"/>
              <node package="com.android.vending" clickable="true" enabled="true" bounds="[72,421][329,493]">
                <node content-desc="{action}"><node text="{action}"/></node>
              </node>
            </hierarchy>'''.encode())
        self.device.dump_hierarchy.return_value = self.device.hierarchy

    def frames(self, *buttons):
        settle = patch.object(self.boot, 'BROWNDUST_LOBBY_SETTLE', -1)
        settle.start()
        self.addCleanup(settle.stop)
        buttons += (self.boot.MAIN_HOME_ICON,) * 2
        images = (load_image(b.file) if b else np.full((720, 1280, 3), 255, dtype=np.uint8) for b in buttons)
        self.device.screenshot.side_effect = lambda: setattr(self.device, 'image', next(images))
        self.ui.ui_page_appear = Mock(side_effect=[False] * (len(buttons) - 3) + [True] * 3)

    @patch.object(Timer, 'wait')
    def test_update_install_download_and_enter(self, _):
        b = self.boot
        self.frames(b.BOOT_UPDATE_NOTICE, b.BOOT_DOWNLOAD_DIALOG, b.BOOT_GAME_LOADING,
                    b.BOOT_TOUCH_START, b.BOOT_LOADING_LOGO, b.MAIN_HOME_ICON)
        self.device.app_current.side_effect = [self.package, b.PLAY_STORE, b.PLAY_STORE, self.package]
        old = f'package:{self.package} versionCode:240015'
        self.device.adb_shell.side_effect = [old, old, '', old, f'package:{self.package} versionCode:241012']
        self.assertTrue(self.ui.handle_app_boot(skip_first_screenshot=False))
        self.assertEqual(self.device.click_adb.call_args_list, [call(640, 448), call(200, 457)])
        self.device.app_start.assert_called_once_with()
        self.assertEqual(self.device.click.call_args_list, [call(b.BOOT_DOWNLOAD_DIALOG), call(b.BOOT_TOUCH_START)])

    @patch.object(Timer, 'wait')
    def test_play_keeps_focus_after_install(self, _):
        self.ui._client_version = Mock(return_value=2)
        self.device.app_current.side_effect = [self.boot.PLAY_STORE, self.package]
        with patch.object(Timer, 'reached', side_effect=[False, True, False]):
            self.ui._update_client(1)
        self.assertEqual(self.device.app_start.call_count, 2)

    @patch.object(Timer, 'wait')
    def test_wrong_game_or_store_does_not_click(self, _):
        for title, package in [('Other', self.boot.PLAY_STORE), ('棕色尘埃2', 'other.app')]:
            self.store(title)
            self.device.app_current.return_value = package
            with patch.object(Timer, 'reached', side_effect=[False, True]):
                with self.assertRaises(RequestHumanTakeover):
                    self.ui._client_version = Mock(return_value=1)
                    self.ui._update_client(1)
        self.device.click_adb.assert_not_called()

    @patch.object(Timer, 'wait')
    def test_pending_install_never_cancels(self, _):
        self.store(action='取消')
        self.ui._client_version = Mock(return_value=1)
        with patch.object(self.boot, 'BROWNDUST_STORE_TIMEOUT', -1):
            with self.assertRaises(GameStuckError):
                self.ui._update_client(1)
        self.device.click_adb.assert_not_called()
        self.device.app_start.assert_not_called()

    def test_update_notice_after_install_does_not_loop(self):
        self.frames(self.boot.BOOT_UPDATE_NOTICE, self.boot.BOOT_UPDATE_NOTICE, self.boot.MAIN_HOME_ICON)
        self.device.app_current.return_value = self.package
        self.ui._client_version = Mock(return_value=1)
        self.ui._update_client = Mock()
        with self.assertRaises(RequestHumanTakeover):
            self.ui.handle_app_boot(skip_first_screenshot=False)
        self.ui._update_client.assert_called_once_with(1)

    def test_running_download_survives_boot_and_sync_restart(self):
        b = self.boot
        self.frames(None, b.BOOT_DOWNLOADING, b.BOOT_DOWNLOADING, b.BOOT_RESTART_DIALOG,
                    b.BOOT_TOUCH_START, b.MAIN_HOME_ICON)
        self.ui.ui_any_page_appear = Mock(return_value=False)
        self.ui.ui_page_appear.side_effect = [False] * 3 + [True] * 3
        self.device.app_is_running.return_value = True
        self.ui.app_start()
        self.device.app_stop.assert_not_called()
        self.device.app_start.assert_not_called()
        self.assertEqual(self.device.click.call_args_list, [call(b.BOOT_RESTART_DIALOG), call(b.BOOT_TOUCH_START)])

    def test_download_timeout(self):
        self.frames(self.boot.BOOT_DOWNLOAD_DIALOG, self.boot.MAIN_HOME_ICON)
        with patch.object(self.boot, 'BROWNDUST_DOWNLOAD_TIMEOUT', -1):
            with self.assertRaises(GameStuckError):
                self.ui.handle_app_boot(skip_first_screenshot=False)
        self.device.click.assert_not_called()

    def test_brief_lobby_between_login_banners_is_not_ready(self):
        b = self.boot
        self.frames(b.MAIN_HOME_ICON, b.MAIN_HOME_ICON, b.MAIN_HOME_ICON)
        self.ui.ui_page_appear.side_effect = [True, False, True, True, True]
        self.ui.ui_additional = Mock(return_value=True)
        self.assertTrue(self.ui.handle_app_boot(skip_first_screenshot=False))
        self.ui.ui_additional.assert_called_once_with()
        self.assertEqual(self.device.screenshot.call_count, 5)
