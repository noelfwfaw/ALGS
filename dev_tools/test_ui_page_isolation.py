"""Regression tests for multi-game Page.all_pages isolation in UI.ui_goto()."""

import unittest
from unittest.mock import Mock

import numpy as np

from module.base.utils import load_image
from module.config import server
from module.ui.page import Page


def _paste_button(canvas, button):
    x1, y1, x2, y2 = button.area
    canvas[y1:y2, x1:x2] = load_image(button.file, button.area)


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        _paste_button(canvas, btn)
    return canvas


class TestUiPageIsolation(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        self.addCleanup(Page.clear_connection)

    def test_init_connection_with_pages_ignores_overwritten_all_pages(self):
        server.set_server('hazeworld')
        from module.hazeworld.hazeworld_ui import HazeworldUI
        from module.hazeworld.page import page_main as hw_main, page_profile as hw_profile, page_support as hw_support

        server.set_server('lostsword')
        from module.lostsword.page import page_main as ls_main

        self.assertIs(Page.all_pages['page_main'], ls_main)

        server.set_server('hazeworld')
        Page.init_connection(hw_support, pages=HazeworldUI.pages)
        self.assertIs(hw_main.parent, hw_profile)
        self.assertIs(hw_profile.parent, hw_support)
        self.assertIsNone(ls_main.parent)

    def test_hazeworld_ui_goto_routes_even_after_lostsword_overwrites_page_main(self):
        server.set_server('hazeworld')
        from module.hazeworld import assets as hw_assets
        from module.hazeworld.hazeworld_ui import HazeworldUI
        from module.hazeworld.page import page_main as hw_main, page_profile as hw_profile, page_support as hw_support

        server.set_server('lostsword')
        from module.lostsword.page import page_main as ls_main

        self.assertIs(Page.all_pages['page_main'], ls_main)

        server.set_server('hazeworld')
        ui = HazeworldUI.__new__(HazeworldUI)
        ui.config = Mock()
        ui.device = Mock()
        ui.interval_timer = {}
        ui.ui_loading_appear = Mock(return_value=False)
        ui.ui_additional = Mock(return_value=False)

        main_img = _blank_with(hw_assets.MAIN_BTN_BATTLE, hw_assets.SUPPORT_ENTRY)
        profile_img = _blank_with(hw_assets.PROFILE_MEMBER, hw_assets.SUPPORT_CARD)
        support_img = _blank_with(hw_assets.SUPPORT_TITLE)

        ui.device.image = main_img
        frames = iter([profile_img, profile_img, support_img, support_img])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))

        ui.ui_goto(hw_support, skip_first_screenshot=True)

        clicked = [c[0][0] for c in ui.device.click.call_args_list]
        self.assertEqual(clicked, [hw_assets.SUPPORT_ENTRY, hw_assets.SUPPORT_CARD])
        self.assertIs(ui.ui_current, hw_support)
        self.assertIsNone(hw_main.parent)
        self.assertIsNone(hw_profile.parent)

    def test_trickcal_ui_goto_main_uses_own_pages_after_cross_game_import(self):
        server.set_server('trickcal')
        from module.trickcal.page import page_mail as tr_mail, page_main as tr_main
        from module.trickcal.trickcal_ui import TrickcalUI

        server.set_server('crosscore')
        from module.crosscore.page import page_main as cc_main

        self.assertIs(Page.all_pages['page_main'], cc_main)

        server.set_server('trickcal')
        ui = TrickcalUI.__new__(TrickcalUI)
        ui.config = Mock()
        ui.device = Mock()
        ui.interval_timer = {}
        ui.ui_loading_appear = Mock(return_value=False)
        ui.ui_additional = Mock(return_value=False)

        mail_img = _blank_with(tr_mail.check_button)
        main_img = _blank_with(tr_main.check_button)
        expected_back = tr_mail.links[tr_main]

        ui.device.image = mail_img
        frames = iter([main_img, main_img, main_img])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))

        ui.ui_goto(tr_main, skip_first_screenshot=True)

        clicked = [c[0][0] for c in ui.device.click.call_args_list]
        self.assertEqual(clicked, [expected_back])
        self.assertIs(ui.ui_current, tr_main)
        self.assertIsNone(tr_mail.parent)

    def test_multi_check_button_page_shares_single_interval_and_does_not_starve_ui_additional(self):
        # Repro 2026-12-23 TrickcalEvent BACK crash: a page with 2 matching check_buttons
        # must share one interval timer so ui_goto() falls through to ui_additional().
        from itertools import count
        from unittest.mock import patch

        server.set_server('trickcal')
        from module.trickcal.assets import EVENT_STAGE_TITLE, EVENT_STAGE_TITLE_BAG
        from module.trickcal.page import page_event, page_event_stage
        from module.trickcal.trickcal_ui import TrickcalUI

        ui = TrickcalUI.__new__(TrickcalUI)
        ui.config = Mock()
        ui.device = Mock()
        ui.interval_timer = {}
        ui.ui_loading_appear = Mock(return_value=False)

        stage_both = _blank_with(EVENT_STAGE_TITLE, EVENT_STAGE_TITLE_BAG)
        event_img = _blank_with(page_event.check_button)
        popup_open = [True]

        def fake_additional():
            popup_open[0] = False
            ui.device.image = event_img
            return True

        ui.ui_additional = Mock(side_effect=fake_additional)
        ui.device.image = stage_both
        ui.ui_wait_page_leave = Mock(return_value=False)
        ui.device.screenshot.side_effect = lambda: None

        # Time ticks by 1s (< interval=5): second loop iteration must NOT re-click via 2nd check button!
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            ui.ui_goto(page_event, skip_first_screenshot=True)

        ui.ui_additional.assert_called_once_with()
        self.assertEqual(ui.device.click.call_count, 1)


if __name__ == '__main__':
    unittest.main()
