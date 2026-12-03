"""Regression tests for StarSavior reset input popup & disconnect notice handling."""

from itertools import count
import os
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from module.base.utils import load_image
from module.config import server

server.set_server('starsavior')

from module.starsavior.assets import E_1_1, E_206_2, E_207_1  # noqa: E402
from module.starsavior.reroll.account_reset import RESET_WORD  # noqa: E402
from module.starsavior.reroll.task import Starsavior2  # noqa: E402


def _make_reset_input_modal():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[220:510, 315:965] = (245, 245, 245)
    img[375:425, 420:860] = (68, 68, 68)
    return img


def _make_disconnect_notice():
    img = np.full((720, 1280, 3), 10, dtype=np.uint8)
    img[220:500, 315:965] = (245, 245, 245)
    x1, y1, x2, y2 = E_207_1.area
    img[y1:y2, x1:x2] = load_image(E_207_1.file)
    bx1, by1, bx2, by2 = E_206_2.area
    img[by1:by2, bx1:bx2] = load_image(E_206_2.file, E_206_2.area)
    return img


def _make_title_screen():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = E_1_1.area
    img[y1:y2, x1:x2] = load_image(E_1_1.file, E_1_1.area)
    return img


def _new_task():
    task = Starsavior2.__new__(Starsavior2)
    task.device = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.interval_timer = {}
    task.tap_at = Mock()
    task.click_button = Mock()
    task.wait_until_still = Mock()
    task.wait_reset_overlay = Mock()
    task.type_text = Mock()
    return task


class StarsaviorResetNoticeTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('starsavior')

    def test_reset_input_ready_distinguishes_modal_from_dark_bg_and_notice(self):
        reset_modal = _make_reset_input_modal()
        dark_bg = np.full((720, 1280, 3), 15, dtype=np.uint8)
        notice = _make_disconnect_notice()

        self.assertTrue(Starsavior2.reset_input_ready(reset_modal))
        self.assertFalse(Starsavior2.reset_input_ready(dark_bg))
        self.assertFalse(Starsavior2.reset_input_ready(notice))

        real_notice = 'screenshots/starsavior/replays/MuMu-20261130-112222-482.png'
        if os.path.exists(real_notice):
            arr = np.array(Image.open(real_notice).convert('RGB'))
            self.assertFalse(Starsavior2.reset_input_ready(arr))

    def test_finish_reset_input_exits_to_title_wait_after_dark_bg_without_retyping(self):
        reset_modal = _make_reset_input_modal()
        dark_bg = np.full((720, 1280, 3), 15, dtype=np.uint8)
        notice = _make_disconnect_notice()
        title = _make_title_screen()

        task = _new_task()
        task.device.image = reset_modal
        # 10s wait stays on dark_bg (>10s), post-loop sees dark_bg -> breaks to 120s title wait,
        # where disconnect notice pops up, gets dismissed via E_206_2, then E_1_1 arrives.
        frames = iter([
            reset_modal,  # 3s OCR read loop
            dark_bg, dark_bg, dark_bg, dark_bg, dark_bg,  # 10s post-confirm wait (>10s)
            dark_bg,  # post-loop reset_input_ready check -> False!
            notice,   # 120s loop sees disconnect notice
            title,    # wait_until_disappear(E_206_2) inside dismiss_notice
            title,    # 120s loop sees E_1_1 -> True
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.starsavior.reroll.account_reset.read_reset_input', return_value=RESET_WORD), \
             patch('module.base.timer.time', side_effect=count(100, 2.5)):
            self.assertTrue(task.finish_reset_input())

        task.type_text.assert_called_once_with(RESET_WORD)
        task.click_button.assert_called_once_with(E_206_2, '确认（通知）')

    def test_finish_reset_input_dismisses_disconnect_notice_during_ocr_or_attempt(self):
        notice = _make_disconnect_notice()
        title = _make_title_screen()

        # Case 1: disconnect notice already on screen at start of attempt
        task1 = _new_task()
        task1.device.image = notice
        frames1 = iter([title, title])
        task1.device.screenshot.side_effect = lambda: setattr(task1.device, 'image', next(frames1))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertTrue(task1.finish_reset_input())
        task1.type_text.assert_not_called()
        task1.click_button.assert_called_once_with(E_206_2, '确认（通知）')

        # Case 2: disconnect notice appears during 3s OCR read loop
        reset_modal = _make_reset_input_modal()
        task2 = _new_task()
        task2.device.image = reset_modal
        frames2 = iter([notice, title, title])
        task2.device.screenshot.side_effect = lambda: setattr(task2.device, 'image', next(frames2))
        with patch('module.starsavior.reroll.account_reset.read_reset_input', return_value=''), \
             patch('module.base.timer.time', side_effect=count(200, 1.0)):
            self.assertTrue(task2.finish_reset_input())
        task2.type_text.assert_called_once_with(RESET_WORD)
        task2.click_button.assert_called_once_with(E_206_2, '确认（通知）')


if __name__ == '__main__':
    unittest.main()
