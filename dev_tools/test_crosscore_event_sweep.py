"""Offline regressions for the Cross Core event sweep quantity control."""
import unittest
from unittest.mock import Mock, call

from module.base.utils import load_image
from module.config import server

SWEEP_30 = 'dev_tools/fixtures/crosscore/event/sweep_30_20261221.png'
SWEEP_15 = 'dev_tools/fixtures/crosscore/event/sweep_15_20261221.png'


def _new_task(image):
    from module.crosscore.event import CrosscoreEvent

    task = CrosscoreEvent.__new__(CrosscoreEvent)
    task.device = Mock()
    task.device.image = image
    task.device.has_cached_image = True
    task.device.screenshot = Mock()
    task.device.click = Mock()
    task.device.swipe = Mock()
    task.device.multi_click = Mock()
    task.device.click_record_clear = Mock()
    task.device.stuck_record_add = Mock()
    task.interval_timer = {}
    task.wait_until_still = Mock(return_value=True)
    return task


class CrosscoreEventSweepQtyTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')
        from module.crosscore import assets
        self.addCleanup(assets.EVENT_SWEEP_MINUS.clear_offset)
        self.addCleanup(assets.EVENT_SWEEP_PLUS.clear_offset)

    def test_read_sweep_qty_from_thumb_on_real_screenshots(self):
        for path, expected in ((SWEEP_30, 30), (SWEEP_15, 15)):
            with self.subTest(path=path):
                task = _new_task(load_image(path))
                self.assertEqual(task.read_sweep_qty(), expected)

    def test_read_sweep_qty_after_reset_clears_anchors(self):
        # `sweep_reset_qty()` sets both anchors to None before its first read.
        task = _new_task(load_image(SWEEP_30))
        task._sweep_left_x = None
        task._sweep_right_x = None
        self.assertEqual(task.read_sweep_qty(), 30)
        task.device.image = load_image(SWEEP_15)
        self.assertEqual(task.read_sweep_qty(), 15)

    def test_sweep_reset_qty_first_call_does_not_crash_on_none_anchors(self):
        task = _new_task(load_image(SWEEP_30))
        task.read_sweep_qty = Mock(side_effect=[30, 1])
        task.wait_until_still = Mock(return_value=True)
        self.assertTrue(task.sweep_reset_qty())
        self.assertEqual(task.device.swipe.call_count, 1)
        self.assertIsNotNone(task._sweep_left_x)
        self.assertIsNone(task._sweep_right_x)

    def test_sweep_set_qty_drags_to_target_and_verifies(self):
        from module.crosscore.assets import EVENT_SWEEP_MINUS
        from module.crosscore.event import SWEEP_SLIDER_Y

        task = _new_task(load_image(SWEEP_30))
        task.sweep_wait_qty_change = Mock(return_value=15)
        task.read_sweep_qty = Mock(side_effect=[30, 15])
        self.assertTrue(task.sweep_set_qty(15))
        self.assertEqual(task.device.swipe.call_args_list, [
            call((461, SWEEP_SLIDER_Y), (620, SWEEP_SLIDER_Y), duration=0.6),
            call((461, SWEEP_SLIDER_Y), (396, SWEEP_SLIDER_Y), duration=0.6),
        ])
        task.device.click.assert_called_once_with(EVENT_SWEEP_MINUS)
        task.device.multi_click.assert_not_called()

    def test_sweep_adjust_qty_does_not_give_up_when_minus_misses_a_frame(self):
        from module.crosscore.assets import EVENT_SWEEP_MINUS

        task = _new_task(load_image(SWEEP_15))
        task.read_sweep_qty = Mock(side_effect=[23, 23, 22])
        task.appear = Mock(side_effect=[False, True])
        task.sweep_wait_qty_change = Mock(return_value=22)
        self.assertTrue(task.sweep_adjust_qty(22))
        task.device.click.assert_called_once_with(EVENT_SWEEP_MINUS)

    def test_sweep_adjust_qty_clicks_plus_when_below_target(self):
        from module.crosscore.assets import EVENT_SWEEP_PLUS

        task = _new_task(load_image(SWEEP_15))
        task.read_sweep_qty = Mock(side_effect=[1, 2])
        task.sweep_wait_qty_change = Mock(return_value=2)
        self.assertTrue(task.sweep_adjust_qty(2))
        task.device.click.assert_called_once_with(EVENT_SWEEP_PLUS)
        task.device.multi_click.assert_not_called()

    def test_read_ticket_now_handles_repeated_ones(self):
        img = load_image(SWEEP_15)
        task = _new_task(img)
        self.assertEqual(task.read_ticket_now(), 31)

        # Synthesize `11` by replacing the left digit `3` with a copy of `1`.
        syn11 = img.copy()
        bg = img[510:533, 745:755].mean(axis=(0, 1)).astype(img.dtype)
        syn11[514:531, 757:770] = bg
        syn11[514:531, 759:769] = img[514:531, 769:779]
        task.device.image = syn11
        self.assertEqual(task.read_ticket_now(), 11)

    def test_sweep_plan_rejects_after_greater_than_now(self):
        task = _new_task(load_image(SWEEP_15))
        task.sweep_reset_qty = Mock(return_value=True)
        task.read_ticket_now = Mock(return_value=1)
        task.sweep_after_is_negative = Mock(return_value=False)
        task.read_ticket_after = Mock(return_value=9)
        self.assertIsNone(task.sweep_plan())
