import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.base.utils import load_image
from module.config import server


def _paste_button(canvas, button, dx=0, dy=0):
    x1, y1, x2, y2 = button.area
    patch = load_image(button.file, button.area)
    canvas[y1 + dy:y2 + dy, x1 + dx:x2 + dx] = patch


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        _paste_button(canvas, btn)
    return canvas


class TestResonanceMail(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def test_mail_assets_match_real_screenshots_with_and_without_red_dot(self):
        from module.resonance import assets
        from module.resonance.mail import has_claimable_mail

        base = 'screenshots/resonance/replays/'
        f_drawer = base + 'MuMu-20261125-213613-646.png'
        f_mail = base + 'MuMu-20261125-213616-714.png'
        if not (os.path.exists(f_drawer) and os.path.exists(f_mail)):
            return

        drawer = np.array(Image.open(f_drawer).convert('RGB'))
        self.assertTrue(assets.MAIL_ENTRY.match(drawer, offset=(5, 5)))
        # Mask unread red dot with sidebar blue to confirm matching even with 0 unread mail
        no_dot = drawer.copy()
        no_dot[490:515, 48:68] = no_dot[480, 30]
        self.assertTrue(assets.MAIL_ENTRY.match(no_dot, offset=(5, 5)))

        mail = np.array(Image.open(f_mail).convert('RGB'))
        self.assertTrue(assets.MAIL_CHECK.match(mail, offset=(5, 5)))
        self.assertTrue(assets.MAIL_CLAIM_ALL.match(mail, offset=(5, 5)))
        self.assertTrue(has_claimable_mail(mail))

        # When all mails are already claimed ('已领取'), yellow '一键领取' remains visible
        no_blue = mail.copy()
        no_blue[70:620, 1065:1215] = (180, 180, 180)
        self.assertFalse(has_claimable_mail(no_blue))
        self.assertTrue(assets.MAIL_CLAIM_ALL.match(no_blue, offset=(5, 5)))

    def test_mail_page_exit_routes_via_daily_home_not_op_back(self):
        from module.resonance.assets import DAILY_HOME, OP_BACK
        from module.resonance.page import page_main, page_resonance_mail

        self.assertIn(page_main, page_resonance_mail.links)
        self.assertIs(page_resonance_mail.links[page_main], DAILY_HOME)
        self.assertNotIn(OP_BACK, page_resonance_mail.links.values())

    def test_reward_popup_matches_vertically_shifted_login_reward(self):
        from module.resonance import assets
        from module.resonance.mail import ResonanceMail

        for dy in (-80, 80):
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            _paste_button(frame, assets.LOGIN_REWARD, dy=dy)

            task = ResonanceMail.__new__(ResonanceMail)
            task.device = Mock()
            task.config = Mock()
            task.interval_timer = {}
            task.device.image = frame

            self.assertTrue(task.handle_reward_popup())
            clicked_btn = task.device.click.call_args[0][0]
            self.assertEqual(clicked_btn.name, 'LOGIN_REWARD')
            x1, y1, x2, y2 = clicked_btn.button
            self.assertTrue(0 <= x1 < x2 <= 1280 and 0 <= y1 < y2 <= 720)

    def test_mail_run_opens_claims_dismisses_reward_and_schedules(self):
        from module.resonance import assets
        from module.resonance.mail import ResonanceMail
        from module.resonance.page import page_main

        main_frame = _blank_with(assets.MAIN_CHECK)
        daily_check_in = _blank_with(assets.LOGIN_DAILY_CHECK_IN)
        drawer_frame = _blank_with(assets.PROFILE_DRAWER_CHECK, assets.MAIL_ENTRY)
        mail_empty = _blank_with(assets.MAIL_CHECK, assets.MAIL_CLAIM_ALL)
        mail_claimable = mail_empty.copy()
        mail_claimable[150:210, 1075:1195] = (40, 140, 230)
        reward_shifted = np.zeros((720, 1280, 3), dtype=np.uint8)
        _paste_button(reward_shifted, assets.LOGIN_REWARD, dy=-80)

        task = ResonanceMail.__new__(ResonanceMail)
        task.device = Mock()
        task.config = Mock()
        task.interval_timer = {}
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        task.device.image = main_frame

        frames = iter([main_frame, daily_check_in, drawer_frame, mail_claimable, reward_shifted, mail_empty])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task.run()

        task.ui_ensure.assert_called_once_with(page_main, skip_first_screenshot=True)
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['MAIN_AVATAR', 'LOGIN_DAILY_CHECK_IN', 'MAIL_ENTRY', 'MAIL_CLAIM_ALL', 'LOGIN_REWARD'])
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_mail_run_starts_from_profile_drawer_and_skips_when_already_claimed(self):
        from module.resonance import assets
        from module.resonance.mail import ResonanceMail

        drawer_frame = _blank_with(assets.PROFILE_DRAWER_CHECK, assets.MAIL_ENTRY)
        mail_empty = _blank_with(assets.MAIL_CHECK, assets.MAIL_CLAIM_ALL)

        task = ResonanceMail.__new__(ResonanceMail)
        task.device = Mock()
        task.config = Mock()
        task.interval_timer = {}
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        task.device.image = drawer_frame

        frames = iter([drawer_frame, mail_empty, mail_empty])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            task.run()

        task.ui_ensure.assert_not_called()
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['MAIL_ENTRY'])
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_mail_reopens_drawer_and_verifies_claim_before_returning_home(self):
        from module.resonance import assets
        from module.resonance.mail import ResonanceMail

        mail_empty = _blank_with(assets.MAIL_CHECK, assets.MAIL_CLAIM_ALL)
        mail_claimable = mail_empty.copy()
        mail_claimable[150:210, 1075:1195] = (40, 140, 230)
        frame = mail_claimable
        click_frames = {
            'MAIL_CLAIM_ALL': _blank_with(assets.PROFILE_DRAWER_CHECK, assets.MAIL_ENTRY),
            'MAIL_ENTRY': mail_empty,
            'DAILY_HOME': _blank_with(assets.MAIN_CHECK),
        }

        def click(button):
            nonlocal frame
            frame = click_frames[button.name]

        task = ResonanceMail.__new__(ResonanceMail)
        task.device = Mock(image=frame, has_cached_image=True)
        task.config = Mock()
        task.interval_timer = {}
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', frame)
        task.device.click.side_effect = click
        with patch('module.base.timer.time', side_effect=count(100, 0.2)), patch('module.resonance.mail.logger') as log:
            task.run()

        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list],
                         ['MAIL_CLAIM_ALL', 'MAIL_ENTRY', 'DAILY_HOME'])
        log.info.assert_any_call('琐呐邮件领取完成 (claimed=%s)', True)
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_shared_navigation_returns_to_main_from_profile_drawer(self):
        from module.resonance import assets
        from module.resonance.page import page_main
        from module.resonance.resonance_ui import ResonanceUI

        drawer = _blank_with(assets.PROFILE_DRAWER_CHECK)
        main = _blank_with(assets.MAIN_CHECK)
        for entry in ('ui_goto_main', 'app_start'):
            with self.subTest(entry=entry):
                ui = ResonanceUI.__new__(ResonanceUI)
                ui.device = Mock(image=drawer, has_cached_image=True)
                ui.config = Mock()
                ui.interval_timer = {}
                ui.device.screenshot.side_effect = lambda: setattr(
                    ui.device, 'image', main if ui.device.click.called else drawer)
                with patch('module.base.timer.time', side_effect=count(100, 0.5)):
                    getattr(ui, entry)()

                self.assertEqual(ui.device.click.call_count, 1)
                self.assertEqual(ui.device.click.call_args[0][0].name, 'PROFILE_OUTSIDE')
                self.assertIs(ui.ui_current, page_main)

    def test_mail_retries_later_when_claims_remain_unconfirmed(self):
        from module.exception import TaskFailed
        from module.resonance import assets
        from module.resonance.mail import ResonanceMail

        mail = _blank_with(assets.MAIL_CHECK, assets.MAIL_CLAIM_ALL)
        mail[150:210, 1075:1195] = (40, 140, 230)
        task = ResonanceMail.__new__(ResonanceMail)
        task.device = Mock(image=mail)
        task.config = Mock()
        task.interval_timer = {}
        task.ui_goto_main = Mock()
        with patch('module.base.timer.time', side_effect=count(100, 0.5)), self.assertRaises(TaskFailed):
            task.run()

        self.assertEqual([call[0][0].name for call in task.device.click.call_args_list], ['MAIL_CLAIM_ALL'] * 3)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(minute=10)
