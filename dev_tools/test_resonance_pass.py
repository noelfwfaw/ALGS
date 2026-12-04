import numpy as np
import unittest
from itertools import count
from unittest.mock import Mock, call, patch

from module.base.utils import load_image
from module.config import server


class TestResonancePass(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def make_task(self):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.ui_ensure = Mock()
        task.ui_goto_main = Mock()
        task.config = Mock()
        task.book_available = Mock(return_value=True)
        return task

    def test_claim_tasks_before_level_rewards(self):
        from module.resonance import assets
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.select_view = Mock()
        task.claim_view = Mock()
        task.claim_book()
        self.assertEqual(task.select_view.call_args_list, [
            call(assets.PASS_TASKS_TAB, assets.PASS_TASKS_SELECTED),
            call(assets.PASS_DAILY_TAB, assets.PASS_DAILY_SELECTED),
            call(assets.PASS_WEEKLY_TAB, assets.PASS_WEEKLY_SELECTED),
            call(assets.PASS_REWARDS_TAB, assets.PASS_REWARDS_SELECTED),
        ])
        self.assertEqual(task.claim_view.call_args_list, [
            call(assets.PASS_DAILY_SELECTED),
            call(assets.PASS_WEEKLY_SELECTED),
            call(assets.PASS_REWARDS_SELECTED),
        ])

    def test_claim_view_dismisses_reward_and_skips_empty_view(self):
        from module.resonance import assets
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.interval_timer = {}
        task.device = Mock()
        daily = load_image(assets.PASS_DAILY_SELECTED.file)
        claimable = daily + load_image(assets.PASS_CLAIM_ALL.file)
        popup = load_image(assets.LOGIN_REWARD.file)
        task.device.image = claimable
        frames = iter([popup] + [daily] * 10)

        def screenshot():
            task.device.image = next(frames)

        task.device.screenshot.side_effect = screenshot
        with patch('module.base.timer.time', side_effect=count(100, 0.6)):
            task.claim_view(assets.PASS_DAILY_SELECTED)
        self.assertEqual(task.device.click.call_args_list, [
            call(assets.PASS_CLAIM_ALL), call(assets.LOGIN_REWARD),
        ])

        weekly = load_image(assets.PASS_WEEKLY_SELECTED.file)
        task.device.image = weekly
        frames = iter([weekly] * 10)
        task.device.click.reset_mock()
        with patch('module.base.timer.time', side_effect=count(200, 0.6)):
            task.claim_view(assets.PASS_WEEKLY_SELECTED)
        task.device.click.assert_not_called()

    def test_book_geometry_and_selection_from_original_screenshot(self):
        from module.resonance.battle_pass import BOOKS, ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.device = Mock(image=load_image('screenshots/resonance/pass_second_unclaimed_20261128.png'))
        self.assertEqual([book.button for book in BOOKS], [
            (46, 126, 184, 182), (46, 202, 184, 257),
        ])
        bounds = ((22, 118, 200, 190), (22, 194, 200, 265))
        for book, (x1, y1, x2, y2) in zip(BOOKS, bounds):
            bx1, by1, bx2, by2 = book.button
            self.assertTrue(x1 <= bx1 < bx2 <= x2 and y1 <= by1 < by2 <= y2)
        self.assertEqual([task.book_available(0), task.book_available(1)], [True, True])
        self.assertEqual(task.selected_book(), 1)

    def test_single_book_run(self):
        task = self.make_task()
        task.book_available = Mock(side_effect=lambda index: index == 0)
        task.selected_book = Mock(return_value=0)
        task.open_book = Mock()
        task.claim_book = Mock()
        task.run()
        task.open_book.assert_not_called()
        task.claim_book.assert_called_once_with()
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_two_books_claim_current_first(self):
        task = self.make_task()
        task.selected_book = Mock(return_value=1)
        task.open_book = Mock(return_value=True)
        task.claim_book = Mock()
        events = Mock()
        events.attach_mock(task.open_book, 'open')
        events.attach_mock(task.claim_book, 'claim')
        task.run()
        self.assertEqual(events.mock_calls, [call.claim(), call.open(0), call.claim()])
        task.config.task_delay.assert_called_once_with(server_update=True)

    def test_open_book_requires_stable_selection_and_available_page(self):
        from module.resonance.battle_pass import BOOKS, ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.device = Mock(image=load_image('screenshots/resonance/pass_second_unclaimed_20261128.png'))
        task.device.screenshot.side_effect = lambda: None
        task.appear = Mock(return_value=True)
        with patch('module.base.timer.time', side_effect=count(100, 1)):
            self.assertFalse(task.open_book(0))
        self.assertGreaterEqual(task.device.click.call_count, 2)
        for clicked in task.device.click.call_args_list:
            self.assertIs(clicked[0][0], BOOKS[0])

        task.device.click.reset_mock()
        task.selected_book = Mock(side_effect=[1, 1, 0, 0])
        with patch('module.base.timer.time', side_effect=count(200, 1)):
            self.assertTrue(task.open_book(0))
        task.device.click.assert_called_once_with(BOOKS[0])

        task.device.click.reset_mock()
        task.appear.return_value = False
        self.assertFalse(task.open_book(0))
        task.device.click.assert_not_called()

        task.device.image[:] = 0
        task.appear.return_value = True
        self.assertFalse(task.open_book(1))
        task.device.click.assert_not_called()

    def test_run_delays_on_failed_book_switch(self):
        from module.exception import TaskFailed

        task = self.make_task()
        task.selected_book = Mock(return_value=1)
        task.open_book = Mock(return_value=False)
        task.claim_book = Mock()
        with self.assertRaises(TaskFailed):
            task.run()
        task.config.task_delay.assert_called_once_with(success=False)
        task.claim_book.assert_called_once_with()
        task.ui_goto_main.assert_not_called()

    def test_first_book_selected_on_pink_background_screenshot(self):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.device = Mock(image=load_image('screenshots/resonance/pass_first_selected_20261128.png'))
        self.assertEqual([task.book_available(0), task.book_available(1)], [True, True])
        self.assertEqual(task.selected_book(), 0)

    def test_book_detection_rejects_flat_frames_and_empty_second_slot(self):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        for fill in (0, 255):
            task.device = Mock(image=np.full((720, 1280, 3), fill, dtype=np.uint8))
            self.assertEqual([task.book_available(0), task.book_available(1)], [False, False])
            self.assertIsNone(task.selected_book())

        # Pink background with only Book 0 card and white selection border
        img = np.full((720, 1280, 3), (248, 193, 207), dtype=np.uint8)
        img[120:190, 22:198] = (70, 90, 120)
        img[120:188, 22:25] = (255, 255, 255)
        img[119:122, 24:180] = (255, 255, 255)
        task.device = Mock(image=img)
        self.assertEqual([task.book_available(0), task.book_available(1)], [True, False])
        self.assertEqual(task.selected_book(), 0)

    def test_detect_books_switches_from_tasks_and_waits_for_cards(self):
        from module.exception import GameStuckError
        from module.resonance import assets
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.device.screenshot.side_effect = lambda: None
        task.appear = Mock(return_value=True)
        task.select_view = Mock()
        task.book_available = Mock(side_effect=[False, False, False, False, True, False])
        with patch('module.base.timer.time', side_effect=count(100, 0.5)):
            available = task._detect_books()
        self.assertEqual(available, [0])
        task.select_view.assert_called_once_with(assets.PASS_REWARDS_TAB, assets.PASS_REWARDS_SELECTED)

        task = self.make_task()
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.device.screenshot.side_effect = lambda: None
        task.appear = Mock(return_value=False)
        task.book_available = Mock(return_value=False)
        with patch('module.base.timer.time', side_effect=count(200, 1)):
            with self.assertRaises(GameStuckError):
                task.run()

    def test_run_recovers_when_entering_on_tasks_tab_and_single_book_unmatched_border(self):
        from module.resonance import assets
        from module.resonance.battle_pass import BOOKS, ResonancePass

        # 1) Enter page_resonance_pass on PASS_TASKS_SELECTED with cards already visible:
        #    must switch to PASS_REWARDS_SELECTED before checking/selecting books.
        task = self.make_task()
        task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        rewards_active = {'on': False}

        def appear(btn, offset=(5, 5)):
            if btn is assets.PASS_REWARDS_SELECTED:
                return rewards_active['on']
            if btn is assets.PASS_TASKS_SELECTED:
                return not rewards_active['on']
            return False

        def select_view(tab, selected):
            if selected is assets.PASS_REWARDS_SELECTED:
                rewards_active['on'] = True

        task.appear = Mock(side_effect=appear)
        task.select_view = Mock(side_effect=select_view)
        task.selected_book = Mock(side_effect=lambda: 0 if rewards_active['on'] else None)
        task.open_book = Mock(return_value=True)
        task.claim_book = Mock()
        task.run()
        task.select_view.assert_called_once_with(assets.PASS_REWARDS_TAB, assets.PASS_REWARDS_SELECTED)
        task.open_book.assert_called_once_with(1)
        self.assertEqual(task.claim_book.call_count, 2)
        task.config.task_delay.assert_called_once_with(server_update=True)

        # 2) Single available book whose border fails white selection check still claims cleanly.
        single = self.make_task()
        single.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        single.book_available = Mock(side_effect=lambda index: index == 0)
        single.selected_book = Mock(return_value=None)
        single.appear = Mock(side_effect=lambda btn, offset=(5, 5): btn is assets.PASS_REWARDS_SELECTED)
        single.open_book = Mock()
        single.claim_book = Mock()
        single.run()
        single.device.click.assert_called_once_with(BOOKS[0])
        single.open_book.assert_not_called()
        single.claim_book.assert_called_once_with()
        single.config.task_delay.assert_called_once_with(server_update=True)

    def test_shifted_second_book_detection_from_20261204_screenshot(self):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        task.device = Mock(image=load_image('screenshots/resonance/pass_first_selected_20261204.png'))
        self.assertEqual([task.book_available(0), task.book_available(1)], [True, True])
        self.assertEqual(task.selected_book(), 0)

    def test_shifted_second_book_selection_synthetic(self):
        from module.resonance.battle_pass import ResonancePass

        task = ResonancePass.__new__(ResonancePass)
        img = np.full((720, 1280, 3), (248, 193, 207), dtype=np.uint8)
        img[120:190, 22:198] = (70, 90, 120)
        img[196:266, 24:198] = (70, 90, 120)
        img[196:264, 24:27] = (255, 255, 255)
        img[196:199, 24:180] = (255, 255, 255)
        task.device = Mock(image=img)
        self.assertEqual([task.book_available(0), task.book_available(1)], [True, True])
        self.assertEqual(task.selected_book(), 1)
