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

    def test_ignores_dropped_digit_lower_reading_after_collect(self):
        room = _make_room()
        reads = iter([28, 128])
        with patch('module.base.timer.time', side_effect=count(100, 0.5)), \
                patch.object(HazeworldRoom, 'handle_reward', return_value=False), \
                patch.object(HazeworldRoom, 'room_stamina', side_effect=lambda: next(reads)):
            left = room.room_collect_stamina(31)

        self.assertEqual(left, 128)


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

    def test_snowstorm_is_pulled_when_core_disabled(self):
        room = _make_room(enable=False)
        room.config.data['HazeworldSnowstorm'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(hours=6),
            },
        }
        room.room_pull_core(30)

        room.config.task_delay.assert_called_once()
        self.assertEqual(room.config.task_delay.call_args[1]['task'], 'HazeworldSnowstorm')

    def test_core_takes_priority_over_snowstorm_when_both_enabled(self):
        room = _make_room(enable=True)
        room.config.data['HazeworldSnowstorm'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(hours=6),
            },
        }
        room.room_pull_core(30)

        room.config.task_delay.assert_called_once()
        self.assertEqual(room.config.task_delay.call_args[1]['task'], 'HazeworldCore')

    def test_snowstorm_is_pulled_when_core_skips_today(self):
        from module.hazeworld.core import CORE_WEEKDAY_KEYS

        room = _make_room(enable=True)
        room.config.data['HazeworldCore']['Scheduler']['ServerUpdate'] = '00:00'
        room.config.data['HazeworldCore']['HazeworldCore'] = {k: 'None' for k in CORE_WEEKDAY_KEYS}
        room.config.data['HazeworldSnowstorm'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(hours=6),
            },
        }
        room.room_pull_core(30)

        room.config.task_delay.assert_called_once()
        self.assertEqual(room.config.task_delay.call_args[1]['task'], 'HazeworldSnowstorm')

    def test_armor_takes_priority_over_core_and_snowstorm_when_pending(self):
        room = _make_room(enable=True)
        room.config.data['HazeworldSnowstorm'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(hours=6),
            },
        }
        room.config.data['HazeworldArmor'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(hours=2),
            },
            'HazeworldArmor': {'NiaiCount': 2, 'SobekCount': 3, 'LeviathanCount': 0},
        }
        with patch('module.hazeworld.room.next_week_refresh',
                   return_value=datetime.now() + timedelta(days=7)):
            room.room_pull_core(40)

        room.config.task_delay.assert_called_once()
        self.assertEqual(room.config.task_delay.call_args[1]['task'], 'HazeworldArmor')

    def test_finished_armor_falls_through_to_core(self):
        from module.hazeworld.schedule import next_week_refresh

        room = _make_room(enable=True)
        room.config.data['HazeworldArmor'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': next_week_refresh(),
            },
            'HazeworldArmor': {'NiaiCount': 2, 'SobekCount': 3, 'LeviathanCount': 0},
        }
        room.room_pull_core(40)

        room.config.task_delay.assert_called_once()
        self.assertEqual(room.config.task_delay.call_args[1]['task'], 'HazeworldCore')

    def test_soon_armor_skips_pull_without_falling_through_to_core(self):
        room = _make_room(enable=True)
        room.config.data['HazeworldArmor'] = {
            'Scheduler': {
                'Enable': True,
                'NextRun': datetime.now() + timedelta(minutes=2),
            },
            'HazeworldArmor': {'NiaiCount': 2, 'SobekCount': 3, 'LeviathanCount': 0},
        }
        room.room_pull_core(40)

        room.config.task_delay.assert_not_called()


if __name__ == '__main__':
    unittest.main()
