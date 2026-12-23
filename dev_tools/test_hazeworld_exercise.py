import os
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.hazeworld import assets
from module.hazeworld.exercise import HazeworldExercise

HALL_SHOT = 'screenshots/hazeworld/exercise_stuck_20261202_063051.png'
SETTLE_SHOT = 'screenshots/hazeworld/exercise_settle_20261204.png'


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        area = button.area
        canvas[area[1]:area[3], area[0]:area[2]] = load_image(button.file, area)
    return canvas


def _make_task():
    task = HazeworldExercise.__new__(HazeworldExercise)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.config = Mock()
    task.interval_timer = {}
    return task


class TestHazeworldExerciseProxyResult(unittest.TestCase):
    def _run(self, result_frame, frames):
        task = _make_task()
        task.device.image = result_frame
        pending = iter(frames)
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(pending))
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
            reached = task.exercise_proxy_result()
        return reached, [call[0][0].name for call in task.device.click.call_args_list]

    def test_battle_done_without_settle_dialog_returns_to_hall(self):
        if not os.path.exists(HALL_SHOT):
            self.skipTest('Local exercise hall screenshot not present')

        hall = load_image(HALL_SHOT)
        self.assertTrue(assets.EX_BTN_PROXY.match(hall, offset=(20, 20)))
        self.assertFalse(assets.EX_BTN_BATTLE_DONE.match(hall, offset=(20, 20)))

        reached, clicked = self._run(_blank_with(assets.EX_BTN_BATTLE_DONE), [hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_DONE'])

    def test_settle_dialog_is_confirmed_before_returning_to_hall(self):
        if not os.path.exists(HALL_SHOT):
            self.skipTest('Local exercise hall screenshot not present')

        hall = load_image(HALL_SHOT)
        settle = _blank_with(assets.EX_PROXY_CONFIRM)
        reached, clicked = self._run(_blank_with(assets.EX_BTN_BATTLE_DONE), [settle, hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_BTN_BATTLE_DONE', 'EX_PROXY_CONFIRM'])

    def test_settled_popup_screenshot_confirms_and_retries_until_hall(self):
        if not (os.path.exists(HALL_SHOT) and os.path.exists(SETTLE_SHOT)):
            self.skipTest('Local exercise screenshots not present')

        hall = load_image(HALL_SHOT)
        settle = load_image(SETTLE_SHOT)
        self.assertTrue(assets.EX_PROXY_CONFIRM.match(settle, offset=(20, 20)))
        self.assertFalse(assets.EX_PROXY_CONFIRM.match(hall, offset=(20, 20)))

        # Simulate initial swallowed tap on the settled dialog, followed by retry -> hall.
        reached, clicked = self._run(settle, [settle, hall])
        self.assertTrue(reached)
        self.assertEqual(clicked, ['EX_PROXY_CONFIRM', 'EX_PROXY_CONFIRM'])

    def test_does_not_exit_while_confirm_button_remains_visible_in_cooldown(self):
        both = _blank_with(assets.EX_PROXY_CONFIRM, assets.EX_BTN_PROXY)
        hall = _blank_with(assets.EX_BTN_PROXY)
        task = _make_task()
        task.device.image = both
        frames = iter([both, both, hall])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            reached = task.exercise_proxy_result()
        self.assertTrue(reached)
        self.assertEqual([c[0][0].name for c in task.device.click.call_args_list], ['EX_PROXY_CONFIRM'])


if __name__ == '__main__':
    unittest.main()
