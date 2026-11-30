"""Offline page-recognition regressions for 失落之剑."""

import os
import unittest
from types import SimpleNamespace

from module.base.utils import load_image
from module.config.server import set_server

set_server('lostsword')

from module.lostsword.assets import MAZE_START_CHECK, MAZE_TITLE
from module.lostsword.lostsword_ui import LostswordUI
from module.lostsword.page import page_maze, page_maze_start


class LostswordPageTest(unittest.TestCase):
    def setUp(self):
        self.task = LostswordUI.__new__(LostswordUI)

    def page_appears(self, screenshot, page=page_maze):
        self.task.device = SimpleNamespace(
            image=load_image(screenshot),
            stuck_record_add=lambda button: None,
        )
        return self.task.ui_page_appear(page)

    def test_maze_title_is_a_page_check(self):
        self.assertIn(MAZE_TITLE, page_maze.check_button)

    def test_maze_50_map_is_recognized(self):
        screenshot = os.path.join(
            'screenshots', 'lostsword', 'MuMu-20261130-164223-677.png')
        self.assertTrue(self.page_appears(screenshot))

    def test_maze_start_is_registered_before_map(self):
        self.assertIs(page_maze_start.check_button, MAZE_START_CHECK)
        self.assertLess(LostswordUI.pages.index(page_maze_start),
                        LostswordUI.pages.index(page_maze))

    def test_real_maze_start_is_current_page(self):
        screenshot = os.path.join(
            'screenshots', 'lostsword', 'MuMu-20261130-183420-574.png')
        self.assertTrue(self.page_appears(screenshot, page_maze_start))
        self.task.device.app_is_running = lambda: True
        self.task.device.has_cached_image = True
        self.task.device.screenshot = lambda: None
        self.task.config = SimpleNamespace(
            Emulator_ControlMethod=None, Emulator_ScreenshotMethod='test')
        self.assertIs(self.task.ui_get_current_page(), page_maze_start)

    def test_other_start_pages_are_not_maze_start(self):
        for screenshot in ('活动出发.png', '出发.png', '星辰轨迹.png'):
            with self.subTest(screenshot=screenshot):
                path = os.path.join('screenshots', 'lostsword', screenshot)
                self.assertFalse(self.page_appears(path, page_maze_start))

    def test_map_is_not_maze_start(self):
        screenshot = os.path.join(
            'screenshots', 'lostsword', 'MuMu-20261130-164223-677.png')
        self.assertFalse(self.page_appears(screenshot, page_maze_start))

    def test_non_maze_pages_are_not_recognized(self):
        for screenshot in ('领主突袭.png', '迷宫.png'):
            with self.subTest(screenshot=screenshot):
                path = os.path.join('screenshots', 'lostsword', screenshot)
                self.assertFalse(self.page_appears(path))


if __name__ == '__main__':
    unittest.main()
