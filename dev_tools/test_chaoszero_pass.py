"""Offline regressions for Chaos Zero reward popup dismissal in Pass and Daily."""
from itertools import count
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

PASS_REWARD = 'dev_tools/fixtures/chaoszero/boot/pass_reward_20261222.png'


def _blank():
    return np.zeros((720, 1280, 3), dtype=np.uint8)


def _lobby_frame():
    from module.chaoszero.assets import LOBBY_ARK

    frame = _blank()
    x1, y1, x2, y2 = LOBBY_ARK.area
    frame[y1:y2, x1:x2] = load_image(LOBBY_ARK.file, LOBBY_ARK.area)
    return frame


class TestChaoszeroRewardDismiss(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')
        self.reward = load_image(PASS_REWARD)

    def test_pass_quit_throttles_and_taps_outside_white_band(self):
        from module.chaoszero.battle_pass import ChaoszeroPass

        task = ChaoszeroPass.__new__(ChaoszeroPass)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        lobby = _lobby_frame()
        # Stay on reward popup for 5 frames (0.2s apart -> 1.0s), then return to lobby.
        frames = iter([self.reward, self.reward, self.reward, self.reward, lobby])
        task.device.image = self.reward
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, lobby))

        with patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertTrue(task.pass_quit(timeout=10))

        clicks = task.device.click.call_args_list
        self.assertEqual(len(clicks), 1)
        btn = clicks[0][0][0]
        self.assertEqual(btn.name, 'CHAOSZERO_REWARD_CLOSE')
        self.assertTrue(btn.button[1] > 550)
        task.device.click_record_clear.assert_called()

    def test_pass_claim_all_waits_two_clear_frames_after_reward(self):
        from module.chaoszero.battle_pass import ChaoszeroPass

        task = ChaoszeroPass.__new__(ChaoszeroPass)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        task.wait_until_still = Mock(return_value=True)
        task.pass_claim_gold = Mock(side_effect=[True, False, False, False, False, False])
        blank = _blank()
        # Reward appears, drops for 1 flicker frame, reappears for 3 frames (Timer count=2), then clears for 2 frames.
        frames = iter([self.reward, blank, self.reward, self.reward, self.reward, blank, blank])
        task.device.image = blank
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, blank))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.pass_claim_all(expect_reward=True, timeout=20))

        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertEqual(names.count('CHAOSZERO_REWARD_CLOSE'), 2)

    def test_daily_claim_and_close_uses_outside_reward_close(self):
        from module.chaoszero.assets import DAILY_CLAIM
        from module.chaoszero.daily import DAILY_CLAIM_AREA, ChaoszeroDaily

        task = ChaoszeroDaily.__new__(ChaoszeroDaily)
        task.device = Mock()
        task.device.click_record_clear = Mock()
        task.interval_timer = {}
        task.ui_claimable = Mock(side_effect=[True, False, False, False])
        blank = _blank()
        frames = iter([self.reward, blank, blank])
        task.device.image = blank
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, blank))

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(task.claim_and_close(DAILY_CLAIM, DAILY_CLAIM_AREA, expect_reward=True))

        names = [c[0][0].name for c in task.device.click.call_args_list]
        self.assertIn('CHAOSZERO_REWARD_CLOSE', names)
        self.assertNotIn('CHAOSZERO_TAP_CENTRE', names)


if __name__ == '__main__':
    unittest.main()
