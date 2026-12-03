"""Regression tests for resuming onto the Starsavior skip-tutorial modal (`E_119_1`)."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import module.config.server as server_mod
from module.config.server import set_server


class StarsaviorResumeSkipTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._prev_server = server_mod.server
        set_server('starsavior')
        from module.starsavior.assets import E_119_1, E_206_2, E_207_1
        from module.starsavior.reroll.task import CHAIN_OFFSET, RESUME_HALL, Starsavior2

        cls.E_119_1 = E_119_1
        cls.E_206_2 = E_206_2
        cls.E_207_1 = E_207_1
        cls.CHAIN_OFFSET = CHAIN_OFFSET
        cls.RESUME_HALL = RESUME_HALL
        cls.Starsavior2 = Starsavior2

    @classmethod
    def tearDownClass(cls):
        set_server(cls._prev_server)

    def _make_task(self):
        task = self.Starsavior2.__new__(self.Starsavior2)
        task.device = SimpleNamespace(
            stuck_record_clear=Mock(),
            screenshot=Mock(),
        )
        task.click_button = Mock()
        task.wait_until_disappear = Mock(return_value=True)
        return task

    def test_in_game_screen_recognizes_skip_tutorial_modal(self):
        task = self._make_task()
        task.in_game = Mock(return_value=False)
        task.at_journey = Mock(return_value=False)
        task.at_prep_screen = Mock(return_value=False)
        task.in_battle = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda btn, **kw: btn is self.E_119_1)

        self.assertTrue(task.in_game_screen())

    def test_resume_stage_dismisses_skip_tutorial_before_classifying_hall(self):
        task = self._make_task()
        task.in_battle = Mock(return_value=False)
        task.at_journey = Mock(return_value=False)
        task.at_prep_screen = Mock(return_value=False)
        task.at_main_screen = Mock(return_value=True)
        task.resumed_at_hall = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda btn, **kw: btn is self.E_119_1)

        stage = task.resume_stage()

        self.assertEqual(stage, self.RESUME_HALL)
        task.click_button.assert_called_once_with(self.E_119_1, '续跑：跳过新手教学')
        task.wait_until_disappear.assert_called_once_with(
            self.E_119_1, offset=self.CHAIN_OFFSET, timeout=5, settle=2
        )
        self.assertEqual(task.device.screenshot.call_count, 2)

    def test_dismiss_notice_suppresses_warning_when_skip_tutorial_visible(self):
        task = self._make_task()
        task.appear = Mock(
            side_effect=lambda btn, **kw: btn in (self.E_207_1, self.E_119_1)
        )

        with patch('module.starsavior.reroll.startup.logger.info') as log_info:
            self.assertFalse(task.dismiss_notice())

        log_info.assert_not_called()

    def test_draw_page_is_a_recognized_resume_screen(self):
        from module.starsavior.assets import E_180_1

        task = self._make_task()
        task.in_game_screen = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda button, **kw: button is E_180_1)

        self.assertTrue(task.mid_run_screen())

    def test_hot_update_progress_keeps_protection_without_clicking(self):
        from module.starsavior.assets import E_213_1

        task = self._make_task()
        task.device.click = Mock()
        task.appear = Mock(side_effect=lambda button, **kw: button is E_213_1)

        self.assertTrue(task.hot_update_watch())
        self.assertTrue(task.in_hot_update())
        task.device.click.assert_not_called()


if __name__ == '__main__':
    unittest.main()
