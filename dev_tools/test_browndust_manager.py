"""Offline regressions for Brown Dust II 每日结算 (BrowndustManager)."""

import glob
import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.config import server

_IMPORT_SERVER = server.server
try:
    server.set_server('browndust')

    from module.browndust.assets import (HUNT_REWARD, MAIN_HOME_ICON,  # noqa: E402
                                     MANAGER_CLAIM, MANAGER_ENTRY,
                                     MANAGER_TITLE)
    from module.browndust.browndust_ui import BrowndustUI  # noqa: E402
    from module.browndust.manager import (BrowndustManager,  # noqa: E402
                                      MANAGER_CLAIM_LUMA,
                                      MANAGER_CLAIM_PIXELS,
                                      MANAGER_REWARD_TAP)
    from module.browndust.page import (MANAGER_BACK, page_main,  # noqa: E402
                                   page_manager)
finally:
    server.set_server(_IMPORT_SERVER)


def _load_resized(path):
    return np.array(Image.open(path).convert('RGB').resize((1280, 720), Image.LANCZOS))


class BrowndustManagerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('browndust')
        for btn in (MANAGER_ENTRY, MANAGER_TITLE, MANAGER_CLAIM, HUNT_REWARD, MAIN_HOME_ICON):
            self.addCleanup(btn.clear_offset)

    def test_page_manager_registered_in_ui_graph(self):
        self.assertIn(page_manager, BrowndustUI.pages)
        self.assertIs(BrowndustUI.page_manager, page_manager)
        self.assertIs(page_main.links[page_manager], MANAGER_ENTRY)
        self.assertIs(page_manager.links[page_main], MANAGER_BACK)

    def test_real_daily_settlement_screenshots_and_brightness(self):
        paths = {
            'lobby': 'screenshots/browndust/daily_settlement_lobby.jpg',
            'lobby_dot': 'screenshots/browndust/event_entry_honest_clause.jpg',
            'bright': 'screenshots/browndust/daily_settlement_bright.jpg',
            'reward': 'screenshots/browndust/daily_settlement_reward.jpg',
            'done': 'screenshots/browndust/daily_settlement_done.jpg',
        }
        if not all(os.path.exists(p) for p in paths.values()):
            self.skipTest('Local 每日结算 screenshots not present')

        imgs = {k: _load_resized(p) for k, p in paths.items()}

        # Entry matches both clean lobby and lobby with red exclamation badge
        self.assertTrue(MANAGER_ENTRY.match(imgs['lobby'], offset=(20, 20)))
        self.assertTrue(MANAGER_ENTRY.match(imgs['lobby_dot'], offset=(20, 20)))
        for non_lobby in ('bright', 'reward', 'done'):
            self.assertFalse(MANAGER_ENTRY.match(imgs[non_lobby], offset=(20, 20)), non_lobby)

        ui = BrowndustUI.__new__(BrowndustUI)
        ui.interval_timer = {}

        # Title matches on page and through translucent REWARD, but ui_page_appear rejects REWARD
        ui.device = Mock(image=imgs['bright'])
        self.assertTrue(ui.ui_page_appear(page_manager, offset=(20, 20)))
        self.assertTrue(MANAGER_CLAIM.match(imgs['bright'], offset=(20, 20)))
        self.assertGreaterEqual(ui.ui_bright_count(MANAGER_CLAIM.area, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        ui.device.image = imgs['reward']
        self.assertTrue(MANAGER_TITLE.match(imgs['reward'], offset=(20, 20)))
        self.assertFalse(ui.ui_page_appear(page_manager, offset=(20, 20)))
        self.assertLess(ui.ui_bright_count(MANAGER_CLAIM.area, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        ui.device.image = imgs['done']
        self.assertTrue(ui.ui_page_appear(page_manager, offset=(20, 20)))
        self.assertTrue(MANAGER_CLAIM.match(imgs['done'], offset=(20, 20)))
        self.assertLess(ui.ui_bright_count(MANAGER_CLAIM.area, MANAGER_CLAIM_LUMA), MANAGER_CLAIM_PIXELS)

        # Reject legacy screenshots to prevent false matches on other pages
        for shot_path in sorted(glob.glob('screenshots/browndust/*.png')):
            shot = np.array(Image.open(shot_path).convert('RGB'))
            if shot.shape != (720, 1280, 3):
                continue
            with self.subTest(screenshot=shot_path):
                self.assertFalse(MANAGER_TITLE.match(shot, offset=(20, 20)))
                self.assertFalse(MANAGER_CLAIM.match(shot, offset=(20, 20)))

    def test_run_claims_once_dismisses_reward_and_returns_home(self):
        bright = np.zeros((720, 1280, 3), dtype=np.uint8)
        MANAGER_TITLE.ensure_template()
        MANAGER_CLAIM.ensure_template()
        HUNT_REWARD.ensure_template()
        for btn in (MANAGER_TITLE, MANAGER_CLAIM):
            x1, y1, x2, y2 = btn.area
            bright[y1:y2, x1:x2] = btn.image

        reward = bright.copy()
        rx1, ry1, rx2, ry2 = HUNT_REWARD.area
        reward[ry1:ry2, rx1:rx2] = HUNT_REWARD.image

        done = np.zeros((720, 1280, 3), dtype=np.uint8)
        tx1, ty1, tx2, ty2 = MANAGER_TITLE.area
        done[ty1:ty2, tx1:tx2] = MANAGER_TITLE.image
        cx1, cy1, cx2, cy2 = MANAGER_CLAIM.area
        # Keep shape identical (scaled dark grey, luma < 200) so appear() is True but bright count is 0
        done[cy1:cy2, cx1:cx2] = (MANAGER_CLAIM.image * 0.4).astype(np.uint8)

        task = BrowndustManager.__new__(BrowndustManager)
        task.config = Mock()
        task.device = Mock()
        task.device.image = bright
        task.interval_timer = {}
        task.ui_goto = Mock()
        task.ui_goto_main = Mock()
        task.wait_until_still = Mock(return_value=True)

        frames = iter([
            reward, reward,   # wait_until_appear(HUNT_REWARD, settle=2)
            reward, done,     # loop in manager_close_reward: tap REWARD_TAP once, then back on done
            done,             # wait_until_still/loop in manager_claim_available (dark)
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames, done))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            task.run()

        task.ui_goto.assert_called_once_with(page_manager)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)
        self.assertEqual(
            [c[0][0] for c in task.device.click.call_args_list],
            [MANAGER_CLAIM, MANAGER_REWARD_TAP],
        )

    def test_run_skips_click_when_claim_button_already_dimmed(self):
        done = np.zeros((720, 1280, 3), dtype=np.uint8)
        MANAGER_TITLE.ensure_template()
        MANAGER_CLAIM.ensure_template()
        tx1, ty1, tx2, ty2 = MANAGER_TITLE.area
        done[ty1:ty2, tx1:tx2] = MANAGER_TITLE.image
        cx1, cy1, cx2, cy2 = MANAGER_CLAIM.area
        done[cy1:cy2, cx1:cx2] = (MANAGER_CLAIM.image * 0.4).astype(np.uint8)
        self.assertTrue(MANAGER_CLAIM.match(done, offset=(20, 20)))

        task = BrowndustManager.__new__(BrowndustManager)
        task.config = Mock()
        task.device = Mock()
        task.device.image = done
        task.interval_timer = {}
        task.ui_goto = Mock()
        task.ui_goto_main = Mock()
        task.wait_until_still = Mock(return_value=True)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', done)

        with patch('module.base.timer.time', side_effect=count(100, 2.0)):
            task.run()

        task.ui_goto.assert_called_once_with(page_manager)
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)
        task.device.click.assert_not_called()


if __name__ == '__main__':
    unittest.main()
