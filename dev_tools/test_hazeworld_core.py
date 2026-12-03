
import unittest
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.hazeworld import assets
from module.hazeworld.core import HazeworldCore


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
    def _run(self, frames):
        task = _make_task()
        pending = iter(frames)

        def screenshot():
            task.device.image = next(pending, frames[-1])

        task.device.screenshot.side_effect = screenshot
        task.device.image = frames[0]
        with patch('module.base.timer.time', side_effect=count(100, 2.5)):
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

    def test_type_that_never_selects_reports_failure(self):
        # A type that is not open today ignores the tap: the task has to report
        # it instead of sweeping whatever stage the list still shows.
        selected, clicked = self._run([_blank_with(assets.CORE_TYPE_LIFE)])

        self.assertFalse(selected)
        self.assertEqual(clicked, ['CORE_TYPE_ATTACK'])


if __name__ == '__main__':
    unittest.main()
