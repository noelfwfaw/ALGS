"""Offline unit tests for Chaoszero event check-in popup (`緊急救援協議`)."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from module.base.utils import load_image
from module.config import server

server.set_server('chaoszero')

from module.chaoszero import assets  # noqa: E402
from module.chaoszero.chaoszero_ui import (CHECKIN_CLAIM_OFFSET,  # noqa: E402
                                           ChaoszeroUI)

CHECKIN_SHOT = 'screenshots/chaoszero/checkin_popup_20261204.png'


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        x1, y1, x2, y2 = button.area
        canvas[y1:y2, x1:x2] = load_image(button.file, button.area)
    return canvas


def _new_ui():
    ui = ChaoszeroUI.__new__(ChaoszeroUI)
    ui.device = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.stuck_record_clear = Mock()
    ui.device.click_record_clear = Mock()
    ui.config = SimpleNamespace(
        Scheduler_ServerUpdate='05:00',
        task=None,
    )
    ui.interval_timer = {}
    return ui


class TestChaoszeroCheckinPopup(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        for btn in (assets.CHECKIN_CLOSE, assets.CHECKIN_CLAIM, assets.REWARD_HINT):
            self.addCleanup(btn.clear_offset)

    def test_real_popup_matches_close_and_any_card_claim(self):
        if not os.path.exists(CHECKIN_SHOT):
            self.skipTest(f'{CHECKIN_SHOT} not archived')

        img = load_image(CHECKIN_SHOT)
        self.assertTrue(assets.CHECKIN_CLOSE.match(img, offset=(20, 20)))
        self.assertFalse(assets.ANNOUNCE_CLOSE.match(img, offset=(20, 20)))
        self.assertFalse(assets.PANEL_CLOSE.match(img, offset=(20, 20)))

        # Day 02 card claim button matches at its natural position.
        self.assertTrue(assets.CHECKIN_CLAIM.match(img, offset=CHECKIN_CLAIM_OFFSET))
        self.assertEqual(assets.CHECKIN_CLAIM.button, assets.CHECKIN_CLAIM.area)

        # Moving the claim badge to Day 07 `(1000, 580)` still matches across the grid.
        moved = _blank_with(assets.CHECKIN_CLOSE)
        patch = load_image(assets.CHECKIN_CLAIM.file, assets.CHECKIN_CLAIM.area)
        h, w, _ = patch.shape
        moved[580:580 + h, 1000:1000 + w] = patch
        self.assertTrue(assets.CHECKIN_CLAIM.match(moved, offset=CHECKIN_CLAIM_OFFSET))
        self.assertEqual(assets.CHECKIN_CLAIM.button, (1000, 580, 1000 + w, 580 + h))

        # Without an orange claim button, CHECKIN_CLAIM stays False.
        claimed_only = _blank_with(assets.CHECKIN_CLOSE)
        self.assertFalse(assets.CHECKIN_CLAIM.match(claimed_only, offset=CHECKIN_CLAIM_OFFSET))

    def test_handle_checkin_popup_claims_then_closes(self):
        ui = _new_ui()
        claim_frame = _blank_with(assets.CHECKIN_CLOSE, assets.CHECKIN_CLAIM)
        reward_frame = _blank_with(assets.CHECKIN_CLOSE, assets.REWARD_HINT)
        claimed_frame = _blank_with(assets.CHECKIN_CLOSE)
        lobby_frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # First call sees claim button -> clicks CHECKIN_CLAIM -> waits & dismisses REWARD_HINT.
        ui.device.image = claim_frame
        frames = iter([reward_frame, reward_frame, claimed_frame, claimed_frame, claimed_frame])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(frames))
        self.assertTrue(ui.handle_checkin_popup())
        clicked = [c[0][0].name for c in ui.device.click.call_args_list]
        self.assertEqual(clicked, ['CHECKIN_CLAIM', 'REWARD_HINT'])

        # Second call sees only CHECKIN_CLOSE -> clicks CHECKIN_CLOSE and waits to disappear.
        ui.device.click.reset_mock()
        ui.device.image = claimed_frame
        close_frames = iter([lobby_frame, lobby_frame])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(close_frames))
        self.assertTrue(ui.handle_checkin_popup())
        clicked_after = [c[0][0].name for c in ui.device.click.call_args_list]
        self.assertEqual(clicked_after, ['CHECKIN_CLOSE'])
        ui.device.click_record_clear.assert_called_once()

    def test_ui_additional_handles_checkin_popup(self):
        ui = _new_ui()
        ui.handle_maintenance = Mock(return_value=False)
        ui.handle_download_confirm = Mock(return_value=False)
        ui.handle_connect_failed = Mock(return_value=False)
        ui.handle_announce = Mock(return_value=False)

        ui.device.image = _blank_with(assets.CHECKIN_CLOSE)
        lobby_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        close_frames = iter([lobby_frame, lobby_frame])
        ui.device.screenshot.side_effect = lambda: setattr(ui.device, 'image', next(close_frames))

        self.assertTrue(ui.ui_additional())
        self.assertEqual([c[0][0].name for c in ui.device.click.call_args_list], ['CHECKIN_CLOSE'])

        ui.device.click.reset_mock()
        ui.device.image = lobby_frame
        self.assertFalse(ui.ui_additional())


if __name__ == '__main__':
    unittest.main()
