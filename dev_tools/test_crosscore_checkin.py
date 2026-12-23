"""Offline regressions for Cross Core's sign-in page (每日签到 + 周年签到)."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from module.base.utils import load_image
from module.config import server

DAILY = 'dev_tools/fixtures/crosscore/checkin/daily_20261221.png'
REWARD = 'dev_tools/fixtures/crosscore/checkin/reward_20261221.png'
ANNIV = 'dev_tools/fixtures/crosscore/checkin/anniv_20261221.png'


def _paste(canvas, template, area, x, y):
    patch = load_image(template.file, template.area)
    canvas[y:y + patch.shape[0], x:x + patch.shape[1]] = patch
    return canvas


def _new_ui():
    from module.crosscore.crosscore_ui import CrosscoreUI

    ui = CrosscoreUI.__new__(CrosscoreUI)
    ui.device = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.device.click_record_clear = Mock()
    ui.device.screenshot = Mock()
    ui.config = SimpleNamespace(task=None)
    ui.interval_timer = {}
    return ui


class CrosscoreSignInTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')
        from module.crosscore import assets
        for name in ('E_4_1', 'E_4_2', 'E_5_1', 'E_5_2', 'E_7_1', 'E_7_2',
                     'SIGN_ANNIV_TAB', 'SIGN_ANNIV_CLAIM', 'BOOT_BACK'):
            self.addCleanup(getattr(assets, name).clear_offset)

    def test_real_screenshots_match_expected_assets(self):
        from module.crosscore import assets
        from module.crosscore.crosscore_ui import SIGN_ANNIV_CLAIM_OFFSET

        daily = load_image(DAILY)
        reward = load_image(REWARD)
        anniv = load_image(ANNIV)

        self.assertTrue(assets.E_4_1.match(daily, offset=(20, 20)))
        assets.E_4_1.clear_offset()
        self.assertTrue(assets.E_4_2.match(daily, offset=(20, 20)))
        assets.E_4_2.clear_offset()
        self.assertFalse(assets.E_7_2.match(daily, offset=(20, 20)))
        self.assertFalse(assets.SIGN_ANNIV_TAB.match(daily, offset=(20, 20)))
        self.assertFalse(assets.SIGN_ANNIV_CLAIM.match(daily, offset=SIGN_ANNIV_CLAIM_OFFSET))

        self.assertTrue(assets.E_5_1.match(reward, offset=(20, 20)))
        self.assertTrue(assets.E_5_2.match(reward, offset=(20, 20)))
        self.assertTrue(assets.E_7_2.match(reward, offset=(20, 20)))
        self.assertFalse(assets.E_4_1.match(reward, offset=(20, 20)))

        assets.SIGN_ANNIV_TAB.clear_offset()
        self.assertTrue(assets.SIGN_ANNIV_TAB.match(anniv, offset=(20, 20)))
        assets.E_4_1.clear_offset()
        self.assertFalse(assets.E_4_1.match(anniv, offset=(20, 20)))
        assets.SIGN_ANNIV_CLAIM.clear_offset()
        self.assertTrue(assets.SIGN_ANNIV_CLAIM.match(anniv, offset=SIGN_ANNIV_CLAIM_OFFSET))
        self.assertEqual(assets.SIGN_ANNIV_CLAIM.button, (447, 576, 574, 612))
        assets.SIGN_ANNIV_CLAIM.clear_offset()
        self.assertFalse(assets.E_7_2.match(anniv, offset=(20, 20)))

    def test_daily_tab_presses_sign_in_button(self):
        from module.crosscore import assets

        ui = _new_ui()
        ui.device.image = load_image(DAILY)
        ui.wait_until_appear = Mock(return_value=True)
        self.assertTrue(ui.handle_sign_in())
        ui.device.click.assert_called_once_with(assets.E_4_2)
        ui.wait_until_appear.assert_called_once_with(
            assets.E_5_1, offset=(20, 20), timeout=10, settle=2)

    def test_signed_daily_page_switches_to_anniversary_tab(self):
        from module.crosscore import assets

        ui = _new_ui()
        frame = load_image(REWARD).copy()
        _paste(frame, assets.E_4_1, assets.E_4_1.area, 53, 264)
        ui.device.image = frame
        self.assertTrue(ui.handle_sign_in())
        clicked = ui.device.click.call_args[0][0]
        self.assertEqual(clicked.name, 'SIGN_ANNIV_TAB')
        self.assertEqual(clicked.button, (103, 164, 119, 180))
        self.assertTrue(ui._signin_daily_done)

    def test_anniversary_claim_presses_pill_and_waits_for_popup(self):
        from module.crosscore import assets

        ui = _new_ui()
        ui.device.image = load_image(ANNIV)
        ui.loop = Mock(return_value=iter([None]))
        ui.wait_until_appear = Mock(return_value=True)
        self.assertTrue(ui.handle_sign_in())
        clicked = ui.device.click.call_args[0][0]
        self.assertEqual(clicked.name, 'SIGN_ANNIV_CLAIM')
        self.assertEqual(clicked.button, (447, 576, 574, 612))
        ui.wait_until_appear.assert_called_once_with(
            assets.E_5_1, offset=(20, 20), timeout=10, settle=2)

    def _anniversary_without_claim(self):
        frame = load_image(ANNIV).copy()
        # Replace card 06's 领取 pill with card 05's 已领取 pill.
        frame[576:612, 447:574] = frame[576:612, 285:412]
        return frame

    def test_anniversary_without_claim_switches_to_daily_tab(self):
        ui = _new_ui()
        ui.device.image = self._anniversary_without_claim()
        ui.loop = Mock(return_value=iter([None]))
        ui._signin_daily_done = False
        self.assertTrue(ui.handle_sign_in())
        clicked = ui.device.click.call_args[0][0]
        self.assertEqual(clicked.name, 'SIGN_DAILY_TAB')
        self.assertEqual(clicked.button, (103, 276, 119, 292))

    def test_anniversary_done_leaves_through_back_arrow(self):
        from module.crosscore import assets

        ui = _new_ui()
        ui.device.image = self._anniversary_without_claim()
        ui.loop = Mock(return_value=iter([None]))
        ui.wait_until_disappear = Mock(return_value=True)
        ui._signin_daily_done = True
        self.assertTrue(ui.handle_sign_in())
        ui.device.click.assert_called_once_with(assets.E_7_1)
        ui.wait_until_disappear.assert_called_once_with(
            assets.SIGN_ANNIV_TAB, offset=(20, 20), timeout=5, settle=2)
        self.assertFalse(ui._signin_daily_done)

    def test_ui_additional_claims_sign_in_before_backing_out(self):
        from module.crosscore import assets

        ui = _new_ui()
        ui.device.image = load_image(ANNIV)
        ui.loop = Mock(return_value=iter([None]))
        ui.wait_until_appear = Mock(return_value=True)
        ui.handle_item_popup = Mock(return_value=False)
        ui.handle_lobby_popup = Mock(return_value=False)
        ui.handle_exit_dialog = Mock(return_value=False)
        ui.handle_home = Mock(return_value=False)
        ui.handle_sub_page = Mock(return_value=False)
        self.assertTrue(ui.ui_additional())
        ui.device.click.assert_called_once_with(assets.SIGN_ANNIV_CLAIM)
        ui.handle_sub_page.assert_not_called()

    def test_handle_lobby_popup_handles_sign_in_for_base_and_other_tasks(self):
        from module.crosscore import assets

        ui = _new_ui()
        ui.device.image = load_image(DAILY)
        ui.handle_announcement_popup = Mock(return_value=False)
        ui.handle_recharge_popup = Mock(return_value=False)
        ui.wait_until_appear = Mock(return_value=True)
        self.assertTrue(ui.handle_lobby_popup())
        ui.device.click.assert_called_once_with(assets.E_4_2)

    def test_mail_enter_handles_sign_in_popup_before_opening_mailbox(self):
        from module.crosscore.mail import CrosscoreMail

        task = CrosscoreMail.__new__(CrosscoreMail)
        task.device = Mock()
        task.device.image = load_image(DAILY)
        task.device.has_cached_image = True
        task.device.click_record_clear = Mock()
        task.device.stuck_record_add = Mock()
        task.interval_timer = {}
        task.handle_item_popup = Mock(return_value=False)
        task.handle_lobby_popup = Mock(return_value=False)
        task.handle_sign_in = Mock(side_effect=[True, False])
        task.mail_page_appear = Mock(side_effect=[True])
        task.wait_until_still = Mock(return_value=True)

        self.assertTrue(task.mail_enter())
        self.assertEqual(task.handle_sign_in.call_count, 2)
