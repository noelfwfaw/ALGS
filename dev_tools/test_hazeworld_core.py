
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.exception import TaskFailed
from module.hazeworld import assets
from module.hazeworld.core import CORE_STAMINA, HazeworldCore
from module.ocr.ocr import Ocr


def _blank_with(*buttons):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for button in buttons:
        area = button.area
        canvas[area[1]:area[3], area[0]:area[2]] = load_image(button.file, area)
    return canvas


def _make_task():
    task = HazeworldCore.__new__(HazeworldCore)
    task.device = Mock()
    task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    task.config = Mock()
    task.interval_timer = {}
    return task


class TestHazeworldCoreSelectType(unittest.TestCase):
    def _run(self, frames, step=2.5):
        task = _make_task()
        task.handle_joint_raid = Mock(return_value=False)
        pending = iter(frames)

        def screenshot():
            task.device.image = next(pending, frames[-1])

        task.device.screenshot.side_effect = screenshot
        task.device.image = frames[0]
        with patch('module.base.timer.time', side_effect=count(100, step)):
            selected = task.core_select_type(assets.CORE_TYPE_ATTACK)
        return selected, [call[0][0].name for call in task.device.click.call_args_list]

    def test_unselected_type_is_clicked(self):
        # Nothing selected at first: only the type of the previous run has a
        # gold bar. The sidebar block still has to be tapped.
        selected, clicked = self._run([
            _blank_with(assets.CORE_TYPE_LIFE),
            _blank_with(assets.CORE_TYPE_ATTACK),
        ])

        self.assertTrue(selected)
        self.assertEqual(clicked, ['CORE_TYPE_ATTACK'])

    def test_swallowed_first_tap_is_retried_until_selected(self):
        selected, clicked = self._run([
            _blank_with(assets.CORE_TYPE_LIFE),
            _blank_with(assets.CORE_TYPE_LIFE),
            _blank_with(assets.CORE_TYPE_LIFE),
            _blank_with(assets.CORE_TYPE_ATTACK),
        ], step=1.0)

        self.assertTrue(selected)
        self.assertEqual(clicked, ['CORE_TYPE_ATTACK', 'CORE_TYPE_ATTACK'])

    def test_type_that_never_selects_reports_failure(self):
        # A type that is not open today ignores the tap: the task has to report
        # it instead of sweeping whatever stage the list still shows.
        selected, clicked = self._run([_blank_with(assets.CORE_TYPE_LIFE)])

        self.assertFalse(selected)
        self.assertGreaterEqual(len(clicked), 1)
        self.assertTrue(all(name == 'CORE_TYPE_ATTACK' for name in clicked))

    def test_failed_select_delays_short_retry_and_raises_task_failed(self):
        task = _make_task()
        task.core_of_today = Mock(return_value=assets.CORE_TYPE_ATTACK)
        task.ui_ensure = Mock()
        task.ui_wait_loading = Mock()
        task.wait_until_settled = Mock(return_value=True)
        task.core_select_type = Mock(return_value=False)
        task.core_sweep_all = Mock()
        task.ui_goto_main = Mock()

        with self.assertRaises(TaskFailed):
            task.run()

        task.core_sweep_all.assert_not_called()
        task.ui_goto_main.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(minute=30)

    def test_stamina_counter_preserves_overflow(self):
        with patch.object(Ocr, 'ocr', return_value='310/261'):
            cur, rem, total = CORE_STAMINA.ocr(np.zeros((720, 1280, 3), dtype=np.uint8))
        self.assertEqual((cur, rem, total), (310, -49, 261))


if __name__ == '__main__':
    unittest.main()
