"""Offline unit tests for Chaoszero Ark 災難修復作戰 target & officer setup."""

import os
from itertools import count
import unittest
from unittest.mock import Mock, patch

import numpy as np

from module.base.utils import load_image
from module.config import server

server.set_server('chaoszero')

from module.chaoszero.ark import ARK_WAR_OK_AREA, ChaoszeroArk  # noqa: E402
from module.chaoszero.assets import ARK_WAR_AUTO, ARK_WAR_TARGET, POLICY_TITLE  # noqa: E402


def _frame_with(button, ok_blue=False):
    canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
    x1, y1, x2, y2 = button.area
    canvas[y1:y2, x1:x2] = load_image(button.file, button.area)
    if ok_blue:
        ox1, oy1, ox2, oy2 = ARK_WAR_OK_AREA
        canvas[oy1:oy2, ox1:ox2] = (26, 124, 211)
    return canvas


def _new_ark_task():
    task = ChaoszeroArk.__new__(ChaoszeroArk)
    task.device = Mock()
    task.device.stuck_record_clear = Mock()
    task.device.click_record_clear = Mock()
    task.config = Mock()
    task.interval_timer = {}
    return task


class TestChaoszeroArkWarSet(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('chaoszero')

    def test_war_set_retries_swallowed_ok_and_auto_clicks(self):
        target_grey = _frame_with(ARK_WAR_TARGET, ok_blue=False)
        target_blue = _frame_with(ARK_WAR_TARGET, ok_blue=True)
        team_grey = _frame_with(ARK_WAR_AUTO, ok_blue=False)
        team_blue = _frame_with(ARK_WAR_AUTO, ok_blue=True)
        policy = _frame_with(POLICY_TITLE, ok_blue=False)

        task = _new_ark_task()
        task.device.image = target_grey
        frames = iter([
            # Card tap turns OK blue
            target_blue,
            # Initial click on 目標設定完成 is swallowed: stay on target_blue until retry fires at +3s
            target_blue,
            target_blue,
            target_blue,
            # Transition to 作戰副官 (2 settled frames required)
            team_grey,
            team_grey,
            # Initial click on 自動配置 is swallowed: stay on team_grey until retry fires at +3s
            team_grey,
            team_grey,
            team_grey,
            team_grey,
            # 完成 turns blue
            team_blue,
            # Initial click on 完成 lands cleanly on 政策室
            policy,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(
            clicked,
            [
                'CHAOSZERO_TAP_237_400',
                'CHAOSZERO_TAP_1046_676',
                'CHAOSZERO_TAP_1046_676',
                'ARK_WAR_AUTO',
                'ARK_WAR_AUTO',
                'CHAOSZERO_TAP_1046_676',
            ],
        )

    def test_war_set_returns_false_when_target_confirm_never_leaves(self):
        target_blue = _frame_with(ARK_WAR_TARGET, ok_blue=True)

        task = _new_ark_task()
        task.device.image = target_blue
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', target_blue)

        with patch('module.base.timer.time', side_effect=count(100, 3.0)):
            self.assertFalse(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked[0], 'CHAOSZERO_TAP_1046_676')
        self.assertGreaterEqual(clicked.count('CHAOSZERO_TAP_1046_676'), 2)

    def test_war_set_starts_on_team_page_and_completes(self):
        team_grey = _frame_with(ARK_WAR_AUTO, ok_blue=False)
        team_blue = _frame_with(ARK_WAR_AUTO, ok_blue=True)
        policy = _frame_with(POLICY_TITLE, ok_blue=False)

        task = _new_ark_task()
        task.device.image = team_grey
        frames = iter([
            team_grey,
            team_grey,
            team_blue,
            policy,
        ])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))

        with patch('module.base.timer.time', side_effect=count(100, 1.5)):
            self.assertTrue(task.war_set())

        clicked = [getattr(c[0][0], 'name', str(c[0][0])) for c in task.device.click.call_args_list]
        self.assertEqual(clicked, ['ARK_WAR_AUTO', 'CHAOSZERO_TAP_1046_676'])

    def test_ui_war_ok_ready_handles_gradient_blue_and_gray(self):
        task = _new_ark_task()

        canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
        ox1, oy1, ox2, oy2 = ARK_WAR_OK_AREA
        canvas[oy1:oy2, ox1:ox2] = (45, 115, 190)
        task.device.image = canvas
        self.assertTrue(task.ui_war_ok_ready())

        gray = np.zeros((720, 1280, 3), dtype=np.uint8)
        gray[oy1:oy2, ox1:ox2] = (186, 186, 187)
        task.device.image = gray
        self.assertFalse(task.ui_war_ok_ready())

    def test_ui_war_ok_ready_on_captured_screenshots(self):
        blue_path = 'screenshots/chaoszero/war_target/01_selected_blue.png'
        gray_path = 'screenshots/chaoszero/war_target/02_unselected_gray.png'
        if not (os.path.exists(blue_path) and os.path.exists(gray_path)):
            self.skipTest('Chaoszero war target screenshots not present')

        task = _new_ark_task()
        task.device.image = load_image(blue_path)
        self.assertTrue(task.war_target_appear())
        self.assertTrue(task.ui_war_ok_ready())

        task.device.image = load_image(gray_path)
        self.assertTrue(task.war_target_appear())
        self.assertFalse(task.ui_war_ok_ready())


if __name__ == '__main__':
    unittest.main()
