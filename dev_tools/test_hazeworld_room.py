import os
import unittest
from datetime import datetime, timedelta
from itertools import count
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.hazeworld.room import HazeworldRoom

ROOM_SHOT = 'screenshots/hazeworld/room_stamina_20261202.png'
ROOM_AFTER_SHOT = 'screenshots/hazeworld/room_collect_after_20261202.png'
# The bar grows to the right, so `219/261` is the case a too narrow crop fails.
ROOM_THREE_DIGIT_SHOT = 'screenshots/hazeworld/room_stamina_219_20261202.png'


def _make_room(next_run=None, enable=True):
    room = HazeworldRoom.__new__(HazeworldRoom)
    room.device = Mock()
    room.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    room.config = Mock()
    room.config.data = {
        'HazeworldCore': {
            'Scheduler': {
                'Enable': enable,
                'NextRun': next_run if next_run is not None else datetime.now() + timedelta(hours=6),
            },
        },
    }
    return room


class TestRoomStamina(unittest.TestCase):
    def test_reads_the_stamina_bar(self):
        if not os.path.exists(ROOM_SHOT):
            self.skipTest('Local command room screenshot not present')

        room = _make_room()
        room.device.image = load_image(ROOM_SHOT)
        self.assertEqual(room.room_stamina(), 27)

    def test_reads_a_three_digit_stamina(self):
        if not os.path.exists(ROOM_THREE_DIGIT_SHOT):
            self.skipTest('Local command room screenshot not present')

        room = _make_room()
        room.device.image = load_image(ROOM_THREE_DIGIT_SHOT)
        self.assertEqual(room.room_stamina(), 219)

    def test_waits_for_the_stamina_the_collect_added(self):
        if not os.path.exists(ROOM_AFTER_SHOT):
            self.skipTest('Local command room screenshots not present')

        before_frame = load_image(ROOM_SHOT)
        after_frame = load_image(ROOM_AFTER_SHOT)

        room = _make_room()
        frames = iter([before_frame, before_frame, after_frame])
        room.device.image = before_frame
        room.device.screenshot.side_effect = lambda: setattr(room.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)), \
                patch.object(HazeworldRoom, 'handle_reward', return_value=False):
            left = room.room_collect_stamina(27)

        # The first frames still show the old number: it has to be skipped.
        self.assertEqual(left, 41)

    def test_waits_through_a_frame_the_collect_popup_covers(self):
        if not os.path.exists(ROOM_THREE_DIGIT_SHOT):
            self.skipTest('Local command room screenshot not present')

        after_frame = load_image(ROOM_THREE_DIGIT_SHOT)
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)

        room = _make_room()
        # Blank reads as "unreadable", the second frame is the reward popup.
        frames = iter([blank, blank, after_frame])
        room.device.image = blank
        room.device.screenshot.side_effect = lambda: setattr(room.device, 'image', next(frames))
        with patch('module.base.timer.time', side_effect=count(100, 0.5)), \
                patch.object(HazeworldRoom, 'handle_reward', side_effect=[False, True, False]):
            left = room.room_collect_stamina(80)

        self.assertEqual(left, 219)


class TestRoomPullCore(unittest.TestCase):
    def test_late_core_is_pulled_to_now(self):
        room = _make_room()
        room.room_pull_core(30)

        room.config.task_delay.assert_called_once()
        kwargs = room.config.task_delay.call_args[1]
        self.assertEqual(kwargs['task'], 'HazeworldCore')
        self.assertIsInstance(kwargs['target'], datetime)

    def test_empty_or_unreadable_stamina_keeps_the_schedule(self):
        room = _make_room()
        room.room_pull_core(0)
        room.room_pull_core(None)

        room.config.task_delay.assert_not_called()

    def test_disabled_core_is_not_pulled(self):
        room = _make_room(enable=False)
        room.room_pull_core(30)

        room.config.task_delay.assert_not_called()

    def test_core_that_runs_soon_is_not_pulled(self):
        room = _make_room(next_run=datetime.now() + timedelta(minutes=2))
        room.room_pull_core(30)

        room.config.task_delay.assert_not_called()


if __name__ == '__main__':
    unittest.main()
