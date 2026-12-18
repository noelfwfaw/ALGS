"""Offline unit tests for CrosscoreExercise shop insufficient-medals handling."""

from itertools import count
import os
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np
from PIL import Image

from module.base.utils import load_image
from module.config import server

server.set_server('crosscore')

from module.crosscore.assets import (  # noqa: E402
    E_5_1, EXERCISE_BUY, EXERCISE_MAX, EXERCISE_MIRROR, EXERCISE_SHOP_PAGE)
from module.crosscore.exercise import CrosscoreExercise, MIRROR_OFFSET  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXERCISE_STUCK_SHOT = os.path.join(
    REPO_ROOT, 'screenshots', 'crosscore', 'exercise_stuck_20261201_120657.png')


def _frame_with(*buttons, with_toast=False):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    for btn in buttons:
        x1, y1, x2, y2 = btn.area
        canvas[y1:y2, x1:x2] = load_image(btn.file, btn.area)
    if with_toast:
        canvas[335:385, 0:1280] = (38, 38, 38)
        canvas[350:366, 60:105] = (230, 185, 65)
        canvas[350:366, 1170:1215] = (230, 185, 65)
    return canvas


def _new_exercise_task():
    task = CrosscoreExercise.__new__(CrosscoreExercise)
    task.device = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.config = Mock()
    task.interval_timer = {}
    task.wait_until_still = Mock(return_value=True)
    task.handle_item_popup = Mock(return_value=False)
    task.ui_ensure = Mock()
    task.back_to_main = Mock()
    return task


class TestCrosscoreExerciseShop(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('crosscore')

    def test_real_screenshots_insufficient_medals_gate(self):
        shop_path = 'screenshots/crosscore/replays/MuMu-20261130-114637-800.png'
        toast_path = 'screenshots/crosscore/replays/MuMu-20261130-114713-666.png'
        if not (os.path.exists(shop_path) and os.path.exists(toast_path)):
            self.skipTest('MuMu crosscore screenshots not present')
        task = _new_exercise_task()
        shop_im = np.array(Image.open(shop_path).convert('RGB'))
        toast_im = np.array(Image.open(toast_path).convert('RGB'))
        self.assertFalse(task.exercise_insufficient_medals(shop_im))
        self.assertTrue(task.exercise_insufficient_medals(toast_im))

    def test_exercise_buy_one_closes_dialog_on_insufficient_medals(self):
        dialog = _frame_with(EXERCISE_SHOP_PAGE, EXERCISE_MAX, EXERCISE_BUY)
        toast_dialog = _frame_with(EXERCISE_SHOP_PAGE, EXERCISE_MAX, EXERCISE_BUY, with_toast=True)
        shop_grid = _frame_with(EXERCISE_SHOP_PAGE)

        task = _new_exercise_task()
        task.device.image = dialog
        frames = iter([
            dialog,        # loop before 购买
            toast_dialog,  # insufficient toast shown
            shop_grid,     # settle frame 1 after closing modal
            shop_grid,     # settle frame 2
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.crosscore.exercise.EXERCISE_TOAST_OCR.ocr', return_value='演习勋章数量不足'), \
             patch('module.base.timer.time', side_effect=count(100, 1.0)):
            res = task.exercise_buy_one()

        self.assertEqual(res, 'insufficient')
        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['EXERCISE_MAX', 'EXERCISE_BUY', 'EXERCISE_BUY_CLOSE'])

    def test_exercise_buy_one_bought_and_timeout(self):
        dialog = _frame_with(EXERCISE_SHOP_PAGE, EXERCISE_BUY)
        reward = _frame_with(EXERCISE_SHOP_PAGE, E_5_1)

        task_ok = _new_exercise_task()
        task_ok.device.image = dialog
        frames_ok = iter([dialog, reward])
        task_ok.device.screenshot.side_effect = lambda: setattr(task_ok.device, 'image', next(frames_ok))
        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            self.assertEqual(task_ok.exercise_buy_one(), 'bought')
        task_ok.handle_item_popup.assert_called_once_with()

        task_to = _new_exercise_task()
        task_to.device.image = dialog
        task_to.device.screenshot.side_effect = lambda: setattr(task_to.device, 'image', dialog)
        with patch('module.base.timer.time', side_effect=count(200, 4.0)):
            self.assertIsNone(task_to.exercise_buy_one())

    def test_exercise_buy_all_and_run_delay_server_update_when_insufficient(self):
        dialog = _frame_with(EXERCISE_SHOP_PAGE, EXERCISE_BUY)
        task = _new_exercise_task()
        task.device.image = dialog
        task.exercise_buy_one = Mock(side_effect=['bought', 'insufficient'])

        with patch('module.base.timer.time', side_effect=count(100, 1.0)):
            bought = task.exercise_buy_all()
        self.assertEqual(bought, 1)

        task_run = _new_exercise_task()
        task_run.exercise_enter = Mock(return_value=True)
        task_run.exercise_fight = Mock(return_value=10)
        task_run.exercise_shop = Mock(return_value=0)
        task_run.run()
        task_run.back_to_main.assert_called_once_with()
        task_run.config.task_delay.assert_called_once_with(server_update=True)


class TestCrosscoreExerciseMirrorCard(unittest.TestCase):
    def test_enter_clicks_mirror_at_either_position(self):
        for x in (405, 153):
            with self.subTest(x=x):
                task = _new_exercise_task()
                task.device.image = _frame_with()
                task.device.image[397:464, x:x+221] = load_image(EXERCISE_MIRROR.file, EXERCISE_MIRROR.area)
                task.loop = Mock(return_value=range(2))
                task.handle_lobby_popup = Mock(return_value=False)
                task.exercise_opponent_appear = Mock(side_effect=[False, True])
                self.assertTrue(task.exercise_enter())
                task.wait_until_still.assert_any_call((x, 397, x + 221, 464), timeout=3)
                task.device.click.assert_called_once_with(EXERCISE_MIRROR)
                self.assertEqual(EXERCISE_MIRROR.button, (x, 397, x + 221, 464))

    def _real_frame(self):
        if not os.path.exists(EXERCISE_STUCK_SHOT):
            self.skipTest('crosscore exercise screenshot not archived')
        return np.array(Image.open(EXERCISE_STUCK_SHOT).convert('RGB'))

    def test_real_stuck_frame_matches_mirror_card(self):
        frame = self._real_frame()

        self.assertEqual(EXERCISE_MIRROR.area, (153, 397, 374, 464))
        self.assertTrue(EXERCISE_MIRROR.match(frame, offset=MIRROR_OFFSET, similarity=0.85))

        # 右侧「军演竞技」残影必须低于匹配阈值。
        EXERCISE_MIRROR.ensure_template()
        res = cv2.matchTemplate(frame, EXERCISE_MIRROR.image, cv2.TM_CCOEFF_NORMED)
        self.assertLess(cv2.minMaxLoc(res[:, 378:])[1], 0.85)

    def test_old_mech_art_area_does_not_false_positive(self):
        frame = self._real_frame()
        old_area = (405, 397, 626, 464)
        old_frame = np.zeros_like(frame)
        old_frame[old_area[1]:old_area[3], old_area[0]:old_area[2]] = \
            frame[old_area[1]:old_area[3], old_area[0]:old_area[2]]

        self.assertFalse(EXERCISE_MIRROR.match(old_frame, offset=MIRROR_OFFSET, similarity=0.85))


if __name__ == '__main__':
    unittest.main()
