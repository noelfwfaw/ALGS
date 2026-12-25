"""Offline regressions for Chaos Zero boot handling of the pass page."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from module.base.utils import load_image
from module.config import server

PASS_SHOT = 'dev_tools/fixtures/chaoszero/boot/pass_page_20261221.png'


def _new_ui():
    from module.chaoszero.chaoszero_ui import ChaoszeroUI

    ui = ChaoszeroUI.__new__(ChaoszeroUI)
    ui.device = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.device.click_record_clear = Mock()
    ui.config = SimpleNamespace(task=None)
    ui.interval_timer = {}
    return ui


class ChaoszeroBootPassPageTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        from module.chaoszero import assets
        self.addCleanup(assets.PASS_TITLE.clear_offset)

    def test_real_pass_screenshot_matches_pass_title_not_panel_close(self):
        from module.chaoszero import assets

        image = load_image(PASS_SHOT)
        self.assertTrue(assets.PASS_TITLE.match(image, offset=(20, 20)))
        self.assertFalse(assets.PANEL_CLOSE.match(image, offset=(20, 20)))

    def test_handle_pass_page_taps_back_arrow(self):
        ui = _new_ui()
        ui.device.image = load_image(PASS_SHOT)
        ui.tap_point = Mock()
        self.assertTrue(ui.handle_pass_page())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        ui.device.click_record_clear.assert_called_once_with()

    def test_handle_pass_page_ignores_other_screens(self):
        ui = _new_ui()
        ui.tap_point = Mock()
        self.assertFalse(ui.handle_pass_page())
        ui.tap_point.assert_not_called()

    def test_boot_walks_from_pass_page_to_lobby_without_unknown_taps(self):
        from module.chaoszero.assets import PASS_TITLE
        from module.chaoszero.page import page_main

        ui = _new_ui()
        pass_frame = load_image(PASS_SHOT)
        lobby_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        ui.device.image = pass_frame
        frames = [lobby_frame]

        def screenshot():
            ui.device.image = frames.pop(0) if frames else lobby_frame

        ui.device.screenshot.side_effect = screenshot
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(
            side_effect=lambda page, **kw: page is page_main and ui.device.image is lobby_frame)
        self.assertTrue(ui.handle_app_boot())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        self.assertFalse(any(
            c.args and getattr(c.args[0], 'name', '').startswith('CHAOSZERO_TAP_640_96')
            for c in ui.tap_point.call_args_list))
        ui.ui_page_appear.assert_any_call(page_main)
        self.assertTrue(ui.interval_timer)
        self.assertIsNotNone(PASS_TITLE)

    def test_ui_additional_closes_leftover_pass_page(self):
        from module.chaoszero import assets

        ui = _new_ui()
        ui.device.image = load_image(PASS_SHOT)
        ui.tap_point = Mock()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_policy_result = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)
        ui.handle_checkin_popup = Mock(return_value=False)
        self.assertTrue(ui.ui_additional())
        ui.tap_point.assert_called_once_with(45, 33, name='CHAOSZERO_PASS_BACK')
        self.assertIsNotNone(assets.PASS_TITLE)

    def test_boot_hands_off_rogue_resume_dialog_when_allowed(self):
        from module.chaoszero.rogue.entry import RESUME_CONTINUE_POINT

        ui = _new_ui()
        resume_frame = load_image('assets/chaoszero/chaoszero/ROGUE_RESUME.png')
        ui.device.image = resume_frame
        ui.device.has_cached_image = True
        ui.tap_point = Mock()
        ui.ui_page_appear = Mock(return_value=False)
        self.assertTrue(ui.handle_app_boot(allow_rogue_entry=True))
        ui.tap_point.assert_not_called()
        # Orange 繼續進行 button sits at y=524..580 (center 551).
        r, g, b = resume_frame[RESUME_CONTINUE_POINT[1], RESUME_CONTINUE_POINT[0]]
        self.assertGreater(int(r), 200)
        self.assertLess(int(b), 140)
